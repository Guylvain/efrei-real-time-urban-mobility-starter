"""Nettoyage, validation et normalisation des données brutes (étape « T » de l'ETL)."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from data_pipeline import rules

logger = logging.getLogger(__name__)

VEHICLE_COLUMNS = [
    "bike_id",
    "vehicle_type",
    "lat",
    "lon",
    "battery_pct",
    "range_km",
    "is_disabled",
    "is_reserved",
    "is_available",
    "battery_level",
    "last_reported",
    "ingested_at",
]


@dataclass
class CleaningReport:
    """Ce que le nettoyage a écarté, pour les logs et la supervision."""

    received: int = 0
    kept: int = 0
    rejected: dict[str, int] = field(default_factory=dict)

    def reject(self, reason: str, count: int) -> None:
        if count:
            self.rejected[reason] = self.rejected.get(reason, 0) + count

    @property
    def rejected_total(self) -> int:
        return sum(self.rejected.values())


def _to_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str) and value.strip().lower() in ("true", "false", "1", "0"):
        return value.strip().lower() in ("true", "1")
    return None


def _to_datetime(value: Any) -> datetime | None:
    """`last_reported` arrive en secondes POSIX (GBFS) ; on accepte aussi une date ISO."""
    if value is None or value == "":
        return None
    try:
        if isinstance(value, (int, float)):
            if value <= 0:
                return None
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        parsed = pd.Timestamp(value)
    except (ValueError, OverflowError, OSError, TypeError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.tz_localize("UTC")
    return parsed.tz_convert("UTC").to_pydatetime()


def clean_vehicles(
    raw: list[dict[str, Any]], ingested_at: datetime
) -> tuple[pd.DataFrame, CleaningReport]:
    """Transforme la liste `data.bikes` du flux GBFS en un tableau propre.

    Règles appliquées, dans l'ordre :
    1. un enregistrement sans `bike_id` est écarté ;
    2. coordonnées absentes, non numériques ou hors de Paris : écarté ;
    3. batterie ramenée en %, autonomie en km ; une valeur invalide devient vide (pas de rejet) ;
    4. indicateurs `is_disabled` / `is_reserved` absents : considérés faux ; illisibles : écarté ;
    5. doublons de `bike_id` : on garde la remontée la plus récente ;
    6. disponibilité et niveau de batterie calculés avec `data_pipeline.rules`.
    """
    report = CleaningReport(received=len(raw))
    if not raw:
        return pd.DataFrame(columns=VEHICLE_COLUMNS), report

    df = pd.DataFrame([r for r in raw if isinstance(r, dict)])
    report.reject("format", len(raw) - len(df))
    for column in ("bike_id", "lat", "lon", "vehicle_type_id", "current_fuel_percent",
                   "current_range_meters", "is_disabled", "is_reserved", "last_reported"):
        if column not in df.columns:
            df[column] = None

    df["bike_id"] = df["bike_id"].map(lambda v: "" if v is None or pd.isna(v) else str(v).strip())
    missing_id = df["bike_id"] == ""
    report.reject("bike_id_absent", int(missing_id.sum()))
    df = df[~missing_id].copy()

    df["lat"] = pd.to_numeric(df["lat"], errors="coerce")
    df["lon"] = pd.to_numeric(df["lon"], errors="coerce")
    outside = ~df.apply(
        lambda r: rules.in_paris(
            None if pd.isna(r["lat"]) else r["lat"], None if pd.isna(r["lon"]) else r["lon"]
        ),
        axis=1,
    ) if len(df) else pd.Series(dtype=bool)
    report.reject("coordonnees_invalides", int(outside.sum()))
    df = df[~outside].copy()

    for flag in ("is_disabled", "is_reserved"):
        df[flag] = df[flag].map(lambda v: False if v is None or rules.is_nan(v) else _to_bool(v))
    unreadable = df["is_disabled"].isna() | df["is_reserved"].isna()
    report.reject("indicateurs_illisibles", int(unreadable.sum()))
    df = df[~unreadable].copy()

    df["battery_pct"] = df["current_fuel_percent"].map(rules.normalize_battery)
    df["range_km"] = df["current_range_meters"].map(rules.meters_to_km)
    df["last_reported"] = df["last_reported"].map(_to_datetime)
    df["vehicle_type"] = df["vehicle_type_id"].map(
        lambda v: str(v) if v not in (None, "") and not rules.is_nan(v) else "inconnu"
    )

    df["_order"] = df["last_reported"].map(
        lambda d: d.timestamp() if isinstance(d, datetime) and not pd.isna(d) else float("-inf")
    )
    before = len(df)
    df = df.sort_values("_order").drop_duplicates("bike_id", keep="last")
    report.reject("doublons", before - len(df))

    df["is_disabled"] = df["is_disabled"].astype(bool)
    df["is_reserved"] = df["is_reserved"].astype(bool)
    df["is_available"] = [
        rules.is_available(d, r) for d, r in zip(df["is_disabled"], df["is_reserved"])
    ]
    df["battery_level"] = df["battery_pct"].map(rules.battery_level)
    df["ingested_at"] = ingested_at

    df = df[VEHICLE_COLUMNS].reset_index(drop=True)
    df["battery_pct"] = df["battery_pct"].astype("float64")
    df["range_km"] = df["range_km"].astype("float64")
    report.kept = len(df)
    if report.rejected_total:
        logger.info("Nettoyage : %s écartés sur %s (%s)", report.rejected_total,
                    report.received, report.rejected)
    return df, report


def summarize(df: pd.DataFrame) -> dict[str, Any]:
    """Les indicateurs d'une collecte, stockés dans l'historique PostgreSQL."""
    total = int(len(df))
    if total == 0:
        return {"total": 0, "available": 0, "disabled": 0, "reserved": 0, "critical": 0,
                "low": 0, "avg_battery": None, "avg_range_km": None}

    def _mean(series: pd.Series) -> float | None:
        value = series.dropna().mean()
        return None if pd.isna(value) else round(float(value), 2)

    return {
        "total": total,
        "available": int(df["is_available"].sum()),
        "disabled": int(df["is_disabled"].sum()),
        "reserved": int(df["is_reserved"].sum()),
        "critical": int((df["battery_level"] == rules.LEVEL_CRITICAL).sum()),
        "low": int((df["battery_level"] == rules.LEVEL_LOW).sum()),
        "avg_battery": _mean(df["battery_pct"]),
        "avg_range_km": _mean(df["range_km"]),
    }


def clean_weather(payload: dict[str, Any]) -> dict[str, float | None]:
    """Extrait et contrôle la météo actuelle renvoyée par Open-Meteo."""
    current = payload.get("current") if isinstance(payload, dict) else None
    current = current if isinstance(current, dict) else {}

    def _num(key: str, low: float, high: float) -> float | None:
        try:
            value = float(current.get(key))
        except (TypeError, ValueError):
            return None
        return value if low <= value <= high else None

    return {
        "temperature": _num("temperature_2m", -50, 60),
        "humidity": _num("relative_humidity_2m", 0, 100),
        "precipitation": _num("precipitation", 0, 500),
        "wind_speed": _num("wind_speed_10m", 0, 300),
    }
