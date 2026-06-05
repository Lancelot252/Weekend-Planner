# 测试排序器：验证评分分解和降序排列
from src.config import AgentConfig
from src.models import CandidatePlan, ParsedConstraint, PlanStep
from src.planner import Planner
from src.ranker import Ranker
from src.tools import MockToolProvider
from tests.fakes import FakeLLMClient

# 验证排序后首项得分 > 0，breakdown 非空，列表严格降序
def test_ranker_assigns_score_breakdown_and_sorts():
    constraint = ParsedConstraint(
        scene_type="family",
        party_size=3,
        members=[{"role": "self"}, {"role": "child", "age": 5}],
        start_time="14:00",
        location="珠江新城",
    )
    candidates = Planner(MockToolProvider(), AgentConfig(candidate_count=2), FakeLLMClient()).generate(
        constraint, [], region="guangzhou", district="tianhe", profile={"preferences": {}}
    )

    ranked = Ranker().score_and_sort(candidates, constraint)

    assert ranked[0].score > 0
    assert ranked[0].score_breakdown is not None
    assert ranked == sorted(ranked, key=lambda item: item.score, reverse=True)


def test_ranker_prefers_prompt_and_scene_fit_over_raw_llm_score():
    constraint = ParsedConstraint(
        raw_text="今天带孩子做亲子活动，晚餐要减脂健康",
        scene_type="family",
        party_size=3,
        diet_preferences=["减脂", "健康"],
        activity_preferences=["亲子"],
        budget_level="medium",
    )
    wrong_scene = CandidatePlan(
        candidate_id="c_wrong",
        title="高分小酒馆朋友聚会",
        score=96,
        summary="适合朋友聚会和夜间小酒馆",
        timeline=[
            PlanStep(
                step_id="s_1",
                time="18:00-20:00",
                type="restaurant",
                title="小酒馆",
                detail="多人聚会，环境很吵",
                merchant_evaluation={"taste_quality": 90, "price_value": 80, "party_fit": 40},
            )
        ],
    )
    scene_fit = CandidatePlan(
        candidate_id="c_fit",
        title="亲子科学中心和健康减脂晚餐",
        score=72,
        summary="适合孩子的亲子活动，晚餐匹配减脂健康需求",
        timeline=[
            PlanStep(
                step_id="s_1",
                time="14:00-16:00",
                type="activity",
                title="亲子科学中心",
                detail="适合孩子的室内亲子活动",
            ),
            PlanStep(
                step_id="s_2",
                time="17:30-18:30",
                type="restaurant",
                title="健康轻食餐厅",
                detail="提供减脂和儿童友好的健康晚餐",
                merchant_evaluation={
                    "taste_quality": 82,
                    "price_value": 78,
                    "distance_convenience": 80,
                    "queue_reservation": 75,
                    "service_stability": 82,
                    "environment_fit": 88,
                    "dietary_match": 95,
                    "party_fit": 92,
                },
            ),
        ],
    )

    ranked = Ranker().score_and_sort([wrong_scene, scene_fit], constraint)

    assert ranked[0].candidate_id == "c_fit"
    assert ranked[0].score > ranked[1].score


def test_ranker_uses_multimode_transport_as_key_score():
    constraint = ParsedConstraint(
        raw_text="带孩子轻松安排，交通不要太折腾",
        scene_type="family",
        party_size=3,
        max_distance_km=4,
    )
    easy_transport = {
        "recommended_mode": "walk",
        "map_provider": "demo_map_v1",
        "confidence": "high",
        "origin_name": "中关村",
        "destination_name": "儿童书店",
        "options": [
            {
                "mode": "taxi",
                "duration_minutes": 8,
                "distance_km": 0.9,
                "estimated_cost": 16,
                "traffic_level": "medium",
                "route_summary": "短途打车。",
                "is_recommended": False,
                "reason": "省体力。",
            },
            {
                "mode": "walk",
                "duration_minutes": 12,
                "distance_km": 0.9,
                "estimated_cost": 0,
                "traffic_level": "low",
                "route_summary": "步行接驳。",
                "is_recommended": True,
                "reason": "距离可步行。",
            },
        ],
    }
    hard_transport = {
        "recommended_mode": "taxi",
        "map_provider": "demo_map_v1",
        "confidence": "high",
        "origin_name": "中关村",
        "destination_name": "远距离餐厅",
        "options": [
            {
                "mode": "taxi",
                "duration_minutes": 48,
                "distance_km": 8.0,
                "estimated_cost": 68,
                "traffic_level": "high",
                "route_summary": "高峰跨商圈。",
                "is_recommended": True,
                "reason": "省体力但波动较大。",
            },
            {
                "mode": "walk",
                "duration_minutes": 110,
                "distance_km": 8.0,
                "estimated_cost": 0,
                "traffic_level": "low",
                "route_summary": "步行耗时过长。",
                "is_recommended": False,
                "reason": "不适合当前节奏。",
            },
        ],
    }
    easy = CandidatePlan(
        candidate_id="c_easy",
        title="亲子书店轻逛",
        score=70,
        summary="亲子活动，动线轻松",
        timeline=[
            PlanStep(
                step_id="s_easy",
                time="14:00-15:00",
                type="activity",
                title="儿童书店",
                detail="亲子阅读",
                transport_from_parent=easy_transport,
            )
        ],
    )
    hard = CandidatePlan(
        candidate_id="c_hard",
        title="远距离亲子活动",
        score=70,
        summary="亲子活动，但跨商圈",
        timeline=[
            PlanStep(
                step_id="s_hard",
                time="14:00-15:00",
                type="activity",
                title="远距离餐厅",
                detail="亲子活动",
                transport_from_parent=hard_transport,
            )
        ],
    )

    ranked = Ranker().score_and_sort([hard, easy], constraint)

    assert ranked[0].candidate_id == "c_easy"
    assert ranked[0].score_breakdown.distance_transport > ranked[1].score_breakdown.distance_transport


def test_ranker_uses_behavior_profile_as_tiebreaker():
    constraint = ParsedConstraint(
        raw_text="å®‰æŽ’ä¸€ä¸ªåŠå¤©è¡Œç¨‹",
        scene_type="solo",
        behavior_profile={
            "code": "QEMT",
            "type_name": "城市探索型",
            "confidence": 80,
            "axes": [
                {"key": "social_energy", "label": "社交能量", "low_label": "安静独处", "high_label": "社交同行", "value": 30},
                {"key": "novelty_seeking", "label": "探索偏好", "low_label": "熟悉稳妥", "high_label": "探索新鲜", "value": 92},
                {"key": "mobility_flex", "label": "移动弹性", "low_label": "近场省力", "high_label": "跨区移动", "value": 88},
                {"key": "friction_tolerance", "label": "摩擦容忍", "low_label": "低等待低复杂", "high_label": "可排队可折腾", "value": 70},
            ],
        },
    )
    stable = CandidatePlan(
        candidate_id="c_stable",
        title="熟悉商场轻松吃饭",
        score=76,
        summary="稳妥、短距离、少排队",
        timeline=[PlanStep(step_id="s_1", time="14:00-16:00", type="activity", title="熟悉商场", detail="稳妥放松")],
    )
    explore = CandidatePlan(
        candidate_id="c_explore",
        title="胡同 citywalk 和历史展览",
        score=76,
        summary="探索新鲜街区，包含艺术展览和城市感路线",
        timeline=[PlanStep(step_id="s_2", time="14:00-16:00", type="activity", title="历史胡同", detail="citywalk 探索 新鲜 艺术")],
    )

    ranked = Ranker().score_and_sort([stable, explore], constraint)

    assert ranked[0].candidate_id == "c_explore"
    assert ranked[0].score_breakdown.surprise >= ranked[1].score_breakdown.surprise
