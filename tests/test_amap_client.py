import pytest

from src.config import AmapConfig
from src.tools.amap_client import AmapAPIError, AmapClient


def test_amap_dispatch_rejects_unknown_action():
    client = AmapClient(AmapConfig(api_key="test-key"))

    with pytest.raises(ValueError):
        client.dispatch({"action": "unknown", "params": {}})


def test_amap_requires_configured_key():
    client = AmapClient(AmapConfig())

    with pytest.raises(AmapAPIError):
        client.weather(city="440100")


def test_amap_poi_around_dispatches_place_around(monkeypatch):
    client = AmapClient(AmapConfig(api_key="test-key"))
    captured = {}

    def fake_request(path, params):
        captured["path"] = path
        captured["params"] = params
        return {"status": "1", "infocode": "10000", "pois": []}

    monkeypatch.setattr(client, "request", fake_request)

    result = client.dispatch({
        "action": "poi_around",
        "params": {"location": "113.32,23.11", "keywords": "奶茶", "radius": 1500},
    })

    assert result["pois"] == []
    assert captured["path"] == "/v3/place/around"
    assert captured["params"]["location"] == "113.32,23.11"
    assert captured["params"]["keywords"] == "奶茶"
    assert captured["params"]["radius"] == 1500


def test_amap_poi_around_requires_configured_key():
    client = AmapClient(AmapConfig())

    with pytest.raises(AmapAPIError):
        client.poi_around(location="113.32,23.11", keywords="便利店")


def test_amap_driving_prefers_v5_route_api_and_falls_back_to_v3(monkeypatch):
    client = AmapClient(AmapConfig(api_key="test-key"))
    captured = []

    def fake_request(path, params):
        captured.append((path, params))
        if path == "/v5/direction/driving":
            raise AmapAPIError("v5 unavailable")
        return {"status": "1", "infocode": "10000", "route": {"paths": [{"distance": "1200", "duration": "300"}]}}

    monkeypatch.setattr(client, "request", fake_request)

    result = client.driving(origin="113.32,23.11", destination="113.33,23.12", strategy="0")

    assert result["route"]["paths"][0]["distance"] == "1200"
    assert captured[0][0] == "/v5/direction/driving"
    assert captured[0][1]["show_fields"] == "cost,navi,polyline"
    assert captured[1][0] == "/v3/direction/driving"
    assert captured[1][1]["extensions"] == "base"


def test_amap_walking_prefers_v5_route_api(monkeypatch):
    client = AmapClient(AmapConfig(api_key="test-key"))
    captured = {}

    def fake_request(path, params):
        captured["path"] = path
        captured["params"] = params
        return {"status": "1", "infocode": "10000", "route": {"paths": [{"distance": "600", "duration": "480"}]}}

    monkeypatch.setattr(client, "request", fake_request)

    result = client.walking(origin="113.32,23.11", destination="113.33,23.12")

    assert result["route"]["paths"][0]["duration"] == "480"
    assert captured["path"] == "/v5/direction/walking"
    assert captured["params"]["isindoor"] == 0
    assert captured["params"]["show_fields"] == "navi,polyline"
