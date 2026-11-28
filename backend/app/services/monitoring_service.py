"""Build evidence-based monitoring snapshots and persist alert lifecycle state."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from threading import Lock

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models.master_data import (
    BOMItem,
    LineCapability,
    ProductionLine,
    Product,
    RawMaterial,
    StorageZone,
    Supplier,
    SupplierMaterial,
    Warehouse,
)
from app.models.monitoring import ACTIVE_ALERT_STATUSES, MonitoringAlert, MonitoringAlertEvent
from app.models.operations import (
    CompanyBudget,
    CustomerOrder,
    DemandHistory,
    InventoryBatch,
    PlanningPeriod,
    PurchaseOrder,
)
from app.models.optimization import OptimizationRun
from app.schemas.monitoring import AlertStatus
from app.services.monitoring_rules import (
    AlertCandidate,
    BudgetAssessment,
    CapacityAssessment,
    ExpiringBatchFact,
    LateSupplierDeliveryFact,
    MonitoringSnapshot,
    MonitoringThresholds,
    OrderDeadlineFact,
    PlanInfeasibilityFact,
    RawMaterialReorderFact,
    WarehouseCapacityFact,
    detect_monitoring_candidates,
)

_scan_lock = Lock()

STATUS_TRANSITIONS: dict[str, set[str]] = {
    "OPEN": {"ACKNOWLEDGED", "INVESTIGATING", "RESOLVED", "DISMISSED"},
    "ACKNOWLEDGED": {"INVESTIGATING", "RESOLVED", "DISMISSED"},
    "INVESTIGATING": {"RESOLVED", "DISMISSED"},
    "RESOLVED": set(),
    "DISMISSED": set(),
}


class MonitoringAlertNotFoundError(LookupError):
    """Raised when a requested monitoring alert does not exist."""


class MonitoringAlertTransitionError(ValueError):
    """Raised when an alert lifecycle transition is not allowed."""


class MonitoringScanInProgressError(RuntimeError):
    """Raised when another monitoring scan is already running in this process."""


@dataclass(frozen=True)
class MonitoringScanOutcome:
    scanned_at: datetime
    candidate_count: int
    created_count: int
    updated_count: int
    inactive_count: int


def _all_simulated(*records: object | None) -> bool:
    present = [record for record in records if record is not None]
    return bool(present) and all(
        bool(getattr(record, "is_simulated", True)) for record in present
    )


def _valid_run(run: OptimizationRun | None) -> bool:
    return bool(
        run is not None
        and run.status in {"OPTIMAL", "FEASIBLE"}
        and run.validation_report.get("is_valid", False)
    )


def _fresh_run(
    run: OptimizationRun | None,
    as_of: datetime,
    max_age_hours: int,
) -> bool:
    if run is None:
        return False
    created_at = run.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    if as_of.tzinfo is None:
        as_of = as_of.replace(tzinfo=timezone.utc)
    return timedelta(0) <= as_of - created_at <= timedelta(hours=max_age_hours)


def _latest_run(db: Session) -> OptimizationRun | None:
    return db.scalar(
        select(OptimizationRun)
        .order_by(OptimizationRun.created_at.desc(), OptimizationRun.id.desc())
        .limit(1)
    )


def build_monitoring_snapshot(
    db: Session,
    as_of: datetime | None = None,
) -> MonitoringSnapshot:
    """Calculate all eight rule inputs from current records and the latest solver run."""
    settings = get_settings()
    instant = as_of or datetime.now(timezone.utc)
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    day = instant.date()
    history_start = day - timedelta(days=29)

    products = list(db.scalars(select(Product)).all())
    materials = list(db.scalars(select(RawMaterial)).all())
    boms = list(db.scalars(select(BOMItem)).all())
    suppliers = list(db.scalars(select(Supplier)).all())
    supplier_materials = list(db.scalars(select(SupplierMaterial)).all())
    histories = list(
        db.scalars(
            select(DemandHistory).where(
                DemandHistory.history_date >= history_start,
                DemandHistory.history_date <= day,
            )
        ).all()
    )
    batches = list(db.scalars(select(InventoryBatch)).all())
    purchase_orders = list(db.scalars(select(PurchaseOrder)).all())
    orders = list(db.scalars(select(CustomerOrder)).all())
    periods = list(db.scalars(select(PlanningPeriod)).all())
    lines = list(db.scalars(select(ProductionLine)).all())
    capabilities = list(db.scalars(select(LineCapability)).all())
    zones = list(db.scalars(select(StorageZone)).all())
    warehouses = list(db.scalars(select(Warehouse)).all())
    budget = db.scalar(select(CompanyBudget).order_by(CompanyBudget.id).limit(1))
    latest_run = _latest_run(db)

    products_by_id = {product.id: product for product in products}
    products_by_code = {product.code: product for product in products}
    materials_by_id = {material.id: material for material in materials}
    materials_by_code = {material.code: material for material in materials}
    suppliers_by_id = {supplier.id: supplier for supplier in suppliers}
    periods_by_index = {period.period_index: period for period in periods}
    orders_by_code = {order.order_code: order for order in orders}
    lines_by_id = {line.id: line for line in lines}
    warehouses_by_id = {warehouse.id: warehouse for warehouse in warehouses}
    zones_by_id = {zone.id: zone for zone in zones}

    histories_by_product: dict[int, list[DemandHistory]] = defaultdict(list)
    for history in histories:
        histories_by_product[history.product_id].append(history)
    average_daily_demand = {
        product_id: sum(row.quantity_demanded for row in rows) / len(rows)
        for product_id, rows in histories_by_product.items()
        if rows
    }

    available_batches = [
        batch
        for batch in batches
        if batch.status == "AVAILABLE" and batch.expiration_date >= day
    ]
    material_stock: dict[int, float] = defaultdict(float)
    product_stock: dict[int, float] = defaultdict(float)
    batches_by_material: dict[int, list[InventoryBatch]] = defaultdict(list)
    for batch in available_batches:
        if batch.item_type == "RAW_MATERIAL" and batch.raw_material_id is not None:
            material_stock[batch.raw_material_id] += batch.quantity
            batches_by_material[batch.raw_material_id].append(batch)
        elif batch.item_type == "PRODUCT" and batch.product_id is not None:
            product_stock[batch.product_id] += batch.quantity

    boms_by_material: dict[int, list[BOMItem]] = defaultdict(list)
    boms_by_product: dict[int, list[BOMItem]] = defaultdict(list)
    for bom in boms:
        boms_by_material[bom.raw_material_id].append(bom)
        boms_by_product[bom.product_id].append(bom)

    active_contracts_by_material: dict[int, list[tuple[SupplierMaterial, Supplier]]] = defaultdict(list)
    for contract in supplier_materials:
        supplier = suppliers_by_id.get(contract.supplier_id)
        if supplier is not None and supplier.is_active:
            active_contracts_by_material[contract.raw_material_id].append((contract, supplier))

    reorder_facts: list[RawMaterialReorderFact] = []
    for material in materials:
        contracts = active_contracts_by_material.get(material.id, [])
        if not contracts:
            continue
        longest_contract, supplier = max(
            contracts,
            key=lambda pair: (pair[0].lead_time_days, pair[1].code),
        )
        material_boms = boms_by_material.get(material.id, [])
        daily_consumption = sum(
            average_daily_demand.get(bom.product_id, 0.0) * bom.quantity_per_unit
            for bom in material_boms
        )
        if daily_consumption <= 0 or longest_contract.lead_time_days <= 0:
            continue
        stock_batches = batches_by_material.get(material.id, [])
        material_histories = [
            history
            for bom in material_boms
            for history in histories_by_product.get(bom.product_id, [])
        ]
        reorder_facts.append(
            RawMaterialReorderFact(
                material_id=material.id,
                material_code=material.code,
                material_name=material.name,
                unit=material.unit,
                available_quantity=material_stock.get(material.id, 0.0),
                reorder_point=daily_consumption * longest_contract.lead_time_days,
                daily_consumption=daily_consumption,
                lead_time_days=longest_contract.lead_time_days,
                supplier_code=supplier.code,
                batch_codes=[batch.batch_code for batch in stock_batches],
                as_of=day,
                is_simulated=_all_simulated(
                    material,
                    *material_boms,
                    *[
                        row
                        for contract, _ in contracts
                        for row in (contract,)
                    ],
                    *[supplier_row for _, supplier_row in contracts],
                    *material_histories,
                    *stock_batches,
                ),
            )
        )

    in_transit = [
        po
        for po in purchase_orders
        if po.status in {"IN_TRANSIT", "ORDERED"}
        and po.raw_material_id in materials_by_id
    ]
    delivery_facts: list[LateSupplierDeliveryFact] = []
    valid_latest_run = (
        latest_run
        if _valid_run(latest_run)
        and _fresh_run(latest_run, instant, settings.monitoring_plan_max_age_hours)
        else None
    )
    if valid_latest_run is not None:
        planned_material_use: dict[int, dict[int, float]] = defaultdict(
            lambda: defaultdict(float)
        )
        products_by_material_period: dict[int, dict[int, set[str]]] = defaultdict(
            lambda: defaultdict(set)
        )
        for production in valid_latest_run.production_plan:
            product = products_by_code.get(production.get("product_code", ""))
            period_index = int(production.get("period_index", -1))
            quantity = float(production.get("quantity", 0.0))
            if product is None or quantity <= 0 or period_index not in periods_by_index:
                continue
            for bom in boms_by_product.get(product.id, []):
                planned_material_use[bom.raw_material_id][period_index] += (
                    quantity * bom.quantity_per_unit
                )
                products_by_material_period[bom.raw_material_id][period_index].add(
                    product.code
                )

        transit_by_material: dict[int, list[PurchaseOrder]] = defaultdict(list)
        for po in in_transit:
            transit_by_material[po.raw_material_id].append(po)

        for po in in_transit:
            expected_period = periods_by_index.get(po.expected_arrival_period_index)
            material = materials_by_id.get(po.raw_material_id)
            supplier = suppliers_by_id.get(po.supplier_id)
            period_usage = planned_material_use.get(po.raw_material_id, {})
            if expected_period is None or material is None or supplier is None or not period_usage:
                continue
            cumulative_requirement = 0.0
            cumulative_products: set[str] = set()
            for period_index in sorted(period_usage):
                period = periods_by_index[period_index]
                cumulative_requirement += period_usage[period_index]
                cumulative_products.update(
                    products_by_material_period[po.raw_material_id][period_index]
                )
                if expected_period.period_date <= period.period_date:
                    continue
                other_inbound = sum(
                    other.quantity
                    for other in transit_by_material[po.raw_material_id]
                    if other.id != po.id
                    and periods_by_index.get(other.expected_arrival_period_index) is not None
                    and periods_by_index[other.expected_arrival_period_index].period_date
                    <= period.period_date
                )
                projected_shortfall = (
                    cumulative_requirement
                    - material_stock.get(po.raw_material_id, 0.0)
                    - other_inbound
                )
                if projected_shortfall <= 1e-6:
                    continue
                delivery_facts.append(
                    LateSupplierDeliveryFact(
                        purchase_order_id=po.id,
                        purchase_order_code=po.po_code,
                        supplier_code=supplier.code,
                        material_id=material.id,
                        material_code=material.code,
                        unit=material.unit,
                        quantity=po.quantity,
                        expected_arrival_date=expected_period.period_date,
                        required_production_date=period.period_date,
                        projected_shortfall=projected_shortfall,
                        product_codes=sorted(cumulative_products),
                        is_simulated=_all_simulated(
                            po,
                            supplier,
                            material,
                            valid_latest_run,
                            *boms_by_material.get(material.id, []),
                        ),
                    )
                )
                break

    horizon_days = settings.monitoring_horizon_days
    active_lines = [line for line in lines if line.is_active]
    active_line_ids = {line.id for line in active_lines}
    capable_rates: dict[int, list[float]] = defaultdict(list)
    for capability in capabilities:
        if capability.line_id in active_line_ids:
            capable_rates[capability.product_id].append(capability.production_rate_per_hour)
    due_orders = [
        order
        for order in orders
        if order.status == "OPEN" and 0 <= order.due_period_index < horizon_days
    ]
    demand_by_product: dict[int, float] = defaultdict(float)
    for order in due_orders:
        demand_by_product[order.product_id] += order.quantity
    production_needed_by_product: dict[int, float] = {}
    required_hours = 0.0
    unserviceable_products: list[str] = []
    for product_id, quantity in demand_by_product.items():
        remaining = max(0.0, quantity - product_stock.get(product_id, 0.0))
        if remaining <= 1e-6:
            continue
        production_needed_by_product[product_id] = remaining
        rates = capable_rates.get(product_id, [])
        product = products_by_id.get(product_id)
        if not rates:
            if product is not None:
                unserviceable_products.append(product.code)
            continue
        required_hours += remaining / max(rates)
    available_hours = sum(
        (line.regular_hours_per_day + line.max_overtime_hours_per_day) * horizon_days
        for line in active_lines
    )
    product_stock_batches = [
        batch for batch in available_batches if batch.item_type == "PRODUCT"
    ]
    capacity_records: list[object] = [
        *due_orders,
        *active_lines,
        *[
            capability
            for capability in capabilities
            if capability.line_id in active_line_ids
        ],
        *product_stock_batches,
        *[
            products_by_id[product_id]
            for product_id in demand_by_product
            if product_id in products_by_id
        ],
    ]
    capacity_assessment = CapacityAssessment(
        horizon_days=horizon_days,
        required_hours_lower_bound=required_hours,
        available_hours=available_hours,
        order_codes=sorted(
            order.order_code
            for order in due_orders
            if order.product_id in production_needed_by_product
        ),
        product_codes=sorted(
            products_by_id[product_id].code
            for product_id in production_needed_by_product
            if product_id in products_by_id
        ),
        unserviceable_product_codes=sorted(unserviceable_products),
        is_simulated=_all_simulated(*capacity_records),
    )

    deadline_facts: list[OrderDeadlineFact] = []
    if valid_latest_run is not None:
        for allocation in valid_latest_run.order_allocations:
            order_code = str(allocation.get("order_code", ""))
            order = orders_by_code.get(order_code)
            product = products_by_id.get(order.product_id) if order is not None else None
            due_period = periods_by_index.get(int(allocation.get("due_period_index", -1)))
            if (
                order is None
                or product is None
                or due_period is None
                or order.status != "OPEN"
            ):
                continue
            unfulfilled = float(allocation.get("unfulfilled_quantity", 0.0))
            if unfulfilled <= 1e-6:
                continue
            deadline_facts.append(
                OrderDeadlineFact(
                    order_code=order.order_code,
                    product_code=product.code,
                    priority=order.priority,
                    due_date=due_period.period_date,
                    ordered_quantity=float(allocation.get("ordered_quantity", order.quantity)),
                    allocated_quantity=float(allocation.get("allocated_quantity", 0.0)),
                    unfulfilled_quantity=unfulfilled,
                    unit=product.unit,
                    run_code=valid_latest_run.run_code,
                    is_simulated=_all_simulated(order, product, valid_latest_run),
                )
            )

    expiring_facts: list[ExpiringBatchFact] = []
    expiry_deadline = day + timedelta(days=settings.monitoring_expiry_window_days)
    for batch in available_batches:
        days_remaining = (batch.expiration_date - day).days
        if days_remaining < 0 or batch.expiration_date > expiry_deadline:
            continue
        if batch.item_type == "PRODUCT" and batch.product_id is not None:
            item = products_by_id.get(batch.product_id)
        elif batch.item_type == "RAW_MATERIAL" and batch.raw_material_id is not None:
            item = materials_by_id.get(batch.raw_material_id)
        else:
            item = None
        warehouse = warehouses_by_id.get(batch.warehouse_id)
        if item is None or warehouse is None:
            continue
        expiring_facts.append(
            ExpiringBatchFact(
                batch_id=batch.id,
                batch_code=batch.batch_code,
                item_type=batch.item_type,
                item_code=item.code,
                item_name=item.name,
                quantity=batch.quantity,
                unit=batch.unit,
                expiration_date=batch.expiration_date,
                as_of=day,
                days_remaining=days_remaining,
                warehouse_code=warehouse.code,
                is_simulated=_all_simulated(batch, item, warehouse),
            )
        )

    used_volume_by_zone: dict[int, float] = defaultdict(float)
    batches_by_zone: dict[int, list[InventoryBatch]] = defaultdict(list)
    for batch in available_batches:
        zone = zones_by_id.get(batch.storage_zone_id)
        if zone is None:
            continue
        if batch.item_type == "PRODUCT" and batch.product_id is not None:
            item = products_by_id.get(batch.product_id)
        elif batch.item_type == "RAW_MATERIAL" and batch.raw_material_id is not None:
            item = materials_by_id.get(batch.raw_material_id)
        else:
            item = None
        if item is None:
            continue
        used_volume_by_zone[zone.id] += batch.quantity * item.volume_per_unit
        batches_by_zone[zone.id].append(batch)

    warehouse_facts: list[WarehouseCapacityFact] = []
    for zone in zones:
        warehouse = warehouses_by_id.get(zone.warehouse_id)
        if warehouse is None:
            continue
        zone_batches = batches_by_zone.get(zone.id, [])
        warehouse_facts.append(
            WarehouseCapacityFact(
                warehouse_code=warehouse.code,
                warehouse_name=warehouse.name,
                zone_id=zone.id,
                zone_code=zone.code,
                storage_condition=zone.storage_condition,
                used_volume=used_volume_by_zone.get(zone.id, 0.0),
                capacity_volume=zone.capacity_volume,
                batch_codes=[batch.batch_code for batch in zone_batches],
                is_simulated=_all_simulated(
                    zone,
                    warehouse,
                    *zone_batches,
                    *[
                        products_by_id[batch.product_id]
                        for batch in zone_batches
                        if batch.product_id in products_by_id
                    ],
                    *[
                        materials_by_id[batch.raw_material_id]
                        for batch in zone_batches
                        if batch.raw_material_id in materials_by_id
                    ],
                ),
            )
        )

    budget_assessment: BudgetAssessment | None = None
    if valid_latest_run is not None and budget is not None:
        spend = float(valid_latest_run.kpis.get("total_procurement_spend", 0.0))
        budget_amount = valid_latest_run.purchasing_budget or budget.total_purchasing_budget
        if budget_amount > 0:
            budget_assessment = BudgetAssessment(
                run_code=valid_latest_run.run_code,
                purchasing_spend=spend,
                budget_amount=budget_amount,
                currency=budget.currency,
                is_simulated=_all_simulated(valid_latest_run, budget),
            )

    infeasible_plan: PlanInfeasibilityFact | None = None
    if latest_run is not None and _fresh_run(
        latest_run, instant, settings.monitoring_plan_max_age_hours
    ) and (
        latest_run.status == "INFEASIBLE"
        or (
            latest_run.status in {"OPTIMAL", "FEASIBLE"}
            and not latest_run.validation_report.get("is_valid", False)
        )
    ):
        infeasible_plan = PlanInfeasibilityFact(
            run_id=latest_run.id,
            run_code=latest_run.run_code,
            status=latest_run.status,
            violations=list(latest_run.validation_report.get("violations", [])),
            infeasibility_reasons=list(latest_run.infeasibility_reasons or []),
            is_simulated=latest_run.is_simulated,
        )

    return MonitoringSnapshot(
        as_of=day,
        raw_materials=reorder_facts,
        late_deliveries=delivery_facts,
        capacity=capacity_assessment,
        order_deadlines=deadline_facts,
        expiring_batches=expiring_facts,
        warehouse_zones=warehouse_facts,
        budget=budget_assessment,
        infeasible_plan=infeasible_plan,
    )


def _write_event(
    db: Session,
    alert: MonitoringAlert,
    event_type: str,
    created_at: datetime,
    *,
    from_status: str | None = None,
    to_status: str | None = None,
    actor_id: str = "monitoring-worker",
    note: str | None = None,
    details: dict | None = None,
) -> None:
    db.add(
        MonitoringAlertEvent(
            alert=alert,
            event_type=event_type,
            from_status=from_status,
            to_status=to_status,
            actor_id=actor_id,
            note=note,
            details=details or {},
            created_at=created_at,
        )
    )


def scan_and_persist_alerts(
    db: Session,
    as_of: datetime | None = None,
) -> MonitoringScanOutcome:
    """Evaluate the current state and upsert active alerts without creating duplicates."""
    if not _scan_lock.acquire(blocking=False):
        raise MonitoringScanInProgressError("An operational monitoring scan is already running.")
    try:
        scanned_at = as_of or datetime.now(timezone.utc)
        if scanned_at.tzinfo is None:
            scanned_at = scanned_at.replace(tzinfo=timezone.utc)
        settings = get_settings()
        snapshot = build_monitoring_snapshot(db, scanned_at)
        thresholds = MonitoringThresholds(
            expiry_warning_days=settings.monitoring_expiry_window_days,
            expiry_critical_days=settings.monitoring_expiry_critical_days,
            capacity_warning_pct=settings.monitoring_capacity_warning_pct,
            warehouse_warning_pct=settings.monitoring_warehouse_warning_pct,
            budget_warning_pct=settings.monitoring_budget_warning_pct,
            budget_critical_pct=settings.monitoring_budget_critical_pct,
        )
        candidates_by_fingerprint = {
            candidate.fingerprint: candidate
            for candidate in detect_monitoring_candidates(snapshot, thresholds)
        }
        active_alerts = list(
            db.scalars(
                select(MonitoringAlert).where(
                    MonitoringAlert.status.in_(ACTIVE_ALERT_STATUSES)
                )
            ).all()
        )
        active_by_fingerprint = {
            alert.fingerprint: alert for alert in active_alerts
        }
        inactive_count = 0
        for alert in active_alerts:
            if alert.condition_active and alert.fingerprint not in candidates_by_fingerprint:
                alert.condition_active = False
                inactive_count += 1
                _write_event(
                    db,
                    alert,
                    "CONDITION_CLEARED",
                    scanned_at,
                    details={"checked_at": scanned_at.isoformat()},
                )

        created_count = 0
        updated_count = 0
        for fingerprint, candidate in candidates_by_fingerprint.items():
            alert = active_by_fingerprint.get(fingerprint)
            if alert is None:
                alert = MonitoringAlert(
                    rule_id=candidate.rule_id,
                    fingerprint=candidate.fingerprint,
                    severity=candidate.severity,
                    title=candidate.title,
                    description=candidate.description,
                    status="OPEN",
                    condition_active=True,
                    evidence=candidate.evidence,
                    affected_records=candidate.affected_records,
                    recommended_action=candidate.recommended_action,
                    first_detected_at=scanned_at,
                    last_detected_at=scanned_at,
                    occurrence_count=1,
                    is_simulated=candidate.is_simulated,
                )
                db.add(alert)
                db.flush()
                _write_event(
                    db,
                    alert,
                    "DETECTED",
                    scanned_at,
                    to_status="OPEN",
                    details={"rule_id": candidate.rule_id},
                )
                created_count += 1
                continue

            was_inactive = not alert.condition_active
            alert.severity = candidate.severity
            alert.title = candidate.title
            alert.description = candidate.description
            alert.condition_active = True
            alert.evidence = candidate.evidence
            alert.affected_records = candidate.affected_records
            alert.recommended_action = candidate.recommended_action
            alert.last_detected_at = scanned_at
            alert.occurrence_count += 1
            alert.is_simulated = candidate.is_simulated
            if was_inactive:
                _write_event(
                    db,
                    alert,
                    "CONDITION_REDETECTED",
                    scanned_at,
                    details={"rule_id": candidate.rule_id},
                )
            updated_count += 1

        db.commit()
        return MonitoringScanOutcome(
            scanned_at=scanned_at,
            candidate_count=len(candidates_by_fingerprint),
            created_count=created_count,
            updated_count=updated_count,
            inactive_count=inactive_count,
        )
    except Exception:
        db.rollback()
        raise
    finally:
        _scan_lock.release()


def update_alert_status(
    db: Session,
    alert_id: int,
    status: AlertStatus,
    note: str | None = None,
) -> MonitoringAlert:
    alert = db.scalar(
        select(MonitoringAlert)
        .where(MonitoringAlert.id == alert_id)
        .with_for_update()
    )
    if alert is None:
        raise MonitoringAlertNotFoundError(f"Monitoring alert {alert_id} was not found.")
    if status not in STATUS_TRANSITIONS[alert.status]:
        raise MonitoringAlertTransitionError(
            f"Cannot transition monitoring alert {alert_id} from {alert.status} to {status}."
        )
    previous_status = alert.status
    alert.status = status
    now = datetime.now(timezone.utc)
    _write_event(
        db,
        alert,
        status,
        now,
        from_status=previous_status,
        to_status=status,
        actor_id="manual-api",
        note=note,
        details={"condition_active": alert.condition_active},
    )
    db.commit()
    db.refresh(alert)
    return alert


def run_monitoring_cycle() -> MonitoringScanOutcome:
    """Open a worker-owned database session for one scheduled monitoring cycle."""
    with SessionLocal() as db:
        return scan_and_persist_alerts(db)
