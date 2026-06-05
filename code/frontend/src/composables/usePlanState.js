import { reactive } from 'vue';

export const planState = reactive({
  phase: 'idle',
  userId: 'u_demo',
  currentPlan: null,
  candidates: [],
  selectedCandidate: null,
  tree: null,
  treeNodesMap: {},
  selectedPath: [],
  timeline: [],
  executionResults: [],
  questions: [],
  error: null,
  activeStepId: null,
  generatingNodeIds: new Set(),
  backgroundTask: null,
  planTreePollActive: false
});

function normalizeStep(step) {
  return {
    status: 'pending',
    confirmed: false,
    alternatives: [],
    risks: [],
    ...step
  };
}

function syncTimelineFromCandidate(candidate) {
  planState.timeline = candidate?.timeline?.map(normalizeStep) || [];
  if (!planState.activeStepId && planState.timeline.length) {
    planState.activeStepId = planState.timeline[0].step_id;
  }
}

export function usePlanState() {
  function setPhase(phase) {
    planState.phase = phase;
  }

  function setPlan(planResponse) {
    planState.currentPlan = planResponse;
    planState.questions = planResponse.questions || [];
    planState.error = null;

    if (planResponse.status === 'need_clarification') {
      planState.phase = 'need_clarification';
      planState.candidates = [];
      planState.selectedCandidate = null;
      planState.timeline = [];
      return;
    }

    planState.candidates = [];
    planState.tree = planResponse.tree || null;
    planState.selectedPath = planResponse.tree?.selected_path || [];
    planState.treeNodesMap = {};
    planState.generatingNodeIds = new Set();
    planState.backgroundTask = planResponse.background_task || null;

    if (planResponse.root_node) {
      planState.treeNodesMap[planResponse.root_node.node_id] = planResponse.root_node;
    }
    for (const child of planResponse.depth_1_children || []) {
      planState.treeNodesMap[child.node_id] = child;
    }
    if (planResponse.background_task?.status === 'running') {
      const ids = new Set();
      if (Array.isArray(planResponse.background_task.queued)) {
        for (const nodeId of planResponse.background_task.queued) {
          ids.add(nodeId);
        }
      }
      planState.generatingNodeIds = ids;
    }

    planState.selectedCandidate = null;
    planState.activeStepId = null;
    planState.timeline = [];
    planState.phase = 'ready';
  }

  function selectCandidate(candidateId) {
    const candidate = planState.candidates.find((item) => item.candidate_id === candidateId);
    if (!candidate) return;

    planState.selectedCandidate = candidate;
    planState.activeStepId = null;
    syncTimelineFromCandidate(candidate);
  }

  function setActiveStep(stepId) {
    planState.activeStepId = stepId;
  }

  function updateStep(stepId, patch) {
    const stepIndex = planState.timeline.findIndex((step) => step.step_id === stepId);
    if (stepIndex === -1) return;

    planState.timeline[stepIndex] = {
      ...planState.timeline[stepIndex],
      ...patch
    };

    if (planState.selectedCandidate) {
      planState.selectedCandidate.timeline = planState.timeline;
    }
  }

  function setSelectionResult(result) {
    planState.selectedPath = result.selected_path || [];
    planState.timeline = result.timeline?.map(normalizeStep) || [];
    planState.activeStepId = planState.timeline[0]?.step_id || null;
    planState.phase = 'ready';
  }

  function confirmStep(stepId) {
    updateStep(stepId, { status: 'confirmed', confirmed: true });
  }

  function replaceStep(stepId, alternative) {
    updateStep(stepId, {
      title: alternative.title,
      detail: alternative.reason,
      status: 'replaced',
      confirmed: false,
      replacedWith: alternative
    });
  }

  function setExecutionResult(result) {
    planState.executionResults = result.results || [];
    const statusByStep = new Map(planState.executionResults.map((item) => [item.step_id, item.status]));

    planState.timeline = planState.timeline.map((step) => {
      const status = statusByStep.get(step.step_id);
      if (!status) return step;
      return {
        ...step,
        status: status === 'success' ? 'done' : 'failed'
      };
    });

    planState.phase = result.summary?.failed_count ? 'partial_failed' : 'done';
  }

  function setError(error) {
    planState.error = error?.message || error?.error || '请求失败，请稍后重试';
    planState.phase = 'idle';
  }

  function reset() {
    planState.phase = 'idle';
    planState.currentPlan = null;
    planState.candidates = [];
    planState.selectedCandidate = null;
    planState.tree = null;
    planState.treeNodesMap = {};
    planState.selectedPath = [];
    planState.timeline = [];
    planState.executionResults = [];
    planState.questions = [];
    planState.error = null;
    planState.activeStepId = null;
    planState.generatingNodeIds = new Set();
    planState.backgroundTask = null;
    planState.planTreePollActive = false;
  }

  return {
    planState,
    setPhase,
    setPlan,
    selectCandidate,
    setActiveStep,
    confirmStep,
    replaceStep,
    setSelectionResult,
    setExecutionResult,
    setError,
    reset
  };
}
