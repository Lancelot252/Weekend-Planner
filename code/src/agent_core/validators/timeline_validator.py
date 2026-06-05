from __future__ import annotations

from ...models import PlanStep


class TimelineValidator:
    def validate(self, timeline: list[PlanStep]) -> list[str]:
        errors: list[str] = []
        previous_end = ""
        for step in timeline:
            if not step.step_id:
                errors.append("timeline step missing step_id")
            if "-" not in (step.time or ""):
                continue
            start, end = [part.strip() for part in step.time.split("-", 1)]
            if previous_end and start != previous_end:
                errors.append(f"timeline gap before {step.step_id}: {previous_end} -> {start}")
            previous_end = end
        return errors

