from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from ...config import PROJECT_ROOT


class GraphRunLogger:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        if not self.path.is_absolute():
            self.path = PROJECT_ROOT / self.path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def new_run_id(self) -> str:
        return f"gr_{uuid4().hex}"

    def save_node(
        self,
        *,
        graph_run_id: str,
        node_name: str,
        input_state: dict[str, Any],
        output_state: dict[str, Any] | None = None,
        status: str = "success",
        error: str | None = None,
        elapsed_ms: int = 0,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                insert into graph_node_runs(
                    graph_run_id, node_name, input_state_json, output_state_json,
                    status, error, elapsed_ms, created_at
                ) values (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    graph_run_id,
                    node_name,
                    self._json(input_state),
                    self._json(output_state or {}),
                    status,
                    error,
                    elapsed_ms,
                    self._now(),
                ),
            )

    def save_tool_call(
        self,
        *,
        graph_run_id: str,
        tool_name: str,
        idempotency_key: str,
        input_payload: dict[str, Any],
        output_payload: dict[str, Any],
        status: str,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                insert or ignore into tool_call_logs(
                    idempotency_key, graph_run_id, tool_name, input_json,
                    output_json, status, created_at
                ) values (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    idempotency_key,
                    graph_run_id,
                    tool_name,
                    self._json(input_payload),
                    self._json(output_payload),
                    status,
                    self._now(),
                ),
            )

    def get_tool_call(self, idempotency_key: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "select output_json from tool_call_logs where idempotency_key = ? and status = 'success'",
                (idempotency_key,),
            ).fetchone()
        if not row:
            return None
        return json.loads(row["output_json"])

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                create table if not exists graph_node_runs(
                    id integer primary key autoincrement,
                    graph_run_id text not null,
                    node_name text not null,
                    input_state_json text not null,
                    output_state_json text not null,
                    status text not null,
                    error text,
                    elapsed_ms integer not null default 0,
                    created_at text not null
                )
                """
            )
            conn.execute(
                """
                create table if not exists tool_call_logs(
                    idempotency_key text primary key,
                    graph_run_id text not null,
                    tool_name text not null,
                    input_json text not null,
                    output_json text not null,
                    status text not null,
                    created_at text not null
                )
                """
            )

    def _json(self, value: Any) -> str:
        return json.dumps(value, ensure_ascii=False, default=str)

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()

