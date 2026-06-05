# 强化学习策略：基于用户反馈用规则化方法调整五维排序权重
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from ..config import PROJECT_ROOT
from ..models import FeedbackRequest, FeedbackResponse, RLUpdate


DEFAULT_WEIGHTS = {
    "crowd_fit": 0.30,
    "executability": 0.30,
    "distance_transport": 0.20,
    "time_flow": 0.10,
    "surprise": 0.10,
}


# 基于用户反馈的规则化权重更新策略（非深度学习，可解释性强）
class RLPolicy:
    def __init__(self, path: str):
        policy_path = Path(path)
        if not policy_path.is_absolute():
            policy_path = PROJECT_ROOT / policy_path
        self.path = policy_path

    # 读取当前用户权重 → 计算 reward → 调整权重 → 持久化 → 返回结果
    def update_from_feedback(self, request: FeedbackRequest) -> FeedbackResponse:
        state = self._read_state()
        users = state.setdefault("users", {})
        user_state = users.setdefault(
            request.user_id,
            {"weights": DEFAULT_WEIGHTS.copy(), "sample_count": 0, "exploration_rate": 0.08},
        )
        reward = self._reward(request)
        weights = dict(user_state.get("weights") or DEFAULT_WEIGHTS)
        weights = self._adjust_weights(weights, request, reward)
        user_state["weights"] = weights
        user_state["sample_count"] = int(user_state.get("sample_count") or 0) + 1
        user_state["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._write_state(state)
        return FeedbackResponse(
            status="ok",
            rl_update=RLUpdate(
                ranking_weights=weights,
                reward=reward,
                reason=self._reason(request, reward),
            ),
        )

    # 读取持久化的策略状态 JSON
    def _read_state(self) -> dict:
        if not self.path.exists():
            return {"policy_version": "rl_policy_v1", "default_weights": DEFAULT_WEIGHTS.copy(), "users": {}}
        return json.loads(self.path.read_text(encoding="utf-8"))

    # 将策略状态持久化写入 JSON 文件
    def _write_state(self, state: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    # 根据用户行为计算即时 reward（范围 -1.0 ~ 1.5）
    def _reward(self, request: FeedbackRequest) -> float:
        detail = request.reward_detail or {}
        reward = 0.0
        if request.user_action in {"selected", "accepted"}:
            reward += 0.5
        if detail.get("accepted_first_choice"):
            reward += 0.5
        if detail.get("replaced_restaurant"):
            reward -= 0.3
        if detail.get("modified_distance"):
            reward -= 0.2
        rating = detail.get("final_rating")
        if isinstance(rating, (int, float)):
            if rating >= 4:
                reward += 0.5
            elif rating <= 2:
                reward -= 0.5
        return max(-1.0, min(1.5, reward))

    # 基于 reward 和特定行为信号调整五维权重
    def _adjust_weights(self, weights: dict[str, float], request: FeedbackRequest, reward: float) -> dict[str, float]:
        adjusted = {key: float(weights.get(key, DEFAULT_WEIGHTS[key])) for key in DEFAULT_WEIGHTS}
        if reward >= 0:
            adjusted["executability"] += 0.02
            adjusted["crowd_fit"] += 0.01
        else:
            adjusted["surprise"] -= 0.02
            adjusted["distance_transport"] += 0.02
        detail = request.reward_detail or {}
        if detail.get("modified_distance"):
            adjusted["distance_transport"] += 0.03
            adjusted["surprise"] -= 0.01
        if detail.get("replaced_restaurant"):
            adjusted["executability"] += 0.03
            adjusted["time_flow"] += 0.01
        return self._normalize(adjusted)

    # 裁剪下限并重新归一化，确保和为 1.0
    def _normalize(self, weights: dict[str, float]) -> dict[str, float]:
        clipped = {key: max(0.03, value) for key, value in weights.items()}
        total = sum(clipped.values())
        return {key: round(value / total, 4) for key, value in clipped.items()}

    # 生成可读的权重调整解释
    def _reason(self, request: FeedbackRequest, reward: float) -> str:
        if reward >= 1.0:
            return "用户接受方案并给出正向反馈，略提高可执行性与人群匹配权重。"
        if reward < 0:
            return "用户存在替换或低分反馈，降低惊喜权重并提高距离/稳定性权重。"
        return "记录本次选择，进行小幅规则化权重更新。"
