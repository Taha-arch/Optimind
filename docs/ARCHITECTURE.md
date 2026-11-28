# KPH OptiMind — System Architecture

## 1. Architectural Pattern: Modular Monolith

KPH OptiMind is structured as a clean **modular monolith** with strict layer boundaries, designed for clarity, testability, and local-first deployment via Docker Compose.

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         Frontend (Next.js + TS)                         │
│  Executive Overview │ Demand │ Procurement │ Production │ Inventory     │
│  Optimization Workspace │ Scenario Simulator │ AI Copilot │ Governance  │
└───────────────────────────────────┬─────────────────────────────────────┘
                                    │ REST / JSON (React Query)
┌───────────────────────────────────▼─────────────────────────────────────┐
│                        FastAPI Backend (Python 3.12)                    │
│  ┌───────────────────────────────────────────────────────────────────┐  │
│  │ API Controllers (health, data, ops, opt, scenarios, rag, copilot) │  │
│  └──────┬───────────────────┬──────────────────┬─────────────────┬───┘  │
│         │                   │                  │                 │      │
│  ┌──────▼──────┐   ┌────────▼────────┐  ┌──────▼──────┐   ┌──────▼───┐  │
│  │ Business &  │   │  OR Engine      │  │ Agentic     │   │ Local    │  │
│  │ Governance  │   │  (Pure Python)  │  │ System      │   │ RAG      │  │
│  │ Services    │   │  Pyomo + HiGHS  │  │ (LangGraph  │   │ ChromaDB │  │
│  │             │   │  + Baseline     │  │  + Ollama)  │   │ + E5     │  │
│  └──────┬──────┘   └─────────────────┘  └──────┬──────┘   └──────┬───┘  │
│         │                                      │                 │      │
└─────────┼──────────────────────────────────────┼─────────────────┼──────┘
          │                                      │                 │
┌─────────▼──────────┐                  ┌────────▼────────┐  ┌─────▼─────┐
│   PostgreSQL 16    │                  │  Ollama (Local) │  │ ChromaDB  │
│  (Operational, OR, │                  │  Local LLM      │  │ + PyMuPDF │
│   Scenarios, Audit)│                  │  (No cloud fb)  │  │ + OCR     │
└────────────────────┘                  └─────────────────┘  └───────────┘
          ▲
┌─────────┴──────────┐
│  Redis + Worker    │ (Async optimization & document ingestion jobs)
└────────────────────┘
```

---

## 2. Logical Layers & Responsibilities

### A. Data Integration Layer (`backend/app/services/data_import.py`)
- Imports synthetic CSV datasets into PostgreSQL.
- Validates column schemas, units of measure, positive bounds, date ordering, and referential integrity (e.g., BOM references valid Products & RawMaterials; SupplierMaterials link valid Suppliers & RawMaterials).
- Records provenance metadata (`is_simulated=True`, `data_source`, `imported_at`, `batch_checksum`).

### B. Business Modeling Layer (`backend/app/models/`)
Core relational entities:
- **Master Data**: `Product`, `RawMaterial`, `BOMItem`, `Supplier`, `SupplierMaterial`, `ProductionLine`, `LineCapability`, `Warehouse`, `StorageZone`.
- **Operational State**: `PlanningPeriod`, `InventoryBatch` (material or product, lot number, expiration date, storage condition, warehouse/zone), `CustomerOrder`, `PurchaseOrder`, `DemandHistory`.
- **Optimization & Scenarios**: `OptimizationRun`, `OptimizationAllocation`, `Scenario`, `ScenarioOverride`.
- **Knowledge & Governance**: `DocumentRecord`, `ApprovalRequest`, `AuditLog`, `AgentTrace`.

### C. Operations Research Layer (`backend/app/or_engine/`)
- **Strictly decoupled** from FastAPI, SQLAlchemy, and AI/LangGraph.
- Operates on pure Pydantic input/output contracts (`OptimizationProblemInput`, `OptimizationSolutionOutput`).
- Implements:
  1. Parameter & structural validation before solve.
  2. Multi-period MILP model using Pyomo + HiGHS (`highspy` / `appsi_highs`), with OR-Tools support.
  3. Deterministic baseline heuristic (`heuristic.py`) for benchmarking.
  4. Post-solve mathematical verification (`validator.py`) checking every balance, capacity, budget, MOQ, expiry, and storage condition constraint.
  5. Infeasibility diagnostics: identifies conflicting constraint groups without relaxing the primary solve.

### D. Knowledge Layer (`backend/app/rag/`)
- Supports PDF (PyMuPDF + optional OCR fallback), TXT, DOCX, and CSV ingestion.
- Preserves metadata: `document_id`, `filename`, `doc_type`, `domain`, `version`, `upload_date`, `source`, `access_level`.
- Embeds chunks locally using `intfloat/multilingual-e5-base` (`passage:` / `query:` prefixes) into ChromaDB.
- Enforces relevance thresholds, metadata filtering, conflicting document-version detection, and citation extraction.

### E. Agentic Intelligence Layer (`backend/app/agents/`)
- LangGraph `StateGraph` supervisor pattern coordinating 4 specialist nodes/tools:
  - **Knowledge Agent**: RAG search + citation & contradiction reporting.
  - **Demand Analyst**: Statistical demand history analysis, simple forecasting, stockout risk identification.
  - **Planning Agent**: Translates validated parameters into `OptimizationProblemInput`, runs OR engine, verifies solution.
  - **Scenario Agent**: Creates isolated scenario overrides, triggers re-optimization, compares deltas vs baseline.
- Backed by local **Ollama** via structured outputs and explicit typed tool calls.

### F. Decision Governance Layer (`backend/app/services/governance_service.py`)
- All optimization plans and scenario recommendations enter an approval queue (`PENDING` -> `APPROVED` | `REJECTED`).
- Comprehensive `AuditLog` capturing user request, agent trace, tool calls, optimization input hash, solver status, retrieved document IDs, and human approval decision.
- Guards prevent automated external execution and enforce separation between `is_simulated=True` data and any future production flag.

### G. Background Processing (`backend/app/tasks/`)
- Redis + lightweight Celery/RQ-style worker (or Redis-backed async job queue) for long-running optimization runs and document embedding ingestion, with synchronous API fallback for immediate small-scale execution and tests.

---

## 3. Technology Stack & Environment Notes

| Layer | Technology | Notes |
|---|---|---|
| Frontend | Next.js (App Router), TypeScript, Tailwind CSS, shadcn/ui patterns, Recharts, TanStack React Query | Port `3000` |
| Backend | Python 3.12 (`uv`), FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic | Port `8000` |
| Database | PostgreSQL 16 | Port `5432` |
| Cache / Jobs | Redis 7 | Port `6379` |
| OR Engine | Pyomo, `highspy` (HiGHS), Google OR-Tools, Pandas | Pure Python module |
| Vector DB & RAG | ChromaDB (local persistent), `sentence-transformers` (`intfloat/multilingual-e5-base`), PyMuPDF (`fitz`), `python-docx` | Local-first |
| Agents & LLM | LangGraph, LangChain-Ollama / Ollama HTTP API | Local Ollama (`11434`) |

### Observed Host Environment (Stage 0 Inspection)
- Workspace `c:\Users\asusr\Projects\Optimind` was initially empty (no pre-existing code or git repo).
- Installed on host: Node.js `v26.13.0`, npm `11.20.0`, Git `2.56.0`, `uv 0.13.10`, Docker CLI `29.9.2` + `docker-compose.exe`, Ollama CLI `0.40.18`.
- **Technical Risk Identified**: No pre-installed active Python binary on `PATH` (only WindowsApps stubs and source folder `C:\Python-3.13.18`). **Mitigation**: Use `uv python install 3.12` and `uv venv` in Stage 1 to provision a reproducible isolated Python 3.12 environment.
- **Technical Risk Identified**: Docker Desktop engine pipe and Ollama service were not reachable inside the sandbox during initial check. **Mitigation**: All core logic (OR engine, RAG, agents, API, frontend) will support clean configuration via `.env` and deterministic unit/integration test harnesses, while Docker Compose brings up the full stack (`postgres`, `redis`, `backend`, `frontend`) cleanly when Docker Desktop is running, and Ollama connectivity is verified explicitly with graceful `LLM_UNAVAILABLE` error reporting when offline.
