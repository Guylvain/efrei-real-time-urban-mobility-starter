import pytest
from sqlalchemy import select

from data_pipeline import run, storage
from data_pipeline.config import Settings
from starter.api.dott_api import GBFSError
from starter.api.weather_api import WeatherAPIError
from tests.conftest import NOW, FakeCassandraSession


@pytest.fixture
def settings():
    return Settings(database_url="sqlite:///:memory:", cassandra_hosts=())


def weather_ok(**_):
    return {"current": {"temperature_2m": 6.0, "relative_humidity_2m": 80,
                        "precipitation": 0.2, "wind_speed_10m": 12.0}}


def runs(engine):
    with engine.connect() as conn:
        return conn.execute(select(storage.ingestion_runs)).mappings().all()


def test_run_once_success(engine, settings, raw_bikes):
    from data_pipeline.cassandra_store import CassandraStore
    store = CassandraStore(FakeCassandraSession(), "ks")
    result = run.run_once(engine, settings, store, fetch_vehicles=lambda: raw_bikes,
                          fetch_weather=weather_ok, now=lambda: NOW)
    assert result.status == "ok" and result.kept == 5 and result.snapshots == 5
    row = runs(engine)[0]
    assert row["total"] == 5 and row["critical"] == 2 and row["temperature"] == 6.0


def test_run_once_dott_down_records_error(engine, settings):
    def broken():
        raise GBFSError("timeout")
    result = run.run_once(engine, settings, None, fetch_vehicles=broken,
                          fetch_weather=weather_ok, now=lambda: NOW)
    assert result.status == "erreur"
    assert runs(engine)[0]["status"] == "erreur" and "timeout" in runs(engine)[0]["message"]


def test_run_once_weather_down_is_partial(engine, settings, raw_bikes):
    def no_weather(**_):
        raise WeatherAPIError("503")
    result = run.run_once(engine, settings, None, fetch_vehicles=lambda: raw_bikes,
                          fetch_weather=no_weather, now=lambda: NOW)
    assert result.status == "partiel" and result.kept == 5
    assert runs(engine)[0]["temperature"] is None


def test_run_once_cassandra_failure_is_partial(engine, settings, raw_bikes):
    from data_pipeline.cassandra_store import CassandraStore
    store = CassandraStore(FakeCassandraSession(fail=True), "ks")
    result = run.run_once(engine, settings, store, fetch_vehicles=lambda: raw_bikes,
                          fetch_weather=weather_ok, now=lambda: NOW)
    assert result.status == "partiel" and "Cassandra" in result.message


def test_connect_cassandra_disabled(settings):
    assert run.connect_cassandra(settings) is None


def test_connect_cassandra_retries_then_gives_up(monkeypatch):
    from data_pipeline import cassandra_store
    calls = []

    def failing_connect(*args, **kwargs):
        calls.append(1)
        raise ConnectionError("refused")
    monkeypatch.setattr(cassandra_store, "connect", failing_connect)
    settings = Settings(cassandra_hosts=("cassandra",))
    assert run.connect_cassandra(settings, attempts=3, sleep=lambda _: None) is None
    assert len(calls) == 3


def test_connect_cassandra_success(monkeypatch):
    from data_pipeline import cassandra_store
    session = FakeCassandraSession()
    monkeypatch.setattr(cassandra_store, "connect", lambda *a, **k: session)
    settings = Settings(cassandra_hosts=("cassandra",), cassandra_replication_factor=3)
    store = run.connect_cassandra(settings, sleep=lambda _: None)
    assert store is not None and "'replication_factor': 3" in session.executed[0][0]


def test_connect_postgres_retries(monkeypatch):
    attempts = []

    def flaky(engine):
        attempts.append(1)
        if len(attempts) < 2:
            raise ConnectionError("not ready")
    monkeypatch.setattr(storage, "init_schema", flaky)
    run.connect_postgres(Settings(database_url="sqlite:///:memory:"), sleep=lambda _: None)
    assert len(attempts) == 2


def test_connect_postgres_gives_up(monkeypatch):
    monkeypatch.setattr(storage, "init_schema", lambda e: (_ for _ in ()).throw(OSError("x")))
    with pytest.raises(RuntimeError):
        run.connect_postgres(Settings(database_url="sqlite:///:memory:"), attempts=2,
                             sleep=lambda _: None)


def test_main_once_and_loop(monkeypatch, raw_bikes):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.setenv("CASSANDRA_HOSTS", "")
    monkeypatch.setenv("COLLECT_INTERVAL_SECONDS", "1")
    monkeypatch.setattr(run, "get_vehicles", lambda: raw_bikes)
    monkeypatch.setattr(run, "get_current_weather", weather_ok)
    sleeps = []
    assert run.main(["--once"], sleep=sleeps.append) == 0
    assert run.main([], sleep=sleeps.append, max_cycles=2) == 0
    assert sleeps == [1, 1]


def test_main_once_failure(monkeypatch):
    def broken():
        raise GBFSError("down")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.setenv("CASSANDRA_HOSTS", "")
    monkeypatch.setattr(run, "get_vehicles", broken)
    assert run.main(["--once"], sleep=lambda _: None) == 1


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("CASSANDRA_HOSTS", "a, b,,c")
    monkeypatch.setenv("CASSANDRA_PORT", "9043")
    monkeypatch.setenv("WEATHER_LATITUDE", "48.9")
    monkeypatch.setenv("CASSANDRA_USERNAME", "")
    s = Settings()
    assert s.cassandra_hosts == ("a", "b", "c") and s.cassandra_port == 9043
    assert s.weather_latitude == 48.9 and s.cassandra_username is None
