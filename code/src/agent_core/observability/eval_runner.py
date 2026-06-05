from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from ...agent import Agent
from ...config import AppConfig, MemoryConfig, MockConfig, load_config
from ...demo_fake_llm import DemoFakeLLMClient
from ...models import GenerateNodeRequest, PlanRequest


def run_eval(cases_dir: Path, config: AppConfig, use_fake_llm: bool = False) -> dict[str, Any]:
    cases = sorted(cases_dir.glob("*.json"))
    results = []
    for path in cases:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        case_config = config
        if use_fake_llm:
            case_config = config.model_copy(
                update={
                    "memory": MemoryConfig(
                        base_dir=f"memory/eval_{uuid4().hex}",
                        graph_checkpoint_path=f"memory/eval_graph_{uuid4().hex}.sqlite",
                        plan_cache_enabled=False,
                    ),
                    "mock": MockConfig(enabled=config.mock.enabled, seed=config.mock.seed, use_amap_routes=False),
                }
            )
        agent = Agent(case_config)
        if use_fake_llm:
            fake = DemoFakeLLMClient()
            agent.llm_client = fake
            agent.fast_llm_client = fake
            agent.plan_llm_client = fake
            agent.pro_llm_client = fake
            agent.parser.llm_client = fake
            agent.planner.llm_client = fake
        request = PlanRequest.model_validate(payload["request"])
        plan = agent.plan(request)
        generated = None
        if plan.plan_id:
            expected = payload.get("expected") or {}
            target_generations = max(
                1,
                int(expected.get("main_node_min") or 1),
                3
                if expected.get("required_meal_slots")
                or expected.get("forbid_duplicate_resource_ids")
                or expected.get("requires_resource_id")
                else 1,
            )
            for _ in range(target_generations):
                generated = agent.generate_node(
                    GenerateNodeRequest(
                        user_id=request.user_id,
                        plan_id=plan.plan_id,
                        parent_node_id="n_root",
                        region=request.region,
                        district=request.district,
                    )
                )
        results.append(_score_case(path.name, payload, plan, generated))
    passed = sum(1 for item in results if item["passed"])
    return {
        "case_count": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "pass_rate": (passed / len(results)) if results else 0,
        "results": results,
    }


def _score_case(name: str, payload: dict[str, Any], plan, generated) -> dict[str, Any]:
    expected = payload.get("expected") or {}
    checks = []
    resource_ids = []
    parsed = plan.parsed
    if expected.get("scene_type"):
        checks.append(parsed is not None and parsed.scene_type == expected["scene_type"])
    if expected.get("requires_resource_id"):
        nodes = list((generated.tree.nodes if generated else {}).values())
        resource_ids = [
            node.step.poi_id or node.step.restaurant_id
            for node in nodes
            if node.step and (node.step.poi_id or node.step.restaurant_id)
        ]
        checks.append(bool(resource_ids))
    if expected.get("main_node_min"):
        checks.append(generated is not None and len(generated.tree.main_node_ids) >= int(expected["main_node_min"]))
    if expected.get("forbid_duplicate_meal_slots"):
        slots = []
        for node_id in generated.tree.main_node_ids if generated else []:
            step = generated.tree.nodes[node_id].step
            if step and step.type == "meal" and step.meal_slot:
                slots.append(step.meal_slot)
        checks.append(len(slots) == len(set(slots)))
    if expected.get("required_meal_slots"):
        slots = set()
        for node_id in generated.tree.main_node_ids if generated else []:
            step = generated.tree.nodes[node_id].step
            if step and step.type == "meal" and step.meal_slot:
                slots.add(step.meal_slot)
        checks.append(set(expected["required_meal_slots"]).issubset(slots))
    if expected.get("forbidden_meal_slots"):
        slots = set()
        for node_id in generated.tree.main_node_ids if generated else []:
            step = generated.tree.nodes[node_id].step
            if step and step.type == "meal" and step.meal_slot:
                slots.add(step.meal_slot)
        checks.append(not set(expected["forbidden_meal_slots"]).intersection(slots))
    if expected.get("required_activity_terms"):
        main_text = []
        for node_id in generated.tree.main_node_ids if generated else []:
            step = generated.tree.nodes[node_id].step
            if step:
                main_text.extend([step.title or "", step.detail or "", step.poi_id or "", step.restaurant_id or ""])
        text = " ".join(main_text)
        checks.append(any(term in text for term in expected["required_activity_terms"]))
    if expected.get("forbid_meal_nodes"):
        checks.append(
            not any(
                generated.tree.nodes[node_id].step and generated.tree.nodes[node_id].step.type == "meal"
                for node_id in generated.tree.main_node_ids
            )
            if generated
            else False
        )
    if expected.get("forbid_duplicate_resource_ids"):
        ids = []
        for node_id in generated.tree.main_node_ids if generated else []:
            step = generated.tree.nodes[node_id].step
            if step and (step.poi_id or step.restaurant_id):
                ids.append(step.poi_id or step.restaurant_id)
        checks.append(len(ids) == len(set(ids)))
    return {
        "case": name,
        "passed": all(checks) if checks else True,
        "checks": checks,
        "resource_ids": resource_ids,
        "plan_id": plan.plan_id,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run deterministic agent-core evaluation cases.")
    parser.add_argument("--cases", default="evals/cases")
    parser.add_argument("--config", default=None)
    parser.add_argument("--use-fake-llm", action="store_true")
    args = parser.parse_args()
    result = run_eval(Path(args.cases), load_config(args.config, allow_missing=True), args.use_fake_llm)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
