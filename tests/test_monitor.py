# 测试重评估：验证方案创建后可被 Monitor 重评估
from uuid import uuid4

from src.agent import Agent
from src.config import AppConfig, MemoryConfig
from src.models import PlanRequest
from src.monitor import Monitor
from src.memory import Memory
from src.tools import MockToolProvider
from tests.fakes import FakeLLMClient

# 创建方案后立即重评估，确认返回有效 timeline 和状态
def test_monitor_reevaluates_saved_plan():
    agent = Agent(AppConfig(memory=MemoryConfig(base_dir=f"memory/test_{uuid4().hex}")))
    agent.llm_client = FakeLLMClient()
    agent.parser.llm_client = agent.llm_client
    agent.planner.llm_client = agent.llm_client
    plan = agent.plan(
        PlanRequest(
            user_id="u_test",
            raw_text="今天下午和老婆孩子出去玩，孩子5岁，老婆在减脂",
            form_data={"location": "珠江新城", "party_size": 3, "activity_preferences": ["亲子", "室内"]},
        )
    )

    result = agent.reevaluate(plan.plan_id, user_id="u_test")

    assert result.status == "needs_attention"
    assert result.timeline
    assert any(item.step_id for item in result.timeline)


class StringSuggestionLLMClient:
    def parse_json(self, prompt: str, system: str = "") -> dict:
        return {
            "plan_id": "p_test",
            "status": "needs_attention",
            "last_evaluated_at": "2026-04-30T00:00:00+00:00",
            "timeline": [
                {
                    "step_id": "s_102",
                    "risk_level": "medium",
                    "risk_detail": "活动安排可能超预算",
                    "suggested_alternative": "仅逛街不做付费项目",
                },
                {
                    "step_id": "s_104",
                    "risk_level": "high",
                    "risk_detail": "餐厅排队时间过长",
                    "suggested_alternative": "提前沟通微辣并预约",
                },
            ],
            "suggested_alternatives": [
                "建议提前预约川味观避免等位",
                "提前与餐厅沟通调整辣度",
            ],
        }


def test_monitor_normalizes_string_suggestions():
    memory = Memory(base_dir=f"memory/test_{uuid4().hex}", region="guangzhou", district="tianhe", user_id="u_test")
    fake_plan = {
        "plan_id": "p_test",
        "recommended_index": 0,
        "candidates": [
            {
                "candidate_id": "c_001",
                "title": "测试方案",
                "timeline": [
                    {"step_id": "s_102", "title": "商场活动", "type": "activity", "poi_id": "a_001", "time": "14:00-16:00"},
                    {"step_id": "s_104", "title": "川味观", "type": "restaurant", "restaurant_id": "r_001", "time": "17:30-19:00"},
                ],
            }
        ],
        "parsed": {"party_size": 3},
    }
    memory.save_plan_snapshot("p_test", fake_plan)

    monitor = Monitor(MockToolProvider(), memory, StringSuggestionLLMClient())
    result = monitor.evaluate("p_test")

    assert result.status == "needs_attention"
    assert result.timeline[0].suggested_alternative is not None
    assert result.timeline[0].suggested_alternative["title"] == "商场活动"
    assert result.timeline[0].suggested_alternative["reason"] == "仅逛街不做付费项目"
    assert result.timeline[0].suggested_alternative["poi_id"] == "a_001"
    assert result.timeline[1].suggested_alternative["title"] == "川味观"
    assert result.timeline[1].suggested_alternative["restaurant_id"] == "r_001"
    assert all(isinstance(item, dict) for item in result.suggested_alternatives)
    assert result.suggested_alternatives[0]["reason"] == "建议提前预约川味观避免等位"
