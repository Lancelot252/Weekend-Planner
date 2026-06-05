from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from .llm import LLMClient
from .memory import Memory
from .models import ReevaluationResult
from .tools import MockToolProvider


SYSTEM_PROMPT = (
    "You are a plan monitoring agent. Use the supplied demo availability status, "
    "weather status, explain risks, and return strict JSON. "
    "suggested_alternative must be null or an object. "
    "suggested_alternatives must be an array of objects only; never return plain strings."
)


class Monitor:
    def __init__(self, tools: MockToolProvider, memory: Memory, llm_client: LLMClient):
        self.tools = tools
        self.memory = memory
        self.llm_client = llm_client

    def evaluate(self, plan_id: str, region: str = "guangzhou", district: str = "tianhe") -> ReevaluationResult:
        plan = self.memory.read_plan_snapshot(plan_id)
        evaluated_at = datetime.now(timezone.utc).isoformat()
        if not plan:
            return ReevaluationResult(plan_id=plan_id, status="not_found", last_evaluated_at=evaluated_at)

        candidate = self._selected_candidate(plan)
        timeline = candidate.get("timeline", []) if candidate else []
        statuses = [self._status_for_step(step, plan, region, district) for step in timeline]
        prompt = (
            "Evaluate current plan risk. Return JSON with plan_id, status(ok/needs_attention), "
            "last_evaluated_at, timeline[{step_id,risk_level,risk_detail,suggested_alternative}], "
            "and suggested_alternatives. Base the decision only on availability_status, including weather.\n"
            "Schema rules:\n"
            "- suggested_alternative: null or object only.\n"
            "- suggested_alternative object keys should use structured fields such as "
            "{poi_id?, restaurant_id?, title, reason, action?}.\n"
            "- suggested_alternatives: array of objects only, never strings.\n"
            "- If you only have a text suggestion, wrap it as an object like "
            "{\"title\":\"建议调整\",\"reason\":\"...\"}.\n"
            f"plan_id: {plan_id}\n"
            f"last_evaluated_at: {evaluated_at}\n"
            f"plan: {json.dumps(timeline, ensure_ascii=False)}\n"
            f"availability_status: {json.dumps(statuses, ensure_ascii=False)}"
        )
        payload = self.llm_client.parse_json(prompt, SYSTEM_PROMPT)
        payload.setdefault("plan_id", plan_id)
        payload.setdefault("last_evaluated_at", evaluated_at)
        payload = self._normalize_payload(payload, timeline)
        return ReevaluationResult.model_validate(payload)

    def _selected_candidate(self, plan: dict) -> dict | None:
        candidates = plan.get("candidates") or []
        if not candidates:
            return None
        index = int(plan.get("recommended_index") or 0)
        return candidates[index] if 0 <= index < len(candidates) else candidates[0]

    def _status_for_step(self, step: dict, plan: dict, region: str, district: str) -> dict:
        party_size = int((plan.get("parsed") or {}).get("party_size") or 1)
        start_time = self._start_time(step.get("time"))
        weather = self.tools.get_weather_forecast(region=region, district=district, time=start_time)
        if step.get("restaurant_id"):
            availability = self.tools.check_availability(
                resource_id=step["restaurant_id"],
                resource_type="restaurant",
                time=start_time,
                party_size=party_size,
            )
            return {"step_id": step["step_id"], "resource_type": "restaurant", "availability": availability, "weather": weather}
        if step.get("poi_id"):
            availability = self.tools.check_availability(
                resource_id=step["poi_id"],
                resource_type="poi",
                time=start_time,
                party_size=party_size,
            )
            return {"step_id": step["step_id"], "resource_type": "poi", "availability": availability, "weather": weather}
        return {"step_id": step["step_id"], "resource_type": step.get("type"), "availability": None, "weather": weather}

    def _start_time(self, value: str | None) -> str:
        if not value:
            return "14:00"
        return value.split("-", 1)[0]

    def _normalize_payload(self, payload: dict[str, Any], timeline: list[dict[str, Any]]) -> dict[str, Any]:
        step_lookup = {
            str(step.get("step_id")): step
            for step in timeline
            if step.get("step_id")
        }

        normalized_timeline = []
        for item in payload.get("timeline") or []:
            if not isinstance(item, dict):
                continue
            step = step_lookup.get(str(item.get("step_id")))
            normalized_item = dict(item)
            normalized_item["suggested_alternative"] = self._normalize_suggestion_object(
                item.get("suggested_alternative"),
                step=step,
                default_title="建议调整",
            )
            normalized_timeline.append(normalized_item)
        payload["timeline"] = normalized_timeline

        normalized_alternatives = []
        for item in payload.get("suggested_alternatives") or []:
            normalized = self._normalize_suggestion_object(
                item,
                step=None,
                default_title="建议替代方案",
            )
            if normalized is not None:
                normalized_alternatives.append(normalized)
        payload["suggested_alternatives"] = normalized_alternatives
        return payload

    def _normalize_suggestion_object(
        self,
        suggestion: Any,
        *,
        step: dict[str, Any] | None,
        default_title: str,
    ) -> dict[str, Any] | None:
        if suggestion is None:
            return None

        if isinstance(suggestion, str):
            text = suggestion.strip()
            if not text:
                return None
            title = step.get("title") if step and step.get("title") else default_title
            normalized = {"title": title, "reason": text}
            self._attach_step_resource(normalized, step)
            return normalized

        if isinstance(suggestion, dict):
            normalized = dict(suggestion)
            title = str(normalized.get("title") or "").strip()
            reason = str(normalized.get("reason") or normalized.get("detail") or "").strip()
            action = str(normalized.get("action") or "").strip()

            if not title:
                title = step.get("title") if step and step.get("title") else default_title
            if not reason:
                reason = action or title

            normalized["title"] = title
            normalized["reason"] = reason
            self._attach_step_resource(normalized, step)
            return normalized

        return {
            "title": step.get("title") if step and step.get("title") else default_title,
            "reason": str(suggestion),
        }

    def _attach_step_resource(self, suggestion: dict[str, Any], step: dict[str, Any] | None) -> None:
        if not step:
            return
        if step.get("poi_id") and not suggestion.get("poi_id"):
            suggestion["poi_id"] = step["poi_id"]
        if step.get("restaurant_id") and not suggestion.get("restaurant_id"):
            suggestion["restaurant_id"] = step["restaurant_id"]
