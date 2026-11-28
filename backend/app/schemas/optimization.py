"""Pydantic schemas for Stage 4 KPIs, demand intelligence, and optimization API endpoints."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.or_engine.schemas import (
    ConstraintConfig,
    ObjectiveStrategy,
    ObjectiveWeights,
)
from app.schemas.scenario import ScenarioOverrides


class OperationalAlert(BaseModel):
    severity: Literal["CRITICAL", "WARNING", "INFO"]
    domain: str
    title: str
    detail: str


class OperationalKPIResponse(BaseModel):
    is_simulated: bool
    data_classification: Literal["simulated", "actual", "mixed", "no_data"]
    start_date: date | None
    end_date: date | None
    horizon_days: int
    total_customer_orders: int
    total_ordered_units: float | None
    total_ordered_by_unit: dict[str, float] = Field(default_factory=dict)
    open_orders_count: int
    orders_at_risk_count: int
    order_fulfillment_rate_pct: float | None
    historical_demand_units: float | None
    historical_demand_units_by_unit: dict[str, float] = Field(default_factory=dict)
    historically_fulfilled_units: float | None
    historically_fulfilled_units_by_unit: dict[str, float] = Field(default_factory=dict)
    historical_demand_fulfillment_rate_pct: float | None
    unfulfilled_demand_units: float | None
    unfulfilled_demand_units_by_unit: dict[str, float] = Field(default_factory=dict)
    stock_coverage_days: float | None
    forecasted_demand_7d: float | None
    forecasted_demand_horizon: float | None
    forecasted_demand_7d_by_unit: dict[str, float] = Field(default_factory=dict)
    forecasted_demand_horizon_by_unit: dict[str, float] = Field(default_factory=dict)
    available_finished_units: float | None
    available_finished_units_by_unit: dict[str, float] = Field(default_factory=dict)
    available_raw_material_units: float | None
    available_raw_material_units_by_unit: dict[str, float] = Field(default_factory=dict)
    inventory_batch_count: int
    inventory_value: float | None
    raw_material_inventory_value: float | None
    raw_material_shortage_count: int
    raw_material_shortage_codes: list[str] = Field(default_factory=list)
    materials_below_reorder_threshold_count: int | None
    expiring_soon_batches: int
    production_capacity_hours_7d: float
    production_capacity_hours_horizon: float
    production_capacity_utilization_pct: float | None
    production_capacity_utilization_run_code: str | None
    production_plan_completion_pct: float | None
    purchasing_budget: float | None
    purchase_order_commitments: float | None
    procurement_expenditure: float | None
    in_transit_po_spend: float | None
    undated_procurement_value: float
    procurement_expenditure_is_complete: bool
    currency: str | None
    ambient_utilization_pct: float | None
    cold_utilization_pct: float | None
    potential_unfulfilled_units_without_plan: float | None
    potential_unfulfilled_units_by_unit: dict[str, float] = Field(default_factory=dict)
    metric_notes: dict[str, str] = Field(default_factory=dict)
    operational_alerts: list[OperationalAlert] = Field(default_factory=list)


class ProductDemandForecast(BaseModel):
    product_code: str
    product_name: str
    unit: str
    storage_condition: str
    avg_daily_demand: float | None
    std_daily_demand: float | None
    forecast_7d_total: float | None
    forecast_horizon_total: float | None
    stock_coverage_days: float | None
    forecast_lower_7d: float | None
    forecast_upper_7d: float | None
    open_order_units: float
    available_stock_units: float
    stockout_risk: Literal["HIGH", "MEDIUM", "LOW"]
    anomalies_detected: int
    insufficient_history: bool = False


class DemandAnalysisResponse(BaseModel):
    is_simulated: bool = True
    data_classification: Literal["simulated", "actual", "mixed", "no_data"] = "no_data"
    horizon_days: int
    products: list[ProductDemandForecast]
    history_series: list[dict] = Field(default_factory=list)


class OptimizationRunRequest(BaseModel):
    name: str = Field(default="7-Day Coordinated Plan", min_length=1, max_length=150)
    horizon_days: int = Field(default=7, ge=1, le=30)
    purchasing_budget: float | None = Field(default=None, gt=0)
    time_limit_seconds: int = Field(default=60, ge=1, le=300)
    mip_gap: float = Field(default=0.01, ge=0, le=0.5)
    objective_strategy: ObjectiveStrategy = ObjectiveStrategy.WEIGHTED
    objective_weights: ObjectiveWeights = Field(default_factory=ObjectiveWeights)
    minimum_service_level_pct: float | None = Field(default=None, ge=0, le=100)
    minimum_ending_inventory_by_product: dict[str, float] = Field(default_factory=dict)
    minimum_ending_inventory_by_material: dict[str, float] = Field(default_factory=dict)
    constraints: ConstraintConfig = Field(default_factory=ConstraintConfig)
    scenario_id: int | None = None
    assumptions: ScenarioOverrides | None = None


class OptimizationComparisonRequest(BaseModel):
    name: str = Field(default="Strategy comparison", min_length=1, max_length=150)
    horizon_days: int = Field(default=7, ge=1, le=30)
    purchasing_budget: float | None = Field(default=None, gt=0)
    time_limit_seconds: int = Field(default=60, ge=1, le=300)
    mip_gap: float = Field(default=0.01, ge=0, le=0.5)
    strategies: list[ObjectiveStrategy] = Field(
        default_factory=lambda: [
            ObjectiveStrategy.COST,
            ObjectiveStrategy.FULFILLMENT,
            ObjectiveStrategy.INVENTORY,
            ObjectiveStrategy.RISK,
        ],
        min_length=1,
        max_length=4,
    )
    minimum_service_level_pct: float | None = Field(default=95, ge=0, le=100)
    minimum_ending_inventory_by_product: dict[str, float] = Field(default_factory=dict)
    minimum_ending_inventory_by_material: dict[str, float] = Field(default_factory=dict)
    constraints: ConstraintConfig = Field(default_factory=ConstraintConfig)
    assumptions: ScenarioOverrides | None = None

    @model_validator(mode="after")
    def reject_duplicate_strategies(self) -> OptimizationComparisonRequest:
        if len(self.strategies) != len(set(self.strategies)):
            raise ValueError("Comparison strategies must be unique.")
        if ObjectiveStrategy.WEIGHTED in self.strategies:
            raise ValueError("The legacy weighted objective is not a named comparison strategy.")
        return self


class OptimizationSensitivityRequest(BaseModel):
    name: str = Field(default="Sensitivity analysis", min_length=1, max_length=150)
    horizon_days: int = Field(default=7, ge=1, le=30)
    purchasing_budget: float | None = Field(default=None, gt=0)
    time_limit_seconds: int = Field(default=60, ge=1, le=300)
    mip_gap: float = Field(default=0.01, ge=0, le=0.5)
    strategy: ObjectiveStrategy = ObjectiveStrategy.COST
    minimum_service_level_pct: float | None = Field(default=95, ge=0, le=100)
    constraints: ConstraintConfig = Field(default_factory=ConstraintConfig)
    assumptions: ScenarioOverrides


class OptimizationRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    run_code: str
    name: str
    scenario_id: int | None
    status: str
    objective_strategy: str
    objective_units: str
    comparison_group_id: str | None
    solver_name: str
    solve_time_seconds: float
    horizon_days: int
    purchasing_budget: float
    objective_value: float | None
    objective_weights: dict
    constraints_config: dict
    cost_breakdown: dict
    kpis: dict
    baseline_cost_breakdown: dict
    baseline_kpis: dict
    production_plan: list
    procurement_plan: list
    inventory_trajectory: list
    order_allocations: list
    line_utilization: list
    infeasibility_reasons: list
    validation_report: dict
    is_simulated: bool
    created_at: datetime


class OptimizationRunSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    run_code: str
    name: str
    scenario_id: int | None
    status: str
    objective_strategy: str
    objective_units: str
    comparison_group_id: str | None
    solver_name: str
    solve_time_seconds: float
    horizon_days: int
    purchasing_budget: float
    objective_value: float | None
    cost_breakdown: dict
    kpis: dict
    baseline_kpis: dict
    validation_report: dict
    is_simulated: bool
    created_at: datetime


class OptimizationComparisonResponse(BaseModel):
    comparison_id: str
    results: list[OptimizationRunResponse]
    pareto_frontier: list[str]
    pareto_dimensions: list[str]


class OptimizationSensitivityResponse(BaseModel):
    comparison_id: str
    strategy: ObjectiveStrategy
    baseline: OptimizationRunResponse
    adjusted: OptimizationRunResponse
    deltas: dict[str, float | None]
