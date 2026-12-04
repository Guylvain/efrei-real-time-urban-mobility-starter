"""Orchestration de l'ETL : extraire, transformer, charger, puis recommencer.

Usage :
    python -m data_pipeline.run          # boucle infinie (service docker compose)
    python -m data_pipeline.run --once   # une seule collecte (CronJob Kubernetes)

Une collecte en échec (source indisponible, réponse invalide, base injoignable) est journalisée
et notée dans `ingestion_runs` avec le statut `erreur` ; la boucle continue au cycle suivant.
"""
from __future__ import annotations

import argparse
import logging
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable

from sqlalchemy.engine import Engine

from data_pipeline import storage, transform
from data_pipeline.config import Settings, get_settings
from starter.api.dott_api import GBFSError, get_vehicles
from starter.api.weather_api import WeatherAPIError, get_current_weather

logger = logging.getLogger("data_pipeline")


@dataclass
class RunResult:
    status: str
    ingested_at: datetime
    kept: int = 0
    rejected: int = 0
    snapshots: int = 0
    message: str | None = None


def run_once(
    engine: Engine,
    settings: Settings,
    cassandra: Any | None = None,
    fetch_vehicles: Callable[[], list[dict[str, Any]]] | None = None,
    fetch_weather: Callable[..., dict[str, Any]] | None = None,
    now: Callable[[], datetime] | None = None,
) -> RunResult:
    """Une collecte complète. Ne lève pas d'exception : le résultat dit ce qui s'est passé."""
    fetch_vehicles = fetch_vehicles or get_vehicles
    fetch_weather = fetch_weather or get_current_weather
    ingested_at = (now or storage.utcnow)()
    try:
        raw_vehicles = fetch_vehicles()
    except GBFSError as exc:
        logger.error("Collecte Dott impossible : %s", exc)
        storage.record_run(engine, ingested_at, "erreur", message=f"Dott : {exc}")
        return RunResult("erreur", ingested_at, message=str(exc))

    weather: dict[str, Any] = {}
    weather_message = None
    try:
        weather = transform.clean_weather(
            fetch_weather(latitude=settings.weather_latitude,
                          longitude=settings.weather_longitude)
        )
    except WeatherAPIError as exc:
        # La météo enrichit les données mais n'est pas bloquante.
        weather_message = f"Météo indisponible : {exc}"
        logger.warning(weather_message)

    df, report = transform.clean_vehicles(raw_vehicles, ingested_at)
    summary = transform.summarize(df)
    storage.replace_current_vehicles(engine, df)

    snapshots = 0
    status = "ok" if weather_message is None else "partiel"
    message = weather_message
    if cassandra is not None:
        try:
            snapshots = cassandra.write_snapshots(df)
        except Exception as exc:  # noqa: BLE001 - tout échec Cassandra est journalisé
            logger.error("Écriture Cassandra impossible : %s", exc)
            status = "partiel"
            message = "; ".join(filter(None, [message, f"Cassandra : {exc}"]))

    storage.record_run(
        engine, ingested_at, status, summary=summary, weather=weather,
        received=report.received, rejected=report.rejected_total, message=message,
    )
    logger.info(
        "Collecte %s : %s véhicules gardés, %s écartés, %s snapshots Cassandra",
        status, report.kept, report.rejected_total, snapshots,
    )
    return RunResult(status, ingested_at, report.kept, report.rejected_total, snapshots, message)


def connect_cassandra(settings: Settings, attempts: int = 30, delay: float = 10.0,
                      sleep: Callable[[float], None] = time.sleep):
    """Se connecte à Cassandra en réessayant (le cluster met du temps à démarrer)."""
    if not settings.cassandra_hosts:
        logger.warning("CASSANDRA_HOSTS vide : l'historique Cassandra est désactivé.")
        return None
    from data_pipeline.cassandra_store import CassandraStore, connect

    for attempt in range(1, attempts + 1):
        try:
            session = connect(settings.cassandra_hosts, settings.cassandra_port,
                              settings.cassandra_username, settings.cassandra_password)
            store = CassandraStore(session, settings.cassandra_keyspace)
            store.init_schema(settings.cassandra_replication_factor)
            logger.info("Cassandra prête (RF=%s).", settings.cassandra_replication_factor)
            return store
        except Exception as exc:  # noqa: BLE001
            logger.warning("Cassandra pas prête (essai %s/%s) : %s", attempt, attempts, exc)
            sleep(delay)
    logger.error("Cassandra injoignable : les snapshots ne seront pas écrits.")
    return None


def connect_postgres(settings: Settings, attempts: int = 30, delay: float = 5.0,
                     sleep: Callable[[float], None] = time.sleep) -> Engine:
    engine = storage.make_engine(settings.database_url)
    for attempt in range(1, attempts + 1):
        try:
            storage.init_schema(engine)
            return engine
        except Exception as exc:  # noqa: BLE001
            logger.warning("PostgreSQL pas prêt (essai %s/%s) : %s", attempt, attempts, exc)
            sleep(delay)
    raise RuntimeError("PostgreSQL injoignable")


def main(argv: list[str] | None = None, sleep: Callable[[float], None] = time.sleep,
         max_cycles: int | None = None) -> int:
    parser = argparse.ArgumentParser(description="Collecte Dott + Open-Meteo")
    parser.add_argument("--once", action="store_true", help="une seule collecte puis sortie")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")

    settings = get_settings()
    # Une collecte unique (CronJob Kubernetes) n'attend pas 5 minutes une base absente :
    # le prochain passage du CronJob réessaiera.
    attempts = 6 if args.once else 30
    engine = connect_postgres(settings, attempts=attempts, sleep=sleep)
    cassandra = connect_cassandra(settings, attempts=attempts, sleep=sleep)

    if args.once:
        result = run_once(engine, settings, cassandra)
        return 0 if result.status != "erreur" else 1

    cycles = 0
    while max_cycles is None or cycles < max_cycles:
        run_once(engine, settings, cassandra)
        cycles += 1
        sleep(settings.collect_interval_seconds)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
