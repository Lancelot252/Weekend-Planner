from __future__ import annotations

import math
import re
from typing import Any


ALL_DISTRICT_VALUES = {"", "all", "any", "unlimited", "不限", "不限定", "不限区"}

from .data_store import DemoDataStore
from .mobility import MobilityService
from .weather import WeatherService


class MapService:
    def __init__(self, store: DemoDataStore, availability_service=None, amap_client=None, use_amap_routes: bool = False):
        self.store = store
        self.map_data = store.map_routes or {}
        self.provider = self.map_data.get("provider", "demo_map_v1")
        self.weather = WeatherService(store)
        self.availability_service = availability_service
        self.amap_client = amap_client
        self.use_amap_routes = use_amap_routes
        self._corrected_location_cache: dict[str, str] = {}

    def estimate_route(
        self,
        origin: str | dict[str, Any],
        destination: str | dict[str, Any],
        *,
        region: str,
        district: str,
        start_time: str | None = None,
        party_size: int = 1,
        weather_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        origin_place = self._resolve_place(origin, region=region, district=district, prefer_kind=None)
        destination_place = self._resolve_place(destination, region=region, district=district, prefer_kind=self._preferred_kind(destination))
        route = self._area_route(origin_place["business_area"], destination_place["business_area"])
        distance_km = self._route_distance_km(origin_place, destination_place, route)
        traffic_level = route.get("traffic_level") or self._max_traffic(origin_place, destination_place)
        weather_context = weather_context or self.weather.get_forecast(region, district, start_time)
        availability_context = self._destination_availability_context(destination_place, start_time, party_size, weather_context)
        confidence = "high" if destination_place.get("resource_id") and origin_place.get("confidence") != "default_area" else "medium"
        if destination_place.get("confidence") == "default_area":
            confidence = "medium"
        amap_route = self._amap_route(origin_place, destination_place, start_time, party_size, weather_context, availability_context)
        if amap_route:
            return amap_route | {
                "confidence": confidence,
                "origin_name": origin_place["name"],
                "destination_name": destination_place["name"],
                "origin_location": origin_place.get("location"),
                "destination_location": destination_place.get("location"),
                "city": region or district,
            }
        options = self._mode_options(
            distance_km=distance_km,
            route=route,
            origin_place=origin_place,
            destination_place=destination_place,
            traffic_level=traffic_level,
            start_time=start_time,
            party_size=party_size,
            weather_context=weather_context,
            availability_context=availability_context,
        )
        recommended_mode = self._choose_recommended_mode(options, route, destination_place, weather_context, availability_context)
        for option in options:
            option["is_recommended"] = option["mode"] == recommended_mode
            option["reason"] = self._mode_reason(option, recommended_mode, distance_km, traffic_level, weather_context, availability_context)
        recommended_option = next((option for option in options if option["mode"] == recommended_mode), options[0] if options else None)

        return {
            "recommended_mode": recommended_mode,
            "options": options,
            "map_provider": self.provider,
            "confidence": confidence,
            "origin_name": origin_place["name"],
            "destination_name": destination_place["name"],
            "origin_location": origin_place.get("location"),
            "destination_location": destination_place.get("location"),
            "city": region or district,
            "route_summary": recommended_option["route_summary"] if recommended_option else "",
        }

    def _resolve_place(self, value: str | dict[str, Any], *, region: str, district: str, prefer_kind: str | None) -> dict[str, Any]:
        payload = value if isinstance(value, dict) else {"name": str(value or "")}
        resource = self._resource_from_payload(payload, region, district, prefer_kind)
        if resource:
            return self._place_from_resource(resource)

        if payload.get("location"):
            text = self._text_from_payload(payload)
            return {
                "name": text or payload.get("title") or "目的地",
                "kind": prefer_kind or "poi",
                "resource_id": payload.get("resource_id") or payload.get("poi_id") or payload.get("restaurant_id"),
                "business_area": payload.get("business_area") or self._default_area(region, district),
                "district": district,
                "distance_m": 0,
                "traffic_level": "medium",
                "confidence": "external_location",
                "location": payload.get("location"),
            }

        text = self._text_from_payload(payload)
        area = self._area_from_text(text, region, district)
        if area:
            return {
                "name": self._display_place_name(text, area),
                "kind": "area",
                "business_area": area,
                "district": district,
                "distance_m": 0,
                "traffic_level": self._area_traffic(area, region, district),
                "confidence": "area",
                "location": self._area_location(area, region, district),
            }

        default_area = self._default_area(region, district)
        return {
            "name": self._display_place_name(text, default_area),
            "kind": "area",
            "business_area": default_area,
            "district": district,
            "distance_m": 0,
            "traffic_level": self._area_traffic(default_area, region, district),
            "confidence": "default_area",
            "location": self._area_location(default_area, region, district),
        }

    def _resource_from_payload(self, payload: dict[str, Any], region: str, district: str, prefer_kind: str | None) -> dict[str, Any] | None:
        poi_id = payload.get("poi_id") or payload.get("resource_id") if payload.get("resource_type") == "poi" else payload.get("poi_id")
        restaurant_id = payload.get("restaurant_id") or payload.get("resource_id") if payload.get("resource_type") == "restaurant" else payload.get("restaurant_id")
        if poi_id:
            resource = next((item for item in self.store.pois if item.get("poi_id") == poi_id), None)
            if resource:
                return resource
        if restaurant_id:
            resource = next((item for item in self.store.restaurants if item.get("restaurant_id") == restaurant_id), None)
            if resource:
                return resource

        text = self._text_from_payload(payload)
        if not text:
            return None
        candidates = []
        pools = []
        if prefer_kind == "restaurant":
            pools = [("restaurant", self.store.restaurants), ("poi", self.store.pois)]
        elif prefer_kind == "poi":
            pools = [("poi", self.store.pois), ("restaurant", self.store.restaurants)]
        else:
            pools = [("poi", self.store.pois), ("restaurant", self.store.restaurants)]
        for kind, pool in pools:
            for item in pool:
                if item.get("region") != region or (not self._is_all_district(district) and item.get("district") != district):
                    continue
                score = self._text_match_score(text, item, kind)
                if score > 0:
                    candidates.append((score, item))
        if not candidates:
            return None
        return sorted(candidates, key=lambda pair: pair[0], reverse=True)[0][1]

    def _place_from_resource(self, item: dict[str, Any]) -> dict[str, Any]:
        geo = item.get("geo") or {}
        location = self._corrected_resource_location(item) or geo.get("amap_location") or geo.get("location")
        return {
            "name": item.get("name") or item.get("title") or item.get("address") or "目的地",
            "kind": "restaurant" if item.get("restaurant_id") else "poi",
            "resource_id": item.get("restaurant_id") or item.get("poi_id"),
            "business_area": geo.get("business_area") or item.get("business_area") or self._default_area(item.get("region"), item.get("district")),
            "district": item.get("district") or geo.get("district"),
            "distance_m": int(geo.get("distance_m") or 0),
            "traffic_level": item.get("crowd_level") or "medium",
            "confidence": "resource",
            "location": location,
        }

    def _corrected_resource_location(self, item: dict[str, Any]) -> str:
        geo = item.get("geo") or {}
        if geo.get("amap_source") != "estimated_from_area":
            return ""
        if not self.amap_client or not getattr(self.amap_client.config, "is_configured", False):
            return ""
        key = str(item.get("restaurant_id") or item.get("poi_id") or item.get("name") or "")
        if key in self._corrected_location_cache:
            return self._corrected_location_cache[key]
        query = str(item.get("name") or item.get("title") or "").strip()
        if not query:
            return ""
        try:
            payload = self.amap_client.poi_search(
                keywords=query,
                city=self._amap_city_for_resource(item),
                offset=5,
                extensions="base",
            )
        except Exception:
            return ""
        local_address = str(item.get("address") or "").strip()
        local_text = self._normalize_match_text(" ".join([query, local_address]))
        local_location = str(geo.get("amap_location") or geo.get("location") or item.get("location") or "").strip()
        best_location = ""
        best_score = 0.0
        for poi in payload.get("pois") or []:
            location = str(poi.get("location") or "").strip()
            if not location:
                continue
            candidate_text = self._normalize_match_text(" ".join([str(poi.get("name") or ""), str(poi.get("address") or "")]))
            score = self._text_overlap_score(local_text, candidate_text)
            if score > best_score and self._is_reliable_corrected_location(item, poi, location, local_address, local_location):
                best_score = score
                best_location = location
        if best_location and best_score >= 0.35:
            self._corrected_location_cache[key] = best_location
            return best_location
        return ""

    def _amap_city_for_resource(self, item: dict[str, Any]) -> str:
        geo = item.get("geo") or {}
        city = str(geo.get("city") or item.get("region") or "").strip().lower()
        if city in {"guangzhou", "广州", "éªžåž®çªž", "骞垮窞"}:
            return "440100"
        return city or "440100"

    def _normalize_match_text(self, value: str) -> str:
        return re.sub(r"[\s\W_]+", "", str(value or "").lower())

    def _text_overlap_score(self, left: str, right: str) -> float:
        if not left or not right:
            return 0.0
        if left in right or right in left:
            return 1.0
        left_chars = set(left)
        right_chars = set(right)
        return len(left_chars & right_chars) / max(1, len(left_chars | right_chars))

    def _is_reliable_corrected_location(
        self,
        item: dict[str, Any],
        poi: dict[str, Any],
        candidate_location: str,
        local_address: str,
        local_location: str,
    ) -> bool:
        query = self._normalize_match_text(str(item.get("name") or item.get("title") or ""))
        candidate_name = self._normalize_match_text(str(poi.get("name") or ""))
        if query and query not in candidate_name and candidate_name not in query:
            return False
        local_address_text = self._normalize_match_text(local_address)
        candidate_address_text = self._normalize_match_text(str(poi.get("address") or ""))
        address_score = self._text_overlap_score(local_address_text, candidate_address_text)
        distance_m = self._distance_between_locations_m(local_location, candidate_location)
        if local_address_text and address_score >= 0.35:
            return True
        if distance_m is not None and distance_m <= 1500:
            return True
        return not local_address_text and distance_m is None

    def _distance_between_locations_m(self, left: str | None, right: str | None) -> int | None:
        left_point = self._parse_lng_lat(left)
        right_point = self._parse_lng_lat(right)
        if not left_point or not right_point:
            return None
        lng1, lat1 = left_point
        lng2, lat2 = right_point
        radius_m = 6371000
        phi1 = math.radians(lat1)
        phi2 = math.radians(lat2)
        delta_phi = math.radians(lat2 - lat1)
        delta_lng = math.radians(lng2 - lng1)
        a = math.sin(delta_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lng / 2) ** 2
        return int(round(radius_m * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))))

    def _parse_lng_lat(self, value: str | None) -> tuple[float, float] | None:
        parts = str(value or "").split(",", 1)
        if len(parts) != 2:
            return None
        try:
            lng = float(parts[0])
            lat = float(parts[1])
        except ValueError:
            return None
        return (lng, lat)

    def _preferred_kind(self, value: str | dict[str, Any]) -> str | None:
        if isinstance(value, dict):
            if value.get("restaurant_id") or value.get("type") == "restaurant":
                return "restaurant"
            if value.get("poi_id") or value.get("type") == "activity":
                return "poi"
            text = self._text_from_payload(value)
        else:
            text = str(value or "")
        if any(token in text for token in ("餐", "饭", "菜", "轻食", "咖啡", "晚餐")):
            return "restaurant"
        return "poi"

    def _text_from_payload(self, payload: dict[str, Any]) -> str:
        parts = [payload.get("name"), payload.get("title"), payload.get("location"), payload.get("address"), payload.get("detail")]
        unique_parts = []
        for part in parts:
            text = str(part or "").strip()
            if text and text not in unique_parts:
                unique_parts.append(text)
        return " ".join(unique_parts).strip()

    def _display_place_name(self, text: str, area: str) -> str:
        value = str(text or "").strip()
        lowered = value.lower()
        aliases = {
            "tianhe": "天河",
            "guangzhou tianhe": "天河",
            "yuexiu": "越秀",
            "guangzhou yuexiu": "越秀",
            "panyu": "番禺",
            "guangzhou panyu": "番禺",
            "haizhu": "海珠",
            "guangzhou haizhu": "海珠",
            "baiyun": "白云",
            "guangzhou baiyun": "白云",
            "tianhe": "天河",
            "guangzhou tianhe": "天河",
            "yuexiu": "越秀",
            "guangzhou yuexiu": "越秀",
            "haizhu": "海珠",
            "guangzhou haizhu": "海珠",
        }
        return aliases.get(lowered, value or area)

    def _text_match_score(self, text: str, item: dict[str, Any], kind: str) -> int:
        normalized_text = text.lower()
        fields = [
            item.get("name"),
            item.get("category"),
            item.get("sub_category"),
            item.get("cuisine"),
            item.get("sub_cuisine"),
            item.get("business_area"),
            *(item.get("tags") or []),
            *(item.get("dietary_options") or []),
        ]
        haystack = " ".join(str(field) for field in fields if field).lower()
        score = 0
        name = str(item.get("name") or "").lower()
        if name and (name in normalized_text or normalized_text in name):
            score += 100
        for token in self._keywords(normalized_text):
            if token in haystack:
                score += 12
        if kind == "restaurant" and any(token in normalized_text for token in ("晚餐", "餐", "饭", "菜", "轻食")):
            score += 18
        if kind == "poi" and any(token in normalized_text for token in ("乐园", "书店", "展", "公园", "科学", "亲子")):
            score += 18
        return score

    def _keywords(self, text: str) -> list[str]:
        dictionary = [
            "亲子", "儿童", "室内", "乐园", "书店", "科学", "展览", "艺术", "公园", "散步",
            "清淡", "轻食", "低脂", "粤菜", "日料", "咖啡", "安静", "晚餐", "聚会", "拍照",
        ]
        found = [word for word in dictionary if word in text]
        found.extend(re.findall(r"[a-z0-9_]+", text))
        return found

    def _area_from_text(self, text: str, region: str, district: str) -> str | None:
        lowered = str(text or "").lower()
        for anchor in self.map_data.get("anchors", []):
            if anchor.get("region") != region or (not self._is_all_district(district) and anchor.get("district") != district):
                continue
            if anchor.get("business_area") in text:
                return anchor["business_area"]
            for alias in anchor.get("aliases", []):
                if str(alias).lower() in lowered:
                    return anchor["business_area"]
        return None

    def _default_area(self, region: str | None, district: str | None) -> str:
        for anchor in self.map_data.get("anchors", []):
            if (not region or anchor.get("region") == region) and (
                not district or self._is_all_district(district) or anchor.get("district") == district
            ):
                return anchor["business_area"]
        return "中关村"

    def _area_traffic(self, area: str, region: str | None, district: str | None) -> str:
        for anchor in self.map_data.get("anchors", []):
            if anchor.get("business_area") == area and (not region or anchor.get("region") == region) and (
                not district or self._is_all_district(district) or anchor.get("district") == district
            ):
                return anchor.get("traffic_level") or "medium"
        return "medium"

    def _area_location(self, area: str, region: str | None, district: str | None) -> str | None:
        for anchor in self.map_data.get("anchors", []):
            if anchor.get("business_area") == area and (not region or anchor.get("region") == region) and (
                not district or self._is_all_district(district) or anchor.get("district") == district
            ):
                return anchor.get("location")
        return None

    def _is_all_district(self, district: str | None) -> bool:
        return str(district or "").strip().lower() in ALL_DISTRICT_VALUES

    def _area_route(self, origin_area: str, destination_area: str) -> dict[str, Any]:
        if origin_area == destination_area:
            return {
                "from": origin_area,
                "to": destination_area,
                "distance_km": 0.0,
                "traffic_level": "low",
                "recommended_mode": "walk",
                "summary": f"{origin_area}商圈内短距离接驳，优先步行或短途打车。",
                "metro_summary": "同商圈不建议地铁绕行。",
            }
        for route in self.map_data.get("area_routes", []):
            if {route.get("from"), route.get("to")} == {origin_area, destination_area}:
                return route
        return {
            "from": origin_area,
            "to": destination_area,
            "distance_km": 4.0,
            "traffic_level": "medium",
            "recommended_mode": "taxi",
            "summary": f"{origin_area}到{destination_area}跨商圈出行，按区域路网估算。",
            "metro_summary": "可地铁接驳，时间较稳定。",
        }

    def _route_distance_km(self, origin: dict[str, Any], destination: dict[str, Any], route: dict[str, Any]) -> float:
        if origin["business_area"] == destination["business_area"]:
            if origin.get("resource_id") and destination.get("resource_id"):
                meters = abs(int(destination.get("distance_m") or 0) - int(origin.get("distance_m") or 0)) + 650
            elif destination.get("resource_id"):
                meters = int(destination.get("distance_m") or 0)
            elif origin.get("resource_id"):
                meters = int(origin.get("distance_m") or 0)
            else:
                meters = 900
            return round(max(0.45, meters / 1000), 1)
        local_offset_km = (int(origin.get("distance_m") or 0) + int(destination.get("distance_m") or 0)) / 1000 * 0.18
        return round(max(1.0, float(route.get("distance_km") or 0) + local_offset_km), 1)

    def _recommended_mode(self, distance_km: float, route: dict[str, Any], destination: dict[str, Any]) -> str:
        if distance_km <= 1.2:
            return "walk"
        if distance_km >= 4.0 and route.get("recommended_mode") == "metro":
            return "metro"
        if destination.get("kind") == "restaurant" and distance_km <= 2.0:
            return "walk"
        return route.get("recommended_mode") or "taxi"

    def _mode_options(
        self,
        *,
        distance_km: float,
        route: dict[str, Any],
        origin_place: dict[str, Any],
        destination_place: dict[str, Any],
        traffic_level: str,
        start_time: str | None,
        party_size: int,
        weather_context: dict[str, Any],
        availability_context: dict[str, Any],
    ) -> list[dict[str, Any]]:
        modes = ["taxi", "walk"]
        if "metro" in (self.map_data.get("mode_profiles") or {}) and (
            distance_km >= 2.5 or route.get("recommended_mode") == "metro" or route.get("metro_summary")
        ):
            modes.append("metro")

        options = []
        for mode in modes:
            mode_traffic = "low" if mode in {"walk", "metro"} else traffic_level
            options.append(
                {
                    "mode": mode,
                    "duration_minutes": self._duration_minutes(mode, distance_km, mode_traffic, start_time, weather_context, availability_context),
                    "distance_km": distance_km,
                    "estimated_cost": self._estimated_cost(mode, distance_km, party_size),
                    "route_summary": self._route_summary(mode, route, origin_place, destination_place, mode_traffic, start_time, weather_context, availability_context),
                    "traffic_level": mode_traffic,
                    "is_recommended": False,
                    "reason": "",
                }
            )
        return options

    def _amap_route(
        self,
        origin_place: dict[str, Any],
        destination_place: dict[str, Any],
        start_time: str | None,
        party_size: int,
        weather_context: dict[str, Any],
        availability_context: dict[str, Any],
    ) -> dict[str, Any] | None:
        if not self.use_amap_routes or not self.amap_client or not getattr(self.amap_client.config, "is_configured", False):
            return None
        origin = origin_place.get("location")
        destination = destination_place.get("location")
        if not origin or not destination:
            return None
        try:
            driving = self.amap_client.driving(origin=origin, destination=destination, extensions="base")
            walking = self.amap_client.walking(origin=origin, destination=destination)
        except Exception:
            return None
        options = []
        driving_option = self._amap_option(
            "taxi",
            driving,
            origin_place,
            destination_place,
            start_time,
            party_size,
            weather_context,
            availability_context,
        )
        walking_option = self._amap_option(
            "walk",
            walking,
            origin_place,
            destination_place,
            start_time,
            party_size,
            weather_context,
            availability_context,
        )
        for option in (driving_option, walking_option):
            if option:
                options.append(option)
        if not options:
            return None
        recommended_mode = self._choose_recommended_mode(options, {}, destination_place, weather_context, availability_context)
        for option in options:
            option["is_recommended"] = option["mode"] == recommended_mode
            option["reason"] = self._mode_reason(option, recommended_mode, option["distance_km"], option.get("traffic_level") or "medium", weather_context, availability_context)
        recommended = next((option for option in options if option["is_recommended"]), options[0])
        return {
            "recommended_mode": recommended_mode,
            "options": options,
            "map_provider": "amap_web_service_v1",
            "route_summary": recommended["route_summary"],
        }

    def _amap_option(
        self,
        mode: str,
        payload: dict[str, Any],
        origin: dict[str, Any],
        destination: dict[str, Any],
        start_time: str | None,
        party_size: int,
        weather_context: dict[str, Any],
        availability_context: dict[str, Any],
    ) -> dict[str, Any] | None:
        path = self._first_amap_path(payload)
        if not path:
            return None
        try:
            distance_km = round(float(path.get("distance") or 0) / 1000, 1)
            duration_minutes = max(1, int(math.ceil(self._amap_duration_seconds(path) / 60)))
        except (TypeError, ValueError):
            return None
        traffic_level = "low" if mode == "walk" else self._amap_traffic_level(duration_minutes, distance_km, start_time)
        estimated_cost = self._estimated_cost(mode, distance_km, party_size)
        if mode == "taxi":
            estimated_cost = self._amap_taxi_fee(payload, estimated_cost)
        return {
            "mode": mode,
            "duration_minutes": duration_minutes,
            "distance_km": distance_km,
            "estimated_cost": estimated_cost,
            "route_summary": self._amap_route_summary(mode, origin, destination, traffic_level, weather_context, availability_context),
            "route_points": self._amap_route_points(path),
            "traffic_level": traffic_level,
            "is_recommended": False,
            "reason": "",
        }

    def _first_amap_path(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        route = payload.get("route") or {}
        paths = route.get("paths") or []
        return paths[0] if paths and isinstance(paths[0], dict) else None

    def _amap_route_points(self, path: dict[str, Any]) -> list[str]:
        points: list[str] = []
        raw_polyline = str(path.get("polyline") or "").strip()
        if raw_polyline:
            points.extend(point for point in raw_polyline.split(";") if point)
        for step in path.get("steps") or []:
            if not isinstance(step, dict):
                continue
            polyline = str(step.get("polyline") or "").strip()
            if polyline:
                points.extend(point for point in polyline.split(";") if point)
        deduped: list[str] = []
        for point in points:
            if point and (not deduped or deduped[-1] != point):
                deduped.append(point)
        return deduped

    def _amap_duration_seconds(self, path: dict[str, Any]) -> float:
        cost = path.get("cost") if isinstance(path.get("cost"), dict) else {}
        raw_duration = path.get("duration") or cost.get("duration") or 0
        return float(raw_duration)

    def _amap_taxi_fee(self, payload: dict[str, Any], fallback_cost: float) -> float:
        route = payload.get("route") or {}
        cost = route.get("cost") if isinstance(route.get("cost"), dict) else {}
        raw_fee = cost.get("taxi_fee") or route.get("taxi_fee") or route.get("price")
        try:
            fee = float(raw_fee)
        except (TypeError, ValueError):
            return fallback_cost
        return round(max(0.0, fee), 1)

    def _amap_traffic_level(self, duration_minutes: int, distance_km: float, start_time: str | None) -> str:
        if distance_km <= 0:
            return "low"
        minutes_per_km = duration_minutes / max(distance_km, 0.1)
        if minutes_per_km >= 5.5 or self._peak_multiplier(start_time) > 1.0:
            return "high"
        if minutes_per_km >= 3.6:
            return "medium"
        return "low"

    def _amap_route_summary(
        self,
        mode: str,
        origin: dict[str, Any],
        destination: dict[str, Any],
        traffic_level: str,
        weather_context: dict[str, Any],
        availability_context: dict[str, Any],
    ) -> str:
        traffic_labels = {"low": "路况顺畅", "medium": "车流适中", "high": "拥堵较高"}
        mode_label = "驾车" if mode == "taxi" else "步行"
        weather_note = self._weather_note(weather_context)
        availability_note = self._availability_note(availability_context)
        return self._public_route_text(
            f"{origin['name']} → {destination['name']}：按{mode_label}路线规划生成。{traffic_labels.get(traffic_level, traffic_level)}。{weather_note}{availability_note}"
        )

    def _choose_recommended_mode(
        self,
        options: list[dict[str, Any]],
        route: dict[str, Any],
        destination: dict[str, Any],
        weather_context: dict[str, Any],
        availability_context: dict[str, Any],
    ) -> str:
        preferred = self._recommended_mode(float(options[0]["distance_km"]), route, destination) if options else "taxi"
        scores = []
        for option in options:
            score = float(option["duration_minutes"])
            mode = option["mode"]
            if mode == "taxi":
                score += float(option.get("estimated_cost") or 0) * 0.18
                if MobilityService.dispatch_blocked(weather_context):
                    score += 45
                if option.get("traffic_level") == "high":
                    score += 8
                elif option.get("traffic_level") == "medium":
                    score += 3
            elif mode == "walk":
                if self._avoid_long_walk(weather_context):
                    score += 18
                if option["duration_minutes"] > 35:
                    score += 26
                elif option["duration_minutes"] > 22:
                    score += 12
                score += self._arrival_pressure_penalty(mode, availability_context)
                if destination.get("kind") == "restaurant" and option["distance_km"] <= 1.8:
                    score -= 8
            elif mode == "metro":
                score += 5 + self._arrival_pressure_penalty(mode, availability_context)
            elif mode == "taxi":
                score += self._arrival_pressure_penalty(mode, availability_context)
            if mode == preferred:
                score -= 6
            scores.append((score, mode))
        return sorted(scores, key=lambda item: item[0])[0][1] if scores else preferred

    def _mode_reason(
        self,
        option: dict[str, Any],
        recommended_mode: str,
        distance_km: float,
        traffic_level: str,
        weather_context: dict[str, Any],
        availability_context: dict[str, Any],
    ) -> str:
        mode = option["mode"]
        weather_note = self._weather_note(weather_context)
        availability_note = self._availability_reason(availability_context, mode)
        if mode == recommended_mode:
            if mode == "taxi":
                return f"耗时更短，适合控制行程节奏。{weather_note}{availability_note}"
            if mode == "walk":
                return f"距离可步行，零成本且不受拥堵影响。{availability_note}".strip()
            if mode == "metro":
                return f"跨商圈时间更稳定，适合避开地面拥堵。{weather_note}{availability_note}"
        if mode == "taxi":
            if MobilityService.dispatch_blocked(weather_context):
                return f"极端天气预警下派单不稳定，建议优先使用公共交通。{availability_note}"
            base = "更省体力，但费用和拥堵波动更高。" if traffic_level != "low" else "更省体力，但会增加交通费用。"
            return f"{base}{availability_note}"
        if mode == "walk":
            if self._avoid_long_walk(weather_context):
                return f"当前天气不适合长时间露天步行。{availability_note}"
            base = "零成本，但耗时较长，会压缩后续活动时间。" if distance_km > 1.8 else "零成本，可作为轻松接驳备选。"
            return f"{base}{availability_note}"
        if mode == "metro":
            return f"费用较低且稳定，但需要接驳和换乘时间。{availability_note}"
        return "可作为备用交通方式。"

    def _duration_minutes(
        self,
        mode: str,
        distance_km: float,
        traffic_level: str,
        start_time: str | None,
        weather_context: dict[str, Any],
        availability_context: dict[str, Any],
    ) -> int:
        profile = self.map_data.get("mode_profiles", {}).get(mode) or {}
        speed = float(profile.get("speed_kmh") or 20)
        base = float(profile.get("base_minutes") or 0)
        traffic_multiplier = float((profile.get("traffic_multiplier") or {}).get(traffic_level, 1.0))
        if mode == "taxi":
            traffic_multiplier *= self._peak_multiplier(start_time)
        if mode == "walk" and self._avoid_long_walk(weather_context):
            traffic_multiplier *= 1.12
        minutes = base + (distance_km / speed) * 60 * traffic_multiplier + self._arrival_buffer_minutes(mode, availability_context)
        return max(3, int(math.ceil(minutes)))

    def _estimated_cost(self, mode: str, distance_km: float, party_size: int) -> float:
        profile = self.map_data.get("mode_profiles", {}).get(mode) or {}
        if mode == "walk":
            return 0
        if mode == "metro":
            return float(profile.get("cost_base") or 4) * max(1, int(party_size or 1))
        base = float(profile.get("cost_base") or 14)
        per_km = float(profile.get("cost_per_km") or 2.8)
        return round(base + distance_km * per_km, 1)

    def _peak_multiplier(self, start_time: str | None) -> float:
        if not start_time or ":" not in start_time:
            return 1.0
        value = start_time.split("-", 1)[0]
        for window in self.map_data.get("peak_windows", []):
            if window["start"] <= value <= window["end"]:
                return float(window.get("taxi_multiplier") or 1.0)
        return 1.0

    def _route_summary(
        self,
        mode: str,
        route: dict[str, Any],
        origin: dict[str, Any],
        destination: dict[str, Any],
        traffic_level: str,
        start_time: str | None,
        weather_context: dict[str, Any],
        availability_context: dict[str, Any],
    ) -> str:
        traffic_labels = {"low": "路况顺畅", "medium": "车流适中", "high": "拥堵较高"}
        if mode == "metro":
            base = route.get("metro_summary") or route.get("summary") or "地铁路线时间较稳定。"
        elif mode == "walk":
            base = f"{origin['business_area']}商圈内步行接驳，避开等车和停车不确定性。"
        else:
            base = route.get("summary") or "按模拟路网估算打车路线。"
        base = self._public_route_text(base)
        peak_note = ""
        if mode == "taxi" and self._peak_multiplier(start_time) > 1.0:
            peak_note = " 已计入高峰期地面交通缓冲。"
        weather_note = self._weather_note(weather_context) if mode in {"walk", "taxi", "metro"} else ""
        availability_note = self._availability_note(availability_context)
        return self._public_route_text(
            f"{origin['name']} → {destination['name']}：{base} {traffic_labels.get(traffic_level, traffic_level)}。{peak_note}{weather_note}{availability_note}"
        )

    def _public_route_text(self, value: str) -> str:
        text = str(value or "")
        replacements = {
            "适合作为高德失败时的降级路线": "适合作为时间预估参考",
            "高德失败时的降级路线": "本地路网估算路线",
            "高德失败": "",
            "降级路线": "参考路线",
            "fallback": "",
        }
        for source, target in replacements.items():
            text = re.sub(re.escape(source), target, text, flags=re.IGNORECASE)
        text = re.sub(r"demo_map_v\d+", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s+([。，；：、])", r"\1", text)
        text = re.sub(r"\s{2,}", " ", text)
        return text.strip()

    def _avoid_long_walk(self, weather_context: dict[str, Any]) -> bool:
        return bool((weather_context.get("activity_bias") or {}).get("avoid_long_walk"))

    def _weather_note(self, weather_context: dict[str, Any]) -> str:
        current = weather_context.get("current") or {}
        condition = current.get("condition")
        if self._avoid_long_walk(weather_context) and condition:
            return f" 已参考{condition}天气，减少露天步行。"
        return ""

    def _destination_availability_context(
        self,
        destination_place: dict[str, Any],
        start_time: str | None,
        party_size: int,
        weather_context: dict[str, Any],
    ) -> dict[str, Any]:
        if not self.availability_service or not destination_place.get("resource_id") or not start_time:
            return {}
        resource_type = "restaurant" if destination_place.get("kind") == "restaurant" else "poi"
        try:
            payload = self.availability_service.check_availability(
                resource_id=str(destination_place.get("resource_id") or ""),
                resource_type=resource_type,
                time=start_time,
                party_size=party_size,
                weather_context=weather_context,
            )
        except Exception:
            return {}
        return {
            "queue_minutes": int(payload.get("queue_minutes") or 0),
            "platform_pressure": str(payload.get("platform_pressure") or "low"),
            "requested_time_available": bool(payload.get("requested_time_available")),
            "nearest_available_slot": payload.get("nearest_available_slot"),
            "active_orders": int(payload.get("active_orders") or 0),
            "remaining_capacity": int(payload.get("remaining_capacity") or 0),
        }

    def _arrival_buffer_minutes(self, mode: str, availability_context: dict[str, Any]) -> int:
        pressure = str(availability_context.get("platform_pressure") or "low")
        if pressure == "high":
            return {"taxi": 2, "metro": 6, "walk": 8}.get(mode, 0)
        if pressure == "medium":
            return {"taxi": 1, "metro": 3, "walk": 4}.get(mode, 0)
        return 0

    def _arrival_pressure_penalty(self, mode: str, availability_context: dict[str, Any]) -> float:
        pressure = str(availability_context.get("platform_pressure") or "low")
        if pressure == "high":
            return {"taxi": -4, "metro": 6, "walk": 12}.get(mode, 0)
        if pressure == "medium":
            return {"taxi": -1, "metro": 3, "walk": 6}.get(mode, 0)
        return 0

    def _availability_note(self, availability_context: dict[str, Any]) -> str:
        if not availability_context:
            return ""
        if not availability_context.get("requested_time_available") and availability_context.get("nearest_available_slot"):
            return f" 该时段余量偏紧，最近可锁定 {availability_context['nearest_available_slot']}。"
        queue_minutes = int(availability_context.get("queue_minutes") or 0)
        pressure = str(availability_context.get("platform_pressure") or "low")
        if queue_minutes >= 15 or pressure in {"medium", "high"}:
            return f" 目的地当前预计等位约 {queue_minutes} 分钟，建议预留进场缓冲。"
        return ""

    def _availability_reason(self, availability_context: dict[str, Any], mode: str) -> str:
        if not availability_context:
            return ""
        if not availability_context.get("requested_time_available") and availability_context.get("nearest_available_slot"):
            return f" 当前目标时段偏紧，建议改约 {availability_context['nearest_available_slot']}。"
        pressure = str(availability_context.get("platform_pressure") or "low")
        queue_minutes = int(availability_context.get("queue_minutes") or 0)
        if pressure == "high" and mode == "taxi":
            return f" 目的地等位约 {queue_minutes} 分钟，尽快到达更稳妥。"
        if pressure in {"medium", "high"} and mode in {"walk", "metro"}:
            return f" 目的地有等位压力，慢到会压缩进场余量。"
        return ""

    def _max_traffic(self, origin: dict[str, Any], destination: dict[str, Any]) -> str:
        order = {"low": 0, "medium": 1, "high": 2}
        levels = [origin.get("traffic_level") or "medium", destination.get("traffic_level") or "medium"]
        return max(levels, key=lambda level: order.get(level, 1))
