from __future__ import annotations

import random
from datetime import datetime, timedelta
from typing import Any

from .data_store import DemoDataStore


RAINY_CONDITIONS = ("雨", "雪", "雷", "雹")
OUTDOOR_TERMS = ("公园", "园林", "湖", "景区", "户外", "露营", "徒步", "citywalk", "城市漫步", "夜景", "露台", "河边")
INDOOR_TERMS = ("室内", "书店", "博物馆", "科学", "艺术", "剧场", "影院", "商场", "手作", "咖啡", "餐厅", "亲子乐园")
_WEEKDAY_NAMES = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


class WeatherService:
    def __init__(self, store: DemoDataStore):
        self.store = store
        self.weather_data = store.weather or {}
        self.provider = self.weather_data.get("provider", "demo_weather_v1")

    def get_forecast(self, region: str, district: str, time: str | None = None, date: str | None = None) -> dict[str, Any]:
        profile = self._profile(region, district)
        slots = list(profile.get("hourly") or [])
        selected = self._nearest_slot(time, slots) if slots else self._fallback_weather(region, district)
        selected = self._normalize_weather_payload(selected)
        normalized_slots = [self._normalize_weather_payload(slot) for slot in slots]
        risk_level = self._risk_level(selected)
        activity_bias = self._activity_bias(selected, risk_level)
        daily_forecast = self._generate_daily_forecast(selected, date)
        return {
            "weather_provider": self.provider,
            "region": region,
            "district": district,
            "display_name": profile.get("display_name") or f"{region}:{district}",
            "requested_time": time,
            "requested_date": date or "",
            "forecast_time": selected.get("time"),
            "current": selected,
            "forecast_window": normalized_slots,
            "daily_forecast": daily_forecast,
            "alerts": profile.get("alerts", []),
            "risk_level": risk_level,
            "planning_advice": self._planning_advice(selected, risk_level),
            "activity_bias": activity_bias,
        }

    def _generate_daily_forecast(self, current: dict[str, Any], anchor_date: str | None = None) -> list[dict[str, Any]]:
        base_date = self._parse_date(anchor_date) or datetime.now()
        base_temp = int(current.get("temperature_c") or 24)
        base_condition = str(current.get("condition") or "多云")
        base_wind = int(current.get("wind_level") or 2)
        rng = random.Random(hash(f"{base_date}_{base_temp}_{base_condition}") % (2**31))
        conditions_pool = ["晴", "多云", "阴", "小雨", "多云", "晴", "多云"]
        forecast = []
        for offset in range(7):
            day_date = base_date + timedelta(days=offset)
            day_name = _WEEKDAY_NAMES[day_date.weekday()]
            cond = conditions_pool[(offset + rng.randint(0, 3)) % len(conditions_pool)]
            temp_shift = rng.randint(-3, 3)
            temp_high = base_temp + temp_shift + rng.randint(0, 2)
            temp_low = base_temp + temp_shift - rng.randint(3, 6)
            wind = max(1, base_wind + rng.randint(-1, 2))
            precip = 0
            if "雨" in cond:
                precip = rng.randint(40, 85)
            elif cond == "阴":
                precip = rng.randint(15, 40)
            elif cond == "多云":
                precip = rng.randint(5, 25)
            forecast.append({
                "date": day_date.strftime("%Y-%m-%d"),
                "weekday": day_name,
                "day_condition": cond,
                "night_condition": cond if "雨" not in cond else "多云",
                "temp_high": temp_high,
                "temp_low": temp_low,
                "precipitation_probability": precip,
                "wind_level": wind,
                "wind_direction": rng.choice(["北", "南", "东", "西"]),
            })
        return forecast

    @staticmethod
    def _parse_date(date_str: str | None) -> datetime | None:
        if not date_str:
            return None
        for fmt in ("%Y-%m-%d", "%Y%m%d"):
            try:
                return datetime.strptime(str(date_str).strip(), fmt)
            except ValueError:
                continue
        return None

    def resource_fit(self, item: dict[str, Any], resource_kind: str, forecast: dict[str, Any] | None) -> dict[str, Any]:
        weather = (forecast or {}).get("current") or {}
        risk_level = (forecast or {}).get("risk_level") or self._risk_level(weather)
        outdoor = self._is_outdoor(item, resource_kind)
        rainy = self._is_rainy(weather)
        hot = int(weather.get("feels_like_c") or weather.get("temperature_c") or 0) >= 30
        windy = int(weather.get("wind_level") or 0) >= 4
        quality_signals: list[str] = []
        risk_signals: list[str] = []
        fit_reasons: list[str] = []
        adjustment = 0.0

        if outdoor and (rainy or risk_level == "high"):
            risk_signals.append(f"天气风险：{weather.get('condition', '未知')}，户外体验下降")
            fit_reasons.append("需准备室内或短动线备选")
            adjustment -= 0.18 if risk_level == "medium" else 0.26
        elif not outdoor and (rainy or risk_level in {"medium", "high"}):
            quality_signals.append("天气适配：室内体验更稳定")
            fit_reasons.append("雨天可控性较高")
            adjustment += 0.08

        if outdoor and hot:
            risk_signals.append("体感温度偏高，长时间户外需降强度")
            adjustment -= 0.08
        if outdoor and windy:
            risk_signals.append("风力偏大，露台/湖边体验不稳定")
            adjustment -= 0.06
        if not risk_signals and not quality_signals:
            quality_signals.append("天气风险低，按常规节奏安排")

        return {
            "is_outdoor": outdoor,
            "risk_level": "high" if any("下降" in item for item in risk_signals) and risk_level == "high" else risk_level,
            "summary": self._fit_summary(weather, outdoor, risk_signals),
            "fit_reasons": fit_reasons[:3],
            "quality_signals": quality_signals[:3],
            "risk_signals": risk_signals[:3],
            "score_adjustment": round(max(-0.3, min(0.2, adjustment)), 4),
            "suggested_adjustment": self._suggested_adjustment(outdoor, risk_signals),
        }

    def _profile(self, region: str, district: str) -> dict[str, Any]:
        if str(district or "").strip().lower() in {"", "all", "any", "unlimited", "不限", "不限定", "不限区"}:
            for profile in self.weather_data.get("district_profiles", []):
                if profile.get("region") == region:
                    city_name = profile.get("city_name") or region
                    next_profile = dict(profile)
                    next_profile.update({"district": "all", "display_name": f"{city_name}全城"})
                    return next_profile
        for profile in self.weather_data.get("district_profiles", []):
            if profile.get("region") == region and profile.get("district") == district:
                return profile
        return {"region": region, "district": district, "hourly": [self._fallback_weather(region, district)]}

    def _fallback_weather(self, region: str, district: str) -> dict[str, Any]:
        region_meta = next((item for item in self.store.regions if item.get("region") == region and item.get("district") == district), {})
        default = dict(self.weather_data.get("default_profile") or {})
        default.setdefault("condition", region_meta.get("weather", "多云"))
        default.setdefault("temperature_c", region_meta.get("temperature_c", 24))
        default.setdefault("time", None)
        return default

    def _normalize_weather_payload(self, weather: dict[str, Any]) -> dict[str, Any]:
        payload = dict(weather or {})
        payload["precipitation_probability"] = self._probability_ratio(payload.get("precipitation_probability"))
        if payload.get("wind_level") is not None:
            payload["wind_level"] = int(payload.get("wind_level") or 0)
        if payload.get("temperature_c") is not None:
            payload["temperature_c"] = int(payload.get("temperature_c") or 0)
        if payload.get("feels_like_c") is not None:
            payload["feels_like_c"] = int(payload.get("feels_like_c") or 0)
        return payload

    def _nearest_slot(self, requested_time: str | None, slots: list[dict[str, Any]]) -> dict[str, Any]:
        if not slots:
            return {}
        if not requested_time or ":" not in requested_time:
            return dict(slots[0])
        value = requested_time.split("-", 1)[0]
        try:
            requested_minutes = self._minutes(value)
            return dict(min(slots, key=lambda slot: abs(self._minutes(str(slot.get("time") or "00:00")) - requested_minutes)))
        except ValueError:
            return dict(slots[0])

    def _minutes(self, value: str) -> int:
        hour, minute = value.split(":", 1)
        return int(hour) * 60 + int(minute)

    def _risk_level(self, weather: dict[str, Any]) -> str:
        precipitation = self._probability_percent(weather.get("precipitation_probability"))
        wind = int(weather.get("wind_level") or 0)
        feels_like = int(weather.get("feels_like_c") or weather.get("temperature_c") or 24)
        if precipitation >= 75 or wind >= 5 or feels_like >= 34 or feels_like <= -3:
            return "high"
        if precipitation >= 45 or wind >= 4 or feels_like >= 30 or feels_like <= 3 or self._is_rainy(weather):
            return "medium"
        return "low"

    def _activity_bias(self, weather: dict[str, Any], risk_level: str) -> dict[str, Any]:
        rainy = self._is_rainy(weather)
        return {
            "prefer_indoor": rainy or risk_level in {"medium", "high"},
            "avoid_long_walk": rainy or risk_level == "high",
            "transport_hint": "优先地铁/打车，减少露天步行" if rainy else "常规交通即可",
            "outdoor_duration_cap_minutes": 45 if rainy else 120,
        }

    def _planning_advice(self, weather: dict[str, Any], risk_level: str) -> list[str]:
        advice = []
        if self._is_rainy(weather):
            advice.append("优先室内活动，户外项目保留可替换兄弟选项")
            advice.append("交通减少长距离步行，预留上车/进场缓冲")
        if int(weather.get("uv_index") or 0) >= 6:
            advice.append("户外项目避开暴晒时段，补充遮阳和补水")
        if risk_level == "low":
            advice.append("天气风险低，可保留户外探索选项")
        return advice[:3]

    def _is_rainy(self, weather: dict[str, Any]) -> bool:
        condition = str(weather.get("condition") or "")
        return any(term in condition for term in RAINY_CONDITIONS) or self._probability_percent(weather.get("precipitation_probability")) >= 60

    def _probability_percent(self, value: Any) -> int:
        ratio = self._probability_ratio(value)
        return int(round(ratio * 100))

    def _probability_ratio(self, value: Any) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return 0.0
        if number > 1:
            number = number / 100
        return round(max(0.0, min(1.0, number)), 2)

    def _is_outdoor(self, item: dict[str, Any], resource_kind: str) -> bool:
        if resource_kind == "restaurant":
            text = self._resource_text(item)
            return any(term in text for term in ("露台", "花园", "河边", "夜景"))
        text = self._resource_text(item)
        if any(term in text for term in INDOOR_TERMS):
            return False
        return any(term in text for term in OUTDOOR_TERMS) or item.get("category") in {"park", "attraction"}

    def _resource_text(self, item: dict[str, Any]) -> str:
        parts = [item.get("name"), item.get("category"), item.get("sub_category"), item.get("cuisine"), *item.get("tags", []), *item.get("recent_positive_tags", [])]
        return " ".join(str(part or "") for part in parts)

    def _fit_summary(self, weather: dict[str, Any], outdoor: bool, risks: list[str]) -> str:
        place_type = "户外" if outdoor else "室内"
        if risks:
            return f"{weather.get('condition', '天气')}下{place_type}安排需降风险"
        return f"{weather.get('condition', '天气')}下{place_type}安排可执行"

    def _suggested_adjustment(self, outdoor: bool, risks: list[str]) -> str:
        if outdoor and risks:
            return "缩短户外停留，并准备同商圈室内替代"
        if risks:
            return "保留时间缓冲"
        return "无需调整"
