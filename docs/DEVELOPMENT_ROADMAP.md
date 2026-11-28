# KPH OptiMind — Development Roadmap

Development proceeds strictly sequentially through **12 stages (Stage 0 – Stage 11)**. A stage is complete only when its completion gate and tests pass.

---

## Stage Overview & Gates

| Stage | Name | Key Deliverables | Completion Gate |
|---|---|---|---|
| **0** | Repository Inspection & Planning | `PRODUCT_SPEC.md`, `ARCHITECTURE.md`, `DEVELOPMENT_ROADMAP.md`, `OPTIMIZATION_MODEL.md`, `AGENT_DESIGN.md`, `PROGRESS.md` | Architecture and implementation plan internally consistent |
| **1** | Project Foundation | Python 3.12 (`uv`), FastAPI skeleton, Next.js + TS + Tailwind skeleton, Docker Compose (Postgres, Redis, Backend, Frontend), Alembic, `.env.example`, `/health` | Frontend, backend, and DB configuration initialized and verified |
| **2** | Data Modeling & Synthetic Dataset | SQLAlchemy models, Alembic migration, Pydantic schemas, CSV validator/importer, synthetic pharmaceutical dataset (10+ products, 15+ materials, 5+ suppliers, 3+ lines, 2+ warehouses, 30+ orders, 7+ periods) | All relational & data validation tests pass |
| **3** | Core Operations Research Engine | Pure `or_engine` module: input schema, MILP (Pyomo + HiGHS), incremental constraints (Stage A: prod/procure/BOM/budget -> Stage B: warehouse/cold-chain/expiry/deadlines), solution validator, infeasibility diagnostics, unit tests | Small deterministic dataset matches manual calculation; infeasible cases diagnosed accurately |
| **4** | Optimization Integration | FastAPI optimization endpoints, DB persistence (`OptimizationRun`), KPI service, deterministic FIFO/greedy baseline heuristic comparison | API triggers solve, persists run, returns KPIs and baseline delta |
| **5** | Local RAG System — Complete | Multi-format ingestion (PDF/DOCX/TXT/CSV), OCR fallback hook, metadata chunking, `multilingual-e5-base` embeddings, ChromaDB store, semantic search + metadata filter + version conflict detection + citations, synthetic SOPs | Passed: traceable cited passages and version-conflict tests |
| **6** | AI Agent System — Complete | Ollama integration + availability check, LangGraph supervisor + Knowledge/Demand/Planning/Scenario nodes, typed tools, execution trace, explicit failure on Ollama offline | Passed: live grounded copilot request through local `gemma3:4b`; backend tests cover tool and scenario routing errors |
| **7** | Scenario Simulation — Complete | Persisted scenarios, validated assumption overrides, re-optimization, side-by-side comparison, and scenario history APIs | Passed: real synthetic-data baseline/re-optimization flow preserves the baseline; failed runs are surfaced |
| **8** | Frontend Implementation — Complete | API-backed overview, demand, procurement, production, inventory, optimization, scenarios, copilot, and governance views with Recharts | Passed: browser validation of live dashboards, optimization, scenarios, and local RAG chat; typecheck/build pass |
| **9** | Governance & Security — Complete | Persisted agent traces, approval workflow (`PENDING`/`APPROVED`/`REJECTED`), protected audit/trace reads, constant-time approver-token validation, simulated-mode enforcement, review-only frontend | Passed: governance and agent tests included in full backend suite (`31 passed`); Alembic head `0005_governance`; frontend typecheck passes; no operational execution endpoint |
| **10** | Integration & Testing | Comprehensive unit, OR, RAG, agent, API, frontend, and E2E tests covering all 10 mandated failure/edge scenarios | All critical test suites pass |
| **11** | Demonstration & Deployment | Reproducible Docker Compose setup, demo script/data, `README.md`, `DEMO_GUIDE.md`, `INSTALLATION.md`, `API.md`, `TESTING.md` | New developer can run the full MVP from `README.md` |

---

## Technical Risks & Mitigations

1. **Cold-start ML/Embedding Download Size (`multilingual-e5-base`)**:
   - *Risk*: Downloading HuggingFace weights (~1.1 GB) may take time or fail offline.
   - *Mitigation*: Cache model locally in `HF_HOME` / Docker volume, allow configurable model name via `EMBEDDING_MODEL`, and provide an explicit diagnostic error if weights are unreachable, while using an explicit test embedding fixture in fast offline unit tests.
2. **Infeasibility Debugging in MILP**:
   - *Risk*: Commercial solvers have built-in IIS; open-source HiGHS requires structured diagnostics.
   - *Mitigation*: Implement an explicit pre-solve feasibility check (e.g., total budget vs minimum required raw materials, total line hours vs required order hours, lead time vs earliest deadline) AND an auxiliary elastic-slack diagnostic pass (strictly separate from the primary hard-constrained solve!) to pinpoint exact conflicting constraints.
3. **Local Ollama Model Availability**:
   - *Risk*: User machine may not have Ollama running or a tool-capable model pulled.
   - *Mitigation*: Implement `GET /api/copilot/status` checking Ollama `/api/tags`; surface actionable setup instructions (`ollama pull qwen2.5:7b` or configured `OLLAMA_MODEL`) and never silently fall back to cloud APIs.
4. **Windows / Docker Line Endings & Permissions**:
   - *Risk*: Volume mounts and CRLF scripts on Windows.
   - *Mitigation*: Configure `.gitattributes`, clean Dockerfiles, and support running backend/frontend both natively on Windows and via Docker Compose.
