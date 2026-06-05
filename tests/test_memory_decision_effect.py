from uuid import uuid4
import json

from src.agent import Agent
from src.config import AppConfig, MemoryConfig
from src.demo_fake_llm import DemoFakeLLMClient
from src.models import GenerateNodeRequest, MemoryUpdateRequest, PlanRequest


class MemoryAwareDecisionLLM(DemoFakeLLMClient):
    def _parse_constraints(self, prompt: str) -> dict:
        return {
            "scene_type": "solo",
            "party_size": 1,
            "members": [{"role": "self"}],
            "start_time": "14:00",
            "duration_hours": 3,
            "location": "番禺区",
            "max_distance_km": 8,
            "diet_preferences": [],
            "activity_preferences": [],
            "budget_level": "medium",
            "special_requests": [],
            "excluded_meal_slots": ["dinner", "lunch"],
        }

    def _main_chain_seed_result(self, prompt: str) -> dict:
        payload = json.loads(prompt)
        memory_text = json.dumps(
            {
                "personalization_context": payload.get("personalization_context") or {},
                "profile_hint": payload.get("profile_hint") or {},
                "recent_history": payload.get("recent_history") or [],
            },
            ensure_ascii=False,
        )
        if "咖啡" in memory_text or "阅读" in memory_text or "上次反馈" in memory_text:
            return {
                "main_steps": [
                    self._step_payload(
                        "西西弗书店&矢量咖啡(广州K11 Select店)",
                        "activity",
                        poi_id="a_amap_B0L3LLR14C",
                    )
                ]
            }
        return {
            "main_steps": [
                self._step_payload(
                    "广东省博物馆",
                    "activity",
                    poi_id="a_001",
                )
            ]
        }


def make_agent() -> Agent:
    agent = Agent(AppConfig(memory=MemoryConfig(base_dir=f"memory/test_{uuid4().hex}"), mock={"use_amap_routes": False}))
    llm = MemoryAwareDecisionLLM()
    agent.llm_client = llm
    agent.parser.llm_client = llm
    agent.planner.llm_client = llm
    return agent


def generate_first_decision(agent: Agent, user_id: str) -> tuple[str, list[str], str]:
    plan = agent.plan(
        PlanRequest(
            user_id=user_id,
            raw_text="想一个人放松半天，不安排正餐",
            form_data={"start_time": "14:00", "duration_hours": 3, "party_size": 1},
            region="guangzhou",
            district="panyu",
        )
    )
    generated = None
    for _ in range(4):
        generated = agent.generate_node(
            GenerateNodeRequest(
                user_id=user_id,
                plan_id=plan.plan_id,
                parent_node_id="n_root",
                region="guangzhou",
                district="panyu",
            )
        )
        if generated.tree.status == "ready":
            break
    status = agent.tree_status(plan.plan_id, user_id=user_id, region="guangzhou", district="panyu")
    titles = [step.title for step in status.timeline if step.type == "activity"]
    return (generated.tree.status if generated else "unknown"), titles, plan.parsed.raw_text


def test_account_memory_changes_real_agent_planning_decision():
    baseline_agent = make_agent()
    baseline_status, baseline_titles, _ = generate_first_decision(baseline_agent, "u_memory_decision_base")

    memory_agent = make_agent()
    memory_agent.update_memory_preferences(
        MemoryUpdateRequest(
            user_id="u_memory_decision_profiled",
            region="guangzhou",
            district="all",
            preferences={"food": ["拉面"], "activity": ["咖啡", "阅读", "安静"]},
        )
    )
    profile = memory_agent.update_memory_style(
        MemoryUpdateRequest(
            user_id="u_memory_decision_profiled",
            region="guangzhou",
            district="all",
            style={"distance": 20, "surprise": 25, "queue": 8},
        )
    )
    memory_id = (profile.get("history") or [{"id": "history-0"}])[0]["id"]
    memory_agent.update_memory_history(
        MemoryUpdateRequest(
            user_id="u_memory_decision_profiled",
            region="guangzhou",
            district="all",
            history_id=memory_id,
            text="上次反馈：喜欢安静咖啡和书店阅读，不喜欢排队和太吵。",
        )
    )

    memory_status, memory_titles, _ = generate_first_decision(memory_agent, "u_memory_decision_profiled")

    assert baseline_status in {"building", "ready"}
    assert memory_status in {"building", "ready"}
    assert any("博物馆" in title for title in baseline_titles)
    assert not any("咖啡" in title for title in baseline_titles)
    assert any("咖啡" in title or "书店" in title for title in memory_titles)
    assert baseline_titles != memory_titles
