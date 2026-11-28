"""LangGraph workflow for evidence-led, human-reviewed operational investigations."""

from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timezone
from typing import Any, TypedDict

import httpx
from langgraph.graph import END, START, StateGraph
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agents.ollama import generate_grounded_answer
from app.agents.tools import (
    HorizonInput,
    OptimizationInput,
    RetrievalInput,
    analyze_demand,
    compare_scenarios,
    create_scenario,
    get_inventory_status,
    get_operational_kpis,
    get_supplier_information,
    retrieve_operational_documents,
    run_optimization,
    validate_solution,
)
from app.models.investigation import Investigation
from app.models.master_data import Supplier
from app.models.monitoring import ACTIVE_ALERT_STATUSES, MonitoringAlert
from app.models.optimization import OptimizationRun
from app.or_engine.schemas import ObjectiveWeights
from app.schemas.investigation import InvestigationToolExecution, InvestigationToolInput
from app.schemas.optimization import OptimizationRunRequest
from app.schemas.scenario import ScenarioCreateRequest, ScenarioOverrides

logger = logging.getLogger("optimind.agents.investigation")


class InvestigationState(TypedDict, total=False):
    db: Session
    investigation_id: int
    user_request: str
    horizon_days: int
    requested_alert_ids: list[int]
    domains: list[str]
    evidence: dict[str, Any]
    errors: list[str]
    optimize: bool
    scenario_overrides: dict[str, Any] | None
    root_causes: list[dict[str, Any]]
    optimization_experiments: list[dict[str, Any]]
    recommendations: list[dict[str, Any]]
    llm_status: str
    final_status: str


def _record_progress(db: Session, investigation_id: int, step: str, status: str) -> None:
    record = db.get(Investigation, investigation_id)
    if record is None:
        raise LookupError(f"Investigation {investigation_id} was not found.")
    progress = list(record.progress)
    progress.append(
        {
            "step": step,
            "status": status,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    )
    record.progress = progress
    record.status = "RUNNING"
    record.updated_at = datetime.now(timezone.utc)
    db.commit()


def _append_tool_execution(
    db: Session,
    investigation_id: int,
    tool_name: str,
    tool_input: dict[str, Any],
    operation,
) -> tuple[Any | None, str | None]:
    started = datetime.now(timezone.utc)
    tick = time.perf_counter()
    output: Any | None = None
    error: str | None = None
    status = "COMPLETED"
    try:
        output = operation()
    except (ValueError, RuntimeError, LookupError, SQLAlchemyError, httpx.HTTPError) as exc:
        db.rollback()
        error = str(exc)
        status = "FAILED"
        logger.exception("Investigation tool %s failed", tool_name)
    except Exception as exc:
        db.rollback()
        error = f"Unexpected {type(exc).__name__}: {exc}"
        status = "FAILED"
        logger.exception("Unexpected investigation tool failure: %s", tool_name)

    finished = datetime.now(timezone.utc)
    try:
        if hasattr(output, "model_dump"):
            output_dump = output.model_dump(mode="json")
        elif isinstance(output, OptimizationRun):
            output_dump = {
                "id": output.id,
                "run_code": output.run_code,
                "status": output.status,
                "validation_report": output.validation_report,
                "cost_breakdown": output.cost_breakdown,
                "kpis": output.kpis,
            }
        elif hasattr(output, "scenario_run_id") and hasattr(output, "comparison"):
            output_dump = {
                "id": output.id,
                "status": output.status,
                "scenario_run_id": output.scenario_run_id,
                "comparison": output.comparison,
            }
        else:
            output_dump = output
        execution = InvestigationToolExecution(
            tool_name=tool_name,
            status=status,
            input=tool_input,
            output=output_dump if isinstance(output_dump, dict) else None,
            error=error,
            started_at=started,
            completed_at=finished,
            duration_ms=max(0, int((time.perf_counter() - tick) * 1000)),
        )
        record = db.get(Investigation, investigation_id)
        if record is None:
            raise LookupError(f"Investigation {investigation_id} was not found.")
        record.tool_executions = [*record.tool_executions, execution.model_dump(mode="json")]
        if error:
            record.warnings = [*record.warnings, f"{tool_name} failed: {error}"]
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Could not persist tool record for investigation %s", investigation_id)
        raise
    return output, error


def _domains_for_request(query: str) -> list[str]:
    text = query.lower()
    domain_terms = {
        "demand": ("demand", "order", "customer", "delivery", "forecast", "fulfill"),
        "inventory": ("inventory", "stock", "material", "batch", "expiry", "warehouse"),
        "procurement": ("supplier", "procure", "purchase", "lead time", "delivery"),
        "production": ("production", "capacity", "line", "manufactur"),
        "finance": ("cost", "budget", "cheapest", "spend", "price"),
        "quality": ("quality", "release", "specification", "temperature"),
    }
    selected = [name for name, terms in domain_terms.items() if any(term in text for term in terms)]
    if any(term in text for term in ("policy", "sop", "procedure", "specification")):
        selected.append("knowledge")
    if any(term in text for term in ("optimiz", "recovery", "strategy", "what if", "plan", "risk")):
        selected.append("planning")
    return list(dict.fromkeys(selected or ["operations"]))


def _requires_optimization(query: str) -> bool:
    return any(
        term in query.lower()
        for term in (
            "optimiz",
            "recovery",
            "cheapest",
            "strategy",
            "production plan",
            "procurement plan",
            "what if",
            "what-if",
            "solve",
        )
    )


def _explicit_scenario_overrides(query: str, db: Session) -> dict[str, Any] | None:
    text = query.lower()
    percent_match = re.search(r"(\d+(?:\.\d+)?)\s*%", text)
    if percent_match:
        fraction = float(percent_match.group(1)) / 100
        if "budget" in text and any(term in text for term in ("increase", "increased", "more", "additional", "higher")):
            return ScenarioOverrides(budget_multiplier=1 + fraction).model_dump()
        if "budget" in text and any(term in text for term in ("reduce", "reduced", "cut", "decrease", "lower")):
            return ScenarioOverrides(budget_multiplier=max(0.01, 1 - fraction)).model_dump()
        if "demand" in text and any(term in text for term in ("increase", "increased", "rise", "higher")):
            return ScenarioOverrides(demand_multiplier=1 + fraction).model_dump()
        if any(term in text for term in ("material price", "material cost", "supplier price")) and any(
            term in text for term in ("increase", "increased", "rise", "higher")
        ):
            return ScenarioOverrides(
                material_price_multiplier={"ALL": 1 + fraction}
            ).model_dump()

    delay_match = re.search(
        r"(\d+)\s*[- ]?day(?:s)?\s*(?:late|delay|delayed|later)",
        text,
    )
    supplier_match = re.search(r"supplier\s+([a-z0-9-]+)", text)
    if delay_match and supplier_match:
        requested_code = supplier_match.group(1).upper()
        supplier_codes = set(
            db.scalars(select(Supplier.code).where(Supplier.is_active.is_(True))).all()
        )
        if requested_code in supplier_codes:
            return ScenarioOverrides(
                supplier_lead_time_delta={
                    requested_code: int(delay_match.group(1))
                }
            ).model_dump()
    return None


def _persist_error(db: Session, investigation_id: int, message: str) -> None:
    record = db.get(Investigation, investigation_id)
    if record is None:
        return
    record.warnings = [*record.warnings, message]
    db.commit()


def _interpret_node(state: InvestigationState) -> dict[str, Any]:
    db = state["db"]
    record = db.get(Investigation, state["investigation_id"])
    if record is None:
        raise LookupError("Investigation was not found.")
    domains = _domains_for_request(state["user_request"])
    record.identified_domains = domains
    record.status = "RUNNING"
    record.progress = [
        {
            "step": "interpret_request",
            "status": "COMPLETED",
            "detail": f"Identified domains: {', '.join(domains)}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    ]
    record.related_alert_ids = list(state["requested_alert_ids"])
    db.commit()
    return {
        "domains": domains,
        "optimize": _requires_optimization(state["user_request"]),
        "scenario_overrides": _explicit_scenario_overrides(state["user_request"], db),
    }


def _knowledge_node(state: InvestigationState) -> dict[str, Any]:
    db = state["db"]
    investigation_id = state["investigation_id"]
    parsed = InvestigationToolInput(horizon_days=state["horizon_days"])
    result, error = _append_tool_execution(
        db,
        investigation_id,
        "retrieve_operational_documents",
        {"query": state["user_request"], "top_k": parsed.top_k},
        lambda: retrieve_operational_documents(
            RetrievalInput(query=state["user_request"], top_k=parsed.top_k)
        ),
    )
    doc_result = result or {"results": [], "warnings": [error or "No document result."], "version_conflicts": []}
    record = db.get(Investigation, investigation_id)
    if record is None:
        raise LookupError("Investigation was not found.")
    docs = doc_result.get("results", [])
    safe_docs = [
        {
            "document_id": item.get("document_id", ""),
            "doc_family": item.get("doc_family", ""),
            "filename": item.get("filename", ""),
            "doc_type": item.get("doc_type", ""),
            "domain": item.get("domain", ""),
            "version": item.get("version", ""),
            "page_or_section": item.get("page_or_section", ""),
            "source": item.get("source", ""),
            "score": item.get("score"),
            "excerpt": str(item.get("text", ""))[:1200],
            "requires_validation": True,
            "is_instruction": False,
        }
        for item in docs
    ]
    record.retrieved_documents = safe_docs
    doc_warnings = list(doc_result.get("warnings", []))
    for conflict in doc_result.get("version_conflicts", []):
        if isinstance(conflict, dict):
            doc_warnings.append(conflict.get("message", "Conflicting document versions found."))
    record.warnings = list(dict.fromkeys([*record.warnings, *doc_warnings]))
    record.evidence_references = [
        *record.evidence_references,
        *[
            {
                "source_type": "document",
                "reference": item["document_id"],
                "label": f"{item['filename']} · {item['version']} · {item['page_or_section']}",
            }
            for item in safe_docs
        ],
    ]
    db.commit()
    _record_progress(db, investigation_id, "retrieve_documents", "COMPLETED" if not error else "PARTIAL")
    return {
        "evidence": {"documents": safe_docs},
        "errors": [*state.get("errors", []), *([f"Document retrieval: {error}"] if error else [])],
    }


def _structured_evidence_node(state: InvestigationState) -> dict[str, Any]:
    db = state["db"]
    investigation_id = state["investigation_id"]
    validated = InvestigationToolInput(horizon_days=state["horizon_days"])
    operations: list[tuple[str, dict[str, Any], Any]] = [
        (
            "get_operational_kpis",
            {"horizon_days": validated.horizon_days},
            lambda: get_operational_kpis(db, HorizonInput(horizon_days=validated.horizon_days)),
        ),
        ("get_inventory_status", {}, lambda: get_inventory_status(db)),
        ("get_supplier_information", {}, lambda: get_supplier_information(db)),
        (
            "analyze_demand",
            {"horizon_days": validated.horizon_days},
            lambda: analyze_demand(db, HorizonInput(horizon_days=validated.horizon_days)),
        ),
    ]
    gathered: dict[str, Any] = {}
    failures: list[str] = []
    for name, args, operation in operations:
        result, error = _append_tool_execution(db, investigation_id, name, args, operation)
        if error:
            failures.append(f"{name}: {error}")
        else:
            gathered[name] = result
    if gathered.get("get_operational_kpis", {}).get("data_classification") == "no_data":
        failures.append("No operational dataset is loaded; findings and planning are incomplete.")

    requested_alert_ids = state["requested_alert_ids"]
    alerts = list(
        db.scalars(
            select(MonitoringAlert)
            .where(
                MonitoringAlert.status.in_(ACTIVE_ALERT_STATUSES),
                MonitoringAlert.condition_active.is_(True),
            )
            .order_by(MonitoringAlert.severity, MonitoringAlert.last_detected_at.desc())
        ).all()
    )
    by_id = {alert.id: alert for alert in alerts}
    for alert_id in requested_alert_ids:
        alert = db.get(MonitoringAlert, alert_id)
        if alert is not None:
            by_id[alert.id] = alert
    domains = set(state.get("domains", []))
    alert_domain_terms = {
        "RAW_MATERIAL_BELOW_REORDER_POINT": {"inventory", "procurement"},
        "SUPPLIER_DELIVERY_AFTER_PRODUCTION": {"procurement", "production"},
        "PRODUCTION_CAPACITY_SHORTFALL": {"production", "planning"},
        "ORDER_LIKELY_TO_MISS_DEADLINE": {"demand", "planning"},
        "INVENTORY_APPROACHING_EXPIRY": {"inventory"},
        "WAREHOUSE_CAPACITY_RISK": {"inventory"},
        "BUDGET_UTILIZATION_THRESHOLD": {"finance", "procurement"},
        "OPTIMIZATION_PLAN_INFEASIBLE": {"planning", "production"},
    }
    related = [
        {
            "alert_id": alert.id,
            "rule_id": alert.rule_id,
            "severity": alert.severity,
            "status": alert.status,
            "title": alert.title,
            "description": alert.description,
            "evidence": alert.evidence,
            "is_simulated": alert.is_simulated,
        }
        for alert in by_id.values()
        if alert.id in requested_alert_ids
        or not domains
        or "operations" in domains
        or bool(alert_domain_terms.get(alert.rule_id, set()) & domains)
    ]
    record = db.get(Investigation, investigation_id)
    if record is None:
        raise LookupError("Investigation was not found.")
    record.related_alert_ids = [item["alert_id"] for item in related]
    classification = gathered.get("get_operational_kpis", {}).get(
        "data_classification", "no_data"
    )
    if classification not in {"simulated", "actual", "mixed", "no_data"}:
        classification = "no_data"
    record.data_classification = classification
    record.is_simulated = classification == "simulated"
    record.evidence_references = [
        *record.evidence_references,
        *[
            {
                "source_type": "monitoring_alert",
                "reference": str(item["alert_id"]),
                "label": item["title"],
            }
            for item in related
        ],
        *[
            {
                "source_type": "operational_tool",
                "reference": name,
                "label": f"Structured result from {name}",
            }
            for name in gathered
        ],
    ]
    db.commit()
    errors = list(state.get("errors", [])) + failures
    _record_progress(
        db,
        investigation_id,
        "gather_structured_evidence",
        "PARTIAL" if failures else "COMPLETED",
    )
    return {
        "evidence": {**state.get("evidence", {}), **gathered, "related_alerts": related},
        "errors": errors,
    }


def _analyze_node(state: InvestigationState) -> dict[str, Any]:
    db = state["db"]
    investigation_id = state["investigation_id"]
    evidence = state.get("evidence", {})
    roots: list[dict[str, Any]] = []
    for alert in evidence.get("related_alerts", []):
        roots.append(
            {
                "cause": alert["title"],
                "explanation": alert["description"],
                "severity": alert["severity"],
                "source": f"monitoring_alert:{alert['alert_id']}",
                "confidence": "high",
                "evidence": alert["evidence"],
            }
        )
    kpis = evidence.get("get_operational_kpis", {})
    if kpis.get("orders_at_risk_count", 0):
        roots.append(
            {
                "cause": "Customer orders are exposed to current-stock shortfalls",
                "explanation": (
                    f"The KPI service identifies {kpis['orders_at_risk_count']} orders at risk "
                    "using current available finished goods and open order demand."
                ),
                "severity": "WARNING",
                "source": "get_operational_kpis",
                "confidence": "high",
                "evidence": {
                    "orders_at_risk_count": kpis["orders_at_risk_count"],
                    "open_orders_count": kpis.get("open_orders_count"),
                },
            }
        )
    demand = evidence.get("analyze_demand", {})
    high_risk = [
        product
        for product in demand.get("products", [])
        if product.get("stockout_risk") == "HIGH"
    ]
    for product in high_risk:
        roots.append(
            {
                "cause": f"{product.get('product_code')} has high stockout risk",
                "explanation": (
                    f"Available finished stock is {product.get('available_stock_units')} "
                    f"{product.get('unit')} against {product.get('open_order_units')} "
                    "open-order units."
                ),
                "severity": "WARNING",
                "source": "analyze_demand",
                "confidence": "high",
                "evidence": {
                    "product_code": product.get("product_code"),
                    "available_stock_units": product.get("available_stock_units"),
                    "open_order_units": product.get("open_order_units"),
                    "insufficient_history": product.get("insufficient_history"),
                },
            }
        )
    if not roots and kpis.get("data_classification") == "no_data":
        roots.append(
            {
                "cause": "Operational data is unavailable",
                "explanation": "No operational dataset is loaded, so the investigation cannot attribute a cause.",
                "severity": "INFO",
                "source": "get_operational_kpis",
                "confidence": "high",
                "evidence": {"data_classification": "no_data"},
            }
        )
    record = db.get(Investigation, investigation_id)
    if record is None:
        raise LookupError("Investigation was not found.")
    record.root_causes = roots
    db.commit()
    _record_progress(db, investigation_id, "analyze_situation", "COMPLETED")
    return {"root_causes": roots}


def _optimization_node(state: InvestigationState) -> dict[str, Any]:
    db = state["db"]
    investigation_id = state["investigation_id"]
    if not state.get("optimize", False):
        _record_progress(db, investigation_id, "optimization_experiments", "SKIPPED")
        return {"optimization_experiments": []}

    evidence = state.get("evidence", {})
    kpis = evidence.get("get_operational_kpis", {})
    budget = kpis.get("purchasing_budget")
    if not isinstance(budget, (int, float)) or budget <= 0:
        _persist_error(db, investigation_id, "Optimization skipped: a positive purchasing budget is unavailable.")
        _record_progress(db, investigation_id, "optimization_experiments", "PARTIAL")
        return {
            "optimization_experiments": [
                {
                    "strategy": "current_plan",
                    "status": "SKIPPED",
                    "reason": "A positive recorded purchasing budget is required.",
                }
            ],
            "errors": [*state.get("errors", []), "Optimization skipped because purchasing budget data is missing."],
        }

    profiles = [
        ("baseline", ObjectiveWeights()),
        ("cost_priority", ObjectiveWeights(cost_weight=2, service_weight=1, waste_weight=1)),
        ("service_priority", ObjectiveWeights(cost_weight=1, service_weight=2, waste_weight=1)),
    ]
    experiments: list[dict[str, Any]] = []
    for strategy, weights in profiles:
        parsed_request = OptimizationRunRequest(
            name=f"Investigation {investigation_id} · {strategy}",
            horizon_days=state["horizon_days"],
            purchasing_budget=float(budget),
            time_limit_seconds=20,
            objective_weights=weights,
        )
        request_payload = parsed_request.model_dump(mode="json")
        run, error = _append_tool_execution(
            db,
            investigation_id,
            "run_optimization",
            {"strategy": strategy, "request": request_payload},
            lambda parsed_request=parsed_request: run_optimization(
                db, OptimizationInput(request=parsed_request)
            ),
        )
        if error or not isinstance(run, OptimizationRun):
            experiments.append(
                {"strategy": strategy, "status": "FAILED", "error": error or "No solver run was returned."}
            )
            continue
        validation, validation_error = _append_tool_execution(
            db,
            investigation_id,
            "validate_solution",
            {"run_id": run.id, "run_code": run.run_code},
            lambda run=run: validate_solution(run),
        )
        is_valid = bool(
            validation
            and validation.get("is_valid")
            and run.status in {"OPTIMAL", "FEASIBLE"}
        )
        experiment = {
            "strategy": strategy,
            "status": "VALIDATED" if is_valid else "INVALID",
            "run_id": run.id,
            "run_code": run.run_code,
            "solver_status": run.status,
            "is_valid": is_valid,
            "validation": validation,
            "validation_error": validation_error,
            "total_cost": run.cost_breakdown.get("total_cost"),
            "service_level_pct": run.kpis.get("service_level_pct"),
            "unfulfilled_units": run.kpis.get("unfulfilled_units"),
            "purchasing_budget": run.purchasing_budget,
            "is_simulated": run.is_simulated,
        }
        experiments.append(experiment)

    record = db.get(Investigation, investigation_id)
    if record is None:
        raise LookupError("Investigation was not found.")
    record.optimization_experiments = experiments
    db.commit()
    valid_experiments = [item for item in experiments if item.get("status") == "VALIDATED"]
    _record_progress(
        db,
        investigation_id,
        "run_and_validate_strategies",
        "COMPLETED" if valid_experiments else "PARTIAL",
    )
    errors = list(state.get("errors", []))
    if not valid_experiments:
        errors.append("No optimization strategy produced a feasible, validated solver result.")
    return {"optimization_experiments": experiments, "errors": errors}


def _scenario_node(state: InvestigationState) -> dict[str, Any]:
    db = state["db"]
    investigation_id = state["investigation_id"]
    experiments = list(state.get("optimization_experiments", []))
    if not state.get("optimize", False):
        _record_progress(db, investigation_id, "scenario_sensitivity", "SKIPPED")
        return {"optimization_experiments": experiments}
    overrides_payload = state.get("scenario_overrides")
    if overrides_payload is None:
        _record_progress(db, investigation_id, "scenario_sensitivity", "SKIPPED")
        return {"optimization_experiments": experiments}

    baseline_experiment = next(
        (
            item
            for item in experiments
            if item.get("strategy") == "baseline" and item.get("status") == "VALIDATED"
        ),
        None,
    )
    baseline = (
        db.get(OptimizationRun, baseline_experiment["run_id"])
        if baseline_experiment is not None
        else None
    )
    if baseline is None:
        _record_progress(db, investigation_id, "scenario_sensitivity", "SKIPPED")
        return {"optimization_experiments": experiments}

    overrides = ScenarioOverrides.model_validate(overrides_payload)
    scenario_request = ScenarioCreateRequest(
        name=f"Investigation {investigation_id} · explicit assumption sensitivity",
        description=(
            "User-specified hypothetical assumption for sensitivity analysis only; "
            "this does not authorize or execute an operational action."
        ),
        baseline_run_id=baseline.id,
        overrides=overrides,
    )
    scenario, error = _append_tool_execution(
        db,
        investigation_id,
        "create_scenario",
        scenario_request.model_dump(mode="json"),
        lambda: create_scenario(db, scenario_request),
    )
    errors = list(state.get("errors", []))
    if scenario is not None and not error and scenario.scenario_run_id is not None:
        scenario_run = db.get(OptimizationRun, scenario.scenario_run_id)
        if scenario_run is not None:
            comparison, compare_error = _append_tool_execution(
                db,
                investigation_id,
                "compare_scenarios",
                {
                    "baseline_run_id": baseline.id,
                    "scenario_run_id": scenario_run.id,
                },
                lambda: compare_scenarios(baseline, scenario_run),
            )
            experiments.append(
                {
                    "strategy": "user_assumption_sensitivity",
                    "status": (
                        "VALIDATED"
                        if scenario_run.status in {"OPTIMAL", "FEASIBLE"}
                        and scenario_run.validation_report.get("is_valid") is True
                        else "INVALID"
                    ),
                    "scenario_id": scenario.id,
                    "run_id": scenario_run.id,
                    "run_code": scenario_run.run_code,
                    "assumption": overrides.model_dump(),
                    "comparison": comparison,
                    "comparison_error": compare_error,
                    "is_simulated": True,
                }
            )
    else:
        experiments.append(
            {
                "strategy": "user_assumption_sensitivity",
                "status": "FAILED",
                "error": error or "Scenario run was not persisted.",
                "assumption": overrides.model_dump(),
            }
        )
        errors.append("The budget-headroom scenario did not complete.")

    record = db.get(Investigation, investigation_id)
    if record is None:
        raise LookupError("Investigation was not found.")
    record.optimization_experiments = experiments
    db.commit()
    _record_progress(
        db,
        investigation_id,
        "scenario_sensitivity",
        "PARTIAL" if errors != state.get("errors", []) else "COMPLETED",
    )
    return {"optimization_experiments": experiments, "errors": errors}


def _recommendation_node(state: InvestigationState) -> dict[str, Any]:
    db = state["db"]
    investigation_id = state["investigation_id"]
    experiments = state.get("optimization_experiments", [])
    valid = [item for item in experiments if item.get("status") == "VALIDATED"]
    recommendations: list[dict[str, Any]] = []
    if valid:
        baseline = next((item for item in valid if item.get("strategy") == "baseline"), None)
        baseline_service = (
            float(baseline.get("service_level_pct") or 0)
            if baseline
            else min(float(item.get("service_level_pct") or 0) for item in valid)
        )
        alternatives = [
            item
            for item in valid
            if item.get("total_cost") is not None
            and float(item.get("service_level_pct") or 0) >= baseline_service
        ]
        if alternatives:
            selected = min(alternatives, key=lambda item: float(item["total_cost"]))
            recommendations.append(
                {
                    "decision": "Review the lowest-cost validated plan that preserves baseline service.",
                    "basis": "Deterministic comparison of persisted solver outputs; no LLM-generated quantities.",
                    "strategy": selected["strategy"],
                    "run_id": selected.get("run_id"),
                    "run_code": selected.get("run_code"),
                    "expected_impact": {
                        "total_cost": selected.get("total_cost"),
                        "service_level_pct": selected.get("service_level_pct"),
                        "unfulfilled_units": selected.get("unfulfilled_units"),
                    },
                    "approval_required": True,
                    "execution_status": "NOT_EXECUTED",
                }
            )
        else:
            recommendations.append(
                {
                    "decision": "No validated alternative met the baseline service floor.",
                    "basis": "Solver experiments were validated but did not satisfy the comparison condition.",
                    "approval_required": True,
                    "execution_status": "NOT_EXECUTED",
                }
            )
    elif state.get("root_causes"):
        recommendations.append(
            {
                "decision": "Review the evidence-backed root causes before changing operations.",
                "basis": "No feasible, validated optimization experiment is available.",
                "approval_required": True,
                "execution_status": "NOT_EXECUTED",
            }
        )
    record = db.get(Investigation, investigation_id)
    if record is None:
        raise LookupError("Investigation was not found.")
    record.recommended_decisions = recommendations
    record.approval_status = "PENDING_REVIEW" if recommendations else "NOT_REQUIRED"
    deterministic_summary = (
        recommendations[0]["decision"]
        if recommendations
        else "No recommendation could be generated from the available operational evidence."
    )
    summary_input = {
        "domains": state.get("domains", []),
        "root_causes": state.get("root_causes", []),
        "experiments": experiments,
        "recommendations": recommendations,
        "documents": record.retrieved_documents,
        "warnings": record.warnings,
    }
    record.executive_summary = deterministic_summary
    llm_status = "NOT_USED"
    if recommendations or state.get("root_causes"):
        citations = [
            {
                "document_id": doc.get("document_id", ""),
                "filename": doc.get("filename", ""),
                "version": doc.get("version", ""),
                "page_or_section": doc.get("page_or_section", ""),
                "source": doc.get("source", ""),
            }
            for doc in record.retrieved_documents
        ]
        try:
            answer = generate_grounded_answer(
                state["user_request"],
                summary_input,
                citations,
            )
            record.executive_summary = answer
            llm_status = "AVAILABLE"
        except (RuntimeError, ValueError, httpx.HTTPError) as exc:
            llm_status = "UNAVAILABLE"
            record.warnings = [
                *record.warnings,
                f"Local LLM unavailable; retained deterministic recommendation: {exc}",
            ]
            logger.warning("Investigation %s completed without local LLM summary: %s", investigation_id, exc)
    record.llm_status = llm_status
    record.updated_at = datetime.now(timezone.utc)
    db.commit()
    _record_progress(db, investigation_id, "recommendation_for_review", "COMPLETED")
    return {"recommendations": recommendations, "llm_status": llm_status}


def _finalize_node(state: InvestigationState) -> dict[str, Any]:
    db = state["db"]
    record = db.get(Investigation, state["investigation_id"])
    if record is None:
        raise LookupError("Investigation was not found.")
    errors = state.get("errors", [])
    record.status = "PARTIAL" if errors else "COMPLETED"
    record.completed_at = datetime.now(timezone.utc)
    record.updated_at = record.completed_at
    record.warnings = list(dict.fromkeys([*record.warnings, *errors]))
    db.commit()
    return {"final_status": record.status}


def _build_investigation_graph():
    graph = StateGraph(InvestigationState)
    graph.add_node("operations_supervisor", _interpret_node)
    graph.add_node("knowledge_agent", _knowledge_node)
    graph.add_node("demand_and_planning_evidence", _structured_evidence_node)
    graph.add_node("demand_analyst", _analyze_node)
    graph.add_node("scenario_analyst", _scenario_node)
    graph.add_node("planning_agent", _optimization_node)
    graph.add_node("recommendation", _recommendation_node)
    graph.add_node("finalize", _finalize_node)
    graph.add_edge(START, "operations_supervisor")
    graph.add_edge("operations_supervisor", "knowledge_agent")
    graph.add_edge("knowledge_agent", "demand_and_planning_evidence")
    graph.add_edge("demand_and_planning_evidence", "demand_analyst")
    graph.add_edge("demand_analyst", "planning_agent")
    graph.add_edge("planning_agent", "scenario_analyst")
    graph.add_edge("scenario_analyst", "recommendation")
    graph.add_edge("recommendation", "finalize")
    graph.add_edge("finalize", END)
    return graph.compile()


_INVESTIGATION_GRAPH = _build_investigation_graph()


def execute_investigation(
    db: Session,
    investigation_id: int,
    user_request: str,
    horizon_days: int,
    requested_alert_ids: list[int],
) -> Investigation:
    """Run the measured specialist graph and persist partial progress on failures."""
    try:
        _INVESTIGATION_GRAPH.invoke(
            {
                "db": db,
                "investigation_id": investigation_id,
                "user_request": user_request,
                "horizon_days": horizon_days,
                "requested_alert_ids": requested_alert_ids,
                "evidence": {},
                "errors": [],
            },
            config={"recursion_limit": 30},
        )
    except Exception as exc:
        db.rollback()
        record = db.get(Investigation, investigation_id)
        if record is None:
            raise
        record.status = "FAILED" if not record.progress else "PARTIAL"
        record.error_detail = f"{type(exc).__name__}: {exc}"
        record.warnings = [*record.warnings, "Workflow stopped unexpectedly; completed evidence remains available."]
        record.completed_at = datetime.now(timezone.utc)
        db.commit()
        logger.exception("Investigation graph failed for %s", investigation_id)
    record = db.get(Investigation, investigation_id)
    if record is None:
        raise LookupError(f"Investigation {investigation_id} was not found.")
    if record.status in {"PENDING", "RUNNING"}:
        record.status = "PARTIAL"
        record.error_detail = record.error_detail or "Workflow did not reach a terminal state."
        record.completed_at = datetime.now(timezone.utc)
        db.commit()
    return record
