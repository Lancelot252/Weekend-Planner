import json
import sys
from collections import Counter
from pathlib import Path


DATA = Path("demo_mock/data")
EXPECTED_DISTRICTS = {"tianhe", "yuexiu", "panyu", "haizhu", "baiyun"}
MIN_POIS_PER_DISTRICT = 180
MIN_RESTAURANTS_PER_DISTRICT = 75
MIN_FAMILY_POIS_PER_DISTRICT = 12
MIN_CHILD_FRIENDLY_RESTAURANTS_PER_DISTRICT = 8
MIN_POI_SLOT_VARIANTS = 5
MIN_RESTAURANT_SLOT_VARIANTS = 4
MIN_WEATHER_ADVICE_VARIANTS = 4
MOJIBAKE_MARKERS = ("é", "è", "å", "æ", "ð", "�")
COMMON_FOOD_ALIASES = {
    "日料": ("日料", "日本料理", "寿司", "居酒屋", "刺身"),
    "寿司": ("寿司", "日本料理", "日料"),
    "拉面": ("拉面", "日式拉面", "ramen"),
    "火锅": ("火锅", "涮锅", "牛肉火锅"),
    "烧烤": ("烧烤", "烤串", "串烧"),
    "烤肉": ("烤肉", "烧肉", "韩式烤肉"),
    "韩餐": ("韩餐", "韩国料理", "韩式", "韩料"),
    "泰餐": ("泰餐", "泰国菜", "泰式", "东南亚菜", "越南菜"),
    "西餐": ("西餐", "外国餐厅", "牛排", "意式", "披萨"),
    "素食": ("素食", "素菜", "植物基"),
    "粤菜": ("粤菜", "广东菜", "广府菜", "早茶", "点心"),
    "茶餐厅": ("茶餐厅", "港式", "冰室"),
    "川菜": ("川菜", "四川菜", "麻辣", "重口味"),
    "湘菜": ("湘菜", "湖南菜"),
}
COMMON_ACTIVITY_ALIASES = {
    "KTV": ("KTV", "ktv", "K歌", "唱歌"),
    "桌游": ("桌游", "主机游戏", "棋牌"),
    "密室": ("密室", "密室逃脱"),
    "剧本杀": ("剧本杀", "狼人杀", "演绎剧场"),
    "台球": ("台球", "桌球", "billiards"),
    "保龄球": ("保龄球", "bowling"),
    "手作": ("手作", "手工", "陶艺", "DIY", "diy"),
    "电玩城": ("电玩城", "电玩", "街机"),
    "咖啡": ("咖啡", "咖啡馆", "coffee", "cafe"),
    "书店": ("书店", "阅读", "书房", "图书"),
}


def load_json(name: str):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def print_inventory() -> None:
    for filename in [
        "pois.json",
        "restaurants.json",
        "regions.json",
        "availability.json",
        "users.json",
        "meituan_context.json",
        "weather.json",
        "map_routes.json",
    ]:
        data = load_json(filename)
        label = f"{len(data)} entries" if isinstance(data, list) else f"dict with {len(data)} keys"
        print(f"{filename}: {label}")


def assert_business_area_anchor_alignment(pois: list[dict], restaurants: list[dict], map_routes: dict) -> None:
    resource_areas = {
        (item.get("district"), item.get("business_area") or item.get("geo", {}).get("business_area"))
        for item in [*pois, *restaurants]
        if (item.get("business_area") or item.get("geo", {}).get("business_area"))
    }
    anchor_areas = {
        (anchor.get("district"), anchor.get("business_area"))
        for anchor in map_routes.get("anchors", [])
        if anchor.get("district") and anchor.get("business_area")
    }
    assert resource_areas == anchor_areas, f"Uncovered business areas: {resource_areas ^ anchor_areas}"


def assert_district_coverage(pois: list[dict], restaurants: list[dict]) -> None:
    poi_counts = Counter(item["district"] for item in pois)
    restaurant_counts = Counter(item["district"] for item in restaurants)
    family_poi_counts = Counter(item["district"] for item in pois if "family" in item.get("suitable_for", []))
    child_friendly_counts = Counter(item["district"] for item in restaurants if item.get("child_friendly"))

    print(f"POIs by district: {dict(sorted(poi_counts.items()))}")
    print(f"Restaurants by district: {dict(sorted(restaurant_counts.items()))}")

    for district in EXPECTED_DISTRICTS:
        assert poi_counts[district] >= MIN_POIS_PER_DISTRICT, f"Too few POIs in {district}: {poi_counts[district]}"
        assert restaurant_counts[district] >= MIN_RESTAURANTS_PER_DISTRICT, f"Too few restaurants in {district}: {restaurant_counts[district]}"
        assert family_poi_counts[district] >= MIN_FAMILY_POIS_PER_DISTRICT, f"Too few family POIs in {district}: {family_poi_counts[district]}"
        assert child_friendly_counts[district] >= MIN_CHILD_FRIENDLY_RESTAURANTS_PER_DISTRICT, f"Too few child-friendly restaurants in {district}: {child_friendly_counts[district]}"


def assert_slot_diversity(pois: list[dict], restaurants: list[dict], weather: dict) -> None:
    poi_slot_variants = {tuple(item.get("available_slots", [])) for item in pois}
    restaurant_slot_variants = {tuple(item.get("available_times", [])) for item in restaurants}
    weather_advice_variants = {tuple(profile.get("planning_advice", [])) for profile in weather.get("district_profiles", [])}

    print(f"POI slot variants: {len(poi_slot_variants)}")
    print(f"Restaurant slot variants: {len(restaurant_slot_variants)}")
    print(f"Weather advice variants: {len(weather_advice_variants)}")

    assert len(poi_slot_variants) >= MIN_POI_SLOT_VARIANTS, "POI time slots are too templated"
    assert len(restaurant_slot_variants) >= MIN_RESTAURANT_SLOT_VARIANTS, "Restaurant time slots are too templated"
    assert len(weather_advice_variants) >= MIN_WEATHER_ADVICE_VARIANTS, "Weather planning advice is too templated"


def assert_common_resource_request_coverage(pois: list[dict], restaurants: list[dict]) -> None:
    restaurant_text = "\n".join(
        " ".join(
            str(part or "")
            for part in [
                item.get("name"),
                item.get("category"),
                item.get("sub_category"),
                item.get("category_v1"),
                item.get("category_v2"),
                item.get("cuisine"),
                item.get("sub_cuisine"),
                *(item.get("tags") or []),
                *(item.get("dietary_options") or []),
                *(item.get("recent_positive_tags") or []),
            ]
        )
        for item in restaurants
    )
    poi_text = "\n".join(
        " ".join(
            str(part or "")
            for part in [
                item.get("name"),
                item.get("category"),
                item.get("sub_category"),
                item.get("category_v1"),
                item.get("category_v2"),
                *(item.get("tags") or []),
                *(item.get("recent_positive_tags") or []),
            ]
        )
        for item in pois
    )
    for label, aliases in COMMON_FOOD_ALIASES.items():
        assert any(alias in restaurant_text for alias in aliases), f"Missing common cuisine coverage: {label}"
    for label, aliases in COMMON_ACTIVITY_ALIASES.items():
        assert any(alias in poi_text for alias in aliases), f"Missing common activity coverage: {label}"
    print("Common custom food/activity request coverage present!")


def main() -> None:
    print_inventory()

    pois = load_json("pois.json")
    restaurants = load_json("restaurants.json")
    regions = load_json("regions.json")
    availability = load_json("availability.json")
    weather = load_json("weather.json")
    map_routes = load_json("map_routes.json")
    context = load_json("meituan_context.json")

    poi_ids = [item["poi_id"] for item in pois]
    restaurant_ids = [item["restaurant_id"] for item in restaurants]

    assert len(poi_ids) == len(set(poi_ids)), "Duplicate POI IDs"
    assert len(restaurant_ids) == len(set(restaurant_ids)), "Duplicate restaurant IDs"

    poi_districts = {item["district"] for item in pois}
    restaurant_districts = {item["district"] for item in restaurants}
    assert poi_districts == EXPECTED_DISTRICTS, f"Unexpected POI districts: {poi_districts ^ EXPECTED_DISTRICTS}"
    assert restaurant_districts == EXPECTED_DISTRICTS, f"Unexpected restaurant districts: {restaurant_districts ^ EXPECTED_DISTRICTS}"
    assert {item["district"] for item in regions} == EXPECTED_DISTRICTS, "Region coverage mismatch"

    assert all(item["region"] == "guangzhou" for item in pois), "All POIs must use guangzhou region"
    assert all(item["region"] == "guangzhou" for item in restaurants), "All restaurants must use guangzhou region"

    valid_restaurant_ids = set(restaurant_ids)
    for item in pois:
        for nearby_id in item.get("nearby_poi_ids", []):
            assert nearby_id in valid_restaurant_ids, f"Invalid nearby restaurant ref {nearby_id} in {item['poi_id']}"
    print("All nearby_poi_ids references valid!")

    for item in [*pois, *restaurants]:
        geo = item.get("geo") or {}
        location = geo.get("amap_location") or geo.get("location")
        assert geo.get("city") == "广州", f"Missing Guangzhou geo city in {item['name']}"
        assert location and "," in location, f"Missing amap location in {item['name']}"
        lng, lat = [float(part) for part in location.split(",", 1)]
        assert 112.8 <= lng <= 114.0 and 22.6 <= lat <= 23.6, f"Unexpected Guangzhou coordinate in {item['name']}: {location}"
    print("All Guangzhou records include usable AMap coordinates!")

    assert set(availability["pois"].keys()) == set(poi_ids), f"Availability POI mismatch: {set(availability['pois'].keys()) ^ set(poi_ids)}"
    assert set(availability["restaurants"].keys()) == set(restaurant_ids), f"Availability restaurant mismatch: {set(availability['restaurants'].keys()) ^ set(restaurant_ids)}"
    print("Availability data matches all POIs and restaurants!")

    for field in ["public_indicators", "modeled_fields"]:
        assert field in context, f"Missing {field} in meituan_context.json"
    enriched_fields = ["meituan_poi_id", "business_line", "rating_count", "review_trends"]
    assert any(all(field in item for field in enriched_fields) for item in restaurants), "Missing enriched restaurant samples"
    assert any(all(field in item for field in enriched_fields) for item in pois), "Missing enriched POI samples"
    for item in restaurants[:8] + pois[:8]:
        if "review_trends" not in item:
            continue
        trends = item["review_trends"]
        for window in ["last_7_days", "last_30_days", "last_180_days"]:
            assert window in trends, f"Missing review trend window {window} in {item.get('name')}"
            assert "summary" in trends[window], f"Missing review trend summary in {item.get('name')}"
    print(f"Meituan-like modeled fields: {len(context['modeled_fields'])}")

    profiles = weather.get("district_profiles", [])
    assert weather.get("provider") == "demo_weather_v1", "Missing demo weather provider marker"
    assert {profile.get("district") for profile in profiles} == EXPECTED_DISTRICTS, "Weather profiles must cover Guangzhou districts"
    for profile in profiles:
        for slot in profile.get("hourly", []):
            for field in ["time", "condition", "temperature_c", "precipitation_probability", "wind_level"]:
                assert field in slot, f"Missing weather field {field} in {profile.get('district')}"
    print(f"Weather profiles: {len(profiles)}")

    assert map_routes.get("provider") == "demo_map_v2_guangzhou", "Unexpected map provider marker"
    anchors = map_routes.get("anchors", [])
    assert {anchor.get("district") for anchor in anchors} == EXPECTED_DISTRICTS, "Map anchors must cover Guangzhou districts"
    assert all(anchor.get("location") for anchor in anchors), "Map anchors must include fallback coordinates"
    assert_business_area_anchor_alignment(pois, restaurants, map_routes)
    print(f"Map anchors: {len(anchors)}")

    assert_district_coverage(pois, restaurants)
    assert_slot_diversity(pois, restaurants, weather)
    assert_common_resource_request_coverage(pois, restaurants)

    payload_text = json.dumps(
        {
            "pois": pois,
            "restaurants": restaurants,
            "regions": regions,
            "weather": weather,
            "map_routes": map_routes,
        },
        ensure_ascii=False,
    )
    assert not any(marker in payload_text for marker in MOJIBAKE_MARKERS), "Demo data contains mojibake markers"

    print("ALL VALIDATIONS PASSED")
    sys.exit(0)


if __name__ == "__main__":
    main()
