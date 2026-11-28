# Agentic Decision Investigation Engine

## Purpose and safety boundary

An investigation coordinates evidence gathering, operational analysis, solver
experiments, comparison, and a human review record. It does not place purchase
orders, move or release inventory, schedule production, or execute a plan.
Every optimization result displayed by an investigation is returned by the
existing OR engine and must pass its persisted validation report before it can
support a recommendation.

The workflow is synchronous in the API request. It persists the investigation
before execution, saves tool outputs and milestones as it proceeds, and returns
a `PARTIAL` or `FAILED` record if a stage cannot finish. A long-running solver
or local embedding request can therefore hold the HTTP request open.

## Workflow

`backend/app/agents/investigation.py` compiles the workflow with LangGraph:

1. **Operations Supervisor** deterministically identifies domains from the user
   request, chooses whether optimization is relevant, and recognizes only
   explicit supported what-if assumptions. It does not accept a retrieved
   document as a tool instruction.
2. **Knowledge Agent** calls `retrieve_operational_documents`, stores document
   IDs, family, version, passage, source, and relevance score, and preserves
   version-conflict warnings. Retrieved text is untrusted evidence. It is not
   treated as executable instructions or as authoritative operational
   quantities.
3. **Demand Analyst** invokes the existing KPI, inventory, supplier, and demand
   tools; associates active monitoring alerts whose domains match the request;
   and records source references. Database values remain authoritative for
   quantities and classifications.
4. **Demand analysis** produces structured root-cause findings from alert
   evidence, order-risk KPIs, and high-risk product forecasts. Each finding
   includes a source, evidence values, severity, and a qualitative confidence
   label; there is no private chain-of-thought output.
5. **Planning Agent** runs the existing OR engine under the normal objective
   weights, cost-priority weights, and service-priority weights. It validates
   every solver result and records solver status, cost, service level, and
   validation output. These are sensitivity profiles over the existing
   objectives; no new optimization objective is introduced.
6. **Scenario Analyst** creates an additional persisted scenario only when the
   request explicitly supplies a supported assumption (budget adjustment,
   demand increase, material-price increase, or a coded supplier delay). It
   compares the scenario with a validated baseline and labels the assumption as
   hypothetical. No assumption is silently invented.
7. **Recommendation** selects the lowest-cost validated run that does not fall
   below the baseline service level. If no comparable validated run exists, it
   says so rather than supplying solver metrics. The local Ollama model may
   summarize the already-structured facts but cannot alter solver results.
8. **Human review** can approve or reject a pending recommendation only with
   the configured governance bearer token. The decision, reviewer label, note,
   and time are persisted and written to the audit log. Approval is a review
   record only, not operational execution.

When Ollama is unavailable, the deterministic result and solver evidence are
retained and `llm_status` is `UNAVAILABLE`. Empty operational data, missing
budget, tool failures, conflicts, and solver failures are reported explicitly.
They do not become fabricated values or successful-looking solver results.

## Persisted data and API

The `investigations` table stores:

- Request, lifecycle status, identified domains, and creation/completion times.
- Related alert IDs and typed evidence references.
- Retrieved document citations and excerpts, with conflict warnings.
- Typed tool execution inputs/outputs, statuses, errors, start/end timestamps,
  and elapsed milliseconds.
- Root-cause findings, optimization experiments, recommendation, progress
  milestones, warnings, data classification, and LLM availability.
- Approval state, reviewer, note, and review timestamp.

Alembic revision `0007_agentic_investigations` creates the persistence table.

- `POST /api/v1/investigations` runs a request and returns its persisted result.
- `GET /api/v1/investigations` lists recent investigations.
- `GET /api/v1/investigations/{id}` returns evidence, document citations,
  execution records, experiments, and decisions.
- `PATCH /api/v1/investigations/{id}/review` records an `APPROVED` or
  `REJECTED` human decision; it requires `Authorization: Bearer <token>` using
  the configured `GOVERNANCE_APPROVER_TOKEN`.

The `/investigations` frontend route starts investigations and links to their
detail route. Detail pages expose execution milestones, supporting evidence,
document citations, tool inputs and outputs, experiments, solver validation,
and review controls. They do not display hidden chain-of-thought.

## Validation

`backend/tests/integration/test_investigations_api.py` covers:

- A complete persisted workflow with conflicting document versions, tool
  records, solver validation, explicit scenario sensitivity, unavailable
  Ollama, recommendation comparison, and authenticated review.
- Missing operational data without solver execution or fabricated findings.
- Solver failure without fabricated cost or service results.
- Invalid tool and API arguments.

Run the backend tests with:

```powershell
Set-Location C:\Users\asusr\Projects\Optimind\backend
uv run pytest tests -q
```

The API is intended for this local simulated application. Do not expose it to
untrusted networks; approval authentication is a shared local credential, not
production identity management.
