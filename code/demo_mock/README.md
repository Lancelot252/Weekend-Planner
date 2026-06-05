# Demo 模拟数据与接口

`demo_mock/` 是演示系统的模拟外部数据与模拟外部 API 层。它只模拟美团/大众点评风格的本地生活数据，不模拟 Agent 决策本身。

当前默认城市为广州，覆盖天河、越秀、番禺、海珠、白云五区。最终 `pois.json` 与 `restaurants.json` 已切换为纯真实实体输出：只保留仓库真实 seed 与高德公开导入种子，不再为凑整额外补 synthetic 尾巴。

## 数据文件

- `data/pois.json`：休闲玩乐、景点、公园、商圈等 POI 数据。
- `data/restaurants.json`：到店餐饮与外卖餐厅数据。
- `data/regions.json`：广州五区与商圈元数据。
- `data/availability.json`：餐厅订座、景点票务和排队状态。
- `data/users.json`：演示用户画像。
- `data/meituan_context.json`：基于公开资料抽象出的美团业务背景。
- `data/weather.json`：分区分时天气、风险等级和行程建议模拟数据。
- `data/map_routes.json`：广州商圈路线锚点与本地估算矩阵。
- `data/amap_real_guangzhou.json`：高德公开 POI/餐厅导入种子池。

## 当前数据边界

以下字段可视为真实实体信息：名称、地址、坐标、行政区、商圈、基础分类、外部资源 ID。

以下字段仍为演示模拟或规则补全：排队时间、可用性、天气、路线摘要、评论趋势、平台热度、团购、外卖、销量、运营指标，以及公开源缺失时保守补入的部分评分、营业时间、价格和适配标签。

也就是说，这套 mock 现在强调“实体真实”，而不是“经营数据全部真实”。

## 贴近真实平台的字段

数据保留原有字段，同时补充更接近美团数据库/开放平台常见建模的字段：

- 商户标识：`meituan_poi_id`、`dianping_shop_id`
- 业务线：`business_line`，例如到店餐饮、餐饮外卖、景点门票、休闲玩乐
- 分类与商圈：`category_v1`、`category_v2`、`business_area`、`geo`
- 口碑与热度：`rating_score`、`rating_count`、`monthly_sales`、`monthly_interest`
- 评论趋势：`review_trends`，包含近 7 天、30 天、180 天的正向/负向趋势摘要
- 交易供给：`group_buy_deals`、`ticket_deals`、`delivery`
- 商户运营：`merchant_metrics`、`platform_badges`、`business_status`

这些字段来自公开业务形态抽象，不包含真实美团内部数据库、私有商户数据或受限 API 数据。

## 服务接口

- `CatalogService.search_pois`
- `CatalogService.search_restaurants`
- `CatalogService.get_region_meta`
- `WeatherService.get_forecast`
- `AvailabilityService.check_availability`
- `BookingService.reserve_restaurant`
- `BookingService.book_activity_ticket`
- `MobilityService.book_ride`
- `MessagingService.send_message`

## 动态状态与失败兜底

`runtime_state.py` 为当前 `DemoMockProvider` 实例维护运行时状态。它不会改写磁盘 JSON，但会在内存里记录：

- 某个餐厅/POI 时段已经被预订了多少容量；
- 当前时段已有多少活动订单；
- 后续再次查询可用性时的剩余容量。

因此，`check_availability()` 现在除了原有字段，还会返回 `total_capacity`、`remaining_capacity` 和 `active_orders`。`reserve_restaurant()` / `book_activity_ticket()` 成功后会立即影响同一时段的下一次查询结果。

预订与出行服务也新增了可演示失败链路：

- 当目标时段余量不足时，订座/订票接口返回 `status="unavailable"`、`fallback_slot` 和 `retryable`；
- 当天气风险高、运力紧张时，打车接口返回 `status="dispatch_failed"`，并给出 `fallback_mode="metro"` 与重试建议。

这样可以在 demo 中真实展示“执行失败后如何改约/改交通”，而不是只返回成功样本。

`DemoMockProvider` 在 `provider.py` 中统一暴露这些服务，并新增 `business_context()` 用于读取公开业务背景，`get_weather_forecast()` 用于读取天气模拟 API。

## 天气模拟

`WeatherService` 会按地区和时间返回 `weather_provider`、当前天气、分时预报、风险等级、`planning_advice` 与 `activity_bias`。Planner 会把天气上下文传入 POI/餐厅搜索层，搜索结果的 `agent_evidence.weather_fit` 会标注：

- 是否户外；
- 雨天/大风/高温/高 UV 对行程的风险；
- 是否建议缩短户外停留、减少露天步行或切换室内兄弟选项；
- 对候选排序的分数修正。

地图路线估算会同步参考天气，在雨天降低长距离步行推荐权重，并在交通说明中给出天气原因。

## Agent 可见证据

搜索接口会在每个 POI 或餐厅结果上附加 `agent_evidence`，用于让 Planner/LLM 看到更接近真实本地生活平台的决策依据：

- `matched_preferences`：当前请求命中的偏好。
- `fit_reasons`：场景、预算、距离、亲子/订座等适配理由。
- `quality_signals`：评分、评价量、近 30 天热度、近期正向标签和评论趋势好评。
- `risk_signals`：等位、人流、预算、时段不可锁定、近期负向标签和评论趋势风险。
- `weather_fit`：天气适配、户外风险、室内可控性与建议调整。
- `platform_signals`：会员、团购、门票、外卖等平台供给信号。
- `availability_hint`：目标时间或可选时段提示。
- `scenario_score`：搜索层场景加权分，用于候选召回排序。

这部分只做证据压缩和候选排序，不生成最终计划，不替代 Python Agent 的解析、规划、排序和重评估逻辑。

## 评论趋势

`review_trends` 是基于本地模拟数据生成的评论趋势摘要，不调用真实美团数据，也不调用大模型。生成依据包括：评分、近 30 天热度、正向标签、负向标签、排队时间、人流等级和亲子/场景属性。

每个资源包含：

- `last_7_days`：近期变化，适合展示“最近排队变长/近期好评集中”。
- `last_30_days`：月度口碑与热度，适合展示当前状态。
- `last_180_days`：长期稳定性，适合和短期风险做对比。
- `trend_direction`：`stable_positive` 或 `rising_risk`，表示整体趋势方向。

搜索结果会把评论趋势折叠进 `agent_evidence`，例如：

- `quality_signals` 中出现“近 7 天好评：低脂选择多、上菜快”。
- `risk_signals` 中出现“近 7 天风险：周末等位时间较长、晚餐高峰等位约 25 分钟”。

## 后续扩充建议

- 增加库存/排队波动脚本，用于展示 Monitor 动态重评估。
- 增加跨商圈交通耗时矩阵，用于展示路线可执行性判断。
- 增加多用户画像对照样本，用于展示个性化能力。
- 增加失败样本和兜底资源，用于展示预订失败后的替代方案。

## 数据来源依据

本次建模参考了公开资料中的聚合指标：2024 年美团年交易用户数超过 7.7 亿、年活跃商户数 1450 万、核心本地商业收入 2502 亿元、外卖日订单峰值 9800 万单、到店业务订单同比增长超过 65%、美团闪购合作商户与品牌规模等。

## 生成与校验

```bash
python scripts/import_guangzhou_amap_data.py
python scripts/generate_guangzhou_demo_data.py
python scripts/validate_demo_data.py
python -m pytest tests/test_demo_mock_provider.py
```
