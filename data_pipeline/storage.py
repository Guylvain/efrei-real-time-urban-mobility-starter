"""Stockage PostgreSQL : l'état courant de la flotte et l'historique agrégé des collectes.

Rôle de PostgreSQL dans le projet :
- `vehicles_current` : une ligne par véhicule, remplacée entièrement à chaque collecte réussie.
  C'est ce que lisent les KPI, la carte et les filtres du dashboard.
- `ingestion_runs` : une ligne par collecte (indicateurs agrégés + météo). Sert aux courbes
  d'évolution et à afficher la date de dernière ingestion.

Les tables sont décrites avec SQLAlchemy Core : le même code tourne sur PostgreSQL (prod) et sur
SQLite (tests). Le SQL équivalent est dans `database/postgres/schema.sql`.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pandas as pd
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
    delete,
    insert,
)
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool

from data_pipeline import rules

metadata = MetaData()

vehicles_current = Table(
    "vehicles_current",
    metadata,
    Column("bike_id", String(64), primary_key=True),
    Column("vehicle_type", String(64), nullable=False, index=True),
    Column("lat", Float, nullable=False),
    Column("lon", Float, nullable=False),
    Column("battery_pct", Float),
    Column("range_km", Float),
    Column("is_disabled", Boolean, nullable=False),
    Column("is_reserved", Boolean, nullable=False),
    Column("is_available", Boolean, nullable=False, index=True),
    Column("battery_level", String(16), nullable=False, index=True),
    Column("last_reported", DateTime(timezone=True)),
    Column("ingested_at", DateTime(timezone=True), nullable=False),
)

ingestion_runs = Table(
    "ingestion_runs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("ingested_at", DateTime(timezone=True), nullable=False, index=True),
    Column("status", String(16), nullable=False),
    Column("message", String(500)),
    Column("received", Integer, nullable=False, default=0),
    Column("rejected", Integer, nullable=False, default=0),
    Column("total", Integer, nullable=False, default=0),
    Column("available", Integer, nullable=False, default=0),
    Column("disabled", Integer, nullable=False, default=0),
    Column("reserved", Integer, nullable=False, default=0),
    Column("critical", Integer, nullable=False, default=0),
    Column("low", Integer, nullable=False, default=0),
    Column("avg_battery", Float),
    Column("avg_range_km", Float),
    Column("temperature", Float),
    Column("humidity", Float),
    Column("precipitation", Float),
    Column("wind_speed", Float),
)


def make_engine(database_url: str) -> Engine:
    """Crée le moteur SQLAlchemy ; une base SQLite en mémoire est partagée entre les threads."""
    if database_url.startswith("sqlite") and ":memory:" in database_url:
        return create_engine(
            database_url, connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
    if database_url.startswith("sqlite"):
        return create_engine(database_url, connect_args={"check_same_thread": False})
    return create_engine(database_url, pool_pre_ping=True)


def init_schema(engine: Engine) -> None:
    metadata.create_all(engine)


def _clean(value: Any) -> Any:
    """Convertit NaN / NaT / types numpy en valeurs que le pilote SQL accepte."""
    if value is None:
        return None
    if rules.is_nan(value):
        return None
    if value is pd.NaT:
        return None
    if hasattr(value, "item"):
        return value.item()
    return value


def replace_current_vehicles(engine: Engine, df: pd.DataFrame) -> int:
    """Remplace l'état courant par celui de la dernière collecte, en une seule transaction."""
    rows = [
        {key: _clean(value) for key, value in record.items()}
        for record in df.to_dict(orient="records")
    ]
    with engine.begin() as conn:
        conn.execute(delete(vehicles_current))
        if rows:
            conn.execute(insert(vehicles_current), rows)
    return len(rows)


def record_run(
    engine: Engine,
    ingested_at: datetime,
    status: str,
    summary: dict[str, Any] | None = None,
    weather: dict[str, Any] | None = None,
    received: int = 0,
    rejected: int = 0,
    message: str | None = None,
) -> None:
    """Ajoute une ligne à l'historique des collectes (réussie ou en échec)."""
    values: dict[str, Any] = {
        "ingested_at": ingested_at,
        "status": status,
        "message": (message or "")[:500] or None,
        "received": received,
        "rejected": rejected,
    }
    values.update(summary or {})
    values.update(weather or {})
    with engine.begin() as conn:
        conn.execute(insert(ingestion_runs), [values])


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
