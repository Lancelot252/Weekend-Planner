# 2026-05-06 计划节点拆分与真实 LLM 延迟测试报告

## 测试目标

- 验证 `/api/plan` 只生成根节点和根节点下 3 个第一层节点。
- 验证后台任务按“父节点 -> 3 个子节点”的粒度逐层补全整棵计划树。
- 验证后台并发度为 2，失败节点不会阻塞其他节点。
- 验证所有 API/脚本请求窗口使用 180 秒。
- 使用真实 LLM 记录每个节点生成阶段的响应时间。

## 执行命令

```powershell
python -m py_compile src\models.py src\agent.py src\main.py src\llm.py src\config.py
python -m pytest tests -q
node --check server\services\pythonAgentClient.js
node --check server\routes\plan.js
node --check server\services\planBackfillTasks.js
node --check server\scripts\measure_plan_node_latency.js
$env:DEMO_USE_FAKE_LLM=$null; $env:MEASURE_REQUEST_TIMEOUT_MS='180000'; $env:LLM_MODEL='deepseek-chat'; $env:LLM_MAX_RETRIES='0'; node server\scripts\measure_plan_node_latency.js
$env:DEMO_USE_FAKE_LLM=$null; $env:MEASURE_REQUEST_TIMEOUT_MS='180000'; $env:MEASURE_TREE_POLL_COUNT='900'; $env:MEASURE_TREE_POLL_INTERVAL_MS='3000'; $env:LLM_MODEL='deepseek-chat'; $env:LLM_MAX_RETRIES='0'; node server\scripts\measure_plan_node_latency.js
npm.cmd run build
```

## 真实 LLM 结果

### deepseek-v4-pro

- 配置来源：`config.json` 默认模型。
- 请求窗口：180000ms。
- 结果：`/api/plan` 在 180006ms 超时。
- 结论：当前默认模型在“意图解析 + 根节点 3 子节点生成”的初始请求内无法稳定满足 180 秒窗口。

首次真实调用还暴露了一个 schema 兼容问题：LLM 将 `special_requests` 返回为字符串 `"少排队"`，后端原来只接受数组。已修复为解析阶段统一把字符串标准化为单元素数组。

#### deepseek-v4-pro 超时排查

排查时均使用真实 DeepSeek API，模型通过环境变量临时覆盖为 `deepseek-v4-pro`，不修改本地配置文件。

| 排查项 | 结果 |
| --- | ---: |
| 最小 JSON completion | 3255ms，成功返回 |
| 意图解析 prompt | 72134ms，成功返回 |
| 根节点 3 子节点生成 prompt | 232102ms 后返回，但字段类型不完全符合本地 schema |
| 计划生成 prompt 大小 | 30810 字符，UTF-8 约 39550 字节 |
| 候选 POI/餐厅输入规模 | 7 个 POI，5 个餐厅 |

结论：

- `deepseek-v4-pro` 的模型名、API key、base_url 与 JSON 模式本身可用；最小请求 3.2 秒返回。
- 超时不是网络不可达或认证失败，而是当前计划生成 prompt 对 `deepseek-v4-pro` 响应过慢。
- `/api/plan` 初始请求包含两次 LLM 调用：意图解析约 72 秒，根节点 3 子节点生成约 232 秒，串行总耗时超过 180 秒请求窗口。
- 根节点生成 prompt 仍要求一次产出 3 个完整 candidate/timeline 结构，用于转换为 3 个子节点；这与“每个父节点只生成 3 个轻量子节点”的目标相比仍偏重，是 `deepseek-v4-pro` 超时的主要原因。
- `deepseek-v4-pro` 还会返回更松散的字段类型，例如 `estimated_cost` 可能返回对象，已在 `src/planner.py` 增加防御性费用归一化，避免生成完成后因类型问题失败。

### deepseek-chat 对照测试

- 模型：`deepseek-chat`，通过 `LLM_MODEL` 环境变量覆盖。
- 重试：`LLM_MAX_RETRIES=0`。
- 请求窗口：180000ms。
- 后台轮询：最多 900 次，每 3000ms 一次。

整体结果：

| 指标 | 数值 |
| --- | ---: |
| `/api/plan` HTTP 耗时 | 43831ms |
| 意图解析 `llm_parse` | 8922ms |
| 根节点 `n_root.generate_children` | 34391ms |
| 初始响应总耗时 `plan_response.total` | 43313ms |
| 第一层返回子节点数 | 3 |
| `/api/plan/select` 选择 `n_001` HTTP 耗时 | 571ms |
| 后台补全状态 | done |
| 后台完成父节点数 | 120 |
| 后台失败父节点数 | 0 |
| 最终 ready 节点数 | 364 |
| 后台并发度 | 2 |
| 后台任务开始时间 | 2026-05-06T01:25:44.813Z |
| 后台任务更新时间 | 2026-05-06T02:03:38.005Z |

整棵树节点数为 364，符合 `1 + 3 + 9 + 27 + 81 + 243`。后台父节点生成次数为 120，符合 `3 + 9 + 27 + 81`。

## 节点生成耗时摘要

真实 LLM 节点生成主要集中在 33s 到 42s 区间。以下为代表性节点耗时：

| 节点 | 阶段 | 耗时 |
| --- | --- | ---: |
| `intent_parser` | `llm_parse` | 8922ms |
| `n_root` | `generate_children` | 34391ms |
| `n_001` | `generate_children` | 41810ms |
| `n_002` | `generate_children` | 37535ms |
| `n_003` | `generate_children` | 37189ms |
| `n_001_02_01` | `generate_children` | 41376ms |
| `n_002_01_02_02` | `generate_children` | 40870ms |
| `n_003_03_01_02` | `generate_children` | 42234ms |
| `n_003_03_02_03` | `generate_children` | 41731ms |
| `n_003_03_03_03` | `generate_children` | 38612ms |

完整节点级 `generation_metrics` 已由 `server/scripts/measure_plan_node_latency.js` 输出，字段包括 `node_id`、`phase`、`elapsed_ms`、`child_count`。

## 测试中发现并修复的问题

- 真实 LLM 返回的 `special_requests` 可能是字符串，已在 `src/parser.py` 标准化为数组，避免 `/api/plan` 500。
- 后台并发 2 时，多个 Python 子进程会同时读写同一个 plan snapshot，导致后写覆盖先写，出现 `parent_node_id not found`。已在 `src/agent.py` 的 `generate_node()` 中改为生成后重新读取最新快照，并只合并当前父节点及其子节点，保留其他并发分支的写入。
- 测量脚本增加 `MEASURE_TREE_POLL_COUNT` 和 `MEASURE_TREE_POLL_INTERVAL_MS`，长窗口真实测试可以等到整棵树完成。

## 结论

- 计划节点拆分链路在真实 `deepseek-chat` 下可完成整棵树后台补全。
- 初始响应不再等待整棵树，真实初始响应约 44 秒，用户可先看到根节点的 3 个可选子节点。
- 后台补全完整 5 层树耗时约 38 分钟，期间不阻塞用户查看和选择已 ready 节点。
- 默认 `deepseek-v4-pro` 在 180 秒内未完成初始 `/api/plan`，建议真实演示和测试使用响应更稳定的 `deepseek-chat`，或继续压缩初始解析/根节点生成 prompt。

## 2026-05-06 分级模型与轻量节点生成优化

本轮将 LLM 调用改为配置驱动的分级模型路由：

| 任务 | 默认模型档位 | 默认模型 | JSON mode | max_tokens |
| --- | --- | --- | --- | ---: |
| `intent_parse` | fast | `deepseek-v4-flash` | 开启 | 1000 |
| `plan_node` | fast | `deepseek-v4-flash` | 关闭，使用本地 JSON 提取 | 4096 |
| `reevaluate` | pro | `deepseek-v4-pro` | 开启 | 1600 |
| `operation` | pro | `deepseek-v4-pro` | 开启 | 1600 |

请求逻辑优化：

- `plan_node` 不再复用完整 `candidates/timeline/actions/risks` prompt。
- 新增轻量 `child_nodes` schema，只要求每个父节点返回 3 个可展示和可选择的子节点。
- 节点 prompt 从约 39550 字节降到约 1524 字节。
- `deepseek-v4-flash` 在 `response_format=json_object` 下曾出现 `finish_reason=length` 且 content 为空，因此 `plan_node` 关闭 provider JSON mode，改由 prompt 约束与本地 JSON 边界提取保证解析。

真实测试结果：

| 方案 | `/api/plan` 初始响应 | 意图解析 | 根节点 3 子节点生成 | 结果 |
| --- | ---: | ---: | ---: | --- |
| 默认 Pro：`deepseek-v4-pro` | 180006ms 超时 | 约 72134ms | 单独测约 232102ms | 超时 |
| flash + 旧重型 prompt | 107326ms | 43761ms | 63022ms | 成功但偏慢 |
| flash + 轻量 child_nodes prompt | 48673ms | 7682ms | 40440ms | 成功 |

结论：

- 分级路由后，默认 `/api/plan` 不再被 `deepseek-v4-pro` 卡到 180 秒超时。
- 轻量节点 prompt 明显降低了解析阶段和整体初始响应时间。
- 当前瓶颈仍在 `deepseek-v4-flash` 的根节点 3 子节点生成，真实耗时约 40 秒；后续若要继续压缩，需要进一步减少根节点 LLM 输出量，或先返回启发式/工具生成的 3 个临时子节点，再由后台 LLM 精修。

稳定性回归：

- fake LLM HTTP 链路通过，后台补全 `completed=120`、`failed=0`、`ready_nodes=364`。
- 为避免并发 2 下多个 Python 子进程同时写 plan snapshot，新增 plan 文件锁，并将 snapshot 保存改为临时文件 + 原子替换，避免读到半写入 JSON。
- 前端生成计划问题修复后复测：真实 LLM `/api/plan` 成功返回，HTTP 耗时 `59303ms`，`returned_children=3`，没有再返回 `LLM response content was not valid JSON` 的 `AGENT_API_ERROR`。
- 前端构建通过；候选卡片的 `bars` 渲染改为统一归一化，避免 `number 1 is not iterable` 这类非数组 bar 数据导致页面崩溃。

## 2026-05-16 主链优先并行复测

| Run | retry_count | first_main_node_ready_ms | full_main_chain_ready_ms | 结果 |
| --- | ---: | ---: | ---: | --- |
| 1 | 0 | 191028 | 200785 | 通过 |
| 2 | 0 | 65911 | 75794 | 通过 |
| 3 | 0 | 67904 | 77462 | 通过 |

- 3 次真实 LLM 快速复测均未再出现 `Python agent timed out after 300000ms`。
- 单次 `main` job 只包含主链生成；主链完成时备选任务仍可继续并行运行，不阻塞主链闭环。
- 补充复测：`tree.status="ready"` 与 `alternatives_running=1` 可同时成立，确认“主链先可用、备选后补齐”契约生效。
