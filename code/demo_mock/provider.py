from __future__ import annotations

from pathlib import Path

from .services import AvailabilityService, BookingService, CatalogService, DemoDataStore, DemoRuntimeState, MapService, MessagingService, MobilityService, WeatherService


class DemoMockProvider:
    def __init__(self, data_dir: str | Path | None = None, amap_client=None, use_amap_routes: bool = False):
        self.store = DemoDataStore(data_dir)
        self.runtime_state = DemoRuntimeState()
        self.amap_client = amap_client
        self.catalog = CatalogService(self.store, amap_client=amap_client)
        self.availability = AvailabilityService(self.store, runtime_state=self.runtime_state)
        self.map = MapService(self.store, availability_service=self.availability, amap_client=amap_client, use_amap_routes=use_amap_routes)
        self.booking = BookingService(self.store, self.availability, runtime_state=self.runtime_state)
        self.mobility = MobilityService()
        self.messaging = MessagingService()
        self.weather = WeatherService(self.store)
        self._external_activity_search_cache: dict[tuple[str, str, str, tuple[str, ...], int], list[dict]] = {}
        self._external_restaurant_search_cache: dict[tuple[str, str, str, tuple[str, ...], int], list[dict]] = {}

    def summary(self) -> dict:
        return self.store.summary()

    def city_sources(self) -> dict:
        return self.store.city_sources()

    def business_context(self) -> dict:
        return dict(self.store.meituan_context)

    def list_demo_accounts(self) -> list[dict]:
        return self.store.list_demo_accounts()

    def authenticate_user(self, account: str, password: str) -> dict | None:
        return self.store.authenticate_user(account, password)

    def get_public_user(self, user_id: str) -> dict | None:
        return self.store.get_public_user(user_id)

    def weather_forecast(self, **kwargs) -> dict:
        return self.weather.get_forecast(**kwargs)

    def search_pois(self, **kwargs) -> list[dict]:
        return self.catalog.search_pois(**kwargs)

    def search_restaurants(self, **kwargs) -> list[dict]:
        return self.catalog.search_restaurants(**kwargs)

    def search_external_activity_pois(
        self,
        *,
        keywords: str,
        region: str,
        district: str,
        activity_terms: list[str] | None = None,
        limit: int = 6,
    ) -> list[dict]:
        if not self.amap_client or not self.amap_client.config.is_configured:
            return []
        cache_key = (str(keywords or ""), region, district, tuple(activity_terms or []), int(limit or 6))
        if cache_key in self._external_activity_search_cache:
            return [dict(item) for item in self._external_activity_search_cache[cache_key]]
        city_meta = self.get_region_meta(region=region, district=district)
        try:
            payload = self.amap_client.poi_search(
                keywords=keywords,
                city=city_meta.get("city_code") or city_meta.get("city_name"),
                offset=max(1, min(20, int(limit or 6))),
                extensions="all",
            )
        except Exception:
            return []
        resources = []
        for item in payload.get("pois", []) or []:
            resource = self._normalize_external_activity_poi(item, region, district, activity_terms or [])
            if resource:
                resources.append(resource)
        self._external_activity_search_cache[cache_key] = [dict(item) for item in resources]
        return resources

    def search_external_restaurants(
        self,
        *,
        keywords: str,
        region: str,
        district: str,
        diet_terms: list[str] | None = None,
        limit: int = 6,
    ) -> list[dict]:
        if not self.amap_client or not self.amap_client.config.is_configured:
            return []
        cache_key = (str(keywords or ""), region, district, tuple(diet_terms or []), int(limit or 6))
        if cache_key in self._external_restaurant_search_cache:
            return [dict(item) for item in self._external_restaurant_search_cache[cache_key]]
        city_meta = self.get_region_meta(region=region, district=district)
        try:
            payload = self.amap_client.poi_search(
                keywords=keywords,
                city=city_meta.get("city_code") or city_meta.get("city_name"),
                offset=max(1, min(20, int(limit or 6))),
                extensions="all",
            )
        except Exception:
            return []
        resources = []
        for item in payload.get("pois", []) or []:
            resource = self._normalize_external_restaurant(item, region, district, diet_terms or [])
            if resource:
                resources.append(resource)
        self._external_restaurant_search_cache[cache_key] = [dict(item) for item in resources]
        return resources

    def _normalize_external_activity_poi(
        self,
        item: dict,
        region: str,
        district: str,
        activity_terms: list[str],
    ) -> dict | None:
        poi_id = str(item.get("id") or "").strip()
        name = str(item.get("name") or "").strip()
        location = str(item.get("location") or "").strip()
        biz_ext = item.get("biz_ext") if isinstance(item.get("biz_ext"), dict) else {}
        open_time = str(item.get("opentime_week") or biz_ext.get("open_time") or biz_ext.get("opentime2") or "").strip()
        if not poi_id or not name or not location or not open_time:
            return None
        resource_id = f"amap_{poi_id}"
        existing = next((poi for poi in self.store.pois if poi.get("poi_id") == resource_id), None)
        if existing:
            return dict(existing)
        type_parts = [part for part in str(item.get("type") or "").split(";") if part]
        resource = {
            "poi_id": resource_id,
            "external_poi_id": poi_id,
            "source": "amap_place_text_v1",
            "region": region,
            "district": district,
            "name": name,
            "category": type_parts[0] if type_parts else "外部活动",
            "sub_category": type_parts[-1] if type_parts else "外部活动",
            "tags": [*activity_terms, *type_parts],
            "alias": [name],
            "suitable_for": ["family", "friends", "solo", "couple"],
            "business_area": item.get("business_area") or "",
            "address": item.get("address") or "",
            "business_status": "open_time_available",
            "open_time": open_time,
            "current_available": True,
            "ticketing_supported": False,
            "price_per_person": int(float(biz_ext.get("cost") or 0)),
            "rating_score": float(biz_ext.get("rating") or 0),
            "rating_count": 0,
            "monthly_interest": 0,
            "crowd_level": "unknown",
            "geo": {
                "amap_location": location,
                "location": location,
                "business_area": item.get("business_area") or "",
                "district": district,
                "distance_m": 0,
            },
        }
        self.store.pois.append(resource)
        return dict(resource)

    def _normalize_external_restaurant(
        self,
        item: dict,
        region: str,
        district: str,
        diet_terms: list[str],
    ) -> dict | None:
        poi_id = str(item.get("id") or "").strip()
        name = str(item.get("name") or "").strip()
        location = str(item.get("location") or "").strip()
        biz_ext = item.get("biz_ext") if isinstance(item.get("biz_ext"), dict) else {}
        open_time = str(item.get("opentime_week") or biz_ext.get("open_time") or biz_ext.get("opentime2") or "").strip()
        if not poi_id or not name or not location:
            return None
        open_time = open_time or "10:00-22:00"
        resource_id = f"r_amap_{poi_id}"
        existing = next((restaurant for restaurant in self.store.restaurants if restaurant.get("restaurant_id") == resource_id), None)
        if existing:
            return dict(existing)
        type_parts = [part for part in str(item.get("type") or "").split(";") if part]
        cuisine = diet_terms[0] if diet_terms else (type_parts[-1] if type_parts else "外部餐厅")
        try:
            avg_price = int(float(biz_ext.get("cost") or 0))
        except (TypeError, ValueError):
            avg_price = 0
        try:
            rating = float(biz_ext.get("rating") or 0)
        except (TypeError, ValueError):
            rating = 0.0
        resource = {
            "restaurant_id": resource_id,
            "resource_id": resource_id,
            "resource_type": "restaurant",
            "external_resource_id": poi_id,
            "external_poi_id": poi_id,
            "source": "amap_place_text_v1",
            "resource_source": "amap_place_text_v1",
            "confirmable": False,
            "external_action_mode": "manual_navigation",
            "external_contact_phone": item.get("tel") or "",
            "region": region,
            "district": district,
            "name": name,
            "category": type_parts[0] if type_parts else "餐饮服务",
            "sub_category": type_parts[-1] if type_parts else cuisine,
            "cuisine": cuisine,
            "sub_cuisine": type_parts[-1] if type_parts else cuisine,
            "tags": [*diet_terms, *type_parts],
            "dietary_options": list(dict.fromkeys([*diet_terms, cuisine])),
            "alias": [name],
            "business_line": ["外部导航"],
            "address": item.get("address") or "",
            "business_status": "open_time_available",
            "open_time": open_time,
            "business_hours": open_time,
            "current_available": True,
            "reservation_supported": False,
            "child_friendly": False,
            "max_party_size": 6,
            "meal_slots": ["lunch", "dinner"],
            "available_times": ["11:30", "12:00", "17:30", "18:00", "19:00"],
            "price_per_person": avg_price,
            "avg_price_yuan": avg_price,
            "rating_score": rating,
            "rating_count": 0,
            "queue_estimate_min": 0,
            "geo": {
                "amap_location": location,
                "location": location,
                "business_area": item.get("business_area") or "",
                "district": district,
                "city": "广州" if region == "guangzhou" else region,
                "distance_m": 0,
                "amap_source": "amap_place_text_v1",
            },
            "agent_evidence": {
                "reason": f"来自高德餐饮搜索，匹配{cuisine}需求。",
                "fit_label": "外部餐厅候选",
            },
        }
        self.store.restaurants.append(resource)
        return dict(resource)

    def get_region_meta(self, **kwargs) -> dict:
        return self.catalog.get_region_meta(**kwargs)

    def resolve_location_anchor(self, **kwargs) -> dict:
        return self.catalog.resolve_location_anchor(**kwargs)

    def get_weather_forecast(self, **kwargs) -> dict:
        return self.weather.get_forecast(**kwargs)

    def estimate_route(self, **kwargs) -> dict:
        return self.map.estimate_route(**kwargs)

    def check_availability(self, **kwargs) -> dict:
        return self.availability.check_availability(**kwargs)

    def reserve_restaurant(self, **kwargs) -> dict:
        return self.booking.reserve_restaurant(**kwargs)

    def book_activity_ticket(self, **kwargs) -> dict:
        return self.booking.book_activity_ticket(**kwargs)

    def book_ride(self, **kwargs) -> dict:
        return self.mobility.book_ride(**kwargs)

    def send_message(self, **kwargs) -> dict:
        return self.messaging.send_message(**kwargs)
