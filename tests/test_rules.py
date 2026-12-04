import math

import pytest

from data_pipeline import rules


@pytest.mark.parametrize("pct, level", [
    (0, "critique"), (19.9, "critique"), (20, "faible"), (39.9, "faible"),
    (40, "correct"), (100, "correct"), (None, "inconnu"), (math.nan, "inconnu"),
])
def test_battery_level(pct, level):
    assert rules.battery_level(pct) == level


@pytest.mark.parametrize("disabled, reserved, expected", [
    (False, False, True), (True, False, False), (False, True, False), (True, True, False),
])
def test_is_available(disabled, reserved, expected):
    assert rules.is_available(disabled, reserved) is expected


@pytest.mark.parametrize("value, expected", [
    (0.88, 88.0), (1, 100.0), (0, 0.0), (55, 55.0), (100, 100.0), (150, None), (-0.1, None),
    (None, None), ("abc", None), (math.nan, None), ("0.5", 50.0),
])
def test_normalize_battery(value, expected):
    assert rules.normalize_battery(value) == expected


@pytest.mark.parametrize("value, expected", [
    (67562, 67.56), (0, 0.0), (-5, None), (None, None), ("x", None), (math.nan, None),
])
def test_meters_to_km(value, expected):
    assert rules.meters_to_km(value) == expected


def test_in_paris():
    assert rules.in_paris(48.8566, 2.3522)
    assert not rules.in_paris(45.76, 4.83)  # Lyon
    assert not rules.in_paris(None, 2.35)


@pytest.mark.parametrize("value, expected", [
    (float("nan"), True), (None, False), (0.0, False), (12.5, False), ("nan", False),
])
def test_is_nan(value, expected):
    assert rules.is_nan(value) is expected
