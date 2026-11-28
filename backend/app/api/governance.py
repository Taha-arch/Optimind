"""Human review, approval history, and agent audit-trace endpoints."""

from __future__ import annotations

import hmac
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.models.governance import AgentTrace, ApprovalRequest, AuditLog
from app.schemas.governance import (
    AgentTraceRead,
    ApprovalDecision,
    ApprovalRequestCreate,
    ApprovalRequestRead,
    AuditLogRead,
    GovernanceStatus,
)
from app.services.governance_service import (
    ApprovalConflictError,
    ApprovalRequestNotFoundError,
    approvals_enabled,
    decide_approval,
    request_human_approval,
)

router = APIRouter(prefix="/api/v1/governance", tags=["governance"])


def require_approver(
    authorization: Annotated[str | None, Header()] = None,
) -> str:
    settings = get_settings()
    configured_token = settings.governance_approver_token.get_secret_value()
    if not approvals_enabled():
        raise HTTPException(
            status_code=503,
            detail=(
                "Approval decisions are disabled. Enable simulated mode and configure "
                "GOVERNANCE_APPROVER_TOKEN with at least 32 characters, then restart the backend."
            ),
        )
    scheme, separator, supplied_token = (authorization or "").partition(" ")
    if not separator or scheme.lower() != "bearer" or not hmac.compare_digest(configured_token, supplied_token):
        raise HTTPException(
            status_code=401,
            detail="A valid approver bearer token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return settings.governance_approver_id


@router.get("/status", response_model=GovernanceStatus)
def governance_status() -> GovernanceStatus:
    enabled = approvals_enabled()
    return GovernanceStatus(
        approvals_enabled=enabled,
        detail=(
            "Approver token is configured. Decisions remain review-only."
            if enabled
            else "Approval flow is disabled unless simulated mode is enabled and a 32-character approver token is configured."
        ),
    )


@router.post("/approvals", response_model=ApprovalRequestRead, status_code=201)
def create_approval_request(
    request: ApprovalRequestCreate,
    db: Session = Depends(get_db),
) -> ApprovalRequest:
    try:
        return request_human_approval(db, request)
    except ApprovalRequestNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ApprovalConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/approvals", response_model=list[ApprovalRequestRead])
def list_approval_requests(
    limit: int = Query(default=100, ge=1, le=500),
    _approver_id: str = Depends(require_approver),
    db: Session = Depends(get_db),
) -> list[ApprovalRequest]:
    return list(
        db.scalars(
            select(ApprovalRequest)
            .order_by(ApprovalRequest.created_at.desc())
            .limit(limit)
        ).all()
    )


@router.post("/approvals/{approval_id}/decision", response_model=ApprovalRequestRead)
def decide_approval_endpoint(
    approval_id: int,
    request: ApprovalDecision,
    approver_id: str = Depends(require_approver),
    db: Session = Depends(get_db),
) -> ApprovalRequest:
    try:
        return decide_approval(
            db,
            approval_id,
            request.decision,
            request.reason,
            approver_id,
        )
    except ApprovalRequestNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ApprovalConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/audit", response_model=list[AuditLogRead])
def list_audit_events(
    limit: int = Query(default=100, ge=1, le=500),
    _approver_id: str = Depends(require_approver),
    db: Session = Depends(get_db),
) -> list[AuditLog]:
    return list(
        db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)).all()
    )


@router.get("/traces", response_model=list[AgentTraceRead])
def list_agent_traces(
    limit: int = Query(default=100, ge=1, le=500),
    _approver_id: str = Depends(require_approver),
    db: Session = Depends(get_db),
) -> list[AgentTrace]:
    return list(
        db.scalars(select(AgentTrace).order_by(AgentTrace.created_at.desc()).limit(limit)).all()
    )
