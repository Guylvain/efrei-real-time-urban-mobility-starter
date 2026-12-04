import pytest
import requests

from frontend.api_client import (
    LEVEL_COLORS, APIClient, APIError, Filters, battery_color, grid_cells, with_colors,
)


class FakeResponse:
    def __init__(self, status=200, payload=None, text="", json_error=False):
        self.status_code = status
        self._payload = payload
        self.text = text
        self._json_error = json_error

    def json(self):
        if self._json_error:
            raise ValueError("not json")
        return self._payload


class FakeSession:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        if self.error:
            raise self.error
        return self.response


def test_filters_params():
    params = Filters(battery_max=20, available=True, vehicle_type="", level=None).params()
    assert params == {"battery_max": 20, "available": "true"}


@pytest.mark.parametrize("method, args, path", [
    ("health", (), "/api/health"),
    ("kpis", (Filters(),), "/api/kpis"),
    ("vehicles", (Filters(),), "/api/vehicles"),
    ("vehicle", ("b1",), "/api/vehicles/b1"),
    ("vehicle_history", ("b1", 6), "/api/vehicles/b1/history"),
    ("vehicle_types", (), "/api/vehicle-types"),
    ("battery_levels", (Filters(),), "/api/stats/battery-levels"),
    ("statuses", (Filters(),), "/api/stats/statuses"),
    ("range_distribution", (Filters(),), "/api/stats/range-distribution"),
    ("history", (24,), "/api/stats/history"),
])
def test_endpoints(method, args, path):
    session = FakeSession(FakeResponse(payload={"ok": True}))
    client = APIClient("http://api:8000/", session=session)
    assert getattr(client, method)(*args) == {"ok": True}
    assert session.calls[0][0] == f"http://api:8000{path}"


def test_default_url_from_env(monkeypatch):
    monkeypatch.setenv("API_URL", "http://backend:9000")
    assert APIClient().base_url == "http://backend:9000"


def test_network_error():
    client = APIClient("http://x", session=FakeSession(error=requests.ConnectionError("down")))
    with pytest.raises(APIError, match="injoignable"):
        client.health()


def test_http_error_with_detail():
    client = APIClient("http://x", session=FakeSession(FakeResponse(404, {"detail": "absent"})))
    with pytest.raises(APIError, match="404 \\(absent\\)"):
        client.vehicle("b9")


def test_http_error_without_json():
    response = FakeResponse(502, text="Bad Gateway", json_error=True)
    with pytest.raises(APIError, match="Bad Gateway"):
        APIClient("http://x", session=FakeSession(response)).health()


def test_invalid_json():
    response = FakeResponse(200, json_error=True)
    with pytest.raises(APIError, match="JSON"):
        APIClient("http://x", session=FakeSession(response)).health()


def test_with_colors():
    items = with_colors([{"battery_level": "critique"}, {"battery_level": "?"}])
    assert items[0]["color"] == [220, 38, 38] and items[1]["color"] == [120, 120, 120]


@pytest.mark.parametrize("pct, expected", [
    (None, LEVEL_COLORS["inconnu"]),
    (-5, LEVEL_COLORS["critique"]),
    (0, LEVEL_COLORS["critique"]),
    (30, LEVEL_COLORS["faible"]),
    (60, LEVEL_COLORS["correct"]),
    (95, LEVEL_COLORS["correct"]),
    (15, [232, 98, 24]),
    (45, [134, 160, 42]),
])
def test_battery_color(pct, expected):
    assert battery_color(pct) == expected


def test_grid_cells_empty():
    assert grid_cells([]) == []


def test_grid_cells_groups_nearby_vehicles():
    items = [
        {"lat": 48.85661, "lon": 2.35221, "battery_pct": 10},
        {"lat": 48.85662, "lon": 2.35222, "battery_pct": 50},
        {"lat": 48.85663, "lon": 2.35223, "battery_pct": None},
        {"lat": 48.88000, "lon": 2.30000, "battery_pct": 80},
    ]
    cells = sorted(grid_cells(items, cell_m=250), key=lambda c: -c["count"])
    assert len(cells) == 2
    big, small = cells
    assert big["count"] == 3
    assert big["avg_battery"] == 30.0
    assert big["critical"] == 1
    assert big["color"] == LEVEL_COLORS["faible"]
    assert abs(big["lat"] - 48.8566) < 0.003 and abs(big["lon"] - 2.3522) < 0.004
    assert small == {**small, "count": 1, "avg_battery": 80.0, "critical": 0}


def test_grid_cells_without_battery():
    cells = grid_cells([{"lat": 48.85, "lon": 2.35, "battery_pct": None}])
    assert cells[0]["avg_battery"] is None
    assert cells[0]["color"] == LEVEL_COLORS["inconnu"]
