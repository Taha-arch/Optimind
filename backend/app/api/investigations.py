"""Persisted operational investigation execution and human-review endpoints."""

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.governance import require_approver
from app.agents.investigation import execute_investigation
from app.core.database import get_db
from app.models.governance import AuditLog
from app.models.investigation import Investigation
from app.schemas.investigation import (
    InvestigationCreate,
    InvestigationRead,
    InvestigationReviewUpdate,
)

router = APIRouter(prefix="/api/v1/investigations", tags=["investigations"])


@router.post(
    "",
    response_model=InvestigationRead,
    status_code=status.HTTP_201_CREATED,
)
def create_investigation(
    request: InvestigationCreate,
    db: Session = Depends(get_db),
) -> Investigation:
    record = Investigation(
        user_request=request.user_request,
        status="PENDING",
        related_alert_ids=request.related_alert_ids,
        approval_status="NOT_REQUIRED",
        llm_status="NOT_USED",
        is_simulated=True,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return execute_investigation(
        db,
        record.id,
        request.user_request,
        request.horizon_days,
        request.related_alert_ids,
    )


@router.get("", response_model=list[InvestigationRead])
def list_investigations(
    limit: int = Query(default=50, ge=1, le=200),
    status_filter: Annotated[str | None, Query(alias="status", pattern="^(PENDING|RUNNING|COMPLETED|PARTIAL|FAILED)$")] = None,
    db: Session = Depends(get_db),
) -> list[Investigation]:
    statement = select(Investigation).order_by(Investigation.created_at.desc())
    if status_filter is not None:
        statement = statement.where(Investigation.status == status_filter)
    return list(db.scalars(statement.limit(limit)).all())


@router.get("/{investigation_id}", response_model=InvestigationRead)
def get_investigation(
    investigation_id: int,
    db: Session = Depends(get_db),
) -> Investigation:
    record = db.get(Investigation, investigation_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Investigation {investigation_id} was not found.")
    return record


@router.patch("/{investigation_id}/review", response_model=InvestigationRead)
def review_investigation(
    investigation_id: int,
    request: InvestigationReviewUpdate,
    approver_id: str = Depends(require_approver),
    db: Session = Depends(get_db),
) -> Investigation:
    record = db.get(Investigation, investigation_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Investigation {investigation_id} was not found.")
    if record.status not in {"COMPLETED", "PARTIAL"}:
        raise HTTPException(status_code=409, detail="Only completed or partial investigations can be reviewed.")
    if record.approval_status != "PENDING_REVIEW":
        raise HTTPException(status_code=409, detail="This investigation is not awaiting human review.")
    record.approval_status = request.approval_status
    record.approval_note = request.note
    record.reviewed_by = approver_id
    record.reviewed_at = datetime.now(timezone.utc)
    record.updated_at = record.reviewed_at
    db.add(
        AuditLog(
            event_type=f"INVESTIGATION_{request.approval_status}",
            entity_type="investigation",
            entity_id=record.id,
            actor_id=approver_id,
            details={"note": request.note},
            is_simulated=record.is_simulated,
        )
    )
    db.commit()
    db.refresh(record)
    return record
