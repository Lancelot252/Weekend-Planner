from __future__ import annotations

import re

from .models import CandidatePlan, ParsedConstraint, PlanStep, ScoreBreakdown, TransportInfo, TreeNode


class Ranker:
    def score_and_sort(self, candidates: list[CandidatePlan], constraint: ParsedConstraint) -> list[CandidatePlan]:
        validated = [self._validate_score(candidate) for candidate in candidates]
        rescored = [self._rescore(candidate, constraint) for candidate in validated]
        return sorted(rescored, key=lambda item: item.score, reverse=True)

    def _validate_score(self, candidate: CandidatePlan) -> CandidatePlan:
        candidate.score = max(0, min(100, int(candidate.score or 0)))
        if candidate.score_breakdown is None:
            candidate.score_breakdown = ScoreBreakdown(
                crowd_fit=0,
                executability=0,
                distance_transport=0,
                time_flow=0,
                surprise=0,
            )
        return candidate

    def _rescore(self, candidate: CandidatePlan, constraint: ParsedConstraint) -> CandidatePlan:
        llm_score = candidate.score
        context_score = self._context_fit_score(candidate, constraint)
        merchant_score = self._merchant_score(candidate)
        transport_score = self._candidate_transport_score(candidate, constraint)
        behavior_score = self._behavior_fit_score(candidate, constraint, transport_score)
        risk_penalty = self._risk_penalty(candidate)
        final_score = round(
            (llm_score * 0.38)
            + (context_score * 0.25)
            + (merchant_score * 0.12)
            + (transport_score * 0.15)
            + (behavior_score * 0.10)
            - risk_penalty
        )
        candidate.score = max(0, min(100, final_score))
        candidate.score_breakdown = ScoreBreakdown(
            crowd_fit=round((context_score * 0.78) + (behavior_score * 0.22)),
            executability=max(0, min(100, round((candidate.score_breakdown.executability + merchant_score) / 2))),
            distance_transport=round(self._behavior_transport_breakdown(transport_score, constraint)),
            time_flow=candidate.score_breakdown.time_flow,
            surprise=round(self._behavior_surprise_breakdown(candidate.score_breakdown.surprise, behavior_score, constraint)),
        )
        return candidate

    def rank_tree_siblings(self, siblings: list[TreeNode], constraint: ParsedConstraint) -> list[TreeNode]:
        scored = [(node, self._transport_score(node.transport_from_parent, constraint)) for node in siblings]
        scored.sort(key=lambda item: item[1], reverse=True)
        for index, (node, _) in enumerate(scored):
            node.child_index = index
        return [node for node, _ in scored]

    def _context_fit_score(self, candidate: CandidatePlan, constraint: ParsedConstraint) -> float:
        text = self._candidate_text(candidate)
        positive_terms = self._positive_terms(constraint)
        negative_terms = self._negative_terms(constraint)
        prompt_terms = self._prompt_terms(constraint.raw_text)
        scene_score = self._scene_score(text, constraint.scene_type)
        preference_score = self._term_match_score(text, positive_terms)
        prompt_score = self._term_match_score(text, prompt_terms)
        analysis_score = self._scene_analysis_score(text, constraint)
        negative_penalty = self._term_match_score(text, negative_terms) * 0.45
        score = (scene_score * 0.36) + (preference_score * 0.24) + (prompt_score * 0.20) + (analysis_score * 0.20)
        return max(0, min(100, score - negative_penalty))

    def _scene_score(self, text: str, scene_type: str | None) -> float:
        if scene_type == "family":
            return self._term_match_score(text, ["亲子", "孩子", "儿童", "家庭", "乐园", "公园", "科学", "低脂", "健康"])
        if scene_type == "friends":
            return self._term_match_score(text, ["朋友", "聚会", "拍照", "打卡", "艺术", "展览", "citywalk", "小酒馆", "烤肉"])
        if scene_type == "solo":
            return self._term_match_score(text, ["安静", "独处", "阅读", "图书馆", "咖啡", "书店", "公园", "素食"])
        if scene_type == "couple":
            return self._term_match_score(text, ["约会", "情侣", "双人", "夜景", "安静", "聊天", "花园", "艺术", "拍照", "法餐", "意大利菜"])
        return 50

    def _positive_terms(self, constraint: ParsedConstraint) -> list[str]:
        terms = []
        terms.extend(constraint.activity_preferences)
        terms.extend(constraint.diet_preferences)
        terms.extend(constraint.special_requests)
        if constraint.budget_level == "low":
            terms.extend(["低价", "便宜", "性价比", "免费"])
        elif constraint.budget_level == "high":
            terms.extend(["高端", "品质", "精致", "好吃"])
        return [term for term in terms if term]

    def _negative_terms(self, constraint: ParsedConstraint) -> list[str]:
        if constraint.scene_type == "family":
            return ["酒吧", "小酒馆", "夜店", "密室", "剧烈", "很吵"]
        if constraint.scene_type == "friends":
            return ["亲子", "儿童", "带娃", "早教"]
        if constraint.scene_type == "solo":
            return ["聚会", "多人", "很吵", "儿童", "亲子"]
        if constraint.scene_type == "couple":
            return ["儿童", "亲子", "早教", "多人", "很吵", "排队久"]
        return []

    def _prompt_terms(self, raw_text: str) -> list[str]:
        text = str(raw_text or "")
        terms = re.findall(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]{2,}", text)
        stop_words = {"今天", "下午", "晚上", "出去", "一个", "需要", "优先", "安排", "周末"}
        return [term for term in terms if term not in stop_words][:12]

    def _scene_analysis_score(self, text: str, constraint: ParsedConstraint) -> float:
        weighted_total = 0.0
        weight_sum = 0.0
        for item in constraint.scene_analysis:
            signal_terms = self._prompt_terms(item.signal)
            if not signal_terms:
                continue
            weight = max(1, min(100, item.priority))
            weighted_total += self._term_match_score(text, signal_terms) * weight
            weight_sum += weight
        if weight_sum == 0:
            return 50
        return weighted_total / weight_sum

    def _merchant_score(self, candidate: CandidatePlan) -> float:
        scores = []
        for step in candidate.timeline:
            if step.type in {"restaurant", "meal"} and step.merchant_evaluation:
                scores.extend(step.merchant_evaluation.model_dump().values())
        if not scores:
            return 50
        return sum(max(0, min(100, int(score))) for score in scores) / len(scores)

    def _behavior_fit_score(self, candidate: CandidatePlan, constraint: ParsedConstraint, transport_score: float) -> float:
        profile = constraint.behavior_profile
        if not profile:
            return 50
        axes = {axis.key: axis.value for axis in profile.axes}
        social = axes.get("social_energy", 50)
        novelty = axes.get("novelty_seeking", 50)
        mobility = axes.get("mobility_flex", 50)
        friction = axes.get("friction_tolerance", 50)
        text = self._candidate_text(candidate)

        social_terms = ["朋友", "聚会", "互动", "亲子", "约会", "聊天", "打卡", "氛围"]
        quiet_terms = ["安静", "独处", "阅读", "书店", "咖啡", "低打扰", "放松"]
        novelty_terms = ["探索", "新鲜", "打卡", "艺术", "展览", "历史", "citywalk", "夜景", "胡同"]
        stable_terms = ["稳妥", "轻松", "短距离", "少排队", "可预约", "不赶"]

        social_fit = self._preference_fit(text, social, social_terms, quiet_terms)
        novelty_fit = self._preference_fit(text, novelty, novelty_terms, stable_terms)
        mobility_fit = transport_score if mobility < 50 else max(transport_score, 58)
        friction_fit = self._friction_fit(candidate, friction)
        return max(0, min(100, (social_fit * 0.28) + (novelty_fit * 0.24) + (mobility_fit * 0.22) + (friction_fit * 0.26)))

    def _preference_fit(self, text: str, value: int, high_terms: list[str], low_terms: list[str]) -> float:
        high_score = self._term_match_score(text, high_terms)
        low_score = self._term_match_score(text, low_terms)
        if value >= 50:
            return (high_score * 0.7) + (low_score * 0.3)
        return (low_score * 0.7) + (high_score * 0.3)

    def _friction_fit(self, candidate: CandidatePlan, tolerance: int) -> float:
        penalty = 0
        for step in candidate.timeline:
            text = " ".join(str(part or "") for part in self._step_text_parts(step)).lower()
            if any(term in text for term in ("排队", "等位", "换乘", "预约不确定", "高峰")):
                penalty += 12
            for risk in step.risks:
                if risk.level == "high":
                    penalty += 18
                elif risk.level == "medium":
                    penalty += 10
        base = 72 if tolerance >= 50 else 90
        if tolerance >= 50:
            return max(0, min(100, base - penalty * 0.35))
        return max(0, min(100, base - penalty))

    def _behavior_transport_breakdown(self, transport_score: float, constraint: ParsedConstraint) -> float:
        axes = {axis.key: axis.value for axis in constraint.behavior_profile.axes} if constraint.behavior_profile else {}
        mobility = axes.get("mobility_flex", 50)
        if mobility < 45:
            return transport_score
        return (transport_score * 0.82) + (min(100, transport_score + 14) * 0.18)

    def _behavior_surprise_breakdown(self, original: int, behavior_score: float, constraint: ParsedConstraint) -> float:
        axes = {axis.key: axis.value for axis in constraint.behavior_profile.axes} if constraint.behavior_profile else {}
        novelty = axes.get("novelty_seeking", 50)
        if novelty >= 60:
            return max(original, behavior_score)
        if novelty < 40:
            return min(max(original, 45), behavior_score)
        return original

    def _candidate_transport_score(self, candidate: CandidatePlan, constraint: ParsedConstraint) -> float:
        scores = [
            self._transport_score(step.transport_from_parent, constraint)
            for step in candidate.timeline
            if step.transport_from_parent
        ]
        if not scores:
            return float(candidate.score_breakdown.distance_transport or 50)
        return sum(scores) / len(scores)

    def _transport_score(self, transport: TransportInfo | None, constraint: ParsedConstraint) -> float:
        if not transport or not transport.options:
            return 35
        recommended = next(
            (option for option in transport.options if option.mode == transport.recommended_mode or option.is_recommended),
            transport.options[0],
        )
        score = 100.0
        score -= min(45, recommended.duration_minutes * 1.15)
        score -= min(20, float(recommended.estimated_cost or 0) * 0.22)
        if recommended.traffic_level == "high":
            score -= 14
        elif recommended.traffic_level == "medium":
            score -= 6
        max_distance = constraint.max_distance_km
        if max_distance and recommended.distance_km > max_distance:
            score -= min(25, (recommended.distance_km - max_distance) * 8)
        walk = next((option for option in transport.options if option.mode == "walk"), None)
        if walk:
            if walk.duration_minutes <= 18:
                score += 10
            elif walk.duration_minutes > 40:
                score -= 8
        taxi = next((option for option in transport.options if option.mode == "taxi"), None)
        if taxi and taxi.traffic_level == "high" and recommended.mode != "taxi":
            score += 6
        return max(0, min(100, score))

    def _risk_penalty(self, candidate: CandidatePlan) -> int:
        penalty = 0
        for step in candidate.timeline:
            for risk in step.risks:
                if risk.level == "high":
                    penalty += 10
                elif risk.level == "medium":
                    penalty += 5
                elif risk.level == "low":
                    penalty += 2
        return min(25, penalty)

    def _term_match_score(self, text: str, terms: list[str]) -> float:
        terms = [str(term).strip().lower() for term in terms if str(term).strip()]
        if not terms:
            return 50
        matches = sum(1 for term in terms if term in text)
        return max(0, min(100, (matches / len(terms)) * 100))

    def _candidate_text(self, candidate: CandidatePlan) -> str:
        parts = [candidate.title, candidate.summary, candidate.share_message]
        for step in candidate.timeline:
            parts.extend(self._step_text_parts(step))
        return " ".join(str(part or "") for part in parts).lower()

    def _step_text_parts(self, step: PlanStep) -> list[str]:
        parts = [step.type, step.title, step.detail, step.evidence]
        for risk in step.risks:
            parts.extend([risk.type, risk.detail])
        for alternative in step.alternatives:
            parts.extend([alternative.title, alternative.reason])
        return parts
