from __future__ import annotations

from .availability import AvailabilityService
from .data_store import DemoDataStore
from .runtime_state import DemoRuntimeState


class BookingService:
    def __init__(self, store: DemoDataStore, availability: AvailabilityService, runtime_state: DemoRuntimeState | None = None):
        self.store = store
        self.availability = availability
        self.runtime_state = runtime_state or DemoRuntimeState()

    def reserve_restaurant(self, restaurant_id: str, time: str, party_size: int, contact: str = "", time_window: str | None = None) -> dict:
        restaurant = next((item for item in self.store.restaurants if item["restaurant_id"] == restaurant_id), None)
        status = self.availability.check_availability(restaurant_id, "restaurant", time, party_size, time_window=time_window)
        if not restaurant or not status.get("requested_time_available"):
            return {
                "success": False,
                "status": "unavailable",
                "error": status.get("reason", "restaurant is unavailable"),
                "fallback_slot": status.get("nearest_available_slot"),
                "retryable": bool(status.get("nearest_available_slot")),
            }

        resolved_time = status.get("resolved_time") or time
        order = self.runtime_state.reserve(
            resource_type="restaurant",
            resource_id=restaurant_id,
            time=resolved_time,
            party_size=party_size,
            total_capacity=int(status.get("total_capacity") or max(4, restaurant.get("max_party_size", 4) * 2)),
            payload={"contact": contact},
        )
        remaining_capacity = self.runtime_state.remaining_capacity(
            "restaurant",
            restaurant_id,
            resolved_time,
            int(status.get("total_capacity") or max(4, restaurant.get("max_party_size", 4) * 2)),
        )

        return {
            "success": True,
            "status": "confirmed",
            "order_id": f"RES_{restaurant_id}_{resolved_time.replace(':', '')}_{order['sequence']:02d}",
            "restaurant_name": restaurant["name"],
            "reserved_time": resolved_time,
            "requested_time": time,
            "resolved_time": resolved_time,
            "party_size": party_size,
            "contact": contact,
            "remaining_capacity": remaining_capacity,
            "active_orders": self.runtime_state.active_orders("restaurant", restaurant_id, resolved_time),
            "hold_minutes": 15,
            "note": "demo reservation confirmed",
            "channel": "meituan_demo",
            "merchant_id": restaurant.get("meituan_poi_id"),
            "deal_hint": restaurant.get("group_buy_deals", [])[:1],
        }

    def book_activity_ticket(self, poi_id: str, time: str, party_size: int, members: list[dict] | None = None, time_window: str | None = None) -> dict:
        poi = next((item for item in self.store.pois if item["poi_id"] == poi_id), None)
        status = self.availability.check_availability(poi_id, "poi", time, party_size, time_window=time_window)
        if not poi or not status.get("requested_time_available"):
            return {
                "success": False,
                "status": "unavailable",
                "error": status.get("reason", "activity is unavailable"),
                "fallback_slot": status.get("nearest_available_slot"),
                "retryable": bool(status.get("nearest_available_slot")),
            }

        resolved_time = status.get("resolved_time") or time
        order = self.runtime_state.reserve(
            resource_type="poi",
            resource_id=poi_id,
            time=resolved_time,
            party_size=party_size,
            total_capacity=int(status.get("total_capacity") or max(6, poi.get("ticket_capacity") or 12)),
            payload={"members": members or []},
        )
        remaining_capacity = self.runtime_state.remaining_capacity(
            "poi",
            poi_id,
            resolved_time,
            int(status.get("total_capacity") or max(6, poi.get("ticket_capacity") or 12)),
        )

        return {
            "success": True,
            "status": "confirmed",
            "order_id": f"TKT_{poi_id}_{resolved_time.replace(':', '')}_{order['sequence']:02d}",
            "poi_name": poi["name"],
            "ticket_count": party_size,
            "entry_time": resolved_time,
            "requested_time": time,
            "resolved_time": resolved_time,
            "total_price": poi["price_per_person"] * party_size,
            "remaining_capacity": remaining_capacity,
            "active_orders": self.runtime_state.active_orders("poi", poi_id, resolved_time),
            "members": members or [],
            "cancel_policy": "demo ticket can be cancelled before entry",
            "channel": "meituan_demo",
            "merchant_id": poi.get("meituan_poi_id"),
            "ticket_deal": poi.get("ticket_deals", [])[:1],
        }
