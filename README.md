# KPH OptiMind

KPH OptiMind is a local-first **operations planning and decision-support demo** for simulated pharmaceutical manufacturing and distribution. It brings demand, inventory, procurement, production, and warehouse constraints together into a coordinated plan, then lets users inspect the assumptions and test disruptions.

> **Simulation only:** The project uses synthetic data. It does not connect to KPH systems, real company data, ERP/MES/WMS software, or live operations. It cannot place orders, schedule production, release product, or execute financial transactions.

## Contents

- [What the application does](#what-the-application-does)
- [How the pieces work together](#how-the-pieces-work-together)
- [Technology](#technology)
- [Run with Docker Compose](#run-with-docker-compose)
- [First-time walkthrough](#first-time-walkthrough)
- [Run locally for development](#run-locally-for-development)
- [API overview](#api-overview)
- [Configuration](#configuration)
- [Tests](#tests)
- [Repository layout](#repository-layout)
- [Current limits](#current-limits)
- [Further documentation](#further-documentation)

## What the application does

The web app is organized around these workflows:

| Area | Purpose |
|---|---|
| Overview | Summarizes simulated orders, demand, inventory, capacity, spending, and alerts. |
| Demand | Shows historical demand, a statistical baseline forecast, uncertainty bands, and stockout risk indicators. |
| Procurement | Displays suppliers, material contracts, lead times, prices, and in-transit purchase orders. |
| Production | Shows production lines and product/line capabilities. |
| Inventory | Shows batches, expiry horizons, and warehouse storage utilization. |
| Operational Monitoring | Detects evidence-backed inventory, supplier, production, order, warehouse, budget, and solver risks; supports alert review and status tracking. |
| Optimization | Runs the mathematical planner and displays its status, costs, and recommended procurement/production/allocation plans. |
| Scenarios | Applies a disruption to a saved baseline, runs a separate optimization, and compares cost and service metrics. |
| Copilot | Routes natural-language questions to operational tools and local document retrieval; the local LLM explains tool results. |
| Governance | Submits eligible simulated plans for human review and displays approval decisions, audit events, and agent traces. |

## How the pieces work together

1. **Synthetic data enters the database.** CSV files under `data/synthetic/` are validated and imported into PostgreSQL. Dashboard values are queried from this data rather than hardcoded.
2. **The backend computes operational views.** KPI and demand services summarize the current state. Demand forecasting uses historical data and statistical baselines; it does not use the LLM to invent demand values.
3. **The optimizer builds a plan.** The optimization service translates database records into typed inputs for a separate operations-research engine. The Pyomo model is solved with HiGHS and its result is validated before it is saved. The plan coordinates orders, bills of material, supplier terms, inventory, production capacity, budgets, storage conditions, and expiry constraints.
4. **Scenarios are isolated.** A scenario applies typed overrides—such as a supplier delay, budget cut, material price increase, demand increase, or line outage—to a new run. The saved baseline is not modified.
5. **The copilot uses tools, not LLM arithmetic.** A LangGraph supervisor routes requests to operational, demand, planning, scenario, or knowledge tools. For document questions, local RAG retrieves passages and citations from synthetic SOPs and policies. Ollama is used to explain structured results; if it is unavailable, the API reports that rather than silently switching to a cloud model.
6. **Human review is separate from execution.** Eligible simulated runs can be submitted as approval requests. Approve/reject decisions and audit records are persisted, but neither decision triggers an operational action.
7. **Operational monitoring is deterministic.** A single-process background task evaluates eight documented rules and persists alerts with calculated evidence, affected records, and review history. It never places orders or changes production plans.

### Architecture at a glance

```text
Next.js web app
    │ REST / JSON
    ▼
FastAPI ─── PostgreSQL (operational records, runs, scenarios, approvals, traces)
    ├─────── asyncio monitoring task (scheduled risk scans)
    ├─────── Pyomo + HiGHS (optimization)
    ├─────── ChromaDB + local embeddings (document retrieval)
    └─────── Ollama on the host (local-language responses)

Docker Compose also starts Redis. Monitoring runs in one backend process; it
does not require a distributed worker or use Redis as a job queue.
```

## Technology

- **Frontend:** Next.js App Router, React, TypeScript, Tailwind CSS, TanStack Query, and Recharts.
- **Backend:** Python 3.12, FastAPI, Pydantic, SQLAlchemy, and Alembic.
- **Database:** PostgreSQL 16.
- **Optimization:** Pyomo with HiGHS (`highspy`), plus a deterministic baseline heuristic and solution validation.
- **Copilot and retrieval:** LangGraph, Ollama, ChromaDB, and local sentence-transformer embeddings.
- **Local orchestration:** Docker Compose starts PostgreSQL, Redis, backend, and frontend. Ollama runs on the host when Copilot inference is needed.

## Run with Docker Compose

### Prerequisites

- Docker Desktop running with Docker Compose v2.24 or newer.
- Ports `3000`, `5432`, `6379`, and `8000` available.
- Ollama running on the host if you want LLM-generated Copilot responses. The configured default model is `gemma3:4b`; if it is not installed, run `ollama pull gemma3:4b`.

### Start

In PowerShell, from the repository root:

```powershell
Set-Location C:\Users\asusr\Projects\Optimind
docker compose up --build
```

The first build can take a while while images and Python/Node dependencies are downloaded. The backend container applies Alembic migrations before starting the API.

Open:

- Web app: <http://localhost:3000>
- API health: <http://localhost:8000/health>
- Interactive API documentation: <http://localhost:8000/docs>

Stop the attached stack with **Ctrl+C**, then run:

```powershell
docker compose down
```

This stops and removes the containers but preserves named database volumes. To intentionally erase the Compose database and Redis volumes as well, use `docker compose down -v`; this deletes persisted local data.

Useful troubleshooting commands:

```powershell
docker compose ps
docker compose logs -f backend
docker compose logs -f frontend
```

## First-time walkthrough

1. Open the **Overview** page and choose **Import synthetic data**. This loads the sample operational CSVs into PostgreSQL.
2. Explore Demand, Procurement, Production, and Inventory to see the imported state.
3. Open **Optimization** and run a plan. Inspect its solver status, validation, cost breakdown, and recommended actions.
4. Open **Scenarios** and create a disruption from a feasible baseline to compare a new run with the original.
5. In **Copilot**, index the synthetic SOPs, then ask a question about a policy or request an operational analysis. The first document-indexing run may download the configured embedding model.
6. In **Governance**, eligible simulated recommendations can be submitted for review. Approval decisions are disabled until simulated mode is enabled and a sufficiently long approver token is configured.
7. In **Operational Monitoring**, run a scan or wait for the configured schedule, inspect evidence and affected records, then acknowledge, investigate, resolve, or dismiss alerts.

## Run locally for development

Docker Compose is the recommended full-stack path. To run the application code on the host while keeping PostgreSQL and Redis in containers:

1. Start Docker Desktop, then from the repository root:

   ```powershell
   Set-Location C:\Users\asusr\Projects\Optimind
   if (-not (Test-Path .env)) { Copy-Item .env.example .env }
   docker compose up -d postgres redis
   ```

2. In a backend terminal:

   ```powershell
   Set-Location C:\Users\asusr\Projects\Optimind\backend
   uv sync --dev
   uv run alembic upgrade head
   uv run uvicorn app.main:app --reload
   ```

3. In a separate frontend terminal:

   ```powershell
   Set-Location C:\Users\asusr\Projects\Optimind\frontend
   npm ci
   npm run dev
   ```

   Visit <http://localhost:3000>. The frontend defaults to the API at `http://localhost:8000`.

The backend requires Python 3.12 (the project constraint is `>=3.12,<3.13`). The frontend Docker image uses Node 22.

## API overview

All application endpoints are under `/api/v1` except the health endpoint.

| Endpoint | Purpose |
|---|---|
| `GET /health` | Backend and dependency health. |
| `POST /api/v1/data/import/synthetic` | Import the bundled synthetic datasets. |
| `GET /api/v1/operations/kpis` | Operational KPIs and alerts. |
| `GET /api/v1/operations/demand` | Statistical demand analysis. |
| `GET /api/v1/operations/procurement` | Supplier contracts and in-transit orders. |
| `GET /api/v1/operations/production` | Production lines and capabilities. |
| `GET /api/v1/operations/inventory` | Inventory batches and storage zones. |
| `GET /api/v1/monitoring/status`, `/summary`, `/alerts` | Monitoring worker state, alert counts, and filterable active/history lists. |
| `GET /api/v1/monitoring/alerts/{id}` | Alert evidence, affected records, and lifecycle history. |
| `POST /api/v1/monitoring/run` | Run an immediate deterministic scan. |
| `PATCH /api/v1/monitoring/alerts/{id}/status` | Acknowledge, investigate, resolve, or dismiss an alert. |
| `POST /api/v1/optimization/run` | Run and persist an optimization. |
| `POST /api/v1/scenarios`, `GET /api/v1/scenarios`, `GET /api/v1/scenarios/{id}` | Create, list, and inspect persisted what-if scenarios. |
| `POST /api/v1/investigations`, `GET /api/v1/investigations`, `GET /api/v1/investigations/{id}` | Run, list, and inspect persisted evidence-led investigations. |
| `PATCH /api/v1/investigations/{id}/review` | Approve or reject a recommendation with the configured governance bearer token; review does not execute operations. |
| `/api/v1/knowledge/documents`, `/ingest/synthetic`, `/retrieve`, `/upload` | List documents, index synthetic SOPs, retrieve passages, or upload a supported document. |
| `GET /api/v1/copilot/status`, `POST /api/v1/copilot/chat` | Check local model availability and send a Copilot request. |
| `/api/v1/governance/status`, `/approvals`, `/audit`, `/traces` | Check approval status, request review, decide, and inspect protected records. Approval decisions use `POST /api/v1/governance/approvals/{id}/decision`. |

Use `/docs` for the live OpenAPI schema and request/response definitions.

## Configuration

Docker Compose loads defaults from `.env.example`, then loads the optional root `.env` so your local settings override those defaults. Copy `.env.example` to `.env` when you first set up the project; `.env` is ignored by Git. Put local settings and secrets in `.env`, not in `.env.example`.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection. Compose overrides the host with its PostgreSQL service address. |
| `SIMULATED_MODE` | Must remain `true` for the simulated approval workflow. |
| `OLLAMA_BASE_URL` | Ollama HTTP endpoint. Compose sets this to `http://host.docker.internal:11434` to reach Ollama on Windows. |
| `OLLAMA_MODEL` | Local Ollama model name; defaults to `gemma3:4b`. |
| `OLLAMA_TIMEOUT_SECONDS` | Maximum wait for a local model response; defaults to 60 seconds. Increase this in `.env` for slower hardware or longer answers. |
| `EMBEDDING_MODEL` | Local embedding model for RAG; defaults to `intfloat/multilingual-e5-base`. |
| `CHROMA_PERSIST_DIR` | Persistent local vector-store directory. |
| `GOVERNANCE_APPROVER_TOKEN` | Blank by default, so approval decisions and protected governance reads are disabled. Set a token of at least 32 characters in `.env` to enable them. |
| `GOVERNANCE_APPROVER_ID` | Optional local approver label written to decision records; configure it in `.env`. |
| `MONITORING_ENABLED` | Starts the in-process scheduled risk scanner; defaults to `true`. |
| `MONITORING_INTERVAL_SECONDS` | Delay between scheduled scans; defaults to 300 seconds. |
| `MONITORING_HORIZON_DAYS` | Order horizon used by capacity monitoring; defaults to 7 days. |
| `MONITORING_PLAN_MAX_AGE_HOURS` | Maximum age for solver-plan evidence; defaults to 24 hours. |
| `MONITORING_EXPIRY_WINDOW_DAYS` / `MONITORING_EXPIRY_CRITICAL_DAYS` | Warning and critical expiry windows; defaults to 7 and 2 days. |
| `MONITORING_CAPACITY_WARNING_PCT` / `MONITORING_WAREHOUSE_WARNING_PCT` | Capacity warning limits; both default to 90%. |
| `MONITORING_BUDGET_WARNING_PCT` / `MONITORING_BUDGET_CRITICAL_PCT` | Planned procurement spend thresholds; defaults to 80% and 100%. |

The governance token is a single shared local credential, not production identity management or per-user authorization. Do not expose this demo directly to the public internet.

## Tests

Run the backend suite:

```powershell
Set-Location C:\Users\asusr\Projects\Optimind\backend
uv run pytest tests -q
```

Check and build the frontend:

```powershell
Set-Location C:\Users\asusr\Projects\Optimind\frontend
npm run typecheck
npm run build
```

## Repository layout

```text
backend/
  alembic/                 Database migration history
  app/
    agents/                LangGraph supervisor, tools, Ollama client
    api/                   FastAPI route handlers
    core/                  Settings, database setup, logging
    models/                SQLAlchemy persistence models
    or_engine/             Optimization model, solver, validator, heuristic
    rag/                   Document parsing, chunking, embeddings, retrieval
    schemas/               Pydantic API contracts
    services/              Data, demand, KPI, optimization, scenario, governance, monitoring
  tests/                   Unit, OR, and integration tests
frontend/
  src/app/                 Next.js route pages
  src/components/          Dashboard and workflow UI
  src/lib/api.ts           Typed API client and frontend data contracts
data/
  synthetic/               CSV operational demo datasets
  documents/               Synthetic SOPs and policy documents for RAG
docs/                      Product, architecture, optimization, agent, monitoring, and progress docs
docker-compose.yml         Local PostgreSQL, Redis, backend, and frontend
```

## Current limits

- This is a local demo using synthetic data, not a production pharmaceutical control system.
- Ollama must be running locally for LLM-generated Copilot answers. The backend does not silently fall back to a hosted model.
- The first RAG ingestion may take time because it initializes/downloads a local embedding model.
- Approval decisions are review records only. The configured approver credential is a shared local token; it is not a substitute for production authentication, authorization, or identity management.
- Monitoring runs in a single backend process; this demo does not coordinate scheduled scans across multiple replicas. The monitoring endpoints do not authenticate individual operators.

## Further documentation

- [Understanding KPH OptiMind](docs/UNDERSTANDING_OPTIMIND.md)
- [Product specification](docs/PRODUCT_SPEC.md)
- [System architecture](docs/ARCHITECTURE.md)
- [Optimization model](docs/OPTIMIZATION_MODEL.md)
- [Operational KPI definitions](docs/OPERATIONAL_KPIS.md)
- [Proactive monitoring rules](docs/MONITORING_RULES.md)
- [Agent and RAG design](docs/AGENT_DESIGN.md)
- [Agentic investigation engine](docs/INVESTIGATION_ENGINE.md)
- [Development roadmap](docs/DEVELOPMENT_ROADMAP.md)
- [Implementation progress](docs/PROGRESS.md)

## created by Taha El atoui : taha.elatoui.03@gmail.com
