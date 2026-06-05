# Mock 数据层：Demo 用的 POI 和餐厅数据（dataclass 定义 + 硬编码样本集）
from __future__ import annotations

from dataclasses import dataclass, field

# POI（活动/景点）数据结构
@dataclass(frozen=True)
class MockPOI:
    poi_id: str
    name: str
    category: str
    sub_category: str
    region: str
    district: str
    address: str
    tags: list[str]
    suitable_for: list[str]
    recommended_duration_min: int
    price_per_person: int
    current_available: bool
    available_slots: list[str]
    crowd_level: str
    rating_score: float
    recent_negative_tags: list[str] = field(default_factory=list)
    recent_positive_tags: list[str] = field(default_factory=list)
    nearby_poi_ids: list[str] = field(default_factory=list)

# 餐厅数据结构
@dataclass(frozen=True)
class MockRestaurant:
    restaurant_id: str
    name: str
    cuisine: str
    sub_cuisine: str
    region: str
    district: str
    address: str
    tags: list[str]
    dietary_options: list[str]
    price_per_person: int
    child_friendly: bool
    max_party_size: int
    current_available: bool
    available_times: list[str]
    queue_estimate_min: int
    rating_score: float
    recent_negative_tags: list[str] = field(default_factory=list)
    recent_positive_tags: list[str] = field(default_factory=list)
    signature_dishes: list[str] = field(default_factory=list)

# 预置北京天河/越秀和上海海珠的 Demo 数据
class MockData:
    def __init__(self):
        self.pois = [
            MockPOI(
                "a_023",
                "奇思妙想亲子乐园",
                "indoor_playground",
                "亲子乐园",
                "guangzhou",
                "tianhe",
                "天河区中关村大街1号",
                ["亲子", "室内", "5岁以下友好", "有休息区"],
                ["family"],
                120,
                128,
                True,
                ["14:00", "14:30", "15:00"],
                "medium",
                4.7,
                ["周末人多"],
                ["卫生好", "工作人员响应快"],
                ["r_045", "r_067"],
            ),
            MockPOI(
                "a_012",
                "小天才科学馆",
                "museum",
                "儿童科学馆",
                "guangzhou",
                "tianhe",
                "天河区科学院南路8号",
                ["亲子", "室内", "互动展"],
                ["family", "friends"],
                110,
                105,
                True,
                ["14:30", "15:00"],
                "low",
                4.6,
                [],
                ["互动性强", "讲解友好"],
                ["r_067"],
            ),
            MockPOI(
                "a_101",
                "亮马河城市漫步",
                "citywalk",
                "河边散步",
                "guangzhou",
                "yuexiu",
                "越秀区亮马河畔",
                ["户外", "citywalk", "拍照"],
                ["friends", "solo"],
                90,
                0,
                True,
                ["14:00", "16:00"],
                "low",
                4.5,
                ["天气影响"],
                ["路线轻松"],
                ["r_201"],
            ),
            MockPOI(
                "a_301",
                "海珠书店漫游",
                "bookstore",
                "书店咖啡",
                "guangzhou",
                "haizhu",
                "海珠区南京西路100号",
                ["室内", "安静", "咖啡"],
                ["solo", "friends"],
                80,
                45,
                True,
                ["14:00", "15:00"],
                "low",
                4.4,
                [],
                ["环境安静"],
                ["r_301"],
            ),
        ]
        self.restaurants = [
            MockRestaurant(
                "r_045",
                "山海轻食",
                "创意菜",
                "低脂融合菜",
                "guangzhou",
                "tianhe",
                "天河区中关村大街5号",
                ["低脂", "儿童友好", "有包间", "可预约"],
                ["减脂", "低油低糖", "高蛋白"],
                120,
                True,
                8,
                True,
                ["17:00", "17:30", "18:00"],
                25,
                4.5,
                ["周末等位时间长"],
                ["低脂", "上菜快", "环境安静"],
                ["香煎三文鱼", "藜麦沙拉"],
            ),
            MockRestaurant(
                "r_067",
                "花间粤菜",
                "粤菜",
                "清淡粤菜",
                "guangzhou",
                "tianhe",
                "天河区科学院南路12号",
                ["清淡", "儿童友好", "可预约"],
                ["低油", "低糖"],
                130,
                True,
                10,
                True,
                ["17:00", "17:30", "18:30"],
                8,
                4.6,
                [],
                ["包间多", "排队短"],
                ["清蒸鱼", "白灼时蔬"],
            ),
            MockRestaurant(
                "r_201",
                "河岸小馆",
                "西餐",
                "轻正餐",
                "guangzhou",
                "yuexiu",
                "越秀区亮马河路20号",
                ["景观位", "可预约"],
                ["低脂"],
                160,
                False,
                6,
                True,
                ["18:00", "18:30"],
                12,
                4.4,
                ["露台看天气"],
                ["景观好"],
                ["烤鸡沙拉"],
            ),
            MockRestaurant(
                "r_301",
                "海珠日料亭",
                "日料",
                "定食",
                "guangzhou",
                "haizhu",
                "海珠区南京西路120号",
                ["安静", "一人食", "可预约"],
                ["低脂", "高蛋白"],
                118,
                False,
                4,
                True,
                ["17:30", "18:00"],
                5,
                4.5,
                [],
                ["出餐稳定"],
                ["刺身定食"],
            ),
        ]
