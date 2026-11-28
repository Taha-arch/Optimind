"""Typed contracts for persisted operational investigations."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class InvestigationCreate(BaseModel):
    user_request: str = Field(min_length=8, max_length=4000)
    horizon_days: int = Field(default=7, ge=1, le=30)
    related_alert_ids: list[int] = Field(default_factory=list, max_length=50)

    @field_validator("related_alert_ids")
    @classmethod
    def validate_alert_ids(cls, values: list[int]) -> list[int]:
        if any(value <= 0 for value in values):
            raise ValueError("Related alert IDs must be positive.")
        if len(values) != len(set(values)):
            raise ValueError("Related alert IDs must be unique.")
        return values


class InvestigationToolInput(BaseModel):
    horizon_days: int = Field(default=7, ge=1, le=30)
    top_k: int = Field(default=5, ge=1, le=20)


class InvestigationToolExecution(BaseModel):
    tool_name: str
    status: Literal["COMPLETED", "FAILED", "SKIPPED"]
    input: dict
    output: dict | None = None
    error: str | None = None
    started_at: datetime
    completed_at: datetime
    duration_ms: int = Field(ge=0)


class InvestigationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_request: str
    status: Literal["PENDING", "RUNNING", "COMPLETED", "PARTIAL", "FAILED"]
    identified_domains: list[str]
    related_alert_ids: list[int]
    evidence_references: list[dict]
    retrieved_documents: list[dict]
    tool_executions: list[dict]
    root_causes: list[dict]
    optimization_experiments: list[dict]
    recommended_decisions: list[dict]
    executive_summary: str
    approval_status: Literal["NOT_REQUIRED", "PENDING_REVIEW", "APPROVED", "REJECTED"]
    approval_note: str | None
    reviewed_by: str | None
    reviewed_at: datetime | None
    llm_status: Literal["NOT_USED", "AVAILABLE", "UNAVAILABLE"]
    progress: list[dict]
    warnings: list[str]
    error_detail: str | None
    data_classification: Literal["simulated", "actual", "mixed", "no_data"]
    is_simulated: bool
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


class InvestigationReviewUpdate(BaseModel):
    approval_status: Literal["APPROVED", "REJECTED"]
    note: str = Field(min_length=3, max_length=2000)
