"""Operational monitoring execution, persisted alerts, and lifecycle endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.models.monitoring import ACTIVE_ALERT_STATUSES, MonitoringAlert
from app.schemas.monitoring import (
    AlertSeverity,
    AlertStatus,
    MonitoringAlertDetail,
    MonitoringAlertList,
    MonitoringAlertRead,
    MonitoringAlertStatusUpdate,
    MonitoringScanResponse,
    MonitoringStatusResponse,
    MonitoringSummary,
)
from app.services.monitoring_service import (
    MonitoringAlertNotFoundError,
    MonitoringAlertTransitionError,
    MonitoringScanInProgressError,
    scan_and_persist_alerts,
    update_alert_status,
)

router = APIRouter(prefix="/api/v1/monitoring", tags=["monitoring"])


@router.get("/status", response_model=MonitoringStatusResponse)
def monitoring_status() -> MonitoringStatusResponse:
    settings = get_settings()
    return MonitoringStatusResponse(
        enabled=settings.monitoring_enabled,
        interval_seconds=settings.monitoring_interval_seconds,
        detail=(
            "A single-process background task runs deterministic scans and persists alerts."
            if settings.monitoring_enabled
            else "Scheduled scans are disabled; use POST /api/v1/monitoring/run to scan manually."
        ),
    )


@router.get("/summary", response_model=MonitoringSummary)
def get_monitoring_summary(db: Session = Depends(get_db)) -> MonitoringSummary:
    status_rows = db.execute(
        select(MonitoringAlert.status, func.count(MonitoringAlert.id)).group_by(
            MonitoringAlert.status
        )
    ).all()
    by_status: dict[str, int] = {
        status: int(count) for status, count in status_rows
    }
    active_rows = db.execute(
        select(MonitoringAlert.severity, func.count(MonitoringAlert.id))
        .where(MonitoringAlert.status.in_(ACTIVE_ALERT_STATUSES))
        .group_by(MonitoringAlert.severity)
    ).all()
    by_severity = {severity: int(count) for severity, count in active_rows}
    for severity in ("CRITICAL", "WARNING", "INFO"):
        by_severity.setdefault(severity, 0)
    for status in ("OPEN", "ACKNOWLEDGED", "INVESTIGATING", "RESOLVED", "DISMISSED"):
        by_status.setdefault(status, 0)
    total_active = sum(by_status[status] for status in ACTIVE_ALERT_STATUSES)
    condition_active = int(
        db.scalar(
            select(func.count(MonitoringAlert.id)).where(
                MonitoringAlert.status.in_(ACTIVE_ALERT_STATUSES),
                MonitoringAlert.condition_active.is_(True),
            )
        )
        or 0
    )
    last_detected_at = db.scalar(select(func.max(MonitoringAlert.last_detected_at)))
    return MonitoringSummary(
        total_active=total_active,
        condition_active=condition_active,
        by_severity=by_severity,
        by_status=by_status,
        last_detected_at=last_detected_at,
    )


@router.get("/alerts", response_model=MonitoringAlertList)
def list_monitoring_alerts(
    severity: AlertSeverity | None = None,
    status: AlertStatus | None = None,
    rule_id: Annotated[str | None, Query(min_length=1, max_length=80)] = None,
    active_only: bool = True,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> MonitoringAlertList:
    statement = select(MonitoringAlert)
    count_statement = select(func.count(MonitoringAlert.id))
    if status is not None:
        statement = statement.where(MonitoringAlert.status == status)
        count_statement = count_statement.where(MonitoringAlert.status == status)
    elif active_only:
        statement = statement.where(MonitoringAlert.status.in_(ACTIVE_ALERT_STATUSES))
        count_statement = count_statement.where(
            MonitoringAlert.status.in_(ACTIVE_ALERT_STATUSES)
        )
    if severity is not None:
        statement = statement.where(MonitoringAlert.severity == severity)
        count_statement = count_statement.where(MonitoringAlert.severity == severity)
    if rule_id is not None:
        statement = statement.where(MonitoringAlert.rule_id == rule_id)
        count_statement = count_statement.where(MonitoringAlert.rule_id == rule_id)
    items = list(
        db.scalars(
            statement.order_by(
                MonitoringAlert.condition_active.desc(),
                MonitoringAlert.last_detected_at.desc(),
                MonitoringAlert.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        ).all()
    )
    total = int(db.scalar(count_statement) or 0)
    return MonitoringAlertList(items=items, total=total, limit=limit, offset=offset)


@router.post("/run", response_model=MonitoringScanResponse)
def run_monitoring_scan(
    db: Session = Depends(get_db),
) -> MonitoringScanResponse:
    try:
        result = scan_and_persist_alerts(db)
    except MonitoringScanInProgressError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return MonitoringScanResponse(
        scanned_at=result.scanned_at,
        candidate_count=result.candidate_count,
        created_count=result.created_count,
        updated_count=result.updated_count,
        inactive_count=result.inactive_count,
    )


@router.get("/alerts/{alert_id}", response_model=MonitoringAlertDetail)
def get_monitoring_alert(
    alert_id: int,
    db: Session = Depends(get_db),
) -> MonitoringAlert:
    alert = db.get(MonitoringAlert, alert_id)
    if alert is None:
        raise HTTPException(
            status_code=404,
            detail=f"Monitoring alert {alert_id} was not found.",
        )
    return alert


@router.patch("/alerts/{alert_id}/status", response_model=MonitoringAlertRead)
def set_monitoring_alert_status(
    alert_id: int,
    request: MonitoringAlertStatusUpdate,
    db: Session = Depends(get_db),
) -> MonitoringAlert:
    try:
        return update_alert_status(db, alert_id, request.status, request.note)
    except MonitoringAlertNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except MonitoringAlertTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
