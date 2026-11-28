"use client";

import Link from "next/link";
import {
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  Boxes,
  Database,
  Factory,
  PackageSearch,
  RefreshCw,
  ShoppingCart,
} from "lucide-react";
import { FormEvent, useEffect, useMemo, useState } from "react";
import {
  AlertCard,
  ChartFrame,
  ConfirmationDialog,
  DataTable,
  EmptyState,
  ErrorMessage,
  FilterSelect,
  InsightCard,
  LoadingSkeleton,
  LoadingState,
  MetricCard,
  Panel,
  StatusBadge,
} from "@/components/ui";
import {
  AgentResponse,
  ApprovalRequest,
  compareOptimizationStrategies,
  createApprovalRequest,
  createScenario,
  decideApproval,
  fetchCopilotStatus,
  fetchDemandAnalysis,
  fetchApprovalRequests,
  fetchGovernanceAudit,
  fetchGovernanceStatus,
  fetchGovernanceTraces,
  fetchHealth,
  fetchInventory,
  fetchOperationalKpis,
  fetchOptimizationRuns,
  fetchProduction,
  fetchProcurement,
  fetchScenarios,
  ingestSyntheticDocuments,
  importSyntheticData,
  OperationsFilters,
  OptimizationAssumptions,
  OptimizationComparison,
  OptimizationSensitivity,
  OptimizationStrategy,
  runOptimizationSensitivity,
  sendCopilotMessage,
} from "@/lib/api";

type PageSection =
  | "overview"
  | "demand"
  | "procurement"
  | "production"
  | "inventory"
  | "optimization"
  | "scenarios"
  | "copilot"
  | "governance";

const PAGE_META: Record<PageSection, { title: string; description: string }> = {
  overview: {
    title: "Command Center",
    description: "Operational status, risks, and planning activity across the network.",
  },
  demand: {
    title: "Demand & Orders",
    description: "Review statistical demand baselines, order coverage, and stockout risk.",
  },
  procurement: {
    title: "Procurement",
    description: "Inspect supplier contracts, lead times, pricing, and in-transit purchase orders.",
  },
  production: {
    title: "Production Planning",
    description: "Review production-line availability and product capabilities.",
  },
  inventory: {
    title: "Inventory & Warehouse",
    description: "Monitor inventory batches, expiry horizons, and storage-zone utilization.",
  },
  optimization: {
    title: "Optimization Workspace",
    description: "Run the mathematical optimizer and inspect its validated recommendation.",
  },
  scenarios: {
    title: "Scenario Simulator",
    description: "Re-optimize an isolated disruption against a saved baseline run.",
  },
  copilot: {
    title: "AI Operations Copilot",
    description: "Ask a local, source-grounded assistant about operations and procedures.",
  },
  governance: {
    title: "Governance & Approvals",
    description: "Review simulated recommendations with an explicit human decision and audit trail.",
  },
};

const numberFormat = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });
const currencyFormat = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});

const LoadingMessage = LoadingState;

function formatNumber(value: number | null | undefined): string {
  return value == null ? "—" : numberFormat.format(value);
}

function optimizationStatusTone(status: string): "positive" | "warning" | "critical" | "info" | "neutral" {
  if (["OPTIMAL", "FEASIBLE"].includes(status)) return "positive";
  if (["RUNNING", "PENDING"].includes(status)) return "warning";
  if (["FAILED", "INFEASIBLE", "UNKNOWN"].includes(status)) return "critical";
  return "neutral";
}

function formatCurrency(value: number | null | undefined, currency: string | null = "USD"): string {
  if (value == null) return "—";
  if (currency == null) return numberFormat.format(value);
  if (!/^[A-Z]{3}$/.test(currency)) return `${currency} ${numberFormat.format(value)}`;
  if (currency === "USD") return currencyFormat.format(value);
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency,
    maximumFractionDigits: 0,
  }).format(value);
}

function formatQuantityByUnit(totals: Record<string, number>): string {
  const entries = Object.entries(totals);
  return entries.length
    ? entries.map(([unit, value]) => `${numberFormat.format(value)} ${unit}`).join(" · ")
    : "No quantity recorded";
}

function PageHeading({ section }: { section: PageSection }) {
  const meta = PAGE_META[section];
  return (
    <div className="page-heading">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{meta.title}</h1>
        <p className="mt-1 max-w-3xl text-sm text-slate-600">{meta.description}</p>
      </div>
      <span className="workspace-tag">
        <span className="environment-dot" />
        Operations workspace
      </span>
    </div>
  );
}

function DataProvenanceBadge({
  classification,
}: {
  classification: "simulated" | "actual" | "mixed" | "no_data";
}) {
  const tone = classification === "actual"
    ? "positive"
    : classification === "no_data"
      ? "neutral"
      : "warning";
  const label = classification.replace("_", " ");
  return <StatusBadge tone={tone}>{label}</StatusBadge>;
}

function OverviewContent({
  kpis,
  health,
  demand,
  runs,
  scenarios,
  isLoading,
  demandLoading,
  runsLoading,
  scenariosLoading,
  error,
  filters,
  onStartDateChange,
  onEndDateChange,
  onHorizonChange,
  onRefresh,
  refreshing,
  dateRangeError,
  onImport,
  importing,
  importError,
  importMessage,
}: {
  kpis: ReturnType<typeof fetchOperationalKpis> extends Promise<infer T> ? T | undefined : never;
  health: ReturnType<typeof fetchHealth> extends Promise<infer T> ? T | undefined : never;
  demand: Awaited<ReturnType<typeof fetchDemandAnalysis>> | undefined;
  runs: Awaited<ReturnType<typeof fetchOptimizationRuns>> | undefined;
  scenarios: Awaited<ReturnType<typeof fetchScenarios>> | undefined;
  isLoading: boolean;
  demandLoading: boolean;
  runsLoading: boolean;
  scenariosLoading: boolean;
  error: unknown;
  filters: { start_date: string; end_date: string; horizon_days: number };
  onStartDateChange: (value: string) => void;
  onEndDateChange: (value: string) => void;
  onHorizonChange: (value: string) => void;
  onRefresh: () => void;
  refreshing: boolean;
  dateRangeError: string | null;
  onImport: () => void;
  importing: boolean;
  importError: unknown;
  importMessage: string | null;
}) {
  const dateMatches = (value: string) =>
    (!filters.start_date || value.slice(0, 10) >= filters.start_date) &&
    (!filters.end_date || value.slice(0, 10) <= filters.end_date);
  const filteredRuns = (runs || []).filter((run) => dateMatches(run.created_at));
  const filteredScenarios = (scenarios || []).filter((scenario) => dateMatches(scenario.created_at));
  const recentEvents = [
    ...filteredRuns.map((run) => ({
      id: `run-${run.id}`,
      title: run.name,
      reference: run.run_code,
      category: "Optimization run",
      status: run.status,
      createdAt: run.created_at,
    })),
    ...filteredScenarios.map((scenario) => ({
      id: `scenario-${scenario.id}`,
      title: scenario.name,
      reference: `Scenario #${scenario.id}`,
      category: "Scenario simulation",
      status: scenario.status,
      createdAt: scenario.created_at,
    })),
  ]
    .sort((a, b) => Date.parse(b.createdAt) - Date.parse(a.createdAt))
    .slice(0, 4);
  const chartUnit = demand?.products[0]?.unit;
  const chartProducts = demand?.products
    .filter((product) => product.unit === chartUnit)
    .slice(0, 4)
    .map((product) => product.product_code) || [];
  const demandForecastAvailable = Boolean(
    demand?.products.length &&
    demand.products.every((product) => product.forecast_horizon_total != null)
  );
  const statusTone = (status: string): "positive" | "warning" | "critical" | "info" | "neutral" => {
    if (["OPTIMAL", "FEASIBLE", "COMPLETED", "APPROVED"].includes(status)) return "positive";
    if (["RUNNING", "PENDING"].includes(status)) return "warning";
    if (["FAILED", "INFEASIBLE", "REJECTED"].includes(status)) return "critical";
    return "neutral";
  };

  return (
    <div>
      <div className="dashboard-filters">
        <label className="filter-control">
          <span>Start date</span>
          <input
            type="date"
            className="form-control"
            value={filters.start_date}
            onChange={(event) => onStartDateChange(event.target.value)}
          />
        </label>
        <label className="filter-control">
          <span>End date</span>
          <input
            type="date"
            className="form-control"
            value={filters.end_date}
            onChange={(event) => onEndDateChange(event.target.value)}
          />
        </label>
        <FilterSelect
          label="Planning horizon"
          value={String(filters.horizon_days)}
          options={[
            { label: "7 days", value: "7" },
            { label: "14 days", value: "14" },
            { label: "30 days", value: "30" },
          ]}
          onChange={onHorizonChange}
        />
        <div className="dashboard-filter-actions">
          <button
            type="button"
            className="button-secondary"
            onClick={onRefresh}
            disabled={refreshing || Boolean(dateRangeError)}
          >
            <RefreshCw size={13} aria-hidden="true" />
            {refreshing ? "Refreshing…" : "Refresh"}
          </button>
          <button
            type="button"
            className="button-secondary"
            onClick={() => {
              onStartDateChange("");
              onEndDateChange("");
              onHorizonChange("7");
            }}
            disabled={!filters.start_date && !filters.end_date && filters.horizon_days === 7}
          >
            Clear filters
          </button>
        </div>
        <p className="dashboard-filter-note">
          Date bounds are inclusive. Inventory and budget values are current snapshots; the horizon scopes forecasts and expiry alerts.
        </p>
      </div>
      {dateRangeError && <p className="dashboard-filter-error" role="alert">{dateRangeError}</p>}
      <ErrorMessage error={error} />
      {isLoading && <LoadingSkeleton lines={5} label="Loading command center data" />}
      {kpis && kpis.data_classification === "no_data" && (
        <Panel title="Initialize the simulated command center">
          <EmptyState
            title="No operational records are loaded"
            description="Import the bundled synthetic dataset to populate this dashboard and enable planning workflows."
            action={
              <button className="button-primary mt-3" onClick={onImport} disabled={importing}>
                {importing ? "Importing datasets…" : "Import synthetic data"}
              </button>
            }
          />
          {importMessage && <p className="mt-3 text-sm text-emerald-700">{importMessage}</p>}
          <ErrorMessage error={importError} />
        </Panel>
      )}
      {kpis && kpis.data_classification !== "no_data" && (
        <>
          <div className="dashboard-grid dashboard-overview demand-signal-before-kpis">
            <Panel
              title="Demand signal"
              description={`Historical demand for products measured in ${chartUnit || "a common unit"}; different units are not combined.`}
              action={
                <StatusBadge tone={demandForecastAvailable ? "info" : "warning"}>
                  {demandLoading
                    ? "Loading forecast"
                    : demandForecastAvailable
                      ? `${filters.horizon_days}-day baseline by product`
                      : "Forecast unavailable · insufficient history"}
                </StatusBadge>
              }
            >
              {demandLoading ? <LoadingState label="Loading demand history" /> : !demand?.history_series.length || chartProducts.length === 0 ? (
                <EmptyState title="Demand history unavailable" description="Load the synthetic demand history to see this chart." />
              ) : (
                <>
                  <ChartFrame>
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={demand.history_series} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                        <CartesianGrid stroke="#303030" strokeDasharray="3 4" vertical={false} />
                        <XAxis dataKey="date" tick={{ fill: "#929292", fontSize: 9 }} axisLine={{ stroke: "#383838" }} tickLine={false} tickFormatter={(value: string) => value.slice(5)} />
                        <YAxis tick={{ fill: "#929292", fontSize: 9 }} axisLine={false} tickLine={false} />
                        <Tooltip contentStyle={{ background: "#171717", border: "1px solid #383838", borderRadius: 7, color: "#f0f0f0", fontSize: 10 }} labelStyle={{ color: "#bdbdbd" }} />
                        <Legend wrapperStyle={{ fontSize: 9, color: "#bdbdbd" }} />
                        {chartProducts.map((product, index) => (
                          <Line
                            key={product}
                            type="monotone"
                            dataKey={product}
                            dot={false}
                            stroke={["#f0f0f0", "#bdbdbd", "#8d8d8d", "#626262"][index]}
                            strokeWidth={1.8}
                            activeDot={{ r: 3 }}
                          />
                        ))}
                      </LineChart>
                    </ResponsiveContainer>
                  </ChartFrame>
                  <div className="chart-note">Showing the first {chartProducts.length} product series returned by the demand API. No projected values are fabricated.</div>
                </>
              )}
            </Panel>
          </div>
          <div className="dashboard-grid dashboard-kpis">
            <MetricCard
              label="Customer orders"
              value={formatNumber(kpis.total_customer_orders)}
              detail={`${formatNumber(kpis.open_orders_count)} open · Ordered by unit: ${formatQuantityByUnit(kpis.total_ordered_by_unit)}`}
              icon={ShoppingCart}
              tone="blue"
            />
            <MetricCard
              label="Orders at risk"
              value={formatNumber(kpis.orders_at_risk_count)}
              detail={`At-risk quantity by unit: ${formatQuantityByUnit(kpis.potential_unfulfilled_units_by_unit)}. Excludes planned production.`}
              icon={AlertTriangle}
              tone={kpis.orders_at_risk_count > 0 ? "amber" : "green"}
            />
            <MetricCard
              label="Planned capacity utilization"
              value={kpis.production_capacity_utilization_pct == null ? "—" : `${formatNumber(kpis.production_capacity_utilization_pct)}%`}
              detail={kpis.production_capacity_utilization_run_code
                ? `Validated ${filters.horizon_days}-day plan ${kpis.production_capacity_utilization_run_code}; ${formatNumber(kpis.production_capacity_hours_horizon)} regular hours available.`
                : `No validated ${filters.horizon_days}-day plan in the selected date range; ${formatNumber(kpis.production_capacity_hours_horizon)} regular hours available.`}
              icon={Factory}
              tone="purple"
            />
            <MetricCard
              label="Inventory value"
              value="—"
              detail={`Raw materials ${formatCurrency(kpis.raw_material_inventory_value, kpis.currency)} · ${formatNumber(kpis.inventory_batch_count)} batches. Finished-goods cost basis is unavailable.`}
              icon={Boxes}
              tone="green"
            />
            <MetricCard
              label="Procurement expenditure"
              value={formatCurrency(kpis.procurement_expenditure, kpis.currency)}
              detail={kpis.purchase_order_commitments == null
                ? `Paid spend is not recorded. Filtered PO value is unavailable; undated PO value: ${formatCurrency(kpis.undated_procurement_value, kpis.currency)}.`
                : `Paid spend is not recorded. PO value: ${formatCurrency(kpis.purchase_order_commitments, kpis.currency)}; undated PO value: ${formatCurrency(kpis.undated_procurement_value, kpis.currency)}.`}
              icon={PackageSearch}
              tone="amber"
            />
          </div>
          <div className="dashboard-grid dashboard-overview">
            <Panel
              title="Operational health"
              className="dashboard-span-3"
              action={
                <StatusBadge tone={health?.status === "ok" ? "positive" : "warning"}>
                  {health?.status || "Checking"}
                </StatusBadge>
              }
            >
              {health ? (
                <div className="health-service-list dashboard-panel-body">
                  <div className="health-service">
                    <span className="health-service-name"><Activity size={14} /> API environment</span>
                    <StatusBadge tone={health.simulated_mode ? "warning" : "info"}>{health.environment}</StatusBadge>
                  </div>
                  <div className="health-service">
                    <span className="health-service-name"><Database size={14} /> PostgreSQL</span>
                    <StatusBadge tone={health.database.status === "up" ? "positive" : "critical"}>{health.database.status}</StatusBadge>
                  </div>
                  <div className="health-service">
                    <span className="health-service-name"><Activity size={14} /> Redis</span>
                    <StatusBadge tone={health.redis.status === "up" ? "positive" : "critical"}>{health.redis.status}</StatusBadge>
                  </div>
                  <div className="health-service">
                    <span className="health-service-name"><Database size={14} /> Data provenance</span>
                    <DataProvenanceBadge classification={kpis.data_classification} />
                  </div>
                  <div className="health-metric-note">
                    <div>Order fulfillment: unavailable; historical demand fulfillment: {kpis.historical_demand_fulfillment_rate_pct == null ? "—" : `${formatNumber(kpis.historical_demand_fulfillment_rate_pct)}% per product on average`}.</div>
                    <div>Minimum product stock coverage: {kpis.stock_coverage_days == null ? "—" : `${formatNumber(kpis.stock_coverage_days)} days`}.</div>
                    <div>Historical unfulfilled demand by unit: {formatQuantityByUnit(kpis.unfulfilled_demand_units_by_unit)}.</div>
                  </div>
                </div>
              ) : <EmptyState title="Service health unavailable" description="The health endpoint did not return status data." />}
            </Panel>

            <Panel
              title="Risk & alerts"
              className="dashboard-span-3"
              action={<StatusBadge tone={kpis.operational_alerts.length ? "warning" : "positive"}>{kpis.operational_alerts.length} active</StatusBadge>}
            >
              {kpis.operational_alerts.length === 0 ? (
                <EmptyState title="No active alerts" description="No operational alerts were returned by the backend." />
              ) : (
                <div className="alert-list dashboard-panel-body">
                  {kpis.operational_alerts.slice(0, 3).map((alert, index) => (
                    <AlertCard
                      key={`${alert.domain}-${index}`}
                      title={alert.title}
                      detail={alert.detail}
                      severity={alert.severity === "CRITICAL" ? "critical" : "warning"}
                    />
                  ))}
                </div>
              )}
            </Panel>

            <Panel
              title="Recent operational events"
              className="dashboard-span-3"
              action={<Link className="text-link" href="/optimization">View plans <ArrowUpRight size={13} /></Link>}
            >
              {runsLoading || scenariosLoading ? <LoadingState label="Loading activity" /> : recentEvents.length === 0 ? (
                <EmptyState title="No recent planning events" description="Optimization runs and simulations will appear here after you create them." />
              ) : (
                <div className="activity-list">
                  {recentEvents.slice(0, 3).map((event) => (
                    <div className="activity-row" key={event.id}>
                      <span className="activity-marker"><Activity size={13} /></span>
                      <div className="activity-copy">
                        <div className="activity-title">{event.title}</div>
                        <div className="activity-detail">{event.category} · {event.reference}</div>
                      </div>
                      <StatusBadge tone={statusTone(event.status)}>{event.status}</StatusBadge>
                    </div>
                  ))}
                </div>
              )}
            </Panel>

            <Panel
              title="AI-generated insights"
              className="dashboard-span-3"
              action={<StatusBadge tone="ai">Copilot</StatusBadge>}
            >
              <InsightCard
                title="No agent insight in this view"
                description="This panel only shows actual Copilot responses. Alerts and forecasts are not relabeled as AI-generated insights."
                href="/copilot"
                linkLabel="Open Knowledge Hub"
              />
            </Panel>
          </div>

          <div className="dashboard-grid dashboard-third-row">
            <Panel
              title="Optimization activity"
              className="dashboard-span-12"
              description="Persisted solver runs; no workflow events are synthesized."
              action={<Link className="text-link" href="/optimization">Optimization Lab <ArrowUpRight size={13} /></Link>}
            >
              {runsLoading ? <LoadingState label="Loading optimizer history" /> : !filteredRuns.length ? (
                <EmptyState
                  title={runs?.length ? "No optimization runs in this date range" : "No optimization runs yet"}
                  description={runs?.length ? "Adjust the date filters to include saved planning runs." : "Run the optimizer to create a plan and see its status here."}
                />
              ) : (
                <div className="workflow-list">
                  {filteredRuns.slice(0, 4).map((run) => (
                    <div className="dashboard-run" key={run.id}>
                      <div className="dashboard-run-name">{run.run_code} · {run.name}</div>
                      <StatusBadge tone={statusTone(run.status)}>{run.status}</StatusBadge>
                      <div className="dashboard-run-meta">{formatNumber(run.kpis.service_level_pct)}% service · {formatCurrency(run.cost_breakdown.total_cost)}</div>
                      <div className="dashboard-run-meta">{new Date(run.created_at).toLocaleString()}</div>
                    </div>
                  ))}
                </div>
              )}
            </Panel>
          </div>
        </>
      )}
    </div>
  );
}

function DemandContent({
  data,
  isLoading,
  error,
}: {
  data: Awaited<ReturnType<typeof fetchDemandAnalysis>> | undefined;
  isLoading: boolean;
  error: unknown;
}) {
  if (isLoading) return <LoadingMessage />;
  const chartUnit = data?.products[0]?.unit;
  const chartProducts = data?.products
    .filter((product) => product.unit === chartUnit)
    .slice(0, 5)
    .map((product) => product.product_code) || [];
  return (
    <div className="space-y-5">
      <ErrorMessage error={error} />
      {data && (
        <>
          <Panel
            title={`Demand history · ${data.horizon_days}-day horizon · ${chartUnit || "product units"}`}
            action={<DataProvenanceBadge classification={data.data_classification} />}
          >
            {data.history_series.length === 0 ? (
              <EmptyState>No demand history is available yet. Import the simulated dataset.</EmptyState>
            ) : (
              <ChartFrame className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={data.history_series}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#303030" />
                    <XAxis dataKey="date" tick={{ fill: "#929292", fontSize: 10 }} axisLine={{ stroke: "#383838" }} tickLine={false} />
                    <YAxis tick={{ fill: "#929292", fontSize: 10 }} axisLine={false} tickLine={false} />
                    <Tooltip contentStyle={{ background: "#171717", border: "1px solid #383838", borderRadius: 7, color: "#f0f0f0", fontSize: 10 }} labelStyle={{ color: "#bdbdbd" }} />
                    <Legend wrapperStyle={{ fontSize: 10, color: "#bdbdbd" }} />
                    {chartProducts.map((product, index) => (
                        <Line key={product} type="monotone" dataKey={product} dot={false} stroke={["#f0f0f0", "#c7c7c7", "#999999", "#727272", "#4f4f4f"][index]} strokeWidth={2} />
                    ))}
                  </LineChart>
                </ResponsiveContainer>
              </ChartFrame>
            )}
          </Panel>
          <Panel title="Product-level forecast and stockout risk">
            {data.products.length === 0 ? (
              <EmptyState>No product forecasts were returned.</EmptyState>
            ) : (
              <DataTable headers={["Product", "7-day forecast", "Stock cover", "Open orders", "Available stock", "Risk", "Anomalies"]}>
                {data.products.map((product) => (
                  <tr key={product.product_code}>
                    <td className="px-3 py-3"><div className="font-medium">{product.product_code}</div><div className="text-xs text-slate-500">{product.product_name} · {product.unit}</div></td>
                    <td className="px-3 py-3">{formatNumber(product.forecast_7d_total)}</td>
                    <td className="px-3 py-3">{formatNumber(product.stock_coverage_days)} days</td>
                    <td className="px-3 py-3">{formatNumber(product.open_order_units)}</td>
                    <td className="px-3 py-3">{formatNumber(product.available_stock_units)}</td>
                    <td className="px-3 py-3"><span className={`rounded-full px-2 py-1 text-xs font-semibold ${product.stockout_risk === "HIGH" ? "bg-rose-100 text-rose-700" : product.stockout_risk === "MEDIUM" ? "bg-amber-100 text-amber-800" : "bg-emerald-100 text-emerald-700"}`}>{product.stockout_risk}</span></td>
                    <td className="px-3 py-3">{formatNumber(product.anomalies_detected)}{product.insufficient_history ? " · limited history" : ""}</td>
                  </tr>
                ))}
              </DataTable>
            )}
          </Panel>
        </>
      )}
    </div>
  );
}

function ProcurementContent({
  data,
  isLoading,
  error,
}: {
  data: Awaited<ReturnType<typeof fetchProcurement>> | undefined;
  isLoading: boolean;
  error: unknown;
}) {
  if (isLoading) return <LoadingMessage />;
  return (
    <div className="space-y-5">
      <ErrorMessage error={error} />
      {data && (
        <>
          <Panel title="Supplier-material contracts" action={<DataProvenanceBadge classification={data.data_classification} />}>
            {data.contracts.length === 0 ? <EmptyState>No supplier contracts are loaded.</EmptyState> : (
              <DataTable headers={["Supplier", "Material", "Unit price", "Lead time", "MOQ", "Reliability"]}>
                {data.contracts.map((contract, index) => (
                  <tr key={`${contract.supplier_code}-${contract.raw_material_code}-${index}`}>
                    <td className="px-3 py-3"><div className="font-medium">{contract.supplier_code} · {contract.supplier_name}</div><div className="text-xs text-slate-500">{contract.region}{contract.is_preferred ? " · Preferred" : ""}</div></td>
                    <td className="px-3 py-3">{contract.raw_material_code}<div className="text-xs text-slate-500">{contract.raw_material_name}</div></td>
                    <td className="px-3 py-3">{formatCurrency(contract.unit_price)} / {contract.unit}</td>
                    <td className="px-3 py-3">{formatNumber(contract.lead_time_days)} days</td>
                    <td className="px-3 py-3">{formatNumber(contract.moq)}</td>
                    <td className="px-3 py-3">{formatNumber(contract.reliability_score * 100)}%</td>
                  </tr>
                ))}
              </DataTable>
            )}
          </Panel>
          <Panel title="In-transit purchase orders">
            {data.in_transit_pos.length === 0 ? <EmptyState>No in-transit purchase orders were returned.</EmptyState> : (
              <DataTable headers={["PO", "Supplier", "Material", "Quantity", "Arrival day", "Status"]}>
                {data.in_transit_pos.map((po) => (
                  <tr key={po.po_code}>
                    <td className="px-3 py-3 font-medium">{po.po_code}</td><td className="px-3 py-3">{po.supplier_code}</td><td className="px-3 py-3">{po.raw_material_code}</td><td className="px-3 py-3">{formatNumber(po.quantity)}</td><td className="px-3 py-3">{po.expected_arrival_period_index + 1}</td><td className="px-3 py-3">{po.status}</td>
                  </tr>
                ))}
              </DataTable>
            )}
          </Panel>
        </>
      )}
    </div>
  );
}

function ProductionContent({
  data,
  isLoading,
  error,
}: {
  data: Awaited<ReturnType<typeof fetchProduction>> | undefined;
  isLoading: boolean;
  error: unknown;
}) {
  if (isLoading) return <LoadingMessage />;
  return (
    <div className="space-y-5">
      <ErrorMessage error={error} />
      {data && (
        <>
          <Panel title="Production-line capacity" action={<DataProvenanceBadge classification={data.data_classification} />}>
            {data.lines.length === 0 ? <EmptyState>No production lines are loaded.</EmptyState> : (
              <DataTable headers={["Line", "Type", "Regular hours/day", "Overtime capacity", "Overtime cost", "Status"]}>
                {data.lines.map((line) => (
                  <tr key={line.code}>
                    <td className="px-3 py-3"><div className="font-medium">{line.code}</div><div className="text-xs text-slate-500">{line.name}</div></td><td className="px-3 py-3">{line.line_type}</td><td className="px-3 py-3">{formatNumber(line.regular_hours_per_day)}</td><td className="px-3 py-3">{formatNumber(line.max_overtime_hours_per_day)} h</td><td className="px-3 py-3">{formatCurrency(line.overtime_cost_per_hour)}/h</td><td className="px-3 py-3">{line.is_active ? "Active" : "Unavailable"}</td>
                  </tr>
                ))}
              </DataTable>
            )}
          </Panel>
          <Panel title="Line-product capabilities">
            {data.capabilities.length === 0 ? <EmptyState>No line-product capabilities are loaded.</EmptyState> : (
              <DataTable headers={["Line", "Product", "Rate/hour", "Unit cost", "Setup cost"]}>
                {data.capabilities.map((capability) => (
                  <tr key={`${capability.line_code}-${capability.product_code}`}>
                    <td className="px-3 py-3 font-medium">{capability.line_code}</td><td className="px-3 py-3">{capability.product_code} · {capability.product_name}</td><td className="px-3 py-3">{formatNumber(capability.production_rate_per_hour)}</td><td className="px-3 py-3">{formatCurrency(capability.production_cost_per_unit)}</td><td className="px-3 py-3">{formatCurrency(capability.setup_cost)}</td>
                  </tr>
                ))}
              </DataTable>
            )}
          </Panel>
        </>
      )}
    </div>
  );
}

function InventoryContent({
  data,
  isLoading,
  error,
}: {
  data: Awaited<ReturnType<typeof fetchInventory>> | undefined;
  isLoading: boolean;
  error: unknown;
}) {
  if (isLoading) return <LoadingMessage />;
  return (
    <div className="space-y-5">
      <ErrorMessage error={error} />
      {data && (
        <>
          <Panel title="Storage-zone utilization" action={<DataProvenanceBadge classification={data.data_classification} />}>
            {data.zones.length === 0 ? <EmptyState>No storage zones are loaded.</EmptyState> : (
              <ChartFrame className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.zones}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#303030" />
                    <XAxis dataKey="zone_code" tick={{ fill: "#929292", fontSize: 10 }} axisLine={{ stroke: "#383838" }} tickLine={false} />
                    <YAxis unit="%" tick={{ fill: "#929292", fontSize: 10 }} axisLine={false} tickLine={false} />
                    <Tooltip contentStyle={{ background: "#171717", border: "1px solid #383838", borderRadius: 7, color: "#f0f0f0", fontSize: 10 }} labelStyle={{ color: "#bdbdbd" }} />
                    <Bar dataKey="utilization_pct" name="Utilization" fill="#c7c7c7" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </ChartFrame>
            )}
          </Panel>
          <Panel title="Inventory batches">
            {data.batches.length === 0 ? <EmptyState>No inventory batches are loaded.</EmptyState> : (
              <DataTable headers={["Batch", "Item", "Warehouse", "Quantity", "Condition", "Expires in", "Status"]}>
                {data.batches.map((batch) => (
                  <tr key={batch.batch_code}>
                    <td className="px-3 py-3 font-medium">{batch.batch_code}</td><td className="px-3 py-3">{batch.item_code}<div className="text-xs text-slate-500">{batch.item_name}</div></td><td className="px-3 py-3">{batch.warehouse_code}</td><td className="px-3 py-3">{formatNumber(batch.quantity)} {batch.unit}</td><td className="px-3 py-3">{batch.storage_condition}</td><td className={`px-3 py-3 ${batch.days_until_expiry <= 7 ? "font-semibold text-amber-700" : ""}`}>{formatNumber(batch.days_until_expiry)} days</td><td className="px-3 py-3">{batch.status}</td>
                  </tr>
                ))}
              </DataTable>
            )}
          </Panel>
        </>
      )}
    </div>
  );
}

function OptimizationContent({
  runs,
  isLoading,
  error,
  onCompare,
  comparison,
  comparing,
  compareError,
  onSensitivity,
  sensitivity,
  analyzingSensitivity,
  sensitivityError,
}: {
  runs: Awaited<ReturnType<typeof fetchOptimizationRuns>> | undefined;
  isLoading: boolean;
  error: unknown;
  onCompare: (input: Parameters<typeof compareOptimizationStrategies>[0]) => void;
  comparison: OptimizationComparison | undefined;
  comparing: boolean;
  compareError: unknown;
  onSensitivity: (input: Parameters<typeof runOptimizationSensitivity>[0]) => void;
  sensitivity: OptimizationSensitivity | undefined;
  analyzingSensitivity: boolean;
  sensitivityError: unknown;
}) {
  const [strategy, setStrategy] = useState<OptimizationStrategy>("COST");
  const [horizonDays, setHorizonDays] = useState(7);
  const [minimumService, setMinimumService] = useState(95);
  const [assumption, setAssumption] = useState("none");
  const [assumptionCode, setAssumptionCode] = useState("ALL");
  const [assumptionValue, setAssumptionValue] = useState(1.2);
  const strategies: OptimizationStrategy[] = ["COST", "FULFILLMENT", "INVENTORY", "RISK"];
  const isRunning = comparing || analyzingSensitivity;

  const getAssumptions = (): OptimizationAssumptions | undefined => {
    if (assumption === "none") return undefined;
    const value = Number(assumptionValue);
    if (!Number.isFinite(value) || value <= 0) return undefined;
    const code = assumptionCode.trim();
    switch (assumption) {
      case "demand":
        return { demand_multiplier: value };
      case "budget":
        return { budget_multiplier: value };
      case "price":
        return { material_price_multiplier: { [code || "ALL"]: value } };
      case "lead_time":
        return code && Number.isInteger(value)
          ? { supplier_lead_time_delta: { [code]: value } }
          : undefined;
      case "capacity":
        return { production_capacity_multiplier: value };
      case "availability":
        return { raw_material_availability_multiplier: value };
      case "product_inventory":
        return code ? { minimum_ending_inventory_by_product: { [code]: value } } : undefined;
      case "material_inventory":
        return code ? { minimum_ending_inventory_by_material: { [code]: value } } : undefined;
      default:
        return undefined;
    }
  };

  const runComparison = (selected: OptimizationStrategy[]) => {
    onCompare({
      name: `${horizonDays}-day ${selected.length === 1 ? selected[0].toLowerCase() : "strategy"} plan`,
      horizon_days: horizonDays,
      strategies: selected,
      minimum_service_level_pct: minimumService,
      assumptions: getAssumptions(),
    });
  };

  const runSensitivity = () => {
    const assumptions = getAssumptions();
    if (!assumptions) return;
    onSensitivity({
      name: `${horizonDays}-day ${strategy.toLowerCase()} sensitivity`,
      horizon_days: horizonDays,
      strategy,
      minimum_service_level_pct: minimumService,
      assumptions,
    });
  };

  const exportResults = () => {
    if (!comparison?.results.length) return;
    const columns = [
      "strategy",
      "status",
      "objective_value",
      "objective_units",
      "total_cost",
      "procurement_cost",
      "production_cost",
      "holding_cost",
      "service_level_pct",
      "unfulfilled_units",
      "expired_units",
      "capacity_utilization_pct",
      "constraint_violations",
      "solve_time_seconds",
      "pareto_optimal",
    ];
    const rows = comparison.results.map((run) => [
      run.objective_strategy,
      run.status,
      run.objective_value,
      run.objective_units,
      run.cost_breakdown.total_cost,
      run.cost_breakdown.procurement_cost,
      run.cost_breakdown.production_cost,
      run.kpis.inventory_holding_cost,
      run.kpis.service_level_pct,
      run.kpis.unfulfilled_units,
      run.kpis.total_expired_units,
      run.kpis.avg_line_utilization_pct,
      run.validation_report.violations.length,
      run.solve_time_seconds,
      comparison.pareto_frontier.includes(run.run_code),
    ]);
    const csv = [columns, ...rows]
      .map((row) => row.map((value) => `"${String(value ?? "").replaceAll('"', '""')}"`).join(","))
      .join("\r\n");
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `optimization-${comparison.comparison_id}.csv`;
    anchor.click();
    URL.revokeObjectURL(url);
  };

  if (isLoading) return <LoadingMessage />;
  return (
    <div className="space-y-5">
      <Panel title="Optimization Lab">
        <p className="text-sm text-slate-600">
          Compare strategies on one operational snapshot. Cost and risk exposure are currency-valued,
          fulfillment is measured in units, and inventory reports horizon holding cost; objective
          values are not interchangeable. Every strategy retains the hard operating constraints.
        </p>
        <form
          className="mt-4 grid gap-4 md:grid-cols-2 xl:grid-cols-4"
          onSubmit={(event) => {
            event.preventDefault();
            runComparison([strategy]);
          }}
        >
          <label className="text-sm font-medium text-slate-700">
            Objective strategy
            <select className="form-control mt-1" value={strategy} onChange={(event) => setStrategy(event.target.value as OptimizationStrategy)}>
              <option value="COST">Cost minimization (currency)</option>
              <option value="FULFILLMENT">Fulfillment maximization (units)</option>
              <option value="INVENTORY">Inventory carrying cost (currency / horizon)</option>
              <option value="RISK">Risk exposure minimization (currency proxy)</option>
            </select>
          </label>
          <label className="text-sm font-medium text-slate-700">
            Planning horizon
            <select className="form-control mt-1" value={horizonDays} onChange={(event) => setHorizonDays(Number(event.target.value))}>
              {[7, 14, 30].map((days) => <option key={days} value={days}>{days} days</option>)}
            </select>
          </label>
          <label className="text-sm font-medium text-slate-700">
            Minimum fulfillment
            <input className="form-control mt-1" type="number" min={0} max={100} step={1} value={minimumService} onChange={(event) => setMinimumService(Number(event.target.value))} />
          </label>
          <label className="text-sm font-medium text-slate-700">
            Sensitivity assumption
            <select className="form-control mt-1" value={assumption} onChange={(event) => setAssumption(event.target.value)}>
              <option value="none">Recorded baseline</option>
              <option value="demand">Demand multiplier</option>
              <option value="budget">Purchasing budget multiplier</option>
              <option value="price">Material price multiplier</option>
              <option value="lead_time">Supplier lead-time increase (days)</option>
              <option value="capacity">Production capacity multiplier</option>
              <option value="availability">Raw-material availability multiplier</option>
              <option value="product_inventory">Minimum ending product stock (units)</option>
              <option value="material_inventory">Minimum ending material stock (units)</option>
            </select>
          </label>
          {assumption !== "none" && (
            <>
              {(assumption === "price" || assumption === "lead_time" || assumption.endsWith("_inventory")) && (
                <label className="text-sm font-medium text-slate-700">
                  {assumption === "lead_time" ? "Supplier code" : assumption.endsWith("_inventory") ? "Item code" : "Material code (ALL for all)"}
                  <input className="form-control mt-1" value={assumptionCode} onChange={(event) => setAssumptionCode(event.target.value)} />
                </label>
              )}
              <label className="text-sm font-medium text-slate-700">
                {assumption === "lead_time" ? "Additional days" : assumption.endsWith("_inventory") ? "Minimum ending quantity" : "Multiplier"}
                <input className="form-control mt-1" type="number" min={assumption === "lead_time" ? 1 : 0.01} step={assumption === "lead_time" || assumption.endsWith("_inventory") ? 1 : 0.05} value={assumptionValue} onChange={(event) => setAssumptionValue(Number(event.target.value))} />
              </label>
            </>
          )}
          <div className="flex flex-wrap items-end gap-2 md:col-span-2 xl:col-span-4">
            <button className="button-primary" type="submit" disabled={isRunning}>
              {comparing ? "Solving…" : "Run selected strategy"}
            </button>
            <button className="button-secondary" type="button" disabled={isRunning} onClick={() => runComparison(strategies)}>
              Compare all strategies
            </button>
            <button className="button-secondary" type="button" disabled={isRunning || !getAssumptions()} onClick={runSensitivity}>
              {analyzingSensitivity ? "Analyzing…" : "Run baseline sensitivity"}
            </button>
          </div>
        </form>
        <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm text-slate-600">
          <strong className="text-slate-800">Hard-constraint summary:</strong> purchase budget,
          supplier MOQ and daily limits, BOM material balances and lead times, production hours,
          storage compatibility/capacity, expiration of eligible starting lots, delivery deadlines,
          and the configured minimum service and ending-stock requirements.
        </div>
        <div className="mt-3"><ErrorMessage error={compareError || sensitivityError || error} /></div>
      </Panel>

      {comparison && (
        <Panel title="Strategy comparison" action={
          <button className="button-secondary" type="button" onClick={exportResults}>Export CSV</button>
        }>
          <p className="mb-3 text-xs text-slate-500">
            Pareto dimensions: {comparison.pareto_dimensions.join(" · ") || "none"}.
            Infeasible, unknown, and independently invalid runs are excluded from the frontier.
          </p>
          <DataTable headers={["Strategy", "Objective (units)", "Total cost", "Procurement", "Production", "Holding", "Fulfillment", "Unfulfilled", "Expired", "Capacity", "Violations", "Runtime", "Status", "Pareto"]}>
            {comparison.results.map((run) => (
              <tr key={run.id}>
                <td className="px-3 py-3 font-medium">{run.objective_strategy}</td>
                <td className="px-3 py-3">{formatNumber(run.objective_value)} <span className="text-xs text-slate-500">{run.objective_units}</span></td>
                <td className="px-3 py-3">{formatCurrency(run.cost_breakdown.total_cost)}</td>
                <td className="px-3 py-3">{formatCurrency(run.cost_breakdown.procurement_cost)}</td>
                <td className="px-3 py-3">{formatCurrency(run.cost_breakdown.production_cost)}</td>
                <td className="px-3 py-3">{formatCurrency(run.kpis.inventory_holding_cost)}</td>
                <td className="px-3 py-3">{formatNumber(run.kpis.service_level_pct)}%</td>
                <td className="px-3 py-3">{formatNumber(run.kpis.unfulfilled_units)}</td>
                <td className="px-3 py-3">{formatNumber(run.kpis.total_expired_units)}</td>
                <td className="px-3 py-3">{formatNumber(run.kpis.avg_line_utilization_pct)}%</td>
                <td className="px-3 py-3">{run.validation_report.violations.length}</td>
                <td className="px-3 py-3">{formatNumber(run.solve_time_seconds)}s</td>
                <td className="px-3 py-3"><StatusBadge tone={optimizationStatusTone(run.status)}>{run.status}</StatusBadge></td>
                <td className="px-3 py-3">{comparison.pareto_frontier.includes(run.run_code) ? "Yes" : "—"}</td>
              </tr>
            ))}
          </DataTable>
          {comparison.results.map((run) => (
            <details className="mt-4 rounded-lg border border-slate-200 p-3" key={run.id}>
              <summary className="cursor-pointer font-medium">{run.run_code} · {run.objective_strategy} plan details</summary>
              {!run.validation_report.is_valid && (
                <ul className="mt-3 list-disc pl-5 text-sm text-rose-700">
                  {run.validation_report.violations.map((violation) => <li key={violation}>{violation}</li>)}
                </ul>
              )}
              <div className="mt-3 grid gap-4 xl:grid-cols-3">
                <PlanTable title="Procurement plan" headers={["Arrival day", "Supplier", "Material", "Quantity", "Cost"]} rows={run.procurement_plan.map((item, index) => <tr key={`${item.supplier_code}-${item.raw_material_code}-${item.order_period_index}-${index}`}><td className="px-2 py-2">{item.arrival_period_index + 1}</td><td className="px-2 py-2">{item.supplier_code}</td><td className="px-2 py-2">{item.raw_material_code}</td><td className="px-2 py-2">{formatNumber(item.quantity)}</td><td className="px-2 py-2">{formatCurrency(item.total_cost)}</td></tr>)} />
                <PlanTable title="Production schedule" headers={["Day", "Line", "Product", "Quantity", "Hours"]} rows={run.production_plan.map((item, index) => <tr key={`${item.line_code}-${item.product_code}-${item.period_index}-${index}`}><td className="px-2 py-2">{item.period_index + 1}</td><td className="px-2 py-2">{item.line_code}</td><td className="px-2 py-2">{item.product_code}</td><td className="px-2 py-2">{formatNumber(item.quantity)}</td><td className="px-2 py-2">{formatNumber(item.hours_used)}</td></tr>)} />
                <PlanTable title="Inventory projections" headers={["Day", "Warehouse", "Type", "Item", "Ending", "Expired"]} rows={run.inventory_trajectory.map((item, index) => <tr key={`${item.item_type}-${item.item_code}-${item.warehouse_code}-${item.period_index}-${index}`}><td className="px-2 py-2">{item.period_index + 1}</td><td className="px-2 py-2">{item.warehouse_code}</td><td className="px-2 py-2">{item.item_type}</td><td className="px-2 py-2">{item.item_code}</td><td className="px-2 py-2">{formatNumber(item.ending_quantity)}</td><td className="px-2 py-2">{formatNumber(item.expired_quantity)}</td></tr>)} />
              </div>
              <dl className="mt-3 grid gap-2 text-sm sm:grid-cols-2 xl:grid-cols-4">
                {Object.entries(run.cost_breakdown).map(([name, value]) => (
                  <div className="rounded border border-slate-200 p-2" key={name}>
                    <dt className="text-xs capitalize text-slate-500">{name.replaceAll("_", " ")}</dt>
                    <dd className="font-medium">{formatCurrency(value)}</dd>
                  </div>
                ))}
              </dl>
            </details>
          ))}
        </Panel>
      )}

      {sensitivity && (
        <Panel title={`Sensitivity: ${sensitivity.strategy}`}>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {Object.entries(sensitivity.deltas).map(([name, value]) => (
              <div className="rounded-lg border border-slate-200 p-3" key={name}>
                <div className="text-xs capitalize text-slate-500">{name.replaceAll("_", " ")}</div>
                <div className="mt-1 font-semibold">{formatNumber(value)}</div>
              </div>
            ))}
          </div>
          <p className="mt-3 text-xs text-slate-500">
            Deltas are adjusted case minus baseline. Run codes: {sensitivity.baseline.run_code} → {sensitivity.adjusted.run_code}.
            Review both statuses and validation reports before interpreting a delta.
          </p>
        </Panel>
      )}

      <Panel title="Recent optimization runs">
        {runs && runs.length > 0 ? (
          <DataTable headers={["Run", "Strategy", "Objective", "Status", "Service level", "Cost", "Runtime", "Created"]}>
            {runs.map((run) => <tr key={run.id}><td className="px-3 py-3 font-medium">{run.run_code}</td><td className="px-3 py-3">{run.objective_strategy}</td><td className="px-3 py-3">{formatNumber(run.objective_value)} {run.objective_units}</td><td className="px-3 py-3">{run.status}</td><td className="px-3 py-3">{formatNumber(run.kpis.service_level_pct)}%</td><td className="px-3 py-3">{formatCurrency(run.cost_breakdown.total_cost)}</td><td className="px-3 py-3">{formatNumber(run.solve_time_seconds)}s</td><td className="px-3 py-3">{new Date(run.created_at).toLocaleString()}</td></tr>)}
          </DataTable>
        ) : <EmptyState>No saved optimization runs yet.</EmptyState>}
      </Panel>
    </div>
  );
}

type ScenarioAssumption =
  | "supplier-delay"
  | "budget-cut"
  | "price-increase"
  | "demand-increase"
  | "line-outage";

function ScenarioContent({
  runs,
  scenarios,
  procurement,
  production,
  runsLoading,
  scenariosLoading,
  error,
  onCreate,
  creating,
  createError,
  created,
}: {
  runs: Awaited<ReturnType<typeof fetchOptimizationRuns>> | undefined;
  scenarios: Awaited<ReturnType<typeof fetchScenarios>> | undefined;
  procurement: Awaited<ReturnType<typeof fetchProcurement>> | undefined;
  production: Awaited<ReturnType<typeof fetchProduction>> | undefined;
  runsLoading: boolean;
  scenariosLoading: boolean;
  error: unknown;
  onCreate: (input: { name: string; baseline_run_id: number; overrides: Record<string, unknown> }) => void;
  creating: boolean;
  createError: unknown;
  created: Awaited<ReturnType<typeof createScenario>> | undefined;
}) {
  const [baselineId, setBaselineId] = useState("");
  const [assumption, setAssumption] = useState<ScenarioAssumption>("supplier-delay");
  const [assumptionCode, setAssumptionCode] = useState("");
  const [value, setValue] = useState("2");

  const validRuns = useMemo(
    () => (runs || []).filter((run) => run.scenario_id === null && ["OPTIMAL", "FEASIBLE"].includes(run.status)),
    [runs],
  );
  useEffect(() => {
    if (!baselineId && validRuns.length > 0) setBaselineId(String(validRuns[0].id));
  }, [baselineId, validRuns]);
  useEffect(() => {
    const firstCode = assumption === "line-outage"
      ? production?.lines[0]?.code
      : procurement?.contracts[0]?.supplier_code;
    if (firstCode && !assumptionCode) setAssumptionCode(firstCode);
  }, [assumption, assumptionCode, procurement, production]);

  if (runsLoading || scenariosLoading) return <LoadingMessage />;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const numericValue = Number(value);
    if (!Number.isFinite(numericValue) || numericValue <= 0 || !baselineId) return;
    let overrides: Record<string, unknown>;
    if (assumption === "supplier-delay") {
      overrides = { supplier_lead_time_delta: { [assumptionCode]: numericValue } };
    } else if (assumption === "budget-cut") {
      overrides = { budget_multiplier: 1 - Math.min(numericValue, 99) / 100 };
    } else if (assumption === "price-increase") {
      overrides = { material_price_multiplier: { ALL: 1 + numericValue / 100 } };
    } else if (assumption === "demand-increase") {
      overrides = { demand_multiplier: 1 + numericValue / 100 };
    } else {
      overrides = { disabled_lines: [assumptionCode] };
    }
    onCreate({
      name: `${assumption.replace("-", " ")} scenario`,
      baseline_run_id: Number(baselineId),
      overrides,
    });
  }

  return (
    <div className="space-y-5">
      <Panel title="Create an isolated what-if scenario">
        {validRuns.length === 0 ? (
          <EmptyState>Run an optimization first. A feasible baseline is required before scenario comparison.</EmptyState>
        ) : (
          <form onSubmit={submit} className="grid gap-4 md:grid-cols-2">
            <label className="text-sm font-medium text-slate-700">Baseline optimization run
              <select className="form-control mt-1" value={baselineId} onChange={(event) => setBaselineId(event.target.value)} required>
                {validRuns.map((run) => <option key={run.id} value={run.id}>{run.run_code} · {run.name}</option>)}
              </select>
            </label>
            <label className="text-sm font-medium text-slate-700">Disruption type
              <select className="form-control mt-1" value={assumption} onChange={(event) => { setAssumption(event.target.value as ScenarioAssumption); setAssumptionCode(""); setValue(event.target.value === "supplier-delay" ? "2" : "20"); }}>
                <option value="supplier-delay">Supplier delay (days)</option>
                <option value="budget-cut">Purchasing budget cut (%)</option>
                <option value="price-increase">Material price increase (%)</option>
                <option value="demand-increase">Demand increase (%)</option>
                <option value="line-outage">Production line outage</option>
              </select>
            </label>
            {(assumption === "supplier-delay" || assumption === "line-outage") && (
              <label className="text-sm font-medium text-slate-700">{assumption === "supplier-delay" ? "Supplier" : "Production line"}
                <select className="form-control mt-1" value={assumptionCode} onChange={(event) => setAssumptionCode(event.target.value)} required>
                  {(assumption === "supplier-delay"
                    ? Array.from(new Map((procurement?.contracts || []).map((contract) => [contract.supplier_code, contract])).values()).map((contract) => ({ code: contract.supplier_code, name: contract.supplier_name }))
                    : (production?.lines || []).map((line) => ({ code: line.code, name: line.name }))
                  ).map((item) => <option key={item.code} value={item.code}>{item.code} · {item.name}</option>)}
                </select>
              </label>
            )}
            {assumption !== "line-outage" && (
              <label className="text-sm font-medium text-slate-700">{assumption === "supplier-delay" ? "Delay in days" : "Change (%)"}
                <input className="form-control mt-1" type="number" min={assumption === "supplier-delay" ? 1 : 1} max={assumption === "budget-cut" ? 99 : undefined} step={assumption === "supplier-delay" ? 1 : 0.1} value={value} onChange={(event) => setValue(event.target.value)} required />
              </label>
            )}
            <div className="md:col-span-2">
              <button className="button-primary" type="submit" disabled={creating || validRuns.length === 0}>
                {creating ? "Re-optimizing…" : "Create and compare scenario"}
              </button>
              <ErrorMessage error={error || createError} />
            </div>
          </form>
        )}
        {created?.comparison && (
          <div className="mt-5 rounded-lg border border-indigo-200 bg-indigo-50 p-4">
            <div className="font-semibold text-indigo-950">{created.name} · scenario #{created.id}</div>
            <div className="mt-3 grid gap-3 sm:grid-cols-3">
              <div><div className="text-xs text-indigo-800">Cost delta</div><div className="font-semibold">{formatCurrency(created.comparison.total_cost_delta)}</div></div>
              <div><div className="text-xs text-indigo-800">Service-level delta</div><div className="font-semibold">{formatNumber(created.comparison.service_level_delta_pct)} pp</div></div>
              <div><div className="text-xs text-indigo-800">Solver status</div><div className="font-semibold">{created.comparison.scenario_status}</div></div>
            </div>
          </div>
        )}
      </Panel>
      <Panel title="Saved scenario history">
        {scenarios && scenarios.length > 0 ? (
          <DataTable headers={["Scenario", "Baseline", "Status", "Cost delta", "Service delta", "Created"]}>
            {scenarios.map((scenario) => <tr key={scenario.id}><td className="px-3 py-3"><div className="font-medium">{scenario.name}</div><div className="text-xs text-slate-500">{scenario.description}</div></td><td className="px-3 py-3">#{scenario.baseline_run_id}</td><td className="px-3 py-3">{scenario.status}{scenario.failure_reason ? <div className="text-xs text-rose-700">{scenario.failure_reason}</div> : null}</td><td className="px-3 py-3">{scenario.comparison ? formatCurrency(scenario.comparison.total_cost_delta) : "—"}</td><td className="px-3 py-3">{scenario.comparison ? `${formatNumber(scenario.comparison.service_level_delta_pct)} pp` : "—"}</td><td className="px-3 py-3">{new Date(scenario.created_at).toLocaleString()}</td></tr>)}
          </DataTable>
        ) : <EmptyState>No scenarios have been saved.</EmptyState>}
      </Panel>
    </div>
  );
}

function CopilotContent({
  status,
  statusLoading,
  statusError,
  onSend,
  sending,
  sendError,
  response,
  onIngest,
  ingesting,
  ingestError,
  ingestedCount,
}: {
  status: Awaited<ReturnType<typeof fetchCopilotStatus>> | undefined;
  statusLoading: boolean;
  statusError: unknown;
  onSend: (query: string) => void;
  sending: boolean;
  sendError: unknown;
  response: AgentResponse | undefined;
  onIngest: () => void;
  ingesting: boolean;
  ingestError: unknown;
  ingestedCount: number | undefined;
}) {
  const [query, setQuery] = useState("");
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (query.trim().length >= 2) onSend(query.trim());
  }
  return (
    <div className="space-y-5">
      <Panel title="Local model status">
        {statusLoading ? <LoadingMessage /> : status ? (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div><div className="font-medium">{status.model}</div><div className="mt-1 text-sm text-slate-600">{status.detail}</div></div>
              <span className={`rounded-full px-3 py-1 text-xs font-bold ${status.available && status.model_available ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-800"}`}>{status.available && status.model_available ? "READY" : "UNAVAILABLE"}</span>
            </div>
            <div className="border-t border-slate-100 pt-3">
              <p className="mb-2 text-xs text-slate-600">Index the bundled simulated SOPs locally before asking policy questions.</p>
              <button className="button-primary" onClick={onIngest} disabled={ingesting}>{ingesting ? "Indexing documents…" : "Index synthetic SOPs"}</button>
              {ingestedCount !== undefined && <span className="ml-3 text-xs text-emerald-700">{ingestedCount} documents indexed.</span>}
              <div className="mt-2"><ErrorMessage error={ingestError} /></div>
            </div>
          </div>
        ) : <ErrorMessage error={statusError} />}
      </Panel>
      <Panel title="Ask the operations copilot">
        <form onSubmit={submit} className="space-y-3">
          <label htmlFor="copilot-query" className="text-sm font-medium text-slate-700">Question</label>
          <textarea id="copilot-query" className="form-control min-h-28" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="What temperature range does the cold-chain SOP require?" minLength={2} maxLength={4000} required />
          <button className="button-primary" disabled={sending || query.trim().length < 2}>{sending ? "Working…" : "Ask locally"}</button>
          <ErrorMessage error={sendError} />
        </form>
        {response && (
          <div className="mt-5 space-y-4 border-t border-slate-200 pt-4">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-semibold uppercase text-slate-700">{response.intent}</span>
              <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${response.status === "completed" ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-800"}`}>{response.status.replace("_", " ")}</span>
            </div>
            <p className="whitespace-pre-wrap text-sm leading-6 text-slate-800">{response.answer}</p>
            {response.citations.length > 0 && <div><h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Sources</h3><ul className="mt-2 space-y-1">{response.citations.map((citation, index) => <li key={`${citation.document_id}-${index}`} className="text-xs text-slate-600">{citation.document_id} · {citation.filename} · v{citation.version} · {citation.page_or_section}</li>)}</ul></div>}
            {response.warnings.length > 0 && <ul className="list-disc space-y-1 pl-5 text-xs text-amber-800">{response.warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul>}
            <details className="rounded-lg bg-slate-50 p-3">
              <summary className="cursor-pointer text-xs font-semibold text-slate-700">Tool result and execution trace</summary>
              <pre className="mt-3 max-h-80 overflow-auto whitespace-pre-wrap break-words text-[11px] text-slate-600">{JSON.stringify({ tool_name: response.tool_name, tool_result: response.tool_result, execution_trace: response.execution_trace }, null, 2)}</pre>
            </details>
          </div>
        )}
      </Panel>
    </div>
  );
}

function GovernanceContent() {
  const queryClient = useQueryClient();
  const [approverTokenInput, setApproverTokenInput] = useState("");
  const [approverToken, setApproverToken] = useState("");
  const [requestedBy, setRequestedBy] = useState("operator");
  const [requestReason, setRequestReason] = useState("");
  const [selectedRunId, setSelectedRunId] = useState("");
  const [decisionReason, setDecisionReason] = useState("");
  const [pendingDecision, setPendingDecision] = useState<{
    approvalId: number;
    decision: "APPROVED" | "REJECTED";
  } | null>(null);
  const status = useQuery({
    queryKey: ["governance", "status"],
    queryFn: fetchGovernanceStatus,
  });
  const runs = useQuery({
    queryKey: ["optimization", "runs"],
    queryFn: fetchOptimizationRuns,
  });
  const authEnabled = Boolean(status.data?.approvals_enabled && approverToken.length >= 32);
  const approvals = useQuery({
    queryKey: ["governance", "approvals"],
    queryFn: () => fetchApprovalRequests(approverToken),
    enabled: authEnabled,
  });
  const audit = useQuery({
    queryKey: ["governance", "audit"],
    queryFn: () => fetchGovernanceAudit(approverToken),
    enabled: authEnabled,
  });
  const traces = useQuery({
    queryKey: ["governance", "traces"],
    queryFn: () => fetchGovernanceTraces(approverToken),
    enabled: authEnabled,
  });
  const requestMutation = useMutation({
    mutationFn: createApprovalRequest,
    onSuccess: async () => {
      setRequestReason("");
      await queryClient.invalidateQueries({ queryKey: ["governance", "approvals"] });
      await queryClient.invalidateQueries({ queryKey: ["governance", "audit"] });
    },
  });
  const decisionMutation = useMutation({
    mutationFn: decideApproval,
    onSuccess: async () => {
      setPendingDecision(null);
      setDecisionReason("");
      await queryClient.invalidateQueries({ queryKey: ["governance", "approvals"] });
      await queryClient.invalidateQueries({ queryKey: ["governance", "audit"] });
    },
  });
  const reviewableRuns = (runs.data || []).filter(
    (run) =>
      run.is_simulated &&
      (run.status === "OPTIMAL" || run.status === "FEASIBLE") &&
      run.validation_report.is_valid
  );
  const submitRequest = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selectedRunId) return;
    requestMutation.mutate({
      optimization_run_id: Number(selectedRunId),
      requested_by: requestedBy.trim() || "operator",
      request_reason: requestReason.trim(),
    });
  };
  const unlockReview = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (approverTokenInput.length >= 32) {
      queryClient.removeQueries({ queryKey: ["governance", "approvals"] });
      queryClient.removeQueries({ queryKey: ["governance", "audit"] });
      queryClient.removeQueries({ queryKey: ["governance", "traces"] });
      setApproverToken(approverTokenInput);
    }
  };
  const clearApproverToken = () => {
    setApproverToken("");
    setApproverTokenInput("");
    queryClient.removeQueries({ queryKey: ["governance", "approvals"] });
    queryClient.removeQueries({ queryKey: ["governance", "audit"] });
    queryClient.removeQueries({ queryKey: ["governance", "traces"] });
  };
  const confirmDecision = () => {
    if (!pendingDecision) return;
    decisionMutation.mutate({
      ...pendingDecision,
      reason: decisionReason.trim(),
      token: approverToken,
    });
  };

  useEffect(() => () => {
    queryClient.removeQueries({ queryKey: ["governance", "approvals"] });
    queryClient.removeQueries({ queryKey: ["governance", "audit"] });
    queryClient.removeQueries({ queryKey: ["governance", "traces"] });
  }, [queryClient]);

  return (
    <div className="space-y-5">
      <ConfirmationDialog
        open={pendingDecision !== null}
        title={`${pendingDecision?.decision === "APPROVED" ? "Approve" : "Reject"} review request?`}
        description={`This records your ${pendingDecision?.decision === "APPROVED" ? "approval" : "rejection"} in the simulated governance audit. It does not execute operational changes.`}
        confirmLabel={pendingDecision?.decision === "APPROVED" ? "Approve review" : "Reject review"}
        pending={decisionMutation.isPending}
        error={decisionMutation.error}
        onCancel={() => {
          setPendingDecision(null);
          decisionMutation.reset();
        }}
        onConfirm={confirmDecision}
      />
      <Panel title="Review-only approval controls">
        <div className="space-y-4">
          <div className={`rounded-lg border p-4 text-sm leading-6 ${status.data?.approvals_enabled ? "border-emerald-200 bg-emerald-50 text-emerald-900" : "border-amber-200 bg-amber-50 text-amber-950"}`}>
            {status.isLoading ? "Checking approval configuration…" : status.data?.detail || "Governance status is unavailable."}
            <p className="mt-1">Approving a recommendation records a human review only. It never places orders, schedules production, or changes live operations.</p>
          </div>
          <ErrorMessage error={status.error} />
          <form onSubmit={unlockReview} className="grid gap-3 md:grid-cols-[1fr_auto]">
            <label className="text-sm font-medium text-slate-700">
              Approver token
              <input
                className="form-control mt-1"
                type="password"
                autoComplete="current-password"
                value={approverTokenInput}
                onChange={(event) => setApproverTokenInput(event.target.value)}
                disabled={Boolean(approverToken)}
                placeholder="Entered token is kept in memory only"
                minLength={32}
                required
              />
            </label>
            <button className="button-primary self-end" disabled={!status.data?.approvals_enabled || approverTokenInput.length < 32}>
              Load protected review records
            </button>
          </form>
          {approverToken && (
            <button type="button" className="text-sm font-medium text-slate-600 underline" onClick={clearApproverToken}>
              Clear approver token
            </button>
          )}
        </div>
      </Panel>

      {status.data?.approvals_enabled && (
        <Panel title="Submit a simulated recommendation for review">
          <form onSubmit={submitRequest} className="grid gap-4 md:grid-cols-2">
            <label className="text-sm font-medium text-slate-700">
              Optimization run
              <select className="form-control mt-1" value={selectedRunId} onChange={(event) => setSelectedRunId(event.target.value)} required>
                <option value="">Select a feasible simulated run</option>
                {reviewableRuns.map((run) => <option key={run.id} value={run.id}>{run.run_code} · {run.name} · {run.status}</option>)}
              </select>
            </label>
            <label className="text-sm font-medium text-slate-700">
              Requested by
              <input className="form-control mt-1" value={requestedBy} onChange={(event) => setRequestedBy(event.target.value)} maxLength={80} required />
            </label>
            <label className="text-sm font-medium text-slate-700 md:col-span-2">
              Review context
              <textarea className="form-control mt-1 min-h-20" value={requestReason} onChange={(event) => setRequestReason(event.target.value)} minLength={3} maxLength={2000} required />
            </label>
            <div className="md:col-span-2">
              <button className="button-primary" disabled={requestMutation.isPending || !selectedRunId}>
                {requestMutation.isPending ? "Submitting…" : "Submit for human review"}
              </button>
              <ErrorMessage error={requestMutation.error || runs.error} />
              {requestMutation.data && <p className="mt-2 text-sm text-emerald-800">Approval request {requestMutation.data.id} is pending.</p>}
              {runs.isLoading && <p className="mt-2 text-sm text-slate-500">Loading optimization runs…</p>}
              {!runs.isLoading && reviewableRuns.length === 0 && <p className="mt-2 text-sm text-slate-500">No feasible simulated optimization runs are available yet.</p>}
            </div>
          </form>
        </Panel>
      )}

      {authEnabled && (
        <>
          <Panel title="Approval queue">
            {approvals.isLoading ? <LoadingMessage /> : (
              <div className="space-y-3">
                <ErrorMessage error={approvals.error} />
                {(approvals.data || []).length === 0 && !approvals.error && <p className="text-sm text-slate-500">No approval requests yet.</p>}
                {(approvals.data || []).map((approval: ApprovalRequest) => (
                  <div key={approval.id} className="rounded-lg border border-slate-200 p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="font-semibold text-slate-800">Request #{approval.id} · Run #{approval.optimization_run_id}</h3>
                      <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${approval.status === "PENDING" ? "bg-amber-100 text-amber-800" : approval.status === "APPROVED" ? "bg-emerald-100 text-emerald-800" : "bg-rose-100 text-rose-800"}`}>{approval.status}</span>
                    </div>
                    <p className="mt-2 text-sm text-slate-600">Requested by {approval.requested_by}: {approval.request_reason}</p>
                    <p className="mt-1 text-xs text-slate-500">{new Date(approval.created_at).toLocaleString()} · simulated only</p>
                    {approval.status === "PENDING" && (
                      <div className="mt-3 space-y-3">
                        <label className="block text-sm font-medium text-slate-700">
                          Decision reason
                          <textarea className="form-control mt-1 min-h-16" value={decisionReason} onChange={(event) => setDecisionReason(event.target.value)} minLength={3} maxLength={2000} />
                        </label>
                        <div className="flex gap-2">
                          <button type="button" className="button-primary" disabled={decisionMutation.isPending || decisionReason.trim().length < 3} onClick={() => setPendingDecision({ approvalId: approval.id, decision: "APPROVED" })}>Approve review</button>
                          <button type="button" className="button-danger" disabled={decisionMutation.isPending || decisionReason.trim().length < 3} onClick={() => setPendingDecision({ approvalId: approval.id, decision: "REJECTED" })}>Reject review</button>
                        </div>
                      </div>
                    )}
                    {approval.decision_by && <p className="mt-2 text-sm text-slate-600">Decision by {approval.decision_by}: {approval.decision_reason}</p>}
                  </div>
                ))}
                <ErrorMessage error={decisionMutation.error} />
              </div>
            )}
          </Panel>
          <Panel title="Governance audit events">
            {audit.isLoading ? <LoadingMessage /> : (
              <div className="space-y-3">
                <ErrorMessage error={audit.error} />
                {(audit.data || []).map((event) => (
                  <details key={event.id} className="rounded-lg border border-slate-200 p-3">
                    <summary className="cursor-pointer text-sm font-medium text-slate-800">{event.event_type} · {event.actor_id} · {new Date(event.created_at).toLocaleString()}</summary>
                    <pre className="mt-3 max-h-64 overflow-auto whitespace-pre-wrap break-words text-xs text-slate-600">{JSON.stringify(event.details, null, 2)}</pre>
                  </details>
                ))}
                {(audit.data || []).length === 0 && !audit.error && <p className="text-sm text-slate-500">No audit events yet.</p>}
              </div>
            )}
          </Panel>
          <Panel title="Persisted agent traces">
            {traces.isLoading ? <LoadingMessage /> : (
              <div className="space-y-3">
                <ErrorMessage error={traces.error} />
                {(traces.data || []).map((trace) => (
                  <details key={trace.id} className="rounded-lg border border-slate-200 p-3">
                    <summary className="cursor-pointer text-sm font-medium text-slate-800">Trace #{trace.id} · {trace.intent} · {trace.status} · {new Date(trace.created_at).toLocaleString()}</summary>
                    <p className="mt-2 text-sm text-slate-700">{trace.user_request}</p>
                    <p className="mt-2 whitespace-pre-wrap text-sm text-slate-600">{trace.answer}</p>
                    <pre className="mt-3 max-h-64 overflow-auto whitespace-pre-wrap break-words text-xs text-slate-600">{JSON.stringify({ tool_name: trace.tool_name, tool_result: trace.tool_result, citations: trace.citations, warnings: trace.warnings, execution_trace: trace.execution_trace }, null, 2)}</pre>
                  </details>
                ))}
                {(traces.data || []).length === 0 && !traces.error && <p className="text-sm text-slate-500">No agent traces yet.</p>}
              </div>
            )}
          </Panel>
        </>
      )}
    </div>
  );
}

function PlanTable({
  title,
  headers,
  rows,
}: {
  title: string;
  headers: string[];
  rows: React.ReactNode[];
}) {
  return (
    <div>
      <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-emerald-900">{title}</h3>
      {rows.length === 0 ? <p className="text-xs text-emerald-800">No recommended actions.</p> : <DataTable headers={headers}>{rows}</DataTable>}
    </div>
  );
}

export function OperationsPage({ section }: { section: PageSection }) {
  const queryClient = useQueryClient();
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [horizonDays, setHorizonDays] = useState(7);
  const enabled = (target: PageSection | PageSection[]) =>
    Array.isArray(target) ? target.includes(section) : target === section;

  const filters = useMemo<OperationsFilters>(
    () => ({
      horizon_days: horizonDays,
      ...(startDate ? { start_date: startDate } : {}),
      ...(endDate ? { end_date: endDate } : {}),
    }),
    [endDate, horizonDays, startDate]
  );
  const dateRangeError =
    startDate && endDate && startDate > endDate
      ? "Start date must be on or before end date."
      : null;
  const hasFilters = Boolean(startDate || endDate || horizonDays !== 7);
  const kpiQueryKey = hasFilters
    ? ["operations", "kpis", filters]
    : ["operations", "kpis"];
  const demandQueryKey = hasFilters
    ? ["operations", "demand", filters]
    : ["operations", "demand"];

  const health = useQuery({ queryKey: ["health"], queryFn: fetchHealth, enabled: enabled("overview") });
  const kpis = useQuery({
    queryKey: kpiQueryKey,
    queryFn: () => fetchOperationalKpis(filters),
    enabled: enabled("overview") && !dateRangeError,
  });
  const demand = useQuery({
    queryKey: demandQueryKey,
    queryFn: () => fetchDemandAnalysis(filters),
    enabled: enabled(["demand", "overview"]) && (section !== "overview" || !dateRangeError),
  });
  const procurement = useQuery({ queryKey: ["operations", "procurement"], queryFn: fetchProcurement, enabled: enabled(["procurement", "scenarios"]) });
  const production = useQuery({ queryKey: ["operations", "production"], queryFn: fetchProduction, enabled: enabled(["production", "scenarios"]) });
  const inventory = useQuery({ queryKey: ["operations", "inventory"], queryFn: fetchInventory, enabled: enabled("inventory") });
  const runs = useQuery({ queryKey: ["optimization", "runs"], queryFn: fetchOptimizationRuns, enabled: enabled(["optimization", "scenarios", "overview"]) });
  const scenarios = useQuery({ queryKey: ["scenarios"], queryFn: fetchScenarios, enabled: enabled(["scenarios", "overview"]) });
  const copilotStatus = useQuery({ queryKey: ["copilot", "status"], queryFn: fetchCopilotStatus, enabled: enabled("copilot") });

  const importMutation = useMutation({
    mutationFn: importSyntheticData,
    onSuccess: async () => queryClient.invalidateQueries(),
  });
  const comparisonMutation = useMutation({
    mutationFn: compareOptimizationStrategies,
    onSuccess: async () => queryClient.invalidateQueries({ queryKey: ["optimization", "runs"] }),
  });
  const sensitivityMutation = useMutation({
    mutationFn: runOptimizationSensitivity,
    onSuccess: async () => queryClient.invalidateQueries({ queryKey: ["optimization", "runs"] }),
  });
  const scenarioMutation = useMutation({
    mutationFn: createScenario,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["scenarios"] });
      await queryClient.invalidateQueries({ queryKey: ["optimization", "runs"] });
    },
  });
  const copilotMutation = useMutation({ mutationFn: sendCopilotMessage });
  const knowledgeMutation = useMutation({ mutationFn: ingestSyntheticDocuments });
  const refreshOverview = async () => {
    await Promise.all([
      health.refetch(),
      kpis.refetch(),
      demand.refetch(),
      runs.refetch(),
      scenarios.refetch(),
    ]);
  };
  const refreshing =
    health.isFetching ||
    kpis.isFetching ||
    demand.isFetching ||
    runs.isFetching ||
    scenarios.isFetching;

  return (
    <div className="mx-auto max-w-7xl space-y-6">
      {section !== "overview" && <PageHeading section={section} />}
      {section === "overview" && (
        <OverviewContent
          kpis={kpis.data}
          health={health.data}
          demand={demand.data}
          runs={runs.data}
          scenarios={scenarios.data}
          isLoading={kpis.isLoading && !dateRangeError}
          demandLoading={demand.isLoading}
          runsLoading={runs.isLoading}
          scenariosLoading={scenarios.isLoading}
          error={kpis.error || health.error || demand.error || runs.error || scenarios.error}
          filters={{ start_date: startDate, end_date: endDate, horizon_days: horizonDays }}
          onStartDateChange={setStartDate}
          onEndDateChange={setEndDate}
          onHorizonChange={(value) => setHorizonDays(Number(value))}
          onRefresh={() => void refreshOverview()}
          refreshing={refreshing}
          dateRangeError={dateRangeError}
          onImport={() => importMutation.mutate()}
          importing={importMutation.isPending}
          importError={importMutation.error}
          importMessage={importMutation.data ? `${importMutation.data.status}: ${importMutation.data.results.filter((item) => item.status === "IMPORTED").length} datasets imported.` : null}
        />
      )}
      {section === "demand" && <DemandContent data={demand.data} isLoading={demand.isLoading} error={demand.error} />}
      {section === "procurement" && <ProcurementContent data={procurement.data} isLoading={procurement.isLoading} error={procurement.error} />}
      {section === "production" && <ProductionContent data={production.data} isLoading={production.isLoading} error={production.error} />}
      {section === "inventory" && <InventoryContent data={inventory.data} isLoading={inventory.isLoading} error={inventory.error} />}
      {section === "optimization" && (
        <OptimizationContent
          runs={runs.data}
          isLoading={runs.isLoading}
          error={runs.error}
          onCompare={(input) => comparisonMutation.mutate(input)}
          comparison={comparisonMutation.data}
          comparing={comparisonMutation.isPending}
          compareError={comparisonMutation.error}
          onSensitivity={(input) => sensitivityMutation.mutate(input)}
          sensitivity={sensitivityMutation.data}
          analyzingSensitivity={sensitivityMutation.isPending}
          sensitivityError={sensitivityMutation.error}
        />
      )}
      {section === "scenarios" && (
        <ScenarioContent
          runs={runs.data}
          scenarios={scenarios.data}
          procurement={procurement.data}
          production={production.data}
          runsLoading={runs.isLoading}
          scenariosLoading={scenarios.isLoading}
          error={runs.error || scenarios.error || procurement.error || production.error}
          onCreate={(input) => scenarioMutation.mutate(input)}
          creating={scenarioMutation.isPending}
          createError={scenarioMutation.error}
          created={scenarioMutation.data}
        />
      )}
      {section === "copilot" && (
        <CopilotContent
          status={copilotStatus.data}
          statusLoading={copilotStatus.isLoading}
          statusError={copilotStatus.error}
          onSend={(query) => copilotMutation.mutate(query)}
          sending={copilotMutation.isPending}
          sendError={copilotMutation.error}
          response={copilotMutation.data}
          onIngest={() => knowledgeMutation.mutate()}
          ingesting={knowledgeMutation.isPending}
          ingestError={knowledgeMutation.error}
          ingestedCount={knowledgeMutation.data?.length}
        />
      )}
      {section === "governance" && <GovernanceContent />}
    </div>
  );
}
