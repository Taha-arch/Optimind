from datetime import date

from app.services.monitoring_rules import (
    BudgetAssessment,
    CapacityAssessment,
    ExpiringBatchFact,
    LateSupplierDeliveryFact,
    MonitoringThresholds,
    OrderDeadlineFact,
    PlanInfeasibilityFact,
    RawMaterialReorderFact,
    WarehouseCapacityFact,
    detect_budget_threshold,
    detect_capacity_shortfall,
    detect_expiring_inventory,
    detect_infeasible_plan,
    detect_late_supplier_deliveries,
    detect_order_deadline_risks,
    detect_raw_material_reorder,
    detect_warehouse_capacity_risks,
)

AS_OF = date(2026, 11, 28)


def test_raw_material_below_lead_time_reorder_point() -> None:
    alert = detect_raw_material_reorder(
        [
            RawMaterialReorderFact(
                material_id=4,
                material_code="MAT-004",
                material_name="Material 4",
                unit="kg",
                available_quantity=20,
                reorder_point=60,
                daily_consumption=10,
                lead_time_days=6,
                supplier_code="SUP-004",
                batch_codes=["LOT-4"],
                as_of=AS_OF,
                is_simulated=True,
            )
        ]
    )[0]

    assert alert.rule_id == "RAW_MATERIAL_BELOW_REORDER_POINT"
    assert alert.severity == "CRITICAL"
    assert alert.evidence["days_of_cover"] == 2
    assert "20 kg available" in alert.description


def test_supplier_delivery_late_for_required_production_date() -> None:
    alerts = detect_late_supplier_deliveries(
        [
            LateSupplierDeliveryFact(
                purchase_order_id=8,
                purchase_order_code="PO-008",
                supplier_code="SUP-002",
                material_id=3,
                material_code="MAT-003",
                unit="kg",
                quantity=12,
                expected_arrival_date=date(2026, 12, 4),
                required_production_date=date(2026, 12, 2),
                projected_shortfall=5,
                product_codes=["PROD-003"],
                is_simulated=True,
            )
        ]
    )

    assert len(alerts) == 1
    assert alerts[0].rule_id == "SUPPLIER_DELIVERY_AFTER_PRODUCTION"
    assert alerts[0].severity == "CRITICAL"
    assert alerts[0].evidence["projected_shortfall"] == 5


def test_capacity_shortfall_and_near_capacity_are_distinct() -> None:
    insufficient = CapacityAssessment(
        horizon_days=7,
        required_hours_lower_bound=110,
        available_hours=100,
        order_codes=["ORD-1"],
        product_codes=["PROD-1"],
        unserviceable_product_codes=[],
        is_simulated=True,
    )
    near_capacity = CapacityAssessment(
        horizon_days=7,
        required_hours_lower_bound=92,
        available_hours=100,
        order_codes=["ORD-2"],
        product_codes=["PROD-2"],
        unserviceable_product_codes=[],
        is_simulated=True,
    )

    assert detect_capacity_shortfall(insufficient, MonitoringThresholds())[0].severity == "CRITICAL"
    assert detect_capacity_shortfall(near_capacity, MonitoringThresholds())[0].severity == "WARNING"


def test_open_order_with_unfulfilled_plan_quantity_risks_its_deadline() -> None:
    alerts = detect_order_deadline_risks(
        [
            OrderDeadlineFact(
                order_code="ORD-001",
                product_code="PROD-001",
                priority="CRITICAL",
                due_date=AS_OF,
                ordered_quantity=20,
                allocated_quantity=15,
                unfulfilled_quantity=5,
                unit="box",
                run_code="OPT-001",
                is_simulated=True,
            )
        ],
        AS_OF,
    )

    assert len(alerts) == 1
    assert alerts[0].rule_id == "ORDER_LIKELY_TO_MISS_DEADLINE"
    assert alerts[0].severity == "CRITICAL"
    assert alerts[0].evidence["unfulfilled_quantity"] == 5


def test_inventory_expiry_window_and_severity() -> None:
    facts = [
        ExpiringBatchFact(
            batch_id=9,
            batch_code="LOT-009",
            item_type="PRODUCT",
            item_code="PROD-009",
            item_name="Product 9",
            quantity=14,
            unit="vial",
            expiration_date=date(2026, 11, 30),
            as_of=AS_OF,
            days_remaining=2,
            warehouse_code="WH-1",
            is_simulated=True,
        ),
        ExpiringBatchFact(
            batch_id=10,
            batch_code="LOT-010",
            item_type="PRODUCT",
            item_code="PROD-010",
            item_name="Product 10",
            quantity=14,
            unit="vial",
            expiration_date=date(2026, 11, 27),
            as_of=AS_OF,
            days_remaining=-1,
            warehouse_code="WH-1",
            is_simulated=True,
        ),
    ]

    alerts = detect_expiring_inventory(facts, MonitoringThresholds())

    assert len(alerts) == 1
    assert alerts[0].rule_id == "INVENTORY_APPROACHING_EXPIRY"
    assert alerts[0].severity == "CRITICAL"
    assert "2 days from 2026-11-28" in alerts[0].description


def test_warehouse_capacity_exceeded_and_at_risk() -> None:
    facts = [
        WarehouseCapacityFact(
            warehouse_code="WH-1",
            warehouse_name="Warehouse 1",
            zone_id=1,
            zone_code="COLD-1",
            storage_condition="COLD",
            used_volume=105,
            capacity_volume=100,
            batch_codes=["LOT-1"],
            is_simulated=True,
        ),
        WarehouseCapacityFact(
            warehouse_code="WH-2",
            warehouse_name="Warehouse 2",
            zone_id=2,
            zone_code="AMBIENT-1",
            storage_condition="AMBIENT",
            used_volume=92,
            capacity_volume=100,
            batch_codes=["LOT-2"],
            is_simulated=True,
        ),
    ]

    alerts = detect_warehouse_capacity_risks(facts, MonitoringThresholds())

    assert [alert.severity for alert in alerts] == ["CRITICAL", "WARNING"]
    assert all(alert.rule_id == "WAREHOUSE_CAPACITY_RISK" for alert in alerts)


def test_budget_warning_and_critical_thresholds() -> None:
    thresholds = MonitoringThresholds(budget_warning_pct=80, budget_critical_pct=100)
    warning = detect_budget_threshold(
        BudgetAssessment("OPT-1", 85, 100, "USD", True), thresholds
    )
    critical = detect_budget_threshold(
        BudgetAssessment("OPT-2", 101, 100, "USD", True), thresholds
    )

    assert warning[0].rule_id == "BUDGET_UTILIZATION_THRESHOLD"
    assert warning[0].severity == "WARNING"
    assert critical[0].severity == "CRITICAL"


def test_infeasible_latest_optimization_plan() -> None:
    alerts = detect_infeasible_plan(
        PlanInfeasibilityFact(
            run_id=3,
            run_code="OPT-003",
            status="INFEASIBLE",
            violations=[],
            infeasibility_reasons=["Insufficient cold-chain capacity"],
            is_simulated=True,
        )
    )

    assert len(alerts) == 1
    assert alerts[0].rule_id == "OPTIMIZATION_PLAN_INFEASIBLE"
    assert alerts[0].severity == "CRITICAL"
    assert alerts[0].evidence["infeasibility_reasons"]
