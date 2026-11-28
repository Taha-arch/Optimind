"""Pydantic contracts for review-only decision governance."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class GovernanceStatus(BaseModel):
    approvals_enabled: bool
    detail: str


class ApprovalRequestCreate(BaseModel):
    optimization_run_id: int = Field(gt=0)
    requested_by: str = Field(default="operator", min_length=1, max_length=80)
    request_reason: str = Field(min_length=3, max_length=2000)


class ApprovalDecision(BaseModel):
    decision: Literal["APPROVED", "REJECTED"]
    reason: str = Field(min_length=3, max_length=2000)


class ApprovalRequestRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    optimization_run_id: int
    scenario_id: int | None
    agent_trace_id: int | None
    status: Literal["PENDING", "APPROVED", "REJECTED"]
    requested_by: str
    request_reason: str
    decision_by: str | None
    decision_reason: str | None
    decision_at: datetime | None
    is_simulated: bool
    created_at: datetime


class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_type: str
    entity_type: str
    entity_id: int
    actor_id: str
    details: dict
    is_simulated: bool
    created_at: datetime


class AgentTraceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_request: str
    intent: str
    tool_name: str
    status: str
    answer: str
    tool_result: dict
    citations: list
    warnings: list
    execution_trace: list
    is_simulated: bool
    created_at: datetime
