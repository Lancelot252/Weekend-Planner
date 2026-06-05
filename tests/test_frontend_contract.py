from pathlib import Path
import json
import subprocess
from uuid import uuid4

from src.agent import Agent
from src.config import AppConfig, MemoryConfig
from src.demo_fake_llm import DemoFakeLLMClient
from src.models import GenerateNodeRequest, PlanRequest


REPO_ROOT = Path(__file__).resolve().parents[1]
APP_VUE = REPO_ROOT / "frontend" / "src" / "App.vue"
APP_CSS = REPO_ROOT / "frontend" / "src" / "styles.css"
AMAP_MAP_VIEW = REPO_ROOT / "frontend" / "src" / "components" / "AmapMapView.vue"
EXECUTION_RESULT_MERGE = REPO_ROOT / "frontend" / "src" / "utils" / "executionResultMerge.js"


def read_frontend_css() -> str:
    entry = APP_CSS.read_text(encoding="utf-8")
    parts = [entry]
    for line in entry.splitlines():
        stripped = line.strip()
        if not stripped.startswith("@import "):
            continue
        quote = "'" if "'" in stripped else '"'
        try:
            relative_path = stripped.split(quote, 2)[1]
        except IndexError:
            continue
        parts.append((APP_CSS.parent / relative_path).read_text(encoding="utf-8"))
    return "\n".join(parts)


def make_agent() -> Agent:
    agent = Agent(AppConfig(memory=MemoryConfig(base_dir=f"memory/test_{uuid4().hex}")))
    fake_llm = DemoFakeLLMClient()
    agent.llm_client = fake_llm
    agent.parser.llm_client = fake_llm
    agent.planner.llm_client = fake_llm
    return agent


def test_frontend_timeline_contract_is_linear_main_path():
    agent = make_agent()
    plan = agent.plan(
        PlanRequest(
            user_id="u_frontend",
            raw_text="family weekend plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    assert plan.timeline == []
    assert plan.tree.main_node_ids == []

    generated = agent.generate_node(
        GenerateNodeRequest(
            user_id="u_frontend",
            plan_id=plan.plan_id,
            parent_node_id="n_root",
            region="guangzhou",
            district="tianhe",
        )
    )
    status = agent.tree_status(plan.plan_id, user_id="u_frontend", region="guangzhou", district="tianhe")
    timeline = status.timeline

    assert generated.tree.main_node_ids == ["n_001"]
    assert status.tree.main_node_ids == ["n_001"]
    assert timeline
    activity_steps = [step for step in timeline if step.type in {"activity", "restaurant", "meal"}]
    assert len(activity_steps) == len(generated.tree.main_node_ids)
    for step in activity_steps:
        assert len(step.options) == 0
        assert len({option.node_id for option in step.options}) == len(step.options)
        assert len({option.title for option in step.options}) == len(step.options)
        for option in step.options:
            assert isinstance(option.node_id, str)
            assert isinstance(option.title, str)


def test_frontend_timeline_generation_copy_and_empty_state_contract():
    source = APP_VUE.read_text(encoding="utf-8")

    assert "timelineEmptyState" not in source
    assert "timeline-empty-card" not in source
    assert "LLM" not in source


def test_frontend_clarification_screen_uses_backend_questions():
    source = APP_VUE.read_text(encoding="utf-8")

    assert "clarificationQuestions" in source
    assert "activeClarificationQuestion" in source
    assert "clarificationQuestionIndex.value = currentIndex + 1" in source
    assert "_clarification_answers" in source
    assert "normalizedTarget === 'candidates' && clarificationQuestions.value.length ? 'clarification' : normalizedTarget" in source
    assert "selectClarificationOption(question, option)" in source
    assert "option?.patch" in source
    assert "option.description" in source
    assert "activeClarificationQuestion.reason" in source
    assert "option.recommended" in source
    assert "option.custom_input" in source
    assert "customClarificationPatch(question, text)" in source
    assert "moveClarificationQuestion(-1)" in source
    assert "moveClarificationQuestion(1)" in source
    assert "custom-choice" in source
    assert "_clarification_round" in source
    assert "isClarificationOptionActive(activeClarificationQuestion, option) ? '✓' : ''" not in source
    assert ".choice b" not in read_frontend_css()
    assert ".choice span em {\n  display: inline-grid;" in read_frontend_css()
    assert "background: var(--brand-2);" in read_frontend_css()
    assert "真实 LLM" not in source
    assert "LLM 正在规划" not in source


def test_frontend_onboarding_choice_has_no_checkmark_layout_shift():
    source = APP_VUE.read_text(encoding="utf-8")

    assert "isOnboardingOptionActive(activeOnboardingQuestion.id, option.value) ? '✓' : ''" not in source
    assert "<b>{{ isOnboardingOptionActive" not in source


def test_frontend_unauthenticated_users_are_forced_to_login_screen():
    source = APP_VUE.read_text(encoding="utf-8")

    assert "function readStoredAuthRouteState()" in source
    assert "if (!accessState.isLoggedIn && safeTarget !== 'memory') return 'memory';" in source
    assert "const screen = ref(resolveAccessibleScreen(normalizedRequestedScreen, initialRouteAccessState));" in source
    assert "return [{ id: 'memory', label: '登录', icon: 'user' }];" in source
    assert "return [{ id: 'memory', label: '初始化', icon: 'user' }];" in source
    assert "if (requestedScreen === 'risk' || screen.value !== requestedScreen)" in source
    assert "go('memory');" in source
    assert "if (screen.value === 'onboarding') go('memory');" not in source


def test_frontend_execution_replaces_message_tab_and_demo_execution_copy():
    source = APP_VUE.read_text(encoding="utf-8")
    styles = read_frontend_css()

    assert "{ id: 'execution', label: '执行'" in source
    assert "{ id: 'risk', label: '消息'" not in source
    assert "screen === 'risk'" not in source
    assert "API.getExecutionStatus" in source
    assert "executionEmptyText" in source
    assert "山海轻食" not in source
    assert "花间粤菜" not in source
    assert "计划消息待发送" not in source
    assert ".route-progress i {\n  background: var(--brand-2);" in styles


def test_frontend_execution_surfaces_ride_booking_vehicle_details():
    source = APP_VUE.read_text(encoding="utf-8")
    styles = read_frontend_css()

    assert "actionMetaForTimelineNode" in source
    assert "执行后返回司机车牌" in source
    assert "currentSystemTimeContext" in source
    assert "data.system_time_context = currentSystemTimeContext();" in source
    assert "车辆已预约" in source
    assert "selectedRideReservationPreview" in source
    assert "vehicle-reservation-card" in source
    assert "确认车辆预约" in source
    assert "'executionDetail'" in source
    assert "selectedExecutionDetail" in source
    assert "openExecutionDetail(row)" in source
    assert "execution-detail-card" in source
    assert "execution-route-box" in source
    assert "role=\"button\" tabindex=\"0\" @click=\"openExecutionDetail(row)\"" in source
    assert "rideExecutionDetail" in source
    assert "rideVehicleMeta" in source
    assert "license_plate" in source
    assert "driver_phone" in source
    assert "scheduled_pickup_time" in source
    assert "booking_created_time" in source
    assert "executed_time" in source
    assert "预约上车时间" in source
    assert "分钟接驾" not in source
    assert "分钟后</dd>" not in source
    assert "executedStepIds" in source
    assert "allActionsExecuted" in source
    assert "该计划已执行，可在执行页查看预约结果" in source
    assert "执行前会逐项确认预约和出行安排" in source
    assert "这些动作已执行，可在执行页查看详情" in source
    assert "if (executableActionRows.value.length) return rowIds;" in source
    assert ":disabled=\"row[4]?.status === '已执行'\"" in source
    assert "vehicle-meta" in source
    assert ".vehicle-meta" in styles
    assert ".vehicle-reservation-card" in styles
    assert ".execution-detail-card" in styles
    assert ".execution-route-box" in styles
    assert ".action-row.executed" in styles
    assert ".panel-option.disabled" in styles
    assert ".action-row .action-copy small" in styles


def test_frontend_execution_excludes_unsupported_actions_from_progress_and_restores_runtime_questions():
    source = APP_VUE.read_text(encoding="utf-8")
    styles = read_frontend_css()

    assert "unsupportedExecutionActions" in source
    assert "executionDecisionRequired" in source
    assert "submitExecutionDecisions" in source
    assert "execution_decisions" in source
    assert "待选择执行方案" in source
    assert "执行备选方案" in source
    assert "function isUnsupportedActionType(type)" in source
    assert "type === 'reserve_restaurant' || type === 'book_activity_ticket'" not in source
    assert "function isUnsupportedActionType(type) {\n  return false;\n}" in source
    assert "const executableActionRows = computed" in source
    assert "const unsupportedActionRows = computed" in source
    assert "completed: success" in source
    assert "summary ? success + failed + pending" in source
    assert "后端能力未接入" in source
    assert "当前计划暂无可自动执行动作，未接入部分已在下方标注。" in source
    assert "status.runtime_clarification || {}" in source
    assert "API.resumePlanClarification" in source
    assert "runtime_clarification: null" in source
    assert "hasExecutionOutcome" in source
    assert "export function mergeExecutionResult" in EXECUTION_RESULT_MERGE.read_text(encoding="utf-8")
    assert "import { mergeExecutionResult } from './utils/executionResultMerge.js';" in source
    assert "mergeExecutionResult(previous, nextResult, decisions)" in source
    assert "查看执行结果" in source
    assert "执行详情" in source
    assert ".exec-row.unsupported" in styles
    assert ".execution-decision-card" in styles
    assert ".action-row.unsupported" in styles


def test_frontend_execution_result_merge_replaces_recovered_step():
    script = """
import { mergeExecutionResult } from './frontend/src/utils/executionResultMerge.js';
const previous = {
  status: 'requires_decision',
  results: [
    { step_id: 't_001', action: 'book_ride', status: 'failed' },
    { step_id: 's_002', action: 'reserve_restaurant', status: 'success' }
  ],
  unsupported_actions: [
    { step_id: 't_001', action: 'book_ride' }
  ],
  decision_required: [
    { step_id: 't_001', action: 'book_ride' }
  ],
  summary: { success_count: 1, failed_count: 1, pending_count: 1 }
};
const next = {
  status: 'success',
  results: [
    { step_id: 't_001', action: 'self_transport', status: 'success' }
  ],
  unsupported_actions: [],
  decision_required: [],
  summary: { success_count: 1, failed_count: 0, pending_count: 0 }
};
const merged = mergeExecutionResult(previous, next, { t_001: 'switch_metro' });
console.log(JSON.stringify(merged));
"""
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    merged = json.loads(result.stdout)

    assert merged["status"] == "success"
    assert merged["summary"] == {"success_count": 2, "failed_count": 0, "pending_count": 0}
    assert [item["action"] for item in merged["results"]] == ["reserve_restaurant", "self_transport"]
    assert merged["unsupported_actions"] == []
    assert merged["decision_required"] == []


def test_frontend_runtime_clarification_resume_keeps_answers_on_failure():
    source = APP_VUE.read_text(encoding="utf-8")
    start = source.index("async function resumeRuntimeClarification()")
    end = source.index("function normalizeBehaviorProfile", start)
    segment = source[start:end]
    catch_start = segment.index("} catch (error) {")
    catch_segment = segment[catch_start:]

    assert "API.resumePlanClarification" in segment
    assert "planTreePollActive.value = true" in segment
    assert "clearClarificationAnswers();" in segment
    assert "setApiError(error);" in catch_segment
    assert "clearClarificationAnswers();" not in catch_segment


def test_frontend_timeline_completion_uses_main_chain_status():
    source = APP_VUE.read_text(encoding="utf-8")

    assert "function mainChainGenerationMeta(mainIds)" in source
    assert "mainIds.length ? mainChainGenerationMeta(mainIds) : selectedPathGenerationMeta(root)" in source


def test_frontend_long_main_chain_copy_does_not_describe_retry():
    source = APP_VUE.read_text(encoding="utf-8")

    assert "正在重试生成主线行程" not in source
    assert "主线行程重试中" not in source
    assert "规划用时较长，正在继续补充候选资源" in source


def test_frontend_prefers_live_tree_root_title_over_initial_root_node():
    source = APP_VUE.read_text(encoding="utf-8")

    assert "treeNodesMap.value[planResponse.value?.tree?.root_node_id || 'n_root']?.title || planResponse.value.root_node?.title" in source
    assert "planResponse.value.root_node?.title || treeNodesMap.value[planResponse.value?.tree?.root_node_id || 'n_root']?.title" not in source


def test_weather_source_switch_uses_default_yellow_active_color():
    source = read_frontend_css()

    assert ".switch.weather-switch.on" not in source


def test_frontend_memory_save_applies_backend_profile_and_reports_failure():
    source = APP_VUE.read_text(encoding="utf-8")

    assert "async function syncReservedMemoryApi(action, payload" in source
    assert "function memoryApiScope()" in source
    assert "district: 'all'" in source
    assert "const profile = await API.updateMemoryPreferences" in source
    assert "applyMemoryProfile(profile);" in source
    assert "persistAuthSession();" in source
    assert "message = '保存失败，请稍后重试'" in source
    assert "showUrgentToast(message);" in source
    assert "async function savePreferencesPanel()" in source
    assert "const profile = await syncReservedMemoryApi('preferences'" in source
    assert "if (!profile && RESERVED_MEMORY_API_ENABLED) return;" in source
    assert "偏好接口已预留" not in source


def test_frontend_memory_trip_history_and_feedback_form_contract():
    source = APP_VUE.read_text(encoding="utf-8")
    api = (REPO_ROOT / "frontend" / "src" / "services" / "api.js").read_text(encoding="utf-8")
    styles = read_frontend_css()

    assert "历史行程" in source
    assert "'memoryTrips'" in source
    assert "screen === 'memoryTrips'" in source
    assert "trip-history-entry-card" in source
    assert "trip-history-entry" in source
    assert "memoryTripSummaryText" in source
    assert "memoryTripCards" in source
    assert "loadMemoryTrips" in source
    assert "openMemoryTrip(trip)" in source
    assert "activePanel === 'tripFeedback'" in source
    assert "memoryTripTimelineItems" in source
    assert "memoryTripExecutionRows" in source
    assert "行程明细" in source
    assert "执行结果" in source
    assert "已有评价" in source
    assert "TRIP_FEEDBACK_TAGS" in source
    assert "final_rating: tripFeedbackDraft.value.rating" in source
    assert "source: 'trip_history'" in source
    assert "memoryUpdate.memory_promoted" in source
    assert "已保存为过往评价" in source
    assert "已生成记忆" in source
    assert "暂停记忆：仅保存到该行程评价" in source
    assert "getMemoryTrips" in api
    assert "getMemoryTripDetail" in api
    assert ".trip-history-card" in styles
    assert ".trip-history-entry-card" in styles
    assert ".memory-trips-page" in styles
    assert ".trip-history-list-card" in styles
    assert ".trip-feedback-panel" in styles
    assert ".trip-detail-section" in styles
    assert ".trip-timeline-item" in styles
    assert ".trip-execution-item" in styles


def test_frontend_feedback_memory_center_replaces_single_delete_button():
    source = APP_VUE.read_text(encoding="utf-8")
    api = (REPO_ROOT / "frontend" / "src" / "services" / "api.js").read_text(encoding="utf-8")
    styles = read_frontend_css()

    assert "反馈与记忆" in source
    assert "过往评价" in source
    assert "已有记忆" in source
    assert "feedbackMemorySections" in source
    assert "filteredFeedbackMemoryItems" in source
    assert "summarizeFeedbackMemoryText" in source
    assert "buildFeedbackMemoryTitle" in source
    assert "dedupeFeedbackSentences" in source
    assert "kind !== 'trip_feedback_raw'" in source
    assert "真实链路测试" in source
    assert "replace(/Codex/giu, '')" in source
    assert "openFeedbackMemoryCenter" in source
    assert "openFeedbackMemoryItemMenu" in source
    assert "backToFeedbackMemoryCenter" in source
    assert "class=\"sheet-back\"" in source
    assert "'has-back': activePanel === 'feedbackMemoryItem'" in source
    assert "返回反馈与记忆" in source
    assert "deleteFeedbackMemoryItem" in source
    assert "promoteFeedbackMemoryItem" in source
    assert "转为记忆" in source
    assert "已保存为过往评价" in source
    assert "已生成记忆" in source
    assert "暂停记忆：仅保存到该行程评价" in source
    assert "memory_effect === 'active'" in source
    assert "|| !memoryEffect" in source
    assert "promoteMemoryHistory" in api
    assert "/promote" in api
    assert "activePanel === 'feedbackMemoryCenter'" in source
    assert "activePanel === 'feedbackMemoryItem'" in source
    assert "删除单条记忆" not in source
    assert ".feedback-memory-card" in styles
    assert ".feedback-memory-tabs" in styles
    assert ".feedback-memory-row" in styles
    assert "border: 1px solid var(--line);" in styles
    assert ".feedback-memory-entry .line-icon" in styles
    assert "background: #fff;" in styles
    assert "color: var(--brand-2);" in styles
    assert "border: 0;" in styles
    assert "grid-template-columns: 36px minmax(0, 1fr) auto;" in styles
    assert "width: 36px;" in styles
    assert "height: 36px;" in styles
    assert "width: 19px;" in styles
    assert "height: 19px;" in styles
    assert ".feedback-memory-entry:not(.trip-memory-entry) .line-icon::before" in styles
    assert "width: 24px;" in styles
    assert "height: 24px;" in styles
    assert ".feedback-memory-entry.trip-memory-entry .line-icon" in styles
    assert "background: var(--brand);" in styles
    assert ".setting-sheet header.has-back" in styles
    assert ".sheet-back" in styles
    assert ".compact-back-button" not in styles
    assert ".history-editor-panel .history-feedback-card textarea" in styles
    assert "min-height: 160px;" in styles
    assert ".history-editor-panel .history-feedback-card > span" in styles


def test_frontend_execution_empty_state_wraps_inside_card():
    source = APP_VUE.read_text(encoding="utf-8")
    styles = read_frontend_css()

    assert "class=\"card execution-empty-card\"" in source
    assert "执行结果待生成" in source
    assert ".execution-empty-card {" in styles
    assert "padding: 14px 16px;" in styles
    assert ".execution-empty-card p" in styles
    assert "overflow-wrap: anywhere;" in styles
    assert "word-break: break-word;" in styles


def test_frontend_cafe_activity_uses_visit_confirmation_instead_of_ticket_booking():
    source = APP_VUE.read_text(encoding="utf-8")

    assert "function isNonBookingTimelineActivity(node)" in source
    assert "return 'visit_activity';" in source
    assert "visit_activity: '到店确认'" in source
    assert "visit_activity: '到店已确认'" in source
    assert "result.action === 'visit_activity'" in source
    assert "无需系统预订" in source


def test_frontend_local_account_cards_show_account_identifier():
    source = APP_VUE.read_text(encoding="utf-8")

    assert "const isLocalAccount = account.account && !String(account.account).endsWith('_demo');" in source
    assert "return isLocalAccount ? `${account.account} · ${label}` : label;" in source


def test_frontend_memory_preferences_save_latest_input_without_change_event():
    source = APP_VUE.read_text(encoding="utf-8")
    styles = read_frontend_css()

    assert "v-model=\"preferenceTags.food[index]\"" in source
    assert "v-model=\"preferenceTags.activity[index]\"" in source
    assert "selectedPreferenceIndexes" in source
    assert "function addPreferenceTag(group)" in source
    assert "function deleteSelectedPreferenceTags(group)" in source
    assert "删除选中" in source
    assert "新增偏好" in source
    assert "@change=\"updatePreferenceTag('food'" not in source
    assert "@change=\"updatePreferenceTag('activity'" not in source
    assert ".panel-action-bar" in styles and "position: sticky;" in styles
    assert ".preference-edit-row" in styles
    assert "function flushStyleSync()" in source
    assert "@pointerup=\"handleStylePointerUp(" in source
    assert "@lostpointercapture=\"handleStylePointerUp(" in source


def test_frontend_memory_switches_do_not_bubble_weather_source_clicks():
    source = APP_VUE.read_text(encoding="utf-8")

    assert "@click.stop=\"toggleMemory('memoryPaused')\"" in source
    assert "@click.stop=\"toggleMemory('localOnly')\"" in source
    assert "@click.stop=\"toggleWeatherSource\"" in source
    assert "switchButton.classList.contains('weather-switch')" in source


def test_frontend_shows_visual_alternative_generation_progress():
    source = APP_VUE.read_text(encoding="utf-8")
    styles = read_frontend_css()

    assert "mainChainGenerationProgress" in source
    assert "routeHydrationProgress" in source
    assert "hasVisibleRouteHydrationWork" in source
    assert "&& !hasVisibleRouteHydrationWork()" in source
    assert "alternativeGenerationProgress" in source
    assert "generation-progress" in source
    assert "aria-label=\"主链生成进度\"" in source
    assert "alternative-progress" in source
    assert "alternatives_completed" in source
    assert "alternatives_queued" in source
    assert "alternatives_running" in source
    assert "route_hydration_completed" in source
    assert "route_hydration_queued" in source
    assert "route_hydration_running" in source
    assert ".generation-progress" in styles
    assert ".alternative-progress" in styles
    assert ".generation-progress header b" in styles
    assert "background: #fff6d5;" in styles
    assert ".main-chain-progress i" in styles
    assert ".main-chain-progress i {\n  background: var(--brand-2);\n}" in styles
    assert ".main-chain-progress i {\n  background: #111;\n}" not in styles


def test_frontend_partial_failed_without_blocking_errors_is_non_blocking_warning():
    source = APP_VUE.read_text(encoding="utf-8")

    assert "return task?.status === 'failed' || taskNumber(task?.blocking_failed) > 0;" in source
    assert "if (task.status === 'failed' || task.status === 'partial_failed')" not in source
    assert "后台补全部分降级" in source


def test_frontend_does_not_count_original_node_as_generated_alternative():
    source = APP_VUE.read_text(encoding="utf-8")

    assert "function realTimelineOptions" in source
    assert "Number(option?.child_index) >= 0" in source
    assert "nodeAlternativeCount(node)" in source


def test_frontend_sanitizes_internal_route_diagnostics():
    source = APP_VUE.read_text(encoding="utf-8")

    assert "高德失败" in source
    assert "降级路线" in source
    assert "fallback" in source


def test_frontend_alternative_route_preheat_requires_next_switch_route():
    source = APP_VUE.read_text(encoding="utf-8")

    assert "switch_next_transport: option?.switch_next_transport || null" in source
    assert "function optionNeedsNextRoute(option)" in source
    assert "function optionSwitchNextTransport(option)" in source
    assert "optionNeedsNextRoute(option) && !optionSwitchNextTransport(option)" in source
    assert "mappedNode.node_kind === 'alternative'" in source


def test_frontend_alternative_route_progress_uses_tree_state_to_avoid_stale_zero_of_one():
    source = APP_VUE.read_text(encoding="utf-8")

    assert "function treeAlternativeRouteHydrationMeta()" in source
    assert "const treeProgress = treeAlternativeRouteHydrationMeta()" in source
    assert "Math.max(taskNumber(task.alternative_route_completed), treeProgress.completed)" in source
    assert "task.status === 'done' && treeProgress.total && treeProgress.completed >= treeProgress.total" in source


def test_frontend_node_not_ready_for_alternative_triggers_route_preheat_polling():
    source = APP_VUE.read_text(encoding="utf-8")

    assert "function isAlternativeRouteNotReadyError(error)" in source
    assert "备选路线仍在预热，请稍后再试" in source
    assert "pollPlanTree();" in source


def test_frontend_blocks_confirmation_when_external_unconfirmable_resource_exists():
    source = APP_VUE.read_text(encoding="utf-8")

    assert "confirmable: option?.confirmable !== false" in source
    assert "confirmable: step.confirmable !== false" in source
    assert "function verifyExternalTimelineBeforeConfirm(" in source
    assert "verify_external: true" in source
    assert "external_decision_required" in source
    assert ":disabled=\"!currentTimelineComplete\"" in source
    assert "timelineHasUnconfirmableExternalNode()" not in source


def test_frontend_hard_failure_modal_offers_three_decisions():
    source = APP_VUE.read_text(encoding="utf-8")

    assert "externalDecisionDialog" in source
    assert "keep_manual" in source
    assert "rollback" in source
    assert "cancel" in source
    assert "保留为人工导航" in source
    assert "回退原节点并继续确认" in source
    assert "取消确认" in source


def test_frontend_shows_nearby_alternative_pending_copy():
    source = APP_VUE.read_text(encoding="utf-8")

    assert "function nodeAlternativePending(node)" in source
    assert "正在寻找近场备选" in source


def test_frontend_debug_trace_keeps_internal_hooks_without_visible_entry():
    source = APP_VUE.read_text(encoding="utf-8")
    styles = read_frontend_css()

    assert "debugEnabled" in source
    assert "debug_trace" in source
    assert "captureDebugTrace(result)" in source
    assert "captureDebugTrace(status)" in source
    assert "function debugPayloadExtra()" in source
    assert "Agent Debug" not in source
    assert "显示 Debug" not in source
    assert "隐藏 Debug" not in source
    assert "debug-toggle-row" not in source
    assert "debug-panel-button" not in source
    assert ".debug-panel" not in styles
    assert ".debug-toggle-row" not in styles


def test_frontend_portrait_ui_adaptation_contract():
    source = APP_VUE.read_text(encoding="utf-8")
    styles = read_frontend_css()

    assert "quickSettingsExpanded" in source
    assert "collapsedQuickSettingRows" in source
    assert "openCollapsedSetting(key)" in source
    assert "expandQuickSettingsFromCollapsed" in source
    assert "@click=\"expandQuickSettingsFromCollapsed\"" in source
    assert "@click.stop=\"openCollapsedSetting(row.key)\"" in source
    assert "collapsedQuickSettingKeys = ['target_date', 'start_time', 'party_size', 'district_source']" in source
    assert "class=\"collapsed-quick-grid\"" in source
    assert "class=\"setting-row collapsed-quick-row\"" in source
    assert "class=\"quick-setting-full-list\"" in source
    assert "`collapsed-${activeSetting}-${option.value}`" in source
    assert "activeSetting === row.key && !quickSettingsExpanded" in source
    assert "function openCollapsedSetting(key) {\n  openSettingPanel(key);\n}" in source
    assert "behaviorEvidenceDisplayItems" in source
    assert "scene_bias|surprise=|偏好安静\\/独处活动" in source
    assert "const memoryProfileText = computed(() => feedbackMemoryItems.value[0]?.text || '暂无历史反馈')" in source
    assert "feedbackMemoryItems.value\n    .map((item) => item.text)" in source
    assert "timelineNodeDisplayDesc(node)" in source
    assert "transportCompactTag" in source
    assert "timelineDisplayTags(node)" in source
    assert "执行前会逐项确认预约和出行安排" in source
    assert "确认后将为你预约车辆" in source
    assert "执行将调用后端 /api/execute" not in source
    assert "正在调用后端" not in source
    assert "@media (max-width: 540px)" in styles
    assert ".quick-setting-full-list" in styles
    assert "max-height var(--quick-menu-duration) var(--quick-menu-ease)" in styles
    assert ".collapsed-quick-grid .collapsed-quick-row" in styles
    assert "grid-template-columns: minmax(0, 1fr);" in styles
    assert "max-height: 260px;" in styles
    assert "0 10px 24px rgba(33, 30, 18, 0.06)" in styles
    assert ".collapsed-quick-grid .collapsed-quick-row + .collapsed-quick-row" in styles
    assert "clip-path: inset(-24px round 26px);" in styles
    assert "contain: layout;" in styles
    assert "animation: quick-sheet-rise var(--quick-menu-duration) var(--quick-menu-ease) both;" in styles
    assert ".condition-card.quick-collapsed .collapsed-quick-grid" in styles
    assert ".condition-card.quick-expanded .collapsed-quick-grid" in styles
    assert ".weather-impact-tag {\n  display: none;" in styles
    assert ".node-option-entry span" in styles and "white-space: normal;" in styles
    assert "width: min(305px, calc(100vw - 125px));" in styles
    assert "margin-left: -52px;" in styles
    assert ".node-option-entry span {\n    justify-self: start;\n    text-align: left;" in styles
    assert ".bottom-actions {\n  position: fixed;" in styles and "background: transparent;" in styles
    assert ".timeline-page .timeline-actions {\n  padding-top: 0;\n  padding-bottom: 0;\n  background: transparent;" in styles
    assert ".setting-dropdown .setting-option {\n    border-radius: 0;" in styles
    assert ".vehicle-reservation-card b" in styles and "overflow-wrap: anywhere;" in styles
    assert ".action-row" in styles and "minmax(76px, auto)" in styles
    assert ".privacy-card div { display: grid; grid-template-columns: 1fr;" in styles
    assert "<span class=\"local-ok\">" not in source


def test_amap_map_view_shows_transport_mode_pill_and_keeps_title_icon():
    source = AMAP_MAP_VIEW.read_text(encoding="utf-8")
    styles = read_frontend_css()

    assert "modeLabel" in source
    assert "routePoints" in source
    assert "normalizedRoutePoints" in source
    assert "amap-title-icon" in source
    assert "amap-mode-pill" in source
    assert ".amap-title-icon" in styles
    assert ".amap-mode-pill" in styles


def test_amap_map_view_prevents_stale_route_callbacks_and_refits_exact_markers():
    source = AMAP_MAP_VIEW.read_text(encoding="utf-8")

    assert "let renderSequence = 0" in source
    assert "const sequence = ++renderSequence" in source
    assert "if (sequence !== renderSequence) return" in source
    assert "renderEndpointMarkers(AMap, origin, destination)" in source
    assert "map.setFitView(exactOverlays" in source


def test_amap_card_header_matches_detail_card_design_with_transport_pill():
    styles = read_frontend_css()

    assert ".reason-card, .comment-card, .transport-card, .nearby-card, .alt-card, .amap-card" in styles
    assert ".amap-card header {\n  display: flex;" in styles
    assert ".amap-mode-pill" in styles
    assert "top: 18px;" in styles
