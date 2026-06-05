import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const repoRoot = path.resolve(__dirname, '..', '..');
const pythonCommand = resolvePythonCommand();
const agentTimeoutMs = Number(process.env.AGENT_TIMEOUT_MS || 300000);
const debugLogDir = path.join(repoRoot, 'logs');

function resolvePythonCommand() {
  const configured = process.env.PYTHON?.trim();
  if (configured) return configured;
  const venvPython = path.join(repoRoot, '.venv', 'bin', 'python');
  if (existsSync(venvPython)) return venvPython;
  return process.platform === 'win32' ? 'python' : 'python3';
}

export async function callAgent(command, payload, options = {}) {
  const startedAt = Date.now();
  const tempDir = await mkdtemp(path.join(tmpdir(), 'weekend-agent-'));
  const inputPath = path.join(tempDir, 'request.json');
  await writeFile(inputPath, JSON.stringify(payload), 'utf8');

  try {
    const args = ['-m', 'src.main', command, '--input', inputPath];
    const result = await runPython(args, options);
    const parsed = JSON.parse(result.stdout);
    if (payload?.debug === true) {
      const event = buildDebugTraceEvent(command, payload, parsed, startedAt, result.stderr);
      await writeDebugTraceEvent(event);
      parsed.debug_trace = [
        ...(Array.isArray(parsed.debug_trace) ? parsed.debug_trace : []),
        event,
      ];
    }
    return parsed;
  } catch (error) {
    if (payload?.debug === true) {
      const event = buildDebugTraceEvent(command, payload, { error: { message: error.message, status: error.status } }, startedAt, error.stderr || '');
      await writeDebugTraceEvent(event).catch(() => {});
    }
    throw error;
  } finally {
    await rm(tempDir, { recursive: true, force: true });
  }
}

function buildDebugTraceEvent(command, payload, output, startedAt, stderr = '') {
  return {
    id: `${command}-${startedAt}`,
    at: new Date(startedAt).toISOString(),
    command,
    elapsed_ms: Date.now() - startedAt,
    agent_input: sanitizeDebugValue(payload),
    agent_output: summarizeDebugOutput(output),
    public_reasoning_summary: summarizePublicReasoning(output),
    stderr: stderr ? String(stderr).slice(0, 1200) : '',
    hidden_reasoning_available: false,
  };
}

async function writeDebugTraceEvent(event) {
  await mkdir(debugLogDir, { recursive: true });
  const filename = `${safeTimestamp(event.at)}-${safeName(event.command)}.txt`;
  const filePath = path.join(debugLogDir, filename);
  const content = [
    `Agent Debug Trace`,
    `time: ${event.at}`,
    `command: ${event.command}`,
    `elapsed_ms: ${event.elapsed_ms}`,
    `hidden_reasoning_available: ${event.hidden_reasoning_available}`,
    ``,
    `public_reasoning_summary:`,
    event.public_reasoning_summary || '',
    ``,
    `agent_input:`,
    JSON.stringify(event.agent_input, null, 2),
    ``,
    `agent_output:`,
    JSON.stringify(event.agent_output, null, 2),
    ``,
    `stderr:`,
    event.stderr || '',
    ``,
  ].join('\n');
  await writeFile(filePath, content, 'utf8');
  event.debug_log_file = path.relative(repoRoot, filePath).replaceAll(path.sep, '/');
}

function safeTimestamp(value) {
  return String(value || new Date().toISOString()).replace(/[:.]/g, '-');
}

function safeName(value) {
  return String(value || 'agent').replace(/[^a-zA-Z0-9_-]+/g, '-').slice(0, 40) || 'agent';
}

function sanitizeDebugValue(value) {
  if (Array.isArray(value)) return value.map((item) => sanitizeDebugValue(item));
  if (!value || typeof value !== 'object') return value;
  const blocked = new Set(['password', 'access_token', 'api_key', 'authorization', 'token']);
  return Object.fromEntries(Object.entries(value).map(([key, item]) => [
    key,
    blocked.has(String(key).toLowerCase()) ? '[redacted]' : sanitizeDebugValue(item),
  ]));
}

function summarizeDebugOutput(output) {
  if (!output || typeof output !== 'object') return output;
  return sanitizeDebugValue({
    status: output.status,
    plan_id: output.plan_id,
    parent_node_id: output.parent_node_id,
    timeline_count: Array.isArray(output.timeline) ? output.timeline.length : undefined,
    children_count: Array.isArray(output.children) ? output.children.length : undefined,
    questions_count: Array.isArray(output.questions) ? output.questions.length : undefined,
    background_task: output.background_task,
    generation_metrics: output.generation_metrics,
    error: output.error,
  });
}

function summarizePublicReasoning(output) {
  const metrics = Array.isArray(output?.generation_metrics) ? output.generation_metrics : [];
  const phases = metrics.map((metric) => metric?.phase).filter(Boolean).slice(-4);
  const errors = metrics.map((metric) => metric?.error).filter(Boolean).slice(-2);
  if (errors.length) return `公开调试摘要：最近阶段 ${phases.join(' / ') || '无'}，错误 ${errors.join('；')}`;
  if (phases.length) return `公开调试摘要：最近执行阶段 ${phases.join(' / ')}`;
  if (output?.status) return `公开调试摘要：接口返回状态 ${output.status}`;
  return '公开调试摘要：本次调用完成，未返回额外阶段指标。';
}

function runPython(args, options = {}) {
  const timeoutMs = Number(options.timeoutMs || agentTimeoutMs);
  return new Promise((resolve, reject) => {
    const child = spawn(pythonCommand, args, {
      cwd: repoRoot,
      env: { ...process.env, PYTHONIOENCODING: 'utf-8' },
      windowsHide: true,
    });
    let stdout = '';
    let stderr = '';
    let settled = false;
    const timeout = setTimeout(() => {
      if (settled) return;
      settled = true;
      child.kill();
      const error = new Error(`Python agent timed out after ${timeoutMs}ms`);
      error.status = 504;
      reject(error);
    }, timeoutMs);

    child.stdout.on('data', (chunk) => {
      stdout += chunk.toString('utf8');
    });
    child.stderr.on('data', (chunk) => {
      stderr += chunk.toString('utf8');
    });
    child.on('error', (error) => {
      if (settled) return;
      settled = true;
      clearTimeout(timeout);
      reject(error);
    });
    child.on('close', (code) => {
      if (settled) return;
      settled = true;
      clearTimeout(timeout);
      if (code !== 0) {
        let message = stderr || `Python agent exited with ${code}`;
        let detail;
        try {
          const parsed = JSON.parse(stderr);
          message = parsed?.error?.message || message;
          detail = parsed?.error;
        } catch {
          detail = undefined;
        }
        const error = new Error(message);
        error.status = isPlanNotFoundError(detail, message) ? 404 : 500;
        error.stderr = detail ? JSON.stringify(detail) : stderr;
        reject(error);
        return;
      }
      resolve({ stdout, stderr });
    });
  });
}

function isPlanNotFoundError(detail, message) {
  return detail?.code === 'PlanNotFoundError'
    || (detail?.code === 'ValueError' && String(message || '').includes('plan_id not found'))
    || String(message || '').includes('plan_id not found');
}
