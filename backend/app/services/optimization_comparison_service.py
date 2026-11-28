"""Shared-data strategy comparisons and one-factor sensitivity runs."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.optimization import OptimizationRun
from app.or_engine.schemas import ObjectiveStrategy
from app.schemas.optimization import (
    OptimizationComparisonRequest,
    OptimizationSensitivityRequest,
    OptimizationRunRequest,
)
from app.services.optimization_service import build_problem_from_db, execute_optimization_run

PARETO_METRICS = (
    ("total_cost", "cost_breakdown", "total_cost", False),
    ("service_level_pct", "kpis", "service_level_pct", True),
    ("inventory_holding_cost", "kpis", "inventory_holding_cost", False),
)


def _request_from_comparison(
    request: OptimizationComparisonRequest,
    strategy: ObjectiveStrategy,
) -> OptimizationRunRequest:
    return OptimizationRunRequest(
        name=f"{request.name} · {strategy.value}",
        horizon_days=request.horizon_days,
        purchasing_budget=request.purchasing_budget,
        time_limit_seconds=request.time_limit_seconds,
        mip_gap=request.mip_gap,
        objective_strategy=strategy,
        minimum_service_level_pct=request.minimum_service_level_pct,
        minimum_ending_inventory_by_product=request.minimum_ending_inventory_by_product,
        minimum_ending_inventory_by_material=request.minimum_ending_inventory_by_material,
        constraints=request.constraints,
        assumptions=request.assumptions,
    )


def _pareto_frontier(runs: list[OptimizationRun]) -> tuple[list[str], list[str]]:
    eligible = [
        run
        for run in runs
        if run.status in {"OPTIMAL", "FEASIBLE"}
        and run.validation_report.get("is_valid", False)
    ]
    dimensions = list(PARETO_METRICS)
    if eligible and all(
        run.kpis.get("supplier_disruption_exposure") is not None
        for run in eligible
    ):
        dimensions.append(
            ("supplier_disruption_exposure", "kpis", "supplier_disruption_exposure", False)
        )

    def values(run: OptimizationRun) -> list[float]:
        return [
            float(getattr(run, source).get(metric, 0.0))
            for _label, source, metric, _maximize in dimensions
        ]

    frontier: list[str] = []
    for candidate in eligible:
        candidate_values = values(candidate)
        dominated = False
        for other in eligible:
            if other.id == candidate.id:
                continue
            other_values = values(other)
            at_least_as_good = all(
                (other_value >= candidate_value if maximize else other_value <= candidate_value)
                for other_value, candidate_value, (_label, _source, _metric, maximize)
                in zip(other_values, candidate_values, dimensions, strict=True)
            )
            strictly_better = any(
                (other_value > candidate_value if maximize else other_value < candidate_value)
                for other_value, candidate_value, (_label, _source, _metric, maximize)
                in zip(other_values, candidate_values, dimensions, strict=True)
            )
            if at_least_as_good and strictly_better:
                dominated = True
                break
        if not dominated:
            frontier.append(candidate.run_code)
    return frontier, [metric[0] for metric in dimensions]


def run_strategy_comparison(
    db: Session,
    request: OptimizationComparisonRequest,
) -> tuple[str, list[OptimizationRun], list[str], list[str]]:
    """Solve each named objective against an identical operational input snapshot."""
    comparison_id = str(uuid.uuid4())
    first_request = _request_from_comparison(request, request.strategies[0])
    baseline_problem = build_problem_from_db(db, first_request)
    runs: list[OptimizationRun] = []
    for strategy in request.strategies:
        run_request = _request_from_comparison(request, strategy)
        problem = baseline_problem.model_copy(
            deep=True,
            update={
                "config": baseline_problem.config.model_copy(
                    update={"objective_strategy": strategy}
                )
            },
        )
        runs.append(
            execute_optimization_run(
                db,
                run_request,
                comparison_group_id=comparison_id,
                problem_override=problem,
            )
        )
    frontier, dimensions = _pareto_frontier(runs)
    return comparison_id, runs, frontier, dimensions


def run_sensitivity_analysis(
    db: Session,
    request: OptimizationSensitivityRequest,
) -> tuple[str, OptimizationRun, OptimizationRun, dict[str, float | None]]:
    """Compare baseline and one explicit assumption change under the same objective."""
    comparison_id = str(uuid.uuid4())
    baseline_request = OptimizationRunRequest(
        name=f"{request.name} · baseline",
        horizon_days=request.horizon_days,
        purchasing_budget=request.purchasing_budget,
        time_limit_seconds=request.time_limit_seconds,
        mip_gap=request.mip_gap,
        objective_strategy=request.strategy,
        minimum_service_level_pct=request.minimum_service_level_pct,
        constraints=request.constraints,
    )
    adjusted_request = baseline_request.model_copy(
        update={
            "name": f"{request.name} · adjusted",
            "assumptions": request.assumptions,
        }
    )
    baseline = execute_optimization_run(
        db,
        baseline_request,
        comparison_group_id=comparison_id,
    )
    adjusted = execute_optimization_run(
        db,
        adjusted_request,
        comparison_group_id=comparison_id,
    )

    def difference(source: str, metric: str) -> float | None:
        base_value = getattr(baseline, source).get(metric)
        adjusted_value = getattr(adjusted, source).get(metric)
        if base_value is None or adjusted_value is None:
            return None
        return round(float(adjusted_value) - float(base_value), 4)

    deltas = {
        "objective_value": (
            round(float(adjusted.objective_value) - float(baseline.objective_value), 4)
            if adjusted.objective_value is not None and baseline.objective_value is not None
            else None
        ),
        "total_cost": difference("cost_breakdown", "total_cost"),
        "procurement_cost": difference("cost_breakdown", "procurement_cost"),
        "production_cost": difference("cost_breakdown", "production_cost"),
        "inventory_holding_cost": difference("kpis", "inventory_holding_cost"),
        "service_level_pct": difference("kpis", "service_level_pct"),
        "unfulfilled_units": difference("kpis", "unfulfilled_units"),
        "expired_units": difference("kpis", "total_expired_units"),
        "capacity_utilization_pct": difference("kpis", "avg_line_utilization_pct"),
        "supplier_disruption_exposure": difference("kpis", "supplier_disruption_exposure"),
        "runtime_seconds": round(adjusted.solve_time_seconds - baseline.solve_time_seconds, 4),
    }
    return comparison_id, baseline, adjusted, deltas
