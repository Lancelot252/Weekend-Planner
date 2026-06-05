from __future__ import annotations

from pathlib import Path

from ...config import PROJECT_ROOT


def resolve_memory_path(path: str | Path) -> Path:
    resolved = Path(path)
    if not resolved.is_absolute():
        resolved = PROJECT_ROOT / resolved
    return resolved


class AgentCorePlanCache:
    """Small adapter around the existing plan snapshot files.

    The current product already stores rich plan snapshots as JSON files. The
    graph layer keeps using those files and stores run-level telemetry in
    SQLite, avoiding a high-risk migration of the user-facing contract.
    """

    def __init__(self, legacy_agent):
        self.legacy_agent = legacy_agent

    def read_snapshot(self, plan_id: str, region: str, district: str, user_id: str) -> dict | None:
        memory = self.legacy_agent._memory(region, district, user_id)
        return memory.read_plan_snapshot(plan_id)

