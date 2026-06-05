# 配置模型与加载逻辑：所有可调参数集中管理，通过 config.json 覆盖默认值
from __future__ import annotations

import json
import os
from pathlib import Path

from pydantic import BaseModel, Field


PROJECT_ROOT = Path(__file__).resolve().parents[1]

# LLM 调用参数，支持 OpenAI 兼容接口
class LLMConfig(BaseModel):
    provider: str = "openai_compatible"
    api_key: str = ""
    base_url: str = "https://api.openai.com/v1"
    model: str = "deepseek-v4-pro"
    fast_model: str = "deepseek-v4-flash"
    pro_model: str = "deepseek-v4-pro"
    fallback_model: str | None = None
    task_models: dict[str, str] = Field(
        default_factory=lambda: {
            "intent_parse": "fast",
            "plan_node": "fast",
            "reevaluate": "pro",
            "operation": "pro",
        }
    )
    max_tokens: int | None = None
    use_response_format: bool = True
    task_max_tokens: dict[str, int] = Field(
        default_factory=lambda: {
            "intent_parse": 1000,
            "plan_node": 4096,
            "reevaluate": 1600,
            "operation": 1600,
        }
    )
    task_response_format: dict[str, bool] = Field(
        default_factory=lambda: {
            "intent_parse": True,
            "plan_node": False,
            "reevaluate": True,
            "operation": True,
        }
    )
    task_timeout_seconds: dict[str, int] = Field(
        default_factory=lambda: {
            "plan_node": 120,
        }
    )
    task_max_retries: dict[str, int] = Field(
        default_factory=lambda: {
            "plan_node": 1,
        }
    )
    temperature: float = 0.2
    timeout_seconds: int = 180
    max_retries: int = 2

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key and self.api_key != "YOUR_API_KEY_HERE")

    def for_task(self, task: str) -> "LLMConfig":
        profile = self.task_models.get(task, self.model)
        model = {"fast": self.fast_model, "pro": self.pro_model}.get(profile, profile)
        if os.getenv("LLM_MODEL"):
            model = os.environ["LLM_MODEL"]
        fallback_model = self.fallback_model
        if not fallback_model and profile == "fast" and self.pro_model != model:
            fallback_model = self.pro_model
        return self.model_copy(
            update={
                "model": model,
                "fallback_model": fallback_model,
                "max_tokens": self.task_max_tokens.get(task, self.max_tokens),
                "use_response_format": self.task_response_format.get(task, self.use_response_format),
                "timeout_seconds": self.task_timeout_seconds.get(task, self.timeout_seconds),
                "max_retries": self.task_max_retries.get(task, self.max_retries),
            }
        )

# Agent 行为的默认参数
class AgentConfig(BaseModel):
    default_user_id: str = "u_001"
    default_region: str = "guangzhou"
    default_district: str = "tianhe"
    default_start_time: str = "14:00"
    default_duration_hours: int = 5
    default_max_distance_km: int = 8
    candidate_count: int = 3
    use_langgraph: bool = True
    enable_legacy_fallback: bool = True
    require_execution_confirmation: bool = True

# 文件记忆系统的存储路径配置
class MemoryConfig(BaseModel):
    base_dir: str = "memory"
    rl_policy_path: str = "memory/global/rl_policy.json"
    plan_cache_path: str = "memory/cache/plan_memory.sqlite"
    graph_checkpoint_path: str = "memory/cache/agent_graph.sqlite"
    plan_cache_enabled: bool = True

# Demo Mock 数据开关
class MockConfig(BaseModel):
    enabled: bool = True
    seed: int = 42
    use_amap_routes: bool = True


class AmapConfig(BaseModel):
    api_key: str = ""
    base_url: str = "https://restapi.amap.com"
    timeout_seconds: int = 10

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key and self.api_key != "YOUR_AMAP_KEY_HERE")

# 运行时行为
class RuntimeConfig(BaseModel):
    log_level: str = "info"
    json_stdout: bool = True

# 应用总配置：聚合所有子模块配置
class AppConfig(BaseModel):
    llm: LLMConfig = Field(default_factory=LLMConfig)
    agent: AgentConfig = Field(default_factory=AgentConfig)
    memory: MemoryConfig = Field(default_factory=MemoryConfig)
    mock: MockConfig = Field(default_factory=MockConfig)
    amap: AmapConfig = Field(default_factory=AmapConfig)
    runtime: RuntimeConfig = Field(default_factory=RuntimeConfig)

# 从 config.json 加载配置，文件缺失时返回默认值（allow_missing=True）
def load_config(path: str | Path | None = None, allow_missing: bool = True) -> AppConfig:
    config_path = Path(path) if path else PROJECT_ROOT / "config.json"
    if not config_path.is_absolute():
        config_path = PROJECT_ROOT / config_path

    if not config_path.exists():
        if allow_missing:
            return _apply_env_overrides(AppConfig())
        raise FileNotFoundError(
            f"Missing config file: {config_path}. Copy config.example.json to config.json and fill it."
        )

    data = json.loads(config_path.read_text(encoding="utf-8-sig"))
    config = AppConfig.model_validate(data)
    return _apply_env_overrides(config)


def _apply_env_overrides(config: AppConfig) -> AppConfig:
    update: dict = {}
    llm_update: dict = {}
    if os.getenv("LLM_MODEL"):
        llm_update["model"] = os.environ["LLM_MODEL"]
    if os.getenv("LLM_FAST_MODEL"):
        llm_update["fast_model"] = os.environ["LLM_FAST_MODEL"]
    if os.getenv("LLM_PRO_MODEL"):
        llm_update["pro_model"] = os.environ["LLM_PRO_MODEL"]
    if os.getenv("LLM_BASE_URL"):
        llm_update["base_url"] = os.environ["LLM_BASE_URL"]
    if os.getenv("LLM_API_KEY"):
        llm_update["api_key"] = os.environ["LLM_API_KEY"]
    if os.getenv("LLM_TIMEOUT_SECONDS"):
        llm_update["timeout_seconds"] = int(os.environ["LLM_TIMEOUT_SECONDS"])
    if os.getenv("LLM_MAX_RETRIES"):
        llm_update["max_retries"] = int(os.environ["LLM_MAX_RETRIES"])
    if llm_update:
        update["llm"] = config.llm.model_dump() | llm_update
    memory_update: dict = {}
    if os.getenv("PLAN_CACHE_PATH"):
        memory_update["plan_cache_path"] = os.environ["PLAN_CACHE_PATH"]
    if os.getenv("GRAPH_CHECKPOINT_PATH"):
        memory_update["graph_checkpoint_path"] = os.environ["GRAPH_CHECKPOINT_PATH"]
    if os.getenv("PLAN_CACHE_ENABLED"):
        memory_update["plan_cache_enabled"] = os.environ["PLAN_CACHE_ENABLED"].lower() not in {"0", "false", "no"}
    if memory_update:
        update["memory"] = config.memory.model_dump() | memory_update
    amap_update: dict = {}
    if os.getenv("AMAP_KEY"):
        amap_update["api_key"] = os.environ["AMAP_KEY"]
    if os.getenv("AMAP_API_KEY"):
        amap_update["api_key"] = os.environ["AMAP_API_KEY"]
    if os.getenv("AMAP_BASE_URL"):
        amap_update["base_url"] = os.environ["AMAP_BASE_URL"]
    if os.getenv("AMAP_TIMEOUT_SECONDS"):
        amap_update["timeout_seconds"] = int(os.environ["AMAP_TIMEOUT_SECONDS"])
    if amap_update:
        update["amap"] = config.amap.model_dump() | amap_update
    if not update:
        return config
    return AppConfig.model_validate(config.model_dump() | update)
