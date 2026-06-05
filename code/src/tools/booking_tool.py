# 预订工具：Mock 实现餐厅订座与活动订票
from __future__ import annotations

from .mock_data import MockData

# 模拟预订操作，返回 Mock 订单信息
class BookingTool:
    def __init__(self, data: MockData):
        self.data = data

    # 预订餐厅桌位，成功返回订单号，失败返回错误原因
    def reserve_restaurant(self, restaurant_id: str, time: str, party_size: int, contact: str = "") -> dict:
        restaurant = next((item for item in self.data.restaurants if item.restaurant_id == restaurant_id), None)
        if not restaurant or not restaurant.current_available or party_size > restaurant.max_party_size:
            return {"success": False, "error": "该时段已无可用桌位"}
        return {
            "success": True,
            "order_id": f"RES_{restaurant_id}_{time.replace(':', '')}",
            "restaurant_name": restaurant.name,
            "reserved_time": time,
            "hold_minutes": 15,
            "note": "到店请报订单号",
        }

    # 预订活动门票
    def book_activity_ticket(self, poi_id: str, time: str, party_size: int, members: list[dict]) -> dict:
        poi = next((item for item in self.data.pois if item.poi_id == poi_id), None)
        if not poi or not poi.current_available:
            return {"success": False, "error": "该活动当前不可订票"}
        return {
            "success": True,
            "order_id": f"TKT_{poi_id}_{time.replace(':', '')}",
            "ticket_count": party_size,
            "entry_time": time,
            "total_price": poi.price_per_person * party_size,
            "cancel_policy": "入场前可退",
        }
