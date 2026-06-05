from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


SceneType = Literal["family", "friends", "solo", "couple"]
BudgetLevel = Literal["low", "medium", "high"]


SCENE_ANALYSIS_DIRECTIONS = [
    ("party_composition", "同行人群结构"),
    ("age_and_physical_condition", "年龄与体力状态"),
    ("time_window", "时间窗口"),
    ("location_anchor", "出发地与目的地锚点"),
    ("distance_tolerance", "距离与通勤容忍度"),
    ("budget_sensitivity", "预算敏感度"),
    ("dietary_constraints", "饮食限制"),
    ("activity_intensity", "活动强度"),
    ("weather_dependency", "天气依赖"),
    ("indoor_outdoor_preference", "室内外偏好"),
    ("crowd_tolerance", "拥挤容忍度"),
    ("queue_tolerance", "排队容忍度"),
    ("reservation_need", "预约必要性"),
    ("accessibility_need", "无障碍与便利性"),
    ("novelty_preference", "新鲜感偏好"),
    ("risk_and_fallback", "风险与备选空间"),
]


class SceneAnalysisDimension(BaseModel):
    dimension: str
    label: str
    signal: str = ""
    priority: int = 50


def default_scene_analysis() -> list[SceneAnalysisDimension]:
    return [
        SceneAnalysisDimension(dimension=dimension, label=label)
        for dimension, label in SCENE_ANALYSIS_DIRECTIONS
    ]


class Member(BaseModel):
    role: str
    age: int | None = None
    diet: str | None = None


class PlanRequest(BaseModel):
    user_id: str = "u_001"
    raw_text: str = ""
    form_data: dict[str, Any] = Field(default_factory=dict)
    region: str | None = None
    district: str | None = None


class AuthLoginRequest(BaseModel):
    account: str
    password: str
    region: str | None = None
    district: str | None = None


class AuthRegisterRequest(BaseModel):
    account: str
    password: str
    display_name: str
    region: str | None = None
    district: str | None = None


class AuthLogoutRequest(BaseModel):
    user_id: str = "u_001"


class AuthSession(BaseModel):
    access_token: str = ""
    expires_at: str = ""


class AuthResponse(BaseModel):
    user: dict[str, Any]
    session: AuthSession
    memory_profile: dict[str, Any] | None = None
    requires_onboarding: bool = False


class MemoryUserRequest(BaseModel):
    user_id: str
    region: str | None = None
    district: str | None = None


class MemoryUpdateRequest(BaseModel):
    user_id: str
    region: str | None = None
    district: str | None = None
    preferences: dict[str, list[str]] | None = None
    style: dict[str, Any] | None = None
    memory_paused: bool | None = None
    local_only: bool | None = None
    history_id: str | None = None
    text: str | None = None
    scope: str | None = None


class OnboardingQuestionnaireRequest(BaseModel):
    user_id: str
    region: str | None = None
    district: str | None = None
    answers: dict[str, str] = Field(default_factory=dict)


class BehaviorAxisScore(BaseModel):
    key: str
    label: str
    low_label: str
    high_label: str
    value: int = 50
    evidence: list[str] = Field(default_factory=list)


class BehaviorTypeProfile(BaseModel):
    code: str = "QFNA"
    type_name: str = "稳行策划型"
    confidence: int = 50
    axes: list[BehaviorAxisScore] = Field(default_factory=list)
    summary: str = ""
    matching_hint: str = ""
    evidence: list[str] = Field(default_factory=list)


class QuestionOption(BaseModel):
    value: str
    label: str
    description: str = ""
    patch: dict[str, Any] = Field(default_factory=dict)
    recommended: bool = False
    custom_input: bool = False
    placeholder: str = ""


class ClarificationQuestion(BaseModel):
    id: str
    field: str
    question: str
    reason: str = ""
    options: list[QuestionOption]


class ParsedConstraint(BaseModel):
    raw_text: str = ""
    field_sources: dict[str, str] = Field(default_factory=dict)
    region: str | None = None
    district: str | None = None
    scene_type: SceneType | None = None
    scene_analysis: list[SceneAnalysisDimension] = Field(default_factory=default_scene_analysis)
    party_size: int | None = None
    members: list[Member] = Field(default_factory=list)
    start_time: str | None = None
    duration_hours: int | None = None
    location: str | None = None
    destination_anchor: str | None = None
    max_distance_km: int | None = None
    target_date: str | None = None
    date_label: str | None = None
    system_time_context: dict[str, Any] = Field(default_factory=dict)
    weather_context: dict[str, Any] = Field(default_factory=dict)
    diet_preferences: list[str] = Field(default_factory=list)
    activity_preferences: list[str] = Field(default_factory=list)
    budget_level: BudgetLevel | None = None
    special_requests: list[str] = Field(default_factory=list)
    requested_meal_slots: list[Literal["lunch", "dinner"]] = Field(default_factory=list)
    excluded_meal_slots: list[Literal["lunch", "dinner"]] = Field(default_factory=list)
    behavior_profile: BehaviorTypeProfile | None = None


class ScoreBreakdown(BaseModel):
    crowd_fit: int
    executability: int
    distance_transport: int
    time_flow: int
    surprise: int


class MerchantEvaluation(BaseModel):
    taste_quality: int = 0
    price_value: int = 0
    distance_convenience: int = 0
    queue_reservation: int = 0
    service_stability: int = 0
    environment_fit: int = 0
    dietary_match: int = 0
    party_fit: int = 0


class Alternative(BaseModel):
    poi_id: str | None = None
    restaurant_id: str | None = None
    title: str
    reason: str


class Risk(BaseModel):
    type: str
    level: Literal["low", "medium", "high"]
    detail: str


class TransportModeOption(BaseModel):
    mode: str
    duration_minutes: int
    distance_km: float
    estimated_cost: float | None = None
    route_summary: str = ""
    route_points: list[str] = Field(default_factory=list)
    traffic_level: str | None = None
    is_recommended: bool = False
    reason: str = ""


class TransportInfo(BaseModel):
    recommended_mode: str
    options: list[TransportModeOption] = Field(default_factory=list)
    map_provider: str | None = None
    confidence: str | None = None
    origin_name: str | None = None
    destination_name: str | None = None
    origin_location: str | None = None
    destination_location: str | None = None
    city: str | None = None


class NearbyPoiRecommendation(BaseModel):
    name: str
    category: str = ""
    address: str = ""
    distance_m: int = 0
    location: str = ""
    poi_id: str | None = None
    source: str = "amap_place_around_v1"


class PlanStep(BaseModel):
    step_id: str
    node_id: str | None = None
    time: str
    type: str
    title: str
    detail: str = ""
    location: str | None = None
    address: str | None = None
    map_label: str | None = None
    poi_id: str | None = None
    restaurant_id: str | None = None
    external_resource_id: str | None = None
    resource_source: str | None = None
    confirmable: bool = True
    confirmation_block_reason: str | None = None
    external_action_mode: str | None = None
    external_contact_phone: str | None = None
    external_verification_status: str | None = None
    external_verification_reason: str | None = None
    meal_slot: Literal["lunch", "dinner"] | None = None
    is_main_meal: bool = False
    estimated_cost: int = 0
    status: str = "pending"
    evidence: str | None = None
    merchant_evaluation: MerchantEvaluation | None = None
    risks: list[Risk] = Field(default_factory=list)
    alternatives: list[Alternative] = Field(default_factory=list)
    nearby_recommendations: list[NearbyPoiRecommendation] = Field(default_factory=list)
    transport_from_parent: TransportInfo | None = None
    options: list[TimelineOption] = Field(default_factory=list)


class TimelineOption(BaseModel):
    node_id: str
    child_index: int
    title: str
    summary: str = ""
    parent_node_id: str | None = None
    external_resource_id: str | None = None
    resource_source: str | None = None
    confirmable: bool = True
    confirmation_block_reason: str | None = None
    transport_from_parent: TransportInfo | None = None
    switch_next_transport: TransportInfo | None = None
    route_ready: bool | None = None
    route_warning: str | None = None


class TreeNode(BaseModel):
    node_id: str
    plan_id: str
    parent_id: str | None = None
    child_index: int | None = None
    depth: int = 0
    title: str
    summary: str = ""
    direction_hint: str = ""
    differentiation: str = ""
    transport_from_parent: TransportInfo | None = None
    switch_next_transport: TransportInfo | None = None
    route_ready: bool = False
    route_warning: str | None = None
    external_resource_id: str | None = None
    resource_source: str | None = None
    confirmable: bool = True
    confirmation_block_reason: str | None = None
    external_action_mode: str | None = None
    external_contact_phone: str | None = None
    external_verification_status: str | None = None
    external_verification_reason: str | None = None
    step: PlanStep | None = None
    children_ids: list[str] = Field(default_factory=list)
    selected_child_index: int | None = None
    status: Literal["pending", "generating", "ready", "failed"] = "ready"
    error: str | None = None
    node_kind: Literal["root", "main", "alternative"] = "main"


class PlanTree(BaseModel):
    plan_id: str
    root_node_id: str = "n_root"
    selected_path: list[str] = Field(default_factory=list)
    nodes: dict[str, TreeNode] = Field(default_factory=dict)
    main_node_ids: list[str] = Field(default_factory=list)
    max_depth: int = 3
    status: Literal["building", "retrying", "failed", "ready", "executing", "done"] = "ready"
    created_at: str = ""
    updated_at: str = ""


class GenerationMetric(BaseModel):
    node_id: str
    phase: str
    elapsed_ms: int
    child_count: int = 0
    status: Literal["pending", "generating", "ready", "failed"] = "ready"
    error: str | None = None


class ExecutionAction(BaseModel):
    type: str
    target: str | None = None
    step_id: str | None = None
    time: str | None = None
    time_window: str | None = None
    from_location: str | None = None
    to: str | None = None
    mode: str | None = None
    content: str | None = None
    requires_confirmation: bool = True
    idempotency_key: str | None = None


class CandidatePlan(BaseModel):
    candidate_id: str
    title: str
    score: int = 0
    score_breakdown: ScoreBreakdown | None = None
    summary: str = ""
    timeline: list[PlanStep]
    actions: list[ExecutionAction] = Field(default_factory=list)
    share_message: str = ""


class UserProfileSnapshot(BaseModel):
    preferred_cuisine: list[str] = Field(default_factory=list)
    history_summary: str = ""
    behavior_profile: BehaviorTypeProfile | None = None


class PlanResponse(BaseModel):
    status: Literal["ready", "need_clarification"]
    plan_id: str | None = None
    parsed: ParsedConstraint | None = None
    # Deprecated: replaced by tree.main_node_ids + linearized timeline.
    # Retained only for test backward compatibility and legacy smoke scripts.
    candidates: list[CandidatePlan] = Field(default_factory=list)
    recommended_index: int = 0
    root_node: TreeNode | None = None
    # Deprecated: was the old ternary-tree 3-branch root. Now always [].
    # tree.main_node_ids holds the single main chain instead.
    depth_1_children: list[TreeNode] = Field(default_factory=list)
    tree: PlanTree | None = None
    timeline: list[PlanStep] = Field(default_factory=list)
    questions: list[ClarificationQuestion] = Field(default_factory=list)
    user_profile_snapshot: UserProfileSnapshot | None = None
    generation_metrics: list[GenerationMetric] = Field(default_factory=list)


class SelectOptionRequest(BaseModel):
    user_id: str = "u_001"
    plan_id: str
    parent_node_id: str
    selected_child_index: int
    region: str | None = None
    district: str | None = None
    verify_external: bool = False
    external_decision_action: str | None = None


class GenerateNodeRequest(BaseModel):
    user_id: str = "u_001"
    plan_id: str
    parent_node_id: str
    region: str | None = None
    district: str | None = None
    retry_attempt: int = 0


class GenerateNodeResponse(BaseModel):
    plan_id: str
    parent_node_id: str
    status: Literal["ready", "need_clarification"] = "ready"
    children: list[TreeNode] = Field(default_factory=list)
    tree: PlanTree
    generation_metrics: list[GenerationMetric] = Field(default_factory=list)
    questions: list[ClarificationQuestion] = Field(default_factory=list)
    runtime_clarification: dict[str, Any] | None = None


class SelectOptionResponse(BaseModel):
    plan_id: str
    selected_path: list[str]
    current_depth: int
    can_expand: bool
    timeline: list[PlanStep]
    generation_metrics: list[GenerationMetric] = Field(default_factory=list)
    tree: PlanTree | None = None
    external_decision_required: dict[str, Any] | None = None


class PlanTreeStatusResponse(BaseModel):
    plan_id: str
    status: str
    tree: PlanTree
    timeline: list[PlanStep] = Field(default_factory=list)
    questions: list[ClarificationQuestion] = Field(default_factory=list)
    runtime_clarification: dict[str, Any] | None = None
    ready_nodes: list[str] = Field(default_factory=list)
    pending_nodes: list[str] = Field(default_factory=list)
    generating_nodes: list[str] = Field(default_factory=list)
    failed_nodes: list[str] = Field(default_factory=list)
    generation_metrics: list[GenerationMetric] = Field(default_factory=list)
    background_task: dict[str, Any] = Field(default_factory=dict)


class ExecuteRequest(BaseModel):
    user_id: str = "u_001"
    plan_id: str
    candidate_id: str | None = None
    confirmed_steps: list[str] = Field(default_factory=list)
    selected_transport_modes: dict[str, str] = Field(default_factory=dict)
    execution_decisions: dict[str, str] = Field(default_factory=dict)
    region: str | None = None
    district: str | None = None


class ExecutionResultItem(BaseModel):
    step_id: str
    action: str
    status: Literal["success", "failed", "manual_required"]
    result: dict[str, Any] | None = None
    error: str | None = None
    fallback_suggested: dict[str, Any] | None = None


class UnsupportedExecutionAction(BaseModel):
    step_id: str
    action: str
    title: str = ""
    reason: str = ""
    status: Literal["unsupported"] = "unsupported"


class ExecutionDecisionRequired(BaseModel):
    step_id: str
    action: str
    title: str = ""
    reason: str = ""
    reason_code: str = ""
    options: list[dict[str, Any]] = Field(default_factory=list)


class ExecutionSummary(BaseModel):
    success_count: int
    failed_count: int
    pending_count: int


class ExecutionResult(BaseModel):
    plan_id: str
    status: Literal["success", "partial_success", "failed", "requires_confirmation", "requires_decision"]
    results: list[ExecutionResultItem]
    summary: ExecutionSummary
    pending_actions: list[ExecutionAction] = Field(default_factory=list)
    unsupported_actions: list[UnsupportedExecutionAction] = Field(default_factory=list)
    decision_required: list[ExecutionDecisionRequired] = Field(default_factory=list)


class ReevaluationTimelineItem(BaseModel):
    step_id: str
    risk_level: Literal["none", "low", "medium", "high"] = "none"
    risk_detail: str = ""
    suggested_alternative: dict[str, Any] | None = None


class ReevaluationResult(BaseModel):
    plan_id: str
    status: Literal["ok", "needs_attention", "not_found"] = "ok"
    last_evaluated_at: str
    timeline: list[ReevaluationTimelineItem] = Field(default_factory=list)
    suggested_alternatives: list[dict[str, Any]] = Field(default_factory=list)


class FeedbackRequest(BaseModel):
    event_type: str = "feedback_update"
    user_id: str = "u_001"
    plan_id: str
    selected_candidate_id: str | None = None
    rejected_candidate_ids: list[str] = Field(default_factory=list)
    user_action: str = "selected"
    reward_detail: dict[str, Any] = Field(default_factory=dict)
    region: str | None = None
    district: str | None = None


class RLUpdate(BaseModel):
    ranking_weights: dict[str, float]
    reward: float
    reason: str


class FeedbackResponse(BaseModel):
    status: Literal["ok"]
    rl_update: RLUpdate
    memory_update: dict[str, Any] = Field(default_factory=dict)
