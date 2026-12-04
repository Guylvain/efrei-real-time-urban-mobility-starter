from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from backend.app.main import LazyCassandra, create_app
from data_pipeline import storage, transform
from data_pipeline.cassandra_store import CassandraStore
from tests.conftest import NOW, FakeCassandraSession


@pytest.fixture
def loaded(engine, raw_bikes):
    df, _ = transform.clean_vehicles(raw_bikes, NOW)
    storage.replace_current_vehicles(engine, df)
    summary = transform.summarize(df)
    storage.record_run(engine, NOW - timedelta(minutes=10), "ok", summary={**summary,
                       "avg_battery": 41.0, "critical": 3}, weather={"temperature": 4.0})
    storage.record_run(engine, NOW, "ok", summary=summary,
                       weather={"temperature": 6.0, "humidity": 80.0})
    storage.record_run(engine, NOW + timedelta(minutes=1), "erreur", message="Dott : timeout")
    return engine


@pytest.fixture
def client(loaded):
    rows = [{"ingested_at": NOW, "lat": 48.8, "lon": 2.3, "battery_pct": 15.0,
             "range_km": 8.0, "is_available": True, "battery_level": "critique"}]
    store = CassandraStore(FakeCassandraSession(rows=rows), "ks")
    return TestClient(create_app(loaded, store))


def test_health_ok(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["postgres"] == "ok" and body["cassandra"] == "ok"


def test_health_without_cassandra(loaded):
    body = TestClient(create_app(loaded, None)).get("/api/health").json()
    assert body["cassandra"] == "désactivé"


def test_health_cassandra_down(loaded):
    store = CassandraStore(FakeCassandraSession(fail=True), "ks")
    body = TestClient(create_app(loaded, store)).get("/api/health").json()
    assert body["cassandra"] == "injoignable" and body["status"] == "ok"


def test_health_postgres_down():
    broken = storage.make_engine("postgresql+psycopg://u:p@127.0.0.1:1/none")
    response = TestClient(create_app(broken, None)).get("/api/health")
    assert response.status_code == 503 and response.json()["postgres"] == "injoignable"


def test_kpis(client):
    body = client.get("/api/kpis").json()
    assert body["total"] == 5 and body["available"] == 3 and body["critical"] == 2
    assert body["disabled"] == 1 and body["reserved"] == 1
    assert body["avg_battery"] == 39.0 and body["avg_range_km"] == 28.0
    assert body["last_ingestion"].startswith("2026-12-04T12:00:00")  # l'erreur est ignorée
    assert body["weather"]["temperature"] == 6.0
    assert body["weather"]["observed_at"].startswith("2026-12-04T12:00:00")


def test_kpis_with_filters(client):
    body = client.get("/api/kpis", params={"battery_max": 20}).json()
    assert body["total"] == 2 and body["critical"] == 2
    assert client.get("/api/kpis", params={"available": "true"}).json()["total"] == 3
    assert client.get("/api/kpis", params={"vehicle_type": "dott_scooter"}).json()["total"] == 1
    assert client.get("/api/kpis", params={"range_min": 30, "range_max": 50}).json()["total"] == 1
    assert client.get("/api/kpis", params={"battery_min": 50, "level": "correct"}).json()[
        "total"] == 2


def test_kpis_empty_database(engine):
    body = TestClient(create_app(engine)).get("/api/kpis").json()
    assert body["total"] == 0 and body["avg_battery"] is None and body["last_ingestion"] is None
    assert body["weather"] is None


@pytest.mark.parametrize("params", [
    {"level": "rouge"}, {"battery_min": 50, "battery_max": 10}, {"range_min": 9, "range_max": 1},
    {"battery_max": 150},
])
def test_invalid_filters(client, params):
    assert client.get("/api/vehicles", params=params).status_code == 422


def test_vehicles_sorted_by_battery(client):
    body = client.get("/api/vehicles", params={"limit": 2}).json()
    assert body["count"] == 5 and [v["bike_id"] for v in body["items"]] == ["b4", "b1"]
    assert body["items"][0]["ingested_at"].endswith("+00:00")


def test_vehicle_detail_and_404(client):
    assert client.get("/api/vehicles/b3").json()["battery_level"] == "correct"
    response = client.get("/api/vehicles/inconnu")
    assert response.status_code == 404 and response.json()["detail"] == "Véhicule introuvable"


def test_vehicle_history(client):
    body = client.get("/api/vehicles/b1/history", params={"hours": 6}).json()
    assert body["bike_id"] == "b1" and body["items"][0]["battery_pct"] == 15.0


def test_vehicle_history_unavailable(loaded):
    assert TestClient(create_app(loaded, None)).get("/api/vehicles/b1/history").status_code == 503
    down = CassandraStore(FakeCassandraSession(fail=True), "ks")
    assert TestClient(create_app(loaded, down)).get("/api/vehicles/b1/history").status_code == 503


def test_stats(client):
    assert client.get("/api/vehicle-types").json() == ["dott_bicycle", "dott_scooter"]
    assert client.get("/api/stats/battery-levels").json() == {"critique": 2, "faible": 1,
                                                              "correct": 2}
    assert client.get("/api/stats/statuses").json() == {"disponible": 3, "reserve": 1,
                                                        "desactive": 1}
    bins = client.get("/api/stats/range-distribution", params={"bin_km": 10}).json()
    assert bins[0] == {"from_km": 0.0, "to_km": 10.0, "count": 2}
    assert sum(b["count"] for b in bins) == 5


def test_history(client, monkeypatch):
    import backend.app.main as main
    from datetime import datetime

    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW + timedelta(minutes=5)
    monkeypatch.setattr(main, "datetime", FrozenDatetime)
    series = client.get("/api/stats/history", params={"hours": 1}).json()
    assert [p["critical"] for p in series] == [3, 2]


def test_last_ingestion(client):
    assert client.get("/api/ingestion/last").json()["status"] == "erreur"
    empty = storage.make_engine("sqlite:///:memory:")
    storage.init_schema(empty)
    assert TestClient(create_app(empty)).get("/api/ingestion/last").status_code == 404


def test_metrics(client):
    client.get("/api/kpis")
    text = client.get("/metrics").text
    assert 'http_requests_total{method="GET",path="/api/kpis",status="200"} 1.0' in text
    assert "urban_last_ingestion_timestamp_seconds" in text
    assert 'urban_vehicles{kind="critical"} 2.0' in text
    assert 'urban_database_up{database="postgres"} 1.0' in text


def test_unexpected_error_returns_json_500(loaded, monkeypatch):
    from backend.app import queries

    def boom(*_):
        raise ValueError("bug")
    monkeypatch.setattr(queries, "vehicle_types", boom)
    response = TestClient(create_app(loaded), raise_server_exceptions=False).get(
        "/api/vehicle-types")
    assert response.status_code == 500 and response.json() == {"detail": "Erreur interne du serveur"}


def test_lazy_cassandra_connects_and_reconnects():
    sessions = [None, CassandraStore(FakeCassandraSession(), "ks")]
    lazy = LazyCassandra(lambda: sessions.pop(0) if sessions else None)
    with pytest.raises(RuntimeError):
        lazy.ping()                      # pas encore joignable
    assert lazy.ping() is True           # deuxième essai : connecté
    assert lazy.vehicle_history("b1", 1) == []
    broken = LazyCassandra(lambda: CassandraStore(FakeCassandraSession(fail=True), "ks"))
    with pytest.raises(RuntimeError):
        broken.vehicle_history("b1", 1)
    assert broken._store is None         # oublie la session cassée pour se reconnecter


def test_weather_falls_back_to_last_known(loaded):
    storage.record_run(loaded, NOW + timedelta(minutes=2), "partiel", message="Météo : 429")
    body = TestClient(create_app(loaded)).get("/api/kpis").json()
    assert body["last_ingestion"].startswith("2026-12-04T12:02:00")
    assert body["weather"]["temperature"] == 6.0
