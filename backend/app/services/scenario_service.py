"""Persistence and optimization orchestration for what-if scenarios."""

from __future__ import annotations

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.optimization import OptimizationRun
from app.models.scenario import Scenario
from app.or_engine.schemas import ConstraintConfig, ObjectiveStrategy, ObjectiveWeights
from app.schemas.optimization import OptimizationRunRequest
from app.schemas.scenario import ScenarioComparison, ScenarioCreateRequest
from app.services.optimization_service import execute_optimization_run

logger = get_logger("optimind.scenarios")


class ScenarioBaselineNotFoundError(LookupError):
    """Raised when a requested baseline optimization run does not exist."""


def compare_optimization_runs(
    baseline: OptimizationRun,
    scenario: OptimizationRun,
) -> ScenarioComparison:
    baseline_cost = float(baseline.cost_breakdown.get("total_cost", 0.0))
    scenario_cost = float(scenario.cost_breakdown.get("total_cost", 0.0))
    baseline_service = float(baseline.kpis.get("service_level_pct", 0.0))
    scenario_service = float(scenario.kpis.get("service_level_pct", 0.0))
    return ScenarioComparison(
        baseline_run_code=baseline.run_code,
        scenario_run_code=scenario.run_code,
        baseline_status=baseline.status,
        scenario_status=scenario.status,
        baseline_total_cost=baseline_cost,
        scenario_total_cost=scenario_cost,
        total_cost_delta=round(scenario_cost - baseline_cost, 2),
        baseline_service_level_pct=baseline_service,
        scenario_service_level_pct=scenario_service,
        service_level_delta_pct=round(scenario_service - baseline_service, 2),
    )


def create_scenario(
    db: Session,
    request: ScenarioCreateRequest,
) -> Scenario:
    """Persist an isolated assumption set, re-optimize, and save its comparison."""
    baseline = db.get(OptimizationRun, request.baseline_run_id)
    if baseline is None:
        raise ScenarioBaselineNotFoundError(
            f"Baseline optimization run {request.baseline_run_id} was not found."
        )
    if baseline.status not in {"OPTIMAL", "FEASIBLE"} or not baseline.validation_report.get("is_valid", False):
        raise ValueError("A scenario requires a feasible, validated baseline optimization run.")

    record = Scenario(
        name=request.name,
        description=request.description,
        baseline_run_id=baseline.id,
        status="RUNNING",
        overrides=request.overrides.model_dump(),
        is_simulated=True,
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    run_request = OptimizationRunRequest(
        name=f"{request.name} - scenario plan",
        horizon_days=baseline.horizon_days,
        purchasing_budget=baseline.purchasing_budget,
        objective_strategy=ObjectiveStrategy(baseline.objective_strategy),
        objective_weights=ObjectiveWeights.model_validate(baseline.objective_weights),
        minimum_service_level_pct=baseline.constraints_config.get(
            "minimum_service_level_pct"
        ),
        minimum_ending_inventory_by_product=baseline.constraints_config.get(
            "minimum_ending_inventory_by_product", {}
        ),
        minimum_ending_inventory_by_material=baseline.constraints_config.get(
            "minimum_ending_inventory_by_material", {}
        ),
        constraints=ConstraintConfig.model_validate(baseline.constraints_config),
        scenario_id=record.id,
    )

    try:
        scenario_run = execute_optimization_run(
            db,
            run_request,
            overrides=request.overrides.model_dump(),
        )
    except (SQLAlchemyError, RuntimeError, ValueError) as exc:
        db.rollback()
        failed_record = db.get(Scenario, record.id)
        if failed_record is not None:
            failed_record.status = "FAILED"
            failed_record.failure_reason = str(exc)
            db.commit()
        logger.exception("Scenario %s failed during re-optimization", record.id)
        raise

    record.scenario_run_id = scenario_run.id
    record.comparison = compare_optimization_runs(baseline, scenario_run).model_dump()
    record.status = "COMPLETED"
    db.commit()
    db.refresh(record)
    return record


def get_scenario(db: Session, scenario_id: int) -> Scenario | None:
    return db.get(Scenario, scenario_id)
