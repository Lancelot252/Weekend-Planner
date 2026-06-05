from __future__ import annotations

from typing import Callable

from langgraph.graph import END, START, StateGraph

from ...models import GenerateNodeRequest, GenerateNodeResponse, PlanRequest, PlanResponse
from ..graph.checkpoints import GraphRunLogger
from ..graph.state import AgentGraphState
from ..observability.metrics import node_span
from ..validators.constraint_validator import IntentValidator
from ..validators.plan_validator import PlanValidator


class PlanningGraphRunner:
    def __init__(
        self,
        logger: GraphRunLogger,
        plan_impl: Callable[[PlanRequest], PlanResponse],
        generate_node_impl: Callable[[GenerateNodeRequest], GenerateNodeResponse],
    ):
        self.logger = logger
        self.plan_impl = plan_impl
        self.generate_node_impl = generate_node_impl
        self.intent_validator = IntentValidator()
        self.plan_validator = PlanValidator()
        self.plan_graph = self._compile_plan_graph()
        self.node_graph = self._compile_node_graph()

    def invoke_plan(self, request: PlanRequest) -> PlanResponse:
        graph_run_id = self.logger.new_run_id()
        state = self.plan_graph.invoke(
            {"graph_run_id": graph_run_id, "command": "plan", "request": request},
            config={"configurable": {"thread_id": f"plan:{request.user_id}:{graph_run_id}"}},
        )
        return state["response"]

    def invoke_generate_node(self, request: GenerateNodeRequest) -> GenerateNodeResponse:
        graph_run_id = self.logger.new_run_id()
        state = self.node_graph.invoke(
            {"graph_run_id": graph_run_id, "command": "node", "request": request},
            config={"configurable": {"thread_id": f"node:{request.plan_id}:{graph_run_id}"}},
        )
        return state["response"]

    def _compile_plan_graph(self):
        graph = StateGraph(AgentGraphState)
        graph.add_node("parse_intent_and_create_snapshot", self._plan_node)
        graph.add_node("validate_constraint", self._validate_constraint)
        graph.add_node("save_snapshot", self._save_snapshot)
        graph.add_edge(START, "parse_intent_and_create_snapshot")
        graph.add_edge("parse_intent_and_create_snapshot", "validate_constraint")
        graph.add_edge("validate_constraint", "save_snapshot")
        graph.add_edge("save_snapshot", END)
        return graph.compile()

    def _compile_node_graph(self):
        graph = StateGraph(AgentGraphState)
        graph.add_node("load_plan_snapshot", self._generate_node)
        graph.add_node("critic_review", self._validate_tree)
        graph.add_node("save_tree", self._save_snapshot)
        graph.add_edge(START, "load_plan_snapshot")
        graph.add_edge("load_plan_snapshot", "critic_review")
        graph.add_edge("critic_review", "save_tree")
        graph.add_edge("save_tree", END)
        return graph.compile()

    def _plan_node(self, state: AgentGraphState) -> AgentGraphState:
        request = state["request"]
        with node_span(self.logger, state["graph_run_id"], "planning.parse_intent", {"request": request.model_dump(mode="json")}):
            response = self.plan_impl(request)
        return {"response": response}

    def _generate_node(self, state: AgentGraphState) -> AgentGraphState:
        request = state["request"]
        with node_span(self.logger, state["graph_run_id"], "planning.generate_node", {"request": request.model_dump(mode="json")}):
            response = self.generate_node_impl(request)
        return {"response": response}

    def _validate_constraint(self, state: AgentGraphState) -> AgentGraphState:
        response = state["response"]
        parsed = getattr(response, "parsed", None)
        errors = self.intent_validator.validate(parsed) if parsed else []
        if errors:
            raise ValueError("; ".join(errors))
        self.logger.save_node(
            graph_run_id=state["graph_run_id"],
            node_name="planning.validate_constraint",
            input_state={},
            output_state={"errors": errors},
        )
        return {}

    def _validate_tree(self, state: AgentGraphState) -> AgentGraphState:
        response = state["response"]
        errors = self.plan_validator.validate_tree(response.tree)
        if errors:
            raise ValueError("; ".join(errors))
        self.logger.save_node(
            graph_run_id=state["graph_run_id"],
            node_name="planning.critic_review",
            input_state={},
            output_state={"errors": errors},
        )
        return {}

    def _save_snapshot(self, state: AgentGraphState) -> AgentGraphState:
        response = state["response"]
        self.logger.save_node(
            graph_run_id=state["graph_run_id"],
            node_name="planning.save_snapshot",
            input_state={},
            output_state={"plan_id": getattr(response, "plan_id", None)},
        )
        return {}

