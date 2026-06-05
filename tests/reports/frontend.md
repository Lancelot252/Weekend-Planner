# 前端测试报告

## 2026-06-03 竖屏反馈修复与偏好编辑增删验证

- 变更点：竖屏快速设置选项恢复横屏同款列表行，不再使用胶囊选项；时间线“已选备选”按钮在竖屏下扩展到节点卡片内容宽度；我的页资料卡删除账号风格标签。
- 补充变更：时间线“已选备选”按钮宽度改为 `min(305px, calc(100vw - 125px))`，430px 竖屏下计算为 305px；按钮整体通过 `margin-left: -52px` 左移到节点卡片内容左边缘，内部文案左对齐。
- 变更点：编辑偏好弹窗新增“新增偏好”和“删除选中”，饮食/活动偏好均可勾选多条后删除；保存继续同步非空偏好数组。
- 变更点：二级弹窗底部保存、确认、删除等操作统一放入固定操作条，内容滚动到底时按钮不再随内容上移。
- 变更点：所有固定底部双按钮操作区移除外层渐变遮罩，只保留按钮本身背景；时间线页额外取消操作区上下内边距，避免遮住节点内容。
- 契约验证：`./.venv/bin/python -m pytest tests/test_frontend_contract.py -q`，结果 `36 passed in 0.46s`。
- 构建验证：`cd frontend && npm run build`，结果通过，Vite 成功生成生产构建。
- Browser 验证：Codex in-app Browser 设置 `430×932` 打开 `?screen=home`，点击折叠态“日期”后卡片仍为 `quick-collapsed`，完整列表 `opacity=0`，下拉选项 `border-radius=0px`、底部分隔线 `1px`。
- Browser 验证：打开 `?screen=memory`，`.local-ok` 数量为 0；进入“编辑偏好”后可见 2 个“新增偏好”和 2 个“删除选中”按钮，真实点击饮食偏好“新增偏好”后再勾选并删除一项，饮食偏好行数保持预期；底部 `.panel-action-bar` 为 `position: sticky`、`bottom: 0px`，按钮底部与弹窗底部相差约 1px。
- Browser 验证：打开 `?screen=timeline`，`.timeline-actions` 外层 `backgroundImage=none`、`backgroundColor=rgba(0, 0, 0, 0)`、上下内边距均为 `0px`；执行页当前为单按钮 `.sticky-cta`，不存在 `.bottom-actions` 外层遮罩。
- Browser 控制台：`dev.logs({ levels: ["error", "warn"] })` 返回空列表；竖屏偏好编辑截图保存于 `/tmp/ai_hackathon_preference_panel.png`。
- 截图补充：底部操作区无遮罩截图保存于 `/tmp/ai_hackathon_bottom_actions_no_overlay.png`。
- Browser 限制：当前浏览器会话刷新后没有已生成时间线节点，`?screen=timeline` 显示 `0 个节点` 且无 `.node-option-entry` 可交互验证；本轮时间线按钮宽度以 CSS 契约和构建验证覆盖。

## 2026-06-03 竖屏快速设置折叠交互补充验证（旧交互记录）

- 旧交互记录：该轮曾验证“折叠态四个常驻条件按钮只消费点击事件，不再展开完整快速设置条件”。该行为已被下一节“竖屏快速设置按钮弹出修复验证”覆盖，当前实现以点击四个按钮直接打开对应选择面板为准。
- 视觉约束：折叠态按钮继续复用 `setting-line` 胶囊结构，但阴影收敛为轻量横屏同款效果，并关闭额外 `backdrop-filter`，避免竖屏下出现深色遮盖感。
- 构建验证：`cd frontend && npm run build`，结果通过，Vite 成功生成生产构建。
- 契约验证：`./.venv/bin/python -m pytest tests/test_frontend_contract.py -q`，结果 `36 passed in 0.51s`。
- Browser 验证状态：Codex in-app Browser 可以建立连接并获取当前标签，但 `tab.playwright.evaluate()` 读取页面 DOM 时连续超时，自动化浏览器证据未完成；本轮不把 Browser 作为通过依据。

## 2026-06-03 竖屏快速设置按钮弹出修复验证（旧交互记录）

- 旧交互记录：该轮曾验证“点击按钮会展开完整快速设置条件并直接打开对应选择面板”。该行为已被下一节“竖屏快速设置折叠态同构按钮验证”覆盖，当前实现以点击按钮只打开对应选择面板、不展开完整列表为准。
- 视觉约束：折叠态按钮和二级选择面板取消阴影裁剪边界，按钮为 `372px` 全宽单列，`backdrop-filter: none`，面板使用透明边框、`clip-path: inset(-24px round 26px)` 和轻量圆角阴影。
- 构建验证：`cd frontend && npm run build`，结果通过，Vite 成功生成生产构建。
- 契约验证：`./.venv/bin/python -m pytest tests/test_frontend_contract.py -q`，结果 `36 passed in 0.49s`。
- Browser 验证：Codex in-app Browser 设置 `430×932` 竖屏打开 `http://127.0.0.1:3000/?screen=home`；折叠态检测到 4 个 `.collapsed-quick-button`，网格为单列 `372px`，按钮宽度 `372px`；点击第一个按钮后卡片进入 `quick-expanded`，出现 `.setting-dropdown`，激活项为“日期 今天”，弹层边框透明、圆角 `26px` 且无直角裁剪。

## 2026-06-03 竖屏快速设置折叠态同构按钮验证

- 变更点：折叠态四个常驻条件按钮改为与完整列表相同的 `setting-row` / `setting-line` 结构；点击折叠态按钮只打开对应选择面板，不展开完整 10 项条件列表。
- 构建验证：`cd frontend && npm run build`，结果通过，Vite 成功生成生产构建。
- 契约验证：`./.venv/bin/python -m pytest tests/test_frontend_contract.py -q`，结果通过。
- Browser 验证：Codex in-app Browser 设置 `430×932` 竖屏打开首页，折叠态检测到 4 个 `.collapsed-quick-row`，单列宽度 `372px`；点击“日期”后卡片 class 仍为 `quick-collapsed`，完整列表 `opacity=0`，只出现“今天/明天/本周末”选择面板。折叠态按钮与完整态按钮的计算样式一致：字体 `13px`、圆角 `28px`、边框 `rgba(255,255,255,0.78)`、网格比例 `32px 253px 32px 28px`、阴影 `0 10px 24px rgba(33,30,18,0.06)`。

## 2026-06-03 长期记忆筛选交互验证

- 契约覆盖：扩展 `tests/test_frontend_contract.py::test_frontend_feedback_memory_center_replaces_single_delete_button`，确认“过往评价”与“已有记忆”按 `kind/memory_effect` 分组，普通评价保留在“过往评价”，active 提炼记忆和缺少 `memory_effect` 的旧版既有记忆进入“已有记忆”。
- 新增交互约束：过往评价行内面板提供“转为记忆”，已有记忆不展示该操作；评价提交提示区分“已保存为过往评价”“已生成记忆”“暂停记忆：仅保存到该行程评价”。
- 接口契约：前端新增 `API.promoteMemoryHistory()`，通过 `POST /api/memory/users/:user_id/history/:history_id/promote` 将用户手动选择的过往评价转为有效长期记忆。
- 阶段验证：`./.venv/bin/python -m pytest tests/test_feedback.py tests/test_memory.py tests/test_frontend_contract.py::test_frontend_feedback_memory_center_replaces_single_delete_button -q`，结果 `18 passed in 0.76s`。
- 浏览器真实链路：Codex in-app Browser 打开 `http://127.0.0.1:3000/?screen=memory`，普通评价写入后进入“过往评价”；打开该行的编辑面板可见“转为记忆”，点击后“已有记忆”数量从 9 增至 10，并出现对应 active memory。验证后通过 API 清理临时 history，页面恢复为 `2 条真实评价 / 2 条可编辑记忆`，未出现“删除单条记忆”，console `error/warn` 为空。
- 构建验证：`cd frontend && npm run build`，结果通过，Vite 生产构建成功生成 `dist/assets/index-CfNSaEoM.css` 与 `dist/assets/index-m2Tm0JIM.js`。

## 2026-06-03 反馈记忆摘要与编辑弹窗验证

- 构建验证：`cd frontend && npm run build`，结果通过，Vite 成功生成生产构建。
- 契约验证：`./.venv/bin/python -m pytest tests/test_frontend_contract.py -q`，结果 `35 passed in 0.37s`。
- 浏览器验证：Codex in-app Browser 打开 `http://127.0.0.1:3000/?screen=memory`；“过往评价”“已有记忆”入口边框计算值为 `rgba(17, 17, 17, 0.09)`，图标容器保持 `36px`，无外侧边框，白底 `rgb(255, 255, 255)`、黄色线条 `rgb(255, 196, 0)`，线条图形为 `24px`；“历史行程”入口为 `36px` 黄色填充图标。
- 浏览器交互验证：打开“已有记忆”并进入单条编辑页，弹窗左上角显示小返回按钮 `‹`，内容区无旧大返回按钮；点击后回到已打开的“已有记忆”列表并保留当前分类。二级列表继续展示个性化标题，未出现 `Codex`、`真实链路测试` 或 ISO 时间戳。
- 控制台验证：页面 `dev.logs` 无 `error` / `warn`。本轮以 DOM、计算样式和交互状态作为浏览器证据。

## 2026-06-03 反馈与记忆页面联动验证

- 契约覆盖：新增 `tests/test_frontend_contract.py::test_frontend_feedback_memory_center_replaces_single_delete_button`，确认页面出现“反馈与记忆”、二级菜单包含“过往评价/已有记忆”、行内编辑删除入口存在，并且不再出现独立“删除单条记忆”按钮。
- 阶段回归：`./.venv/bin/python -m pytest tests/test_feedback.py tests/test_memory.py tests/test_frontend_contract.py -q`，结果 `48 passed`。
- 覆盖点：历史行程评价提交后读取 `memory_update` 并刷新 memory profile；暂停记忆时展示“仅保存到该行程评价”；前端历史列表根据 metadata 区分真实评价和提炼记忆。
- 构建验证：`cd frontend && npm run build`，结果通过，Vite 生产构建成功。
- 浏览器真实链路：Codex in-app Browser 打开 `http://127.0.0.1:3000/?screen=memory`，页面显示“反馈与记忆”、`1 条真实评价`、`1 条可编辑记忆`，不再出现“删除单条记忆”；二级菜单可查看真实评价原文和提炼记忆，console `error/warn` 日志为空。
- 截图说明：in-app Browser 的 `Page.captureScreenshot` 在本轮验证中超时，未能保存截图文件；本轮以浏览器 DOM 状态、接口结果和 console 日志作为真实链路证据。

## 2026-06-03 历史行程二级页与执行空态验证

- 构建验证：`cd frontend && npm run build`，结果通过，Vite 成功生成生产构建。
- 契约验证：`python -m pytest tests/test_frontend_contract.py -q` 因当前 shell 无 `python` 命令未执行；改用 `./.venv/bin/python -m pytest tests/test_frontend_contract.py -q`，结果 `34 passed in 0.39s`。
- 覆盖点：历史行程入口卡、`screen=memoryTrips` 二级列表页、点击行程复用详情评价面板、执行页空态卡片内边距与长文案换行约束。
- 浏览器验证：Codex in-app Browser 检查 `?screen=memory`、`?screen=memoryTrips`、`?screen=execution`。我的页仅保留 1 个历史行程入口且旧列表行数为 0；二级页加载 14 条历史行程并可打开“评价历史行程”面板；执行空态文案矩形完全位于卡片边框内；页面 `dev.logs` 无 `error` / `warn`。

## 2026-06-02 历史行程与评价反馈

- 执行：`python -m pytest tests\test_memory.py tests\test_feedback.py tests\test_frontend_contract.py`
- 结果：41 passed，其中前端契约覆盖“历史行程”入口、评价面板、反馈字段和新增 API 方法。
- 执行：`npm.cmd run build`
- 结果：Vite production build 通过。
- 详情增强追加验证：`python -m pytest tests\test_frontend_contract.py` 32 passed；`npm.cmd run build` 通过。契约覆盖历史行程详情中的行程明细、执行结果和已有评价区块。

## 2026-05-31 主线长耗时提示与本地账号卡回归

- 红灯契约：新增 `tests/test_frontend_contract.py::test_frontend_long_main_chain_copy_does_not_describe_retry`，修复前命中旧文案“正在重试生成主线行程”。
- 账号卡契约：新增 `tests/test_frontend_contract.py::test_frontend_local_account_cards_show_account_identifier`，确认本地邮箱账号副标题包含账号标识，避免同昵称账号难以区分。
- 聚焦命令：`./.venv/bin/python -m pytest tests/test_frontend_contract.py::test_frontend_long_main_chain_copy_does_not_describe_retry tests/test_frontend_contract.py::test_frontend_local_account_cards_show_account_identifier -q`，结果 `2 passed`。
- 构建验证：`cd frontend && npm run build`，结果通过，Vite 成功生成生产构建。

## 2026-05-28 未登录态登录页强制验证

- 静态契约：新增 `tests/test_frontend_contract.py::test_frontend_unauthenticated_users_are_forced_to_login_screen`，覆盖启动路由重写、未登录导航收敛、问卷期导航收敛和退出登录回到登录页。
- 回归命令：`pytest tests/test_frontend_contract.py -q`。
- 构建验证：在 `frontend/` 目录执行 `npm run build`，确认登录态路由限制未破坏现有打包链路。

## 2026-05-28 新账号邮箱化与账号展示验证

- 静态检查：`get_errors` 验证 `frontend/src/App.vue`，结果无错误。
- 构建验证：在 `frontend/` 目录执行 `npm run build`，Vite 生产构建通过。
- 覆盖点：新账号注册表单改为邮箱文案与邮箱格式校验；“我的”页资料头部显示邮箱账号而不是内部 `user_id`；登录入口继续兼容预设账号快捷登录。

## 2026-05-28 新账号创建与初始化问卷验证

- 静态检查：`get_errors` 验证 `frontend/src/App.vue`、`frontend/src/services/api.js`、`frontend/src/styles.css`，结果均为无错误。
- 构建验证：在 `frontend/` 目录执行 `npm run build`，Vite 生产构建通过。
- 覆盖点：默认不再自动登录预设账号；“我的”页可创建新账号；注册后跳转初始化问卷；问卷页可提交并锁定未完成账号的导航。
- 当前未补浏览器自动化用例；本轮以静态检查和生产构建作为前端回归验证。

## 2026-05-30 运行时追问失败保留答案回归

- 新增契约：`resumeRuntimeClarification()` 继续调用 `API.resumePlanClarification` 并恢复计划树轮询；失败分支只写入 `apiError`，不调用 `clearClarificationAnswers()`，避免“关键请求失败”后清空用户刚选的答案。
- 组合命令：`./.venv/bin/python -m pytest tests/test_plan_tree.py tests/test_plan_backfill_tasks.py tests/test_frontend_contract.py tests/test_parser.py -q`，结果 `138 passed in 7.12s`。
- 构建验证：`cd frontend && npm run build`，结果通过，Vite 成功生成生产构建。
- 真实接口复验：创建前追问按实际问题连续回答两轮后，`POST /api/plan` 返回 `status="ready"` 与计划 `p_20260530211156954713`，未出现“关键请求失败”。

## 2026-05-30 首页记忆入口图标主题色验证

- 构建验证：`cd frontend && npm run build`，结果通过，Vite 成功生成生产构建。
- 浏览器验证：Codex in-app Browser 打开 `http://127.0.0.1:3000/` 并刷新首页，旗标图标计算样式为 `backgroundColor: rgb(255, 209, 0)`、`backgroundImage: none`，与 `--brand` 主题黄色一致。
- 交互验证：首页记忆入口 `.home-memory-entry` 唯一匹配，点击后进入 `?screen=memory`，页面展示“管理账号、记忆和推荐偏好”。
- 控制台验证：刷新后未发现 `error` 或 `warn` 级别前端日志。

## 2026-05-28 执行进度与运行时追问测试

- 前端契约扩展覆盖 `unsupported_actions` 兼容展示、可执行动作过滤、成功数进度环、执行后行程页入口，以及运行时追问恢复接口。
- 前端契约扩展覆盖追问选项无右侧圆形勾选框、无 `✓` 文本，“推荐”标签与选中边框使用主题黄色，自定义输入框不再被右侧保留列压缩。
- 前端契约扩展覆盖本地餐厅预约和活动票务不再被静态归为未接入动作；执行确认会把 `reserve_restaurant` 与 `book_activity_ticket` 提交给后端处理。
- 专项命令：`.venv/bin/python -m pytest tests/test_frontend_contract.py::test_frontend_execution_excludes_unsupported_actions_from_progress_and_restores_runtime_questions tests/test_frontend_contract.py::test_frontend_onboarding_choice_has_no_checkmark_layout_shift -q`，结果 `2 passed in 0.19s`。
- 构建验证：`cd frontend && npm run build`，结果通过，Vite 成功生成生产构建。
- 回归命令：`.venv/bin/python -m pytest tests/test_executor.py tests/test_agent_core_graphs.py tests/test_plan_tree.py tests/test_parser.py tests/test_frontend_contract.py tests/test_demo_mock_provider.py -q`，结果 `178 passed in 10.31s`。
- 全量 Python 回归：`.venv/bin/python -m pytest -q`，结果 `239 passed in 23.63s`。
- 浏览器验证：Codex in-app Browser 打开 `http://127.0.0.1:3000/?screen=onboarding`，选中“朋友聚会”后活动选项 `activeBCount=0`、无 `✓` 文本，四个选项高度均为 `72px`；打开 `?screen=execution`，导航包含“执行”且不含“消息”，页面未出现旧 `山海轻食` demo 文案。
- 真实 HTTP smoke：追问页可接收 `q_meal_coverage` 并继续生成；后续时间线未出现内部质量错误文本或脏资源。

## 2026-05-28 真实时间与预约车辆文案测试

- 前端契约扩展覆盖 `system_time_context` 写入，以及车辆预约详情使用“预约上车时间”而不是“几分钟后接驾”。
- 专项命令：`.venv/bin/python -m pytest tests/test_frontend_contract.py::test_frontend_execution_surfaces_ride_booking_vehicle_details -q`，结果 `1 passed in 0.20s`。
- 回归命令：`.venv/bin/python -m pytest tests/test_demo_mock_provider.py::test_demo_mock_ride_dispatch_failure_returns_fallback_mode_under_bad_weather tests/test_demo_mock_provider.py::test_demo_mock_ride_success_returns_stable_random_vehicle_details tests/test_executor.py tests/test_agent_core_graphs.py tests/test_frontend_contract.py -q`，结果 `33 passed in 0.71s`。
- 构建验证：`cd frontend && npm run build`，结果通过，Vite 成功生成生产构建。

## 2026-05-28 车辆预约详情与防重复执行测试

- 前端契约扩展覆盖执行日志进入预约详情页、车辆详情卡、上下车点展示、已执行动作在计划/确认界面标记完成并禁用重复提交。
- 专项命令：`.venv/bin/python -m pytest tests/test_frontend_contract.py::test_frontend_execution_surfaces_ride_booking_vehicle_details -q`，结果 `1 passed in 0.21s`。
- 回归命令：`.venv/bin/python -m pytest tests/test_demo_mock_provider.py::test_demo_mock_ride_dispatch_failure_returns_fallback_mode_under_bad_weather tests/test_demo_mock_provider.py::test_demo_mock_ride_success_returns_stable_random_vehicle_details tests/test_executor.py tests/test_agent_core_graphs.py tests/test_frontend_contract.py -q`，结果 `33 passed in 0.77s`。
- 构建验证：`cd frontend && npm run build`，结果通过，Vite 成功生成生产构建。

## 2026-05-27 打车预约执行展示测试

- 前端契约新增 `test_frontend_execution_surfaces_ride_booking_vehicle_details`，覆盖确认页预约车辆预告、执行日志“车辆已预约”、车牌/司机/车型字段和 `.vehicle-meta` 样式。
- 追加覆盖交通节点详情页进入：选择打车/自驾时展示“车辆预约”卡，并将主按钮改为“确认车辆预约”。
- 回归命令：`.venv/bin/python -m pytest tests/test_demo_mock_provider.py::test_demo_mock_ride_dispatch_failure_returns_fallback_mode_under_bad_weather tests/test_demo_mock_provider.py::test_demo_mock_ride_success_returns_stable_random_vehicle_details tests/test_executor.py tests/test_agent_core_graphs.py tests/test_frontend_contract.py -q`。
- 结果：`33 passed in 1.09s`。
- 构建验证：`cd frontend && npm run build`，结果通过，Vite 成功生成生产构建。

## 2026-05-26 追问页原因与推荐项构建验证

- 构建验证：`cd frontend && npm run build`，结果通过，Vite 成功生成 `dist/` 资源。
- 契约验证覆盖：`tests/test_frontend_contract.py::test_frontend_clarification_screen_uses_backend_questions` 确认追问页读取 `activeClarificationQuestion.reason`、展示 `option.recommended`，并在提交时携带 `_clarification_round`。
- 2026-05-27 追加覆盖：追问页识别 `option.custom_input`，选中后展示自定义输入框，并通过 `customClarificationPatch()` 写回自定义 patch。
- 2026-05-27 交互复验：`python -m pytest tests/test_frontend_contract.py::test_frontend_clarification_screen_uses_backend_questions -q` 通过，`npm run build` 通过；追问题卡横屏左对齐，自定义输入框内嵌在 `custom-choice` 选项中，题卡内提供上一题/下一题切换按钮。
- 2026-05-27 导航与样式复验：补充契约覆盖追问上下文下点击“探索”仍回到 clarification；首页记忆入口、题卡切换箭头、选项勾选圆点和自定义输入框间距完成样式修正。
- 2026-05-27 执行页复验：`npm run build` 通过；契约测试覆盖导航“执行”替换“消息”、旧 `risk` 页面不再渲染、执行状态查询占位、执行页不含固定 demo 商户/替代方案文案，行程路线补全进度条改为黄色。

## 2026-05-23 动态反问页构建验证

- 构建验证：`npm.cmd run build`，结果通过，Vite 成功生成 `dist/` 资源。
- 说明：直接执行 `npm run build` 时 PowerShell 因 `npm.ps1` 执行策略报错；改用 `npm.cmd` 运行同一脚本后通过。
- 契约验证：`python -m pytest tests/test_frontend_contract.py::test_frontend_clarification_screen_uses_backend_questions -q`，结果通过，确认前端渲染后端 `questions` 并提交 `_clarification_answers`。
- 交互增强复验：动态反问页改为单题轮播，选项展示 `description`；`npm.cmd run build` 继续通过。

## 2026-05-21 浏览器真实后端交互验证

- 环境：Codex in-app Browser，`http://127.0.0.1:3100/?screen=timeline`，生产构建由真实 Node 后端提供，未设置 `DEMO_USE_FAKE_LLM`。
- 流程：首页输入周末计划 -> 生成计划 -> 时间线等待后台补全 -> 打开节点备选 -> 点击“广州大剧院”。
- 结果：页面无前端错误日志；“备选路线预热”在任务完成后消失，没有停留在 `0/1` 或 `0/2`；点击备选后时间线首个活动从“广东省博物馆”切换为“广州大剧院”，前后交通节点同步更新为“天河公园 -> 广州大剧院”和“广州大剧院 -> 花城广场”。


## 2026-05-21 前端备选路线预热交互回归

- 命令：`.venv/bin/pytest -q tests/test_frontend_contract.py` 与 `npm run build`（在 `frontend/` 目录执行）。
- 结果：通过。
- 覆盖点：前端标准化 `switch_next_transport`；备选可点状态同时检查 `route_ready` 和下一主链回切路线；过期 `0/1` 进度由计划树状态兜底隐藏；备选路线未就绪的 409 会显示预热提示并触发轮询。


## 2026-05-20 备选路线预热进度验证

- 已执行 `E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build`，结果通过。
- 已执行 `python -m pytest tests/test_frontend_contract.py -q`（随组合命令覆盖），前端契约测试通过。
- 覆盖点：前端识别 `alternative_route_*` 进度、展示“备选路线预热”、禁用 `route_ready=false` 的备选，避免未预热备选触发切换。

## 2026-04-29 ~ 2026-05-09 早期测试（已压缩）

- **基础验证**：Vite 生产构建通过；后端 smoke 通过；9 页面完整流转无控制台错误；响应式视口矩阵 375-1440px 无横向溢出。
- **计划树交互**：首页→候选（首推/备选角标、三卡评分）→时间线（节点级展开、三选一按钮）→详情（推荐理由、评论摘要、备选替换）→确认→执行完整流转通过。
- **账号系统**：5 个预设账号登录/memory/退出全链路；登录态 sessionStorage 持久化；错误密码返回 401；真实 LLM 多账号计划生成分别返回不同画像。
- **快速设置**：8 项行内下拉 + 自定义输入通过；选项自动收起；行内浮层不撑开卡片；`plan_id` 竞态保护生效。
- **下拉交互**：胶囊样式、紧凑布局、`dropdown-slide` 动画、双向箭头、响应式行高/宽度/字号；选中态浅黄渐变无黑色外框；外部点击关闭。
- **交通展示**：多方案对比（taxi/walk/metro）推荐/已选标记；内部字段清洗（`medium`→`车流适中`）；详情页仅 transport 节点显示交通对比。
- **消息/空态/图片**：消息空态图标 + 文本容器；demo 图片 URL 移除；CSS 占位符显示；风险空态无溢出。
- **记忆页**：偏好标签只读、滑条拖动、历史编辑、隐私开关、黑色 toast；画像默认完整展开；退出按钮位于底部。
- **跨视口回归**：430/917/1366 宽度无横向溢出；时间线备选项窄屏横向滚动→宽屏三列；候选页固定四列指标；费用整数/1位小数格式化。

## 2026-05-10 14ceac4 视觉基线回收验证

## 2026-05-10 14ceac4 视觉基线回收验证

### 执行命令

```powershell
& "C:\Users\Coffee\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe" .\node_modules\vite\bin\vite.js build
pytest
```

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 前端构建 | 通过 | Vite build 成功，输出 `dist/assets/index-D6E6RAlk.js` 与 `dist/assets/index-BqpuKVO-.css` |
| 默认人数随账号变化 | 通过 | `defaultPartySizeForAccount()` 与 `applyMemoryProfile()` 仍保留，家庭/朋友/独处/约会账号默认人数逻辑未回退 |
| 候选评分命名 | 通过 | 候选卡继续使用“行程稳妥 / 动线便利 / 节点完整”命名 |
| 时间线备选浮层 | 通过 | `.timeline-option-dropdown` 仍为绝对定位二层浮层，不再撑开节点卡片 |
| 排队信息修复 | 通过 | 时间线 `queue-note` 与详情 `risk-strip` 仍只读取真实 `warning / risk_detail / risks[]` 字段，不回退到固定兜底文案 |
| 候选页视觉收敛 | 通过 | 候选卡移除行为匹配提示条，顶部指标恢复固定四列，主信息顺序回到标题 / 评分 / 状态为主 |
| 行为画像功能保留 | 通过 | “我的”页保留行为画像摘要与展开能力，但默认收敛为单条摘要，不再默认铺满维度条 |
| Python 全量回归 | 部分通过 | `53 passed, 1 failed`；失败位于 `tests/test_demo_mock_provider.py::test_demo_mock_weather_forecast_and_route_weather_adjustment`，报错为 `KeyError: 'route_summary'`，与本次前端展示收敛无直接关联 |

## 2026-05-10 天气、日期与完整画像恢复验证

### 执行命令

```powershell
E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build
python -m pytest
python - <<'PY'
from pathlib import Path
from playwright.sync_api import sync_playwright
PY
```

实际浏览器校验使用 Python Playwright + 本机 Microsoft Edge，访问 `http://127.0.0.1:3000/?screen=home` 与 `?screen=memory`。

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 前端构建 | 通过 | Vite build 成功，输出 `dist/assets/index-CrTbcw73.css` 与 `dist/assets/index-DqwLocTs.js` |
| 首页日期系统 | 通过 | 首页快速设置中重新出现“日期”，支持日期快捷项和原生日期输入 `min/max` 限制 |
| 首页天气卡 | 通过 | `.weather-card` 实际渲染，显示天气标题、风险等级、降水、风力与刷新按钮 |
| 天气刷新链路 | 通过 | 生成计划前会先刷新天气，`buildPlanFormData()` 会写入 `target_date / date_label / weather_context` |
| 时间线浮层规则 | 通过 | 浏览器内直接读取样式表，`.timeline-option-dropdown` 的 `position` 仍为 `absolute`，未被天气/日期回补覆盖 |
| 时间线天气提示 | 通过 | 时间线模板恢复 `已参考天气` 标签，但继续保留真实风险字段判断 |
| 用户画像完整展开 | 通过 | “我的”页默认渲染 4 条 `behavior-axis` 和 4 条 `behavior-evidence`，无需额外点击展开 |
| 浏览器错误 | 通过 | Playwright 捕获 `console error/warning` 为 `0`，`pageerror` 为 `0` |
| Python 全量回归 | 部分通过 | `53 passed, 1 failed`；失败仍为 `tests/test_demo_mock_provider.py::test_demo_mock_weather_forecast_and_route_weather_adjustment`，报 `KeyError: 'route_summary'`，属于后端 mock 路线字段问题 |

### 证据截图

- `C:/Users/Coffee/AppData/Local/Temp/ai-hackathon-verify/home-weather-date.png`
- `C:/Users/Coffee/AppData/Local/Temp/ai-hackathon-verify/memory-behavior-expanded.png`

## 2026-05-10 远端画像提示内容补回验证

### 执行命令

```powershell
E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build
python -m pytest
python - <<'PY'
from playwright.sync_api import sync_playwright
PY
```

其中候选卡验证使用 Playwright mocked flow：拦截 `POST /api/plan` 与 `POST /api/plan/select`，直接构造最小候选结果，验证 `home -> 生成计划 -> candidates` 的真实渲染链路。

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 远端差异核对 | 通过 | `git show origin/main:frontend/src/App.vue` / `styles.css` 确认 `14ceac4` 之后远端在本地缺失的核心前端内容主要是候选卡 `matchHint` 与画像卡 `matching_hint` 层次 |
| 候选卡匹配提示 | 通过 | mocked 生成链路进入 `?screen=candidates` 后渲染出 `2` 张候选卡、`2` 条 `.match-strip.compact`，首条文案为“降低排队、换乘和预约不确定性；优先短距离和少跨区动线；提高同行互动和氛围匹配权重” |
| 画像卡摘要层次 | 通过 | `?screen=memory` 下 `.behavior-summary` 存在，`footer` 单独展示 `matching_hint`，同时保留 `4` 条画像维度 |
| 天气/日期保留 | 通过 | `?screen=home` 仍可看到日期入口和 `.weather-card` |
| 浏览器控制台 | 说明见备注 | mocked `POST /api/plan/select` 返回预期 `409 NODE_NOT_READY`，浏览器记录了 1 条对应资源错误；其余未出现新增页面脚本错误 |
| 前端构建 | 通过 | Vite build 成功，输出 `dist/assets/index-DTbFPK9d.css` 与 `dist/assets/index-DohYr3kB.js` |
| Python 全量回归 | 部分通过 | `53 passed, 1 failed`；失败仍为 `tests/test_demo_mock_provider.py::test_demo_mock_weather_forecast_and_route_weather_adjustment`，报 `KeyError: 'route_summary'`，与本轮前端模板调整无关 |

### 证据截图

- `C:/Users/Coffee/AppData/Local/Temp/ai-hackathon-verify/home-weather-date-matchhint.png`
- `C:/Users/Coffee/AppData/Local/Temp/ai-hackathon-verify/candidates-matchhint-mocked-flow.png`
- `C:/Users/Coffee/AppData/Local/Temp/ai-hackathon-verify/memory-behavior-hint-footer.png`

## 2026-05-11 前端天气与交通详情回归验证

### 执行命令

```powershell
python -m pytest
E:\Apps\nodejs\node.exe --check server\routes\demoMock.js
E:\Apps\nodejs\node.exe --check server\routes\plan.js
E:\Apps\nodejs\node.exe --check server\index.js
E:\Apps\nodejs\node.exe --check server\services\planBackfillTasks.js
E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build
```

浏览器验证使用 Playwright fallback + Microsoft Edge，访问 `http://127.0.0.1:3000`，并用 mock API 覆盖 `home -> candidates -> timeline -> detail`。验证前发现 `3000` 处于开发代理模式且 `5173` 未监听，已按现有端口设计启动 Vite `127.0.0.1:5173` 恢复代理。

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| Python 全量回归 | 通过 | `54 passed` |
| Node 语法检查 | 通过 | `server/routes/demoMock.js`、`server/routes/plan.js`、`server/index.js`、`server/services/planBackfillTasks.js` 均通过 `--check` |
| 前端构建 | 通过 | Vite build 成功，最新输出 `dist/assets/index-DJ6mQJxJ.js` 与 `dist/assets/index-WUBwD8hr.css` |
| 天气卡视觉 | 通过 | `.weather-card` 背景为通用纸面色，`background-image: none`，边框为通用白色半透明边框 |
| 候选页宽度 | 通过 | `600px` 视口下 `documentElement.scrollWidth = 600`；`360px` 视口下 `scrollWidth = 360`，无横向溢出 |
| 时间线备选浮层 | 通过 | 切换备选后 `.timeline-option-dropdown .panel-option` 非选中项 `background-image: none`、`box-shadow: none`，未出现错误有色背景 |
| 交通节点详情 | 通过 | 交通节点详情页存在 `.transport-card`，不存在 `.alt-card` 与底部 `.secondary` 换备选按钮 |
| 交通评论摘要 | 通过 | 评论摘要显示交通推荐原因“已参考天气，雨天优先减少步行换乘。”，不再重复路线摘要 |
| 浏览器控制台 | 通过 | Playwright 捕获 `console error/warning` 与 `pageerror` 数量为 0 |

### 证据截图

- `C:/Users/Coffee/AppData/Local/Temp/aihack-home-weather.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-candidates-width.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-timeline-dropdown.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-detail-transport.png`

## 2026-05-12 横向视口启动入口与 UI 适配验证

### 执行命令

```powershell
.\quick-start.ps1 -CheckOnly -NoInstall -SkipPythonDeps
E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build
python -m pytest
E:\Apps\nodejs\node.exe --check server\index.js
git diff --check
```

横屏浏览器验证使用 Playwright fallback + Microsoft Edge，访问 `http://127.0.0.1:3000`，并通过 mock API 覆盖 `home -> candidates -> timeline -> detail -> memory`。验证视口为 `667x375`、`844x390`、`932x430`、`1024x600`、`1180x720`、`1366x768`。

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 启动入口检查 | 通过 | `-CheckOnly` 输出 `Browser URL: http://127.0.0.1:3000` 与 `Vite URL: http://127.0.0.1:5173` |
| 前端构建 | 通过 | Vite build 成功，最新输出 `dist/assets/index-DkzDTY22.css` 与 `dist/assets/index-DwrCU40h.js` |
| Python 全量回归 | 通过 | `54 passed` |
| Node 语法检查 | 通过 | `server/index.js` 通过 `--check` |
| Git 空白检查 | 通过 | `git diff --check` 无空白错误，仅提示 Windows CRLF 转换 |
| 横屏无横向溢出 | 通过 | 6 组横屏视口下 `home / candidates / timeline / detail / memory` 均满足 `scrollWidth <= innerWidth` |
| 横屏布局重叠 | 通过 | Playwright 检查关键卡片、tabbar 与底部/静态操作区均无重叠 |
| 候选页横屏网格 | 通过 | `1024x600 / 1180x720 / 1366x768` 下候选页展示 3 张方案卡并保持屏幕内宽度稳定 |
| 浏览器控制台 | 通过 | Playwright 捕获 `console error/warning` 与 `pageerror` 数量为 0 |

### 证据截图

- `C:/Users/Coffee/AppData/Local/Temp/aihack-landscape-verify/667x375-home.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-landscape-verify/844x390-candidates.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-landscape-verify/932x430-timeline.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-landscape-verify/1024x600-detail.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-landscape-verify/1180x720-memory.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-landscape-verify/1366x768-candidates.png`

## 2026-05-12 横屏分区重排与状态区修正验证

### 执行命令

```powershell
E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build
python -m pytest
E:\Apps\nodejs\node.exe $env:TEMP\aihack-landscape-matrix.js
git diff --check
```

浏览器验证使用 Playwright fallback + Microsoft Edge，访问 `http://127.0.0.1:3000`，并在 mock 计划流中覆盖 `home -> candidates -> timeline -> detail -> memory`。额外使用 `1341x795` 宽屏检查用户标注的时间线状态卡、候选页背景、首页三列和详情页三列布局。

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 前端构建 | 通过 | Vite build 成功，最新输出 `dist/assets/index-BLwSnHGJ.css` 与 `dist/assets/index-BDhJGgGN.js` |
| Python 全量回归 | 通过 | `54 passed` |
| Git 空白检查 | 通过 | `git diff --check` 无空白错误，仅提示 Windows CRLF 转换 |
| 横屏矩阵 | 通过 | `667x375 / 844x390 / 932x430 / 1024x600 / 1180x720 / 1366x768` 下无横向溢出、无关键区域重叠、无 console error/pageerror |
| 首页横屏三列 | 通过 | `1366x768` 下输入、快速设置、天气三块横向并列；记忆入口位于标题区右侧；快速设置按钮宽度约为卡片宽度 92% |
| 候选页背景 | 通过 | `1366x768` mock 候选页截图中页面不再出现整块蓝/黄/绿渐变背景，方案卡保留普通纸面卡片背景 |
| 时间线状态卡 | 通过 | `1341x795` 下状态摘要卡位于左侧，宽度约 `330px`；右侧时间线区域独立排布 |
| 详情页横屏三列 | 通过 | `1341x795` 下推荐理由、评论摘要、备选方案并排展示；交通节点同一规则可容纳交通对比卡 |
| 我的页压缩 | 通过 | 横屏下行为画像隐藏 evidence 与页脚提示；隐私与控制卡位于退出登录按钮上方 |

### 证据截图

- `C:/Users/Coffee/AppData/Local/Temp/aihack-landscape-verify/1366x768-home.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-landscape-verify/1366x768-candidates.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-landscape-verify/1366x768-timeline.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-landscape-wide-verify/wide-1341x795-detail.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-landscape-wide-verify/wide-1341x795-memory.png`

## 2026-05-12 首页快速设置浮层与我的页紧凑修复验证

### 执行命令

```powershell
E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build
python -m pytest
E:\Apps\nodejs\node.exe $env:TEMP\aihack-home-memory-check.js
git diff --check
```

浏览器验证使用 Playwright fallback + Microsoft Edge，访问 `http://127.0.0.1:3000`，覆盖 `600x795` 竖屏、`844x390` 手机横屏和 `1366x768` 桌面横屏。

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 前端构建 | 通过 | Vite build 成功，最新输出 `dist/assets/index-_3EV30zi.css` 与 `dist/assets/index-BRh2QeB5.js` |
| Python 全量回归 | 通过 | `54 passed` |
| Git 空白检查 | 通过 | `git diff --check` 无空白错误，仅提示 Windows CRLF 转换 |
| 快速设置浮层 | 通过 | 三组视口下 `.setting-dropdown` 为 `position: absolute`，快速设置卡片高度保持不变，例如竖屏 `501 -> 501`、横屏 `403 -> 403` |
| 账号快捷预设 | 通过 | 默认家庭账号展示 7 个快捷预设，点击最后一项可写入“如果天气不好，优先安排室内亲子活动和近距离晚餐” |
| 首页生成按钮 | 通过 | 首页主按钮宽度与同视口详情页“确认这个节点”主按钮一致：竖屏 `215px` 对 `214.78px`，横屏 `312px` 对 `311.73px` |
| 我的页横屏布局 | 通过 | 横屏下退出登录按钮位于画像、隐私和历史区之后，并保持宽条样式；`844x390 / 1366x768` 均无横向溢出 |
| 浏览器控制台 | 通过 | Playwright 捕获 `console error/warning` 与 `pageerror` 数量为 0 |

### 证据截图

- `C:/Users/Coffee/AppData/Local/Temp/aihack-home-memory-check/portrait-600x795-home-dropdown.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-home-memory-check/landscape-phone-844x390-home-dropdown.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-home-memory-check/landscape-desktop-1366x768-home-dropdown.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-home-memory-check/landscape-phone-844x390-memory.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-home-memory-check/landscape-desktop-1366x768-memory.png`

## 2026-05-12 首页快速设置弹层锚点与选中态修正验证

### 执行命令

```powershell
E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build
E:\Apps\nodejs\node.exe $env:TEMP\aihack-setting-dropdown-check.js
python -m pytest
git diff --check
```

浏览器验证使用 Playwright fallback + Microsoft Edge，访问 `http://127.0.0.1:3000/?screen=home`，覆盖 `600x795`、`844x390`、`1366x768` 三组视口。

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 前端构建 | 通过 | Vite build 成功，最新输出 `dist/assets/index-CETOk7R7.css` 与 `dist/assets/index-Bgf5A5HR.js` |
| Python 全量回归 | 通过 | `54 passed` |
| Git 空白检查 | 通过 | `git diff --check` 无空白错误，仅提示 Windows CRLF 转换 |
| 浮层位置 | 通过 | 三组视口下浮层均在按钮下方 `8px`，如竖屏 `button.bottom=500.55 / dropdown.y=508.55` |
| 浮层宽度 | 通过 | 三组视口下浮层 `x/width` 与按钮完全一致，如桌面横屏 `562.66 / 334.67` |
| 不撑开卡片 | 通过 | 快速设置卡片高度不变，如竖屏 `501 -> 501`，手机横屏 `403 -> 403` |
| 关闭入口 | 通过 | `.setting-dropdown` 内 `header=0`、`.sheet-close=0` |
| 黄色选中态 | 通过 | 展开按钮背景为 `rgba(255, 255, 255, 0.96)`，选中项背景为透明，无黄色背景 |
| 浏览器控制台 | 通过 | Playwright 捕获 `console error/warning` 与 `pageerror` 数量为 0 |

### 证据截图

- `C:/Users/Coffee/AppData/Local/Temp/aihack-setting-dropdown-check/portrait-600x795-setting-dropdown.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-setting-dropdown-check/landscape-844x390-setting-dropdown.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-setting-dropdown-check/landscape-1366x768-setting-dropdown.png`

## 2026-05-12 首页底部弹层避让与我的页等宽栈修复验证

### 执行命令

```powershell
E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build
E:\Apps\nodejs\node.exe $env:TEMP\aihack-home-memory-followup-check.js
python -m pytest
git diff --check
```

浏览器验证使用 Playwright fallback + Microsoft Edge，访问 `http://127.0.0.1:3000`，覆盖 `600x795` 竖屏和 `1366x768` 横屏。

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 前端构建 | 通过 | Vite build 成功，最新输出 `dist/assets/index-ByQlj7I8.css` 与 `dist/assets/index-BC2fcbdH.js` |
| Python 全量回归 | 通过 | `54 passed` |
| Git 空白检查 | 通过 | `git diff --check` 无空白错误，仅提示 Windows CRLF 转换 |
| 底部快速设置弹层避让 | 通过 | 竖屏下 `dropdown.bottom=362.55`、`button.y=370.55`、`hero.y=751.44`；横屏下 `dropdown.bottom=480`、`button.y=488`、`hero.y=564`，均未遮挡生成按钮 |
| 快速设置卡片高度 | 通过 | 打开底部菜单时卡片不被撑开：竖屏 `501 -> 501`，横屏 `430 -> 430` |
| 生成按钮宽度 | 通过 | 首页主按钮与 detail 主按钮同宽：竖屏 `215 / 214.78`，横屏 `312 / 311.73` |
| 首页提示行 | 通过 | `.trust-row` 数量为 `0` |
| 外部点击关闭 | 通过 | 点击标题区后 `.setting-dropdown` 数量变为 `0` |
| 按钮反馈 | 通过 | 快速设置展开态为白底、黄色边框，与时间线备选入口反馈一致，不使用黄色背景 |
| 我的页横屏等宽等间距 | 通过 | 五张功能卡宽度均为 `555px`；左列间距 `12/12`，右列间距 `12`；退出登录按钮位于两列下方 |
| 浏览器控制台 | 通过 | Playwright 捕获 `console error/warning` 与 `pageerror` 数量为 0 |

### 证据截图

- `C:/Users/Coffee/AppData/Local/Temp/aihack-home-memory-followup-check/portrait-600x795-home-dropup.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-home-memory-followup-check/landscape-1366x768-home-dropup.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-home-memory-followup-check/landscape-1366x768-memory.png`

## 2026-05-12 首页横屏错误提示位置修正验证

### 执行命令

```powershell
E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build
E:\Apps\nodejs\node.exe $env:TEMP\aihack-api-error-position-check.js
python -m pytest
git diff --check
```

浏览器验证使用 Playwright fallback + Microsoft Edge，访问 `http://127.0.0.1:3000/?screen=home`，在 `1348x795` 横屏视口注入同类 `.api-error` 文案验证布局。

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 前端构建 | 通过 | Vite build 成功，最新输出 `dist/assets/index-C3A1su_Q.css` 与 `dist/assets/index-D_cAOiI6.js` |
| Python 全量回归 | 通过 | `54 passed` |
| Git 空白检查 | 通过 | `git diff --check` 无空白错误，仅提示 Windows CRLF 转换 |
| 错误提示位置 | 通过 | 生成按钮 `bottom=618`，错误提示 `y=634`，位于按钮下方且间距约 `16px` |
| 错误提示重叠 | 通过 | `.api-error` 与 `.hero-primary` 无矩形重叠 |
| 错误提示宽度 | 通过 | `.api-error` 宽度 `680px`，位于首页容器 `158-1284px` 范围内 |
| 首页提示行 | 通过 | `.trust-row` 数量为 `0` |
| 浏览器控制台 | 通过 | Playwright 捕获 `console error/warning` 与 `pageerror` 数量为 0 |

### 证据截图

- `C:/Users/Coffee/AppData/Local/Temp/aihack-api-error-position-check/home-api-error-below-button.png`

## 2026-05-12 首页快速设置菜单覆盖生成按钮层级修正验证

### 执行命令

```powershell
E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build
E:\Apps\nodejs\node.exe $env:TEMP\aihack-dropdown-over-button-check.js
python -m pytest
git diff --check
```

浏览器验证使用 Playwright fallback + Microsoft Edge，访问 `http://127.0.0.1:3000/?screen=home`，覆盖 `600x795` 竖屏和 `1348x795` 横屏。

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 前端构建 | 通过 | Vite build 成功，最新输出 `dist/assets/index-BLnlIwnR.css` 与 `dist/assets/index-DrH5xPs-.js` |
| Python 全量回归 | 通过 | `54 passed` |
| Git 空白检查 | 通过 | `git diff --check` 无空白错误，仅提示 Windows CRLF 转换 |
| 菜单弹出方向 | 通过 | 预算菜单从按钮下方弹出：横屏 `button.bottom=480`，`dropdown.y=488` |
| 菜单覆盖生成按钮 | 通过 | 横屏下预算菜单与生成按钮重叠 `312x54`，且 `elementFromPoint` 命中菜单选项“中等预算” |
| 层级 | 通过 | `.setting-dropdown z-index=80`，`.condition-card z-index=30`，菜单位于生成按钮上层 |
| 不撑开卡片 | 通过 | 打开预算菜单时卡片高度不变：竖屏 `501 -> 501`，横屏 `430 -> 430` |
| 外部点击关闭 | 通过 | 点击标题区后 `.setting-dropdown` 数量变为 `0` |
| 浏览器控制台 | 通过 | Playwright 捕获 `console error/warning` 与 `pageerror` 数量为 0 |

### 证据截图

- `C:/Users/Coffee/AppData/Local/Temp/aihack-dropdown-over-button-check/portrait-600x795-budget-dropdown-over-button.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-dropdown-over-button-check/landscape-1348x795-budget-dropdown-over-button.png`

## 2026-05-12 首页快速设置菜单不透明度修正验证

### 执行命令

```powershell
E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build
E:\Apps\nodejs\node.exe $env:TEMP\aihack-dropdown-opacity-check.js
python -m pytest
git diff --check
```

浏览器验证使用 Playwright fallback + Microsoft Edge，访问 `http://127.0.0.1:3000/?screen=home`，在 `600x795` 视口打开“紧张度”二级菜单检查实际渲染样式。

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 前端构建 | 通过 | Vite build 成功，最新输出 `dist/assets/index-DoLeGo6M.css` 与 `dist/assets/index-82lW4miE.js` |
| Python 全量回归 | 通过 | `54 passed` |
| Git 空白检查 | 通过 | `git diff --check` 无空白错误，仅提示 Windows CRLF 转换 |
| 菜单背景不透明度 | 通过 | `.setting-dropdown` 实际背景为 `rgba(255, 255, 255, 0.98)` |
| 菜单边框 | 通过 | 边框为 `rgba(255, 255, 255, 0.96)`，内描边为 `rgba(255, 255, 255, 0.92)` |
| 横向溢出 | 通过 | `scrollWidth=600`，`innerWidth=600` |
| 浏览器控制台 | 通过 | Playwright 捕获 `console error/warning` 与 `pageerror` 数量为 0 |

### 证据截图

- `C:/Users/Coffee/AppData/Local/Temp/aihack-dropdown-opacity-check/home-setting-dropdown-opaque.png`

## 2026-05-12 首页快速设置菜单交互与动画优化验证

### 执行命令

```powershell
E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build
$env:NODE_PATH='C:\Users\Coffee\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\node_modules'; E:\Apps\nodejs\node.exe $env:TEMP\aihack-quick-menu-animation-check.js
python -m pytest
git diff --check
```

浏览器验证使用 Playwright fallback + Microsoft Edge，访问 `http://127.0.0.1:3000/?screen=home`，在 `600x795` 视口打开“紧张度”二级菜单并执行外部点击关闭、再次打开。

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 前端构建 | 通过 | Vite build 成功，输出 `dist/assets/index-drIZt2n-.css` 与 `dist/assets/index-BlK5d7eA.js` |
| Python 全量回归 | 通过 | `54 passed in 10.01s` |
| Git 空白检查 | 通过 | `git diff --check` 无空白错误，仅提示 Windows LF/CRLF 转换 |
| 首次点击可见耗时 | 通过 | Playwright 记录打开菜单至可见约 `210.4ms` |
| 点击/弹出动画一致性 | 通过 | 按钮与菜单共用 `--quick-menu-duration: 190ms` 与 `--quick-menu-ease` |
| 菜单动画性能 | 通过 | 菜单进入/退出只动画 `opacity` 与 `transform`，不再动画 `max-height`、`padding` 或 `filter` |
| 厚磨砂视觉 | 通过 | `.setting-dropdown` 背景为 `rgba(255, 255, 255, 0.992)`，`backdrop-filter` 为 `blur(34px) saturate(0.96) brightness(1.06)` |
| 外部点击关闭 | 通过 | 点击输入区后 `.setting-dropdown` 数量为 `0`，再次点击按钮可重新打开 |
| 横向溢出 | 通过 | `scrollWidth=600`，`innerWidth=600` |
| 浏览器控制台 | 通过 | Playwright 捕获 `console error/warning` 与 `pageerror` 数量为 0 |

### 证据截图

- `C:/Users/Coffee/AppData/Local/Temp/aihack-quick-menu-animation-check/home-quick-menu-animation.png`

## 2026-05-12 备选方案菜单交互与弹出动画同步验证

### 执行命令

```powershell
E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build
$env:NODE_PATH='C:\Users\Coffee\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\node_modules'; E:\Apps\nodejs\node.exe $env:TEMP\aihack-alternative-menu-animation-check.js
$env:NODE_PATH='C:\Users\Coffee\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\node_modules'; E:\Apps\nodejs\node.exe $env:TEMP\aihack-detail-alternative-panel-check.js
python -m pytest
git diff --check
```

浏览器验证使用 Playwright fallback + Microsoft Edge。为避免真实模型接口生成耗时影响前端动画验证，脚本对 `/api/plan`、`/api/plan/select`、`/api/plan/{id}/tree` 使用兼容后端契约的 mock 响应，验证路径为 `home -> candidates -> timeline -> 打开时间线备选菜单` 以及 `timeline -> detail -> 换成备选`。

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 时间线备选菜单打开 | 通过 | `.node-option-entry` 点击后 `.timeline-option-dropdown` 可见，首次可见耗时约 `67.1ms` |
| 时间线菜单动画 | 通过 | 仍使用 `dropdown-slide`，仅动画 `opacity` 与 `transform`，不引入 `max-height/filter` 动画 |
| 时间线菜单磨砂 | 通过 | 背景为 `rgba(255, 255, 255, 0.992)`，`backdrop-filter` 为 `blur(34px) saturate(0.96) brightness(1.06)` |
| 时间线按钮点击反馈 | 通过 | 按钮 transition 为 `0.19s cubic-bezier(0.2, 0.8, 0.2, 1)`，并使用 `translate3d` 合成层 |
| 详情页备选弹层 | 通过 | `.interaction-sheet` 使用 `quick-sheet-rise`，时长 `0.19s` |
| 详情页备选列表磨砂 | 通过 | `.compact-choice-list` 同步 `blur(34px)` 厚磨砂、`contain: layout paint` 与 `will-change: opacity, transform` |
| 横向溢出 | 通过 | 两条验证路径均为 `scrollWidth=600`、`innerWidth=600` |
| 浏览器控制台 | 通过 | 两条 Playwright 验证路径均无 `console error/warning` 与 `pageerror` |

### 证据截图

- `C:/Users/Coffee/AppData/Local/Temp/aihack-alternative-menu-animation-check/timeline-alternative-menu-animation.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-alternative-menu-animation-check/detail-alternative-panel-animation.png`

## 2026-05-12 快速设置标题专属图标验证

### 执行命令

```powershell
E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build
$env:NODE_PATH='C:\Users\Coffee\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\node_modules'; E:\Apps\nodejs\node.exe $env:TEMP\aihack-quick-title-icon-check.js
git diff --check
```

浏览器验证使用 Playwright fallback + Microsoft Edge，访问 `http://127.0.0.1:3000/?screen=home`，检查首页快速设置条件标题图标。

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 前端构建 | 通过 | Vite build 成功，输出 `dist/assets/index-BSAkdjdK.css` 与 `dist/assets/index-C9qSpPJ9.js` |
| 专属图标 | 通过 | 标题前图标 class 为 `line-icon icon-sliders quick-title-icon` |
| 不复用星标 | 通过 | “快速设置条件”标题文本不包含 `✦` |
| 主题色与尺寸 | 通过 | 图标颜色为 `rgb(255, 196, 0)`，宽度为 `18px` |
| 横向溢出 | 通过 | `scrollWidth=600`，`innerWidth=600` |
| 浏览器控制台 | 通过 | Playwright 捕获 `console error/warning` 与 `pageerror` 数量为 0 |

### 证据截图

- `C:/Users/Coffee/AppData/Local/Temp/aihack-quick-title-icon-check/home-quick-setting-title-icon.png`
## 2026-05-13 天气源切换与高德 API 链路验证

### 执行命令

```powershell
npm.cmd run build
python -m pytest tests\test_amap_client.py tests\test_cli.py
node <临时脚本> # 启动 Node API 后调用 POST /api/amap action=weather city=110108
```

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 前端构建 | 通过 | Vite build 成功，证明 `App.vue` 天气源设置和 `api.js` 高德归一化逻辑语法可用 |
| 高德客户端单测 | 通过 | `tests/test_amap_client.py` 与 `tests/test_cli.py` 共 `3 passed` |
| 真实高德天气 API | 通过 | 通过 Node `/api/amap` 调用 `weather`，城市 `110108` 返回 `status=1`、`info=OK`、`infocode=10000` |
| 高德天气数据 | 通过 | 返回城市为 `海淀区`，`adcode=110108`，天气 `多云`，温度 `27`，报告时间 `2026-05-13 10:03:34` |
| 决策天气上下文 | 通过 | 前端 `buildPlanFormData()` 继续写入 `weather_context`，高德模式下该字段来自同一份 `/api/amap` 实时天气结果 |

### 结论

前端展示天气和计划决策使用的天气上下文已经统一支持 `demo` 与 `amap` 两种来源；切换到高德 API 后，真实接口可完成后端代理调用、前端数据归一化和计划参数传递。
## 2026-05-13 高德天气主卡加载修复验证

### 执行命令

```powershell
npm.cmd run build
python -m pytest tests\test_amap_client.py tests\test_cli.py
python -m src.main amap --input <base 天气请求 JSON>
python -m src.main amap --input <all 天气请求 JSON>
node <Playwright 验证脚本>
```

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 前端构建 | 通过 | Vite build 成功，输出 `dist/assets/index-BdlSngTu.js` |
| 高德单测 | 通过 | `tests/test_amap_client.py` 与 `tests/test_cli.py` 共 `3 passed` |
| 高德实时天气 | 通过 | `extensions=base` 返回 `海淀区`、`晴`、`28℃`、`西北风`、`≤3`、`reporttime=2026-05-13 11:07:51` |
| 高德预报天气 | 通过 | `extensions=all` 返回 2026-05-13 到 2026-05-16 四天 `casts` |
| 前端页面验证 | 通过 | 本地生产入口 `http://127.0.0.1:3000/?screen=home` 设置高德模式后，天气卡显示 `晴 / 28℃ / 3级`，不再显示 `待加载 / 0℃ / 0级` |
| 浏览器请求 | 通过 | 页面验证期间未捕获到 4xx/5xx 响应 |

### 结论

高德 API 模式下，天气卡主信息已经由实时天气 `lives` 填充，周预报由 `casts` 填充；当实时接口异常时也会使用预报数据兜底，不再出现截图中的无法加载状态。

## 2026-05-13 广州城市源切换验证

| 项目 | 结果 | 说明 |
| --- | --- | --- |
| Vite 构建 | 通过 | `E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build` |
| 浏览器默认展示 | 通过 | 生产模式服务 `http://127.0.0.1:3101` 默认显示 `广州天河区` |
| 浏览器城市源切换 | 通过 | 切换到 `广州越秀` 后，localStorage 为 `guangzhou/yuexiu`，天气卡显示 `广州越秀区` |

## 2026-05-13 城市/区二级选择与全城规划测试

- 执行 `python -m pytest tests/test_demo_mock_provider.py tests/test_frontend_contract.py`：13 passed。
- 覆盖 `district="all"` 城市范围搜索：POI/餐厅召回覆盖广州五个区，区域元数据返回全城区列表。
- 覆盖前端契约：计划请求使用 `district="all"` 时仍能返回首层 3 个节点，并写入 `memory/regions/guangzhou/all/...` 作用域。
- 执行 `npm.cmd run build`：Vite production build 成功。
- 浏览器自动验证受阻：Playwright MCP 找不到本机 Chrome (`chrome.exe`)，未执行页面截图；未安装新浏览器依赖。

补充复测：加入执行请求作用域后，重新执行 `python -m pytest tests/test_demo_mock_provider.py tests/test_frontend_contract.py`，13 passed；重新执行 `npm.cmd run build`，构建成功。

## 2026-05-13 天气联动、单方案探索与退出登录占位验证

### 执行命令

```powershell
E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build
$env:NODE_PATH='C:\Users\Coffee\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\node_modules'; E:\Apps\nodejs\node.exe $env:TEMP\aihack-weather-candidate-memory-check.js
python -m pytest
git diff --check
```

浏览器验证使用 Playwright fallback + Microsoft Edge，视口为 `1348x795`。为避免真实模型生成耗时，脚本对天气、计划生成、计划选择和 plan tree 接口使用兼容契约的 mock 响应，验证 `home -> 天气源切换 -> 时间切换 -> 生成 -> candidates -> memory logged-out`。

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 前端构建 | 通过 | Vite build 成功，输出 `dist/assets/index-DzpVo0ne.css` 与 `dist/assets/index-C2t2Edmn.js` |
| Python 全量回归 | 通过 | `54 passed in 25.48s` |
| Git 空白检查 | 通过 | `git diff --check` 退出码为 0，仅有 Windows LF/CRLF 转换提示 |
| 天气源自动刷新 | 通过 | 选择“高德 API”后自动触发 `/api/amap`，主天气卡更新为 `晴 / 30℃ / 低风险` |
| 时间联动天气 | 通过 | 选择 `18:00` 后自动刷新，主天气卡更新为 `雷阵雨 / 23℃ / 高风险` |
| 计划天气上下文 | 通过 | 生成计划请求中的 `form_data.weather_context.requested_time` 为 `18:00`，`form_data.start_time` 也为 `18:00` |
| 探索页单方案 | 通过 | `.plan-option` 数量为 1，标题为 `为你生成 1 个方案` |
| 退出登录资料占位 | 通过 | `.memory-page.logged-out .profile-card` 数量为 0，登录卡数量为 1 |
| 横向溢出 | 通过 | `scrollWidth=1348`，`innerWidth=1348` |
| 浏览器控制台 | 通过 | 无 `console error/warning` 与 `pageerror` |

### 证据截图

- `C:/Users/Coffee/AppData/Local/Temp/aihack-weather-candidate-memory-check/candidates-single-plan.png`
- `C:/Users/Coffee/AppData/Local/Temp/aihack-weather-candidate-memory-check/memory-logged-out-no-profile.png`

## 2026-05-13 增量式主链前端展示验证

### 执行命令

```powershell
E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build
$env:NODE_PATH='C:\Users\Coffee\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\node_modules'; E:\Apps\nodejs\node.exe $env:TEMP\aihack-incremental-visible-check.js
python -m pytest tests\test_frontend_contract.py tests\test_plan_tree.py -q
python -m pytest -q
```

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 增量候选数据源 | 通过 | 前端轮询优先读取 `tree.main_node_ids`，后台生成节点后追加到 `depth_1_children` |
| 轮询节奏 | 通过 | `pollPlanTree()` 首次轮询延迟为 250ms，后续间隔为 800ms |
| 前端构建 | 通过 | Vite build 成功，输出 `dist/assets/index-DzpVo0ne.css` 与 `dist/assets/index-Cd6c3Xaq.js` |
| 浏览器首屏可见耗时 | 通过 | Playwright + Microsoft Edge 生产模式验证：候选页 `1369ms` 可见，首个主链卡片 `2191ms` 可见，`planOptionCount=1`，console/page error 为 0 |
| 前端契约回归 | 通过 | `tests/test_frontend_contract.py` 更新为先验证 `/api/plan` 空 timeline，再验证首个 ready 主链节点可线性渲染 |
| Python 全量回归 | 通过 | `python -m pytest -q`：`58 passed` |
| 候选页标题 | 待全量复测 | 标题改为“正在生成主链方案”，适配逐步补齐状态 |

说明：本轮先完成后端增量链路和构建级前端适配；浏览器端交互截图将在最终全量验证阶段补充。
## 2026-05-13 单主链直达行程页验证

### 执行命令

```powershell
E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build
$env:NODE_PATH='C:\Users\Coffee\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\node_modules'; E:\Apps\nodejs\node.exe $env:TEMP\aihack-single-main-visible-check.js
$env:NODE_PATH='C:\Users\Coffee\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\node_modules'; E:\Apps\nodejs\node.exe $env:TEMP\aihack-single-main-explore-check.js
python -m pytest tests\test_frontend_contract.py tests\test_plan_tree.py -q
```

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 生成后默认页面 | 通过 | Playwright + Edge 生产模式点击“生成计划”后 `.timeline-page` 在 `1362ms` 可见，`.candidates-page` 数量为 `0` |
| 首个行程节点可见 | 通过 | `.timeline-item` 首个节点在 `2170ms` 可见 |
| 行程页无方案卡 | 通过 | 行程页 `.plan-option` 数量为 `0` |
| 探索页单主链摘要 | 通过 | 同一会话中进入“探索”页后 `.plan-option` 数量为 `1`，标题为“当前主链行程” |
| 浏览器错误 | 通过 | console warning/error 与 pageerror 均为 `0` |
| 契约回归 | 通过 | `tests/test_frontend_contract.py tests/test_plan_tree.py`：`7 passed` |

## 2026-05-13 LLM 主链状态与构建验证

### 执行命令

```powershell
E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build
python -m pytest tests\test_plan_tree.py tests\test_frontend_contract.py -q
```

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| Vite build | 通过 | `dist/index.html`、`assets/index-DzpVo0ne.css`、`assets/index-BknRgrV9.js` 生成成功，耗时约 `623ms` |
| LLM 主链空时间线状态 | 通过 | 前端在 `main_chain_seed_planning` 且时间线为空时展示“LLM 正在规划主链行程” |
| 后台失败文案 | 通过 | 非阻塞的备选/路线补全失败按“非阻塞项已兜底”展示，不再计入主链节点失败文案 |
| 生成耗时标签 | 通过 | 已补充 LLM 主链、主链节点、备选生成、备选兜底和路线补全阶段标签 |
| 契约回归 | 通过 | `tests/test_plan_tree.py tests/test_frontend_contract.py`：`8 passed` |

## 2026-05-13 时间线备选局部切换验证

### 执行命令

```powershell
E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build
python -m pytest tests\test_plan_tree.py tests\test_frontend_contract.py -q
```

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| Vite build | 通过 | `assets/index-BIt46Yf9.js` 生成成功，耗时约 `686ms` |
| 主链遍历 | 通过 | 前端备用 timeline 构造只遍历 `tree.main_node_ids`，不再递归备选子节点 |
| 备选菜单 | 通过 | 每个节点菜单保留原主链节点，可通过 `child_index=-1` 切回 |
| 行程标题 | 通过 | 行程页标题优先使用计划级标题，避免被第一站或某个节点名称覆盖 |
| 契约回归 | 通过 | `tests/test_plan_tree.py tests/test_frontend_contract.py`：`9 passed` |

# 2026-05-14 规划表单来源标记测试

- 执行 `E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build`，Vite production build 成功。
- 相关后端契约随 `python -m pytest -q` 一并验证通过：72 passed。
- 本次未新增可视 UI 组件；前端变更集中在规划请求 `form_data._explicit_fields`，用于避免默认表单上下文覆盖自然语言目的地。

## 2026-05-16 真实计划状态前端验证

- `python -m pytest tests/test_frontend_contract.py -q`：通过，`1 passed`。
- `E:\Apps\nodejs\npm.cmd run build`：通过。执行前将 `E:\Apps\nodejs` 放到 `PATH` 最前，避免系统默认 `node` 指向 Codex app 内置路径导致 `Access is denied`。
- 构建输出：`dist/index.html`、`dist/assets/index-BfwcF9nz.css`、`dist/assets/index-QlpQ7yfB.js`。
- 覆盖场景：空 timeline 不被当作可用计划，确认按钮不会允许未完成或失败的计划进入执行。

## 2026-05-16 评审评论修复验证

- `python -m pytest tests/test_frontend_contract.py -q`：通过，`3 passed`。
- `E:\Apps\nodejs\npm.cmd run build`：通过，生成 `dist/assets/index-DWMK_CPV.css` 与 `dist/assets/index-Dr4lfi9n.js`。
- Vite 源码 HTTP 检查通过：`/src/App.vue` 不包含 `timelineEmptyState`、`timeline-empty-card` 或 `LLM` 展示文案；`/src/styles.css` 不包含 `.switch.weather-switch.on` 绿色覆盖。
- 浏览器自动化环境限制：内置 Playwright 包缺少 `playwright-core`，本次未做 headless 像素截图验证。

## 2026-05-16 主链优先状态前端验证

- `python -m pytest tests/test_frontend_contract.py -q`：通过，`4 passed`。
- `E:\Apps\nodejs\npm.cmd run build`：通过，生成 `dist/assets/index-DWMK_CPV.css` 与 `dist/assets/index-D9f79dT0.js`。
- 使用本机现有 `D:\Anaconda\Scripts\playwright.exe` 环境完成 headless 浏览器检查：时间线页无 `LLM` 展示文案、无空状态卡残留，记忆页可正常加载。
- 前端契约确认：主链完整性读取 `main_node_ids`，允许节点先只有原节点选项，备选后续异步补齐。

## 2026-05-16 备选进度可视化前端验证

- `python -m pytest tests/test_frontend_contract.py -q`：通过，进度条契约已纳入前端测试。
- `E:\Apps\nodejs\npm.cmd run build`：通过，生成 `dist/assets/index-B765T8vq.css` 与 `dist/assets/index-BKeJ1mcF.js`。
- 使用本机现有 Playwright 环境做 mock 契约流验证：`home -> timeline` 后 `.alternative-progress` 可见，文案为 `备选生成进度 / 1/3`，`aria-label=备选方案生成进度`，浏览器 `console warning/error` 与 `pageerror` 均为 `0`。
- 证据截图：`C:/Users/Coffee/AppData/Local/Temp/aihack-alternative-progress-check/timeline-alternative-progress.png`。

## 2026-05-16 显式晚餐修复前端构建验证

- `E:\Apps\nodejs\npm.cmd run build`：本机 `.bin/vite` 子进程返回 `Access is denied`，未修改仓库依赖或配置。
- `E:\Apps\nodejs\node.exe node_modules\vite\bin\vite.js build`：通过，生成 `dist/assets/index-B765T8vq.css` 与 `dist/assets/index-BKeJ1mcF.js`。

## 2026-05-16 真实备选计数前端验证

- `python -m pytest tests/test_frontend_contract.py::test_frontend_timeline_contract_is_linear_main_path tests/test_frontend_contract.py::test_frontend_does_not_count_original_node_as_generated_alternative tests/test_frontend_contract.py::test_frontend_sanitizes_internal_route_diagnostics -q`：通过，`3 passed`。
- `E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build`：通过，生成 `dist/assets/index-B765T8vq.css` 与 `dist/assets/index-DSWAKlPy.js`。
- 使用本机 `frontend/node_modules/playwright` headless 打开 `http://127.0.0.1:3000/?screen=timeline`：页面 title 为“周末闲时规划 Agent”，时间线页可识别，正文不含“高德失败 / 降级路线 / fallback”，console warning/error 为 `0`。
- 当前浏览器状态没有正在运行的备选任务，因此 `.alternative-progress` 未出现；该分支由前端契约测试覆盖。

## 2026-05-18 首页条件语义回归

- 首页“区域”继续按活动区域锚点传递，后端不再把它误作交通起点；相关契约说明已同步到 `docs/08-frontend-design.md`。
- 当前轮次执行了前端契约回归：`.venv/bin/pytest -q tests/test_frontend_contract.py`，用于确认时间线与前端消费结构未被本次后端修复破坏。

## 2026-05-19 高德地图 Web API 接入验证

- `npm.cmd run build`：通过，Vite 生产构建完成。
- `python -m compileall src demo_mock`：通过，模型、Agent 与 demo mock 地图服务语法校验完成。
- `python -c "from demo_mock.provider import DemoMockProvider; ..."`：通过，`estimate_route()` 返回 `origin_location=True`、`destination_location=True`、`city=guangzhou`、`options=3`。
- `Invoke-WebRequest http://127.0.0.1:5173`：返回 200，Vite 开发服务可访问。
- 浏览器插件验证尝试失败：本机 Node REPL 在访问 `C:\Users\rog\AppData` 时触发 `EPERM` 退出，未能完成截图级浏览器校验；前端构建已覆盖组件编译风险。- 修正 `AmapMapView` 首次挂载触发后再次执行 `npm.cmd run build`：通过，确认挂载时机调整不影响构建。- `python -m pytest tests/test_frontend_contract.py -q`：通过，7 passed。
## 2026-05-19 地图点位偏移修正验证

- `npm.cmd run build`：通过，地图点位修正后的 Vite 构建完成。
- `python -m pytest tests/test_frontend_contract.py -q`：通过，7 passed。
- 说明：本次修复针对前端渲染偏移，关闭高德路线插件自带 Marker，并用坐标中心点覆盖物显示地点/起终点；若仍存在百米级偏移，应继续检查上游坐标是否为 WGS84/BD09 而非高德 GCJ02。
## 2026-05-19 地图容器错位修正验证

- `npm.cmd run build`：通过，地图容器 resize 与样式调整后构建完成。
- `python -m pytest tests/test_frontend_contract.py -q`：通过，7 passed。
- 高德 Web Service 对比：广东省博物馆、北京路步行街、广州酒家·粤宴花城的本地 `amap_location` 与高德实时 POI 返回坐标一致，因此本次未做坐标系转换，重点修复容器尺寸/合成层导致的覆盖物错位。
## 2026-05-19 金逸影城点位偏移复查

- 高德 Web Service 查询 `金逸国际影城海珠城IMAX店` 返回首个 POI `金逸影城(广州海珠城IMAX店)`，坐标 `113.274416,23.095304`，地址 `江南大道中180号富力海珠城B区7层703号`。
- 本地 `demo_mock/data/pois.json` 的 `a_hz_113` 已从估算坐标 `113.269125,23.093651` 修正为 `113.274416,23.095304`，并标记 `amap_source=amap_web_service`。
- `python -m compileall src demo_mock`：通过。
- 最小 Agent/MapService 校验：`_resource_amap_location(a_hz_113)` 与路线 `destination_location` 均返回 `113.274416,23.095304`。
- `npm.cmd run build`：通过。- python -m pytest tests/test_frontend_contract.py -q：通过，7 passed。
- 补充验证 estimated_from_area 运行时校准：示例 `a_hz_001` 从估算坐标 `113.321387,23.107098` 校准为高德 POI 坐标 `113.324521,23.106428`。
- 校准城市参数改为高德城市码 `440100`，避免中文编码环境影响 POI 搜索。
- 复跑 `python -m compileall src demo_mock`、`python -m pytest tests/test_frontend_contract.py -q`、`npm.cmd run build`：均通过。

## 2026-05-19 时间线标题同步与浏览器环境验证

- `python -m pytest tests/test_frontend_contract.py::test_frontend_prefers_live_tree_root_title_over_initial_root_node -q`：通过，确认前端优先使用实时 `treeNodesMap[root_id].title`。
- `E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build`：通过，生成 `dist/assets/index-CsPbrFYo.css` 与 `dist/assets/index-DB5JFw_X.js`。
- `Invoke-WebRequest http://127.0.0.1:3000/?screen=timeline`：返回 200，当前本地页面服务可访问。
- 本机 `npx` 诊断：`E:\Apps\nodejs\npx.cmd --version` 返回 `11.12.1`，但 npm/cmd shim 执行包入口时会触发 `Access is denied`；已将 `@playwright/cli@0.1.13` 安装到全局前缀 `E:\Apps\nodejs`，并使用 `E:\Apps\nodejs\node.exe E:\Apps\nodejs\node_modules\@playwright\cli\playwright-cli.js ...` 作为稳定调用方式。
- Playwright 浏览器环境：按 CLI 提示安装 Google Chrome；随后成功打开并快照 `http://127.0.0.1:3000/?screen=timeline`，页面标题为“周末闲时规划 Agent”，当前无计划状态下显示“计划时间线 / 时间待后端返回 · 0 个节点”。

## 2026-05-19 地图卡片 icon 与交通标签验证

- `tests/test_frontend_contract.py::test_amap_map_view_uses_localized_mode_tag_and_title_icon`：通过，确认 `AmapMapView` 使用标题 icon、`.amap-mode-tag`，并把 `taxi` 映射为“打车”。
- `python -m pytest tests/test_plan_tree.py tests/test_plan_backfill_tasks.py tests/test_frontend_contract.py -q`：通过，50 passed，覆盖切换备选后后端返回的最新交通数据仍可被前端契约消费。
- `E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build`：通过。
- Playwright 打开 `http://127.0.0.1:3000/?screen=detail`：0 console errors；地图卡片标题显示 icon + “地点位置”，页面正文不再包含裸露 `taxi`。
## 2026-05-19 地图卡片角标与路线刷新验证

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 地图组件契约 | 通过 | `tests/test_frontend_contract.py::test_amap_map_view_prevents_stale_route_callbacks_and_refits_exact_markers` 覆盖异步序号、防旧回调和当前起终点重绘 |
| 地图卡片样式 | 通过 | `tests/test_frontend_contract.py::test_amap_card_header_and_mode_tag_match_detail_card_design` 覆盖详情卡片标题统一和 `.amap-mode-tag` 45 度角标 |
| 前端构建 | 通过 | `E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build`（工作目录 `frontend/`）通过 |
| 浏览器检查 | 通过/受限 | `http://127.0.0.1:3000/?screen=timeline` 当前为 0 节点空状态，console error 为 0；`?screen=detail` 可渲染地图卡片，当前状态为地点节点，未出现交通角标 |

## 2026-05-19 导航路线角标移除验证

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 地图角标删除 | 通过 | `tests/test_frontend_contract.py::test_amap_map_view_removes_transport_corner_tag_and_keeps_title_icon` 确认 `AmapMapView` 不再渲染 `amap-mode-tag`，且标题 icon 保留 |
| 地图 header 样式 | 通过 | `tests/test_frontend_contract.py::test_amap_card_header_matches_detail_card_design_without_corner_tag` 确认地图 header 不再为角标预留右侧 padding |
| 聚焦回归 | 通过 | `python -m pytest tests/test_frontend_contract.py::test_amap_map_view_removes_transport_corner_tag_and_keeps_title_icon tests/test_frontend_contract.py::test_amap_card_header_matches_detail_card_design_without_corner_tag -q`：2 passed |
# 2026-05-19 partial_failed 状态显示测试

- `python -m pytest tests/test_frontend_contract.py -q`：随相关合同测试合并执行通过，覆盖 `partial_failed + blocking_failed=0` 不再被判定为阻塞失败。
- `E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build`：构建成功，产物为 `dist/index.html`、`assets/index-C2jpwMRQ.css`、`assets/index-C81s-1vL.js`。
- 验收点：前端不再出现“主链生成失败：0 个阻塞错误”；非阻塞后台降级显示为“后台补全部分降级”。

# 2026-05-19 主链路线备选进度可视化测试

- 红灯测试：`python -m pytest tests/test_frontend_contract.py::test_frontend_shows_visual_alternative_generation_progress -q` 修复前失败，缺少 `mainChainGenerationProgress`、`routeHydrationProgress` 和统一 `generation-progress`。
- 修复后验证：同一测试通过，确认时间线页同时具备主链生成进度、路线补全进度、备选生成进度，并且路线补全未完成时不会允许确认完整计划。
- 构建验证：`E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build` 通过，产物为 `assets/index-CypHjMDS.css` 与 `assets/index-Kx62hTNY.js`。
- 真实接口进度数据：计划 `p_20260519215851846846` 轮询过程中可见 `main=3/3`、`route=3/3`、`alt=3`，最终不再显示“后台补全部分降级”。

# 2026-05-19 详情地图路线复用与批注样式验证

- 前端契约更新：`tests/test_frontend_contract.py::test_amap_map_view_shows_transport_mode_pill_and_keeps_title_icon` 覆盖 `modeLabel`、`routePoints`、`.amap-mode-pill` 与标题 icon。
- 地图卡片样式：`tests/test_frontend_contract.py::test_amap_card_header_matches_detail_card_design_with_transport_pill` 覆盖导航路线卡片右上角交通方式胶囊。
- 聚焦回归：`python -m pytest tests/test_plan_tree.py tests/test_plan_backfill_tasks.py tests/test_frontend_contract.py -q`：68 passed。
- 前端构建：`E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build` 通过。

# 2026-05-19 主链进度黄色样式验证

- 红灯复现：`tests/test_frontend_contract.py::test_frontend_shows_visual_alternative_generation_progress` 初始失败，确认主链进度样式仍存在黑色填充断言问题。
- 修复后该测试通过，覆盖 `.generation-progress header b` 黄色计数胶囊和 `.main-chain-progress i` 品牌黄色填充。
- 相关回归随 `python -m pytest tests/test_plan_tree.py tests/test_plan_backfill_tasks.py tests/test_frontend_contract.py -q` 执行，结果 `68 passed`。
- 前端生产构建：在 `frontend/` 执行 `E:\Apps\nodejs\node.exe .\node_modules\vite\bin\vite.js build`，结果通过。
- 本地页面连通性：`Invoke-WebRequest http://127.0.0.1:3000/?screen=timeline` 返回 `200`；当前环境未安装 Playwright 包，未执行截图级浏览器断言。

## 2026-05-21 外部备选前端合同测试报告

- 新增合同测试：前端必须归一化 `confirmable/resource_source/external_resource_id`，且当前时间线含外部不可确认节点时禁用“确认全部节点”。
- 新增合同测试：后台备选仍在生成且当前节点暂无备选时，页面展示“正在寻找近场备选”。
- 构建验证：`npm run build` 通过，Vite 成功生成生产构建。
- 真实浏览器验证：通过 `http://127.0.0.1:3100` 使用真实后端生成番禺行程，晚餐节点存在；切换到高德外部晚餐备选后，“确认全部节点”按钮变为禁用。

## 2026-05-21 外部确认前端测试报告

- 新增合同测试确认“确认全部节点”不再因高德外部节点被直接禁用，而是通过 `verifyExternalTimelineBeforeConfirm()` 调用 `/api/plan/select` 并传入 `verify_external=true`。
- 新增合同测试确认硬失败弹窗提供“保留为人工导航 / 回退原节点并继续确认 / 取消确认”三种处理方式。
- 构建验证：`npm run build` 通过，Vite 成功生成生产构建。
# 2026-05-29 Debug 调试面板验证

- `python -m pytest tests\test_frontend_contract.py`：通过，23 个前端契约测试全部通过。
- `npm.cmd run build`：通过。
- 覆盖点：Debug 开关、`debug_trace` 收集、Agent 输入/输出摘要展示、公开推理摘要展示、`debug_log_file` 路径展示，以及不展示隐藏思考链的文案约束。

## 2026-05-31 记忆页保存回归

- 新增 `test_frontend_memory_save_applies_backend_profile_and_reports_failure`，覆盖偏好保存等待后端返回、应用最新画像、刷新 sessionStorage 和失败提示。
- 新增 `test_frontend_memory_switches_do_not_bubble_weather_source_clicks`，覆盖隐私开关与天气源开关使用显式 `@click.stop`，避免误触。
- 聚焦验证：`.venv/bin/python -m pytest tests/test_frontend_contract.py::test_frontend_memory_save_applies_backend_profile_and_reports_failure tests/test_frontend_contract.py::test_frontend_memory_switches_do_not_bubble_weather_source_clicks -q`，结果 `2 passed`。
- 构建验证：`npm run build`（工作目录 `frontend/`）通过，产物为 `dist/assets/index-C-ORfq0C.css` 与 `dist/assets/index-DiLEDZH1.js`。

## 2026-05-31 最终前端构建回归

- 构建验证：`npm run build`（工作目录 `frontend/`）通过，Vite 产物为 `dist/assets/index-C-ORfq0C.css` 与 `dist/assets/index-DiLEDZH1.js`。
- 关联前端契约随后端全量回归执行：`.venv/bin/python -m pytest -q`，结果 `252 passed in 82.37s`。

## 2026-05-30 前端构建回归

- 本次主要改动为后端生成策略与 demo 数据；为防止既有前端改动随提交破坏构建，执行 `npm run build`（工作目录 `frontend/`）。
- 结果：Vite build 通过，产物包含 `dist/index.html`、`assets/index-C-ORfq0C.css`、`assets/index-BUAPdVgn.js`。

## 2026-05-31 账号全局偏好保存回归

- 新增 `tests/test_frontend_contract.py::test_frontend_memory_preferences_save_latest_input_without_change_event`，确认偏好输入使用 `v-model` 实时绑定，不再依赖 `@change` 才更新保存值。
- `test_frontend_memory_save_applies_backend_profile_and_reports_failure` 增加账号全局记忆断言，确认 Memory 请求包含 `district: 'all'`。
- 计划风格滑块新增 `pointerup/lostpointercapture` flush 覆盖，避免拖动后立即生成计划仍使用旧风格。
- 前端构建：`npm run build`（工作目录 `frontend/`）通过，产物为 `dist/assets/index-C-ORfq0C.css` 与 `dist/assets/index-DtII7oEX.js`。
- 浏览器轻量复测：刷新 `http://127.0.0.1:3000/?screen=timeline` 后页面可渲染，DOM 中未出现 `LLM response`、`resource quality mismatch` 或 `ValueError` 内部错误文本。

## 2026-05-31 主链耗时提示文案验证

- 前端契约测试覆盖“规划用时较长，正在继续补充候选资源”，并确认旧文案“正在重试主线生成”不再出现在 `App.vue`。
- 前端构建：`npm run build`（工作目录 `frontend/`）通过，产物为 `dist/assets/index-C-ORfq0C.css` 与 `dist/assets/index-DtkAY_ce.js`。
- 关联全量回归：`./.venv/bin/python -m pytest -q`，结果 `272 passed in 92.12s`。

## 2026-06-03 时间线已选备选按钮左对齐验证

- 修复点：竖屏下 `.node-option-entry` 增加 `justify-self: start`、`margin-left: -52px` 和 `margin-right: auto`，使按钮整体与节点卡片内容左边缘对齐；内部文案为 `justify-self: start; text-align: left`。
- 契约测试：`./.venv/bin/python -m pytest tests/test_frontend_contract.py -q`，结果 `36 passed in 0.46s`。
- 前端构建：`npm run build`（工作目录 `frontend/`）通过，产物为 `dist/assets/index-D8mRqxqt.css` 与 `dist/assets/index-BWebNRAp.js`。
- 浏览器检查：当前 `http://127.0.0.1:3000/?screen=timeline` 刷新后没有保留原计划节点，页面显示 `0 个节点`，因此无法直接复点原始 “已选：西西弗书店&矢量咖啡” 按钮；已确认浏览器实际加载的 `(max-width: 540px)` CSS 规则包含 `.node-option-entry { justify-self: start; ... margin-right: auto; }` 与 `.node-option-entry span { justify-self: start; text-align: left; }`。
- 补充验证：开启 `DEMO_USE_FAKE_LLM=true` 后在 430×932 时间线页生成真实节点，`.node-option-entry` 实测宽度 `305px`，按钮左边界 `99px` 与节点图标左边界 `99px` 对齐，标题左边界为 `151px`，证明按钮不再跟标题列对齐；浏览器 `error/warn` 日志为空，截图保存于 `/tmp/ai_hackathon_timeline_option_left_aligned.png`。

## 2026-06-01 执行页集中备选决策验证

- 前端契约新增执行决策覆盖：执行页展示 `decision_required` 集中卡片，提交时携带 `execution_decisions`，待决策项不计入硬失败。
- 构建验证：`npm run build`（工作目录 `frontend/`）通过，产物为 `dist/assets/index-Cxik_uFv.css` 与 `dist/assets/index-Ftvu-wn0.js`。
- 浏览器真实链路：在 `http://127.0.0.1:3000/?screen=home` 输入“今晚18:30 四个朋友在天河体育西聚会，想唱K或者娱乐一下，再吃韩餐，预算中等，不想跑太远”，补充 2 个澄清后生成 4 节点计划。
- 浏览器执行验证：确认全部节点后一键执行，执行页先显示 `3/4`、`0 项失败`、`1 项待人工/处理中`，并集中展示“姜虎东白丁韩式烤肉(天河城店)晚餐”的“改约 20:00”备选。
- 浏览器恢复验证：点击“执行备选方案”后，执行页变为 `4/4`、`4 项成功 · 0 项失败 · 0 项待人工/处理中`。
- 截图留档：`tests/reports/execution-recovery-browser-decision.png` 与 `tests/reports/execution-recovery-browser-final.png`。

## 2026-06-03 执行恢复旧失败过滤验证

- 修复点：`mergeExecutionResult()` 在合并恢复结果前按后端本次返回的 `step_id` 过滤旧 `results` 和旧 `unsupported_actions`，避免同一步骤动作从 `book_ride` 变为 `self_transport` 后旧失败继续显示。
- 契约测试：`./.venv/bin/python -m pytest tests/test_frontend_contract.py -q`，结果 `36 passed in 0.35s`。
- 全量回归：`./.venv/bin/python -m pytest -q`，结果 `297 passed in 34.85s`。
- 构建验证：`npm run build`（工作目录 `frontend/`）通过，产物为 `dist/assets/index-aNpqwhWP.css` 与 `dist/assets/index-T8aL4R9o.js`。

## 2026-06-03 前端拆分回归

- 拆分范围：`App.vue` 静态配置迁入 `config/appDefaults.js`；执行结果合并迁入 `utils/executionResultMerge.js`；`styles.css` 拆成 5 个按原顺序导入的样式分层文件。
- 新增回归：`tests/test_frontend_contract.py::test_frontend_execution_result_merge_replaces_recovered_step` 使用 Node 直接执行 `mergeExecutionResult()`，验证恢复动作按 `step_id` 替换旧失败。
- 契约测试：`./.venv/bin/python -m pytest tests/test_frontend_contract.py -q`，结果 `37 passed in 0.46s`。
- 全量回归：`./.venv/bin/python -m pytest -q`，结果 `298 passed in 30.83s`。
- 构建验证：`npm run build`（工作目录 `frontend/`）通过，产物为 `dist/assets/index-aNpqwhWP.css` 与 `dist/assets/index-BKWBBHE3.js`。
## 2026-06-02 咖啡类活动执行展示回归

- 契约覆盖：新增 `tests/test_frontend_contract.py::test_frontend_cafe_activity_uses_visit_confirmation_instead_of_ticket_booking`，确认咖啡类 activity 节点映射为 `visit_activity`，并具备“到店确认 / 到店已确认 / 无需系统预订”文案。
- 聚焦验证：`python -m pytest tests\test_executor.py tests\test_frontend_contract.py`，结果 `46 passed in 1.67s`。
- 构建验证：`npm.cmd run build`（工作目录 `frontend/`），结果通过，产物为 `dist/assets/index-DERlrcri.css` 与 `dist/assets/index-jSIVZGP2.js`。
