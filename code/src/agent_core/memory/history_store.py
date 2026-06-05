from __future__ import annotations


class HistoryStore:
    def __init__(self, memory):
        self.memory = memory

    def recent(self, limit: int = 10) -> list[dict]:
        return self.memory.read_recent_history(limit)

