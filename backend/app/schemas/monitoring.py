"""API contracts for persisted operational monitoring alerts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AlertSeverity = Literal["CRITICAL", "WARNING", "INFO"]
AlertStatus = Literal[
    "OPEN",
    "ACKNOWLEDGED",
    "INVESTIGATING",
    "RESOLVED",
    "DISMISSED",
]


class MonitoringAlertEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_type: str
    from_status: str | None
    to_status: str | None
    actor_id: str
    note: str | None
    details: dict
    created_at: datetime


class MonitoringAlertRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    rule_id: str
    severity: AlertSeverity
    title: str
    description: str
    status: AlertStatus
    condition_active: bool
    evidence: dict
    affected_records: list[dict]
    recommended_action: str
    first_detected_at: datetime
    last_detected_at: datetime
    occurrence_count: int
    is_simulated: bool


class MonitoringAlertDetail(MonitoringAlertRead):
    events: list[MonitoringAlertEventRead]


class MonitoringAlertList(BaseModel):
    items: list[MonitoringAlertRead]
    total: int
    limit: int
    offset: int


class MonitoringSummary(BaseModel):
    total_active: int
    condition_active: int
    by_severity: dict[AlertSeverity, int]
    by_status: dict[AlertStatus, int]
    last_detected_at: datetime | None


class MonitoringAlertStatusUpdate(BaseModel):
    status: Literal["ACKNOWLEDGED", "INVESTIGATING", "RESOLVED", "DISMISSED"]
    note: str | None = Field(default=None, max_length=2000)


class MonitoringScanResponse(BaseModel):
    scanned_at: datetime
    candidate_count: int
    created_count: int
    updated_count: int
    inactive_count: int


class MonitoringStatusResponse(BaseModel):
    enabled: bool
    interval_seconds: int
    detail: str
