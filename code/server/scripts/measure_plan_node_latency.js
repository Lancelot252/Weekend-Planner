import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const port = Number(process.env.MEASURE_PORT || 3100);
const baseUrl = `http://127.0.0.1:${port}/api`;
const repoRoot = fileURLToPath(new URL('../..', import.meta.url));
const requestTimeoutMs = Number(process.env.MEASURE_REQUEST_TIMEOUT_MS || 180000);
const treePollCount = Number(process.env.MEASURE_TREE_POLL_COUNT || 60);
const treePollIntervalMs = Number(process.env.MEASURE_TREE_POLL_INTERVAL_MS || 1000);

const requestPayload = {
  user_id: `u_latency_${Date.now()}`,
  raw_text: '周末下午带孩子在天河室内玩，想要少排队，顺便吃一顿清淡晚餐',
  form_data: {
    location: '天河',
    party_size: 3,
    start_time: '14:00',
    duration_hours: 5,
    max_distance_km: 8,
    budget_level: 'medium',
  },
  region: 'guangzhou',
  district: 'tianhe',
};

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function waitForServer() {
  const deadline = Date.now() + 30000;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(`${baseUrl}/demo-mock/summary`);
      if (response.ok) return;
    } catch {
      // Server is still starting.
    }
    await sleep(500);
  }
  throw new Error(`Server did not become ready on port ${port}`);
}

async function postJson(path, payload) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), requestTimeoutMs);
  const startedAt = performance.now();
  try {
    const response = await fetch(`${baseUrl}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal: controller.signal,
    });
    const elapsedMs = Math.round(performance.now() - startedAt);
    const body = await response.json().catch(() => null);
    if (!response.ok) {
      throw new Error(`${path} failed with HTTP ${response.status}: ${JSON.stringify(body)}`);
    }
    return { elapsedMs, body };
  } catch (error) {
    const elapsedMs = Math.round(performance.now() - startedAt);
    if (error?.name === 'AbortError') {
      throw new Error(`${path} timed out after ${elapsedMs}ms; increase MEASURE_REQUEST_TIMEOUT_MS or use a faster LLM model.`);
    }
    throw error;
  } finally {
    clearTimeout(timeout);
  }
}

async function getJson(path) {
  const startedAt = performance.now();
  const response = await fetch(`${baseUrl}${path}`);
  const elapsedMs = Math.round(performance.now() - startedAt);
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(`${path} failed with HTTP ${response.status}: ${JSON.stringify(body)}`);
  }
  return { elapsedMs, body };
}

function summarizeMetrics(metrics = []) {
  return metrics.map((item) => ({
    node_id: item.node_id,
    phase: item.phase,
    elapsed_ms: item.elapsed_ms,
    child_count: item.child_count,
  }));
}

const server = spawn(process.execPath, ['server/index.js'], {
  cwd: repoRoot,
  env: {
    ...process.env,
    PORT: String(port),
    NODE_ENV: 'production',
    PYTHONIOENCODING: 'utf-8',
  },
  windowsHide: true,
  stdio: ['ignore', 'pipe', 'pipe'],
});

let stderr = '';
server.stderr.on('data', (chunk) => {
  stderr += chunk.toString('utf8');
});

try {
  await waitForServer();

  const plan = await postJson('/plan', requestPayload);
  const treePath = `/plan/${encodeURIComponent(plan.body.plan_id)}/tree?user_id=${encodeURIComponent(requestPayload.user_id)}&region=${encodeURIComponent(requestPayload.region)}&district=${encodeURIComponent(requestPayload.district)}`;
  const pollStartedAt = performance.now();
  let firstMainNodeReadyMs = null;
  let fullMainChainReadyMs = null;
  let fullTreeReadyMs = null;
  const eachMainNodeMs = [];
  const eachAlternativeMs = [];
  let treeStatus = await getJson(treePath);
  let treePolls = 0;
  for (let index = 0; index < treePollCount; index += 1) {
    treePolls = index + 1;
    treeStatus = await getJson(treePath);
    const elapsed = Math.round(performance.now() - pollStartedAt);
    const mainIds = treeStatus.body.tree?.main_node_ids || [];
    if (firstMainNodeReadyMs === null && mainIds.length > 0) {
      firstMainNodeReadyMs = elapsed;
    }
    for (const nodeId of mainIds) {
      if (!eachMainNodeMs.some((item) => item.node_id === nodeId)) {
        eachMainNodeMs.push({ node_id: nodeId, ready_ms: elapsed });
      }
    }
    for (const metric of treeStatus.body.generation_metrics || []) {
      if (metric.phase === 'generate_alternatives' && !eachAlternativeMs.some((item) => item.node_id === metric.node_id)) {
        eachAlternativeMs.push({ node_id: metric.node_id, elapsed_ms: metric.elapsed_ms, child_count: metric.child_count });
      }
    }
    const expectedMainCount = treeStatus.body.tree?.max_depth || 0;
    if (fullMainChainReadyMs === null && expectedMainCount && mainIds.length >= expectedMainCount) {
      fullMainChainReadyMs = elapsed;
    }
    const status = treeStatus.body.background_task?.status;
    if (status === 'done' || status === 'partial_failed') {
      fullTreeReadyMs = elapsed;
      break;
    }
    await sleep(treePollIntervalMs);
  }

  const report = {
    measured_at: new Date().toISOString(),
    base_url: baseUrl,
    model: process.env.LLM_MODEL || 'config.json',
    request_timeout_ms: requestTimeoutMs,
    plan_task_created_ms: plan.elapsedMs,
    initial_main_node_count: plan.body.tree?.main_node_ids?.length || 0,
    first_main_node_ready_ms: firstMainNodeReadyMs,
    each_main_node_ms: eachMainNodeMs,
    each_alternative_ms: eachAlternativeMs,
    full_main_chain_ready_ms: fullMainChainReadyMs,
    full_tree_ready_ms: fullTreeReadyMs,
    plan_generation_metrics: summarizeMetrics(plan.body.generation_metrics),
    tree_status_http_elapsed_ms: treeStatus.elapsedMs,
    tree_poll_count: treePolls,
    tree_poll_interval_ms: treePollIntervalMs,
    background_task: treeStatus.body.background_task,
    background_generation_metrics: summarizeMetrics(treeStatus.body.generation_metrics),
    ready_nodes: treeStatus.body.ready_nodes?.length || 0,
    failed_nodes: treeStatus.body.failed_nodes?.length || 0,
  };

  console.log(JSON.stringify(report, null, 2));
} finally {
  server.kill();
  if (stderr.trim()) {
    console.error(stderr.trim());
  }
}
