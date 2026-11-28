"""Deterministic LangGraph supervisor coordinating typed operational tools."""

from __future__ import annotations

import re
from typing import Any, TypedDict

import httpx
from langgraph.graph import END, START, StateGraph
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.ollama import generate_grounded_answer
from app.agents.schemas import (
    AgentCitation,
    AgentIntent,
    AgentRequest,
    AgentResponse,
    ScenarioOverrides,
)
from app.agents.tools import (
    HorizonInput,
    OptimizationInput,
    RetrievalInput,
    compare_scenarios,
    analyze_demand,
    create_scenario,
    explain_decision,
    get_inventory_status,
    get_operational_kpis,
    get_supplier_information,
    retrieve_operational_documents,
    run_optimization,
    validate_solution,
)
from app.core.logging import get_logger
from app.models.governance import AgentTrace
from app.models.master_data import Supplier
from app.models.optimization import OptimizationRun
from app.schemas.optimization import OptimizationRunRequest
from app.schemas.scenario import ScenarioCreateRequest

logger = get_logger("optimind.agents.supervisor")


class WorkflowState(TypedDict, total=False):
    query: str
    db: Session
    intent: AgentIntent
    status: str
    tool_name: str
    tool_result: dict[str, Any]
    citations: list[dict[str, str]]
    warnings: list[str]
    trace: list[str]


def _classify_intent(query: str) -> AgentIntent:
    text = query.lower()
    if any(term in text for term in ("what if", "disruption", "delay", "late", "outage", "increase by", "budget cut")):
        return "scenario"
    if any(term in text for term in ("optimize", "optimization", "production plan", "procurement plan", "schedule")):
        return "planning"
    if any(term in text for term in ("forecast", "demand", "stockout", "anomal")):
        return "demand"
    if any(term in text for term in ("sop", "policy", "temperature", "storage", "fefo", "procedure", "supplier")):
        return "knowledge"
    return "operations"


def _scenario_overrides(query: str, db: Session) -> dict[str, Any]:
    overrides: dict[str, Any] = {}
    delay_match = re.search(
        r"(\d+|one|two|three|four|five|six|seven|eight|nine|ten)"
        r"\s*[- ]?day(?:s)?\s*(?:late|delay|later)",
        query,
        re.IGNORECASE,
    )
    if delay_match:
        delay_value = delay_match.group(1).lower()
        delay_days = (
            int(delay_value)
            if delay_value.isdigit()
            else {
                "one": 1,
                "two": 2,
                "three": 3,
                "four": 4,
                "five": 5,
                "six": 6,
                "seven": 7,
                "eight": 8,
                "nine": 9,
                "ten": 10,
            }[delay_value]
        )
        suppliers = list(db.scalars(select(Supplier).order_by(Supplier.code)).all())
        name_match = re.search(r"supplier\s+([a-z0-9-]+)", query, re.IGNORECASE)
        if name_match:
            requested = name_match.group(1).upper()
            selected = next(
                (
                    supplier
                    for index, supplier in enumerate(suppliers)
                    if supplier.code.upper() == requested
                    or supplier.name.upper().endswith(f" {requested}")
                    or (len(requested) == 1 and chr(ord("A") + index) == requested)
                ),
                None,
            )
            if selected is None:
                raise ValueError(f"Supplier '{name_match.group(1)}' was not found.")
            overrides["supplier_lead_time_delta"] = {
                selected.code: delay_days
            }
        else:
            raise ValueError("Specify which supplier is delayed.")

    percent_match = re.search(r"(\d+(?:\.\d+)?)\s*%", query, re.IGNORECASE)
    if percent_match:
        percentage = float(percent_match.group(1)) / 100
        if "budget" in query.lower():
            overrides["budget_multiplier"] = max(0.01, 1 - percentage)
        elif any(term in query.lower() for term in ("price", "cost")):
            overrides["material_price_multiplier"] = {"ALL": 1 + percentage}
        elif "demand" in query.lower():
            overrides["demand_multiplier"] = 1 + percentage

    if not overrides:
        raise ValueError(
            "Supported scenarios are supplier delays, budget reductions, material price increases, or demand increases."
        )
    return overrides


def _node_for(intent: AgentIntent):
    def execute(state: WorkflowState) -> WorkflowState:
        db = state["db"]
        query = state["query"]
        trace = list(state.get("trace", []))
        warnings: list[str] = []
        citations: list[dict[str, str]] = []
        try:
            if intent == "knowledge":
                result = retrieve_operational_documents(RetrievalInput(query=query))
                citations = [
                    {
                        "document_id": item["document_id"],
                        "filename": item["filename"],
                        "version": item["version"],
                        "page_or_section": item["page_or_section"],
                        "source": item["source"],
                    }
                    for item in result.get("results", [])
                ]
                warnings = result.get("warnings", [])
                tool_name = "retrieve_operational_documents"
            elif intent == "demand":
                result = analyze_demand(db, HorizonInput())
                tool_name = "analyze_demand"
            elif intent == "planning":
                run = run_optimization(db, OptimizationInput())
                result = explain_decision(run)
                result["validation"] = validate_solution(run)
                tool_name = "run_optimization"
            elif intent == "scenario":
                overrides = ScenarioOverrides.model_validate(_scenario_overrides(query, db))
                request = OptimizationInput(request=OptimizationRunRequest())
                baseline = run_optimization(db, request)
                scenario = create_scenario(
                    db,
                    ScenarioCreateRequest(
                        name=f"Copilot scenario: {query[:100]}",
                        description=query,
                        baseline_run_id=baseline.id,
                        overrides=overrides,
                    ),
                )
                scenario_run = db.get(OptimizationRun, scenario.scenario_run_id)
                if scenario_run is None:
                    raise RuntimeError(
                        f"Scenario {scenario.id} completed without a persisted optimization run."
                    )
                result = compare_scenarios(baseline, scenario_run)
                result["scenario_id"] = scenario.id
                result["scenario_run_id"] = scenario_run.id
                result["overrides"] = scenario.overrides
                result["scenario_validation"] = validate_solution(scenario_run)
                warnings.append(
                    "This simulated comparison is saved for review. Approval and execution are not available."
                )
                tool_name = "create_scenario"
            else:
                result = {
                    "kpis": get_operational_kpis(db, HorizonInput()),
                    "inventory": get_inventory_status(db),
                    "suppliers": get_supplier_information(db),
                }
                tool_name = "get_operational_kpis"
            trace.append(f"{intent} specialist executed {tool_name}")
            return {
                "intent": intent,
                "status": "completed",
                "tool_name": tool_name,
                "tool_result": result,
                "citations": citations,
                "warnings": warnings,
                "trace": trace,
            }
        except (RuntimeError, ValueError) as exc:
            logger.warning("Agent tool failed (%s): %s", intent, exc)
            trace.append(f"{intent} specialist failed: {exc}")
            return {
                "intent": intent,
                "status": "tool_error",
                "tool_name": intent,
                "tool_result": {"error": str(exc)},
                "citations": citations,
                "warnings": warnings,
                "trace": trace,
            }

    return execute


def _route(state: WorkflowState) -> AgentIntent:
    return state["intent"]


def _build_workflow():
    builder = StateGraph(WorkflowState)

    def supervisor(state: WorkflowState) -> WorkflowState:
        intent = _classify_intent(state["query"])
        trace = list(state.get("trace", []))
        trace.append(f"supervisor routed request to {intent}")
        return {"intent": intent, "trace": trace}

    builder.add_node("supervisor", supervisor)
    for intent in ("knowledge", "demand", "planning", "scenario", "operations"):
        builder.add_node(intent, _node_for(intent))  # type: ignore[arg-type]
    builder.add_edge(START, "supervisor")
    builder.add_conditional_edges(
        "supervisor",
        _route,
        {intent: intent for intent in ("knowledge", "demand", "planning", "scenario", "operations")},
    )
    for intent in ("knowledge", "demand", "planning", "scenario", "operations"):
        builder.add_edge(intent, END)
    return builder.compile()


_WORKFLOW = _build_workflow()


def run_agent_workflow(db: Session, request: AgentRequest) -> AgentResponse:
    """Execute the selected specialist tool and ask Ollama to explain the structured result."""
    state = _WORKFLOW.invoke(
        {
            "query": request.query,
            "db": db,
            "trace": ["workflow started"],
        }
    )
    citations = [AgentCitation.model_validate(item) for item in state.get("citations", [])]
    status = state.get("status", "tool_error")
    answer = ""
    if status == "completed":
        try:
            answer = generate_grounded_answer(
                request.query,
                state["tool_result"],
                [item.model_dump() for item in citations],
            )
        except (RuntimeError, ValueError, httpx.HTTPError) as exc:
            status = "llm_unavailable"
            answer = (
                "Local Ollama is unavailable or returned an invalid response. "
                "The structured tool result is included; no cloud model was used."
            )
            logger.warning("Local answer generation unavailable: %s", exc)
    else:
        answer = state["tool_result"].get("error", "The requested tool could not complete.")

    response = AgentResponse(
        intent=state["intent"],
        status=status,  # type: ignore[arg-type]
        answer=answer,
        tool_name=state["tool_name"],
        tool_result=state["tool_result"],
        citations=citations,
        warnings=state.get("warnings", []),
        execution_trace=state.get("trace", []),
    )
    trace = AgentTrace(
        user_request=request.query,
        intent=response.intent,
        tool_name=response.tool_name,
        status=response.status,
        answer=response.answer,
        tool_result=response.tool_result,
        citations=[citation.model_dump() for citation in response.citations],
        warnings=response.warnings,
        execution_trace=response.execution_trace,
        is_simulated=True,
    )
    db.add(trace)
    db.commit()
    db.refresh(trace)
    response.trace_id = trace.id
    return response


def get_optimization_run(db: Session, run_id: int) -> OptimizationRun | None:
    """Return a persisted run for explicit validation or explanation tools."""
    return db.scalar(select(OptimizationRun).where(OptimizationRun.id == run_id))
