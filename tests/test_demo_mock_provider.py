from demo_mock import DemoMockProvider


MOJIBAKE_MARKERS = ("é", "è", "å", "æ", "ð", "�")
GUANGZHOU_DISTRICTS = {"tianhe", "yuexiu", "panyu", "haizhu", "baiyun"}
GUANGZHOU_DISTRICT_OPTIONS = GUANGZHOU_DISTRICTS | {"all"}


class FakeRestaurantAmapClient:
    class Config:
        is_configured = True

    config = Config()

    def __init__(self):
        self.calls = []

    def poi_search(self, **kwargs):
        self.calls.append(kwargs)
        assert kwargs["keywords"] == "秘鲁菜"
        return {
            "pois": [
                {
                    "id": "B0PERU001",
                    "name": "安第斯秘鲁餐厅",
                    "type": "餐饮服务;外国餐厅;拉美风味",
                    "address": "天河路测试街 88 号",
                    "location": "113.321900,23.132800",
                    "business_area": "体育西",
                    "opentime_week": "11:30-22:00",
                    "tel": "020-88886666",
                    "biz_ext": {"rating": "4.7", "cost": "168.00"},
                }
            ]
        }


def test_demo_mock_provider_loads_guangzhou_summary_and_searches():
    provider = DemoMockProvider()

    summary = provider.summary()
    pois = provider.search_pois(region="guangzhou", district="tianhe", suitable_for="family")
    restaurants = provider.search_restaurants(
        region="guangzhou",
        district="tianhe",
        party_size=3,
        diet_preferences=["亲子"],
        child_friendly_required=True,
    )

    assert summary["pois"] >= 20
    assert summary["restaurants"] >= 15
    assert summary["map_route_profiles"] >= 20
    assert summary["weather_profiles"] == 5
    assert summary["business_context"]["modeled_city"] == "广州"
    assert "geo.amap_location" in summary["modeled_fields"]

    assert {item["district"] for item in provider.store.pois} == GUANGZHOU_DISTRICTS
    assert {item["district"] for item in provider.store.restaurants} == GUANGZHOU_DISTRICTS
    assert pois[0]["name"] == "广东省博物馆"
    assert pois[0]["geo"]["amap_location"] == "113.326369,23.114763"
    assert pois[0]["search_rank_score"] > pois[-1]["search_rank_score"]

    assert restaurants[0]["name"] in {"广州酒家·粤宴花城", "陶陶居·臻品店(天河城店)"}
    assert restaurants[0]["business_line"] == ["到店餐饮", "餐饮外卖"]
    assert restaurants[0]["geo"]["city"] == "广州"
    assert restaurants[0]["group_buy_deals"][0]["sold_30d"] > 0
    assert restaurants[0]["review_trends"]["last_7_days"]["summary"]


def test_demo_mock_city_sources_default_to_guangzhou_districts():
    provider = DemoMockProvider()

    sources = provider.city_sources()
    guangzhou = sources["sources"][0]

    assert sources["default_source"] == "guangzhou"
    assert guangzhou["source_id"] == "guangzhou"
    assert guangzhou["city_code"] == "440100"
    assert guangzhou["default_district"] == "tianhe"
    assert {item["district"] for item in guangzhou["districts"]} == GUANGZHOU_DISTRICT_OPTIONS
    assert {item["adcode"] for item in guangzhou["districts"]} == {"440100", "440106", "440104", "440113", "440105", "440111"}


def test_demo_mock_all_district_searches_city_scope():
    provider = DemoMockProvider()

    pois = provider.search_pois(region="guangzhou", district="all")
    restaurants = provider.search_restaurants(region="guangzhou", district="all", party_size=2)
    meta = provider.get_region_meta(region="guangzhou", district="all")

    assert {item["district"] for item in pois} == GUANGZHOU_DISTRICTS
    assert {item["district"] for item in restaurants} == GUANGZHOU_DISTRICTS
    assert meta["district"] == "all"
    assert len(meta["districts"]) == len(GUANGZHOU_DISTRICTS)


def test_demo_mock_common_food_requests_have_local_district_coverage():
    provider = DemoMockProvider()
    cases = [
        ("tianhe", "日料"),
        ("tianhe", "轻食"),
        ("panyu", "日料"),
        ("panyu", "拉面"),
        ("yuexiu", "日料"),
        ("baiyun", "日料"),
    ]

    for district, preference in cases:
        restaurants = provider.search_restaurants(
            region="guangzhou",
            district=district,
            party_size=2,
            diet_preferences=[preference],
            scene_type="solo",
        )
        visible_text = "\n".join(
            " ".join(
                str(part or "")
                for part in [
                    item.get("name"),
                    item.get("cuisine"),
                    item.get("sub_cuisine"),
                    *(item.get("tags") or []),
                    *(item.get("dietary_options") or []),
                ]
            )
            for item in restaurants[:3]
        )

        assert visible_text, f"{district} should have candidates for {preference}"
        assert any(alias in visible_text for alias in (preference, "日本料理", "寿司", "居酒屋", "低卡", "沙拉"))


def test_demo_mock_common_activity_requests_have_local_district_coverage():
    provider = DemoMockProvider()
    cases = [
        ("tianhe", "KTV"),
        ("tianhe", "桌游"),
        ("panyu", "桌游"),
        ("panyu", "台球"),
        ("yuexiu", "手作"),
        ("baiyun", "保龄球"),
    ]

    for district, preference in cases:
        pois = provider.search_pois(
            region="guangzhou",
            district=district,
            suitable_for="friends",
            activity_preferences=[preference],
        )
        visible_text = "\n".join(
            " ".join(
                str(part or "")
                for part in [
                    item.get("name"),
                    item.get("category"),
                    item.get("sub_category"),
                    *(item.get("tags") or []),
                ]
            )
            for item in pois[:3]
        )

        assert visible_text, f"{district} should have candidates for {preference}"
        assert preference.lower() in visible_text.lower()


def test_demo_mock_search_tolerates_legacy_external_resources_missing_scene_fields():
    provider = DemoMockProvider()
    provider.store.pois.append(
        {
            "poi_id": "amap_legacy_poi",
            "resource_id": "amap_legacy_poi",
            "region": "guangzhou",
            "district": "panyu",
            "name": "番禺外部活动",
            "category": "科教文化服务;图书馆",
            "address": "番禺测试路",
            "current_available": True,
            "geo": {"amap_location": "113.384000,22.937000"},
        }
    )
    provider.store.restaurants.append(
        {
            "restaurant_id": "amap_legacy_restaurant",
            "resource_id": "amap_legacy_restaurant",
            "region": "guangzhou",
            "district": "panyu",
            "name": "番禺外部餐厅",
            "category": "餐饮服务;中餐厅",
            "address": "番禺测试路",
            "current_available": True,
            "geo": {"amap_location": "113.385000,22.938000"},
        }
    )

    pois = provider.search_pois(region="guangzhou", district="panyu", suitable_for="friends")
    restaurants = provider.search_restaurants(
        region="guangzhou",
        district="panyu",
        party_size=2,
        child_friendly_required=True,
        scene_type="family",
    )

    assert isinstance(pois, list)
    assert isinstance(restaurants, list)


def test_demo_mock_provider_availability_and_booking():
    provider = DemoMockProvider()

    availability = provider.check_availability(resource_id="r_001", resource_type="restaurant", time="17:30", party_size=3)
    booking = provider.reserve_restaurant(restaurant_id="r_001", time="17:30", party_size=3)

    assert availability["available"] is True
    assert availability["resource_name"] == "广州酒家·粤宴花城"
    assert availability["business_status"] == "营业中"
    assert booking["success"] is True
    assert booking["restaurant_name"] == "广州酒家·粤宴花城"
    assert booking["channel"] == "meituan_demo"
    assert booking["merchant_id"] == "mt_gz_rest_001"
    assert booking["deal_hint"][0]["deal_id"] == "deal_r_001_001"


def test_demo_mock_activity_time_auto_aligns_inside_step_window():
    provider = DemoMockProvider()

    availability = provider.check_availability(
        resource_id="a_012",
        resource_type="poi",
        time="14:13",
        party_size=1,
        time_window="14:13-15:43",
    )
    booking = provider.book_activity_ticket(
        poi_id="a_012",
        time="14:13",
        party_size=1,
        time_window="14:13-15:43",
    )

    assert availability["requested_time_available"] is True
    assert availability["resolved_time"] == "14:30"
    assert booking["success"] is True
    assert booking["requested_time"] == "14:13"
    assert booking["resolved_time"] == "14:30"
    assert booking["entry_time"] == "14:30"


def test_demo_mock_booking_updates_remaining_capacity_and_active_orders():
    provider = DemoMockProvider()

    before = provider.check_availability(resource_id="r_001", resource_type="restaurant", time="17:30", party_size=3)
    booking = provider.reserve_restaurant(restaurant_id="r_001", time="17:30", party_size=3)
    after = provider.check_availability(resource_id="r_001", resource_type="restaurant", time="17:30", party_size=3)

    assert before["remaining_capacity"] > after["remaining_capacity"]
    assert before["active_orders"] == 0
    assert after["active_orders"] == 1
    assert booking["remaining_capacity"] == after["remaining_capacity"]
    assert booking["status"] == "confirmed"


def test_demo_mock_full_restaurant_slot_returns_retryable_fallback_slot():
    provider = DemoMockProvider()

    provider.reserve_restaurant(restaurant_id="r_001", time="17:30", party_size=10)
    provider.reserve_restaurant(restaurant_id="r_001", time="17:30", party_size=10)
    failed = provider.reserve_restaurant(restaurant_id="r_001", time="17:30", party_size=2)

    assert failed["success"] is False
    assert failed["status"] == "unavailable"
    assert failed["retryable"] is True
    assert failed["fallback_slot"] == "18:00"
    assert "余量不足" in failed["error"]


def test_demo_mock_search_returns_agent_visible_evidence():
    provider = DemoMockProvider()

    pois = provider.search_pois(
        region="guangzhou",
        district="yuexiu",
        suitable_for="solo",
        activity_preferences=["历史", "室内"],
        budget_level="low",
        max_distance_km=6,
        start_time="14:00",
    )
    restaurants = provider.search_restaurants(
        region="guangzhou",
        district="yuexiu",
        party_size=3,
        diet_preferences=["老字号"],
        child_friendly_required=False,
        budget_level="medium",
        max_distance_km=8,
        start_time="17:30",
        scene_type="family",
    )

    assert pois[0]["name"] in {"陈家祠", "南越王博物院"}
    assert pois[0]["agent_evidence"]["matched_preferences"]
    assert "14:00 可直接锁定" == pois[0]["agent_evidence"]["availability_hint"]
    assert pois[0]["agent_evidence"]["scenario_score"] > 0

    evidence = restaurants[0]["agent_evidence"]
    assert "老字号" in evidence["matched_preferences"]
    assert any("近 7 天" in item for item in evidence["quality_signals"])
    assert any("等位" in item for item in evidence["risk_signals"])
    assert any("团购" in item or "可订座" in item for item in evidence["platform_signals"])


def test_demo_mock_restaurant_search_prioritizes_explicit_food_preference():
    provider = DemoMockProvider()

    cases = [
        ("tianhe", "拉面"),
        ("panyu", "拉面"),
        ("panyu", "日料"),
        ("all", "日料"),
        ("all", "火锅"),
        ("all", "小面"),
        ("all", "烤肉"),
        ("all", "韩餐"),
        ("all", "泰餐"),
        ("all", "西餐"),
        ("all", "素食"),
        ("all", "粤菜"),
        ("all", "茶餐厅"),
        ("all", "川菜"),
        ("all", "湘菜"),
    ]
    aliases = {
        "日料": ("日料", "日本料理", "寿司", "居酒屋", "刺身"),
        "韩餐": ("韩餐", "韩国", "韩式", "韩料"),
        "泰餐": ("泰餐", "泰国", "泰式", "东南亚"),
        "茶餐厅": ("茶餐厅", "港式", "冰室"),
    }

    for district, preference in cases:
        restaurants = provider.search_restaurants(
            region="guangzhou",
            district=district,
            party_size=1,
            diet_preferences=[preference],
            start_time="18:00",
            scene_type="solo",
        )

        top = restaurants[0]
        visible_text = " ".join(
            str(top.get(key) or "")
            for key in ("name", "category", "sub_category", "cuisine", "sub_cuisine")
        )
        visible_text += " " + " ".join(top.get("tags") or [])
        visible_text += " " + " ".join(top.get("dietary_options") or [])
        visible_text += " " + " ".join(top.get("recent_positive_tags") or [])

        assert any(alias in visible_text for alias in aliases.get(preference, (preference,)))
        assert top["search_rank_score"] > restaurants[1]["search_rank_score"]


def test_demo_mock_external_restaurant_search_normalizes_and_caches_amap_results():
    client = FakeRestaurantAmapClient()
    provider = DemoMockProvider(amap_client=client)

    first = provider.search_external_restaurants(
        keywords="秘鲁菜",
        region="guangzhou",
        district="tianhe",
        diet_terms=["秘鲁菜"],
    )
    second = provider.search_external_restaurants(
        keywords="秘鲁菜",
        region="guangzhou",
        district="tianhe",
        diet_terms=["秘鲁菜"],
    )
    restaurants = provider.search_restaurants(
        region="guangzhou",
        district="tianhe",
        party_size=2,
        diet_preferences=["秘鲁菜"],
        start_time="18:00",
        scene_type="friends",
    )

    assert len(client.calls) == 1
    assert second == first
    assert first[0]["restaurant_id"] == "r_amap_B0PERU001"
    assert first[0]["resource_type"] == "restaurant"
    assert first[0]["resource_source"] == "amap_place_text_v1"
    assert first[0]["confirmable"] is False
    assert first[0]["geo"]["amap_location"] == "113.321900,23.132800"
    assert "秘鲁菜" in first[0]["dietary_options"]
    assert restaurants[0]["restaurant_id"] == "r_amap_B0PERU001"


def test_demo_mock_poi_search_prioritizes_explicit_activity_preference():
    provider = DemoMockProvider()

    cases = [
        ("tianhe", "桌游"),
        ("tianhe", "阅读"),
        ("panyu", "咖啡"),
    ]

    for district, preference in cases:
        pois = provider.search_pois(
            region="guangzhou",
            district=district,
            suitable_for="friends" if preference == "桌游" else "solo",
            activity_preferences=[preference],
            start_time="14:00",
        )
        top = pois[0]
        visible_text = " ".join(
            str(top.get(key) or "")
            for key in ("name", "category", "sub_category", "category_v2", "address")
        )
        visible_text += " " + " ".join(top.get("tags") or [])

        assert preference in visible_text or (preference == "阅读" and "书店" in visible_text)
        assert top["search_rank_score"] > pois[1]["search_rank_score"]


def test_demo_mock_estimates_map_routes_from_guangzhou_business_area_network():
    provider = DemoMockProvider()

    route = provider.estimate_route(
        origin="广东省博物馆",
        destination={"restaurant_id": "r_001", "type": "restaurant"},
        region="guangzhou",
        district="tianhe",
        start_time="17:30",
        party_size=3,
    )

    assert route["map_provider"] == "demo_map_v2_guangzhou"
    assert route["confidence"] == "high"
    assert route["destination_name"] == "广州酒家·粤宴花城"
    assert route["recommended_mode"] in {"taxi", "walk", "metro"}
    modes = {option["mode"] for option in route["options"]}
    assert {"taxi", "walk"}.issubset(modes)
    assert sum(1 for option in route["options"] if option["is_recommended"]) == 1
    for option in route["options"]:
        assert option["distance_km"] > 0
        assert option["duration_minutes"] > 0
        assert option["route_summary"]
        assert option["traffic_level"] in {"low", "medium", "high"}


def test_demo_mock_route_summary_does_not_expose_internal_fallback_copy():
    provider = DemoMockProvider()

    assert "高德失败" not in str(provider.map.map_data)
    route = provider.estimate_route(
        origin="广东省博物馆",
        destination={"restaurant_id": "r_001", "type": "restaurant"},
        region="guangzhou",
        district="tianhe",
        start_time="17:30",
        party_size=3,
    )
    visible_text = " ".join(
        [str(route.get("route_summary") or "")]
        + [
            " ".join(str(option.get(key) or "") for key in ("route_summary", "reason"))
            for option in route["options"]
        ]
    )

    assert "高德失败" not in visible_text
    assert "降级路线" not in visible_text
    assert "fallback" not in visible_text.lower()
    assert "demo_map" not in visible_text


class _FakeRouteAmapConfig:
    is_configured = True


class _FakeRouteAmapClient:
    def __init__(self):
        self.config = _FakeRouteAmapConfig()

    def driving(self, origin: str, destination: str, extensions: str = "base", strategy: str | None = None, show_fields: str | None = "cost,navi,polyline") -> dict:
        return {
            "status": "1",
            "infocode": "10000",
            "route": {
                "cost": {"taxi_fee": "28.5"},
                "paths": [{"distance": "3200", "duration": "720"}],
            },
        }

    def walking(self, origin: str, destination: str, isindoor: int = 0, show_fields: str | None = "navi,polyline") -> dict:
        return {
            "status": "1",
            "infocode": "10000",
            "route": {"paths": [{"distance": "3200", "duration": "2640"}]},
        }


def test_demo_mock_amap_route_prefers_real_taxi_fee_when_available():
    provider = DemoMockProvider(amap_client=_FakeRouteAmapClient(), use_amap_routes=True)

    route = provider.estimate_route(
        origin={"poi_id": "a_001", "type": "activity"},
        destination={"restaurant_id": "r_001", "type": "restaurant"},
        region="guangzhou",
        district="tianhe",
        start_time="17:30",
        party_size=3,
    )

    taxi = next(option for option in route["options"] if option["mode"] == "taxi")

    assert route["map_provider"] == "amap_web_service_v1"
    assert taxi["estimated_cost"] == 28.5
    assert "高德失败" not in provider.map._public_route_text("适合作为高德失败时的降级路线。")


def test_demo_mock_weather_api_and_evidence_affect_planning_context():
    provider = DemoMockProvider()

    weather = provider.get_weather_forecast(region="guangzhou", district="baiyun", time="17:30")
    pois = provider.search_pois(
        region="guangzhou",
        district="baiyun",
        suitable_for="family",
        activity_preferences=["户外"],
        start_time="17:30",
        weather_context=weather,
    )
    restaurants = provider.search_restaurants(
        region="guangzhou",
        district="baiyun",
        party_size=3,
        start_time="17:30",
        weather_context=weather,
    )

    assert weather["weather_provider"] == "demo_weather_v1"
    assert weather["risk_level"] in {"medium", "high"}
    assert weather["activity_bias"]["prefer_indoor"] is True
    assert any("室内" in item or "露天步行" in item for item in weather["planning_advice"])

    outdoor_poi = next(item for item in pois if item["poi_id"] == "a_018")
    poi_evidence = outdoor_poi["agent_evidence"]
    assert poi_evidence["weather_fit"]["is_outdoor"] is True
    assert any("天气风险" in item for item in poi_evidence["risk_signals"])
    assert poi_evidence["weather_fit"]["score_adjustment"] < 0

    restaurant_evidence = restaurants[0]["agent_evidence"]
    assert restaurant_evidence["weather_fit"]["is_outdoor"] is False
    assert any("室内" in item for item in restaurant_evidence["quality_signals"])


def test_demo_mock_weather_changes_transport_recommendation():
    provider = DemoMockProvider()

    route = provider.estimate_route(
        origin="白云山",
        destination={"restaurant_id": "r_014", "type": "restaurant"},
        region="guangzhou",
        district="baiyun",
        start_time="17:30",
        party_size=3,
    )

    walk = next(option for option in route["options"] if option["mode"] == "walk")
    assert route["recommended_mode"] != "walk"
    assert "天气" in walk["reason"] or "天气" in walk["route_summary"]


def test_demo_mock_weather_and_queue_pressure_flow_into_route_summary_and_reason():
    provider = DemoMockProvider()

    rainy_context = {
        "risk_level": "high",
        "current": {"condition": "小雨", "precipitation_probability": 0.72},
        "activity_bias": {"avoid_long_walk": True, "prefer_indoor": True},
    }
    provider.reserve_restaurant(restaurant_id="r_001", time="17:30", party_size=2)
    provider.reserve_restaurant(restaurant_id="r_001", time="17:30", party_size=2)

    route = provider.estimate_route(
        origin="广东省博物馆",
        destination={"restaurant_id": "r_001", "type": "restaurant"},
        region="guangzhou",
        district="tianhe",
        start_time="17:30",
        party_size=2,
        weather_context=rainy_context,
    )

    taxi = next(option for option in route["options"] if option["mode"] == "taxi")
    walk = next(option for option in route["options"] if option["mode"] == "walk")

    assert route["recommended_mode"] == "taxi"
    assert "等位" in route["route_summary"]
    assert "等位" in taxi["reason"]
    assert "进场余量" in walk["reason"]


def test_demo_mock_weather_forecast_and_route_weather_adjustment():
    provider = DemoMockProvider()

    forecast = provider.weather_forecast(region="guangzhou", district="baiyun", time="18:00", date="2026-05-16")
    rainy_context = {
        **forecast,
        "risk_level": "medium",
        "current": {**forecast["current"], "condition": "小雨", "precipitation_probability": 0.55},
        "activity_bias": {"avoid_long_walk": True, "prefer_indoor": True},
    }
    route = provider.estimate_route(
        origin="白云山",
        destination={"title": "白云新城亲子室内活动", "type": "activity"},
        region="guangzhou",
        district="baiyun",
        start_time="18:00",
        weather_context=rainy_context,
    )

    assert forecast["weather_provider"] == "demo_weather_v1"
    assert forecast["requested_date"] == "2026-05-16"
    assert forecast["current"]["wind_level"] >= 1
    assert "已参考" in route["route_summary"]
    assert "天气" in route["route_summary"]


def test_demo_mock_availability_reports_nearest_slot_and_pressure():
    provider = DemoMockProvider()

    availability = provider.check_availability(resource_id="a_001", resource_type="poi", time="20:00", party_size=2)

    assert availability["available"] is True
    assert availability["requested_time_available"] is False
    assert availability["nearest_available_slot"] == "16:30"
    assert availability["platform_pressure"] == "low"
    assert "最近可选 16:30" in availability["reason"]


def test_demo_mock_ride_success_returns_stable_random_vehicle_details():
    provider = DemoMockProvider()

    first = provider.book_ride(
        from_location="广东省博物馆",
        to="广州酒家·粤宴花城",
        time="18:00",
        passenger_count=3,
        idempotency_key="p_demo:t_001:book_ride",
        system_time_context={"iso": "2026-05-28T17:10:00+08:00", "time": "17:10"},
    )
    second = provider.book_ride(
        from_location="广东省博物馆",
        to="广州酒家·粤宴花城",
        time="18:00",
        passenger_count=3,
        idempotency_key="p_demo:t_001:book_ride",
    )
    other = provider.book_ride(
        from_location="广东省博物馆",
        to="广州酒家·粤宴花城",
        time="18:00",
        passenger_count=3,
        idempotency_key="p_demo:t_002:book_ride",
    )

    assert first["success"] is True
    assert first["status"] == "confirmed"
    assert first["driver"] != "Demo Driver"
    assert first["vehicle"] != "Demo EV"
    assert first["driver_phone"].startswith("13")
    assert first["license_plate"].startswith("粤A·")
    assert first["reservation_type"] == "scheduled"
    assert first["scheduled_pickup_time"] == "18:00"
    assert first["pickup_time"] == "18:00"
    assert first["booking_created_at"] == "2026-05-28T17:10:00+08:00"
    assert first["pickup_point"] == "广东省博物馆"
    assert "预约车辆" in first["detail"]
    assert "分钟后" not in first["detail"]
    assert "pickup_eta_minutes" not in first
    assert first["license_plate"] == second["license_plate"]
    assert first["driver"] == second["driver"]
    assert (first["license_plate"], first["driver"], first["vehicle"]) != (
        other["license_plate"],
        other["driver"],
        other["vehicle"],
    )


def test_demo_mock_ride_dispatch_failure_returns_fallback_mode_under_bad_weather():
    provider = DemoMockProvider()

    result = provider.book_ride(
        from_location="广东省博物馆",
        to="广州酒家·粤宴花城",
        time="18:00",
        passenger_count=3,
        weather_context={
            "risk_level": "high",
            "current": {"condition": "台风暴雨红色预警", "precipitation_probability": 0.9},
        },
    )

    assert result["success"] is False
    assert result["status"] == "dispatch_failed"
    assert result["fallback_mode"] == "metro"
    assert result["retry_after_minutes"] == 8


def test_demo_mock_ride_succeeds_for_common_thunderstorm_weather():
    provider = DemoMockProvider()

    result = provider.book_ride(
        from_location="万博",
        to="余荫山房",
        time="14:00",
        passenger_count=1,
        weather_context={
            "risk_level": "high",
            "current": {"condition": "雷阵雨", "wind_level": 1},
        },
    )

    assert result["success"] is True
    assert result["status"] == "confirmed"
    assert result["reservation_type"] == "scheduled"


def test_demo_mock_data_has_no_mojibake_markers():
    provider = DemoMockProvider()
    payload = {
        "pois": provider.store.pois,
        "restaurants": provider.store.restaurants,
        "regions": provider.store.regions,
        "users": provider.store.users,
        "availability": provider.store.availability,
        "weather": provider.store.weather,
        "context": provider.business_context(),
    }
    text = str(payload)

    assert not any(marker in text for marker in MOJIBAKE_MARKERS)
    assert "广东省博物馆" in text
    assert "广州酒家·粤宴花城" in text
    assert "广州经典餐厅" in text
def test_resolve_location_anchor_can_cross_district_for_current_intent():
    provider = DemoMockProvider()

    result = provider.resolve_location_anchor(region="guangzhou", district="tianhe", query="中山大学")

    assert result["resource_kind"] == "poi"
    assert result["district"] == "haizhu"
    assert result["resource"]["poi_id"] == "a_hz_050"


class _FakeAmapConfig:
    is_configured = True


class _FakeAmapClient:
    def __init__(self):
        self.config = _FakeAmapConfig()

    def geocode(self, address: str, city: str | None = None) -> dict:
        assert address == "广州歌剧院"
        return {
            "geocodes": [
                {
                    "formatted_address": "广东省广州市天河区珠江新城珠江西路1号广州大剧院",
                    "country": "中国",
                    "province": "广东省",
                    "city": "广州市",
                    "district": "天河区",
                    "citycode": "440100",
                    "adcode": "440106",
                    "location": "113.324879,23.11753",
                }
            ]
        }

    def regeocode(self, location: str, extensions: str = "base") -> dict:
        assert location == "113.324879,23.11753"
        assert extensions == "all"
        return {
            "regeocode": {
                "formatted_address": "广东省广州市天河区珠江新城珠江西路1号广州大剧院",
                "addressComponent": {
                    "district": "天河区",
                    "adcode": "440106",
                    "businessAreas": [{"name": "珠江新城"}],
                },
            }
        }


def test_resolve_location_anchor_returns_standardized_amap_area_context_when_local_resource_missing():
    provider = DemoMockProvider(amap_client=_FakeAmapClient())

    result = provider.resolve_location_anchor(region="guangzhou", district="tianhe", query="广州歌剧院")

    assert result["source"] == "amap_geocode_v1"
    assert result["resource_kind"] == "area"
    assert result["district"] == "tianhe"
    assert result["district_name"] == "天河区"
    assert result["business_area"] == "珠江新城"
    assert result["location"] == "113.324879,23.11753"
    assert result["adcode"] == "440106"
    assert result["city_code"] == "440100"
    assert result["resource"] == {}
