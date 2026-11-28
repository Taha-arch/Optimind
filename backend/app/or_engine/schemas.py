"""Typed input/output schemas for the pure Operations Research engine."""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class SolverStatus(str, Enum):
    OPTIMAL = "OPTIMAL"
    FEASIBLE = "FEASIBLE"
    INFEASIBLE = "INFEASIBLE"
    UNKNOWN = "UNKNOWN"


class ObjectiveStrategy(str, Enum):
    WEIGHTED = "WEIGHTED"
    COST = "COST"
    FULFILLMENT = "FULFILLMENT"
    INVENTORY = "INVENTORY"
    RISK = "RISK"


StorageCondition = Literal["AMBIENT", "COLD"]


class ProductSpec(BaseModel):
    code: str
    name: str
    unit: str
    storage_condition: StorageCondition
    volume_per_unit: float = Field(gt=0)
    shelf_life_days: int = Field(gt=0)
    holding_cost_per_unit: float = Field(ge=0)
    waste_cost_per_unit: float = Field(ge=0)


class RawMaterialSpec(BaseModel):
    code: str
    name: str
    unit: str
    storage_condition: StorageCondition
    volume_per_unit: float = Field(gt=0)
    shelf_life_days: int = Field(gt=0)
    holding_cost_per_unit: float = Field(ge=0)
    waste_cost_per_unit: float = Field(ge=0)


class BOMSpec(BaseModel):
    product_code: str
    raw_material_code: str
    quantity_per_unit: float = Field(gt=0)


class SupplierContractSpec(BaseModel):
    supplier_code: str
    supplier_name: str
    raw_material_code: str
    unit_price: float = Field(gt=0)
    lead_time_days: int = Field(ge=0)
    moq: float = Field(ge=0)
    max_daily_capacity: float = Field(ge=0)
    is_active: bool = True
    reliability_score: float | None = Field(default=None, ge=0, le=1)
    on_time_rate: float | None = Field(default=None, ge=0, le=1)


class ProductionLineSpec(BaseModel):
    code: str
    name: str
    regular_hours_per_day: float = Field(ge=0)
    max_overtime_hours_per_day: float = Field(ge=0)
    overtime_cost_per_hour: float = Field(ge=0)
    is_active: bool = True


class LineCapabilitySpec(BaseModel):
    line_code: str
    product_code: str
    production_rate_per_hour: float = Field(gt=0)
    production_cost_per_unit: float = Field(ge=0)
    setup_cost: float = Field(ge=0)


class WarehouseSpec(BaseModel):
    code: str
    name: str
    transport_cost_per_unit: float = Field(ge=0)


class StorageZoneSpec(BaseModel):
    warehouse_code: str
    code: str
    storage_condition: StorageCondition
    capacity_volume: float = Field(ge=0)


class InventoryBatchSpec(BaseModel):
    batch_code: str
    item_type: Literal["PRODUCT", "RAW_MATERIAL"]
    item_code: str
    warehouse_code: str
    storage_condition: StorageCondition
    quantity: float = Field(ge=0)
    days_until_expiry: int
    status: str = "AVAILABLE"


class CustomerOrderSpec(BaseModel):
    order_code: str
    customer_name: str
    product_code: str
    quantity: float = Field(gt=0)
    due_period_index: int = Field(ge=0)
    priority: Literal["CRITICAL", "HIGH", "STANDARD"] = "STANDARD"
    backorder_penalty_per_unit: float = Field(ge=0)
    allow_partial: bool = True


class InTransitPOSpec(BaseModel):
    po_code: str
    raw_material_code: str
    quantity: float = Field(gt=0)
    arrival_period_index: int = Field(ge=0)


class ObjectiveWeights(BaseModel):
    cost_weight: float = Field(default=1.0, ge=0)
    service_weight: float = Field(default=1.0, ge=0)
    waste_weight: float = Field(default=1.0, ge=0)


class ConstraintConfig(BaseModel):
    enforce_warehouse_capacity: bool = True
    enforce_storage_conditions: bool = True
    enforce_expiration: bool = True
    enforce_order_deadlines: bool = True
    allow_overtime: bool = True


class SolverConfig(BaseModel):
    horizon_days: int = Field(default=7, ge=1, le=30)
    purchasing_budget: float = Field(gt=0)
    time_limit_seconds: int = Field(default=60, ge=1, le=600)
    mip_gap: float = Field(default=0.01, ge=0, le=0.5)
    objective_strategy: ObjectiveStrategy = ObjectiveStrategy.WEIGHTED
    objective_weights: ObjectiveWeights = Field(default_factory=ObjectiveWeights)
    minimum_service_level_pct: float | None = Field(default=None, ge=0, le=100)
    minimum_ending_inventory_by_product: dict[str, float] = Field(default_factory=dict)
    minimum_ending_inventory_by_material: dict[str, float] = Field(default_factory=dict)
    constraints: ConstraintConfig = Field(default_factory=ConstraintConfig)


class OptimizationProblemInput(BaseModel):
    config: SolverConfig
    products: list[ProductSpec]
    raw_materials: list[RawMaterialSpec]
    bom_items: list[BOMSpec]
    supplier_contracts: list[SupplierContractSpec]
    production_lines: list[ProductionLineSpec]
    line_capabilities: list[LineCapabilitySpec]
    warehouses: list[WarehouseSpec]
    storage_zones: list[StorageZoneSpec]
    inventory_batches: list[InventoryBatchSpec]
    customer_orders: list[CustomerOrderSpec]
    in_transit_pos: list[InTransitPOSpec] = Field(default_factory=list)


class CostBreakdown(BaseModel):
    procurement_cost: float = 0.0
    production_cost: float = 0.0
    setup_cost: float = 0.0
    overtime_cost: float = 0.0
    holding_cost: float = 0.0
    waste_cost: float = 0.0
    transport_cost: float = 0.0
    backorder_penalty: float = 0.0
    total_cost: float = 0.0


class ProductionScheduleItem(BaseModel):
    period_index: int
    line_code: str
    product_code: str
    quantity: float
    hours_used: float
    production_cost: float
    setup_cost: float


class ProcurementPlanItem(BaseModel):
    order_period_index: int
    arrival_period_index: int
    supplier_code: str
    raw_material_code: str
    quantity: float
    unit_price: float
    total_cost: float


class InventoryTrajectoryItem(BaseModel):
    period_index: int
    warehouse_code: str
    item_type: Literal["PRODUCT", "RAW_MATERIAL"]
    item_code: str
    ending_quantity: float
    expired_quantity: float


class OrderShipmentItem(BaseModel):
    period_index: int
    warehouse_code: str
    order_code: str
    product_code: str
    quantity: float


class FinishedGoodsFlowItem(BaseModel):
    period_index: int
    warehouse_code: str
    product_code: str
    produced_quantity: float
    shipped_quantity: float
    ending_quantity: float
    expired_quantity: float


class MaterialFlowItem(BaseModel):
    period_index: int
    warehouse_code: str
    raw_material_code: str
    received_quantity: float
    consumed_quantity: float
    ending_quantity: float
    expired_quantity: float


class OrderAllocationItem(BaseModel):
    order_code: str
    product_code: str
    due_period_index: int
    ordered_quantity: float
    allocated_quantity: float
    unfulfilled_quantity: float
    warehouse_allocations: dict[str, float] = Field(default_factory=dict)


class LineUtilizationItem(BaseModel):
    period_index: int
    line_code: str
    regular_hours_available: float
    overtime_hours_used: float
    total_hours_used: float
    utilization_pct: float


class ValidationReport(BaseModel):
    is_valid: bool
    violations: list[str] = Field(default_factory=list)
    max_constraint_residual: float = 0.0


class OptimizationKPIs(BaseModel):
    total_demand_units: float = 0.0
    fulfilled_units: float = 0.0
    unfulfilled_units: float = 0.0
    service_level_pct: float = 0.0
    total_procurement_spend: float = 0.0
    budget_utilization_pct: float = 0.0
    avg_line_utilization_pct: float = 0.0
    total_expired_units: float = 0.0
    inventory_holding_cost: float = 0.0
    supplier_disruption_exposure: float | None = None


class OptimizationSolutionOutput(BaseModel):
    status: SolverStatus
    solver_name: str
    solve_time_seconds: float
    objective_strategy: ObjectiveStrategy = ObjectiveStrategy.WEIGHTED
    objective_units: str = "weighted_cost_score"
    mip_gap: float | None = None
    objective_value: float | None = None
    cost_breakdown: CostBreakdown = Field(default_factory=CostBreakdown)
    production_plan: list[ProductionScheduleItem] = Field(default_factory=list)
    procurement_plan: list[ProcurementPlanItem] = Field(default_factory=list)
    order_shipments: list[OrderShipmentItem] = Field(default_factory=list)
    finished_goods_flows: list[FinishedGoodsFlowItem] = Field(default_factory=list)
    material_flows: list[MaterialFlowItem] = Field(default_factory=list)
    inventory_trajectory: list[InventoryTrajectoryItem] = Field(default_factory=list)
    order_allocations: list[OrderAllocationItem] = Field(default_factory=list)
    line_utilization: list[LineUtilizationItem] = Field(default_factory=list)
    kpis: OptimizationKPIs = Field(default_factory=OptimizationKPIs)
    infeasibility_reasons: list[str] = Field(default_factory=list)
    validation: ValidationReport = Field(default_factory=lambda: ValidationReport(is_valid=True))
