"""Runtime configuration. One source of truth; env-overridable.

Every threshold the router / verifier / cache uses lives here, so a
benchmark run can pin the exact config that produced its numbers.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="VERICLAIM_", extra="ignore")

    # LLM providers (Phase 3). Empty = deterministic-only mode.
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    default_model: str = "gpt-4o-mini"
    reasoning_model: str = "gpt-4o"
    small_model: str = "gpt-4o-mini"

    # Routing / verification thresholds.
    confidence_threshold: float = 0.75
    cache_similarity_threshold: float = 0.85
    cache_ttl_seconds: int = 86_400

    # Cost model (USD per 1k tokens, Phase 3 router accounting).
    small_model_cost_per_1k: float = 0.00015
    reasoning_model_cost_per_1k: float = 0.005

    # Infra / telemetry.
    redis_url: str = "redis://localhost:6379/0"
    log_level: str = "INFO"
    audit_log_path: str = "data/audit.jsonl"
    # SQLite persistence (Phase 5). ":memory:" for tests.
    db_path: str = "data/vericlaim.db"


settings = Settings()
