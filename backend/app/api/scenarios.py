"""Scenario creation, comparison, and history endpoints."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.scenario import Scenario
from app.schemas.scenario import ScenarioCreateRequest, ScenarioRead
from app.services.scenario_service import (
    ScenarioBaselineNotFoundError,
    create_scenario,
    get_scenario,
)

router = APIRouter(prefix="/api/v1/scenarios", tags=["scenarios"])


@router.post("", response_model=ScenarioRead, status_code=201)
def create_scenario_endpoint(
    request: ScenarioCreateRequest,
    db: Session = Depends(get_db),
) -> Scenario:
    try:
        return create_scenario(db, request)
    except ScenarioBaselineNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("", response_model=list[ScenarioRead])
def list_scenarios(db: Session = Depends(get_db)) -> list[Scenario]:
    return list(
        db.scalars(select(Scenario).order_by(Scenario.created_at.desc()).limit(100)).all()
    )


@router.get("/{scenario_id}", response_model=ScenarioRead)
def read_scenario(scenario_id: int, db: Session = Depends(get_db)) -> Scenario:
    scenario = get_scenario(db, scenario_id)
    if scenario is None:
        raise HTTPException(status_code=404, detail=f"Scenario {scenario_id} not found.")
    return scenario
