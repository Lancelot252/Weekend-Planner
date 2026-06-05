# 打车工具：Mock 网约车叫车
from __future__ import annotations

# 模拟叫车，返回固定司机和预估费用
class RideTool:
    # 返回 Mock 订单信息
    def book_ride(self, from_location: str, to: str, time: str) -> dict:
        return {
            "success": True,
            "order_id": f"RIDE_{time.replace(':', '')}",
            "driver": "王师傅",
            "vehicle": "白色卡罗拉",
            "pickup_time": time,
            "estimated_fare": 28,
            "from": from_location,
            "to": to,
        }
