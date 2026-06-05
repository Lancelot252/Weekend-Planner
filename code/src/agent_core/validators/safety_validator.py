from __future__ import annotations

from ...models import ExecuteRequest, ExecutionAction


MUTATING_ACTIONS = {"reserve_restaurant", "book_activity_ticket", "book_ride", "send_message"}


class ExecutionSafetyValidator:
    def validate_confirmation(self, request: ExecuteRequest, actions: list[ExecutionAction]) -> list[str]:
        errors: list[str] = []
        confirmed = set(request.confirmed_steps)
        for action in actions:
            if action.type in MUTATING_ACTIONS and action.step_id not in confirmed:
                errors.append(f"action requires confirmation: {action.step_id}")
        return errors

