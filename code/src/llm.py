from __future__ import annotations

import json
import re
import time

import httpx
from pydantic import BaseModel

from .config import LLMConfig


class LLMConfigurationError(RuntimeError):
    pass


class LLMRequestError(RuntimeError):
    pass


class _EmptyContentError(Exception):
    def __init__(self, finish_reason: str):
        self.finish_reason = finish_reason
        super().__init__(f"LLM returned empty content (finish_reason={finish_reason})")


class LLMClient:
    def __init__(self, config: LLMConfig):
        self.config = config

    def parse_json(self, prompt: str, system: str = "") -> dict:
        if not self.config.is_configured:
            raise LLMConfigurationError(
                "LLM is not configured. Copy config.example.json to config.json and fill llm.api_key."
            )

        timeout = httpx.Timeout(
            timeout=self.config.timeout_seconds,
            connect=self.config.timeout_seconds,
            read=self.config.timeout_seconds,
            write=self.config.timeout_seconds,
            pool=self.config.timeout_seconds,
        )
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ]
        payload = {
            "model": self.config.model,
            "temperature": self.config.temperature,
            "messages": messages,
        }
        use_response_format = self.config.use_response_format
        if use_response_format:
            payload["response_format"] = {"type": "json_object"}
        if self.config.max_tokens:
            payload["max_tokens"] = self.config.max_tokens

        attempts = max(1, int(self.config.max_retries or 0) + 1)
        last_error: Exception | None = None
        finish_reason = ""
        used_fallback_model = False

        attempt = 1
        while attempt <= attempts:
            content = ""
            try:
                response = httpx.post(
                    f"{self.config.base_url.rstrip('/')}/chat/completions",
                    headers={"Authorization": f"Bearer {self.config.api_key}"},
                    json=payload,
                    timeout=timeout,
                )
                response.raise_for_status()
                raw = response.json()
                choice = raw["choices"][0]
                content = choice.get("message", {}).get("content") or ""
                finish_reason = choice.get("finish_reason") or ""

                if not content.strip():
                    raise _EmptyContentError(finish_reason or "unknown")

                return self._parse_json_content(content)
            except (httpx.ReadTimeout, httpx.TimeoutException, httpx.RemoteProtocolError, httpx.ConnectError) as exc:
                last_error = exc
                if attempt < attempts:
                    time.sleep(min(2, attempt))
                    attempt += 1
                    continue
                raise self._build_transient_error(exc, attempts) from exc
            except httpx.HTTPStatusError as exc:
                body = exc.response.text[:500] if exc.response is not None else ""
                if (
                    exc.response is not None
                    and exc.response.status_code == 400
                    and self.config.fallback_model
                    and not used_fallback_model
                    and self.config.fallback_model != payload.get("model")
                ):
                    used_fallback_model = True
                    payload["model"] = self.config.fallback_model
                    time.sleep(0.5)
                    attempt += 1
                    attempts += 1
                    continue
                raise LLMRequestError(f"LLM provider returned HTTP {exc.response.status_code}: {body}") from exc
            except KeyError as exc:
                raise LLMRequestError("LLM response was not valid OpenAI-compatible JSON.") from exc
            except _EmptyContentError as exc:
                last_error = exc
                if self._should_retry_with_fallback(exc.finish_reason, used_fallback_model):
                    used_fallback_model = True
                    payload["model"] = self.config.fallback_model
                    if self.config.max_tokens:
                        payload["max_tokens"] = min(max(int(self.config.max_tokens) * 2, int(self.config.max_tokens) + 1024), 8192)
                    if use_response_format:
                        payload.pop("response_format", None)
                        use_response_format = False
                    messages.append({
                        "role": "user",
                        "content": (
                            "Your last response ended because the output length limit was reached. "
                            "Retry with much shorter JSON values. Keep every title, summary, reason, "
                            "and route_summary concise. Output ONLY one complete valid JSON object."
                        ),
                    })
                    payload["messages"] = messages
                    time.sleep(0.5)
                    attempts += 1
                    attempt += 1
                    continue
                if attempt < attempts:
                    if use_response_format:
                        payload.pop("response_format", None)
                        use_response_format = False
                    messages.append({
                        "role": "user",
                        "content": (
                            f"Your last response was empty (finish_reason={exc.finish_reason}). "
                            "You MUST return a valid JSON object. Output ONLY the JSON, no other text."
                        ),
                    })
                    payload["messages"] = messages
                    time.sleep(0.5)
                    attempt += 1
                    continue
                raise LLMRequestError(
                    f"LLM returned empty content on all {attempts} attempts "
                    f"(finish_reason={exc.finish_reason}, model={self.config.model}). "
                    "The model may be overloaded or the prompt may be too complex. "
                    "Try a different model or reduce prompt size."
                ) from exc
            except json.JSONDecodeError as exc:
                last_error = exc
                if attempt < attempts:
                    if use_response_format:
                        payload.pop("response_format", None)
                        use_response_format = False
                    messages.append({"role": "assistant", "content": content})
                    messages.append({
                        "role": "user",
                        "content": (
                            "Your last response was not valid JSON. "
                            "Return ONLY valid JSON (no markdown, no commentary). "
                            "Fix: unescaped quotes, trailing commas, or missing braces."
                        ),
                    })
                    payload["messages"] = messages
                    time.sleep(0.5)
                    attempt += 1
                    continue
                preview = content[:300] if content else str(exc)
                raise LLMRequestError(
                    f"LLM response content was not valid JSON after {attempts} attempts. "
                    f"Last response preview: {preview}"
                ) from exc
            attempt += 1

        if last_error is not None:
            raise LLMRequestError(str(last_error)) from last_error
        raise LLMRequestError("LLM request failed for an unknown reason.")

    def parse_structured(self, schema: type[BaseModel], prompt: str, system: str = "") -> BaseModel:
        payload = self.parse_json(prompt, system)
        try:
            return schema.model_validate(payload)
        except Exception:
            repair_prompt = (
                "Repair this JSON so it validates against the supplied Pydantic schema. "
                "Return only one JSON object.\n"
                f"schema: {schema.model_json_schema()}\n"
                f"json: {payload}"
            )
            return schema.model_validate(self.parse_json(repair_prompt, system))

    def _should_retry_with_fallback(self, finish_reason: str, used_fallback_model: bool) -> bool:
        fallback_model = self.config.fallback_model
        return (
            not used_fallback_model
            and bool(fallback_model)
            and fallback_model != self.config.model
            and str(finish_reason or "").lower() == "length"
        )

    def _parse_json_content(self, content: str) -> dict:
        text = str(content or "").strip()
        if text.startswith("```"):
            text = text.strip("`").strip()
            if text.lower().startswith("json"):
                text = text[4:].strip()
        text = self._sanitize_json_text(text)
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            start_candidates = [index for index in (text.find("{"), text.find("[")) if index >= 0]
            if not start_candidates:
                raise
            start = min(start_candidates)
            end = max(text.rfind("}"), text.rfind("]"))
            if end <= start:
                raise
            extracted = text[start : end + 1]
            extracted = self._sanitize_json_text(extracted)
            return json.loads(extracted)

    def _sanitize_json_text(self, text: str) -> str:
        text = text.replace("“", '"').replace("”", '"')
        text = text.replace("‘", "'").replace("’", "'")
        text = text.replace(" ", " ")
        text = re.sub(r",\s*([}\]])", r"\1", text)
        return text

    def _build_transient_error(self, exc: Exception, attempts: int) -> LLMRequestError:
        attempt_text = f"{attempts} attempt" if attempts == 1 else f"{attempts} consecutive attempts"
        if isinstance(exc, httpx.ReadTimeout):
            return LLMRequestError(
                f"LLM read timed out after {self.config.timeout_seconds}s on {attempt_text}. "
                "Use a faster model/provider or increase llm.timeout_seconds in config.json."
            )
        if isinstance(exc, httpx.TimeoutException):
            return LLMRequestError(
                f"LLM request timed out after {self.config.timeout_seconds}s on {attempt_text}. "
                "Check network access and llm.timeout_seconds."
            )
        if isinstance(exc, httpx.RemoteProtocolError):
            return LLMRequestError(
                f"LLM provider disconnected before sending a response on {attempt_text}. "
                f"base_url={self.config.base_url}, model={self.config.model}. "
                "Check whether the provider endpoint/model is valid, or try another compatible provider."
            )
        if isinstance(exc, httpx.ConnectError):
            return LLMRequestError(
                f"LLM provider connection failed on {attempt_text}. "
                f"base_url={self.config.base_url}, model={self.config.model}. "
                "Check local network access, firewall/proxy settings, and provider availability."
            )
        return LLMRequestError(str(exc))
