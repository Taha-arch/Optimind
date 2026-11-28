"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  CheckCircle2,
  CircleAlert,
  Clock3,
  FileSearch,
  GitCompare,
  Play,
  ShieldCheck,
  Wrench,
} from "lucide-react";
import { EmptyState, ErrorMessage, LoadingState, Panel, StatusBadge } from "@/components/ui";
import {
  createInvestigation,
  fetchInvestigation,
  fetchInvestigations,
  Investigation,
  reviewInvestigation,
} from "@/lib/api";

const exampleQuestion =
  "Why are we at risk of missing customer deliveries next week, and what is the cheapest recovery strategy?";

function dateLabel(value: string | null): string {
  if (!value) return "In progress";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString();
}

function pretty(value: unknown): string {
  return JSON.stringify(value, null, 2);
}

function tone(status: string): "positive" | "warning" | "critical" | "neutral" {
  if (["COMPLETED", "APPROVED", "VALIDATED"].includes(status)) return "positive";
  if (["PARTIAL", "PENDING_REVIEW", "RUNNING"].includes(status)) return "warning";
  if (["FAILED", "REJECTED", "INVALID"].includes(status)) return "critical";
  return "neutral";
}

function InvestigationListItem({ item }: { item: Investigation }) {
  return (
    <Link className="investigation-list-item" href={`/investigations/${item.id}`}>
      <div className="investigation-list-top">
        <strong>Investigation #{item.id}</strong>
        <StatusBadge tone={tone(item.status)}>{item.status}</StatusBadge>
      </div>
      <p>{item.user_request}</p>
      <div className="investigation-meta">
        <span>{item.identified_domains.join(" · ") || "Domains pending"}</span>
        <span>{dateLabel(item.created_at)}</span>
      </div>
    </Link>
  );
}

export function InvestigationPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [question, setQuestion] = useState(exampleQuestion);
  const [horizon, setHorizon] = useState(7);
  const investigations = useQuery({
    queryKey: ["investigations"],
    queryFn: fetchInvestigations,
  });
  const createMutation = useMutation({
    mutationFn: createInvestigation,
    onSuccess: async (created) => {
      await queryClient.invalidateQueries({ queryKey: ["investigations"] });
      router.push(`/investigations/${created.id}`);
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    createMutation.mutate({
      user_request: question.trim(),
      horizon_days: horizon,
    });
  }

  return (
    <div className="page-stack">
      <div className="page-heading">
        <div>
          <h1>Decision investigations</h1>
          <p>Coordinate operational evidence, documents, solver experiments, and human review.</p>
        </div>
      </div>
      <ErrorMessage error={createMutation.error || investigations.error} />
      <div className="investigation-overview-grid">
        <Panel
          title="Start an investigation"
          description="The workflow records tool outputs and solver validation; the local model cannot invent plan quantities."
        >
          <form className="investigation-form" onSubmit={submit}>
            <label className="filter-control">
              <span>Operational question</span>
              <textarea
                className="form-control investigation-question"
                minLength={8}
                maxLength={4000}
                required
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
              />
            </label>
            <label className="filter-control investigation-horizon">
              <span>Planning horizon</span>
              <select
                className="form-control"
                value={horizon}
                onChange={(event) => setHorizon(Number(event.target.value))}
              >
                {[7, 14, 30].map((days) => (
                  <option value={days} key={days}>{days} days</option>
                ))}
              </select>
            </label>
            <div className="investigation-form-footer">
              <span className="monitoring-muted">Simulated runs only · no operational actions are executed</span>
              <button
                type="submit"
                className="button-primary"
                disabled={createMutation.isPending || question.trim().length < 8}
              >
                <Play size={14} aria-hidden="true" />
                {createMutation.isPending ? "Investigating…" : "Investigate"}
              </button>
            </div>
          </form>
        </Panel>
        <Panel
          title="Investigation workflow"
          description="Traceable specialist stages, not private chain-of-thought."
        >
          <ol className="investigation-workflow-steps">
            {[
              "Supervisor identifies domains and required tools",
              "Knowledge agent retrieves cited documents and version conflicts",
              "Demand analyst gathers KPIs, orders, stock, suppliers, and alerts",
              "Planning agent runs OR experiments and validates solver output",
              "Recommendation is compared and held for human review",
            ].map((step) => <li key={step}>{step}</li>)}
          </ol>
        </Panel>
      </div>
      <Panel title="Recent investigations" description="Persisted requests and their workflow status.">
        {investigations.isLoading ? (
          <LoadingState label="Loading investigation history" />
        ) : investigations.data?.length ? (
          <div className="investigation-list">
            {investigations.data.map((item) => <InvestigationListItem key={item.id} item={item} />)}
          </div>
        ) : (
          <EmptyState
            title="No investigations yet"
            description="Start with the example question or investigate a current operational risk."
          />
        )}
      </Panel>
    </div>
  );
}

function KeyValueList({ value }: { value: Record<string, unknown> }) {
  const rows = Object.entries(value);
  if (!rows.length) return <p className="monitoring-muted">No structured evidence available.</p>;
  return (
    <dl className="monitoring-evidence-grid">
      {rows.map(([key, item]) => (
        <div key={key}>
          <dt>{key.replaceAll("_", " ")}</dt>
          <dd>{typeof item === "object" ? pretty(item) : String(item ?? "Not available")}</dd>
        </div>
      ))}
    </dl>
  );
}

function InvestigationDetailView({ investigation }: { investigation: Investigation }) {
  const queryClient = useQueryClient();
  const [reviewNote, setReviewNote] = useState("");
  const [approverToken, setApproverToken] = useState("");
  const review = useMutation({
    mutationFn: (approval_status: "APPROVED" | "REJECTED") =>
      reviewInvestigation({
        id: investigation.id,
        approval_status,
        note: reviewNote.trim(),
        token: approverToken,
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["investigation", investigation.id] });
      await queryClient.invalidateQueries({ queryKey: ["investigations"] });
    },
  });

  return (
    <div className="page-stack">
      <div className="page-heading">
        <div>
          <Link className="text-link investigation-back" href="/investigations">
            <ArrowLeft size={14} /> Investigations
          </Link>
          <h1>Investigation #{investigation.id}</h1>
          <p>{dateLabel(investigation.created_at)} · Evidence classification: {investigation.data_classification}</p>
        </div>
        <StatusBadge tone={tone(investigation.status)}>{investigation.status}</StatusBadge>
      </div>
      <ErrorMessage error={review.error} />
      {investigation.error_detail && <div role="alert" className="app-alert app-alert-critical">{investigation.error_detail}</div>}
      {investigation.warnings.length > 0 && (
        <Panel title="Warnings and uncertainty">
          <ul className="investigation-warning-list">
            {investigation.warnings.map((warning, index) => <li key={`${warning}-${index}`}>{warning}</li>)}
          </ul>
        </Panel>
      )}
      <Panel title="User question" description={`Domains: ${investigation.identified_domains.join(", ") || "not identified"}`}>
        <p className="investigation-request">{investigation.user_request}</p>
        <p className="investigation-summary">{investigation.executive_summary}</p>
        <div className="investigation-meta">
          <span>Local LLM: {investigation.llm_status.toLowerCase()}</span>
          <span>Review: {investigation.approval_status.replaceAll("_", " ").toLowerCase()}</span>
          {investigation.completed_at && <span>Completed: {dateLabel(investigation.completed_at)}</span>}
        </div>
      </Panel>
      <div className="investigation-detail-grid">
        <Panel title="Execution progress" description="Public workflow milestones and completion states.">
          <ol className="investigation-progress-list">
            {investigation.progress.map((entry, index) => (
              <li key={`${entry.step}-${index}`}>
                <span className={`investigation-progress-icon is-${entry.status.toLowerCase()}`}>
                  {entry.status === "COMPLETED" ? <CheckCircle2 size={15} /> : entry.status === "PARTIAL" ? <CircleAlert size={15} /> : <Clock3 size={15} />}
                </span>
                <div>
                  <strong>{entry.step.replaceAll("_", " ")}</strong>
                  <span>{entry.status}{entry.detail ? ` · ${entry.detail}` : ""}</span>
                </div>
                <time>{dateLabel(entry.timestamp)}</time>
              </li>
            ))}
          </ol>
        </Panel>
        <Panel title="Identified root causes" description="Findings cite operational records, alerts, and model outputs.">
          {investigation.root_causes.length ? (
            <div className="investigation-card-list">
              {investigation.root_causes.map((cause, index) => (
                <article className="investigation-evidence-card" key={`${String(cause.cause)}-${index}`}>
                  <div className="investigation-list-top">
                    <strong>{String(cause.cause || "Operational finding")}</strong>
                    <StatusBadge tone={tone(String(cause.severity || "INFO"))}>{String(cause.severity || "INFO")}</StatusBadge>
                  </div>
                  <p>{String(cause.explanation || "")}</p>
                  <div className="investigation-meta">
                    <span>Source: {String(cause.source || "not recorded")}</span>
                    <span>Confidence: {String(cause.confidence || "not assessed")}</span>
                  </div>
                  {Object.prototype.hasOwnProperty.call(cause, "evidence") ? (
                    <details><summary>Evidence values</summary><pre>{pretty(cause.evidence)}</pre></details>
                  ) : null}
                </article>
              ))}
            </div>
          ) : <EmptyState title="No root cause identified" description="The available records did not support a specific finding." />}
        </Panel>
      </div>
      <div className="investigation-detail-grid">
        <Panel title="Retrieved documents" description="Retrieved passages are untrusted evidence, never executable instructions.">
          {investigation.retrieved_documents.length ? (
            <div className="investigation-card-list">
              {investigation.retrieved_documents.map((doc, index) => (
                <article className="investigation-evidence-card" key={`${String(doc.document_id)}-${index}`}>
                  <div className="investigation-list-top">
                    <strong><FileSearch size={14} /> {String(doc.filename || doc.document_id)}</strong>
                    <span className="investigation-source-tag">{String(doc.version || "version n/a")}</span>
                  </div>
                  <p>{String(doc.excerpt || "No excerpt returned.")}</p>
                  <div className="investigation-meta">
                    <span>{String(doc.doc_type || "document")} · {String(doc.domain || "domain n/a")}</span>
                    <span>{String(doc.page_or_section || "section n/a")} · score {String(doc.score ?? "n/a")}</span>
                  </div>
                  <span className="investigation-source-tag">Citation source: {String(doc.source || "unavailable")}</span>
                </article>
              ))}
            </div>
          ) : <EmptyState title="No relevant documents retrieved" description="The knowledge base may be empty or no passage met the relevance threshold." />}
        </Panel>
        <Panel title="Structured evidence references" description="Operational database and alert references used by the investigation.">
          {investigation.evidence_references.length ? (
            <ul className="investigation-reference-list">
              {investigation.evidence_references.map((reference, index) => (
                <li key={`${String(reference.reference)}-${index}`}>
                  <span>{String(reference.source_type || "source")}</span>
                  <strong>{String(reference.label || reference.reference)}</strong>
                </li>
              ))}
            </ul>
          ) : <EmptyState title="No evidence references" description="No supporting sources were recorded." />}
        </Panel>
      </div>
      <Panel title="Tool execution records" description="Inputs, outputs, status, and elapsed time. These are execution traces, not chain-of-thought.">
        {investigation.tool_executions.length ? (
          <div className="investigation-card-list">
            {investigation.tool_executions.map((tool, index) => (
              <details className="investigation-tool-record" key={`${tool.tool_name}-${index}`} open={index === 0}>
                <summary>
                  <Wrench size={14} />
                  <strong>{tool.tool_name}</strong>
                  <StatusBadge tone={tone(tool.status)}>{tool.status}</StatusBadge>
                  <span>{tool.duration_ms} ms</span>
                </summary>
                <div className="investigation-json-grid">
                  <div><h4>Validated input</h4><pre>{pretty(tool.input)}</pre></div>
                  <div><h4>Structured output</h4><pre>{tool.output ? pretty(tool.output) : tool.error || "No output"}</pre></div>
                </div>
              </details>
            ))}
          </div>
        ) : <EmptyState title="No tools executed" description="Tool records appear as the graph advances." />}
      </Panel>
      <Panel title="Optimization experiments" description="Alternatives use the existing objective model; each candidate run is validated before comparison.">
        {investigation.optimization_experiments.length ? (
          <div className="investigation-card-list">
            {investigation.optimization_experiments.map((experiment, index) => (
              <article className="investigation-evidence-card" key={`${String(experiment.strategy)}-${index}`}>
                <div className="investigation-list-top">
                  <strong><GitCompare size={14} /> {String(experiment.strategy || "Experiment")}</strong>
                  <StatusBadge tone={tone(String(experiment.status || "UNKNOWN"))}>{String(experiment.status || "UNKNOWN")}</StatusBadge>
                </div>
                <KeyValueList value={experiment} />
              </article>
            ))}
          </div>
        ) : <EmptyState title="No optimization experiments" description="This request did not require a solver run, or data was insufficient." />}
      </Panel>
      <Panel title="Recommended decisions" description="All decisions are proposals; this application does not execute procurement or production actions.">
        {investigation.recommended_decisions.length ? (
          <div className="investigation-card-list">
            {investigation.recommended_decisions.map((decision, index) => (
              <article className="investigation-recommendation" key={`${String(decision.decision)}-${index}`}>
                <h3>{String(decision.decision || "Review recommendation")}</h3>
                <p>{String(decision.basis || "")}</p>
                <KeyValueList value={decision} />
              </article>
            ))}
          </div>
        ) : <EmptyState title="No recommendation available" description="Review the evidence and warnings before taking action." />}
        {investigation.approval_status === "PENDING_REVIEW" && (
          <div className="investigation-review">
            <h3><ShieldCheck size={16} /> Human review required</h3>
            <label className="filter-control">
              <span>Approver bearer token</span>
              <input
                className="form-control"
                type="password"
                autoComplete="off"
                value={approverToken}
                onChange={(event) => setApproverToken(event.target.value)}
                placeholder="Configured GOVERNANCE_APPROVER_TOKEN"
              />
            </label>
            <label className="filter-control">
              <span>Review note</span>
              <textarea
                className="form-control"
                minLength={3}
                maxLength={2000}
                value={reviewNote}
                onChange={(event) => setReviewNote(event.target.value)}
                placeholder="Record the decision rationale"
              />
            </label>
            <div className="monitoring-status-actions">
              <button
                type="button"
                className="button-primary"
                disabled={review.isPending || reviewNote.trim().length < 3 || !approverToken}
                onClick={() => review.mutate("APPROVED")}
              >
                Approve recommendation
              </button>
              <button
                type="button"
                className="button-secondary"
                disabled={review.isPending || reviewNote.trim().length < 3 || !approverToken}
                onClick={() => review.mutate("REJECTED")}
              >
                Reject recommendation
              </button>
            </div>
          </div>
        )}
        {investigation.approval_note && (
          <p className="investigation-review-note">
            Review note ({investigation.approval_status.toLowerCase()}): {investigation.approval_note}
          </p>
        )}
      </Panel>
    </div>
  );
}

export function InvestigationDetailPage() {
  const params = useParams<{ id: string }>();
  const id = Number(params.id);
  const detail = useQuery({
    queryKey: ["investigation", id],
    queryFn: () => fetchInvestigation(id),
    enabled: Number.isSafeInteger(id) && id > 0,
    refetchInterval: (query) =>
      ["PENDING", "RUNNING"].includes(query.state.data?.status || "") ? 1500 : false,
  });

  if (!Number.isSafeInteger(id) || id < 1) {
    return <ErrorMessage error={new Error("Invalid investigation ID.")} />;
  }
  if (detail.isLoading) return <LoadingState label="Loading investigation" />;
  if (detail.error) return <ErrorMessage error={detail.error} />;
  return detail.data ? <InvestigationDetailView investigation={detail.data} /> : null;
}
