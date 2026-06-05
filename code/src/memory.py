from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import PROJECT_ROOT
from .models import BehaviorAxisScore, BehaviorTypeProfile, PlanTree, TreeNode


BEHAVIOR_AXIS_META = {
    "social_energy": ("社交能量", "安静独处", "社交同行"),
    "novelty_seeking": ("探索偏好", "熟悉稳妥", "探索新鲜"),
    "mobility_flex": ("移动弹性", "近场省力", "跨区移动"),
    "friction_tolerance": ("摩擦容忍", "低等待低复杂", "可排队可折腾"),
}


class Memory:
    def __init__(self, base_dir: str, region: str, district: str, user_id: str):
        self.user_id = user_id
        self.region = region
        self.district = district
        base_path = Path(base_dir)
        if not base_path.is_absolute():
            base_path = PROJECT_ROOT / base_path
        self.memory_root = base_path
        self.region_base = base_path / "regions" / region / district
        self.base = self.region_base / "users" / user_id

    def _account_json_path(self) -> Path:
        return self.base / "account.json"

    def _preferences_json_path(self) -> Path:
        return self.base / "preferences.json"

    def _personality_json_path(self) -> Path:
        return self.base / "personality.json"

    def _history_json_path(self) -> Path:
        return self.base / "history.json"

    def _onboarding_json_path(self) -> Path:
        return self.base / "onboarding.json"

    def _read_json_payload(self, path: Path, default: Any) -> Any:
        if not path.exists():
            return json.loads(json.dumps(default, ensure_ascii=False))
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return json.loads(json.dumps(default, ensure_ascii=False))
        if isinstance(default, dict) and isinstance(payload, dict):
            return payload
        if isinstance(default, list) and isinstance(payload, list):
            return payload
        return json.loads(json.dumps(default, ensure_ascii=False))

    def _write_json_payload(self, path: Path, payload: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_suffix(f".{os.getpid()}.tmp")
        temp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp_path, path)

    def _default_account_payload(self) -> dict:
        return {
            "user_id": self.user_id,
            "account": "",
            "display_name": self.user_id,
            "avatar_text": "",
            "account_style_label": "",
            "region": self.region,
            "district": self.district,
            "city_name": "",
            "district_name": "",
            "joined_at": "",
            "memory_paused": False,
            "local_only": True,
            "onboarding_completed": False,
        }

    def _default_preferences_payload(self) -> dict:
        return {
            "cuisine": ["light", "japanese", "healthy"],
            "activity": ["parent-child", "museum"],
            "budget_level": "medium",
            "max_distance_km": 8,
            "dietary": ["low-fat"],
            "scene_bias": "",
        }

    def _default_personality_payload(self) -> dict:
        return {
            "spontaneity": 0.3,
            "planning_style": "relaxed",
            "surprise_tolerance": 0.6,
            "social_orientation": "family_first",
            "distance": 70,
            "surprise": 45,
            "queue": 25,
            "behavior_profile": {
                "code": "QFNA",
                "type_name": "稳行策划型",
                "confidence": 50,
                "summary": "新账号默认按稳妥、低等待、近距离处理",
                "matching_hint": "当前请求优先，画像只用于排序微调",
                "evidence": ["default cold start"],
                "axes": [],
            },
        }

    def _default_onboarding_payload(self) -> dict:
        return {
            "completed": False,
            "completed_at": "",
            "answers": {},
        }

    def read_profile(self) -> dict:
        self._ensure_user_files()
        behavior_profile = self.read_behavior_profile()
        return {
            "user_id": self.user_id,
            "region": self.region,
            "district": self.district,
            "preferences": self.read_preferences(),
            "personality": self.read_personality(),
            "behavior_profile": behavior_profile.model_dump(mode="json"),
        }

    def seed_from_demo_user(self, user: dict) -> None:
        self.base.mkdir(parents=True, exist_ok=True)
        (self.base / "plans").mkdir(exist_ok=True)
        if self._account_json_path().exists():
            current = self._read_json_payload(self._account_json_path(), self._default_account_payload())
            if current.get("account") == user.get("account", ""):
                return

        profile = user.get("profile") or {}
        style = user.get("style") or {}
        privacy = user.get("privacy") or {}
        history = user.get("history") or []
        onboarding_completed = bool(user.get("onboarding_completed", True))
        self._write_json_payload(
            self._account_json_path(),
            {
                "user_id": self.user_id,
                "account": user.get("account", ""),
                "display_name": user.get("display_name", self.user_id),
                "avatar_text": user.get("avatar_text", ""),
                "account_style_label": user.get("account_style_label", ""),
                "region": user.get("region", self.region),
                "district": user.get("district", self.district),
                "city_name": user.get("city_name", ""),
                "district_name": user.get("district_name", ""),
                "joined_at": user.get("joined_at", ""),
                "memory_paused": bool(privacy.get("memory_paused", False)),
                "local_only": bool(privacy.get("local_only", True)),
                "onboarding_completed": onboarding_completed,
            },
        )
        self._write_json_payload(
            self._preferences_json_path(),
            {
                "cuisine": profile.get("cuisine") or [],
                "activity": profile.get("activity") or [],
                "budget_level": profile.get("budget_level", "medium"),
                "max_distance_km": profile.get("max_distance_km", 8),
                "dietary": profile.get("constraints") or [],
                "scene_bias": profile.get("scene_bias", ""),
            },
        )
        self._write_json_payload(
            self._personality_json_path(),
            {
                "spontaneity": 0.3,
                "planning_style": style.get("planning_style", "relaxed"),
                "surprise_tolerance": self._percent_to_ratio(style.get("surprise", 60)),
                "social_orientation": "family_first",
                "distance": style.get("distance", 70),
                "surprise": style.get("surprise", 45),
                "queue": style.get("queue", 25),
                "behavior_profile": user.get("behavior_profile") or self._default_personality_payload()["behavior_profile"],
            },
        )
        self._write_json_payload(
            self._history_json_path(),
            [
                {
                    "id": item.get("id") or item.get("history_id") or f"history-{index}",
                    "text": str(item.get("text") or item.get("summary") or item.get("feedback") or ""),
                    "created_at": item.get("created_at") or datetime.now(timezone.utc).isoformat(),
                }
                for index, item in enumerate(history)
            ],
        )
        self._write_json_payload(
            self._onboarding_json_path(),
            {
                "completed": onboarding_completed,
                "completed_at": user.get("joined_at", "") if onboarding_completed else "",
                "answers": {},
            },
        )
        self._persist_behavior_profile(self._calculate_behavior_profile())

    def read_frontend_profile(self, demo_user: dict | None = None) -> dict:
        if demo_user:
            self.seed_from_demo_user(demo_user)
        else:
            self._ensure_user_files()
        preferences = self.read_preferences()
        behavior_profile = self.read_behavior_profile()
        return {
            "user_id": self.user_id,
            "region": self.region,
            "district": self.district,
            "user": self.read_account_profile(),
            "preferences": {
                "food": [*preferences.get("cuisine", []), *preferences.get("dietary", [])],
                "activity": preferences.get("activity", []),
            },
            "style": self.read_style(),
            "behavior_profile": behavior_profile.model_dump(mode="json"),
            "privacy": self.read_privacy(),
            "history": self.read_history_items(),
        }

    def save_onboarding_answers(self, answers: dict[str, str]) -> dict:
        self._ensure_user_files()
        normalized_answers = {
            str(key): str(value)
            for key, value in (answers or {}).items()
            if str(key).strip() and str(value).strip()
        }
        self._write_json_payload(
            self._onboarding_json_path(),
            {
                "completed": True,
                "completed_at": datetime.now(timezone.utc).isoformat(),
                "answers": normalized_answers,
            },
        )
        self._apply_onboarding_answers(normalized_answers)
        profile = self._calculate_behavior_profile()
        self._persist_behavior_profile(profile)
        account = self._read_json_payload(self._account_json_path(), self._default_account_payload())
        account["onboarding_completed"] = True
        account["account_style_label"] = profile.type_name
        self._write_json_payload(self._account_json_path(), account)
        return self.read_frontend_profile()

    def read_preferences(self) -> dict:
        self._ensure_user_files()
        payload = self._read_json_payload(self._preferences_json_path(), self._default_preferences_payload())
        return {
            "cuisine": [str(item).strip() for item in payload.get("cuisine", []) if str(item).strip()] or ["light", "japanese", "healthy"],
            "activity": [str(item).strip() for item in payload.get("activity", []) if str(item).strip()] or ["parent-child", "museum"],
            "budget_level": str(payload.get("budget_level") or "medium"),
            "max_distance_km": self._int_value(payload.get("max_distance_km"), 8),
            "dietary": [str(item).strip() for item in payload.get("dietary", []) if str(item).strip()],
            "scene_bias": str(payload.get("scene_bias") or ""),
        }

    def update_frontend_preferences(self, preferences: dict[str, list[str]]) -> dict:
        self._ensure_user_files()
        food = [str(item).strip() for item in preferences.get("food", []) if str(item).strip()]
        activity = [str(item).strip() for item in preferences.get("activity", []) if str(item).strip()]
        current = self.read_preferences()
        self._write_json_payload(
            self._preferences_json_path(),
            {
                "cuisine": food,
                "activity": activity,
                "budget_level": current.get("budget_level", "medium"),
                "max_distance_km": current.get("max_distance_km", 8),
                "dietary": current.get("dietary", []),
                "scene_bias": current.get("scene_bias", ""),
            },
        )
        self._persist_behavior_profile(self._calculate_behavior_profile())
        return self.read_frontend_profile()

    def read_personality(self) -> dict:
        self._ensure_user_files()
        values = self._read_json_payload(self._personality_json_path(), self._default_personality_payload())
        return {
            "spontaneity": self._float_value(values.get("spontaneity"), 0.3),
            "planning_style": str(values.get("planning_style") or "relaxed"),
            "surprise_tolerance": self._float_value(values.get("surprise_tolerance"), 0.6),
            "social_orientation": str(values.get("social_orientation") or "family_first"),
            "distance": self._int_value(values.get("distance"), 70),
            "surprise": self._int_value(values.get("surprise"), 45),
            "queue": self._int_value(values.get("queue"), 25),
        }

    def read_behavior_profile(self) -> BehaviorTypeProfile:
        self._ensure_user_files()
        profile = self._calculate_behavior_profile()
        self._persist_behavior_profile(profile)
        return profile

    def read_account_profile(self) -> dict:
        self._ensure_user_files()
        profile = self._read_json_payload(self._account_json_path(), self._default_account_payload())
        return {
            "user_id": self.user_id,
            "account": str(profile.get("account") or ""),
            "display_name": str(profile.get("display_name") or self.user_id),
            "avatar_text": str(profile.get("avatar_text") or ""),
            "account_style_label": str(profile.get("account_style_label") or ""),
            "region": str(profile.get("region") or self.region),
            "district": str(profile.get("district") or self.district),
            "city_name": str(profile.get("city_name") or ""),
            "district_name": str(profile.get("district_name") or ""),
            "joined_at": str(profile.get("joined_at") or ""),
            "onboarding_completed": bool(profile.get("onboarding_completed", False)),
        }

    def read_style(self) -> dict:
        self._ensure_user_files()
        values = self._read_json_payload(self._personality_json_path(), self._default_personality_payload())
        return {
            "distance": self._int_value(values.get("distance"), 70),
            "surprise": self._int_value(values.get("surprise"), 45),
            "queue": self._int_value(values.get("queue"), 25),
            "planning_style": str(values.get("planning_style") or "relaxed"),
        }

    def update_style(self, style: dict[str, Any]) -> dict:
        self._ensure_user_files()
        current = self.read_style()
        personality = self._read_json_payload(self._personality_json_path(), self._default_personality_payload())
        next_style = {
            "distance": self._clamp_percent(style.get("distance", current["distance"])),
            "surprise": self._clamp_percent(style.get("surprise", current["surprise"])),
            "queue": self._clamp_percent(style.get("queue", current["queue"])),
            "planning_style": str(style.get("planning_style") or current.get("planning_style") or "relaxed"),
        }
        self._write_json_payload(
            self._personality_json_path(),
            {
                **personality,
                "spontaneity": self._float_value(personality.get("spontaneity"), 0.3),
                "planning_style": next_style["planning_style"],
                "surprise_tolerance": self._percent_to_ratio(next_style["surprise"]),
                "social_orientation": personality.get("social_orientation") or "family_first",
                "distance": next_style["distance"],
                "surprise": next_style["surprise"],
                "queue": next_style["queue"],
            },
        )
        self._persist_behavior_profile(self._calculate_behavior_profile())
        return self.read_frontend_profile()

    def read_privacy(self) -> dict:
        self._ensure_user_files()
        values = self._read_json_payload(self._account_json_path(), self._default_account_payload())
        return {
            "memory_paused": self._bool_value(values.get("memory_paused"), False),
            "local_only": self._bool_value(values.get("local_only"), True),
        }

    def update_privacy(self, memory_paused: bool | None = None, local_only: bool | None = None) -> dict:
        self._ensure_user_files()
        current = self.read_privacy()
        account = self._read_json_payload(self._account_json_path(), self._default_account_payload())
        account["memory_paused"] = current["memory_paused"] if memory_paused is None else bool(memory_paused)
        account["local_only"] = current["local_only"] if local_only is None else bool(local_only)
        self._write_json_payload(self._account_json_path(), account)
        return self.read_frontend_profile()

    def read_recent_history(self, limit: int = 10) -> list[dict]:
        items = [
            {"text": item.get("text", ""), "created_at": item.get("created_at", "")}
            for item in self.read_history_items()
            if item.get("text") and self._history_item_affects_memory(item)
        ]
        return sorted(items, key=lambda item: item.get("created_at") or "")[-limit:]

    def read_history_items(self) -> list[dict]:
        self._ensure_user_files()
        items = self._read_json_payload(self._history_json_path(), [])
        result = []
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
            payload = {
                "id": str(item.get("id") or item.get("history_id") or f"history-{index}"),
                "text": str(item.get("text") or ""),
                "created_at": str(item.get("created_at") or datetime.now(timezone.utc).isoformat()),
            }
            if metadata:
                payload["metadata"] = dict(metadata)
            result.append(payload)
        return result

    def _history_item_affects_memory(self, item: dict) -> bool:
        metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
        kind = str(metadata.get("kind") or "")
        if kind == "trip_feedback_raw":
            return False
        effect = metadata.get("memory_effect")
        if effect:
            return effect == "active"
        return True

    def read_external_resources(self) -> list[dict]:
        path = self.region_base / "external_resources.json"
        if not path.exists():
            return []
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]
        return []

    def upsert_external_resources(self, resources: list[dict]) -> list[dict]:
        if not resources:
            return self.read_external_resources()
        self.region_base.mkdir(parents=True, exist_ok=True)
        now = datetime.now(timezone.utc).isoformat()
        merged = {
            str(item.get("resource_id") or item.get("poi_id") or item.get("restaurant_id") or ""): dict(item)
            for item in self.read_external_resources()
            if str(item.get("resource_id") or item.get("poi_id") or item.get("restaurant_id") or "").strip()
        }
        for resource in resources:
            resource_id = str(resource.get("resource_id") or resource.get("poi_id") or resource.get("restaurant_id") or "").strip()
            if not resource_id:
                continue
            current = merged.get(resource_id, {})
            merged[resource_id] = {
                **current,
                **dict(resource),
                "resource_id": resource_id,
                "updated_at": now,
                "created_at": current.get("created_at") or now,
            }
        path = self.region_base / "external_resources.json"
        temp_path = path.with_suffix(f".{os.getpid()}.tmp")
        values = sorted(merged.values(), key=lambda item: str(item.get("resource_id") or ""))
        temp_path.write_text(json.dumps(values, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp_path, path)
        return values

    def update_history_item(self, history_id: str, text: str) -> dict:
        items = self.read_history_items()
        for item in items:
            if item["id"] == history_id:
                item["text"] = text
        self._write_history_items(items)
        self._persist_behavior_profile(self._calculate_behavior_profile())
        return self.read_frontend_profile()

    def update_history_metadata(self, history_id: str, metadata_updates: dict) -> dict:
        items = self.read_history_items()
        for item in items:
            if item["id"] == history_id:
                metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
                item["metadata"] = {**metadata, **metadata_updates}
        self._write_history_items(items)
        self._persist_behavior_profile(self._calculate_behavior_profile())
        return self.read_frontend_profile()

    def append_history_item(self, text: str, metadata: dict | None = None) -> dict:
        items = self.read_history_items()
        now = datetime.now(timezone.utc).isoformat()
        payload = {
            "id": f"history-{int(time.time() * 1000)}",
            "text": text,
            "created_at": now,
        }
        if metadata:
            payload["metadata"] = metadata
        items.append(payload)
        self._write_history_items(items[-50:])
        self._persist_behavior_profile(self._calculate_behavior_profile())
        return payload

    def delete_history_item(self, history_id: str) -> dict:
        self._write_history_items([item for item in self.read_history_items() if item["id"] != history_id])
        self._persist_behavior_profile(self._calculate_behavior_profile())
        return self.read_frontend_profile()

    def clear_history_items(self) -> dict:
        self._write_history_items([])
        self._persist_behavior_profile(self._calculate_behavior_profile())
        return self.read_frontend_profile()

    def save_plan_draft(self, plan_id: str, title: str) -> None:
        self._ensure_user_files()
        plans_dir = self.base / "plans"
        plans_dir.mkdir(parents=True, exist_ok=True)
        now = datetime.now(timezone.utc).isoformat()
        with (plans_dir / "index.md").open("a", encoding="utf-8") as file:
            file.write(f"| {now} | {plan_id} | {title} |\n")

    def save_plan_snapshot(self, plan_id: str, snapshot: dict) -> None:
        self.save_plan_draft(plan_id, snapshot.get("title") or plan_id)
        path = self._plan_path(plan_id)
        payload = dict(snapshot)
        payload.setdefault("plan_id", plan_id)
        temp_path = path.with_suffix(f".{os.getpid()}.tmp")
        temp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        for attempt in range(10):
            try:
                os.replace(temp_path, path)
                break
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.05)

    def read_plan_snapshot(self, plan_id: str) -> dict | None:
        path = self._plan_path(plan_id)
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def read_latest_execution_event(self, plan_id: str) -> dict | None:
        self._ensure_user_files()
        path = self.base / "plans" / f"{plan_id}.events.jsonl"
        if not path.exists():
            return None
        latest = None
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("event_type") == "execution":
                latest = event
        return latest

    def read_latest_feedback_event(self, plan_id: str) -> dict | None:
        self._ensure_user_files()
        return self._read_latest_plan_event(plan_id, "feedback")

    def read_trip_history(self, limit: int = 20) -> list[dict]:
        trips = []
        region_dir = self.memory_root / "regions" / self.region
        if not region_dir.exists():
            return []
        for plan_path in region_dir.glob(f"*/users/{self.user_id}/plans/*.json"):
            snapshot = self._read_plan_snapshot_file(plan_path)
            if not snapshot:
                continue
            district = plan_path.parents[3].name
            plan_id = str(snapshot.get("plan_id") or plan_path.stem)
            scoped_memory = Memory(str(self.memory_root), self.region, district, self.user_id)
            trips.append(scoped_memory._trip_payload(plan_id, snapshot, include_detail=False, plan_path=plan_path))
        return sorted(trips, key=lambda item: item.get("updated_at") or item.get("created_at") or "", reverse=True)[:limit]

    def read_trip_detail(self, plan_id: str) -> dict | None:
        region_dir = self.memory_root / "regions" / self.region
        if not region_dir.exists():
            return None
        for plan_path in region_dir.glob(f"*/users/{self.user_id}/plans/{plan_id}.json"):
            snapshot = self._read_plan_snapshot_file(plan_path)
            if not snapshot:
                continue
            district = plan_path.parents[3].name
            scoped_memory = Memory(str(self.memory_root), self.region, district, self.user_id)
            return scoped_memory._trip_payload(plan_id, snapshot, include_detail=True, plan_path=plan_path)
        return None

    @contextmanager
    def plan_lock(self, plan_id: str, timeout_seconds: int = 30):
        lock_path = self._plan_path(plan_id).with_suffix(".lock")
        deadline = time.time() + timeout_seconds
        fd = None
        while fd is None:
            try:
                fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_RDWR)
            except FileExistsError:
                if time.time() >= deadline:
                    raise TimeoutError(f"Timed out waiting for plan lock: {plan_id}")
                time.sleep(0.05)
        try:
            yield
        finally:
            os.close(fd)
            try:
                lock_path.unlink()
            except FileNotFoundError:
                pass

    def save_plan_tree_markdown(self, tree: PlanTree) -> None:
        self._ensure_user_files()
        plan_dir = self.base / "plans" / tree.plan_id
        nodes_dir = plan_dir / "nodes"
        nodes_dir.mkdir(parents=True, exist_ok=True)

        root = tree.nodes.get(tree.root_node_id)
        if root:
            (plan_dir / "root.md").write_text(self._node_to_markdown(root), encoding="utf-8")
        for node in tree.nodes.values():
            (nodes_dir / f"{node.node_id}.md").write_text(self._node_to_markdown(node), encoding="utf-8")
        (plan_dir / "path.md").write_text(self._path_to_markdown(tree), encoding="utf-8")

    def append_execution_event(self, plan_id: str, event: dict) -> None:
        self._append_event(plan_id, "execution", event)

    def append_feedback_event(self, plan_id: str, event: dict) -> None:
        self._append_event(plan_id, "feedback", event)

    def append_history_event(self, event: dict) -> None:
        self._ensure_user_files()
        path = self.base / "history.md"
        now = datetime.now(timezone.utc).isoformat()
        with path.open("a", encoding="utf-8") as file:
            file.write(
                f"| {now} | {event.get('plan_id', '')} | {event.get('type', '')} | "
                f"{event.get('summary', '')} | {json.dumps(event, ensure_ascii=False)} |\n"
            )

    def _append_event(self, plan_id: str, event_type: str, event: dict) -> None:
        self._ensure_user_files()
        path = self.base / "plans" / f"{plan_id}.events.jsonl"
        payload = {"event_type": event_type, "created_at": datetime.now(timezone.utc).isoformat(), **event}
        with path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def _read_latest_plan_event(self, plan_id: str, event_type: str) -> dict | None:
        path = self.base / "plans" / f"{plan_id}.events.jsonl"
        if not path.exists():
            return None
        latest = None
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("event_type") == event_type:
                latest = event
        return latest

    def _read_plan_snapshot_file(self, path: Path) -> dict | None:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return payload if isinstance(payload, dict) else None

    def _trip_payload(self, plan_id: str, snapshot: dict, include_detail: bool, plan_path: Path) -> dict:
        execution = self.read_latest_execution_event(plan_id)
        feedback = self.read_latest_feedback_event(plan_id)
        feedback_summary = snapshot.get("feedback_summary") or self._feedback_summary(feedback)
        timeline = snapshot.get("timeline") or []
        payload = {
            "plan_id": plan_id,
            "title": snapshot.get("title") or self._trip_title(snapshot, plan_id),
            "summary": snapshot.get("summary") or self._trip_summary(timeline),
            "region": self.region,
            "district": self.district,
            "status": self._trip_status(snapshot, execution),
            "created_at": snapshot.get("created_at") or self._file_time(plan_path),
            "updated_at": self._latest_time(snapshot.get("updated_at"), execution, feedback, self._file_time(plan_path)),
            "timeline_count": len(timeline),
            "execution_status": self._event_status(execution),
            "feedback_summary": feedback_summary,
        }
        if include_detail:
            payload["timeline"] = timeline
            payload["execution_result"] = self._strip_event_meta(execution)
            payload["feedback_event"] = self._strip_event_meta(feedback)
            payload["snapshot"] = {
                "parsed": snapshot.get("parsed"),
                "actions": snapshot.get("actions") or [],
                "cache": snapshot.get("cache") or {},
            }
        else:
            payload["timeline_preview"] = timeline[:3]
        return payload

    def _trip_title(self, snapshot: dict, plan_id: str) -> str:
        root = snapshot.get("root_node") or {}
        tree = snapshot.get("tree") or {}
        nodes = tree.get("nodes") if isinstance(tree, dict) else {}
        root_id = tree.get("root_node_id") if isinstance(tree, dict) else ""
        root_node = nodes.get(root_id) if isinstance(nodes, dict) else {}
        return str(root.get("title") or root_node.get("title") or plan_id)

    def _trip_summary(self, timeline: list) -> str:
        titles = [
            str(item.get("title") or item.get("name") or item.get("detail") or "").strip()
            for item in timeline
            if isinstance(item, dict)
        ]
        return " · ".join([title for title in titles if title][:3])

    def _trip_status(self, snapshot: dict, execution: dict | None) -> str:
        if execution:
            return str(execution.get("status") or "executed")
        return str(snapshot.get("status") or (snapshot.get("tree") or {}).get("status") or "ready")

    def _feedback_summary(self, feedback: dict | None) -> dict:
        detail = feedback.get("reward_detail") if isinstance(feedback, dict) else {}
        detail = detail if isinstance(detail, dict) else {}
        return {
            "rating": detail.get("final_rating"),
            "tags": detail.get("tags") if isinstance(detail.get("tags"), list) else [],
            "comment": str(detail.get("comment") or ""),
            "updated_at": feedback.get("created_at", "") if isinstance(feedback, dict) else "",
        }

    def _strip_event_meta(self, event: dict | None) -> dict | None:
        if not isinstance(event, dict):
            return None
        return {key: value for key, value in event.items() if key not in {"event_type"}}

    def _event_status(self, event: dict | None) -> str:
        return str(event.get("status") or "") if isinstance(event, dict) else ""

    def _file_time(self, path: Path) -> str:
        try:
            return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
        except OSError:
            return ""

    def _latest_time(self, *values: object) -> str:
        times = []
        for value in values:
            if isinstance(value, dict):
                value = value.get("created_at") or value.get("updated_at")
            if value:
                times.append(str(value))
        return sorted(times)[-1] if times else ""

    def _history_row_time(self, row: str) -> str:
        parts = [part.strip() for part in row.strip().strip("|").split("|")]
        return parts[0] if parts else ""

    def _plan_path(self, plan_id: str) -> Path:
        self._ensure_user_files()
        return self.base / "plans" / f"{plan_id}.json"

    def _node_to_markdown(self, node: TreeNode) -> str:
        transport = node.transport_from_parent
        step = node.step
        transport_options = []
        if transport:
            for option in transport.options:
                recommended = "（推荐）" if option.mode == transport.recommended_mode or option.is_recommended else ""
                transport_options.append(
                    f"- **{option.mode}{recommended}**: {option.distance_km}km / "
                    f"{option.duration_minutes}分钟 / ¥{option.estimated_cost or 0} / "
                    f"{option.traffic_level or 'unknown'} / {option.reason}"
                )
        return "\n".join(
            [
                f"# {node.node_id} — {node.title}",
                "",
                f"- **plan_id**: {node.plan_id}",
                f"- **parent_id**: {node.parent_id or 'null'}",
                f"- **depth**: {node.depth}",
                f"- **child_index**: {node.child_index if node.child_index is not None else 'null'}",
                f"- **children_ids**: {json.dumps(node.children_ids, ensure_ascii=False)}",
                f"- **selected_child_index**: {node.selected_child_index if node.selected_child_index is not None else 'null'}",
                f"- **status**: {node.status}",
                f"- **direction_hint**: {node.direction_hint}",
                f"- **differentiation**: {node.differentiation}",
                "",
                "## 交通信息 (transport_from_parent)",
                f"- **推荐方式**: {transport.recommended_mode if transport else 'null'}",
                f"- **地图来源**: {transport.map_provider if transport else 'null'}",
                f"- **起点**: {transport.origin_name if transport else 'null'}",
                f"- **终点**: {transport.destination_name if transport else 'null'}",
                *(transport_options or ["- 暂无交通方案"]),
                "",
                "## 内容",
                node.summary or "暂无摘要",
                "",
                "## 计划步骤",
                f"- **类型**: {step.type if step else 'null'}",
                f"- **标题**: {step.title if step else 'null'}",
                f"- **详情**: {step.detail if step else 'null'}",
                "",
            ]
        )

    def _path_to_markdown(self, tree: PlanTree) -> str:
        lines = [
            f"# {tree.plan_id} 选中路径",
            "",
            f"- **用户**: {self.user_id}",
            f"- **创建时间**: {tree.created_at}",
            f"- **更新时间**: {tree.updated_at}",
            f"- **状态**: {tree.status}",
            "",
            "## 路径",
        ]
        for index, node_id in enumerate(tree.selected_path, start=1):
            lines.append(f"{index}. {node_id}")
        lines.append("")
        return "\n".join(lines)

    def _ensure_user_files(self) -> None:
        self.base.mkdir(parents=True, exist_ok=True)
        (self.base / "plans").mkdir(exist_ok=True)
        self._migrate_legacy_memory_json()
        defaults = {
            self._account_json_path(): self._default_account_payload(),
            self._preferences_json_path(): self._default_preferences_payload(),
            self._personality_json_path(): self._default_personality_payload(),
            self._history_json_path(): [],
            self._onboarding_json_path(): self._default_onboarding_payload(),
        }
        for path, payload in defaults.items():
            if not path.exists():
                self._write_json_payload(path, payload)
        history_markdown = self.base / "history.md"
        if not history_markdown.exists():
            history_markdown.write_text("# History\n\n| time | plan_id | action | result | note |\n|------|---------|--------|--------|------|\n", encoding="utf-8")

    def _extract_list(self, content: str, label: str) -> list[str]:
        for line in content.splitlines():
            if line.startswith(f"- {label}"):
                value = line.split(":", 1)[-1]
                return [part.strip() for part in value.split(",") if part.strip()]
        return []

    def _extract_scalar(self, content: str, label: str) -> str:
        for line in content.splitlines():
            if line.startswith(f"- {label}") and ":" in line:
                return line.split(":", 1)[1].strip()
        return ""

    def _write_history_items(self, items: list[dict]) -> None:
        self.base.mkdir(parents=True, exist_ok=True)
        payload = []
        for index, item in enumerate(items):
            history_item = {
                "id": item.get("id") or item.get("history_id") or f"history-{index}",
                "text": str(item.get("text") or item.get("summary") or item.get("feedback") or ""),
                "created_at": item.get("created_at") or datetime.now(timezone.utc).isoformat(),
            }
            if isinstance(item.get("metadata"), dict):
                history_item["metadata"] = item["metadata"]
            payload.append(history_item)
        self._write_json_payload(self._history_json_path(), payload)

    def _read_key_values(self, path: Path) -> dict[str, str]:
        if not path.exists():
            return {}
        values = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.startswith("- ") or ":" not in line:
                continue
            key, value = line[2:].split(":", 1)
            values[key.strip()] = value.strip()
        return values

    def _calculate_behavior_profile(self) -> BehaviorTypeProfile:
        account = self.read_account_profile()
        preferences = self.read_preferences()
        style = self.read_style()
        onboarding = self._read_json_payload(self._onboarding_json_path(), self._default_onboarding_payload())
        effective_history = [item for item in self.read_history_items() if self._history_item_affects_memory(item)]
        history_text = " ".join(item.get("text", "") for item in effective_history).lower()
        activity_text = " ".join(preferences.get("activity", [])).lower()
        cuisine_text = " ".join(preferences.get("cuisine", [])).lower()
        account_label = account.get("account_style_label", "")
        scene_bias = self._read_preference_value("scene_bias")
        planning_style = str(style.get("planning_style") or "")
        max_distance = int(preferences.get("max_distance_km") or 8)

        social = 42
        social_evidence = []
        if scene_bias in {"family", "friends", "couple"}:
            social += 28
            social_evidence.append(f"scene_bias={scene_bias}")
        if scene_bias == "solo" or any(term in activity_text + account_label for term in ("独处", "安静", "solo", "阅读")):
            social -= 22
            social_evidence.append("偏好安静/独处活动")
        if any(term in activity_text + history_text + account_label for term in ("朋友", "聚会", "社交", "打卡", "亲子", "约会")):
            social += 18
            social_evidence.append("历史偏好含同行/社交场景")

        novelty = int(style.get("surprise", 45))
        novelty_evidence = [f"surprise={novelty}"]
        if any(term in activity_text + history_text + planning_style + account_label for term in ("探索", "新鲜", "打卡", "citywalk", "历史", "艺术", "夜景")):
            novelty += 12
            novelty_evidence.append("活动/历史含探索信号")
        if any(term in history_text for term in ("不要太吵", "稳妥", "放松", "不赶")):
            novelty -= 8
            novelty_evidence.append("历史反馈偏稳妥")

        mobility = 100 - int(style.get("distance", 70))
        mobility_evidence = [f"distance_sensitivity={style.get('distance', 70)}"]
        if max_distance >= 15:
            mobility += 18
            mobility_evidence.append(f"max_distance_km={max_distance}")
        elif max_distance <= 6:
            mobility -= 10
            mobility_evidence.append(f"max_distance_km={max_distance}")
        if any(term in history_text + activity_text + account_label for term in ("跨区", "多走路", "长距离", "登山", "胡同", "城市感")):
            mobility += 14
            mobility_evidence.append("历史含长距离/步行探索")

        friction = int(style.get("queue", 25))
        friction_evidence = [f"queue={friction}"]
        if any(term in history_text for term in ("排队", "换乘", "接受", "折腾")):
            friction += 10
            friction_evidence.append("历史含排队/换乘反馈")
        if any(term in history_text for term in ("不喜欢等待", "不喜欢换乘", "短排队", "不要太吵", "低打扰")):
            friction -= 14
            friction_evidence.append("历史反馈低等待/低复杂")

        values = {
            "social_energy": self._clamp_percent(social),
            "novelty_seeking": self._clamp_percent(novelty),
            "mobility_flex": self._clamp_percent(mobility),
            "friction_tolerance": self._clamp_percent(friction),
        }
        axis_evidence = {
            "social_energy": social_evidence,
            "novelty_seeking": novelty_evidence,
            "mobility_flex": mobility_evidence,
            "friction_tolerance": friction_evidence,
        }
        code = "".join(
            [
                "S" if values["social_energy"] >= 50 else "Q",
                "E" if values["novelty_seeking"] >= 50 else "F",
                "M" if values["mobility_flex"] >= 50 else "N",
                "T" if values["friction_tolerance"] >= 50 else "A",
            ]
        )
        type_name = self._behavior_type_name(code, scene_bias, activity_text + cuisine_text + account_label + planning_style)
        evidence = [
            item
            for group in axis_evidence.values()
            for item in group
            if item
        ][:6]
        if onboarding.get("completed"):
            evidence = ["完成初始化问卷", *evidence][:6]
        axes = [
            BehaviorAxisScore(
                key=key,
                label=meta[0],
                low_label=meta[1],
                high_label=meta[2],
                value=values[key],
                evidence=axis_evidence[key][:3],
            )
            for key, meta in BEHAVIOR_AXIS_META.items()
        ]
        confidence = self._behavior_confidence(evidence, effective_history, bool(onboarding.get("completed")))
        summary = f"{type_name}（{code}）：{self._axis_phrase(values)}"
        matching_hint = self._behavior_matching_hint(values)
        return BehaviorTypeProfile(
            code=code,
            type_name=type_name,
            confidence=confidence,
            axes=axes,
            summary=summary,
            matching_hint=matching_hint,
            evidence=evidence,
        )

    def _persist_behavior_profile(self, profile: BehaviorTypeProfile) -> None:
        personality = self._read_json_payload(self._personality_json_path(), self._default_personality_payload())
        personality["behavior_profile"] = profile.model_dump(mode="json")
        self._write_json_payload(self._personality_json_path(), personality)
        account = self._read_json_payload(self._account_json_path(), self._default_account_payload())
        account["account_style_label"] = profile.type_name
        self._write_json_payload(self._account_json_path(), account)

    def _behavior_type_name(self, code: str, scene_bias: str, signal_text: str) -> str:
        if code.startswith("Q") and code.endswith("A"):
            return "安静低扰型"
        if code[0] == "S" and code[1] == "E":
            return "社交打卡型"
        if code[1] == "E" and code[2] == "M":
            return "城市探索型"
        if scene_bias == "couple" or any(term in signal_text for term in ("约会", "夜景", "花园", "仪式", "氛围", "法餐")):
            return "氛围仪式型"
        return "稳行策划型"

    def _axis_phrase(self, values: dict[str, int]) -> str:
        phrases = []
        phrases.append("偏社交" if values["social_energy"] >= 50 else "偏安静")
        phrases.append("爱探索" if values["novelty_seeking"] >= 50 else "重稳妥")
        phrases.append("可跨区" if values["mobility_flex"] >= 50 else "重近场")
        phrases.append("能接受等待" if values["friction_tolerance"] >= 50 else "低等待")
        return "、".join(phrases)

    def _behavior_matching_hint(self, values: dict[str, int]) -> str:
        hints = []
        if values["friction_tolerance"] < 45:
            hints.append("降低排队、换乘和预约不确定性")
        if values["mobility_flex"] < 45:
            hints.append("优先短距离和少跨区动线")
        if values["novelty_seeking"] >= 60:
            hints.append("保留新鲜体验和差异化节点")
        if values["social_energy"] >= 60:
            hints.append("提高同行互动和氛围匹配权重")
        return "；".join(hints) or "当前请求优先，画像仅用于同分方案微调"

    def _behavior_confidence(self, evidence: list[str], history_items: list[dict], onboarding_completed: bool = False) -> int:
        return self._clamp_percent(45 + min(25, len(evidence) * 5) + min(20, len(history_items) * 6) + (10 if onboarding_completed else 0))

    def _read_preference_value(self, label: str) -> str:
        return str(self.read_preferences().get(label) or "")

    def _migrate_legacy_memory_json(self) -> None:
        if not self._account_json_path().exists() and (self.base / "profile.md").exists():
            profile = self._read_key_values(self.base / "profile.md")
            self._write_json_payload(
                self._account_json_path(),
                {
                    "user_id": self.user_id,
                    "account": profile.get("account", ""),
                    "display_name": profile.get("display_name", self.user_id),
                    "avatar_text": profile.get("avatar_text", ""),
                    "account_style_label": profile.get("account_style_label", ""),
                    "region": profile.get("region", self.region),
                    "district": profile.get("district", self.district),
                    "city_name": profile.get("city_name", ""),
                    "district_name": profile.get("district_name", ""),
                    "joined_at": profile.get("joined_at", ""),
                    "memory_paused": self._bool_value(profile.get("memory_paused"), False),
                    "local_only": self._bool_value(profile.get("local_only"), True),
                    "onboarding_completed": bool(profile.get("account_style_label")),
                },
            )
        if not self._preferences_json_path().exists() and (self.base / "preferences.md").exists():
            content = (self.base / "preferences.md").read_text(encoding="utf-8")
            self._write_json_payload(
                self._preferences_json_path(),
                {
                    "cuisine": self._extract_list(content, "cuisine") or self._default_preferences_payload()["cuisine"],
                    "activity": self._extract_list(content, "activity") or self._default_preferences_payload()["activity"],
                    "budget_level": self._extract_scalar(content, "budget_level") or "medium",
                    "max_distance_km": self._int_value(self._extract_scalar(content, "max_distance_km"), 8),
                    "dietary": self._extract_list(content, "dietary"),
                    "scene_bias": self._extract_scalar(content, "scene_bias"),
                },
            )
        if not self._personality_json_path().exists() and (self.base / "personality.md").exists():
            values = self._read_key_values(self.base / "personality.md")
            self._write_json_payload(
                self._personality_json_path(),
                {
                    "spontaneity": self._float_value(values.get("spontaneity"), 0.3),
                    "planning_style": values.get("planning_style", "relaxed"),
                    "surprise_tolerance": self._float_value(values.get("surprise_tolerance"), 0.6),
                    "social_orientation": values.get("social_orientation", "family_first"),
                    "distance": self._int_value(values.get("distance"), 70),
                    "surprise": self._int_value(values.get("surprise"), 45),
                    "queue": self._int_value(values.get("queue"), 25),
                    "behavior_profile": {
                        "code": values.get("behavior_code", "QFNA"),
                        "type_name": values.get("behavior_type_name", "稳行策划型"),
                        "confidence": self._int_value(values.get("behavior_confidence"), 50),
                        "summary": values.get("behavior_summary", ""),
                        "matching_hint": values.get("behavior_matching_hint", ""),
                        "evidence": [item for item in str(values.get("behavior_evidence") or "").split("；") if item],
                        "axes": [],
                    },
                },
            )
        if not self._history_json_path().exists() and (self.base / "history.md").exists():
            legacy_items = []
            for row in (self.base / "history.md").read_text(encoding="utf-8").splitlines():
                if not row.startswith("| 20"):
                    continue
                parts = [part.strip() for part in row.strip("|").split("|")]
                if len(parts) >= 4:
                    legacy_items.append({"id": parts[1], "text": parts[-1], "created_at": parts[0]})
            self._write_json_payload(self._history_json_path(), legacy_items)

    def _apply_onboarding_answers(self, answers: dict[str, str]) -> None:
        preferences = self.read_preferences()
        style = self.read_style()
        account = self._read_json_payload(self._account_json_path(), self._default_account_payload())

        scene_map = {
            "family": ("family", ["亲子", "室内", "博物馆"]),
            "friends": ("friends", ["citywalk", "拍照", "聚会"]),
            "solo": ("solo", ["阅读", "安静室内", "书店"]),
            "couple": ("couple", ["散步", "夜景", "氛围"]),
        }
        activity_map = {
            "quiet_indoor": ["阅读", "咖啡馆", "室内"],
            "city_explore": ["citywalk", "历史", "街区探索"],
            "photo_social": ["拍照", "逛街", "热闹街区"],
            "romantic": ["夜景", "散步", "仪式感"],
            "parent_child": ["亲子", "互动体验", "室内乐园"],
        }
        food_map = {
            "light": (["粤菜", "轻食", "健康餐"], ["低糖", "低脂"]),
            "social": (["烧烤", "火锅", "粤菜"], []),
            "cafe": (["咖啡", "日料", "简餐"], []),
            "bold": (["川菜", "湘菜", "创意菜"], []),
        }
        novelty_map = {
            "stable": 28,
            "balanced": 55,
            "adventurous": 84,
        }
        mobility_map = {
            "near": (88, 6),
            "district": (55, 12),
            "cross_district": (22, 25),
        }
        friction_map = {
            "low": 20,
            "medium": 48,
            "high": 78,
        }

        scene = answers.get("scene_preference")
        if scene in scene_map:
            preferences["scene_bias"] = scene_map[scene][0]
            preferences["activity"] = scene_map[scene][1]
        activity_key = answers.get("activity_preference")
        if activity_key in activity_map:
            preferences["activity"] = activity_map[activity_key]
        food_key = answers.get("food_preference")
        if food_key in food_map:
            cuisine, dietary = food_map[food_key]
            preferences["cuisine"] = cuisine
            preferences["dietary"] = dietary
        novelty_key = answers.get("novelty_preference")
        if novelty_key in novelty_map:
            style["surprise"] = novelty_map[novelty_key]
        mobility_key = answers.get("mobility_preference")
        if mobility_key in mobility_map:
            style["distance"], preferences["max_distance_km"] = mobility_map[mobility_key]
        friction_key = answers.get("friction_preference")
        if friction_key in friction_map:
            style["queue"] = friction_map[friction_key]
        budget_key = answers.get("budget_preference")
        if budget_key in {"low", "medium", "high"}:
            preferences["budget_level"] = budget_key

        style["planning_style"] = {
            "quiet_indoor": "安静松弛",
            "city_explore": "探索串联",
            "photo_social": "热闹有记忆点",
            "romantic": "氛围仪式感",
            "parent_child": "亲子稳妥",
        }.get(activity_key, style.get("planning_style", "relaxed"))

        self._write_json_payload(self._preferences_json_path(), preferences)
        personality = self._read_json_payload(self._personality_json_path(), self._default_personality_payload())
        personality.update(
            {
                "planning_style": style.get("planning_style", "relaxed"),
                "surprise_tolerance": self._percent_to_ratio(style.get("surprise", 45)),
                "distance": style.get("distance", 70),
                "surprise": style.get("surprise", 45),
                "queue": style.get("queue", 25),
            }
        )
        self._write_json_payload(self._personality_json_path(), personality)
        account["onboarding_completed"] = True
        self._write_json_payload(self._account_json_path(), account)

    def _replace_key_values(self, path: Path, replacements: dict[str, str]) -> None:
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        seen = set()
        next_lines = []
        for line in lines:
            if line.startswith("- ") and ":" in line:
                key = line[2:].split(":", 1)[0].strip()
                if key in replacements:
                    next_lines.append(f"- {key}: {replacements[key]}")
                    seen.add(key)
                    continue
            next_lines.append(line)
        for key, value in replacements.items():
            if key not in seen:
                next_lines.append(f"- {key}: {value}")
        path.write_text("\n".join(next_lines) + "\n", encoding="utf-8")

    def _int_value(self, value: str | None, default: int) -> int:
        try:
            return int(float(value or default))
        except (TypeError, ValueError):
            return default

    def _float_value(self, value: str | None, default: float) -> float:
        try:
            return float(value or default)
        except (TypeError, ValueError):
            return default

    def _clamp_percent(self, value: Any) -> int:
        try:
            number = int(round(float(value)))
        except (TypeError, ValueError):
            number = 0
        return min(100, max(0, number))

    def _bool_value(self, value: Any, default: bool) -> bool:
        if isinstance(value, bool):
            return value
        if value is None or value == "":
            return default
        return str(value).strip().lower() in {"1", "true", "yes", "on"}

    def _percent_to_ratio(self, value: Any) -> float:
        return round(self._clamp_percent(value) / 100, 2)
