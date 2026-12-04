"""API REST de la plateforme (FastAPI).

Documentation interactive : /docs (Swagger) et /redoc. Métriques Prometheus : /metrics.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from sqlalchemy import text
from sqlalchemy.engine import Engine

from backend.app import queries
from backend.app.queries import VehicleFilters
from data_pipeline import rules

logger = logging.getLogger("backend")

LEVELS = (rules.LEVEL_CRITICAL, rules.LEVEL_LOW, rules.LEVEL_OK)


def _utc(value: Any) -> Any:
    """SQLite rend des dates sans fuseau : on les marque UTC pour une sortie homogène."""
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _serialize(row: dict[str, Any]) -> dict[str, Any]:
    return {key: _utc(value) for key, value in row.items()}


def filters_dependency(
    battery_min: float | None = Query(None, ge=0, le=100, description="Batterie minimale (%)"),
    battery_max: float | None = Query(None, ge=0, le=100,
                                      description="Batterie strictement inférieure à (%)"),
    range_min: float | None = Query(None, ge=0, description="Autonomie minimale (km)"),
    range_max: float | None = Query(None, ge=0, description="Autonomie maximale (km)"),
    available: bool | None = Query(None, description="true : disponibles seulement"),
    vehicle_type: str | None = Query(None, description="Type de véhicule (vehicle_type_id)"),
    level: str | None = Query(None, description="critique, faible ou correct"),
) -> VehicleFilters:
    if level is not None and level not in LEVELS:
        raise HTTPException(status_code=422, detail=f"level doit valoir {', '.join(LEVELS)}")
    if battery_min is not None and battery_max is not None and battery_min > battery_max:
        raise HTTPException(status_code=422, detail="battery_min doit être ≤ battery_max")
    if range_min is not None and range_max is not None and range_min > range_max:
        raise HTTPException(status_code=422, detail="range_min doit être ≤ range_max")
    return VehicleFilters(battery_min, battery_max, range_min, range_max, available,
                          vehicle_type, level)


def create_app(engine: Engine, cassandra: Any | None = None) -> FastAPI:
    app = FastAPI(
        title="Real-Time Urban Mobility Intelligence — API",
        version="1.0.0",
        description=(
            "Données des véhicules Dott à Paris, enrichies de la météo Open-Meteo. "
            "« Disponible » = ni désactivé ni réservé : une estimation, pas une garantie "
            "de disponibilité commerciale."
        ),
    )
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"],
                       allow_headers=["*"])
    app.state.engine = engine
    app.state.cassandra = cassandra

    registry = CollectorRegistry()
    requests_total = Counter("http_requests_total", "Requêtes HTTP reçues",
                             ["method", "path", "status"], registry=registry)
    latency = Histogram("http_request_duration_seconds", "Durée des requêtes HTTP",
                        ["method", "path"], registry=registry)
    last_ingestion = Gauge("urban_last_ingestion_timestamp_seconds",
                           "Horodatage de la dernière collecte réussie", registry=registry)
    vehicles_gauge = Gauge("urban_vehicles", "Véhicules dans l'état courant", ["kind"],
                           registry=registry)
    database_up = Gauge("urban_database_up", "Base joignable (1) ou non (0)", ["database"],
                        registry=registry)

    @app.middleware("http")
    async def metrics_middleware(request: Request, call_next):
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:  # pragma: no cover - FastAPI renvoie déjà une 500
            requests_total.labels(request.method, "unmatched", "500").inc()
            raise
        route = request.scope.get("route")
        path = getattr(route, "path", "unmatched")
        if path != "/metrics":
            requests_total.labels(request.method, path, str(response.status_code)).inc()
            latency.labels(request.method, path).observe(time.perf_counter() - start)
        return response

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        logger.exception("Erreur non prévue sur %s", request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Erreur interne du serveur"})

    def postgres_ok() -> bool:
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except Exception:  # noqa: BLE001
            return False

    def cassandra_status() -> str:
        if cassandra is None:
            return "désactivé"
        try:
            cassandra.ping()
            return "ok"
        except Exception:  # noqa: BLE001
            return "injoignable"

    @app.get("/api/health", tags=["supervision"], summary="État de l'API et des bases")
    def health():
        pg = postgres_ok()
        cs = cassandra_status()
        body = {"status": "ok" if pg else "degrade", "postgres": "ok" if pg else "injoignable",
                "cassandra": cs, "time": datetime.now(timezone.utc)}
        return JSONResponse(status_code=200 if pg else 503,
                            content={**body, "time": body["time"].isoformat()})

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        pg = postgres_ok()
        database_up.labels("postgres").set(1 if pg else 0)
        database_up.labels("cassandra").set(1 if cassandra_status() == "ok" else 0)
        if pg:
            stamp = queries.last_ingestion_timestamp(engine)
            if stamp is not None:
                last_ingestion.set(stamp)
            data = queries.kpis(engine, VehicleFilters())
            for kind in ("total", "available", "critical", "disabled", "reserved"):
                vehicles_gauge.labels(kind).set(data[kind])
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    @app.get("/api/kpis", tags=["dashboard"], summary="Indicateurs de la flotte")
    def get_kpis(filters: VehicleFilters = Depends(filters_dependency)):
        data = queries.kpis(engine, filters)
        data["last_ingestion"] = _utc(data["last_ingestion"])
        if data["weather"]:
            data["weather"]["observed_at"] = _utc(data["weather"]["observed_at"])
        return data

    @app.get("/api/vehicles", tags=["dashboard"], summary="Véhicules filtrés (carte, liste)")
    def get_vehicles(filters: VehicleFilters = Depends(filters_dependency),
                     limit: int = Query(1000, ge=1, le=10000),
                     offset: int = Query(0, ge=0)):
        return {
            "count": queries.count_vehicles(engine, filters),
            "limit": limit,
            "offset": offset,
            "items": [_serialize(r) for r in queries.vehicles(engine, filters, limit, offset)],
        }

    @app.get("/api/vehicles/{bike_id}", tags=["dashboard"], summary="Fiche d'un véhicule")
    def get_vehicle(bike_id: str):
        row = queries.vehicle(engine, bike_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Véhicule introuvable")
        return _serialize(row)

    @app.get("/api/vehicles/{bike_id}/history", tags=["dashboard"],
             summary="Historique d'un véhicule (Cassandra)")
    def get_vehicle_history(bike_id: str, hours: int = Query(24, ge=1, le=336)):
        if cassandra is None:
            raise HTTPException(status_code=503, detail="Historique Cassandra désactivé")
        try:
            items = cassandra.vehicle_history(bike_id, hours)
        except Exception as exc:  # noqa: BLE001
            logger.error("Lecture Cassandra impossible : %s", exc)
            raise HTTPException(status_code=503, detail="Cassandra injoignable") from exc
        return {"bike_id": bike_id, "hours": hours, "items": [_serialize(i) for i in items]}

    @app.get("/api/vehicle-types", tags=["dashboard"], summary="Types de véhicules présents")
    def get_vehicle_types():
        return queries.vehicle_types(engine)

    @app.get("/api/stats/battery-levels", tags=["dashboard"],
             summary="Répartition des niveaux de batterie")
    def get_battery_levels(filters: VehicleFilters = Depends(filters_dependency)):
        return queries.battery_levels(engine, filters)

    @app.get("/api/stats/statuses", tags=["dashboard"], summary="Répartition des statuts")
    def get_statuses(filters: VehicleFilters = Depends(filters_dependency)):
        return queries.statuses(engine, filters)

    @app.get("/api/stats/range-distribution", tags=["dashboard"],
             summary="Distribution des autonomies")
    def get_range_distribution(filters: VehicleFilters = Depends(filters_dependency),
                               bin_km: float = Query(5, gt=0, le=100)):
        return queries.range_distribution(engine, filters, bin_km)

    @app.get("/api/stats/history", tags=["dashboard"],
             summary="Évolution de la batterie moyenne et des véhicules critiques")
    def get_history(hours: int = Query(24, ge=1, le=336)):
        since = datetime.now(timezone.utc) - timedelta(hours=hours)
        return [_serialize(r) for r in queries.history(engine, since)]

    @app.get("/api/ingestion/last", tags=["supervision"], summary="Dernière collecte")
    def get_last_ingestion():
        run = queries.last_run(engine, successful_only=False)
        if run is None:
            raise HTTPException(status_code=404, detail="Aucune collecte pour l'instant")
        return _serialize(run)

    return app


class LazyCassandra:
    """Se connecte à Cassandra à la première utilisation, et se reconnecte après une panne.

    L'API démarre donc même si Cassandra n'est pas encore prête : seul l'historique d'un véhicule
    répond 503 en attendant.
    """

    def __init__(self, factory):
        self._factory = factory
        self._store = None

    def _get(self):
        if self._store is None:
            self._store = self._factory()
        if self._store is None:
            raise RuntimeError("Cassandra pas encore joignable")
        return self._store

    def ping(self) -> bool:
        try:
            return self._get().ping()
        except Exception:
            self._store = None
            raise

    def vehicle_history(self, bike_id: str, hours: int):
        try:
            return self._get().vehicle_history(bike_id, hours)
        except Exception:
            self._store = None
            raise


def build_app_from_env() -> FastAPI:  # pragma: no cover - câblage de production
    from data_pipeline.config import get_settings
    from data_pipeline.run import connect_cassandra, connect_postgres

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = get_settings()
    engine = connect_postgres(settings)
    cassandra = None
    if settings.cassandra_hosts:
        cassandra = LazyCassandra(lambda: connect_cassandra(settings, attempts=1, delay=0))
    return create_app(engine, cassandra)
