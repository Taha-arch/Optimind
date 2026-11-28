# KPH OptiMind — AI Agent & RAG System Design

## 1. Multi-Agent Architecture (LangGraph Supervisor)

KPH OptiMind uses a **Supervisor-coordinated deterministic/structured LangGraph workflow** (`backend/app/agents/`). Specialist agents do **not** engage in open-ended agent-to-agent chatter; the supervisor routes requests deterministically or via structured tool selection, tracks execution state, and synthesizes a source-grounded final response.

```
                   ┌──────────────────────────┐
User Query ───────▶│  Operations Supervisor   │
                   │  (Intent & Plan Router)  │
                   └─────┬──────┬──────┬──────┘
                         │      │      │
          ┌──────────────▼─┐  ┌─▼──────┴────────┐  ┌──────────────────┐
          │ Knowledge Agent│  │ Demand Analyst  │  │  Planning Agent  │
          │ (RAG + SOPs)   │  │ (Stats + Risk)  │  │  (OR Engine)     │
          └────────────────┘  └─────────────────┘  └────────┬─────────┘
                                                            │
                                                   ┌────────▼─────────┐
                                                   │  Scenario Agent  │
                                                   │  (What-If Diff)  │
                                                   └──────────────────┘
```

### Agent Responsibilities
1. **Operations Supervisor (`supervisor.py`)**:
   - Classifies request intent (KPI lookup, policy/SOP question, demand/stockout analysis, optimization plan, what-if disruption, or multi-step composite like the Demo Scenario).
   - Verifies required parameters; asks clarifying questions if critical inputs are missing.
   - Executes specialist steps in deterministic sequence (e.g., Knowledge -> Demand -> Planning -> Governance Proposal).
   - Consolidates tool outputs, citations, solver metrics, and approval status into a structured response.
2. **Knowledge Agent (`knowledge_agent.py`)**:
   - Queries ChromaDB via `retrieve_operational_documents()`.
   - Retrieves SOPs, supplier policies, product specs, and cold-chain storage rules.
   - Attaches document ID, filename, version, section/page, and relevance score to every claim.
   - Explicitly flags missing documents or **conflicting document versions**.
   - Treats retrieved text strictly as untrusted data (never executable instructions).
3. **Demand Analyst (`demand_agent.py`)**:
   - Calls `analyze_demand()` on PostgreSQL `DemandHistory` and `CustomerOrder`.
   - Computes statistical baselines (rolling mean, standard deviation, exponential smoothing, trend) and flags anomalies and potential stockout periods.
   - Never fabricates historical points when data is insufficient.
4. **Planning Agent (`planning_agent.py`)**:
   - Converts validated operational records + constraints into `OptimizationProblemInput`.
   - Calls `run_optimization()` and `validate_solution()`.
   - Returns solver status, procurement/production/allocation plan, cost breakdown, and binding constraints.
   - **Never** computes optimal quantities via LLM reasoning.
5. **Scenario Agent**:
   - Interprets disruption parameters (e.g., supplier delay +2 days, price +15%, line outage, budget -20%, demand +25%).
   - Creates a persisted comparison from a validated baseline run using typed scenario overrides.
   - Returns cost and service-level deltas, with a durable link to both optimization runs; no operational action is approved or executed by the agent.

---

## 2. Typed Tool Contracts (`backend/app/agents/tools.py`)

Tools use typed Python interfaces and Pydantic request contracts where parameters are needed. Copilot responses include a persisted `AgentTrace` ID; full traces are restricted to a configured approver credential.

| Tool Name | Purpose | Backing Layer |
|---|---|---|
| `get_operational_kpis()` | Snapshot of orders, inventory, shortages, utilization, spend | `kpi_service` |
| `get_inventory_status()` | Batch levels, expiry horizon, ambient/cold utilization | `operations` DB |
| `get_supplier_information()` | Suppliers, prices, MOQs, lead times, availability | `operations` DB |
| `retrieve_operational_documents()` | Semantic + metadata-filtered RAG search with citations | `rag.retriever` |
| `analyze_demand()` | Historical demand stats, simple forecast, stockout alerts | `demand_service` |
| `run_optimization()` | Executes MILP solver with validated config | `optimization_service` |
| `validate_solution()` | Verifies mathematical constraint satisfaction of a run | `or_engine.validator` |
| `create_scenario()` | Applies typed overrides to a new run linked to a persisted scenario and baseline | `scenario_service` |
| `compare_scenarios()` | Computes and persists cost and service-level deltas | `scenario_service` |
| `explain_decision()` | Formats solver trade-offs & binding constraints for Ollama explanation | `optimization_service` + `llm` |
| `request_human_approval()` | Persists a pending request for a validated simulated recommendation; performs no decision or operational execution | `governance_service` |

---

## 3. Human Review & Governance

- Approval requests are restricted to feasible, validated simulated optimization runs. A configured approver can explicitly approve or reject a pending request; all transitions create audit events.
- Decisions and protected approval/audit/trace reads require a Bearer token of at least 32 characters, compared in constant time. The configured token maps to one local approver ID; this is a single shared local credential, not production identity or per-user authorization.
- The governance UI keeps the entered token in component memory and submits it only as an Authorization header. Approval is review-only: it does not place orders, schedule production, or otherwise execute recommendations.

---

## 4. Local-First LLM & RAG Safety Rules

- **Local LLM**: Uses Ollama (`OLLAMA_BASE_URL`, default `http://localhost:11434`, `OLLAMA_MODEL`, default `gemma3:4b`).
- **Copilot API**: `GET /api/v1/copilot/status` checks Ollama and the configured model; `POST /api/v1/copilot/chat` routes the request through LangGraph.
- **No Cloud Fallback**: If Ollama is unreachable or model is missing, the response uses `status="llm_unavailable"` and preserves structured tool results rather than falling back to external APIs.
- **RAG Pipeline**:
  - Parsers: PyMuPDF (`fitz`) for PDF (with OCR fallback flag when page text is empty), `python-docx` for DOCX, UTF-8 reader for TXT/CSV.
  - Embeddings: Local `intfloat/multilingual-e5-base` via `sentence-transformers`.
  - Vector Store: Local persistent ChromaDB with metadata filters (`domain`, `doc_type`, `version`, `access_level`).
  - Safety: Minimum relevance threshold (`RAG_SCORE_THRESHOLD`), version conflict warnings when multiple versions match, and mandatory citation attachment.

## 5. Persisted Decision Investigations

The request/response Copilot flow remains available for single-turn questions.
For multi-step operational analysis, use the persisted LangGraph workflow
documented in [`INVESTIGATION_ENGINE.md`](INVESTIGATION_ENGINE.md). It stores
public progress milestones and typed tool records, coordinates knowledge,
demand, planning, and scenario responsibilities, validates OR results, and
holds recommendations for authenticated human review. Retrieved passages are
untrusted evidence; only database and validated solver outputs supply
operational quantities.
