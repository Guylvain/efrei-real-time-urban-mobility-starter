"""Client HTTP du dashboard : toutes les données viennent de l'API FastAPI."""
from __future__ import annotations

import math
import os
from dataclasses import dataclass
from typing import Any

import requests

LEVEL_COLORS = {
    "critique": [220, 38, 38],
    "faible": [245, 158, 11],
    "correct": [22, 163, 74],
    "inconnu": [120, 120, 120],
}


class APIError(RuntimeError):
    """L'API ne répond pas ou renvoie une erreur."""


@dataclass
class Filters:
    battery_min: float | None = None
    battery_max: float | None = None
    range_min: float | None = None
    range_max: float | None = None
    available: bool | None = None
    vehicle_type: str | None = None
    level: str | None = None

    def params(self) -> dict[str, Any]:
        params: dict[str, Any] = {}
        for key, value in self.__dict__.items():
            if value is None or value == "":
                continue
            params[key] = str(value).lower() if isinstance(value, bool) else value
        return params


class APIClient:
    def __init__(self, base_url: str | None = None, timeout: float = 15.0,
                 session: requests.Session | None = None):
        self.base_url = (base_url or os.getenv("API_URL", "http://localhost:8000")).rstrip("/")
        self.timeout = timeout
        self.session = session or requests.Session()

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = f"{self.base_url}{path}"
        try:
            response = self.session.get(url, params=params, timeout=self.timeout)
        except requests.RequestException as exc:
            raise APIError(f"API injoignable ({url}) : {exc}") from exc
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail")
            except ValueError:
                detail = response.text[:200]
            raise APIError(f"{path} : erreur {response.status_code} ({detail})")
        try:
            return response.json()
        except ValueError as exc:
            raise APIError(f"{path} : réponse qui n'est pas du JSON") from exc

    def health(self) -> dict[str, Any]:
        return self._get("/api/health")

    def kpis(self, filters: Filters) -> dict[str, Any]:
        return self._get("/api/kpis", filters.params())

    def vehicles(self, filters: Filters, limit: int = 10000) -> dict[str, Any]:
        return self._get("/api/vehicles", {**filters.params(), "limit": limit})

    def vehicle(self, bike_id: str) -> dict[str, Any]:
        return self._get(f"/api/vehicles/{bike_id}")

    def vehicle_history(self, bike_id: str, hours: int = 24) -> dict[str, Any]:
        return self._get(f"/api/vehicles/{bike_id}/history", {"hours": hours})

    def vehicle_types(self) -> list[str]:
        return self._get("/api/vehicle-types")

    def battery_levels(self, filters: Filters) -> dict[str, int]:
        return self._get("/api/stats/battery-levels", filters.params())

    def statuses(self, filters: Filters) -> dict[str, int]:
        return self._get("/api/stats/statuses", filters.params())

    def range_distribution(self, filters: Filters, bin_km: float = 5) -> list[dict[str, Any]]:
        return self._get("/api/stats/range-distribution", {**filters.params(), "bin_km": bin_km})

    def history(self, hours: int = 24) -> list[dict[str, Any]]:
        return self._get("/api/stats/history", {"hours": hours})


def with_colors(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ajoute la couleur de carte selon le niveau de batterie (rouge, orange, vert)."""
    return [{**item, "color": LEVEL_COLORS.get(item.get("battery_level"), LEVEL_COLORS["inconnu"])}
            for item in items]


# Dégradé de la vue 3D : rouge à 0 %, orange à 30 %, vert à partir de 60 %.
BATTERY_STOPS = [(0.0, LEVEL_COLORS["critique"]), (30.0, LEVEL_COLORS["faible"]),
                 (60.0, LEVEL_COLORS["correct"])]
METERS_PER_DEGREE = 111_320.0


def battery_color(pct: float | None) -> list[int]:
    """Couleur continue d'une batterie moyenne, interpolée entre les paliers BATTERY_STOPS."""
    if pct is None:
        return LEVEL_COLORS["inconnu"]
    if pct <= BATTERY_STOPS[0][0]:
        return list(BATTERY_STOPS[0][1])
    for (low, low_color), (high, high_color) in zip(BATTERY_STOPS, BATTERY_STOPS[1:]):
        if pct <= high:
            ratio = (pct - low) / (high - low)
            return [round(a + (b - a) * ratio) for a, b in zip(low_color, high_color)]
    return list(BATTERY_STOPS[-1][1])


def grid_cells(items: list[dict[str, Any]], cell_m: float = 250.0) -> list[dict[str, Any]]:
    """Regroupe les véhicules en cases d'environ cell_m mètres pour la carte en relief.

    Chaque case donne son centre, le nombre de véhicules, la batterie moyenne, le nombre de
    critiques (< 20 %) et la couleur de sa batterie moyenne.
    """
    if not items:
        return []
    ref_lat = sum(item["lat"] for item in items) / len(items)
    lat_step = cell_m / METERS_PER_DEGREE
    lon_step = cell_m / (METERS_PER_DEGREE * math.cos(math.radians(ref_lat)))
    cells: dict[tuple[int, int], dict[str, Any]] = {}
    for item in items:
        key = (math.floor(item["lat"] / lat_step), math.floor(item["lon"] / lon_step))
        cell = cells.setdefault(key, {"count": 0, "battery_sum": 0.0, "battery_n": 0,
                                      "critical": 0})
        cell["count"] += 1
        battery = item.get("battery_pct")
        if battery is not None:
            cell["battery_sum"] += battery
            cell["battery_n"] += 1
            cell["critical"] += battery < 20
    result = []
    for (lat_i, lon_i), cell in cells.items():
        avg = round(cell["battery_sum"] / cell["battery_n"], 1) if cell["battery_n"] else None
        result.append({
            "lat": (lat_i + 0.5) * lat_step,
            "lon": (lon_i + 0.5) * lon_step,
            "count": cell["count"],
            "avg_battery": avg,
            "critical": cell["critical"],
            "color": battery_color(avg),
        })
    return result
