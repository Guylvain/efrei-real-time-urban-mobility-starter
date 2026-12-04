from datetime import datetime, timedelta, timezone

from data_pipeline import cassandra_store, transform
from data_pipeline.cassandra_store import CassandraStore
from tests.conftest import NOW, FakeCassandraSession


def test_schema_statements_use_replication_factor(fake_session):
    store = CassandraStore(fake_session, "urban_mobility")
    store.init_schema(3)
    keyspace, table = (q for q, _ in fake_session.executed)
    assert "'replication_factor': 3" in keyspace
    assert "PRIMARY KEY ((bike_id, day), ingested_at)" in table
    assert "CLUSTERING ORDER BY (ingested_at DESC)" in table


def test_write_snapshots(fake_session, raw_bikes):
    df, _ = transform.clean_vehicles(raw_bikes, NOW)
    store = CassandraStore(fake_session, "ks")
    assert store.write_snapshots(df) == 5
    assert len(fake_session.prepared) == 1  # la requête préparée est réutilisée
    store.write_snapshots(df)
    assert len(fake_session.prepared) == 1
    first = fake_session.executed[0][1]
    assert first[0] == "b1" and first[1] == NOW.date() and first[2] == NOW
    assert first[6] == 15.0 and first[11] == "critique"


def test_write_snapshots_empty(fake_session):
    df, _ = transform.clean_vehicles([], NOW)
    assert CassandraStore(fake_session, "ks").write_snapshots(df) == 0


def test_vehicle_history_reads_each_day():
    rows = [{"ingested_at": NOW, "lat": 48.8, "lon": 2.3, "battery_pct": 50.0, "range_km": 20.0,
             "is_available": True, "battery_level": "correct"}]
    session = FakeCassandraSession(rows=rows)
    store = CassandraStore(session, "ks")
    history = store.vehicle_history("b1", hours=30, now=NOW)
    # 30 h en arrière depuis le 4/12 à midi : le 4 et le 3 décembre
    assert len(session.executed) == 2
    assert [p[1] for _, p in session.executed] == [NOW.date(), (NOW - timedelta(days=1)).date()]
    assert history[0]["battery_pct"] == 50.0 and len(history) == 2


def test_vehicle_history_default_now(fake_session):
    assert CassandraStore(fake_session, "ks").vehicle_history("b1", hours=1) == []


def test_ping(fake_session):
    assert CassandraStore(fake_session, "ks").ping() is True


def test_value_conversion():
    import numpy as np
    assert cassandra_store._value(float("nan")) is None
    assert cassandra_store._value(None) is None
    assert cassandra_store._value(np.float64(1.5)) == 1.5
    assert cassandra_store._value(datetime(2026, 1, 1, tzinfo=timezone.utc)).year == 2026
