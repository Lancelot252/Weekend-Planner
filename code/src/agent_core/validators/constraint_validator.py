from __future__ import annotations

from ...models import ParsedConstraint


class IntentValidator:
    def validate(self, parsed: ParsedConstraint) -> list[str]:
        errors: list[str] = []
        if parsed.party_size is not None and parsed.party_size <= 0:
            errors.append("party_size must be positive")
        if parsed.duration_hours is not None and parsed.duration_hours <= 0:
            errors.append("duration_hours must be positive")
        return errors

