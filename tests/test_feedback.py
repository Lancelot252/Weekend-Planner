# 测试反馈与 RL：验证用户反馈触发策略权重更新
from uuid import uuid4

from src.agent import Agent
from src.config import AppConfig, MemoryConfig
from src.models import FeedbackRequest, MemoryUpdateRequest, MemoryUserRequest

# 正面反馈后确认 status=ok 且权重之和为 1.0
def test_feedback_updates_policy_and_history():
    base_dir = f"memory/test_{uuid4().hex}"
    agent = Agent(
        AppConfig(
            memory=MemoryConfig(
                base_dir=base_dir,
                rl_policy_path=f"{base_dir}/global/rl_policy.json",
            )
        )
    )

    result = agent.feedback(
        FeedbackRequest(
            user_id="u_test",
            plan_id="p_test",
            selected_candidate_id="c_001",
            user_action="selected",
            reward_detail={"accepted_first_choice": True, "final_rating": 5},
        )
    )

    assert result.status == "ok"
    assert round(sum(result.rl_update.ranking_weights.values()), 2) == 1.0
    indexed = agent.plan_cache.get_plan_signature("p_test", "u_test")
    assert indexed is not None
    assert indexed["accepted"] == 1


def test_trip_feedback_updates_snapshot_and_review_history_only_for_neutral_feedback():
    base_dir = f"memory/test_{uuid4().hex}"
    agent = Agent(
        AppConfig(
            memory=MemoryConfig(
                base_dir=base_dir,
                rl_policy_path=f"{base_dir}/global/rl_policy.json",
            )
        )
    )
    plan_memory = agent._memory("guangzhou", "tianhe", "u_test")
    plan_memory.save_plan_snapshot(
        "p_trip",
        {"plan_id": "p_trip", "title": "天河历史行程", "timeline": [{"title": "公园"}]},
    )

    agent.feedback(
        FeedbackRequest(
            user_id="u_test",
            plan_id="p_trip",
            user_action="trip_reviewed",
            region="guangzhou",
            district="tianhe",
            reward_detail={
                "source": "trip_history",
                "final_rating": 4,
                "tags": ["餐厅满意"],
                "comment": "餐厅满意",
            },
        )
    )

    snapshot = plan_memory.read_plan_snapshot("p_trip")
    profile = agent.memory_profile(MemoryUserRequest(user_id="u_test", region="guangzhou", district="all"))
    recent = agent._account_profile_memory("guangzhou", "u_test").read_recent_history()

    assert snapshot["feedback_summary"]["rating"] == 4
    assert "餐厅满意" in snapshot["feedback_summary"]["tags"]
    assert any("餐厅满意" in item["text"] for item in profile["history"])
    assert recent == []


class FeedbackMemoryLLM:
    def parse_json(self, prompt: str, system: str = "") -> dict:
        return {
            "should_promote": True,
            "memory_text": "后续安排要优先选择安静餐厅，减少换乘和排队。",
            "confidence": 0.88,
            "scope": "long_term",
            "reason": "用户明确表达下次希望减少换乘和排队，适合作为长期偏好。",
            "preferences": {
                "food_add": ["安静餐厅"],
                "activity_add": ["少换乘"]
            },
            "style": {
                "distance": 35,
                "surprise": 42,
                "queue": 18
            },
            "evidence": ["用户评价提到餐厅太吵、换乘太多、排队久"]
        }


class NeutralFeedbackMemoryLLM:
    def parse_json(self, prompt: str, system: str = "") -> dict:
        return {
            "should_promote": False,
            "memory_text": "",
            "confidence": 0.4,
            "scope": "trip_only",
            "reason": "评价只描述本次满意度，没有可复用偏好。",
            "preferences": {},
            "style": {},
            "evidence": [],
        }


class LowConfidencePromoteLLM:
    def parse_json(self, prompt: str, system: str = "") -> dict:
        return {
            "should_promote": True,
            "memory_text": "后续规划可减少排队。",
            "confidence": 0.72,
            "scope": "long_term",
            "reason": "有一定排队偏好信号，但证据不足以自动改画像。",
            "preferences": {
                "activity_add": ["少排队"]
            },
            "style": {
                "queue": 12
            },
            "evidence": ["用户提到希望少排队"],
        }


class NullStylePromoteLLM:
    def parse_json(self, prompt: str, system: str = "") -> dict:
        return {
            "should_promote": True,
            "memory_text": "后续规划应优先选择少排队、少换乘的安静咖啡馆。",
            "confidence": 0.86,
            "scope": "long_term",
            "reason": "用户明确表达少排队、少换乘和安静偏好。",
            "preferences": {
                "activity_add": ["安静咖啡馆"]
            },
            "style": {
                "distance": None,
                "surprise": 45,
                "queue": None
            },
            "evidence": ["用户提到下次希望少排队、少换乘"],
        }


class RaisingFeedbackMemoryLLM:
    def parse_json(self, prompt: str, system: str = "") -> dict:
        raise RuntimeError("llm unavailable")


def test_trip_feedback_writes_raw_and_distilled_memory_and_updates_profile():
    base_dir = f"memory/test_{uuid4().hex}"
    agent = Agent(
        AppConfig(
            memory=MemoryConfig(
                base_dir=base_dir,
                rl_policy_path=f"{base_dir}/global/rl_policy.json",
            )
        )
    )
    agent.pro_llm_client = FeedbackMemoryLLM()
    plan_memory = agent._memory("guangzhou", "tianhe", "u_test")
    plan_memory.save_plan_snapshot(
        "p_trip",
        {
            "plan_id": "p_trip",
            "title": "天河晚餐行程",
            "timeline": [
                {"title": "粤菜晚餐", "type": "meal"},
                {"title": "商圈散步", "type": "activity"},
            ],
        },
    )

    result = agent.feedback(
        FeedbackRequest(
            user_id="u_test",
            plan_id="p_trip",
            user_action="trip_reviewed",
            region="guangzhou",
            district="tianhe",
            reward_detail={
                "source": "trip_history",
                "final_rating": 2,
                "tags": ["太吵", "换乘多"],
                "comment": "餐厅太吵，排队久，下次希望少换乘。",
            },
        )
    )

    profile = agent.memory_profile(MemoryUserRequest(user_id="u_test", region="guangzhou", district="all"))
    history = profile["history"]
    raw_items = [item for item in history if item.get("metadata", {}).get("kind") == "trip_feedback_raw"]
    distilled_items = [item for item in history if item.get("metadata", {}).get("kind") == "trip_feedback_distilled"]

    assert result.memory_update["raw_saved"] is True
    assert result.memory_update["distilled_saved"] is True
    assert result.memory_update["profile_updated"] is True
    assert raw_items and "餐厅太吵" in raw_items[-1]["text"]
    assert distilled_items and "安静餐厅" in distilled_items[-1]["text"]
    assert raw_items[-1]["metadata"]["memory_effect"] == "review_only"
    assert raw_items[-1]["metadata"]["promotion_status"] == "auto_promoted"
    assert raw_items[-1]["metadata"]["linked_memory_id"] == distilled_items[-1]["id"]
    assert distilled_items[-1]["metadata"]["memory_effect"] == "active"
    assert distilled_items[-1]["metadata"]["promotion_score"] >= 0.8
    assert profile["style"]["queue"] == 18
    assert "安静餐厅" in profile["preferences"]["food"]
    assert "少换乘" in profile["preferences"]["activity"]


def test_neutral_trip_feedback_saves_review_without_long_term_memory():
    base_dir = f"memory/test_{uuid4().hex}"
    agent = Agent(
        AppConfig(
            memory=MemoryConfig(
                base_dir=base_dir,
                rl_policy_path=f"{base_dir}/global/rl_policy.json",
            )
        )
    )
    agent.pro_llm_client = NeutralFeedbackMemoryLLM()
    plan_memory = agent._memory("guangzhou", "tianhe", "u_test")
    plan_memory.save_plan_snapshot("p_neutral", {"plan_id": "p_neutral", "title": "普通评价行程"})

    result = agent.feedback(
        FeedbackRequest(
            user_id="u_test",
            plan_id="p_neutral",
            user_action="trip_reviewed",
            region="guangzhou",
            district="tianhe",
            reward_detail={
                "source": "trip_history",
                "final_rating": 4,
                "tags": ["餐厅满意"],
                "comment": "这次不错。",
            },
        )
    )

    profile = agent.memory_profile(MemoryUserRequest(user_id="u_test", region="guangzhou", district="all"))
    history = profile["history"]
    recent = agent._account_profile_memory("guangzhou", "u_test").read_recent_history()

    assert result.memory_update["review_saved"] is True
    assert result.memory_update["memory_promoted"] is False
    assert result.memory_update["promotion_status"] == "review_only"
    assert result.memory_update["profile_updated"] is False
    assert len([item for item in history if item.get("metadata", {}).get("kind") == "trip_feedback_raw"]) == 1
    assert not [item for item in history if item.get("metadata", {}).get("kind") == "trip_feedback_distilled"]
    assert recent == []


def test_low_confidence_promoted_memory_does_not_update_structured_profile():
    base_dir = f"memory/test_{uuid4().hex}"
    agent = Agent(
        AppConfig(
            memory=MemoryConfig(
                base_dir=base_dir,
                rl_policy_path=f"{base_dir}/global/rl_policy.json",
            )
        )
    )
    agent.pro_llm_client = LowConfidencePromoteLLM()
    plan_memory = agent._memory("guangzhou", "tianhe", "u_test")
    plan_memory.save_plan_snapshot("p_low_conf", {"plan_id": "p_low_conf", "title": "低置信行程"})

    result = agent.feedback(
        FeedbackRequest(
            user_id="u_test",
            plan_id="p_low_conf",
            user_action="trip_reviewed",
            region="guangzhou",
            district="tianhe",
            reward_detail={
                "source": "trip_history",
                "final_rating": 4,
                "tags": ["少排队"],
                "comment": "下次希望少排队。",
            },
        )
    )

    profile = agent.memory_profile(MemoryUserRequest(user_id="u_test", region="guangzhou", district="all"))
    distilled_items = [item for item in profile["history"] if item.get("metadata", {}).get("kind") == "trip_feedback_distilled"]

    assert result.memory_update["memory_promoted"] is True
    assert result.memory_update["promotion_status"] == "auto_promoted"
    assert result.memory_update["profile_updated"] is False
    assert distilled_items[-1]["metadata"]["memory_effect"] == "active"
    assert "少排队" not in profile["preferences"]["activity"]


def test_high_confidence_memory_skips_invalid_style_values_without_failing():
    base_dir = f"memory/test_{uuid4().hex}"
    agent = Agent(
        AppConfig(
            memory=MemoryConfig(
                base_dir=base_dir,
                rl_policy_path=f"{base_dir}/global/rl_policy.json",
            )
        )
    )
    agent.pro_llm_client = NullStylePromoteLLM()
    plan_memory = agent._memory("guangzhou", "tianhe", "u_test")
    plan_memory.save_plan_snapshot("p_null_style", {"plan_id": "p_null_style", "title": "空画像值行程"})

    result = agent.feedback(
        FeedbackRequest(
            user_id="u_test",
            plan_id="p_null_style",
            user_action="trip_reviewed",
            region="guangzhou",
            district="tianhe",
            reward_detail={
                "source": "trip_history",
                "final_rating": 5,
                "tags": ["少排队", "少换乘"],
                "comment": "下次希望少排队、少换乘，优先安排安静咖啡馆。",
            },
        )
    )

    profile = agent.memory_profile(MemoryUserRequest(user_id="u_test", region="guangzhou", district="all"))
    distilled_items = [item for item in profile["history"] if item.get("metadata", {}).get("kind") == "trip_feedback_distilled"]

    assert result.status == "ok"
    assert result.memory_update["memory_promoted"] is True
    assert result.memory_update["profile_updated"] is True
    assert distilled_items[-1]["metadata"]["memory_effect"] == "active"
    assert profile["style"]["surprise"] == 45
    assert profile["style"]["distance"] != ""
    assert profile["style"]["queue"] != ""


def test_manual_promote_review_creates_active_memory_and_is_idempotent():
    base_dir = f"memory/test_{uuid4().hex}"
    agent = Agent(
        AppConfig(
            memory=MemoryConfig(
                base_dir=base_dir,
                rl_policy_path=f"{base_dir}/global/rl_policy.json",
            )
        )
    )
    agent.pro_llm_client = FeedbackMemoryLLM()
    account_memory = agent._account_profile_memory("guangzhou", "u_test")
    raw = account_memory.append_history_item(
        "历史行程《晚餐》真实评价；2星；标签：太吵、换乘多；评价：下次希望少换乘、少排队。",
        {
            "kind": "trip_feedback_raw",
            "type": "trip_feedback",
            "source": "trip_history",
            "plan_id": "p_manual",
            "rating": 2,
            "tags": ["太吵", "换乘多"],
            "comment": "下次希望少换乘、少排队。",
            "memory_effect": "review_only",
            "promotion_status": "review_only",
        },
    )

    first = agent.promote_memory_history(
        MemoryUpdateRequest(
            user_id="u_test",
            region="guangzhou",
            district="all",
            history_id=raw["id"],
        )
    )
    second = agent.promote_memory_history(
        MemoryUpdateRequest(
            user_id="u_test",
            region="guangzhou",
            district="all",
            history_id=raw["id"],
        )
    )

    distilled_items = [
        item for item in second["history"]
        if item.get("metadata", {}).get("kind") == "trip_feedback_distilled"
    ]
    raw_item = next(item for item in second["history"] if item["id"] == raw["id"])
    recent = account_memory.read_recent_history()

    assert first["history"] == second["history"]
    assert len(distilled_items) == 1
    assert distilled_items[0]["metadata"]["memory_effect"] == "active"
    assert distilled_items[0]["metadata"]["promotion_status"] == "manual_promoted"
    assert raw_item["metadata"]["linked_memory_id"] == distilled_items[0]["id"]
    assert any("安静餐厅" in item["text"] for item in recent)


def test_trip_feedback_memory_paused_only_updates_trip_snapshot():
    base_dir = f"memory/test_{uuid4().hex}"
    agent = Agent(
        AppConfig(
            memory=MemoryConfig(
                base_dir=base_dir,
                rl_policy_path=f"{base_dir}/global/rl_policy.json",
            )
        )
    )
    account_memory = agent._account_profile_memory("guangzhou", "u_test")
    account_memory.update_privacy(memory_paused=True)
    plan_memory = agent._memory("guangzhou", "tianhe", "u_test")
    plan_memory.save_plan_snapshot("p_paused", {"plan_id": "p_paused", "title": "暂停记忆行程"})

    result = agent.feedback(
        FeedbackRequest(
            user_id="u_test",
            plan_id="p_paused",
            user_action="trip_reviewed",
            region="guangzhou",
            district="tianhe",
            reward_detail={
                "source": "trip_history",
                "final_rating": 4,
                "tags": ["餐厅满意"],
                "comment": "这次不错。",
            },
        )
    )

    snapshot = plan_memory.read_plan_snapshot("p_paused")
    profile = agent.memory_profile(MemoryUserRequest(user_id="u_test", region="guangzhou", district="all"))

    assert snapshot["feedback_summary"]["rating"] == 4
    assert result.memory_update["skipped_due_to_memory_paused"] is True
    assert result.memory_update["review_saved"] is False
    assert profile["history"] == []


def test_trip_feedback_distillation_fallback_keeps_feedback_flow_working():
    base_dir = f"memory/test_{uuid4().hex}"
    agent = Agent(
        AppConfig(
            memory=MemoryConfig(
                base_dir=base_dir,
                rl_policy_path=f"{base_dir}/global/rl_policy.json",
            )
        )
    )
    agent.pro_llm_client = RaisingFeedbackMemoryLLM()
    plan_memory = agent._memory("guangzhou", "tianhe", "u_test")
    plan_memory.save_plan_snapshot("p_fallback", {"plan_id": "p_fallback", "title": "兜底行程"})

    result = agent.feedback(
        FeedbackRequest(
            user_id="u_test",
            plan_id="p_fallback",
            user_action="trip_reviewed",
            region="guangzhou",
            district="tianhe",
            reward_detail={
                "source": "trip_history",
                "final_rating": 3,
                "tags": ["太赶"],
                "comment": "下次别这么赶。",
            },
        )
    )

    profile = agent.memory_profile(MemoryUserRequest(user_id="u_test", region="guangzhou", district="all"))
    distilled_items = [item for item in profile["history"] if item.get("metadata", {}).get("kind") == "trip_feedback_distilled"]

    assert result.status == "ok"
    assert result.memory_update["review_saved"] is True
    assert result.memory_update["memory_promoted"] is False
    assert result.memory_update["promotion_status"] == "llm_failed"
    assert result.memory_update["profile_updated"] is False
    assert not distilled_items
