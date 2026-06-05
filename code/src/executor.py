from __future__ import annotations

from datetime import datetime

from .models import ExecuteRequest, ExecutionDecisionRequired, ExecutionResult, ExecutionResultItem, ExecutionSummary, UnsupportedExecutionAction
from .tools import MockToolProvider


NON_BOOKING_ACTIVITY_TERMS = (
    "咖啡",
    "咖啡馆",
    "咖啡店",
    "咖啡厅",
    "coffee",
    "cafe",
    "茶饮",
    "奶茶",
    "饮品",
    "甜品",
    "下午茶",
    "轻食",
)


class Executor:
    def __init__(self, tools: MockToolProvider):
        self.tools = tools

    def execute(self, request: ExecuteRequest, plan_snapshot: dict | None = None) -> ExecutionResult:
        candidate = self._select_candidate(request, plan_snapshot)
        if not candidate:
            return ExecutionResult(
                plan_id=request.plan_id,
                status="failed",
                results=[],
                summary=ExecutionSummary(success_count=0, failed_count=0, pending_count=len(request.confirmed_steps)),
            )

        party_size = self._party_size(plan_snapshot)
        weather_context = self._weather_context(plan_snapshot)
        system_time_context = self._system_time_context(plan_snapshot)
        results = []
        decision_required = []
        unsupported_actions = []
        for step_id in request.confirmed_steps:
            action = self._action_for_step(candidate, step_id, request.selected_transport_modes)
            if not action:
                results.append(
                    ExecutionResultItem(
                        step_id=step_id,
                        action="unknown",
                        status="failed",
                        error="No executable action was saved for this plan step.",
                    )
                )
                continue
            if self._is_unsupported_action(action):
                unsupported_actions.append(self._unsupported_action(step_id, action, candidate))
                continue
            action = self._apply_execution_decision(dict(action), request.execution_decisions.get(step_id))
            action.setdefault("idempotency_key", self._idempotency_key(request.plan_id, step_id, action, request.execution_decisions.get(step_id)))
            if action.get("type") == "book_ride":
                action["weather_context"] = weather_context
            result = self._execute_action(step_id, action, party_size, system_time_context)
            decision = self._decision_required_for_result(step_id, action, result, candidate)
            if decision:
                decision_required.append(decision)
                continue
            results.append(result)

        failed = sum(1 for item in results if item.status == "failed")
        manual_required = sum(1 for item in results if item.status == "manual_required")
        status = "requires_decision" if decision_required else ("success" if failed == 0 and manual_required == 0 else "partial_success")
        if not decision_required and failed == len(results) and results and manual_required == 0:
            status = "failed"
        return ExecutionResult(
            plan_id=request.plan_id,
            status=status,
            results=results,
            summary=ExecutionSummary(success_count=len(results) - failed - manual_required, failed_count=failed, pending_count=manual_required + len(decision_required)),
            unsupported_actions=unsupported_actions,
            decision_required=decision_required,
        )

    def _select_candidate(self, request: ExecuteRequest, plan_snapshot: dict | None) -> dict | None:
        candidates = (plan_snapshot or {}).get("candidates") or []
        if not candidates:
            timeline = (plan_snapshot or {}).get("timeline") or []
            if timeline:
                return {
                    "candidate_id": request.candidate_id or "selected_path",
                    "timeline": timeline,
                    "actions": self._derive_actions_from_timeline(timeline),
                }
            return None
        if request.candidate_id:
            selected = next((item for item in candidates if item.get("candidate_id") == request.candidate_id), None)
            if selected:
                return selected
        index = int((plan_snapshot or {}).get("recommended_index") or 0)
        return candidates[index] if 0 <= index < len(candidates) else candidates[0]

    def _action_for_step(self, candidate: dict, step_id: str, selected_transport_modes: dict[str, str] | None = None) -> dict | None:
        step = next((item for item in candidate.get("timeline", []) if item.get("step_id") == step_id), {})
        if step.get("type") == "transport":
            return self._derive_action_from_step(step, (selected_transport_modes or {}).get(step_id))
        resource_ids = {step_id, step.get("poi_id"), step.get("restaurant_id")}
        for action in candidate.get("actions", []):
            if action.get("step_id") == step_id or action.get("target") in resource_ids:
                enriched = dict(action)
                if step.get("time") and not enriched.get("time_window"):
                    enriched["time_window"] = step.get("time")
                if enriched.get("type") == "book_activity_ticket" and self._is_non_booking_activity_step(step):
                    return self._visit_activity_action(step, enriched.get("time"), enriched.get("time_window"))
                return enriched
        return self._derive_action_from_step(step, (selected_transport_modes or {}).get(step_id)) if step else None

    def _derive_actions_from_timeline(self, timeline: list[dict]) -> list[dict]:
        return [
            action
            for step in timeline
            if (action := self._derive_action_from_step(step))
        ]

    def _derive_action_from_step(self, step: dict, selected_transport_mode: str | None = None) -> dict | None:
        step_type = step.get("type")
        step_id = step.get("step_id")
        start_time = (step.get("time") or "").split("-")[0] or "14:00"
        time_window = step.get("time") or start_time
        if self._is_external_step(step):
            return {
                "type": "external_navigation",
                "target": step.get("restaurant_id") or step.get("poi_id") or step.get("external_resource_id") or step.get("title"),
                "step_id": step_id,
                "time": start_time,
                "time_window": time_window,
                "title": step.get("title") or "外部地点",
                "address": step.get("address") or "",
                "location": step.get("location") or "",
                "phone": step.get("external_contact_phone") or "",
                "mode": step.get("external_action_mode") or "external_navigation",
            }
        if step_type in {"restaurant", "meal"}:
            return {
                "type": "reserve_restaurant",
                "target": self._canonical_resource_id(step.get("restaurant_id") or step.get("poi_id"), "restaurant"),
                "step_id": step_id,
                "time": start_time,
                "time_window": time_window,
            }
        if step_type == "activity":
            if self._is_non_booking_activity_step(step):
                return self._visit_activity_action(step, start_time, time_window)
            return {
                "type": "book_activity_ticket",
                "target": self._canonical_resource_id(step.get("poi_id"), "poi"),
                "step_id": step_id,
                "time": start_time,
                "time_window": time_window,
            }
        if step_type == "transport":
            transport = step.get("transport_from_parent") or {}
            mode = self._transport_mode(transport, selected_transport_mode)
            if mode not in {"taxi", "drive"}:
                return {
                    "type": "self_transport",
                    "target": transport.get("destination_name") or step.get("title") or "destination",
                    "step_id": step_id,
                    "time": start_time,
                    "time_window": time_window,
                    "mode": mode,
                    "to": transport.get("destination_name") or step.get("title") or "destination",
                }
            return {
                "type": "book_ride",
                "target": transport.get("destination_name") or step.get("title") or "destination",
                "step_id": step_id,
                "time": start_time,
                "time_window": time_window,
                "from_location": transport.get("origin_name") or "home",
                "to": transport.get("destination_name") or step.get("title") or "destination",
            }
        if step_type == "message":
            return {
                "type": "send_message",
                "target": step.get("target_user_id") or "u_001",
                "step_id": step_id,
                "content": step.get("detail") or step.get("title") or "",
            }
        return None

    def _canonical_resource_id(self, resource_id: object, resource_type: str) -> str:
        raw = str(resource_id or "").strip()
        if not raw:
            return ""
        if resource_type == "poi":
            collection = self.tools.store.pois
            id_key = "poi_id"
            candidates = [raw]
            if raw.startswith("amap_") and not raw.startswith("a_amap_"):
                candidates.append(f"a_{raw}")
            elif raw.startswith("B") and not raw.startswith("a_amap_"):
                candidates.append(f"a_amap_{raw}")
        else:
            collection = self.tools.store.restaurants
            id_key = "restaurant_id"
            candidates = [raw]
            if raw.startswith("amap_") and not raw.startswith("r_amap_"):
                candidates.append(f"r_{raw}")
            elif raw.startswith("B") and not raw.startswith("r_amap_"):
                candidates.append(f"r_amap_{raw}")
        for candidate in dict.fromkeys(candidates):
            if any(item.get(id_key) == candidate for item in collection):
                return candidate
        return raw

    def _visit_activity_action(self, step: dict, start_time: str | None = None, time_window: str | None = None) -> dict:
        target = step.get("poi_id") or step.get("restaurant_id") or step.get("title")
        return {
            "type": "visit_activity",
            "target": self._canonical_resource_id(target, "poi") if step.get("poi_id") else str(target or ""),
            "step_id": step.get("step_id"),
            "time": start_time or (step.get("time") or "").split("-")[0] or "14:00",
            "time_window": time_window or step.get("time") or start_time or "14:00",
            "title": step.get("title") or "到店活动",
        }

    def _is_non_booking_activity_step(self, step: dict) -> bool:
        if step.get("type") != "activity":
            return False
        text = self._step_resource_text(step).lower()
        return any(term in text for term in NON_BOOKING_ACTIVITY_TERMS)

    def _step_resource_text(self, step: dict) -> str:
        parts = [
            step.get("title"),
            step.get("detail"),
            step.get("category"),
            step.get("category_v2"),
            step.get("resource_category"),
        ]
        poi_id = self._canonical_resource_id(step.get("poi_id"), "poi") if step.get("poi_id") else ""
        if poi_id:
            resource = next((item for item in self.tools.store.pois if item.get("poi_id") == poi_id), None)
            if resource:
                parts.extend([
                    resource.get("name"),
                    resource.get("category"),
                    resource.get("category_v2"),
                    resource.get("sub_category"),
                    " ".join(str(tag) for tag in resource.get("tags") or []),
                ])
        return " ".join(str(part) for part in parts if part)

    def _is_unsupported_action(self, action: dict) -> bool:
        return False

    def _unsupported_action(self, step_id: str, action: dict, candidate: dict) -> UnsupportedExecutionAction:
        action_type = action.get("type") or "unknown"
        step = next((item for item in candidate.get("timeline", []) if item.get("step_id") == step_id), {})
        title = step.get("title") or action.get("target") or step_id
        reason = "该动作当前无法自动执行，已作为兼容占位返回。"
        return UnsupportedExecutionAction(step_id=step_id, action=action_type, title=title, reason=reason)

    def _is_external_step(self, step: dict) -> bool:
        source = str(step.get("resource_source") or "")
        return source.startswith("amap_") or bool(step.get("external_action_mode"))

    def _execute_action(self, step_id: str, action: dict, party_size: int, system_time_context: dict | None = None) -> ExecutionResultItem:
        action_type = action.get("type", "unknown")
        system_time_context = system_time_context or self._system_time_context(None)
        try:
            if action_type == "reserve_restaurant":
                result = self.tools.reserve_restaurant(
                    restaurant_id=action.get("target") or "",
                    time=action.get("time") or "18:00",
                    party_size=party_size,
                    time_window=action.get("time_window"),
                )
            elif action_type == "book_activity_ticket":
                result = self.tools.book_activity_ticket(
                    poi_id=action.get("target") or "",
                    time=action.get("time") or "14:00",
                    party_size=party_size,
                    members=[],
                    time_window=action.get("time_window"),
                )
            elif action_type == "visit_activity":
                result = {
                    "success": True,
                    "status": "confirmed",
                    "detail": "无需系统预约，已记录到店确认。",
                    "time": action.get("time") or "14:00",
                    "target": action.get("title") or action.get("target"),
                    "visit_type": "no_reservation_required",
                }
            elif action_type == "book_ride":
                result = self.tools.book_ride(
                    from_location=action.get("from_location") or "home",
                    to=action.get("to") or action.get("target") or "destination",
                    time=action.get("time") or "14:00",
                    passenger_count=party_size,
                    weather_context=action.get("weather_context"),
                    idempotency_key=action.get("idempotency_key"),
                    system_time_context=system_time_context,
                )
            elif action_type == "self_transport":
                result = {
                    "success": True,
                    "detail": f"{self._transport_mode_label(action.get('mode'))}方案已确认，无需系统预订。",
                    "time": action.get("time") or "14:00",
                    "target": action.get("target") or action.get("to"),
                    "mode": action.get("mode") or "walk",
                }
            elif action_type == "external_navigation":
                phone = action.get("phone") or "暂无电话"
                address = action.get("address") or action.get("location") or "地址待确认"
                result = {
                    "success": action.get("mode") != "manual_navigation",
                    "manual_required": action.get("mode") == "manual_navigation",
                    "detail": f"请自行导航前往并确认营业状态；电话：{phone}；地址：{address}",
                    "time": action.get("time") or "14:00",
                    "target": action.get("title") or action.get("target"),
                    "phone": phone,
                    "address": address,
                }
            elif action_type == "send_message":
                result = self.tools.send_message(
                    user_id=action.get("target") or "u_001",
                    content=action.get("content") or "",
                )
            else:
                result = {"success": False, "error": f"Unsupported action type: {action_type}"}
        except Exception as exc:
            result = {"success": False, "error": str(exc)}

        if result.get("success") or result.get("manual_required"):
            result = {
                **result,
                "executed_at": result.get("executed_at") or system_time_context.get("iso"),
                "executed_time": result.get("executed_time") or system_time_context.get("time"),
                "execution_timezone": result.get("execution_timezone") or system_time_context.get("timezone"),
                "execution_date": result.get("execution_date") or system_time_context.get("date"),
            }

        return ExecutionResultItem(
            step_id=step_id,
            action=action_type,
            status="manual_required" if result.get("manual_required") else ("success" if result.get("success") else "failed"),
            result=result if result.get("success") or result.get("manual_required") else None,
            error=None if result.get("success") or result.get("manual_required") else result.get("error", "execution failed"),
            fallback_suggested=self._fallback_suggested(action_type, result),
        )

    def _apply_execution_decision(self, action: dict, decision: str | None) -> dict:
        if not decision:
            return action
        if decision == "keep_retry":
            return action
        if decision.startswith("switch_") and action.get("type") == "book_ride":
            mode = decision.removeprefix("switch_") or "metro"
            return {
                "type": "self_transport",
                "target": action.get("target") or action.get("to"),
                "step_id": action.get("step_id"),
                "time": action.get("time"),
                "time_window": action.get("time_window"),
                "mode": mode,
                "to": action.get("to") or action.get("target"),
            }
        if decision.startswith("use_slot:") and action.get("type") in {"reserve_restaurant", "book_activity_ticket"}:
            action["time"] = decision.split(":", 1)[1]
        return action

    def _decision_required_for_result(self, step_id: str, action: dict, result: ExecutionResultItem, candidate: dict) -> ExecutionDecisionRequired | None:
        if result.status != "failed" or not result.fallback_suggested:
            return None
        options = self._decision_options_for_result(action, result, candidate)
        if not options:
            return None
        step = self._step_for_action(candidate, step_id)
        return ExecutionDecisionRequired(
            step_id=step_id,
            action=result.action,
            title=step.get("title") or action.get("target") or step_id,
            reason=result.error or result.fallback_suggested.get("detail") or "该动作需要用户选择后继续执行。",
            reason_code=str(result.fallback_suggested.get("reason_code") or "recoverable_execution_failed"),
            options=options,
        )

    def _decision_options_for_result(self, action: dict, result: ExecutionResultItem, candidate: dict) -> list[dict]:
        fallback = result.fallback_suggested or {}
        options = [
            {
                "id": "keep_retry",
                "label": "保留原方案/稍后重试",
                "description": "暂不更换计划，保留该动作等待后续重试。",
                "recommended": False,
            }
        ]
        if result.action == "book_ride":
            modes = self._transport_fallback_modes(candidate, action.get("step_id") or result.step_id)
            if not modes:
                modes = [fallback.get("mode") or "metro"]
            if not any(mode not in {"taxi", "drive"} for mode in modes):
                modes.append(fallback.get("mode") or "metro")
            for mode in dict.fromkeys(modes):
                if mode in {"taxi", "drive"}:
                    continue
                options.append(
                    {
                        "id": f"switch_{mode}",
                        "label": f"改用{self._transport_mode_label(mode)}",
                        "description": fallback.get("detail") or "改用更稳定的交通方式继续执行。",
                        "recommended": mode == (fallback.get("mode") or "metro"),
                    }
                )
        elif fallback.get("fallback_slot"):
            slot = fallback["fallback_slot"]
            options.append(
                {
                    "id": f"use_slot:{slot}",
                    "label": f"改约 {slot}",
                    "description": fallback.get("detail") or f"使用后端返回的可预约时段 {slot} 继续执行。",
                    "recommended": True,
                }
            )
        return options

    def _step_for_action(self, candidate: dict, step_id: str) -> dict:
        return next((item for item in candidate.get("timeline", []) if item.get("step_id") == step_id), {})

    def _transport_fallback_modes(self, candidate: dict, step_id: str) -> list[str]:
        step = self._step_for_action(candidate, step_id)
        transport = step.get("transport_from_parent") or {}
        return [
            str(option.get("mode") or "")
            for option in transport.get("options") or []
            if option.get("mode")
        ]

    def _party_size(self, plan_snapshot: dict | None) -> int:
        parsed = (plan_snapshot or {}).get("parsed") or {}
        return int(parsed.get("party_size") or 1)

    def _weather_context(self, plan_snapshot: dict | None) -> dict | None:
        parsed = (plan_snapshot or {}).get("parsed") or {}
        context = parsed.get("weather_context") if isinstance(parsed, dict) else None
        return context if isinstance(context, dict) and context else None

    def _system_time_context(self, plan_snapshot: dict | None) -> dict:
        parsed = (plan_snapshot or {}).get("parsed") or {}
        frontend_context = parsed.get("system_time_context") if isinstance(parsed, dict) else None
        now = datetime.now().astimezone()
        context = frontend_context if isinstance(frontend_context, dict) else {}
        return {
            "iso": now.isoformat(timespec="seconds"),
            "date": now.strftime("%Y-%m-%d"),
            "time": now.strftime("%H:%M"),
            "timezone": now.tzname() or context.get("timezone") or "",
            "client_iso": context.get("iso") or context.get("client_iso") or "",
            "client_timezone": context.get("timezone") or "",
            "target_date": parsed.get("target_date") if isinstance(parsed, dict) else "",
        }

    def _fallback_suggested(self, action_type: str, result: dict) -> dict | None:
        if result.get("success") or result.get("manual_required"):
            return None
        if action_type == "book_ride" and result.get("status") == "dispatch_failed":
            fallback_mode = result.get("fallback_mode") or "metro"
            retry_minutes = result.get("retry_after_minutes")
            retry_text = f"{retry_minutes} 分钟后可重试叫车。" if retry_minutes else "稍后可重试叫车。"
            return {
                "title": f"改用{self._transport_mode_label(fallback_mode)}",
                "detail": f"{result.get('fallback_reason') or '当前运力紧张，建议先改用更稳定的交通方式。'}{retry_text}",
                "mode": fallback_mode,
                "retry_after_minutes": retry_minutes,
                "reason_code": "dispatch_failed",
            }
        if action_type in {"reserve_restaurant", "book_activity_ticket"} and result.get("status") == "unavailable" and result.get("retryable"):
            fallback_slot = result.get("fallback_slot")
            return {
                "title": f"改约 {fallback_slot}" if fallback_slot else "稍后重试",
                "detail": result.get("error") or "当前时段不可锁定，可选择可用时段后继续执行。",
                "fallback_slot": fallback_slot,
                "reason_code": "slot_unavailable",
            }
        return None

    def _idempotency_key(self, plan_id: str, step_id: str, action: dict, decision: str | None = None) -> str:
        suffix = f":{decision}" if decision else ""
        return f"{plan_id}:{step_id}:{action.get('type', 'unknown')}{suffix}"

    def _transport_mode(self, transport: dict, selected_transport_mode: str | None = None) -> str:
        if selected_transport_mode:
            return selected_transport_mode
        recommended = transport.get("recommended_mode")
        options = transport.get("options") or []
        for option in options:
            if option.get("mode") == recommended or option.get("is_recommended"):
                return option.get("mode") or recommended or "taxi"
        return recommended or "taxi"

    def _transport_mode_label(self, mode: str | None) -> str:
        return {"walk": "步行", "metro": "地铁", "bus": "公交", "taxi": "打车", "drive": "自驾"}.get(mode or "", "交通")
