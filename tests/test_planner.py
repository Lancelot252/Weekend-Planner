from src.config import AgentConfig
from src.models import ParsedConstraint
from src.planner import Planner
from src.tools import MockToolProvider
from tests.fakes import FakeLLMClient


class LoosePlannerLLM:
    def parse_json(self, prompt: str, system: str = "") -> dict:
        return {
            "candidates": [
                {
                    "candidate_id": "c_loose",
                    "title": "AI loose schema plan",
                    "score": 0.8,
                    "score_breakdown": {
                        "crowd_fit": 0.7,
                        "executability": 0.9,
                        "distance_transport": 8,
                        "time_flow": 0.9,
                        "surprise": 0.4,
                    },
                    "summary": "loose LLM payload",
                    "timeline": [
                        {
                            "step_id": "s_101",
                            "time": "14:00-14:30",
                            "type": "activity",
                            "title": "Activity",
                            "detail": "demo",
                            "poi_id": "a_023",
                            "risks": ["broken mojibake risk text"],
                            "alternatives": ["broken mojibake alternative text"],
                        }
                    ],
                    "actions": [{"type": "book_activity_ticket", "target": "a_023", "step_id": "s_101", "time": "14:00"}],
                    "share_message": "demo",
                }
            ]
        }


class CapturingToolProvider(MockToolProvider):
    def __init__(self):
        super().__init__()
        self.poi_kwargs = None
        self.restaurant_kwargs = None

    def search_pois(self, **kwargs) -> list[dict]:
        self.poi_kwargs = kwargs
        return super().search_pois(**kwargs)

    def search_restaurants(self, **kwargs) -> list[dict]:
        self.restaurant_kwargs = kwargs
        return super().search_restaurants(**kwargs)


class SeedPromptLLM:
    def __init__(self):
        self.payloads = []

    def parse_json(self, prompt: str, system: str = "") -> dict:
        import json

        payload = json.loads(prompt)
        self.payloads.append(payload)
        poi = payload["candidate_pois"][0]
        return {
            "main_steps": [
                {
                    "title": poi["name"],
                    "summary": "种子测试",
                    "direction_hint": "种子测试",
                    "differentiation": "种子测试",
                    "step": {
                        "time": "",
                        "type": "activity",
                        "title": poi["name"],
                        "detail": "种子测试",
                        "poi_id": poi["poi_id"],
                        "estimated_cost": 0,
                    },
                }
            ]
        }


class CapturingPromptLLM:
    def __init__(self):
        self.payloads = []

    def parse_json(self, prompt: str, system: str = "") -> dict:
        import json

        payload = json.loads(prompt)
        self.payloads.append(payload)
        return {"child_nodes": []}


def test_planner_generates_candidate_with_timeline_and_actions():
    planner = Planner(MockToolProvider(), AgentConfig(candidate_count=2), FakeLLMClient())
    constraint = ParsedConstraint(
        scene_type="family",
        party_size=3,
        members=[{"role": "self"}, {"role": "spouse"}, {"role": "child", "age": 5}],
        start_time="14:00",
        duration_hours=5,
        location="tianhe",
        max_distance_km=8,
        diet_preferences=["low fat"],
        activity_preferences=["family"],
        budget_level="medium",
    )

    plans = planner.generate(constraint, [], region="guangzhou", district="tianhe", profile={"preferences": {}})

    assert plans
    assert plans[0].timeline[0].type == "transport"
    assert any(step.type == "restaurant" for step in plans[0].timeline)
    assert any(action.type == "book_activity_ticket" for action in plans[0].actions)
    assert plans[0].title.startswith("AI")
    restaurant_steps = [step for step in plans[0].timeline if step.type == "restaurant"]
    assert restaurant_steps[0].merchant_evaluation is not None
    assert len(restaurant_steps[0].merchant_evaluation.model_dump()) >= 8


def test_planner_passes_current_constraints_to_demo_mock_search():
    tools = CapturingToolProvider()
    planner = Planner(tools, AgentConfig(candidate_count=1), FakeLLMClient())
    constraint = ParsedConstraint(
        scene_type="solo",
        party_size=1,
        start_time="14:00",
        max_distance_km=6,
            diet_preferences=["老字号"],
            activity_preferences=["历史", "室内"],
        budget_level="low",
    )

    planner.generate(constraint, [], region="guangzhou", district="yuexiu", profile={"preferences": {}})

    assert tools.poi_kwargs["activity_preferences"] == ["历史", "室内"]
    assert tools.poi_kwargs["budget_level"] == "low"
    assert tools.poi_kwargs["max_distance_km"] == 6
    assert tools.restaurant_kwargs["diet_preferences"] == ["老字号"]
    assert tools.restaurant_kwargs["scene_type"] == "solo"
    assert tools.restaurant_kwargs["start_time"] == "17:30"


def test_planner_random_seed_changes_main_chain_candidate_order():
    llm = SeedPromptLLM()
    planner = Planner(MockToolProvider(), AgentConfig(candidate_count=3), llm)
    constraint = ParsedConstraint(scene_type="family", party_size=3, start_time="14:00", duration_hours=3)

    planner.generate_main_chain_seed(
        constraint,
        [],
        region="guangzhou",
        district="tianhe",
        profile={"preferences": {}},
        randomization_context={"seed": 101, "variant_index": 101, "account_key": "acct"},
    )
    planner.generate_main_chain_seed(
        constraint,
        [],
        region="guangzhou",
        district="tianhe",
        profile={"preferences": {}},
        randomization_context={"seed": 202, "variant_index": 202, "account_key": "acct"},
    )

    first_ids = [item["poi_id"] for item in llm.payloads[0]["candidate_pois"]]
    second_ids = [item["poi_id"] for item in llm.payloads[1]["candidate_pois"]]

    assert llm.payloads[0]["generation_randomness"]["seed"] == 101
    assert first_ids != second_ids


def test_planner_normalizes_loose_llm_schema():
    planner = Planner(MockToolProvider(), AgentConfig(candidate_count=1), LoosePlannerLLM())
    constraint = ParsedConstraint(scene_type="family", party_size=3, start_time="14:00", location="tianhe")

    plans = planner.generate(constraint, [], region="guangzhou", district="tianhe", profile={"preferences": {}})

    assert plans[0].score == 80
    assert plans[0].score_breakdown.crowd_fit == 7
    assert plans[0].timeline[0].merchant_evaluation is None
    assert plans[0].timeline[0].risks[0].detail == "broken mojibake risk text"
    assert plans[0].timeline[0].alternatives[0].reason == "broken mojibake alternative text"


def test_planner_normalizes_restaurant_merchant_evaluation():
    planner = Planner(MockToolProvider(), AgentConfig(candidate_count=1), LoosePlannerLLM())
    step = planner._normalize_step_payload(
        {
            "step_id": "s_201",
            "time": "18:00-19:00",
            "type": "restaurant",
            "title": "Demo restaurant",
            "restaurant_id": "r_001",
            "merchant_evaluation": {
                "taste_quality": 0.9,
                "price_value": 80,
                "dietary_match": 0.7,
            },
        }
    )

    assert len(step["merchant_evaluation"]) >= 8
    assert step["merchant_evaluation"]["taste_quality"] == 90
    assert step["merchant_evaluation"]["price_value"] == 80
    assert step["merchant_evaluation"]["queue_reservation"] == 0


def test_planner_uses_external_activity_candidates_for_explicit_current_request():
    class FakeAmapClient:
        class Config:
            is_configured = True

        config = Config()

        def poi_search(self, **kwargs):
            assert kwargs["keywords"] == "卡丁车"
            return {
                "pois": [
                    {
                        "id": "B0BOARDGAME",
                        "name": "极速卡丁车馆",
                        "type": "体育休闲服务;休闲场所;游乐场",
                        "address": "天河南一路94号",
                        "location": "113.325869,23.130770",
                        "business_area": "天河路片区",
                        "biz_ext": {"open_time": "12:00-23:30", "rating": "4.4", "cost": "43.00"},
                    }
                ]
            }

    tools = MockToolProvider(amap_client=FakeAmapClient())
    llm = CapturingPromptLLM()
    planner = Planner(tools, AgentConfig(candidate_count=3), llm)
    constraint = ParsedConstraint(
        scene_type="friends",
        party_size=4,
        start_time="15:00",
        activity_preferences=["卡丁车"],
        field_sources={"activity_preferences": "raw_text"},
    )

    planner.generate_child_nodes(
        constraint,
        parent={"node_id": "n_001", "step": {"type": "activity"}},
        history=[],
        region="guangzhou",
        district="baiyun",
        profile={"preferences": {}},
    )

    candidate_pois = llm.payloads[0]["candidate_pois"]
    assert candidate_pois[0]["poi_id"] == "amap_B0BOARDGAME"
    assert candidate_pois[0]["name"] == "极速卡丁车馆"
    assert planner.last_resource_diagnostics["external_poi_search"]["triggered"] is True


def test_planner_uses_local_common_activity_candidates_without_external_search():
    class FailingAmapClient:
        class Config:
            is_configured = True

        config = Config()

        def poi_search(self, **kwargs):
            raise AssertionError(f"local KTV coverage should avoid external search: {kwargs}")

    tools = MockToolProvider(amap_client=FailingAmapClient())
    planner = Planner(tools, AgentConfig(candidate_count=3), CapturingPromptLLM())
    constraint = ParsedConstraint(
        scene_type="friends",
        party_size=4,
        start_time="20:00",
        activity_preferences=["KTV"],
        field_sources={"activity_preferences": "raw_text"},
    )

    pois = planner.explicit_activity_candidates(
        constraint,
        region="guangzhou",
        district="tianhe",
    )

    assert pois
    assert "KTV" in str(pois[:3])
    assert planner.last_resource_diagnostics["external_poi_search"]["triggered"] is False


def test_planner_external_activity_search_is_bounded_and_deduplicated():
    class CountingAmapClient:
        class Config:
            is_configured = True

        config = Config()

        def __init__(self):
            self.calls = []

        def poi_search(self, **kwargs):
            self.calls.append(kwargs)
            return {"pois": []}

    amap_client = CountingAmapClient()
    tools = MockToolProvider(amap_client=amap_client)
    planner = Planner(tools, AgentConfig(candidate_count=3), CapturingPromptLLM())
    constraint = ParsedConstraint(
        scene_type="friends",
        party_size=4,
        start_time="15:00",
        activity_preferences=["卡丁车", "卡丁车", "飞盘", "皮划艇"],
        field_sources={"activity_preferences": "raw_text"},
    )

    pois = planner.explicit_activity_candidates(
        constraint,
        region="guangzhou",
        district="baiyun",
    )

    assert pois == []
    assert [call["keywords"] for call in amap_client.calls] == ["卡丁车"]
    diagnostics = planner.last_resource_diagnostics["external_poi_search"]
    assert diagnostics["triggered"] is True
    assert diagnostics["skipped_external_terms"] == ["飞盘", "皮划艇"]


def test_main_chain_prompt_carries_personalization_context_and_history():
    llm = SeedPromptLLM()
    planner = Planner(MockToolProvider(), AgentConfig(candidate_count=3), llm)
    constraint = ParsedConstraint(
        scene_type="solo",
        party_size=1,
        start_time="14:00",
        duration_hours=4,
        activity_preferences=[],
        field_sources={"activity_preferences": "default"},
    )
    profile = {
        "preferences": {"activity": ["阅读", "安静室内"], "dietary": ["低脂"], "cuisine": ["日料"]},
        "personality": {"planning_style": "安静低打扰", "distance": 82, "surprise": 35, "queue": 18},
        "behavior_profile": {
            "matching_hint": "优先安静座位宽松的节点；严格控制距离和排队",
            "axes": [
                {"key": "social_energy", "value": 15},
                {"key": "novelty_seeking", "value": 25},
                {"key": "mobility_flex", "value": 15},
                {"key": "friction_tolerance", "value": 12},
            ],
        },
    }
    history = [{"text": "上次反馈：喜欢安静、座位宽松、可以独处一小时以上。"}]

    planner.generate_main_chain_seed(
        constraint,
        history=history,
        region="guangzhou",
        district="haizhu",
        profile=profile,
    )

    payload = llm.payloads[0]
    context = payload["personalization_context"]
    assert payload["profile_hint"]["personality"]["planning_style"] == "安静低打扰"
    assert context["quiet"] is True
    assert context["low_queue"] is True
    assert "安静" in context["positive_terms"]
    assert payload["recent_history"][0]["text"].startswith("上次反馈")
