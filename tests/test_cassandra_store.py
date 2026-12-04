from datetime import datetime, timedelta, timezone

from data_pipeline import cassandra_store, transform
from data_pipeline.cassandra_store import CassandraStore
from tests.conftest import NOW, FakeCassandraSession


def test_schema_statements_use_replication_factor(fake_session):
    store = CassandraStore(fake_session, "urban_mobility")
    store.init_schema(3)
    keyspace, read_rf, table = (q for q, _ in fake_session.executed)
    assert "'replication_factor': 3" in keyspace
    assert read_rf.startswith("SELECT replication FROM system_schema.keyspaces")
    assert "PRIMARY KEY ((bike_id, day), ingested_at)" in table
    assert "CLUSTERING ORDER BY (ingested_at DESC)" in table


def test_schema_raises_rf_of_existing_keyspace():
    # Keyspace créé en RF = 1 sur un seul nœud, puis le cluster passe à 3 nœuds.
    session = FakeCassandraSession(replication={"class": "SimpleStrategy",
                                                "replication_factor": "1"})
    CassandraStore(session, "urban_mobility").init_schema(3)
    queries = [q for q, _ in session.executed]
    alters = [q for q in queries if q.startswith("ALTER KEYSPACE")]
    assert alters == [
        "ALTER KEYSPACE urban_mobility WITH replication = "
        "{'class': 'SimpleStrategy', 'replication_factor': 3}"
    ]
    assert queries[-1].startswith("CREATE TABLE IF NOT EXISTS")


def test_schema_leaves_keyspace_alone_when_rf_matches():
    session = FakeCassandraSession(replication={"class": "SimpleStrategy",
                                                "replication_factor": "3"})
    store = CassandraStore(session, "urban_mobility")
    store.init_schema(3)
    assert store.replication_factor() == 3
    assert not any(q.startswith("ALTER") for q, _ in session.executed)


def test_replication_factor_without_value():
    session = FakeCassandraSession(replication={"class": "NetworkTopologyStrategy"})
    assert CassandraStore(session, "ks").replication_factor() is None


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
