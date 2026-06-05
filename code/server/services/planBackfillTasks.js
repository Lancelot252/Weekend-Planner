import { callAgent } from './pythonAgentClient.js';

const MAX_CONCURRENCY = 2;
const MAX_ALTERNATIVE_CONCURRENCY = Number(process.env.PLAN_ALTERNATIVE_CONCURRENCY || 3);
const MAX_MAIN_RETRIES = Number(process.env.PLAN_MAIN_RETRY_LIMIT || 2);
const MAX_ROUTE_HYDRATION_RETRIES = Number(process.env.PLAN_ROUTE_HYDRATION_RETRY_LIMIT || 2);
const MAX_ALTERNATIVE_ROUTE_RETRIES = Number(process.env.PLAN_ALTERNATIVE_ROUTE_RETRY_LIMIT || 2);
const MAIN_TIMEOUT_MS = Number(process.env.PLAN_MAIN_TIMEOUT_MS || process.env.AGENT_TIMEOUT_MS || 300000);
const ALTERNATIVE_TIMEOUT_MS = Number(process.env.PLAN_ALTERNATIVE_TIMEOUT_MS || 30000);
const ROUTE_HYDRATION_TIMEOUT_MS = Number(process.env.PLAN_ROUTE_HYDRATION_TIMEOUT_MS || 90000);
const tasks = new Map();

export function startPlanBackfill(plan, requestPayload = {}) {
  if (!plan?.plan_id || tasks.has(plan.plan_id)) return getPlanTask(plan?.plan_id);

  const maxDepth = resolveMaxDepth(plan, requestPayload);
  const existingMain = Array.isArray(plan.tree?.main_node_ids) ? plan.tree.main_node_ids.length : 0;
  const queue = initialBackfillQueue(plan, existingMain, maxDepth);
  const now = new Date().toISOString();
  const task = {
    plan_id: plan.plan_id,
    status: queue.length ? 'running' : 'done',
    phase: initialBackfillPhase(queue, existingMain, maxDepth),
    max_depth: maxDepth,
    running: 0,
    completed: 0,
    main_completed: existingMain,
    alternatives_completed: 0,
    failed: 0,
    blocking_failed: 0,
    alternative_failed: 0,
    alternative_route_required: alternativeRouteNodeIdsNeedingHydration(plan).length,
    alternative_route_completed: 0,
    alternative_route_failed: 0,
    alternative_route_retried: 0,
    route_hydration_failed: 0,
    route_hydration_required: visibleRouteNodeIds(plan).length,
    route_hydration_completed: 0,
    route_hydration_retried: 0,
    route_hydration_fallback_used: 0,
    runtime_clarification: null,
    questions: [],
    retry_count: 0,
    max_retries: MAX_MAIN_RETRIES,
    warnings: [],
    warnings_by_node: {},
    alternatives_by_node: {},
    errors: [],
    started_at: now,
    updated_at: now,
    first_main_node_ready_at: existingMain > 0 ? now : null,
    full_main_chain_ready_at: existingMain >= maxDepth ? now : null,
    full_tree_ready_at: queue.length ? null : now,
    region: requestPayload.region,
    district: requestPayload.district,
    user_id: requestPayload.user_id,
    queue,
    running_by_type: {
      main: 0,
      alternatives: 0,
      route_hydration: 0,
      alternative_route_hydration: 0,
    },
    seen: new Set(queue.map((item) => jobKey(item))),
  };
  tasks.set(plan.plan_id, task);
  persistTask(task);
  drainTask(task);
  return serializeTask(task);
}

export function restartPlanBackfill(plan, requestPayload = {}) {
  if (!plan?.plan_id) return {};
  tasks.delete(plan?.plan_id);
  return startPlanBackfill(plan, requestPayload);
}

export function getPlanTask(planId) {
  const task = tasks.get(planId);
  return task ? serializeTask(task) : {};
}

function serializeTask(task) {
  if (!task) return {};
  return {
    plan_id: task.plan_id,
    status: task.status,
    queued: task.queue.length,
    running: task.running,
    main_queued: queuedCount(task, 'main'),
    alternatives_queued: queuedCount(task, 'alternatives'),
    route_hydration_queued: queuedCount(task, 'route_hydration'),
    alternative_route_queued: queuedCount(task, 'alternative_route_hydration'),
    main_running: task.running_by_type.main,
    alternatives_running: task.running_by_type.alternatives,
    route_hydration_running: task.running_by_type.route_hydration,
    alternative_route_running: task.running_by_type.alternative_route_hydration,
    completed: task.completed,
    main_completed: task.main_completed,
    alternatives_completed: task.alternatives_completed,
    failed: task.failed,
    blocking_failed: task.blocking_failed,
    alternative_failed: task.alternative_failed,
    alternative_route_required: task.alternative_route_required,
    alternative_route_completed: task.alternative_route_completed,
    alternative_route_failed: task.alternative_route_failed,
    alternative_route_retried: task.alternative_route_retried,
    route_hydration_failed: task.route_hydration_failed,
    route_hydration_required: task.route_hydration_required,
    route_hydration_completed: task.route_hydration_completed,
    route_hydration_retried: task.route_hydration_retried,
    route_hydration_fallback_used: task.route_hydration_fallback_used,
    runtime_clarification: task.runtime_clarification,
    questions: task.questions || [],
    retry_count: task.retry_count,
    max_retries: task.max_retries,
    warnings: task.warnings,
    warnings_by_node: task.warnings_by_node,
    alternatives_by_node: task.alternatives_by_node,
    errors: task.errors,
    started_at: task.started_at,
    updated_at: task.updated_at,
    phase: task.phase,
    first_main_node_ready_ms: elapsedSince(task.started_at, task.first_main_node_ready_at),
    full_main_chain_ready_ms: elapsedSince(task.started_at, task.full_main_chain_ready_at),
    full_tree_ready_ms: elapsedSince(task.started_at, task.full_tree_ready_at),
    concurrency: MAX_CONCURRENCY,
    max_depth: task.max_depth,
  };
}

function drainTask(task) {
  if (!isActiveTask(task)) return;
  while (task.running < MAX_CONCURRENCY && task.queue.length) {
    const job = dequeueNextJob(task);
    if (!job) break;
    task.running += 1;
    task.running_by_type[job.type] = (task.running_by_type[job.type] || 0) + 1;
    task.updated_at = new Date().toISOString();
    task.phase = phaseForJob(job, task);
    persistTask(task);
    generateNode(task, job);
  }
  if (task.running === 0 && task.queue.length === 0 && isActiveTask(task)) {
    const canFinish = isVisibleRouteHydrationDone(task) && isAlternativeRouteHydrationDone(task);
    task.status = task.blocking_failed ? 'failed' : (canFinish ? finalNonBlockingStatus(task) : 'running');
    task.phase = task.status;
    task.full_tree_ready_at = new Date().toISOString();
    task.updated_at = new Date().toISOString();
    persistTask(task);
  }
}

async function generateNode(task, job) {
  try {
    const result = await callAgent(
      isRouteHydrationJob(job) ? 'hydrate-routes' : 'node',
      {
        user_id: task.user_id,
        plan_id: task.plan_id,
        parent_node_id: job.parent_node_id,
        region: task.region,
        district: task.district,
        retry_attempt: job.retry_attempt || 0,
        target_node_id: job.target_node_id,
        force_local_routes: Boolean(job.force_local_routes),
      },
      { timeoutMs: timeoutForJob(job) },
    );
    if (result.status === 'need_clarification' || result.runtime_clarification) {
      recordRuntimeClarification(task, result);
      return;
    }
    const failedMetric = (result.generation_metrics || []).find((metric) => metric.status === 'failed');
    if (failedMetric) {
      recordTaskFailure(task, job, failedMetric.error || 'node generation failed');
      return;
    }
    task.completed += 1;
    if (job.type === 'main') {
      handleMainJobResult(task, result);
    } else if (job.type === 'alternatives') {
      recordAlternativeResult(task, job, result);
    } else if (isRouteHydrationJob(job)) {
      recordRouteHydrationResult(task, job, result);
    }
  } catch (error) {
    recordTaskFailure(task, job, error.message);
  } finally {
    task.running -= 1;
    task.running_by_type[job.type] = Math.max(0, (task.running_by_type[job.type] || 0) - 1);
    task.updated_at = new Date().toISOString();
    updatePhase(task);
    persistTask(task);
    drainTask(task);
  }
}

function recordRuntimeClarification(task, result) {
  task.status = 'need_clarification';
  task.phase = 'runtime_clarification';
  task.queue = [];
  task.runtime_clarification = result.runtime_clarification || {};
  task.questions = Array.isArray(result.questions)
    ? result.questions
    : (Array.isArray(task.runtime_clarification?.questions) ? task.runtime_clarification.questions : []);
  task.updated_at = new Date().toISOString();
  persistTask(task);
}

function recordTaskFailure(task, job, message) {
  const entry = {
    parent_node_id: job.parent_node_id,
    job_type: job.type,
    message,
    at: new Date().toISOString(),
  };
  if (job.type === 'main') {
    task.failed += 1;
    task.errors.push(entry);
    if (task.retry_count < task.max_retries) {
      task.retry_count += 1;
      task.status = 'retrying';
      task.phase = 'main_chain_retrying';
      task.queue.push({ type: 'main', parent_node_id: job.parent_node_id, retry_attempt: task.retry_count });
      task.updated_at = new Date().toISOString();
      persistTask(task);
      return;
    }
    task.blocking_failed += 1;
    task.status = 'failed';
    task.phase = 'failed';
    return;
  }
  if (job.type === 'route_hydration') {
    if (retryRouteHydrationWithFallback(task, job, message)) return;
    task.route_hydration_failed = task.route_hydration_failed + 1;
  } else if (job.type === 'alternative_route_hydration') {
    if (retryAlternativeRouteHydration(task, job, message)) return;
    task.alternative_route_failed += 1;
    task.warnings.push(entry);
    task.warnings_by_node[job.parent_node_id] = [
      ...(task.warnings_by_node[job.parent_node_id] || []),
      entry,
    ];
    return;
  } else {
    task.alternative_failed += 1;
    task.alternatives_by_node[job.parent_node_id] = {
      status: 'failed',
      count: 0,
      message,
      at: entry.at,
    };
  }
  task.warnings.push(entry);
  task.warnings_by_node[job.parent_node_id] = [
    ...(task.warnings_by_node[job.parent_node_id] || []),
    entry,
  ];
}

function retryRouteHydrationWithFallback(task, job, message) {
  const retryAttempt = Number(job.retry_attempt || 0);
  if (retryAttempt >= MAX_ROUTE_HYDRATION_RETRIES) return false;
  task.route_hydration_retried += 1;
  task.queue.push({
    type: 'route_hydration',
    parent_node_id: job.parent_node_id,
    target_node_id: job.target_node_id,
    retry_attempt: retryAttempt + 1,
    force_local_routes: true,
    last_error: message,
  });
  return true;
}

function retryAlternativeRouteHydration(task, job, message) {
  const retryAttempt = Number(job.retry_attempt || 0);
  if (retryAttempt >= MAX_ALTERNATIVE_ROUTE_RETRIES) return false;
  task.alternative_route_retried += 1;
  task.queue.push({
    type: 'alternative_route_hydration',
    parent_node_id: job.parent_node_id,
    target_node_id: job.target_node_id,
    retry_attempt: retryAttempt + 1,
    last_error: message,
  });
  return true;
}

function recordAlternativeResult(task, job, result) {
  const count = Array.isArray(result.children) ? result.children.length : 0;
  task.alternatives_completed += 1;
  task.alternatives_by_node[job.parent_node_id] = {
    status: 'done',
    count,
    message: count ? null : '暂无近距离可用备选',
    at: new Date().toISOString(),
  };
  enqueueAlternativeRouteHydrationJobs(task, result);
}

function recordRouteHydrationResult(task, job, result) {
  const hydrated = Number(result?.hydrated_nodes || 0);
  if (hydrated > 0) {
    if (job.type === 'alternative_route_hydration') {
      task.alternative_route_completed += 1;
    } else {
      task.route_hydration_completed += 1;
      if (job.force_local_routes || result?.route_hydration_fallback_used) {
        task.route_hydration_fallback_used += 1;
      }
    }
    return;
  }
  recordTaskFailure(task, job, 'route hydration produced no usable route');
}

function handleMainJobResult(task, result) {
  if (task.status === 'retrying') {
    task.status = 'running';
  }
  const previousMainCompleted = task.main_completed;
  const mainNodes = Array.isArray(result.tree?.main_node_ids) ? result.tree.main_node_ids : [];
  const treeMaxDepth = Number(result.tree?.max_depth);
  if (Number.isFinite(treeMaxDepth) && treeMaxDepth > 0) {
    task.max_depth = Math.max(task.main_completed, Math.max(1, Math.min(5, Math.floor(treeMaxDepth))));
  }
  task.main_completed = Math.max(task.main_completed, mainNodes.length);
  const pythonTreeReady = result.tree?.status === 'ready';
  const producedMainNode = task.main_completed > previousMainCompleted;
  if (!task.first_main_node_ready_at && task.main_completed > 0) {
    task.first_main_node_ready_at = new Date().toISOString();
  }
  for (const child of result.children || []) {
    enqueue(task, { type: 'alternatives', parent_node_id: child.node_id });
  }
  if (pythonTreeReady || !producedMainNode) {
    task.max_depth = Math.max(1, task.main_completed);
  }
  if (!pythonTreeReady && producedMainNode && task.main_completed < task.max_depth) {
    task.queue.push({ type: 'main', parent_node_id: 'n_root' });
  } else if (!task.full_main_chain_ready_at) {
    task.full_main_chain_ready_at = new Date().toISOString();
    enqueueRouteHydrationJobs(task, result);
  }
  enqueueAlternativeRouteHydrationJobs(task, result);
}

function initialBackfillQueue(plan, existingMain, maxDepth) {
  const queue = [];
  for (const nodeId of mainNodeIdsNeedingAlternatives(plan)) {
    queue.push({ type: 'alternatives', parent_node_id: nodeId });
  }
  if (existingMain < maxDepth) {
    queue.push({ type: 'main', parent_node_id: 'n_root' });
    return queue;
  }
  if (existingMain > 0) {
    for (const nodeId of visibleRouteNodeIds(plan)) {
      queue.push({ type: 'route_hydration', parent_node_id: nodeId, target_node_id: nodeId });
    }
    for (const nodeId of alternativeRouteNodeIdsNeedingHydration(plan)) {
      queue.push({ type: 'alternative_route_hydration', parent_node_id: nodeId, target_node_id: nodeId });
    }
  }
  return queue;
}

function initialBackfillPhase(queue, existingMain, maxDepth) {
  if (!queue.length) return 'done';
  if (existingMain < maxDepth) return 'main_chain_seed_planning';
  if (queue.some((item) => item.type === 'route_hydration')) return 'route_hydrating';
  if (queue.some((item) => item.type === 'alternative_route_hydration')) return 'alternative_route_hydrating';
  return 'alternatives_generating';
}

function mainNodeIdsNeedingAlternatives(plan) {
  const mainNodeIds = Array.isArray(plan.tree?.main_node_ids) ? plan.tree.main_node_ids : [];
  const nodes = plan.tree?.nodes || {};
  return mainNodeIds.filter((id) => {
    const node = nodes[id] || {};
    const childIds = Array.isArray(node.children_ids) ? node.children_ids : [];
    return !childIds.some((childId) => {
      const child = nodes[childId] || {};
      return child.node_kind === 'alternative' && child.node_id !== id;
    });
  });
}

function enqueue(task, job) {
  const key = jobKey(job);
  if (task.seen.has(key)) return false;
  task.seen.add(key);
  task.queue.push(job);
  return true;
}

function jobKey(job) {
  return `${job.type}:${job.parent_node_id}:${job.target_node_id || ''}:${job.retry_attempt || 0}:${job.force_local_routes ? 'local' : 'default'}`;
}

function enqueueRouteHydrationJobs(task, result) {
  const nodeIds = visibleRouteNodeIds(result);
  task.route_hydration_required = Math.max(task.route_hydration_required || 0, nodeIds.length);
  for (const nodeId of nodeIds) {
    enqueue(task, { type: 'route_hydration', parent_node_id: nodeId, target_node_id: nodeId });
  }
}

function enqueueAlternativeRouteHydrationJobs(task, result) {
  const nodeIds = alternativeRouteNodeIdsNeedingHydration(result);
  for (const nodeId of nodeIds) {
    if (enqueue(task, { type: 'alternative_route_hydration', parent_node_id: nodeId, target_node_id: nodeId })) {
      task.alternative_route_required += 1;
    }
  }
}

function dequeueNextJob(task) {
  const alternativeSlotOpen = task.running_by_type.alternatives < MAX_ALTERNATIVE_CONCURRENCY;
  if (task.running_by_type.main > 0 && alternativeSlotOpen) {
    return dequeueMatchingJob(task, 'route_hydration')
      || dequeueMatchingJob(task, 'alternatives')
      || (alternativeRouteWorkBlockedByMain(task) ? null : dequeueMatchingJob(task, 'alternative_route_hydration'));
  }
  return dequeueMatchingJob(task, 'main')
    || dequeueMatchingJob(task, 'route_hydration')
    || (alternativeSlotOpen ? dequeueMatchingJob(task, 'alternatives') : null)
    || (alternativeRouteWorkBlockedByMain(task) ? null : dequeueMatchingJob(task, 'alternative_route_hydration'));
}

function alternativeRouteWorkBlockedByMain(task) {
  return task.running_by_type.main > 0
    || task.queue.some((item) => item.type === 'main')
    || task.main_completed < task.max_depth;
}

function dequeueMatchingJob(task, type) {
  const index = task.queue.findIndex((item) => item.type === type);
  if (index < 0) return null;
  const [job] = task.queue.splice(index, 1);
  return job;
}

function updatePhase(task) {
  if (task.status === 'failed' || task.status === 'need_clarification') return;
  const hasMainWork = task.queue.some((item) => item.type === 'main') || task.running_by_type.main > 0;
  if (hasMainWork || task.main_completed < task.max_depth) {
    task.phase = task.retry_count ? 'main_chain_retrying' : 'main_chain_generating';
    return;
  }
  const hasRouteWork = task.queue.some((item) => item.type === 'route_hydration') || task.running_by_type.route_hydration > 0;
  if (hasRouteWork) {
    task.phase = 'route_hydrating';
    return;
  }
  const hasAlternativeWork = task.queue.some((item) => item.type === 'alternatives') || task.running_by_type.alternatives > 0;
  if (hasAlternativeWork) {
    task.phase = 'alternatives_generating';
    return;
  }
  const hasAlternativeRouteWork = task.queue.some((item) => item.type === 'alternative_route_hydration') || task.running_by_type.alternative_route_hydration > 0;
  task.phase = hasAlternativeRouteWork ? 'alternative_route_hydrating' : 'done';
}

function phaseForJob(job, task) {
  if (job.type === 'main' && job.retry_attempt) return 'main_chain_retrying';
  if (job.type === 'main') return task.main_completed ? 'main_chain_generating' : 'main_chain_seed_planning';
  if (job.type === 'route_hydration') return 'route_hydrating';
  if (job.type === 'alternative_route_hydration') return 'alternative_route_hydrating';
  return 'alternatives_generating';
}

function timeoutForJob(job) {
  if (job.type === 'alternatives') return ALTERNATIVE_TIMEOUT_MS;
  if (isRouteHydrationJob(job)) return ROUTE_HYDRATION_TIMEOUT_MS;
  return MAIN_TIMEOUT_MS;
}

function isActiveTask(task) {
  return ['running', 'retrying'].includes(task.status);
}

function queuedCount(task, type) {
  return task.queue.filter((item) => item.type === type).length;
}

function isVisibleRouteHydrationDone(task) {
  const required = task.route_hydration_required || 0;
  if (!required) return true;
  return (task.route_hydration_completed + task.route_hydration_failed) >= required;
}

function isAlternativeRouteHydrationDone(task) {
  const required = task.alternative_route_required || 0;
  if (!required) return true;
  return (task.alternative_route_completed + task.alternative_route_failed) >= required;
}

function finalNonBlockingStatus(task) {
  const hasWarnings = task.failed > 0
    || task.alternative_failed > 0
    || task.route_hydration_failed > 0
    || task.alternative_route_failed > 0;
  return hasWarnings ? 'partial_failed' : 'done';
}

function isRouteHydrationJob(job) {
  return job.type === 'route_hydration' || job.type === 'alternative_route_hydration';
}

function visibleRouteNodeIds(plan) {
  const tree = plan?.tree || {};
  const nodes = tree.nodes || {};
  const mainNodeIds = Array.isArray(tree.main_node_ids) ? tree.main_node_ids : [];
  return mainNodeIds.filter((nodeId) => {
    const node = nodes[nodeId] || {};
    return node.step && node.parent_id;
  });
}

function alternativeRouteNodeIdsNeedingHydration(plan) {
  const tree = plan?.tree || {};
  const nodes = tree.nodes || {};
  const ids = [];
  for (const node of Object.values(nodes)) {
    if (node?.node_kind !== 'alternative' || !node?.node_id) continue;
    if (!node.route_ready || alternativeNeedsNextRoute(tree, node)) {
      ids.push(node.node_id);
    }
  }
  return ids;
}

function alternativeNeedsNextRoute(tree, node) {
  const parentId = node.parent_id;
  const mainNodeIds = Array.isArray(tree.main_node_ids) ? tree.main_node_ids : [];
  const parentIndex = mainNodeIds.indexOf(parentId);
  const needsNextRoute = parentIndex >= 0 && parentIndex < mainNodeIds.length - 1;
  return needsNextRoute && !node.switch_next_transport;
}

function persistTask(task) {
  const payload = {
    user_id: task.user_id,
    plan_id: task.plan_id,
    region: task.region,
    district: task.district,
    background_task: serializeTask(task),
  };
  callAgent('task-status', payload).catch(() => {});
}

function elapsedSince(startedAt, endedAt) {
  if (!startedAt || !endedAt) return null;
  return Math.max(0, new Date(endedAt).getTime() - new Date(startedAt).getTime());
}

function resolveMaxDepth(plan, requestPayload = {}) {
  const fromTree = Number(plan.tree?.max_depth);
  if (Number.isFinite(fromTree) && fromTree > 0) {
    return Math.max(1, Math.min(5, Math.floor(fromTree)));
  }
  const explicit = Number(requestPayload.form_data?.max_tree_depth);
  if (Number.isFinite(explicit) && explicit > 0) {
    return Math.max(1, Math.min(5, Math.floor(explicit)));
  }
  const hours = Number(plan.parsed?.duration_hours ?? requestPayload.form_data?.duration_hours);
  if (!Number.isFinite(hours)) return 3;
  if (hours <= 3) return 2;
  if (hours <= 7) return 3;
  if (hours <= 12) return 4;
  return 5;
}
