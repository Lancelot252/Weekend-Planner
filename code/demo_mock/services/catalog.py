from __future__ import annotations

from typing import Any

from .data_store import DemoDataStore
from .weather import WeatherService


BUDGET_CAPS = {"low": 90, "medium": 180, "high": 9999}
CROWD_LEVEL_SCORE = {"low": 0.08, "medium": 0.0, "high": -0.12}
ALL_DISTRICT_VALUES = {"", "all", "any", "unlimited", "不限", "不限定", "不限区"}
SPURIOUS_POI_TERMS = (
    "酒店",
    "宾馆",
    "公馆",
    "住宅",
    "商务住宅",
    "写字楼",
    "停车场",
    "火车站",
    "出站口",
    "医疗保健",
    "医疗保健服务场所",
    "水站",
    "快印",
    "公话",
    "摩托",
    "汽车服务",
)


class CatalogService:
    def __init__(self, store: DemoDataStore, amap_client=None):
        self.store = store
        self.weather = WeatherService(store)
        self.amap_client = amap_client

    def search_pois(
        self,
        region: str,
        district: str,
        category: str | None = None,
        suitable_for: str | None = None,
        activity_preferences: list[str] | None = None,
        budget_level: str | None = None,
        max_distance_km: int | None = None,
        start_time: str | None = None,
        exclude_ids: list[str] | None = None,
        weather_context: dict | None = None,
    ) -> list[dict]:
        excluded = set(exclude_ids or [])
        preferences = activity_preferences or []
        results = []
        district_scope = self._district_scope(district)
        for poi in self.store.pois:
            if poi.get("region") != region or (district_scope and poi.get("district") != district_scope) or poi.get("poi_id") in excluded:
                continue
            if category and poi.get("category") != category:
                continue
            if self._is_spurious_activity_poi(poi, preferences):
                continue
            if suitable_for and suitable_for not in (poi.get("suitable_for") or []):
                continue
            if self._exceeds_distance(poi, max_distance_km):
                continue
            if poi.get("current_available", True):
                item = dict(poi)
                item = self._normalize_resource_metadata(item)
                item["agent_evidence"] = self._agent_evidence(
                    item,
                    preferences=preferences,
                    budget_level=budget_level,
                    start_time=start_time,
                    resource_kind="poi",
                    weather_context=weather_context,
                )
                item["search_rank_score"] = (
                    self._rank_score(item)
                    + item["agent_evidence"]["scenario_score"]
                    + self._explicit_preference_score(item, preferences)
                )
                results.append(item)
        return sorted(results, key=lambda item: item.get("search_rank_score", 0), reverse=True)

    def search_restaurants(
        self,
        region: str,
        district: str,
        party_size: int,
        diet_preferences: list[str] | None = None,
        child_friendly_required: bool = False,
        budget_level: str | None = None,
        max_distance_km: int | None = None,
        start_time: str | None = None,
        scene_type: str | None = None,
        exclude_ids: list[str] | None = None,
        weather_context: dict | None = None,
    ) -> list[dict]:
        excluded = set(exclude_ids or [])
        diets = set(diet_preferences or [])
        preferences = list(diets)
        if child_friendly_required:
            preferences.extend(["儿童友好", "亲子", "安静"])
        if scene_type == "friends":
            preferences.extend(["聚会", "拍照", "氛围", "烤肉", "小酒馆"])
        if scene_type == "solo":
            preferences.extend(["一人食", "安静", "低脂", "咖啡"])
        if scene_type == "couple":
            preferences.extend(["约会", "安静", "夜景", "花园", "拍照", "氛围"])
        results = []
        district_scope = self._district_scope(district)
        for restaurant in self.store.restaurants:
            if restaurant.get("region") != region or (district_scope and restaurant.get("district") != district_scope):
                continue
            if restaurant.get("restaurant_id") in excluded or party_size > int(restaurant.get("max_party_size") or 0):
                continue
            if child_friendly_required and not restaurant.get("child_friendly", False):
                continue
            if not restaurant.get("current_available", True):
                continue
            if self._exceeds_distance(restaurant, max_distance_km):
                continue
            score = restaurant.get("rating_score", 0)
            score += 0.2 * len(diets.intersection(restaurant.get("dietary_options", []) + restaurant.get("tags", [])))
            item = dict(restaurant)
            item = self._normalize_resource_metadata(item)
            score += self._explicit_preference_score(item, diets)
            item["agent_evidence"] = self._agent_evidence(
                item,
                preferences=preferences,
                budget_level=budget_level,
                start_time=start_time,
                resource_kind="restaurant",
                weather_context=weather_context,
            )
            item["search_rank_score"] = self._rank_score(item, score) + item["agent_evidence"]["scenario_score"]
            results.append((item["search_rank_score"], item))
        return [item for _, item in sorted(results, key=lambda pair: pair[0], reverse=True)]

    def get_region_meta(self, region: str, district: str) -> dict:
        if self._is_all_district(district):
            districts = [dict(item) for item in self.store.regions if item["region"] == region]
            city_name = districts[0].get("city_name") if districts else region
            return {
                "region": region,
                "district": "all",
                "city_name": city_name,
                "district_name": "不限区",
                "display_name": f"{city_name}全城",
                "districts": districts,
            }
        return next(
            (dict(item) for item in self.store.regions if item["region"] == region and item["district"] == district),
            {},
        )

    def resolve_location_anchor(self, region: str, district: str | None, query: str | None) -> dict:
        query_value = str(query or "").strip()
        if not query_value:
            return {}
        local_match = self._resolve_location_anchor_local(region, district, query_value)
        if local_match:
            return local_match
        amap_match = self._resolve_location_anchor_amap(region, district, query_value)
        if amap_match:
            return amap_match
        return {}

    def _resolve_location_anchor_local(self, region: str, district: str | None, query: str) -> dict:
        query_text = query.lower()
        district_scope = self._district_scope(district)
        candidates: list[tuple[int, str, dict]] = []
        for resource_kind, items, id_key in (
            ("poi", self.store.pois, "poi_id"),
            ("restaurant", self.store.restaurants, "restaurant_id"),
        ):
            for item in items:
                if item.get("region") != region:
                    continue
                haystack = " ".join(
                    str(part)
                    for part in [
                        item.get("name"),
                        item.get("title"),
                        item.get("business_area"),
                        item.get("address"),
                        item.get("category"),
                        item.get("sub_category"),
                        item.get("cuisine"),
                        *item.get("tags", []),
                        *item.get("alias", []),
                    ]
                    if part
                ).lower()
                if query_text not in haystack and not any(part and part in haystack for part in query_text.split()):
                    continue
                score = 100
                if query_text == str(item.get("name") or "").strip().lower():
                    score += 80
                if query_text in str(item.get("name") or "").lower():
                    score += 40
                if district_scope and item.get("district") == district_scope:
                    score += 20
                candidates.append((score, resource_kind, dict(item)))
        if not candidates:
            return {}
        _, resource_kind, resource = sorted(candidates, key=lambda item: item[0], reverse=True)[0]
        region_meta = self.get_region_meta(region=resource.get("region") or region, district=resource.get("district") or district or "all")
        geo = resource.get("geo") or {}
        return {
            "query": query,
            "source": "demo_local_anchor_v1",
            "resource_kind": resource_kind,
            "district": resource.get("district"),
            "district_name": region_meta.get("district_name") or resource.get("district"),
            "business_area": resource.get("business_area"),
            "name": resource.get("name") or resource.get("title"),
            "formatted_address": resource.get("address") or resource.get("name") or resource.get("title") or query,
            "location": str(geo.get("amap_location") or geo.get("location") or "").strip(),
            "adcode": region_meta.get("adcode") or "",
            "city_code": region_meta.get("city_code") or "",
            "resource": resource,
        }

    def _resolve_location_anchor_amap(self, region: str, district: str | None, query: str) -> dict:
        if not self.amap_client or not getattr(getattr(self.amap_client, "config", None), "is_configured", False):
            return {}
        region_meta = self.get_region_meta(region=region, district=district or "all")
        city_hint = region_meta.get("city_code") or region_meta.get("city_name") or region
        try:
            geocode_payload = self.amap_client.geocode(address=query, city=city_hint)
        except Exception:
            return {}
        geocodes = geocode_payload.get("geocodes") or []
        if not geocodes or not isinstance(geocodes[0], dict):
            return {}
        geocode = geocodes[0]
        location = str(geocode.get("location") or "").strip()
        if not location:
            return {}
        district_name = str(geocode.get("district") or "").strip()
        adcode = str(geocode.get("adcode") or "").strip()
        city_code = str(geocode.get("citycode") or region_meta.get("city_code") or "").strip()
        formatted_address = str(geocode.get("formatted_address") or query).strip()
        business_area = ""
        try:
            regeocode_payload = self.amap_client.regeocode(location=location, extensions="all")
        except Exception:
            regeocode_payload = {}
        regeocode = regeocode_payload.get("regeocode") if isinstance(regeocode_payload, dict) else {}
        if isinstance(regeocode, dict):
            formatted_address = str(regeocode.get("formatted_address") or formatted_address or query).strip()
            address_component = regeocode.get("addressComponent") if isinstance(regeocode.get("addressComponent"), dict) else {}
            district_name = str(address_component.get("district") or district_name).strip()
            adcode = str(address_component.get("adcode") or adcode).strip()
            business_area = self._amap_business_area(regeocode, address_component)
        resolved_district = self._district_from_amap_context(region, district_name, adcode, district)
        return {
            "query": query,
            "source": "amap_geocode_v1",
            "resource_kind": "area",
            "district": resolved_district,
            "district_name": district_name or self.get_region_meta(region=region, district=resolved_district).get("district_name") or "",
            "business_area": business_area,
            "name": query,
            "formatted_address": formatted_address,
            "location": location,
            "adcode": adcode,
            "city_code": city_code,
            "resource": {},
        }

    def _district_from_amap_context(self, region: str, district_name: str, adcode: str, fallback_district: str | None) -> str:
        district_name = str(district_name or "").strip()
        adcode = str(adcode or "").strip()
        for item in self.store.regions:
            if item.get("region") != region:
                continue
            if adcode and str(item.get("adcode") or "").strip() == adcode:
                return str(item.get("district") or fallback_district or "all")
            if district_name and str(item.get("district_name") or "").strip() == district_name:
                return str(item.get("district") or fallback_district or "all")
        district_scope = self._district_scope(fallback_district)
        return district_scope or "all"

    def _amap_business_area(self, regeocode: dict[str, Any], address_component: dict[str, Any]) -> str:
        for container in (
            address_component.get("businessAreas"),
            regeocode.get("businessAreas"),
        ):
            if isinstance(container, list):
                for item in container:
                    if not isinstance(item, dict):
                        continue
                    name = str(item.get("name") or "").strip()
                    if name:
                        return name
        return ""

    def _is_all_district(self, district: str | None) -> bool:
        return str(district or "").strip().lower() in ALL_DISTRICT_VALUES

    def _district_scope(self, district: str | None) -> str | None:
        return None if self._is_all_district(district) else district

    def _is_spurious_activity_poi(self, item: dict, preferences: list[str]) -> bool:
        if not preferences:
            return False
        text = self._poi_quality_text(item)
        return any(term in text for term in SPURIOUS_POI_TERMS)

    def _normalize_resource_metadata(self, item: dict) -> dict:
        normalized = dict(item or {})
        geo = dict(normalized.get("geo") or {})
        business_area = normalized.get("business_area") or geo.get("business_area")
        if business_area:
            normalized["business_area"] = business_area
            geo["business_area"] = business_area
        normalized["geo"] = geo
        normalized["experience_family"] = self._experience_family(normalized)
        return normalized

    def _experience_family(self, item: dict) -> str:
        text = self._poi_quality_text(item).lower()
        if any(term in text for term in ("咖啡", "coffee", "cafe", "茶饮", "奶茶", "饮品", "下午茶", "轻食", "甜品")):
            return "coffee_tea_light"
        if any(term in text for term in ("桌游", "board game", "boardgame", "主机游戏", "棋牌", "狼人杀", "剧本杀", "密室", "电玩", "电竞", "ktv", "k歌", "台球", "桌球", "保龄球", "陶艺", "手作", "diy")):
            return "board_game_social"
        if any(term in text for term in ("书店", "阅读", "图书", "书房", "书屋")):
            return "book_reading"
        if any(term in text for term in ("博物馆", "展览", "美术馆", "文化馆", "艺术馆")):
            return "museum_exhibit"
        if any(term in text for term in ("公园", "绿道", "湿地", "散步", "徒步")):
            return "park_walk"
        if any(term in text for term in ("商场", "购物", "mall", "广场", "步行街")):
            return "mall_walk"
        if item.get("restaurant_id"):
            return "full_meal"
        return "other"

    def _explicit_preference_score(self, item: dict, preferences: list[str] | set[str] | tuple[str, ...]) -> float:
        terms = [str(term or "").strip() for term in preferences or [] if str(term or "").strip()]
        if not terms:
            return 0.0
        text = self._preference_text(item)
        direct_text = self._direct_preference_text(item)
        score = 0.0
        for term in terms:
            aliases = self._preference_aliases(term)
            if not any(alias in text for alias in aliases):
                continue
            score += 2.4
            if any(alias in direct_text for alias in aliases):
                score += 0.8
        return score

    def _preference_aliases(self, term: str) -> tuple[str, ...]:
        aliases = {
            "拉面": ("拉面", "ramen", "日式拉面"),
            "小面": ("小面", "重庆小面"),
            "日料": ("日料", "日本料理", "寿司", "居酒屋", "刺身"),
            "寿司": ("寿司", "日料", "日本料理"),
            "火锅": ("火锅", "涮锅", "牛肉火锅", "小火锅"),
            "烤肉": ("烤肉", "烧肉", "韩式烤肉"),
            "烧烤": ("烧烤", "串烧", "烤串"),
            "韩餐": ("韩餐", "韩式", "韩国料理", "韩料", "部队锅", "石锅拌饭"),
            "泰餐": ("泰餐", "泰式", "泰国菜", "泰国餐厅", "东南亚菜", "越南菜"),
            "印度菜": ("印度菜", "印度餐厅", "印度料理", "印度风味", "indian", "curry", "咖喱"),
            "indian": ("indian", "印度菜", "印度餐厅", "印度料理", "印度风味", "curry", "咖喱"),
            "西餐": ("西餐", "外国餐厅", "牛排", "意式", "披萨"),
            "素食": ("素食", "素菜", "植物基", "轻素"),
            "粤菜": ("粤菜", "广府菜", "广东菜", "早茶", "点心"),
            "茶餐厅": ("茶餐厅", "港式茶餐厅", "冰室", "港式"),
            "川菜": ("川菜", "四川菜", "重口味", "水煮", "麻辣"),
            "湘菜": ("湘菜", "湖南菜", "小炒黄牛肉"),
            "阅读": ("阅读", "书店", "图书", "书房", "书屋"),
            "桌游": ("桌游", "桌游馆", "board game", "boardgame", "主机", "主机游戏", "棋牌"),
            "KTV": ("KTV", "ktv", "K歌", "唱歌", "唱K", "量贩式KTV"),
            "台球": ("台球", "桌球", "billiards", "pool hall"),
            "保龄球": ("保龄球", "bowling"),
            "手作": ("手作", "手工", "陶艺", "DIY", "diy"),
            "电玩城": ("电玩城", "街机", "电玩", "电子游戏"),
            "密室": ("密室", "密室逃脱", "真人剧场"),
            "剧本杀": ("剧本杀", "剧本", "演绎剧场", "狼人杀"),
            "游戏": ("游戏", "主机游戏", "主机", "电玩", "电玩城", "街机", "电竞", "桌游"),
            "咖啡": ("咖啡", "咖啡馆", "咖啡店", "咖啡厅", "coffee", "cafe"),
        }
        return aliases.get(term, (term,))

    def _preference_text(self, item: dict) -> str:
        parts: list[str] = []
        for key in (
            "name",
            "category",
            "sub_category",
            "category_v1",
            "category_v2",
            "cuisine",
            "sub_cuisine",
            "business_area",
            "address",
        ):
            parts.append(str(item.get(key) or ""))
        for key in ("tags", "dietary_options", "recent_positive_tags", "platform_badges", "dp_review_keywords"):
            values = item.get(key) or []
            if isinstance(values, list):
                parts.extend(str(value or "") for value in values)
        return " ".join(parts).lower()

    def _direct_preference_text(self, item: dict) -> str:
        parts = [
            str(item.get("name") or ""),
            str(item.get("category") or ""),
            str(item.get("sub_category") or ""),
            str(item.get("category_v2") or ""),
            str(item.get("cuisine") or ""),
            str(item.get("sub_cuisine") or ""),
        ]
        for key in ("tags", "dietary_options"):
            values = item.get(key) or []
            if isinstance(values, list):
                parts.extend(str(value or "") for value in values)
        return " ".join(parts).lower()

    def _poi_quality_text(self, item: dict) -> str:
        return " ".join(
            str(part or "")
            for part in [
                item.get("name"),
                item.get("category"),
                item.get("sub_category"),
                item.get("category_v1"),
                item.get("category_v2"),
                item.get("business_area"),
                item.get("address"),
                *item.get("tags", []),
                *item.get("recent_positive_tags", []),
                *item.get("platform_badges", []),
            ]
        )

    def _rank_score(self, item: dict, base_score: float | None = None) -> float:
        score = base_score if base_score is not None else item.get("rating_score", 0)
        score += min(item.get("rating_count", 0), 5000) / 10000
        score += min(item.get("monthly_sales", item.get("monthly_interest", 0)), 3000) / 12000
        if item.get("reservation_supported") or item.get("ticketing_supported"):
            score += 0.08
        if "神会员可用" in item.get("platform_badges", []):
            score += 0.05
        return round(score, 4)

    def _agent_evidence(
        self,
        item: dict,
        *,
        preferences: list[str],
        budget_level: str | None,
        start_time: str | None,
        resource_kind: str,
        weather_context: dict | None,
    ) -> dict:
        matched = self._matched_terms(item, preferences)
        weather_fit = self.weather.resource_fit(item, resource_kind, weather_context)
        fit_reasons = self._fit_reasons(item, matched, budget_level, resource_kind) + weather_fit.get("fit_reasons", [])
        quality_signals = weather_fit.get("quality_signals", []) + self._quality_signals(item)
        risk_signals = weather_fit.get("risk_signals", []) + self._risk_signals(item, budget_level, start_time, resource_kind)
        platform_signals = self._platform_signals(item)
        score = self._scenario_score(item, matched, risk_signals, budget_level) + float(weather_fit.get("score_adjustment") or 0)
        return {
            "matched_preferences": matched,
            "fit_reasons": fit_reasons[:5],
            "quality_signals": quality_signals[:5],
            "risk_signals": risk_signals[:5],
            "platform_signals": platform_signals[:5],
            "availability_hint": self._availability_hint(item, start_time, resource_kind),
            "weather_fit": weather_fit,
            "scenario_score": round(max(-0.3, min(0.8, score)), 4),
        }

    def _matched_terms(self, item: dict, preferences: list[str]) -> list[str]:
        haystack = " ".join(
            str(part)
            for part in [
                item.get("name"),
                item.get("category"),
                item.get("sub_category"),
                item.get("cuisine"),
                item.get("sub_cuisine"),
                *item.get("tags", []),
                *item.get("dietary_options", []),
                *item.get("recent_positive_tags", []),
                *self._review_trend_terms(item, "positive"),
                *item.get("platform_badges", []),
            ]
        ).lower()
        matched = []
        for preference in preferences:
            term = str(preference).strip()
            if term and term.lower() in haystack and term not in matched:
                matched.append(term)
        return matched

    def _fit_reasons(self, item: dict, matched: list[str], budget_level: str | None, resource_kind: str) -> list[str]:
        reasons = []
        if matched:
            reasons.append("匹配偏好：" + "、".join(matched))
        if resource_kind == "restaurant" and item.get("child_friendly"):
            reasons.append("支持亲子就餐")
        if item.get("reservation_supported") or item.get("ticketing_supported"):
            reasons.append("支持提前锁定名额")
        cap = BUDGET_CAPS.get(str(budget_level or ""))
        price = int(item.get("price_per_person") or item.get("avg_price_yuan") or 0)
        if cap and price <= cap:
            reasons.append(f"人均 {price} 元符合 {budget_level} 预算")
        if item.get("geo", {}).get("distance_m"):
            reasons.append(f"距离约 {item['geo']['distance_m']} 米")
        return reasons

    def _quality_signals(self, item: dict) -> list[str]:
        signals = [f"评分 {item.get('rating_score', 0)}"]
        if item.get("rating_count"):
            signals.append(f"评价量 {item['rating_count']}")
        volume = item.get("monthly_sales") or item.get("monthly_interest")
        if volume:
            signals.append(f"近 30 天热度 {volume}")
        signals.extend(self._review_trend_summaries(item, "positive")[:2])
        signals.extend(item.get("recent_positive_tags", [])[:2])
        return signals

    def _risk_signals(self, item: dict, budget_level: str | None, start_time: str | None, resource_kind: str) -> list[str]:
        risks = list(item.get("recent_negative_tags", [])[:2])
        if resource_kind == "restaurant" and int(item.get("queue_estimate_min") or 0) >= 20:
            risks.append(f"预计等位 {item['queue_estimate_min']} 分钟")
        if resource_kind == "poi" and item.get("crowd_level") == "high":
            risks.append("当前人流偏高")
        risks.extend(self._review_trend_summaries(item, "negative")[:2])
        cap = BUDGET_CAPS.get(str(budget_level or ""))
        price = int(item.get("price_per_person") or item.get("avg_price_yuan") or 0)
        if cap and price > cap:
            risks.append(f"人均 {price} 元高于 {budget_level} 预算参考")
        slots = item.get("available_times") if resource_kind == "restaurant" else item.get("available_slots")
        if start_time and slots and start_time not in slots:
            risks.append(f"{start_time} 不是可直接锁定时段")
        return risks

    def _review_trend_terms(self, item: dict, polarity: str) -> list[str]:
        trends = item.get("review_trends") or {}
        terms = []
        for window in ("last_7_days", "last_30_days", "last_180_days"):
            data = trends.get(window) or {}
            terms.extend(data.get(polarity, []))
            if data.get("summary"):
                terms.append(data["summary"])
        return terms

    def _review_trend_summaries(self, item: dict, polarity: str) -> list[str]:
        trends = item.get("review_trends") or {}
        results = []
        windows = [("last_7_days", "近 7 天"), ("last_30_days", "近 30 天")]
        for key, label in windows:
            data = trends.get(key) or {}
            values = [str(value) for value in data.get(polarity, []) if str(value).strip()]
            if values:
                results.append(f"{label}{'好评' if polarity == 'positive' else '风险'}：" + "、".join(values[:2]))
            elif polarity == "positive" and data.get("summary"):
                results.append(f"{label}趋势：{data['summary']}")
        return results

    def _platform_signals(self, item: dict) -> list[str]:
        signals = list(item.get("platform_badges", [])[:3])
        if item.get("group_buy_deals"):
            signals.append("有团购套餐")
        if item.get("ticket_deals"):
            signals.append("有门票套餐")
        if item.get("delivery", {}).get("supported"):
            signals.append(f"外卖约 {item['delivery']['eta_min']} 分钟")
        return signals

    def _availability_hint(self, item: dict, start_time: str | None, resource_kind: str) -> str:
        slots = item.get("available_times") if resource_kind == "restaurant" else item.get("available_slots")
        if not slots:
            return "暂无可锁定时段"
        if start_time and start_time in slots:
            return f"{start_time} 可直接锁定"
        return "可选时段：" + "、".join(slots[:3])

    def _scenario_score(self, item: dict, matched: list[str], risk_signals: list[str], budget_level: str | None) -> float:
        score = 0.12 * len(matched)
        score += CROWD_LEVEL_SCORE.get(item.get("crowd_level"), 0)
        if item.get("reservation_supported") or item.get("ticketing_supported"):
            score += 0.05
        if item.get("child_friendly"):
            score += 0.04
        cap = BUDGET_CAPS.get(str(budget_level or ""))
        price = int(item.get("price_per_person") or item.get("avg_price_yuan") or 0)
        if cap and price <= cap:
            score += 0.08
        score -= min(len(risk_signals), 4) * 0.04
        if int(item.get("queue_estimate_min") or 0) <= 10:
            score += 0.04
        return max(-0.3, min(0.8, score))

    def _exceeds_distance(self, item: dict, max_distance_km: int | None) -> bool:
        if not max_distance_km:
            return False
        distance_m = int(item.get("geo", {}).get("distance_m") or 0)
        if not distance_m:
            return False
        return distance_m > max_distance_km * 1000
