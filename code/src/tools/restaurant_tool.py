# 餐厅搜索工具
from __future__ import annotations

from .mock_data import MockData, MockRestaurant

# 按区域、人数、饮食偏好、亲子需求过滤餐厅，并加权排序
class RestaurantTool:
    def __init__(self, data: MockData):
        self.data = data

    # 返回符合条件的餐厅，饮食偏好匹配项加权
    def search_restaurants(
        self,
        region: str,
        district: str,
        party_size: int,
        diet_preferences: list[str] | None = None,
        child_friendly_required: bool = False,
    ) -> list[MockRestaurant]:
        diets = set(diet_preferences or [])
        results = []
        for restaurant in self.data.restaurants:
            if restaurant.region != region or restaurant.district != district:
                continue
            if party_size > restaurant.max_party_size or not restaurant.current_available:
                continue
            if child_friendly_required and not restaurant.child_friendly:
                continue
            score = restaurant.rating_score
            score += 0.2 * len(diets.intersection(restaurant.dietary_options + restaurant.tags))
            results.append((score, restaurant))
        return [item for _, item in sorted(results, key=lambda pair: pair[0], reverse=True)]
