# Demo 模拟系统测试报告

## 2026-05-31 自定义资源请求覆盖回归

- 聚焦命令：`./.venv/bin/python -m pytest tests/test_demo_mock_provider.py::test_demo_mock_common_food_requests_have_local_district_coverage tests/test_demo_mock_provider.py::test_demo_mock_common_activity_requests_have_local_district_coverage tests/test_demo_mock_provider.py::test_demo_mock_restaurant_search_prioritizes_explicit_food_preference tests/test_demo_mock_provider.py::test_demo_mock_poi_search_prioritizes_explicit_activity_preference -q`，随主链回归一起运行，资源覆盖相关用例通过。
- 覆盖请求包括天河/番禺/越秀/白云的日料、轻食、拉面，以及 KTV、桌游、台球、手作、保龄球、咖啡等显式活动偏好。
- 数据校验：`./.venv/bin/python scripts/validate_demo_data.py`，结果 `ALL VALIDATIONS PASSED`，availability 覆盖全部新增 POI 和餐厅。

## 2026-05-28 车辆预约时间语义测试

- `test_demo_mock_ride_success_returns_stable_random_vehicle_details` 调整为覆盖预约车辆语义：返回 `scheduled_pickup_time`，不返回 `pickup_eta_minutes`，详情不再包含“分钟后”。
- 专项命令：`.venv/bin/python -m pytest tests/test_demo_mock_provider.py::test_demo_mock_ride_success_returns_stable_random_vehicle_details tests/test_executor.py::test_executor_book_ride_returns_vehicle_details_and_uses_idempotency_key tests/test_frontend_contract.py::test_frontend_execution_surfaces_ride_booking_vehicle_details -q`，结果 `3 passed in 0.36s`。
- 回归命令：`.venv/bin/python -m pytest tests/test_demo_mock_provider.py::test_demo_mock_ride_dispatch_failure_returns_fallback_mode_under_bad_weather tests/test_demo_mock_provider.py::test_demo_mock_ride_success_returns_stable_random_vehicle_details tests/test_executor.py tests/test_agent_core_graphs.py tests/test_frontend_contract.py -q`，结果 `33 passed in 0.71s`。

## 2026-05-27 打车预约车辆信息测试

- 新增 `test_demo_mock_ride_success_returns_stable_random_vehicle_details`，覆盖打车成功时返回司机、脱敏电话、车牌、车型、预约上车时间和费用，并确认不再使用固定 `Demo Driver / Demo EV`。
- 验证同一 `idempotency_key` 重复调用保持车辆信息一致，不同步骤 key 生成不同模拟车辆。
- 回归命令：`.venv/bin/python -m pytest tests/test_demo_mock_provider.py::test_demo_mock_ride_dispatch_failure_returns_fallback_mode_under_bad_weather tests/test_demo_mock_provider.py::test_demo_mock_ride_success_returns_stable_random_vehicle_details tests/test_executor.py tests/test_agent_core_graphs.py tests/test_frontend_contract.py -q`。
- 结果：`33 passed in 1.09s`。

## 2026-04-29 初始验证（已压缩）

- `scripts/validate_demo_data.py` 通过。POI、餐厅、区域、可用性数据数量和 ID 引用一致性校验通过。
- `tests/test_demo_mock_provider.py` 全部通过（含美团风格字段、搜索排序、订座接口、乱码检测）。
- 全量 pytest 18 个用例通过。

---

# 2026-05-04 Agent 可见证据增强测试

- 验证 POI 搜索返回 `agent_evidence`（偏好命中、适配理由、质量/风险/平台信号）。
- 验证可用性接口返回 `requested_time_available`、`nearest_available_slot`、`platform_pressure`。
- Planner 将当前请求约束传入 demo_mock 搜索层。
- 全量 pytest 23 个用例通过。

# 2026-05-04 评论趋势模拟测试

- 餐厅和 POI 包含 `last_7_days`、`last_30_days`、`last_180_days` 评论趋势窗口。
- 搜索结果的 `agent_evidence.quality_signals` / `risk_signals` 含评论趋势。
- 全量 pytest 23 个用例通过。

# 2026-05-07 模拟地图路线服务测试

- 新增 `tests/test_demo_mock_provider.py::test_demo_mock_estimates_map_routes_from_business_area_network`。
- 验证 `DemoMockProvider.estimate_route()` 可从“海淀中关村”到 `r_001` 生成 `demo_map_v1` 路线，返回距离、耗时、路线摘要、拥堵等级和高置信度。

## 2026-05-07 多方案交通测试

- 命令：`python -m pytest tests/test_demo_mock_provider.py tests/test_plan_tree.py tests/test_frontend_contract.py tests/test_ranker.py`
- 结果：15 passed。
- 覆盖：`estimate_route()` 至少返回 `taxi` 和 `walk`，且仅一个 option 标记为推荐；每个 option 均含距离、耗时、路线摘要和拥堵等级。
- 本次相关测试：`python -m pytest tests/test_demo_mock_provider.py tests/test_plan_tree.py`，结果 `10 passed`。
- 全量测试：`python -m pytest tests`，结果 `35 passed in 6.12s`。

## 2026-05-09 天气模拟 API 测试

- 新增 `tests/test_demo_mock_provider.py::test_demo_mock_weather_api_and_evidence_affect_planning_context`，验证 `get_weather_forecast()` 返回 `demo_weather_v1`、天气风险、室内偏置和行程建议。
- 验证雨天时户外 POI 的 `agent_evidence.weather_fit` 包含户外风险和负向分数修正，室内餐厅包含天气可控性质量信号。
- 新增 `tests/test_demo_mock_provider.py::test_demo_mock_weather_changes_transport_recommendation`，验证雨天交通估算不会推荐长距离步行，并在路线/原因中解释天气影响。
- `scripts/validate_demo_data.py` 新增 `weather.json` 结构校验。
- 本次数据校验：`python scripts/validate_demo_data.py`，结果 `ALL VALIDATIONS PASSED`。
- 本次相关测试：`python -m pytest tests/test_demo_mock_provider.py`，结果 `8 passed`。
- 本次回归测试：`python -m pytest tests/test_planner.py tests/test_plan_tree.py tests/test_frontend_contract.py tests/test_ranker.py`，结果 `17 passed`。
- Python Agent 入口验证：`Agent.demo_mock_weather({region,district,time})` 返回 `demo_weather_v1 high True`。
- Node 路由语法验证：`node --check server/routes/demoMock.js` 通过。

## 2026-05-13 广州真实地点与高德路线测试

- 数据校验：`python scripts/validate_demo_data.py` 通过，确认广州五区齐全、POI/餐厅均含 `geo.amap_location`、坐标落在广州范围内、无乱码标记。
- Mock 单元测试：`python -m pytest tests/test_demo_mock_provider.py tests/test_amap_client.py -q` 通过，结果 `11 passed`。
- 高德抽样测试：`python -m pytest tests/test_amap_demo_routes.py -q` 通过，结果 `2 passed`；抽样覆盖天河、越秀、海珠、番禺、白云五区的 POI -> 餐厅驾车与步行路线。
- 全量回归：`python -m pytest -q` 通过，结果 `58 passed`。

## 2026-05-13 城市源元数据测试

| 项目 | 结果 | 说明 |
| --- | --- | --- |
| 城市源默认值 | 通过 | `DemoMockProvider.city_sources()` 返回广州默认源和天河默认区 |
| 五区覆盖 | 通过 | 天河、越秀、番禺、海珠、白云均包含高德 adcode 与默认商圈 |

## 2026-05-13 城市/区二级选择与全城规划测试

- 执行 `python -m pytest tests/test_demo_mock_provider.py tests/test_frontend_contract.py`：13 passed。
- 覆盖 `district="all"` 城市范围搜索：POI/餐厅召回覆盖广州五个区，区域元数据返回全城区列表。
- 覆盖前端契约：计划请求使用 `district="all"` 时仍能返回首层 3 个节点，并写入 `memory/regions/guangzhou/all/...` 作用域。
- 执行 `npm.cmd run build`：Vite production build 成功。
- 浏览器自动验证受阻：Playwright MCP 找不到本机 Chrome (`chrome.exe`)，未执行页面截图；未安装新浏览器依赖。

## 2026-05-17 位置锚点标准化切片测试

- 执行命令：`python -m pytest tests/test_demo_mock_provider.py::test_resolve_location_anchor_can_cross_district_for_current_intent tests/test_demo_mock_provider.py::test_resolve_location_anchor_returns_standardized_amap_area_context_when_local_resource_missing -q`
- 结果：`2 passed`。
- 覆盖范围：
	- 既有本地跨区锚点解析仍然可用，`中山大学` 继续命中海珠区真实 demo POI。
	- 当本地资源未命中时，若注入高德客户端，`resolve_location_anchor()` 会返回 area 级标准化位置上下文，包含 `location`、`adcode`、`city_code`、`district_name` 与 `business_area`。
- 备注：该测试使用 fake Amap client，不依赖真实外网或当前本机 Key 状态；目的是验证“本地优先 + 高德标准化回退”这一代码路径。

## 2026-05-17 动态状态与失败兜底测试

- 执行命令：`python -m pytest tests/test_demo_mock_provider.py tests/test_amap_demo_routes.py -q`
- 结果：`21 passed`。
- 新增覆盖：
	- 订座成功后再次查询同一餐厅时段，可见 `remaining_capacity` 下降、`active_orders` 上升。
	- 雨天和订单堆积会同步抬高目的地 `queue_minutes` / `platform_pressure`，并进入路线摘要与推荐理由。
	- 同一时段容量耗尽时，订座接口返回 `status=unavailable`、`fallback_slot` 与 `retryable=true`。
	- 恶劣天气下打车接口返回 `status=dispatch_failed`、`fallback_mode=metro` 与重试建议。
- 回归确认：真实高德路线测试 `tests/test_amap_demo_routes.py` 继续通过，说明新增可用性/排队联动未破坏已有高德路线链路。

## 2026-05-22 广州 Mock 数据增量重建测试

- 数据重建：执行 `python scripts/generate_guangzhou_demo_data.py`，脚本成功完成重建，无语法或运行时错误。
- 质量校验：执行 `python scripts/validate_demo_data.py`，结果 `ALL VALIDATIONS PASSED`。
- 校验摘要：
	- POI `250` 条，餐厅 `105` 条，五区覆盖完整。
	- 分区统计：POI `{'baiyun': 14, 'haizhu': 193, 'panyu': 14, 'tianhe': 15, 'yuexiu': 14}`；餐厅 `{'baiyun': 9, 'haizhu': 69, 'panyu': 9, 'tianhe': 9, 'yuexiu': 9}`。
	- 时段多样性：POI `8` 种模板，餐厅 `6` 种模板，天气建议 `5` 种模板。
	- 商圈路线锚点 `26` 个，已与资源商圈集合完全对齐。
- 关键回归：执行 `python -m pytest tests/test_demo_mock_provider.py`，结果 `19 passed`。
- 主链规划回归：执行 `python -m pytest tests/test_plan_tree.py`，结果 `51 passed`。
- 外部候选相关回归已恢复：
	- 番禺附近备选稀疏场景重新触发 `poi_around` 外部 fallback。
	- 显式“桌游/互动体验”请求重新优先注入外部活动资源。
	- 缺失营业信息的外部活动重新会阻断主链 ready 状态。
- 环境性风险：执行 `python -m pytest tests/test_amap_demo_routes.py` 时，1 个用例因当前环境访问高德接口出现 SSL/网络异常 `EOF occurred in violation of protocol (_ssl.c:992)` 失败，另 1 个用例通过。该失败发生在真实外部请求阶段，不是本次 demo 数据结构或本地路线回退逻辑导致的回归。

## 2026-05-22 五区精确平衡测试

- 数据重建：执行 `python scripts/generate_guangzhou_demo_data.py`，成功输出五区精确平衡后的数据集。
- 质量校验：执行 `python scripts/validate_demo_data.py`，结果 `ALL VALIDATIONS PASSED`。
- 当前规模：POI `1000` 条、餐厅 `400` 条。
- 分区结果：
	- POI `{'baiyun': 200, 'haizhu': 200, 'panyu': 200, 'tianhe': 200, 'yuexiu': 200}`。
	- 餐厅 `{'baiyun': 80, 'haizhu': 80, 'panyu': 80, 'tianhe': 80, 'yuexiu': 80}`。
- 多样性结果：POI 时段模板 `8` 种，餐厅时段模板 `6` 种，天气建议模板 `5` 种，地图锚点 `26` 个。
- Provider 回归：执行 `python -m pytest tests/test_demo_mock_provider.py`，结果 `19 passed`。
- Plan tree 回归：执行 `python -m pytest tests/test_plan_tree.py`，结果 `51 passed`。
- 兼容性结论：
	- `a_001 / a_008 / a_009 / r_001` 等关键 fixture 仍保持旧测试依赖语义。
	- 显式活动插入、外部活动 fallback、主链生成和天河亲子餐厅头部排序均保持可用。

## 2026-05-22 高德真实导入接入测试

- 高德连通性修复：执行项目内 `AmapClient.poi_search()` 抽样查询 `广州塔`，成功返回真实 POI 结果，确认 `trust_env=False` 已绕过当前环境代理/TLS 干扰。
- 真实种子导入：执行 `python scripts/import_guangzhou_amap_data.py --poi-pages 1 --restaurant-pages 1`，成功生成 `demo_mock/data/amap_real_guangzhou.json`。
- 导入种子规模：POI `715` 条、餐厅 `369` 条；分区分布分别为：
	- POI `{'baiyun': 151, 'haizhu': 118, 'panyu': 107, 'tianhe': 160, 'yuexiu': 179}`
	- 餐厅 `{'baiyun': 62, 'haizhu': 74, 'panyu': 57, 'tianhe': 91, 'yuexiu': 85}`
- 最终数据重建：执行 `python scripts/generate_guangzhou_demo_data.py`，成功将真实导入骨架并入五区平衡数据集。
- 最终来源占比：
	- POI `{'seed_curated_v1': 208, 'amap_import_v1': 553, 'synthetic_balanced_target_v2': 197, 'synthetic_balanced_demo_v1': 42}`
	- 餐厅 `{'seed_curated_v1': 77, 'amap_import_v1': 269, 'synthetic_balanced_target_v2': 26, 'synthetic_balanced_demo_v1': 28}`
- 数据校验：执行 `python scripts/validate_demo_data.py`，结果 `ALL VALIDATIONS PASSED`。
- Provider 回归：执行 `pytest tests/test_demo_mock_provider.py`，结果 `19 passed`。
- Plan tree 回归：执行 `pytest tests/test_plan_tree.py`，结果 `51 passed`。
- 行为回归结论：
	- 真实导入后，既有“中山大学”本地锚点解析仍优先命中本地 curated POI。
	- 番禺 `a_010` 附近外部活动 fallback 继续可触发，外部资源会写入 memory registry。
	- 五区数量平衡、亲子供给下限、天气/路线/可用性跨文件一致性均未被真实导入破坏。

## 2026-05-22 纯真实输出测试

- 数据重建：执行 `python scripts/generate_guangzhou_demo_data.py`，脚本成功输出纯真实数据集，不再生成 `synthetic_balanced_target_v2` 尾巴。
- 当前来源分布：
	- POI `{'seed_curated_v1': 208, 'amap_import_v1': 778}`
	- 餐厅 `{'seed_curated_v1': 77, 'amap_import_v1': 319}`
- 当前总量与分区覆盖：
	- POI `986` 条，分区 `{'baiyun': 198, 'haizhu': 195, 'panyu': 199, 'tianhe': 195, 'yuexiu': 199}`
	- 餐厅 `396` 条，分区 `{'baiyun': 79, 'haizhu': 80, 'panyu': 80, 'tianhe': 79, 'yuexiu': 78}`
- 数据校验：执行 `python scripts/validate_demo_data.py`，结果 `ALL VALIDATIONS PASSED`。
- Provider + Plan tree 回归：执行 `pytest tests/test_demo_mock_provider.py tests/test_plan_tree.py`，结果 `70 passed`。
- 兼容性结论：在去掉最后 synthetic 补量后，广州五区覆盖、亲子供给、多样性、坐标有效性、availability 引用、路线锚点一致性以及主链行为均保持通过。

## 2026-05-30 桌游资源补齐验证

- 天河补充资源 `a_curated_boardgame_tianhe` 已写入 `pois.json`，包含 `business_area=天河路片区`、可信坐标、桌游/主机游戏标签和 `experience_family=board_game_social`。
- `availability.json` 已补充该资源的午后与晚间可用时段，计划生成可在无外部高德返回时直接使用本地资源满足桌游请求。
- 关联验证通过 `tests/test_plan_tree.py::test_local_board_game_resource_satisfies_explicit_request_without_amap` 与 `evals/cases/board_game_dinner.json` 的 `required_activity_terms=["桌游"]` 覆盖。

## 2026-05-30 显式要求召回与本地执行验证

- 新增 `test_demo_mock_restaurant_search_prioritizes_explicit_food_preference`，覆盖天河拉面、全城日料、全城火锅、全城小面、全城烤肉等自定义餐食要求，确认显式命中资源优先返回。
- 新增 `test_demo_mock_poi_search_prioritizes_explicit_activity_preference`，覆盖桌游与阅读等活动偏好，确认真实匹配 POI 不再被泛化商场或普通活动挤掉。
- 执行链路通过 `test_executor_executes_local_restaurant_and_activity_bookings` 覆盖本地餐厅订座与活动票务，结果返回 `RES_*` / `TKT_*`，不再进入 `unsupported_actions`。
- 回归命令：`.venv/bin/python -m pytest tests/test_executor.py tests/test_agent_core_graphs.py tests/test_plan_tree.py tests/test_parser.py tests/test_frontend_contract.py tests/test_demo_mock_provider.py -q`，结果 `178 passed in 10.31s`。
- 全量回归：`.venv/bin/python -m pytest -q`，结果 `239 passed in 23.63s`。

## 2026-05-31 本地库补强测试

- 新增 `test_demo_mock_common_food_requests_have_local_district_coverage`，覆盖天河日料/轻食、番禺日料/拉面、越秀日料、白云日料均有本地候选。
- 新增 `test_demo_mock_common_activity_requests_have_local_district_coverage`，覆盖 KTV、桌游、台球、手作、保龄球等活动在目标区有本地候选。
- 聚焦验证：`.venv/bin/python -m pytest tests/test_demo_mock_provider.py::test_demo_mock_common_food_requests_have_local_district_coverage tests/test_demo_mock_provider.py::test_demo_mock_common_activity_requests_have_local_district_coverage -q`，结果 `2 passed`。
- 数据校验：`.venv/bin/python scripts/validate_demo_data.py` 通过，当前 POI `993`、餐厅 `402`，availability、坐标、商圈锚点均一致。

## 2026-05-31 真实链路数据一致性复验

- 真实链路发现 `amap_*` 短 ID 与本地 `a_amap_*` availability key 不一致后，执行层已做 canonical 归一化；无需额外复制 availability 记录，避免同一真实资源多份数据。
- 数据校验：`.venv/bin/python scripts/validate_demo_data.py` 通过，确认 POI `993`、餐厅 `402`、availability 引用、坐标和商圈锚点仍一致。

## 2026-05-31 拉面咖啡召回回归

- `test_demo_mock_restaurant_search_prioritizes_explicit_food_preference` 增加番禺拉面、番禺日料，确认当前区本地候选能直接满足“想吃日式拉面”。
- `test_demo_mock_poi_search_prioritizes_explicit_activity_preference` 增加番禺咖啡，确认“咖啡馆坐坐”可召回真实咖啡/书店复合休憩资源。
- 关联验证随后端指定回归执行：`.venv/bin/python -m pytest tests/test_parser.py tests/test_plan_tree.py tests/test_planner.py tests/test_demo_mock_provider.py tests/test_account_memory.py tests/test_frontend_contract.py -q`，结果 `194 passed in 10.18s`。

## 2026-05-31 餐饮覆盖矩阵与外部餐厅验证

- 新增外部餐厅 provider 测试，mock 高德返回餐厅 POI 后确认后端会归一化为 `r_amap_*`、保留菜系匹配、缓存并参与主线资源选择。
- 覆盖矩阵校验通过：当前数据为 POI `993`、餐厅 `403`，常见自定义餐饮和活动请求覆盖存在，所有广州记录具备可用高德坐标。
- 外部餐厅缺营业时间时使用保守默认营业时间参与人工导航；外部活动 POI 仍要求营业时间，避免活动计划误确认。
- 数据校验命令：`./.venv/bin/python scripts/validate_demo_data.py`，结果 `ALL VALIDATIONS PASSED`。
- 关联指定回归：`./.venv/bin/python -m pytest tests/test_parser.py tests/test_planner.py tests/test_plan_tree.py tests/test_demo_mock_provider.py tests/test_executor.py tests/test_account_memory.py tests/test_frontend_contract.py -q`，结果 `218 passed in 45.47s`。

## 2026-06-01 可用性与天气执行策略验证

- `AvailabilityService` 支持在节点 `time_window` 内把非精确时间对齐到最近可用时段，并保留 `requested_time` / `resolved_time` 供执行页展示。
- `availability.json` 与 `pois.json` 已补齐确认型活动资源 `a_012` 的 `14:30` 可预约时段，覆盖 `14:13 -> 14:30` 同窗对齐。
- 超出同一时间窗的最近时段不再硬失败，执行层会返回 `use_slot:<time>` 决策选项，等待用户一次性确认。
- `MobilityService` 与 `MapService` 共用极端天气运力判断：雷阵雨不阻断短途打车，台风/红色预警/强对流等极端风险才进入派单恢复决策。
- 数据校验：`.venv/bin/python scripts/validate_demo_data.py`，结果 `ALL VALIDATIONS PASSED`，当前 POI `993`、餐厅 `403`、availability 引用一致。
- Provider 聚焦验证随全量回归执行通过，相关覆盖包含时段补齐、同窗最近时段对齐、满档 fallback、雷阵雨打车成功。
