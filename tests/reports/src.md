# Python Agent 测试报告

## 2026-06-03 长期记忆生成门禁

- 红灯覆盖：新增反馈门禁测试，确认中性评价只保存 `trip_feedback_raw` 过往评价，不进入 `read_recent_history()`；明确“下次/希望/少排队/少换乘”等信号才生成 `memory_effect="active"` 的长期记忆。
- 红灯覆盖：新增低置信晋升测试，确认 `confidence >= 0.70` 可生成 active memory，但低于 `0.80` 不自动更新结构化偏好/风格/画像。
- 红灯覆盖：新增手动 promote 测试，确认 `trip_feedback_raw` 可转为 active memory，重复调用不重复创建，并能被 Planner 最近记忆读取。
- 红灯覆盖：真实链路复现高置信 LLM 输出 `style=null` 时 `/api/feedback` 在记忆已写入后返回 500；新增单测确认无效画像数值会被跳过，接口保持 `status=ok`。
- 范围调整：旧版缺少 `memory_effect` 的既有记忆保留原样，不再做软迁移重判；新账号和新写入记录继续使用 `review_only / active` 新策略。
- 阶段回归：`./.venv/bin/python -m pytest tests/test_feedback.py tests/test_memory.py tests/test_frontend_contract.py -q`，结果 `53 passed in 1.24s`。
- HTTP 真实链路：当前账号 `u_3278274077_qq_com` 提交普通 4 星短评后 `promotion_status=review_only` 且 `read_recent_history()` 不返回该 raw；手动 promote 后生成 active memory 并进入 Planner 最近记忆；明确“下次希望少排队、少换乘”的评价自动生成 active memory；开启 `memory_paused=true` 后评价返回 `skipped_due_to_memory_paused=true` 且不新增 history。验证完成后已删除本轮临时 history，并恢复偏好/风格。
- 全量回归：`./.venv/bin/python -m pytest -q`，结果 `296 passed in 32.24s`。

## 2026-06-03 反馈与记忆全链路联动

- 红灯覆盖：新增 `tests/test_feedback.py` 覆盖未暂停记忆时写入计划反馈、真实评价原文、提炼记忆并更新偏好/风格/画像；覆盖 `memory_paused=true` 时只写计划快照、不追加账号 history；覆盖 LLM 提炼失败 fallback。
- 红灯覆盖：新增 `tests/test_memory.py` 覆盖 `read_history_items()` 保留 metadata，并在编辑/删除指定 history item 后重算行为画像。
- 阶段回归：`./.venv/bin/python -m pytest tests/test_feedback.py tests/test_memory.py tests/test_frontend_contract.py -q`，结果 `48 passed`。
- 覆盖范围：`POST /api/feedback` 的 `memory_update` 摘要、账号全局 `history.json` 原文/提炼双记录、暂停记忆跳过、history metadata 透传、单条编辑删除后的画像刷新。
- 全量回归：`./.venv/bin/python -m pytest -q`，结果 `291 passed in 31.58s`。
- 真实接口链路：当前账号 `u_3278274077_qq_com` 在 `http://127.0.0.1:3000/?screen=memory` 提交历史行程评价后，账号全局 history 保留 1 条 `trip_feedback_raw` 与 1 条 `trip_feedback_distilled`；随后生成新计划 `p_20260603111258483110`，`user_profile_snapshot.preferred_cuisine` 包含 `日料拉面`，行为画像为 `QEMA`、置信度 `92`。
- 暂停记忆验证：临时开启 `memory_paused=true` 后提交历史行程评价，`memory_update.skipped_due_to_memory_paused=true`，history 条数保持 `2 -> 2`，随后恢复原隐私开关。

## 2026-06-02 历史行程与评价反馈记忆联动

- 执行：`python -m pytest tests\test_memory.py tests\test_feedback.py tests\test_frontend_contract.py`
- 结果：41 passed。
- 完整回归：`python -m pytest tests` 在默认沙箱下为 281 passed / 2 failed，失败均为高德真实网络访问被拒；获准联网后单独执行 `python -m pytest tests\test_amap_demo_routes.py`，结果 2 passed。
- 覆盖：跨区历史行程扫描、历史行程详情读取、评价反馈写入计划快照与账号全局 `history.json`、`read_recent_history()` 合并 JSON/Markdown 历史。

## 2026-05-31 泛化正餐与账号隔离回归

- 红灯复现：`tests/test_plan_tree.py::test_generic_explicit_cuisine_meal_is_replaced_with_real_restaurant` 修复前抛出 `ValueError: unknown resource id for main chain step: 晚餐（日料）`。
- 修复后验证：`./.venv/bin/python -m pytest tests/test_plan_tree.py::test_generic_explicit_cuisine_meal_is_replaced_with_real_restaurant tests/test_account_memory.py::test_agent_account_store_uses_configured_memory_base_dir -q`，结果 `2 passed`。
- 资源覆盖回归：`./.venv/bin/python -m pytest tests/test_plan_tree.py::test_generic_explicit_cuisine_meal_is_replaced_with_real_restaurant tests/test_plan_tree.py::test_non_main_meal_seed_is_repaired_to_full_meal_restaurant tests/test_demo_mock_provider.py::test_demo_mock_common_food_requests_have_local_district_coverage tests/test_demo_mock_provider.py::test_demo_mock_common_activity_requests_have_local_district_coverage tests/test_demo_mock_provider.py::test_demo_mock_restaurant_search_prioritizes_explicit_food_preference tests/test_demo_mock_provider.py::test_demo_mock_poi_search_prioritizes_explicit_activity_preference -q`，结果 `6 passed`。
- 账号回归：`./.venv/bin/python -m pytest tests/test_account_memory.py -q`，结果 `8 passed`。
- 手动链路：使用测试 LLM 返回泛化 `晚餐（日料）` 主链，`generate_node` 生成 `ready`，实际绑定 `寿司郎(正佳广场店)晚餐 / r_curated_jp_tianhe_001`。
- 全量回归：`./.venv/bin/python -m pytest -q`，结果 `260 passed in 97.22s`。
- 数据校验：`./.venv/bin/python scripts/validate_demo_data.py`，结果 `ALL VALIDATIONS PASSED`，当前数据为 POI `993`、餐厅 `402`、availability 与资源 ID 全部一致。

## 2026-05-28 本地账号邮箱制校验

- 静态检查：`get_errors` 验证 `src/account_store.py` 与 `tests/test_account_memory.py`，结果均为无错误。
- 回归命令：`pytest tests/test_account_memory.py -q`，结果 `5 passed in 2.20s`。
- 覆盖点：新账号注册必须使用邮箱；注册后返回的 `account` 保留邮箱原值；内部 `user_id` 从邮箱生成安全 slug；邮箱账号可再次成功登录。

## 2026-05-28 本地 JSON 账号与初始化画像校验

- 静态检查：`get_errors` 验证 `src/account_store.py`、`src/models.py`、`src/main.py`、`src/agent.py`、`src/memory.py`，结果均为无错误。
- 覆盖点：本地账号注册、登录回退、本地 JSON 资料落盘、首次问卷答案写入、行为画像即时计算与账号风格同步。
- 当前未补新的 pytest 用例；本轮 Python 侧验证以静态检查和前后端联调所需接口落地为主。

## 2026-05-30 运行时追问恢复链路回归

- 新增覆盖：主链生成抛出 `RuntimeClarificationRequired` 后，`GenerateNodeResponse.status`、snapshot 顶层 `status`、`runtime_clarification` 与 `questions` 均持久化为 `need_clarification`；`tree_status()` 可直接读取问题。
- 新增覆盖：提交运行时追问答案后，`resume_plan_clarification()` 清理旧追问字段、恢复 `building` 状态，并把“少节点近距离”等策略写入 `parsed.special_requests`。
- 新增覆盖：LLM 追问选项和前端提交的旧追问 patch 含非法 `scene_type/budget_level` 时会被归一化或丢弃，不再触发 Pydantic 500。
- 监控测试造数补充明确 `activity_preferences`，避免该用例命中规划前 Clarification Gate 后用 `plan_id=None` 执行复评。
- 聚焦命令：`./.venv/bin/python -m pytest tests/test_plan_tree.py tests/test_plan_backfill_tasks.py tests/test_frontend_contract.py tests/test_parser.py -q`，结果 `138 passed in 7.12s`。
- 全量命令：`./.venv/bin/python -m pytest -q`，结果 `216 passed in 20.09s`。
- 前端构建：`cd frontend && npm run build`，结果通过。
- Node 语法：`node --check server/services/planBackfillTasks.js` 与 `node --check server/routes/plan.js` 均通过。
- 真实 HTTP smoke：重启 3000 后提交包含旧非法 `scene_type="cultural"` 的追问答案，`POST /api/plan` 返回 200、创建 `p_20260530211256695745`，后台任务进入 `running/main_chain_seed_planning`，未出现“关键请求失败”。

## 2026-05-28 执行能力边界与距离门禁测试

- 历史执行器覆盖曾验证 `reserve_restaurant`、`book_activity_ticket` 以 `unsupported_actions` 占位返回；该边界已在 2026-05-30 调整为本地真实执行，见本文件后续“显式餐食遵循与执行能力补齐测试”。
- 新增 LangGraph 覆盖：未接入动作不计入执行进度分母，只有交通类已接入动作参与 `summary`。
- 新增主链质量覆盖：A/C 近距离、B 远距离时可自动替换同类型近场节点；无替代时返回运行时追问。
- 新增全链路距离覆盖：首段、末段和中间相邻路段过远都会被替换、删除非必需节点或转运行时追问，不再只覆盖三点折返。
- 新增体验去重覆盖：同一主链默认不会重复生成咖啡/茶饮/轻食休憩节点；明确“咖啡探店 / 多家咖啡 / 跨区 / 远一点”时允许对应例外。
- 新增质量失败兜底覆盖：`resource quality mismatch` 类问题会经由自动替换、重试或运行时追问处理，不再直接作为内部错误失败。
- 新增脏资源覆盖：`万博星公馆(长隆万博店)` 等酒店/住宅类伪书店 POI 不进入阅读/安静候选；若已在主链中则自动替换，无法替换时转运行时追问。
- 新增解析覆盖：半天放松且未说明是否安排正餐时触发餐食覆盖追问。
- 回归命令：`.venv/bin/python -m pytest tests/test_executor.py tests/test_agent_core_graphs.py tests/test_plan_tree.py tests/test_parser.py tests/test_frontend_contract.py -q`，结果 `132 passed in 7.16s`。
- 本地 smoke：使用 Fake LLM 跑番禺咖啡/阅读、安排晚餐追问后继续生成、家庭半天含餐、情侣晚餐后活动、显式咖啡探店跨区例外 5 个代表请求，均未出现远距离相邻主链、重复 `coffee_tea_light` 或内部质量错误。
- 真实 HTTP smoke：通过当前 `http://127.0.0.1:3000/api/plan` 跑“想一个人安静放松半天，找座位宽松、适合阅读的咖啡馆”，回答 `q_meal_coverage=不安排正餐` 后生成 `p_20260528171236226028`；时间线为同商圈 0.7km 步行到 `缇里咖啡(广州汉溪长隆店)`，未出现 `resource quality mismatch` 或 `万博星公馆` 脏资源。

## 2026-05-28 真实执行时间与预约车辆测试

- 执行器测试扩展覆盖：`book_ride` 成功结果返回 `scheduled_pickup_time`，不返回现场接驾倒计时，并写入 `executed_at` / `executed_time`。
- 专项命令：`.venv/bin/python -m pytest tests/test_demo_mock_provider.py::test_demo_mock_ride_success_returns_stable_random_vehicle_details tests/test_executor.py::test_executor_book_ride_returns_vehicle_details_and_uses_idempotency_key tests/test_frontend_contract.py::test_frontend_execution_surfaces_ride_booking_vehicle_details -q`，结果 `3 passed in 0.36s`。
- 回归命令：`.venv/bin/python -m pytest tests/test_demo_mock_provider.py::test_demo_mock_ride_dispatch_failure_returns_fallback_mode_under_bad_weather tests/test_demo_mock_provider.py::test_demo_mock_ride_success_returns_stable_random_vehicle_details tests/test_executor.py tests/test_agent_core_graphs.py tests/test_frontend_contract.py -q`，结果 `33 passed in 0.71s`。

## 2026-05-27 打车预约执行测试

- 新增执行器覆盖：`book_ride` 成功结果包含稳定随机车辆信息，并在恶劣天气派单失败时输出 `fallback_suggested`。
- LangGraph 执行回归随 `tests/test_agent_core_graphs.py` 通过，确认幂等工具调用仍复用同一执行结果。
- 回归命令：`.venv/bin/python -m pytest tests/test_demo_mock_provider.py::test_demo_mock_ride_dispatch_failure_returns_fallback_mode_under_bad_weather tests/test_demo_mock_provider.py::test_demo_mock_ride_success_returns_stable_random_vehicle_details tests/test_executor.py tests/test_agent_core_graphs.py tests/test_frontend_contract.py -q`。
- 结果：`33 passed in 1.09s`。

## 2026-05-26 计划生成追问策略增强测试

- 目标验证：`.venv/bin/python -m pytest tests/test_parser.py tests/test_plan_tree.py tests/test_frontend_contract.py -q`，结果 `108 passed in 4.95s`。
- 覆盖新增场景：语义宽泛输入按活动方向、同行场景、餐食偏好优先裁剪到 3 题；资源零命中在第二轮转为放宽方式追问；高风险天气触发 `q_weather_preference`；缺区域不再单独触发 `q_location`；前端契约包含 `reason`、`recommended` 与 `_clarification_round`。
- 回归关注：明确“桌游 + 晚餐”“约会 + 晚餐后逛街”等请求不应被餐食或预算追问误拦截，仍能创建 `plan_id` 并进入主链生成。
- 2026-05-27 追加覆盖：每个追问都包含 `custom_input=true` 自定义输入选项和 placeholder。
- 2026-05-27 执行状态复验：`.venv/bin/python -m pytest tests/test_executor.py tests/test_agent_core_graphs.py tests/test_frontend_contract.py -q`，结果 `28 passed in 0.67s`；覆盖只读执行状态未执行占位、执行后读取最近一次真实事件，以及前端不再展示旧 demo 执行文案。

## 2026-05-23 计划生成反问功能测试

- 目标验证：`python -m pytest tests/test_parser.py::test_clarification_gate_generates_patched_question_for_short_ambiguous_request tests/test_parser.py::test_clarification_gate_skips_already_answered_question tests/test_plan_tree.py::test_plan_response_returns_dynamic_clarification_before_snapshot tests/test_plan_tree.py::test_plan_response_continues_after_clarification_answer tests/test_frontend_contract.py::test_frontend_clarification_screen_uses_backend_questions -q`，结果 `5 passed`。
- 回归验证：`python -m pytest tests/test_parser.py tests/test_plan_tree.py tests/test_agent_core_graphs.py tests/test_frontend_contract.py -q`，结果 `103 passed`。
- 失败修复记录：初版正餐偏好追问过宽，导致纯表单计划和“桌游 + 晚餐”计划提前进入 `need_clarification`；已收窄为短输入/泛化意图场景才触发。
- 交互增强复验：选项补充 `description`，前端契约新增单题轮播断言；同一回归命令结果保持 `103 passed`。
- LLM 反问复验：新增 LLM 基于规划不确定性直接生成追问，以及非法 LLM 输出回退测试；回归命令更新后结果为 `105 passed`。
- 追问数量限制移除复验：新增 LLM 返回 3 个追问不被截断的测试；回归命令更新后结果为 `106 passed`。

## 2026-05-22 外部资源 Schema 归一化回归

- 红灯复现：新增缺少 `suitable_for` 的外部 POI 和缺少 `child_friendly` 的外部餐厅后，`search_pois(... suitable_for="friends")` 会抛出 `KeyError: 'suitable_for'`，与真实失败快照一致。
- 聚焦回归：`./.venv/bin/python -m pytest tests/test_plan_tree.py tests/test_demo_mock_provider.py tests/test_parser.py -q`，结果 `97 passed in 6.01s`。
- 全量回归：`./.venv/bin/python -m pytest -q`，结果 `179 passed in 15.26s`。
- 真实后端复验：本地 `/api/plan` 创建番禺朋友场景 `p_20260522203214641052`，轮询 `/api/plan/:id/tree?user_id=u_friends&region=guangzhou&district=panyu` 后得到 `status=ready`、`tree_status=ready`、`background_task.status=done`、`blocking_failed=0`、`errors=[]`。

## 2026-05-21 全量回归

- 命令：`.venv/bin/pytest -q`。
- 结果：`165 passed in 9.17s`。
- 说明：覆盖 Python Agent、后台任务静态合同、前端合同、mock/缓存/天气/地图等既有回归，确认本次备选路线调度修复未破坏原有流程。


## 2026-05-21 备选切换路线完整性回归

- 命令：`.venv/bin/pytest -q tests/test_plan_tree.py::test_existing_alternative_waits_for_next_route_after_next_main_node_appears tests/test_plan_tree.py::test_hydrated_alternative_with_next_route_can_switch_plan_timeline`
- 结果：通过。
- 覆盖点：已有备选在下一主链节点生成后缺少 `switch_next_transport` 时会保持不可切换；执行 `hydrate_routes(target_node_id=备选节点)` 后，备选拥有进入路线与回切下一主链路线，`select_option()` 可以真正改变时间线首个活动节点。


## 2026-05-20 备选路线预热拆分回归

- 已执行 `python -m pytest tests/test_plan_tree.py tests/test_plan_backfill_tasks.py tests/test_frontend_contract.py -q`，结果 `69 passed`。
- 已执行 `python -m pytest tests/test_plan_tree.py -q`，结果 `47 passed`。
- 覆盖点：备选生成阶段不调用高德路线、独立路线预热写入 `route_ready`、预热后备选切换不同步重算路线、后台任务不再因备选预热等待误报 `alternative_failed`。

## 2026-04-28 ~ 2026-05-09 早期测试（已压缩）

- **全量回归**：25→26→27→34→40→41→42→46→47→48 passed，逐步递增至 48 passed in 7.09s。
- **计划树契约**：`test_plan_tree.py` 覆盖根节点 3 子选项、`transport_from_parent`、`select_option` 更新 `selected_path`；`test_frontend_contract.py` 验证 `node_id`、`options`、`transport` 等字段。
- **三级缓存**：`test_plan_cache.py` 覆盖请求签名、SQLite 索引读写、同账号避重、跨账号脱敏召回、正反馈写入 accepted。
- **多方案交通**：`TransportInfo` 多方案契约（taxi/walk 必备）、`Ranker.distance_transport` 排序影响、`selected_transport_modes` 执行链路（`book_ride` / `self_transport`）。
- **LLM 降级**：空响应 `finish_reason=length` 自动切换 fallback/pro 模型并放大输出 token 的恢复逻辑。
- **时间线排程**：3 层选择路径从 `14:00` 开始首尾相接，`duration_hours=5` 时补齐到 300 分钟。
- **CLI/编码**：UTF-8 BOM 兼容、`python -m src.main select` 三选一流程成功。

# 2026-05-13 高德客户端测试报告

- 执行命令：`python -m pytest tests\test_amap_client.py tests\test_cli.py`
- 结果：3 个测试全部通过。
- 覆盖范围：高德客户端未配置 Key 的错误处理、未知 action 的校验、既有 CLI UTF-8 BOM 兼容性。
- 真实 API 验证：`python -m src.main amap --input .tmp\amap_cli_test.json` 调用高德行政区查询，返回 `status=1`、`info=OK`、`infocode=10000`、北京市 `adcode=110000`。

# 2026-05-14 活动节点周边补给推荐测试报告

- 执行命令：`python -m pytest tests\test_amap_client.py tests\test_plan_tree.py -q`，结果 `20 passed`。
- 执行命令：`python -m py_compile src\models.py src\tools\amap_client.py src\agent.py`，结果通过。
- 覆盖范围：高德 `poi_around` dispatch、未配置 Key 错误、活动节点周边推荐去重/排序/1.5km 过滤，以及非活动节点和无 Key 场景降级为空列表。
- 前端构建：`cd frontend && npm.cmd run build` 通过，确认周边补给详情卡片不会破坏 Vue/Vite 构建。

# 2026-05-14 节点随机种子差异化测试报告

- 执行命令：`python -m pytest tests\test_planner.py tests\test_plan_tree.py -q`，结果 `22 passed`。
- 执行命令：`python -m py_compile src\planner.py src\agent.py`，结果通过。
- 覆盖范围：同一账号连续创建计划会在 snapshot 写入不同 `generation_randomness.seed`，且账号 `account_key` 保持稳定；Planner 在不同 seed 下会改变主链候选 POI 输入顺序。

# 2026-05-13 广州默认配置回归

- 执行命令：`python -m pytest tests/test_account_memory.py tests/test_executor.py tests/test_plan_tree.py tests/test_planner.py -q`
- 结果：`19 passed`。
- 覆盖范围：默认账号记忆迁移到广州五区、Fake LLM 演示资源 ID 迁移到广州数据、计划树测试在关闭高德路线网络调用时仍可用本地广州路线降级。
- 配置读取补充验证：本地 `config.json` 出现 UTF-8 BOM 时，`load_config()` 可通过 `utf-8-sig` 正常读取。
- 全量命令：`python -m pytest -q`，结果 `58 passed`。

# 2026-05-13 城市源与广州默认值验证

| 项目 | 结果 | 说明 |
| --- | --- | --- |
| 数据校验 | 通过 | `python scripts\validate_demo_data.py`，广州五区、POI/餐厅、高德坐标、天气和路线锚点均通过 |
| 城市源单测 | 通过 | `python -m pytest tests\test_demo_mock_provider.py tests\test_amap_client.py tests\test_amap_demo_routes.py -q`，14 passed |
| 全量测试 | 通过 | `python -m pytest -q`，59 passed |

## 2026-05-13 城市/区二级选择与全城规划测试

- 执行 `python -m pytest tests/test_demo_mock_provider.py tests/test_frontend_contract.py`：13 passed。
- 覆盖 `district="all"` 城市范围搜索：POI/餐厅召回覆盖广州五个区，区域元数据返回全城区列表。
- 覆盖前端契约：计划请求使用 `district="all"` 时仍能返回首层 3 个节点，并写入 `memory/regions/guangzhou/all/...` 作用域。
- 执行 `npm.cmd run build`：Vite production build 成功。
- 浏览器自动验证受阻：Playwright MCP 找不到本机 Chrome (`chrome.exe`)，未执行页面截图；未安装新浏览器依赖。

补充复测：加入执行请求作用域后，重新执行 `python -m pytest tests/test_demo_mock_provider.py tests/test_frontend_contract.py`，13 passed；重新执行 `npm.cmd run build`，构建成功。
# 2026-05-13 主路径+周边备选簇改造测试报告

## 执行用例

- `pytest tests/test_plan_tree.py tests/test_frontend_contract.py -q`
- `pytest tests/test_cli.py tests/test_executor.py tests/test_plan_cache.py -q`

## 结果

- 通过：11
- 失败：0

## 结论

- 主路径线性生成、节点内备选切换、时间线契约均已可用。
- 关键回归（CLI、执行器、计划缓存）未出现回归失败。

# 2026-05-14 自定义目的地与备选独立性测试

## 执行命令

- `python -m pytest tests/test_parser.py tests/test_demo_mock_provider.py::test_resolve_location_anchor_can_cross_district_for_current_intent tests/test_plan_tree.py::test_destination_anchor_is_preserved_in_main_chain tests/test_plan_tree.py::test_alternatives_are_unique_across_main_nodes -q`：15 passed。
- `python -m pytest tests/test_plan_tree.py tests/test_parser.py tests/test_demo_mock_provider.py -q`：38 passed。
- `python -m pytest -q`：72 passed。
- `E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build`（frontend）：构建成功。

## 真实模型检查

- 本机配置显示真实模型可用：`provider=openai_compatible`，`fast_model=qwen3.5-flash-2026-02-23`，`pro_model=qwen3.5-plus`。
- 第一次真实调用验证出 `scene=friends`、`destination_anchor=中山大学`，首个主链节点为 `中山大学广州校区南校园`，`poi_id=a_hz_050`。
- 真实调用同时暴露空 `start_time` 会触发主链生成异常，已修复为空时间安全处理。
- 修复后的再次真实调用在 304 秒内未完成，按真实模型超时记录为未完成；未使用 fake LLM 冒充该复测通过。

## 2026-05-14 LangGraph MVP 编排层

- `python -m pytest tests/test_agent_core_graphs.py tests/test_agent_core_validators.py -q`：通过，覆盖 LangGraph plan/node 兼容契约、执行确认闸门、幂等复用和计划校验器。
- `python -m pytest tests/test_plan_tree.py tests/test_executor.py tests/test_monitor.py -q`：通过，确认主链/备选、执行器和监控旧契约未破坏。
- `python -m src.agent_core.observability.eval_runner --cases evals/cases --use-fake-llm`：通过，3 个固定评测用例全部通过。

## 2026-05-14 LangGraph MVP 最终验证

- `python -m pytest tests -q`：通过，76 个测试全部通过。
- `python -m src.agent_core.observability.eval_runner --cases evals/cases --use-fake-llm`：通过，3/3 固定评测用例通过。
- `& 'E:\Apps\nodejs\node.exe' server/scripts/smoke.js`：通过。系统默认 `node` 指向 Codex app 内置路径且本机拒绝访问，因此使用 `E:\Apps\nodejs\node.exe` 补跑 smoke。

## 2026-05-16 真实可用计划生成修复验证

- `python -m pytest tests/test_llm.py tests/test_plan_tree.py tests/test_agent_core_graphs.py tests/test_frontend_contract.py tests/test_agent_core_validators.py -q`：通过，`31 passed`。
- `python -m pytest -q`：通过，`89 passed`。
- `python -m py_compile src/planner.py src/agent.py src/main.py src/demo_fake_llm.py`：通过。
- 覆盖场景：`plan_node` 任务级超时配置生效、主链 LLM 超时写入失败 metric、不生成假 timeline、首次超时后可真实重试、LLM 返回不存在资源 ID 时拒绝 `ready`、`PlanValidator` 拒绝缺资源 ID 或缺路线的 ready 主链。

## 2026-05-16 备选节点去伪回归验证

- `python -m pytest tests/test_plan_tree.py tests/test_plan_backfill_tasks.py tests/test_frontend_contract.py -q`：通过，`27 passed`。
- `python -m pytest tests/test_llm.py tests/test_plan_tree.py tests/test_agent_core_graphs.py tests/test_frontend_contract.py tests/test_plan_backfill_tasks.py -q`：通过，`33 passed`。
- `python -m pytest -q`：通过，`94 passed`。
- 覆盖场景：节点级备选 LLM 返回空结果时不创建泛化“备选1/2”；完整主链 ready 后后台任务不继续追加主链；备选节点不递归扩展出下一层备选。

## 2026-05-16 主链关键路径减重验证

- `python -m pytest tests/test_llm.py tests/test_plan_tree.py tests/test_agent_core_graphs.py tests/test_frontend_contract.py tests/test_plan_backfill_tasks.py tests/test_agent_core_validators.py -q`：通过，`41 passed`。
- `python -m pytest -q`：通过，`98 passed`。
- 覆盖场景：单个 `main` job 只触发一次主链 LLM；主链可在无备选时进入 `ready`；主链 ready 后后台备选运行不会把计划重新降为 `building`。

## 2026-05-16 显式需求优先与外部活动资源验证

- `python -m pytest tests/test_parser.py tests/test_planner.py tests/test_plan_tree.py tests/test_frontend_contract.py -q`：通过，`52 passed`。
- `python -m pytest -q`：通过，`105 passed`。
- `python -m py_compile src\models.py src\parser.py src\planner.py src\agent.py demo_mock\provider.py`：通过。
- 覆盖场景：当前 `raw_text` 的桌游/互动体验意图优先于账号历史偏好；`destination_anchor` 不再把“再接一个”误判成目的地；本地目录缺少显式活动时会触发外部 POI 检索；缺少营业信息的外部 POI 不能进入 `ready` 主链；LLM 漏掉显式活动时会被真实资源校验拦住。
- 真实资源快测：本机 Amap 查询 `桌游` 返回带外部 ID、来源与营业时间的候选，例如 `闪游堂·主机·桌游(天河店)`；真实模型快测下，主链能生成桌游相关节点，`activity_preferences` 的字段来源为 `raw_text`。

## 2026-05-16 显式晚餐完整性验证

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 解析餐段 | 通过 | `tests/test_parser.py::test_form_backed_parse_prefers_current_activity_over_profile_memory` 确认“附近的晚餐”解析为 `requested_meal_slots=["dinner"]` |
| 主链补齐 | 通过 | `tests/test_plan_tree.py::test_explicit_activity_request_keeps_required_dinner_in_main_chain` 覆盖“朋友桌游/互动体验 + 附近晚餐”，确认主链同时包含真实桌游节点和唯一 `meal_slot=dinner` 节点 |
| 餐厅吸收 | 通过 | 回归样例中 LLM 返回的未标注餐厅被转换为 `type="meal"`，不再以普通 `restaurant` 节点冒充晚餐 |
| 相关回归 | 通过 | `python -m pytest tests/test_plan_tree.py tests/test_parser.py tests/test_plan_backfill_tasks.py -q`：`46 passed` |
| 全量回归 | 通过 | `python -m pytest -q`：`107 passed` |
| Python 语法 | 通过 | `python -m py_compile src\agent.py src\parser.py src\planner.py src\models.py` |

## 2026-05-16 真实备选与路线文案回归验证

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 主链无备选契约 | 通过 | `test_main_chain_can_be_ready_before_alternatives_finish` 确认未生成真实子备选时 `timeline.options=[]`，原主节点不计为备选 |
| 空 LLM 备选补真实资源 | 通过 | `test_alternative_generation_does_not_create_generic_duplicate_options` 确认 LLM 返回空备选时使用真实资源补齐，不生成泛化重复项 |
| 末尾主节点备选 | 通过 | `test_last_main_node_can_generate_independent_alternatives_after_main_chain_ready` 确认主链最后一个节点也能生成独立 `alternative` |
| 路线文案 | 通过 | `test_demo_mock_route_summary_does_not_expose_internal_fallback_copy` 确认展示文本不含“高德失败 / 降级路线 / fallback / demo_map” |
| 相关回归 | 通过 | `python -m pytest tests/test_plan_tree.py tests/test_plan_backfill_tasks.py tests/test_frontend_contract.py tests/test_demo_mock_provider.py tests/test_parser.py tests/test_planner.py -q`：`74 passed` |

## 2026-05-18 计划遵循度与并发快照验证

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 自定义口味解析 | 通过 | `tests/test_parser.py::test_form_backed_parse_preserves_heavy_dinner_preference_from_current_text` 确认首页存在显式字段时，“晚餐口味可以重一点”仍保留 `requested_meal_slots=["dinner"]` 与 `special_requests=["重口味"]` |
| 标题作用域 | 通过 | `tests/test_plan_tree.py::test_plan_root_title_uses_request_scope_instead_of_default_district` 确认番禺计划不再回退为“天河…”标题 |
| 并发快照合并 | 通过 | `tests/test_plan_tree.py::test_route_hydration_preserves_newer_main_nodes_written_during_hydration` 复现旧快照覆盖场景，确认路线补全后仍保留后续主链节点 |
| 相关回归 | 通过 | `.venv/bin/pytest -q tests/test_parser.py tests/test_plan_tree.py tests/test_plan_backfill_tasks.py tests/test_planner.py tests/test_frontend_contract.py`：`69 passed` |
| 真实后端复验 | 通过 | 以未设置 `DEMO_USE_FAKE_LLM` 的真实 Node → Python Agent → LLM 链路调用 `/api/plan`，验证“晚餐口味可以重一点”保留 `requested_meal_slots=["dinner"]`、`special_requests` 保留为完整语义项，最终时间线包含晚餐节点，且标题不再把活动区域误作出发地 |
| 说明 | 已知限制 | 若首页输入的数据区域在当前资源库中没有可执行 POI，后端会改用同区真实可执行资源生成计划；标题按最终实际主链回写，避免继续显示与路线不符的区域名 |
| 夹具对齐 | 通过 | 旧 demo 执行器夹具中的 `a_001@14:30` 与当前可用性数据不一致，已补回同一时段，避免无关红测掩盖本次回归结论 |
| 全量回归 | 通过 | `.venv/bin/pytest -q`：`128 passed` |

## 2026-05-19 标题与自定义要求覆盖验证

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 泛化餐食/购物解析 | 通过 | `tests/test_parser.py::test_parse_generic_meal_and_shopping_terms_are_current_constraints` 确认“想在海珠吃饭以后逛街”解析为 `activity_preferences=["购物"]`、`requested_meal_slots=["dinner"]`，且不把“海珠”误写成目的地锚点 |
| 不吃饭优先级 | 通过 | `tests/test_parser.py::test_parse_no_meal_request_keeps_shopping_without_required_meal` 确认“不吃饭，只想逛街”保留购物要求并排除午餐/晚餐 |
| 主链补齐与顺序 | 通过 | `tests/test_plan_tree.py::test_generic_meal_then_shopping_request_gets_complete_main_chain` 复现 LLM 只返回晚餐节点的情况，确认 Agent 会补齐真实购物资源，并保持晚餐在购物之前 |
| 标题与路线起点 | 通过 | `tests/test_plan_tree.py::test_haizhu_root_title_and_first_route_do_not_reuse_default_tianhe_title` 确认海珠计划根标题不含“天河”，且首段交通不再使用根标题作为起点 |
| 相关回归 | 通过 | `python -m pytest tests/test_parser.py tests/test_plan_tree.py tests/test_frontend_contract.py tests/test_agent_core_validators.py -q`：`66 passed` |
| 全量回归 | 通过 | `python -m pytest -q`：`133 passed` |
| 后端最小链路 | 通过 | 使用 Fake LLM 生成“想在海珠吃饭以后逛街”，计划进入 `ready`，标题为“海珠亲子行程”，时间线包含晚餐、购物活动和连续交通节点 |

## 2026-05-19 近距离备选与切换路线刷新验证

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 近距离备选 | 通过 | `tests/test_plan_tree.py::test_alternative_generation_does_not_create_generic_duplicate_options` 确认备选绑定真实资源且距离父节点不超过 1.5km |
| 餐食备选过滤 | 通过 | `tests/test_plan_tree.py::test_meal_node_options_are_same_meal_slot_only` 覆盖同餐段约束，并验证茶饮/咖啡等非正餐资源不会进入 `meal` 备选 |
| 切换路线刷新 | 通过 | `tests/test_plan_tree.py::test_select_option_switches_current_main_node_with_local_impact` 确认切换备选后当前交通终点与后续交通起点跟随所选节点坐标更新 |
| 后台调度 | 通过 | `tests/test_plan_backfill_tasks.py` 确认 alternatives 可在主链生成期间使用独立并发槽位，且半成品计划会补排已有主链节点备选 |
| 聚焦回归 | 通过 | `python -m pytest tests/test_plan_tree.py tests/test_plan_backfill_tasks.py tests/test_frontend_contract.py -q`：`50 passed` |
| 相关 mock 回归 | 通过 | `python -m pytest tests/test_demo_mock_provider.py -q`：`19 passed` |
## 2026-05-19 备选提速与海珠万达坐标回归

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 备选跳过 LLM | 通过 | `tests/test_plan_tree.py::test_nearby_alternative_generation_skips_llm_child_prompt` 使用会报错的 LLM 子节点生成器，确认主链节点备选只走附近真实资源 |
| 海珠万达坐标 | 通过 | `tests/test_plan_tree.py::test_haizhu_wanda_restaurant_uses_verified_coordinate_for_map_route` 确认太二酸菜鱼海珠万达店节点坐标与交通终点坐标均为高德实查坐标 |
| 相关回归 | 通过 | `python -m pytest tests/test_plan_tree.py tests/test_plan_backfill_tasks.py tests/test_frontend_contract.py tests/test_demo_mock_provider.py -q`：73 passed |
| 全量回归 | 通过 | `python -m pytest -q`：138 passed |

## 2026-05-19 备选生成兜底超时回归验证

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 多主链节点独立备选 | 通过 | `tests/test_plan_tree.py::test_each_main_node_gets_independent_nearby_alternatives` 覆盖连续 3 个主链节点逐个生成备选，均返回 1.5km 内真实资源且无 failed metric |
| 备选不调用 LLM | 通过 | `tests/test_plan_tree.py::test_nearby_alternative_generation_skips_llm_child_prompt` 使用会报错的 child LLM，确认非 root 备选生成仍成功 |
| 餐食备选过滤 | 通过 | `tests/test_plan_tree.py::test_meal_node_options_are_same_meal_slot_only` 确认晚餐备选仍为同餐段正餐，排除饮品/小吃类资源 |
| 聚焦回归 | 通过 | `python -m pytest tests/test_plan_tree.py tests/test_plan_backfill_tasks.py tests/test_frontend_contract.py -q`：55 passed |

## 2026-05-19 备选热路径阻塞治理验证

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 高德热路径调用 | 通过 | `tests/test_plan_tree.py::test_nearby_alternative_generation_uses_no_amap_hot_path_calls` 使用计数型高德客户端，确认非 root 备选生成不触发 `poi_search`、`poi_around`、`driving`、`walking` |
| 分层超时 | 通过 | `tests/test_plan_backfill_tasks.py::test_backfill_uses_shorter_timeout_for_non_blocking_alternatives` 确认后台任务按 main / alternatives / route_hydration 使用独立超时窗口 |
| 聚焦回归 | 通过 | `python -m pytest tests/test_plan_tree.py tests/test_plan_backfill_tasks.py tests/test_frontend_contract.py -q`：57 passed |
| 全量回归 | 通过 | `python -m pytest -q`：141 passed |
| 前端构建 | 通过 | `E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build`：Vite build 成功 |
| 计数诊断 | 通过 | 3 个主链节点逐个生成备选，alternatives 阶段高德调用列表均为空 |
# 2026-05-19 并行备选 Agent 与计划合理性回归

- 聚焦回归：`python -m pytest tests/test_plan_tree.py tests/test_plan_backfill_tasks.py tests/test_parser.py tests/test_agent_core_validators.py -q`，结果 `72 passed`。
- 全量回归：`python -m pytest -q`，结果 `145 passed`。
- 前端构建：`E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build`，结果通过。
- Eval 矩阵：`python -m src.agent_core.observability.eval_runner --cases evals/cases --use-fake-llm`，10 个需求组合全部通过，覆盖“吃饭以后逛街”“不吃饭只逛街”“桌游+晚餐”“看展+购物”“情侣饭后散步”“亲子室内”“海珠晚餐购物”等场景。
- 新增失败优先覆盖：海珠 `estimated_from_area` 主链节点可生成真实备选且不调用高德热路径；后台任务暴露节点级备选诊断；`PlanQualityValidator` 拒绝重复餐厅正餐和非正餐资源进入 meal。

# 2026-05-19 主链失败误判修复验证

- 复现方式：通过本地 `http://127.0.0.1:3000/api/plan` 创建海珠“吃饭以后逛街”计划，后台 route hydration 超时后曾出现 `background_task.status="partial_failed"` 但 `tree.status="failed"`，导致页面误报主链生成失败。
- 红灯测试：`tests/test_plan_tree.py::test_background_task_partial_failure_does_not_mark_ready_main_chain_failed`，修复前失败，实际值为 `failed`。
- 修复后验证：`python -m pytest tests/test_plan_tree.py::test_background_task_partial_failure_does_not_mark_ready_main_chain_failed -q`，结果 `1 passed`。
- 关联回归：`python -m pytest tests/test_plan_tree.py::test_background_task_status_is_persisted_in_plan_snapshot tests/test_plan_tree.py::test_background_task_keeps_ready_status_after_main_chain_finishes tests/test_plan_tree.py::test_background_task_partial_failure_does_not_mark_ready_main_chain_failed tests/test_plan_tree.py::test_generic_meal_then_shopping_request_gets_complete_main_chain -q`，结果 `4 passed`。

# 2026-05-19 非正餐主链失败修复验证

- 复现问题：真实计划偶发返回 `non-main-meal resource marked as meal: 便捷简餐晚餐`，前端随即显示“主链生成失败”。
- 红灯测试：新增 `tests/test_plan_tree.py::test_non_main_meal_seed_is_repaired_to_full_meal_restaurant`，构造 LLM 把 `r_hz_015` 简餐/小吃资源标成晚餐正餐；修复前结果为 `tree.status="failed"`。
- 修复后最小验证：`python -m pytest tests/test_plan_tree.py::test_non_main_meal_seed_is_repaired_to_full_meal_restaurant -q`，结果 `1 passed`。
- 聚焦回归：`python -m pytest tests/test_plan_tree.py::test_non_main_meal_seed_is_repaired_to_full_meal_restaurant tests/test_plan_tree.py::test_generic_meal_then_shopping_request_gets_complete_main_chain tests/test_plan_tree.py::test_haizhu_estimated_coordinate_main_nodes_still_generate_real_alternatives_without_amap_calls tests/test_plan_tree.py::test_meal_node_options_are_same_meal_slot_only tests/test_agent_core_validators.py -q`，结果 `9 passed`。
- 真实接口验证：本地 `/api/plan` 创建 `p_20260519202722688642`，轮询 `/api/plan/:id/tree` 后得到 `status=ready`、`tree_status=ready`、`main_count=3`、`total_alternatives=2`；route hydration 超时后后台为 `partial_failed`，但主链和备选展示不被阻塞。
- 最终全量回归：`python -m pytest -q`，结果 `147 passed`。
- 前端构建：在 `frontend/` 下执行 `E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build`，结果通过。
# 2026-05-19 城市历史步行类生成修复测试

- `python -m pytest tests/test_parser.py tests/test_agent_core_validators.py tests/test_frontend_contract.py tests/test_plan_tree.py -q`：83 passed。

# 2026-05-19 路线补全不降级生成验证

- 红灯测试：新增 `tests/test_plan_backfill_tasks.py::test_route_hydration_is_bounded_retryable_and_quality_gated` 与 `test_route_hydration_keeps_task_running_until_visible_routes_are_ready`，修复前失败，原因是后台仍以 `n_root` 批量路线补全并在失败后直接进入 `partial_failed`。
- 修复后聚焦回归：`python -m pytest tests/test_plan_backfill_tasks.py tests/test_plan_tree.py::test_route_hydration_updates_existing_main_node_routes_without_generating_nodes tests/test_plan_tree.py::test_route_hydration_preserves_newer_main_nodes_written_during_hydration tests/test_frontend_contract.py -q`：23 passed。
- JS 语法检查：`E:\Apps\nodejs\node.exe --check server/services/planBackfillTasks.js`：通过。
- 并发备选覆盖回归：新增 `tests/test_plan_tree.py::test_main_generation_preserves_alternatives_written_concurrently`，确认主链后续写入不会覆盖较新快照里的备选 `children_ids`。
- 最终全量回归：`python -m pytest -q`：155 passed。
- 真实接口复验：本地 `/api/plan` 创建 `p_20260519215851846846`，轮询 `/api/plan/:id/tree` 后最终 `background_task.status="done"`、`route_hydration_completed=3`、`route_hydration_required=3`、`route_hydration_failed=0`、`blocking_failed=0`，三个主链节点均保留 2 个真实备选。
- `python -m src.agent_core.observability.eval_runner --cases evals/cases --use-fake-llm`：11/11 passed，新增 `city_history_walk_meal.json` 覆盖“城市感+历史感+多走路+顺便吃饭”。
- `python -m pytest -q`：152 passed。
- 复现类断言覆盖：不会保留夜间午餐；泛化吃饭在 14:00 后只补晚餐；城市历史组合主题必须命中强匹配资源；“吃饭以后逛街”仍保持餐后活动顺序。

# 2026-05-19 备选切换定位一致性与热路径提速验证

- 红灯测试：新增 `tests/test_plan_tree.py::test_estimated_resource_correction_rejects_far_low_confidence_match`，修复前会把“华润万家客村店”低置信远距离纠偏坐标写入节点和路线。
- 红灯测试：新增 `tests/test_plan_tree.py::test_select_option_refreshes_only_adjacent_transports_and_reuses_route_cache`，修复前切换中间备选会刷新 3 段交通，且重复选择仍重新估算路线。
- 修复后聚焦验证：`python -m pytest tests/test_plan_tree.py::test_estimated_resource_correction_rejects_far_low_confidence_match tests/test_plan_tree.py::test_select_option_refreshes_only_adjacent_transports_and_reuses_route_cache tests/test_plan_tree.py::test_select_option_switches_current_main_node_with_local_impact -q`：3 passed。
- 聚焦回归：`python -m pytest tests/test_plan_tree.py tests/test_plan_backfill_tasks.py tests/test_frontend_contract.py -q`：68 passed。

# 2026-05-19 备选路线预热回归验证

- 红灯复现：`tests/test_plan_tree.py::test_nearby_alternative_generation_prehydrates_amap_routes_without_search_calls` 初始失败，确认备选生成阶段未调用高德路线规划。
- 红灯复现：`tests/test_plan_tree.py::test_select_option_refreshes_only_adjacent_transports_and_reuses_route_cache` 初始失败，确认切换中间备选仍会重新估算相邻交通边。
- 修复后聚焦验证：`python -m pytest tests/test_plan_tree.py::test_nearby_alternative_generation_prehydrates_amap_routes_without_search_calls tests/test_plan_tree.py::test_select_option_refreshes_only_adjacent_transports_and_reuses_route_cache tests/test_frontend_contract.py::test_frontend_shows_visual_alternative_generation_progress -q`，结果 `3 passed`。
- 相关回归：`python -m pytest tests/test_plan_tree.py tests/test_plan_backfill_tasks.py tests/test_frontend_contract.py -q`，结果 `68 passed`。
- 全量回归：`python -m pytest -q`，结果 `157 passed`。

## 2026-05-21 计划文案与近场备选测试报告

- 新增回归测试：补餐节点不得包含“按时间窗补入一次正餐节点”“补入必需正餐节点”等内部文案。
- 新增回归测试：本地备选稀疏时调用高德周边搜索补足近场备选，并写入 memory 外部资源注册表；外部备选 `resource_source=amap_around_v1` 且 `confirmable=false`。
- 新增清理脚本测试：历史 memory JSON/Markdown 能批量替换内部文案且保持 JSON 可解析。
- 执行结果：`./.venv/bin/pytest -q tests/test_plan_tree.py tests/test_frontend_contract.py tests/test_memory_cleanup.py` 通过，69 passed。
- 执行结果：`./.venv/bin/pytest -q` 通过，170 passed。

## 2026-05-21 外部备选确认校验测试报告

- 新增 `tests/test_plan_tree.py::test_select_option_verify_external_success_enables_external_selection_and_caches_detail`，覆盖确认时调用高德详情、节点转为可确认、联系方式写入 timeline、校验结果写入区域外部资源缓存。
- 新增 `tests/test_plan_tree.py::test_select_option_verify_external_hard_failure_returns_decision_without_error`，覆盖硬失败以 200 响应返回三选项决策提示，不走 `NODE_NOT_READY` 或异常。
- 新增 `tests/test_executor.py::test_executor_external_manual_navigation_is_partial_success`，覆盖外部人工导航执行结果为 `manual_required` 且整体为 `partial_success`。
- 聚焦验证：`./.venv/bin/pytest -q tests/test_plan_tree.py tests/test_frontend_contract.py tests/test_executor.py` 通过，75 passed。

## 2026-05-22 普通区域出行语境目的地误判测试报告

- 真实后端复现：`POST /api/plan` 请求“今天下午带孩子在广州天河出门玩...”初始创建成功，但后台主链 3 次失败，`background_task.errors[].message="destination anchor missing from main chain seed"`，原因是解析结果包含 `destination_anchor="广州天河出门"`。
- 真实后端对照：同一配置下去掉“在广州天河”后，计划 `p_20260522200900231545` 最终 `background_task.status="done"`、`tree.status="ready"`、`main_node_ids=["n_001","n_002","n_003"]`、`timeline=6`。
- 红灯测试：新增 `tests/test_parser.py::test_area_outing_context_is_not_destination_anchor`、`tests/test_parser.py::test_district_casual_outing_is_not_destination_anchor`、`tests/test_plan_tree.py::test_area_outing_prompt_generates_main_chain_without_destination_anchor_failure`，修复前分别得到 `广州天河出门`、`番禺轻松` 并导致主链约束失败。
- 修复后聚焦验证：相关 5 个 parser/plan_tree 测试通过，明确目的地“中山大学”仍保留并进入主链。
- 修复后真实后端复验：同一原始失败请求创建计划 `p_20260522201432362294`，解析结果 `destination_anchor=null`，轮询后 `background_task.status="done"`、`tree.status="ready"`、`blocking_failed=0`、`errors=[]`、`main_node_ids=["n_001","n_002"]`、`timeline=4`。
- 关联回归：`./.venv/bin/python -m pytest tests/test_parser.py tests/test_plan_tree.py tests/test_agent_core_graphs.py tests/test_frontend_contract.py -q`，结果 `97 passed`。
- 全量回归：`./.venv/bin/python -m pytest -q`，结果 `177 passed`。

## 2026-05-24 Clarification Gate 重复追问回归

- 问题复现：LLM 在用户已经回答 `activity_preferences` 后，如果下一轮换用新的问题 id 继续追问同一字段，会造成页面反复停留在追问流程。
- 修复验证：新增 `test_clarification_gate_skips_repeated_answered_field_with_new_question_id`，模拟同字段新 id 的重复追问，确认后端会按已回答字段过滤。
- 定向命令：`python -m pytest tests/test_parser.py::test_clarification_gate_skips_repeated_answered_field_with_new_question_id tests/test_parser.py::test_clarification_gate_skips_already_answered_question -q`，结果 `2 passed`。
- 生成推进命令：`python -m pytest tests/test_plan_tree.py::test_plan_response_continues_after_clarification_answer -q`，结果 `1 passed`。
- 指定回归命令：`python -m pytest tests/test_parser.py tests/test_plan_tree.py tests/test_agent_core_graphs.py tests/test_frontend_contract.py -q`，结果 `107 passed`。
- 前端构建命令：`npm.cmd run build`，结果通过。

## 2026-05-30 显式指令遵循与个性化生效回归

- 新增 `test_local_board_game_resource_satisfies_explicit_request_without_amap`，覆盖用户明确要求桌游时即使没有高德外部返回，也会从本地数据生成桌游/主机游戏节点并保留晚餐。
- 新增 `test_behavior_profile_changes_route_distance_gate_without_overriding_strict_text`，覆盖高机动画像可放宽约 4km 相邻节点、低机动画像拒绝同样距离，且“近一点/不跨区”当前文本仍优先收紧路线。
- 新增 `test_main_chain_prompt_carries_personalization_context_and_history`，确认主链 prompt 包含计划风格、安静/低排队画像和最近历史反馈文本。
- 聚焦验证：`./.venv/bin/python -m pytest tests/test_plan_tree.py::test_local_board_game_resource_satisfies_explicit_request_without_amap tests/test_plan_tree.py::test_explicit_activity_request_keeps_required_dinner_in_main_chain tests/test_plan_tree.py::test_behavior_profile_changes_route_distance_gate_without_overriding_strict_text tests/test_planner.py::test_main_chain_prompt_carries_personalization_context_and_history tests/test_planner.py::test_planner_uses_external_activity_candidates_for_explicit_current_request -q`，结果 `5 passed`。
- 指定回归：`./.venv/bin/python -m pytest tests/test_executor.py tests/test_agent_core_graphs.py tests/test_plan_tree.py tests/test_parser.py tests/test_frontend_contract.py -q`，结果 `140 passed`。
- 评测验证：`./.venv/bin/python -m src.agent_core.observability.eval_runner --cases evals/cases --use-fake-llm`，结果 `11/11 passed`；`board_game_dinner` 现在要求真实命中 `桌游`。

## 2026-05-30 显式餐食遵循与执行能力补齐测试

- 新增解析覆盖：`出门随便逛逛，想吃拉面了`、日料、火锅、小面、烤肉等多类自定义餐食要求都会写入 `diet_preferences` 并补入合适餐段；当前文本强约束不会被表单或画像覆盖。
- 新增召回覆盖：Demo catalog 在餐厅和 POI 搜索中优先返回显式命中的拉面/日料/火锅/小面/烤肉、桌游、阅读资源，避免泛化高评分资源替代用户当前要求。
- 新增主链修复覆盖：LLM 种子漏掉显式餐食或活动时，Agent 会补入真实匹配节点；LLM 给出不匹配正餐资源时，`_first_restaurant_candidate()` 会优先替换为真实命中用户具体餐食的餐厅。
- 新增执行覆盖：本地 `reserve_restaurant` 与 `book_activity_ticket` 进入 `results[]`，分别返回 `RES_*` 与 `TKT_*` 或真实失败结果；`unsupported_actions` 不再用于本地餐厅和活动占位。
- 聚焦验证：`.venv/bin/python -m pytest tests/test_parser.py::test_explicit_food_craving_requests_matching_meal tests/test_parser.py::test_raw_text_custom_activity_overrides_form_activity_preference tests/test_demo_mock_provider.py::test_demo_mock_restaurant_search_prioritizes_explicit_food_preference tests/test_demo_mock_provider.py::test_demo_mock_poi_search_prioritizes_explicit_activity_preference tests/test_plan_tree.py::test_explicit_food_request_inserts_matching_meal_when_seed_omits_it tests/test_plan_tree.py::test_explicit_activity_request_inserts_matching_activity_when_seed_omits_it tests/test_plan_tree.py::test_first_restaurant_candidate_honors_explicit_food_across_categories tests/test_executor.py::test_executor_returns_summary_for_confirmed_steps tests/test_executor.py::test_executor_runs_selected_plan_tree_timeline_without_legacy_candidates tests/test_executor.py::test_executor_executes_local_restaurant_and_activity_bookings tests/test_agent_core_graphs.py::test_execution_graph_runs_local_restaurant_and_activity_actions_without_unsupported_placeholder tests/test_frontend_contract.py::test_frontend_onboarding_choice_has_no_checkmark_layout_shift -q`，结果 `20 passed in 1.02s`。
- 指定回归：`.venv/bin/python -m pytest tests/test_executor.py tests/test_agent_core_graphs.py tests/test_plan_tree.py tests/test_parser.py tests/test_frontend_contract.py tests/test_demo_mock_provider.py -q`，结果 `178 passed in 10.31s`。
- 全量回归：`.venv/bin/python -m pytest -q`，结果 `239 passed in 23.63s`。
- 真实生成 smoke：带预算的“出门随便逛逛，想吃拉面了”生成拉面晚餐节点；“朋友聚会想玩桌游，顺便吃饭”生成真实桌游节点；泛化朋友聚会火锅请求仍按 Clarification Gate 对活动方向追问，未退化为餐食丢失。

## 2026-05-31 个性化保存与慢查询修复测试

- 红灯覆盖：新增前端契约测试确认 Memory PATCH 返回画像会应用到页面，保存失败不关闭面板，天气源开关不会冒泡误触记忆开关。
- 红灯覆盖：新增 demo 数据覆盖测试，要求天河/番禺/越秀/白云具备日料、拉面、轻食及 KTV/桌游/台球/手作/保龄球等本地候选。
- 红灯覆盖：新增 Planner 测试确认本地 KTV 不触发外部搜索，缺口活动外部搜索只查询去重后的首个词，并记录被跳过的词。
- 红灯覆盖：新增账号记忆测试确认偏好、计划风格和历史反馈保存后会进入后续计划画像。
- 聚焦验证：`.venv/bin/python -m pytest tests/test_parser.py tests/test_planner.py tests/test_demo_mock_provider.py tests/test_account_memory.py tests/test_frontend_contract.py -q`，结果 `114 passed in 6.81s`。
- 全量回归：`.venv/bin/python -m pytest -q`，结果 `250 passed in 90.15s`。
- 数据校验：`.venv/bin/python scripts/validate_demo_data.py`，结果 `ALL VALIDATIONS PASSED`。

## 2026-05-31 真实链路与资源 ID 归一化回归

- 真实 HTTP 生成链路：`POST /api/plan` 使用“番禺万博 + 书店 + 日料/拉面”需求，补充追问答案后返回 `ready`，后台主链最终 `tree.status=ready`，节点为“唐宁书店（四海城店）”和“一风堂拉面（番禺万博店）晚餐”，无内部质量错误。
- 真实 HTTP 执行链路：`/api/plan/select` 后 `/api/execute` 能执行同一计划；交通与餐厅预订成功，书店节点不再因 `amap_B0GRY5UQGF` / `a_amap_B0GRY5UQGF` ID 不一致报“资源不在 availability”。当前书店执行仍按真实档期返回 `14:20` 不可锁定、最近 `14:30` 的业务性失败。
- 真实记忆链路：`PATCH /api/memory/users/:id/preferences` 与 `PATCH /style` 后，`GET /memory/users/:id` 可读回“日料/拉面、书店阅读/桌游”和距离/排队风格；后续 `POST /api/plan` 的 `user_profile_snapshot` 包含这些偏好与画像轴。
- Smoke：`PYTHON=.venv/bin/python npm run --prefix server smoke` 通过，覆盖 plan/node/select/execute/reevaluate/feedback。
- 新增回归：`tests/test_plan_tree.py::test_linearized_timeline_canonicalizes_local_amap_resource_ids` 与 `tests/test_executor.py::test_executor_canonicalizes_amap_local_poi_ids_from_timeline`。
- 聚焦验证：`.venv/bin/python -m pytest tests/test_plan_tree.py::test_linearized_timeline_canonicalizes_local_amap_resource_ids tests/test_executor.py::test_executor_canonicalizes_amap_local_poi_ids_from_timeline -q`，结果 `2 passed`。
- 指定回归：`.venv/bin/python -m pytest tests/test_executor.py tests/test_plan_tree.py tests/test_parser.py tests/test_planner.py tests/test_demo_mock_provider.py tests/test_account_memory.py tests/test_frontend_contract.py -q`，结果 `198 passed in 41.78s`。
- 全量回归：`.venv/bin/python -m pytest -q`，结果 `252 passed in 82.37s`。

## 2026-05-31 日式拉面 + 咖啡显式需求回归

- 红灯覆盖：新增 `tests/test_parser.py::test_ramen_and_cafe_request_keeps_both_current_constraints`，修复前解析结果仍为旧画像 `parent-child/museum`，没有把“咖啡馆坐坐”识别为当前活动。
- 红灯覆盖：新增 `tests/test_plan_tree.py::test_invalid_main_seed_json_falls_back_to_explicit_ramen_and_cafe_chain`，修复前主链 LLM 非法 JSON 后 `tree.status=failed`，无法生成拉面和咖啡节点。
- 红灯覆盖：新增 `tests/test_account_memory.py::test_account_global_memory_applies_when_planning_in_district_scope`，修复前 `district=panyu` 读取分区旧偏好而不是账号全局偏好。
- 数据排序覆盖：`tests/test_demo_mock_provider.py::test_demo_mock_restaurant_search_prioritizes_explicit_food_preference` 增加番禺拉面/日料，`test_demo_mock_poi_search_prioritizes_explicit_activity_preference` 增加番禺咖啡。
- 聚焦验证：`.venv/bin/python -m pytest tests/test_parser.py::test_ramen_and_cafe_request_keeps_both_current_constraints tests/test_plan_tree.py::test_invalid_main_seed_json_falls_back_to_explicit_ramen_and_cafe_chain tests/test_account_memory.py::test_account_global_memory_applies_when_planning_in_district_scope tests/test_frontend_contract.py::test_frontend_memory_preferences_save_latest_input_without_change_event tests/test_demo_mock_provider.py::test_demo_mock_poi_search_prioritizes_explicit_activity_preference -q`，结果 `5 passed`。
- 指定回归：`.venv/bin/python -m pytest tests/test_parser.py tests/test_plan_tree.py tests/test_planner.py tests/test_demo_mock_provider.py tests/test_account_memory.py tests/test_frontend_contract.py -q`，结果 `194 passed in 10.18s`。
- 真实 HTTP 复测：`PATCH /api/memory/users/u_codex_ramen_cafe_smoke/preferences` 写入 `district=all` 后，`GET ...district=panyu` 返回 `district=all` 且可读回拉面/咖啡偏好；提交“想吃日式拉面，再找个咖啡馆坐坐”补充追问答案后创建 `p_20260531154107260556`，主链 `tree.status=ready`，时间线包含“西西弗书店&矢量咖啡(广州K11 Select店)”和“一风堂拉面（番禺万博店）晚餐”，页面与时间线未出现 `LLM response`、`resource quality mismatch` 或 `ValueError`。

## 2026-05-31 餐饮外部兜底与全链路回归

- 新增/扩展解析与主链测试，覆盖未知或本地不足菜系保留为 `diet_preferences`、冗余餐厅偏好追问过滤、印度菜别名、外部餐厅缓存、运行时资源质量三选项、显式多活动补入、标题资源归一化和错配餐厅禁止兜底。
- 真实 HTTP 全链路复测一：`天河 KTV + 韩餐` 计划最终 `tree.status=ready`、`background_task.status=done`，时间线完整且没有重复运行时资源不足追问。
- 真实 HTTP 全链路复测二：`番禺桌游 + 日式拉面 + 咖啡` 计划生成桌游、拉面晚餐和咖啡休憩三类明确节点，未重复返回同一运行时澄清。
- 真实 HTTP 全链路复测三：`越秀历史路线 + 泰餐` 计划 `p_20260531222527505571` 生成南越王博物院、北京路步行街及 `Thai Fun泰多芬泰式餐厅(北京路店)晚餐`。
- 真实 HTTP 全链路复测四：`天河逛街 + 印度菜晚餐` 在本地不足时触发真实高德餐厅检索，计划 `p_20260531223922874319` 生成 `天河城购物` 与 `Little PaPa印度尼泊尔菜(爱丁堡国际公寓店)晚餐`。
- 本次执行中遇到模型额度错误 `AllocationQuota.FreeTierOnly` 后，已按用户要求把本机 fast/pro 模型切换为 `deepseek-v3.2-exp` 并复测通过。
- 数据校验：`./.venv/bin/python scripts/validate_demo_data.py`，结果 `ALL VALIDATIONS PASSED`。
- 指定回归：`./.venv/bin/python -m pytest tests/test_parser.py tests/test_planner.py tests/test_plan_tree.py tests/test_demo_mock_provider.py tests/test_executor.py tests/test_account_memory.py tests/test_frontend_contract.py -q`，结果 `218 passed in 45.47s`。
- 全量回归：`./.venv/bin/python -m pytest -q`，结果 `272 passed in 92.12s`。

## 2026-06-01 恶劣天气执行失败治理回归

- 后端执行协议覆盖：新增 `requires_decision`、`decision_required[]` 与 `execution_decisions`，执行层保留已成功动作，只将可恢复问题集中返回待用户决策。
- 天气策略覆盖：雷阵雨短途打车执行成功，台风暴雨红色预警等极端情况返回可恢复决策，不再把规划推荐的短途打车一律判为派单失败。
- 时间对齐覆盖：活动/餐饮节点支持同一时间窗内最近可用时段自动锁定，并在执行结果中返回 `requested_time` 与 `resolved_time`；超出时间窗时进入用户决策。
- Graph 覆盖：LangGraph 执行图与 legacy executor 对可恢复失败、决策状态和幂等 key 决策后缀保持一致。
- 全量回归：`.venv/bin/python -m pytest -q`，结果 `279 passed in 30.31s`。
- 真实 HTTP 多需求链路：
  - 番禺雷阵雨园林 + 晚餐：计划 `p_20260601165139437892`，首次执行 `success`，`6/6` 成功。
  - 天河朋友 KTV + 韩餐：计划 `p_20260601165237589149`，首次 `requires_decision` 且 `3` 成功、`1` 待决策，提交备选后 `4/4` 成功。
  - 极端天气稳妥晚餐：计划 `p_20260601165335316944`，首次 `4` 项待决策，提交备选后 `4/4` 成功。
## 2026-06-02 咖啡类活动无需预订回归

- 红灯覆盖：新增 `tests/test_executor.py::test_executor_treats_cafe_activity_as_no_reservation_visit_even_with_saved_ticket_action`，验证 `sidetrack cafe` 即使在旧快照中保存为 `book_activity_ticket`，执行时也会改写为 `visit_activity` 并成功返回“无需系统预约”。
- 聚焦验证：`python -m pytest tests\test_executor.py tests\test_frontend_contract.py`，结果 `46 passed in 1.67s`。
- 前端构建联动验证：`npm.cmd run build`（工作目录 `frontend/`），结果通过。

## 2026-06-03 Agent 常量拆分回归

- 拆分范围：`src/agent.py` 顶部常量迁入 `src/agent_constants.py`，业务方法不变。
- 语法验证：`./.venv/bin/python -m py_compile src/agent.py src/agent_constants.py`，结果通过。
- 全量回归：`./.venv/bin/python -m pytest -q`，结果 `298 passed in 30.83s`。
## 2026-06-03 账号记忆影响实际决策验证

- 新增真实链路测试：`tests/test_memory_decision_effect.py::test_account_memory_changes_real_agent_planning_decision` 覆盖 `update_memory_preferences()`、`update_memory_style()`、`update_memory_history()`、`Agent.plan()`、`Agent.generate_node()` 与 `tree_status()`。
- 对照结果：同一请求、同一地区、同一候选池下，无记忆账号生成默认博物馆类活动；写入“咖啡/阅读/安静、低排队、低复杂”记忆后，最终时间线改为书店/咖啡类活动。
- 聚焦验证：`python -m pytest tests\test_memory_decision_effect.py -q`，结果 `1 passed in 0.81s`。
- 相关回归：`python -m pytest tests\test_memory_decision_effect.py tests\test_memory.py tests\test_feedback.py tests\test_account_memory.py -q`，结果 `18 passed in 2.30s`。
