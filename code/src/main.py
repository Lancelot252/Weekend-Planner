from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .agent import Agent
from .config import load_config
from .demo_fake_llm import DemoFakeLLMClient
from .models import (
    AuthLoginRequest,
    AuthRegisterRequest,
    ExecuteRequest,
    FeedbackRequest,
    GenerateNodeRequest,
    MemoryUpdateRequest,
    MemoryUserRequest,
    OnboardingQuestionnaireRequest,
    PlanRequest,
    SelectOptionRequest,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Weekend planning Agent demo CLI")
    parser.add_argument(
        "command",
            choices=[
                "plan",
                "plan-clarification",
                "node",
                "hydrate-routes",
                "tree",
                "select",
                "execute",
                "execute-status",
                "reevaluate",
                "feedback",
                "demo-mock-summary",
                "demo-mock-city-sources",
                "demo-mock-weather",
                "auth-accounts",
                "auth-login",
                "auth-register",
                "auth-logout",
                "memory-profile",
                "memory-preferences",
                "memory-style",
                "memory-privacy",
                "memory-onboarding",
                "memory-trips",
                "memory-trip-detail",
                "memory-history-update",
                "memory-history-delete",
                "memory-history-clear",
                "memory-history-promote",
                "task-status",
                "amap",
            ],
    )
    parser.add_argument("--input", required=True, help="Path to request JSON")
    parser.add_argument("--config", default=None, help="Path to config.json")
    args = parser.parse_args()

    payload = json.loads(Path(args.input).read_text(encoding="utf-8-sig"))
    config = load_config(args.config, allow_missing=True)
    agent = Agent(config)
    if os.getenv("DEMO_USE_FAKE_LLM") == "true":
        fake_llm = DemoFakeLLMClient()
        agent.llm_client = fake_llm
        agent.fast_llm_client = fake_llm
        agent.plan_llm_client = fake_llm
        agent.pro_llm_client = fake_llm
        agent.parser.llm_client = fake_llm
        agent.planner.llm_client = fake_llm

    try:
        if args.command == "plan":
            result = agent.plan(PlanRequest.model_validate(payload))
        elif args.command == "plan-clarification":
            result = agent.resume_plan_clarification(payload)
        elif args.command == "node":
            result = agent.generate_node(GenerateNodeRequest.model_validate(payload))
        elif args.command == "hydrate-routes":
            result = agent.hydrate_routes(payload)
        elif args.command == "tree":
            result = agent.tree_status(
                str(payload["plan_id"]),
                payload.get("user_id"),
                payload.get("background_task"),
                payload.get("region"),
                payload.get("district"),
            )
        elif args.command == "select":
            result = agent.select_option(SelectOptionRequest.model_validate(payload))
        elif args.command == "execute":
            result = agent.execute(ExecuteRequest.model_validate(payload))
        elif args.command == "execute-status":
            result = agent.execution_status(
                str(payload["plan_id"]),
                payload.get("user_id"),
                payload.get("region"),
                payload.get("district"),
            )
        elif args.command == "reevaluate":
            result = agent.reevaluate(
                str(payload["plan_id"]),
                payload.get("user_id"),
                payload.get("region"),
                payload.get("district"),
            )
        elif args.command == "feedback":
            result = agent.feedback(FeedbackRequest.model_validate(payload))
        elif args.command == "demo-mock-summary":
            result = agent.demo_mock_summary()
        elif args.command == "demo-mock-city-sources":
            result = agent.demo_mock_city_sources()
        elif args.command == "demo-mock-weather":
            result = agent.demo_mock_weather(payload)
        elif args.command == "auth-accounts":
            result = agent.list_demo_accounts()
        elif args.command == "auth-login":
            result = agent.auth_login(AuthLoginRequest.model_validate(payload))
        elif args.command == "auth-register":
            result = agent.auth_register(AuthRegisterRequest.model_validate(payload))
        elif args.command == "auth-logout":
            result = agent.auth_logout()
        elif args.command == "memory-profile":
            result = agent.memory_profile(MemoryUserRequest.model_validate(payload))
        elif args.command == "memory-preferences":
            result = agent.update_memory_preferences(MemoryUpdateRequest.model_validate(payload))
        elif args.command == "memory-style":
            result = agent.update_memory_style(MemoryUpdateRequest.model_validate(payload))
        elif args.command == "memory-privacy":
            result = agent.update_memory_privacy(MemoryUpdateRequest.model_validate(payload))
        elif args.command == "memory-onboarding":
            result = agent.submit_onboarding(OnboardingQuestionnaireRequest.model_validate(payload))
        elif args.command == "memory-trips":
            result = agent.memory_trips(
                MemoryUserRequest.model_validate(payload),
                limit=int(payload.get("limit") or 20),
            )
        elif args.command == "memory-trip-detail":
            result = agent.memory_trip_detail(
                MemoryUserRequest.model_validate(payload),
                str(payload["plan_id"]),
            )
        elif args.command == "memory-history-update":
            result = agent.update_memory_history(MemoryUpdateRequest.model_validate(payload))
        elif args.command == "memory-history-delete":
            result = agent.delete_memory_history(MemoryUpdateRequest.model_validate(payload))
        elif args.command == "memory-history-clear":
            result = agent.clear_memory_history(MemoryUpdateRequest.model_validate(payload))
        elif args.command == "memory-history-promote":
            result = agent.promote_memory_history(MemoryUpdateRequest.model_validate(payload))
        elif args.command == "task-status":
            result = agent.update_background_task(payload)
        else:
            result = agent.amap(payload)
    except Exception as exc:
        sys.stderr.write(
            json.dumps(
                {
                    "error": {
                        "code": exc.__class__.__name__,
                        "message": str(exc),
                    }
                },
                ensure_ascii=False,
            )
        )
        sys.stderr.write("\n")
        return 1

    if hasattr(result, "model_dump"):
        output = result.model_dump(mode="json")
    else:
        output = result
    sys.stdout.write(json.dumps(output, ensure_ascii=False, indent=2))
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
