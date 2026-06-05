from __future__ import annotations

import json
from pathlib import Path


PUBLIC_USER_FIELDS = {
    "user_id",
    "account",
    "display_name",
    "avatar_text",
    "account_style_label",
    "region",
    "district",
    "city_name",
    "district_name",
    "joined_at",
    "profile",
    "style",
    "privacy",
    "history",
}


class DemoDataStore:
    def __init__(self, data_dir: str | Path | None = None):
        self.data_dir = Path(data_dir) if data_dir else Path(__file__).resolve().parents[1] / "data"
        self.pois = self._load("pois.json")
        self.restaurants = self._load("restaurants.json")
        self.regions = self._load("regions.json")
        self.users = self._load("users.json")
        self.availability = self._load("availability.json")
        self.meituan_context = self._load_optional("meituan_context.json", {})
        self.map_routes = self._load_optional("map_routes.json", {})
        self.weather = self._load_optional("weather.json", {})

    def summary(self) -> dict:
        return {
            "regions": len(self.regions),
            "pois": len(self.pois),
            "restaurants": len(self.restaurants),
            "availability_records": len(self.availability.get("pois", {})) + len(self.availability.get("restaurants", {})),
            "map_route_profiles": len(self.map_routes.get("area_routes", [])),
            "weather_profiles": len(self.weather.get("district_profiles", [])),
            "users": len(self.users),
            "business_context": self.meituan_context.get("public_indicators", {}),
            "modeled_fields": self.meituan_context.get("modeled_fields", []),
        }

    def city_sources(self) -> dict:
        grouped: dict[str, dict] = {}
        for item in self.regions:
            region = str(item.get("region") or "guangzhou")
            source = grouped.setdefault(
                region,
                {
                    "source_id": region,
                    "region": region,
                    "city_name": item.get("city_name") or "广州",
                    "city_code": item.get("city_code") or "440100",
                    "default_district": item.get("district") or "tianhe",
                    "districts": [],
                },
            )
            if not any(district.get("district") == "all" for district in source["districts"]):
                source["districts"].append(
                    {
                        "district": "all",
                        "district_name": "不限区",
                        "display_name": f"{source['city_name']}全城",
                        "adcode": item.get("city_code"),
                        "city_code": item.get("city_code"),
                        "business_areas": [],
                        "default_location": "",
                    }
                )
            business_areas_raw = item.get("business_areas") or []
            business_areas = [
                area.get("name") if isinstance(area, dict) else str(area)
                for area in business_areas_raw
            ]
            default_location = business_areas[0] if business_areas else item.get("district_name") or ""
            source["districts"].append(
                {
                    "district": item.get("district"),
                    "district_name": item.get("district_name"),
                    "display_name": item.get("display_name"),
                    "adcode": item.get("adcode"),
                    "city_code": item.get("city_code"),
                    "business_areas": business_areas,
                    "default_location": default_location,
                }
            )
        sources = list(grouped.values())
        default_source = "guangzhou" if "guangzhou" in grouped else (sources[0]["source_id"] if sources else "guangzhou")
        return {"default_source": default_source, "sources": sources}

    def weather_forecast(self, region: str | None = None, district: str | None = None, time: str | None = None, date: str | None = None) -> dict:
        region_meta = self._region_meta(region, district)
        condition = str(region_meta.get("weather") or "多云")
        hour = self._hour_bucket(time)
        temperature = int(region_meta.get("temperature_c") or 22) + self._temperature_offset(hour)
        precipitation = self._precipitation_probability(condition, date)
        wind_level = self._wind_level(condition, hour)
        risk_level = self._risk_level(temperature, precipitation, wind_level)
        advice = self._weather_advice(condition, temperature, precipitation, wind_level, risk_level)
        avoid_long_walk = precipitation >= 0.35 or wind_level >= 4 or temperature >= 32 or temperature <= 3
        prefer_indoor = precipitation >= 0.45 or condition in {"雨", "小雨", "中雨", "阴"} or temperature >= 34 or temperature <= 2
        return {
            "weather_provider": "demo_weather_v1",
            "region": region_meta.get("region") or region or "guangzhou",
            "district": region_meta.get("district") or district or "tianhe",
            "requested_time": time or "",
            "requested_date": date or "",
            "forecast_time": hour,
            "current": {
                "condition": condition,
                "temperature_c": temperature,
                "precipitation_probability": precipitation,
                "wind_level": wind_level,
            },
            "risk_level": risk_level,
            "planning_advice": advice,
            "activity_bias": {
                "prefer_indoor": prefer_indoor,
                "avoid_long_walk": avoid_long_walk,
                "transport_hint": "建议减少露天步行，优先打车或地铁接驳。" if avoid_long_walk else "可按常规交通规划。",
            },
        }

    def list_demo_accounts(self) -> list[dict]:
        return [self._public_user(user) for user in self.users]

    def find_user(self, account: str) -> dict | None:
        normalized = account.strip().lower()
        if not normalized:
            return None
        for user in self.users:
            identifiers = {
                str(user.get("account", "")).lower(),
                str(user.get("user_id", "")).lower(),
            }
            if normalized in identifiers:
                return user
        return None

    def authenticate_user(self, account: str, password: str) -> dict | None:
        user = self.find_user(account)
        if not user or str(user.get("password", "")) != str(password):
            return None
        return self._public_user(user)

    def get_public_user(self, user_id: str) -> dict | None:
        user = self.find_user(user_id)
        return self._public_user(user) if user else None

    def _region_meta(self, region: str | None, district: str | None) -> dict:
        if str(district or "").strip().lower() in {"", "all", "any", "unlimited", "不限", "不限定", "不限区"}:
            for item in self.regions:
                if not region or item.get("region") == region:
                    city_name = item.get("city_name") or region or "guangzhou"
                    return {
                        "region": item.get("region") or region,
                        "district": "all",
                        "city_name": city_name,
                        "district_name": "不限区",
                        "display_name": f"{city_name}全城",
                        "city_code": item.get("city_code"),
                        "adcode": item.get("city_code"),
                        "weather": item.get("weather"),
                        "temperature_c": item.get("temperature_c"),
                    }
        for item in self.regions:
            if (not region or item.get("region") == region) and (not district or item.get("district") == district):
                return item
        for item in self.regions:
            if not region or item.get("region") == region:
                return item
        return self.regions[0] if self.regions else {}

    def _hour_bucket(self, time: str | None) -> str:
        try:
            hour = int(str(time or "").split(":", 1)[0])
        except (TypeError, ValueError):
            return "daytime"
        if hour < 11:
            return "morning"
        if hour < 17:
            return "afternoon"
        return "evening"

    def _temperature_offset(self, bucket: str) -> int:
        return {"morning": -2, "afternoon": 1, "evening": -1}.get(bucket, 0)

    def _precipitation_probability(self, condition: str, date: str | None) -> float:
        base = 0.12
        if "雨" in condition:
            base = 0.68
        elif "阴" in condition:
            base = 0.42
        elif "多云" in condition:
            base = 0.22
        day_factor = sum(ord(char) for char in str(date or "")) % 7
        return round(min(0.9, base + day_factor * 0.015), 2)

    def _wind_level(self, condition: str, bucket: str) -> int:
        base = 3 if "雨" in condition or "阴" in condition else 2
        if bucket == "evening":
            base += 1
        return min(6, base)

    def _risk_level(self, temperature: int, precipitation: float, wind_level: int) -> str:
        if precipitation >= 0.6 or wind_level >= 5 or temperature >= 35 or temperature <= 0:
            return "high"
        if precipitation >= 0.35 or wind_level >= 4 or temperature >= 31 or temperature <= 5:
            return "medium"
        return "low"

    def _weather_advice(self, condition: str, temperature: int, precipitation: float, wind_level: int, risk_level: str) -> list[str]:
        advice = []
        if precipitation >= 0.35:
            advice.append("建议减少露天步行，优先安排室内节点或短距离接驳。")
        if wind_level >= 4:
            advice.append("风力偏大，河岸、公园等开阔区域建议缩短停留。")
        if temperature >= 31:
            advice.append("气温偏高，保留补水和室内休息点。")
        if temperature <= 5:
            advice.append("气温偏低，避免长时间户外等待。")
        if not advice:
            advice.append("天气风险较低，可按常规户外与交通节奏规划。")
        if risk_level == "high":
            advice.append("建议准备室内备选方案。")
        return advice[:3]

    def _load(self, filename: str):
        return json.loads((self.data_dir / filename).read_text(encoding="utf-8"))

    def _load_optional(self, filename: str, default):
        path = self.data_dir / filename
        if not path.exists():
            return default
        return json.loads(path.read_text(encoding="utf-8"))

    def _public_user(self, user: dict) -> dict:
        return {key: user[key] for key in PUBLIC_USER_FIELDS if key in user}
