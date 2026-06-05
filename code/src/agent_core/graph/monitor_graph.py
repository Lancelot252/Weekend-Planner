from __future__ import annotations

from typing import Callable

from langgraph.graph import END, START, StateGraph

from ...models import ReevaluationResult
from ..graph.checkpoints import GraphRunLogger
from ..graph.state import AgentGraphState
from ..observability.metrics import node_span


class MonitorGraphRunner:
    def __init__(self, logger: GraphRunLogger, reevaluate_impl: Callable[..., ReevaluationResult]):
        self.logger = logger
        self.reevaluate_impl = reevaluate_impl
        self.graph = self._compile_graph()

    def invoke(self, plan_id: str, user_id: str | None, region: str | None, district: str | None) -> ReevaluationResult:
        graph_run_id = self.logger.new_run_id()
        state = self.graph.invoke(
            {
                "graph_run_id": graph_run_id,
                "command": "reevaluate",
                "request": {
                    "plan_id": plan_id,
                    "user_id": user_id,
                    "region": region,
                    "district": district,
                },
            },
            config={"configurable": {"thread_id": f"monitor:{plan_id}:{graph_run_id}"}},
        )
        return state["response"]

    def _compile_graph(self):
        graph = StateGraph(AgentGraphState)
        graph.add_node("check_weather_and_availability", self._reevaluate)
        graph.add_node("save_reevaluation_result", self._save_result)
        graph.add_edge(START, "check_weather_and_availability")
        graph.add_edge("check_weather_and_availability", "save_reevaluation_result")
        graph.add_edge("save_reevaluation_result", END)
        return graph.compile()

    def _reevaluate(self, state: AgentGraphState) -> AgentGraphState:
        request = state["request"]
        with node_span(self.logger, state["graph_run_id"], "monitor.detect_risk", request):
            response = self.reevaluate_impl(
                request["plan_id"],
                user_id=request.get("user_id"),
                region=request.get("region"),
                district=request.get("district"),
            )
        return {"response": response}

    def _save_result(self, state: AgentGraphState) -> AgentGraphState:
        response = state["response"]
        self.logger.save_node(
            graph_run_id=state["graph_run_id"],
            node_name="monitor.save_reevaluation_result",
            input_state={"plan_id": response.plan_id},
            output_state=response.model_dump(mode="json"),
        )
        return {}
