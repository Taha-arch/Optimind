"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock3,
  RefreshCw,
  Search,
  ShieldAlert,
} from "lucide-react";
import {
  EmptyState,
  ErrorMessage,
  LoadingState,
  Panel,
  StatusBadge,
} from "@/components/ui";
import {
  fetchMonitoringAlert,
  fetchMonitoringAlerts,
  fetchMonitoringStatus,
  fetchMonitoringSummary,
  MonitoringAlert,
  MonitoringAlertFilters,
  MonitoringAlertStatus,
  MonitoringSeverity,
  runMonitoringScan,
  updateMonitoringAlertStatus,
} from "@/lib/api";

type StatusFilter = "ACTIVE" | "ALL" | MonitoringAlertStatus;

const activeStatuses: MonitoringAlertStatus[] = [
  "OPEN",
  "ACKNOWLEDGED",
  "INVESTIGATING",
];

const investigationLinks: Record<string, string> = {
  customer_order: "/demand",
  product: "/demand",
  raw_material: "/procurement",
  purchase_order: "/procurement",
  production_line: "/production",
  inventory_batch: "/inventory",
  warehouse: "/inventory",
  storage_zone: "/inventory",
  optimization_run: "/optimization",
  company_budget: "/optimization",
};

function formatDateTime(value: string | null): string {
  if (!value) return "No alert detected yet";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function formatEvidence(value: unknown): string {
  if (value === null || value === undefined) return "Not available";
  if (Array.isArray(value)) return value.length ? value.map(String).join(", ") : "None";
  if (typeof value === "object") return JSON.stringify(value);
  if (typeof value === "boolean") return value ? "Yes" : "No";
  return String(value);
}

function severityTone(severity: MonitoringSeverity): "critical" | "warning" | "info" {
  if (severity === "CRITICAL") return "critical";
  if (severity === "WARNING") return "warning";
  return "info";
}

function affectedRecordLabel(record: MonitoringAlert["affected_records"][number]): string {
  return [record.entity_type.replaceAll("_", " "), record.code]
    .filter(Boolean)
    .join(" · ");
}

function AlertDetail({ alert }: { alert: MonitoringAlert }) {
  const queryClient = useQueryClient();
  const detail = useQuery({
    queryKey: ["monitoring", "alert", alert.id],
    queryFn: () => fetchMonitoringAlert(alert.id),
  });
  const statusMutation = useMutation({
    mutationFn: (status: MonitoringAlertStatus) =>
      updateMonitoringAlertStatus({ alertId: alert.id, status }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["monitoring"] });
    },
  });
  const alertDetails = detail.data;
  const availableStatuses: MonitoringAlertStatus[] =
    alert.status === "OPEN"
      ? ["ACKNOWLEDGED", "INVESTIGATING", "RESOLVED", "DISMISSED"]
      : alert.status === "ACKNOWLEDGED"
        ? ["INVESTIGATING", "RESOLVED", "DISMISSED"]
        : alert.status === "INVESTIGATING"
          ? ["RESOLVED", "DISMISSED"]
          : [];

  return (
    <Panel title="Alert details" action={<StatusBadge tone={severityTone(alert.severity)}>{alert.severity}</StatusBadge>}>
      {detail.isLoading ? (
        <LoadingState label="Loading alert details" />
      ) : (
        <>
          <ErrorMessage error={detail.error || statusMutation.error} />
          <div className="monitoring-detail-heading">
            <h3>{alert.title}</h3>
            <StatusBadge tone={alert.condition_active ? "warning" : "neutral"}>
              {alert.condition_active ? alert.status : `${alert.status} · condition cleared`}
            </StatusBadge>
          </div>
          <p className="monitoring-description">{alert.description}</p>
          <div className="monitoring-detail-meta">
            <span>Rule: {alert.rule_id}</span>
            <span>Last detected: {formatDateTime(alert.last_detected_at)}</span>
            <span>Occurrences: {alert.occurrence_count}</span>
            <span>{alert.is_simulated ? "Simulated data" : "Actual data"}</span>
          </div>

          <section className="monitoring-detail-section" aria-labelledby="monitoring-evidence-title">
            <h4 id="monitoring-evidence-title">Evidence</h4>
            <dl className="monitoring-evidence-grid">
              {Object.entries(alert.evidence).map(([key, value]) => (
                <div key={key}>
                  <dt>{key.replaceAll("_", " ")}</dt>
                  <dd>{formatEvidence(value)}</dd>
                </div>
              ))}
            </dl>
          </section>

          <section className="monitoring-detail-section" aria-labelledby="monitoring-affected-title">
            <h4 id="monitoring-affected-title">Affected records</h4>
            {alert.affected_records.length ? (
              <ul className="monitoring-affected-list">
                {alert.affected_records.map((record, index) => {
                  const href = investigationLinks[record.entity_type];
                  const label = affectedRecordLabel(record);
                  return (
                    <li key={`${record.entity_type}-${record.record_id ?? record.code}-${index}`}>
                      {href ? <Link href={href}>{label}</Link> : <span>{label}</span>}
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="monitoring-muted">No linked records were recorded.</p>
            )}
          </section>

          <div className="monitoring-recommendation">
            <h4>Recommended next action</h4>
            <p>{alert.recommended_action}</p>
          </div>

          {availableStatuses.length > 0 && (
            <div className="monitoring-status-actions">
              {availableStatuses.map((status) => (
                <button
                  type="button"
                  className={status === "RESOLVED" ? "button-primary" : "button-secondary"}
                  key={status}
                  onClick={() => statusMutation.mutate(status)}
                  disabled={statusMutation.isPending}
                >
                  {statusMutation.isPending ? "Saving…" : status.replaceAll("_", " ")}
                </button>
              ))}
            </div>
          )}

          {alertDetails && alertDetails.events.length > 0 && (
            <section className="monitoring-detail-section" aria-labelledby="monitoring-history-title">
              <h4 id="monitoring-history-title">Lifecycle history</h4>
              <ol className="monitoring-event-list">
                {alertDetails.events.map((event) => (
                  <li key={event.id}>
                    <span>{event.event_type.replaceAll("_", " ")}</span>
                    <time dateTime={event.created_at}>{formatDateTime(event.created_at)}</time>
                    {event.note && <p>{event.note}</p>}
                  </li>
                ))}
              </ol>
            </section>
          )}
        </>
      )}
    </Panel>
  );
}

export function MonitoringPage() {
  const queryClient = useQueryClient();
  const [severity, setSeverity] = useState<MonitoringSeverity | "">("");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("ACTIVE");
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const filters = useMemo<MonitoringAlertFilters>(() => {
    const activeOnly = statusFilter === "ACTIVE" ? true : statusFilter === "ALL" ? false : undefined;
    return {
      ...(severity ? { severity } : {}),
      ...(activeOnly !== undefined ? { active_only: activeOnly } : {}),
      ...(activeOnly === undefined ? { status: statusFilter as MonitoringAlertStatus } : {}),
      limit: 200,
    };
  }, [severity, statusFilter]);
  const summary = useQuery({
    queryKey: ["monitoring", "summary"],
    queryFn: fetchMonitoringSummary,
    refetchInterval: 30_000,
  });
  const status = useQuery({
    queryKey: ["monitoring", "status"],
    queryFn: fetchMonitoringStatus,
  });
  const alerts = useQuery({
    queryKey: ["monitoring", "alerts", filters],
    queryFn: () => fetchMonitoringAlerts(filters),
    refetchInterval: 30_000,
  });
  const scanMutation = useMutation({
    mutationFn: runMonitoringScan,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["monitoring"] });
    },
  });

  useEffect(() => {
    const items = alerts.data?.items ?? [];
    if (!items.some((item) => item.id === selectedId)) {
      setSelectedId(items[0]?.id ?? null);
    }
  }, [alerts.data, selectedId]);

  const selectedAlert = alerts.data?.items.find((item) => item.id === selectedId) ?? null;
  const refresh = async () => {
    await Promise.all([summary.refetch(), status.refetch(), alerts.refetch()]);
  };
  const loading = summary.isLoading || alerts.isLoading || status.isLoading;
  const error = summary.error || alerts.error || status.error;

  return (
    <div className="mx-auto max-w-7xl space-y-6">
      <div className="page-heading">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-100">Operational monitoring</h1>
          <p className="mt-1 max-w-3xl text-sm text-slate-400">
            Deterministic, evidence-backed risks from current inventory, orders, supplier dates, and validated plans.
          </p>
        </div>
        <div className="monitoring-toolbar">
          <StatusBadge tone={status.data?.enabled ? "positive" : "neutral"}>
            {status.isLoading ? "Checking worker" : status.data?.enabled ? "Scheduled scans enabled" : "Manual scans"}
          </StatusBadge>
          <button
            type="button"
            className="button-secondary"
            onClick={() => scanMutation.mutate()}
            disabled={scanMutation.isPending}
          >
            <Activity size={14} aria-hidden="true" />
            {scanMutation.isPending ? "Scanning…" : "Scan now"}
          </button>
          <button type="button" className="button-secondary" onClick={() => void refresh()} disabled={loading}>
            <RefreshCw size={14} aria-hidden="true" />
            Refresh
          </button>
        </div>
      </div>

      <ErrorMessage error={error || scanMutation.error} />
      {scanMutation.data && (
        <p className="monitoring-scan-result" role="status">
          Scan complete: {scanMutation.data.candidate_count} current conditions, {scanMutation.data.created_count} new alerts,{" "}
          {scanMutation.data.updated_count} refreshed, {scanMutation.data.inactive_count} cleared.
        </p>
      )}

      {loading && !summary.data ? (
        <LoadingState label="Loading operational alerts" />
      ) : (
        <div className="monitoring-summary-grid">
          <article className="metric-card metric-blue">
            <span className="metric-label">Active alerts</span>
            <span className="metric-value">{summary.data?.total_active ?? "—"}</span>
            <span className="metric-detail">{summary.data?.condition_active ?? 0} conditions still detected</span>
          </article>
          <article className="metric-card metric-red">
            <span className="metric-label">Critical</span>
            <span className="metric-value">{summary.data?.by_severity.CRITICAL ?? "—"}</span>
            <span className="metric-detail">Requires prompt review</span>
          </article>
          <article className="metric-card metric-amber">
            <span className="metric-label">Warnings</span>
            <span className="metric-value">{summary.data?.by_severity.WARNING ?? "—"}</span>
            <span className="metric-detail">Approaching defined limits</span>
          </article>
          <article className="metric-card metric-purple">
            <span className="metric-label">Last alert detection</span>
            <span className="metric-value monitoring-date-value">
              {summary.data?.last_detected_at ? formatDateTime(summary.data.last_detected_at) : "—"}
            </span>
            <span className="metric-detail">
              {status.data?.enabled
                ? `Worker interval: ${Math.round((status.data.interval_seconds || 0) / 60)} min`
                : "Run a scan to refresh evidence"}
            </span>
          </article>
        </div>
      )}

      <Panel title="Filter alerts" action={<Search size={16} aria-hidden="true" />}>
        <div className="monitoring-filters">
          <label className="filter-control">
            <span>Severity</span>
            <select className="form-control" value={severity} onChange={(event) => setSeverity(event.target.value as MonitoringSeverity | "")}>
              <option value="">All severities</option>
              <option value="CRITICAL">Critical</option>
              <option value="WARNING">Warning</option>
              <option value="INFO">Info</option>
            </select>
          </label>
          <label className="filter-control">
            <span>Status</span>
            <select className="form-control" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value as StatusFilter)}>
              <option value="ACTIVE">Active statuses</option>
              <option value="ALL">All history</option>
              <option value="OPEN">Open</option>
              <option value="ACKNOWLEDGED">Acknowledged</option>
              <option value="INVESTIGATING">Investigating</option>
              <option value="RESOLVED">Resolved</option>
              <option value="DISMISSED">Dismissed</option>
            </select>
          </label>
          <span className="monitoring-filter-count">{alerts.data?.total ?? 0} alerts in this view</span>
        </div>
      </Panel>

      <div className="monitoring-layout">
        <Panel
          title="Alert list"
          action={<StatusBadge tone={alerts.data?.total ? "warning" : "positive"}>{alerts.data?.total ?? 0} alerts</StatusBadge>}
        >
          {alerts.isLoading ? (
            <LoadingState label="Loading alert list" />
          ) : alerts.data?.items.length ? (
            <div className="monitoring-alert-list">
              {alerts.data.items.map((alert) => (
                <button
                  type="button"
                  className={`monitoring-alert-row${selectedId === alert.id ? " is-selected" : ""}`}
                  key={alert.id}
                  onClick={() => setSelectedId(alert.id)}
                  aria-pressed={selectedId === alert.id}
                >
                  <span className={`monitoring-alert-icon is-${severityTone(alert.severity)}`}>
                    <AlertTriangle size={15} aria-hidden="true" />
                  </span>
                  <span className="monitoring-alert-copy">
                    <span className="monitoring-alert-title">{alert.title}</span>
                    <span className="monitoring-alert-description">{alert.description}</span>
                    <span className="monitoring-alert-meta">
                      <span>{alert.rule_id}</span>
                      <span>{formatDateTime(alert.last_detected_at)}</span>
                      <span>{alert.condition_active ? "Condition active" : "Condition cleared"}</span>
                    </span>
                  </span>
                  <StatusBadge tone={severityTone(alert.severity)}>{alert.severity}</StatusBadge>
                </button>
              ))}
            </div>
          ) : (
            <EmptyState
              title="No alerts match these filters"
              description="Run a scan or change the filters. Cleared and resolved alerts remain available in history."
            />
          )}
        </Panel>

        {selectedAlert ? (
          <AlertDetail key={selectedAlert.id} alert={selectedAlert} />
        ) : (
          <Panel title="Alert details">
            <EmptyState title="Select an alert" description="Evidence, affected records, and lifecycle actions appear here." />
          </Panel>
        )}
      </div>

      <Panel title="Monitoring guardrails" action={<ShieldAlert size={16} aria-hidden="true" />}>
        <div className="monitoring-guardrails">
          <p><Clock3 size={14} aria-hidden="true" /> {status.data?.detail ?? "Monitoring schedule status is unavailable."}</p>
          <p><CheckCircle2 size={14} aria-hidden="true" /> Alerts recommend human review only; the monitoring system does not issue purchase orders or change production plans.</p>
        </div>
      </Panel>
    </div>
  );
}
