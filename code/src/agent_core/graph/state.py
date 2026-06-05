from __future__ import annotations

from typing import Any, TypedDict


class AgentGraphState(TypedDict, total=False):
    graph_run_id: str
    thread_id: str
    node_name: str
    command: str
    request: Any
    response: Any
    snapshot: dict[str, Any]
    errors: list[str]
    metrics: list[dict[str, Any]]

