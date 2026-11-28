"""Typed contracts for the local operations copilot."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.scenario import ScenarioComparison, ScenarioOverrides


AgentIntent = Literal["knowledge", "demand", "planning", "scenario", "operations"]


class AgentRequest(BaseModel):
    query: str = Field(min_length=2, max_length=4000)


class AgentCitation(BaseModel):
    document_id: str
    filename: str
    version: str
    page_or_section: str
    source: str


class AgentResponse(BaseModel):
    intent: AgentIntent
    status: Literal["completed", "llm_unavailable", "tool_error"]
    answer: str
    tool_name: str
    tool_result: dict
    citations: list[AgentCitation] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    execution_trace: list[str] = Field(default_factory=list)
    trace_id: int | None = None


