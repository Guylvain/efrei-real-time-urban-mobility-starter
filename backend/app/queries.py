"""Lectures en base pour l'API. Les filtres sont les mêmes pour tous les endpoints."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import and_, desc, func, select
from sqlalchemy.engine import Engine

from data_pipeline import rules
from data_pipeline.storage import ingestion_runs, vehicles_current

V = vehicles_current


@dataclass
class VehicleFilters:
    battery_min: float | None = None
    battery_max: float | None = None
    range_min: float | None = None
    range_max: float | None = None
    available: bool | None = None
    vehicle_type: str | None = None
    level: str | None = None

    def clauses(self) -> list[Any]:
        clauses = []
        if self.battery_min is not None:
            clauses.append(V.c.battery_pct >= self.battery_min)
        if self.battery_max is not None:
            clauses.append(V.c.battery_pct < self.battery_max)
        if self.range_min is not None:
            clauses.append(V.c.range_km >= self.range_min)
        if self.range_max is not None:
            clauses.append(V.c.range_km <= self.range_max)
        if self.available is not None:
            clauses.append(V.c.is_available.is_(self.available))
        if self.vehicle_type:
            clauses.append(V.c.vehicle_type == self.vehicle_type)
        if self.level:
            clauses.append(V.c.battery_level == self.level)
        return clauses

    def where(self, query):
        clauses = self.clauses()
        return query.where(and_(*clauses)) if clauses else query


def _round(value: Any, digits: int = 1) -> float | None:
    return None if value is None else round(float(value), digits)


def last_run(engine: Engine, successful_only: bool = True) -> dict[str, Any] | None:
    query = select(ingestion_runs).order_by(desc(ingestion_runs.c.ingested_at)).limit(1)
    if successful_only:
        query = query.where(ingestion_runs.c.status != "erreur")
    with engine.connect() as conn:
        row = conn.execute(query).mappings().first()
    return dict(row) if row else None


def kpis(engine: Engine, filters: VehicleFilters) -> dict[str, Any]:
    query = filters.where(select(
        func.count().label("total"),
        func.count().filter(V.c.is_available.is_(True)).label("available"),
        func.avg(V.c.battery_pct).label("avg_battery"),
        func.count().filter(V.c.battery_level == rules.LEVEL_CRITICAL).label("critical"),
        func.count().filter(V.c.is_disabled.is_(True)).label("disabled"),
        func.count().filter(V.c.is_reserved.is_(True)).label("reserved"),
        func.avg(V.c.range_km).label("avg_range_km"),
    ))
    with engine.connect() as conn:
        row = conn.execute(query).mappings().one()
    run = last_run(engine)
    return {
        "total": int(row["total"] or 0),
        "available": int(row["available"] or 0),
        "avg_battery": _round(row["avg_battery"]),
        "critical": int(row["critical"] or 0),
        "disabled": int(row["disabled"] or 0),
        "reserved": int(row["reserved"] or 0),
        "avg_range_km": _round(row["avg_range_km"]),
        "last_ingestion": run["ingested_at"] if run else None,
        "weather": last_weather(engine),
    }


def last_weather(engine: Engine) -> dict[str, Any] | None:
    """La dernière météo connue (une collecte peut réussir sans météo si Open-Meteo échoue)."""
    query = (select(ingestion_runs).where(ingestion_runs.c.temperature.is_not(None))
             .order_by(desc(ingestion_runs.c.ingested_at)).limit(1))
    with engine.connect() as conn:
        run = conn.execute(query).mappings().first()
    if run is None:
        return None
    weather = {k: run[k] for k in ("temperature", "humidity", "precipitation", "wind_speed")}
    weather["observed_at"] = run["ingested_at"]
    return weather


def vehicles(engine: Engine, filters: VehicleFilters, limit: int, offset: int) -> list[dict]:
    query = filters.where(select(V)).order_by(V.c.battery_pct.asc().nulls_last(),
                                              V.c.bike_id).limit(limit).offset(offset)
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(query).mappings()]


def count_vehicles(engine: Engine, filters: VehicleFilters) -> int:
    with engine.connect() as conn:
        return int(conn.execute(filters.where(select(func.count()).select_from(V))).scalar())


def vehicle(engine: Engine, bike_id: str) -> dict | None:
    with engine.connect() as conn:
        row = conn.execute(select(V).where(V.c.bike_id == bike_id)).mappings().first()
    return dict(row) if row else None


def vehicle_types(engine: Engine) -> list[str]:
    with engine.connect() as conn:
        return [r[0] for r in conn.execute(
            select(V.c.vehicle_type).distinct().order_by(V.c.vehicle_type))]


def battery_levels(engine: Engine, filters: VehicleFilters) -> dict[str, int]:
    query = filters.where(select(V.c.battery_level, func.count())).group_by(V.c.battery_level)
    counts = {rules.LEVEL_CRITICAL: 0, rules.LEVEL_LOW: 0, rules.LEVEL_OK: 0}
    with engine.connect() as conn:
        for level, count in conn.execute(query):
            counts[level] = int(count)
    return counts


def statuses(engine: Engine, filters: VehicleFilters) -> dict[str, int]:
    query = filters.where(select(
        func.count().filter(V.c.is_available.is_(True)).label("disponible"),
        func.count().filter(V.c.is_reserved.is_(True)).label("reserve"),
        func.count().filter(V.c.is_disabled.is_(True)).label("desactive"),
    ))
    with engine.connect() as conn:
        row = conn.execute(query).mappings().one()
    return {key: int(value or 0) for key, value in row.items()}


def range_distribution(engine: Engine, filters: VehicleFilters, bin_km: float) -> list[dict]:
    """Histogramme des autonomies par tranches de `bin_km` kilomètres."""
    query = filters.where(select(V.c.range_km).where(V.c.range_km.is_not(None)))
    with engine.connect() as conn:
        values = [r[0] for r in conn.execute(query)]
    bins: dict[int, int] = {}
    for value in values:
        index = int(value // bin_km)
        bins[index] = bins.get(index, 0) + 1
    return [
        {"from_km": round(i * bin_km, 2), "to_km": round((i + 1) * bin_km, 2), "count": bins[i]}
        for i in sorted(bins)
    ]


def history(engine: Engine, since) -> list[dict]:
    query = (
        select(ingestion_runs.c.ingested_at, ingestion_runs.c.total,
               ingestion_runs.c.available, ingestion_runs.c.critical,
               ingestion_runs.c.avg_battery, ingestion_runs.c.avg_range_km,
               ingestion_runs.c.temperature)
        .where(ingestion_runs.c.ingested_at >= since)
        .where(ingestion_runs.c.status != "erreur")
        .order_by(ingestion_runs.c.ingested_at)
    )
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(query).mappings()]


def last_ingestion_timestamp(engine: Engine) -> float | None:
    run = last_run(engine)
    if not run:
        return None
    value = run["ingested_at"]
    return value.timestamp() if hasattr(value, "timestamp") else None
