"""Typed contracts for isolated what-if scenario runs."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ScenarioOverrides(BaseModel):
    supplier_lead_time_delta: dict[str, int] = Field(default_factory=dict)
    material_price_multiplier: dict[str, float] = Field(default_factory=dict)
    disabled_suppliers: list[str] = Field(default_factory=list)
    disabled_lines: list[str] = Field(default_factory=list)
    demand_multiplier: float = Field(default=1.0, gt=0)
    budget_multiplier: float = Field(default=1.0, gt=0)
    production_capacity_multiplier: float = Field(default=1.0, gt=0)
    raw_material_availability_multiplier: float = Field(default=1.0, gt=0)
    minimum_service_level_pct: float | None = Field(default=None, ge=0, le=100)
    minimum_ending_inventory_by_product: dict[str, float] = Field(default_factory=dict)
    minimum_ending_inventory_by_material: dict[str, float] = Field(default_factory=dict)

    @model_validator(mode="after")
    def require_an_assumption_change(self) -> ScenarioOverrides:
        has_mapping_override = bool(
            self.supplier_lead_time_delta
            or self.material_price_multiplier
            or self.disabled_suppliers
            or self.disabled_lines
            or self.minimum_ending_inventory_by_product
            or self.minimum_ending_inventory_by_material
        )
        if (
            not has_mapping_override
            and self.demand_multiplier == 1
            and self.budget_multiplier == 1
            and self.production_capacity_multiplier == 1
            and self.raw_material_availability_multiplier == 1
            and self.minimum_service_level_pct is None
        ):
            raise ValueError("At least one scenario assumption must change.")
        if any(days < 0 for days in self.supplier_lead_time_delta.values()):
            raise ValueError("Supplier lead-time deltas must be zero or positive.")
        if any(multiplier <= 0 for multiplier in self.material_price_multiplier.values()):
            raise ValueError("Material price multipliers must be positive.")
        if any(quantity < 0 for quantity in self.minimum_ending_inventory_by_product.values()):
            raise ValueError("Minimum finished-goods inventory targets cannot be negative.")
        if any(quantity < 0 for quantity in self.minimum_ending_inventory_by_material.values()):
            raise ValueError("Minimum raw-material inventory targets cannot be negative.")
        return self


class ScenarioComparison(BaseModel):
    baseline_run_code: str
    scenario_run_code: str
    baseline_status: str
    scenario_status: str
    baseline_total_cost: float
    scenario_total_cost: float
    total_cost_delta: float
    baseline_service_level_pct: float
    scenario_service_level_pct: float
    service_level_delta_pct: float


class ScenarioCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    description: str = Field(default="", max_length=1000)
    baseline_run_id: int = Field(gt=0)
    overrides: ScenarioOverrides


class ScenarioRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str
    baseline_run_id: int
    scenario_run_id: int | None
    status: Literal["RUNNING", "COMPLETED", "FAILED"]
    overrides: dict
    comparison: dict | None
    failure_reason: str | None
    is_simulated: bool
    created_at: datetime
