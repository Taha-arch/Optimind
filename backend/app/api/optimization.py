"""Optimization execution and run retrieval API endpoints."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.master_data import Product
from app.models.optimization import OptimizationRun
from app.schemas.optimization import (
    OptimizationComparisonRequest,
    OptimizationComparisonResponse,
    OptimizationRunRequest,
    OptimizationRunResponse,
    OptimizationRunSummary,
    OptimizationSensitivityRequest,
    OptimizationSensitivityResponse,
)
from app.services.optimization_comparison_service import (
    run_sensitivity_analysis,
    run_strategy_comparison,
)
from app.services.optimization_service import execute_optimization_run

router = APIRouter(prefix="/api/v1/optimization", tags=["optimization"])


def _require_loaded_dataset(db: Session) -> None:
    if not db.scalar(select(Product.id).limit(1)):
        raise HTTPException(
            status_code=400,
            detail="No operational dataset loaded. Import synthetic data first via POST /api/v1/data/import/synthetic.",
        )


@router.post("/run", response_model=OptimizationRunResponse)
def run_optimization_endpoint(
    req: OptimizationRunRequest,
    db: Session = Depends(get_db),
) -> OptimizationRun:
    _require_loaded_dataset(db)
    return execute_optimization_run(db, req)


@router.post("/compare", response_model=OptimizationComparisonResponse)
def compare_optimization_endpoint(
    req: OptimizationComparisonRequest,
    db: Session = Depends(get_db),
) -> OptimizationComparisonResponse:
    _require_loaded_dataset(db)
    comparison_id, runs, frontier, dimensions = run_strategy_comparison(db, req)
    return OptimizationComparisonResponse(
        comparison_id=comparison_id,
        results=runs,
        pareto_frontier=frontier,
        pareto_dimensions=dimensions,
    )


@router.post("/sensitivity", response_model=OptimizationSensitivityResponse)
def sensitivity_optimization_endpoint(
    req: OptimizationSensitivityRequest,
    db: Session = Depends(get_db),
) -> OptimizationSensitivityResponse:
    _require_loaded_dataset(db)
    comparison_id, baseline, adjusted, deltas = run_sensitivity_analysis(db, req)
    return OptimizationSensitivityResponse(
        comparison_id=comparison_id,
        strategy=req.strategy,
        baseline=baseline,
        adjusted=adjusted,
        deltas=deltas,
    )


@router.get("/runs", response_model=list[OptimizationRunSummary])
def list_optimization_runs(db: Session = Depends(get_db)) -> list[OptimizationRun]:
    return list(db.scalars(select(OptimizationRun).order_by(OptimizationRun.id.desc()).limit(50)).all())


@router.get("/runs/{run_id}", response_model=OptimizationRunResponse)
def get_optimization_run(run_id: int, db: Session = Depends(get_db)) -> OptimizationRun:
    run = db.get(OptimizationRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Optimization run {run_id} not found.")
    return run
