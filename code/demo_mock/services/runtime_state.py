from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any


class DemoRuntimeState:
    def __init__(self):
        self._slot_usage: dict[tuple[str, str, str], int] = defaultdict(int)
        self._orders_by_slot: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
        self._sequence = 0

    def remaining_capacity(self, resource_type: str, resource_id: str, time: str, total_capacity: int) -> int:
        used = self._slot_usage[self._slot_key(resource_type, resource_id, time)]
        return max(0, int(total_capacity) - used)

    def active_orders(self, resource_type: str, resource_id: str, time: str) -> int:
        return len(self._orders_by_slot[self._slot_key(resource_type, resource_id, time)])

    def reserve(
        self,
        *,
        resource_type: str,
        resource_id: str,
        time: str,
        party_size: int,
        total_capacity: int,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        key = self._slot_key(resource_type, resource_id, time)
        remaining = self.remaining_capacity(resource_type, resource_id, time, total_capacity)
        if remaining < party_size:
            raise ValueError("remaining capacity is insufficient")
        self._sequence += 1
        order = {
            "sequence": self._sequence,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "time": time,
            "party_size": party_size,
            "created_at": datetime.now().isoformat(),
        }
        if payload:
            order.update(payload)
        self._slot_usage[key] += party_size
        self._orders_by_slot[key].append(order)
        return order

    def _slot_key(self, resource_type: str, resource_id: str, time: str) -> tuple[str, str, str]:
        return (str(resource_type), str(resource_id), str(time))