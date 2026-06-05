from __future__ import annotations

from .data_store import DemoDataStore
from .runtime_state import DemoRuntimeState


class AvailabilityService:
    def __init__(self, store: DemoDataStore, runtime_state: DemoRuntimeState | None = None):
        self.store = store
        self.runtime_state = runtime_state or DemoRuntimeState()

    def check_availability(
        self,
        resource_id: str,
        resource_type: str,
        time: str,
        party_size: int,
        weather_context: dict | None = None,
        time_window: str | None = None,
    ) -> dict:
        collection = "restaurants" if resource_type == "restaurant" else "pois"
        base = self.store.availability.get(collection, {}).get(resource_id)
        if not base:
            return {
                "available": False,
                "available_slots": [],
                "queue_minutes": 0,
                "crowd_level": "unknown",
                "reason": f"resource {resource_type}:{resource_id} is not in demo availability data",
                "requested_time": time,
                "resolved_time": None,
                "time_window": time_window,
                "party_size": party_size,
                "requested_time_available": False,
                "nearest_available_slot": None,
                "platform_pressure": "unknown",
            }

        result = dict(base)
        resource = None
        if collection == "restaurants":
            resource = next((item for item in self.store.restaurants if item["restaurant_id"] == resource_id), None)
            if resource and party_size > resource["max_party_size"]:
                result["available"] = False
                result["reason"] = "party size exceeds restaurant capacity"
            if resource:
                result["resource_name"] = resource["name"]
                result["business_status"] = resource.get("business_status", "营业中")
                result["reservation_supported"] = resource.get("reservation_supported", True)
                result["queue_minutes"] = max(result.get("queue_minutes", 0), resource.get("queue_estimate_min", 0))
        else:
            resource = next((item for item in self.store.pois if item["poi_id"] == resource_id), None)
            if resource:
                result["resource_name"] = resource["name"]
                result["ticketing_supported"] = resource.get("ticketing_supported", False)
                result["booking_notice"] = resource.get("booking_notice", "")

        result["requested_time"] = time
        result["time_window"] = time_window
        result["party_size"] = party_size
        slots = result.get("available_slots", [])
        total_capacity = self._slot_capacity(collection, result, resource)
        result["total_capacity"] = total_capacity
        resolved_time = self._nearest_slot(resource_type, resource_id, time, slots, party_size, total_capacity, time_window)
        fallback_slot = resolved_time or self._nearest_slot(resource_type, resource_id, time, slots, party_size, total_capacity)
        can_auto_align = bool(time_window) and bool(resolved_time) and time not in slots
        capacity_time = resolved_time if can_auto_align else time
        result["resolved_time"] = resolved_time
        result["remaining_capacity"] = self.runtime_state.remaining_capacity(resource_type, resource_id, capacity_time, total_capacity)
        result["active_orders"] = self.runtime_state.active_orders(resource_type, resource_id, capacity_time)
        queue_minutes, crowd_level = self._weather_adjusted_queue(
            queue_minutes=int(result.get("queue_minutes", 0) or 0),
            crowd_level=str(result.get("crowd_level") or "medium"),
            weather_context=weather_context,
            active_orders=result["active_orders"],
        )
        result["queue_minutes"] = queue_minutes
        result["crowd_level"] = crowd_level
        direct_remaining_capacity = self.runtime_state.remaining_capacity(resource_type, resource_id, time, total_capacity)
        direct_time_available = (time in slots if slots else bool(result.get("available"))) and direct_remaining_capacity >= party_size
        resolved_time_available = can_auto_align and result["remaining_capacity"] >= party_size
        result["requested_time_available"] = direct_time_available or resolved_time_available
        result["nearest_available_slot"] = fallback_slot
        result["platform_pressure"] = self._platform_pressure(result.get("queue_minutes", 0), result.get("crowd_level"), result["active_orders"], total_capacity, result["remaining_capacity"])
        if result.get("available") and slots and time not in slots and can_auto_align:
            result["reason"] = f"目标时间已自动对齐到 {resolved_time}"
        elif result.get("available") and slots and time not in slots:
            result["reason"] = f"目标时间不可直接锁定，最近可选 {result['nearest_available_slot']}"
        elif result.get("available") and not result["requested_time_available"]:
            fallback_slot = result.get("nearest_available_slot")
            result["reason"] = f"目标时段余量不足，建议改约 {fallback_slot}" if fallback_slot else "目标时段余量不足"
        return result

    def _slot_capacity(self, collection: str, base: dict, resource: dict | None) -> int:
        configured = base.get("slot_capacity")
        if configured is not None:
            return max(1, int(configured))
        if collection == "restaurants":
            max_party_size = int((resource or {}).get("max_party_size") or 4)
            return max(4, max_party_size * 2)
        return max(6, int((resource or {}).get("ticket_capacity") or 12))

    def _weather_adjusted_queue(
        self,
        *,
        queue_minutes: int,
        crowd_level: str,
        weather_context: dict | None,
        active_orders: int,
    ) -> tuple[int, str]:
        adjusted_queue = max(0, int(queue_minutes or 0))
        adjusted_crowd = crowd_level if crowd_level in {"low", "medium", "high"} else "medium"
        risk_level = str((weather_context or {}).get("risk_level") or "").lower()
        current = (weather_context or {}).get("current") or {}
        condition = str(current.get("condition") or "")
        if "雨" in condition or risk_level == "high":
            adjusted_queue += 10
            adjusted_crowd = self._raise_crowd_level(adjusted_crowd)
        elif risk_level == "medium":
            adjusted_queue += 4
        if active_orders >= 2:
            adjusted_queue += 3 * active_orders
            adjusted_crowd = self._raise_crowd_level(adjusted_crowd)
        return adjusted_queue, adjusted_crowd

    def _raise_crowd_level(self, crowd_level: str) -> str:
        if crowd_level == "low":
            return "medium"
        if crowd_level == "medium":
            return "high"
        return "high"

    def _platform_pressure(self, queue_minutes: int, crowd_level: str | None, active_orders: int, total_capacity: int, remaining_capacity: int) -> str:
        fill_ratio = 1 - (remaining_capacity / max(total_capacity, 1))
        if queue_minutes >= 30 or crowd_level == "high" or fill_ratio >= 0.75 or active_orders >= 3:
            return "high"
        if queue_minutes >= 15 or crowd_level == "medium" or fill_ratio >= 0.4 or active_orders >= 1:
            return "medium"
        return "low"

    def _nearest_slot(
        self,
        resource_type: str,
        resource_id: str,
        requested_time: str,
        slots: list[str],
        party_size: int,
        total_capacity: int,
        time_window: str | None = None,
    ) -> str | None:
        if not slots:
            return None
        if requested_time in slots and self.runtime_state.remaining_capacity(resource_type, resource_id, requested_time, total_capacity) >= party_size:
            return requested_time
        feasible_slots = [
            slot for slot in slots
            if self.runtime_state.remaining_capacity(resource_type, resource_id, slot, total_capacity) >= party_size
        ]
        if not feasible_slots:
            return None
        try:
            requested_minutes = self._minutes(requested_time)
            window = self._time_window_minutes(time_window)
            if window:
                window_start, window_end = window
                window_slots = [
                    slot for slot in feasible_slots
                    if window_start <= self._minutes(slot) <= window_end
                ]
                if window_slots:
                    forward_slots = [slot for slot in window_slots if self._minutes(slot) >= requested_minutes]
                    return min(forward_slots or window_slots, key=lambda slot: (abs(self._minutes(slot) - requested_minutes), self._minutes(slot)))
                return None
            return min(feasible_slots, key=lambda slot: abs(self._minutes(slot) - requested_minutes))
        except ValueError:
            return feasible_slots[0]

    def _minutes(self, value: str) -> int:
        hour, minute = value.split(":", 1)
        return int(hour) * 60 + int(minute)

    def _time_window_minutes(self, value: str | None) -> tuple[int, int] | None:
        if not value or "-" not in value:
            return None
        start, end = value.split("-", 1)
        try:
            start_minutes = self._minutes(start.strip())
            end_minutes = self._minutes(end.strip())
        except ValueError:
            return None
        if end_minutes < start_minutes:
            return None
        return start_minutes, end_minutes
