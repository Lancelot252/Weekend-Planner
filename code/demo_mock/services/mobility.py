from __future__ import annotations

import hashlib
import random


class MobilityService:
    _DRIVERS = ["陈师傅", "林师傅", "黄师傅", "周师傅", "何师傅", "梁师傅", "许师傅", "郑师傅"]
    _PHONE_SUFFIXES = ["0421", "1836", "5290", "7618", "9042", "3375", "6189", "2507"]
    _COLORS = ["白色", "银色", "黑色", "灰色", "蓝色"]
    _MODELS = ["比亚迪 秦PLUS", "广汽埃安 AION S", "小鹏 P5", "丰田 雷凌", "日产 轩逸", "特斯拉 Model 3"]

    def book_ride(
        self,
        from_location: str,
        to: str,
        time: str,
        passenger_count: int = 1,
        weather_context: dict | None = None,
        idempotency_key: str | None = None,
        system_time_context: dict | None = None,
    ) -> dict:
        if self.dispatch_blocked(weather_context):
            return {
                "success": False,
                "status": "dispatch_failed",
                "error": "当前极端天气预警导致运力暂停，暂时无法稳定派单",
                "retry_after_minutes": 8,
                "fallback_mode": "metro",
                "fallback_reason": "极端天气预警下地铁接驳更稳定，可先改走公共交通。",
                "from": from_location,
                "to": to,
                "requested_time": time,
            }
        rng = self._rng(idempotency_key, from_location, to, time, passenger_count)
        driver = rng.choice(self._DRIVERS)
        vehicle_color = rng.choice(self._COLORS)
        vehicle_model = rng.choice(self._MODELS)
        phone = f"13{rng.randint(0, 9)}****{rng.choice(self._PHONE_SUFFIXES)}"
        plate = self._license_plate(rng)
        estimated_fare = 24 + rng.randint(0, 9) + max(passenger_count - 1, 0) * 4
        scheduled_pickup_time = self._normalize_time(time)
        booking_created_at = str((system_time_context or {}).get("iso") or "")
        booking_created_time = str((system_time_context or {}).get("time") or "")
        return {
            "success": True,
            "status": "confirmed",
            "reservation_type": "scheduled",
            "order_id": f"RIDE_{time.replace(':', '')}_{rng.randint(100, 999)}",
            "driver": driver,
            "driver_phone": phone,
            "vehicle": f"{vehicle_color}{vehicle_model}",
            "vehicle_color": vehicle_color,
            "vehicle_model": vehicle_model,
            "license_plate": plate,
            "scheduled_pickup_time": scheduled_pickup_time,
            "pickup_time": scheduled_pickup_time,
            "booking_created_at": booking_created_at,
            "booking_created_time": booking_created_time,
            "estimated_fare": estimated_fare,
            "detail": f"已为 {scheduled_pickup_time} 预约车辆，{driver}将驾驶{vehicle_color}{vehicle_model}（{plate}）按预约时间到达。",
            "from": from_location,
            "to": to,
            "pickup_point": from_location,
            "dropoff_point": to,
            "requested_time": time,
        }

    def _rng(self, *parts: object) -> random.Random:
        seed_source = "|".join(str(part or "") for part in parts)
        digest = hashlib.sha256(seed_source.encode("utf-8")).hexdigest()
        return random.Random(int(digest[:16], 16))

    @staticmethod
    def dispatch_blocked(weather_context: dict | None) -> bool:
        current = (weather_context or {}).get("current") or {}
        condition = str(current.get("condition") or current.get("weather") or "")
        warning = str(current.get("warning") or current.get("alert") or "")
        try:
            wind_level = int(current.get("wind_level") or 0)
        except (TypeError, ValueError):
            wind_level = 0
        extreme_text = f"{condition}{warning}"
        if any(token in extreme_text for token in ("台风", "红色预警", "强对流", "冰雹", "龙卷")):
            return True
        if "暴雨" in extreme_text and wind_level >= 6:
            return True
        return False

    def _license_plate(self, rng: random.Random) -> str:
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ"
        serial = "".join(rng.choice(alphabet + "0123456789") for _ in range(5))
        return f"粤A·{serial}"

    def _normalize_time(self, value: str) -> str:
        try:
            hour_text, minute_text = str(value or "14:00").split(":", 1)
            total = (int(hour_text) * 60 + int(minute_text[:2])) % (24 * 60)
            return f"{total // 60:02d}:{total % 60:02d}"
        except (TypeError, ValueError):
            return value or "14:00"
