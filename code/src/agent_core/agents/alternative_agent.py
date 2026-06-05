from __future__ import annotations

from typing import Callable


NEARBY_RADIUS_M = 1000
NEARBY_FALLBACK_RADIUS_M = 1500


class AlternativeAgent:
    def generate(
        self,
        *,
        parent,
        parsed,
        region: str,
        district: str,
        target_count: int,
        tools,
        weather_context: dict,
        resource_by_step: Callable[[object], dict | None],
        resource_to_payload: Callable[[dict, int], dict],
        resource_distance_m: Callable[[dict | None, dict | None], int | None],
        is_full_meal_restaurant: Callable[[dict], bool],
    ) -> list[dict]:
        if not parent.step or target_count <= 0:
            return []
        parent_resource = resource_by_step(parent.step)
        if not parent_resource:
            return []
        step_type = parent.step.type
        meal_slot = parent.step.meal_slot if parent.step.meal_slot in {"lunch", "dinner"} else None
        if step_type == "meal" and meal_slot:
            resources = self._restaurant_candidates(
                tools=tools,
                parsed=parsed,
                region=region,
                district=district,
                weather_context=weather_context,
                slot=meal_slot,
            )
            resources = [item for item in resources if is_full_meal_restaurant(item)]
        elif step_type == "restaurant":
            resources = self._restaurant_candidates(
                tools=tools,
                parsed=parsed,
                region=region,
                district=district,
                weather_context=weather_context,
                slot=None,
            )
        else:
            resources = self._poi_candidates(
                tools=tools,
                parsed=parsed,
                region=region,
                district=district,
                weather_context=weather_context,
            )
        ranked = self._rank_nearby(parent_resource, resources, resource_distance_m)
        payloads: list[dict] = []
        for index, resource in enumerate(ranked[:target_count]):
            payload = resource_to_payload(resource, index)
            if step_type == "meal" and meal_slot:
                payload["step"]["type"] = "meal"
                payload["step"]["meal_slot"] = meal_slot
                payload["step"]["is_main_meal"] = True
            payloads.append(payload)
        return payloads

    def _restaurant_candidates(self, *, tools, parsed, region: str, district: str, weather_context: dict, slot: str | None) -> list[dict]:
        searched = tools.search_restaurants(
            region=region,
            district=district,
            party_size=parsed.party_size or 1,
            diet_preferences=parsed.diet_preferences,
            child_friendly_required=parsed.scene_type == "family",
            budget_level=parsed.budget_level,
            max_distance_km=parsed.max_distance_km,
            start_time="12:00" if slot == "lunch" else ("18:00" if slot == "dinner" else parsed.start_time),
            scene_type=parsed.scene_type,
            weather_context=weather_context,
        )
        direct = [
            item
            for item in tools.store.restaurants
            if item.get("region") == region
            and (district == "all" or item.get("district") == district)
            and item.get("current_available", True)
            and int(item.get("max_party_size") or 0) >= (parsed.party_size or 1)
        ]
        return [*searched, *direct]

    def _poi_candidates(self, *, tools, parsed, region: str, district: str, weather_context: dict) -> list[dict]:
        searched = tools.search_pois(
            region=region,
            district=district,
            suitable_for=parsed.scene_type,
            activity_preferences=parsed.activity_preferences,
            budget_level=parsed.budget_level,
            max_distance_km=parsed.max_distance_km,
            start_time=parsed.start_time,
            weather_context=weather_context,
        )
        direct = [
            item
            for item in tools.store.pois
            if item.get("region") == region
            and (district == "all" or item.get("district") == district)
            and item.get("current_available", True)
            and item.get("geo", {}).get("amap_location")
        ]
        return [*searched, *direct]

    def _rank_nearby(
        self,
        parent_resource: dict,
        resources: list[dict],
        resource_distance_m: Callable[[dict | None, dict | None], int | None],
    ) -> list[dict]:
        ranked: list[tuple[int, float, dict]] = []
        seen: set[str] = set()
        parent_identity = self._identity(parent_resource)
        for resource in resources:
            identity = self._identity(resource)
            if not identity or identity == parent_identity or identity in seen:
                continue
            seen.add(identity)
            distance = resource_distance_m(parent_resource, resource)
            if distance is None or distance > NEARBY_FALLBACK_RADIUS_M:
                continue
            enriched = dict(resource)
            evidence = dict(enriched.get("agent_evidence") or {})
            evidence["nearby_distance_m"] = distance
            enriched["agent_evidence"] = evidence
            score = -float(enriched.get("search_rank_score") or enriched.get("rating_score") or 0)
            ranked.append((distance, score, enriched))
        ranked.sort(key=lambda item: (item[0] > NEARBY_RADIUS_M, item[0], item[1]))
        return [item for _, _, item in ranked]

    def _identity(self, resource: dict | None) -> str:
        item = resource or {}
        return str(item.get("poi_id") or item.get("restaurant_id") or item.get("name") or "").strip().lower()
