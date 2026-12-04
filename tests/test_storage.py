from sqlalchemy import func, select

from data_pipeline import storage, transform
from tests.conftest import NOW, bike


def test_replace_current_vehicles_replaces_whole_state(engine, raw_bikes):
    df, _ = transform.clean_vehicles(raw_bikes, NOW)
    assert storage.replace_current_vehicles(engine, df) == 5
    df2, _ = transform.clean_vehicles([bike("seul", fuel=None)], NOW)
    assert storage.replace_current_vehicles(engine, df2) == 1
    with engine.connect() as conn:
        rows = conn.execute(select(storage.vehicles_current)).mappings().all()
    assert [r["bike_id"] for r in rows] == ["seul"]
    assert rows[0]["battery_pct"] is None


def test_replace_with_empty_dataframe(engine):
    df, _ = transform.clean_vehicles([], NOW)
    assert storage.replace_current_vehicles(engine, df) == 0


def test_record_run(engine):
    storage.record_run(engine, NOW, "ok", summary={"total": 3, "avg_battery": 50.0},
                       weather={"temperature": 5.0}, received=4, rejected=1, message=None)
    storage.record_run(engine, NOW, "erreur", message="x" * 800)
    with engine.connect() as conn:
        rows = conn.execute(select(storage.ingestion_runs)).mappings().all()
        assert conn.execute(select(func.count()).select_from(storage.ingestion_runs)).scalar() == 2
    assert rows[0]["total"] == 3 and rows[0]["temperature"] == 5.0 and rows[0]["message"] is None
    assert len(rows[1]["message"]) == 500


def test_make_engine_variants(tmp_path):
    file_engine = storage.make_engine(f"sqlite:///{tmp_path / 'x.db'}")
    storage.init_schema(file_engine)
    assert file_engine.dialect.name == "sqlite"
    pg = storage.make_engine("postgresql+psycopg://user:pw@localhost:5432/db")
    assert pg.dialect.name == "postgresql"


def test_clean_value():
    import numpy as np
    import pandas as pd
    assert storage._clean(float("nan")) is None
    assert storage._clean(pd.NaT) is None
    assert storage._clean(np.int64(3)) == 3
    assert storage._clean("a") == "a"
    assert storage.utcnow().tzinfo is not None
