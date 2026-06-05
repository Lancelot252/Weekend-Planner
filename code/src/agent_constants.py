NEARBY_ALTERNATIVE_RADIUS_M = 1000
NEARBY_ALTERNATIVE_FALLBACK_RADIUS_M = 1500
MAIN_CHAIN_FAR_DISTANCE_M = 8000
MAIN_CHAIN_FAR_DURATION_MIN = 35
MAIN_CHAIN_BACKTRACK_NEAR_M = 2000
MAIN_CHAIN_NEARBY_DISTANCE_M = 3000
MAIN_CHAIN_NEARBY_DURATION_MIN = 15
MAIN_CHAIN_MAX_TOTAL_TRANSPORT_RATIO = 0.3
SINGLETON_EXPERIENCE_FAMILIES = {"coffee_tea_light"}
SPURIOUS_ACTIVITY_RESOURCE_TERMS = (
    "酒店",
    "宾馆",
    "公馆",
    "住宅",
    "商务住宅",
    "写字楼",
    "停车场",
    "火车站",
    "出站口",
    "医疗保健",
    "医疗保健服务场所",
    "水站",
    "快印",
    "公话",
    "摩托",
    "汽车服务",
)
TRUSTED_AMAP_LOCATION_SOURCES = {
    "amap_web_service",
    "amap_verified",
    "amap_place_text_v1",
    "amap_around_v1",
    "external_amap_poi",
}
PUBLIC_TEXT_REPLACEMENTS = {
    "按时间窗补入一次正餐节点。": "已为本次行程补充用餐安排，保证行程覆盖用餐时间。",
    "按时间窗补入一次正餐节点": "已为本次行程补充用餐安排，保证行程覆盖用餐时间",
    "补入必需正餐节点": "补充用餐安排",
    "demo_map_v1": "",
    "demo_map_v2_guangzhou": "",
    "fallback": "",
    "高德失败": "路线暂按本地信息估算",
}
NON_MEAL_RESTAURANT_TERMS = (
    "霸王茶姬",
    "茶饮",
    "奶茶",
    "饮品",
    "咖啡",
    "coffee",
    "cafe",
    "甜品",
    "小吃",
    "酒吧",
    "bar",
    "轻食",
)
FAR_ROUTE_ALLOW_TERMS = (
    "跨区",
    "远一点",
    "远也可以",
    "远一些",
    "全城",
    "城市探索",
    "特地去",
)
DUPLICATE_EXPERIENCE_ALLOW_TERMS = (
    "咖啡探店",
    "咖啡店巡礼",
    "多家咖啡",
    "多喝几家",
    "多家茶饮",
    "茶饮探店",
)
