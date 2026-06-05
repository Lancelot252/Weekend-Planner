from uuid import uuid4

from src.agent import Agent
from src.config import AgentConfig, AppConfig, MemoryConfig, MockConfig
from src.demo_fake_llm import DemoFakeLLMClient
from src.models import ExecuteRequest, GenerateNodeRequest, PlanRequest


def make_agent() -> Agent:
    agent = Agent(
        AppConfig(
            agent=AgentConfig(use_langgraph=True, require_execution_confirmation=True),
            memory=MemoryConfig(base_dir=f"memory/test_{uuid4().hex}", graph_checkpoint_path=f"memory/test_graph_{uuid4().hex}.sqlite"),
            mock=MockConfig(use_amap_routes=False),
        )
    )
    fake = DemoFakeLLMClient()
    agent.llm_client = fake
    agent.fast_llm_client = fake
    agent.plan_llm_client = fake
    agent.pro_llm_client = fake
    agent.parser.llm_client = fake
    agent.planner.llm_client = fake
    return agent


def test_langgraph_plan_and_node_runner_preserve_contract():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_graph",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    generated = agent.generate_node(
        GenerateNodeRequest(
            user_id="u_graph",
            plan_id=response.plan_id,
            parent_node_id="n_root",
            region="guangzhou",
            district="tianhe",
        )
    )

    assert response.tree.status == "building"
    assert generated.tree.main_node_ids == ["n_001"]
    assert generated.tree.nodes["n_001"].children_ids == []


def test_execution_graph_requires_confirmation_before_mutating_tools():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_exec_graph",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    agent.generate_node(
        GenerateNodeRequest(
            user_id="u_exec_graph",
            plan_id=response.plan_id,
            parent_node_id="n_root",
            region="guangzhou",
            district="tianhe",
        )
    )
    status = agent.tree_status(response.plan_id, user_id="u_exec_graph", region="guangzhou", district="tianhe")

    result = agent.execute(
        ExecuteRequest(
            user_id="u_exec_graph",
            plan_id=response.plan_id,
            confirmed_steps=[],
            region="guangzhou",
            district="tianhe",
        )
    )

    assert status.timeline
    if result.pending_actions:
        assert result.status == "requires_confirmation"
    else:
        assert result.status == "success"
        assert result.unsupported_actions


def test_execution_graph_reuses_successful_idempotency_key():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_exec_idem",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    agent.generate_node(
        GenerateNodeRequest(
            user_id="u_exec_idem",
            plan_id=response.plan_id,
            parent_node_id="n_root",
            region="guangzhou",
            district="tianhe",
        )
    )
    timeline = agent.tree_status(response.plan_id, user_id="u_exec_idem", region="guangzhou", district="tianhe").timeline
    confirmed = [timeline[0].step_id]

    first = agent.execute(
        ExecuteRequest(user_id="u_exec_idem", plan_id=response.plan_id, confirmed_steps=confirmed, region="guangzhou", district="tianhe")
    )
    second = agent.execute(
        ExecuteRequest(user_id="u_exec_idem", plan_id=response.plan_id, confirmed_steps=confirmed, region="guangzhou", district="tianhe")
    )

    assert first.status == "success"
    assert second.status == "success"
    assert first.results[0].model_dump(mode="json") == second.results[0].model_dump(mode="json")


def test_execution_status_reads_latest_execution_event_without_running_tools():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_exec_status",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    agent.generate_node(
        GenerateNodeRequest(
            user_id="u_exec_status",
            plan_id=response.plan_id,
            parent_node_id="n_root",
            region="guangzhou",
            district="tianhe",
        )
    )
    timeline = agent.tree_status(response.plan_id, user_id="u_exec_status", region="guangzhou", district="tianhe").timeline
    status = agent.execution_status(response.plan_id, user_id="u_exec_status", region="guangzhou", district="tianhe")

    assert status["status"] == "not_started"
    assert status["result"] is None
    assert status["timeline"]

    executed = agent.execute(
        ExecuteRequest(
            user_id="u_exec_status",
            plan_id=response.plan_id,
            confirmed_steps=[timeline[0].step_id],
            region="guangzhou",
            district="tianhe",
        )
    )
    status = agent.execution_status(response.plan_id, user_id="u_exec_status", region="guangzhou", district="tianhe")

    assert status["status"] == executed.status
    assert status["result"]["results"][0]["step_id"] == timeline[0].step_id


def test_execution_graph_runs_local_restaurant_and_activity_actions_without_unsupported_placeholder():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_exec_unsupported",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    for _ in range(5):
        generated = agent.generate_node(
            GenerateNodeRequest(
                user_id="u_exec_unsupported",
                plan_id=response.plan_id,
                parent_node_id="n_root",
                region="guangzhou",
                district="tianhe",
            )
        )
        if generated.tree.status == "ready":
            break
    timeline = agent.tree_status(response.plan_id, user_id="u_exec_unsupported", region="guangzhou", district="tianhe").timeline
    confirmed = [step.step_id for step in timeline if step.step_id]

    result = agent.execute(
        ExecuteRequest(
            user_id="u_exec_unsupported",
            plan_id=response.plan_id,
            confirmed_steps=confirmed,
            region="guangzhou",
            district="tianhe",
        )
    )

    assert result.results
    assert any(item.action == "reserve_restaurant" for item in result.results)
    assert any(item.action == "book_activity_ticket" for item in result.results)
    assert all(item.action in {"book_ride", "self_transport", "external_navigation", "reserve_restaurant", "book_activity_ticket"} for item in result.results)
    assert result.summary.success_count + result.summary.failed_count + result.summary.pending_count == len(result.results)
    assert result.unsupported_actions == []


def test_execution_graph_keeps_recoverable_failures_as_decisions():
    agent = make_agent()
    plan_id = f"p_exec_decision_{uuid4().hex}"
    memory = agent._memory("guangzhou", "tianhe", "u_exec_decision")
    snapshot = {
        "plan_id": plan_id,
        "parsed": {"party_size": 2, "weather_context": {"risk_level": "high", "current": {"condition": "台风暴雨红色预警"}}},
        "timeline": [
            {
                "step_id": "t_001",
                "type": "transport",
                "time": "18:00-18:20",
                "title": "前往广州酒家",
                "transport_from_parent": {
                    "origin_name": "广东省博物馆",
                    "destination_name": "广州酒家·粤宴花城",
                    "recommended_mode": "taxi",
                    "options": [
                        {"mode": "taxi", "duration_minutes": 20, "distance_km": 4.5, "is_recommended": True},
                        {"mode": "metro", "duration_minutes": 28, "distance_km": 4.5, "is_recommended": False},
                    ],
                },
            },
        ],
    }
    memory.save_plan_snapshot(plan_id, snapshot)

    first = agent.execute(
        ExecuteRequest(user_id="u_exec_decision", plan_id=plan_id, confirmed_steps=["t_001"], region="guangzhou", district="tianhe")
    )
    second = agent.execute(
        ExecuteRequest(
            user_id="u_exec_decision",
            plan_id=plan_id,
            confirmed_steps=["t_001"],
            execution_decisions={"t_001": "switch_metro"},
            region="guangzhou",
            district="tianhe",
        )
    )

    assert first.status == "requires_decision"
    assert first.summary.failed_count == 0
    assert first.decision_required[0].step_id == "t_001"
    assert second.status == "success"
    assert second.results[0].action == "self_transport"
    assert second.results[0].result["mode"] == "metro"
