"""Historique Cassandra : un snapshot par véhicule et par collecte.

Modèle (voir `database/cassandra/schema.cql`) :
- clé de partition `(bike_id, day)` : toutes les remontées d'un véhicule sur une journée sont
  dans la même partition, de taille bornée (288 lignes par jour à une collecte toutes les 5 min) ;
- colonne de clustering `ingested_at DESC` : la lecture « dernières positions d'un véhicule » est
  un simple parcours de partition, sans tri.

Le facteur de réplication vient de `CASSANDRA_REPLICATION_FACTOR` : 1 en local (un seul nœud),
3 dans Kubernetes (StatefulSet de 3 nœuds).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol

import pandas as pd

from data_pipeline import rules

logger = logging.getLogger(__name__)

TABLE = "vehicle_snapshots"


class SessionLike(Protocol):
    def execute(self, query: Any, parameters: Any = None) -> Any: ...

    def prepare(self, query: str) -> Any: ...


def keyspace_cql(keyspace: str, replication_factor: int) -> str:
    return (
        f"CREATE KEYSPACE IF NOT EXISTS {keyspace} WITH replication = "
        f"{{'class': 'SimpleStrategy', 'replication_factor': {int(replication_factor)}}}"
    )


def alter_keyspace_cql(keyspace: str, replication_factor: int) -> str:
    return (
        f"ALTER KEYSPACE {keyspace} WITH replication = "
        f"{{'class': 'SimpleStrategy', 'replication_factor': {int(replication_factor)}}}"
    )


def table_cql(keyspace: str) -> str:
    return (
        f"CREATE TABLE IF NOT EXISTS {keyspace}.{TABLE} ("
        "bike_id text, day date, ingested_at timestamp, vehicle_type text, "
        "lat double, lon double, battery_pct double, range_km double, "
        "is_disabled boolean, is_reserved boolean, is_available boolean, "
        "battery_level text, last_reported timestamp, "
        "PRIMARY KEY ((bike_id, day), ingested_at)"
        ") WITH CLUSTERING ORDER BY (ingested_at DESC) "
        "AND default_time_to_live = 1209600"
    )


def _value(value: Any) -> Any:
    if value is None or value is pd.NaT:
        return None
    if rules.is_nan(value):
        return None
    if hasattr(value, "item"):
        return value.item()
    return value


class CassandraStore:
    """Écrit et lit les snapshots. La session est injectée pour pouvoir la simuler en test."""

    def __init__(self, session: SessionLike, keyspace: str):
        self.session = session
        self.keyspace = keyspace
        self._insert = None

    def init_schema(self, replication_factor: int) -> None:
        self.session.execute(keyspace_cql(self.keyspace, replication_factor))
        # « IF NOT EXISTS » ne touche pas un keyspace déjà créé : quand on passe de 1 à 3 nœuds,
        # le RF est corrigé ici, une seule fois (pas d'ALTER à chaque collecte).
        current = self.replication_factor()
        if current is not None and current != int(replication_factor):
            self.session.execute(alter_keyspace_cql(self.keyspace, replication_factor))
            logger.warning(
                "Keyspace %s : RF %s -> %s. Pour recopier l'historique existant sur les "
                "nouveaux réplicas : nodetool repair -full %s (voir docs/cassandra.md).",
                self.keyspace, current, replication_factor, self.keyspace,
            )
        self.session.execute(table_cql(self.keyspace))

    def replication_factor(self) -> int | None:
        """RF actuel du keyspace, lu dans system_schema (None si illisible)."""
        rows = self.session.execute(
            "SELECT replication FROM system_schema.keyspaces WHERE keyspace_name = %s",
            (self.keyspace,),
        )
        for row in rows:
            value = dict(row.replication).get("replication_factor")
            return int(value) if value is not None else None
        return None

    def _prepared_insert(self) -> Any:
        if self._insert is None:
            self._insert = self.session.prepare(
                f"INSERT INTO {self.keyspace}.{TABLE} (bike_id, day, ingested_at, vehicle_type, "
                "lat, lon, battery_pct, range_km, is_disabled, is_reserved, is_available, "
                "battery_level, last_reported) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            )
        return self._insert

    @staticmethod
    def rows_for(df: pd.DataFrame) -> list[tuple]:
        rows = []
        for record in df.to_dict(orient="records"):
            ingested_at = record["ingested_at"]
            rows.append((
                record["bike_id"], ingested_at.date(), ingested_at, record["vehicle_type"],
                _value(record["lat"]), _value(record["lon"]), _value(record["battery_pct"]),
                _value(record["range_km"]), bool(record["is_disabled"]),
                bool(record["is_reserved"]), bool(record["is_available"]),
                record["battery_level"], _value(record["last_reported"]),
            ))
        return rows

    def write_snapshots(self, df: pd.DataFrame, concurrency: int = 64) -> int:
        """Écrit les snapshots en parallèle ; renvoie le nombre de lignes écrites."""
        rows = self.rows_for(df)
        if not rows:
            return 0
        statement = self._prepared_insert()
        try:
            from cassandra.concurrent import execute_concurrent_with_args
        except ImportError:  # pragma: no cover - le pilote est toujours installé en prod
            execute_concurrent_with_args = None
        if execute_concurrent_with_args is None or not hasattr(self.session, "cluster"):
            for row in rows:
                self.session.execute(statement, row)
            return len(rows)
        results = execute_concurrent_with_args(  # pragma: no cover - exige un vrai cluster
            self.session, statement, rows, concurrency=concurrency, raise_on_first_error=False
        )
        failures = sum(1 for ok, _ in results if not ok)  # pragma: no cover
        if failures:  # pragma: no cover
            logger.warning("Cassandra : %s écritures en échec sur %s", failures, len(rows))
        return len(rows) - failures  # pragma: no cover

    def vehicle_history(self, bike_id: str, hours: int = 24,
                        now: datetime | None = None) -> list[dict[str, Any]]:
        """Les snapshots d'un véhicule sur les `hours` dernières heures, du plus récent au plus ancien."""
        now = now or datetime.now(timezone.utc)
        since = now - timedelta(hours=hours)
        days = []
        day = now.date()
        while day >= since.date():
            days.append(day)
            day -= timedelta(days=1)
        query = (
            f"SELECT ingested_at, lat, lon, battery_pct, range_km, is_available, battery_level "
            f"FROM {self.keyspace}.{TABLE} WHERE bike_id = %s AND day = %s AND ingested_at >= %s"
        )
        history: list[dict[str, Any]] = []
        for day in days:
            for row in self.session.execute(query, (bike_id, day, since)):
                history.append({
                    "ingested_at": row.ingested_at,
                    "lat": row.lat,
                    "lon": row.lon,
                    "battery_pct": row.battery_pct,
                    "range_km": row.range_km,
                    "is_available": row.is_available,
                    "battery_level": row.battery_level,
                })
        return history

    def ping(self) -> bool:
        self.session.execute("SELECT release_version FROM system.local")
        return True


def connect(hosts: tuple[str, ...], port: int, username: str | None = None,
            password: str | None = None, keyspace: str | None = None):  # pragma: no cover
    """Ouvre une session sur un vrai cluster (non testé unitairement : exige Cassandra)."""
    from cassandra.auth import PlainTextAuthProvider
    from cassandra.cluster import Cluster
    from cassandra.policies import DCAwareRoundRobinPolicy

    auth = PlainTextAuthProvider(username, password) if username else None
    cluster = Cluster(
        list(hosts), port=port, auth_provider=auth,
        load_balancing_policy=DCAwareRoundRobinPolicy(), protocol_version=5,
        connect_timeout=10,
    )
    return cluster.connect(keyspace) if keyspace else cluster.connect()
