export function mergeExecutionResult(previous, next, selectedDecisions = {}) {
  if (!previous?.results?.length && !previous?.decision_required?.length) return next;
  const nextResults = Array.isArray(next?.results) ? next.results : [];
  const replacedStepIds = new Set(nextResults.map((item) => item.step_id).filter(Boolean));
  const previousResults = (previous.results || []).filter((item) => !replacedStepIds.has(item.step_id));
  const resultMap = new Map();
  for (const item of [...previousResults, ...nextResults]) {
    const key = `${item.step_id || ''}:${item.action || ''}`;
    if (key.trim()) resultMap.set(key, item);
  }
  const decisionStepIds = new Set([
    ...replacedStepIds,
    ...Object.keys(selectedDecisions || {})
  ]);
  const decisions = [
    ...(previous.decision_required || []).filter((item) => !decisionStepIds.has(item.step_id)),
    ...(next.decision_required || [])
  ];
  const previousUnsupportedActions = (previous.unsupported_actions || []).filter((item) => !replacedStepIds.has(item.step_id));
  const unsupportedMap = new Map();
  for (const item of [...previousUnsupportedActions, ...(next.unsupported_actions || [])]) {
    unsupportedMap.set(`${item.step_id || ''}:${item.action || ''}`, item);
  }
  const results = Array.from(resultMap.values());
  const failed = results.filter((item) => item.status === 'failed').length;
  const manual = results.filter((item) => item.status === 'manual_required').length;
  const success = results.length - failed - manual;
  const status = decisions.length
    ? 'requires_decision'
    : (failed ? (success || manual ? 'partial_success' : 'failed') : (manual ? 'partial_success' : 'success'));
  return {
    ...previous,
    ...next,
    status,
    results,
    unsupported_actions: Array.from(unsupportedMap.values()),
    decision_required: decisions,
    summary: {
      success_count: success,
      failed_count: failed,
      pending_count: manual + decisions.length
    }
  };
}
