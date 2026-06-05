from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from pathlib import Path
from typing import Any

from .config import PROJECT_ROOT


class PlanCache:
    def __init__(self, path: str, enabled: bool = True, ttl_seconds: int = 300):
        self.enabled = enabled
        cache_path = Path(path)
        if not cache_path.is_absolute():
            cache_path = PROJECT_ROOT / cache_path
        self.path = cache_path
        self.ttl_seconds = ttl_seconds
        self._memory: dict[str, tuple[float, Any]] = {}
        if self.enabled:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._init_db()

    def build_request_signature(self, request, parsed, region: str, district: str, profile: dict) -> dict[str, Any]:
        parsed_payload = parsed.model_dump(mode="json") if hasattr(parsed, "model_dump") else dict(parsed or {})
        payload = {
            "raw_text": self._normalize_text(getattr(request, "raw_text", "")),
            "form_data": self._stable(getattr(request, "form_data", {}) or {}),
            "region": region,
            "district": district,
            "scene_type": parsed_payload.get("scene_type"),
            "budget_level": parsed_payload.get("budget_level"),
            "party_size": parsed_payload.get("party_size"),
            "duration_hours": parsed_payload.get("duration_hours"),
            "activity_preferences": sorted(parsed_payload.get("activity_preferences") or []),
            "diet_preferences": sorted(parsed_payload.get("diet_preferences") or []),
        }
        text_parts = [
            payload["raw_text"],
            json.dumps(payload["form_data"], ensure_ascii=False, sort_keys=True),
            str(payload.get("scene_type") or ""),
            str(payload.get("budget_level") or ""),
            " ".join(payload.get("activity_preferences") or []),
            " ".join(payload.get("diet_preferences") or []),
        ]
        tokens = sorted(set(self._tokens(" ".join(text_parts))))
        profile_tokens = sorted(set(self._tokens(json.dumps(profile.get("preferences", {}), ensure_ascii=False))))
        return {
            "request_hash": self._hash(payload),
            "request_tokens": tokens,
            "profile_hash": self._hash(profile.get("preferences", {})),
            "profile_tokens": profile_tokens,
            "scene_type": payload.get("scene_type") or "",
            "budget_level": payload.get("budget_level") or "",
            "region": region,
            "district": district,
        }

    def upsert_account_signature(self, user_id: str, region: str, district: str, signature: dict[str, Any]) -> None:
        if not self.enabled:
            return
        cache_key = f"account:{user_id}:{region}:{district}"
        self._set_l1(cache_key, signature)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO account_signatures(user_id, region, district, profile_hash, profile_tokens_json, updated_at)
                VALUES(?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, region, district) DO UPDATE SET
                    profile_hash=excluded.profile_hash,
                    profile_tokens_json=excluded.profile_tokens_json,
                    updated_at=excluded.updated_at
                """,
                (
                    user_id,
                    region,
                    district,
                    signature.get("profile_hash", ""),
                    json.dumps(signature.get("profile_tokens", []), ensure_ascii=False),
                    self._now(),
                ),
            )

    def find_same_user_accepted(self, user_id: str, signature: dict[str, Any], limit: int = 3) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        cache_key = f"same:{user_id}:{signature.get('request_hash')}"
        cached = self._get_l1(cache_key)
        if cached is not None:
            return cached
        rows = self._accepted_rows(where="user_id = ?", params=(user_id,))
        matches = self._rank_matches(rows, signature, same_user=True, limit=limit)
        self._set_l1(cache_key, matches)
        return matches

    def find_similar_accepted(self, user_id: str, signature: dict[str, Any], limit: int = 3) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        cache_key = f"similar:{user_id}:{signature.get('request_hash')}"
        cached = self._get_l1(cache_key)
        if cached is not None:
            return cached
        rows = self._accepted_rows(where="user_id <> ?", params=(user_id,))
        matches = self._rank_matches(rows, signature, same_user=False, limit=limit)
        self._set_l1(cache_key, matches)
        return matches

    def index_plan(self, snapshot: dict, user_id: str, region: str, district: str, signature: dict[str, Any], accepted: bool = False) -> None:
        if not self.enabled:
            return
        self._memory.clear()
        plan_id = str(snapshot.get("plan_id") or "")
        if not plan_id:
            return
        digest = self._digest_snapshot(snapshot)
        venue_ids = self._venue_ids(snapshot)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO plan_signatures(
                    plan_id, user_id, region, district, request_hash, request_tokens_json,
                    scene_type, accepted, venue_ids_json, digest_json, created_at, updated_at
                )
                VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(plan_id, user_id) DO UPDATE SET
                    region=excluded.region,
                    district=excluded.district,
                    request_hash=excluded.request_hash,
                    request_tokens_json=excluded.request_tokens_json,
                    scene_type=excluded.scene_type,
                    accepted=max(plan_signatures.accepted, excluded.accepted),
                    venue_ids_json=excluded.venue_ids_json,
                    digest_json=excluded.digest_json,
                    updated_at=excluded.updated_at
                """,
                (
                    plan_id,
                    user_id,
                    region,
                    district,
                    signature.get("request_hash", ""),
                    json.dumps(signature.get("request_tokens", []), ensure_ascii=False),
                    signature.get("scene_type", ""),
                    1 if accepted else 0,
                    json.dumps(venue_ids, ensure_ascii=False),
                    json.dumps(digest, ensure_ascii=False),
                    snapshot.get("created_at") or self._now(),
                    self._now(),
                ),
            )

    def mark_plan_accepted(self, plan_id: str, user_id: str, region: str, district: str, snapshot: dict | None = None) -> None:
        if not self.enabled:
            return
        self._memory.clear()
        existing = self.get_plan_signature(plan_id, user_id)
        if not existing and snapshot:
            signature = (snapshot.get("cache") or {}).get("request_signature") or {
                "request_hash": f"feedback:{plan_id}",
                "request_tokens": [],
                "scene_type": "",
            }
            self.index_plan(snapshot, user_id, region, district, signature, accepted=True)
            return
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO plan_signatures(
                    plan_id, user_id, region, district, request_hash, request_tokens_json,
                    scene_type, accepted, venue_ids_json, digest_json, created_at, updated_at
                )
                VALUES(?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?)
                ON CONFLICT(plan_id, user_id) DO UPDATE SET
                    accepted=1,
                    updated_at=excluded.updated_at
                """,
                (
                    plan_id,
                    user_id,
                    region,
                    district,
                    (existing or {}).get("request_hash") or f"feedback:{plan_id}",
                    (existing or {}).get("request_tokens_json") or "[]",
                    (existing or {}).get("scene_type") or "",
                    (existing or {}).get("venue_ids_json") or "[]",
                    (existing or {}).get("digest_json") or json.dumps({"plan_id": plan_id}, ensure_ascii=False),
                    self._now(),
                    self._now(),
                ),
            )

    def get_plan_signature(self, plan_id: str, user_id: str) -> dict[str, Any] | None:
        if not self.enabled:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM plan_signatures WHERE plan_id = ? AND user_id = ?",
                (plan_id, user_id),
            ).fetchone()
        return dict(row) if row else None

    def rebuild_from_memory(self, memory) -> int:
        if not self.enabled:
            return 0
        cache_key = f"rebuilt:{memory.base}"
        if self._get_l1(cache_key):
            return 0
        plans_dir = memory.base / "plans"
        if not plans_dir.exists():
            return 0
        count = 0
        for path in plans_dir.glob("p_*.json"):
            try:
                snapshot = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            signature = (snapshot.get("cache") or {}).get("request_signature")
            if not signature:
                continue
            accepted = bool((snapshot.get("cache") or {}).get("accepted"))
            self.index_plan(snapshot, memory.user_id, memory.region, memory.district, signature, accepted=accepted)
            count += 1
        self._set_l1(cache_key, True)
        return count

    def _accepted_rows(self, where: str, params: tuple[Any, ...]) -> list[sqlite3.Row]:
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM plan_signatures WHERE accepted = 1 AND {where} ORDER BY updated_at DESC LIMIT 80",
                params,
            ).fetchall()
        return rows

    def _rank_matches(self, rows: list[sqlite3.Row], signature: dict[str, Any], same_user: bool, limit: int) -> list[dict[str, Any]]:
        request_hash = signature.get("request_hash")
        request_tokens = set(signature.get("request_tokens") or [])
        scene_type = signature.get("scene_type") or ""
        region = signature.get("region") or ""
        district = signature.get("district") or ""
        threshold = 0.45 if same_user else 0.35
        matches = []
        for row in rows:
            row_tokens = set(json.loads(row["request_tokens_json"] or "[]"))
            score = self._jaccard(request_tokens, row_tokens)
            if request_hash and request_hash == row["request_hash"]:
                score = 1.0
            if scene_type and scene_type == row["scene_type"]:
                score += 0.12
            if region and region == row["region"]:
                score += 0.08
            if district and district == row["district"]:
                score += 0.05
            if score < threshold:
                continue
            digest = json.loads(row["digest_json"] or "{}")
            matches.append(
                {
                    "plan_id": row["plan_id"],
                    "user_id": row["user_id"],
                    "score": round(min(score, 1.0), 4),
                    "venue_ids": json.loads(row["venue_ids_json"] or "[]"),
                    "digest": digest,
                }
            )
        matches.sort(key=lambda item: item["score"], reverse=True)
        return matches[:limit]

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS account_signatures(
                    user_id TEXT NOT NULL,
                    region TEXT NOT NULL,
                    district TEXT NOT NULL,
                    profile_hash TEXT NOT NULL,
                    profile_tokens_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(user_id, region, district)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS plan_signatures(
                    plan_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    region TEXT NOT NULL,
                    district TEXT NOT NULL,
                    request_hash TEXT NOT NULL,
                    request_tokens_json TEXT NOT NULL,
                    scene_type TEXT NOT NULL,
                    accepted INTEGER NOT NULL DEFAULT 0,
                    venue_ids_json TEXT NOT NULL,
                    digest_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(plan_id, user_id)
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_plan_signatures_lookup ON plan_signatures(accepted, user_id, scene_type)")

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def _get_l1(self, key: str) -> Any | None:
        value = self._memory.get(key)
        if not value:
            return None
        expires_at, payload = value
        if expires_at < time.time():
            self._memory.pop(key, None)
            return None
        return payload

    def _set_l1(self, key: str, payload: Any) -> None:
        self._memory[key] = (time.time() + self.ttl_seconds, payload)

    def _digest_snapshot(self, snapshot: dict) -> dict[str, Any]:
        tree = snapshot.get("tree") or {}
        nodes = tree.get("nodes") or {}
        child_summaries = []
        for node in nodes.values():
            if not isinstance(node, dict) or node.get("depth") not in {1, 2}:
                continue
            child_summaries.append(
                {
                    "title": node.get("title", "")[:40],
                    "summary": node.get("summary", "")[:80],
                    "direction_hint": node.get("direction_hint", "")[:40],
                }
            )
            if len(child_summaries) >= 6:
                break
        root = snapshot.get("root_node") or nodes.get(tree.get("root_node_id") or "n_root") or {}
        return {
            "plan_id": snapshot.get("plan_id"),
            "title": root.get("title") or snapshot.get("title") or snapshot.get("plan_id"),
            "summary": root.get("summary", "")[:120],
            "children": child_summaries,
        }

    def _venue_ids(self, snapshot: dict) -> list[str]:
        venues = set()
        tree = snapshot.get("tree") or {}
        for node in (tree.get("nodes") or {}).values():
            if not isinstance(node, dict):
                continue
            step = node.get("step") or {}
            for key in ("poi_id", "restaurant_id"):
                if step.get(key):
                    venues.add(str(step[key]))
        for step in snapshot.get("timeline") or []:
            for key in ("poi_id", "restaurant_id"):
                if isinstance(step, dict) and step.get(key):
                    venues.add(str(step[key]))
        return sorted(venues)

    def _stable(self, value: Any) -> Any:
        if isinstance(value, dict):
            return {key: self._stable(value[key]) for key in sorted(value)}
        if isinstance(value, list):
            return [self._stable(item) for item in value]
        return value

    def _hash(self, payload: Any) -> str:
        text = json.dumps(self._stable(payload), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def _tokens(self, text: str) -> list[str]:
        normalized = self._normalize_text(text)
        return re.findall(r"[a-z0-9_]+|[\u4e00-\u9fff]", normalized)

    def _normalize_text(self, text: str) -> str:
        return re.sub(r"\s+", " ", str(text or "").strip().lower())

    def _jaccard(self, left: set[str], right: set[str]) -> float:
        if not left or not right:
            return 0.0
        return len(left & right) / len(left | right)

    def _now(self) -> str:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
