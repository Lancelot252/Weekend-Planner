from __future__ import annotations

import json
import sys
from pathlib import Path
from uuid import uuid4

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.agent import Agent
from src.config import AppConfig, MemoryConfig
from src.models import ExecuteRequest, FeedbackRequest, GenerateNodeRequest, PlanRequest, SelectOptionRequest
from tests.fakes import FakeLLMClient


REGION = "guangzhou"
DISTRICT = "tianhe"


def build_test_agent() -> Agent:
    base_dir = f"memory/test_direct_request_{uuid4().hex}"
    agent = Agent(
        AppConfig(
            memory=MemoryConfig(
                base_dir=base_dir,
                rl_policy_path=f"{base_dir}/global/rl_policy.json",
                plan_cache_path=f"{base_dir}/cache/plan_memory.sqlite",
                graph_checkpoint_path=f"{base_dir}/cache/agent_graph.sqlite",
            ),
            mock={"use_amap_routes": False},
        )
    )
    fake_llm = FakeLLMClient()
    agent.llm_client = fake_llm
    agent.fast_llm_client = fake_llm
    agent.plan_llm_client = fake_llm
    agent.pro_llm_client = fake_llm
    agent.parser.llm_client = fake_llm
    agent.planner.llm_client = fake_llm
    return agent


def main() -> int:
    agent = build_test_agent()
    user_id = "u_direct_test"

    plan = agent.plan(
        PlanRequest(
            user_id=user_id,
            raw_text="今天下午带孩子出门玩，要吃晚饭，预算中等，优先亲子活动和健康餐厅。",
            form_data={"location": "珠江新城", "party_size": 3, "start_time": "14:00"},
            region=REGION,
            district=DISTRICT,
        )
    )
    assert plan.status == "ready", plan
    assert plan.plan_id, plan
    assert plan.tree, plan
    assert plan.tree.status == "building", plan.tree

    generated = agent.generate_node(
        GenerateNodeRequest(
            user_id=user_id,
            plan_id=plan.plan_id,
            parent_node_id="n_root",
            region=REGION,
            district=DISTRICT,
        )
    )
    assert generated.status == "ready", generated
    assert generated.tree.main_node_ids, generated

    first_main_id = generated.tree.main_node_ids[0]
    selection = agent.select_option(
        SelectOptionRequest(
            user_id=user_id,
            plan_id=plan.plan_id,
            parent_node_id="n_root",
            selected_child_index=0,
            region=REGION,
            district=DISTRICT,
        )
    )
    assert selection.timeline, selection

    confirmed_steps = [step.step_id for step in selection.timeline]
    execute = agent.execute(
        ExecuteRequest(
            user_id=user_id,
            plan_id=plan.plan_id,
            candidate_id=first_main_id,
            confirmed_steps=confirmed_steps,
            region=REGION,
            district=DISTRICT,
        )
    )
    assert execute.status in {"success", "partial_success"}, execute
    assert execute.summary.success_count >= 1, execute

    reevaluate = agent.reevaluate(plan.plan_id, user_id=user_id, region=REGION, district=DISTRICT)
    assert reevaluate.status in {"ok", "needs_attention"}, reevaluate

    feedback = agent.feedback(
        FeedbackRequest(
            user_id=user_id,
            plan_id=plan.plan_id,
            selected_candidate_id=first_main_id,
            user_action="selected",
            reward_detail={"accepted_first_choice": True, "final_rating": 5},
            region=REGION,
            district=DISTRICT,
        )
    )
    assert feedback.status == "ok", feedback

    print(
        json.dumps(
            {
                "plan_status": plan.status,
                "plan_id": plan.plan_id,
                "generated_main_nodes": generated.tree.main_node_ids,
                "selected_path": selection.selected_path,
                "timeline_steps": len(selection.timeline),
                "execute_status": execute.status,
                "execute_success_count": execute.summary.success_count,
                "reevaluate_status": reevaluate.status,
                "feedback_status": feedback.status,
                "rl_reward": feedback.rl_update.reward,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
