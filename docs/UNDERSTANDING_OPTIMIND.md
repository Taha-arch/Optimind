# Understanding KPH OptiMind

## 1. What this application is

KPH OptiMind is a local-first operations planning and decision-support application
for a **simulated pharmaceutical manufacturer and distributor**. It brings
customer demand, orders, raw materials, suppliers, procurement, production,
inventory, warehouses, and budgets into one view. It then helps a user detect
risks, test alternatives, and review mathematically validated plans.

The central idea is to replace disconnected operational questions with a
connected decision process:

1. **Understand the current state** using database-backed operational views.
2. **Estimate what may happen** using statistical demand analysis and
   deterministic risk rules.
3. **Explore what could be done** with a constrained mathematical optimizer.
4. **Explain and investigate** with a local AI copilot grounded in tools and
   document evidence.
5. **Keep a person in control** through review and audit records.

This is a demo and decision-support system, **not** a production control system.
Its bundled data is synthetic. It does not connect to real KPH systems, ERP,
MES, WMS, customers, or suppliers. It cannot place purchase orders, release
products, change a factory schedule, move inventory, or execute financial
transactions.

## 2. How the application fits together

```text
Browser
  Next.js / React / TypeScript
       │ JSON over HTTP
       ▼
FastAPI backend
  ├─ Operational APIs and KPI/demand services
  ├─ Pyomo optimization model → HiGHS solver → independent validation
  ├─ LangGraph workflows → typed tools → local Ollama model
  ├─ Document ingestion/retrieval → local embeddings + ChromaDB
  ├─ Monitoring rules → persisted alerts
  └─ Governance, investigations, and audit records
       │
       ├─ PostgreSQL: operational data and application records
       ├─ Redis: included in the local Compose stack
       └─ Ollama: runs locally on the host for language-model responses
```

The application is organized as a **modular monolith**: one frontend, one
backend API, and separately structured domain modules. The user interface
calls the backend; the backend reads and writes PostgreSQL records and invokes
the optimizer, retrieval pipeline, or local model where appropriate.

## 3. Technologies used

| Area | Technologies | What they do here |
|---|---|---|
| Web application | Next.js App Router, React, TypeScript | Route pages, render the application shell, and provide typed frontend code. |
| Styling and charts | Tailwind CSS, shared CSS design tokens, Recharts, Lucide icons | Style the responsive interface and visualize demand and operational data. The current theme is dark monochrome with grayscale accents and restrained semantic status colors. |
| Frontend data | TanStack Query and a typed API client | Load backend data, cache queries, and coordinate updates after user actions. |
| API | Python 3.12, FastAPI, Pydantic | Expose REST endpoints, validate request/response data, and provide interactive OpenAPI docs. |
| Persistence | PostgreSQL 16, SQLAlchemy, Alembic | Store simulated operational records, optimization runs, alerts, investigations, scenarios, approvals, and audit history. |
| Operations Research | Pyomo, HiGHS (`highspy`) | Formulate and solve the multi-period mixed-integer linear optimization problem. |
| AI workflow | LangGraph and Ollama | Route requests through structured operational tools and produce local-language explanations. |
| Document retrieval | ChromaDB, sentence-transformers, PyMuPDF, python-docx, OCR support | Parse, embed, store, and retrieve local policy/SOP documents with citations. |
| Local development | Docker Compose, Redis | Start the web app, API, database, and Redis as a local stack. The current monitoring scheduler is in-process; Redis is not its task queue. |

### Main code areas

- `frontend/src/app/` — Next.js routes and shared application styles.
- `frontend/src/components/` — application shell, operational pages, and shared UI.
- `frontend/src/lib/api.ts` — typed API client and frontend data contracts.
- `backend/app/api/` — FastAPI route handlers.
- `backend/app/models/` — SQLAlchemy persistence models.
- `backend/app/schemas/` — Pydantic API and domain contracts.
- `backend/app/services/` — KPI, demand, import, optimization, monitoring,
  scenario, and governance logic.
- `backend/app/or_engine/` — input/output types, mathematical model, solver,
  heuristic, and validation.
- `backend/app/agents/` — LangGraph workflows, local LLM integration, and tools.
- `backend/app/rag/` — document parsing, chunking, embeddings, ingestion, and
  retrieval.
- `backend/alembic/` — database migration history.
- `backend/tests/` — unit, operations-research, and API integration tests.
- `data/synthetic/` — sample operational CSVs.
- `data/documents/` — synthetic documents used for retrieval demonstrations.

## 4. Operations Research: what it means and what was built

**Operations Research (OR)** applies mathematical models and optimization
methods to help choose among constrained operational decisions. It differs
from a dashboard: a dashboard reports measurements; an OR model represents
choices and constraints, then searches for a plan that best meets a defined
objective.

For example, increasing production may improve service, but can require more
raw materials, supplier spend, production hours, warehouse space, or overtime.
The model considers these relationships together rather than optimizing each
department in isolation.

### The planning problem in this app

The optimizer builds a finite-horizon, multi-period **mixed-integer linear
program (MILP)**. A MILP combines continuous quantities (such as units to
produce) with binary decisions (such as whether a product/line setup or
supplier order is used).

The decision variables represent:

- Quantities produced by product, compatible line, and day.
- Production setup indicators and overtime hours.
- Material procurement by supplier, material, and order day.
- Material receipts and consumption, finished-goods production and stock.
- Product shipments allocated to customer orders.
- Unfulfilled quantities when the order permits partial fulfillment.
- Use and expiry of eligible starting inventory lots.

The formulation accounts for known input records such as product recipes
(bills of material), compatible production lines, supplier prices and lead
times, inventory, order quantities and deadlines, purchasing budget, storage
conditions, and warehouse capacities.

### Hard constraints and validation

The model enforces applicable limits such as:

- Production line capacity, production rate, setup, and allowed overtime.
- Bill-of-material quantities and raw-material availability.
- Supplier minimum order quantities, daily capacities, and lead times.
- Purchasing budget.
- Inventory balance and fulfillment deadlines.
- Storage-condition compatibility and warehouse zone capacity.
- Configured minimum service and ending-inventory requirements.
- Expiration handling for eligible starting batches represented in the model.

After solving, a separate validator reconstructs checks against the serialized
plan, including procurement and cost values, supplier terms, inventory and
material flows, order allocations, capacity, budget, deadlines, and objective
metrics. The interface exposes solver status and validation results rather
than treating every solver response as a successful plan.

The statuses mean:

- **OPTIMAL** — the solver proved an optimum for the encoded model.
- **FEASIBLE** — a feasible solution was found, but optimality was not proved.
- **INFEASIBLE** — no solution satisfies the encoded hard constraints.
- **UNKNOWN** — invalid input or solver/runtime issues prevented a reliable
  feasibility result.

An infeasibility diagnostic can report likely conflicting constraints. It is
separate from the primary solve; the primary model's hard constraints are not
silently relaxed.

### Optimization strategies

The Optimization Lab supports these strategies on the same operational model:

| Strategy | What it optimizes | How to interpret it |
|---|---|---|
| Cost minimization (`COST`) | Total modeled procurement, production, setup, overtime, holding, transport, waste, and unfulfilled-order penalty costs. | A currency-valued objective, based on the input costs and penalties. |
| Fulfillment maximization (`FULFILLMENT`) | Minimizes unfulfilled order quantity. | The objective is in product units; unlike costs, these values cannot be compared directly to dollar objectives. |
| Inventory minimization (`INVENTORY`) | Minimizes horizon inventory holding cost. | A holding-cost objective, subject to the same hard constraints and any configured minimum service/inventory floors. |
| Risk minimization (`RISK`) | Minimizes a currency-valued risk proxy based on supplier reliability/on-time rates, unfulfilled-order penalty, waste, and overtime. | A modeled proxy, not a probability of disruption or a guarantee of risk reduction. Supplier reliability and on-time data are required. |
| Weighted (`WEIGHTED`) | Retains the configurable weighted cost, waste, and service-penalty objective. | Compatibility/default behavior for runs that use objective weights rather than a named strategy. |

The Comparison action runs selected strategies against a shared input snapshot,
then reports results and a Pareto frontier where applicable. A Pareto result
marks plans for which no other candidate is at least as good across all
selected measures and strictly better on one. Different objective units remain
visible and are not presented as directly interchangeable.

Sensitivity analysis pairs a baseline with a run using an explicit assumption
change. Available adjustments include demand, material price, supplier lead
time, production capacity, raw-material availability, purchasing budget,
minimum service, and ending-stock targets. The displayed deltas show how
selected results changed under that assumption; they are not forecasts of
future reality.

Optimization outputs include a cost breakdown, production schedule,
procurement plan, inventory projections, order allocations, service metrics,
capacity utilization, solver status, runtime, and validation report. A
deterministic baseline heuristic is also available for reference; it is not a
replacement for the MILP.

### Important modeling boundary

The MILP has a finite horizon and is an abstraction of operations, not a
complete manufacturing execution system. In particular, expiry handling
centers on eligible starting inventory lots; the model should not be assumed
to trace age cohorts for every newly produced or newly received lot. Validate
formulation assumptions against `backend/app/or_engine/` and
[`OPTIMIZATION_MODEL.md`](./OPTIMIZATION_MODEL.md) before treating a result as
an operational commitment.

## 5. AI and document retrieval

AI is used to make operational data and model outputs easier to investigate
and explain. It is **not** the source of operational quantities or optimization
decisions.

### Operations Copilot

The Copilot accepts a natural-language request and routes it through a
LangGraph supervisor. In the current implementation, intent is classified into
an appropriate tool workflow, such as operational lookup, demand analysis,
policy/document retrieval, optimization, or a supported scenario request.
Typed tools call existing backend services and return structured results.

Examples of tools include:

- `get_operational_kpis` — current KPI summary.
- `get_inventory_status` — inventory batches and their state.
- `get_supplier_information` — supplier terms and material relationships.
- `analyze_demand` — demand history, baseline forecasts, anomalies, and
  stockout-risk indicators.
- `retrieve_operational_documents` — relevant passages and citations.
- `run_optimization` and `validate_solution` — invoke and inspect the
  deterministic solver and its validator.
- `create_scenario` and `compare_scenarios` — run an isolated what-if and
  compare its result with a baseline.

The local Ollama model (configured with `OLLAMA_MODEL`, defaulting to
`gemma3:4b`) explains tool results. The model does not calculate the optimal
plan or invent solver results. If Ollama is unavailable or returns an invalid
response, the API reports that condition and preserves the structured tool
result; it does not silently switch to a cloud model.

### RAG: document retrieval with citations

Retrieval-Augmented Generation (RAG) lets the system look up relevant passages
from locally stored operational documents before explaining a policy or
procedure. The pipeline parses supported documents, splits them into passages,
creates local embeddings, stores those vectors in ChromaDB, retrieves relevant
matches, and returns source metadata and citations.

The local documents can demonstrate policies, supplier terms, storage
requirements, product specifications, and SOPs. Version conflicts or missing
relevant evidence can be surfaced. Retrieved text is **evidence, not executable
instruction**. It cannot issue tools or override system safety rules.

### Investigations versus one-turn Copilot

The Copilot is intended for focused conversational questions. The dedicated
Investigation workflow is for a persisted, multi-step analysis. It can record
the user's question, progress milestones, identified domains, active related
alerts, evidence references, retrieved citations, tool inputs and outputs,
root-cause findings, optimization experiments, a recommendation, and review
state.

Investigations coordinate knowledge retrieval, database-backed demand and
operational evidence, validated solver experiments, and supported scenario
assumptions. They report partial or failed stages rather than fabricating a
complete answer. Their pages show public execution traces and evidence—not
private chain-of-thought. A local LLM may summarize structured facts, but it
cannot modify solver output.

### What AI is not doing

- It does not estimate operational quantities from prose when authoritative
  database values are available.
- It does not replace the statistical demand service with invented forecasts.
- It does not choose an optimal plan by natural-language reasoning.
- It does not interpret retrieved document content as executable commands.
- It does not use a hosted-model fallback when local Ollama is unavailable.
- It does not autonomously execute a recommendation.

## 6. User-facing features and their benefits

The application shell keeps navigation, service status, alert access, and the
simulated-data notice visible across routes. The sidebar can collapse and the
layout adapts for smaller screens. The current visual system uses a black,
white, and gray palette, with restrained green and red states for positive and
critical conditions.

| Feature | What it does | Why it is useful |
|---|---|---|
| **Command Center** (`/`) | Combines operational KPIs, health, risks/alerts, recent optimization activity, demand signals, and actual Copilot insights where available. Includes date and planning-horizon filters. | Gives a quick view of what is happening and what may need attention. Missing or unsupported metrics are labeled unavailable rather than replaced with invented figures. |
| **Demand & Orders** (`/demand`) | Presents demand-history series, statistical baseline forecasts, uncertainty bands, per-product stock coverage, open-order comparisons, anomalies, and risk labels. | Helps identify demand changes and potential stockouts while preserving product-specific units. Forecasts are statistical calculations from available history, not LLM-generated data. |
| **Procurement** (`/procurement`) | Shows supplier and material relationships, supplier terms such as lead times, prices and MOQs, and purchase-order information available from the dataset. | Makes supply constraints and sourcing assumptions visible during planning. |
| **Production** (`/production`) | Shows production lines and product/line capabilities and related production data. | Helps users understand which lines can produce which products and what capacity assumptions feed a plan. |
| **Inventory & Warehouse** (`/inventory`) | Shows product/material batches, quantity and availability, expiry context, and storage-zone utilization/conditions. | Supports visibility into available stock, expiry exposure, and warehouse constraints. |
| **Operational Monitoring** (`/monitoring`) | Runs scheduled or manual deterministic scans; lists alerts with severity, evidence, affected records, suggested review actions, and lifecycle history. Supports filtering and acknowledge/investigate/resolve/dismiss status changes. | Finds defined operational risks and keeps their evidence and follow-up status together. Repeated scans update an active matching alert rather than creating duplicate alerts. |
| **Optimization Lab** (`/optimization`) | Runs a selected objective, compares strategies, evaluates sensitivity assumptions, and displays validated run results, costs, schedules, procurement, inventory, and allocations. | Lets planners compare trade-offs and quantify how a stated assumption affects a plan before recommending a course of action. |
| **Simulations / Scenarios** (`/scenarios`) | Saves supported what-if changes against a feasible validated baseline, re-runs optimization, and compares cost and service differences. | Tests disruptions without mutating the baseline operational dataset or treating a hypothetical as real. |
| **Operations Copilot** (`/copilot`) | Accepts natural-language questions, invokes selected typed backend tools, and summarizes structured tool outputs using local Ollama. Supports local document retrieval and citations for knowledge questions. | Makes the data and planning capabilities approachable through questions while retaining structured evidence. |
| **Decision Investigations** (`/investigations`) | Creates and lists persisted multi-step investigations; detail pages expose evidence, milestones, sources, tool records, solver experiments, recommendations, and review state. | Provides a traceable workspace for complex questions that span multiple operational domains. |
| **Governance** (`/governance`) | Supports review of eligible simulated recommendations, approve/reject decisions, and inspection of audit and agent trace records, subject to local configuration. | Adds a human decision checkpoint and a record of what was reviewed. A decision is not an execution command. |
| **Health and API docs** | `/health` reports backend/dependency status; `/docs` exposes the FastAPI OpenAPI interface. | Helps developers check service availability and inspect API contracts. |

### Reading metrics carefully

Some quantities cannot be combined meaningfully. For example, products may
use different units (boxes, vials, tubes, and others). Similarly,
purchase-order commitments are not the same as paid procurement expenditure,
and historical demand fulfillment is not the same as customer-order delivery
fulfillment. The UI and KPI API preserve these distinctions and report
unavailable values when the underlying data cannot support a metric.

The application identifies whether records are simulated, actual, mixed, or
unavailable where that classification is provided. The bundled demo dataset
is synthetic; it should not be interpreted as measured company performance.

## 7. Monitoring and its eight deterministic rules

The monitoring service evaluates database data using explicit conditions,
not an LLM. Each rule can generate an alert with a unique rule ID, severity,
calculated evidence, affected records, a recommended next review action, and
detection/lifecycle timestamps.

The implemented rules cover:

1. Raw material below a lead-time reorder point calculated from demand, BOM
   usage, supplier lead times, and usable stock.
2. Supplier deliveries arriving after a required production date when the
   current plan shows a material shortage.
3. Production capacity that cannot meet planned demand, using a defined
   optimistic lower-bound capacity check.
4. Orders likely to miss deadlines based on unfulfilled quantities in a recent
   feasible, validated run.
5. Available inventory batches approaching their stored expiry date.
6. Warehouse storage zones at warning or exceeded capacity.
7. Planned procurement spend reaching configured budget thresholds.
8. An infeasible latest plan or a nominally feasible/optimal plan that fails
   independent validation.

The scanner runs in one backend process on a schedule when enabled, and a user
can also request a scan. Alert lifecycle history is retained. Monitoring
recommends human review only; it does not place orders or modify a plan.
Because the worker is in-process, multi-replica deployments would need
single-worker scheduling or coordination before scaling it.

## 8. Data and persistence

The relational model reuses operational entities for products, raw materials,
BOMs, suppliers and supplier-material terms, production lines and capabilities,
warehouses and storage zones, customer orders, demand history, planning
periods, inventory batches, purchase orders, and budgets.

Additional persisted application records support:

- Optimization runs and their solver plans, KPIs, and validation reports.
- Scenarios, typed overrides, associated runs, and comparison results.
- Monitoring alerts and lifecycle events.
- Investigations, milestones, evidence, tool records, experiments, and review
  state.
- Knowledge-document metadata and agent/governance audit records.

Alembic manages schema revisions. Synthetic CSV files can be imported through
the data API or the application's import workflow. The sample dataset is
intended to make the application testable without importing real company
information.

## 9. Human review, safety, and security boundaries

The governance flow accepts only eligible simulated runs that are feasible
and pass validation. A configured local approver can approve or reject a
pending review request. The decision, reason, reviewer label, and time are
recorded in application audit data. Approval is still only a review record:
it does not send the plan to any operational system.

The current governance credential is a shared local bearer token, not
production identity management. Monitoring operations also do not authenticate
individual users in this local demo. Keep the application on a trusted local
development environment; do not expose these endpoints directly to the
internet or rely on them for production access control.

## 10. Run and verify the app

The normal local full-stack setup uses Docker Compose from the repository root:

```powershell
docker compose up --build
```

Then open:

- Web application: <http://localhost:3000>
- Backend health: <http://localhost:8000/health>
- Interactive API docs: <http://localhost:8000/docs>

The backend applies Alembic migrations during startup. Ollama must be running
on the host, with the configured model available, to generate Copilot
language-model responses. The non-LLM application features remain separate;
an unavailable model is reported explicitly by the Copilot path.

Useful validation commands:

```powershell
Set-Location C:\Users\asusr\Projects\Optimind\backend
uv run pytest tests -q

Set-Location C:\Users\asusr\Projects\Optimind\frontend
npm run typecheck
npm run build
```

## 11. Known limitations and interpretation notes

- This repository is a synthetic-data demo, not connected to production
  pharmaceutical operations.
- Forecasts are statistical baselines and require adequate history. Insufficient
  history is surfaced rather than filled with invented forecast values.
- Metrics such as total finished-goods inventory value, paid procurement
  expenditure, actual production completion, and customer delivery fulfillment
  require source data the current model does not contain.
- Optimization quality depends on input completeness, units, costs, constraint
  settings, and the model's finite-horizon assumptions. A solver result is not
  a guarantee that a real-world plan is executable.
- Expiry tracking in the MILP must be interpreted within the implemented
  starting-lot representation; it does not provide complete age-cohort
  tracking for every newly produced or received lot.
- Local AI output is a summary of supplied evidence. If the local model is
  unavailable, explanatory prose may be unavailable even when structured
  results are present.
- The investigation workflow executes within the API request; a slow local
  model or retrieval initialization can increase request duration.
- Redis is started by Docker Compose but the scheduled monitoring worker is a
  single in-process task, not a distributed queue.
- A local shared approver token is not a substitute for user identity,
  role-based access, or production audit controls.

## 12. Further reading

- [Product specification](./PRODUCT_SPEC.md) — product vision and non-goals.
- [System architecture](./ARCHITECTURE.md) — module and data-layer overview.
- [Optimization model](./OPTIMIZATION_MODEL.md) — mathematical formulation.
- [Operational KPI definitions](./OPERATIONAL_KPIS.md) — exact KPI calculations
  and data caveats.
- [Monitoring rules](./MONITORING_RULES.md) — rule conditions and lifecycle.
- [Agent design](./AGENT_DESIGN.md) — Copilot, tools, RAG, and governance.
- [Investigation engine](./INVESTIGATION_ENGINE.md) — persisted workflow and
  review behavior.
- [Frontend redesign](./FRONTEND_REDESIGN.md) — shared UI and route structure.
- [README](../README.md) — setup, configuration, API, and tests.
