from __future__ import annotations


NON_MAIN_MEAL_TERMS = (
    "霸王茶姬",
    "茶饮",
    "奶茶",
    "饮品",
    "咖啡",
    "coffee",
    "cafe",
    "甜品",
    "小吃",
    "酒吧",
    "bar",
    "轻食",
)


class PlanQualityValidator:
    def validate_main_payloads(self, steps: list[dict]) -> list[str]:
        errors: list[str] = []
        meal_slots: set[str] = set()
        meal_restaurants: set[str] = set()
        resources: set[str] = set()
        for payload in steps:
            step = payload.get("step") if isinstance(payload.get("step"), dict) else payload
            if not isinstance(step, dict):
                continue
            step_type = str(step.get("type") or "").strip()
            resource_id = str(step.get("poi_id") or step.get("restaurant_id") or "").strip()
            if resource_id:
                if resource_id in resources:
                    errors.append(f"duplicate main resource id: {resource_id}")
                resources.add(resource_id)
            if step_type != "meal":
                continue
            slot = str(step.get("meal_slot") or "").strip()
            if slot:
                if slot in meal_slots:
                    errors.append(f"duplicate meal slot: {slot}")
                meal_slots.add(slot)
            restaurant_id = str(step.get("restaurant_id") or "").strip()
            if restaurant_id:
                if restaurant_id in meal_restaurants:
                    errors.append(f"meal restaurant reused across main chain: {restaurant_id}")
                meal_restaurants.add(restaurant_id)
            title = str(step.get("title") or payload.get("title") or "").strip()
            haystack = " ".join(
                str(part or "")
                for part in [
                    title,
                    step.get("detail"),
                    payload.get("summary"),
                    step.get("category"),
                    step.get("cuisine"),
                    step.get("sub_cuisine"),
                ]
            ).lower()
            if any(term.lower() in haystack for term in NON_MAIN_MEAL_TERMS):
                errors.append(f"non-main-meal resource marked as meal: {title or restaurant_id or resource_id}")
        return errors

    def validate_timeline_steps(self, steps: list) -> list[str]:
        errors: list[str] = []
        previous_end: int | None = None
        for step in steps:
            step_type = getattr(step, "type", None)
            time_text = str(getattr(step, "time", "") or "")
            start, end = self._time_range_minutes(time_text)
            title = str(getattr(step, "title", "") or "")
            if start is None or end is None:
                errors.append(f"timeline step missing valid time: {title or step_type}")
                continue
            if previous_end is not None and start != previous_end:
                errors.append(f"timeline is not continuous before: {title or step_type}")
            previous_end = end
            if step_type != "meal":
                continue
            slot = getattr(step, "meal_slot", None)
            if slot == "lunch" and not self._in_window(start, end, 11 * 60 + 30, 13 * 60 + 30):
                errors.append(f"lunch outside lunch window: {title or time_text}")
            if slot == "dinner" and not self._in_window(start, end, 17 * 60 + 30, 20 * 60):
                errors.append(f"dinner outside dinner window: {title or time_text}")
        return errors

    def _time_range_minutes(self, value: str) -> tuple[int | None, int | None]:
        if "-" not in value:
            return None, None
        start = self._clock_minutes(value.split("-", 1)[0])
        end = self._clock_minutes(value.split("-", 1)[1])
        if start is None or end is None:
            return None, None
        if end < start:
            end += 24 * 60
        return start, end

    def _clock_minutes(self, value: str) -> int | None:
        parts = str(value or "").strip().split(":", 1)
        if len(parts) != 2:
            return None
        try:
            hours = int(parts[0]) % 24
            minutes = int(parts[1])
        except ValueError:
            return None
        if minutes < 0 or minutes > 59:
            return None
        return hours * 60 + minutes

    def _in_window(self, start: int, end: int, window_start: int, window_end: int) -> bool:
        return max(start, window_start) <= min(end, window_end)
