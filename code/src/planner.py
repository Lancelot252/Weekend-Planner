from __future__ import annotations

import json
import math
import random

from .config import AgentConfig
from .llm import LLMClient
from .models import CandidatePlan, MerchantEvaluation, ParsedConstraint
from .tools import MockToolProvider


SYSTEM_PROMPT = (
    "You are a local weekend planning agent. Use only the provided demo database candidates. "
    "Return strict JSON with a top-level `candidates` array.\n"
    "PRIORITY RULES:\n"
    "1. The `constraint` object is the PRIMARY signal — it captures what the user wants RIGHT NOW. "
    "Build plans that match constraint.scene_type, constraint.activity_preferences, and constraint.diet_preferences.\n"
    "2. The `profile` object is HISTORICAL context — use it only as a tiebreaker when constraint fields "
    "are empty or multiple candidates are equally good. Never let profile override constraint.\n"
    "3. If constraint.scene_type is 'friends', select POIs suitable_for 'friends' and restaurants "
    "tagged for social gatherings. Do NOT suggest family/children-oriented venues.\n"
    "4. If constraint.scene_type is 'solo', prefer quiet, individual-friendly venues.\n"
    "5. If constraint.scene_type is 'family', prioritize child-friendly venues with family tags.\n"
    "6. If constraint.scene_type is 'couple', prefer quiet, atmospheric, walkable venues and restaurants.\n"
    "7. The `score` must reflect how well each candidate matches the CONSTRAINT, not the profile.\n"
    "8. Every restaurant timeline step MUST include merchant_evaluation with at least these 8 "
    "0-100 dimensions: taste_quality, price_value, distance_convenience, queue_reservation, "
    "service_stability, environment_fit, dietary_match, party_fit.\n"
    "9. If profile.behavior_profile is present, briefly reflect why the plan fits that account behavior type "
    "in summary/share_message, but never override the current constraint.\n"
    "10. Use weather_context and agent_evidence.weather_fit when choosing indoor/outdoor activities, "
    "transport, risks, and alternatives. Rain, high wind, heat, and high UV should reduce long outdoor walking."
)

CHILD_NODE_SYSTEM_PROMPT = (
    "You generate lightweight selectable plan-tree child nodes. "
    "Return raw strict JSON only, with a top-level child_nodes array. "
    "Do not use markdown, comments, actions, full timeline, or risk analysis."
)

MAIN_CHAIN_SYSTEM_PROMPT = (
    "You generate one executable main itinerary chain for a local weekend planning agent. "
    "Use only the provided demo database candidates. Return raw strict JSON only, "
    "with a top-level `main_steps` array."
)


class Planner:
    def __init__(self, tools: MockToolProvider, config: AgentConfig, llm_client: LLMClient):
        self.tools = tools
        self.config = config
        self.llm_client = llm_client
        self.last_resource_diagnostics: dict = {}
        self._external_activity_search_cache: dict[tuple[str, str, str, tuple[str, ...]], list[dict]] = {}

    def generate(
        self,
        constraint: ParsedConstraint,
        history: list[dict],
        region: str,
        district: str,
        profile: dict | None = None,
        randomization_context: dict | None = None,
    ) -> list[CandidatePlan]:
        search_scene_type = constraint.scene_type
        weather_context = self._weather_context(region, district, constraint)
        pois = self._search_activity_pois(
            constraint,
            region=region,
            district=district,
            suitable_for=search_scene_type,
            budget_level=constraint.budget_level,
            max_distance_km=constraint.max_distance_km,
            start_time=constraint.start_time,
            weather_context=weather_context,
        )
        restaurants = self.tools.search_restaurants(
            region=region,
            district=district,
            party_size=constraint.party_size or 1,
            diet_preferences=constraint.diet_preferences,
            child_friendly_required=constraint.scene_type == "family",
            budget_level=constraint.budget_level,
            max_distance_km=constraint.max_distance_km,
            start_time=self._restaurant_search_time(constraint),
            scene_type=constraint.scene_type,
            weather_context=weather_context,
        )
        restaurants = self._ensure_explicit_diet_restaurant_candidates(
            constraint,
            restaurants,
            region=region,
            district=district,
            start_time=self._restaurant_search_time(constraint),
        )
        if not pois:
            pois = self.tools.search_pois(region=region, district=district)
        if not restaurants:
            restaurants = self.tools.search_restaurants(region=region, district=district, party_size=constraint.party_size or 1)
        pois = self._seeded_candidates(pois, randomization_context, "legacy_pois")
        restaurants = self._seeded_candidates(restaurants, randomization_context, "legacy_restaurants")
        pois = self._personalized_resources(pois, constraint, profile or {}, history, "poi")
        restaurants = self._personalized_resources(restaurants, constraint, profile or {}, history, "restaurant")

        prompt = self._build_prompt(constraint, history, region, district, profile or {}, pois[:8], restaurants[:8], weather_context, randomization_context or {})
        payload = self.llm_client.parse_json(prompt, SYSTEM_PROMPT)
        candidates = payload.get("candidates", payload if isinstance(payload, list) else [])
        normalized = [self._normalize_candidate_payload(item) for item in candidates]
        return [CandidatePlan.model_validate(item) for item in normalized][: self.config.candidate_count]

    def generate_child_nodes(
        self,
        constraint: ParsedConstraint,
        parent: dict,
        history: list[dict],
        region: str,
        district: str,
        profile: dict | None = None,
        cache_context: dict | None = None,
        exclude_resource_ids: list[str] | None = None,
        randomization_context: dict | None = None,
    ) -> list[dict]:
        search_scene_type = constraint.scene_type
        weather_context = self._weather_context(region, district, constraint)
        exclude_ids = exclude_resource_ids or []
        pois = self._search_activity_pois(
            constraint,
            region=region,
            district=district,
            suitable_for=search_scene_type,
            budget_level=constraint.budget_level,
            max_distance_km=constraint.max_distance_km,
            start_time=constraint.start_time,
            weather_context=weather_context,
            exclude_ids=exclude_ids,
        )
        restaurants = self.tools.search_restaurants(
            region=region,
            district=district,
            party_size=constraint.party_size or 1,
            diet_preferences=constraint.diet_preferences,
            child_friendly_required=constraint.scene_type == "family",
            budget_level=constraint.budget_level,
            max_distance_km=constraint.max_distance_km,
            start_time=self._restaurant_search_time(constraint, self._preferred_meal_slot(constraint, parent)),
            scene_type=constraint.scene_type,
            weather_context=weather_context,
            exclude_ids=exclude_ids,
        )
        restaurants = self._ensure_explicit_diet_restaurant_candidates(
            constraint,
            restaurants,
            region=region,
            district=district,
            start_time=self._restaurant_search_time(constraint, self._preferred_meal_slot(constraint, parent)),
        )
        pois = self._seeded_candidates(pois, randomization_context, f"child_pois:{parent.get('node_id', '')}")[:4]
        restaurants = self._seeded_candidates(restaurants, randomization_context, f"child_restaurants:{parent.get('node_id', '')}")[:4]
        pois = self._personalized_resources(pois, constraint, profile or {}, history, "poi")
        restaurants = self._personalized_resources(restaurants, constraint, profile or {}, history, "restaurant")
        prompt = self._build_child_node_prompt(
            constraint,
            parent,
            history,
            region,
            district,
            profile or {},
            pois,
            restaurants,
            cache_context or {},
            weather_context,
            randomization_context or {},
        )
        payload = self.llm_client.parse_json(prompt, CHILD_NODE_SYSTEM_PROMPT)
        nodes = payload.get("child_nodes", payload.get("children", payload if isinstance(payload, list) else []))
        return [self._normalize_child_node_payload(item) for item in nodes if isinstance(item, dict)][: self.config.candidate_count]

    def generate_main_chain_seed(
        self,
        constraint: ParsedConstraint,
        history: list[dict],
        region: str,
        district: str,
        profile: dict | None = None,
        retry_attempt: int = 0,
        randomization_context: dict | None = None,
    ) -> list[dict]:
        weather_context = self._weather_context(region, district, constraint)
        pois = self._search_activity_pois(
            constraint,
            region=region,
            district=district,
            suitable_for=constraint.scene_type,
            budget_level=constraint.budget_level,
            max_distance_km=constraint.max_distance_km,
            start_time=constraint.start_time,
            weather_context=weather_context,
        )
        restaurants = self.tools.search_restaurants(
            region=region,
            district=district,
            party_size=constraint.party_size or 1,
            diet_preferences=constraint.diet_preferences,
            child_friendly_required=constraint.scene_type == "family",
            budget_level=constraint.budget_level,
            max_distance_km=constraint.max_distance_km,
            start_time=self._restaurant_search_time(constraint),
            scene_type=constraint.scene_type,
            weather_context=weather_context,
        )
        restaurants = self._ensure_explicit_diet_restaurant_candidates(
            constraint,
            restaurants,
            region=region,
            district=district,
            start_time=self._restaurant_search_time(constraint),
        )
        anchor_context = self._resolve_anchor_context(constraint, region, district)
        activity_area_context = self._resolve_activity_area_context(constraint, region, district)
        if anchor_context and anchor_context.get("resource_kind") == "poi":
            anchor_resource = anchor_context.get("resource") or {}
            pois = self._seeded_candidates([item for item in pois if item.get("poi_id") != anchor_resource.get("poi_id")], randomization_context, "main_pois")
            pois = [anchor_resource, *pois]
        elif anchor_context and anchor_context.get("resource_kind") == "restaurant":
            anchor_resource = anchor_context.get("resource") or {}
            restaurants = self._seeded_candidates(
                [item for item in restaurants if item.get("restaurant_id") != anchor_resource.get("restaurant_id")],
                randomization_context,
                "main_restaurants",
            )
            restaurants = [anchor_resource, *restaurants]
        else:
            pois = self._seeded_candidates(pois, randomization_context, "main_pois")
            restaurants = self._seeded_candidates(restaurants, randomization_context, "main_restaurants")
        pois = self._personalized_resources(pois, constraint, profile or {}, history, "poi")
        restaurants = self._personalized_resources(restaurants, constraint, profile or {}, history, "restaurant")
        prompt = self._build_main_chain_seed_prompt(
            constraint,
            history,
            region,
            district,
            profile or {},
            pois[: self._main_seed_resource_limit(retry_attempt)],
            restaurants[: self._main_seed_resource_limit(retry_attempt)],
            weather_context,
            anchor_context,
            activity_area_context,
            retry_attempt=max(0, int(retry_attempt or 0)),
            randomization_context=randomization_context or {},
        )
        payload = self.llm_client.parse_json(prompt, MAIN_CHAIN_SYSTEM_PROMPT)
        steps = payload.get("main_steps", payload.get("timeline", payload if isinstance(payload, list) else []))
        normalized = [self._normalize_main_chain_step(item) for item in steps if isinstance(item, dict)]
        return normalized[: max(1, min(5, int(constraint.duration_hours or self.config.default_duration_hours)))]

    def _normalize_candidate_payload(self, candidate: dict) -> dict:
        candidate = dict(candidate or {})
        for key in ("title", "summary", "share_message"):
            if key in candidate:
                candidate[key] = self._clean_text(candidate.get(key), fallback="智能周末计划")
        candidate["score"] = self._normalize_score(candidate.get("score"), scale_100=True)

        breakdown = candidate.get("score_breakdown")
        if isinstance(breakdown, dict):
            candidate["score_breakdown"] = {
                "crowd_fit": self._normalize_score(breakdown.get("crowd_fit"), scale_100=False),
                "executability": self._normalize_score(breakdown.get("executability"), scale_100=False),
                "distance_transport": self._normalize_score(breakdown.get("distance_transport"), scale_100=False),
                "time_flow": self._normalize_score(breakdown.get("time_flow"), scale_100=False),
                "surprise": self._normalize_score(breakdown.get("surprise"), scale_100=False),
            }

        timeline = candidate.get("timeline") or []
        if isinstance(timeline, list):
            candidate["timeline"] = [self._normalize_step_payload(step) for step in timeline if isinstance(step, dict)]

        return candidate

    def _normalize_child_node_payload(self, node: dict) -> dict:
        node = dict(node or {})
        transport = node.get("transport_from_parent") if isinstance(node.get("transport_from_parent"), dict) else {}
        step = node.get("step") if isinstance(node.get("step"), dict) else {}
        return {
            "title": self._clean_text(node.get("title"), fallback="下一步计划选项")[:40],
            "summary": self._clean_text(node.get("summary"), fallback="基于当前约束生成的可选方向"),
            "direction_hint": self._clean_text(node.get("direction_hint"), fallback="继续优化动线和体验"),
            "differentiation": self._clean_text(node.get("differentiation"), fallback="与其他选项保持差异化"),
            "transport_from_parent": {
                "recommended_mode": str(transport.get("recommended_mode") or transport.get("mode") or "taxi"),
                "options": transport.get("options") if isinstance(transport.get("options"), list) else [],
            },
            "step": {
                "time": str(step.get("time") or ""),
                "type": self._normalize_step_type(step.get("type") or "activity"),
                "title": self._clean_text(step.get("title") or node.get("title"), fallback="计划节点")[:40],
                "detail": self._clean_text(step.get("detail") or node.get("summary"), fallback="按当前计划约束执行"),
                "poi_id": step.get("poi_id"),
                "restaurant_id": step.get("restaurant_id"),
                "meal_slot": step.get("meal_slot") if step.get("meal_slot") in {"lunch", "dinner"} else None,
                "is_main_meal": bool(step.get("is_main_meal")),
                "estimated_cost": self._normalize_cost(step.get("estimated_cost")),
            },
        }

    def _normalize_main_chain_step(self, item: dict) -> dict:
        item = dict(item or {})
        step = item.get("step") if isinstance(item.get("step"), dict) else item
        title = self._clean_text(step.get("title") or item.get("title"), fallback="计划节点")[:40]
        summary = self._clean_text(item.get("summary") or step.get("detail"), fallback=title)
        return {
            "title": title,
            "summary": summary,
            "direction_hint": self._clean_text(item.get("direction_hint"), fallback="主链节点"),
            "differentiation": self._clean_text(item.get("differentiation") or item.get("rationale"), fallback="匹配当前需求"),
            "step": {
                "time": str(step.get("time") or ""),
                "type": self._normalize_step_type(step.get("type") or "activity"),
                "title": title,
                "detail": self._clean_text(step.get("detail") or summary, fallback=summary),
                "poi_id": step.get("poi_id"),
                "restaurant_id": step.get("restaurant_id"),
                "meal_slot": step.get("meal_slot") if step.get("meal_slot") in {"lunch", "dinner"} else None,
                "is_main_meal": bool(step.get("is_main_meal")),
                "estimated_cost": self._normalize_cost(step.get("estimated_cost")),
            },
        }

    def _normalize_step_payload(self, step: dict) -> dict:
        step = dict(step)
        for key in ("title", "detail", "evidence"):
            if key in step:
                step[key] = self._clean_text(step.get(key), fallback="信息待确认")
        step["estimated_cost"] = self._normalize_cost(step.get("estimated_cost"))
        step["type"] = self._normalize_step_type(step.get("type"))
        if step["type"] == "meal" and step.get("meal_slot") not in {"lunch", "dinner"} and not step.get("is_main_meal"):
            step["type"] = "restaurant"
        if step.get("type") in {"restaurant", "meal"}:
            step["merchant_evaluation"] = self._normalize_merchant_evaluation(step.get("merchant_evaluation"))
        step["meal_slot"] = step.get("meal_slot") if step.get("meal_slot") in {"lunch", "dinner"} else None
        step["is_main_meal"] = bool(step.get("is_main_meal"))
        step["risks"] = [self._normalize_risk(item) for item in (step.get("risks") or [])]
        step["alternatives"] = [self._normalize_alternative(item) for item in (step.get("alternatives") or [])]
        return step

    def _normalize_merchant_evaluation(self, value) -> dict:
        source = value if isinstance(value, dict) else {}
        normalized = {}
        for field in MerchantEvaluation.model_fields:
            normalized[field] = self._normalize_score(source.get(field), scale_100=True)
        return normalized

    def _normalize_score(self, value, scale_100: bool) -> int:
        if value is None:
            return 0
        try:
            number = float(value)
        except (TypeError, ValueError):
            return 0
        if scale_100 and 0 <= number <= 1:
            number *= 100
        elif not scale_100 and 0 <= number <= 1:
            number *= 10
        return max(0, min(100, round(number)))

    def _normalize_cost(self, value) -> int:
        if isinstance(value, dict):
            value = value.get("amount") or value.get("value") or value.get("cost") or value.get("estimated")
        try:
            return max(0, round(float(value or 0)))
        except (TypeError, ValueError):
            return 0

    def _normalize_positive_int(self, value, fallback: int) -> int:
        try:
            number = int(float(value))
        except (TypeError, ValueError):
            return fallback
        return max(1, number)

    def _normalize_distance(self, value) -> float:
        try:
            return max(0.0, round(float(value or 0), 1))
        except (TypeError, ValueError):
            return 0.0

    def _normalize_risk(self, value) -> dict:
        if isinstance(value, dict):
            return {
                "type": str(value.get("type") or "llm_risk"),
                "level": self._normalize_risk_level(value.get("level")),
                "detail": self._clean_text(value.get("detail") or value.get("reason"), fallback="风险信息待确认"),
            }
        return {"type": "llm_risk", "level": "medium", "detail": self._clean_text(value, fallback="风险信息待确认")}

    def _normalize_alternative(self, value) -> dict:
        if isinstance(value, dict):
            title = value.get("title") or value.get("name") or value.get("restaurant_name") or value.get("poi_name") or "备选方案"
            return {
                "poi_id": value.get("poi_id"),
                "restaurant_id": value.get("restaurant_id"),
                "title": self._clean_text(title, fallback="备选方案"),
                "reason": self._clean_text(value.get("reason") or value.get("detail"), fallback="可作为替代选择"),
            }
        return {"title": "备选方案", "reason": self._clean_text(value, fallback="可作为替代选择")}

    def _normalize_risk_level(self, value) -> str:
        level = str(value or "medium").lower()
        if level in {"low", "medium", "high"}:
            return level
        if level in {"none", "unknown"}:
            return "low"
        return "medium"

    def _clean_text(self, value, fallback: str) -> str:
        text = str(value or "").strip()
        if not text:
            return fallback
        if self._looks_mojibake(text):
            return fallback
        return text

    def _looks_mostly_english(self, text: str) -> bool:
        letters = sum(1 for char in text if char.isascii() and char.isalpha())
        cjk = sum(1 for char in text if "\u4e00" <= char <= "\u9fff")
        return letters >= 8 and letters > cjk * 2

    def _looks_mojibake(self, text: str) -> bool:
        markers = ("�", "Ã", "æ", "ç", "å", "ã", "î", "ð", "éˆ", "é", "ï¿½")
        if any(marker in text for marker in markers):
            return True
        suspicious = sum(1 for char in text if char in {"�", "?", "□"})
        return suspicious >= 3

    def _build_prompt(
        self,
        constraint: ParsedConstraint,
        history: list[dict],
        region: str,
        district: str,
        profile: dict,
        pois: list[dict],
        restaurants: list[dict],
        weather_context: dict,
        randomization_context: dict,
    ) -> str:
        schema_hint = {
            "candidate_id": "c_001",
            "title": "string",
            "score": 0,
            "score_breakdown": {
                "crowd_fit": 0,
                "executability": 0,
                "distance_transport": 0,
                "time_flow": 0,
                "surprise": 0,
            },
            "summary": "string",
            "timeline": [
                {
                    "step_id": "s_101",
                    "time": "14:00-14:30",
                    "type": "transport|activity|restaurant|meal",
                    "title": "string",
                    "detail": "string",
                    "poi_id": None,
                    "restaurant_id": None,
                    "meal_slot": None,
                    "is_main_meal": False,
                    "estimated_cost": 0,
                    "evidence": "string",
                    "merchant_evaluation": {
                        "taste_quality": 0,
                        "price_value": 0,
                        "distance_convenience": 0,
                        "queue_reservation": 0,
                        "service_stability": 0,
                        "environment_fit": 0,
                        "dietary_match": 0,
                        "party_fit": 0,
                    },
                    "risks": [],
                    "alternatives": [],
                }
            ],
            "actions": [
                {
                    "type": "book_ride|book_activity_ticket|reserve_restaurant|send_message",
                    "target": "resource id or step id",
                    "step_id": "related step id",
                    "time": "HH:MM",
                    "from_location": "string",
                    "to": "string",
                    "content": "string",
                }
            ],
            "share_message": "string",
        }
        payload = {
            "region": region,
            "district": district,
            "primary_constraint (CURRENT user intent — must match)": constraint.model_dump(mode="json"),
            "secondary_profile (historical preferences — tiebreaker only)": profile,
            "personalization_context": self._personalization_context(profile, history),
            "behavior_account_index_standard": {
                "note": "BAI is a behavior profile, not MBTI or a personality test. Current intent remains primary.",
                "axes": {
                    "social_energy": "Q quiet solo / S social group",
                    "novelty_seeking": "F familiar stable / E exploratory novel",
                    "mobility_flex": "N near easy / M cross-district mobile",
                    "friction_tolerance": "A low waiting and low complexity / T tolerates queues and transfers",
                },
            },
            "recent_history": history,
            "region_meta": self.tools.get_region_meta(region=region, district=district),
            "weather_context": weather_context,
            "generation_randomness": self._compact_randomness(randomization_context),
            "candidate_pois": pois,
            "candidate_restaurants": restaurants,
            "required_schema": {"candidates": [schema_hint]},
            "candidate_count": self.config.candidate_count,
        }
        return json.dumps(payload, ensure_ascii=False)

    def _build_child_node_prompt(
        self,
        constraint: ParsedConstraint,
        parent: dict,
        history: list[dict],
        region: str,
        district: str,
        profile: dict,
        pois: list[dict],
        restaurants: list[dict],
        cache_context: dict,
        weather_context: dict,
        randomization_context: dict,
    ) -> str:
        payload = {
            "task": "Generate exactly 3 lightweight child plan nodes for one parent node. Do not generate full candidates, actions, risk analysis, or a full timeline.",
            "rules": [
                "Return strict JSON only.",
                "Top-level key must be child_nodes.",
                "child_nodes length must be exactly 3.",
                "Each child node should be selectable immediately by a user.",
                "Keep text concise; no paragraph longer than 40 Chinese characters.",
                "Use type=meal only for lunch or dinner main meals; do not classify cafes, desserts, snack stalls, or bars as meal.",
                "If parent_node.step.type is meal, every child node must also use type=meal and the same meal_slot as the parent node.",
                "avoid_plan_context is from the same account's accepted history; do not repeat its venues, titles, or route shape.",
                "reference_plan_context is anonymized cross-account context; use it only as inspiration, never expose account identity or private text.",
                "Use personalization_context only as a tiebreaker. It must affect venue ordering, route tightness, queue tolerance, and tone when it does not conflict with the current constraint.",
                "Use generation_randomness as a private diversification hint. Prefer different valid venues and route shapes across consecutive generations for the same account.",
            ],
            "constraint": self._compact_constraint(constraint),
            "parent_node": parent,
            "region": region,
            "district": district,
            "weather_context": weather_context,
            "generation_randomness": self._compact_randomness(randomization_context),
            "profile_hint": {
                "preferences": (profile or {}).get("preferences", {}),
                "personality": (profile or {}).get("personality", {}),
                "behavior_profile": (profile or {}).get("behavior_profile"),
            },
            "personalization_context": self._personalization_context(profile, history),
            "recent_history": self._compact_history(history),
            "avoid_plan_context": cache_context.get("avoid_plan_context") or [],
            "reference_plan_context": cache_context.get("reference_plan_context") or [],
            "candidate_pois": [self._compact_resource(item) for item in pois],
            "candidate_restaurants": [self._compact_resource(item) for item in restaurants],
            "required_schema": {
                "child_nodes": [
                    {
                        "title": "string",
                        "summary": "string",
                        "direction_hint": "string",
                        "differentiation": "string",
                        "transport_from_parent": {
                            "recommended_mode": "taxi",
                            "options": [
                                {
                                    "mode": "taxi|walk|metro",
                                    "duration_minutes": 15,
                                    "distance_km": 3.2,
                                    "estimated_cost": 25,
                                    "route_summary": "string",
                                    "traffic_level": "low|medium|high",
                                    "is_recommended": True,
                                    "reason": "string",
                                }
                            ],
                        },
                        "step": {
                            "time": "HH:MM-HH:MM or empty",
                            "type": "activity|restaurant|meal|transport",
                            "title": "string",
                            "detail": "string",
                            "poi_id": "optional id",
                            "restaurant_id": "optional id",
                            "meal_slot": "lunch|dinner|null",
                            "is_main_meal": False,
                            "estimated_cost": 0,
                        },
                    }
                ]
            },
        }
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

    def _build_main_chain_seed_prompt(
        self,
        constraint: ParsedConstraint,
        history: list[dict],
        region: str,
        district: str,
        profile: dict,
        pois: list[dict],
        restaurants: list[dict],
        weather_context: dict,
        anchor_context: dict | None = None,
        activity_area_context: dict | None = None,
        retry_attempt: int = 0,
        randomization_context: dict | None = None,
    ) -> str:
        payload = {
            "task": "Generate one ordered main itinerary chain, not multiple candidate plans.",
            "retry_attempt": max(0, int(retry_attempt or 0)),
            "rules": [
            "Return strict JSON only.",
            "All user-visible text must be Simplified Chinese. Do not output English titles or summaries unless the venue's official name is English.",
            "Top-level key must be main_steps.",
                "main_steps length should be 2 to 5 based on duration_hours.",
                "Use the user's current raw_text and form fields as the highest priority.",
                "If constraint.activity_preferences contains a concrete activity such as 桌游, 密室, 剧本杀, 游戏, citywalk, 历史, 购物, at least one activity main step must use a candidate matching that activity.",
                "If no matching candidate exists for a concrete activity, do not silently replace it with a generic mall, cafe, walk, or meal.",
                "Use personalization_context only when it does not conflict with raw_text or form fields. It must affect route tightness, queue tolerance, novelty level, and venue style.",
                "constraint.location is the preferred activity area anchor, not the trip start location. Keep the route near it when feasible.",
                "For couple/date requests, prefer quiet, elegant, walkable restaurants and nearby after-dinner walking or shopping.",
                "If raw_text says dinner before shopping/walking, restaurant must appear before shopping/walking.",
                "If constraint.activity_preferences includes citywalk or 历史, at least one activity step must use a city street, historic, cultural, museum, old-town, or architecture candidate; do not satisfy this with a generic mall or wetland-only venue.",
                "If constraint.special_requests includes 步行优先 or 步行串联, prefer walkable adjacent venues and use taxi only when the distance or weather makes walking unreasonable.",
                "Do not put museums, theaters, or long ticketed activities first for an 18:00 dinner-first date unless explicitly requested.",
                "Use type=meal only for main meals. Cafes, dessert shops, snack stalls, bars, and light refreshment stops must not use type=meal.",
                "If the plan window covers lunch, include exactly one lunch meal unless excluded by the user.",
                "If the plan window covers dinner, include exactly one dinner meal unless excluded by the user.",
                "Never generate the same meal_slot twice.",
                "If a step uses type=meal, set meal_slot to lunch or dinner and set is_main_meal=true.",
                "Every step must use a candidate poi_id or restaurant_id when one matches.",
                "If constraint.destination_anchor is present, at least one main step must be that anchor or a directly nearby candidate.",
                "Reflect explicit special_requests in restaurant/activity choices whenever matching candidates exist.",
                "Keep each title and detail concise and directly useful to the user.",
                "Use generation_randomness as a private diversification hint. For the same account, consecutive plans should use different valid venues and route shapes when constraints allow.",
                "Keep main steps in the same business_area whenever possible. If same-area resources are insufficient, only use adjacent resources whose pairwise distance is about 3km/15min or less.",
                "Do not create a route that goes far away and then returns to a previous business area.",
                "Do not repeat the same experience family in the main chain. coffee_tea_light may appear at most once unless raw_text explicitly asks for cafe hopping or multiple coffee/tea stops.",
                "Use route_matrix.blocked_pairs as hard constraints; do not put blocked pairs next to each other.",
            ],
            "constraint": self._compact_constraint(constraint),
            "region": region,
            "district": district,
            "weather_context": weather_context,
            "destination_anchor_resource": anchor_context or {},
            "activity_area_resource": activity_area_context or {},
            "generation_randomness": self._compact_randomness(randomization_context or {}),
            "profile_hint": {
                "preferences": (profile or {}).get("preferences", {}),
                "personality": (profile or {}).get("personality", {}),
                "behavior_profile": (profile or {}).get("behavior_profile"),
            },
            "personalization_context": self._personalization_context(profile, history),
            "recent_history": self._compact_history(history),
            "candidate_pois": [self._compact_resource(item) for item in pois],
            "candidate_restaurants": [self._compact_resource(item) for item in restaurants],
            "route_matrix": self._candidate_route_matrix([*pois, *restaurants]),
            "required_schema": {
                "main_steps": [
                    {
                        "title": "string",
                        "summary": "string",
                        "direction_hint": "string",
                        "differentiation": "string",
                        "step": {
                            "time": "HH:MM-HH:MM or empty",
                            "type": "meal|restaurant|activity",
                            "title": "string",
                            "detail": "string",
                            "poi_id": "optional id",
                            "restaurant_id": "optional id",
                            "meal_slot": "lunch|dinner|null",
                            "is_main_meal": False,
                            "estimated_cost": 0,
                        },
                    }
                ]
            },
        }
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

    def _main_seed_resource_limit(self, retry_attempt: int) -> int:
        attempt = max(0, int(retry_attempt or 0))
        return max(4, 10 - attempt * 3)

    def explicit_activity_candidates(
        self,
        constraint: ParsedConstraint,
        *,
        region: str,
        district: str,
        weather_context: dict | None = None,
        exclude_ids: list[str] | None = None,
    ) -> list[dict]:
        return self._search_activity_pois(
            constraint,
            region=region,
            district=district,
            suitable_for=constraint.scene_type,
            budget_level=constraint.budget_level,
            max_distance_km=constraint.max_distance_km,
            start_time=constraint.start_time,
            weather_context=weather_context or self._weather_context(region, district, constraint),
            exclude_ids=exclude_ids,
        )

    def _search_activity_pois(
        self,
        constraint: ParsedConstraint,
        *,
        region: str,
        district: str,
        suitable_for: str | None,
        budget_level: str | None,
        max_distance_km: int | None,
        start_time: str | None,
        weather_context: dict | None,
        exclude_ids: list[str] | None = None,
    ) -> list[dict]:
        local_pois = self.tools.search_pois(
            region=region,
            district=district,
            suitable_for=suitable_for,
            activity_preferences=constraint.activity_preferences,
            budget_level=budget_level,
            max_distance_km=max_distance_km,
            start_time=start_time,
            weather_context=weather_context,
            exclude_ids=exclude_ids,
        )
        explicit_terms = self._explicit_activity_terms(constraint)
        matched_local = self._matching_activity_resources(local_pois, explicit_terms)
        diagnostics = {
            "explicit_terms": explicit_terms,
            "local_match_count": len(matched_local),
            "triggered": False,
            "external_match_count": 0,
            "skipped_external_terms": [],
        }
        if not explicit_terms:
            self.last_resource_diagnostics = {"external_poi_search": diagnostics}
            return local_pois
        if matched_local:
            self.last_resource_diagnostics = {"external_poi_search": diagnostics}
            return self._dedupe_resources([*matched_local, *local_pois])
        broad_local = self.tools.search_pois(
            region=region,
            district=district,
            suitable_for=None,
            activity_preferences=constraint.activity_preferences,
            budget_level=budget_level,
            max_distance_km=max_distance_km,
            start_time=start_time,
            weather_context=weather_context,
            exclude_ids=exclude_ids,
        )
        matched_broad = self._matching_activity_resources(broad_local, explicit_terms)
        if matched_broad:
            diagnostics["local_match_count"] = len(matched_broad)
            self.last_resource_diagnostics = {"external_poi_search": diagnostics}
            return self._dedupe_resources([*matched_broad, *local_pois])
        citywide_pois = self.tools.search_pois(
            region=region,
            district="all",
            suitable_for=None,
            activity_preferences=constraint.activity_preferences,
            budget_level=budget_level,
            max_distance_km=None,
            start_time=start_time,
            weather_context=weather_context,
            exclude_ids=exclude_ids,
        )
        matched_citywide = self._matching_activity_resources(citywide_pois, explicit_terms)
        if matched_citywide:
            diagnostics["citywide_match_count"] = len(matched_citywide)
            self.last_resource_diagnostics = {"external_poi_search": diagnostics}
            return self._dedupe_resources([*matched_citywide, *local_pois])
        external_pois = []
        external_terms = explicit_terms[:1]
        diagnostics["skipped_external_terms"] = explicit_terms[1:]
        for term in external_terms:
            cache_key = (region, district, term, (term,))
            if cache_key not in self._external_activity_search_cache:
                self._external_activity_search_cache[cache_key] = self.tools.search_external_activity_pois(
                    keywords=term,
                    region=region,
                    district=district,
                    activity_terms=[term],
                )
            external_pois.extend(self._external_activity_search_cache[cache_key])
        external_pois = self._dedupe_resources(external_pois)
        diagnostics["triggered"] = True
        diagnostics["external_match_count"] = len(external_pois)
        self.last_resource_diagnostics = {"external_poi_search": diagnostics}
        return external_pois

    def _ensure_explicit_diet_restaurant_candidates(
        self,
        constraint: ParsedConstraint,
        restaurants: list[dict],
        *,
        region: str,
        district: str,
        start_time: str | None,
    ) -> list[dict]:
        explicit_terms = self._explicit_diet_terms(constraint)
        diagnostics = {
            "explicit_terms": explicit_terms,
            "local_match_count": 0,
            "citywide_match_count": 0,
            "triggered": False,
            "external_match_count": 0,
            "skipped_external_terms": [],
        }
        if not explicit_terms:
            self.last_resource_diagnostics = {**self.last_resource_diagnostics, "external_restaurant_search": diagnostics}
            return restaurants
        matched_local = self._matching_diet_resources(restaurants, explicit_terms)
        diagnostics["local_match_count"] = len(matched_local)
        if matched_local:
            self.last_resource_diagnostics = {**self.last_resource_diagnostics, "external_restaurant_search": diagnostics}
            return self._dedupe_resources([*matched_local, *restaurants])
        matched_citywide: list[dict] = []
        if str(district or "") != "all":
            citywide = self.tools.search_restaurants(
                region=region,
                district="all",
                party_size=constraint.party_size or 1,
                diet_preferences=constraint.diet_preferences,
                child_friendly_required=constraint.scene_type == "family",
                budget_level=constraint.budget_level,
                max_distance_km=None,
                start_time=start_time,
                scene_type=constraint.scene_type,
                weather_context=constraint.weather_context or self._weather_context(region, district, constraint),
            )
            matched_citywide = self._matching_diet_resources(citywide, explicit_terms)
            diagnostics["citywide_match_count"] = len(matched_citywide)
        if matched_citywide:
            self.last_resource_diagnostics = {**self.last_resource_diagnostics, "external_restaurant_search": diagnostics}
            return self._dedupe_resources([*matched_citywide, *restaurants])
        external_restaurants: list[dict] = []
        external_terms = explicit_terms[:1]
        diagnostics["skipped_external_terms"] = explicit_terms[1:]
        search_external = getattr(self.tools, "search_external_restaurants", None)
        if callable(search_external):
            for term in external_terms:
                external_restaurants.extend(
                    search_external(
                        keywords=term,
                        region=region,
                        district=district,
                        diet_terms=[term],
                    )
                )
        external_restaurants = self._dedupe_resources(external_restaurants)
        diagnostics["triggered"] = bool(external_terms)
        diagnostics["external_match_count"] = len(external_restaurants)
        self.last_resource_diagnostics = {**self.last_resource_diagnostics, "external_restaurant_search": diagnostics}
        if external_restaurants:
            return self._dedupe_resources([*external_restaurants, *restaurants])
        return restaurants

    def _explicit_diet_terms(self, constraint: ParsedConstraint) -> list[str]:
        if (constraint.field_sources or {}).get("diet_preferences") not in {"raw_text", "form"}:
            return []
        return list(dict.fromkeys(str(term).strip() for term in constraint.diet_preferences if str(term).strip()))

    def _matching_diet_resources(self, resources: list[dict], terms: list[str]) -> list[dict]:
        aliases = self._diet_term_aliases(terms)
        if not aliases:
            return []
        return [
            item
            for item in resources
            if any(alias.lower() in self._resource_text(item) for alias in aliases)
        ]

    def _explicit_activity_terms(self, constraint: ParsedConstraint) -> list[str]:
        if (constraint.field_sources or {}).get("activity_preferences") not in {"raw_text", "form"}:
            return []
        return list(dict.fromkeys(str(term).strip() for term in constraint.activity_preferences if str(term).strip()))

    def _matching_activity_resources(self, resources: list[dict], terms: list[str]) -> list[dict]:
        if not terms:
            return []
        matched: list[tuple[int, dict]] = []
        for item in resources:
            text = " ".join(
                str(part or "")
                for part in [
                    item.get("name"),
                    item.get("category"),
                    item.get("sub_category"),
                    *(item.get("tags") or []),
                ]
            )
            if self._resource_matches_explicit_terms(text, terms):
                matched.append((self._activity_match_priority(text, terms), item))
        return [item for _, item in sorted(matched, key=lambda pair: pair[0])]

    def _resource_matches_explicit_terms(self, text: str, terms: list[str]) -> bool:
        for specific_term in ("桌游", "密室", "剧本杀", "游戏"):
            if specific_term in terms:
                return any(alias in text for alias in self._activity_term_aliases([specific_term]))
        if {"citywalk", "历史"}.issubset(set(terms)):
            return all(any(alias in text for alias in self._activity_term_aliases([term])) for term in terms)
        expanded_terms = self._activity_term_aliases(terms)
        return any(term in text for term in expanded_terms)

    def _activity_match_priority(self, text: str, terms: list[str]) -> int:
        for index, term in enumerate(terms):
            if any(alias in text for alias in self._activity_term_aliases([term])):
                return index
        return len(terms)

    def _activity_term_aliases(self, terms: list[str]) -> tuple[str, ...]:
        aliases = {
            "购物": ("购物", "逛街", "逛", "商场", "步行街", "商业街", "shopping", "mall"),
            "citywalk": ("citywalk", "城市漫步", "城市感", "街区感", "老城", "街巷", "步行街", "商业街"),
            "历史": ("历史", "历史感", "历史建筑", "老建筑", "文化", "岭南", "岭南文化", "博物馆", "古村", "宗祠"),
            "桌游": ("桌游", "桌游馆", "board game", "boardgame", "主机", "主机游戏", "棋牌"),
            "互动体验": ("互动体验", "互动", "体验馆", "桌游", "主机", "电玩", "游戏", "密室", "剧本杀", "狼人杀"),
            "密室": ("密室", "密室逃脱", "沉浸式密室", "真人剧场"),
            "剧本杀": ("剧本杀", "剧本", "沉浸式剧本", "演绎剧场", "狼人杀"),
            "游戏": ("游戏", "主机游戏", "主机", "电玩", "电玩城", "街机", "电竞", "桌游"),
            "咖啡": ("咖啡", "咖啡馆", "咖啡店", "咖啡厅", "coffee", "cafe"),
        }
        expanded: list[str] = []
        for term in terms:
            key = str(term or "").strip()
            if not key:
                continue
            expanded.extend(aliases.get(key, (key,)))
        return tuple(dict.fromkeys(expanded))

    def _dedupe_resources(self, resources: list[dict]) -> list[dict]:
        seen = set()
        unique = []
        for item in resources:
            identity = item.get("poi_id") or item.get("restaurant_id") or item.get("name")
            if not identity or identity in seen:
                continue
            seen.add(identity)
            unique.append(item)
        return unique

    def _resolve_anchor_context(self, constraint: ParsedConstraint, region: str, district: str) -> dict:
        anchor = getattr(constraint, "destination_anchor", None)
        if not anchor:
            return {}
        try:
            return self.tools.resolve_location_anchor(region=region, district=district, query=anchor) or {}
        except Exception:
            return {}

    def _resolve_activity_area_context(self, constraint: ParsedConstraint, region: str, district: str) -> dict:
        area = getattr(constraint, "location", None)
        if not area:
            return {}
        try:
            return self.tools.resolve_location_anchor(region=region, district=district, query=area) or {}
        except Exception:
            return {}

    def _compact_resource(self, item: dict) -> dict:
        keys = (
            "poi_id",
            "restaurant_id",
            "external_poi_id",
            "id",
            "name",
            "title",
            "category",
            "tags",
            "distance_km",
            "avg_price",
            "price_per_person",
            "queue_minutes",
            "suitable_for",
            "diet_tags",
            "rating",
            "source",
            "open_time",
            "business_area",
            "experience_family",
            "agent_evidence",
            "weather_fit",
        )
        compact = {key: item.get(key) for key in keys if key in item and item.get(key) not in (None, "", [])}
        geo = item.get("geo") if isinstance(item.get("geo"), dict) else {}
        business_area = item.get("business_area") or geo.get("business_area")
        if business_area:
            compact["business_area"] = business_area
        compact["experience_family"] = item.get("experience_family") or self._resource_experience_family(item)
        return compact

    def _candidate_route_matrix(self, resources: list[dict]) -> dict:
        compact = [item for item in resources if item.get("poi_id") or item.get("restaurant_id")]
        pairs = []
        blocked_pairs = []
        for left_index, left in enumerate(compact[:14]):
            for right in compact[left_index + 1:14]:
                distance_m = self._resource_distance_m(left, right)
                if distance_m is None:
                    continue
                left_id = left.get("poi_id") or left.get("restaurant_id")
                right_id = right.get("poi_id") or right.get("restaurant_id")
                pair = {
                    "from": left_id,
                    "to": right_id,
                    "distance_m": distance_m,
                    "same_business_area": self._resource_business_area(left) == self._resource_business_area(right),
                }
                if distance_m <= 3000:
                    pairs.append(pair)
                else:
                    blocked_pairs.append(pair)
        return {"nearby_pairs": pairs[:40], "blocked_pairs": blocked_pairs[:40], "nearby_threshold_m": 3000}

    def _resource_experience_family(self, item: dict) -> str:
        text = " ".join(
            str(part or "")
            for part in [
                item.get("name"),
                item.get("title"),
                item.get("category"),
                item.get("sub_category"),
                item.get("category_v1"),
                item.get("category_v2"),
                item.get("cuisine"),
                item.get("sub_cuisine"),
                item.get("business_line"),
                item.get("business_area"),
                *((item.get("tags") or []) if isinstance(item.get("tags"), list) else []),
            ]
        ).lower()
        if any(term in text for term in ("咖啡", "coffee", "cafe", "茶饮", "奶茶", "饮品", "下午茶", "轻食", "甜品")):
            return "coffee_tea_light"
        if any(term in text for term in ("桌游", "board game", "boardgame", "主机游戏", "棋牌", "狼人杀", "剧本杀", "密室", "电玩", "电竞")):
            return "board_game_social"
        if any(term in text for term in ("书店", "阅读", "图书", "书房", "书屋")):
            return "book_reading"
        if any(term in text for term in ("博物馆", "展览", "美术馆", "文化馆", "艺术馆")):
            return "museum_exhibit"
        if any(term in text for term in ("公园", "绿道", "湿地", "散步", "徒步")):
            return "park_walk"
        if any(term in text for term in ("商场", "购物", "mall", "广场", "步行街")):
            return "mall_walk"
        if item.get("restaurant_id"):
            return "full_meal"
        return "other"

    def _resource_business_area(self, item: dict) -> str:
        geo = item.get("geo") if isinstance(item.get("geo"), dict) else {}
        return str(item.get("business_area") or geo.get("business_area") or "").strip()

    def _resource_distance_m(self, left: dict, right: dict) -> int | None:
        left_point = self._parse_lng_lat(self._resource_location(left))
        right_point = self._parse_lng_lat(self._resource_location(right))
        if not left_point or not right_point:
            return None
        lng1, lat1 = left_point
        lng2, lat2 = right_point
        radius_m = 6371000
        phi1 = math.radians(lat1)
        phi2 = math.radians(lat2)
        delta_phi = math.radians(lat2 - lat1)
        delta_lng = math.radians(lng2 - lng1)
        a = math.sin(delta_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lng / 2) ** 2
        return int(round(radius_m * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))))

    def _resource_location(self, item: dict) -> str:
        geo = item.get("geo") if isinstance(item.get("geo"), dict) else {}
        return str(geo.get("amap_location") or geo.get("location") or item.get("location") or "").strip()

    def _parse_lng_lat(self, value: str | None) -> tuple[float, float] | None:
        parts = str(value or "").split(",", 1)
        if len(parts) != 2:
            return None
        try:
            lng = float(parts[0])
            lat = float(parts[1])
        except ValueError:
            return None
        if not (-180 <= lng <= 180 and -90 <= lat <= 90):
            return None
        return lng, lat

    def _seeded_candidates(self, items: list[dict], randomization_context: dict | None, label: str) -> list[dict]:
        candidates = list(items or [])
        if len(candidates) < 2:
            return candidates
        seed = (randomization_context or {}).get("seed")
        if seed is None:
            return candidates
        rng = random.Random(f"{seed}:{label}")
        rng.shuffle(candidates)
        return candidates

    def _compact_randomness(self, randomization_context: dict) -> dict:
        if not randomization_context:
            return {}
        return {
            "seed": randomization_context.get("seed"),
            "variant_index": randomization_context.get("variant_index"),
            "account_key": randomization_context.get("account_key"),
            "note": "Private diversification hint only; never mention it to the user.",
        }

    def _weather_context(self, region: str, district: str, constraint: ParsedConstraint) -> dict:
        if constraint.weather_context and constraint.weather_context.get("current"):
            return constraint.weather_context
        return self.tools.get_weather_forecast(
            region=region,
            district=district,
            time=constraint.start_time,
            date=constraint.target_date,
        )

    def _compact_constraint(self, constraint: ParsedConstraint) -> dict:
        keys = (
            "raw_text",
            "region",
            "district",
            "scene_type",
            "party_size",
            "members",
            "start_time",
            "duration_hours",
            "location",
            "destination_anchor",
            "max_distance_km",
            "target_date",
            "date_label",
            "weather_context",
            "diet_preferences",
            "activity_preferences",
            "budget_level",
            "special_requests",
            "requested_meal_slots",
            "excluded_meal_slots",
        )
        data = constraint.model_dump(mode="json")
        return {key: data.get(key) for key in keys if data.get(key) not in (None, "", [])}

    def _personalized_resources(
        self,
        resources: list[dict],
        constraint: ParsedConstraint,
        profile: dict,
        history: list[dict],
        resource_kind: str,
    ) -> list[dict]:
        if not resources:
            return []
        context = self._personalization_context(profile, history)
        current_terms = set(self._activity_term_aliases(constraint.activity_preferences or []))
        diet_terms = set(self._diet_term_aliases(constraint.diet_preferences or [])) if resource_kind == "restaurant" else set()
        positive_terms = set(context.get("positive_terms") or [])
        negative_terms = set(context.get("negative_terms") or [])
        low_queue = bool(context.get("low_queue"))
        quiet = bool(context.get("quiet"))
        novelty = int(context.get("novelty_seeking") or 50)

        scored = []
        for index, item in enumerate(resources):
            text = self._resource_text(item)
            score = 0.0
            if current_terms and any(term.lower() in text for term in current_terms):
                score += 6.0
            if diet_terms and any(term.lower() in text for term in diet_terms):
                score += 6.0
            score += min(5, sum(1 for term in positive_terms if term.lower() in text)) * 0.6
            score -= min(5, sum(1 for term in negative_terms if term.lower() in text)) * 0.9
            if low_queue:
                queue = self._safe_int(item.get("queue_estimate_min"))
                if queue and queue <= 10:
                    score += 0.8
                elif queue >= 20:
                    score -= 1.2
                if item.get("reservation_supported") or item.get("ticketing_supported"):
                    score += 0.4
                if item.get("crowd_level") == "high":
                    score -= 0.8
            if quiet:
                if any(term in text for term in ("安静", "低打扰", "阅读", "书店", "座位", "宽松", "一人食")):
                    score += 1.0
                if any(term in text for term in ("酒吧", "夜店", "很吵", "亲子乐园", "热门时段人流偏高")):
                    score -= 0.8
            if novelty >= 65 and resource_kind == "poi":
                if any(term in text for term in ("历史", "艺术", "展览", "citywalk", "剧场", "文化", "新鲜")):
                    score += 0.7
            scored.append((score, -index, item))
        scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
        return [item for _, _, item in scored]

    def _diet_term_aliases(self, terms: list[str]) -> tuple[str, ...]:
        aliases = {
            "拉面": ("拉面", "ramen", "日式拉面"),
            "小面": ("小面", "重庆小面"),
            "日料": ("日料", "日本料理", "寿司", "居酒屋", "刺身"),
            "寿司": ("寿司", "日料", "日本料理"),
            "火锅": ("火锅", "涮锅", "牛肉火锅", "小火锅"),
            "烤肉": ("烤肉", "烧肉", "韩式烤肉"),
            "烧烤": ("烧烤", "串烧", "烤串"),
            "韩餐": ("韩餐", "韩式", "韩国料理", "韩料", "部队锅", "石锅拌饭"),
            "泰餐": ("泰餐", "泰式", "泰国菜", "泰国餐厅", "东南亚菜", "越南菜"),
            "印度菜": ("印度菜", "印度餐厅", "印度料理", "印度风味", "indian", "curry", "咖喱"),
            "indian": ("indian", "印度菜", "印度餐厅", "印度料理", "印度风味", "curry", "咖喱"),
            "西餐": ("西餐", "外国餐厅", "牛排", "意式", "披萨"),
            "素食": ("素食", "素菜", "植物基", "轻素"),
            "粤菜": ("粤菜", "广府菜", "早茶", "点心"),
            "茶餐厅": ("茶餐厅", "港式茶餐厅", "冰室"),
            "川菜": ("川菜", "四川菜", "重口味", "水煮", "麻辣"),
            "湘菜": ("湘菜", "湖南菜", "小炒黄牛肉"),
            "快餐": ("快餐", "汉堡", "麦当劳", "肯德基", "kfc"),
            "轻食": ("轻食", "沙拉", "三明治", "低卡餐"),
        }
        expanded: list[str] = []
        for term in terms:
            key = str(term or "").strip()
            if not key:
                continue
            expanded.extend(aliases.get(key, (key,)))
        return tuple(dict.fromkeys(expanded))

    def _personalization_context(self, profile: dict | None, history: list[dict] | None) -> dict:
        profile = profile or {}
        preferences = profile.get("preferences") or {}
        personality = profile.get("personality") or {}
        behavior = profile.get("behavior_profile") or {}
        axes = {
            str(axis.get("key")): int(axis.get("value") or 50)
            for axis in behavior.get("axes", [])
            if isinstance(axis, dict)
        }
        history_items = self._compact_history(history)
        history_text = " ".join(item.get("text", "") for item in history_items)
        positive_terms = []
        for key in ("activity", "dietary", "cuisine"):
            values = preferences.get(key) or []
            if isinstance(values, list):
                positive_terms.extend(str(value).strip() for value in values if str(value).strip())
        for token in ("安静", "座位宽松", "短地铁", "少排队", "可预约", "低打扰", "城市感", "历史感", "探索", "氛围"):
            if token in history_text:
                positive_terms.append(token)
        negative_terms = []
        if any(token in history_text for token in ("不喜欢等待", "短排队", "少排队", "低等待")):
            negative_terms.extend(["排队", "等位", "热门时段", "人流偏高"])
        if any(token in history_text for token in ("不要太吵", "安静", "低打扰")):
            negative_terms.extend(["酒吧", "夜店", "很吵", "人流偏高"])
        return {
            "planning_style": personality.get("planning_style") or "",
            "distance_sensitivity": self._safe_int(personality.get("distance")),
            "surprise": self._safe_int(personality.get("surprise")),
            "queue": self._safe_int(personality.get("queue")),
            "social_energy": axes.get("social_energy", 50),
            "novelty_seeking": axes.get("novelty_seeking", 50),
            "mobility_flex": axes.get("mobility_flex", 50),
            "friction_tolerance": axes.get("friction_tolerance", 50),
            "matching_hint": behavior.get("matching_hint") or "",
            "positive_terms": list(dict.fromkeys(positive_terms))[:12],
            "negative_terms": list(dict.fromkeys(negative_terms))[:10],
            "quiet": any(token in history_text for token in ("安静", "低打扰", "独处", "座位宽松")) or axes.get("social_energy", 50) <= 30,
            "low_queue": any(token in history_text for token in ("不喜欢等待", "短排队", "少排队")) or axes.get("friction_tolerance", 50) < 35,
            "recent_history": history_items,
        }

    def _compact_history(self, history: list[dict] | None) -> list[dict]:
        rows = []
        for item in history or []:
            if not isinstance(item, dict):
                continue
            text = str(item.get("text") or item.get("raw") or "").strip()
            if not text:
                continue
            rows.append({"text": text[:120], "created_at": str(item.get("created_at") or "")[:32]})
        return rows[-5:]

    def _resource_text(self, item: dict) -> str:
        return " ".join(
            str(part or "")
            for part in [
                item.get("name"),
                item.get("title"),
                item.get("category"),
                item.get("sub_category"),
                item.get("category_v1"),
                item.get("category_v2"),
                item.get("cuisine"),
                item.get("sub_cuisine"),
                item.get("business_area"),
                item.get("address"),
                *((item.get("tags") or []) if isinstance(item.get("tags"), list) else []),
                *((item.get("dietary_options") or []) if isinstance(item.get("dietary_options"), list) else []),
                *((item.get("recent_positive_tags") or []) if isinstance(item.get("recent_positive_tags"), list) else []),
            ]
        ).lower()

    def _safe_int(self, value: object) -> int:
        try:
            return int(float(value or 0))
        except (TypeError, ValueError):
            return 0

    def _restaurant_search_time(self, constraint: ParsedConstraint, meal_slot: str | None = None) -> str | None:
        slot = meal_slot or self._preferred_meal_slot(constraint)
        if slot == "lunch":
            return "12:00"
        if slot == "dinner":
            return "18:00"
        if not constraint.start_time:
            return None
        try:
            hour = int(constraint.start_time.split(":", 1)[0])
        except (TypeError, ValueError):
            return None
        if hour < 14 and "lunch" not in (constraint.excluded_meal_slots or []):
            return "12:00"
        if hour < 17 and "dinner" not in (constraint.excluded_meal_slots or []):
            return "17:30"
        return constraint.start_time

    def _preferred_meal_slot(self, constraint: ParsedConstraint, parent: dict | None = None) -> str | None:
        requested = [slot for slot in (constraint.requested_meal_slots or []) if slot not in (constraint.excluded_meal_slots or [])]
        if requested:
            return requested[0]
        parent_step = (parent or {}).get("step") if isinstance((parent or {}).get("step"), dict) else {}
        if parent_step.get("meal_slot") in {"lunch", "dinner"}:
            return parent_step["meal_slot"]
        if self._covers_meal_slot(constraint, "lunch"):
            return "lunch"
        if self._covers_meal_slot(constraint, "dinner"):
            return "dinner"
        return None

    def _covers_meal_slot(self, constraint: ParsedConstraint, slot: str) -> bool:
        start = self._clock_to_minutes(constraint.start_time)
        try:
            duration_minutes = int(float(constraint.duration_hours or 0) * 60)
        except (TypeError, ValueError):
            return False
        if start is None or duration_minutes <= 0 or slot in (constraint.excluded_meal_slots or []):
            return False
        end = start + duration_minutes
        slot_start, slot_end = (690, 810) if slot == "lunch" else (1050, 1170)
        return max(start, slot_start) <= min(end, slot_end)

    def _clock_to_minutes(self, value: str | None) -> int | None:
        try:
            hours_text, minutes_text = str(value or "").split(":", 1)
            return int(hours_text) * 60 + int(minutes_text)
        except (TypeError, ValueError):
            return None

    def _normalize_step_type(self, value: str) -> str:
        step_type = str(value or "activity").lower()
        return step_type if step_type in {"activity", "restaurant", "meal", "transport"} else "activity"
