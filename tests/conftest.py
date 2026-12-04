"""Données et doubles de test partagés."""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from data_pipeline import storage

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)


def bike(bike_id="b1", fuel=0.5, range_m=25000, lat=48.86, lon=2.35, disabled=False,
         reserved=False, reported=1796385600, vtype="dott_bicycle", **extra):
    record = {"bike_id": bike_id, "current_fuel_percent": fuel,
              "current_range_meters": range_m, "lat": lat, "lon": lon,
              "is_disabled": disabled, "is_reserved": reserved, "last_reported": reported,
              "vehicle_type_id": vtype}
    record.update(extra)
    return record


@pytest.fixture
def raw_bikes():
    return [
        bike("b1", fuel=0.15, range_m=8000),                 # critique
        bike("b2", fuel=0.30, range_m=20000, reserved=True),  # faible, réservé
        bike("b3", fuel=0.90, range_m=70000),                # correct
        bike("b4", fuel=0.05, range_m=2000, disabled=True),   # critique, désactivé
        bike("b5", fuel=0.55, range_m=40000, vtype="dott_scooter"),
    ]


@pytest.fixture
def engine():
    eng = storage.make_engine("sqlite:///:memory:")
    storage.init_schema(eng)
    return eng


class FakeCassandraSession:
    """Imite une session cassandra-driver : garde les requêtes, renvoie des lignes prévues."""

    def __init__(self, rows=None, fail=False, replication=None):
        self.executed = []
        self.prepared = []
        self.rows = rows or []
        self.fail = fail
        self.replication = replication  # ex. {"class": "...", "replication_factor": "1"}

    def prepare(self, query):
        self.prepared.append(query)
        return ("prepared", query)

    def execute(self, query, parameters=None):
        if self.fail:
            raise RuntimeError("cassandra down")
        self.executed.append((query, parameters))
        if isinstance(query, str) and query.startswith("SELECT ingested_at"):
            return [SimpleNamespace(**r) for r in self.rows]
        if isinstance(query, str) and query.startswith("SELECT replication"):
            if self.replication is None:
                return []
            return [SimpleNamespace(replication=self.replication)]
        return []


@pytest.fixture
def fake_session():
    return FakeCassandraSession()
