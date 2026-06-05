# POI（活动/景点）搜索工具
from __future__ import annotations

from .mock_data import MockData, MockPOI

# 按区域、类别、适用场景过滤 Demo 数据库中的活动地点
class POITool:
    def __init__(self, data: MockData):
        self.data = data

    # 返回符合条件且当前可用的 POI，按评分降序
    def search_pois(
        self,
        region: str,
        district: str,
        category: str | None = None,
        suitable_for: str | None = None,
        exclude_ids: list[str] | None = None,
    ) -> list[MockPOI]:
        excluded = set(exclude_ids or [])
        results = []
        for poi in self.data.pois:
            if poi.region != region or poi.district != district or poi.poi_id in excluded:
                continue
            if category and poi.category != category:
                continue
            if suitable_for and suitable_for not in poi.suitable_for:
                continue
            if poi.current_available:
                results.append(poi)
        return sorted(results, key=lambda item: item.rating_score, reverse=True)
