from uuid import uuid4

from demo_mock import DemoMockProvider
from src.config import PROJECT_ROOT
from src.config import AppConfig
from src.agent import Agent
from src.demo_fake_llm import DemoFakeLLMClient
from src.models import AuthLoginRequest, AuthRegisterRequest, MemoryUpdateRequest, MemoryUserRequest, PlanRequest


def test_demo_accounts_do_not_expose_passwords():
    provider = DemoMockProvider()

    accounts = provider.list_demo_accounts()

    assert len(accounts) == 5
    assert {account["account"] for account in accounts} == {
        "family_demo",
        "friends_demo",
        "solo_demo",
        "explorer_demo",
        "couple_demo",
    }
    assert all("password" not in account for account in accounts)


def test_login_seeds_memory_from_demo_user():
    config = AppConfig.model_validate({"memory": {"base_dir": f"memory/test_{uuid4().hex}"}})
    agent = Agent(config)

    response = agent.auth_login(AuthLoginRequest(account="explorer_demo", password="explore123"))

    assert response.user["user_id"] == "u_explorer"
    assert response.user["district"] == "panyu"
    assert response.memory_profile["preferences"]["food"]
    assert response.memory_profile["behavior_profile"]["type_name"]
    assert len(response.memory_profile["behavior_profile"]["axes"]) == 4
    assert "川菜" in response.memory_profile["preferences"]["food"]


def test_memory_updates_do_not_mutate_demo_json():
    config = AppConfig.model_validate({"memory": {"base_dir": f"memory/test_{uuid4().hex}"}})
    agent = Agent(config)
    agent.auth_login(AuthLoginRequest(account="family_demo", password="family123"))

    profile = agent.update_memory_style(
        MemoryUpdateRequest(user_id="u_001", region="guangzhou", district="tianhe", style={"distance": 12, "surprise": 88, "queue": 5})
    )
    provider_profile = DemoMockProvider().get_public_user("u_001")

    assert profile["style"]["distance"] == 12
    assert profile["behavior_profile"]["code"]
    assert provider_profile["style"]["distance"] == 70


def test_memory_preferences_style_and_history_persist_into_plan_profile():
    config = AppConfig.model_validate({"memory": {"base_dir": f"memory/test_{uuid4().hex}"}})
    agent = Agent(config)
    fake_llm = DemoFakeLLMClient()
    agent.llm_client = fake_llm
    agent.parser.llm_client = fake_llm
    agent.planner.llm_client = fake_llm
    agent.auth_login(AuthLoginRequest(account="solo_demo", password="solo123"))

    preferences_profile = agent.update_memory_preferences(
        MemoryUpdateRequest(
            user_id="u_solo",
            region="guangzhou",
            district="haizhu",
            preferences={"food": ["日料"], "activity": ["桌游"]},
        )
    )
    style_profile = agent.update_memory_style(
        MemoryUpdateRequest(
            user_id="u_solo",
            region="guangzhou",
            district="haizhu",
            style={"distance": 18, "surprise": 35, "queue": 12},
        )
    )
    history_id = (style_profile.get("history") or [{"id": "history-0"}])[0]["id"]
    agent.update_memory_history(
        MemoryUpdateRequest(
            user_id="u_solo",
            region="guangzhou",
            district="haizhu",
            history_id=history_id,
            text="上次反馈：喜欢桌游，但不要跨区太远，也不喜欢排队。",
        )
    )

    memory_profile = agent.memory_profile(MemoryUserRequest(user_id="u_solo", region="guangzhou", district="haizhu"))
    plan = agent.plan(
        PlanRequest(
            user_id="u_solo",
            raw_text="下午想去书店阅读，晚餐想吃日料",
            form_data={"start_time": "14:00", "duration_hours": 4},
            region="guangzhou",
            district="haizhu",
        )
    )

    assert preferences_profile["preferences"]["food"][0] == "日料"
    assert memory_profile["preferences"]["activity"][0] == "桌游"
    assert memory_profile["style"]["queue"] == 12
    assert "桌游" in str(memory_profile["history"])
    assert "日料" in plan.user_profile_snapshot.preferred_cuisine
    assert plan.user_profile_snapshot.behavior_profile is not None


def test_account_global_memory_applies_when_planning_in_district_scope():
    config = AppConfig.model_validate({"memory": {"base_dir": f"memory/test_{uuid4().hex}"}})
    agent = Agent(config)
    fake_llm = DemoFakeLLMClient()
    agent.llm_client = fake_llm
    agent.parser.llm_client = fake_llm
    agent.planner.llm_client = fake_llm
    agent.auth_login(AuthLoginRequest(account="solo_demo", password="solo123"))

    agent.update_memory_preferences(
        MemoryUpdateRequest(
            user_id="u_solo",
            region="guangzhou",
            district="all",
            preferences={"food": ["拉面"], "activity": ["咖啡"]},
        )
    )
    memory_profile = agent.memory_profile(MemoryUserRequest(user_id="u_solo", region="guangzhou", district="panyu"))
    plan = agent.plan(
        PlanRequest(
            user_id="u_solo",
            raw_text="下午想去书店阅读",
            form_data={"start_time": "14:00", "duration_hours": 4},
            region="guangzhou",
            district="panyu",
        )
    )

    assert memory_profile["district"] == "all"
    assert memory_profile["preferences"]["food"][0] == "拉面"
    assert memory_profile["preferences"]["activity"][0] == "咖啡"
    assert "拉面" in plan.user_profile_snapshot.preferred_cuisine


def test_memory_profile_uses_user_region_from_demo():
    config = AppConfig.model_validate({"memory": {"base_dir": f"memory/test_{uuid4().hex}"}})
    agent = Agent(config)

    profile = agent.memory_profile(MemoryUserRequest(user_id="u_solo"))

    assert profile["region"] == "guangzhou"
    assert profile["district"] == "all"
    assert "安静室内" in profile["preferences"]["activity"]


def test_register_email_account_and_login_with_email():
    config = AppConfig.model_validate({"memory": {"base_dir": f"memory/test_{uuid4().hex}"}})
    agent = Agent(config)
    account = f"formal.user.{uuid4().hex[:8]}@example.com"

    register_response = agent.auth_register(
        AuthRegisterRequest(
            account=account,
            password="secret123",
            display_name="Formal User",
            region="guangzhou",
            district="tianhe",
        )
    )
    login_response = agent.auth_login(AuthLoginRequest(account=account, password="secret123"))

    assert register_response.user["account"] == account
    assert register_response.user["user_id"].startswith("u_")
    assert "@" not in register_response.user["user_id"]
    assert login_response.user["account"] == account


def test_agent_account_store_uses_configured_memory_base_dir():
    base_dir = f"memory/test_{uuid4().hex}"
    config = AppConfig.model_validate({"memory": {"base_dir": base_dir}})
    agent = Agent(config)

    assert agent.account_store.path == PROJECT_ROOT / base_dir / "global" / "accounts.json"
