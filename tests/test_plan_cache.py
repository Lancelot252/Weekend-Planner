from uuid import uuid4

from src.memory import Memory
from src.models import ParsedConstraint, PlanRequest
from src.plan_cache import PlanCache


def make_signature(cache: PlanCache, raw_text: str = "family indoor dinner") -> dict:
    request = PlanRequest(user_id="u_001", raw_text=raw_text, form_data={"party_size": 3})
    parsed = ParsedConstraint(
        raw_text=raw_text,
        scene_type="family",
        party_size=3,
        activity_preferences=["indoor", "family"],
        diet_preferences=["light"],
        budget_level="medium",
    )
    profile = {"preferences": {"activity": ["family"], "cuisine": ["light"]}}
    return cache.build_request_signature(request, parsed, "guangzhou", "tianhe", profile)


def make_snapshot(plan_id: str, signature: dict) -> dict:
    return {
        "plan_id": plan_id,
        "root_node": {"title": "Indoor family plan", "summary": "museum and dinner"},
        "tree": {
            "root_node_id": "n_root",
            "nodes": {
                "n_root": {"node_id": "n_root", "depth": 0, "title": "Indoor family plan", "summary": "museum and dinner"},
                "n_001": {
                    "node_id": "n_001",
                    "depth": 1,
                    "title": "Museum",
                    "summary": "quiet indoor activity",
                    "step": {"poi_id": "poi_001"},
                },
                "n_002": {
                    "node_id": "n_002",
                    "depth": 1,
                    "title": "Dinner",
                    "summary": "light restaurant",
                    "step": {"restaurant_id": "res_001"},
                },
            },
        },
        "cache": {"request_signature": signature, "accepted": True},
    }


def cache_path() -> str:
    return f"memory/test_{uuid4().hex}/plan_memory.sqlite"


def test_request_signature_is_stable():
    cache = PlanCache(cache_path())

    first = make_signature(cache)
    second = make_signature(cache)

    assert first["request_hash"] == second["request_hash"]
    assert first["request_tokens"] == second["request_tokens"]


def test_same_user_accepted_hit():
    cache = PlanCache(cache_path())
    signature = make_signature(cache)
    cache.index_plan(make_snapshot("p_001", signature), "u_001", "guangzhou", "tianhe", signature, accepted=True)

    hits = cache.find_same_user_accepted("u_001", signature)

    assert hits
    assert hits[0]["plan_id"] == "p_001"
    assert "poi_001" in hits[0]["venue_ids"]


def test_similar_cross_account_hit_is_desensitized():
    cache = PlanCache(cache_path())
    signature = make_signature(cache, "family indoor dinner")
    cache.index_plan(make_snapshot("p_001", signature), "u_002", "guangzhou", "tianhe", signature, accepted=True)
    current = make_signature(cache, "family indoor light dinner")

    hits = cache.find_similar_accepted("u_001", current)

    assert hits
    assert hits[0]["user_id"] == "u_002"
    assert "digest" in hits[0]
    assert "raw_text" not in hits[0]["digest"]


def test_rebuild_from_memory_indexes_existing_snapshots():
    base_dir = f"memory/test_{uuid4().hex}"
    memory = Memory(base_dir, "guangzhou", "tianhe", "u_001")
    cache = PlanCache(f"{base_dir}/plan_memory.sqlite")
    signature = make_signature(cache)
    snapshot = make_snapshot("p_001", signature)
    memory.save_plan_snapshot("p_001", snapshot)

    assert cache.rebuild_from_memory(memory) == 1

    hits = cache.find_same_user_accepted("u_001", signature)
    assert hits[0]["plan_id"] == "p_001"
