# KPH OptiMind — Product Specification

> **Simulation Notice**: KPH OptiMind operates exclusively on **simulated synthetic pharmaceutical manufacturing and distribution datasets**. It does not connect to any real KPH internal systems, confidential data, or live ERP/MES/WMS environments. All KPIs, optimization outputs, and financial figures represent synthetic scenario computations, not actual business performance.

---

## 1. Product Vision & Problem Statement

Pharmaceutical manufacturing and distribution enterprises suffer from **siloed decision-making**:
- **Sales & Order Management** accepts customer orders with tight delivery deadlines and priority tiers.
- **Demand Planning** projects short- and medium-term requirements across product families.
- **Procurement** places raw material orders subject to supplier minimum order quantities (MOQs), lead times, prices, and purchasing budgets.
- **Production** schedules batches on constrained manufacturing lines with line-product compatibility, setup costs, and capacity limits.
- **Warehouse & Inventory** manages ambient and cold-chain (`2–8°C`) storage zones, batch expiration dates, and shelf-life compliance.
- **Finance** constrains working capital and purchasing expenditure.

When each department optimizes locally, the enterprise experiences raw material stockouts, expired inventory write-offs, missed customer SLAs, cold-chain bottlenecks, and inflated procurement/overtime costs.

**KPH OptiMind** is an Agentic Operations Research and Decision Intelligence platform that unifies these five operational domains into a **single mathematically coordinated operational plan**, explained and stress-tested by a **local-first multi-agent AI copilot** with **human-in-the-loop governance**.

---

## 2. Intelligence Hierarchy

The platform strictly separates three levels of decision intelligence:

| Level | Question Answered | Primary Engine |
|---|---|---|
| **Descriptive** | *What is happening?* | PostgreSQL operational queries, KPI aggregation, inventory/capacity utilization views |
| **Predictive** | *What is likely to happen?* | Demand Analyst statistical baselines (moving averages, exponential smoothing, volatility bands, stockout risk flags) |
| **Prescriptive** | *What should we do?* | Mathematical MILP Optimization Engine (Pyomo + HiGHS / OR-Tools) — **never** an LLM |

---

## 3. Target User & Core Workflows

**Primary Persona**: Pharmaceutical Operations & Supply Chain Manager.

### Core Capabilities
1. **Operational Visibility**: Monitor customer orders, demand forecasts, inventory batches (including expiry risk), supplier terms, line capacities, and warehouse cold/ambient utilization.
2. **Coordinated Mathematical Optimization**: Configure planning horizon (default 7 days), objective weights, budget limits, and operational constraints; run the MILP solver; inspect solver status (`OPTIMAL`, `FEASIBLE`, `INFEASIBLE`, `UNKNOWN`), cost breakdown, production schedule, procurement plan, and order allocations.
3. **Baseline Comparison**: Compare mathematical optimization outputs against a deterministic FIFO/greedy operational baseline heuristic.
4. **What-If Disruption Simulation**: Test disruptions (supplier delays, price spikes, line outages, budget cuts, demand surges) as isolated scenario snapshots without mutating baseline data.
5. **Document-Grounded AI Copilot**: Ask natural-language operational questions answered via LangGraph orchestration, local RAG citations (SOPs, supplier policies, storage specs), statistical demand checks, and real solver runs.
6. **Human Governance & Auditability**: Review every proposed plan in an Approval Queue; explicitly approve or reject with rationale; inspect full audit logs of inputs, tool calls, solver statuses, and retrieved citations.

---

## 4. Non-Goals & Safety Boundaries

- **Not an autonomous factory controller**: Agents and optimizers cannot issue live purchase orders, alter MES production schedules, release pharmaceutical batches, override QA/QC rules, or execute financial transactions.
- **No silent relaxation of hard constraints**: Safety, storage temperature compatibility, shelf life, BOM integrity, and budget limits are hard constraints. Infeasibilities are surfaced with diagnostic conflict explanations.
- **No silent cloud LLM fallback**: Local Ollama inference is enforced; if unavailable, the system explicitly reports the failure rather than switching silently to external cloud APIs.
- **No fabricated data or hardcoded KPIs**: All dashboard metrics are computed from database state and solver runs.

---

## 5. Primary Demonstration Scenario

1. Manager inspects the Executive Overview (synthetic 7-day operational state).
2. Manager asks the AI Operations Copilot: *"Prepare an optimized seven-day production and procurement plan. Prioritize customer fulfillment while controlling purchasing expenditure."*
3. Knowledge Agent retrieves relevant SOPs, supplier policies, and cold-storage rules with citations.
4. Demand Analyst evaluates order demand and flags stockout risks.
5. Planning Agent invokes the MILP optimizer and returns the coordinated procurement, production, inventory, and allocation plan plus cost breakdown.
6. Manager introduces a disruption: *"Supplier A will deliver raw material two days late."*
7. Scenario Agent clones the baseline into a new scenario, applies the delay override, re-runs the solver, and presents the side-by-side delta (cost, fulfillment rate, production shifts, feasibility).
8. Manager reviews and approves or rejects the recommended decision in the Governance Approval Queue.
