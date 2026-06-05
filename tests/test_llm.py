from copy import deepcopy

import httpx

from src.config import LLMConfig
from src.llm import LLMClient, LLMRequestError


def test_llm_retries_read_timeout_three_attempts(monkeypatch):
    calls = {"count": 0}

    def fake_post(*args, **kwargs):
        calls["count"] += 1
        raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(httpx, "post", fake_post)
    client = LLMClient(
        LLMConfig(
            api_key="test-key",
            base_url="https://example.com/v1",
            model="demo-model",
            timeout_seconds=1,
            max_retries=2,
        )
    )

    try:
        client.parse_json("hello")
        assert False, "expected LLMRequestError"
    except LLMRequestError as exc:
        assert "3 consecutive attempts" in str(exc)
        assert calls["count"] == 3


def test_llm_falls_back_to_pro_model_on_empty_length(monkeypatch):
    calls = []
    request = httpx.Request("POST", "https://example.com/v1/chat/completions")

    def fake_post(*args, **kwargs):
        payload = kwargs["json"]
        calls.append(deepcopy(payload))
        if len(calls) == 1:
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": ""}, "finish_reason": "length"}]},
                request=request,
            )
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"ok": true}'}, "finish_reason": "stop"}]},
            request=request,
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    client = LLMClient(
        LLMConfig(
            api_key="test-key",
            base_url="https://example.com/v1",
            model="deepseek-v4-flash",
            fallback_model="deepseek-v4-pro",
            max_tokens=1000,
            max_retries=0,
        )
    )

    assert client.parse_json("hello") == {"ok": True}
    assert [call["model"] for call in calls] == ["deepseek-v4-flash", "deepseek-v4-pro"]
    assert calls[1]["max_tokens"] == 2024


def test_task_config_applies_plan_node_timeout_and_retry_budget():
    config = LLMConfig(
        api_key="test-key",
        model="qwen3.5-plus",
        fast_model="qwen3.5-flash-2026-02-23",
        pro_model="qwen3.5-plus",
        timeout_seconds=300,
        max_retries=2,
        task_timeout_seconds={"plan_node": 120},
        task_max_retries={"plan_node": 1},
    )

    plan_config = config.for_task("plan_node")

    assert plan_config.model == "qwen3.5-flash-2026-02-23"
    assert plan_config.timeout_seconds == 120
    assert plan_config.max_retries == 1
