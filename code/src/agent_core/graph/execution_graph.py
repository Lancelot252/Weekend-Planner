from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from ...models import (
    ExecuteRequest,
    ExecutionAction,
    ExecutionDecisionRequired,
    ExecutionResult,
    ExecutionResultItem,
    ExecutionSummary,
    UnsupportedExecutionAction,
)
from ..graph.checkpoints import GraphRunLogger
from ..graph.state import AgentGraphState
from ..validators.safety_validator import ExecutionSafetyValidator


class ExecutionGraphRunner:
    def __init__(self, logger: GraphRunLogger, executor, require_confirmation: bool = True):
        self.logger = logger
        self.executor = executor
        self.require_confirmation = require_confirmation
        self.safety = ExecutionSafetyValidator()
        self.graph = self._compile_graph()

    def invoke(self, request: ExecuteRequest, plan_snapshot: dict | None) -> ExecutionResult:
        graph_run_id = self.logger.new_run_id()
        state = self.graph.invoke(
            {
                "graph_run_id": graph_run_id,
                "command": "execute",
                "request": request,
                "snapshot": plan_snapshot or {},
            },
            config={"configurable": {"thread_id": f"execute:{request.plan_id}:{graph_run_id}"}},
        )
        return state["response"]

    def _compile_graph(self):
        graph = StateGraph(AgentGraphState)
        graph.add_node("resolve_actions", self._resolve_actions)
        graph.add_node("safety_check", self._safety_check)
        graph.add_node("execute_tools", self._execute_tools)
        graph.add_edge(START, "resolve_actions")
        graph.add_edge("resolve_actions", "safety_check")
        graph.add_edge("safety_check", "execute_tools")
        graph.add_edge("execute_tools", END)
        return graph.compile()

    def _resolve_actions(self, state: AgentGraphState) -> AgentGraphState:
        request: ExecuteRequest = state["request"]
        snapshot = state.get("snapshot") or {}
        candidate = self.executor._select_candidate(request, snapshot)
        actions: list[ExecutionAction] = []
        unsupported_actions: list[UnsupportedExecutionAction] = []
        if candidate:
            timeline = candidate.get("timeline") or []
            selected_modes = request.selected_transport_modes or {}
            target_steps = request.confirmed_steps or [str(step.get("step_id")) for step in timeline if step.get("step_id")]
            for step_id in target_steps:
                action = self.executor._action_for_step(candidate, step_id, selected_modes)
                if action:
                    if self.executor._is_unsupported_action(action):
                        unsupported_actions.append(self.executor._unsupported_action(step_id, action, candidate))
                        continue
                    action = self.executor._apply_execution_decision(dict(action), request.execution_decisions.get(step_id))
                    action["requires_confirmation"] = action.get("type") != "self_transport"
                    action["idempotency_key"] = self._idempotency_key(request.plan_id, step_id, action, request.execution_decisions.get(step_id))
                    actions.append(ExecutionAction.model_validate(action))
        self.logger.save_node(
            graph_run_id=state["graph_run_id"],
            node_name="execution.resolve_actions",
            input_state={"plan_id": request.plan_id},
            output_state={
                "actions": [action.model_dump(mode="json") for action in actions],
                "unsupported_actions": [action.model_dump(mode="json") for action in unsupported_actions],
            },
        )
        return {"snapshot": state.get("snapshot") | {"resolved_actions": actions, "unsupported_actions": unsupported_actions}}

    def _safety_check(self, state: AgentGraphState) -> AgentGraphState:
        request: ExecuteRequest = state["request"]
        actions: list[ExecutionAction] = (state.get("snapshot") or {}).get("resolved_actions") or []
        errors = self.safety.validate_confirmation(request, actions) if self.require_confirmation else []
        self.logger.save_node(
            graph_run_id=state["graph_run_id"],
            node_name="execution.safety_check",
            input_state={"confirmed_steps": request.confirmed_steps},
            output_state={"errors": errors},
        )
        if errors:
            return {
                "response": ExecutionResult(
                    plan_id=request.plan_id,
                    status="requires_confirmation",
                    results=[],
                    summary=ExecutionSummary(success_count=0, failed_count=0, pending_count=len(actions)),
                    pending_actions=actions,
                    unsupported_actions=(state.get("snapshot") or {}).get("unsupported_actions") or [],
                )
            }
        return {}

    def _execute_tools(self, state: AgentGraphState) -> AgentGraphState:
        if state.get("response"):
            return {}
        request: ExecuteRequest = state["request"]
        snapshot = state.get("snapshot") or {}
        actions: list[ExecutionAction] = snapshot.get("resolved_actions") or []
        unsupported_actions: list[UnsupportedExecutionAction] = snapshot.get("unsupported_actions") or []
        party_size = self.executor._party_size(snapshot)
        system_time_context = self.executor._system_time_context(snapshot)
        results: list[ExecutionResultItem] = []
        decision_required: list[ExecutionDecisionRequired] = []
        candidate = self.executor._select_candidate(request, snapshot) or {}
        for action in actions:
            cached = self.logger.get_tool_call(action.idempotency_key or "")
            if cached:
                result = ExecutionResultItem.model_validate(cached)
                decision = self.executor._decision_required_for_result(action.step_id or "", action.model_dump(mode="json"), result, candidate)
                if decision:
                    decision_required.append(decision)
                    continue
                results.append(result)
                continue
            action_payload = action.model_dump(mode="json")
            if action.type == "book_ride":
                action_payload["weather_context"] = self.executor._weather_context(snapshot)
            result = self.executor._execute_action(action.step_id or "", action_payload, party_size, system_time_context)
            self.logger.save_tool_call(
                graph_run_id=state["graph_run_id"],
                tool_name=action.type,
                idempotency_key=action.idempotency_key or self._idempotency_key(request.plan_id, action.step_id or "", action.model_dump(), request.execution_decisions.get(action.step_id or "")),
                input_payload=action_payload,
                output_payload=result.model_dump(mode="json"),
                status=result.status,
            )
            decision = self.executor._decision_required_for_result(action.step_id or "", action_payload, result, candidate)
            if decision:
                decision_required.append(decision)
                continue
            results.append(result)
        failed = sum(1 for item in results if item.status == "failed")
        manual_required = sum(1 for item in results if item.status == "manual_required")
        status = "requires_decision" if decision_required else ("success" if failed == 0 and manual_required == 0 else "partial_success")
        if not decision_required and failed == len(results) and results and manual_required == 0:
            status = "failed"
        response = ExecutionResult(
            plan_id=request.plan_id,
            status=status,
            results=results,
            summary=ExecutionSummary(success_count=len(results) - failed - manual_required, failed_count=failed, pending_count=manual_required + len(decision_required)),
            unsupported_actions=unsupported_actions,
            decision_required=decision_required,
        )
        self.logger.save_node(
            graph_run_id=state["graph_run_id"],
            node_name="execution.write_execution_log",
            input_state={"plan_id": request.plan_id},
            output_state=response.model_dump(mode="json"),
        )
        return {"response": response}

    def _idempotency_key(self, plan_id: str, step_id: str, action: dict | ExecutionAction, decision: str | None = None) -> str:
        action_type = action.type if isinstance(action, ExecutionAction) else action.get("type", "unknown")
        suffix = f":{decision}" if decision else ""
        return f"{plan_id}:{step_id}:{action_type}{suffix}"
