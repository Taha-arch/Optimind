"""Review-only approval workflow and immutable audit-event creation."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.models.governance import ApprovalRequest, AuditLog
from app.models.optimization import OptimizationRun
from app.models.scenario import Scenario
from app.schemas.governance import ApprovalRequestCreate

logger = get_logger("optimind.governance")


class ApprovalConflictError(ValueError):
    """Raised when a recommendation cannot enter the requested approval state."""


class ApprovalRequestNotFoundError(LookupError):
    """Raised when an approval request does not exist."""


def approvals_enabled() -> bool:
    settings = get_settings()
    token = settings.governance_approver_token.get_secret_value()
    return settings.simulated_mode and len(token) >= 32


def request_human_approval(db: Session, request: ApprovalRequestCreate) -> ApprovalRequest:
    if not approvals_enabled():
        raise ApprovalConflictError(
            "Approval requests are disabled until simulated mode and a 32-character approver token are configured."
        )

    run = db.get(OptimizationRun, request.optimization_run_id)
    if run is None:
        raise ApprovalRequestNotFoundError(
            f"Optimization run {request.optimization_run_id} was not found."
        )
    if not run.is_simulated:
        raise ApprovalConflictError("Live operational recommendations cannot be approved by this application.")
    if run.status not in {"OPTIMAL", "FEASIBLE"} or not run.validation_report.get("is_valid", False):
        raise ApprovalConflictError("Only feasible, validated optimization runs can be submitted for review.")

    scenario_id = run.scenario_id
    if scenario_id is not None:
        scenario = db.get(Scenario, scenario_id)
        if scenario is None or scenario.status != "COMPLETED" or scenario.scenario_run_id != run.id:
            raise ApprovalConflictError("The scenario run is not in a completed reviewable state.")

    pending = db.scalar(
        select(ApprovalRequest).where(
            ApprovalRequest.optimization_run_id == run.id,
            ApprovalRequest.status == "PENDING",
        )
    )
    if pending is not None:
        raise ApprovalConflictError("This optimization run already has a pending approval request.")

    approval = ApprovalRequest(
        optimization_run_id=run.id,
        scenario_id=scenario_id,
        status="PENDING",
        requested_by=request.requested_by,
        request_reason=request.request_reason,
        is_simulated=True,
    )
    db.add(approval)
    db.flush()
    db.add(
        AuditLog(
            event_type="APPROVAL_REQUESTED",
            entity_type="approval_request",
            entity_id=approval.id,
            actor_id=request.requested_by,
            details={
                "optimization_run_id": run.id,
                "scenario_id": scenario_id,
                "request_reason": request.request_reason,
                "solver_status": run.status,
                "validation_report": run.validation_report,
                "objective_weights": run.objective_weights,
                "constraints_config": run.constraints_config,
            },
            is_simulated=True,
        )
    )
    db.commit()
    db.refresh(approval)
    logger.info("Approval request %s created for optimization run %s", approval.id, run.id)
    return approval


def decide_approval(
    db: Session,
    approval_id: int,
    decision: str,
    reason: str,
    approver_id: str,
) -> ApprovalRequest:
    approval = db.scalar(
        select(ApprovalRequest)
        .where(ApprovalRequest.id == approval_id)
        .with_for_update()
    )
    if approval is None:
        raise ApprovalRequestNotFoundError(f"Approval request {approval_id} was not found.")
    if approval.status != "PENDING":
        raise ApprovalConflictError(
            f"Approval request {approval_id} is already {approval.status.lower()}."
        )
    if not approval.is_simulated:
        raise ApprovalConflictError("This build cannot decide on live operational recommendations.")

    approval.status = decision
    approval.decision_by = approver_id
    approval.decision_reason = reason
    approval.decision_at = datetime.now(timezone.utc)
    db.add(
        AuditLog(
            event_type=f"APPROVAL_{decision}",
            entity_type="approval_request",
            entity_id=approval.id,
            actor_id=approver_id,
            details={
                "optimization_run_id": approval.optimization_run_id,
                "scenario_id": approval.scenario_id,
                "decision": decision,
                "reason": reason,
            },
            is_simulated=True,
        )
    )
    db.commit()
    db.refresh(approval)
    logger.info("Approval request %s was %s by %s", approval.id, decision.lower(), approver_id)
    return approval
