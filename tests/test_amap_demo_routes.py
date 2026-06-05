import pytest

from demo_mock import DemoMockProvider
from src.config import load_config
from src.tools.amap_client import AmapClient


ROUTE_SAMPLES = [
    ("tianhe", "a_001", "r_001"),
    ("yuexiu", "a_006", "r_004"),
    ("haizhu", "a_hz_001", "r_hz_001"),
    ("panyu", "a_010", "r_007"),
    ("baiyun", "a_018", "r_013"),
]


def _location(item: dict) -> str:
    geo = item.get("geo") or {}
    return geo.get("amap_location") or geo.get("location") or ""


def _first_path(payload: dict) -> dict:
    paths = ((payload.get("route") or {}).get("paths") or [])
    return paths[0] if paths else {}


def _path_duration(payload: dict) -> int:
    path = _first_path(payload)
    cost = path.get("cost") if isinstance(path.get("cost"), dict) else {}
    return int(path.get("duration") or cost.get("duration") or 0)


def test_guangzhou_demo_database_samples_can_call_amap_routes():
    config = load_config()
    if not config.amap.is_configured:
        pytest.skip("AMAP key is not configured")
    provider = DemoMockProvider()
    client = AmapClient(config.amap)

    for district, poi_id, restaurant_id in ROUTE_SAMPLES:
        poi = next(item for item in provider.store.pois if item["poi_id"] == poi_id)
        restaurant = next(item for item in provider.store.restaurants if item["restaurant_id"] == restaurant_id)
        assert poi["district"] == district
        assert restaurant["district"] == district
        origin = _location(poi)
        destination = _location(restaurant)
        assert origin and destination

        driving = client.driving(origin=origin, destination=destination, extensions="base")
        walking = client.walking(origin=origin, destination=destination)
        for payload in (driving, walking):
            path = _first_path(payload)
            assert str(payload.get("status")).lower() == "1"
            assert str(payload.get("info")).lower() == "ok"
            assert int(path.get("distance") or 0) > 0
            assert _path_duration(payload) > 0


def test_agent_map_service_prefers_amap_when_client_is_injected():
    config = load_config()
    if not config.amap.is_configured:
        pytest.skip("AMAP key is not configured")
    provider = DemoMockProvider(amap_client=AmapClient(config.amap), use_amap_routes=True)

    route = provider.estimate_route(
        origin={"poi_id": "a_001", "type": "activity"},
        destination={"restaurant_id": "r_001", "type": "restaurant"},
        region="guangzhou",
        district="tianhe",
        start_time="17:30",
        party_size=3,
    )

    assert route["map_provider"] == "amap_web_service_v1"
    assert route["origin_name"] == "广东省博物馆"
    assert route["destination_name"] == "广州酒家·粤宴花城"
    assert {option["mode"] for option in route["options"]} == {"taxi", "walk"}
    assert all(option["distance_km"] > 0 for option in route["options"])
    assert all(option["duration_minutes"] > 0 for option in route["options"])

