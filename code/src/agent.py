from __future__ import annotations

import hashlib
import json
import math
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .account_store import AccountStore
from .config import AppConfig
from .agent_constants import (
    DUPLICATE_EXPERIENCE_ALLOW_TERMS,
    FAR_ROUTE_ALLOW_TERMS,
    MAIN_CHAIN_BACKTRACK_NEAR_M,
    MAIN_CHAIN_FAR_DISTANCE_M,
    MAIN_CHAIN_FAR_DURATION_MIN,
    MAIN_CHAIN_MAX_TOTAL_TRANSPORT_RATIO,
    MAIN_CHAIN_NEARBY_DISTANCE_M,
    MAIN_CHAIN_NEARBY_DURATION_MIN,
    NEARBY_ALTERNATIVE_FALLBACK_RADIUS_M,
    NEARBY_ALTERNATIVE_RADIUS_M,
    NON_MEAL_RESTAURANT_TERMS,
    PUBLIC_TEXT_REPLACEMENTS,
    SINGLETON_EXPERIENCE_FAMILIES,
    SPURIOUS_ACTIVITY_RESOURCE_TERMS,
    TRUSTED_AMAP_LOCATION_SOURCES,
)
from .agent_core.agents.alternative_agent import AlternativeAgent
from .agent_core.graph.checkpoints import GraphRunLogger
from .agent_core.graph.execution_graph import ExecutionGraphRunner
from .agent_core.graph.monitor_graph import MonitorGraphRunner
from .agent_core.graph.planning_graph import PlanningGraphRunner
from .agent_core.validators.plan_quality_validator import PlanQualityValidator
from .executor import Executor
from .llm import LLMClient, LLMRequestError
from .memory import Memory
from .models import (
    AuthLoginRequest,
    AuthRegisterRequest,
    AuthResponse,
    AuthSession,
    ExecuteRequest,
    ExecutionResult,
    FeedbackRequest,
    FeedbackResponse,
    GenerateNodeRequest,
    GenerateNodeResponse,
    GenerationMetric,
    MemoryUpdateRequest,
    MemoryUserRequest,
    NearbyPoiRecommendation,
    OnboardingQuestionnaireRequest,
    ParsedConstraint,
    PlanRequest,
    PlanResponse,
    PlanTreeStatusResponse,
    PlanStep,
    PlanTree,
    ReevaluationResult,
    SelectOptionRequest,
    SelectOptionResponse,
    TimelineOption,
    TransportInfo,
    TransportModeOption,
    TreeNode,
    UserProfileSnapshot,
    ClarificationQuestion,
    QuestionOption,
)
from .monitor import Monitor
from .parser import IntentParser
from .plan_cache import PlanCache
from .planner import Planner
from .ranker import Ranker
from .rl import RLPolicy
from .tools import MockToolProvider
from .tools.amap_client import AmapClient


class NodeNotReadyError(RuntimeError):
    pass


class RuntimeClarificationRequired(RuntimeError):
    def __init__(self, payload: dict):
        self.payload = payload
        super().__init__(str(payload.get("reason") or "runtime clarification required"))


class Agent:
    def __init__(self, config: AppConfig):
        self.config = config
        self.amap_client = AmapClient(config.amap)
        self._corrected_location_cache: dict[str, str] = {}
        self._route_estimate_cache: dict[str, TransportInfo] = {}
        self._nearby_recommendation_cache: dict[str, list[NearbyPoiRecommendation]] = {}
        self.tools = MockToolProvider(amap_client=self.amap_client, use_amap_routes=config.mock.use_amap_routes)
        self.account_store = AccountStore(Path(config.memory.base_dir) / "global" / "accounts.json")
        self.llm_client = LLMClient(config.llm)
        self.fast_llm_client = LLMClient(config.llm.for_task("intent_parse"))
        self.plan_llm_client = LLMClient(config.llm.for_task("plan_node"))
        self.pro_llm_client = LLMClient(config.llm.for_task("operation"))
        self.parser = IntentParser(self.fast_llm_client, config.agent)
        self.planner = Planner(self.tools, config.agent, self.plan_llm_client)
        self.ranker = Ranker()
        self.alternative_agent = AlternativeAgent()
        self.plan_quality_validator = PlanQualityValidator()
        self.executor = Executor(self.tools)
        self.rl_policy = RLPolicy(config.memory.rl_policy_path)
        self.plan_cache = PlanCache(config.memory.plan_cache_path, config.memory.plan_cache_enabled)
        self.graph_logger = GraphRunLogger(config.memory.graph_checkpoint_path)
        self.planning_graph = PlanningGraphRunner(
            self.graph_logger,
            self._plan_legacy,
            self._generate_node_legacy,
        )
        self.execution_graph = ExecutionGraphRunner(
            self.graph_logger,
            self.executor,
            require_confirmation=config.agent.require_execution_confirmation,
        )
        self.monitor_graph = MonitorGraphRunner(self.graph_logger, self._reevaluate_legacy)

    def amap(self, payload: dict) -> dict:
        return self.amap_client.dispatch(payload)

    def hydrate_routes(self, payload: dict) -> dict:
        started_at = time.perf_counter()
        region = payload.get("region") or self.config.agent.default_region
        district = self._normalize_district(payload.get("district"))
        user_id = payload.get("user_id") or self.config.agent.default_user_id
        plan_id = str(payload.get("plan_id") or "")
        memory = self._memory(region, district, user_id)
        self._load_external_resources(memory)
        snapshot = memory.read_plan_snapshot(plan_id)
        if not snapshot:
            raise ValueError(f"plan_id not found: {plan_id}")
        tree = PlanTree.model_validate(snapshot["tree"])
        parsed = self._parsed_from_snapshot(snapshot)
        hydrated = 0
        target_node_id = str(payload.get("target_node_id") or "").strip()
        force_local_routes = bool(payload.get("force_local_routes"))
        route_node_ids = self._route_hydration_node_ids(tree, target_node_id=target_node_id or None)
        for node_id in route_node_ids:
            node = tree.nodes.get(node_id)
            if not node or not node.step:
                continue
            try:
                if force_local_routes:
                    with self._local_route_estimates():
                        self._hydrate_route_for_node(tree, node, region, district, parsed)
                else:
                    self._hydrate_route_for_node(tree, node, region, district, parsed)
                hydrated += 1
                self._save_hydrated_routes(memory, plan_id, snapshot, tree, [node_id], metric=None)
            except Exception:
                node.route_ready = False
                node.route_warning = "route hydration failed"
                continue
        tree.updated_at = datetime.now().isoformat()
        metric = self._metric("route_hydration", "route_hydrating", started_at, hydrated)
        tree = self._save_hydrated_routes(memory, plan_id, snapshot, tree, route_node_ids, metric)
        memory.save_plan_tree_markdown(tree)
        return {
            "plan_id": plan_id,
            "hydrated_nodes": hydrated,
            "route_hydration_fallback_used": force_local_routes and hydrated > 0,
            "tree": tree.model_dump(mode="json"),
            "generation_metrics": [metric.model_dump(mode="json")],
        }

    def plan(self, request: PlanRequest) -> PlanResponse:
        if not self.config.agent.use_langgraph:
            return self._plan_legacy(request)
        try:
            return self.planning_graph.invoke_plan(request)
        except Exception:
            if not self.config.agent.enable_legacy_fallback:
                raise
            return self._plan_legacy(request)

    def _plan_legacy(self, request: PlanRequest) -> PlanResponse:
        started_at = time.perf_counter()
        metrics: list[GenerationMetric] = []
        region = request.region or self.config.agent.default_region
        district = self._normalize_district(request.district, fallback=self._district_from_request(request))
        memory = self._memory(region, district, request.user_id)
        profile_memory = self._account_profile_memory(region, request.user_id, fallback_district=district)
        profile = profile_memory.read_profile()
        history = profile_memory.read_recent_history(limit=10)
        parser_started_at = time.perf_counter()
        parsed = self.parser.parse(request.raw_text, request.form_data, profile)
        parsed.region = region
        explicit_district = self._district_code_from_text(parsed.location)
        if explicit_district:
            district = explicit_district
        parsed.district = district
        parse_source = getattr(self.parser, "last_parse_source", "llm")
        metrics.append(self._metric("intent_parser", f"{parse_source}_parse", parser_started_at))
        clarification_context = self._clarification_resource_context(parsed, region, district)
        questions = self.parser.missing_critical_fields(parsed, request.form_data, clarification_context)
        if questions:
            metrics.append(self._metric("n_root", "clarification", started_at, status="pending"))
            return PlanResponse(status="need_clarification", questions=questions, parsed=parsed, generation_metrics=metrics)

        request_signature: dict | None = None
        cache_context = {"avoid_plan_context": [], "reference_plan_context": []}
        cache_started_at = time.perf_counter()
        if self.config.memory.plan_cache_enabled:
            try:
                self.plan_cache.rebuild_from_memory(memory)
                request_signature = self.plan_cache.build_request_signature(request, parsed, region, district, profile)
                self.plan_cache.upsert_account_signature(request.user_id, region, district, request_signature)
                same_user_hits = self.plan_cache.find_same_user_accepted(request.user_id, request_signature)
                similar_hits = self.plan_cache.find_similar_accepted(request.user_id, request_signature)
                cache_context = {
                    "avoid_plan_context": self._cache_context_items(same_user_hits, include_user=False),
                    "reference_plan_context": self._cache_context_items(similar_hits, include_user=False),
                }
                metrics.append(self._metric("plan_cache", "cache_lookup", cache_started_at, len(same_user_hits) + len(similar_hits)))
                if same_user_hits:
                    metrics.append(self._metric("plan_cache", "same_user_avoid_hit", cache_started_at, len(same_user_hits)))
                if similar_hits:
                    metrics.append(self._metric("plan_cache", "similar_plan_seed_hit", cache_started_at, len(similar_hits)))
            except Exception as exc:
                metrics.append(self._metric("plan_cache", "cache_lookup", cache_started_at, status="failed", error=str(exc)))

        plan_id = f"p_{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
        generation_randomness = self._generation_randomness(request.user_id, plan_id, history)
        tree = self._build_root_tree(plan_id, parsed, self._start_location(request, parsed, profile, district))
        metrics.append(self._metric("plan_task", "plan_task_created", started_at, 0, status="pending"))
        metrics.append(self._metric("plan_response", "total", started_at, len(tree.nodes)))
        response = PlanResponse(
            status="ready",
            plan_id=plan_id,
            parsed=parsed,
            candidates=[],
            recommended_index=0,
            root_node=tree.nodes.get(tree.root_node_id),
            depth_1_children=[],
            tree=tree,
            timeline=[],
            user_profile_snapshot=UserProfileSnapshot(
                preferred_cuisine=profile["preferences"].get("cuisine", []),
                history_summary="recent preference memory loaded",
                behavior_profile=profile.get("behavior_profile"),
            ),
            generation_metrics=metrics,
        )
        snapshot = response.model_dump(mode="json")
        snapshot["status"] = "building"
        snapshot["tree"]["status"] = "building"
        snapshot["generation_randomness"] = generation_randomness
        if request_signature:
            snapshot["cache"] = {
                "request_signature": request_signature,
                "cache_context": cache_context,
                "accepted": False,
            }
            cache_write_started_at = time.perf_counter()
            try:
                self.plan_cache.index_plan(snapshot, request.user_id, region, district, request_signature, accepted=False)
                metrics.append(self._metric("plan_cache", "cache_index_write", cache_write_started_at, 1))
            except Exception as exc:
                metrics.append(self._metric("plan_cache", "cache_index_write", cache_write_started_at, status="failed", error=str(exc)))
            response.generation_metrics = metrics
        snapshot["generation_metrics"] = [metric.model_dump(mode="json") for metric in metrics]
        memory.save_plan_snapshot(plan_id, snapshot)
        memory.save_plan_tree_markdown(tree)
        return response

    def _clarification_resource_context(self, parsed: ParsedConstraint, region: str, district: str) -> dict:
        weather_context = parsed.weather_context or self._planner_weather_context(region, district, parsed)
        pois = self.tools.search_pois(
            region=region,
            district=district,
            suitable_for=parsed.scene_type,
            activity_preferences=parsed.activity_preferences,
            budget_level=parsed.budget_level,
            max_distance_km=parsed.max_distance_km,
            start_time=parsed.start_time,
            weather_context=weather_context,
        )
        restaurants = self.tools.search_restaurants(
            region=region,
            district=district,
            party_size=parsed.party_size or 1,
            diet_preferences=parsed.diet_preferences,
            child_friendly_required=parsed.scene_type == "family",
            budget_level=parsed.budget_level,
            max_distance_km=parsed.max_distance_km,
            start_time="12:00" if "lunch" in self._required_meal_slots(parsed) else ("18:00" if "dinner" in self._required_meal_slots(parsed) else parsed.start_time),
            scene_type=parsed.scene_type,
            weather_context=weather_context,
        )
        explicit_terms = self._explicit_activity_terms(parsed)
        explicit_activity_gap = False
        if explicit_terms:
            explicit_candidates = self.planner.explicit_activity_candidates(parsed, region=region, district=district)
            explicit_activity_gap = not any(self._resource_matches_explicit_terms(item, explicit_terms) for item in explicit_candidates)
        meal_gap = bool(parsed.requested_meal_slots) and not any(self._is_full_meal_restaurant(item) for item in restaurants)
        prices = [self._resource_price_value(item) for item in [*pois[:8], *restaurants[:8]]]
        prices = [price for price in prices if price > 0]
        return {
            "budget_divergent": self._candidate_prices_are_divergent(prices),
            "resource_gap": explicit_activity_gap or meal_gap,
            "resource_label": self._clarification_resource_label(parsed, explicit_activity_gap, meal_gap),
            "poi_count": len(pois),
            "restaurant_count": len(restaurants),
            "price_min": min(prices) if prices else 0,
            "price_max": max(prices) if prices else 0,
        }

    def _resource_price_value(self, item: dict) -> int:
        return self._safe_int(
            item.get("price_per_person")
            or item.get("avg_price_yuan")
            or item.get("avg_price")
            or item.get("ticket_price")
            or item.get("estimated_cost")
        )

    def _candidate_prices_are_divergent(self, prices: list[int]) -> bool:
        if len(prices) < 3:
            return False
        return min(prices) <= 90 and max(prices) >= 180

    def _clarification_resource_label(self, parsed: ParsedConstraint, explicit_activity_gap: bool, meal_gap: bool) -> str:
        if explicit_activity_gap and parsed.activity_preferences:
            return "、".join(parsed.activity_preferences[:2])
        if meal_gap:
            return "正餐安排"
        if parsed.destination_anchor:
            return parsed.destination_anchor
        return "明确要求的资源"

    def select_option(self, request: SelectOptionRequest) -> SelectOptionResponse:
        started_at = time.perf_counter()
        metrics: list[GenerationMetric] = []
        memory = self._memory(
            request.region or self.config.agent.default_region,
            self._normalize_district(request.district),
            request.user_id or self.config.agent.default_user_id,
        )
        self._load_external_resources(memory)
        snapshot = memory.read_plan_snapshot(request.plan_id)
        if not snapshot:
            raise ValueError(f"plan_id not found: {request.plan_id}")

        tree = PlanTree.model_validate(snapshot["tree"])
        parent = tree.nodes.get(request.parent_node_id)
        if not parent:
            raise ValueError(f"parent_node_id not found: {request.parent_node_id}")
        if parent.node_kind == "root":
            if request.selected_child_index < 0 or request.selected_child_index >= len(tree.main_node_ids):
                raise ValueError("selected_child_index must point to an existing main node")
            parent.selected_child_index = request.selected_child_index
            tree.updated_at = datetime.now().isoformat()
            timeline = self._linearize_tree_timeline(tree, ParsedConstraint.model_validate(snapshot["parsed"]))
            snapshot["tree"] = tree.model_dump(mode="json")
            snapshot["timeline"] = [step.model_dump(mode="json") for step in timeline]
            memory.save_plan_snapshot(request.plan_id, snapshot)
            memory.save_plan_tree_markdown(tree)
            return SelectOptionResponse(
                plan_id=request.plan_id,
                selected_path=tree.selected_path,
                current_depth=0,
                can_expand=False,
                timeline=timeline,
                generation_metrics=metrics,
            )
        if not parent.children_ids:
            raise NodeNotReadyError(f"node children are not ready: {parent.node_id}")
        if request.selected_child_index < -1 or request.selected_child_index >= len(parent.children_ids):
            raise ValueError("selected_child_index must point to an existing child")

        if request.selected_child_index == -1:
            parent.selected_child_index = None
            selected_child = parent
        else:
            parent.selected_child_index = request.selected_child_index
            selected_child_id = parent.children_ids[request.selected_child_index]
            selected_child = tree.nodes[selected_child_id]
            if selected_child.status != "ready":
                raise NodeNotReadyError(f"node is not ready: {selected_child.node_id}")
            if selected_child.node_kind == "alternative" and not self._alternative_switch_route_ready(
                tree,
                parent,
                selected_child,
            ):
                raise NodeNotReadyError(f"alternative route is not ready: {selected_child.node_id}")
            if request.verify_external and self._is_external_confirmable_candidate(selected_child):
                decision = self._handle_external_selection_verification(
                    memory,
                    tree,
                    parent,
                    selected_child,
                    request.external_decision_action,
                    request.region or self.config.agent.default_region,
                    self._normalize_district(request.district),
                )
                if decision:
                    parsed = ParsedConstraint.model_validate(snapshot["parsed"])
                    timeline = self._linearize_tree_timeline(tree, parsed)
                    return SelectOptionResponse(
                        plan_id=request.plan_id,
                        selected_path=tree.selected_path,
                        current_depth=parent.depth,
                        can_expand=False,
                        timeline=timeline,
                        generation_metrics=metrics,
                        tree=tree,
                        external_decision_required=decision,
                    )
        metrics.append(self._metric(selected_child.node_id, "select_ready_node", started_at, len(parent.children_ids)))
        tree.updated_at = datetime.now().isoformat()

        parsed = ParsedConstraint.model_validate(snapshot["parsed"])
        self._apply_preheated_selection_transports(
            tree,
            parsed,
            request.region or self.config.agent.default_region,
            self._normalize_district(getattr(parsed, "district", None) or request.district),
            parent.node_id,
        )
        timeline = self._linearize_tree_timeline(tree, parsed)
        metrics.append(self._metric(selected_child.node_id, "select_total", started_at, len(timeline)))
        snapshot["tree"] = tree.model_dump(mode="json")
        snapshot["timeline"] = [step.model_dump(mode="json") for step in timeline]
        snapshot.setdefault("generation_metrics", [])
        snapshot["generation_metrics"].extend([metric.model_dump(mode="json") for metric in metrics])
        memory.save_plan_snapshot(request.plan_id, snapshot)
        memory.save_plan_tree_markdown(tree)

        return SelectOptionResponse(
            plan_id=request.plan_id,
            selected_path=tree.selected_path,
            current_depth=parent.depth,
            can_expand=False,
            timeline=timeline,
            generation_metrics=metrics,
            tree=tree,
        )

    def generate_node(self, request: GenerateNodeRequest) -> GenerateNodeResponse:
        if not self.config.agent.use_langgraph:
            return self._generate_node_legacy(request)
        try:
            return self.planning_graph.invoke_generate_node(request)
        except Exception:
            if not self.config.agent.enable_legacy_fallback:
                raise
            return self._generate_node_legacy(request)

    def _generate_node_legacy(self, request: GenerateNodeRequest) -> GenerateNodeResponse:
        memory = self._memory(
            request.region or self.config.agent.default_region,
            self._normalize_district(request.district),
            request.user_id or self.config.agent.default_user_id,
        )
        self._load_external_resources(memory)
        snapshot = memory.read_plan_snapshot(request.plan_id)
        if not snapshot:
            raise ValueError(f"plan_id not found: {request.plan_id}")
        tree = PlanTree.model_validate(snapshot["tree"])
        parent = tree.nodes.get(request.parent_node_id)
        if not parent:
            raise ValueError(f"parent_node_id not found: {request.parent_node_id}")
        if parent.node_kind == "root":
            parsed = self._parsed_from_snapshot(snapshot)
            district = self._normalize_district(getattr(parsed, "district", None) or request.district)
            profile_memory = self._account_profile_memory(
                request.region or self.config.agent.default_region,
                request.user_id or self.config.agent.default_user_id,
                fallback_district=district,
            )
            children, metrics = self._generate_next_main_node(
                snapshot=snapshot,
                tree=tree,
                parsed=parsed,
                history=profile_memory.read_recent_history(limit=10),
                region=request.region or self.config.agent.default_region,
                district=district,
                profile=profile_memory.read_profile(),
                cache_context=(snapshot.get("cache") or {}).get("cache_context") or {},
                retry_attempt=max(0, int(request.retry_attempt or 0)),
                memory=memory,
            )
            response_status = "need_clarification" if snapshot.get("status") == "need_clarification" else "ready"
            runtime_clarification = snapshot.get("runtime_clarification") if response_status == "need_clarification" else None
            runtime_questions = snapshot.get("questions") if response_status == "need_clarification" else []
            with memory.plan_lock(request.plan_id):
                latest_snapshot = memory.read_plan_snapshot(request.plan_id) or snapshot
                latest_tree = PlanTree.model_validate(latest_snapshot["tree"])
                self._merge_existing_alternatives(latest_tree, tree)
                latest_snapshot["tree"] = tree.model_dump(mode="json")
                latest_snapshot["timeline"] = (
                    [step.model_dump(mode="json") for step in self._linearize_tree_timeline(tree, self._parsed_from_snapshot(latest_snapshot))]
                    if tree.main_node_ids
                    else []
                )
                latest_snapshot.setdefault("generation_metrics", [])
                latest_snapshot["generation_metrics"].extend([metric.model_dump(mode="json") for metric in metrics])
                if runtime_clarification:
                    latest_snapshot["status"] = "need_clarification"
                    latest_snapshot["runtime_clarification"] = runtime_clarification
                    latest_snapshot["questions"] = runtime_questions or []
                else:
                    latest_snapshot["status"] = tree.status
                    latest_snapshot.pop("runtime_clarification", None)
                    latest_snapshot.pop("questions", None)
                memory.save_plan_snapshot(request.plan_id, latest_snapshot)
                snapshot = latest_snapshot
            memory.save_plan_tree_markdown(tree)
            return GenerateNodeResponse(
                plan_id=request.plan_id,
                parent_node_id=parent.node_id,
                status=response_status,
                children=children,
                tree=tree,
                generation_metrics=metrics,
                questions=[
                    ClarificationQuestion.model_validate(item)
                    for item in (snapshot.get("questions") or [])
                    if isinstance(item, dict)
                ],
                runtime_clarification=snapshot.get("runtime_clarification"),
            )
        if parent.node_kind == "alternative":
            return GenerateNodeResponse(
                plan_id=request.plan_id,
                parent_node_id=parent.node_id,
                children=[],
                tree=tree,
                generation_metrics=[],
            )
        if parent.children_ids:
            children = [tree.nodes[node_id] for node_id in parent.children_ids if node_id in tree.nodes]
            return GenerateNodeResponse(
                plan_id=request.plan_id,
                parent_node_id=parent.node_id,
                children=children,
                tree=tree,
                generation_metrics=[],
            )

        parsed = self._parsed_from_snapshot(snapshot)
        district = self._normalize_district(getattr(parsed, "district", None) or request.district)
        profile_memory = self._account_profile_memory(
            request.region or self.config.agent.default_region,
            request.user_id or self.config.agent.default_user_id,
            fallback_district=district,
        )
        profile = profile_memory.read_profile()
        history = profile_memory.read_recent_history(limit=10)
        metrics: list[GenerationMetric] = []
        children, metrics = self._generate_children_for_parent(
            tree,
            parent,
            parsed,
            history,
            request.region or self.config.agent.default_region,
            district,
            profile,
            raise_on_error=False,
            cache_context=(snapshot.get("cache") or {}).get("cache_context") or {},
            memory=memory,
        )
        with memory.plan_lock(request.plan_id):
            latest_snapshot = memory.read_plan_snapshot(request.plan_id) or snapshot
            latest_tree = PlanTree.model_validate(latest_snapshot["tree"])
            latest_parent = latest_tree.nodes.get(parent.node_id)
            generated_parent = tree.nodes[parent.node_id]
            if latest_parent and not latest_parent.children_ids:
                latest_parent.children_ids = list(generated_parent.children_ids)
                latest_parent.status = generated_parent.status
                latest_parent.error = generated_parent.error
                for child in children:
                    latest_tree.nodes[child.node_id] = child
                latest_tree.updated_at = tree.updated_at
                tree = latest_tree
                snapshot = latest_snapshot
            elif latest_parent and latest_parent.children_ids:
                tree = latest_tree
                snapshot = latest_snapshot
                children = [tree.nodes[node_id] for node_id in latest_parent.children_ids if node_id in tree.nodes]
            snapshot["tree"] = tree.model_dump(mode="json")
            snapshot.setdefault("generation_metrics", [])
            snapshot["generation_metrics"].extend([metric.model_dump(mode="json") for metric in metrics])
            snapshot["status"] = tree.status
            memory.save_plan_snapshot(request.plan_id, snapshot)
        memory.save_plan_tree_markdown(tree)
        return GenerateNodeResponse(
            plan_id=request.plan_id,
            parent_node_id=parent.node_id,
            children=children,
            tree=tree,
            generation_metrics=metrics,
        )

    def tree_status(
        self,
        plan_id: str,
        user_id: str | None = None,
        background_task: dict | None = None,
        region: str | None = None,
        district: str | None = None,
    ) -> PlanTreeStatusResponse:
        memory = self._memory(
            region or self.config.agent.default_region,
            self._normalize_district(district),
            user_id or self.config.agent.default_user_id,
        )
        self._load_external_resources(memory)
        snapshot = memory.read_plan_snapshot(plan_id)
        if not snapshot:
            raise ValueError(f"plan_id not found: {plan_id}")
        tree = PlanTree.model_validate(snapshot["tree"])
        groups = {"ready": [], "pending": [], "generating": [], "failed": []}
        for node in tree.nodes.values():
            groups.setdefault(node.status, []).append(node.node_id)
        return PlanTreeStatusResponse(
            plan_id=plan_id,
            status=snapshot.get("status") or tree.status,
            tree=tree,
            timeline=[
                PlanStep.model_validate(step)
                for step in snapshot.get("timeline", [])
                if isinstance(step, dict)
            ],
            ready_nodes=groups["ready"],
            pending_nodes=groups["pending"],
            generating_nodes=groups["generating"],
            failed_nodes=groups["failed"],
            generation_metrics=[GenerationMetric.model_validate(item) for item in snapshot.get("generation_metrics", [])],
            background_task=background_task or snapshot.get("background_task") or {},
            questions=[ClarificationQuestion.model_validate(item) for item in snapshot.get("questions", []) if isinstance(item, dict)],
            runtime_clarification=snapshot.get("runtime_clarification"),
        )

    def resume_plan_clarification(self, payload: dict) -> dict:
        plan_id = str(payload.get("plan_id") or "")
        if not plan_id:
            raise ValueError("plan_id is required")
        memory = self._memory(
            payload.get("region") or self.config.agent.default_region,
            self._normalize_district(payload.get("district")),
            payload.get("user_id") or self.config.agent.default_user_id,
        )
        with memory.plan_lock(plan_id):
            snapshot = memory.read_plan_snapshot(plan_id)
            if not snapshot:
                raise ValueError(f"plan_id not found: {plan_id}")
            parsed = dict(snapshot.get("parsed") or {})
            policy = self._runtime_clarification_policy(payload.get("answers") or [])
            if policy == "allow_this_far_node":
                requests = list(parsed.get("special_requests") or [])
                if "远也可以" not in requests:
                    requests.append("远也可以")
                parsed["special_requests"] = requests
            elif policy == "nearby_related":
                requests = list(parsed.get("special_requests") or [])
                for request_text in ("允许相近体验", "已回答资源质量追问"):
                    if request_text not in requests:
                        requests.append(request_text)
                parsed["special_requests"] = requests
            elif policy == "fewer_nearby_nodes":
                parsed["duration_hours"] = min(int(parsed.get("duration_hours") or 3), 3)
                requests = list(parsed.get("special_requests") or [])
                if "少节点近距离" not in requests:
                    requests.append("少节点近距离")
                if "已回答资源质量追问" not in requests:
                    requests.append("已回答资源质量追问")
                parsed["special_requests"] = requests
            elif policy in {"change_area", "expand_area", "expand_nearby_area"}:
                parsed["district"] = "all"
                parsed["location"] = "全城"
                parsed["max_distance_km"] = None
                parsed.setdefault("field_sources", {})["location"] = "form"
                requests = list(parsed.get("special_requests") or [])
                for request_text in ("可扩大区域", "已回答资源质量追问"):
                    if request_text not in requests:
                        requests.append(request_text)
                parsed["special_requests"] = requests
            elif policy == "change_theme":
                parsed["activity_preferences"] = []
                parsed.setdefault("field_sources", {}).pop("activity_preferences", None)
                requests = list(parsed.get("special_requests") or [])
                for request_text in ("主题可调整", "已回答资源质量追问"):
                    if request_text not in requests:
                        requests.append(request_text)
                parsed["special_requests"] = requests
            elif policy == "change_location":
                form_data = payload.get("form_data") if isinstance(payload.get("form_data"), dict) else {}
                location = str(form_data.get("location") or "").strip()
                if location:
                    parsed["location"] = location
                    parsed.setdefault("field_sources", {})["location"] = "form"
            snapshot["parsed"] = ParsedConstraint.model_validate(parsed).model_dump(mode="json")
            snapshot.pop("runtime_clarification", None)
            snapshot.pop("questions", None)
            snapshot.pop("main_chain_seed", None)
            snapshot["status"] = "building"
            tree = PlanTree.model_validate(snapshot["tree"])
            if tree.status == "failed":
                tree.status = "building"
            root = tree.nodes.get(tree.root_node_id)
            if root:
                root.status = "ready"
                root.error = None
            snapshot["tree"] = tree.model_dump(mode="json")
            memory.save_plan_snapshot(plan_id, snapshot)
        return {
            "status": "ready",
            "plan_id": plan_id,
            "tree": snapshot["tree"],
            "parsed": snapshot["parsed"],
            "background_task": {},
        }

    def _runtime_clarification_policy(self, answers: list) -> str:
        for answer in answers:
            if not isinstance(answer, dict):
                continue
            patch = answer.get("patch") if isinstance(answer.get("patch"), dict) else {}
            value = patch.get("runtime_plan_quality_policy") or patch.get("runtime_distance_policy") or answer.get("value")
            if value:
                return str(value)
        return "fewer_nearby_nodes"

    def update_background_task(self, payload: dict) -> dict:
        plan_id = str(payload.get("plan_id") or "")
        if not plan_id:
            raise ValueError("plan_id is required")
        memory = self._memory(
            payload.get("region") or self.config.agent.default_region,
            self._normalize_district(payload.get("district")),
            payload.get("user_id") or self.config.agent.default_user_id,
        )
        with memory.plan_lock(plan_id):
            snapshot = memory.read_plan_snapshot(plan_id)
            if not snapshot:
                raise ValueError(f"plan_id not found: {plan_id}")
            task = dict(payload.get("background_task") or {})
            if task.get("status") == "need_clarification":
                snapshot["status"] = "need_clarification"
                snapshot["background_task"] = task
                if task.get("runtime_clarification"):
                    snapshot["runtime_clarification"] = task.get("runtime_clarification")
                if task.get("questions"):
                    snapshot["questions"] = task.get("questions")
                memory.save_plan_snapshot(plan_id, snapshot)
                return {"status": "ok", "plan_id": plan_id, "background_task": task}
            if snapshot.get("runtime_clarification"):
                snapshot["status"] = "need_clarification"
                snapshot["background_task"] = task
                memory.save_plan_snapshot(plan_id, snapshot)
                return {"status": "ok", "plan_id": plan_id, "background_task": snapshot["background_task"]}
            snapshot["background_task"] = task
            task_status = str(task.get("status") or "")
            tree = PlanTree.model_validate(snapshot["tree"])
            snapshot_status = self._snapshot_status_from_background_task(
                task_status,
                main_chain_ready=tree.status == "ready" or task.get("full_main_chain_ready_ms") is not None,
            )
            if snapshot_status:
                snapshot["status"] = snapshot_status
                tree.status = snapshot_status
                if snapshot_status == "failed":
                    root = tree.nodes.get(tree.root_node_id)
                    if root:
                        root.status = "failed"
                        root.error = self._background_task_error(task)
                elif snapshot_status in {"building", "retrying"}:
                    root = tree.nodes.get(tree.root_node_id)
                    if root and root.status == "failed":
                        root.status = "ready"
                        root.error = None
                snapshot["tree"] = tree.model_dump(mode="json")
            memory.save_plan_snapshot(plan_id, snapshot)
        return {"status": "ok", "plan_id": plan_id, "background_task": task}

    def _metric(
        self,
        node_id: str,
        phase: str,
        started_at: float,
        child_count: int = 0,
        status: str = "ready",
        error: str | None = None,
    ) -> GenerationMetric:
        return GenerationMetric(
            node_id=node_id,
            phase=phase,
            elapsed_ms=max(0, round((time.perf_counter() - started_at) * 1000)),
            child_count=child_count,
            status=status,
            error=error,
        )

    def _snapshot_status_from_background_task(self, task_status: str, main_chain_ready: bool = False) -> str:
        if task_status == "retrying":
            return "retrying"
        if task_status in {"running", "queued"}:
            return "ready" if main_chain_ready else "building"
        if task_status == "partial_failed":
            return "ready" if main_chain_ready else "building"
        if task_status == "failed":
            return "failed"
        if task_status == "done":
            return "ready"
        return ""

    def _background_task_error(self, task: dict) -> str | None:
        errors = task.get("errors")
        if not isinstance(errors, list) or not errors:
            return None
        latest = errors[-1]
        if isinstance(latest, dict):
            return str(latest.get("message") or latest)
        return str(latest)

    def execute(self, request: ExecuteRequest) -> ExecutionResult:
        memory = self._memory(
            request.region or self.config.agent.default_region,
            self._normalize_district(request.district),
            request.user_id or self.config.agent.default_user_id,
        )
        snapshot = memory.read_plan_snapshot(request.plan_id)
        if self.config.agent.use_langgraph:
            result = self.execution_graph.invoke(request, snapshot)
        else:
            result = self.executor.execute(request, snapshot)
        latest = memory.read_latest_execution_event(request.plan_id)
        if latest and result.status != "requires_confirmation":
            previous_payload = {key: value for key, value in latest.items() if key not in {"event_type", "created_at"}}
            result = self._merge_execution_results(ExecutionResult.model_validate(previous_payload), result, request.execution_decisions)
        memory.append_execution_event(request.plan_id, result.model_dump(mode="json"))
        return result

    def _merge_execution_results(
        self,
        previous: ExecutionResult,
        current: ExecutionResult,
        execution_decisions: dict[str, str] | None = None,
    ) -> ExecutionResult:
        replaced_steps = {item.step_id for item in current.results if item.step_id}
        decision_steps = set((execution_decisions or {}).keys()) | {item.step_id for item in current.decision_required if item.step_id}
        result_map = {
            f"{item.step_id}:{item.action}": item
            for item in previous.results
            if item.step_id not in replaced_steps
        }
        result_map.update({f"{item.step_id}:{item.action}": item for item in current.results})
        unsupported_map = {f"{item.step_id}:{item.action}": item for item in previous.unsupported_actions}
        unsupported_map.update({f"{item.step_id}:{item.action}": item for item in current.unsupported_actions})
        remaining_previous_decisions = [
            item for item in previous.decision_required
            if item.step_id not in replaced_steps and item.step_id not in decision_steps
        ]
        decisions = remaining_previous_decisions + current.decision_required
        results = list(result_map.values())
        failed = sum(1 for item in results if item.status == "failed")
        manual_required = sum(1 for item in results if item.status == "manual_required")
        success = len(results) - failed - manual_required
        status = "requires_decision" if decisions else ("success" if failed == 0 and manual_required == 0 else "partial_success")
        if not decisions and failed == len(results) and results and manual_required == 0:
            status = "failed"
        return ExecutionResult(
            plan_id=current.plan_id,
            status=status,
            results=results,
            summary=current.summary.model_copy(
                update={
                    "success_count": success,
                    "failed_count": failed,
                    "pending_count": manual_required + len(decisions),
                }
            ),
            pending_actions=current.pending_actions,
            unsupported_actions=list(unsupported_map.values()),
            decision_required=decisions,
        )

    def execution_status(
        self,
        plan_id: str,
        user_id: str | None = None,
        region: str | None = None,
        district: str | None = None,
    ) -> dict:
        memory = self._memory(
            region or self.config.agent.default_region,
            self._normalize_district(district),
            user_id or self.config.agent.default_user_id,
        )
        snapshot = memory.read_plan_snapshot(plan_id)
        if not snapshot:
            return {"plan_id": plan_id, "status": "not_found", "result": None}
        latest = memory.read_latest_execution_event(plan_id)
        if latest:
            result = {
                key: value
                for key, value in latest.items()
                if key not in {"event_type", "created_at"}
            }
            return {
                "plan_id": plan_id,
                "status": result.get("status") or "unknown",
                "created_at": latest.get("created_at", ""),
                "result": result,
            }
        return {
            "plan_id": plan_id,
            "status": "not_started",
            "result": None,
            "pending_actions": snapshot.get("actions") or [],
            "timeline": snapshot.get("timeline") or [],
        }

    def reevaluate(
        self,
        plan_id: str,
        user_id: str | None = None,
        region: str | None = None,
        district: str | None = None,
    ) -> ReevaluationResult:
        if self.config.agent.use_langgraph:
            try:
                return self.monitor_graph.invoke(plan_id, user_id, region, district)
            except Exception:
                if not self.config.agent.enable_legacy_fallback:
                    raise
        return self._reevaluate_legacy(plan_id, user_id, region, district)

    def _reevaluate_legacy(
        self,
        plan_id: str,
        user_id: str | None = None,
        region: str | None = None,
        district: str | None = None,
    ) -> ReevaluationResult:
        memory = self._memory(
            region or self.config.agent.default_region,
            self._normalize_district(district),
            user_id or self.config.agent.default_user_id,
        )
        llm_client = self.llm_client if not isinstance(self.llm_client, LLMClient) else self.pro_llm_client
        return Monitor(self.tools, memory, llm_client).evaluate(
            plan_id,
            region or self.config.agent.default_region,
            self._normalize_district(district),
        )

    def feedback(self, request: FeedbackRequest) -> FeedbackResponse:
        user_id = request.user_id or self.config.agent.default_user_id
        region = request.region or self.config.agent.default_region
        district = self._normalize_district(request.district)
        memory = self._memory(
            region,
            district,
            user_id,
        )
        result = self.rl_policy.update_from_feedback(request)
        snapshot = memory.read_plan_snapshot(request.plan_id)
        feedback_summary = self._feedback_memory_summary(request, result.rl_update.reward)
        if snapshot:
            snapshot["feedback_summary"] = feedback_summary
            memory.save_plan_snapshot(request.plan_id, snapshot)
        result.memory_update = self._append_account_feedback_memory(request, feedback_summary, snapshot, region, district, user_id)
        feedback_event = request.model_dump(mode="json") | result.model_dump(mode="json")
        memory.append_feedback_event(request.plan_id, feedback_event)
        if self._feedback_accepts_plan(request):
            if snapshot:
                cache = snapshot.setdefault("cache", {})
                cache["accepted"] = True
                cache["accepted_at"] = datetime.now().isoformat()
                memory.save_plan_snapshot(request.plan_id, snapshot)
            self.plan_cache.mark_plan_accepted(
                request.plan_id,
                user_id,
                region,
                district,
                snapshot,
            )
        return result

    def _feedback_memory_summary(self, request: FeedbackRequest, reward: float) -> dict:
        detail = request.reward_detail or {}
        tags = detail.get("tags") if isinstance(detail.get("tags"), list) else []
        rating = detail.get("final_rating")
        try:
            rating = int(float(rating)) if rating is not None else None
        except (TypeError, ValueError):
            rating = None
        return {
            "rating": rating,
            "tags": [str(tag) for tag in tags if str(tag).strip()][:8],
            "comment": str(detail.get("comment") or "").strip()[:200],
            "source": str(detail.get("source") or request.event_type or "feedback_update"),
            "user_action": request.user_action,
            "reward": reward,
            "updated_at": datetime.now().isoformat(),
        }

    def _append_account_feedback_memory(
        self,
        request: FeedbackRequest,
        feedback_summary: dict,
        snapshot: dict | None,
        region: str,
        district: str,
        user_id: str,
    ) -> dict:
        memory_update = {
            "review_saved": False,
            "memory_promoted": False,
            "promotion_status": "none",
            "promotion_reason": "",
            "raw_saved": False,
            "distilled_saved": False,
            "profile_updated": False,
            "skipped_due_to_memory_paused": False,
            "distillation_source": "none",
            "history_ids": [],
        }
        if not any([feedback_summary.get("rating"), feedback_summary.get("tags"), feedback_summary.get("comment")]):
            return memory_update
        account_memory = self._account_profile_memory(region, user_id, fallback_district=district)
        if account_memory.read_privacy().get("memory_paused"):
            memory_update["skipped_due_to_memory_paused"] = True
            memory_update["promotion_status"] = "paused"
            memory_update["promotion_reason"] = "用户已暂停记忆，只保存到计划评价。"
            return memory_update
        title = str((snapshot or {}).get("title") or self._snapshot_title(snapshot) or request.plan_id)
        raw_item = account_memory.append_history_item(
            self._feedback_raw_memory_text(title, feedback_summary),
            {
                **self._feedback_history_metadata("trip_feedback_raw", request, feedback_summary, region, district),
                "memory_effect": "review_only",
                "promotion_status": "review_saved",
                "promotion_reason": "已保存为过往评价，等待长期记忆判定。",
                "promotion_score": 0.0,
                "gate_version": "feedback_memory_gate_v1",
            },
        )
        memory_update["review_saved"] = True
        memory_update["raw_saved"] = True
        memory_update["history_ids"].append(raw_item["id"])
        distilled = self._distill_feedback_memory(title, request, feedback_summary, snapshot, account_memory)
        memory_update["promotion_status"] = distilled.get("promotion_status") or "review_only"
        memory_update["promotion_reason"] = distilled.get("reason") or ""
        memory_update["distillation_source"] = distilled["source"]
        if not distilled.get("should_promote") or distilled["confidence"] < 0.70 or not distilled.get("memory_text"):
            account_memory.update_history_metadata(raw_item["id"], {
                "promotion_status": memory_update["promotion_status"],
                "promotion_reason": memory_update["promotion_reason"],
                "promotion_score": distilled["confidence"],
                "gate_version": "feedback_memory_gate_v1",
            })
            return memory_update
        distilled_item = account_memory.append_history_item(
            distilled["memory_text"],
            {
                **self._feedback_history_metadata("trip_feedback_distilled", request, feedback_summary, region, district),
                "distilled_from": raw_item["id"],
                "distillation_source": distilled["source"],
                "confidence": distilled["confidence"],
                "memory_effect": "active",
                "promotion_status": "auto_promoted",
                "promotion_reason": distilled.get("reason", ""),
                "promotion_score": distilled["confidence"],
                "gate_version": "feedback_memory_gate_v1",
                "evidence": distilled.get("evidence", []),
            },
        )
        account_memory.update_history_metadata(raw_item["id"], {
            "linked_memory_id": distilled_item["id"],
            "promotion_status": "auto_promoted",
            "promotion_reason": distilled.get("reason", ""),
            "promotion_score": distilled["confidence"],
            "gate_version": "feedback_memory_gate_v1",
        })
        memory_update["memory_promoted"] = True
        memory_update["promotion_status"] = "auto_promoted"
        memory_update["distilled_saved"] = True
        memory_update["history_ids"].append(distilled_item["id"])
        if distilled["source"] == "llm" and distilled["confidence"] >= 0.80 and distilled.get("evidence"):
            memory_update["profile_updated"] = self._apply_distilled_profile_updates(account_memory, distilled)
        return memory_update

    def _feedback_raw_memory_text(self, title: str, feedback_summary: dict) -> str:
        parts = [f"历史行程《{title}》真实评价"]
        if feedback_summary.get("rating"):
            parts.append(f"{feedback_summary['rating']}星")
        if feedback_summary.get("tags"):
            parts.append("标签：" + "、".join(feedback_summary["tags"]))
        if feedback_summary.get("comment"):
            parts.append(f"评价：{feedback_summary['comment']}")
        return "；".join(parts)

    def _feedback_history_metadata(
        self,
        kind: str,
        request: FeedbackRequest,
        feedback_summary: dict,
        region: str,
        district: str,
    ) -> dict:
        return {
            "type": "trip_feedback",
            "kind": kind,
            "source": feedback_summary.get("source") or request.event_type,
            "plan_id": request.plan_id,
            "region": region,
            "district": district,
            "rating": feedback_summary.get("rating"),
            "tags": feedback_summary.get("tags") or [],
            "comment": feedback_summary.get("comment") or "",
            "user_action": request.user_action,
        }

    def _distill_feedback_memory(
        self,
        title: str,
        request: FeedbackRequest,
        feedback_summary: dict,
        snapshot: dict | None,
        account_memory: Memory,
    ) -> dict:
        rule_gate = self._feedback_rule_gate(feedback_summary)
        if not rule_gate["should_promote"]:
            return {
                "source": "rule",
                "should_promote": False,
                "promotion_status": "review_only",
                "memory_text": "",
                "confidence": rule_gate["confidence"],
                "reason": rule_gate["reason"],
                "preferences": {},
                "style": {},
                "evidence": [],
            }
        try:
            payload = self.pro_llm_client.parse_json(
                self._feedback_distillation_prompt(title, request, feedback_summary, snapshot, account_memory),
                "你是本地出行助手的记忆提炼器。只输出 JSON。",
            )
            memory_text = str(payload.get("memory_text") or "").strip()[:220]
            should_promote = bool(payload.get("should_promote", True))
            confidence = self._feedback_confidence(payload.get("confidence"))
            if not should_promote or not memory_text:
                return {
                    "source": "llm",
                    "should_promote": False,
                    "promotion_status": "llm_rejected",
                    "memory_text": "",
                    "confidence": confidence,
                    "reason": str(payload.get("reason") or "LLM 判定该评价不适合作为长期记忆。")[:160],
                    "preferences": {},
                    "style": {},
                    "evidence": [],
                }
            return {
                "source": "llm",
                "should_promote": True,
                "promotion_status": "auto_promoted" if confidence >= 0.70 else "low_confidence",
                "memory_text": memory_text,
                "confidence": confidence,
                "reason": str(payload.get("reason") or rule_gate["reason"])[:160],
                "scope": str(payload.get("scope") or "long_term")[:40],
                "preferences": payload.get("preferences") if isinstance(payload.get("preferences"), dict) else {},
                "profile_updates": payload.get("profile_updates") if isinstance(payload.get("profile_updates"), dict) else {},
                "style": payload.get("style") if isinstance(payload.get("style"), dict) else {},
                "evidence": [str(item)[:80] for item in payload.get("evidence", []) if str(item).strip()][:5]
                if isinstance(payload.get("evidence"), list) else [],
            }
        except Exception:
            return {
                "source": "llm_failed",
                "should_promote": False,
                "promotion_status": "llm_failed",
                "memory_text": "",
                "confidence": 0.0,
                "reason": "LLM 提炼失败，本次只保存为过往评价。",
                "preferences": {},
                "style": {},
                "evidence": [],
            }

    def _fallback_distilled_feedback_memory(self, title: str, feedback_summary: dict) -> dict:
        parts = [f"历史行程《{title}》反馈记忆"]
        if feedback_summary.get("rating"):
            parts.append(f"{feedback_summary['rating']}星")
        if feedback_summary.get("tags"):
            parts.append("标签：" + "、".join(feedback_summary["tags"]))
        if feedback_summary.get("comment"):
            parts.append(f"用户评价：{feedback_summary['comment']}")
        return {
            "source": "fallback",
            "should_promote": True,
            "promotion_status": "manual_promoted",
            "memory_text": "；".join(parts),
            "confidence": 0.5,
            "reason": "用户手动转为记忆时使用确定性兜底。",
            "preferences": {},
            "style": {},
            "evidence": [],
        }

    def _feedback_rule_gate(self, feedback_summary: dict) -> dict:
        text = " ".join([
            str(feedback_summary.get("comment") or ""),
            " ".join(str(tag) for tag in (feedback_summary.get("tags") or [])),
        ])
        long_term_terms = (
            "下次", "希望", "不喜欢", "继续", "以后", "后续", "优先",
            "减少", "避免", "少排队", "少换乘", "排队久", "太吵", "太赶",
        )
        if any(term in text for term in long_term_terms):
            return {
                "should_promote": True,
                "confidence": 0.72,
                "reason": "评价包含可复用的长期偏好信号。",
            }
        rating = feedback_summary.get("rating")
        if rating in {1, 2} and str(feedback_summary.get("comment") or "").strip():
            return {
                "should_promote": True,
                "confidence": 0.7,
                "reason": "低评分且包含评论，需要判断是否形成长期避让偏好。",
            }
        return {
            "should_promote": False,
            "confidence": 0.0,
            "reason": "评价缺少明确的长期偏好信号，仅保存为过往评价。",
        }

    def _feedback_distillation_prompt(
        self,
        title: str,
        request: FeedbackRequest,
        feedback_summary: dict,
        snapshot: dict | None,
        account_memory: Memory,
    ) -> str:
        timeline = []
        for step in (snapshot or {}).get("timeline") or []:
            if not isinstance(step, dict):
                continue
            timeline.append({
                "title": step.get("title") or step.get("name") or "",
                "type": step.get("type") or "",
            })
        payload = {
            "task": "从历史行程评价中提炼后续规划可用的用户记忆，并给出有界画像更新建议。",
            "rules": [
                "保留当前请求优先级，历史记忆只能作为后续计划的偏好和同分排序依据。",
                "memory_text 使用中文一句话，描述后续规划应如何调整。",
                "preferences.food_add/activity_add 只给明确可复用偏好，不要输出空泛形容词。",
                "style.distance/surprise/queue 是 0-100 的整数，只有评价证据充分时输出。",
            ],
            "output_schema": {
                "should_promote": "boolean，是否值得进入长期记忆",
                "memory_text": "string",
                "confidence": "number 0-1",
                "scope": "long_term | trip_only",
                "reason": "string，说明进入或不进入长期记忆的原因",
                "preferences": {
                    "food_add": ["string"],
                    "food_remove": ["string"],
                    "activity_add": ["string"],
                    "activity_remove": ["string"],
                },
                "style": {"distance": "int", "surprise": "int", "queue": "int"},
                "evidence": ["string"],
            },
            "trip": {"plan_id": request.plan_id, "title": title, "timeline": timeline[:6]},
            "feedback": feedback_summary,
            "current_profile": account_memory.read_frontend_profile(),
        }
        return json.dumps(payload, ensure_ascii=False)

    def _apply_distilled_profile_updates(self, account_memory: Memory, distilled: dict) -> bool:
        changed = False
        profile = account_memory.read_frontend_profile()
        preferences = distilled.get("preferences") if isinstance(distilled.get("preferences"), dict) else {}
        current_preferences = profile.get("preferences") or {}
        next_preferences = {
            "food": self._merge_feedback_tags(
                current_preferences.get("food") or [],
                preferences.get("food_add") or preferences.get("food") or [],
                preferences.get("food_remove") or [],
            ),
            "activity": self._merge_feedback_tags(
                current_preferences.get("activity") or [],
                preferences.get("activity_add") or preferences.get("activity") or [],
                preferences.get("activity_remove") or [],
            ),
        }
        if next_preferences != {
            "food": current_preferences.get("food") or [],
            "activity": current_preferences.get("activity") or [],
        }:
            account_memory.update_frontend_preferences(next_preferences)
            changed = True
        style = distilled.get("style") if isinstance(distilled.get("style"), dict) else {}
        current_style = account_memory.read_style()
        next_style = dict(current_style)
        for key in ("distance", "surprise", "queue"):
            if key in style:
                try:
                    numeric_value = float(style[key])
                except (TypeError, ValueError):
                    continue
                if not math.isfinite(numeric_value):
                    continue
                next_style[key] = max(0, min(100, int(numeric_value)))
        if next_style != current_style:
            account_memory.update_style(next_style)
            changed = True
        return changed

    def _merge_feedback_tags(self, current: list[str], additions: list, removals: list) -> list[str]:
        remove_set = {str(item).strip() for item in removals if str(item).strip()}
        values = [str(item).strip() for item in current if str(item).strip() and str(item).strip() not in remove_set]
        for item in additions:
            value = str(item).strip()
            if value and value not in values:
                values.append(value)
        return values[:8]

    def _feedback_confidence(self, value: object) -> float:
        try:
            return max(0.0, min(1.0, float(value)))
        except (TypeError, ValueError):
            return 0.0

    def _snapshot_title(self, snapshot: dict | None) -> str:
        if not isinstance(snapshot, dict):
            return ""
        root = snapshot.get("root_node") or {}
        tree = snapshot.get("tree") or {}
        nodes = tree.get("nodes") if isinstance(tree, dict) else {}
        root_id = tree.get("root_node_id") if isinstance(tree, dict) else ""
        root_node = nodes.get(root_id) if isinstance(nodes, dict) else {}
        return str(root.get("title") or root_node.get("title") or "")

    def _feedback_accepts_plan(self, request: FeedbackRequest) -> bool:
        if request.user_action in {"selected", "accepted"}:
            return True
        rating = request.reward_detail.get("final_rating")
        try:
            return float(rating) >= 4
        except (TypeError, ValueError):
            return False

    def _cache_context_items(self, hits: list[dict], include_user: bool = False) -> list[dict]:
        items = []
        for hit in hits:
            digest = hit.get("digest") or {}
            item = {
                "plan_id": hit.get("plan_id"),
                "score": hit.get("score"),
                "venue_ids": hit.get("venue_ids") or [],
                "title": digest.get("title", ""),
                "summary": digest.get("summary", ""),
                "children": digest.get("children", [])[:3],
            }
            if include_user:
                item["user_id"] = hit.get("user_id")
            items.append(item)
        return items

    def _generation_randomness(self, user_id: str, plan_id: str, history: list[dict]) -> dict:
        effective_user_id = user_id or self.config.agent.default_user_id
        account_key = hashlib.sha256(effective_user_id.encode("utf-8")).hexdigest()[:8]
        raw = f"{effective_user_id}|{plan_id}|{len(history or [])}|{time.time_ns()}"
        seed = int(hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12], 16)
        return {
            "seed": seed,
            "variant_index": seed % 997,
            "account_key": account_key,
        }

    def demo_mock_summary(self) -> dict:
        return self.tools.summary()

    def demo_mock_city_sources(self) -> dict:
        return self.tools.city_sources()

    def demo_mock_weather(self, payload: dict) -> dict:
        return self.tools.get_weather_forecast(
            region=payload.get("region") or self.config.agent.default_region,
            district=self._normalize_district(payload.get("district")),
            time=payload.get("time") or payload.get("start_time"),
            date=payload.get("date") or payload.get("target_date"),
        )

    def list_demo_accounts(self) -> dict:
        accounts = []
        seen_users = set()
        for user in [*self.tools.list_demo_accounts(), *self.account_store.list_accounts()]:
            user_id = str(user.get("user_id") or user.get("account") or "")
            if not user_id or user_id in seen_users:
                continue
            seen_users.add(user_id)
            accounts.append(
                {
                    "user_id": user.get("user_id"),
                    "account": user.get("account"),
                    "display_name": user.get("display_name"),
                    "avatar_text": user.get("avatar_text"),
                    "account_style_label": user.get("account_style_label"),
                    "behavior_profile": user.get("behavior_profile"),
                    "onboarding_completed": user.get("onboarding_completed", True),
                    "region": user.get("region"),
                    "district": user.get("district"),
                    "city_name": user.get("city_name"),
                    "district_name": user.get("district_name"),
                    "joined_at": user.get("joined_at"),
                }
            )
        return {"accounts": accounts}

    def auth_login(self, request: AuthLoginRequest) -> AuthResponse:
        user = self.tools.authenticate_user(request.account, request.password)
        if not user:
            user = self.account_store.authenticate_user(request.account, request.password)
        if not user:
            raise PermissionError("账号或密码错误")
        region = request.region or user.get("region") or self.config.agent.default_region
        district = self._normalize_district(request.district, fallback=user.get("district"))
        memory = self._account_profile_memory(region, user.get("user_id"), fallback_district=district, user=user)
        memory_profile = memory.read_frontend_profile(user)
        effective_user = memory_profile.get("user") or user
        if memory_profile.get("behavior_profile") and not effective_user.get("behavior_profile"):
            effective_user = {
                **effective_user,
                "behavior_profile": memory_profile.get("behavior_profile"),
                "account_style_label": memory_profile.get("behavior_profile", {}).get("type_name") or effective_user.get("account_style_label"),
            }
        expires_at = datetime.now(timezone.utc) + timedelta(hours=8)
        requires_onboarding = not bool(
            effective_user.get("onboarding_completed", bool((effective_user or {}).get("behavior_profile")))
        )
        return AuthResponse(
            user=self._auth_user_payload(effective_user),
            session=AuthSession(
                access_token=f"demo-session-{user.get('user_id')}-{int(time.time())}",
                expires_at=expires_at.isoformat(),
            ),
            memory_profile=memory_profile,
            requires_onboarding=requires_onboarding,
        )

    def auth_register(self, request: AuthRegisterRequest) -> AuthResponse:
        preset_accounts = self.tools.list_demo_accounts()
        reserved_identifiers = {
            str(item.get("account") or "").strip().lower()
            for item in preset_accounts
        }
        reserved_identifiers.update(
            str(item.get("user_id") or "").strip().lower()
            for item in preset_accounts
        )
        if str(request.account or "").strip().lower() in reserved_identifiers:
            raise ValueError("账号已存在")
        region = request.region or self.config.agent.default_region
        district = self._normalize_district(request.district)
        user = self.account_store.create_user(
            account=request.account,
            password=request.password,
            display_name=request.display_name,
            region=region,
            district=district,
        )
        memory = self._account_profile_memory(region, user.get("user_id"), fallback_district=district, user=user)
        memory_profile = memory.read_frontend_profile(user)
        expires_at = datetime.now(timezone.utc) + timedelta(hours=8)
        return AuthResponse(
            user=self._auth_user_payload(memory_profile.get("user") or user),
            session=AuthSession(
                access_token=f"demo-session-{user.get('user_id')}-{int(time.time())}",
                expires_at=expires_at.isoformat(),
            ),
            memory_profile=memory_profile,
            requires_onboarding=True,
        )

    def auth_logout(self) -> dict:
        return {"status": "ok"}

    def memory_profile(self, request: MemoryUserRequest) -> dict:
        user = self.tools.get_public_user(request.user_id) or self.account_store.get_public_user(request.user_id)
        region = request.region or (user or {}).get("region") or self.config.agent.default_region
        district = self._normalize_district(request.district, fallback=(user or {}).get("district"))
        return self._account_profile_memory(region, request.user_id, fallback_district=district, user=user).read_frontend_profile(user)

    def memory_trips(self, request: MemoryUserRequest, limit: int = 20) -> dict:
        user = self.tools.get_public_user(request.user_id) or self.account_store.get_public_user(request.user_id)
        region = request.region or (user or {}).get("region") or self.config.agent.default_region
        district = self._normalize_district(request.district, fallback=(user or {}).get("district"))
        memory = self._account_profile_memory(region, request.user_id, fallback_district=district, user=user)
        return {"user_id": request.user_id, "region": region, "trips": memory.read_trip_history(limit=limit)}

    def memory_trip_detail(self, request: MemoryUserRequest, plan_id: str) -> dict:
        user = self.tools.get_public_user(request.user_id) or self.account_store.get_public_user(request.user_id)
        region = request.region or (user or {}).get("region") or self.config.agent.default_region
        district = self._normalize_district(request.district, fallback=(user or {}).get("district"))
        memory = self._account_profile_memory(region, request.user_id, fallback_district=district, user=user)
        trip = memory.read_trip_detail(plan_id)
        if not trip:
            return {"status": "not_found", "plan_id": plan_id, "trip": None}
        return {"status": "ok", "plan_id": plan_id, "trip": trip}

    def submit_onboarding(self, request: OnboardingQuestionnaireRequest) -> dict:
        user = self.tools.get_public_user(request.user_id) or self.account_store.get_public_user(request.user_id)
        region = request.region or (user or {}).get("region") or self.config.agent.default_region
        district = self._normalize_district(request.district, fallback=(user or {}).get("district"))
        memory = self._account_profile_memory(region, request.user_id, fallback_district=district, user=user)
        profile = memory.save_onboarding_answers(request.answers or {})
        behavior_profile = profile.get("behavior_profile")
        if behavior_profile:
            self.account_store.update_user(
                request.user_id,
                behavior_profile=behavior_profile,
                account_style_label=behavior_profile.get("type_name") or "待初始化",
                onboarding_completed=True,
            )
        return profile

    def update_memory_preferences(self, request: MemoryUpdateRequest) -> dict:
        memory = self._memory_for_memory_request(request)
        return memory.update_frontend_preferences(request.preferences or {})

    def update_memory_style(self, request: MemoryUpdateRequest) -> dict:
        memory = self._memory_for_memory_request(request)
        return memory.update_style(request.style or {})

    def update_memory_privacy(self, request: MemoryUpdateRequest) -> dict:
        memory = self._memory_for_memory_request(request)
        return memory.update_privacy(request.memory_paused, request.local_only)

    def update_memory_history(self, request: MemoryUpdateRequest) -> dict:
        if not request.history_id:
            raise ValueError("history_id is required")
        memory = self._memory_for_memory_request(request)
        return memory.update_history_item(request.history_id, request.text or "")

    def delete_memory_history(self, request: MemoryUpdateRequest) -> dict:
        if not request.history_id:
            raise ValueError("history_id is required")
        memory = self._memory_for_memory_request(request)
        return memory.delete_history_item(request.history_id)

    def promote_memory_history(self, request: MemoryUpdateRequest) -> dict:
        if not request.history_id:
            raise ValueError("history_id is required")
        memory = self._memory_for_memory_request(request)
        items = memory.read_history_items()
        raw_item = next((item for item in items if item["id"] == request.history_id), None)
        if not raw_item:
            raise ValueError("history item not found")
        raw_metadata = raw_item.get("metadata") if isinstance(raw_item.get("metadata"), dict) else {}
        if raw_metadata.get("kind") != "trip_feedback_raw":
            return memory.read_frontend_profile()
        feedback_summary = {
            "rating": raw_metadata.get("rating"),
            "tags": raw_metadata.get("tags") or [],
            "comment": raw_metadata.get("comment") or raw_item.get("text") or "",
            "source": raw_metadata.get("source") or "manual_promote",
            "user_action": raw_metadata.get("user_action") or "manual_promote",
            "reward": 0,
        }
        request_like = FeedbackRequest(
            user_id=request.user_id,
            plan_id=str(raw_metadata.get("plan_id") or "manual_promote"),
            user_action="manual_promote",
            region=request.region,
            district=request.district,
            reward_detail={
                "source": raw_metadata.get("source") or "manual_promote",
                "final_rating": raw_metadata.get("rating"),
                "tags": raw_metadata.get("tags") or [],
                "comment": feedback_summary["comment"],
            },
        )
        distilled = self._distill_feedback_memory(
            str(raw_metadata.get("plan_title") or raw_metadata.get("plan_id") or "过往评价"),
            request_like,
            feedback_summary,
            None,
            memory,
        )
        if not distilled.get("memory_text"):
            distilled = self._fallback_distilled_feedback_memory(
                str(raw_metadata.get("plan_title") or raw_metadata.get("plan_id") or "过往评价"),
                feedback_summary,
            )
        linked_id = str(raw_metadata.get("linked_memory_id") or "")
        linked_item = next((item for item in items if item["id"] == linked_id), None) if linked_id else None
        metadata = {
            "type": "trip_feedback",
            "kind": "trip_feedback_distilled",
            "source": raw_metadata.get("source") or "manual_promote",
            "plan_id": raw_metadata.get("plan_id"),
            "region": request.region,
            "district": request.district,
            "rating": raw_metadata.get("rating"),
            "tags": raw_metadata.get("tags") or [],
            "comment": raw_metadata.get("comment") or "",
            "user_action": "manual_promote",
            "distilled_from": raw_item["id"],
            "distillation_source": distilled.get("source"),
            "confidence": max(0.70, float(distilled.get("confidence") or 0.70)),
            "memory_effect": "active",
            "promotion_status": "manual_promoted",
            "promotion_reason": distilled.get("reason") or "用户手动转为长期记忆。",
            "promotion_score": max(0.70, float(distilled.get("confidence") or 0.70)),
            "gate_version": "feedback_memory_gate_v1",
            "evidence": distilled.get("evidence", []),
        }
        if linked_item:
            memory.update_history_item(linked_item["id"], distilled["memory_text"])
            memory.update_history_metadata(linked_item["id"], metadata)
            linked_id = linked_item["id"]
        else:
            promoted = memory.append_history_item(distilled["memory_text"], metadata)
            linked_id = promoted["id"]
        return memory.update_history_metadata(raw_item["id"], {
            "linked_memory_id": linked_id,
            "promotion_status": "manual_promoted",
            "promotion_reason": metadata["promotion_reason"],
            "promotion_score": metadata["promotion_score"],
            "gate_version": "feedback_memory_gate_v1",
        })

    def clear_memory_history(self, request: MemoryUpdateRequest) -> dict:
        memory = self._memory_for_memory_request(request)
        return memory.clear_history_items()

    def _build_root_tree(self, plan_id: str, parsed, start_location: str) -> PlanTree:
        now = datetime.now().isoformat()
        root = TreeNode(
            node_id="n_root",
            plan_id=plan_id,
            depth=0,
            title=self._plan_title(parsed, start_location),
            summary=f"{start_location} 出发，{self._scene_label(parsed.scene_type)}计划",
            children_ids=[],
            selected_child_index=None,
            status="ready",
            node_kind="root",
        )
        return PlanTree(
            plan_id=plan_id,
            root_node_id=root.node_id,
            selected_path=[root.node_id],
            nodes={root.node_id: root},
            max_depth=self._max_tree_depth(parsed),
            status="building",
            created_at=now,
            updated_at=now,
        )

    def _max_tree_depth(self, parsed) -> int:
        duration = parsed.duration_hours
        if duration is None:
            return 3
        try:
            hours = float(duration)
        except (TypeError, ValueError):
            return 3
        if hours <= 3:
            return 2
        if hours <= 7:
            return 3
        if hours <= 12:
            return 4
        return 5

    def _generate_next_main_node(
        self,
        snapshot: dict,
        tree: PlanTree,
        parsed: ParsedConstraint,
        history: list[dict],
        region: str,
        district: str,
        profile: dict,
        cache_context: dict,
        retry_attempt: int = 0,
        memory: Memory | None = None,
    ) -> tuple[list[TreeNode], list[GenerationMetric]]:
        started_at = time.perf_counter()
        index = len(tree.main_node_ids)
        parent = tree.nodes[tree.main_node_ids[-1]] if tree.main_node_ids else tree.nodes[tree.root_node_id]
        existing_meal_slots = self._existing_main_meal_slots(tree)
        metrics: list[GenerationMetric] = []
        try:
            seed_payloads, seed_metrics = self._main_chain_seed_payloads(
                snapshot,
                parsed,
                history,
                region,
                district,
                profile,
                retry_attempt=max(0, int(retry_attempt or 0)),
            )
            if memory:
                self._persist_external_store_resources(memory)
        except RuntimeClarificationRequired as exc:
            snapshot["status"] = "need_clarification"
            snapshot["runtime_clarification"] = exc.payload
            snapshot["questions"] = exc.payload.get("questions") or []
            parent.status = "ready"
            parent.error = None
            tree.updated_at = datetime.now().isoformat()
            return [], [self._metric("main_chain_seed", "runtime_clarification", started_at, status="pending", error=str(exc))]
        except Exception as exc:
            parent.status = "failed"
            parent.error = str(exc)
            tree.status = "failed"
            tree.updated_at = datetime.now().isoformat()
            return [], [self._metric("main_chain_seed", "llm_main_seed", started_at, status="failed", error=str(exc))]
        metrics.extend(seed_metrics)
        tree.max_depth = min(5, max(1, len(seed_payloads), len(tree.main_node_ids)))
        target_count = min(5, max(1, int(tree.max_depth)))
        if len(tree.main_node_ids) >= target_count:
            tree.status = "ready"
            tree.updated_at = datetime.now().isoformat()
            metrics.append(self._metric("main_chain", "full_main_chain_ready", started_at, len(tree.main_node_ids)))
            return [], metrics
        if index >= len(seed_payloads):
            tree.status = "ready"
            tree.updated_at = datetime.now().isoformat()
            metrics.append(self._metric("main_chain", "full_main_chain_ready", started_at, len(tree.main_node_ids)))
            return [], metrics
        existing_tree_identities = set(self._tree_resource_identities(tree))
        remaining_payloads = []
        for payload in seed_payloads[index:]:
            meal_slot = self._step_meal_slot(payload)
            if meal_slot and meal_slot in existing_meal_slots:
                continue
            if not meal_slot and self._payload_identity(payload) in existing_tree_identities:
                continue
            remaining_payloads.append(payload)
        if not remaining_payloads:
            tree.status = "ready"
            tree.updated_at = datetime.now().isoformat()
            metrics.append(self._metric("main_chain", "full_main_chain_ready", started_at, len(tree.main_node_ids)))
            return [], metrics
        main_payload = remaining_payloads[0]
        main_started_at = time.perf_counter()
        node_id = f"n_{index + 1:03d}"
        with self._local_route_estimates():
            main_node = self._build_main_node_from_payload(
                node_id=node_id,
                plan_id=tree.plan_id,
                parent=parent,
                payload=main_payload,
                region=region,
                district=district,
                parsed=parsed,
        )
        main_node.node_kind = "main"
        main_node.child_index = index
        tree.nodes[node_id] = main_node
        tree.main_node_ids.append(node_id)
        if index > 0:
            previous_main = tree.nodes.get(tree.main_node_ids[index - 1])
            if previous_main:
                self._mark_alternatives_waiting_for_next_route(tree, previous_main)
        tree.nodes[tree.root_node_id].status = "ready"
        tree.nodes[tree.root_node_id].error = None
        self._refresh_root_title_from_tree(tree, parsed)
        self._remove_duplicate_alternatives_for_main(tree, main_node)
        tree.selected_path = [tree.root_node_id, *tree.main_node_ids]
        tree.status = "ready" if len(tree.main_node_ids) >= target_count else "building"
        tree.updated_at = datetime.now().isoformat()
        metrics.append(self._metric(main_node.node_id, "generate_main_node", main_started_at, 1))
        return [main_node], metrics

    def _main_chain_seed_payloads(
        self,
        snapshot: dict,
        parsed: ParsedConstraint,
        history: list[dict],
        region: str,
        district: str,
        profile: dict,
        retry_attempt: int = 0,
    ) -> tuple[list[dict], list[GenerationMetric]]:
        existing = snapshot.get("main_chain_seed") or {}
        existing_steps = existing.get("main_steps") if isinstance(existing, dict) else None
        if isinstance(existing_steps, list) and existing_steps:
            return [step for step in existing_steps if isinstance(step, dict)], []

        started_at = time.perf_counter()
        base_attempt = max(0, int(retry_attempt or 0))
        attempts = [base_attempt]
        if base_attempt == 0:
            attempts.append(1)
        last_error: Exception | None = None
        seed_steps: list[dict] = []
        for attempt in attempts:
            try:
                seed_steps = self.planner.generate_main_chain_seed(
                    parsed,
                    history,
                    region=region,
                    district=district,
                    profile=profile,
                    retry_attempt=attempt,
                    randomization_context=snapshot.get("generation_randomness") or {},
                )
                seed_steps = self._validate_main_chain_seed(seed_steps, parsed, region, district)
                break
            except LLMRequestError as exc:
                last_error = exc
                seed_steps = self._deterministic_main_chain_seed(parsed, region, district)
                if not seed_steps:
                    raise
                try:
                    seed_steps = self._validate_main_chain_seed(seed_steps, parsed, region, district)
                except RuntimeClarificationRequired:
                    raise
                except ValueError as fallback_exc:
                    raise RuntimeClarificationRequired(self._main_seed_quality_runtime_clarification(str(fallback_exc))) from fallback_exc
                snapshot["resource_diagnostics"] = self.planner.last_resource_diagnostics
                snapshot["main_chain_seed"] = {
                    "source": "deterministic_fallback",
                    "retry_attempt": attempt,
                    "main_steps": seed_steps,
                    "created_at": datetime.now().isoformat(),
                    "fallback_reason": str(exc),
                }
                return seed_steps, [self._metric("main_chain_seed", "deterministic_main_seed", started_at, len(seed_steps))]
            except (RuntimeClarificationRequired, ValueError) as exc:
                last_error = exc
                if attempt != attempts[-1]:
                    continue
                if self._has_answered_runtime_quality(parsed):
                    fallback_steps = self._deterministic_main_chain_seed(parsed, region, district)
                    if fallback_steps:
                        try:
                            fallback_steps = self._validate_main_chain_seed(fallback_steps, parsed, region, district)
                        except RuntimeClarificationRequired as fallback_exc:
                            raise ValueError(str(fallback_exc)) from fallback_exc
                        snapshot["resource_diagnostics"] = self.planner.last_resource_diagnostics
                        snapshot["main_chain_seed"] = {
                            "source": "deterministic_runtime_quality_fallback",
                            "retry_attempt": attempt,
                            "main_steps": fallback_steps,
                            "created_at": datetime.now().isoformat(),
                            "fallback_reason": str(exc),
                        }
                        return fallback_steps, [self._metric("main_chain_seed", "deterministic_runtime_quality_fallback", started_at, len(fallback_steps))]
                if isinstance(exc, RuntimeClarificationRequired):
                    raise
                if self._is_user_safe_seed_quality_error(str(exc)):
                    raise RuntimeClarificationRequired(self._main_seed_quality_runtime_clarification(str(exc))) from exc
                raise
        if last_error and not seed_steps:
            raise last_error
        snapshot["resource_diagnostics"] = self.planner.last_resource_diagnostics
        snapshot["main_chain_seed"] = {
            "source": "llm",
            "retry_attempt": attempts[-1] if len(attempts) > 1 else base_attempt,
            "main_steps": seed_steps,
            "created_at": datetime.now().isoformat(),
        }
        return seed_steps, [self._metric("main_chain_seed", "llm_main_seed", started_at, len(seed_steps))]

    def _has_answered_runtime_quality(self, parsed: ParsedConstraint) -> bool:
        return "已回答资源质量追问" in (parsed.special_requests or [])

    def _deterministic_main_chain_seed(self, parsed: ParsedConstraint, region: str, district: str) -> list[dict]:
        steps: list[dict] = []
        explicit_terms = self._explicit_activity_terms(parsed)
        explicit_diets = self._explicit_diet_terms(parsed)
        if not explicit_terms and not explicit_diets:
            return []
        if explicit_terms:
            activity_payload = self._deterministic_activity_payload(parsed, region, district, explicit_terms)
            if activity_payload:
                steps.append(activity_payload)
        for slot in self._required_meal_slots(parsed):
            steps = self._insert_missing_meal_step(steps, slot, parsed, region, district)
        return steps

    def _deterministic_activity_payload(
        self,
        parsed: ParsedConstraint,
        region: str,
        district: str,
        explicit_terms: list[str],
    ) -> dict | None:
        candidates = self.planner.explicit_activity_candidates(parsed, region=region, district=district)
        matched = [item for item in candidates if self._resource_matches_explicit_terms(item, explicit_terms)]
        if not matched and any(term in explicit_terms for term in ("咖啡", "轻食")):
            coffee_candidates = self.tools.search_restaurants(
                region=region,
                district=district,
                party_size=parsed.party_size or 1,
                diet_preferences=["咖啡"],
                child_friendly_required=False,
                budget_level=parsed.budget_level,
                max_distance_km=parsed.max_distance_km,
                start_time=parsed.start_time,
                scene_type=parsed.scene_type,
                weather_context=parsed.weather_context or self._planner_weather_context(region, district, parsed),
            )
            matched = [item for item in coffee_candidates if self._resource_matches_explicit_terms(item, explicit_terms)]
        if not matched:
            return None
        return self._resource_to_child_payload(matched[0], 0)

    def _validate_main_chain_seed(self, steps: list[dict], parsed: ParsedConstraint, region: str, district: str) -> list[dict]:
        cleaned = [self._normalize_main_chain_payload(step) for step in steps if isinstance(step, dict)]
        if not cleaned:
            raise ValueError("LLM did not return any main itinerary steps")
        cleaned = self._repair_main_chain_meals(cleaned, parsed, region, district)
        cleaned = self._ensure_destination_anchor_step(cleaned, parsed, region, district)
        cleaned = self._ensure_explicit_activity_step(cleaned, parsed, region, district)
        cleaned = self._repair_main_chain_meals(cleaned, parsed, region, district)
        if parsed.scene_type == "couple":
            cleaned = self._repair_couple_dinner_flow(cleaned, parsed)
        cleaned = [self._attach_executable_resource_id(item, region, district) for item in cleaned]
        cleaned = self._drop_unresolved_optional_steps(cleaned, parsed)
        cleaned = self._enforce_main_chain_scope(cleaned, parsed, region, district)
        cleaned = self._ensure_explicit_activity_step(cleaned, parsed, region, district)
        cleaned = self._repair_main_chain_meals(cleaned, parsed, region, district)
        cleaned = [self._attach_executable_resource_id(item, region, district) for item in cleaned]
        cleaned = self._repair_main_chain_backtracking(cleaned, parsed, region, district)
        cleaned = self._repair_main_chain_resource_quality(cleaned, parsed, region, district)
        cleaned = self._repair_main_chain_experience_duplicates(cleaned, parsed, region, district)
        cleaned = self._repair_main_chain_backtracking(cleaned, parsed, region, district)
        cleaned = self._limit_main_chain_seed(cleaned, parsed)
        cleaned = [self._attach_executable_resource_id(item, region, district) for item in cleaned]
        quality_errors = self.plan_quality_validator.validate_main_payloads(cleaned)
        if quality_errors:
            raise ValueError("; ".join(quality_errors))
        self._assert_main_chain_seed_is_executable(cleaned, parsed)
        return cleaned

    def _attach_executable_resource_id(self, payload: dict, region: str, district: str) -> dict:
        payload = self._normalize_main_chain_payload(payload)
        step = payload["step"]
        existing_resource = self._resource_by_step_payload(step)
        if existing_resource:
            self._apply_canonical_step_resource_id(step, existing_resource)
            return payload
        resource = self._resource_by_title(
            step.get("title") or payload.get("title"),
            step_type=self._normalize_step_type(step.get("type")),
            region=region,
            district=district,
        )
        if not resource:
            return payload
        if resource.get("restaurant_id"):
            step["restaurant_id"] = resource.get("restaurant_id")
            step["estimated_cost"] = step.get("estimated_cost") or int(resource.get("avg_price") or resource.get("price_per_person") or 0)
            if self._normalize_step_type(step.get("type")) == "activity":
                step["type"] = "restaurant"
        else:
            step["poi_id"] = resource.get("poi_id")
            step["estimated_cost"] = step.get("estimated_cost") or int(resource.get("price_per_person") or 0)
        payload["step"] = step
        return payload

    def _apply_canonical_step_resource_id(self, step: dict, resource: dict) -> None:
        if resource.get("restaurant_id"):
            step["restaurant_id"] = resource.get("restaurant_id")
            if step.get("poi_id") and not resource.get("poi_id"):
                step.pop("poi_id", None)
            return
        if resource.get("poi_id"):
            step["poi_id"] = resource.get("poi_id")

    def _assert_main_chain_seed_is_executable(self, steps: list[dict], parsed: ParsedConstraint) -> None:
        self._assert_required_main_chain_constraints(steps, parsed)
        for item in steps:
            step = item.get("step") if isinstance(item.get("step"), dict) else item
            step_type = self._normalize_step_type(step.get("type"))
            if step_type not in {"activity", "restaurant", "meal"}:
                continue
            resource = self._resource_by_step_payload(step)
            if not resource:
                resource_id = step.get("poi_id") or step.get("restaurant_id") or step.get("title") or item.get("title")
                raise ValueError(f"unknown resource id for main chain step: {resource_id}")
            resource_type = "restaurant" if step.get("restaurant_id") or step_type in {"restaurant", "meal"} else "poi"
            if self._is_external_non_bookable_resource(resource, step_type):
                continue
            availability = self.tools.check_availability(
                resource_id=resource.get("restaurant_id") or resource.get("poi_id"),
                resource_type=resource_type,
                time=self._normalize_clock(step.get("time")) or parsed.start_time or self.config.agent.default_start_time,
                party_size=parsed.party_size or 1,
            )
            if availability and availability.get("available") is False:
                raise ValueError(f"resource unavailable for main chain step: {resource.get('name') or resource_id}")

    def _assert_required_main_chain_constraints(self, steps: list[dict], parsed: ParsedConstraint) -> None:
        for slot in self._required_meal_slots(parsed):
            count = sum(1 for item in steps if self._step_meal_slot(item) == slot)
            if count != 1:
                raise ValueError(f"required meal slot {slot} appears {count} times in main chain seed")
        required_slots = set(self._required_meal_slots(parsed))
        unexpected_slots = [
            slot
            for slot in ("lunch", "dinner")
            if slot not in required_slots and any(self._step_meal_slot(item) == slot for item in steps)
        ]
        if unexpected_slots:
            raise ValueError(f"unexpected meal slots in main chain seed: {', '.join(unexpected_slots)}")
        terms = self._explicit_activity_terms(parsed)
        if terms:
            missing_terms = [
                term
                for term in terms
                if not any(self._payload_matches_terms(step, (term,)) for step in steps)
            ]
            if missing_terms:
                raise ValueError(f"explicit activity request missing from main chain seed: {', '.join(missing_terms)}")
        anchor = str(getattr(parsed, "destination_anchor", "") or "").strip()
        if anchor and not any(self._payload_matches_terms(step, (anchor,)) for step in steps):
            raise ValueError("destination anchor missing from main chain seed")

    def _repair_main_chain_backtracking(self, steps: list[dict], parsed: ParsedConstraint, region: str, district: str) -> list[dict]:
        if len(steps) < 2 or self._allows_far_main_chain(parsed):
            return steps
        repaired = list(steps)
        index = 1
        while index < len(repaired):
            previous_resource = self._resource_by_step_payload(self._payload_step(repaired[index - 1]))
            current_resource = self._resource_by_step_payload(self._payload_step(repaired[index]))
            if not self._is_unreasonable_main_chain_leg(previous_resource, current_resource, parsed, region, district):
                index += 1
                continue
            next_resource = self._resource_by_step_payload(self._payload_step(repaired[index + 1])) if index + 1 < len(repaired) else None
            replacement = self._replacement_for_route_node(
                repaired[index],
                previous_resource,
                next_resource,
                parsed,
                region,
                district,
                excluded={self._payload_identity(item) for item in repaired},
            )
            if replacement:
                repaired[index] = replacement
                index = max(1, index - 1)
                continue
            if not self._is_required_main_chain_step(repaired[index], parsed):
                repaired.pop(index)
                index = max(1, index - 1)
                continue
            raise RuntimeClarificationRequired(self._distance_runtime_clarification(repaired[index], previous_resource, current_resource, next_resource))
        self._assert_main_chain_route_quality(repaired, parsed, region, district)
        return repaired

    def _is_backtracking_resource_triplet(
        self,
        previous: dict | None,
        current: dict | None,
        next_item: dict | None,
        parsed: ParsedConstraint,
        region: str,
        district: str,
    ) -> bool:
        if not previous or not current or not next_item:
            return False
        prev_next = self._resource_distance_m(previous, next_item, allow_correction=False)
        if prev_next is None:
            return False
        return prev_next <= MAIN_CHAIN_BACKTRACK_NEAR_M and (
            self._is_far_main_chain_leg(previous, current, parsed, region, district)
            or self._is_far_main_chain_leg(current, next_item, parsed, region, district)
        )

    def _is_far_main_chain_leg(
        self,
        origin: dict | None,
        destination: dict | None,
        parsed: ParsedConstraint,
        region: str,
        district: str,
    ) -> bool:
        distance_m = self._resource_distance_m(origin, destination, allow_correction=False)
        if distance_m is not None and distance_m > MAIN_CHAIN_FAR_DISTANCE_M:
            return True
        duration = self._resource_route_duration_min(origin, destination, parsed, region, district)
        return duration is not None and duration > MAIN_CHAIN_FAR_DURATION_MIN

    def _is_unreasonable_main_chain_leg(
        self,
        origin: dict | None,
        destination: dict | None,
        parsed: ParsedConstraint,
        region: str,
        district: str,
    ) -> bool:
        if not origin or not destination:
            return False
        if self._same_business_area(origin, destination):
            return False
        distance_limit_m, duration_limit_min = self._main_chain_leg_limits(parsed)
        distance_m = self._resource_distance_m(origin, destination, allow_correction=False)
        if distance_m is not None and distance_m <= distance_limit_m:
            return False
        if distance_m is not None and distance_m > distance_limit_m:
            return True
        duration = self._resource_route_duration_min(origin, destination, parsed, region, district)
        return duration is not None and duration > duration_limit_min

    def _assert_main_chain_route_quality(self, steps: list[dict], parsed: ParsedConstraint, region: str, district: str) -> None:
        if self._allows_far_main_chain(parsed):
            return
        total_duration = 0
        for index in range(1, len(steps)):
            origin = self._resource_by_step_payload(self._payload_step(steps[index - 1]))
            destination = self._resource_by_step_payload(self._payload_step(steps[index]))
            if self._is_unreasonable_main_chain_leg(origin, destination, parsed, region, district):
                raise RuntimeClarificationRequired(self._distance_runtime_clarification(steps[index], origin, destination, None))
            duration = self._resource_route_duration_min(origin, destination, parsed, region, district)
            if duration:
                total_duration += duration
        plan_minutes = self._target_plan_minutes(parsed)
        if plan_minutes > 0 and total_duration > plan_minutes * self._main_chain_transport_ratio_limit(parsed):
            raise RuntimeClarificationRequired(self._distance_runtime_clarification(steps[-1], None, None, None))

    def _main_chain_leg_limits(self, parsed: ParsedConstraint) -> tuple[int, int]:
        if self._strict_near_route_requested(parsed):
            return 2500, 12
        axes = {axis.key: axis.value for axis in parsed.behavior_profile.axes} if parsed.behavior_profile else {}
        mobility = int(axes.get("mobility_flex", 50))
        max_distance = self._safe_int(getattr(parsed, "max_distance_km", None))
        source = (parsed.field_sources or {}).get("max_distance_km")
        if mobility >= 70 or (source in {"profile", "form"} and max_distance >= 15):
            return 6000, 25
        if mobility <= 30 or (source in {"profile", "form"} and 0 < max_distance <= 6):
            return 3000, 15
        return MAIN_CHAIN_NEARBY_DISTANCE_M, MAIN_CHAIN_NEARBY_DURATION_MIN

    def _main_chain_transport_ratio_limit(self, parsed: ParsedConstraint) -> float:
        axes = {axis.key: axis.value for axis in parsed.behavior_profile.axes} if parsed.behavior_profile else {}
        mobility = int(axes.get("mobility_flex", 50))
        if mobility >= 70 and not self._strict_near_route_requested(parsed):
            return 0.42
        if mobility <= 30 or self._strict_near_route_requested(parsed):
            return 0.25
        return MAIN_CHAIN_MAX_TOTAL_TRANSPORT_RATIO

    def _strict_near_route_requested(self, parsed: ParsedConstraint) -> bool:
        text = " ".join([str(parsed.raw_text or ""), *[str(item) for item in parsed.special_requests or []]])
        return any(token in text for token in ("别太远", "不要太远", "不跨区", "近一点", "近距离", "少走路", "少通勤", "短地铁", "步行或短地铁", "少折返"))

    def _replacement_for_backtracking_node(
        self,
        payload: dict,
        previous: dict | None,
        next_item: dict | None,
        parsed: ParsedConstraint,
        region: str,
        district: str,
        excluded: set[str],
    ) -> dict | None:
        return self._replacement_for_route_node(payload, previous, next_item, parsed, region, district, excluded)

    def _replacement_for_route_node(
        self,
        payload: dict,
        previous: dict | None,
        next_item: dict | None,
        parsed: ParsedConstraint,
        region: str,
        district: str,
        excluded: set[str],
    ) -> dict | None:
        step = self._payload_step(payload)
        step_type = self._normalize_step_type(step.get("type"))
        explicit_terms = self._explicit_activity_terms(parsed)
        payload_requires_explicit_terms = bool(explicit_terms and self._payload_matches_explicit_terms(payload, explicit_terms))
        candidate_districts = self._route_candidate_districts(district, previous, next_item)
        candidates = []
        for candidate_district in candidate_districts:
            candidates.extend(self._same_type_resources_for_step(step, parsed, region, candidate_district))
        for resource in candidates:
            identity = self._resource_identity(resource)
            if not identity or identity in excluded:
                continue
            if not self._resource_quality_matches_intent(resource, parsed, step_type):
                continue
            if payload_requires_explicit_terms and not self._resource_matches_terms(resource, explicit_terms):
                continue
            if self._resource_fits_route_neighbors(resource, previous, next_item, parsed, region, district):
                return self._replacement_payload_from_resource(payload, resource)
        return None

    def _route_candidate_districts(self, district: str, previous: dict | None, next_item: dict | None) -> list[str]:
        values = [district, self._resource_district(previous), self._resource_district(next_item)]
        unique: list[str] = []
        for value in values:
            normalized = self._normalize_district(value)
            if normalized and normalized not in unique:
                unique.append(normalized)
        return unique or [district]

    def _resource_district(self, resource: dict | None) -> str:
        item = resource or {}
        geo = item.get("geo") if isinstance(item.get("geo"), dict) else {}
        return str(item.get("district") or geo.get("district") or "").strip()

    def _resource_fits_route_neighbors(
        self,
        resource: dict,
        previous: dict | None,
        next_item: dict | None,
        parsed: ParsedConstraint,
        region: str,
        district: str,
    ) -> bool:
        for origin, destination in ((previous, resource), (resource, next_item)):
            if not origin or not destination:
                continue
            if self._is_unreasonable_main_chain_leg(origin, destination, parsed, region, district):
                return False
        return True

    def _same_type_resources_for_step(self, step: dict, parsed: ParsedConstraint, region: str, district: str) -> list[dict]:
        step_type = self._normalize_step_type(step.get("type"))
        if step_type in {"meal", "restaurant"}:
            restaurants = self.tools.search_restaurants(
                region=region,
                district=district,
                party_size=parsed.party_size or 1,
                diet_preferences=parsed.diet_preferences,
                child_friendly_required=parsed.scene_type == "family",
                budget_level=parsed.budget_level,
                max_distance_km=None,
                start_time=self._normalize_clock(step.get("time")) or parsed.start_time,
                scene_type=parsed.scene_type,
                weather_context=parsed.weather_context or self._planner_weather_context(region, district, parsed),
            )
            if step_type == "meal":
                restaurants = [item for item in restaurants if self._is_full_meal_restaurant(item, self._explicit_diet_terms(parsed))]
            explicit_terms = self._explicit_diet_terms(parsed)
            if explicit_terms and not any(self._resource_matches_diet_terms(item, explicit_terms) for item in restaurants):
                restaurants = self._dedupe_resource_list(
                    [
                        *self._external_restaurant_candidates(parsed, region, district, explicit_terms),
                        *restaurants,
                    ]
                )
            return restaurants
        return self.tools.search_pois(
            region=region,
            district=district,
            suitable_for=parsed.scene_type,
            activity_preferences=parsed.activity_preferences,
            budget_level=parsed.budget_level,
            max_distance_km=None,
            start_time=parsed.start_time,
            weather_context=parsed.weather_context or self._planner_weather_context(region, district, parsed),
        )

    def _repair_main_chain_experience_duplicates(
        self,
        steps: list[dict],
        parsed: ParsedConstraint,
        region: str,
        district: str,
    ) -> list[dict]:
        if self._allows_duplicate_experience(parsed):
            return steps
        repaired: list[dict] = []
        seen_families: set[str] = set()
        for index, payload in enumerate(steps):
            family = self._payload_experience_family(payload)
            if family not in SINGLETON_EXPERIENCE_FAMILIES or family not in seen_families:
                repaired.append(payload)
                if family in SINGLETON_EXPERIENCE_FAMILIES:
                    seen_families.add(family)
                continue
            previous = self._resource_by_step_payload(self._payload_step(repaired[-1])) if repaired else None
            next_item = self._resource_by_step_payload(self._payload_step(steps[index + 1])) if index + 1 < len(steps) else None
            replacement = self._replacement_for_experience_duplicate(
                payload,
                duplicate_family=family,
                previous=previous,
                next_item=next_item,
                parsed=parsed,
                region=region,
                district=district,
                excluded={self._payload_identity(item) for item in [*repaired, *steps[index + 1:]]},
            )
            if replacement:
                replacement_family = self._payload_experience_family(replacement)
                repaired.append(replacement)
                if replacement_family in SINGLETON_EXPERIENCE_FAMILIES:
                    seen_families.add(replacement_family)
                continue
            if self._is_required_main_chain_step(payload, parsed) and not self._required_terms_covered_by_other_steps(payload, repaired, steps[index + 1:], parsed):
                raise RuntimeClarificationRequired(self._experience_duplicate_runtime_clarification(payload, family))
        return repaired

    def _replacement_for_experience_duplicate(
        self,
        payload: dict,
        duplicate_family: str,
        previous: dict | None,
        next_item: dict | None,
        parsed: ParsedConstraint,
        region: str,
        district: str,
        excluded: set[str],
    ) -> dict | None:
        step = self._payload_step(payload)
        step_type = self._normalize_step_type(step.get("type"))
        for resource in self._same_type_resources_for_step(step, parsed, region, district):
            identity = self._resource_identity(resource)
            if not identity or identity in excluded:
                continue
            if self._resource_experience_family(resource, step_type) == duplicate_family:
                continue
            if not self._resource_quality_matches_intent(resource, parsed, step_type):
                continue
            if self._resource_fits_route_neighbors(resource, previous, next_item, parsed, region, district):
                return self._replacement_payload_from_resource(payload, resource)
        return None

    def _required_terms_covered_by_other_steps(
        self,
        payload: dict,
        previous_steps: list[dict],
        next_steps: list[dict],
        parsed: ParsedConstraint,
    ) -> bool:
        terms = self._explicit_activity_terms(parsed)
        if not terms:
            return True
        matched_terms = [term for term in terms if self._payload_matches_terms(payload, (term,))]
        if not matched_terms:
            return True
        other_steps = [*previous_steps, *next_steps]
        return all(any(self._payload_matches_terms(item, (term,)) for item in other_steps) for term in matched_terms)

    def _payload_experience_family(self, payload: dict) -> str:
        step = self._payload_step(payload)
        resource = self._resource_by_step_payload(step)
        return self._resource_experience_family(resource or {**payload, **step}, self._normalize_step_type(step.get("type")))

    def _resource_quality_text(self, resource: dict | None) -> str:
        item = resource or {}
        geo = item.get("geo") if isinstance(item.get("geo"), dict) else {}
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
                item.get("business_line"),
                item.get("business_area"),
                geo.get("business_area"),
                item.get("address"),
                *item.get("tags", []),
                *item.get("dietary_options", []),
                *item.get("recent_positive_tags", []),
                *item.get("platform_badges", []),
            ]
        ).lower()

    def _resource_experience_family(self, resource: dict | None, step_type: str | None = None) -> str:
        item = resource or {}
        normalized_type = self._normalize_step_type(step_type)
        text = self._resource_quality_text(item)
        lowered = text.lower()
        if normalized_type == "meal" or self._is_full_meal_restaurant(item):
            return "full_meal"
        if any(term in lowered for term in ("咖啡", "coffee", "cafe", "茶饮", "奶茶", "饮品", "下午茶", "轻食", "甜品")):
            return "coffee_tea_light"
        if any(term in lowered for term in ("桌游", "board game", "boardgame", "主机游戏", "棋牌", "狼人杀", "剧本杀", "密室", "电玩", "电竞")):
            return "board_game_social"
        if any(term in lowered for term in ("书店", "阅读", "图书", "书房", "书屋")):
            return "book_reading"
        if any(term in lowered for term in ("博物馆", "展览", "美术馆", "文化馆", "艺术馆")):
            return "museum_exhibit"
        if any(term in lowered for term in ("公园", "绿道", "湿地", "散步", "徒步")):
            return "park_walk"
        if any(term in lowered for term in ("商场", "购物", "mall", "广场", "步行街")):
            return "mall_walk"
        return "other"

    def _resource_business_area(self, resource: dict | None) -> str:
        item = resource or {}
        geo = item.get("geo") or {}
        return str(item.get("business_area") or geo.get("business_area") or "").strip()

    def _same_business_area(self, left: dict | None, right: dict | None) -> bool:
        left_area = self._resource_business_area(left)
        right_area = self._resource_business_area(right)
        return bool(left_area and right_area and left_area == right_area)

    def _allows_duplicate_experience(self, parsed: ParsedConstraint) -> bool:
        raw = f"{parsed.raw_text or ''} {' '.join(parsed.special_requests or [])}"
        return any(token in raw for token in DUPLICATE_EXPERIENCE_ALLOW_TERMS)

    def _distance_runtime_clarification(
        self,
        payload: dict,
        previous: dict | None,
        current: dict | None,
        next_item: dict | None,
    ) -> dict:
        current_name = str((current or {}).get("name") or self._payload_step(payload).get("title") or "当前节点")
        previous_name = str((previous or {}).get("name") or "上一节点")
        next_name = str((next_item or {}).get("name") or "下一节点")
        if previous and next_item:
            reason = f"{previous_name} 和 {next_name} 距离较近，但中间的 {current_name} 明显偏远，继续生成会让行程来回跑。"
        elif previous:
            reason = f"{previous_name} 到 {current_name} 距离或通勤时间偏高，继续生成会让行程跨商圈移动过多。"
        else:
            reason = "当前主方案整体交通耗时偏高，继续生成会让半天行程被通勤挤占。"
        question = ClarificationQuestion(
            id="q_runtime_distance_repair",
            field="runtime_distance_policy",
            question="当前路线距离偏远，想如何调整？",
            reason=reason,
            options=[
                QuestionOption(value="fewer_nearby_nodes", label="少节点近距离", description="保留近距离高质量节点，减少一个远距离节点。", patch={"runtime_distance_policy": "fewer_nearby_nodes"}, recommended=True),
                QuestionOption(value="allow_this_far_node", label="接受这次跨商圈", description="仅本次允许该远距离节点，不放宽整条计划。", patch={"runtime_distance_policy": "allow_this_far_node"}),
                QuestionOption(value="change_area", label="换资源更密集区域", description="改到更容易串联同类体验的商圈重新生成。", patch={"runtime_distance_policy": "change_area"}),
            ],
        )
        return {
            "type": "distance_backtracking",
            "blocked_step": self._payload_step(payload),
            "reason": question.reason,
            "questions": [question.model_dump(mode="json")],
        }

    def _allows_far_main_chain(self, parsed: ParsedConstraint) -> bool:
        raw = f"{parsed.raw_text or ''} {' '.join(parsed.special_requests or [])}"
        return any(token in raw for token in FAR_ROUTE_ALLOW_TERMS)

    def _experience_duplicate_runtime_clarification(self, payload: dict, family: str) -> dict:
        title = str(self._payload_step(payload).get("title") or payload.get("title") or "当前节点")
        label = "咖啡/茶饮/轻食休憩" if family == "coffee_tea_light" else "同类体验"
        question = ClarificationQuestion(
            id="q_runtime_experience_duplicate",
            field="runtime_experience_policy",
            question=f"这次要保留多个{label}节点吗？",
            reason=f"{title} 与行程中已有节点体验重复，保留多个同类节点会让计划显得重复且路线不够紧凑。",
            options=[
                QuestionOption(value="dedupe_nearby", label="保留一个更顺路的", description="只保留更顺路、更匹配偏好的一个同类节点。", patch={"runtime_experience_policy": "dedupe_nearby"}, recommended=True),
                QuestionOption(value="allow_duplicate", label="保留多个同类", description="本次允许多个相似体验节点。", patch={"runtime_experience_policy": "allow_duplicate"}),
                QuestionOption(value="change_theme", label="换成其他体验", description="把重复节点换成附近不同类型的活动。", patch={"runtime_experience_policy": "change_theme"}),
            ],
        )
        return {
            "type": "experience_duplicate",
            "blocked_step": self._payload_step(payload),
            "reason": question.reason,
            "questions": [question.model_dump(mode="json")],
        }

    def _is_user_safe_seed_quality_error(self, error: str) -> bool:
        return any(
            token in str(error or "")
            for token in (
                "resource quality mismatch",
                "duplicate main resource",
                "duplicate meal slot",
                "non-main-meal resource",
                "required meal slot",
                "unexpected meal slots",
            )
        )

    def _main_seed_quality_runtime_clarification(self, error: str) -> dict:
        question = ClarificationQuestion(
            id="q_runtime_plan_quality",
            field="runtime_plan_quality_policy",
            question="当前候选资源不够稳定，要怎么调整？",
            reason="系统已尝试自动修复路线和资源质量，但当前候选仍无法组成稳定顺路的计划。",
            options=[
                QuestionOption(value="fewer_nearby_nodes", label="减少节点保顺路", description="优先保留高质量近距离节点，减少重复或不稳定节点。", patch={"runtime_plan_quality_policy": "fewer_nearby_nodes"}, recommended=True),
                QuestionOption(value="expand_nearby_area", label="放宽到邻近商圈", description="允许扩到附近商圈寻找更可靠资源。", patch={"runtime_plan_quality_policy": "expand_nearby_area"}),
                QuestionOption(value="change_theme", label="换个体验方向", description="不强求当前主题，改用附近更稳妥的活动类型。", patch={"runtime_plan_quality_policy": "change_theme"}),
            ],
        )
        return {
            "type": "plan_quality",
            "reason": question.reason,
            "questions": [question.model_dump(mode="json")],
        }

    def _assert_main_chain_resource_quality(self, steps: list[dict], parsed: ParsedConstraint) -> None:
        for payload in steps:
            step = self._payload_step(payload)
            step_type = self._normalize_step_type(step.get("type"))
            resource = self._resource_by_step_payload(step)
            if resource and not self._resource_quality_matches_intent(resource, parsed, step_type):
                raise ValueError(f"resource quality mismatch for main chain step: {resource.get('name') or step.get('title')}")

    def _repair_main_chain_resource_quality(self, steps: list[dict], parsed: ParsedConstraint, region: str, district: str) -> list[dict]:
        repaired: list[dict] = []
        excluded = {self._payload_identity(item) for item in steps}
        for payload in steps:
            step = self._payload_step(payload)
            step_type = self._normalize_step_type(step.get("type"))
            resource = self._resource_by_step_payload(step)
            if not resource or self._resource_quality_matches_intent(resource, parsed, step_type):
                repaired.append(payload)
                continue
            replacement = self._replacement_for_quality_mismatch(payload, parsed, region, district, excluded)
            if replacement:
                repaired.append(replacement)
                excluded.add(self._payload_identity(replacement))
                continue
            if self._is_required_main_chain_step(payload, parsed):
                raise RuntimeClarificationRequired(self._resource_quality_runtime_clarification(payload, resource))
        self._assert_main_chain_resource_quality(repaired, parsed)
        return repaired

    def _replacement_for_quality_mismatch(
        self,
        payload: dict,
        parsed: ParsedConstraint,
        region: str,
        district: str,
        excluded: set[str],
    ) -> dict | None:
        step = self._payload_step(payload)
        step_type = self._normalize_step_type(step.get("type"))
        for resource in self._same_type_resources_for_step(step, parsed, region, district):
            identity = self._resource_identity(resource)
            if not identity or identity in excluded:
                continue
            if self._resource_quality_matches_intent(resource, parsed, step_type):
                return self._replacement_payload_from_resource(payload, resource)
        return None

    def _replacement_payload_from_resource(self, original_payload: dict, resource: dict) -> dict:
        replacement = self._resource_to_child_payload(resource, 0)
        original_step = self._payload_step(original_payload)
        replacement_step = self._payload_step(replacement)
        for key in ("summary", "direction_hint", "differentiation"):
            if original_payload.get(key):
                replacement[key] = original_payload.get(key)
        if original_step.get("detail"):
            replacement_step["detail"] = original_step.get("detail")
        original_slot = original_step.get("meal_slot")
        if self._normalize_step_type(original_step.get("type")) == "meal" or original_slot in {"lunch", "dinner"}:
            replacement_step["type"] = "meal"
            replacement_step["meal_slot"] = original_slot if original_slot in {"lunch", "dinner"} else self._infer_meal_slot_from_text(original_payload)
            replacement_step["is_main_meal"] = True
            replacement["step"] = replacement_step
            if replacement_step.get("meal_slot") in {"lunch", "dinner"}:
                replacement = self._assign_default_meal_time(replacement, replacement_step["meal_slot"])
        elif original_step.get("time") and not replacement_step.get("time"):
            replacement_step["time"] = original_step.get("time")
            replacement["step"] = replacement_step
        return replacement

    def _is_required_main_chain_step(self, payload: dict, parsed: ParsedConstraint) -> bool:
        if self._step_meal_slot(payload) in self._required_meal_slots(parsed):
            return True
        terms = self._explicit_activity_terms(parsed)
        if terms and any(self._payload_matches_terms(payload, (term,)) for term in terms):
            return True
        anchor = str(getattr(parsed, "destination_anchor", "") or "").strip()
        return bool(anchor and self._payload_matches_terms(payload, (anchor,)))

    def _resource_quality_runtime_clarification(self, payload: dict, resource: dict | None) -> dict:
        name = str((resource or {}).get("name") or self._payload_step(payload).get("title") or "当前节点")
        question = ClarificationQuestion(
            id="q_runtime_resource_quality",
            field="activity_preferences",
            question="当前资源与偏好不匹配，要怎么放宽？",
            reason=f"{name} 与这次偏好不够匹配，继续生成会让计划偏离预期。",
            options=[
                QuestionOption(value="nearby_related", label="找相近体验", description="保留当前氛围，换成附近更可靠的同类资源。", patch={"special_requests": ["允许相近体验"]}, recommended=True),
                QuestionOption(value="change_theme", label="换个主题", description="不强求当前体验方向，重新选择更稳妥的活动类型。", patch={"activity_preferences": ["轻松逛吃"], "special_requests": ["主题可调整"]}),
                QuestionOption(value="expand_area", label="扩大区域", description="允许跨到资源更密集的相邻商圈寻找匹配地点。", patch={"location": "全城", "special_requests": ["可扩大区域"]}),
            ],
        )
        return {
            "type": "resource_quality",
            "blocked_step": self._payload_step(payload),
            "reason": question.reason,
            "questions": [question.model_dump(mode="json")],
        }

    def _resource_quality_matches_intent(self, resource: dict, parsed: ParsedConstraint, step_type: str) -> bool:
        intent_text = " ".join([parsed.raw_text or "", *parsed.activity_preferences, *parsed.special_requests]).lower()
        resource_text = " ".join(
            str(value or "")
            for value in [
                resource.get("name"),
                resource.get("category"),
                resource.get("sub_category"),
                resource.get("category_v2"),
                resource.get("cuisine"),
                resource.get("sub_cuisine"),
                " ".join(resource.get("tags") or []),
            ]
        ).lower()
        explicit_terms: set[str] = set()
        matches_non_coffee_explicit_activity = False
        if step_type in {"restaurant", "meal"}:
            explicit_diets = self._explicit_diet_terms(parsed)
            should_enforce_diet = step_type == "meal" or self._is_full_meal_restaurant(resource, explicit_diets)
            if should_enforce_diet and self._diet_term_aliases(tuple(explicit_diets)) and not self._resource_matches_diet_terms(resource, explicit_diets):
                return False
        if step_type == "activity":
            explicit_terms = set(self._explicit_activity_terms(parsed))
            matches_non_coffee_explicit_activity = any(
                term not in {"咖啡", "轻食"} and self._resource_matches_terms(resource, [term])
                for term in explicit_terms
            )
            if explicit_terms and not any(self._resource_matches_terms(resource, [term]) for term in explicit_terms):
                return False
        deny_terms = (
            "电视",
            "家电",
            "水站",
            "酒店",
            "旅游",
            "烟酒",
            "摩托",
            "快印",
            "公话",
            "矿泉",
            "医疗保健",
            *SPURIOUS_ACTIVITY_RESOURCE_TERMS,
        )
        if any(term in resource_text for term in deny_terms):
            if any(term in intent_text for term in ("书店", "阅读", "咖啡", "安静")):
                return False
        if step_type == "activity" and any(term in resource_text for term in SPURIOUS_ACTIVITY_RESOURCE_TERMS):
            return False
        explicit_coffee_place = any(term in intent_text for term in ("咖啡馆", "咖啡店", "咖啡厅"))
        if explicit_coffee_place and not matches_non_coffee_explicit_activity:
            if step_type in {"activity", "restaurant"}:
                signals = sum(1 for term in ("咖啡", "coffee", "cafe") if term in resource_text)
                return signals >= 1
        if "书店" in intent_text or "阅读" in intent_text:
            if step_type == "activity":
                signals = sum(1 for term in ("书店", "阅读", "图书", "书房", "书屋") if term in resource_text)
                return signals >= 1
        return True

    def _resource_route_duration_min(
        self,
        origin: dict | None,
        destination: dict | None,
        parsed: ParsedConstraint,
        region: str,
        district: str,
    ) -> int | None:
        if not origin or not destination:
            return None
        try:
            route = self._cached_transport_estimate(
                origin,
                destination,
                region,
                district,
                parsed.start_time or "14:00",
                parsed.weather_context or self._planner_weather_context(region, district, parsed),
            )
        except Exception:
            return None
        option = self._recommended_transport_option(route)
        if not option:
            return None
        try:
            return int(option.duration_minutes)
        except (TypeError, ValueError):
            return None

    def _payload_step(self, payload: dict) -> dict:
        return payload.get("step") if isinstance(payload.get("step"), dict) else payload

    def _resource_identity(self, resource: dict | None) -> str:
        if not resource:
            return ""
        return str(resource.get("poi_id") or resource.get("restaurant_id") or resource.get("name") or "").strip().lower()

    def _dedupe_resource_list(self, resources: list[dict]) -> list[dict]:
        seen: set[str] = set()
        unique: list[dict] = []
        for resource in resources:
            identity = self._resource_identity(resource)
            if not identity or identity in seen:
                continue
            seen.add(identity)
            unique.append(resource)
        return unique

    def _external_restaurant_candidates(
        self,
        parsed: ParsedConstraint,
        region: str,
        district: str,
        explicit_terms: list[str],
    ) -> list[dict]:
        search_external = getattr(self.tools, "search_external_restaurants", None)
        if not callable(search_external):
            return []
        resources: list[dict] = []
        for term in explicit_terms[:1]:
            resources.extend(
                search_external(
                    keywords=term,
                    region=region,
                    district=district,
                    diet_terms=[term],
                )
            )
        return self._dedupe_resource_list(resources)

    def _enforce_main_chain_scope(self, steps: list[dict], parsed: ParsedConstraint, region: str, district: str) -> list[dict]:
        if district in {"", "all", None} or parsed.field_sources.get("location") != "form":
            return steps
        scoped = []
        for item in steps:
            step = item.get("step") if isinstance(item.get("step"), dict) else item
            resource = self._resource_by_step_payload(step)
            if not resource or resource.get("district") == district:
                scoped.append(item)
        if any(self._payload_step_type(item) == "activity" for item in scoped):
            return scoped
        weather_context = parsed.weather_context or self._planner_weather_context(region, district, parsed)
        local_pois = self.tools.search_pois(
            region=region,
            district=district,
            suitable_for=parsed.scene_type,
            activity_preferences=parsed.activity_preferences,
            budget_level=parsed.budget_level,
            max_distance_km=parsed.max_distance_km,
            start_time=parsed.start_time,
            weather_context=weather_context,
        )
        if local_pois:
            scoped.insert(0, self._resource_to_child_payload(local_pois[0], 0))
        return scoped

    def _drop_unresolved_optional_steps(self, steps: list[dict], parsed: ParsedConstraint) -> list[dict]:
        required_terms = tuple(self._explicit_activity_terms(parsed))
        destination_anchor = str(getattr(parsed, "destination_anchor", "") or "").strip()
        cleaned: list[dict] = []
        for item in steps:
            step = item.get("step") if isinstance(item.get("step"), dict) else item
            step_type = self._normalize_step_type(step.get("type"))
            if step_type not in {"activity", "restaurant", "meal"}:
                cleaned.append(item)
                continue
            if self._resource_by_step_payload(step):
                cleaned.append(item)
                continue
            if step.get("poi_id") or step.get("restaurant_id"):
                cleaned.append(item)
                continue
            if self._step_meal_slot(item) in self._required_meal_slots(parsed):
                cleaned.append(item)
                continue
            if required_terms and self._payload_matches_terms(item, required_terms):
                cleaned.append(item)
                continue
            if destination_anchor and self._payload_matches_terms(item, (destination_anchor,)):
                cleaned.append(item)
        return cleaned

    def _limit_main_chain_seed(self, steps: list[dict], parsed: ParsedConstraint) -> list[dict]:
        max_steps = min(5, max(1, self._max_tree_depth(parsed)))
        required_indices = self._required_main_chain_indices(steps, parsed)
        max_steps = min(5, max(max_steps, len(required_indices)))
        if len(steps) <= max_steps:
            return steps
        selected = set(required_indices)
        for index in range(len(steps)):
            if len(selected) >= max_steps:
                break
            selected.add(index)
        return [steps[index] for index in range(len(steps)) if index in selected]

    def _required_main_chain_indices(self, steps: list[dict], parsed: ParsedConstraint) -> set[int]:
        required: set[int] = set()
        terms = self._explicit_activity_terms(parsed)
        for term in terms:
            index = next((idx for idx, item in enumerate(steps) if self._payload_matches_terms(item, (term,))), None)
            if index is not None:
                required.add(index)
        anchor = str(getattr(parsed, "destination_anchor", "") or "").strip()
        if anchor:
            index = next((idx for idx, item in enumerate(steps) if self._payload_matches_terms(item, (anchor,))), None)
            if index is not None:
                required.add(index)
        for slot in self._required_meal_slots(parsed):
            index = next((idx for idx, item in enumerate(steps) if self._step_meal_slot(item) == slot), None)
            if index is not None:
                required.add(index)
        return required

    def _ensure_explicit_activity_step(self, steps: list[dict], parsed: ParsedConstraint, region: str, district: str) -> list[dict]:
        terms = self._explicit_activity_terms(parsed)
        if not terms:
            return steps
        missing_terms = [
            term
            for term in terms
            if not any(self._payload_matches_terms(step, (term,)) for step in steps)
        ]
        if not missing_terms:
            return steps
        repaired = list(steps)
        candidates = self.planner.explicit_activity_candidates(parsed, region=region, district=district)
        used = {self._payload_identity(item) for item in repaired}
        for term in missing_terms:
            matched = [
                item
                for item in candidates
                if self._resource_identity(item) not in used and self._resource_matches_terms(item, [term])
            ]
            if not matched and term in {"咖啡", "轻食"}:
                restaurants = self.tools.search_restaurants(
                    region=region,
                    district=district,
                    party_size=parsed.party_size or 1,
                    diet_preferences=[term],
                    child_friendly_required=False,
                    budget_level=parsed.budget_level,
                    max_distance_km=parsed.max_distance_km,
                    start_time=parsed.start_time,
                    scene_type=parsed.scene_type,
                    weather_context=parsed.weather_context or self._planner_weather_context(region, district, parsed),
                )
                matched = [
                    item
                    for item in restaurants
                    if self._resource_identity(item) not in used and self._resource_matches_terms(item, [term])
                ]
            if not matched:
                raise ValueError("no executable explicit activity resource found")
            payload = self._resource_to_child_payload(matched[0], len(repaired))
            identity = self._payload_identity(payload)
            if identity:
                used.add(identity)
            insert_at = self._explicit_activity_insert_index(repaired, parsed, term)
            repaired = [*repaired[:insert_at], payload, *repaired[insert_at:]]
        return repaired

    def _explicit_activity_insert_index(self, steps: list[dict], parsed: ParsedConstraint, term: str) -> int:
        first_meal_index = next((idx for idx, item in enumerate(steps) if self._payload_step_type(item) == "meal"), None)
        if first_meal_index is None:
            return 0
        raw_text = str(parsed.raw_text or "")
        if term in {"购物", "咖啡"} and any(token in raw_text for token in ("晚餐后", "晚饭后", "饭后", "吃完饭", "再找", "再去")):
            return first_meal_index + 1
        if term == "购物":
            return first_meal_index + 1
        return first_meal_index if first_meal_index == 0 else 0

    def _explicit_activity_terms(self, parsed: ParsedConstraint) -> list[str]:
        if (parsed.field_sources or {}).get("activity_preferences") not in {"raw_text", "form"}:
            return []
        terms = [term for term in parsed.activity_preferences if str(term).strip()]
        concrete_terms = {"桌游", "密室", "剧本杀", "游戏", "KTV", "台球", "保龄球", "手作", "电玩城"}
        if "互动体验" in terms and any(term in concrete_terms for term in terms):
            terms = [term for term in terms if term != "互动体验"]
        return terms

    def _explicit_diet_terms(self, parsed: ParsedConstraint | None) -> list[str]:
        if not parsed:
            return []
        if (parsed.field_sources or {}).get("diet_preferences") not in {"raw_text", "form"}:
            return []
        return [term for term in parsed.diet_preferences if str(term).strip()]

    def _diet_term_aliases(self, terms: list[str] | tuple[str, ...]) -> tuple[str, ...]:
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

    def _activity_term_aliases(self, terms: list[str] | tuple[str, ...]) -> tuple[str, ...]:
        aliases = {
            "购物": ("购物", "逛街", "逛", "商场", "步行街", "商业街", "shopping", "mall"),
            "citywalk": ("citywalk", "城市漫步", "城市感", "街区感", "老城", "街巷", "步行街", "商业街"),
            "历史": ("历史", "历史感", "历史建筑", "老建筑", "文化", "岭南", "岭南文化", "博物馆", "古村", "宗祠"),
            "桌游": ("桌游", "桌游馆", "board game", "boardgame", "主机", "主机游戏", "棋牌"),
            "KTV": ("KTV", "ktv", "K歌", "唱歌", "唱K", "量贩式KTV"),
            "台球": ("台球", "桌球", "billiards", "pool hall"),
            "保龄球": ("保龄球", "bowling"),
            "手作": ("手作", "手工", "陶艺", "DIY", "diy"),
            "电玩城": ("电玩城", "街机", "电玩", "电子游戏"),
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

    def _resource_matches_terms(self, resource: dict, terms: list[str]) -> bool:
        text = " ".join(
            str(part or "")
            for part in [
                resource.get("name"),
                resource.get("category"),
                resource.get("sub_category"),
                *(resource.get("tags") or []),
            ]
        )
        return any(term in text for term in self._activity_term_aliases(terms))

    def _resource_matches_diet_terms(self, resource: dict, terms: list[str] | tuple[str, ...]) -> bool:
        aliases = self._diet_term_aliases(tuple(terms))
        if not aliases:
            return False
        text = " ".join(
            str(part or "")
            for part in [
                resource.get("name"),
                resource.get("category"),
                resource.get("sub_category"),
                resource.get("category_v1"),
                resource.get("category_v2"),
                resource.get("cuisine"),
                resource.get("sub_cuisine"),
                *(resource.get("tags") or []),
                *(resource.get("dietary_options") or []),
                *(resource.get("recent_positive_tags") or []),
                *(resource.get("dp_review_keywords") or []),
            ]
        ).lower()
        return any(alias.lower() in text for alias in aliases)

    def _resource_matches_all_terms(self, resource: dict, terms: list[str]) -> bool:
        text = " ".join(
            str(part or "")
            for part in [
                resource.get("name"),
                resource.get("category"),
                resource.get("sub_category"),
                *(resource.get("tags") or []),
            ]
        )
        return all(any(alias in text for alias in self._activity_term_aliases([term])) for term in terms)

    def _resource_matches_explicit_terms(self, resource: dict, terms: list[str]) -> bool:
        for specific_term in ("桌游", "密室", "剧本杀", "游戏"):
            if specific_term in terms:
                return self._resource_matches_terms(resource, [specific_term])
        if {"citywalk", "历史"}.issubset(set(terms)):
            return self._resource_matches_all_terms(resource, terms)
        return self._resource_matches_terms(resource, terms)

    def _is_external_non_bookable_resource(self, resource: dict, step_type: str) -> bool:
        return (
            step_type in {"activity", "restaurant", "meal"}
            and str(resource.get("source") or resource.get("resource_source") or "") in {"amap_place_text_v1", "amap_around_v1"}
            and bool(resource.get("open_time"))
            and resource.get("confirmable") is False
        )

    def _ensure_destination_anchor_step(self, steps: list[dict], parsed: ParsedConstraint, region: str, district: str) -> list[dict]:
        anchor = str(getattr(parsed, "destination_anchor", "") or "").strip()
        if not anchor:
            return steps
        if any(self._payload_matches_terms(step, (anchor,)) for step in steps):
            return steps
        payload = self._destination_anchor_payload(anchor, parsed, region, district)
        if not payload:
            return steps
        first_meal_index = next((idx for idx, item in enumerate(steps) if self._payload_step_type(item) == "meal"), None)
        insert_at = first_meal_index if first_meal_index == 0 else 0
        return [*steps[:insert_at], payload, *steps[insert_at:]]

    def _destination_anchor_payload(self, anchor: str, parsed: ParsedConstraint, region: str, district: str) -> dict | None:
        try:
            resolved = self.tools.resolve_location_anchor(region=region, district=district, query=anchor)
        except Exception:
            resolved = {}
        resource = (resolved or {}).get("resource") or {}
        if not resource:
            return None
        kind = (resolved or {}).get("resource_kind")
        title = str(resource.get("name") or anchor)
        if kind == "restaurant":
            step_type = "meal" if self._preferred_anchor_meal_slot(parsed) else "restaurant"
            meal_slot = self._preferred_anchor_meal_slot(parsed)
            resource_ids = {"restaurant_id": resource.get("restaurant_id")}
        else:
            step_type = "activity"
            meal_slot = None
            resource_ids = {"poi_id": resource.get("poi_id")}
        return {
            "title": title,
            "summary": f"围绕用户指定目的地“{anchor}”安排主链节点。",
            "direction_hint": "目的地锚点",
            "differentiation": "优先满足当前自定义目的地",
            "step": {
                "time": "",
                "type": step_type,
                "title": title,
                "detail": str(resource.get("address") or resource.get("business_area") or f"匹配用户指定目的地“{anchor}”。"),
                **resource_ids,
                "meal_slot": meal_slot,
                "is_main_meal": meal_slot in {"lunch", "dinner"},
                "estimated_cost": int(resource.get("price_per_person") or resource.get("avg_price_yuan") or 0),
            },
        }

    def _preferred_anchor_meal_slot(self, parsed: ParsedConstraint) -> str | None:
        requested = [slot for slot in (parsed.requested_meal_slots or []) if slot in {"lunch", "dinner"}]
        return requested[0] if requested else None

    def _repair_couple_dinner_flow(self, steps: list[dict], parsed: ParsedConstraint) -> list[dict]:
        text = str(parsed.raw_text or "")
        wants_dinner_first = any(token in text for token in ("吃完饭", "晚餐后", "饭后", "dinner"))
        if not wants_dinner_first:
            return steps
        restaurant_index = next((idx for idx, item in enumerate(steps) if self._payload_step_type(item) in {"restaurant", "meal"}), None)
        after_dinner_index = next(
            (
                idx
                for idx, item in enumerate(steps)
                if idx != restaurant_index and self._payload_matches_terms(item, ("逛", "步行", "散步", "商场", "shopping", "walk"))
            ),
            None,
        )
        if restaurant_index is not None and after_dinner_index is not None and restaurant_index > after_dinner_index:
            reordered = list(steps)
            restaurant = reordered.pop(restaurant_index)
            reordered.insert(after_dinner_index, restaurant)
            return reordered
        return steps

    def _normalize_main_chain_payload(self, payload: dict) -> dict:
        step = payload.get("step") if isinstance(payload.get("step"), dict) else payload
        meal_slot = step.get("meal_slot") if step.get("meal_slot") in {"lunch", "dinner"} else None
        return {
            **payload,
            "step": {
                **step,
                "type": self._normalize_step_type(step.get("type")),
                "meal_slot": meal_slot,
                "is_main_meal": bool(step.get("is_main_meal")),
            },
        }

    def _repair_main_chain_meals(self, steps: list[dict], parsed: ParsedConstraint, region: str, district: str) -> list[dict]:
        cleaned = [self._coerce_meal_payload(step) for step in steps]
        excluded = set(parsed.excluded_meal_slots or [])
        if excluded:
            cleaned = [step for step in cleaned if self._step_meal_slot(step) not in excluded]
        for slot in self._required_meal_slots(parsed):
            cleaned = self._ensure_single_meal_slot(cleaned, slot, parsed, region, district)
        cleaned = self._drop_unrequested_or_out_of_window_meals(cleaned, parsed)
        cleaned = self._order_generic_dinner_after_activity(cleaned, parsed)
        cleaned = [self._normalize_meal_identity(step) for step in cleaned]
        cleaned = self._dedupe_meal_restaurants(cleaned, parsed, region, district)
        return cleaned

    def _coerce_meal_payload(self, payload: dict) -> dict:
        payload = self._normalize_main_chain_payload(payload)
        step = payload["step"]
        if step.get("type") == "meal":
            step["meal_slot"] = step.get("meal_slot") or self._infer_meal_slot_from_text(payload)
            step["is_main_meal"] = step.get("meal_slot") in {"lunch", "dinner"}
            return payload
        if step.get("type") != "restaurant" or self._is_non_main_meal_text(payload):
            return payload
        slot = step.get("meal_slot") or self._infer_meal_slot_from_text(payload)
        if slot in {"lunch", "dinner"}:
            step["type"] = "meal"
            step["meal_slot"] = slot
            step["is_main_meal"] = True
        return payload

    def _required_meal_slots(self, parsed: ParsedConstraint) -> list[str]:
        required: list[str] = []
        excluded = set(parsed.excluded_meal_slots or [])
        for slot in ("lunch", "dinner"):
            if slot in excluded:
                continue
            if slot in (parsed.requested_meal_slots or []) or self._plan_covers_meal_slot(parsed, slot):
                required.append(slot)
        return required

    def _drop_unrequested_or_out_of_window_meals(self, steps: list[dict], parsed: ParsedConstraint) -> list[dict]:
        required = set(self._required_meal_slots(parsed))
        cleaned: list[dict] = []
        for item in steps:
            slot = self._step_meal_slot(item)
            if not slot or slot in required:
                cleaned.append(item)
        return cleaned

    def _order_generic_dinner_after_activity(self, steps: list[dict], parsed: ParsedConstraint) -> list[dict]:
        text = str(parsed.raw_text or "")
        if any(token in text for token in ("先吃", "吃饭以后", "吃完饭", "晚餐后", "晚饭后", "饭后", "dinner first", "after dinner", "after meal")):
            return steps
        dinner_index = next((index for index, item in enumerate(steps) if self._step_meal_slot(item) == "dinner"), None)
        if dinner_index is None:
            return steps
        first_activity_index = next(
            (index for index, item in enumerate(steps) if self._payload_step_type(item) == "activity"),
            None,
        )
        if first_activity_index is None or first_activity_index < dinner_index:
            return steps
        reordered = list(steps)
        dinner = reordered.pop(dinner_index)
        insert_at = max(1, next((index for index, item in enumerate(reordered) if self._payload_step_type(item) != "activity"), len(reordered)))
        reordered.insert(insert_at, dinner)
        return reordered

    def _ensure_single_meal_slot(
        self,
        steps: list[dict],
        slot: str,
        parsed: ParsedConstraint,
        region: str,
        district: str,
    ) -> list[dict]:
        matching = [index for index, item in enumerate(steps) if self._step_meal_slot(item) == slot]
        invalid_matching = [
            index
            for index in matching
            if self._is_invalid_main_meal_payload(steps[index], parsed)
            or self._is_unresolved_main_meal_payload(steps[index], region, district)
        ]
        if invalid_matching:
            steps = [item for index, item in enumerate(steps) if index not in set(invalid_matching)]
            matching = [index for index, item in enumerate(steps) if self._step_meal_slot(item) == slot]
        if len(matching) > 1:
            keep = matching[0]
            steps = [item for index, item in enumerate(steps) if index == keep or index not in matching]
            matching = [keep]
        if not matching:
            restaurant_index = self._unslotted_restaurant_index(steps)
            if restaurant_index is not None:
                steps[restaurant_index] = self._assign_default_meal_time(steps[restaurant_index], slot)
            else:
                steps = self._insert_missing_meal_step(steps, slot, parsed, region, district)
            matching = [index for index, item in enumerate(steps) if self._step_meal_slot(item) == slot]
        if matching:
            steps[matching[0]] = self._assign_default_meal_time(steps[matching[0]], slot)
        return steps

    def _is_invalid_main_meal_payload(self, payload: dict, parsed: ParsedConstraint | None = None) -> bool:
        step = payload.get("step") if isinstance(payload.get("step"), dict) else payload
        if self._normalize_step_type(step.get("type")) != "meal":
            return False
        explicit_diets = self._explicit_diet_terms(parsed) if parsed else []
        if self._is_non_main_meal_text(payload) and not self._payload_matches_diet_terms(payload, explicit_diets):
            return True
        resource = self._resource_by_step_payload(step)
        return bool(resource and not self._is_full_meal_restaurant(resource, explicit_diets))

    def _is_unresolved_main_meal_payload(self, payload: dict, region: str, district: str) -> bool:
        step = payload.get("step") if isinstance(payload.get("step"), dict) else payload
        if self._normalize_step_type(step.get("type")) != "meal":
            return False
        if self._resource_by_step_payload(step):
            return False
        if step.get("restaurant_id"):
            return True
        title = step.get("title") or payload.get("title")
        return self._resource_by_title(title, step_type="meal", region=region, district=district) is None

    def _unslotted_restaurant_index(self, steps: list[dict]) -> int | None:
        for index, item in enumerate(steps):
            step = item.get("step") if isinstance(item.get("step"), dict) else item
            step_type = self._normalize_step_type(step.get("type"))
            if step_type not in {"restaurant", "meal"}:
                continue
            if self._step_meal_slot(item) in {"lunch", "dinner"}:
                continue
            if self._is_non_main_meal_text(item):
                continue
            if step.get("restaurant_id") or step_type == "restaurant":
                return index
        return None

    def _insert_missing_meal_step(
        self,
        steps: list[dict],
        slot: str,
        parsed: ParsedConstraint,
        region: str,
        district: str,
    ) -> list[dict]:
        restaurant = self._first_restaurant_candidate(slot, parsed, region, district)
        title = restaurant.get("name") or ("午餐安排" if slot == "lunch" else "晚餐安排")
        detail = self._meal_insert_detail(slot, parsed)
        payload = {
            "title": title,
            "summary": detail,
            "direction_hint": "正餐安排",
            "differentiation": "补充用餐安排",
            "step": {
                "time": "",
                "type": "meal",
                "title": title,
                "detail": detail,
                "restaurant_id": restaurant.get("restaurant_id"),
                "estimated_cost": int(restaurant.get("avg_price") or restaurant.get("price_per_person") or 0),
                "meal_slot": slot,
                "is_main_meal": True,
            },
        }
        insert_at = self._meal_insertion_index(steps, slot)
        return [*steps[:insert_at], payload, *steps[insert_at:]]

    def _first_restaurant_candidate(
        self,
        slot: str,
        parsed: ParsedConstraint,
        region: str,
        district: str,
        exclude_resource_ids: set[str] | None = None,
    ) -> dict:
        exclude_resource_ids = exclude_resource_ids or set()

        def search(*, child_friendly_required: bool, max_distance_km) -> list[dict]:
            return self.tools.search_restaurants(
                region=region,
                district=district,
                party_size=parsed.party_size or 1,
                diet_preferences=parsed.diet_preferences,
                child_friendly_required=child_friendly_required,
                budget_level=parsed.budget_level,
                max_distance_km=max_distance_km,
                exclude_ids=exclude_resource_ids,
                start_time="12:00" if slot == "lunch" else "18:00",
                scene_type=parsed.scene_type,
                weather_context=parsed.weather_context or self._planner_weather_context(region, district, parsed),
            )

        restaurants = search(child_friendly_required=parsed.scene_type == "family", max_distance_km=parsed.max_distance_km)
        if not restaurants and parsed.scene_type == "family":
            restaurants = search(child_friendly_required=False, max_distance_km=parsed.max_distance_km)
        if not restaurants and parsed.max_distance_km is not None:
            restaurants = search(child_friendly_required=False, max_distance_km=None)
        restaurants = [
            item
            for item in restaurants
            if str(item.get("restaurant_id") or "") not in exclude_resource_ids
            and self._is_full_meal_restaurant(item, self._explicit_diet_terms(parsed))
        ]
        explicit_diet_terms = self._explicit_diet_terms(parsed)
        explicit_matches = [item for item in restaurants if self._resource_matches_diet_terms(item, explicit_diet_terms)]
        if explicit_matches:
            restaurants = explicit_matches
        elif explicit_diet_terms:
            external_matches = [
                item
                for item in self._external_restaurant_candidates(parsed, region, district, explicit_diet_terms)
                if str(item.get("restaurant_id") or "") not in exclude_resource_ids
                and self._is_full_meal_restaurant(item, explicit_diet_terms)
                and self._resource_matches_diet_terms(item, explicit_diet_terms)
            ]
            if external_matches:
                restaurants = external_matches
            else:
                restaurants = []
        return restaurants[0] if restaurants else {}

    def _dedupe_meal_restaurants(
        self,
        steps: list[dict],
        parsed: ParsedConstraint,
        region: str,
        district: str,
    ) -> list[dict]:
        seen: set[str] = set()
        repaired = list(steps)
        for index, payload in enumerate(repaired):
            step = payload.get("step") if isinstance(payload.get("step"), dict) else payload
            if self._normalize_step_type(step.get("type")) != "meal":
                continue
            restaurant_id = str(step.get("restaurant_id") or "").strip()
            if not restaurant_id:
                continue
            if restaurant_id not in seen:
                seen.add(restaurant_id)
                continue
            slot = step.get("meal_slot") if step.get("meal_slot") in {"lunch", "dinner"} else "dinner"
            replacement = self._first_restaurant_candidate(slot, parsed, region, district, exclude_resource_ids=seen)
            replacement_id = str(replacement.get("restaurant_id") or "").strip()
            if not replacement_id:
                continue
            seen.add(replacement_id)
            repaired[index] = self._assign_default_meal_time(
                {
                    **payload,
                    "title": replacement.get("name") or payload.get("title") or step.get("title"),
                    "summary": replacement.get("agent_evidence", {}).get("reason") or payload.get("summary") or step.get("detail"),
                    "step": {
                        **step,
                        "title": replacement.get("name") or step.get("title"),
                        "detail": replacement.get("agent_evidence", {}).get("reason") or step.get("detail") or payload.get("summary") or "",
                        "restaurant_id": replacement_id,
                        "estimated_cost": int(replacement.get("avg_price") or replacement.get("price_per_person") or step.get("estimated_cost") or 0),
                    },
                },
                slot,
            )
        return repaired

    def _meal_insertion_index(self, steps: list[dict], slot: str) -> int:
        if slot == "lunch":
            return 0
        for index, item in enumerate(steps):
            if self._payload_matches_terms(item, ("购物", "shopping", "walk", "stroll", "mall")):
                return index
        return len(steps)

    def _assign_default_meal_time(self, payload: dict, slot: str) -> dict:
        step = payload.get("step") if isinstance(payload.get("step"), dict) else payload
        current_start = self._normalize_clock(step.get("time"))
        if slot == "lunch":
            start = current_start if "11:30" <= current_start <= "13:30" else "12:00"
        else:
            start = current_start if "17:30" <= current_start <= "19:30" else "18:00"
        step["time"] = self._time_range(start, self._default_step_duration("meal"))
        step["type"] = "meal"
        step["meal_slot"] = slot
        step["is_main_meal"] = True
        payload["step"] = step
        return self._normalize_meal_identity(payload)

    def _normalize_meal_identity(self, payload: dict) -> dict:
        step = payload.get("step") if isinstance(payload.get("step"), dict) else payload
        slot = step.get("meal_slot")
        if self._normalize_step_type(step.get("type")) != "meal" or slot not in {"lunch", "dinner"}:
            return payload
        label = "午餐" if slot == "lunch" else "晚餐"
        title = str(step.get("title") or payload.get("title") or "").strip()
        detail = str(step.get("detail") or payload.get("summary") or "").strip()
        if label not in title:
            step["title"] = f"{title}{label}" if title else label
        if label not in str(payload.get("title") or "").strip():
            payload["title"] = step["title"]
        payload["summary"] = payload.get("summary") or detail
        payload["direction_hint"] = f"{label}节点"
        return payload

    def _step_meal_slot(self, payload: dict) -> str | None:
        step = payload.get("step") if isinstance(payload.get("step"), dict) else payload
        if self._normalize_step_type(step.get("type")) != "meal":
            return None
        return step.get("meal_slot") or self._infer_meal_slot_from_text(payload)

    def _existing_main_meal_slots(self, tree: PlanTree) -> set[str]:
        slots: set[str] = set()
        for node_id in tree.main_node_ids:
            node = tree.nodes.get(node_id)
            if not node or not node.step:
                continue
            if node.step.type == "meal" and node.step.meal_slot in {"lunch", "dinner"}:
                slots.add(node.step.meal_slot)
        return slots

    def _filter_alternative_payloads_for_parent(self, parent: TreeNode, payloads: list[dict], parsed: ParsedConstraint) -> list[dict]:
        if not parent.step or parent.step.type != "meal" or parent.step.meal_slot not in {"lunch", "dinner"}:
            filtered = []
            for item in payloads:
                if not isinstance(item, dict):
                    continue
                step = item.get("step") if isinstance(item.get("step"), dict) else {}
                if self._normalize_step_type(step.get("type")) == "meal" or bool(step.get("is_main_meal")):
                    continue
                filtered.append(item)
            return filtered
        slot = parent.step.meal_slot
        if not payloads:
            return []
        normalized = [self._normalize_main_chain_payload(item) for item in payloads if isinstance(item, dict)]
        same_slot = []
        for item in normalized:
            coerced = self._coerce_meal_payload(item)
            if self._step_meal_slot(coerced) == slot:
                same_slot.append(self._assign_default_meal_time(coerced, slot))
        if not same_slot:
            return []
        return same_slot

    def _meal_alternative_payloads(self, slot: str, parsed: ParsedConstraint) -> list[dict]:
        cuisine_hint = parsed.diet_preferences[0] if parsed.diet_preferences else ""
        label = "午餐" if slot == "lunch" else "晚餐"
        return [
            {
                "title": f"{label}备选{i + 1}",
                "summary": f"{label}正餐备选方案{i + 1}",
                "direction_hint": f"{label}节点",
                "differentiation": f"{label}正餐替换",
                "step": {
                    "time": "",
                    "type": "meal",
                    "title": f"{label}备选{i + 1}",
                    "detail": f"{label}正餐备选{i + 1}{('，偏向' + cuisine_hint) if cuisine_hint else ''}",
                    "meal_slot": slot,
                    "is_main_meal": True,
                    "estimated_cost": 0,
                },
            }
            for i in range(3)
        ]

    def _infer_meal_slot_from_text(self, payload: dict) -> str | None:
        step = payload.get("step") if isinstance(payload.get("step"), dict) else payload
        text = " ".join(str(step.get(key) or payload.get(key) or "") for key in ("title", "detail", "summary")).lower()
        if any(token in text for token in ("午餐", "午饭", "lunch")):
            return "lunch"
        if any(token in text for token in ("晚餐", "晚饭", "dinner", "supper")):
            return "dinner"
        return None

    def _is_non_main_meal_text(self, payload: dict) -> bool:
        step = payload.get("step") if isinstance(payload.get("step"), dict) else payload
        text = " ".join(str(step.get(key) or payload.get(key) or "") for key in ("title", "detail", "summary")).lower()
        return any(token in text for token in ("咖啡", "coffee", "cafe", "小吃", "甜品", "酒吧", "bar", "下午茶", "夜宵", "茶饮", "奶茶", "饮品", "轻食", "简餐"))

    def _plan_covers_meal_slot(self, parsed: ParsedConstraint, slot: str) -> bool:
        start = self._clock_to_minutes(parsed.start_time)
        total = self._target_plan_minutes(parsed)
        if start is None or total <= 0:
            return False
        end = start + total
        slot_start, slot_end = (690, 810) if slot == "lunch" else (1050, 1170)
        return max(start, slot_start) <= min(end, slot_end)

    def _payload_step_type(self, payload: dict) -> str:
        step = payload.get("step") if isinstance(payload.get("step"), dict) else payload
        return self._normalize_step_type(step.get("type"))

    def _payload_matches_terms(self, payload: dict, terms: tuple[str, ...]) -> bool:
        step = payload.get("step") if isinstance(payload.get("step"), dict) else payload
        text = " ".join(str(step.get(key) or payload.get(key) or "") for key in ("title", "detail", "summary"))
        expanded_terms = self._activity_term_aliases(terms)
        if any(term in text for term in expanded_terms):
            return True
        resource = self._resource_by_step_payload(step)
        return bool(resource and self._resource_matches_terms(resource, list(expanded_terms)))

    def _payload_matches_diet_terms(self, payload: dict, terms: list[str] | tuple[str, ...]) -> bool:
        if not terms:
            return False
        step = payload.get("step") if isinstance(payload.get("step"), dict) else payload
        text = " ".join(str(step.get(key) or payload.get(key) or "") for key in ("title", "detail", "summary")).lower()
        aliases = self._diet_term_aliases(tuple(terms))
        if aliases and any(alias.lower() in text for alias in aliases):
            return True
        resource = self._resource_by_step_payload(step)
        return bool(resource and self._resource_matches_diet_terms(resource, terms))

    def _payload_matches_all_terms(self, payload: dict, terms: list[str]) -> bool:
        step = payload.get("step") if isinstance(payload.get("step"), dict) else payload
        text = " ".join(str(step.get(key) or payload.get(key) or "") for key in ("title", "detail", "summary"))
        if all(any(alias in text for alias in self._activity_term_aliases([term])) for term in terms):
            return True
        resource = self._resource_by_step_payload(step)
        return bool(resource and self._resource_matches_all_terms(resource, terms))

    def _payload_matches_explicit_terms(self, payload: dict, terms: list[str]) -> bool:
        for specific_term in ("桌游", "密室", "剧本杀", "游戏"):
            if specific_term in terms:
                return self._payload_matches_terms(payload, (specific_term,))
        if {"citywalk", "历史"}.issubset(set(terms)):
            return self._payload_matches_all_terms(payload, terms)
        return self._payload_matches_terms(payload, tuple(terms))

    def _next_main_payloads(
        self,
        index: int,
        parent: TreeNode,
        parsed: ParsedConstraint,
        history: list[dict],
        region: str,
        district: str,
        profile: dict,
        cache_context: dict,
    ) -> list[dict]:
        if index == 0:
            return self._fast_first_main_payloads(parsed, region, district)
        return self.planner.generate_child_nodes(
            parsed,
            self._parent_context(parent),
            history,
            region=region,
            district=district,
            profile=profile,
            cache_context=cache_context or {},
        )

    def _fast_first_main_payloads(self, parsed: ParsedConstraint, region: str, district: str) -> list[dict]:
        weather_context = parsed.weather_context or self.tools.get_weather_forecast(region=region, district=district, time=parsed.start_time)
        pois = self.planner.explicit_activity_candidates(
            parsed,
            region=region,
            district=district,
            weather_context=weather_context,
        )
        restaurants = self.tools.search_restaurants(
            region=region,
            district=district,
            party_size=parsed.party_size or 1,
            diet_preferences=parsed.diet_preferences,
            child_friendly_required=parsed.scene_type == "family",
            budget_level=parsed.budget_level,
            max_distance_km=parsed.max_distance_km,
            start_time="12:00" if "lunch" in self._required_meal_slots(parsed) else ("18:00" if "dinner" in self._required_meal_slots(parsed) else parsed.start_time),
            scene_type=parsed.scene_type,
            weather_context=weather_context,
        )
        resources = [*pois[:2], *restaurants[:2]]
        if not resources:
            return []
        return [self._resource_to_child_payload(item, index) for index, item in enumerate(resources[:3])]

    def _resource_to_child_payload(self, item: dict, index: int) -> dict:
        is_restaurant = "restaurant_id" in item
        title = item.get("name") or item.get("title") or self._direction_hint(index)
        summary = self._public_plan_text(item.get("agent_evidence", {}).get("reason") or item.get("summary") or item.get("description") or title)
        source = item.get("source") or item.get("resource_source")
        external_resource_id = item.get("external_resource_id") or item.get("external_poi_id")
        confirmable = item.get("confirmable", True) is not False
        return {
            "title": title,
            "summary": summary,
            "direction_hint": self._direction_hint(index),
            "differentiation": self._public_plan_text(item.get("agent_evidence", {}).get("fit_label") or self._direction_hint(index)),
            "external_resource_id": external_resource_id,
            "resource_source": source,
            "confirmable": confirmable,
            "confirmation_block_reason": None if confirmable else "外部实时地点暂未进入可执行确认库，请先切换为可确认节点。",
            "step": {
                "time": "",
                "type": self._resource_step_type(item),
                "title": title,
                "detail": summary,
                "estimated_cost": int(item.get("avg_price") or item.get("ticket_price") or item.get("estimated_cost") or 0),
                "poi_id": item.get("poi_id"),
                "restaurant_id": item.get("restaurant_id"),
                "location": self._resource_amap_location(item, allow_correction=False),
                "address": self._resource_address(item),
                "external_resource_id": external_resource_id,
                "resource_source": source,
                "confirmable": confirmable,
                "confirmation_block_reason": None if confirmable else "外部实时地点暂未进入可执行确认库，请先切换为可确认节点。",
                "external_action_mode": item.get("external_action_mode"),
                "external_contact_phone": item.get("external_contact_phone") or item.get("tel") or item.get("phone"),
                "meal_slot": self._resource_meal_slot(item),
                "is_main_meal": self._resource_step_type(item) == "meal",
            },
        }

    def _resource_step_type(self, item: dict) -> str:
        if "restaurant_id" not in item:
            return "activity"
        category_text = " ".join(
            str(item.get(key) or "")
            for key in ("name", "category", "category_v1", "category_v2", "business_line")
        ).lower()
        if any(token in category_text for token in ("咖啡", "coffee", "cafe", "小吃", "甜品", "酒吧", "bar", "轻食")):
            return "restaurant"
        slot = self._resource_meal_slot(item)
        return "meal" if slot else "restaurant"

    def _resource_meal_slot(self, item: dict) -> str | None:
        category_text = " ".join(
            str(item.get(key) or "")
            for key in ("name", "category", "category_v1", "category_v2")
        ).lower()
        if any(token in category_text for token in ("午餐", "午饭", "lunch")):
            return "lunch"
        if any(token in category_text for token in ("晚餐", "晚饭", "dinner", "supper")):
            return "dinner"
        return None

    def _local_route_estimates(self):
        class RouteScope:
            def __init__(self, tools):
                self.map = getattr(tools, "map", None)
                self.previous = getattr(self.map, "use_amap_routes", None)
                self.previous_amap_client = getattr(self.map, "amap_client", None)

            def __enter__(self):
                if self.map is not None:
                    self.map.use_amap_routes = False
                    self.map.amap_client = None

            def __exit__(self, exc_type, exc, tb):
                if self.map is not None and self.previous is not None:
                    self.map.use_amap_routes = self.previous
                if self.map is not None:
                    self.map.amap_client = self.previous_amap_client

        return RouteScope(self.tools)

    def _generate_main_path(
        self,
        tree: PlanTree,
        parsed: ParsedConstraint,
        history: list[dict],
        region: str,
        district: str,
        profile: dict,
        cache_context: dict,
    ) -> tuple[list[TreeNode], list[GenerationMetric]]:
        metrics: list[GenerationMetric] = []
        main_nodes: list[TreeNode] = []
        current_parent = tree.nodes[tree.root_node_id]
        target_count = min(5, max(1, int(tree.max_depth)))
        for idx in range(target_count):
            phase_started_at = time.perf_counter()
            payloads = self.planner.generate_child_nodes(
                parsed,
                self._parent_context(current_parent),
                history,
                region=region,
                district=district,
                profile=profile,
                cache_context=cache_context or {},
            )
            if not payloads:
                break
            node_id = f"n_{idx + 1:03d}"
            main_node = self._build_main_node_from_payload(
                node_id=node_id,
                plan_id=tree.plan_id,
                parent=current_parent,
                payload=payloads[0] if isinstance(payloads[0], dict) else {},
                region=region,
                district=district,
                parsed=parsed,
            )
            main_node.node_kind = "main"
            tree.nodes[node_id] = main_node
            main_nodes.append(main_node)
            alt_count = self._alternative_count(main_node, parsed)
            alt_payloads = payloads[1:1 + alt_count]
            alternatives = self._children_from_node_payloads(
                tree=tree,
                parent=main_node,
                nodes=alt_payloads,
                region=region,
                district=district,
                parsed=parsed,
                count_override=alt_count,
            )
            main_node.node_kind = "main"
            metrics.append(self._metric(main_node.node_id, "generate_main_node", phase_started_at, len(alternatives)))
            current_parent = main_node
        tree.main_node_ids = [node.node_id for node in main_nodes]
        tree.nodes[tree.root_node_id].children_ids = []
        tree.nodes[tree.root_node_id].selected_child_index = None
        for main_node in main_nodes:
            self._mark_alternatives_waiting_for_next_route(tree, main_node)
        self._refresh_root_title_from_tree(tree, parsed)
        tree.selected_path = [tree.root_node_id, *tree.main_node_ids]
        tree.status = "ready"
        return main_nodes, metrics

    def _build_main_node_from_payload(
        self,
        node_id: str,
        plan_id: str,
        parent: TreeNode,
        payload: dict,
        region: str,
        district: str,
        parsed: ParsedConstraint,
    ) -> TreeNode:
        step_payload = payload.get("step") if isinstance(payload.get("step"), dict) else {}
        display_title = self._resource_backed_title(step_payload, payload.get("title") or f"主节点 {node_id}")
        step_title = self._resource_backed_title(step_payload, step_payload.get("title") or payload.get("title") or "主节点活动")
        transport = self._transport_from_map(parent, payload, step_payload, region, district, parsed)
        step = self._plan_step_from_payload(
            node_id=node_id,
            step_payload=step_payload,
            title=step_title[:40],
            detail=step_payload.get("detail") or payload.get("summary") or "",
            estimated_cost=int(step_payload.get("estimated_cost") or 0),
        )
        return TreeNode(
            node_id=node_id,
            plan_id=plan_id,
            parent_id=parent.node_id,
            child_index=0,
            depth=parent.depth + 1,
            title=display_title[:40],
            summary=payload.get("summary") or parent.summary,
            direction_hint=payload.get("direction_hint") or self._direction_hint(0),
            differentiation=payload.get("differentiation") or self._direction_hint(0),
            transport_from_parent=transport,
            step=step,
            status="ready",
            node_kind="main",
        )

    def _generate_children_for_parent(
        self,
        tree: PlanTree,
        parent: TreeNode,
        parsed,
        history: list[dict],
        region: str,
        district: str,
        profile: dict,
        raise_on_error: bool = True,
        cache_context: dict | None = None,
        count_override: int | None = None,
        memory: Memory | None = None,
    ) -> tuple[list[TreeNode], list[GenerationMetric]]:
        started_at = time.perf_counter()
        parent.status = "generating"
        metrics: list[GenerationMetric] = []
        try:
            target_count = count_override if count_override is not None else self._alternative_count(parent, parsed)
            resource_payloads = self._resource_backed_alternative_payloads(parent, parsed, region, district, target_count, memory=memory)
            if parent.node_kind == "root":
                child_payloads = self.planner.generate_child_nodes(
                    parsed,
                    self._parent_context(parent),
                    history,
                    region=region,
                    district=district,
                    profile=profile,
                    cache_context=cache_context or {},
                    exclude_resource_ids=self._tree_resource_identities(tree, exclude_parent_id=parent.node_id),
                )
                child_payloads = self._filter_alternative_payloads_for_parent(parent, child_payloads, parsed)
                child_payloads = [
                    self._attach_executable_resource_id(item, region, district)
                    for item in child_payloads
                    if isinstance(item, dict)
                ]
                child_payloads = self._nearby_alternative_payloads(parent, [*resource_payloads, *child_payloads])
            else:
                child_payloads = resource_payloads
            children = self._children_from_node_payloads(
                tree,
                parent,
                child_payloads,
                region,
                district,
                parsed,
                count_override=count_override,
                allow_generic_fallback=False,
            )
            parent.status = "ready"
            tree.updated_at = datetime.now().isoformat()
            metrics.append(self._metric(parent.node_id, "generate_children", started_at, len(children)))
            return children, metrics
        except Exception as exc:
            children = []
            parent.status = "failed" if raise_on_error else "ready"
            parent.error = str(exc)
            tree.updated_at = datetime.now().isoformat()
            metrics.append(
                self._metric(
                    parent.node_id,
                    "generate_children_failed",
                    started_at,
                    len(children),
                    status="failed" if raise_on_error else "ready",
                    error=str(exc),
                )
            )
            if raise_on_error:
                return children, metrics
            return children, metrics

    def _parent_context(self, parent: TreeNode) -> dict:
        return {
            "node_id": parent.node_id,
            "title": parent.title,
            "summary": parent.summary,
            "depth": parent.depth,
            "direction_hint": parent.direction_hint,
            "differentiation": parent.differentiation,
            "transport_from_parent": parent.transport_from_parent.model_dump(mode="json") if parent.transport_from_parent else None,
            "step": parent.step.model_dump(mode="json") if parent.step else None,
        }

    def _children_from_node_payloads(
        self,
        tree: PlanTree,
        parent: TreeNode,
        nodes: list[dict],
        region: str,
        district: str,
        parsed: ParsedConstraint,
        count_override: int | None = None,
        allow_generic_fallback: bool = True,
    ) -> list[TreeNode]:
        children = []
        child_count = count_override if count_override is not None else self._alternative_count(parent, parsed)
        normalized_nodes = [
            self._attach_executable_resource_id(item, region, district)
            for item in nodes
            if isinstance(item, dict)
        ]
        unique_payloads = self._unique_child_payloads(tree, parent, normalized_nodes)
        if allow_generic_fallback and not unique_payloads and parent.node_kind != "root":
            unique_payloads = [self._generic_child_payload(parent, index) for index in range(child_count)]
        for index in range(min(max(1, child_count), len(unique_payloads))):
            payload = unique_payloads[index] if index < len(unique_payloads) else {}
            node_id = self._child_node_id(parent.node_id, index)
            if node_id in tree.nodes:
                children.append(tree.nodes[node_id])
                continue
            step_payload = payload.get("step") if isinstance(payload.get("step"), dict) else {}
            if parent.node_kind == "root":
                transport = self._transport_from_map(parent, payload, step_payload, region, district, parsed)
            else:
                with self._local_route_estimates():
                    transport = self._transport_from_map(parent, payload, step_payload, region, district, parsed)
            step = self._plan_step_from_payload(
                node_id=node_id,
                step_payload=step_payload,
                title=(step_payload.get("title") or payload.get("title") or "计划节点")[:40],
                detail=step_payload.get("detail") or payload.get("summary") or "",
                estimated_cost=int(step_payload.get("estimated_cost") or 0),
                include_nearby_recommendations=parent.node_kind == "root",
                trusted_location_only=False,
                allow_location_correction=parent.node_kind == "root",
            )
            child = TreeNode(
                node_id=node_id,
                plan_id=tree.plan_id,
                parent_id=parent.node_id,
                child_index=index,
                depth=parent.depth + 1,
                title=self._public_plan_text(payload.get("title") or f"{parent.title} 子选项 {index + 1}")[:40],
                summary=self._public_plan_text(payload.get("summary") or parent.summary),
                direction_hint=payload.get("direction_hint") or self._direction_hint(index),
                differentiation=self._public_plan_text(payload.get("differentiation") or self._direction_hint(index)),
                transport_from_parent=transport,
                external_resource_id=payload.get("external_resource_id") or step_payload.get("external_resource_id"),
                resource_source=payload.get("resource_source") or step_payload.get("resource_source"),
                confirmable=payload.get("confirmable", step_payload.get("confirmable", True)) is not False,
                confirmation_block_reason=payload.get("confirmation_block_reason") or step_payload.get("confirmation_block_reason"),
                external_action_mode=payload.get("external_action_mode") or step_payload.get("external_action_mode"),
                external_contact_phone=payload.get("external_contact_phone") or step_payload.get("external_contact_phone"),
                external_verification_status=payload.get("external_verification_status") or step_payload.get("external_verification_status"),
                external_verification_reason=payload.get("external_verification_reason") or step_payload.get("external_verification_reason"),
                step=step,
                status="ready",
                node_kind="main" if parent.node_kind == "root" and count_override == 1 else "alternative",
                route_ready=parent.node_kind == "root",
            )
            self._sync_step_location_from_transport(child)
            tree.nodes[node_id] = child
            children.append(child)
        children = self.ranker.rank_tree_siblings(children, parsed)
        parent.children_ids = [child.node_id for child in children]
        return children

    def _prehydrate_alternative_switch_routes(
        self,
        tree: PlanTree,
        parent: TreeNode,
        children: list[TreeNode],
        region: str,
        district: str,
        parsed: ParsedConstraint,
    ) -> None:
        previous_node = self._previous_visible_main_node(tree, parent.node_id)
        next_node = self._next_visible_main_node(tree, parent.node_id)
        for child in children:
            if child.transport_from_parent:
                self._sync_step_location_from_transport(child)
            if previous_node and child.step:
                self._transport_between_nodes(previous_node, child, region, district, parsed)
            if next_node and child.step and next_node.step:
                self._transport_between_nodes(child, next_node, region, district, parsed)

    def _mark_alternatives_waiting_for_next_route(self, tree: PlanTree, parent: TreeNode) -> None:
        if not self._next_visible_main_node(tree, parent.node_id):
            return
        for child_id in parent.children_ids:
            child = tree.nodes.get(child_id)
            if child and child.node_kind == "alternative" and not child.switch_next_transport:
                child.route_ready = False
                child.route_warning = "备选路线需要补全到后续主线节点的交通"

    def _previous_visible_main_node(self, tree: PlanTree, base_node_id: str) -> TreeNode | None:
        main_ids = tree.main_node_ids or tree.selected_path[1:]
        try:
            index = main_ids.index(base_node_id)
        except ValueError:
            return None
        if index <= 0:
            return tree.nodes.get(tree.root_node_id)
        base_node = tree.nodes.get(main_ids[index - 1])
        if not base_node:
            return None
        return self._resolved_main_node(tree, base_node)

    def _next_visible_main_node(self, tree: PlanTree, base_node_id: str) -> TreeNode | None:
        main_ids = tree.main_node_ids or tree.selected_path[1:]
        try:
            index = main_ids.index(base_node_id)
        except ValueError:
            return None
        if index + 1 >= len(main_ids):
            return None
        base_node = tree.nodes.get(main_ids[index + 1])
        if not base_node:
            return None
        return self._resolved_main_node(tree, base_node)

    def _resource_backed_alternative_payloads(
        self,
        parent: TreeNode,
        parsed: ParsedConstraint,
        region: str,
        district: str,
        target_count: int,
        memory: Memory | None = None,
    ) -> list[dict]:
        if not parent.step:
            return []
        payloads = self.alternative_agent.generate(
            parent=parent,
            parsed=parsed,
            region=region,
            district=district,
            target_count=target_count,
            tools=self.tools,
            weather_context=parsed.weather_context or self._planner_weather_context(region, district, parsed),
            resource_by_step=self._resource_by_step,
            resource_to_payload=self._resource_to_child_payload,
            resource_distance_m=lambda origin, destination: self._resource_distance_m(
                origin,
                destination,
                allow_correction=False,
            ),
            is_full_meal_restaurant=self._is_full_meal_restaurant,
        )
        if len(payloads) < min(2, target_count):
            external = self._external_nearby_alternative_payloads(parent, parsed, region, district, target_count - len(payloads), memory)
            payloads = [*payloads, *external]
        if parent.step.type == "meal" and parent.step.meal_slot in {"lunch", "dinner"}:
            return [self._assign_default_meal_time(payload, parent.step.meal_slot) for payload in payloads]
        return payloads

    def _external_nearby_alternative_payloads(
        self,
        parent: TreeNode,
        parsed: ParsedConstraint,
        region: str,
        district: str,
        needed: int,
        memory: Memory | None,
    ) -> list[dict]:
        if needed <= 0 or not parent.step or not self.amap_client.config.is_configured:
            return []
        parent_resource = self._resource_by_step(parent.step)
        location = self._trusted_resource_amap_location(parent_resource) or self._resource_amap_location(parent_resource, allow_correction=False)
        if not location:
            return []
        keyword = "美食" if parent.step.type == "meal" else self._external_activity_keyword(parsed, parent)
        try:
            payload = self.amap_client.poi_around(location=location, keywords=keyword, radius=NEARBY_ALTERNATIVE_FALLBACK_RADIUS_M, offset=20, extensions="all")
        except Exception:
            return []
        resources: list[dict] = []
        for poi in payload.get("pois") or []:
            resource = self._external_resource_from_amap_poi(poi, parent, parsed, region, district)
            if not resource:
                continue
            distance = self._resource_distance_m(parent_resource, resource, allow_correction=False)
            if distance is None or distance > NEARBY_ALTERNATIVE_FALLBACK_RADIUS_M:
                continue
            resources.append(resource)
            if len(resources) >= max(needed, 2):
                break
        if not resources:
            return []
        if memory:
            self._register_external_resources(memory, resources)
        else:
            self._merge_external_resources(resources)
        return [self._resource_to_child_payload(item, index) for index, item in enumerate(resources)]

    def _external_activity_keyword(self, parsed: ParsedConstraint, parent: TreeNode) -> str:
        for value in [*(parsed.activity_preferences or []), parent.title, parent.summary]:
            text = str(value or "").strip()
            if text and text not in {"轻松", "朋友"}:
                return text
        return "展览"

    def _external_resource_from_amap_poi(
        self,
        poi: dict,
        parent: TreeNode,
        parsed: ParsedConstraint,
        region: str,
        district: str,
    ) -> dict | None:
        external_id = str(poi.get("id") or "").strip()
        name = str(poi.get("name") or "").strip()
        location = str(poi.get("location") or "").strip()
        open_time = str(poi.get("opentime_week") or (poi.get("biz_ext") or {}).get("open_time") or "").strip()
        if not external_id or not name or not location or not open_time:
            return None
        distance_m = self._safe_int(poi.get("distance"))
        if distance_m > NEARBY_ALTERNATIVE_FALLBACK_RADIUS_M:
            return None
        is_meal = parent.step.type == "meal"
        if is_meal and self._is_non_main_meal_text({"title": name, "summary": poi.get("type") or ""}):
            return None
        resource_id = f"amap_{external_id}"
        biz_ext = poi.get("biz_ext") or {}
        base = {
            "resource_id": resource_id,
            "external_resource_id": external_id,
            "external_poi_id": external_id,
            "source": "amap_around_v1",
            "resource_source": "amap_around_v1",
            "confirmable": False,
            "region": region,
            "district": district,
            "name": name,
            "category": str(poi.get("type") or ""),
            "address": str(poi.get("address") or ""),
            "current_available": True,
            "tags": [],
            "alias": [name],
            "open_time": open_time,
            "business_hours": open_time,
            "business_area": str(poi.get("business_area") or ""),
            "avg_price": self._safe_int(biz_ext.get("cost")),
            "rating_score": self._safe_int(biz_ext.get("rating")) / 10 if self._safe_int(biz_ext.get("rating")) > 10 else self._safe_int(biz_ext.get("rating")),
            "rating_count": 0,
            "geo": {
                "amap_location": location,
                "location": location,
                "amap_source": "amap_around_v1",
                "distance_m": distance_m,
                "business_area": str(poi.get("business_area") or ""),
                "city": region,
                "district": district,
            },
            "agent_evidence": {
                "reason": f"来自高德周边搜索，距离当前节点约{distance_m}米。",
                "fit_label": "近场外部备选",
            },
        }
        if is_meal:
            return {
                **base,
                "restaurant_id": resource_id,
                "cuisine": "本地餐厅",
                "child_friendly": False,
                "max_party_size": max(parsed.party_size or 1, 2),
                "meal_slots": [parent.step.meal_slot or "dinner"],
                "dietary_options": [],
                "business_line": [],
            }
        return {
            **base,
            "poi_id": resource_id,
            "suitable_for": ["family", "friends", "solo", "couple"],
            "ticket_price": self._safe_int(biz_ext.get("cost")),
        }

    def _restaurant_alternative_resources(
        self,
        parent: TreeNode,
        slot: str | None,
        parsed: ParsedConstraint,
        region: str,
        district: str,
    ) -> list[dict]:
        restaurants = self.tools.search_restaurants(
            region=region,
            district=district,
            party_size=parsed.party_size or 1,
            diet_preferences=parsed.diet_preferences,
            child_friendly_required=parsed.scene_type == "family",
            budget_level=parsed.budget_level,
            max_distance_km=parsed.max_distance_km,
            start_time="12:00" if slot == "lunch" else ("18:00" if slot == "dinner" else parsed.start_time),
            scene_type=parsed.scene_type,
            weather_context=parsed.weather_context or self._planner_weather_context(region, district, parsed),
        )
        if slot in {"lunch", "dinner"}:
            restaurants = [item for item in restaurants if self._is_full_meal_restaurant(item, self._explicit_diet_terms(parsed))]
        direct_candidates = [
            item
            for item in self.tools.store.restaurants
            if item.get("region") == region
            and item.get("current_available", True)
            and int(item.get("max_party_size") or 0) >= (parsed.party_size or 1)
            and (slot not in {"lunch", "dinner"} or self._is_full_meal_restaurant(item, self._explicit_diet_terms(parsed)))
        ]
        return self._nearby_resources(parent, [*restaurants, *direct_candidates])

    def _poi_alternative_resources(
        self,
        parent: TreeNode,
        parsed: ParsedConstraint,
        region: str,
        district: str,
    ) -> list[dict]:
        searched = self.tools.search_pois(
            region=region,
            district=district,
            suitable_for=parsed.scene_type,
            activity_preferences=parsed.activity_preferences,
            budget_level=parsed.budget_level,
            max_distance_km=parsed.max_distance_km,
            start_time=parsed.start_time,
            weather_context=parsed.weather_context or self._planner_weather_context(region, district, parsed),
        )
        direct_candidates = [
            item
            for item in self.tools.store.pois
            if item.get("region") == region
            and item.get("current_available", True)
            and item.get("geo", {}).get("amap_location")
        ]
        return self._nearby_resources(parent, [*searched, *direct_candidates])

    def _nearby_alternative_payloads(self, parent: TreeNode, payloads: list[dict]) -> list[dict]:
        if not parent.step:
            return payloads
        nearby = []
        for payload in payloads:
            step = payload.get("step") if isinstance(payload.get("step"), dict) else {}
            resource = self._resource_by_step_payload(step)
            if not resource:
                continue
            if parent.step.type == "meal" and parent.step.meal_slot in {"lunch", "dinner"}:
                if not self._is_full_meal_restaurant(resource):
                    continue
            distance = self._resource_distance_m(self._resource_by_step(parent.step), resource, allow_correction=False)
            if distance is not None and distance <= NEARBY_ALTERNATIVE_FALLBACK_RADIUS_M:
                nearby.append(payload)
        return nearby

    def _nearby_resources(self, parent: TreeNode, resources: list[dict]) -> list[dict]:
        parent_resource = self._resource_by_step(parent.step)
        if not parent_resource:
            return []
        ranked = []
        seen: set[str] = set()
        for item in resources:
            identity = str(item.get("poi_id") or item.get("restaurant_id") or item.get("name") or "").strip().lower()
            if not identity or identity in seen:
                continue
            seen.add(identity)
            distance = self._resource_distance_m(parent_resource, item, allow_correction=False)
            if distance is None or distance > NEARBY_ALTERNATIVE_FALLBACK_RADIUS_M:
                continue
            enriched = dict(item)
            evidence = dict(enriched.get("agent_evidence") or {})
            evidence["nearby_distance_m"] = distance
            enriched["agent_evidence"] = evidence
            ranked.append((distance, -float(enriched.get("search_rank_score") or enriched.get("rating_score") or 0), enriched))
        ranked = sorted(ranked, key=lambda item: (item[0] > NEARBY_ALTERNATIVE_RADIUS_M, item[0], item[1]))
        primary = [item for distance, _, item in ranked if distance <= NEARBY_ALTERNATIVE_RADIUS_M]
        fallback = [item for distance, _, item in ranked if distance > NEARBY_ALTERNATIVE_RADIUS_M]
        return [*primary, *fallback]

    def _is_full_meal_restaurant(self, resource: dict, diet_terms: list[str] | tuple[str, ...] | None = None) -> bool:
        if not resource or "restaurant_id" not in resource:
            return False
        text = " ".join(
            str(part or "")
            for part in [
                resource.get("name"),
                resource.get("cuisine"),
                resource.get("sub_cuisine"),
                resource.get("category"),
                resource.get("category_v1"),
                resource.get("category_v2"),
                resource.get("business_line"),
                *(resource.get("tags") or []),
                *(resource.get("dietary_options") or []),
                *(resource.get("dp_review_keywords") or []),
                *(resource.get("recent_positive_tags") or []),
            ]
        ).lower()
        if diet_terms and self._resource_matches_diet_terms(resource, tuple(diet_terms)):
            blocked = ("咖啡", "coffee", "cafe", "奶茶", "茶饮", "饮品", "甜品", "酒吧", "bar")
            return not any(term in text for term in blocked)
        return not any(term.lower() in text for term in NON_MEAL_RESTAURANT_TERMS)

    def _unique_child_payloads(self, tree: PlanTree, parent: TreeNode, nodes: list[dict]) -> list[dict]:
        if parent.node_kind == "root":
            seen = set(self._tree_resource_identities(tree, exclude_parent_id=parent.node_id))
        else:
            seen = set()
        seen.add(self._node_identity(parent))
        unique = []
        for payload in nodes:
            if not isinstance(payload, dict):
                continue
            if parent.node_kind != "root" and not self._payload_has_executable_resource(payload):
                continue
            identity = self._payload_identity(payload)
            if not identity or identity in seen:
                continue
            seen.add(identity)
            unique.append(payload)
        return unique

    def _node_identity(self, node: TreeNode) -> str:
        step = node.step
        if step:
            for value in (step.poi_id, step.restaurant_id, step.title):
                if value:
                    return str(value).strip().lower()
        return node.title.strip().lower()

    def _payload_identity(self, payload: dict) -> str:
        step = payload.get("step") if isinstance(payload.get("step"), dict) else {}
        for value in (
            step.get("poi_id"),
            step.get("restaurant_id"),
            payload.get("poi_id"),
            payload.get("restaurant_id"),
            step.get("title"),
            payload.get("title"),
        ):
            if value:
                return str(value).strip().lower()
        return ""

    def _payload_has_executable_resource(self, payload: dict) -> bool:
        step = payload.get("step") if isinstance(payload.get("step"), dict) else {}
        return self._resource_by_step_payload(step) is not None

    def _resource_backed_title(self, step_payload: dict, fallback: str) -> str:
        title = str(fallback or "").strip()
        if not self._looks_mostly_english(title):
            return title
        resource = self._resource_by_step_payload(step_payload)
        if resource:
            return str(resource.get("name") or title)
        return "计划节点"

    def _resource_by_step_payload(self, step_payload: dict) -> dict | None:
        poi_id = step_payload.get("poi_id")
        restaurant_id = step_payload.get("restaurant_id")
        if poi_id:
            for candidate in self._canonical_resource_id_candidates(poi_id, "poi"):
                match = next((item for item in self.tools.store.pois if item.get("poi_id") == candidate), None)
                if match:
                    return match
        if restaurant_id:
            for candidate in self._canonical_resource_id_candidates(restaurant_id, "restaurant"):
                match = next((item for item in self.tools.store.restaurants if item.get("restaurant_id") == candidate), None)
                if match:
                    return match
        return None

    def _canonical_resource_id_candidates(self, resource_id: object, resource_type: str) -> list[str]:
        raw = str(resource_id or "").strip()
        if not raw:
            return []
        candidates = [raw]
        if resource_type == "poi":
            if raw.startswith("amap_") and not raw.startswith("a_amap_"):
                candidates.append(f"a_{raw}")
            elif raw.startswith("B") and not raw.startswith("a_amap_"):
                candidates.append(f"a_amap_{raw}")
        if resource_type == "restaurant":
            if raw.startswith("amap_") and not raw.startswith("r_amap_"):
                candidates.append(f"r_{raw}")
            elif raw.startswith("B") and not raw.startswith("r_amap_"):
                candidates.append(f"r_amap_{raw}")
        return list(dict.fromkeys(candidates))

    def _resource_by_step(self, step: PlanStep | None) -> dict | None:
        if not step:
            return None
        return self._resource_by_step_payload(step.model_dump(mode="json"))

    def _resource_distance_m(
        self,
        origin: dict | None,
        destination: dict | None,
        trusted_only: bool = False,
        allow_correction: bool = True,
    ) -> int | None:
        if trusted_only:
            origin_location = self._trusted_resource_amap_location(origin)
            destination_location = self._trusted_resource_amap_location(destination)
        else:
            origin_location = self._resource_amap_location(origin, allow_correction=allow_correction)
            destination_location = self._resource_amap_location(destination, allow_correction=allow_correction)
        origin_point = self._parse_lng_lat(origin_location)
        destination_point = self._parse_lng_lat(destination_location)
        if not origin_point or not destination_point:
            return None
        lng1, lat1 = origin_point
        lng2, lat2 = destination_point
        radius_m = 6371000
        phi1 = math.radians(lat1)
        phi2 = math.radians(lat2)
        delta_phi = math.radians(lat2 - lat1)
        delta_lng = math.radians(lng2 - lng1)
        a = math.sin(delta_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lng / 2) ** 2
        return int(round(radius_m * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))))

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

    def _resource_by_title(self, title: object, step_type: str, region: str, district: str) -> dict | None:
        query = str(title or "").strip().lower()
        if not query:
            return None
        query_tokens = self._resource_title_tokens(query)
        collections = (
            [self.tools.store.restaurants, self.tools.store.pois]
            if step_type in {"restaurant", "meal"}
            else [self.tools.store.pois, self.tools.store.restaurants]
        )
        best: tuple[int, dict] | None = None
        for items in collections:
            for item in items:
                if item.get("region") != region:
                    continue
                name = str(item.get("name") or item.get("title") or "").strip().lower()
                aliases = " ".join(str(value).lower() for value in item.get("aliases", []) if value)
                fuzzy_haystack = " ".join(
                    str(part or "").strip().lower()
                    for part in [
                        name,
                        aliases,
                        item.get("category"),
                        item.get("sub_category"),
                        item.get("category_v1"),
                        item.get("category_v2"),
                        item.get("business_area"),
                        *(item.get("tags") or []),
                    ]
                )
                direct_haystack = f"{fuzzy_haystack} {str(item.get('address') or '').strip().lower()}"
                if not name:
                    continue
                direct_match = query in direct_haystack or name in query
                token_score = sum((2 if len(token) >= 3 else 1) for token in query_tokens if token in fuzzy_haystack)
                if not direct_match and token_score < 3:
                    continue
                score = 3 if item.get("district") == district else 1
                score += token_score
                if direct_match:
                    score += 4
                if query == name:
                    score += 3
                if not best or score > best[0]:
                    best = (score, item)
        return best[1] if best else None

    def _resource_title_tokens(self, query: str) -> tuple[str, ...]:
        cleaned = str(query or "").lower()
        for token in (
            "漫步",
            "散步",
            "citywalk",
            "路线",
            "行程",
            "安排",
            "活动",
            "体验",
            "打卡",
            "附近",
            "周边",
            "晚餐",
            "晚饭",
            "午餐",
            "午饭",
            "吃饭",
        ):
            cleaned = cleaned.replace(token, " ")
        raw_tokens = re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]+", cleaned)
        tokens: list[str] = []
        blocked = {"一个", "一下", "当前", "节点", "资源", "餐厅", "地点"}
        for raw in raw_tokens:
            if len(raw) < 2 or raw in blocked:
                continue
            tokens.append(raw)
            if re.fullmatch(r"[\u4e00-\u9fff]+", raw) and len(raw) > 2:
                upper = min(6, len(raw))
                for size in range(2, upper + 1):
                    for index in range(0, len(raw) - size + 1):
                        piece = raw[index : index + size]
                        if piece not in blocked:
                            tokens.append(piece)
        return tuple(dict.fromkeys(tokens))

    def _plan_step_from_payload(
        self,
        node_id: str,
        step_payload: dict,
        title: str,
        detail: str,
        estimated_cost: int,
        include_nearby_recommendations: bool = True,
        trusted_location_only: bool = False,
        allow_location_correction: bool = True,
    ) -> PlanStep:
        resource = self._resource_by_step_payload(step_payload)
        poi_id = step_payload.get("poi_id")
        restaurant_id = step_payload.get("restaurant_id")
        if resource:
            if resource.get("restaurant_id"):
                restaurant_id = resource.get("restaurant_id")
                if not resource.get("poi_id"):
                    poi_id = None
            elif resource.get("poi_id"):
                poi_id = resource.get("poi_id")
        location = (
            self._trusted_resource_amap_location(resource)
            if trusted_location_only
            else self._resource_amap_location(resource, allow_correction=allow_location_correction)
        )
        address = self._resource_address(resource)
        map_label = self._resource_map_label(resource) or title
        step = PlanStep(
            step_id=f"s_{node_id.removeprefix('n_').replace('_', '')}",
            node_id=node_id,
            time=str(step_payload.get("time") or ""),
            type=self._normalize_step_type(step_payload.get("type")),
            title=self._public_plan_text(title),
            detail=self._public_plan_text(detail),
            location=location or None,
            address=address or None,
            map_label=map_label or None,
            poi_id=poi_id,
            restaurant_id=restaurant_id,
            external_resource_id=step_payload.get("external_resource_id"),
            resource_source=step_payload.get("resource_source"),
            confirmable=step_payload.get("confirmable", True) is not False,
            confirmation_block_reason=step_payload.get("confirmation_block_reason"),
            external_action_mode=step_payload.get("external_action_mode"),
            external_contact_phone=step_payload.get("external_contact_phone"),
            external_verification_status=step_payload.get("external_verification_status"),
            external_verification_reason=step_payload.get("external_verification_reason"),
            meal_slot=step_payload.get("meal_slot") if step_payload.get("meal_slot") in {"lunch", "dinner"} else None,
            is_main_meal=bool(step_payload.get("is_main_meal")),
            estimated_cost=estimated_cost,
        )
        if include_nearby_recommendations and step.type == "activity":
            step.nearby_recommendations = self._nearby_recommendations_for_step(step_payload)
        return step

    def _nearby_recommendations_for_step(self, step_payload: dict, limit: int = 6) -> list[NearbyPoiRecommendation]:
        if not self.amap_client.config.is_configured:
            return []
        resource = self._resource_by_step_payload(step_payload)
        location = self._resource_amap_location(resource)
        if not location:
            return []
        cache_key = f"{location}|{limit}"
        if cache_key in self._nearby_recommendation_cache:
            return list(self._nearby_recommendation_cache[cache_key])
        results: dict[str, NearbyPoiRecommendation] = {}
        for keyword in ("茶饮", "便利店"):
            try:
                payload = self.amap_client.poi_around(
                    location=location,
                    keywords=keyword,
                    radius=1500,
                    offset=10,
                    extensions="base",
                )
            except Exception:
                continue
            for poi in payload.get("pois") or []:
                recommendation = self._nearby_recommendation_from_amap_poi(poi)
                if recommendation and recommendation.distance_m <= 1500:
                    key = recommendation.poi_id or f"{recommendation.name}:{recommendation.location}"
                    results.setdefault(key, recommendation)
        recommendations = sorted(results.values(), key=lambda item: item.distance_m)[:limit]
        self._nearby_recommendation_cache[cache_key] = list(recommendations)
        return recommendations

    def _resource_amap_location(self, resource: dict | None, allow_correction: bool = True) -> str:
        geo = (resource or {}).get("geo") or {}
        corrected = self._corrected_resource_location(resource) if allow_correction else ""
        return str(corrected or geo.get("amap_location") or geo.get("location") or "").strip()

    def _trusted_resource_amap_location(self, resource: dict | None) -> str:
        item = resource or {}
        geo = item.get("geo") or {}
        source = str(geo.get("amap_source") or item.get("source") or "").strip()
        if source in TRUSTED_AMAP_LOCATION_SOURCES or source.startswith("amap_"):
            return str(geo.get("amap_location") or geo.get("location") or item.get("location") or "").strip()
        if item.get("external_poi_id") and (geo.get("amap_location") or item.get("location")):
            return str(geo.get("amap_location") or item.get("location") or "").strip()
        return ""

    def _corrected_resource_location(self, resource: dict | None) -> str:
        item = resource or {}
        geo = item.get("geo") or {}
        if geo.get("amap_source") != "estimated_from_area":
            return ""
        if not self.amap_client.config.is_configured:
            return ""
        key = str(item.get("restaurant_id") or item.get("poi_id") or item.get("name") or "")
        if key in self._corrected_location_cache:
            return self._corrected_location_cache[key]
        query = str(item.get("name") or item.get("title") or "").strip()
        if not query:
            return ""
        try:
            payload = self.amap_client.poi_search(
                keywords=query,
                city=self._amap_city_for_resource(item),
                offset=5,
                extensions="base",
            )
        except Exception:
            return ""
        local_address = str(item.get("address") or "").strip()
        local_text = self._normalize_location_match_text(" ".join([query, local_address]))
        local_location = str(geo.get("amap_location") or geo.get("location") or item.get("location") or "").strip()
        best_location = ""
        best_score = 0.0
        for poi in payload.get("pois") or []:
            location = str(poi.get("location") or "").strip()
            if not location:
                continue
            candidate_text = self._normalize_location_match_text(" ".join([str(poi.get("name") or ""), str(poi.get("address") or "")]))
            score = self._location_text_overlap_score(local_text, candidate_text)
            if score > best_score and self._is_reliable_corrected_location(item, poi, location, local_address, local_location):
                best_score = score
                best_location = location
        if best_location and best_score >= 0.35:
            self._corrected_location_cache[key] = best_location
            return best_location
        return ""

    def _amap_city_for_resource(self, resource: dict) -> str:
        geo = resource.get("geo") or {}
        city = str(geo.get("city") or resource.get("region") or "").strip().lower()
        if city in {"guangzhou", "广州", "éªžåž®çªž", "骞垮窞"}:
            return "440100"
        return city or "440100"

    def _normalize_location_match_text(self, value: str) -> str:
        return re.sub(r"[\s\W_]+", "", str(value or "").lower())

    def _location_text_overlap_score(self, left: str, right: str) -> float:
        if not left or not right:
            return 0.0
        if left in right or right in left:
            return 1.0
        left_chars = set(left)
        right_chars = set(right)
        return len(left_chars & right_chars) / max(1, len(left_chars | right_chars))

    def _is_reliable_corrected_location(
        self,
        item: dict,
        poi: dict,
        candidate_location: str,
        local_address: str,
        local_location: str,
    ) -> bool:
        query = self._normalize_location_match_text(str(item.get("name") or item.get("title") or ""))
        candidate_name = self._normalize_location_match_text(str(poi.get("name") or ""))
        if query and query not in candidate_name and candidate_name not in query:
            return False
        local_address_text = self._normalize_location_match_text(local_address)
        candidate_address_text = self._normalize_location_match_text(str(poi.get("address") or ""))
        address_score = self._location_text_overlap_score(local_address_text, candidate_address_text)
        distance_m = self._distance_between_locations_m(local_location, candidate_location)
        if local_address_text and address_score >= 0.35:
            return True
        if distance_m is not None and distance_m <= NEARBY_ALTERNATIVE_FALLBACK_RADIUS_M:
            return True
        return not local_address_text and distance_m is None

    def _distance_between_locations_m(self, left: str | None, right: str | None) -> int | None:
        left_point = self._parse_lng_lat(left)
        right_point = self._parse_lng_lat(right)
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

    def _resource_address(self, resource: dict | None) -> str:
        if not resource:
            return ""
        geo = resource.get("geo") or {}
        return str(resource.get("address") or geo.get("address") or resource.get("district_name") or "").strip()

    def _resource_map_label(self, resource: dict | None) -> str:
        if not resource:
            return ""
        return str(resource.get("name") or resource.get("title") or resource.get("address") or "").strip()

    def _nearby_recommendation_from_amap_poi(self, poi: dict) -> NearbyPoiRecommendation | None:
        name = str(poi.get("name") or "").strip()
        if not name:
            return None
        distance = self._safe_int(poi.get("distance"))
        poi_type = str(poi.get("type") or "").strip()
        category = poi_type.split(";")[-1] if poi_type else ""
        address = poi.get("address")
        if isinstance(address, list):
            address = " ".join(str(item) for item in address if item)
        return NearbyPoiRecommendation(
            name=name,
            category=category,
            address=str(address or ""),
            distance_m=distance,
            location=str(poi.get("location") or ""),
            poi_id=str(poi.get("id") or "") or None,
        )

    def _safe_int(self, value: object) -> int:
        try:
            return int(float(value or 0))
        except (TypeError, ValueError):
            return 0

    def _looks_mostly_english(self, text: str) -> bool:
        letters = sum(1 for char in str(text or "") if char.isascii() and char.isalpha())
        cjk = sum(1 for char in str(text or "") if "\u4e00" <= char <= "\u9fff")
        return letters >= 8 and letters > cjk * 2

    def _remove_duplicate_alternatives_for_main(self, tree: PlanTree, main_node: TreeNode) -> None:
        main_identity = self._node_identity(main_node)
        if not main_identity:
            return
        for node in list(tree.nodes.values()):
            if node.node_kind != "main" or node.node_id == main_node.node_id:
                continue
            duplicate_children = [
                child_id
                for child_id in node.children_ids
                if child_id in tree.nodes and self._node_identity(tree.nodes[child_id]) == main_identity
            ]
            if not duplicate_children:
                continue
            node.children_ids = [child_id for child_id in node.children_ids if child_id not in duplicate_children]
            for child_id in duplicate_children:
                tree.nodes.pop(child_id, None)

    def _tree_resource_identities(self, tree: PlanTree, exclude_parent_id: str | None = None) -> list[str]:
        identities: list[str] = []
        for node_id, node in tree.nodes.items():
            if node_id == exclude_parent_id:
                continue
            identity = self._node_identity(node)
            if identity:
                identities.append(identity)
        return identities

    def _generic_child_payload(self, parent: TreeNode, index: int) -> dict:
        title = f"{parent.title}备选{index + 1}"
        return {
            "title": title,
            "summary": "围绕当前节点生成的本地备选方案",
            "direction_hint": self._direction_hint(index),
            "differentiation": self._direction_hint(index),
            "step": {
                "time": parent.step.time if parent.step else "",
                "type": parent.step.type if parent.step and parent.step.type == "meal" else "activity",
                "title": title,
                "detail": "作为当前节点的独立备选，不复用其他主链节点资源。",
                "meal_slot": parent.step.meal_slot if parent.step and parent.step.type == "meal" else None,
                "is_main_meal": bool(parent.step and parent.step.type == "meal"),
                "estimated_cost": 0,
            },
        }

    def _alternative_count(self, parent: TreeNode, parsed: ParsedConstraint | None) -> int:
        if parent.node_kind == "root":
            return 1
        base = 2
        transport = parent.transport_from_parent
        if transport and transport.options:
            recommended = self._recommended_transport_option(transport)
            if recommended and (recommended.duration_minutes >= 35 or recommended.distance_km >= 8):
                base = 3
            if recommended and recommended.traffic_level == "high":
                base = 3
        max_distance = getattr(parsed, "max_distance_km", None)
        if isinstance(max_distance, int) and max_distance <= 3:
            base = max(1, base - 1)
        return max(1, min(3, base))

    def _parsed_from_snapshot(self, snapshot: dict):
        return ParsedConstraint.model_validate(snapshot["parsed"])

    def _transport_from_map(
        self,
        parent: TreeNode,
        payload: dict,
        step_payload: dict,
        region: str,
        district: str,
        parsed: ParsedConstraint | None = None,
    ) -> TransportInfo:
        origin = self._route_place_from_node(parent, parsed=parsed, district=district)
        destination = {
            "poi_id": step_payload.get("poi_id"),
            "restaurant_id": step_payload.get("restaurant_id"),
            "resource_id": step_payload.get("poi_id") or step_payload.get("restaurant_id") or step_payload.get("external_resource_id"),
            "location": step_payload.get("location"),
            "address": step_payload.get("address"),
            "type": self._route_resource_type(step_payload.get("type")),
            "title": step_payload.get("title") or payload.get("title") or payload.get("summary") or parent.title,
            "detail": step_payload.get("detail") or payload.get("summary") or "",
        }
        return self._cached_transport_estimate(
            origin,
            destination,
            region,
            district,
            str(step_payload.get("time") or ""),
            self._planner_weather_context(region, district, parsed),
        )

    def _refresh_visible_path_transports(
        self,
        tree: PlanTree,
        parsed: ParsedConstraint,
        region: str,
        district: str,
    ) -> None:
        previous = tree.nodes.get(tree.root_node_id)
        if not previous:
            return
        for node_id in tree.main_node_ids or tree.selected_path[1:]:
            base_node = tree.nodes.get(node_id)
            if not base_node:
                continue
            resolved = self._resolved_main_node(tree, base_node)
            if resolved.step:
                resolved.transport_from_parent = self._transport_between_nodes(previous, resolved, region, district, parsed)
                self._sync_step_location_from_transport(resolved)
            previous = resolved

    def _refresh_selected_path_transports(
        self,
        tree: PlanTree,
        parsed: ParsedConstraint,
        region: str,
        district: str,
        changed_base_node_id: str,
    ) -> None:
        visible_nodes: list[tuple[str, TreeNode]] = []
        for node_id in tree.main_node_ids or tree.selected_path[1:]:
            base_node = tree.nodes.get(node_id)
            if base_node:
                visible_nodes.append((node_id, self._resolved_main_node(tree, base_node)))
        changed_index = next((index for index, item in enumerate(visible_nodes) if item[0] == changed_base_node_id), None)
        if changed_index is None:
            self._refresh_visible_path_transports(tree, parsed, region, district)
            return
        root = tree.nodes.get(tree.root_node_id)
        if not root:
            return
        previous = root if changed_index == 0 else visible_nodes[changed_index - 1][1]
        current = visible_nodes[changed_index][1]
        if current.step:
            current.transport_from_parent = self._transport_between_nodes(previous, current, region, district, parsed)
            self._sync_step_location_from_transport(current)
        if changed_index + 1 < len(visible_nodes):
            next_node = visible_nodes[changed_index + 1][1]
            if next_node.step:
                next_node.transport_from_parent = self._transport_between_nodes(current, next_node, region, district, parsed)
                self._sync_step_location_from_transport(next_node)

    def _apply_preheated_selection_transports(
        self,
        tree: PlanTree,
        parsed: ParsedConstraint,
        region: str,
        district: str,
        changed_base_node_id: str,
    ) -> None:
        visible_nodes: list[tuple[str, TreeNode]] = []
        for node_id in tree.main_node_ids or tree.selected_path[1:]:
            base_node = tree.nodes.get(node_id)
            if base_node:
                visible_nodes.append((node_id, self._resolved_main_node(tree, base_node)))
        changed_index = next((index for index, item in enumerate(visible_nodes) if item[0] == changed_base_node_id), None)
        if changed_index is None:
            self._refresh_selected_path_transports(tree, parsed, region, district, changed_base_node_id)
            return
        current = visible_nodes[changed_index][1]
        if current.transport_from_parent:
            self._sync_step_location_from_transport(current)
        else:
            self._refresh_selected_path_transports(tree, parsed, region, district, changed_base_node_id)
            return
        if changed_index + 1 >= len(visible_nodes):
            return
        next_node = visible_nodes[changed_index + 1][1]
        if current.switch_next_transport:
            next_node.transport_from_parent = current.switch_next_transport.model_copy(deep=True)
            self._sync_step_location_from_transport(next_node)
        else:
            self._refresh_selected_path_transports(tree, parsed, region, district, changed_base_node_id)

    def _alternative_switch_route_ready(self, tree: PlanTree, parent: TreeNode, child: TreeNode) -> bool:
        if not child.transport_from_parent or not child.route_ready:
            return False
        if self._next_visible_main_node(tree, parent.node_id) and not child.switch_next_transport:
            return False
        return True

    def _is_external_confirmable_candidate(self, node: TreeNode) -> bool:
        source = str(node.resource_source or (node.step.resource_source if node.step else "") or "")
        return source.startswith("amap_") or bool(node.external_resource_id or (node.step.external_resource_id if node.step else None))

    def _handle_external_selection_verification(
        self,
        memory: Memory,
        tree: PlanTree,
        parent: TreeNode,
        selected_child: TreeNode,
        decision_action: str | None,
        region: str,
        district: str,
    ) -> dict | None:
        if decision_action == "rollback":
            parent.selected_child_index = None
            return None
        if decision_action == "keep_manual":
            self._mark_external_manual_navigation(memory, selected_child, "用户选择保留为人工导航")
            return None
        if decision_action == "cancel":
            return self._external_decision_payload(selected_child, "cancelled", "用户取消确认")
        verification = self._verify_external_node_with_amap(memory, selected_child, region, district)
        status = verification.get("status")
        if status == "hard_failed":
            return self._external_decision_payload(selected_child, verification.get("reason_code") or "external_verify_failed", verification.get("reason") or "外部地点校验失败")
        if status == "verified":
            self._mark_external_verified_navigation(memory, selected_child, verification)
            return None
        self._mark_external_manual_navigation(memory, selected_child, verification.get("reason") or "外部地点需要人工确认", verification)
        return None

    def _verify_external_node_with_amap(self, memory: Memory, node: TreeNode, region: str, district: str) -> dict:
        cached = self._cached_external_verification(memory, node)
        if cached:
            return cached
        step = node.step
        external_id = str(node.external_resource_id or (step.external_resource_id if step else "") or "").strip()
        if not external_id and step:
            external_id = str(step.poi_id or step.restaurant_id or "").replace("amap_", "", 1)
        if not external_id or not self.amap_client.config.is_configured:
            return {"status": "soft_failed", "reason_code": "detail_unavailable", "reason": "外部详情暂不可用"}
        try:
            payload = self.amap_client.poi_detail(id=external_id, extensions="all")
        except Exception as exc:
            return {"status": "soft_failed", "reason_code": "amap_error", "reason": str(exc)}
        poi = self._first_amap_detail_poi(payload)
        if not poi:
            return {"status": "hard_failed", "reason_code": "detail_not_found", "reason": "高德未返回该地点详情"}
        if not self._amap_detail_matches_node(poi, node):
            return {"status": "hard_failed", "reason_code": "detail_mismatch", "reason": "高德返回地点与当前备选不匹配"}
        open_time = self._amap_detail_open_time(poi)
        phone = self._amap_detail_phone(poi)
        result = {
            "status": "verified" if open_time else "soft_failed",
            "reason_code": "verified" if open_time else "business_status_unknown",
            "reason": "外部地点已通过高德详情校验" if open_time else "外部地点缺少营业信息，需人工确认",
            "phone": phone,
            "address": self._amap_detail_address(poi),
            "location": str(poi.get("location") or ""),
            "open_time": open_time,
        }
        if result["status"] == "verified" and not phone:
            result["status"] = "soft_failed"
            result["reason_code"] = "phone_missing"
            result["reason"] = "外部地点缺少商家电话，需人工确认"
        self._cache_external_verification(memory, node, result)
        return result

    def _first_amap_detail_poi(self, payload: dict) -> dict | None:
        for key in ("pois", "data"):
            value = payload.get(key)
            if isinstance(value, list) and value:
                return value[0] if isinstance(value[0], dict) else None
            if isinstance(value, dict):
                pois = value.get("pois")
                if isinstance(pois, list) and pois:
                    return pois[0] if isinstance(pois[0], dict) else None
        return None

    def _amap_detail_matches_node(self, poi: dict, node: TreeNode) -> bool:
        step = node.step
        node_location = str((step.location if step else "") or "").strip()
        poi_location = str(poi.get("location") or "").strip()
        if node_location and poi_location:
            distance = self._distance_between_locations_m(node_location, poi_location)
            if distance is not None and distance > 300:
                return False
        node_name = self._normalize_location_match_text(node.title or (step.title if step else ""))
        poi_name = self._normalize_location_match_text(str(poi.get("name") or ""))
        if node_name and poi_name and self._location_text_overlap_score(node_name, poi_name) < 0.15:
            return False
        return True

    def _distance_between_locations_m(self, left: str, right: str) -> int | None:
        return self._resource_distance_m(
            {"geo": {"amap_location": left, "amap_source": "amap_around_v1"}},
            {"geo": {"amap_location": right, "amap_source": "amap_around_v1"}},
            allow_correction=False,
        )

    def _amap_detail_open_time(self, poi: dict) -> str:
        biz_ext = poi.get("biz_ext") if isinstance(poi.get("biz_ext"), dict) else {}
        business = poi.get("business") if isinstance(poi.get("business"), dict) else {}
        return str(poi.get("opentime_week") or poi.get("open_time") or biz_ext.get("open_time") or business.get("opentime_week") or business.get("open_time") or "").strip()

    def _amap_detail_phone(self, poi: dict) -> str:
        return str(poi.get("tel") or poi.get("telephone") or poi.get("phone") or "").strip()

    def _amap_detail_address(self, poi: dict) -> str:
        address = poi.get("address")
        if isinstance(address, list):
            return " ".join(str(item) for item in address if item)
        return str(address or "").strip()

    def _cached_external_verification(self, memory: Memory, node: TreeNode) -> dict | None:
        resource_id = self._external_node_resource_id(node)
        if not resource_id:
            return None
        for item in memory.read_external_resources():
            if item.get("resource_id") == resource_id and item.get("external_verification_status"):
                return {
                    "status": item.get("external_verification_status"),
                    "reason_code": item.get("external_verification_reason_code") or item.get("external_verification_status"),
                    "reason": item.get("external_verification_reason") or "",
                    "phone": item.get("external_contact_phone") or "",
                    "address": item.get("address") or "",
                    "location": (item.get("geo") or {}).get("amap_location") or item.get("location") or "",
                    "open_time": item.get("open_time") or "",
                }
        return None

    def _cache_external_verification(self, memory: Memory, node: TreeNode, verification: dict) -> None:
        step = node.step
        resource_id = self._external_node_resource_id(node)
        if not resource_id:
            return
        memory.upsert_external_resources([
            {
                "resource_id": resource_id,
                "resource_type": "restaurant" if (step and step.restaurant_id) else "poi",
                "name": node.title,
                "address": verification.get("address") or (step.address if step else ""),
                "open_time": verification.get("open_time") or "",
                "external_contact_phone": verification.get("phone") or "",
                "external_verification_status": verification.get("status"),
                "external_verification_reason_code": verification.get("reason_code"),
                "external_verification_reason": verification.get("reason"),
                "source": node.resource_source or (step.resource_source if step else "") or "amap_around_v1",
                "geo": {"amap_location": verification.get("location") or (step.location if step else ""), "amap_source": "amap_around_v1"},
            }
        ])

    def _external_node_resource_id(self, node: TreeNode) -> str:
        step = node.step
        return str((step.restaurant_id if step else "") or (step.poi_id if step else "") or node.external_resource_id or "").strip()

    def _mark_external_verified_navigation(self, memory: Memory, node: TreeNode, verification: dict) -> None:
        self._apply_external_execution_state(node, mode="external_navigation", status="verified", reason=verification.get("reason") or "", phone=verification.get("phone") or "")
        self._cache_external_verification(memory, node, verification)

    def _mark_external_manual_navigation(self, memory: Memory, node: TreeNode, reason: str, verification: dict | None = None) -> None:
        payload = verification or {"status": "soft_failed", "reason": reason, "reason_code": "manual_navigation"}
        self._apply_external_execution_state(node, mode="manual_navigation", status=str(payload.get("status") or "soft_failed"), reason=reason, phone=str(payload.get("phone") or ""))
        self._cache_external_verification(memory, node, payload)

    def _apply_external_execution_state(self, node: TreeNode, *, mode: str, status: str, reason: str, phone: str) -> None:
        node.confirmable = True
        node.confirmation_block_reason = None
        node.external_action_mode = mode
        node.external_contact_phone = phone or None
        node.external_verification_status = status
        node.external_verification_reason = reason
        if node.step:
            node.step.confirmable = True
            node.step.confirmation_block_reason = None
            node.step.external_action_mode = mode
            node.step.external_contact_phone = phone or None
            node.step.external_verification_status = status
            node.step.external_verification_reason = reason

    def _external_decision_payload(self, node: TreeNode, reason_code: str, reason: str) -> dict:
        return {
            "node_id": node.node_id,
            "title": node.title,
            "reason_code": reason_code,
            "reason": reason,
            "default_action": "keep_manual",
            "options": [
                {"action": "keep_manual", "label": "保留为人工导航"},
                {"action": "rollback", "label": "回退原节点并继续确认"},
                {"action": "cancel", "label": "取消确认"},
            ],
        }

    def _hydrate_route_for_node(
        self,
        tree: PlanTree,
        node: TreeNode,
        region: str,
        district: str,
        parsed: ParsedConstraint | None = None,
    ) -> None:
        if node.node_kind == "alternative":
            parent = tree.nodes.get(node.parent_id or "")
            if not parent:
                raise ValueError(f"alternative parent not found: {node.node_id}")
            previous_node = self._previous_visible_main_node(tree, parent.node_id)
            if not previous_node:
                raise ValueError(f"alternative previous node not found: {node.node_id}")
            node.transport_from_parent = self._transport_between_nodes(previous_node, node, region, district, parsed)
            self._sync_step_location_from_transport(node)
            next_node = self._next_visible_main_node(tree, parent.node_id)
            if next_node and next_node.step:
                node.switch_next_transport = self._transport_between_nodes(node, next_node, region, district, parsed)
                if parent.switch_next_transport is None and next_node.transport_from_parent:
                    parent.switch_next_transport = next_node.transport_from_parent.model_copy(deep=True)
            node.route_ready = True
            node.route_warning = None
            return
        parent = tree.nodes.get(node.parent_id or "")
        if not parent:
            raise ValueError(f"route parent not found: {node.node_id}")
        node.transport_from_parent = self._transport_from_map(
            parent,
            {"title": node.title, "summary": node.summary},
            node.step.model_dump(mode="json"),
            region,
            district,
            parsed,
        )
        self._sync_step_location_from_transport(node)
        node.route_ready = True
        node.route_warning = None

    def _transport_between_nodes(
        self,
        origin_node: TreeNode,
        destination_node: TreeNode,
        region: str,
        district: str,
        parsed: ParsedConstraint | None = None,
    ) -> TransportInfo:
        step = destination_node.step
        step_payload = step.model_dump(mode="json") if step else {}
        destination = {
            "poi_id": step.poi_id if step else None,
            "restaurant_id": step.restaurant_id if step else None,
            "resource_id": (step.poi_id or step.restaurant_id or step.external_resource_id) if step else None,
            "location": step.location if step else None,
            "address": step.address if step else None,
            "type": self._route_resource_type(step.type if step else "area"),
            "title": step.title if step else destination_node.title,
            "detail": step.detail if step else destination_node.summary,
        }
        return self._cached_transport_estimate(
            self._route_place_from_node(origin_node, parsed=parsed, district=district),
            destination,
            region,
            district,
            str(step_payload.get("time") or ""),
            self._planner_weather_context(region, district, parsed),
        )

    def _cached_transport_estimate(
        self,
        origin: dict,
        destination: dict,
        region: str,
        district: str,
        start_time: str,
        weather_context: dict | None,
    ) -> TransportInfo:
        cache_key = self._route_estimate_cache_key(origin, destination, region, district, start_time, weather_context)
        cached = self._route_estimate_cache.get(cache_key)
        if cached:
            return cached.model_copy(deep=True)
        route = self.tools.estimate_route(
            origin=origin,
            destination=destination,
            region=region,
            district=district,
            start_time=start_time,
            weather_context=weather_context,
        )
        transport = TransportInfo.model_validate(route)
        self._route_estimate_cache[cache_key] = transport.model_copy(deep=True)
        return transport

    def _route_estimate_cache_key(
        self,
        origin: dict,
        destination: dict,
        region: str,
        district: str,
        start_time: str,
        weather_context: dict | None,
    ) -> str:
        weather_signature = ""
        if weather_context:
            current = weather_context.get("current") or {}
            weather_signature = f"{weather_context.get('risk_level') or ''}:{current.get('weather') or ''}:{current.get('rain_probability') or ''}"
        return "|".join([
            region or "",
            district or "",
            start_time or "",
            self._route_place_signature(origin),
            self._route_place_signature(destination),
            weather_signature,
        ])

    def _route_place_signature(self, place: dict | None) -> str:
        item = place or {}
        for key in ("poi_id", "restaurant_id", "resource_id"):
            if item.get(key):
                return f"{key}:{item.get(key)}"
        return "|".join(str(item.get(key) or "") for key in ("type", "title", "name"))

    def _sync_step_location_from_transport(self, node: TreeNode) -> None:
        if not node.step or not node.transport_from_parent or not node.transport_from_parent.destination_location:
            return
        node.step.location = node.transport_from_parent.destination_location

    def _planner_weather_context(self, region: str, district: str, parsed: ParsedConstraint | None = None) -> dict | None:
        if parsed and parsed.weather_context and parsed.weather_context.get("current"):
            return parsed.weather_context
        if not parsed:
            return None
        return self.tools.get_weather_forecast(
            region=region,
            district=district,
            time=parsed.start_time,
            date=parsed.target_date,
        )

    def _route_place_from_node(self, node: TreeNode, parsed: ParsedConstraint | None = None, district: str | None = None) -> dict:
        step = node.step
        if not step and node.parent_id is None:
            origin_label = self._display_location_label(getattr(parsed, "district", None) or district or self.config.agent.default_district, district)
            return {
                "type": "area",
                "title": origin_label,
                "name": origin_label,
            }
        return {
            "poi_id": step.poi_id if step else None,
            "restaurant_id": step.restaurant_id if step else None,
            "resource_id": (step.poi_id or step.restaurant_id or step.external_resource_id) if step else None,
            "location": step.location if step else None,
            "address": step.address if step else None,
            "type": self._route_resource_type(step.type if step else "area"),
            "title": step.title if step else node.title,
            "detail": step.detail if step else node.summary,
        }

    def _start_location(self, request: PlanRequest, parsed, profile: dict, district: str) -> str:
        form_location = request.form_data.get("start_location")
        if form_location:
            return self._display_location_label(str(form_location), district)
        parsed_location_district = self._district_code_from_text(getattr(parsed, "location", None))
        if parsed_location_district:
            return self._display_location_label(parsed_location_district, district)
        preferences = profile.get("preferences") or {}
        memory_location = preferences.get("home_address") or preferences.get("start_location") or preferences.get("address")
        if memory_location:
            return self._display_location_label(str(memory_location), district)
        return self._display_location_label(district, district)

    def _display_location_label(self, value: str, district: str | None = None) -> str:
        text = str(value or "").strip()
        lowered = text.lower()
        labels = {
            "tianhe": "天河",
            "guangzhou tianhe": "天河",
            "yuexiu": "越秀",
            "guangzhou yuexiu": "越秀",
            "panyu": "番禺",
            "guangzhou panyu": "番禺",
            "haizhu": "海珠",
            "guangzhou haizhu": "海珠",
            "baiyun": "白云",
            "guangzhou baiyun": "白云",
            "tianhe": "天河",
            "guangzhou tianhe": "天河",
            "yuexiu": "越秀",
            "guangzhou yuexiu": "越秀",
            "haizhu": "海珠",
            "guangzhou haizhu": "海珠",
        }
        if lowered in {"all", "guangzhou all", "不限", "不限定", "不限区"}:
            return "广州全城"
        if lowered in labels:
            return labels[lowered]
        if text:
            return text
        return labels.get(str(district or "").lower(), str(district or "当前位置"))

    def _scene_label(self, scene_type: str | None) -> str:
        return {
            "family": "家庭",
            "friends": "朋友",
            "solo": "独处",
            "couple": "约会",
        }.get(scene_type or "", "周末")

    def _plan_title(self, parsed: ParsedConstraint, start_location: str) -> str:
        region = self._region_title(getattr(parsed, "region", None) or self.config.agent.default_region)
        district = self._display_location_label(getattr(parsed, "district", None) or self.config.agent.default_district)
        scene = self._scene_label(parsed.scene_type)
        start_time = self._normalize_clock(parsed.start_time or "")
        if parsed.scene_type == "couple" and start_time >= "17:00":
            theme = "晚餐约会"
        elif parsed.scene_type == "family":
            theme = "亲子行程"
        elif parsed.scene_type == "friends":
            theme = "聚会行程"
        elif parsed.scene_type == "solo":
            theme = "独处行程"
        else:
            theme = f"{scene}行程"
        area = district if district and district != region else region
        if start_location and self._district_code_from_text(start_location) and start_location not in {area, region, district}:
            area = start_location
        return f"{area}{theme}"[:30]

    def _refresh_root_title_from_tree(self, tree: PlanTree, parsed: ParsedConstraint, start_location: str = "") -> None:
        root = tree.nodes.get(tree.root_node_id)
        if not root:
            return
        actual_district = self._actual_tree_district(tree)
        if actual_district:
            parsed.district = actual_district
        root.title = self._plan_title(parsed, start_location)

    def _actual_tree_district(self, tree: PlanTree) -> str | None:
        for node_id in tree.main_node_ids:
            node = tree.nodes.get(node_id)
            if not node or not node.step:
                continue
            resource = self._resource_by_step_payload(node.step.model_dump(mode="json"))
            if resource and resource.get("district"):
                return str(resource["district"])
        return None

    def _region_title(self, region: str | None) -> str:
        labels = {
            "guangzhou": "广州",
            "beijing": "北京",
        }
        text = str(region or "").strip()
        return labels.get(text.lower(), text or "当前城市")

    def _child_node_id(self, parent_node_id: str, index: int) -> str:
        if parent_node_id == "n_root":
            return f"n_{index + 1:03d}"
        return f"{parent_node_id}_{index + 1:02d}"

    def _save_hydrated_routes(
        self,
        memory,
        plan_id: str,
        snapshot: dict,
        tree: PlanTree,
        node_ids: list[str],
        metric,
    ) -> PlanTree:
        with memory.plan_lock(plan_id):
            latest_snapshot = memory.read_plan_snapshot(plan_id) or snapshot
            latest_tree = PlanTree.model_validate(latest_snapshot["tree"])
            for node_id in node_ids:
                hydrated_node = tree.nodes.get(node_id)
                latest_node = latest_tree.nodes.get(node_id)
                if latest_node and hydrated_node and hydrated_node.transport_from_parent:
                    latest_node.transport_from_parent = hydrated_node.transport_from_parent
                    latest_node.switch_next_transport = hydrated_node.switch_next_transport
                    latest_node.route_ready = hydrated_node.route_ready
                    latest_node.route_warning = hydrated_node.route_warning
                    if latest_node.step and hydrated_node.step:
                        latest_node.step.location = hydrated_node.step.location
                if latest_node and hydrated_node and hydrated_node.node_kind == "alternative":
                    parent = latest_tree.nodes.get(hydrated_node.parent_id or "")
                    hydrated_parent = tree.nodes.get(hydrated_node.parent_id or "")
                    if parent and hydrated_parent:
                        parent.switch_next_transport = hydrated_parent.switch_next_transport
            latest_tree.updated_at = datetime.now().isoformat()
            latest_snapshot["tree"] = latest_tree.model_dump(mode="json")
            if metric is not None:
                latest_snapshot.setdefault("generation_metrics", [])
                latest_snapshot["generation_metrics"].append(metric.model_dump(mode="json"))
            memory.save_plan_snapshot(plan_id, latest_snapshot)
            return latest_tree

    def _merge_existing_alternatives(self, latest_tree: PlanTree, target_tree: PlanTree) -> None:
        for node_id in target_tree.main_node_ids:
            latest_node = latest_tree.nodes.get(node_id)
            target_node = target_tree.nodes.get(node_id)
            if not latest_node or not target_node or not latest_node.children_ids:
                continue
            alternative_child_ids = [
                child_id
                for child_id in latest_node.children_ids
                if latest_tree.nodes.get(child_id)
                and latest_tree.nodes[child_id].node_kind == "alternative"
            ]
            if not alternative_child_ids:
                continue
            target_node.children_ids = alternative_child_ids
            target_node.selected_child_index = latest_node.selected_child_index
            for child_id in alternative_child_ids:
                target_tree.nodes[child_id] = latest_tree.nodes[child_id]

    def _route_hydration_node_ids(self, tree: PlanTree, target_node_id: str | None = None) -> list[str]:
        if target_node_id:
            return [target_node_id] if target_node_id in tree.nodes else []
        node_ids: list[str] = []
        for main_id in tree.main_node_ids:
            if main_id in tree.nodes:
                node_ids.append(main_id)
            main_node = tree.nodes.get(main_id)
            for child_id in main_node.children_ids if main_node else []:
                if child_id in tree.nodes:
                    node_ids.append(child_id)
        return node_ids

    def _linearize_tree_timeline(self, tree: PlanTree, parsed: ParsedConstraint | None = None) -> list[PlanStep]:
        entries = []
        cursor = self._normalize_clock(getattr(parsed, "start_time", None) or self.config.agent.default_start_time)
        node_ids = tree.main_node_ids or tree.selected_path[1:]
        for node_id in node_ids:
            base_node = tree.nodes[node_id]
            node = self._resolved_main_node(tree, base_node)
            if node.transport_from_parent:
                entries.append({
                    "type": "transport",
                    "node": node,
                    "duration": self._transport_duration(node.transport_from_parent),
                })
            if node.step:
                options = self._options_for_parent(tree, base_node.node_id)
                entries.append({
                    "type": "step",
                    "node": node,
                    "step": node.step,
                    "options": options,
                    "duration": self._step_base_duration(node.step),
                })
        if self._selected_path_is_complete(tree):
            self._extend_schedule_entries(entries, parsed)

        timeline = []
        for entry in entries:
            if entry["type"] == "transport":
                transport_step = self._transport_step_for_node(entry["node"], cursor, entry["duration"])
                timeline.append(transport_step)
                cursor = self._time_end(transport_step.time) or cursor
            else:
                step = self._step_with_time(entry["step"], entry["node"].node_id, cursor, entry["options"], entry["duration"])
                timeline.append(step)
                cursor = self._time_end(step.time) or cursor
        return timeline

    def _resolved_main_node(self, tree: PlanTree, node: TreeNode) -> TreeNode:
        if node.selected_child_index is None:
            return node
        selected_index = int(node.selected_child_index)
        if not node.children_ids:
            return node
        if selected_index < 0 or selected_index >= len(node.children_ids):
            return node
        selected_id = node.children_ids[selected_index]
        selected = tree.nodes.get(selected_id)
        return selected if selected else node

    def _options_for_parent(self, tree: PlanTree, parent_node_id: str) -> list[TimelineOption]:
        parent = tree.nodes.get(parent_node_id)
        if not parent:
            return []
        if not parent.children_ids:
            return []
        options = [
            TimelineOption(
                node_id=parent.node_id,
                child_index=-1,
                title=parent.title,
                summary=self._public_plan_text(parent.summary),
                parent_node_id=parent.parent_id,
                external_resource_id=parent.external_resource_id,
                resource_source=parent.resource_source,
                confirmable=parent.confirmable,
                confirmation_block_reason=parent.confirmation_block_reason,
                transport_from_parent=parent.transport_from_parent,
                switch_next_transport=parent.switch_next_transport,
                route_ready=parent.route_ready,
                route_warning=parent.route_warning,
            )
        ]
        options.extend([
            TimelineOption(
                node_id=tree.nodes[child_id].node_id,
                child_index=tree.nodes[child_id].child_index or 0,
                title=tree.nodes[child_id].title,
                summary=self._public_plan_text(tree.nodes[child_id].summary),
                parent_node_id=parent.node_id,
                external_resource_id=tree.nodes[child_id].external_resource_id,
                resource_source=tree.nodes[child_id].resource_source,
                confirmable=tree.nodes[child_id].confirmable,
                confirmation_block_reason=tree.nodes[child_id].confirmation_block_reason,
                transport_from_parent=tree.nodes[child_id].transport_from_parent,
                switch_next_transport=tree.nodes[child_id].switch_next_transport,
                route_ready=tree.nodes[child_id].route_ready,
                route_warning=tree.nodes[child_id].route_warning,
            )
            for child_id in parent.children_ids
            if child_id in tree.nodes
        ])
        return options

    def _transport_step_for_node(self, node: TreeNode, start_time: str = "", duration_minutes: int | None = None) -> PlanStep:
        transport = node.transport_from_parent
        option = self._recommended_transport_option(transport)
        detail = self._transport_option_detail(option) if option else "交通方案待确认"
        return PlanStep(
            step_id=f"t_{node.node_id.removeprefix('n_')}",
            node_id=f"{node.node_id}:transport",
            time=self._time_range(start_time, duration_minutes if duration_minutes is not None else (option.duration_minutes if option else 0)),
            type="transport",
            title=f"前往{node.title}",
            detail=detail,
            estimated_cost=int(option.estimated_cost or 0) if option else 0,
            transport_from_parent=transport,
        )

    def _recommended_transport_option(self, transport: TransportInfo | None) -> TransportModeOption | None:
        if not transport or not transport.options:
            return None
        for option in transport.options:
            if option.mode == transport.recommended_mode or option.is_recommended:
                return option
        return transport.options[0]

    def _transport_option_detail(self, option: TransportModeOption) -> str:
        mode_labels = {"taxi": "打车", "walk": "步行", "metro": "地铁", "bus": "公交", "drive": "自驾"}
        traffic_labels = {"low": "路况顺畅", "medium": "车流适中", "high": "拥堵较高"}
        label = mode_labels.get(option.mode, option.mode)
        detail = f"{label} {option.distance_km}km · 约{option.duration_minutes}分钟"
        if option.traffic_level:
            detail = f"{detail} · {traffic_labels.get(option.traffic_level, option.traffic_level)}"
        if option.route_summary:
            detail = f"{detail} · {self._public_transport_text(option.route_summary)}"
        return detail

    def _public_transport_text(self, value: str) -> str:
        text = str(value or "")
        replacements = {
            "适合作为高德失败时的降级路线": "适合作为时间预估参考",
            "高德失败时的降级路线": "本地路网估算路线",
            "高德失败": "",
            "降级路线": "参考路线",
            "fallback": "",
        }
        for source, target in replacements.items():
            text = text.replace(source, target)
        text = re.sub(r"demo_map_v\d+", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s+([。，；：、])", r"\1", text)
        text = re.sub(r"\s{2,}", " ", text)
        return text.strip(" ·-，,。")

    def _public_plan_text(self, value: str) -> str:
        text = str(value or "")
        for source, target in PUBLIC_TEXT_REPLACEMENTS.items():
            text = text.replace(source, target)
        text = re.sub(r"\b(LLM|demo_map|fallback)\b", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s+([。，；：、])", r"\1", text)
        text = re.sub(r"\s{2,}", " ", text)
        return text.strip()

    def _meal_insert_detail(self, slot: str, parsed: ParsedConstraint | None = None) -> str:
        meal_label = "午餐" if slot == "lunch" else "晚餐"
        diet_terms = [str(term).strip() for term in getattr(parsed, "diet_preferences", []) if str(term).strip()] if parsed else []
        if diet_terms:
            return f"已为本次行程补充{'、'.join(diet_terms[:2])}{meal_label}安排，保证行程覆盖用餐时间和明确菜系偏好。"
        return f"已为本次行程补充{meal_label}安排，保证行程覆盖用餐时间。"

    def _step_with_time(self, step: PlanStep, node_id: str, cursor: str, options: list[TimelineOption], duration_minutes: int | None = None) -> PlanStep:
        start_time = self._scheduled_step_start(step, cursor)
        next_time = self._time_range(start_time, duration_minutes if duration_minutes is not None else self._step_base_duration(step))
        updated = step.model_copy(update={"node_id": node_id, "time": next_time, "options": options}, deep=True)
        resource = self._resource_by_step(updated)
        if not resource:
            return updated
        if resource.get("restaurant_id"):
            return updated.model_copy(update={"restaurant_id": resource.get("restaurant_id")}, deep=True)
        if resource.get("poi_id"):
            return updated.model_copy(update={"poi_id": resource.get("poi_id")}, deep=True)
        return updated

    def _selected_path_is_complete(self, tree: PlanTree) -> bool:
        if tree.main_node_ids:
            return len(tree.main_node_ids) >= min(5, tree.max_depth)
        if not tree.selected_path:
            return False
        leaf = tree.nodes.get(tree.selected_path[-1])
        return bool(leaf and leaf.depth >= tree.max_depth)

    def _target_plan_minutes(self, parsed: ParsedConstraint | None) -> int:
        duration_hours = getattr(parsed, "duration_hours", None)
        try:
            hours = float(duration_hours or 0)
        except (TypeError, ValueError):
            return 0
        return int(hours * 60) if hours > 0 else 0

    def _extend_schedule_entries(self, entries: list[dict], parsed: ParsedConstraint | None) -> None:
        target = self._target_plan_minutes(parsed)
        if target <= 0:
            return
        total = sum(max(0, int(entry.get("duration") or 0)) for entry in entries)
        remaining = target - total
        if remaining <= 0:
            return

        candidates = [
            {
                "entry": entry,
                "capacity": self._extension_capacity(entry.get("step")),
                "priority": self._extension_priority(entry.get("step")),
            }
            for entry in entries
            if entry.get("type") == "step"
        ]
        candidates = [item for item in candidates if item["capacity"] > 0 and item["priority"] > 0]
        if not candidates:
            return
        candidates.sort(key=lambda item: item["priority"], reverse=True)

        chunk = 15
        while remaining > 0 and any(item["capacity"] > 0 for item in candidates):
            progressed = False
            for item in candidates:
                if remaining <= 0:
                    break
                if item["capacity"] <= 0:
                    continue
                addition = min(chunk, item["capacity"], remaining)
                item["entry"]["duration"] = int(item["entry"].get("duration") or 0) + addition
                item["capacity"] -= addition
                remaining -= addition
                progressed = True
            if not progressed:
                break

        if remaining > 0:
            best = candidates[0]["entry"]
            best["duration"] = int(best.get("duration") or 0) + remaining

    def _extension_capacity(self, step: PlanStep | None) -> int:
        if not step:
            return 0
        text = f"{step.title} {step.detail}".lower()
        if step.type in {"restaurant", "meal"}:
            return 45
        if step.type != "activity":
            return 0
        if any(keyword in text for keyword in ["咖啡", "书店", "散步", "逛", "公园", "展", "乐园", "博物馆", "阅读", "放松"]):
            return 180
        return 120

    def _extension_priority(self, step: PlanStep | None) -> int:
        if not step:
            return 0
        text = f"{step.title} {step.detail}".lower()
        if step.type == "activity":
            if any(keyword in text for keyword in ["咖啡", "书店", "散步", "逛", "公园", "展", "乐园", "博物馆", "阅读", "放松"]):
                return 4
            return 3
        if step.type in {"restaurant", "meal"}:
            return 1
        if step.type == "meal":
            return 1
        return 0

    def _step_base_duration(self, step: PlanStep) -> int:
        existing = self._time_duration(step.time)
        return existing if existing > 0 else self._default_step_duration(step.type)

    def _transport_duration(self, transport: TransportInfo | None) -> int:
        option = self._recommended_transport_option(transport)
        return int(option.duration_minutes or 0) if option else 0

    def _default_step_duration(self, step_type: str) -> int:
        if step_type in {"restaurant", "meal"}:
            return 90
        if step_type == "transport":
            return 15
        return 75

    def _scheduled_step_start(self, step: PlanStep, cursor: str) -> str:
        start = self._normalize_clock(cursor)
        if step.type != "meal":
            return start
        explicit = self._normalize_clock(step.time)
        slot = step.meal_slot or "dinner"
        window_start, window_end, fallback = ("11:30", "13:30", "12:00") if slot == "lunch" else ("17:30", "19:30", "18:00")
        preferred = explicit or fallback
        if window_start <= preferred <= window_end and (not start or start <= window_end):
            return preferred if not start or preferred >= start else start
        if not start:
            return fallback
        if start < window_start:
            return fallback
        if start <= window_end:
            return start
        return start

    def _normalize_step_type(self, value: str | None) -> str:
        step_type = str(value or "activity").lower()
        return step_type if step_type in {"transport", "activity", "restaurant", "meal", "delivery", "message"} else "activity"

    def _route_resource_type(self, value: str | None) -> str:
        return "restaurant" if self._normalize_step_type(value) == "meal" else self._normalize_step_type(value)

    def _time_range(self, start: str, minutes: int | float | None) -> str:
        start_time = self._normalize_clock(start)
        duration = int(minutes or 0)
        if not start_time:
            return ""
        if duration <= 0:
            return f"{start_time}-{start_time}"
        return f"{start_time}-{self._shift_clock(start_time, duration)}"

    def _time_end(self, value: str | None) -> str:
        text = str(value or "").strip()
        if "-" in text:
            return self._normalize_clock(text.split("-", 1)[1])
        return ""

    def _time_duration(self, value: str | None) -> int:
        text = str(value or "").strip()
        if "-" not in text:
            return 0
        start = self._normalize_clock(text.split("-", 1)[0])
        end = self._normalize_clock(text.split("-", 1)[1])
        if not start or not end:
            return 0
        start_minutes = self._clock_to_minutes(start)
        end_minutes = self._clock_to_minutes(end)
        if end_minutes < start_minutes:
            end_minutes += 1440
        return max(0, end_minutes - start_minutes)

    def _clock_to_minutes(self, value: str | None) -> int | None:
        normalized = self._normalize_clock(value)
        if not normalized:
            return None
        hours, minutes = [int(part) for part in normalized.split(":", 1)]
        return hours * 60 + minutes

    def _normalize_clock(self, value: str | None) -> str:
        text = str(value or "").strip()
        if "-" in text:
            text = text.split("-", 1)[0].strip()
        match = re.match(r"^(\d{1,2}):(\d{2})$", text)
        if not match:
            return ""
        hours = int(match.group(1)) % 24
        minutes = max(0, min(59, int(match.group(2))))
        return f"{hours:02d}:{minutes:02d}"

    def _shift_clock(self, value: str, delta_minutes: int) -> str:
        start = self._normalize_clock(value)
        if not start:
            return ""
        hours, minutes = [int(part) for part in start.split(":", 1)]
        total = (hours * 60 + minutes + int(delta_minutes)) % 1440
        return f"{total // 60:02d}:{total % 60:02d}"

    def _first_decision_step(self, timeline: list[PlanStep]) -> PlanStep | None:
        return next((step for step in timeline if step.type != "transport"), None)

    def _transport_from_candidate(self, timeline: list[PlanStep], index: int) -> TransportInfo:
        decision = self._first_decision_step(timeline)
        destination = {
            "poi_id": decision.poi_id if decision else None,
            "restaurant_id": decision.restaurant_id if decision else None,
            "type": self._route_resource_type(decision.type if decision else "activity"),
            "title": decision.title if decision else self._direction_hint(index),
            "detail": decision.detail if decision else "",
        }
        route = self.tools.estimate_route(
            origin=self.config.agent.default_district,
            destination=destination,
            region=self.config.agent.default_region,
            district=self.config.agent.default_district,
            start_time=decision.time if decision else None,
        )
        return TransportInfo.model_validate(route)

    def _direction_hint(self, index: int) -> str:
        return ["稳妥低风险方向", "体验差异化方向", "预算与距离平衡方向"][index % 3]

    def _differentiation(self, candidate, index: int) -> str:
        if candidate.score_breakdown:
            return f"综合分 {candidate.score}，侧重{self._direction_hint(index)}"
        return self._direction_hint(index)

    def _timeline_with_tree_options(self, raw_timeline: list, nodes: list[TreeNode]) -> list[PlanStep]:
        options = [
            TimelineOption(
                node_id=node.node_id,
                child_index=node.child_index or 0,
                title=node.title,
                summary=node.summary,
                transport_from_parent=node.transport_from_parent,
            )
            for node in nodes
            if node.parent_id == "n_root"
        ]
        timeline = [
            step if isinstance(step, PlanStep) else PlanStep.model_validate(step)
            for step in raw_timeline
        ]
        return [
            step.model_copy(update={"options": options}) if step.type in {"activity", "restaurant", "meal"} and not step.options else step
            for step in timeline
        ]

    def _memory_for_request(self, user_id: str | None) -> Memory:
        return self._memory(
            self.config.agent.default_region,
            self.config.agent.default_district,
            user_id or self.config.agent.default_user_id,
        )

    def _memory_for_memory_request(self, request: MemoryUpdateRequest) -> Memory:
        user = self._known_user(request.user_id)
        return self._account_profile_memory(
            request.region or (user or {}).get("region") or self.config.agent.default_region,
            request.user_id,
            fallback_district=self._normalize_district(request.district, fallback=(user or {}).get("district")),
            user=user,
        )

    def _known_user(self, user_id: str | None) -> dict | None:
        if not user_id:
            return None
        return self.tools.get_public_user(user_id) or self.account_store.get_public_user(user_id)

    def _account_profile_memory(
        self,
        region: str,
        user_id: str | None,
        fallback_district: str | None = None,
        user: dict | None = None,
    ) -> Memory:
        user_id = user_id or self.config.agent.default_user_id
        user = user or self._known_user(user_id)
        normalized_region = region or (user or {}).get("region") or self.config.agent.default_region
        memory = self._memory(normalized_region, "all", user_id)
        self._ensure_account_global_memory(memory, normalized_region, user_id, fallback_district, user)
        return memory

    def _ensure_account_global_memory(
        self,
        memory: Memory,
        region: str,
        user_id: str,
        fallback_district: str | None,
        user: dict | None,
    ) -> None:
        fallback = self._normalize_district(fallback_district, fallback=(user or {}).get("district"))
        global_preferences_missing = not memory._preferences_json_path().exists()
        fallback_memory = self._memory(region, fallback, user_id) if fallback and fallback != "all" else None
        can_migrate_fallback = bool(
            global_preferences_missing
            and fallback_memory
            and fallback_memory._preferences_json_path().exists()
        )
        if user:
            memory.seed_from_demo_user(user)
        else:
            memory._ensure_user_files()
        if not can_migrate_fallback or not fallback_memory:
            return
        fallback_profile = fallback_memory.read_frontend_profile(user)
        memory.update_frontend_preferences(fallback_profile.get("preferences") or {})
        memory.update_style(fallback_profile.get("style") or {})
        privacy = fallback_profile.get("privacy") or {}
        memory.update_privacy(privacy.get("memory_paused"), privacy.get("local_only"))

    def _memory(self, region: str, district: str, user_id: str | None) -> Memory:
        return Memory(self.config.memory.base_dir, region, district, user_id or self.config.agent.default_user_id)

    def _load_external_resources(self, memory: Memory) -> None:
        self._merge_external_resources(memory.read_external_resources())

    def _register_external_resources(self, memory: Memory, resources: list[dict]) -> None:
        memory.upsert_external_resources([self._external_registry_payload(item) for item in resources])
        self._merge_external_resources(resources)

    def _persist_external_store_resources(self, memory: Memory) -> None:
        resources = [
            item
            for item in [*self.tools.store.pois, *self.tools.store.restaurants]
            if str(item.get("source") or item.get("resource_source") or "") in {"amap_place_text_v1", "amap_around_v1"}
            and str(item.get("resource_id") or item.get("poi_id") or item.get("restaurant_id") or "").strip()
        ]
        if resources:
            self._register_external_resources(memory, resources)

    def _external_registry_payload(self, resource: dict) -> dict:
        return self._normalize_external_store_resource(resource)

    def _merge_external_resources(self, resources: list[dict]) -> None:
        for item in resources:
            if not isinstance(item, dict):
                continue
            normalized = self._normalize_external_store_resource(item)
            resource_id = str(normalized.get("resource_id") or "").strip()
            if not resource_id:
                continue
            if normalized.get("resource_type") == "restaurant":
                self._upsert_external_store_item(self.tools.store.restaurants, "restaurant_id", normalized)
            else:
                self._upsert_external_store_item(self.tools.store.pois, "poi_id", normalized)

    def _normalize_external_store_resource(self, resource: dict) -> dict:
        normalized = dict(resource)
        is_restaurant = normalized.get("resource_type") == "restaurant" or bool(normalized.get("restaurant_id") and not normalized.get("poi_id"))
        resource_id = str(normalized.get("resource_id") or normalized.get("restaurant_id") or normalized.get("poi_id") or "").strip()
        if not resource_id:
            return {}
        source = normalized.get("source") or normalized.get("resource_source") or "amap_around_v1"
        normalized.update({"resource_id": resource_id, "source": source, "resource_source": source, "confirmable": bool(normalized.get("confirmable", False))})
        normalized.setdefault("region", self.config.agent.default_region)
        normalized.setdefault("district", self.config.agent.default_district)
        normalized.setdefault("name", normalized.get("title") or resource_id)
        normalized.setdefault("category", "")
        normalized.setdefault("address", "")
        normalized.setdefault("current_available", True)
        normalized["tags"] = self._external_list(normalized.get("tags"))
        normalized["alias"] = self._external_list(normalized.get("alias")) or [str(normalized.get("name") or resource_id)]
        normalized["geo"] = self._normalize_external_geo(normalized)
        if is_restaurant:
            return self._normalize_external_restaurant(normalized)
        return self._normalize_external_poi(normalized)

    def _normalize_external_poi(self, resource: dict) -> dict:
        resource.setdefault("poi_id", resource["resource_id"])
        resource["resource_type"] = "poi"
        resource["suitable_for"] = self._external_list(resource.get("suitable_for")) or ["family", "friends", "solo", "couple"]
        resource.setdefault("rating_score", 0)
        resource.setdefault("rating_count", 0)
        resource.setdefault("ticket_price", self._safe_int(resource.get("avg_price") or resource.get("ticket_price")))
        return resource

    def _normalize_external_restaurant(self, resource: dict) -> dict:
        resource.setdefault("restaurant_id", resource["resource_id"])
        resource["resource_type"] = "restaurant"
        resource.setdefault("child_friendly", False)
        resource["max_party_size"] = max(self._safe_int(resource.get("max_party_size")), 2)
        resource["meal_slots"] = self._external_list(resource.get("meal_slots")) or ["lunch", "dinner"]
        resource["dietary_options"] = self._external_list(resource.get("dietary_options"))
        resource["business_line"] = self._external_list(resource.get("business_line"))
        resource.setdefault("cuisine", "本地餐厅")
        resource.setdefault("rating_score", 0)
        resource.setdefault("rating_count", 0)
        return resource

    def _normalize_external_geo(self, resource: dict) -> dict:
        geo = dict(resource.get("geo") or {})
        location = str(geo.get("amap_location") or geo.get("location") or resource.get("location") or "").strip()
        if location:
            geo.setdefault("amap_location", location)
            geo.setdefault("location", location)
        geo.setdefault("amap_source", resource.get("resource_source") or resource.get("source") or "amap_around_v1")
        geo.setdefault("city", resource.get("region") or self.config.agent.default_region)
        geo.setdefault("district", resource.get("district") or self.config.agent.default_district)
        return geo

    def _external_list(self, value: object) -> list:
        if isinstance(value, list):
            return [item for item in value if item not in (None, "")]
        if isinstance(value, tuple | set):
            return [item for item in value if item not in (None, "")]
        if value in (None, ""):
            return []
        return [value]

    def _upsert_external_store_item(self, items: list[dict], id_key: str, normalized: dict) -> None:
        resource_id = normalized[id_key]
        for existing in items:
            if existing.get(id_key) == resource_id:
                existing.update({key: value for key, value in normalized.items() if value not in (None, "")})
                return
        items.append(normalized)

    def _auth_user_payload(self, user: dict) -> dict:
        return {
            "user_id": user.get("user_id"),
            "account": user.get("account"),
            "display_name": user.get("display_name"),
            "avatar_text": user.get("avatar_text"),
            "account_style_label": user.get("account_style_label"),
            "behavior_profile": user.get("behavior_profile"),
            "onboarding_completed": user.get("onboarding_completed", True),
            "region": user.get("region"),
            "district": user.get("district"),
            "city_name": user.get("city_name"),
            "district_name": user.get("district_name"),
            "joined_at": user.get("joined_at"),
        }

    def _district_from_request(self, request: PlanRequest) -> str:
        location = str(request.form_data.get("location") or request.raw_text or "").lower()
        explicit = self._district_code_from_text(location)
        if explicit:
            return explicit
        return self.config.agent.default_district

    def _district_code_from_text(self, value: str | None) -> str | None:
        location = str(value or "").lower()
        district_aliases = {
            "tianhe": ("tianhe", "天河"),
            "yuexiu": ("yuexiu", "越秀"),
            "panyu": ("panyu", "番禺"),
            "haizhu": ("haizhu", "海珠"),
            "baiyun": ("baiyun", "白云"),
            "yuexiu": ("yuexiu", "越秀"),
            "haizhu": ("haizhu", "海珠"),
        }
        for district, aliases in district_aliases.items():
            if any(alias in location for alias in aliases):
                return district
        return None

    def _normalize_district(self, district: str | None, fallback: str | None = None) -> str:
        value = str(district if district is not None else fallback or self.config.agent.default_district).strip()
        if value.lower() in {"", "all", "any", "unlimited", "不限", "不限定", "不限区"}:
            return "all"
        return value
