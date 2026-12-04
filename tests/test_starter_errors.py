"""Cas d'erreur des clients du starter kit (réseau, JSON invalide, flux absent)."""
import pytest
import requests

from starter.api import dott_api, weather_api


class Resp:
    def __init__(self, payload=None, status_error=None, json_error=False):
        self.payload = payload
        self.status_error = status_error
        self.json_error = json_error

    def raise_for_status(self):
        if self.status_error:
            raise self.status_error

    def json(self):
        if self.json_error:
            raise ValueError("bad json")
        return self.payload


def patch_get(monkeypatch, module, *responses):
    queue = list(responses)

    def fake_get(*args, **kwargs):
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item
    monkeypatch.setattr(module.requests, "get", fake_get)


def test_dott_network_error(monkeypatch):
    patch_get(monkeypatch, dott_api, requests.ConnectionError("down"))
    with pytest.raises(dott_api.GBFSError, match="Impossible"):
        dott_api.discover_feeds()


def test_dott_http_error(monkeypatch):
    patch_get(monkeypatch, dott_api, Resp(status_error=requests.HTTPError("503")))
    with pytest.raises(dott_api.GBFSError):
        dott_api.discover_feeds()


def test_dott_invalid_json(monkeypatch):
    patch_get(monkeypatch, dott_api, Resp(json_error=True))
    with pytest.raises(dott_api.GBFSError, match="JSON"):
        dott_api.discover_feeds()


def test_dott_non_dict_payload(monkeypatch):
    patch_get(monkeypatch, dott_api, Resp(payload=[1, 2]))
    with pytest.raises(dott_api.GBFSError, match="inattendu"):
        dott_api.discover_feeds()


def test_dott_flat_feeds_and_missing_feed(monkeypatch):
    discovery = {"data": {"feeds": [{"name": "system_information", "url": "u"}, {"name": ""}]}}
    patch_get(monkeypatch, dott_api, Resp(payload=discovery))
    with pytest.raises(dott_api.GBFSError, match="introuvable"):
        dott_api.get_feed("free_bike_status")


def test_dott_vehicles_invalid(monkeypatch):
    discovery = {"data": {"en": {"feeds": [{"name": "free_bike_status", "url": "u"}]}}}
    patch_get(monkeypatch, dott_api, Resp(payload=discovery), Resp(payload={"data": {"bikes": {}}}))
    with pytest.raises(dott_api.GBFSError, match="data.bikes"):
        dott_api.get_vehicles()


@pytest.mark.parametrize("func, feed", [
    (dott_api.get_station_information, "station_information"),
    (dott_api.get_station_status, "station_status"),
])
def test_dott_stations(monkeypatch, func, feed):
    discovery = {"data": {"en": {"feeds": [{"name": feed, "url": "u"}]}}}
    stations = {"data": {"stations": [{"station_id": "s1"}]}}
    patch_get(monkeypatch, dott_api, Resp(payload=discovery), Resp(payload=stations))
    assert func() == [{"station_id": "s1"}]
    patch_get(monkeypatch, dott_api, Resp(payload=discovery), Resp(payload={"data": {}}))
    assert func() == []
    patch_get(monkeypatch, dott_api, Resp(payload=discovery),
              Resp(payload={"data": {"stations": "x"}}))
    with pytest.raises(dott_api.GBFSError):
        func()


def test_weather_network_error(monkeypatch):
    patch_get(monkeypatch, weather_api, requests.Timeout("slow"))
    with pytest.raises(weather_api.WeatherAPIError, match="Impossible"):
        weather_api.get_current_weather()


def test_weather_invalid_json(monkeypatch):
    patch_get(monkeypatch, weather_api, Resp(json_error=True))
    with pytest.raises(weather_api.WeatherAPIError, match="JSON"):
        weather_api.get_current_weather()
