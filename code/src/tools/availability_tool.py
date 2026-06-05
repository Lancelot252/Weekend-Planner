# 可用性查询工具：检查餐厅/POI 当前是否可预约/入场
from __future__ import annotations

from .mock_data import MockData

# 查询指定资源的实时可用状态（排队时间、拥挤程度、可用时段）
class AvailabilityTool:
    def __init__(self, data: MockData):
        self.data = data

    # 返回 availability 字典：available, available_slots, queue_minutes, crowd_level
    def check_availability(self, resource_id: str, resource_type: str, time: str, party_size: int) -> dict:
        if resource_type == "restaurant":
            item = next((r for r in self.data.restaurants if r.restaurant_id == resource_id), None)
            if not item:
                return {"available": False, "available_slots": [], "queue_minutes": 0, "reason": "未找到餐厅"}
            return {
                "available": item.current_available and party_size <= item.max_party_size,
                "available_slots": item.available_times,
                "queue_minutes": item.queue_estimate_min,
                "crowd_level": "medium" if item.queue_estimate_min > 15 else "low",
                "reason": "可预约" if time in item.available_times else "目标时间附近有可选时段",
            }
        item = next((p for p in self.data.pois if p.poi_id == resource_id), None)
        if not item:
            return {"available": False, "available_slots": [], "queue_minutes": 0, "reason": "未找到活动"}
        return {
            "available": item.current_available,
            "available_slots": item.available_slots,
            "queue_minutes": 0,
            "crowd_level": item.crowd_level,
            "reason": "可入场" if time in item.available_slots else "目标时间附近有可选时段",
        }
