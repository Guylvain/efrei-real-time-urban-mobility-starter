from datetime import datetime, timezone

import pandas as pd

from data_pipeline import transform
from tests.conftest import NOW, bike


def test_clean_vehicles_normalizes_units_and_rules(raw_bikes):
    df, report = transform.clean_vehicles(raw_bikes, NOW)
    assert report.received == 5 and report.kept == 5 and report.rejected_total == 0
    b1 = df.set_index("bike_id").loc["b1"]
    assert b1.battery_pct == 15.0
    assert b1.range_km == 8.0
    assert b1.battery_level == "critique"
    assert bool(b1.is_available) is True
    assert df.set_index("bike_id").loc["b2"].is_available == False  # noqa: E712
    assert list(df.columns) == transform.VEHICLE_COLUMNS
    assert df["ingested_at"].iloc[0] == NOW
    assert df["last_reported"].iloc[0].tzinfo is not None


def test_clean_vehicles_rejects_invalid_records():
    raw = [
        bike("ok"),
        bike(None),                          # sans identifiant
        bike("loin", lat=45.76, lon=4.83),   # hors de Paris
        bike("sanspos", lat=None),           # coordonnées absentes
        bike("texte", lat="abc"),            # coordonnées non numériques
        bike("flag", disabled="peut-etre"),  # indicateur illisible
        "pas un dict",
    ]
    df, report = transform.clean_vehicles(raw, NOW)
    assert list(df["bike_id"]) == ["ok"]
    assert report.rejected == {"format": 1, "bike_id_absent": 1, "coordonnees_invalides": 3,
                               "indicateurs_illisibles": 1}


def test_clean_vehicles_keeps_most_recent_duplicate():
    raw = [bike("dup", fuel=0.2, reported=1000), bike("dup", fuel=0.9, reported=2000)]
    df, report = transform.clean_vehicles(raw, NOW)
    assert len(df) == 1 and df.iloc[0].battery_pct == 90.0
    assert report.rejected == {"doublons": 1}


def test_clean_vehicles_tolerates_missing_and_odd_fields():
    raw = [
        {"bike_id": "min", "lat": 48.85, "lon": 2.3},                      # champs manquants
        bike("str", disabled="true", reserved="0", reported="2026-12-04T10:00:00"),
        bike("bad", fuel=5000, range_m=-1, reported=-3, vtype=None),
        bike("num", disabled=1, reserved=0, reported="pas une date"),
    ]
    df, _ = transform.clean_vehicles(raw, NOW)
    rows = df.set_index("bike_id")
    assert rows.loc["min"].is_available and rows.loc["min"].battery_level == "inconnu"
    assert rows.loc["min"].vehicle_type == "inconnu"
    assert rows.loc["str"].is_disabled and not rows.loc["str"].is_reserved
    assert rows.loc["str"].last_reported == datetime(2026, 12, 4, 10, tzinfo=timezone.utc)
    assert pd.isna(rows.loc["bad"].battery_pct) and pd.isna(rows.loc["bad"].range_km)
    assert pd.isna(rows.loc["bad"].last_reported)
    assert rows.loc["num"].is_disabled and pd.isna(rows.loc["num"].last_reported)


def test_clean_vehicles_empty():
    df, report = transform.clean_vehicles([], NOW)
    assert df.empty and report.kept == 0
    assert list(df.columns) == transform.VEHICLE_COLUMNS


def test_summarize(raw_bikes):
    df, _ = transform.clean_vehicles(raw_bikes, NOW)
    summary = transform.summarize(df)
    assert summary == {"total": 5, "available": 3, "disabled": 1, "reserved": 1,
                       "critical": 2, "low": 1, "avg_battery": 39.0, "avg_range_km": 28.0}


def test_summarize_empty():
    summary = transform.summarize(pd.DataFrame(columns=transform.VEHICLE_COLUMNS))
    assert summary["total"] == 0 and summary["avg_battery"] is None


def test_summarize_all_battery_missing():
    df, _ = transform.clean_vehicles([bike("x", fuel=None, range_m=None)], NOW)
    assert transform.summarize(df)["avg_battery"] is None


def test_clean_weather():
    payload = {"current": {"temperature_2m": 5.7, "relative_humidity_2m": 93,
                           "precipitation": 0.0, "wind_speed_10m": 3.3}}
    assert transform.clean_weather(payload) == {"temperature": 5.7, "humidity": 93.0,
                                                "precipitation": 0.0, "wind_speed": 3.3}


def test_clean_weather_invalid_values():
    payload = {"current": {"temperature_2m": 999, "relative_humidity_2m": "x"}}
    result = transform.clean_weather(payload)
    assert result == {"temperature": None, "humidity": None, "precipitation": None,
                      "wind_speed": None}
    assert transform.clean_weather({})["temperature"] is None
    assert transform.clean_weather(None)["temperature"] is None
