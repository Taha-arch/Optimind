"""Pure, deterministic operational monitoring rules."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

Severity = Literal["CRITICAL", "WARNING", "INFO"]

RULE_RAW_MATERIAL_REORDER = "RAW_MATERIAL_BELOW_REORDER_POINT"
RULE_SUPPLIER_LATE = "SUPPLIER_DELIVERY_AFTER_PRODUCTION"
RULE_CAPACITY_SHORTFALL = "PRODUCTION_CAPACITY_SHORTFALL"
RULE_ORDER_DEADLINE = "ORDER_LIKELY_TO_MISS_DEADLINE"
RULE_INVENTORY_EXPIRY = "INVENTORY_APPROACHING_EXPIRY"
RULE_WAREHOUSE_CAPACITY = "WAREHOUSE_CAPACITY_RISK"
RULE_BUDGET_THRESHOLD = "BUDGET_UTILIZATION_THRESHOLD"
RULE_PLAN_INFEASIBLE = "OPTIMIZATION_PLAN_INFEASIBLE"


@dataclass(frozen=True)
class AlertCandidate:
    rule_id: str
    fingerprint: str
    severity: Severity
    title: str
    description: str
    evidence: dict[str, Any]
    affected_records: list[dict[str, Any]]
    recommended_action: str
    is_simulated: bool


@dataclass(frozen=True)
class MonitoringThresholds:
    expiry_warning_days: int = 7
    expiry_critical_days: int = 2
    capacity_warning_pct: float = 90.0
    warehouse_warning_pct: float = 90.0
    budget_warning_pct: float = 80.0
    budget_critical_pct: float = 100.0


@dataclass(frozen=True)
class RawMaterialReorderFact:
    material_id: int
    material_code: str
    material_name: str
    unit: str
    available_quantity: float
    reorder_point: float
    daily_consumption: float
    lead_time_days: int
    supplier_code: str
    batch_codes: list[str]
    as_of: date
    is_simulated: bool


@dataclass(frozen=True)
class LateSupplierDeliveryFact:
    purchase_order_id: int
    purchase_order_code: str
    supplier_code: str
    material_id: int
    material_code: str
    unit: str
    quantity: float
    expected_arrival_date: date
    required_production_date: date
    projected_shortfall: float
    product_codes: list[str]
    is_simulated: bool


@dataclass(frozen=True)
class CapacityAssessment:
    horizon_days: int
    required_hours_lower_bound: float
    available_hours: float
    order_codes: list[str]
    product_codes: list[str]
    unserviceable_product_codes: list[str]
    is_simulated: bool


@dataclass(frozen=True)
class OrderDeadlineFact:
    order_code: str
    product_code: str
    priority: str
    due_date: date
    ordered_quantity: float
    allocated_quantity: float
    unfulfilled_quantity: float
    unit: str
    run_code: str
    is_simulated: bool


@dataclass(frozen=True)
class ExpiringBatchFact:
    batch_id: int
    batch_code: str
    item_type: str
    item_code: str
    item_name: str
    quantity: float
    unit: str
    expiration_date: date
    as_of: date
    days_remaining: int
    warehouse_code: str
    is_simulated: bool


@dataclass(frozen=True)
class WarehouseCapacityFact:
    warehouse_code: str
    warehouse_name: str
    zone_id: int
    zone_code: str
    storage_condition: str
    used_volume: float
    capacity_volume: float
    batch_codes: list[str]
    is_simulated: bool


@dataclass(frozen=True)
class BudgetAssessment:
    run_code: str
    purchasing_spend: float
    budget_amount: float
    currency: str
    is_simulated: bool


@dataclass(frozen=True)
class PlanInfeasibilityFact:
    run_id: int
    run_code: str
    status: str
    violations: list[str]
    infeasibility_reasons: list[str]
    is_simulated: bool


@dataclass(frozen=True)
class MonitoringSnapshot:
    as_of: date
    raw_materials: list[RawMaterialReorderFact] = field(default_factory=list)
    late_deliveries: list[LateSupplierDeliveryFact] = field(default_factory=list)
    capacity: CapacityAssessment | None = None
    order_deadlines: list[OrderDeadlineFact] = field(default_factory=list)
    expiring_batches: list[ExpiringBatchFact] = field(default_factory=list)
    warehouse_zones: list[WarehouseCapacityFact] = field(default_factory=list)
    budget: BudgetAssessment | None = None
    infeasible_plan: PlanInfeasibilityFact | None = None


def _quantity(value: float) -> str:
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def detect_raw_material_reorder(
    facts: list[RawMaterialReorderFact],
) -> list[AlertCandidate]:
    candidates = []
    for fact in facts:
        if fact.reorder_point <= 0 or fact.available_quantity >= fact.reorder_point:
            continue
        days_of_cover = (
            fact.available_quantity / fact.daily_consumption
            if fact.daily_consumption > 0
            else 0.0
        )
        severity: Severity = (
            "CRITICAL"
            if fact.available_quantity <= 0
            or days_of_cover < fact.lead_time_days / 2
            else "WARNING"
        )
        candidates.append(
            AlertCandidate(
                rule_id=RULE_RAW_MATERIAL_REORDER,
                fingerprint=f"{RULE_RAW_MATERIAL_REORDER}:material:{fact.material_id}",
                severity=severity,
                title=f"{fact.material_code} is below its reorder point",
                description=(
                    f"Material {fact.material_code} has {_quantity(fact.available_quantity)} "
                    f"{fact.unit} available, below its {_quantity(fact.reorder_point)} "
                    f"{fact.unit} lead-time reorder point "
                    f"({_quantity(fact.daily_consumption)} {fact.unit}/day × "
                    f"{fact.lead_time_days} days from {fact.supplier_code})."
                ),
                evidence={
                    "available_quantity": round(fact.available_quantity, 4),
                    "reorder_point": round(fact.reorder_point, 4),
                    "daily_consumption": round(fact.daily_consumption, 4),
                    "lead_time_days": fact.lead_time_days,
                    "days_of_cover": round(days_of_cover, 2),
                    "unit": fact.unit,
                    "supplier_code": fact.supplier_code,
                    "as_of": fact.as_of.isoformat(),
                    "batch_codes": fact.batch_codes,
                },
                affected_records=[
                    {"entity_type": "raw_material", "record_id": fact.material_id, "code": fact.material_code},
                    *[
                        {"entity_type": "inventory_batch", "code": code}
                        for code in fact.batch_codes
                    ],
                ],
                recommended_action=(
                    f"Review replenishment options for {fact.material_code} and confirm "
                    f"the supplier lead time and next planned requirement."
                ),
                is_simulated=fact.is_simulated,
            )
        )
    return candidates


def detect_late_supplier_deliveries(
    facts: list[LateSupplierDeliveryFact],
) -> list[AlertCandidate]:
    return [
        AlertCandidate(
            rule_id=RULE_SUPPLIER_LATE,
            fingerprint=f"{RULE_SUPPLIER_LATE}:purchase_order:{fact.purchase_order_id}",
            severity="CRITICAL",
            title=f"{fact.purchase_order_code} arrives after production needs {fact.material_code}",
            description=(
                f"Purchase order {fact.purchase_order_code} for {fact.material_code} is "
                f"expected {fact.expected_arrival_date.isoformat()}, after the "
                f"{fact.required_production_date.isoformat()} production requirement; "
                f"the projected pre-delivery shortfall is "
                f"{_quantity(fact.projected_shortfall)} {fact.unit}."
            ),
            evidence={
                "expected_arrival_date": fact.expected_arrival_date.isoformat(),
                "required_production_date": fact.required_production_date.isoformat(),
                "projected_shortfall": round(fact.projected_shortfall, 4),
                "purchase_order_quantity": round(fact.quantity, 4),
                "unit": fact.unit,
                "supplier_code": fact.supplier_code,
                "product_codes": fact.product_codes,
            },
            affected_records=[
                {"entity_type": "purchase_order", "record_id": fact.purchase_order_id, "code": fact.purchase_order_code},
                {"entity_type": "raw_material", "record_id": fact.material_id, "code": fact.material_code},
                *[
                    {"entity_type": "product", "code": code}
                    for code in fact.product_codes
                ],
            ],
            recommended_action=(
                f"Confirm the delivery date with {fact.supplier_code}; assess an alternate "
                "supplier or revise the production sequence."
            ),
            is_simulated=fact.is_simulated,
        )
        for fact in facts
        if fact.projected_shortfall > 0
        and fact.expected_arrival_date > fact.required_production_date
    ]


def detect_capacity_shortfall(
    fact: CapacityAssessment | None,
    thresholds: MonitoringThresholds,
) -> list[AlertCandidate]:
    if fact is None or fact.available_hours <= 0:
        if fact is None or fact.required_hours_lower_bound <= 0:
            return []
    utilization_pct = (
        fact.required_hours_lower_bound / fact.available_hours * 100
        if fact.available_hours > 0
        else float("inf")
    )
    insufficient = bool(fact.unserviceable_product_codes) or (
        fact.required_hours_lower_bound > fact.available_hours
    )
    if not insufficient and utilization_pct < thresholds.capacity_warning_pct:
        return []
    severity: Severity = "CRITICAL" if insufficient else "WARNING"
    products = ", ".join(fact.product_codes[:6]) or "planned products"
    reason = (
        f"at least {_quantity(fact.required_hours_lower_bound)} production hours are "
        f"required, against {_quantity(fact.available_hours)} maximum available hours"
    )
    if fact.unserviceable_product_codes:
        reason += (
            "; no active production line can make "
            + ", ".join(fact.unserviceable_product_codes[:6])
        )
    return [
        AlertCandidate(
            rule_id=RULE_CAPACITY_SHORTFALL,
            fingerprint=f"{RULE_CAPACITY_SHORTFALL}:horizon:{fact.horizon_days}",
            severity=severity,
            title=(
                "Production capacity is insufficient for planned demand"
                if insufficient
                else "Production capacity is nearly fully committed"
            ),
            description=f"For the {fact.horizon_days}-day horizon, {reason}.",
            evidence={
                "horizon_days": fact.horizon_days,
                "minimum_required_hours": round(fact.required_hours_lower_bound, 2),
                "maximum_available_hours": round(fact.available_hours, 2),
                "utilization_pct": round(utilization_pct, 2) if utilization_pct != float("inf") else None,
                "calculation": "Per-product demand after on-hand stock, divided by that product's fastest active line rate; this is a lower bound.",
                "unserviceable_product_codes": fact.unserviceable_product_codes,
            },
            affected_records=[
                {"entity_type": "customer_order", "code": code}
                for code in fact.order_codes
            ]
            + [{"entity_type": "product", "code": code} for code in fact.product_codes],
            recommended_action=(
                f"Review the {fact.horizon_days}-day plan, line availability, and demand "
                "priorities; do not treat this alert as an executed schedule change."
            ),
            is_simulated=fact.is_simulated,
        )
    ]


def detect_order_deadline_risks(
    facts: list[OrderDeadlineFact],
    as_of: date,
) -> list[AlertCandidate]:
    candidates = []
    for fact in facts:
        if fact.unfulfilled_quantity <= 1e-6:
            continue
        severity: Severity = (
            "CRITICAL"
            if fact.priority == "CRITICAL" or (fact.due_date - as_of).days <= 1
            else "WARNING"
        )
        candidates.append(
            AlertCandidate(
                rule_id=RULE_ORDER_DEADLINE,
                fingerprint=f"{RULE_ORDER_DEADLINE}:order:{fact.order_code}",
                severity=severity,
                title=f"Order {fact.order_code} is projected to miss its deadline",
                description=(
                    f"The latest validated plan allocates "
                    f"{_quantity(fact.allocated_quantity)} of "
                    f"{_quantity(fact.ordered_quantity)} {fact.unit} for "
                    f"{fact.order_code}, leaving {_quantity(fact.unfulfilled_quantity)} "
                    f"{fact.unit} unfulfilled by {fact.due_date.isoformat()}."
                ),
                evidence={
                    "run_code": fact.run_code,
                    "due_date": fact.due_date.isoformat(),
                    "priority": fact.priority,
                    "ordered_quantity": round(fact.ordered_quantity, 4),
                    "allocated_quantity": round(fact.allocated_quantity, 4),
                    "unfulfilled_quantity": round(fact.unfulfilled_quantity, 4),
                    "unit": fact.unit,
                },
                affected_records=[
                    {"entity_type": "customer_order", "code": fact.order_code},
                    {"entity_type": "product", "code": fact.product_code},
                    {"entity_type": "optimization_run", "code": fact.run_code},
                ],
                recommended_action=(
                    "Investigate the material, capacity, and allocation constraints; "
                    "review customer prioritization before changing the plan."
                ),
                is_simulated=fact.is_simulated,
            )
        )
    return candidates


def detect_expiring_inventory(
    facts: list[ExpiringBatchFact],
    thresholds: MonitoringThresholds,
) -> list[AlertCandidate]:
    candidates = []
    for fact in facts:
        if not 0 <= fact.days_remaining <= thresholds.expiry_warning_days:
            continue
        severity: Severity = (
            "CRITICAL"
            if fact.days_remaining <= thresholds.expiry_critical_days
            else "WARNING"
        )
        candidates.append(
            AlertCandidate(
                rule_id=RULE_INVENTORY_EXPIRY,
                fingerprint=f"{RULE_INVENTORY_EXPIRY}:batch:{fact.batch_id}",
                severity=severity,
                title=f"Inventory batch {fact.batch_code} is approaching expiration",
                description=(
                    f"{fact.item_code} batch {fact.batch_code} contains "
                    f"{_quantity(fact.quantity)} {fact.unit} and expires "
                    f"{fact.expiration_date.isoformat()} ({fact.days_remaining} days from "
                    f"{fact.as_of.isoformat()})."
                ),
                evidence={
                    "expiration_date": fact.expiration_date.isoformat(),
                    "days_remaining": fact.days_remaining,
                    "quantity": round(fact.quantity, 4),
                    "unit": fact.unit,
                    "warehouse_code": fact.warehouse_code,
                    "item_type": fact.item_type,
                },
                affected_records=[
                    {"entity_type": "inventory_batch", "record_id": fact.batch_id, "code": fact.batch_code},
                    {"entity_type": fact.item_type.lower(), "code": fact.item_code},
                ],
                recommended_action=(
                    "Review first-expiry-first-out allocation and planned consumption for "
                    "this batch; do not dispose of or move inventory automatically."
                ),
                is_simulated=fact.is_simulated,
            )
        )
    return candidates


def detect_warehouse_capacity_risks(
    facts: list[WarehouseCapacityFact],
    thresholds: MonitoringThresholds,
) -> list[AlertCandidate]:
    candidates = []
    for fact in facts:
        if fact.capacity_volume <= 0:
            if fact.used_volume <= 0:
                continue
            utilization_pct = float("inf")
        else:
            utilization_pct = fact.used_volume / fact.capacity_volume * 100
        if utilization_pct < thresholds.warehouse_warning_pct:
            continue
        exceeded = utilization_pct >= 100
        candidates.append(
            AlertCandidate(
                rule_id=RULE_WAREHOUSE_CAPACITY,
                fingerprint=f"{RULE_WAREHOUSE_CAPACITY}:zone:{fact.zone_id}",
                severity="CRITICAL" if exceeded else "WARNING",
                title=(
                    f"Storage zone {fact.zone_code} exceeds capacity"
                    if exceeded
                    else f"Storage zone {fact.zone_code} is near capacity"
                ),
                description=(
                    f"{fact.warehouse_code}/{fact.zone_code} is using "
                    f"{_quantity(fact.used_volume)} of {_quantity(fact.capacity_volume)} "
                    f"volume units ({'undefined' if utilization_pct == float('inf') else f'{utilization_pct:.1f}%' })."
                ),
                evidence={
                    "used_volume": round(fact.used_volume, 4),
                    "capacity_volume": round(fact.capacity_volume, 4),
                    "utilization_pct": round(utilization_pct, 2) if utilization_pct != float("inf") else None,
                    "storage_condition": fact.storage_condition,
                    "batch_codes": fact.batch_codes,
                },
                affected_records=[
                    {"entity_type": "warehouse", "code": fact.warehouse_code},
                    {"entity_type": "storage_zone", "record_id": fact.zone_id, "code": fact.zone_code},
                    *[
                        {"entity_type": "inventory_batch", "code": code}
                        for code in fact.batch_codes
                    ],
                ],
                recommended_action=(
                    "Review allocations and compatible storage options before receiving or "
                    "moving inventory; do not move stock automatically."
                ),
                is_simulated=fact.is_simulated,
            )
        )
    return candidates


def detect_budget_threshold(
    fact: BudgetAssessment | None,
    thresholds: MonitoringThresholds,
) -> list[AlertCandidate]:
    if fact is None or fact.budget_amount <= 0:
        return []
    utilization_pct = fact.purchasing_spend / fact.budget_amount * 100
    if utilization_pct < thresholds.budget_warning_pct:
        return []
    exceeded = utilization_pct >= thresholds.budget_critical_pct
    return [
        AlertCandidate(
            rule_id=RULE_BUDGET_THRESHOLD,
            fingerprint=f"{RULE_BUDGET_THRESHOLD}:planning_budget",
            severity="CRITICAL" if exceeded else "WARNING",
            title=(
                "Planned procurement spend exceeds budget"
                if exceeded
                else "Planned procurement spend is near budget"
            ),
            description=(
                f"Plan {fact.run_code} uses {_quantity(fact.purchasing_spend)} "
                f"{fact.currency} of {_quantity(fact.budget_amount)} {fact.currency} "
                f"({_quantity(utilization_pct)}% of its purchasing budget)."
            ),
            evidence={
                "run_code": fact.run_code,
                "purchasing_spend": round(fact.purchasing_spend, 2),
                "budget_amount": round(fact.budget_amount, 2),
                "utilization_pct": round(utilization_pct, 2),
                "currency": fact.currency,
                "warning_threshold_pct": thresholds.budget_warning_pct,
                "critical_threshold_pct": thresholds.budget_critical_pct,
            },
            affected_records=[
                {"entity_type": "optimization_run", "code": fact.run_code},
                {"entity_type": "company_budget", "code": "DEFAULT"},
            ],
            recommended_action=(
                "Review procurement quantities and budget assumptions with the planner; "
                "do not submit purchase orders automatically."
            ),
            is_simulated=fact.is_simulated,
        )
    ]


def detect_infeasible_plan(
    fact: PlanInfeasibilityFact | None,
) -> list[AlertCandidate]:
    if fact is None:
        return []
    infeasible = fact.status == "INFEASIBLE"
    return [
        AlertCandidate(
            rule_id=RULE_PLAN_INFEASIBLE,
            fingerprint=f"{RULE_PLAN_INFEASIBLE}:run:{fact.run_id}",
            severity="CRITICAL",
            title=f"Optimization plan {fact.run_code} is not feasible",
            description=(
                f"Solver run {fact.run_code} returned {fact.status}. "
                f"{len(fact.infeasibility_reasons)} solver reason(s) and "
                f"{len(fact.violations)} validation violation(s) are recorded."
            ),
            evidence={
                "run_code": fact.run_code,
                "solver_status": fact.status,
                "infeasibility_reasons": fact.infeasibility_reasons,
                "validation_violations": fact.violations,
            },
            affected_records=[
                {"entity_type": "optimization_run", "record_id": fact.run_id, "code": fact.run_code}
            ],
            recommended_action=(
                "Inspect the solver diagnostics and validation violations, then revise "
                "assumptions and run a new plan. No operational change was executed."
            ),
            is_simulated=fact.is_simulated,
        )
    ]


def detect_monitoring_candidates(
    snapshot: MonitoringSnapshot,
    thresholds: MonitoringThresholds | None = None,
) -> list[AlertCandidate]:
    """Evaluate every rule against a fully calculated snapshot."""
    thresholds = thresholds or MonitoringThresholds()
    candidates = [
        *detect_raw_material_reorder(snapshot.raw_materials),
        *detect_late_supplier_deliveries(snapshot.late_deliveries),
        *detect_capacity_shortfall(snapshot.capacity, thresholds),
        *detect_order_deadline_risks(snapshot.order_deadlines, snapshot.as_of),
        *detect_expiring_inventory(snapshot.expiring_batches, thresholds),
        *detect_warehouse_capacity_risks(snapshot.warehouse_zones, thresholds),
        *detect_budget_threshold(snapshot.budget, thresholds),
        *detect_infeasible_plan(snapshot.infeasible_plan),
    ]
    return candidates
