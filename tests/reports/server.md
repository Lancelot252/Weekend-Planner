# Server 测试报告

## 2026-05-28 本地账号注册与初始化接口校验

- 静态检查：`get_errors` 验证 `server/routes/auth.js` 与 `server/routes/memory.js`，结果均为无错误。
- 合同关注点：`/api/auth/register` 已接入，重复账号返回 `409 AUTH_ACCOUNT_EXISTS`；`/api/memory/users/:user_id/onboarding` 已接入问卷提交入口。
- 当前未单独跑 Node 路由集成测试；本轮 server 校验以静态错误检查为主。

## 2026-05-30 运行时追问后台任务回归

- 契约覆盖：`tests/test_plan_backfill_tasks.py` 静态验证 `recordRuntimeClarification()`、`background_task.status="need_clarification"`、`phase="runtime_clarification"`、旧任务删除和 `runtime_clarification` 透传。
- 路由覆盖：`POST /api/plan/:id/clarification` 改为调用 `restartPlanBackfill()`，用户回答后强制清理同一 `plan_id` 的旧后台任务并重新出队。
- 组合命令：`./.venv/bin/python -m pytest tests/test_plan_tree.py tests/test_plan_backfill_tasks.py tests/test_frontend_contract.py tests/test_parser.py -q`，结果 `138 passed in 7.12s`。
- 全量回归：`./.venv/bin/python -m pytest -q`，结果 `216 passed in 20.09s`。
- 语法检查：`node --check server/services/planBackfillTasks.js` 与 `node --check server/routes/plan.js` 均通过。
- 真实 HTTP smoke：3000 端口已用更新后的 Node 进程重启；提交包含非法旧 `scene_type="cultural"` 的追问答案后，`/api/plan` 返回 200 并启动 `background_task.status="running"`，未复现关键请求失败。

## 2026-05-21 真实后端备选路线预热验证

- 环境：`PORT=3100 PYTHON=./.venv/bin/python NODE_ENV=production npm start`，未设置 `DEMO_USE_FAKE_LLM`，通过 Node API 调用 Python Agent 与真实 LLM 配置。
- 请求：`POST /api/plan`，用户 `u_real_alt_1779334066`，计划 `p_20260521112750492424`，广州番禺轻松逛吃场景。
- 结果：后台任务从 `alternative_route_completed=0/2` 进入 `alternative_route_hydrating`，最终 `status=done`、`alternative_route_required=2`、`alternative_route_completed=2`、`route_hydration_completed=2`、`blocking_failed=0`。
- 切换验证：`POST /api/plan/select` 选择 `n_001_01` 返回 200，时间线首个活动节点变为 `n_001_01`，证明备选切换实际改变计划。


## 2026-05-21 后台备选路线预热调度回归

- 命令：`.venv/bin/pytest -q tests/test_plan_backfill_tasks.py`
- 结果：通过。
- 覆盖点：后台任务完成条件同时检查主链路线与备选路线；`alternative_route_hydration` 等待主链稳定后再执行；备选路线预热计数只统计真实入队；调度可识别缺失 `switch_next_transport` 的已有备选。


## 2026-05-20 后台备选路线预热任务验证

- 已执行 `python -m pytest tests/test_plan_backfill_tasks.py -q`（随组合命令覆盖），调度器契约测试通过。
- 覆盖点：新增 `alternative_route_hydration` 任务类型、独立预热计数、预热重试、备选生成完成后自动排入路线预热队列。

## 2026-04-29 ~ 2026-05-09 早期测试（已压缩）

- **冒烟测试**：`npm run smoke` 覆盖 plan/execute/reevaluate/feedback 全链路；计划树合同迁移后 `plan -> select -> execute -> reevaluate -> feedback` 全链路跑通；NODE_NOT_READY 409 正常返回。
- **真实 LLM 验证**：`DEMO_USE_FAKE_LLM=false` 模式生成耗时约 26.8s，`llm_parse=10105ms`、`generate_children=16044ms`；首层节点由真实模型生成，后台补全 `completed=12`、`ready_nodes=40`。
- **路线文案回归**：`route_summary` 不再出现重复地名或内部枚举（`friends`、`chaoyang chaoyang`）。
- **dev 代理稳定性**：浏览器断连/退出后 3000 进程仍保持 Listen，`.err.log` 无新增错误。
- **本机模型配置**：先后切换 `qwen3.6-flash` → `qwen3.5-flash`，任务级模型解析一致。
- **PLAN_NOT_FOUND**：非默认区域计划快照可读写，假 plan_id 返回 HTTP 404 + 标准错误码。

# 2026-05-10 本地模型切换校验

## 执行命令

```powershell
python -c "from src.config import load_config; c=load_config(); print({'model': c.llm.model, 'intent_parse': c.llm.for_task('intent_parse').model, 'plan_node': c.llm.for_task('plan_node').model, 'reevaluate': c.llm.for_task('reevaluate').model, 'operation': c.llm.for_task('operation').model})"
```

## 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 本地默认模型 | 通过 | 目标为 `qwen3.5-flash` |
| 任务级模型解析 | 通过 | `intent_parse`、`plan_node`、`reevaluate`、`operation` 均解析为 `qwen3.5-flash` |

## 2026-05-10 后端合同同步与天气链路回归

## 执行命令

```powershell
python -m pytest tests\test_demo_mock_provider.py -q
python -m pytest
E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build
Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:3000/api/demo-mock/weather?region=beijing&district=haidian&time=14:00&date=2026-05-16"
```

## 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| demo_mock 天气/路线单测 | 通过 | `tests/test_demo_mock_provider.py` 共 `9 passed`，原 `KeyError: 'route_summary'` 已消失 |
| Python 全量回归 | 通过 | `54 passed` |
| 前端构建 | 通过 | Vite build 成功，证明后端天气字段更新没有冲坏前端打包 |
| 天气 API 合同 | 通过 | `/api/demo-mock/weather` 现在返回 `requested_date`，且 `current.precipitation_probability` 为 `0.1/0.7/0.78` 这类小数概率 |
| 路线天气摘要 | 通过 | `estimate_route()` 顶层返回 `route_summary`，包含 “已参考 x 天气” 提示，并与推荐交通方式一致 |

## 2026-05-11 天气地图链路回归验证

### 执行命令

```powershell
python -m pytest
E:\Apps\nodejs\node.exe --check server\routes\demoMock.js
E:\Apps\nodejs\node.exe --check server\routes\plan.js
E:\Apps\nodejs\node.exe --check server\index.js
E:\Apps\nodejs\node.exe --check server\services\planBackfillTasks.js
```

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| Python 全量回归 | 通过 | `54 passed`，覆盖 demo mock provider、planner、plan tree、前端契约与账号记忆等测试 |
| 天气 mock 合同 | 通过 | `tests/test_demo_mock_provider.py` 覆盖天气预报与路线天气影响，确认 `route_summary` 与推荐交通方式仍可读取 |
| Node 路由语法 | 通过 | demo mock、plan、index 与后台补全服务脚本均通过语法检查 |
| 前端天气契约 | 通过 | 浏览器 mock 流程确认生成计划前天气上下文可进入前端 `form_data`，并在交通节点以用户可读原因呈现 |

# 2026-05-13 /api/amap 全链路测试报告

- 执行方式：临时启动 `node server/index.js`，POST `http://127.0.0.1:3000/api/amap`。
- 请求内容：`{"action":"weather","params":{"city":"110000","extensions":"base"}}`
- 结果：接口成功返回高德实时天气，包含 `status=1`、`info=OK`、`infocode=10000`、`city=北京市`、`adcode=110000`。
- 结论：Node API -> Python Agent -> 高德 Web 服务 API 的基础链路可用。

# 2026-05-13 广州数据库驱动高德路线测试报告

- 执行方式：`tests/test_amap_demo_routes.py` 从 `demo_mock/data` 读取广州 POI/餐厅坐标，再调用 `AmapClient.driving()` 与 `AmapClient.walking()`。
- 抽样区域：天河、越秀、海珠、番禺、白云。
- 结果：五组驾车与步行路线均返回成功状态、正距离和正耗时；`DemoMockProvider(amap_client=..., use_amap_routes=True).estimate_route()` 返回 `map_provider=amap_web_service_v1`。
- 回归：`python -m pytest -q` 通过，结果 `58 passed`。

# 2026-05-17 高德 v5 路径规划兼容测试报告

- 执行命令：`python -m pytest tests/test_amap_client.py tests/test_demo_mock_provider.py::test_demo_mock_amap_route_prefers_real_taxi_fee_when_available -q`
- 结果：`7 passed`。
- 覆盖范围：
	- `AmapClient.driving()` 优先调用 `/v5/direction/driving`，失败时回退 `/v3/direction/driving`。
	- `AmapClient.walking()` 优先调用 `/v5/direction/walking`，并携带 `isindoor=0` 与 `show_fields=navi,polyline`。
	- `MapService._amap_option()` 在新版高德返回 `route.cost.taxi_fee` 时，会优先读取真实出租车费用。
- 补充真实集成验证：执行 `python -m pytest tests/test_amap_demo_routes.py -q`，结果 `2 passed`，确认当前本地 key 下真实高德驾车/步行链路可用，且已兼容 v5 把耗时放在 `route.paths[].cost.duration` 的返回结构。
- 结论：新版路径规划已按“v5 优先、v3 兜底”方式接入，当前 demo mock 与真实高德路线链路均可用。

# 2026-05-13 城市源接口验证

| 项目 | 结果 | 说明 |
| --- | --- | --- |
| CLI 城市源 | 通过 | `python -m src.main demo-mock-city-sources --input .\tests\fixtures\plan_request.json` 返回 `default_source=guangzhou`、`default_district=tianhe` 和五区 adcode |
| 全量后端测试 | 通过 | `python -m pytest -q`，59 passed |

## 2026-05-13 城市/区二级选择与全城规划测试

- 执行 `python -m pytest tests/test_demo_mock_provider.py tests/test_frontend_contract.py`：13 passed。
- 覆盖 `district="all"` 城市范围搜索：POI/餐厅召回覆盖广州五个区，区域元数据返回全城区列表。
- 覆盖前端契约：计划请求使用 `district="all"` 时仍能返回首层 3 个节点，并写入 `memory/regions/guangzhou/all/...` 作用域。
- 执行 `npm.cmd run build`：Vite production build 成功。
- 浏览器自动验证受阻：Playwright MCP 找不到本机 Chrome (`chrome.exe`)，未执行页面截图；未安装新浏览器依赖。

补充复测：加入执行请求作用域后，重新执行 `python -m pytest tests/test_demo_mock_provider.py tests/test_frontend_contract.py`，13 passed；重新执行 `npm.cmd run build`，构建成功。

## 2026-05-13 增量式主链生成与耗时测量

### 执行命令

```powershell
python -m pytest tests\test_plan_tree.py -q
python -m pytest -q
E:\Apps\nodejs\node.exe --check .\server\services\planBackfillTasks.js; E:\Apps\nodejs\node.exe --check .\server\scripts\measure_plan_node_latency.js
$env:DEMO_USE_FAKE_LLM='true'; $env:AMAP_API_KEY='YOUR_AMAP_KEY_HERE'; $env:MEASURE_PORT='3114'; $env:MEASURE_TREE_POLL_COUNT='20'; $env:MEASURE_TREE_POLL_INTERVAL_MS='1000'; E:\Apps\nodejs\node.exe .\server\scripts\measure_plan_node_latency.js
```

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 增量主链单测 | 通过 | `5 passed`，覆盖计划壳创建、逐节点追加、备选生成、路线 hydration |
| `/api/plan` 首屏返回 | 通过 | fake LLM + 禁用高德 Key 时 `plan_task_created_ms=552ms`；内部 `plan_task_created=17ms`，意图解析记录 `form_parse=0ms` |
| 首个主链节点可见 | 通过 | 轮询测得 `first_main_node_ready_ms=1212ms`，后台任务内部记录 `626ms` |
| 完整主链生成 | 通过 | `full_main_chain_ready_ms=2818ms`，共生成 `n_001/n_002/n_003` |
| 完整后台任务 | 通过 | `full_tree_ready_ms=4413ms`，包含备选生成和 `route_hydrating` |
| 后台任务状态 | 通过 | `main_completed=3`、`alternatives_completed=5`、`failed=0`、`ready_nodes=14` |
| 全量回归 | 通过 | `python -m pytest -q`：`58 passed` |
## 2026-05-13 计划树 timeline 契约验证

### 执行命令

```powershell
python -m pytest tests\test_frontend_contract.py tests\test_plan_tree.py -q
```

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| tree 状态返回 timeline | 通过 | 生成首个主链节点后 `Agent.tree_status()` 返回非空 `timeline` |
| 主链唯一性 | 通过 | `tree.main_node_ids=["n_001"]`，该序列作为唯一主链而非多个候选方案 |
| 契约回归 | 通过 | `7 passed` |

## 2026-05-13 LLM 主链与非阻塞补全验证

### 执行命令

```powershell
python -m py_compile src\agent.py src\planner.py src\demo_fake_llm.py src\llm.py
python -m pytest tests/test_plan_tree.py tests/test_frontend_contract.py -q
python -m pytest -q
$env:DEMO_USE_FAKE_LLM='true'; E:\Apps\nodejs\node.exe scripts\smoke.js
E:\Apps\nodejs\node.exe --check scripts\smoke.js
E:\Apps\nodejs\node.exe --check services\planBackfillTasks.js
```

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| Python 语法 | 通过 | `src/agent.py`、`src/planner.py`、`src/demo_fake_llm.py`、`src/llm.py` 编译通过 |
| 增量主链单测 | 通过 | `tests/test_plan_tree.py tests/test_frontend_contract.py`：`8 passed` |
| 全量回归 | 通过 | `python -m pytest -q`：`59 passed` |
| 约会场景回归 | 通过 | 单测覆盖“安静优雅、吃完饭后逛街”的主链顺序：餐厅先于逛街节点，且不再生成花城广场/省博物馆优先方案 |
| Node 冒烟 | 通过 | smoke 按新契约创建计划、生成首个主链、选择主链并执行成功 |
| Node 语法 | 通过 | `smoke.js` 与 `planBackfillTasks.js` 语法检查通过 |

## 2026-05-13 主链局部备选切换验证

### 执行命令

```powershell
python -m py_compile src\agent.py
python -m pytest tests\test_plan_tree.py tests\test_frontend_contract.py -q
python -m pytest -q
$env:DEMO_USE_FAKE_LLM='true'; E:\Apps\nodejs\node.exe scripts\smoke.js
```

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 局部切换 | 通过 | 选择首个主链节点备选后，只有该活动节点内容变化，后续主链节点标题保持不变 |
| 切回原节点 | 通过 | `selected_child_index=-1` 可恢复原主链节点 |
| 备选去重 | 通过 | 同一节点 options 中 `node_id` 和标题均不重复，并包含原节点选项 |
| 计划级标题 | 通过 | 根节点标题与首个主链节点标题不同，作为整条行程标题来源 |
| 全量回归 | 通过 | `python -m pytest -q`：`60 passed` |
| Node 冒烟 | 通过 | 增量主链 smoke 仍可创建、选择、执行、反馈 |

## 2026-05-16 后台任务持久化验证

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 后台任务语法 | 通过 | `E:\Apps\nodejs\node.exe --check server\services\planBackfillTasks.js` |
| 失败持久化 | 通过 | 单测确认 `background_task.status="failed"`、错误原因和重试字段写入计划 snapshot |
| 自动重试 | 通过 | 单测模拟第一次主链超时、第二次成功，状态从 `retrying` 回到真实 `ready/building` 流程 |
| 非保底策略 | 通过 | 阻塞失败只重试真实生成，不创建规则模板节点 |

## 2026-05-16 后台队列收敛验证

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 队列语法 | 通过 | `E:\Apps\nodejs\node.exe --check server\services\planBackfillTasks.js` |
| 递归备选阻断 | 通过 | `tests/test_plan_backfill_tasks.py` 确认不再对 `job.type !== 'main'` 的子节点继续排队 |
| ready 停止主链 | 通过 | 单测确认 Node 识别 Python `tree.status="ready"` 后收敛 `max_depth`，不再继续排入 `main` |
| 全量回归 | 通过 | `python -m pytest -q`：`94 passed` |

## 2026-05-16 主链优先调度验证

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 队列优先级 | 通过 | `tests/test_plan_backfill_tasks.py` 覆盖 `main -> route_hydration -> alternatives` 出队顺序 |
| 观测字段 | 通过 | `background_task` 返回主链、备选、路线补全各自的 queued/running 计数 |
| 主链不被备选阻塞 | 通过 | 真实复测中主链完成时 `alternatives_running=1`，但 `retry_count=0` |

## 2026-05-16 主链必需节点深度验证

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| Python 深度增长 | 通过 | `tests/test_plan_backfill_tasks.py` 确认 Node 接受 Python 返回的 `tree.max_depth`，不再只取旧上限 |
| ready 收敛 | 通过 | 原有 `pythonTreeReady` 收敛逻辑保留，Python 已 ready 或本轮无新增主节点时仍停止继续排队 |
| 相关回归 | 通过 | `python -m pytest tests/test_plan_tree.py tests/test_parser.py tests/test_plan_backfill_tasks.py -q`：`46 passed` |
| Node 语法 | 通过 | `E:\Apps\nodejs\node.exe --check server\services\planBackfillTasks.js` |

## 2026-05-16 已完整主链备选补排验证

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 初始队列 | 通过 | `tests/test_plan_backfill_tasks.py` 确认主链已完整时会调用 `mainNodeIdsNeedingAlternatives(plan)` 补排备选任务 |
| 真实备选判断 | 通过 | 只把 `node_kind === 'alternative'` 且不是主节点自身的子节点视为已有备选 |
| 阶段状态 | 通过 | 已有主链的后台任务可进入 `route_hydrating` 或 `alternatives_generating`，不会直接 `done` |
| 相关回归 | 通过 | `python -m pytest tests/test_plan_backfill_tasks.py -q`：`5 passed` |

## 2026-05-21 真实后端验证报告

- 启动方式：`PORT=3100 PYTHON=./.venv/bin/python NODE_ENV=production npm start`，未设置 `DEMO_USE_FAKE_LLM`，使用真实后端链路。
- API 验证请求：朋友下午在番禺逛展和散步，晚餐口味可以重一点，保留近场备选。
- 结果：计划生成完成，主链包含晚餐节点“点都德(汇盈广场店)晚餐”，响应中未出现“按时间窗补入一次正餐节点”“补入必需正餐节点”。
- 备选结果：晚餐节点生成高德周边外部备选，`resource_source=amap_around_v1`，前端切换外部备选后最终确认被禁用。
- 备注：另一个请求“朋友下午在番禺轻松逛逛...”触发既有目的地锚点校验失败（`destination anchor missing from main chain seed`），不属于本轮外部备选与文案修复范围，已避开后继续验证真实链路。

## 2026-05-21 外部确认后端测试报告

- `/api/plan/select` 的 Python 请求模型已支持确认前校验字段，Node 仍保持透传，不新增路由。
- 高德详情调用封装在 `AmapClient.poi_detail()`，实现 v5/v3 兜底；测试使用 fake client 覆盖成功和硬失败路径。
- 外部人工导航执行不再依赖 demo availability 库存，避免高德外部资源因未写入 demo availability 而误失败。
# 2026-05-29 Agent Debug Trace 验证

- `python -m pytest tests\test_frontend_contract.py`：通过，确认前端消费 `debug_trace` 的契约存在。
- `npm.cmd run build`：通过，确认 Debug 面板模板和样式可完成生产构建。
- `node --input-type=module -e "...callAgent('plan', { debug: true, api_key: 'secret-key', ... })"`：通过，返回 `hasTrace=true`、`file=logs/2026-05-29T12-05-05-105Z-plan.txt`、`hasTxt=true`、`redacted=true`、`hidden_reasoning_available=false`。

## 2026-06-03 macOS Python 子进程复验

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| Python 启动器语法 | 通过 | `node --check server/services/pythonAgentClient.js && node --check server/scripts/smoke.js` |
| npm demo 测试 | 通过 | `npm run --prefix server test:demo-request`，输出 `execute_status="success"`、`feedback_status="ok"` |
| Node smoke | 通过 | `npm run --prefix server smoke`，未显式设置 `PYTHON` 时完成 Node -> Python CLI 调用 |
| 直接 Python demo 测试 | 通过 | `./.venv/bin/python scripts/direct_demo_request_test.py`，输出 `timeline_steps=2`、`execute_success_count=2` |
