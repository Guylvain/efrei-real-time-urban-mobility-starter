"""Règles métier partagées par l'ETL, l'API et le dashboard.

Elles sont écrites une seule fois ici pour que tous les composants affichent les mêmes chiffres.
"""
from __future__ import annotations

import math
from typing import Any

# Niveaux de batterie (cahier des charges § 5.3)
CRITICAL_THRESHOLD = 20.0
LOW_THRESHOLD = 40.0

LEVEL_CRITICAL = "critique"
LEVEL_LOW = "faible"
LEVEL_OK = "correct"
LEVEL_UNKNOWN = "inconnu"


def is_nan(value: Any) -> bool:
    """Vrai pour un NaN (valeur manquante de pandas), faux pour tout le reste."""
    return isinstance(value, float) and math.isnan(value)

# Zone géographique acceptée : Paris et la petite couronne desservie par Dott.
PARIS_BOUNDS = {"lat_min": 48.70, "lat_max": 49.05, "lon_min": 2.10, "lon_max": 2.60}


def battery_level(battery_pct: float | None) -> str:
    """Classe une batterie en critique (< 20 %), faible (20 à < 40 %) ou correct (≥ 40 %)."""
    if battery_pct is None or is_nan(battery_pct):
        return LEVEL_UNKNOWN
    if battery_pct < CRITICAL_THRESHOLD:
        return LEVEL_CRITICAL
    if battery_pct < LOW_THRESHOLD:
        return LEVEL_LOW
    return LEVEL_OK


def is_available(is_disabled: bool, is_reserved: bool) -> bool:
    """Disponible = ni désactivé ni réservé.

    C'est une estimation à partir du flux GBFS, pas une garantie de disponibilité commerciale.
    """
    return not is_disabled and not is_reserved


def normalize_battery(value: float | None) -> float | None:
    """Ramène `current_fuel_percent` en pourcentage.

    Le flux Dott donne une fraction entre 0 et 1 ; une valeur entre 1 et 100 est supposée déjà en
    pourcentage. Toute autre valeur est rejetée (None).
    """
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if is_nan(number) or number < 0:
        return None
    if number <= 1:
        return round(number * 100, 1)
    if number <= 100:
        return round(number, 1)
    return None


def meters_to_km(value: float | None) -> float | None:
    """Convertit `current_range_meters` en kilomètres ; rejette les valeurs négatives."""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if is_nan(number) or number < 0:
        return None
    return round(number / 1000, 2)


def in_paris(lat: float | None, lon: float | None) -> bool:
    if lat is None or lon is None:
        return False
    return (
        PARIS_BOUNDS["lat_min"] <= lat <= PARIS_BOUNDS["lat_max"]
        and PARIS_BOUNDS["lon_min"] <= lon <= PARIS_BOUNDS["lon_max"]
    )
