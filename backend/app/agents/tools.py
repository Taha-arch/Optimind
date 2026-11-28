"""Typed domain tools used by the LangGraph workflow."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.master_data import Product, RawMaterial, Supplier
from app.models.operations import CustomerOrder, InventoryBatch
from app.models.optimization import OptimizationRun
from app.models.scenario import Scenario
from app.rag.retriever import retrieve_documents
from app.schemas.knowledge import RetrievalRequest
from app.schemas.governance import ApprovalRequestCreate
from app.schemas.optimization import OptimizationRunRequest
from app.schemas.scenario import ScenarioCreateRequest
from app.services.demand_service import analyze_demand_from_db
from app.services.kpi_service import compute_operational_kpis
from app.services.optimization_service import execute_optimization_run
from app.services.scenario_service import (
    compare_optimization_runs,
    create_scenario as persist_scenario,
)
from app.services.governance_service import request_human_approval as submit_approval
from app.services.data_quality import classify_data_sources


class HorizonInput(BaseModel):
    horizon_days: int = Field(default=7, ge=1, le=30)


class RetrievalInput(BaseModel):
    query: str = Field(min_length=2)
    top_k: int = Field(default=5, ge=1, le=20)


class OptimizationInput(BaseModel):
    request: OptimizationRunRequest = Field(default_factory=OptimizationRunRequest)


class ApprovalInput(BaseModel):
    run_id: int = Field(gt=0)
    reason: str = Field(min_length=3, max_length=2000)


def get_operational_kpis(db: Session, args: HorizonInput) -> dict[str, Any]:
    return compute_operational_kpis(db, horizon_days=args.horizon_days).model_dump(mode="json")


def get_inventory_status(db: Session) -> dict[str, Any]:
    batches = list(
        db.scalars(select(InventoryBatch).order_by(InventoryBatch.days_until_expiry)).all()
    )
    products = list(db.scalars(select(Product).order_by(Product.code)).all())
    product_by_id = {product.id: product for product in products}
    available_by_product: dict[int, float] = {}
    for batch in batches:
        if (
            batch.item_type == "PRODUCT"
            and batch.product_id is not None
            and batch.status == "AVAILABLE"
            and batch.days_until_expiry >= 0
        ):
            available_by_product[batch.product_id] = (
                available_by_product.get(batch.product_id, 0.0) + batch.quantity
            )

    orders_by_product: dict[int, list[CustomerOrder]] = {}
    for order in db.scalars(
        select(CustomerOrder).where(CustomerOrder.status == "OPEN")
    ).all():
        orders_by_product.setdefault(order.product_id, []).append(order)

    classification = classify_data_sources(batch.is_simulated for batch in batches)
    return {
        "is_simulated": classification == "simulated",
        "data_classification": classification,
        "batch_count": len(batches),
        "product_positions": [
            {
                "product_code": product.code,
                "product_name": product.name,
                "available_quantity": round(available_by_product.get(product.id, 0.0), 2),
                "open_order_quantity": round(
                    sum(order.quantity for order in orders_by_product.get(product.id, [])),
                    2,
                ),
                "open_order_count": len(orders_by_product.get(product.id, [])),
                "unit": product.unit,
            }
            for product in products
            if product.id in available_by_product or product.id in orders_by_product
        ],
        "available_batches": [
            {
                "batch_code": batch.batch_code,
                "item_type": batch.item_type,
                "product_code": (
                    product_by_id[batch.product_id].code
                    if batch.product_id in product_by_id
                    else None
                ),
                "quantity": batch.quantity,
                "unit": batch.unit,
                "days_until_expiry": batch.days_until_expiry,
                "storage_condition": batch.storage_condition,
                "status": batch.status,
            }
            for batch in batches
        ],
    }


def get_supplier_information(db: Session) -> dict[str, Any]:
    suppliers = list(db.scalars(select(Supplier).order_by(Supplier.code)).all())
    materials = {m.id: m for m in db.scalars(select(RawMaterial)).all()}
    contracts = [contract for supplier in suppliers for contract in supplier.materials]
    classification = classify_data_sources(
        record.is_simulated for record in [*suppliers, *materials.values(), *contracts]
    )
    return {
        "is_simulated": classification == "simulated",
        "data_classification": classification,
        "suppliers": [
            {
                "code": supplier.code,
                "name": supplier.name,
                "region": supplier.region,
                "reliability_score": supplier.reliability_score,
                "is_active": supplier.is_active,
                "materials": [
                    {
                        "code": materials[contract.raw_material_id].code,
                        "unit_price": contract.unit_price,
                        "lead_time_days": contract.lead_time_days,
                        "moq": contract.moq,
                    }
                    for contract in supplier.materials
                ],
            }
            for supplier in suppliers
        ],
    }


def retrieve_operational_documents(args: RetrievalInput) -> dict[str, Any]:
    result = retrieve_documents(
        RetrievalRequest(query=args.query, top_k=args.top_k),
    )
    return result.model_dump(mode="json")


def analyze_demand(db: Session, args: HorizonInput) -> dict[str, Any]:
    return analyze_demand_from_db(db, horizon_days=args.horizon_days).model_dump(mode="json")


def run_optimization(db: Session, args: OptimizationInput) -> OptimizationRun:
    return execute_optimization_run(db, args.request)


def validate_solution(run: OptimizationRun) -> dict[str, Any]:
    report = run.validation_report
    return {
        "run_code": run.run_code,
        "solver_status": run.status,
        "is_valid": bool(report.get("is_valid", False)),
        "violations": report.get("violations", []),
        "max_constraint_residual": report.get("max_constraint_residual", 0.0),
    }


def create_scenario(
    db: Session,
    args: ScenarioCreateRequest,
) -> Scenario:
    return persist_scenario(db, args)


def compare_scenarios(baseline: OptimizationRun, scenario: OptimizationRun) -> dict[str, Any]:
    return compare_optimization_runs(baseline, scenario).model_dump()


def explain_decision(run: OptimizationRun) -> dict[str, Any]:
    return {
        "run_code": run.run_code,
        "status": run.status,
        "cost_breakdown": run.cost_breakdown,
        "kpis": run.kpis,
        "procurement_plan": run.procurement_plan,
        "production_plan": run.production_plan,
        "validation_report": run.validation_report,
    }


def request_human_approval(db: Session, args: ApprovalInput) -> dict[str, Any]:
    approval = submit_approval(
        db,
        ApprovalRequestCreate(
            optimization_run_id=args.run_id,
            request_reason=args.reason,
            requested_by="operations-copilot",
        ),
    )
    return {
        "approval_request_id": approval.id,
        "optimization_run_id": approval.optimization_run_id,
        "status": approval.status,
        "is_simulated": approval.is_simulated,
        "detail": "Submitted for human review; no operational action was executed.",
    }
