"""Application configuration loaded from environment variables."""

from functools import lru_cache
from typing import List

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized configuration for KPH OptiMind."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "KPH OptiMind"
    app_env: str = "development"
    simulated_mode: bool = True
    log_level: str = "INFO"

    database_url: str = (
        "postgresql+psycopg://optimind:optimind_dev_pw@localhost:5432/optimind"
    )
    redis_url: str = "redis://localhost:6379/0"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    default_planning_horizon_days: int = 7
    solver_time_limit_seconds: int = 60
    solver_mip_gap: float = 0.01

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "gemma3:4b"
    ollama_timeout_seconds: int = 60

    governance_approver_token: SecretStr = SecretStr("")
    governance_approver_id: str = "local-approver"

    monitoring_enabled: bool = True
    monitoring_interval_seconds: int = Field(default=300, ge=10)
    monitoring_horizon_days: int = Field(default=7, ge=1, le=30)
    monitoring_plan_max_age_hours: int = Field(default=24, ge=1, le=720)
    monitoring_expiry_window_days: int = Field(default=7, ge=0, le=365)
    monitoring_expiry_critical_days: int = Field(default=2, ge=0, le=365)
    monitoring_capacity_warning_pct: float = Field(default=90.0, gt=0, le=100)
    monitoring_warehouse_warning_pct: float = Field(default=90.0, gt=0, le=100)
    monitoring_budget_warning_pct: float = Field(default=80.0, gt=0, le=100)
    monitoring_budget_critical_pct: float = Field(default=100.0, gt=0)

    chroma_persist_dir: str = "./data/chroma"
    embedding_model: str = "intfloat/multilingual-e5-base"
    # sentence_transformers is the production local model.
    # hashing is an explicit offline test backend. It is never selected automatically.
    embedding_backend: str = "sentence_transformers"
    rag_top_k: int = 5
    rag_score_threshold: float = 0.35

    @model_validator(mode="after")
    def validate_monitoring_thresholds(self) -> "Settings":
        if self.monitoring_budget_warning_pct >= self.monitoring_budget_critical_pct:
            raise ValueError(
                "MONITORING_BUDGET_CRITICAL_PCT must exceed MONITORING_BUDGET_WARNING_PCT."
            )
        if self.monitoring_expiry_critical_days > self.monitoring_expiry_window_days:
            raise ValueError(
                "MONITORING_EXPIRY_CRITICAL_DAYS cannot exceed MONITORING_EXPIRY_WINDOW_DAYS."
            )
        return self

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
