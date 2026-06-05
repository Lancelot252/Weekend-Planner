# 测试文件记忆系统：验证方案快照与历史记录的持久化
from uuid import uuid4

from src.memory import Memory
from src.plan_cache import PlanCache

# 写入方案快照后读回，确保数据一致
def test_memory_saves_and_reads_plan_snapshot():
    memory = Memory(f"memory/test_{uuid4().hex}", "guangzhou", "tianhe", "u_test")
    plan = {"plan_id": "p_test", "candidates": [{"title": "测试计划", "timeline": []}]}

    memory.save_plan_snapshot("p_test", plan)

    assert memory.read_plan_snapshot("p_test") == plan

# 追加历史事件不会进入 Planner 最近记忆；计划详情仍从事件日志读取
def test_memory_recent_history_excludes_plain_feedback_events():
    memory = Memory(f"memory/test_{uuid4().hex}", "guangzhou", "tianhe", "u_test")

    memory.append_history_event({"type": "feedback_update", "plan_id": "p_test", "summary": "selected"})

    history = memory.read_recent_history()
    assert history == []


def test_memory_recent_history_merges_json_items_and_markdown_events():
    memory = Memory(f"memory/test_{uuid4().hex}", "guangzhou", "all", "u_test")

    memory.append_history_item(
        "历史行程反馈：少排队",
        {"kind": "trip_feedback_raw", "memory_effect": "review_only"},
    )
    memory.append_history_item(
        "后续规划应减少排队",
        {"kind": "trip_feedback_distilled", "memory_effect": "active"},
    )
    memory.append_history_event({"type": "feedback_update", "plan_id": "p_test", "summary": "selected"})

    history = memory.read_recent_history()

    assert [item["text"] for item in history] == ["后续规划应减少排队"]


def test_memory_preserves_legacy_distilled_items_without_rewriting():
    memory = Memory(f"memory/test_{uuid4().hex}", "guangzhou", "all", "u_test")
    quiet = memory.append_history_item(
        "后续安排要优先安静餐厅，减少排队",
        {"kind": "trip_feedback_distilled", "plan_id": "p_quiet"},
    )
    test_note = memory.append_history_item(
        "Codex真实链路测试：这次不错。",
        {"kind": "trip_feedback_distilled", "plan_id": "p_test"},
    )
    payload_before = memory._read_json_payload(memory._history_json_path(), [])

    first = memory.read_history_items()
    payload_after_first_read = memory._read_json_payload(memory._history_json_path(), [])
    second = memory.read_history_items()
    recent = memory.read_recent_history()
    quiet_item = next(item for item in second if item["id"] == quiet["id"])
    test_note_item = next(item for item in second if item["id"] == test_note["id"])

    assert first == second
    assert payload_before == payload_after_first_read
    assert "memory_effect" not in quiet_item["metadata"]
    assert "memory_effect" not in test_note_item["metadata"]
    assert [item["text"] for item in recent] == [
        "后续安排要优先安静餐厅，减少排队",
        "Codex真实链路测试：这次不错。",
    ]


def test_memory_history_items_keep_metadata_and_recompute_profile_after_edit_delete():
    memory = Memory(f"memory/test_{uuid4().hex}", "guangzhou", "all", "u_test")
    raw = memory.append_history_item(
        "历史行程《晚餐》真实评价：餐厅太吵",
        {"kind": "trip_feedback_raw", "plan_id": "p_trip"},
    )
    distilled = memory.append_history_item(
        "后续安排要优先安静餐厅",
        {"kind": "trip_feedback_distilled", "plan_id": "p_trip", "distilled_from": raw["id"], "memory_effect": "active"},
    )

    profile = memory.update_history_item(distilled["id"], "后续安排要优先安静餐厅，减少排队")
    updated = next(item for item in profile["history"] if item["id"] == distilled["id"])

    assert updated["metadata"]["kind"] == "trip_feedback_distilled"
    assert "减少排队" in updated["text"]
    assert profile["behavior_profile"]["confidence"] >= 50

    next_profile = memory.delete_history_item(raw["id"])

    assert all(item["id"] != raw["id"] for item in next_profile["history"])
    assert any(item["id"] == distilled["id"] for item in next_profile["history"])


def test_memory_reads_trip_history_across_districts():
    base_dir = f"memory/test_{uuid4().hex}"
    tianhe = Memory(base_dir, "guangzhou", "tianhe", "u_test")
    panyu = Memory(base_dir, "guangzhou", "panyu", "u_test")
    account = Memory(base_dir, "guangzhou", "all", "u_test")

    tianhe.save_plan_snapshot("p_tianhe", {"plan_id": "p_tianhe", "title": "天河半日游", "timeline": [{"title": "书店"}]})
    panyu.save_plan_snapshot("p_panyu", {"plan_id": "p_panyu", "title": "番禺轻松游", "timeline": [{"title": "公园"}]})
    tianhe.append_execution_event("p_tianhe", {"plan_id": "p_tianhe", "status": "success", "results": [], "summary": {}})
    tianhe.append_feedback_event("p_tianhe", {"reward_detail": {"final_rating": 5, "tags": ["少排队"], "comment": "满意"}})

    trips = account.read_trip_history()
    detail = account.read_trip_detail("p_tianhe")

    assert {trip["plan_id"] for trip in trips} == {"p_tianhe", "p_panyu"}
    assert detail["district"] == "tianhe"
    assert detail["execution_status"] == "success"
    assert detail["feedback_summary"]["rating"] == 5


def test_memory_computes_behavior_profile_and_recomputes_after_style_update():
    memory = Memory(f"memory/test_{uuid4().hex}", "guangzhou", "tianhe", "u_test")

    initial = memory.read_frontend_profile()
    updated = memory.update_style({"distance": 15, "surprise": 90, "queue": 70, "planning_style": "explore"})

    assert initial["behavior_profile"]["code"]
    assert len(initial["behavior_profile"]["axes"]) == 4
    assert updated["behavior_profile"]["code"] != initial["behavior_profile"]["code"]
    assert updated["behavior_profile"]["confidence"] >= initial["behavior_profile"]["confidence"]


def test_memory_reads_boolean_privacy_flags_from_json_account_payload():
    memory = Memory(f"memory/test_{uuid4().hex}", "guangzhou", "tianhe", "u_test")
    memory._ensure_user_files()
    memory._write_json_payload(
        memory._account_json_path(),
        {
            **memory._default_account_payload(),
            "memory_paused": True,
            "local_only": False,
        },
    )

    profile = memory.read_frontend_profile()

    assert profile["privacy"]["memory_paused"] is True
    assert profile["privacy"]["local_only"] is False


def test_plan_cache_rebuild_does_not_change_plan_snapshot():
    base_dir = f"memory/test_{uuid4().hex}"
    memory = Memory(base_dir, "guangzhou", "tianhe", "u_test")
    cache = PlanCache(f"{base_dir}/cache/plan_memory.sqlite")
    signature = {
        "request_hash": "hash_001",
        "request_tokens": ["family", "dinner"],
        "scene_type": "family",
    }
    plan = {"plan_id": "p_test", "cache": {"request_signature": signature, "accepted": True}, "tree": {"nodes": {}}}

    memory.save_plan_snapshot("p_test", plan)
    cache.rebuild_from_memory(memory)

    assert memory.read_plan_snapshot("p_test") == plan
    assert cache.find_same_user_accepted("u_test", signature)
