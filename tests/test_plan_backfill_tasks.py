from pathlib import Path


BACKFILL_TASKS = Path(__file__).resolve().parents[1] / "server" / "services" / "planBackfillTasks.js"


def read_backfill_source() -> str:
    return BACKFILL_TASKS.read_text(encoding="utf-8")


def test_backfill_does_not_recursively_enqueue_alternative_children():
    source = read_backfill_source()

    assert "job.type !== 'main' && child.depth < task.max_depth" not in source


def test_backfill_stops_main_queue_when_python_tree_is_ready():
    source = read_backfill_source()

    assert "pythonTreeReady" in source
    assert "result.tree?.status === 'ready'" in source
    assert "task.max_depth = Math.max(1, task.main_completed)" in source


def test_backfill_accepts_python_depth_growth_for_required_main_steps():
    source = read_backfill_source()

    assert "Math.min(5, Math.floor(treeMaxDepth))" in source
    assert "task.max_depth = Math.max(task.main_completed" in source


def test_backfill_prioritizes_main_jobs_and_reports_queue_breakdown():
    source = read_backfill_source()

    assert "function dequeueNextJob(task)" in source
    assert "const MAX_ALTERNATIVE_CONCURRENCY = Number(process.env.PLAN_ALTERNATIVE_CONCURRENCY || 3)" in source
    assert "task.running_by_type.main > 0 && alternativeSlotOpen" in source
    assert "dequeueMatchingJob(task, 'main')" in source
    assert "dequeueMatchingJob(task, 'alternatives')" in source
    assert "dequeueMatchingJob(task, 'route_hydration')" in source
    assert "main_queued:" in source
    assert "alternatives_queued:" in source
    assert "main_running:" in source
    assert "alternatives_running:" in source


def test_backfill_seeds_alternatives_for_existing_complete_main_chain():
    source = read_backfill_source()

    assert "function initialBackfillQueue(plan, existingMain, maxDepth)" in source
    assert "mainNodeIdsNeedingAlternatives(plan)" in source
    assert "child.node_kind === 'alternative' && child.node_id !== id" in source
    assert "{ type: 'alternatives', parent_node_id: nodeId }" in source
    assert "queue.push({ type: 'main', parent_node_id: 'n_root' })" in source
    assert "function initialBackfillPhase(queue, existingMain, maxDepth)" in source


def test_backfill_uses_shorter_timeout_for_non_blocking_alternatives():
    source = read_backfill_source()

    assert "const ALTERNATIVE_TIMEOUT_MS" in source
    assert "function timeoutForJob(job)" in source
    assert "job.type === 'alternatives'" in source
    assert "isRouteHydrationJob(job) ? 'hydrate-routes' : 'node'" in source
    assert "{ timeoutMs: timeoutForJob(job) }" in source


def test_backfill_exposes_node_level_alternative_diagnostics_and_partial_failures():
    source = read_backfill_source()

    assert "alternatives_by_node" in source
    assert "warnings_by_node" in source
    assert "recordAlternativeResult(task, job, result)" in source
    assert "finalNonBlockingStatus(task)" in source
    assert "return ['running', 'retrying', 'partial_failed'].includes(task.status)" not in source


def test_backfill_pauses_for_runtime_clarification_and_can_restart_after_answer():
    source = read_backfill_source()

    assert "export function restartPlanBackfill(plan, requestPayload = {})" in source
    assert "tasks.delete(plan?.plan_id)" in source
    assert "function recordRuntimeClarification(task, result)" in source
    assert "result.status === 'need_clarification' || result.runtime_clarification" in source
    assert "task.status = 'need_clarification'" in source
    assert "task.phase = 'runtime_clarification'" in source
    assert "return ['running', 'retrying'].includes(task.status)" in source
    assert "runtime_clarification: task.runtime_clarification" in source


def test_route_hydration_is_bounded_retryable_and_quality_gated():
    source = read_backfill_source()

    assert "const MAX_ROUTE_HYDRATION_RETRIES" in source
    assert "route_hydration_completed:" in source
    assert "route_hydration_retried:" in source
    assert "route_hydration_fallback_used:" in source
    assert "enqueueRouteHydrationJobs(task, result)" in source
    assert "target_node_id: job.target_node_id" in source
    assert "isVisibleRouteHydrationDone(task)" in source
    assert "retryRouteHydrationWithFallback(task, job, message)" in source
    assert "task.route_hydration_failed += 1" not in source


def test_route_hydration_keeps_task_running_until_visible_routes_are_ready():
    source = read_backfill_source()

    assert "const canFinish = isVisibleRouteHydrationDone(task) && isAlternativeRouteHydrationDone(task)" in source
    assert "task.status = task.blocking_failed ? 'failed' : (canFinish ? finalNonBlockingStatus(task) : 'running')" in source
    assert "route_hydration_required" in source


def test_alternative_route_hydration_is_split_from_alternative_generation():
    source = read_backfill_source()

    assert "alternative_route_required" in source
    assert "alternative_route_completed" in source
    assert "alternativeRouteNodeIdsNeedingHydration(plan)" in source
    assert "enqueueAlternativeRouteHydrationJobs(task, result)" in source
    assert "type: 'alternative_route_hydration'" in source
    assert "retryAlternativeRouteHydration(task, job, message)" in source
    assert "force_local_routes: true" not in source[source.index("function retryAlternativeRouteHydration"):]


def test_alternative_route_hydration_waits_for_main_chain_and_tracks_real_enqueues():
    source = read_backfill_source()

    assert "function isAlternativeRouteHydrationDone(task)" in source
    assert "function alternativeRouteWorkBlockedByMain(task)" in source
    assert "alternativeRouteWorkBlockedByMain(task) ? null : dequeueMatchingJob(task, 'alternative_route_hydration')" in source
    assert "if (enqueue(task, { type: 'alternative_route_hydration', parent_node_id: nodeId, target_node_id: nodeId }))" in source
    assert "task.alternative_route_required += 1" in source


def test_alternative_route_hydration_detects_missing_next_switch_route():
    source = read_backfill_source()

    assert "function alternativeNeedsNextRoute(tree, node)" in source
    assert "if (node?.node_kind !== 'alternative' || !node?.node_id) continue" in source
    assert "if (!node.route_ready || alternativeNeedsNextRoute(tree, node))" in source
    assert "return needsNextRoute && !node.switch_next_transport" in source
