from __future__ import annotations


class FeedbackStore:
    def __init__(self, memory):
        self.memory = memory

    def append(self, plan_id: str, event: dict) -> None:
        self.memory.append_feedback_event(plan_id, event)

