"use client";

import { useEffect, useRef, type ReactNode } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowUpRight, Sparkles, type LucideIcon } from "lucide-react";

export function ErrorMessage({ error }: { error: unknown }) {
  if (!error) return null;
  const message = error instanceof Error ? error.message : "The request failed.";
  return (
    <div role="alert" className="app-alert app-alert-critical">
      {message}
    </div>
  );
}

export function LoadingState({ label = "Loading operational data" }: { label?: string }) {
  return (
    <div role="status" aria-label={label} className="loading-state">
      <span className="loading-dot" />
      {label}
    </div>
  );
}

export function LoadingSkeleton({ lines = 3, label = "Loading data" }: { lines?: number; label?: string }) {
  return (
    <div role="status" aria-label={label} className="loading-skeleton">
      {Array.from({ length: lines }, (_, index) => (
        <span key={index} className={`loading-skeleton-line loading-skeleton-line-${index % 3}`} />
      ))}
    </div>
  );
}

export function ConfirmationDialog({
  open,
  title,
  description,
  confirmLabel,
  pending = false,
  error,
  onCancel,
  onConfirm,
}: {
  open: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  pending?: boolean;
  error?: unknown;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  return (
    <dialog
      ref={dialogRef}
      className="confirm-dialog"
      aria-labelledby="confirm-dialog-title"
      aria-describedby="confirm-dialog-description"
      onCancel={(event) => {
        event.preventDefault();
        onCancel();
      }}
    >
      <div className="confirm-dialog-content">
        <h2 id="confirm-dialog-title">{title}</h2>
        <p id="confirm-dialog-description">{description}</p>
        <ErrorMessage error={error} />
        <div className="confirm-dialog-actions">
          <button type="button" className="button-secondary" onClick={onCancel} disabled={pending}>
            Cancel
          </button>
          <button type="button" className="button-primary" onClick={onConfirm} disabled={pending}>
            {pending ? "Saving decision…" : confirmLabel}
          </button>
        </div>
      </div>
    </dialog>
  );
}

export function FilterSelect({
  label,
  value,
  options,
  onChange,
  disabled = false,
}: {
  label: string;
  value: string;
  options: Array<{ label: string; value: string }>;
  onChange: (value: string) => void;
  disabled?: boolean;
}) {
  return (
    <label className="filter-control">
      <span>{label}</span>
      <select className="form-control" value={value} onChange={(event) => onChange(event.target.value)} disabled={disabled}>
        {options.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
      </select>
    </label>
  );
}

export function AlertCard({
  title,
  detail,
  severity,
}: {
  title: string;
  detail: string;
  severity: "critical" | "warning";
}) {
  return (
    <article className="alert-row">
      <span className={`alert-marker is-${severity}`}><AlertTriangle size={14} /></span>
      <div>
        <div className="alert-title">{title}</div>
        <div className="alert-detail">{detail}</div>
      </div>
    </article>
  );
}

export function InsightCard({
  title,
  description,
  href,
  linkLabel,
}: {
  title: string;
  description: string;
  href: string;
  linkLabel: string;
}) {
  return (
    <div className="ai-empty">
      <span className="ai-empty-icon"><Sparkles size={16} /></span>
      <div className="ai-empty-title">{title}</div>
      <div className="ai-empty-copy">{description}</div>
      <Link className="text-link" href={href}>{linkLabel} <ArrowUpRight size={13} /></Link>
    </div>
  );
}

export function ChartFrame({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`chart-frame ${className}`}>{children}</div>;
}

export function Panel({
  title,
  children,
  action,
  description,
  className = "",
}: {
  title: string;
  children: ReactNode;
  action?: ReactNode;
  description?: string;
  className?: string;
}) {
  return (
    <section className={`app-panel ${className}`}>
      <div className="app-panel-heading">
        <div>
          <h2>{title}</h2>
          {description && <p>{description}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

export function DataTable({
  headers,
  children,
}: {
  headers: string[];
  children: ReactNode;
}) {
  return (
    <div className="data-table-wrap">
      <table>
        <thead>
          <tr>
            {headers.map((header) => (
              <th key={header}>{header}</th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
  children,
}: {
  title?: string;
  description?: string;
  action?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="empty-state">
      <span className="empty-state-mark" aria-hidden="true">—</span>
      {(title || children) && <p className="empty-state-title">{title || children}</p>}
      {description && <p className="empty-state-description">{description}</p>}
      {action}
    </div>
  );
}

export function StatusBadge({
  children,
  tone = "neutral",
}: {
  children: ReactNode;
  tone?: "positive" | "warning" | "critical" | "info" | "ai" | "neutral";
}) {
  return <span className={`status-badge status-${tone}`}>{children}</span>;
}

export function MetricCard({
  label,
  value,
  detail,
  icon: Icon,
  tone = "blue",
}: {
  label: string;
  value: string;
  detail?: string;
  icon: LucideIcon;
  tone?: "blue" | "green" | "amber" | "red" | "purple";
}) {
  return (
    <article className={`metric-card metric-${tone}`}>
      <div className="metric-card-top">
        <span className="metric-label">{label}</span>
        <span className="metric-icon"><Icon size={16} aria-hidden="true" /></span>
      </div>
      <div className="metric-value">{value}</div>
      {detail && <p className="metric-detail">{detail}</p>}
      <span className="metric-accent" aria-hidden="true" />
    </article>
  );
}
