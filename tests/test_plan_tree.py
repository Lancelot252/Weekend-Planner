from copy import deepcopy
from uuid import uuid4

import pytest

from src.agent import Agent, NodeNotReadyError, RuntimeClarificationRequired
from src.config import AppConfig, MemoryConfig
from src.demo_fake_llm import DemoFakeLLMClient
from src.llm import LLMRequestError
from src.models import BehaviorAxisScore, BehaviorTypeProfile, GenerateNodeRequest, ParsedConstraint, PlanRequest, PlanStep, PlanTree, SelectOptionRequest, TreeNode


def make_agent() -> Agent:
    agent = Agent(AppConfig(memory=MemoryConfig(base_dir=f"memory/test_{uuid4().hex}"), mock={"use_amap_routes": False}))
    fake_llm = DemoFakeLLMClient()
    agent.llm_client = fake_llm
    agent.parser.llm_client = fake_llm
    agent.planner.llm_client = fake_llm
    return agent


def test_linearized_timeline_canonicalizes_local_amap_resource_ids():
    agent = make_agent()
    step = PlanStep(
        step_id="s_001",
        node_id="n_001",
        time="",
        type="activity",
        title="唐宁书店（四海城店）",
        detail="书店阅读",
        poi_id="amap_B0GRY5UQGF",
    )

    updated = agent._step_with_time(step, "n_001", "14:00", [], 60)

    assert updated.poi_id == "a_amap_B0GRY5UQGF"


class SingleHaizhuMealLLM(DemoFakeLLMClient):
    def parse_json(self, prompt: str, system: str = "") -> dict:
        if "Generate one ordered main itinerary chain" in prompt or "main_steps" in prompt:
            return {
                "main_steps": [
                    {
                        "title": "点都德江南西晚餐",
                        "summary": "先在海珠安排晚餐。",
                        "direction_hint": "先吃饭",
                        "differentiation": "只覆盖餐食，故意漏掉后续逛街要求",
                        "step": {
                            "time": "18:00-19:10",
                            "type": "meal",
                            "title": "点都德江南西晚餐",
                            "detail": "海珠江南西片区晚餐。",
                            "restaurant_id": "r_hz_008",
                            "meal_slot": "dinner",
                            "is_main_meal": True,
                            "estimated_cost": 220,
                        },
                    }
                ]
            }
        return super().parse_json(prompt, system)


class NonMainMealHaizhuLLM(DemoFakeLLMClient):
    def parse_json(self, prompt: str, system: str = "") -> dict:
        if "Generate one ordered main itinerary chain" in prompt or "main_steps" in prompt:
            return {
                "main_steps": [
                    {
                        "title": "便捷简餐晚餐",
                        "summary": "LLM 错把简餐/小吃资源标成晚餐正餐。",
                        "direction_hint": "错误正餐",
                        "differentiation": "用于回归非正餐资源修复",
                        "step": {
                            "time": "18:00-19:00",
                            "type": "meal",
                            "title": "便捷简餐晚餐",
                            "detail": "简餐/小吃不应作为晚餐正餐。",
                            "restaurant_id": "r_hz_015",
                            "category": "简餐/小吃",
                            "meal_slot": "dinner",
                            "is_main_meal": True,
                            "estimated_cost": 100,
                        },
                    },
                    {
                        "title": "海珠万达逛街",
                        "summary": "饭后安排购物。",
                        "direction_hint": "购物",
                        "differentiation": "覆盖用户逛街要求",
                        "step": {
                            "time": "19:10-20:40",
                            "type": "activity",
                            "title": "海珠万达广场",
                            "detail": "晚餐后逛街。",
                            "poi_id": "a_hz_021",
                            "estimated_cost": 0,
                        },
                    },
                ]
            }
        return super().parse_json(prompt, system)


class InvalidMainSeedLLM(DemoFakeLLMClient):
    def parse_json(self, prompt: str, system: str = "") -> dict:
        if "Generate one ordered main itinerary chain" in prompt or "main_steps" in prompt:
            raise LLMRequestError("LLM response content was not valid JSON after 2 attempts.")
        return super().parse_json(prompt, system)


def assert_timeline_is_continuous(timeline):
    previous_end = None
    for step in timeline:
        if previous_end is not None:
            assert step.time.split("-", 1)[0] == previous_end
        previous_end = step.time.split("-", 1)[1]


def test_external_resource_merge_normalizes_missing_search_schema_fields():
    agent = make_agent()
    resources = [
        {
            "resource_id": "amap_legacy_poi",
            "resource_type": "poi",
            "external_resource_id": "B0LEGACYPOI",
            "region": "guangzhou",
            "district": "panyu",
            "name": "番禺外部活动",
            "category": "科教文化服务;图书馆",
            "address": "番禺测试路",
            "location": "113.384000,22.937000",
            "source": "amap_around_v1",
        },
        {
            "resource_id": "amap_legacy_restaurant",
            "resource_type": "restaurant",
            "external_resource_id": "B0LEGACYREST",
            "region": "guangzhou",
            "district": "panyu",
            "name": "番禺外部餐厅",
            "category": "餐饮服务;中餐厅",
            "address": "番禺测试路",
            "location": "113.385000,22.938000",
            "source": "amap_around_v1",
        },
    ]

    agent._merge_external_resources(resources)

    poi = next(item for item in agent.tools.store.pois if item.get("poi_id") == "amap_legacy_poi")
    restaurant = next(item for item in agent.tools.store.restaurants if item.get("restaurant_id") == "amap_legacy_restaurant")
    pois = agent.tools.search_pois(region="guangzhou", district="panyu", suitable_for="friends")
    restaurants = agent.tools.search_restaurants(
        region="guangzhou",
        district="panyu",
        party_size=2,
        child_friendly_required=True,
        scene_type="family",
    )

    assert set(poi["suitable_for"]) >= {"family", "friends", "solo", "couple"}
    assert poi["tags"] == []
    assert poi["alias"] == ["番禺外部活动"]
    assert poi["geo"]["amap_location"] == "113.384000,22.937000"
    assert restaurant["child_friendly"] is False
    assert restaurant["max_party_size"] >= 2
    assert restaurant["meal_slots"]
    assert isinstance(pois, list)
    assert isinstance(restaurants, list)


def test_city_history_walk_prompt_drops_unneeded_late_lunch_from_main_seed():
    agent = make_agent()
    parsed = ParsedConstraint(
        raw_text="想走一条有城市感和历史感的路线，可以多走路，顺便吃饭",
        field_sources={"activity_preferences": "raw_text"},
        location="海珠",
        start_time="14:00",
        duration_hours=6,
        activity_preferences=["citywalk", "历史"],
        special_requests=["步行优先"],
        requested_meal_slots=["dinner"],
    )
    bad_seed = [
        {
            "title": "北京路步行街",
            "summary": "老城历史商业街。",
            "step": {
                "time": "14:00-16:00",
                "type": "activity",
                "title": "北京路步行街",
                "detail": "老城、步行街与历史商业街。",
                "poi_id": "a_006",
                "estimated_cost": 0,
            },
        },
        {
            "title": "点都德晚餐",
            "summary": "晚餐正餐。",
            "step": {
                "time": "18:00-19:30",
                "type": "meal",
                "title": "点都德晚餐",
                "detail": "晚餐正餐。",
                "restaurant_id": "r_hz_008",
                "meal_slot": "dinner",
                "is_main_meal": True,
                "estimated_cost": 100,
            },
        },
        {
            "title": "朱仔记午餐",
            "summary": "错误追加的午餐。",
            "step": {
                "time": "21:42-23:12",
                "type": "meal",
                "title": "朱仔记午餐",
                "detail": "不应在夜间保留午餐。",
                "restaurant_id": "r_hz_005",
                "meal_slot": "lunch",
                "is_main_meal": True,
                "estimated_cost": 100,
            },
        },
    ]

    repaired = agent._validate_main_chain_seed(bad_seed, parsed, "guangzhou", "all")

    assert [agent._step_meal_slot(item) for item in repaired].count("dinner") == 1
    assert "lunch" not in [agent._step_meal_slot(item) for item in repaired]
    assert any(agent._payload_matches_terms(item, ("citywalk", "历史")) for item in repaired)


class FakeBoardGameAmapClient:
    class Config:
        is_configured = True

    config = Config()

    def poi_search(self, **kwargs):
        assert kwargs["keywords"] in {"桌游", "互动体验"}
        return {
            "pois": [
                {
                    "id": "B0BOARDGAME",
                    "name": "闪游堂·主机·桌游",
                    "type": "体育休闲服务;休闲场所;游乐场",
                    "address": "天河南一路94号",
                    "location": "113.325869,23.130770",
                    "business_area": "天河路片区",
                    "biz_ext": {"open_time": "12:00-23:30", "rating": "4.4", "cost": "43.00"},
                }
            ]
        }


class MissingBusinessInfoAmapClient(FakeBoardGameAmapClient):
    def poi_search(self, **kwargs):
        return {
            "pois": [
                {
                    "id": "B0NOOPEN",
                    "name": "未知桌游馆",
                    "type": "体育休闲服务;休闲场所;游乐场",
                    "address": "天河南一路",
                    "location": "113.325869,23.130770",
                    "business_area": "天河路片区",
                    "biz_ext": {"rating": "4.4"},
                }
            ]
        }


class FakeExternalRestaurantAmapClient:
    class Config:
        is_configured = True

    config = Config()

    def __init__(self):
        self.calls = []

    def poi_search(self, **kwargs):
        self.calls.append(("poi_search", kwargs))
        assert kwargs["keywords"] == "秘鲁菜"
        return {
            "pois": [
                {
                    "id": "B0PERU001",
                    "name": "安第斯秘鲁餐厅",
                    "type": "餐饮服务;外国餐厅;拉美风味",
                    "address": "天河路测试街 88 号",
                    "location": "113.321900,23.132800",
                    "business_area": "体育西",
                    "opentime_week": "11:30-22:00",
                    "tel": "020-88886666",
                    "biz_ext": {"rating": "4.7", "cost": "168.00"},
                }
            ]
        }

    def poi_around(self, **kwargs):
        self.calls.append(("poi_around", kwargs))
        return {"pois": []}


class NearbyExternalAmapClient:
    class Config:
        is_configured = True

    config = Config()

    def __init__(self):
        self.calls = []

    def poi_search(self, **kwargs):
        self.calls.append(("poi_search", kwargs))
        return {"pois": []}

    def poi_around(self, **kwargs):
        self.calls.append(("poi_around", kwargs))
        return {
            "pois": [
                {
                    "id": "B0EXT001",
                    "name": "番禺城市书房",
                    "type": "科教文化服务;图书馆;图书馆",
                    "address": "番禺天河城附近",
                    "location": "113.318900,23.003120",
                    "distance": "420",
                    "business_area": "番禺天河城",
                    "opentime_week": "10:00-22:00",
                    "biz_ext": {"rating": "4.6", "cost": "35"},
                },
                {
                    "id": "B0EXT002",
                    "name": "番禺轻展空间",
                    "type": "科教文化服务;展览馆;展览馆",
                    "address": "番禺万博附近",
                    "location": "113.319200,23.004000",
                    "distance": "650",
                    "business_area": "万博",
                    "opentime_week": "10:00-21:30",
                    "biz_ext": {"rating": "4.5", "cost": "30"},
                },
            ]
        }


class ExternalDetailAmapClient(NearbyExternalAmapClient):
    def __init__(self, detail_payload: dict):
        super().__init__()
        self.detail_payload = detail_payload

    def poi_detail(self, **kwargs):
        self.calls.append(("poi_detail", kwargs))
        return self.detail_payload


def test_missing_meal_step_uses_public_copy_not_internal_repair_text():
    agent = make_agent()
    parsed = ParsedConstraint(raw_text="下午出门顺便吃饭", start_time="14:00", duration_hours=5, requested_meal_slots=["dinner"])

    repaired = agent._insert_missing_meal_step([], "dinner", parsed, "guangzhou", "tianhe")
    serialized = str(repaired)

    assert "按时间窗补入一次正餐节点" not in serialized
    assert "补入必需正餐节点" not in serialized
    assert "晚餐" in repaired[0]["summary"]
    assert repaired[0]["differentiation"] == "补充用餐安排"


def test_explicit_food_request_inserts_matching_meal_when_seed_omits_it():
    agent = make_agent()
    parsed = ParsedConstraint(
        raw_text="出门随便逛逛，想吃拉面了",
        start_time="14:00",
        duration_hours=4,
        party_size=1,
        scene_type="solo",
        activity_preferences=["购物"],
        diet_preferences=["拉面"],
        requested_meal_slots=["dinner"],
        field_sources={"diet_preferences": "raw_text", "requested_meal_slots": "raw_text"},
    )
    seed = [
        {
            "title": "天河城随便逛逛",
            "summary": "覆盖用户随便逛逛的部分，但故意漏掉餐食。",
            "step": {
                "time": "14:00-16:00",
                "type": "activity",
                "title": "天河城",
                "detail": "轻松逛街。",
                "poi_id": "a_003",
                "estimated_cost": 0,
            },
        }
    ]

    repaired = agent._validate_main_chain_seed(seed, parsed, "guangzhou", "tianhe")
    meal_payloads = [
        item
        for item in repaired
        if agent._normalize_step_type((item.get("step") or item).get("type")) == "meal"
    ]
    serialized_meals = str(meal_payloads)

    assert meal_payloads
    assert "拉面" in serialized_meals
    assert "广州酒家" not in serialized_meals


def test_invalid_main_seed_json_falls_back_to_explicit_ramen_and_cafe_chain():
    agent = make_agent()
    agent.planner.llm_client = InvalidMainSeedLLM()
    plan = agent.plan(
        PlanRequest(
            user_id="u_ramen_cafe",
            raw_text="想吃日式拉面，再找个咖啡馆坐坐",
            form_data={
                "location": "万博",
                "start_time": "14:41",
                "duration_hours": 5,
                "party_size": 1,
            },
            region="guangzhou",
            district="panyu",
        )
    )

    response = None
    for retry_attempt in range(5):
        response = agent.generate_node(
            GenerateNodeRequest(
                user_id="u_ramen_cafe",
                plan_id=plan.plan_id,
                parent_node_id="n_root",
                region="guangzhou",
                district="panyu",
                retry_attempt=retry_attempt,
            )
        )
        if response.tree.status == "ready":
            break

    assert response is not None
    timeline_text = "\n".join(f"{step.title} {step.detail}" for step in agent.tree_status(plan.plan_id, user_id="u_ramen_cafe", region="guangzhou", district="panyu").timeline)
    assert response.tree.status == "ready"
    assert "拉面" in timeline_text
    assert "咖啡" in timeline_text
    assert all(metric.status != "failed" for metric in response.generation_metrics)


def test_explicit_activity_request_inserts_matching_activity_when_seed_omits_it():
    agent = make_agent()
    parsed = ParsedConstraint(
        raw_text="朋友聚会想玩桌游，别只安排普通商场",
        start_time="14:00",
        duration_hours=4,
        party_size=4,
        scene_type="friends",
        activity_preferences=["桌游"],
        field_sources={"activity_preferences": "raw_text"},
    )
    seed = [
        {
            "title": "正佳广场随便逛逛",
            "summary": "普通商场逛街，故意没有桌游。",
            "step": {
                "time": "14:00-16:00",
                "type": "activity",
                "title": "正佳广场",
                "detail": "普通商场。",
                "poi_id": "a_003",
                "estimated_cost": 0,
            },
        }
    ]

    repaired = agent._validate_main_chain_seed(seed, parsed, "guangzhou", "tianhe")
    serialized = str(repaired)

    assert "桌游" in serialized
    assert "a_curated_boardgame_tianhe" in serialized


@pytest.mark.parametrize(
    ("preference", "expected"),
    [
        ("拉面", "拉面"),
        ("日料", "日料"),
        ("火锅", "火锅"),
        ("小面", "小面"),
        ("烤肉", "烤肉"),
    ],
)
def test_first_restaurant_candidate_honors_explicit_food_across_categories(preference, expected):
    agent = make_agent()
    parsed = ParsedConstraint(
        raw_text=f"下午随便逛逛，想吃{preference}",
        start_time="14:00",
        duration_hours=5,
        party_size=1,
        scene_type="solo",
        diet_preferences=[preference],
        requested_meal_slots=["dinner"],
        field_sources={"diet_preferences": "raw_text", "requested_meal_slots": "raw_text"},
    )

    restaurant = agent._first_restaurant_candidate("dinner", parsed, "guangzhou", "all")
    visible_text = str(restaurant)

    assert expected in visible_text


def test_first_restaurant_candidate_uses_external_poi_for_unknown_explicit_cuisine():
    agent = make_agent()
    fake_client = FakeExternalRestaurantAmapClient()
    agent.amap_client = fake_client
    agent.tools.amap_client = fake_client
    agent.tools.catalog.amap_client = fake_client
    parsed = ParsedConstraint(
        raw_text="下午随便逛逛，晚餐想吃秘鲁菜",
        start_time="14:00",
        duration_hours=5,
        party_size=2,
        scene_type="friends",
        diet_preferences=["秘鲁菜"],
        requested_meal_slots=["dinner"],
        field_sources={"diet_preferences": "raw_text", "requested_meal_slots": "raw_text"},
    )

    restaurant = agent._first_restaurant_candidate("dinner", parsed, "guangzhou", "tianhe")

    assert restaurant["restaurant_id"] == "r_amap_B0PERU001"
    assert restaurant["resource_source"] == "amap_place_text_v1"
    assert restaurant["confirmable"] is False
    assert restaurant["external_action_mode"] == "manual_navigation"
    assert ("poi_search", {"keywords": "秘鲁菜", "city": "440100", "offset": 6, "extensions": "all"}) in fake_client.calls


def test_unknown_cuisine_main_chain_persists_external_restaurant_registry():
    agent = make_agent()
    fake_client = FakeExternalRestaurantAmapClient()
    invalid_llm = InvalidMainSeedLLM()
    agent.amap_client = fake_client
    agent.tools.amap_client = fake_client
    agent.tools.catalog.amap_client = fake_client
    agent.llm_client = invalid_llm
    agent.planner.llm_client = invalid_llm
    response = agent.plan(
        PlanRequest(
            user_id="u_external_restaurant",
            raw_text="下午随便逛逛，晚餐想吃秘鲁菜",
            form_data={"location": "天河", "party_size": 2, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    memory = agent._memory("guangzhou", "tianhe", "u_external_restaurant")
    snapshot = memory.read_plan_snapshot(response.plan_id)
    parsed = dict(snapshot["parsed"])
    parsed.update(
        {
            "diet_preferences": ["秘鲁菜"],
            "requested_meal_slots": ["dinner"],
            "field_sources": {"diet_preferences": "raw_text", "requested_meal_slots": "raw_text"},
        }
    )
    snapshot["parsed"] = parsed
    memory.save_plan_snapshot(response.plan_id, snapshot)

    generated = agent.generate_node(
        GenerateNodeRequest(
            user_id="u_external_restaurant",
            plan_id=response.plan_id,
            parent_node_id="n_root",
            region="guangzhou",
            district="tianhe",
        )
    )
    registry = memory.read_external_resources()

    assert generated.status == "ready"
    assert generated.children[0].step.restaurant_id == "r_amap_B0PERU001"
    assert any(item.get("resource_id") == "r_amap_B0PERU001" for item in registry)


def test_nearby_alternatives_use_amap_around_and_memory_registry_when_local_pool_is_sparse():
    agent = Agent(
        AppConfig(
            memory=MemoryConfig(base_dir=f"memory/test_{uuid4().hex}"),
            mock={"use_amap_routes": False},
            amap={"api_key": "test-amap-key"},
        )
    )
    fake_llm = DemoFakeLLMClient()
    agent.llm_client = fake_llm
    agent.fast_llm_client = fake_llm
    agent.plan_llm_client = fake_llm
    agent.pro_llm_client = fake_llm
    agent.parser.llm_client = fake_llm
    agent.planner.llm_client = fake_llm
    agent.amap_client = NearbyExternalAmapClient()
    agent.tools.amap_client = agent.amap_client

    plan_id = f"p_{uuid4().hex}"
    parent = TreeNode(
        node_id="n_001",
        plan_id=plan_id,
        parent_id="n_root",
        child_index=0,
        depth=1,
        title="长隆野生动物世界",
        summary="番禺活动节点",
        step=PlanStep(
            step_id="s_001",
            node_id="n_001",
            time="14:00-16:00",
            type="activity",
            title="长隆野生动物世界",
            detail="番禺活动节点",
            poi_id="a_010",
        ),
    )
    tree = PlanTree(
        plan_id=plan_id,
        root_node_id="n_root",
        selected_path=["n_root", "n_001"],
        main_node_ids=["n_001"],
        nodes={
            "n_root": TreeNode(node_id="n_root", plan_id=plan_id, title="番禺周末行程", node_kind="root"),
            "n_001": parent,
        },
    )
    memory = agent._memory("guangzhou", "panyu", "u_external_alt")

    children, _ = agent._generate_children_for_parent(
        tree,
        parent,
        ParsedConstraint(raw_text="朋友下午在番禺轻松逛逛", activity_preferences=["展览"], party_size=2),
        history=[],
        region="guangzhou",
        district="panyu",
        profile=memory.read_profile(),
        raise_on_error=False,
        memory=memory,
    )

    external_children = [node for node in children if node.step and str(node.step.poi_id or "").startswith("amap_")]
    registry = agent._memory("guangzhou", "panyu", "u_external_alt").read_external_resources()

    assert len(children) >= 2
    assert external_children
    assert any(call[0] == "poi_around" for call in agent.amap_client.calls)
    assert all(child.step.confirmable is False for child in external_children)
    assert all(child.step.resource_source == "amap_around_v1" for child in external_children)
    assert {item["resource_id"] for item in registry} >= {child.step.poi_id for child in external_children}


def make_external_select_agent(detail_payload: dict) -> tuple[Agent, str, str]:
    agent = Agent(
        AppConfig(
            memory=MemoryConfig(base_dir=f"memory/test_{uuid4().hex}"),
            mock={"use_amap_routes": False},
            amap={"api_key": "test-amap-key"},
        )
    )
    fake_llm = DemoFakeLLMClient()
    agent.llm_client = fake_llm
    agent.fast_llm_client = fake_llm
    agent.plan_llm_client = fake_llm
    agent.pro_llm_client = fake_llm
    agent.parser.llm_client = fake_llm
    agent.planner.llm_client = fake_llm
    agent.amap_client = ExternalDetailAmapClient(detail_payload)
    agent.tools.amap_client = agent.amap_client
    agent.tools.map.amap_client = agent.amap_client
    plan_id = f"p_{uuid4().hex}"
    parent_id = "n_001"
    child_id = "n_001_01"
    parent = TreeNode(
        node_id=parent_id,
        plan_id=plan_id,
        parent_id="n_root",
        depth=1,
        child_index=0,
        title="原晚餐",
        summary="原本地晚餐",
        node_kind="main",
        step=PlanStep(
            step_id="s_001",
            node_id=parent_id,
            time="18:00-19:00",
            type="meal",
            title="原晚餐",
            detail="原本地晚餐",
            restaurant_id="r_001",
        ),
        children_ids=[child_id],
        route_ready=True,
    )
    child = TreeNode(
        node_id=child_id,
        plan_id=plan_id,
        parent_id=parent_id,
        depth=2,
        child_index=0,
        title="高德外部餐厅",
        summary="来自高德周边搜索",
        node_kind="alternative",
        resource_source="amap_around_v1",
        external_resource_id="B0DETAIL",
        confirmable=False,
        route_ready=True,
        transport_from_parent={
            "recommended_mode": "taxi",
            "options": [{"mode": "taxi", "duration_minutes": 10, "distance_km": 1.0, "is_recommended": True}],
            "origin_name": "原晚餐",
            "destination_name": "高德外部餐厅",
        },
        step=PlanStep(
            step_id="s_00101",
            node_id=child_id,
            time="18:00-19:00",
            type="meal",
            title="高德外部餐厅",
            detail="来自高德周边搜索",
            restaurant_id="amap_B0DETAIL",
            external_resource_id="B0DETAIL",
            resource_source="amap_around_v1",
            confirmable=False,
            location="113.318900,23.003120",
            address="测试路 1 号",
        ),
    )
    tree = PlanTree(
        plan_id=plan_id,
        root_node_id="n_root",
        selected_path=["n_root", parent_id],
        main_node_ids=[parent_id],
        status="ready",
        nodes={
            "n_root": TreeNode(node_id="n_root", plan_id=plan_id, title="外部确认测试", node_kind="root", status="ready"),
            parent_id: parent,
            child_id: child,
        },
    )
    memory = agent._memory("guangzhou", "panyu", "u_external_verify")
    snapshot = {
        "plan_id": plan_id,
        "status": "ready",
        "parsed": ParsedConstraint(raw_text="外部确认测试", region="guangzhou", district="panyu", party_size=2).model_dump(mode="json"),
        "tree": tree.model_dump(mode="json"),
        "timeline": [step.model_dump(mode="json") for step in agent._linearize_tree_timeline(tree, ParsedConstraint(region="guangzhou", district="panyu"))],
    }
    memory.save_plan_snapshot(plan_id, snapshot)
    return agent, plan_id, parent_id


def test_select_option_verify_external_success_enables_external_selection_and_caches_detail():
    agent, plan_id, parent_id = make_external_select_agent(
        {
            "pois": [
                {
                    "id": "B0DETAIL",
                    "name": "高德外部餐厅",
                    "location": "113.318900,23.003120",
                    "address": "测试路 1 号",
                    "business_area": "番禺",
                    "opentime_week": "10:00-22:00",
                    "tel": "020-12345678",
                }
            ]
        }
    )

    selected = agent.select_option(
        SelectOptionRequest(
            user_id="u_external_verify",
            plan_id=plan_id,
            parent_node_id=parent_id,
            selected_child_index=0,
            region="guangzhou",
            district="panyu",
            verify_external=True,
        )
    )

    assert selected.external_decision_required is None
    external_step = next(step for step in selected.timeline if step.type == "meal")
    assert external_step.confirmable is True
    assert external_step.external_action_mode == "external_navigation"
    assert external_step.external_contact_phone == "020-12345678"
    registry = agent._memory("guangzhou", "panyu", "u_external_verify").read_external_resources()
    cached = next(item for item in registry if item.get("resource_id") == "amap_B0DETAIL")
    assert cached["external_verification_status"] == "verified"
    assert any(call[0] == "poi_detail" for call in agent.amap_client.calls)


def test_select_option_verify_external_hard_failure_returns_decision_without_error():
    agent, plan_id, parent_id = make_external_select_agent({"pois": []})

    selected = agent.select_option(
        SelectOptionRequest(
            user_id="u_external_verify",
            plan_id=plan_id,
            parent_node_id=parent_id,
            selected_child_index=0,
            region="guangzhou",
            district="panyu",
            verify_external=True,
        )
    )

    assert selected.external_decision_required
    assert selected.external_decision_required["reason_code"] == "detail_not_found"
    assert selected.external_decision_required["default_action"] == "keep_manual"
    assert {item["action"] for item in selected.external_decision_required["options"]} == {"keep_manual", "rollback", "cancel"}


def test_plan_response_creates_incremental_tree_shell():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_test",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )

    assert response.tree is not None
    assert response.tree.status == "building"
    assert response.tree.main_node_ids == []
    assert response.depth_1_children == []
    assert response.timeline == []
    assert response.tree.selected_path == ["n_root"]
    assert any(metric.phase == "plan_task_created" for metric in response.generation_metrics)


def test_same_account_consecutive_plans_store_different_generation_seeds():
    agent = make_agent()
    request = PlanRequest(
        user_id="u_seed",
        raw_text="family afternoon plan",
        form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
        region="guangzhou",
        district="tianhe",
    )

    first = agent.plan(request)
    second = agent.plan(request)
    memory = agent._memory("guangzhou", "tianhe", "u_seed")
    first_snapshot = memory.read_plan_snapshot(first.plan_id)
    second_snapshot = memory.read_plan_snapshot(second.plan_id)

    assert first_snapshot["generation_randomness"]["account_key"] == second_snapshot["generation_randomness"]["account_key"]
    assert first_snapshot["generation_randomness"]["seed"] != second_snapshot["generation_randomness"]["seed"]


def test_activity_step_nearby_recommendations_use_amap_around():
    agent = make_agent()
    poi = next(item for item in agent.tools.store.pois if item.get("geo", {}).get("amap_location"))

    class FakeAmapClient:
        class Config:
            is_configured = True

        config = Config()

        def poi_around(self, **kwargs):
            assert kwargs["radius"] == 1500
            return {
                "pois": [
                    {
                        "id": "amap_1",
                        "name": "霸王茶姬测试店",
                        "type": "餐饮服务;冷饮店;茶饮店",
                        "address": "测试地址1",
                        "distance": "180",
                        "location": "113.1,23.1",
                    },
                    {
                        "id": "amap_2",
                        "name": "7-11测试店",
                        "type": "购物服务;便民商店/便利店;便利店",
                        "address": "测试地址2",
                        "distance": "260",
                        "location": "113.2,23.2",
                    },
                    {
                        "id": "amap_far",
                        "name": "范围外便利店",
                        "type": "购物服务;便民商店/便利店;便利店",
                        "address": "测试地址3",
                        "distance": "1800",
                        "location": "113.3,23.3",
                    },
                ]
            }

    agent.amap_client = FakeAmapClient()
    step = agent._plan_step_from_payload(
        node_id="n_001",
        step_payload={"type": "activity", "title": poi["name"], "poi_id": poi["poi_id"]},
        title=poi["name"],
        detail="测试活动",
        estimated_cost=0,
    )

    assert [item.name for item in step.nearby_recommendations] == ["霸王茶姬测试店", "7-11测试店"]
    assert [item.distance_m for item in step.nearby_recommendations] == [180, 260]
    assert all(item.source == "amap_place_around_v1" for item in step.nearby_recommendations)


def test_nearby_recommendations_skip_non_activity_and_missing_key():
    agent = make_agent()
    poi = next(item for item in agent.tools.store.pois if item.get("geo", {}).get("amap_location"))

    meal_step = agent._plan_step_from_payload(
        node_id="n_001",
        step_payload={"type": "meal", "title": "晚餐", "poi_id": poi["poi_id"]},
        title="晚餐",
        detail="测试晚餐",
        estimated_cost=100,
    )

    activity_step = agent._plan_step_from_payload(
        node_id="n_002",
        step_payload={"type": "activity", "title": poi["name"], "poi_id": poi["poi_id"]},
        title=poi["name"],
        detail="测试活动",
        estimated_cost=0,
    )

    assert meal_step.nearby_recommendations == []
    assert activity_step.nearby_recommendations == []


def test_plan_response_uses_form_parse_without_llm_when_form_data_is_confirmed():
    agent = make_agent()

    class ExplodingLLM:
        def parse_json(self, *_args, **_kwargs):
            raise AssertionError("form-backed plan creation should not call LLM parsing")

    agent.parser.llm_client = ExplodingLLM()
    response = agent.plan(
        PlanRequest(
            user_id="u_test",
            raw_text="",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )

    assert response.status == "ready"
    assert response.parsed is not None
    assert any(metric.phase == "form_parse" for metric in response.generation_metrics)
    assert not any(metric.phase == "llm_parse" for metric in response.generation_metrics)


def test_plan_response_returns_dynamic_clarification_before_snapshot():
    agent = make_agent()

    response = agent.plan(
        PlanRequest(
            user_id="u_clarify",
            raw_text="随便安排",
            form_data={},
            region="guangzhou",
            district="tianhe",
        )
    )

    assert response.status == "need_clarification"
    assert response.plan_id is None
    assert response.questions[0].id == "q_activity_direction"
    assert response.questions[0].options[0].patch
    assert any(metric.phase == "clarification" for metric in response.generation_metrics)
    assert not any(metric.phase == "plan_task_created" for metric in response.generation_metrics)


def test_plan_response_continues_after_clarification_answer():
    agent = make_agent()

    response = agent.plan(
        PlanRequest(
            user_id="u_clarify_answered",
            raw_text="随便安排",
            form_data={
                "_explicit_fields": ["activity_preferences", "special_requests"],
                "_clarification_answers": [
                    {
                        "question_id": "q_activity_direction",
                        "value": "quiet_indoor",
                        "patch": {"activity_preferences": ["展览", "咖啡"], "special_requests": ["室内优先"]},
                    }
                ],
                "activity_preferences": ["展览", "咖啡"],
                "special_requests": ["室内优先"],
            },
            region="guangzhou",
            district="tianhe",
        )
    )

    assert response.status == "ready"
    assert response.plan_id
    assert response.questions == []
    assert response.parsed.activity_preferences == ["展览", "咖啡"]
    assert "室内优先" in response.parsed.special_requests


def test_runtime_clarification_from_main_generation_is_persisted_and_resumable():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_runtime_clarify",
            raw_text="想一个人安静阅读咖啡",
            form_data={"location": "番禺", "party_size": 1, "start_time": "14:00", "duration_hours": 4},
            region="guangzhou",
            district="panyu",
        )
    )

    def raise_runtime_clarification(*args, **kwargs):
        raise RuntimeClarificationRequired(
            {
                "type": "distance_backtracking",
                "reason": "probe runtime clarification",
                "questions": [
                    {
                        "id": "q_runtime_probe",
                        "field": "runtime_distance_policy",
                        "question": "当前路线距离偏远，想如何调整？",
                        "reason": "probe",
                        "options": [
                            {
                                "value": "fewer_nearby_nodes",
                                "label": "少节点近距离",
                                "description": "保留近距离节点。",
                                "patch": {"runtime_distance_policy": "fewer_nearby_nodes"},
                            }
                        ],
                    }
                ],
            }
        )

    agent._main_chain_seed_payloads = raise_runtime_clarification
    generated = agent.generate_node(
        GenerateNodeRequest(
            user_id="u_runtime_clarify",
            plan_id=response.plan_id,
            parent_node_id="n_root",
            region="guangzhou",
            district="panyu",
        )
    )
    memory = agent._memory("guangzhou", "panyu", "u_runtime_clarify")
    snapshot = memory.read_plan_snapshot(response.plan_id)
    status = agent.tree_status(response.plan_id, user_id="u_runtime_clarify", region="guangzhou", district="panyu")

    assert generated.status == "need_clarification"
    assert generated.runtime_clarification["type"] == "distance_backtracking"
    assert generated.questions[0].id == "q_runtime_probe"
    assert snapshot["status"] == "need_clarification"
    assert snapshot["runtime_clarification"]["type"] == "distance_backtracking"
    assert snapshot["questions"][0]["id"] == "q_runtime_probe"
    assert status.status == "need_clarification"
    assert status.questions[0].id == "q_runtime_probe"

    resumed = agent.resume_plan_clarification(
        {
            "user_id": "u_runtime_clarify",
            "plan_id": response.plan_id,
            "region": "guangzhou",
            "district": "panyu",
            "answers": [
                {
                    "question_id": "q_runtime_probe",
                    "value": "fewer_nearby_nodes",
                    "patch": {"runtime_distance_policy": "fewer_nearby_nodes"},
                }
            ],
        }
    )
    resumed_snapshot = memory.read_plan_snapshot(response.plan_id)

    assert resumed["status"] == "ready"
    assert resumed_snapshot["status"] == "building"
    assert "runtime_clarification" not in resumed_snapshot
    assert "questions" not in resumed_snapshot
    assert "少节点近距离" in resumed_snapshot["parsed"]["special_requests"]


def test_runtime_plan_quality_expand_area_policy_changes_retry_scope_and_keeps_diet():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_runtime_quality",
            raw_text="下午想玩桌游，晚餐想吃日料",
            form_data={"location": "番禺", "party_size": 2, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="panyu",
        )
    )
    memory = agent._memory("guangzhou", "panyu", "u_runtime_quality")
    snapshot = memory.read_plan_snapshot(response.plan_id)
    parsed = dict(snapshot["parsed"])
    parsed.update(
        {
            "district": "panyu",
            "location": "番禺",
            "max_distance_km": 3,
            "diet_preferences": ["日料"],
            "activity_preferences": ["桌游"],
            "requested_meal_slots": ["dinner"],
            "special_requests": [],
            "field_sources": {
                "diet_preferences": "raw_text",
                "activity_preferences": "raw_text",
                "requested_meal_slots": "raw_text",
            },
        }
    )
    clarification = agent._main_seed_quality_runtime_clarification("resource quality mismatch")
    snapshot["parsed"] = parsed
    snapshot["status"] = "need_clarification"
    snapshot["runtime_clarification"] = clarification
    snapshot["questions"] = clarification["questions"]
    memory.save_plan_snapshot(response.plan_id, snapshot)

    agent.resume_plan_clarification(
        {
            "user_id": "u_runtime_quality",
            "plan_id": response.plan_id,
            "region": "guangzhou",
            "district": "panyu",
            "answers": [
                {
                    "question_id": "q_runtime_plan_quality",
                    "value": "expand_nearby_area",
                    "patch": {"runtime_plan_quality_policy": "expand_nearby_area"},
                }
            ],
        }
    )
    resumed_snapshot = memory.read_plan_snapshot(response.plan_id)
    resumed_parsed = resumed_snapshot["parsed"]

    assert resumed_parsed["diet_preferences"] == ["日料"]
    assert resumed_parsed["activity_preferences"] == ["桌游"]
    assert resumed_parsed["district"] == "all"
    assert resumed_parsed["max_distance_km"] is None
    assert "可扩大区域" in resumed_parsed["special_requests"]
    assert "已回答资源质量追问" in resumed_parsed["special_requests"]


def test_resource_quality_nearby_related_answer_marks_retry_consumed():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_runtime_resource_quality",
            raw_text="番禺下午想玩桌游，晚餐想吃日式拉面，再找个咖啡馆坐坐",
            form_data={"location": "番禺", "party_size": 2, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="panyu",
        )
    )
    memory = agent._memory("guangzhou", "panyu", "u_runtime_resource_quality")
    snapshot = memory.read_plan_snapshot(response.plan_id)
    parsed = dict(snapshot["parsed"])
    parsed.update(
        {
            "district": "panyu",
            "location": "番禺",
            "diet_preferences": ["拉面"],
            "activity_preferences": ["桌游", "咖啡"],
            "requested_meal_slots": ["dinner"],
            "special_requests": [],
            "field_sources": {
                "diet_preferences": "raw_text",
                "activity_preferences": "raw_text",
                "requested_meal_slots": "raw_text",
            },
        }
    )
    resource = next(item for item in agent.tools.store.pois if item.get("poi_id") == "a_curated_boardgame_panyu_001")
    clarification = agent._resource_quality_runtime_clarification(
        {"step": {"type": "activity", "title": resource["name"], "poi_id": resource["poi_id"]}},
        resource,
    )
    snapshot["parsed"] = parsed
    snapshot["status"] = "need_clarification"
    snapshot["runtime_clarification"] = clarification
    snapshot["questions"] = clarification["questions"]
    memory.save_plan_snapshot(response.plan_id, snapshot)

    agent.resume_plan_clarification(
        {
            "user_id": "u_runtime_resource_quality",
            "plan_id": response.plan_id,
            "region": "guangzhou",
            "district": "panyu",
            "answers": [
                {
                    "question_id": "q_runtime_resource_quality",
                    "value": "nearby_related",
                    "patch": {"special_requests": ["允许相近体验"]},
                }
            ],
        }
    )
    resumed_snapshot = memory.read_plan_snapshot(response.plan_id)
    resumed_parsed = resumed_snapshot["parsed"]

    assert "允许相近体验" in resumed_parsed["special_requests"]
    assert "已回答资源质量追问" in resumed_parsed["special_requests"]
    assert resumed_parsed["diet_preferences"] == ["拉面"]


def test_boardgame_step_is_not_rejected_by_separate_coffee_request():
    agent = make_agent()
    parsed = ParsedConstraint(
        raw_text="番禺下午想玩桌游，晚餐想吃日式拉面，再找个咖啡馆坐坐",
        field_sources={"activity_preferences": "raw_text", "diet_preferences": "raw_text"},
        activity_preferences=["桌游", "咖啡"],
        diet_preferences=["拉面"],
        requested_meal_slots=["dinner"],
    )
    resource = next(item for item in agent.tools.store.pois if item.get("poi_id") == "a_curated_boardgame_panyu_001")
    coffee_resource = {
        "restaurant_id": "r_test_coffee",
        "name": "叹咖啡(万博店)",
        "category": "咖啡厅",
        "tags": ["咖啡", "会面"],
    }

    assert agent._resource_quality_matches_intent(resource, parsed, "activity")
    assert agent._resource_quality_matches_intent(coffee_resource, parsed, "restaurant")


def test_ensure_explicit_activity_step_adds_missing_coffee_after_boardgame():
    agent = make_agent()
    parsed = ParsedConstraint(
        raw_text="番禺下午想玩桌游，晚餐想吃日式拉面，再找个咖啡馆坐坐",
        field_sources={
            "activity_preferences": "raw_text",
            "diet_preferences": "raw_text",
            "requested_meal_slots": "raw_text",
        },
        region="guangzhou",
        district="panyu",
        location="番禺",
        scene_type="friends",
        party_size=2,
        start_time="14:00",
        duration_hours=5,
        activity_preferences=["桌游", "咖啡"],
        diet_preferences=["拉面"],
        requested_meal_slots=["dinner"],
    )
    boardgame = agent._resource_to_child_payload(
        next(item for item in agent.tools.store.pois if item.get("poi_id") == "a_curated_boardgame_panyu_001"),
        0,
    )
    ramen = agent._resource_to_child_payload(
        next(item for item in agent.tools.store.restaurants if item.get("restaurant_id") == "r_curated_ramen_panyu_001"),
        1,
    )
    ramen = agent._assign_default_meal_time(ramen, "dinner")

    repaired = agent._ensure_explicit_activity_step([boardgame, ramen], parsed, "guangzhou", "panyu")

    assert any(agent._payload_matches_terms(item, ("桌游",)) for item in repaired)
    assert any(agent._payload_matches_terms(item, ("咖啡",)) for item in repaired)
    assert any(agent._payload_matches_diet_terms(item, ("拉面",)) for item in repaired)


def test_activity_title_without_id_resolves_to_catalog_resource():
    agent = make_agent()
    payload = {
        "title": "北京路历史街区漫步",
        "step": {
            "type": "activity",
            "title": "北京路历史街区漫步",
            "detail": "沿北京路看历史建筑和老城街区。",
        },
    }

    attached = agent._attach_executable_resource_id(payload, "guangzhou", "yuexiu")
    resource = agent._resource_by_step_payload(attached["step"])

    assert attached["step"].get("poi_id")
    assert resource
    assert agent._resource_matches_terms(resource, ["历史"])


def test_inserted_explicit_cuisine_meal_keeps_visible_diet_signal():
    agent = make_agent()
    parsed = ParsedConstraint(
        raw_text="越秀老城下午看历史建筑和文化街区，晚餐想吃泰餐",
        field_sources={"diet_preferences": "raw_text", "requested_meal_slots": "raw_text"},
        region="guangzhou",
        district="yuexiu",
        location="越秀",
        party_size=2,
        start_time="14:00",
        duration_hours=5,
        diet_preferences=["泰餐"],
        requested_meal_slots=["dinner"],
    )
    activity = {
        "title": "越秀公园",
        "step": {"type": "activity", "title": "越秀公园", "poi_id": "a_007"},
    }

    repaired = agent._repair_main_chain_meals([activity], parsed, "guangzhou", "yuexiu")
    meal = next(item for item in repaired if agent._step_meal_slot(item) == "dinner")

    assert "泰餐" in meal["step"]["detail"]
    assert agent._payload_matches_diet_terms(meal, ("泰餐",))


def test_unknown_explicit_cuisine_does_not_fall_back_to_unrelated_local_restaurant():
    agent = make_agent()
    parsed = ParsedConstraint(
        raw_text="天河晚餐想吃秘鲁菜",
        field_sources={"diet_preferences": "raw_text", "requested_meal_slots": "raw_text"},
        region="guangzhou",
        district="tianhe",
        party_size=2,
        start_time="18:00",
        duration_hours=3,
        diet_preferences=["秘鲁菜"],
        requested_meal_slots=["dinner"],
    )
    agent._external_restaurant_candidates = lambda *args, **kwargs: []

    candidate = agent._first_restaurant_candidate("dinner", parsed, "guangzhou", "tianhe")

    assert candidate == {}


def test_root_generation_appends_one_main_node_without_inline_alternatives():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_test",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )

    first = agent.generate_node(
        GenerateNodeRequest(
            user_id="u_test",
            plan_id=response.plan_id,
            parent_node_id="n_root",
            region="guangzhou",
            district="tianhe",
        )
    )

    assert [node.node_id for node in first.children] == ["n_001"]
    assert first.tree.main_node_ids == ["n_001"]
    main_node = first.tree.nodes["n_001"]
    assert main_node.node_kind == "main"
    assert main_node.selected_child_index is None
    assert main_node.children_ids == []
    assert any(metric.phase == "generate_main_node" and metric.node_id == "n_001" for metric in first.generation_metrics)
    assert not any(metric.phase.startswith("generate_alternatives") and metric.node_id == "n_001" for metric in first.generation_metrics)


def test_root_generation_calls_main_seed_once_without_child_node_llm():
    agent = make_agent()

    class CountingLLM(DemoFakeLLMClient):
        def __init__(self):
            self.main_seed_calls = 0
            self.child_node_calls = 0

        def parse_json(self, prompt: str, system: str = "") -> dict:
            if "Generate one ordered main itinerary chain" in prompt or "main_steps" in prompt:
                self.main_seed_calls += 1
            if "child_nodes" in prompt and "Generate exactly 3 lightweight child plan nodes" in prompt:
                self.child_node_calls += 1
            return super().parse_json(prompt, system)

    llm = CountingLLM()
    agent.planner.llm_client = llm
    response = agent.plan(
        PlanRequest(
            user_id="u_main_only",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )

    agent.generate_node(
        GenerateNodeRequest(user_id="u_main_only", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe")
    )

    assert llm.main_seed_calls == 1
    assert llm.child_node_calls == 0


def test_main_chain_can_be_ready_before_alternatives_finish():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_main_ready_first",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 3},
            region="guangzhou",
            district="tianhe",
        )
    )
    for _ in range(3):
        agent.generate_node(
            GenerateNodeRequest(user_id="u_main_ready_first", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe")
        )
    status = agent.tree_status(response.plan_id, user_id="u_main_ready_first", region="guangzhou", district="tianhe")
    activity_steps = [step for step in status.timeline if step.type in {"activity", "restaurant", "meal"}]

    assert status.tree.status == "ready"
    assert status.tree.main_node_ids
    assert all(status.tree.nodes[node_id].children_ids == [] for node_id in status.tree.main_node_ids)
    assert all(len(step.options) == 0 for step in activity_steps)


def test_root_generation_timeout_records_failed_metric_without_fake_timeline():
    agent = make_agent()

    class TimeoutLLM:
        def parse_json(self, *_args, **_kwargs):
            raise LLMRequestError("LLM read timed out after 120s on 2 consecutive attempts.")

    response = agent.plan(
        PlanRequest(
            user_id="u_timeout",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    agent.planner.llm_client = TimeoutLLM()

    generated = agent.generate_node(
        GenerateNodeRequest(user_id="u_timeout", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe")
    )
    status = agent.tree_status(response.plan_id, user_id="u_timeout", region="guangzhou", district="tianhe")

    assert generated.children == []
    assert generated.tree.status == "failed"
    assert status.timeline == []
    assert status.status == "failed"
    assert any(metric.phase == "llm_main_seed" and metric.status == "failed" for metric in status.generation_metrics)


def test_root_generation_can_retry_after_timeout_without_rule_fallback():
    agent = make_agent()

    class FlakyMainSeedLLM(DemoFakeLLMClient):
        def __init__(self):
            self.main_seed_calls = 0

        def parse_json(self, prompt: str, system: str = "") -> dict:
            if "Generate one ordered main itinerary chain" in prompt or "main_steps" in prompt:
                self.main_seed_calls += 1
                if self.main_seed_calls == 1:
                    raise LLMRequestError("LLM read timed out after 120s on 2 consecutive attempts.")
            return super().parse_json(prompt, system)

    response = agent.plan(
        PlanRequest(
            user_id="u_retry",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    llm = FlakyMainSeedLLM()
    agent.planner.llm_client = llm

    first = agent.generate_node(
        GenerateNodeRequest(user_id="u_retry", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe")
    )
    second = agent.generate_node(
        GenerateNodeRequest(user_id="u_retry", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe", retry_attempt=1)
    )

    assert first.children == []
    assert second.tree.main_node_ids == ["n_001"]
    assert second.tree.nodes["n_001"].step.poi_id or second.tree.nodes["n_001"].step.restaurant_id
    assert llm.main_seed_calls == 2


def test_root_generation_rejects_nonexistent_resource_ids():
    agent = make_agent()

    class MissingResourceLLM:
        def parse_json(self, *_args, **_kwargs):
            return {
                "main_steps": [
                    {
                        "title": "不存在的活动",
                        "summary": "LLM 返回了不存在的资源 ID。",
                        "step": {
                            "type": "activity",
                            "title": "不存在的活动",
                            "detail": "不能被标记为可用计划。",
                            "poi_id": "missing_poi_id",
                            "estimated_cost": 0,
                        },
                    }
                ]
            }

    response = agent.plan(
        PlanRequest(
            user_id="u_missing_resource",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    agent.planner.llm_client = MissingResourceLLM()

    generated = agent.generate_node(
        GenerateNodeRequest(
            user_id="u_missing_resource",
            plan_id=response.plan_id,
            parent_node_id="n_root",
            region="guangzhou",
            district="tianhe",
        )
    )

    assert generated.children == []
    assert generated.tree.status == "failed"
    assert any("unknown resource id" in (metric.error or "") for metric in generated.generation_metrics)


def test_background_task_status_is_persisted_in_plan_snapshot():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_task_status",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )

    agent.update_background_task(
        {
            "user_id": "u_task_status",
            "plan_id": response.plan_id,
            "region": "guangzhou",
            "district": "tianhe",
            "background_task": {
                "status": "retrying",
                "phase": "main_chain_retrying",
                "retry_count": 1,
                "errors": [{"job_type": "main", "message": "LLM timeout"}],
            },
        }
    )
    status = agent.tree_status(response.plan_id, user_id="u_task_status", region="guangzhou", district="tianhe")

    assert status.status == "retrying"
    assert status.tree.status == "retrying"
    assert status.background_task["status"] == "retrying"
    assert status.background_task["retry_count"] == 1


def test_background_task_keeps_ready_status_after_main_chain_finishes():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_main_ready_task",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 3},
            region="guangzhou",
            district="tianhe",
        )
    )
    for _ in range(3):
        agent.generate_node(
            GenerateNodeRequest(
                user_id="u_main_ready_task",
                plan_id=response.plan_id,
                parent_node_id="n_root",
                region="guangzhou",
                district="tianhe",
            )
        )

    agent.update_background_task(
        {
            "user_id": "u_main_ready_task",
            "plan_id": response.plan_id,
            "region": "guangzhou",
            "district": "tianhe",
            "background_task": {
                "status": "running",
                "phase": "alternatives_generating",
                "full_main_chain_ready_ms": 1234,
            },
        }
    )
    status = agent.tree_status(response.plan_id, user_id="u_main_ready_task", region="guangzhou", district="tianhe")

    assert status.status == "ready"
    assert status.tree.status == "ready"
    assert status.background_task["phase"] == "alternatives_generating"


def test_background_task_partial_failure_does_not_mark_ready_main_chain_failed():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_partial_route_task",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 3},
            region="guangzhou",
            district="tianhe",
        )
    )
    for _ in range(3):
        generated = agent.generate_node(
            GenerateNodeRequest(
                user_id="u_partial_route_task",
                plan_id=response.plan_id,
                parent_node_id="n_root",
                region="guangzhou",
                district="tianhe",
            )
        )
        if generated.tree.status == "ready":
            break

    agent.update_background_task(
        {
            "user_id": "u_partial_route_task",
            "plan_id": response.plan_id,
            "region": "guangzhou",
            "district": "tianhe",
            "background_task": {
                "status": "partial_failed",
                "phase": "partial_failed",
                "full_main_chain_ready_ms": 1234,
                "route_hydration_failed": 1,
                "warnings": [{"job_type": "route_hydration", "message": "Python agent timed out after 60000ms"}],
                "errors": [],
            },
        }
    )
    status = agent.tree_status(response.plan_id, user_id="u_partial_route_task", region="guangzhou", district="tianhe")

    assert status.status == "ready"
    assert status.tree.status == "ready"
    assert status.background_task["status"] == "partial_failed"


def test_destination_anchor_is_preserved_in_main_chain():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_anchor",
            raw_text="想去中山大学跟朋友聚聚",
            form_data={
                "_explicit_fields": [],
                "target_date": "2026-05-15",
                "weather_context": {"current": {}},
                "party_size": 4,
                "duration_hours": 5,
            },
            region="guangzhou",
            district="tianhe",
        )
    )
    generated = agent.generate_node(
        GenerateNodeRequest(user_id="u_anchor", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe")
    )

    assert response.parsed.destination_anchor == "中山大学"
    main_node = generated.tree.nodes["n_001"]
    assert main_node.step.poi_id == "a_hz_050"
    assert "中山大学" in main_node.title


def test_area_outing_prompt_generates_main_chain_without_destination_anchor_failure():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_area_outing",
            raw_text="今天下午带孩子在广州天河出门玩，要吃晚饭，预算中等，优先亲子活动和健康餐厅。",
            form_data={
                "_explicit_fields": ["location", "party_size", "start_time", "duration_hours"],
                "location": "珠江新城",
                "party_size": 3,
                "start_time": "14:00",
                "duration_hours": 5,
            },
            region="guangzhou",
            district="tianhe",
        )
    )
    generated = agent.generate_node(
        GenerateNodeRequest(
            user_id="u_area_outing",
            plan_id=response.plan_id,
            parent_node_id="n_root",
            region="guangzhou",
            district="tianhe",
        )
    )

    assert response.parsed.destination_anchor is None
    assert generated.tree.main_node_ids == ["n_001"]
    assert not any(metric.status == "failed" for metric in generated.generation_metrics)


def test_alternatives_are_unique_within_each_main_node():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_unique_alt",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    for _ in range(2):
        agent.generate_node(GenerateNodeRequest(user_id="u_unique_alt", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe"))
    status = agent.tree_status(response.plan_id, user_id="u_unique_alt", region="guangzhou", district="tianhe")

    alternative_nodes = [node for node in status.tree.nodes.values() if node.node_kind == "alternative"]
    main_identities = {agent._node_identity(status.tree.nodes[node_id]) for node_id in status.tree.main_node_ids}
    alternatives_by_parent: dict[str, list[str]] = {}
    for node in alternative_nodes:
        alternatives_by_parent.setdefault(node.parent_id, []).append(agent._node_identity(node))
    assert all(len(identities) == len(set(identities)) for identities in alternatives_by_parent.values())
    for node in alternative_nodes:
        assert agent._node_identity(node) not in main_identities
        parent = status.tree.nodes[node.parent_id]
        if parent.step and parent.step.type != "meal":
            assert node.step.type != "meal"


def test_alternative_generation_does_not_create_generic_duplicate_options():
    agent = make_agent()

    class EmptyAlternativeLLM(DemoFakeLLMClient):
        def _child_nodes_result(self, prompt: str) -> dict:
            return {"child_nodes": []}

    llm = EmptyAlternativeLLM()
    agent.planner.llm_client = llm
    response = agent.plan(
        PlanRequest(
            user_id="u_no_generic_alt",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    first = agent.generate_node(
        GenerateNodeRequest(user_id="u_no_generic_alt", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe")
    )

    assert [node.node_id for node in first.children] == ["n_001"]
    assert first.tree.nodes["n_001"].children_ids == []

    alternatives = agent.generate_node(
        GenerateNodeRequest(
            user_id="u_no_generic_alt",
            plan_id=response.plan_id,
            parent_node_id="n_001",
            region="guangzhou",
            district="tianhe",
        )
    )

    assert alternatives.children
    assert alternatives.tree.nodes["n_001"].children_ids == [node.node_id for node in alternatives.children]
    assert all(node.node_kind == "alternative" for node in alternatives.children)
    assert all(node.step and (node.step.poi_id or node.step.restaurant_id) for node in alternatives.children)
    assert agent._node_identity(alternatives.tree.nodes["n_001"]) not in {
        agent._node_identity(node) for node in alternatives.children
    }
    parent_resource = agent._resource_by_step(alternatives.tree.nodes["n_001"].step)
    assert parent_resource
    for child in alternatives.children:
        distance = agent._resource_distance_m(parent_resource, agent._resource_by_step(child.step))
        assert distance is not None
        assert distance <= 1500


def test_nearby_alternative_generation_skips_llm_child_prompt():
    agent = make_agent()

    class FailingAlternativeLLM(DemoFakeLLMClient):
        def _child_nodes_result(self, prompt: str) -> dict:
            raise AssertionError("nearby alternatives must not call LLM child generation")

    agent.planner.llm_client = FailingAlternativeLLM()
    response = agent.plan(
        PlanRequest(
            user_id="u_fast_alt",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    first = agent.generate_node(
        GenerateNodeRequest(user_id="u_fast_alt", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe")
    )

    alternatives = agent.generate_node(
        GenerateNodeRequest(
            user_id="u_fast_alt",
            plan_id=response.plan_id,
            parent_node_id=first.tree.main_node_ids[0],
            region="guangzhou",
            district="tianhe",
        )
    )

    assert alternatives.children
    assert all(node.node_kind == "alternative" for node in alternatives.children)


def test_nearby_alternative_generation_defers_amap_routes_to_route_hydration():
    class CountingAmapClient:
        class Config:
            is_configured = True

        config = Config()

        def __init__(self):
            self.calls = []

        def poi_search(self, **kwargs):
            self.calls.append(("poi_search", kwargs))
            return {"pois": []}

        def poi_around(self, **kwargs):
            self.calls.append(("poi_around", kwargs))
            return {"pois": []}

        def driving(self, **kwargs):
            self.calls.append(("driving", kwargs))
            return {"route": {"paths": [{"distance": "1000", "duration": "600"}]}}

        def walking(self, **kwargs):
            self.calls.append(("walking", kwargs))
            return {"route": {"paths": [{"distance": "1000", "duration": "900"}]}}

    agent = Agent(
        AppConfig(
            memory=MemoryConfig(base_dir=f"memory/test_{uuid4().hex}"),
            mock={"use_amap_routes": True},
            amap={"api_key": "test-amap-key"},
        )
    )
    fake_llm = DemoFakeLLMClient()
    agent.general_llm_client = fake_llm
    agent.plan_llm_client = fake_llm
    agent.pro_llm_client = fake_llm
    agent.parser.llm_client = fake_llm
    agent.planner.llm_client = fake_llm
    counting_amap = CountingAmapClient()
    agent.amap_client = counting_amap
    agent.tools.amap_client = counting_amap
    agent.tools.map.amap_client = counting_amap

    response = agent.plan(
        PlanRequest(
            user_id="u_no_amap_alt_hot_path",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    first = agent.generate_node(
        GenerateNodeRequest(
            user_id="u_no_amap_alt_hot_path",
            plan_id=response.plan_id,
            parent_node_id="n_root",
            region="guangzhou",
            district="tianhe",
        )
    )

    counting_amap.calls.clear()
    alternatives = agent.generate_node(
        GenerateNodeRequest(
            user_id="u_no_amap_alt_hot_path",
            plan_id=response.plan_id,
            parent_node_id=first.tree.main_node_ids[0],
            region="guangzhou",
            district="tianhe",
        )
    )

    assert alternatives.children
    call_names = [name for name, _kwargs in counting_amap.calls]
    assert "poi_search" not in call_names
    assert "poi_around" not in call_names
    assert "driving" not in call_names
    assert "walking" not in call_names

    counting_amap.calls.clear()
    hydrated = agent.hydrate_routes(
        {
            "user_id": "u_no_amap_alt_hot_path",
            "plan_id": response.plan_id,
            "target_node_id": alternatives.children[0].node_id,
            "region": "guangzhou",
            "district": "tianhe",
        }
    )
    call_names = [name for name, _kwargs in counting_amap.calls]
    hydrated_child = hydrated["tree"]["nodes"][alternatives.children[0].node_id]
    assert hydrated["hydrated_nodes"] == 1
    assert "driving" in call_names
    assert "walking" in call_names
    assert hydrated_child["route_ready"] is True
    assert hydrated_child["transport_from_parent"]["map_provider"] == "amap_web_service_v1"


def test_haizhu_estimated_coordinate_main_nodes_generate_real_alternatives_with_deferred_route_hydration():
    class CountingAmapClient:
        class Config:
            is_configured = True

        config = Config()

        def __init__(self):
            self.calls = []

        def poi_search(self, **kwargs):
            self.calls.append(("poi_search", kwargs))
            return {"pois": []}

        def poi_around(self, **kwargs):
            self.calls.append(("poi_around", kwargs))
            return {"pois": []}

        def driving(self, **kwargs):
            self.calls.append(("driving", kwargs))
            return {"route": {"paths": [{"distance": "1000", "duration": "600"}]}}

        def walking(self, **kwargs):
            self.calls.append(("walking", kwargs))
            return {"route": {"paths": [{"distance": "1000", "duration": "900"}]}}

    agent = Agent(
        AppConfig(
            memory=MemoryConfig(base_dir=f"memory/test_{uuid4().hex}"),
            mock={"use_amap_routes": True},
            amap={"api_key": "test-amap-key"},
        )
    )
    fake_llm = SingleHaizhuMealLLM()
    agent.llm_client = fake_llm
    agent.plan_llm_client = fake_llm
    agent.parser.llm_client = fake_llm
    agent.planner.llm_client = fake_llm
    counting_amap = CountingAmapClient()
    agent.amap_client = counting_amap
    agent.tools.amap_client = counting_amap
    agent.tools.map.amap_client = counting_amap

    response = agent.plan(
        PlanRequest(
            user_id="u_haizhu_estimated_alt",
            raw_text="想在海珠吃饭以后逛街",
            form_data={"location": "haizhu", "party_size": 2, "start_time": "18:00", "duration_hours": 4},
            region="guangzhou",
            district="haizhu",
        )
    )
    latest = None
    for _ in range(3):
        latest = agent.generate_node(
            GenerateNodeRequest(
                user_id="u_haizhu_estimated_alt",
                plan_id=response.plan_id,
                parent_node_id="n_root",
                region="guangzhou",
                district="haizhu",
            )
        )

    assert latest is not None
    assert latest.tree.main_node_ids
    estimated_main_ids = [
        node_id
        for node_id in latest.tree.main_node_ids
        if (agent._resource_by_step(latest.tree.nodes[node_id].step).get("geo") or {}).get("amap_source") == "estimated_from_area"
    ]
    assert estimated_main_ids

    counting_amap.calls.clear()
    for node_id in estimated_main_ids:
        alternatives = agent.generate_node(
            GenerateNodeRequest(
                user_id="u_haizhu_estimated_alt",
                plan_id=response.plan_id,
                parent_node_id=node_id,
                region="guangzhou",
                district="haizhu",
            )
        )
        assert alternatives.children, node_id
        parent_resource = agent._resource_by_step(alternatives.tree.nodes[node_id].step)
        for child in alternatives.children:
            child_resource = agent._resource_by_step(child.step)
            assert child_resource
            distance = agent._resource_distance_m(parent_resource, child_resource, allow_correction=False)
            assert distance is not None
            assert distance <= 1500
    call_names = [name for name, _kwargs in counting_amap.calls]
    assert "poi_around" not in call_names
    assert "driving" not in call_names
    assert "walking" not in call_names

    counting_amap.calls.clear()
    first_child_id = alternatives.children[0].node_id
    hydrated = agent.hydrate_routes(
        {
            "user_id": "u_haizhu_estimated_alt",
            "plan_id": response.plan_id,
            "target_node_id": first_child_id,
            "region": "guangzhou",
            "district": "haizhu",
        }
    )
    call_names = [name for name, _kwargs in counting_amap.calls]
    assert hydrated["tree"]["nodes"][first_child_id]["route_ready"] is True
    assert "driving" in call_names
    assert "walking" in call_names
    assert all(name in {"poi_search", "driving", "walking"} for name in call_names)


def test_each_main_node_gets_independent_nearby_alternatives():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_all_fast_alt",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    latest = None
    for _ in range(3):
        latest = agent.generate_node(
            GenerateNodeRequest(
                user_id="u_all_fast_alt",
                plan_id=response.plan_id,
                parent_node_id="n_root",
                region="guangzhou",
                district="tianhe",
            )
        )

    assert latest is not None
    assert len(latest.tree.main_node_ids) >= 3
    for node_id in latest.tree.main_node_ids[:3]:
        alternatives = agent.generate_node(
            GenerateNodeRequest(
                user_id="u_all_fast_alt",
                plan_id=response.plan_id,
                parent_node_id=node_id,
                region="guangzhou",
                district="tianhe",
            )
        )
        parent = alternatives.tree.nodes[node_id]
        parent_resource = agent._resource_by_step(parent.step)
        assert alternatives.children
        assert parent.children_ids == [node.node_id for node in alternatives.children]
        assert not any(metric.status == "failed" for metric in alternatives.generation_metrics)
        for child in alternatives.children:
            assert child.step and (child.step.poi_id or child.step.restaurant_id)
            distance = agent._resource_distance_m(parent_resource, agent._resource_by_step(child.step))
            assert distance is not None
            assert distance <= 1500


def test_haizhu_wanda_restaurant_uses_verified_coordinate_for_map_route():
    agent = make_agent()
    resource = next(item for item in agent.tools.store.restaurants if item.get("restaurant_id") == "r_hz_055")

    assert (resource.get("geo") or {}).get("amap_location") == "113.313763,23.083236"
    step = agent._plan_step_from_payload(
        node_id="n_verified",
        step_payload={
            "type": "meal",
            "title": resource["name"],
            "restaurant_id": "r_hz_055",
            "time": "18:00-19:00",
            "meal_slot": "dinner",
            "is_main_meal": True,
        },
        title=resource["name"],
        detail="verified coordinate",
        estimated_cost=100,
    )
    route = agent.tools.estimate_route(
        origin={"type": "area", "title": "haizhu"},
        destination={"type": "restaurant", "restaurant_id": "r_hz_055", "title": resource["name"]},
        region="guangzhou",
        district="haizhu",
    )

    assert step.location == "113.313763,23.083236"
    assert route["destination_location"] == step.location


def test_last_main_node_can_generate_independent_alternatives_after_main_chain_ready():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_last_alt",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    latest = None
    for _ in range(5):
        latest = agent.generate_node(
            GenerateNodeRequest(
                user_id="u_last_alt",
                plan_id=response.plan_id,
                parent_node_id="n_root",
                region="guangzhou",
                district="tianhe",
            )
        )
        if latest.tree.status == "ready":
            break
    assert latest is not None
    last_main_id = latest.tree.main_node_ids[-1]

    alternatives = agent.generate_node(
        GenerateNodeRequest(
            user_id="u_last_alt",
            plan_id=response.plan_id,
            parent_node_id=last_main_id,
            region="guangzhou",
            district="tianhe",
        )
    )
    parent = alternatives.tree.nodes[last_main_id]
    parent_identity = agent._node_identity(parent)
    child_nodes = [alternatives.tree.nodes[node_id] for node_id in parent.children_ids]

    assert alternatives.tree.status == "ready"
    assert all(node.node_kind == "alternative" for node in child_nodes)
    assert parent_identity not in {agent._node_identity(node) for node in child_nodes}


def test_explicit_current_activity_is_inserted_when_llm_omits_it():
    agent = make_agent()
    agent.amap_client = FakeBoardGameAmapClient()
    agent.tools.amap_client = agent.amap_client
    agent.tools.map.amap_client = agent.amap_client
    response = agent.plan(
        PlanRequest(
            user_id="u_boardgame",
            raw_text="想安排朋友桌游或互动体验，再接一个附近的晚餐",
            form_data={"_explicit_fields": ["party_size"], "party_size": 4},
            region="guangzhou",
            district="tianhe",
        )
    )

    generated = agent.generate_node(
        GenerateNodeRequest(
            user_id="u_boardgame",
            plan_id=response.plan_id,
            parent_node_id="n_root",
            region="guangzhou",
            district="tianhe",
        )
    )
    titles = [generated.tree.nodes[node_id].title for node_id in generated.tree.main_node_ids]

    assert any("闪游堂·主机·桌游" in title for title in titles)
    assert generated.tree.nodes[generated.tree.main_node_ids[0]].step.poi_id in {"a_curated_boardgame_tianhe", "amap_B0BOARDGAME"}
    assert response.parsed.activity_preferences == ["桌游", "互动体验"]
    assert response.parsed.field_sources["activity_preferences"] == "raw_text"


def test_local_board_game_resource_satisfies_explicit_request_without_amap():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_boardgame_local",
            raw_text="想和朋友玩桌游然后吃晚餐",
            form_data={"_explicit_fields": ["location", "party_size"], "location": "tianhe", "party_size": 4},
            region="guangzhou",
            district="tianhe",
        )
    )

    generated = None
    for _ in range(4):
        generated = agent.generate_node(
            GenerateNodeRequest(
                user_id="u_boardgame_local",
                plan_id=response.plan_id,
                parent_node_id="n_root",
                region="guangzhou",
                district="tianhe",
            )
        )
        if generated.tree.status == "ready":
            break

    assert response.status == "ready"
    assert response.parsed.activity_preferences == ["桌游"]
    steps = [generated.tree.nodes[node_id].step for node_id in generated.tree.main_node_ids]
    assert any(step and step.poi_id == "a_curated_boardgame_tianhe" for step in steps)
    assert any(step and step.type == "meal" and step.meal_slot == "dinner" for step in steps)


def test_explicit_activity_request_keeps_required_dinner_in_main_chain():
    agent = make_agent()
    agent.amap_client = FakeBoardGameAmapClient()
    agent.tools.amap_client = agent.amap_client
    agent.tools.map.amap_client = agent.amap_client
    raw_text = "\u60f3\u5b89\u6392\u670b\u53cb\u684c\u6e38\u6216\u4e92\u52a8\u4f53\u9a8c\uff0c\u518d\u63a5\u4e00\u4e2a\u9644\u8fd1\u7684\u665a\u9910"
    response = agent.plan(
        PlanRequest(
            user_id="u_boardgame_dinner",
            raw_text=raw_text,
            form_data={"_explicit_fields": ["party_size"], "party_size": 4},
            region="guangzhou",
            district="tianhe",
        )
    )

    generated = None
    for _ in range(5):
        generated = agent.generate_node(
            GenerateNodeRequest(
                user_id="u_boardgame_dinner",
                plan_id=response.plan_id,
                parent_node_id="n_root",
                region="guangzhou",
                district="tianhe",
            )
        )
        if generated.tree.status == "ready":
            break
    assert generated is not None
    main_steps = [generated.tree.nodes[node_id].step for node_id in generated.tree.main_node_ids]
    dinner_steps = [step for step in main_steps if step and step.type == "meal" and step.meal_slot == "dinner"]
    unqualified_restaurants = [
        step
        for step in main_steps
        if step and step.type == "restaurant" and step.restaurant_id and step.meal_slot != "dinner"
    ]

    assert response.parsed.requested_meal_slots == ["dinner"]
    assert any(step and step.type == "activity" and "桌游" in step.title for step in main_steps)
    assert len(dinner_steps) == 1
    assert unqualified_restaurants == []


def test_external_activity_without_business_hours_cannot_become_ready():
    agent = make_agent()
    agent.amap_client = MissingBusinessInfoAmapClient()
    agent.tools.amap_client = agent.amap_client
    agent.tools.map.amap_client = agent.amap_client
    response = agent.plan(
        PlanRequest(
            user_id="u_boardgame_invalid",
            raw_text="想安排朋友卡丁车，再接一个附近的晚餐",
            form_data={"_explicit_fields": ["party_size", "activity_preferences"], "party_size": 4, "activity_preferences": ["卡丁车"]},
            region="guangzhou",
            district="tianhe",
        )
    )

    assert response.status == "need_clarification"
    assert response.plan_id is None
    assert [question.id for question in response.questions] == ["q_resource_relaxation"]
    assert "卡丁车" in response.questions[0].reason


def test_behavior_profile_changes_route_distance_gate_without_overriding_strict_text():
    agent = make_agent()
    origin = {"name": "起点", "geo": {"amap_location": "113.300000,23.130000"}}
    destination = {"name": "四公里外节点", "geo": {"amap_location": "113.342000,23.130000"}}
    explorer = ParsedConstraint(
        raw_text="今天下午随便逛逛",
        field_sources={"max_distance_km": "profile"},
        max_distance_km=30,
        behavior_profile=BehaviorTypeProfile(
            axes=[BehaviorAxisScore(key="mobility_flex", label="移动弹性", low_label="近场", high_label="跨区", value=88)]
        ),
    )
    low_mobility = ParsedConstraint(
        raw_text="今天下午随便逛逛",
        field_sources={"max_distance_km": "profile"},
        max_distance_km=6,
        behavior_profile=BehaviorTypeProfile(
            axes=[BehaviorAxisScore(key="mobility_flex", label="移动弹性", low_label="近场", high_label="跨区", value=15)]
        ),
    )
    strict_text = explorer.model_copy(update={"raw_text": "今天下午近一点，不跨区"})

    assert agent._is_unreasonable_main_chain_leg(origin, destination, explorer, "guangzhou", "tianhe") is False
    assert agent._is_unreasonable_main_chain_leg(origin, destination, low_mobility, "guangzhou", "tianhe") is True
    assert agent._is_unreasonable_main_chain_leg(origin, destination, strict_text, "guangzhou", "tianhe") is True


def test_root_generation_advances_main_chain_one_node_at_a_time():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_test",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )

    first = agent.generate_node(
        GenerateNodeRequest(user_id="u_test", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe")
    )
    second = agent.generate_node(
        GenerateNodeRequest(user_id="u_test", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe")
    )

    assert [node.node_id for node in first.children] == ["n_001"]
    assert [node.node_id for node in second.children] == ["n_002"]
    assert second.tree.main_node_ids == ["n_001", "n_002"]
    assert second.tree.nodes["n_001"].child_index == 0
    assert second.tree.nodes["n_002"].child_index == 1
    assert second.tree.selected_path == ["n_root", "n_001", "n_002"]
    assert second.tree.status == "building"


def test_couple_dinner_then_shopping_seed_drives_main_chain():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_couple",
            raw_text="想安排两个人的约会，环境安静优雅，吃完饭以后逛逛街",
            form_data={
                "location": "体育西",
                "party_size": 2,
                "start_time": "18:00",
                "duration_hours": 5,
                "budget_level": "high",
            },
            region="guangzhou",
            district="tianhe",
        )
    )

    first = agent.generate_node(
        GenerateNodeRequest(user_id="u_couple", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe")
    )
    second = agent.generate_node(
        GenerateNodeRequest(user_id="u_couple", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe")
    )
    status = agent.tree_status(response.plan_id, user_id="u_couple", region="guangzhou", district="tianhe")
    activity_steps = [step for step in status.timeline if step.type in {"activity", "restaurant", "meal"}]

    assert response.parsed.scene_type == "couple"
    assert first.tree.nodes["n_001"].step.type == "meal"
    assert first.tree.nodes["n_001"].step.meal_slot == "dinner"
    assert second.tree.nodes["n_002"].step.type == "activity"
    assert "饭后" in second.tree.nodes["n_002"].summary or "逛" in second.tree.nodes["n_002"].step.title
    assert activity_steps[0].type == "meal"
    assert "花城广场" not in [step.title for step in activity_steps]
    assert "广东省博物馆" not in [step.title for step in activity_steps]


def test_main_chain_backtracking_middle_node_is_replaced_with_nearby_same_type():
    agent = make_agent()
    parsed = ParsedConstraint(
        raw_text="想一个人安静放松半天，找座位宽松、适合阅读的咖啡馆",
        scene_type="solo",
        party_size=1,
        activity_preferences=["咖啡", "阅读", "安静"],
        special_requests=["座位宽松"],
    )
    steps = [
        {
            "title": "万博书店",
            "step": {
                "type": "activity",
                "title": "SuningMax广州万博中心店",
                "poi_id": "a_amap_B0MBHLIZK8",
                "time": "14:00-15:00",
            },
        },
        {
            "title": "三桥咖啡",
            "step": {
                "type": "restaurant",
                "title": "HALF克苦咖啡(三桥文化园店)",
                "restaurant_id": "r_amap_B0I1V514CG",
                "time": "15:10-16:20",
            },
        },
        {
            "title": "万博附近晚餐",
            "step": {
                "type": "meal",
                "title": "广州酒家·粤宴万博",
                "restaurant_id": "r_007",
                "meal_slot": "dinner",
                "is_main_meal": True,
                "time": "17:40-18:40",
            },
        },
    ]

    repaired = agent._repair_main_chain_backtracking(steps, parsed, "guangzhou", "panyu")

    assert repaired[1]["step"]["restaurant_id"] != "r_amap_B0I1V514CG"
    assert "咖啡" in repaired[1]["step"]["title"]


def test_main_chain_backtracking_without_replacement_requests_runtime_clarification():
    agent = make_agent()
    parsed = ParsedConstraint(
        raw_text="想一个人安静放松半天，找座位宽松、适合阅读的咖啡馆",
        scene_type="solo",
        party_size=1,
        activity_preferences=["咖啡", "阅读", "安静"],
        field_sources={"activity_preferences": "raw_text"},
    )
    steps = [
        {
            "title": "万博书店",
            "step": {"type": "activity", "title": "SuningMax广州万博中心店", "poi_id": "a_amap_B0MBHLIZK8"},
        },
        {
            "title": "三桥咖啡",
            "step": {"type": "restaurant", "title": "HALF克苦咖啡(三桥文化园店)", "restaurant_id": "r_amap_B0I1V514CG"},
        },
        {
            "title": "万博附近晚餐",
            "step": {"type": "meal", "title": "广州酒家·粤宴万博", "restaurant_id": "r_007", "meal_slot": "dinner", "is_main_meal": True},
        },
    ]
    agent._same_type_resources_for_step = lambda *args, **kwargs: []

    with pytest.raises(RuntimeClarificationRequired) as exc:
        agent._repair_main_chain_backtracking(steps, parsed, "guangzhou", "panyu")

    assert exc.value.payload["type"] == "distance_backtracking"
    assert exc.value.payload["questions"][0]["id"] == "q_runtime_distance_repair"


def test_main_chain_far_terminal_leg_is_replaced_with_same_area_resource():
    agent = make_agent()
    parsed = ParsedConstraint(
        raw_text="想一个人安静放松半天，找座位宽松、适合阅读的咖啡馆",
        scene_type="solo",
        party_size=1,
        activity_preferences=["咖啡", "阅读", "安静"],
        special_requests=["座位宽松"],
    )
    steps = [
        {
            "title": "万博书店",
            "step": {"type": "activity", "title": "SuningMax广州万博中心店", "poi_id": "a_amap_B0MBHLIZK8"},
        },
        {
            "title": "三桥咖啡",
            "step": {"type": "restaurant", "title": "HALF克苦咖啡(三桥文化园店)", "restaurant_id": "r_amap_B0I1V514CG"},
        },
    ]

    repaired = agent._repair_main_chain_backtracking(steps, parsed, "guangzhou", "panyu")
    first_resource = agent._resource_by_step_payload(repaired[0]["step"])
    second_resource = agent._resource_by_step_payload(repaired[1]["step"])

    assert repaired[1]["step"]["restaurant_id"] != "r_amap_B0I1V514CG"
    assert agent._resource_experience_family(second_resource, "restaurant") == "coffee_tea_light"
    assert agent._resource_distance_m(first_resource, second_resource, allow_correction=False) <= 3000


def test_main_chain_duplicate_coffee_light_experience_is_removed_when_already_covered():
    agent = make_agent()
    parsed = ParsedConstraint(
        raw_text="想一个人安静放松半天，找座位宽松、适合阅读的咖啡馆",
        scene_type="solo",
        party_size=1,
        activity_preferences=["咖啡", "阅读", "安静"],
        field_sources={"activity_preferences": "raw_text"},
    )
    steps = [
        {
            "title": "万博咖啡",
            "step": {"type": "restaurant", "title": "瑞幸咖啡(万博奥园中心店)", "restaurant_id": "r_amap_B0IAV7LP3R"},
        },
        {
            "title": "书店咖啡",
            "step": {"type": "activity", "title": "西西弗书店&矢量咖啡(广州K11 Select店)", "poi_id": "a_amap_B0L3LLR14C"},
        },
    ]

    repaired = agent._repair_main_chain_experience_duplicates(steps, parsed, "guangzhou", "panyu")
    families = [agent._payload_experience_family(item) for item in repaired]

    assert families.count("coffee_tea_light") == 1


def test_explicit_cafe_hopping_allows_duplicate_coffee_light_experience():
    agent = make_agent()
    parsed = ParsedConstraint(
        raw_text="想做咖啡探店，多家咖啡都可以",
        scene_type="solo",
        party_size=1,
        activity_preferences=["咖啡"],
    )
    steps = [
        {
            "title": "万博咖啡",
            "step": {"type": "restaurant", "title": "瑞幸咖啡(万博奥园中心店)", "restaurant_id": "r_amap_B0IAV7LP3R"},
        },
        {
            "title": "书店咖啡",
            "step": {"type": "activity", "title": "西西弗书店&矢量咖啡(广州K11 Select店)", "poi_id": "a_amap_B0L3LLR14C"},
        },
    ]

    repaired = agent._repair_main_chain_experience_duplicates(steps, parsed, "guangzhou", "panyu")

    assert len(repaired) == 2


def test_spurious_hotel_like_poi_is_filtered_from_quiet_reading_candidates():
    agent = make_agent()

    pois = agent.tools.search_pois(
        region="guangzhou",
        district="panyu",
        suitable_for="solo",
        activity_preferences=["咖啡", "阅读", "安静"],
        start_time="14:00",
    )

    names = [item.get("name") for item in pois[:20]]
    assert "万博星公馆(长隆万博店)" not in names
    assert all("酒店" not in " ".join([str(item.get("name") or ""), *item.get("tags", [])]) for item in pois[:20])


def test_main_chain_quality_replaces_spurious_reading_resource_before_failure():
    agent = make_agent()
    parsed = ParsedConstraint(
        raw_text="想一个人安静放松半天，找座位宽松、适合阅读的咖啡馆",
        scene_type="solo",
        party_size=1,
        activity_preferences=["咖啡", "阅读", "安静"],
        special_requests=["座位宽松"],
    )
    steps = [
        {
            "title": "错误书店",
            "step": {
                "type": "activity",
                "title": "万博星公馆(长隆万博店)",
                "poi_id": "a_amap_B0I6A51MYH",
                "time": "14:00-15:00",
            },
        },
        {
            "title": "万博附近晚餐",
            "step": {
                "type": "meal",
                "title": "广州酒家·粤宴万博",
                "restaurant_id": "r_007",
                "meal_slot": "dinner",
                "is_main_meal": True,
            },
        },
    ]

    repaired = agent._repair_main_chain_resource_quality(steps, parsed, "guangzhou", "panyu")

    assert repaired[0]["step"]["poi_id"] != "a_amap_B0I6A51MYH"
    assert agent._resource_quality_matches_intent(
        agent._resource_by_step_payload(repaired[0]["step"]),
        parsed,
        "activity",
    )


def test_required_bad_resource_turns_into_runtime_clarification_not_quality_failure():
    agent = make_agent()
    parsed = ParsedConstraint(
        raw_text="想一个人安静放松半天，找座位宽松、适合阅读的咖啡馆",
        scene_type="solo",
        party_size=1,
        activity_preferences=["咖啡", "阅读", "安静"],
        field_sources={"activity_preferences": "raw_text"},
    )
    steps = [
        {
            "title": "错误书店",
            "step": {
                "type": "activity",
                "title": "万博星公馆(长隆万博店)",
                "poi_id": "a_amap_B0I6A51MYH",
            },
        }
    ]
    agent._same_type_resources_for_step = lambda *args, **kwargs: []

    with pytest.raises(RuntimeClarificationRequired) as exc:
        agent._repair_main_chain_resource_quality(steps, parsed, "guangzhou", "panyu")

    assert exc.value.payload["type"] == "resource_quality"
    assert exc.value.payload["questions"][0]["id"] == "q_runtime_resource_quality"


def test_route_hydration_updates_existing_main_node_routes_without_generating_nodes():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_test",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    generated = agent.generate_node(
        GenerateNodeRequest(user_id="u_test", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe")
    )
    before_nodes = set(generated.tree.nodes)

    hydrated = agent.hydrate_routes(
        {
            "user_id": "u_test",
            "plan_id": response.plan_id,
            "region": "guangzhou",
            "district": "tianhe",
        }
    )

    assert set(hydrated["tree"]["nodes"]) == before_nodes
    assert hydrated["hydrated_nodes"] >= 1
    assert any(metric["phase"] == "route_hydrating" for metric in hydrated["generation_metrics"])


def test_select_option_switches_current_main_node_with_local_impact():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_test",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    generated = agent.generate_node(
        GenerateNodeRequest(user_id="u_test", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe")
    )
    generated = agent.generate_node(
        GenerateNodeRequest(user_id="u_test", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe")
    )
    main_id = generated.tree.main_node_ids[0]
    generated = agent.generate_node(
        GenerateNodeRequest(user_id="u_test", plan_id=response.plan_id, parent_node_id=main_id, region="guangzhou", district="tianhe")
    )
    main_node = generated.tree.nodes[main_id]
    assert main_node.children_ids

    before = [step.model_dump(mode="json") for step in agent._linearize_tree_timeline(generated.tree, response.parsed)]
    before_activities = [step for step in before if step["type"] in {"activity", "restaurant", "meal"}]
    assert generated.tree.nodes[main_id].selected_child_index is None
    assert any(option["child_index"] == -1 and option["node_id"] == main_id for option in before_activities[0]["options"])
    assert len({option["title"] for option in before_activities[0]["options"]}) == len(before_activities[0]["options"])
    agent.hydrate_routes(
        {
            "user_id": "u_test",
            "plan_id": response.plan_id,
            "target_node_id": main_node.children_ids[0],
            "region": "guangzhou",
            "district": "tianhe",
        }
    )
    select = agent.select_option(
        SelectOptionRequest(
            user_id="u_test",
            plan_id=response.plan_id,
            parent_node_id=main_id,
            selected_child_index=0,
            region="guangzhou",
            district="tianhe",
        )
    )
    after = [step.model_dump(mode="json") for step in select.timeline]
    after_activities = [step for step in after if step["type"] in {"activity", "restaurant", "meal"}]
    after_transports = [step for step in after if step["type"] == "transport"]
    assert len(after) == len(before)
    assert before_activities[0]["title"] != after_activities[0]["title"] or before_activities[0]["detail"] != after_activities[0]["detail"]
    assert [step["title"] for step in before_activities[1:]] == [step["title"] for step in after_activities[1:]]
    selected_location = after_activities[0]["location"]
    assert after_transports[0]["transport_from_parent"]["destination_location"] == selected_location
    if len(after_transports) > 1:
        assert after_transports[1]["transport_from_parent"]["origin_location"] == selected_location

    restored = agent.select_option(
        SelectOptionRequest(
            user_id="u_test",
            plan_id=response.plan_id,
            parent_node_id=main_id,
            selected_child_index=-1,
            region="guangzhou",
            district="tianhe",
        )
    )
    restored_activities = [step.model_dump(mode="json") for step in restored.timeline if step.type in {"activity", "restaurant", "meal"}]
    assert restored_activities[0]["title"] == before_activities[0]["title"]


def test_estimated_resource_correction_rejects_far_low_confidence_match():
    agent = make_agent()
    resource = next(item for item in agent.tools.store.pois if item.get("poi_id") == "a_hz_108")

    class FarLowConfidenceAmapClient:
        class Config:
            is_configured = True

        config = Config()

        def poi_search(self, **_kwargs):
            return {
                "pois": [
                    {
                        "name": resource["name"],
                        "address": "江南大道中",
                        "location": "113.312379,23.095967",
                    }
                ]
            }

    agent.amap_client = FarLowConfidenceAmapClient()
    agent.tools.amap_client = agent.amap_client
    agent.tools.map.amap_client = agent.amap_client

    step = agent._plan_step_from_payload(
        node_id="n_test",
        step_payload={"type": "activity", "title": resource["name"], "poi_id": resource["poi_id"]},
        title=resource["name"],
        detail="测试估算坐标纠偏",
        estimated_cost=0,
    )
    route = agent.tools.estimate_route(
        origin={"type": "area", "title": "haizhu"},
        destination={"type": "poi", "poi_id": resource["poi_id"], "title": resource["name"]},
        region="guangzhou",
        district="haizhu",
    )

    assert step.location == resource["geo"]["amap_location"]
    assert route["destination_location"] == resource["geo"]["amap_location"]


def test_select_option_refreshes_only_adjacent_transports_and_reuses_route_cache():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_select_hot_path",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    generated = agent.generate_node(
        GenerateNodeRequest(user_id="u_select_hot_path", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe")
    )
    generated = agent.generate_node(
        GenerateNodeRequest(user_id="u_select_hot_path", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe")
    )
    generated = agent.generate_node(
        GenerateNodeRequest(user_id="u_select_hot_path", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe")
    )
    main_id = generated.tree.main_node_ids[1]
    generated = agent.generate_node(
        GenerateNodeRequest(user_id="u_select_hot_path", plan_id=response.plan_id, parent_node_id=main_id, region="guangzhou", district="tianhe")
    )
    assert len(generated.tree.main_node_ids) >= 3
    assert generated.tree.nodes[main_id].children_ids
    agent.hydrate_routes(
        {
            "user_id": "u_select_hot_path",
            "plan_id": response.plan_id,
            "target_node_id": generated.tree.nodes[main_id].children_ids[0],
            "region": "guangzhou",
            "district": "tianhe",
        }
    )

    calls = []
    original_estimate_route = agent.tools.estimate_route

    def counting_estimate_route(*args, **kwargs):
        destination = kwargs.get("destination") or (args[1] if len(args) > 1 else {})
        calls.append(destination.get("title") or destination.get("poi_id") or destination.get("restaurant_id"))
        return original_estimate_route(*args, **kwargs)

    agent.tools.estimate_route = counting_estimate_route
    select = agent.select_option(
        SelectOptionRequest(
            user_id="u_select_hot_path",
            plan_id=response.plan_id,
            parent_node_id=main_id,
            selected_child_index=0,
            region="guangzhou",
            district="tianhe",
        )
    )

    activities = [step.model_dump(mode="json") for step in select.timeline if step.type in {"activity", "restaurant", "meal"}]
    transports = [step.model_dump(mode="json") for step in select.timeline if step.type == "transport"]
    selected_location = activities[1]["location"]
    assert transports[1]["transport_from_parent"]["destination_location"] == selected_location
    assert transports[2]["transport_from_parent"]["origin_location"] == selected_location
    assert calls == []

    agent.select_option(
        SelectOptionRequest(
            user_id="u_select_hot_path",
            plan_id=response.plan_id,
            parent_node_id=main_id,
            selected_child_index=0,
            region="guangzhou",
            district="tianhe",
        )
    )
    assert calls == []


def test_existing_alternative_waits_for_next_route_after_next_main_node_appears():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_alt_next_route",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    first = agent.generate_node(
        GenerateNodeRequest(
            user_id="u_alt_next_route",
            plan_id=response.plan_id,
            parent_node_id="n_root",
            region="guangzhou",
            district="tianhe",
        )
    )
    first_main_id = first.tree.main_node_ids[0]
    alternatives = agent.generate_node(
        GenerateNodeRequest(
            user_id="u_alt_next_route",
            plan_id=response.plan_id,
            parent_node_id=first_main_id,
            region="guangzhou",
            district="tianhe",
        )
    )
    alt_id = alternatives.children[0].node_id

    assert alternatives.tree.nodes[alt_id].switch_next_transport is None

    second = agent.generate_node(
        GenerateNodeRequest(
            user_id="u_alt_next_route",
            plan_id=response.plan_id,
            parent_node_id="n_root",
            region="guangzhou",
            district="tianhe",
        )
    )
    stale_alt = second.tree.nodes[alt_id]

    assert second.tree.main_node_ids[1:]
    assert stale_alt.switch_next_transport is None
    assert stale_alt.route_ready is False

    with pytest.raises(NodeNotReadyError, match="alternative route is not ready"):
        agent.select_option(
            SelectOptionRequest(
                user_id="u_alt_next_route",
                plan_id=response.plan_id,
                parent_node_id=first_main_id,
                selected_child_index=0,
                region="guangzhou",
                district="tianhe",
            )
        )


def test_hydrated_alternative_with_next_route_can_switch_plan_timeline():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_alt_switch_after_hydrate",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    first = agent.generate_node(
        GenerateNodeRequest(user_id="u_alt_switch_after_hydrate", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe")
    )
    first_main_id = first.tree.main_node_ids[0]
    alternatives = agent.generate_node(
        GenerateNodeRequest(user_id="u_alt_switch_after_hydrate", plan_id=response.plan_id, parent_node_id=first_main_id, region="guangzhou", district="tianhe")
    )
    alt_id = alternatives.children[0].node_id
    agent.generate_node(
        GenerateNodeRequest(user_id="u_alt_switch_after_hydrate", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe")
    )

    hydrated = agent.hydrate_routes(
        {
            "user_id": "u_alt_switch_after_hydrate",
            "plan_id": response.plan_id,
            "target_node_id": alt_id,
            "region": "guangzhou",
            "district": "tianhe",
        }
    )
    hydrated_alt = hydrated["tree"]["nodes"][alt_id]

    assert hydrated_alt["route_ready"] is True
    assert hydrated_alt["transport_from_parent"]
    assert hydrated_alt["switch_next_transport"]

    selected = agent.select_option(
        SelectOptionRequest(
            user_id="u_alt_switch_after_hydrate",
            plan_id=response.plan_id,
            parent_node_id=first_main_id,
            selected_child_index=0,
            region="guangzhou",
            district="tianhe",
        )
    )
    activity_steps = [step.model_dump(mode="json") for step in selected.timeline if step.type in {"activity", "restaurant", "meal"}]
    transport_steps = [step.model_dump(mode="json") for step in selected.timeline if step.type == "transport"]

    assert activity_steps[0]["node_id"] == alt_id
    assert transport_steps[0]["transport_from_parent"]["destination_location"] == activity_steps[0]["location"]
    if len(transport_steps) > 1:
        assert transport_steps[1]["transport_from_parent"]["origin_location"] == activity_steps[0]["location"]


def test_plan_root_title_is_not_named_after_first_main_node():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_title",
            raw_text="想安排两个人的约会，环境安静优雅，吃完饭以后逛逛街",
            form_data={"location": "体育西", "party_size": 2, "start_time": "18:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    generated = agent.generate_node(
        GenerateNodeRequest(user_id="u_title", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe")
    )
    root_title = generated.tree.nodes[generated.tree.root_node_id].title
    first_main_title = generated.tree.nodes[generated.tree.main_node_ids[0]].title

    assert root_title
    assert root_title != first_main_title
    assert "约会" in root_title or "行程" in root_title


def test_plan_root_title_uses_request_scope_instead_of_default_district():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_panyu_title",
            raw_text="想安排一条可步行串联的路线，晚餐口味可以重一点",
            form_data={"_explicit_fields": ["location"], "location": "大学城"},
            region="guangzhou",
            district="panyu",
        )
    )

    assert response.root_node.title.startswith("番禺")
    assert "天河" not in response.root_node.title


def test_generic_meal_then_shopping_request_gets_complete_main_chain():
    agent = make_agent()
    fake_llm = SingleHaizhuMealLLM()
    agent.llm_client = fake_llm
    agent.parser.llm_client = fake_llm
    agent.planner.llm_client = fake_llm

    response = agent.plan(
        PlanRequest(
            user_id="u_haizhu_custom",
            raw_text="想在海珠吃饭以后逛街",
            form_data={
                "_explicit_fields": ["location", "start_time", "duration_hours"],
                "location": "海珠",
                "start_time": "18:00",
                "duration_hours": 4,
            },
            region="guangzhou",
            district="tianhe",
        )
    )

    generated = None
    for _ in range(4):
        generated = agent.generate_node(
            GenerateNodeRequest(
                user_id="u_haizhu_custom",
                plan_id=response.plan_id,
                parent_node_id="n_root",
                region="guangzhou",
                district="tianhe",
            )
        )
        if generated.tree.status == "ready":
            break

    assert generated is not None
    main_nodes = [generated.tree.nodes[node_id] for node_id in generated.tree.main_node_ids]
    assert any(node.step.type == "meal" and node.step.meal_slot == "dinner" for node in main_nodes)
    assert any(
        node.step.type == "activity"
        and agent._resource_matches_terms(agent._resource_by_step_payload(node.step.model_dump(mode="json")) or {}, ["购物"])
        for node in main_nodes
    )
    meal_index = next(index for index, node in enumerate(main_nodes) if node.step.type == "meal")
    shopping_index = next(
        index
        for index, node in enumerate(main_nodes)
        if node.step.type == "activity"
        and agent._resource_matches_terms(agent._resource_by_step_payload(node.step.model_dump(mode="json")) or {}, ["购物"])
    )
    assert meal_index < shopping_index

    status = agent.tree_status(response.plan_id, user_id="u_haizhu_custom", region="guangzhou", district="tianhe")
    assert status.tree.status == "ready"
    assert_timeline_is_continuous(status.timeline)


def test_non_main_meal_seed_is_repaired_to_full_meal_restaurant():
    agent = make_agent()
    fake_llm = NonMainMealHaizhuLLM()
    agent.llm_client = fake_llm
    agent.parser.llm_client = fake_llm
    agent.planner.llm_client = fake_llm

    response = agent.plan(
        PlanRequest(
            user_id="u_haizhu_non_main_meal",
            raw_text="想在海珠吃饭以后逛街",
            form_data={
                "_explicit_fields": ["location", "start_time", "duration_hours"],
                "location": "海珠",
                "start_time": "18:00",
                "duration_hours": 4,
            },
            region="guangzhou",
            district="haizhu",
        )
    )

    generated = agent.generate_node(
        GenerateNodeRequest(
            user_id="u_haizhu_non_main_meal",
            plan_id=response.plan_id,
            parent_node_id="n_root",
            region="guangzhou",
            district="haizhu",
        )
    )

    assert generated.tree.status in {"building", "ready"}
    dinner_nodes = [
        generated.tree.nodes[node_id]
        for node_id in generated.tree.main_node_ids
        if generated.tree.nodes[node_id].step.type == "meal"
        and generated.tree.nodes[node_id].step.meal_slot == "dinner"
    ]
    assert len(dinner_nodes) == 1
    dinner = dinner_nodes[0].step
    assert dinner.restaurant_id != "r_hz_015"
    assert "简餐" not in dinner.title
    assert "小吃" not in dinner.title
    assert agent._is_full_meal_restaurant(agent._resource_by_step(dinner))


def test_generic_explicit_cuisine_meal_is_replaced_with_real_restaurant():
    agent = make_agent()
    parsed = agent.plan(
        PlanRequest(
            user_id="u_generic_japanese_meal",
            raw_text="今晚想吃日料，再安排个轻松活动",
            form_data={"start_time": "17:30", "duration_hours": 4},
            region="guangzhou",
            district="tianhe",
        )
    ).parsed

    cleaned = agent._validate_main_chain_seed(
        [
            {
                "title": "晚餐（日料）",
                "summary": "安排日料晚餐。",
                "step": {
                    "type": "meal",
                    "title": "晚餐（日料）",
                    "detail": "日料晚餐。",
                    "meal_slot": "dinner",
                    "is_main_meal": True,
                },
            }
        ],
        parsed,
        "guangzhou",
        "tianhe",
    )

    dinner = next(item["step"] for item in cleaned if item["step"].get("meal_slot") == "dinner")
    resource = agent._resource_by_step_payload(dinner)
    assert dinner["restaurant_id"]
    assert resource and agent._resource_matches_diet_terms(resource, ["日料"])
    assert dinner["title"] != "晚餐（日料）"


def test_haizhu_root_title_and_first_route_do_not_reuse_default_tianhe_title():
    agent = make_agent()
    fake_llm = SingleHaizhuMealLLM()
    agent.llm_client = fake_llm
    agent.parser.llm_client = fake_llm
    agent.planner.llm_client = fake_llm

    response = agent.plan(
        PlanRequest(
            user_id="u_haizhu_title",
            raw_text="想在海珠吃饭以后逛街",
            form_data={
                "_explicit_fields": ["location", "start_time", "duration_hours"],
                "location": "海珠",
                "start_time": "18:00",
                "duration_hours": 4,
            },
            region="guangzhou",
            district="tianhe",
        )
    )
    generated = None
    for _ in range(4):
        generated = agent.generate_node(
            GenerateNodeRequest(
                user_id="u_haizhu_title",
                plan_id=response.plan_id,
                parent_node_id="n_root",
                region="guangzhou",
                district="tianhe",
            )
        )
        if generated.tree.status == "ready":
            break

    assert generated is not None
    assert generated.tree.status == "ready"
    root_title = generated.tree.nodes[generated.tree.root_node_id].title
    status = agent.tree_status(response.plan_id, user_id="u_haizhu_title", region="guangzhou", district="tianhe")
    first_transport = next(step for step in status.timeline if step.type == "transport")
    route_text = f"{first_transport.title} {first_transport.detail}"

    assert root_title.startswith("海珠")
    assert "天河" not in root_title
    assert root_title not in route_text


def test_explicit_activity_area_is_not_reused_as_trip_start_location():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_area_not_start",
            raw_text="想安排一条可步行串联的路线，晚餐口味可以重一点",
            form_data={"_explicit_fields": ["location"], "location": "大学城"},
            region="guangzhou",
            district="panyu",
        )
    )

    assert response.root_node.title.startswith("番禺")
    assert "大学城" not in response.root_node.title
    assert response.root_node.summary.startswith("番禺 出发")


def test_unknown_optional_activity_from_llm_is_dropped_before_executable_validation():
    agent = make_agent()
    parsed = agent.plan(
        PlanRequest(
            user_id="u_unknown_optional",
            raw_text="想安排一条可步行串联的路线，晚餐口味可以重一点",
            form_data={"_explicit_fields": ["location"], "location": "大学城"},
            region="guangzhou",
            district="panyu",
        )
    ).parsed

    cleaned = agent._validate_main_chain_seed(
        [
            {
                "title": "大学城步行道",
                "step": {"type": "activity", "title": "大学城步行道", "detail": "沿大学城步行"},
            },
            {
                "title": "点都德(汇盈广场店)晚餐",
                "step": {
                    "type": "meal",
                    "title": "点都德(汇盈广场店)晚餐",
                    "restaurant_id": "r_008",
                    "meal_slot": "dinner",
                    "is_main_meal": True,
                },
            },
        ],
        parsed,
        "guangzhou",
        "panyu",
    )

    assert all(item["title"] != "大学城步行道" for item in cleaned)
    assert any((item.get("step") or {}).get("type") == "activity" for item in cleaned)


def test_explicit_activity_area_keeps_main_chain_inside_selected_district():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_panyu_scope",
            raw_text="想安排一条可步行串联的路线，晚餐口味可以重一点",
            form_data={"_explicit_fields": ["location"], "location": "大学城"},
            region="guangzhou",
            district="panyu",
        )
    )

    generated = None
    for _ in range(5):
        generated = agent.generate_node(
            GenerateNodeRequest(
                user_id="u_panyu_scope",
                plan_id=response.plan_id,
                parent_node_id="n_root",
                region="guangzhou",
                district="panyu",
            )
        )
        if generated.tree.status == "ready":
            break
    assert generated is not None

    resources = [
        agent._resource_by_step_payload(generated.tree.nodes[node_id].step.model_dump(mode="json"))
        for node_id in generated.tree.main_node_ids
    ]
    assert all(resource and resource.get("district") == "panyu" for resource in resources)


def test_route_hydration_preserves_newer_main_nodes_written_during_hydration():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_hydrate_merge",
            raw_text="arrange dinner first, then walk",
            form_data={"location": "tianhe", "party_size": 2, "start_time": "18:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    agent.generate_node(
        GenerateNodeRequest(
            user_id="u_hydrate_merge",
            plan_id=response.plan_id,
            parent_node_id="n_root",
            region="guangzhou",
            district="tianhe",
        )
    )
    memory = agent._memory("guangzhou", "tianhe", "u_hydrate_merge")
    stale_snapshot = memory.read_plan_snapshot(response.plan_id)
    agent.generate_node(
        GenerateNodeRequest(
            user_id="u_hydrate_merge",
            plan_id=response.plan_id,
            parent_node_id="n_root",
            region="guangzhou",
            district="tianhe",
        )
    )
    newer_snapshot = memory.read_plan_snapshot(response.plan_id)
    assert newer_snapshot["tree"]["main_node_ids"] == ["n_001", "n_002"]
    memory.save_plan_snapshot(response.plan_id, stale_snapshot)

    original_transport = agent._transport_from_map
    saved_newer_snapshot = False

    def write_newer_snapshot_before_first_route(*args, **kwargs):
        nonlocal saved_newer_snapshot
        if not saved_newer_snapshot:
            memory.save_plan_snapshot(response.plan_id, newer_snapshot)
            saved_newer_snapshot = True
        return original_transport(*args, **kwargs)

    agent._transport_from_map = write_newer_snapshot_before_first_route
    agent.hydrate_routes(
        {
            "user_id": "u_hydrate_merge",
            "plan_id": response.plan_id,
            "region": "guangzhou",
            "district": "tianhe",
        }
    )

    final_snapshot = memory.read_plan_snapshot(response.plan_id)
    assert final_snapshot["tree"]["main_node_ids"] == ["n_001", "n_002"]
    assert "n_002" in final_snapshot["tree"]["nodes"]


def test_main_generation_preserves_alternatives_written_concurrently():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_main_alt_merge",
            raw_text="family afternoon plan",
            form_data={"location": "tianhe", "party_size": 3, "start_time": "14:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    first = agent.generate_node(
        GenerateNodeRequest(
            user_id="u_main_alt_merge",
            plan_id=response.plan_id,
            parent_node_id="n_root",
            region="guangzhou",
            district="tianhe",
        )
    )
    memory = agent._memory("guangzhou", "tianhe", "u_main_alt_merge")
    stale_snapshot = deepcopy(memory.read_plan_snapshot(response.plan_id))
    alternatives = agent.generate_node(
        GenerateNodeRequest(
            user_id="u_main_alt_merge",
            plan_id=response.plan_id,
            parent_node_id=first.tree.main_node_ids[0],
            region="guangzhou",
            district="tianhe",
        )
    )
    newer_snapshot = deepcopy(memory.read_plan_snapshot(response.plan_id))
    expected_children = list(alternatives.tree.nodes["n_001"].children_ids)
    assert expected_children
    memory.save_plan_snapshot(response.plan_id, stale_snapshot)

    original_generate_next_main = agent._generate_next_main_node

    def save_newer_snapshot_before_root_generation_returns(*args, **kwargs):
        result = original_generate_next_main(*args, **kwargs)
        memory.save_plan_snapshot(response.plan_id, newer_snapshot)
        return result

    agent._generate_next_main_node = save_newer_snapshot_before_root_generation_returns
    agent.generate_node(
        GenerateNodeRequest(
            user_id="u_main_alt_merge",
            plan_id=response.plan_id,
            parent_node_id="n_root",
            region="guangzhou",
            district="tianhe",
        )
    )
    latest = agent.tree_status(response.plan_id, user_id="u_main_alt_merge", region="guangzhou", district="tianhe")

    assert latest.tree.nodes["n_001"].children_ids == expected_children
    assert all(child_id in latest.tree.nodes for child_id in expected_children)


def test_plan_covering_lunch_injects_single_lunch_meal():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_lunch",
            raw_text="want lunch and a short outing",
            form_data={"location": "tianhe", "party_size": 2, "start_time": "10:30", "duration_hours": 4},
            region="guangzhou",
            district="tianhe",
        )
    )
    for _ in range(2):
        agent.generate_node(GenerateNodeRequest(user_id="u_lunch", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe"))
    status = agent.tree_status(response.plan_id, user_id="u_lunch", region="guangzhou", district="tianhe")

    meals = [step for step in status.timeline if step.type == "meal"]
    lunches = [step for step in meals if step.meal_slot == "lunch"]
    assert len(lunches) == 1
    assert "11:30" <= lunches[0].time.split("-", 1)[0] <= "13:30"


def test_plan_covering_both_slots_injects_lunch_and_dinner_once_each():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_both",
            raw_text="plan from noon to night, cafe does not count as a main meal",
            form_data={"location": "tianhe", "party_size": 2, "start_time": "11:00", "duration_hours": 9},
            region="guangzhou",
            district="tianhe",
        )
    )
    for _ in range(5):
        agent.generate_node(GenerateNodeRequest(user_id="u_both", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe"))
    status = agent.tree_status(response.plan_id, user_id="u_both", region="guangzhou", district="tianhe")

    meals = [step for step in status.timeline if step.type == "meal"]
    assert len([step for step in meals if step.meal_slot == "lunch"]) == 1
    assert len([step for step in meals if step.meal_slot == "dinner"]) == 1
    assert len(meals) == 2


def test_explicit_no_meal_request_skips_auto_generated_meals():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_no_meal",
            raw_text="afternoon outing, no meal needed",
            form_data={"location": "tianhe", "party_size": 1, "start_time": "16:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    for _ in range(3):
        agent.generate_node(GenerateNodeRequest(user_id="u_no_meal", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe"))
    status = agent.tree_status(response.plan_id, user_id="u_no_meal", region="guangzhou", district="tianhe")

    assert not any(step.type == "meal" for step in status.timeline)


def test_meal_node_options_are_same_meal_slot_only():
    agent = make_agent()
    response = agent.plan(
        PlanRequest(
            user_id="u_meal_options",
            raw_text="arrange dinner first, then walk",
            form_data={"location": "tianhe", "party_size": 2, "start_time": "18:00", "duration_hours": 5},
            region="guangzhou",
            district="tianhe",
        )
    )
    for _ in range(3):
        agent.generate_node(GenerateNodeRequest(user_id="u_meal_options", plan_id=response.plan_id, parent_node_id="n_root", region="guangzhou", district="tianhe"))
    status = agent.tree_status(response.plan_id, user_id="u_meal_options", region="guangzhou", district="tianhe")

    meal_step = next(step for step in status.timeline if step.type == "meal")
    agent.generate_node(
        GenerateNodeRequest(
            user_id="u_meal_options",
            plan_id=response.plan_id,
            parent_node_id=meal_step.node_id,
            region="guangzhou",
            district="tianhe",
        )
    )
    status = agent.tree_status(response.plan_id, user_id="u_meal_options", region="guangzhou", district="tianhe")
    meal_step = next(step for step in status.timeline if step.type == "meal")
    parent = status.tree.nodes[meal_step.node_id]
    child_nodes = [status.tree.nodes[node_id] for node_id in parent.children_ids]

    assert meal_step.meal_slot == "dinner"
    assert all(node.step.type == "meal" for node in child_nodes if node.step)
    assert all(node.step.meal_slot == "dinner" for node in child_nodes if node.step)
    parent_resource = agent._resource_by_step(parent.step)
    assert parent_resource
    for node in child_nodes:
        resource = agent._resource_by_step(node.step)
        assert resource
        assert agent._is_full_meal_restaurant(resource)
        assert "霸王茶姬" not in resource["name"]
        distance = agent._resource_distance_m(parent_resource, resource)
        assert distance is not None
        assert distance <= 1500
