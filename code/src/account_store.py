from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import PROJECT_ROOT


PUBLIC_ACCOUNT_FIELDS = {
    "user_id",
    "account",
    "display_name",
    "avatar_text",
    "account_style_label",
    "behavior_profile",
    "region",
    "district",
    "city_name",
    "district_name",
    "joined_at",
    "onboarding_completed",
    "profile",
    "style",
    "privacy",
    "history",
}

EMAIL_ACCOUNT_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


class AccountStore:
    def __init__(self, path: str | Path | None = None):
        base_path = Path(path) if path else PROJECT_ROOT / "memory" / "global" / "accounts.json"
        if not base_path.is_absolute():
            base_path = PROJECT_ROOT / base_path
        self.path = base_path
        self._regions = self._load_regions()

    def list_accounts(self) -> list[dict[str, Any]]:
        return [self._public_user(user) for user in self._load_accounts()]

    def find_user(self, identifier: str) -> dict[str, Any] | None:
        normalized = str(identifier or "").strip().lower()
        if not normalized:
            return None
        for user in self._load_accounts():
            identifiers = {
                str(user.get("account", "")).strip().lower(),
                str(user.get("user_id", "")).strip().lower(),
            }
            if normalized in identifiers:
                return dict(user)
        return None

    def authenticate_user(self, account: str, password: str) -> dict[str, Any] | None:
        user = self.find_user(account)
        if not user or str(user.get("password", "")) != str(password or ""):
            return None
        return self._public_user(user)

    def get_public_user(self, identifier: str) -> dict[str, Any] | None:
        user = self.find_user(identifier)
        return self._public_user(user) if user else None

    def create_user(
        self,
        *,
        account: str,
        password: str,
        display_name: str,
        region: str,
        district: str,
    ) -> dict[str, Any]:
        normalized_account = self._normalize_account(account)
        if not normalized_account:
            raise ValueError("账号需使用有效邮箱地址")
        if len(str(password or "")) < 4:
            raise ValueError("密码至少需要 4 位")
        accounts = self._load_accounts()
        if any(
            normalized_account in {
                str(item.get("account", "")).strip().lower(),
                str(item.get("user_id", "")).strip().lower(),
            }
            for item in accounts
        ):
            raise ValueError("账号已存在")
        user_id = self._next_user_id(normalized_account, accounts)
        region_meta = self._region_meta(region, district)
        display = str(display_name or "").strip() or normalized_account
        user = {
            "user_id": user_id,
            "account": normalized_account,
            "password": str(password),
            "display_name": display,
            "avatar_text": display[:1] or normalized_account[:1].upper() or "新",
            "account_style_label": "待初始化",
            "behavior_profile": None,
            "region": region_meta.get("region") or region or "guangzhou",
            "district": region_meta.get("district") or district or "tianhe",
            "city_name": region_meta.get("city_name") or "广州",
            "district_name": region_meta.get("district_name") or "天河区",
            "joined_at": datetime.now(timezone.utc).astimezone().date().isoformat(),
            "onboarding_completed": False,
            "profile": {},
            "style": {},
            "privacy": {"memory_paused": False, "local_only": True},
            "history": [],
        }
        accounts.append(user)
        self._save_accounts(accounts)
        return self._public_user(user)

    def update_user(self, user_id: str, **fields: Any) -> dict[str, Any] | None:
        accounts = self._load_accounts()
        updated = None
        for index, user in enumerate(accounts):
            if str(user.get("user_id")) != str(user_id):
                continue
            merged = dict(user)
            for key, value in fields.items():
                if value is not None:
                    merged[key] = value
            accounts[index] = merged
            updated = merged
            break
        if updated is None:
            return None
        self._save_accounts(accounts)
        return self._public_user(updated)

    def _public_user(self, user: dict[str, Any] | None) -> dict[str, Any] | None:
        if not user:
            return None
        public_user = {key: value for key, value in user.items() if key in PUBLIC_ACCOUNT_FIELDS}
        public_user["onboarding_completed"] = bool(
            user.get("onboarding_completed", bool(user.get("behavior_profile")))
        )
        return public_user

    def _load_accounts(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []
        if not isinstance(payload, list):
            return []
        return [item for item in payload if isinstance(item, dict)]

    def _save_accounts(self, accounts: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self.path.with_suffix(f".{os.getpid()}.tmp")
        temp_path.write_text(json.dumps(accounts, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp_path, self.path)

    def _load_regions(self) -> list[dict[str, Any]]:
        path = PROJECT_ROOT / "demo_mock" / "data" / "regions.json"
        if not path.exists():
            return []
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]
        return []

    def _region_meta(self, region: str | None, district: str | None) -> dict[str, Any]:
        normalized_region = str(region or "guangzhou").strip() or "guangzhou"
        normalized_district = str(district or "tianhe").strip() or "tianhe"
        if normalized_district == "all":
            first = next((item for item in self._regions if item.get("region") == normalized_region), None)
            if first:
                return {
                    "region": normalized_region,
                    "district": "all",
                    "city_name": first.get("city_name") or "广州",
                    "district_name": "不限区",
                }
            return {
                "region": normalized_region,
                "district": "all",
                "city_name": "广州",
                "district_name": "不限区",
            }
        for item in self._regions:
            if item.get("region") == normalized_region and item.get("district") == normalized_district:
                return item
        for item in self._regions:
            if item.get("region") == normalized_region:
                return item
        return {
            "region": normalized_region,
            "district": normalized_district,
            "city_name": "广州",
            "district_name": "天河区",
        }

    def _normalize_account(self, account: str) -> str:
        normalized = str(account or "").strip().lower()
        if not EMAIL_ACCOUNT_RE.fullmatch(normalized):
            return ""
        return normalized

    def _next_user_id(self, account: str, accounts: list[dict[str, Any]]) -> str:
        slug = re.sub(r"[^a-z0-9]+", "_", str(account or "").strip().lower()).strip("_")
        slug = re.sub(r"_+", "_", slug)[:24].rstrip("_") or "user"
        candidate = f"u_{slug}"
        existing = {str(item.get("user_id", "")) for item in accounts}
        if candidate not in existing:
            return candidate
        index = 2
        while f"{candidate}_{index}" in existing:
            index += 1
        return f"{candidate}_{index}"