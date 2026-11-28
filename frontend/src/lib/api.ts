export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export interface DependencyHealth {
  status: "up" | "down";
  detail: string;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  app_name: string;
  environment: string;
  simulated_mode: boolean;
  timestamp_utc: string;
  database: DependencyHealth;
  redis: DependencyHealth;
}

export interface OperationalAlert {
  severity: "CRITICAL" | "WARNING" | "INFO";
  domain: string;
  title: string;
  detail: string;
}

export interface OperationalKPIs {
  is_simulated: boolean;
  data_classification: "simulated" | "actual" | "mixed" | "no_data";
  start_date: string | null;
  end_date: string | null;
  horizon_days: number;
  total_customer_orders: number;
  total_ordered_units: number | null;
  total_ordered_by_unit: Record<string, number>;
  open_orders_count: number;
  orders_at_risk_count: number;
  order_fulfillment_rate_pct: number | null;
  historical_demand_units: number | null;
  historical_demand_units_by_unit: Record<string, number>;
  historically_fulfilled_units: number | null;
  historically_fulfilled_units_by_unit: Record<string, number>;
  historical_demand_fulfillment_rate_pct: number | null;
  unfulfilled_demand_units: number | null;
  unfulfilled_demand_units_by_unit: Record<string, number>;
  stock_coverage_days: number | null;
  forecasted_demand_7d: number | null;
  forecasted_demand_horizon: number | null;
  forecasted_demand_7d_by_unit: Record<string, number>;
  forecasted_demand_horizon_by_unit: Record<string, number>;
  available_finished_units: number | null;
  available_finished_units_by_unit: Record<string, number>;
  available_raw_material_units: number | null;
  available_raw_material_units_by_unit: Record<string, number>;
  inventory_batch_count: number;
  inventory_value: number | null;
  raw_material_inventory_value: number | null;
  raw_material_shortage_count: number;
  raw_material_shortage_codes: string[];
  materials_below_reorder_threshold_count: number | null;
  expiring_soon_batches: number;
  production_capacity_hours_7d: number;
  production_capacity_hours_horizon: number;
  production_capacity_utilization_pct: number | null;
  production_capacity_utilization_run_code: string | null;
  production_plan_completion_pct: number | null;
  purchasing_budget: number | null;
  purchase_order_commitments: number | null;
  procurement_expenditure: number | null;
  in_transit_po_spend: number | null;
  undated_procurement_value: number;
  procurement_expenditure_is_complete: boolean;
  currency: string | null;
  ambient_utilization_pct: number | null;
  cold_utilization_pct: number | null;
  potential_unfulfilled_units_without_plan: number | null;
  potential_unfulfilled_units_by_unit: Record<string, number>;
  operational_alerts: OperationalAlert[];
  metric_notes: Record<string, string>;
}

export interface OperationsFilters {
  horizon_days?: number;
  start_date?: string;
  end_date?: string;
}

function operationsQueryString(
  filters: OperationsFilters,
  productCode?: string
): string {
  const params = new URLSearchParams();
  if (filters.horizon_days !== undefined) {
    params.set("horizon_days", String(filters.horizon_days));
  }
  if (filters.start_date) params.set("start_date", filters.start_date);
  if (filters.end_date) params.set("end_date", filters.end_date);
  if (productCode) params.set("product_code", productCode);
  const query = params.toString();
  return query ? `?${query}` : "";
}

export interface ProductForecast {
  product_code: string;
  product_name: string;
  unit: string;
  storage_condition: string;
  avg_daily_demand: number | null;
  std_daily_demand: number | null;
  forecast_7d_total: number | null;
  forecast_horizon_total: number | null;
  stock_coverage_days: number | null;
  forecast_lower_7d: number | null;
  forecast_upper_7d: number | null;
  open_order_units: number;
  available_stock_units: number;
  stockout_risk: "HIGH" | "MEDIUM" | "LOW";
  anomalies_detected: number;
  insufficient_history: boolean;
}

export interface DemandAnalysis {
  is_simulated: boolean;
  data_classification: "simulated" | "actual" | "mixed" | "no_data";
  horizon_days: number;
  products: ProductForecast[];
  history_series: Record<string, string | number>[];
}

export interface ProcurementContract {
  supplier_code: string;
  supplier_name: string;
  region: string;
  reliability_score: number;
  raw_material_code: string;
  raw_material_name: string;
  unit: string;
  unit_price: number;
  lead_time_days: number;
  moq: number;
  max_daily_capacity: number;
  is_preferred: boolean;
}

export interface ProcurementOverview {
  is_simulated: boolean;
  data_classification: "simulated" | "actual" | "mixed" | "no_data";
  contracts: ProcurementContract[];
  in_transit_pos: {
    po_code: string;
    supplier_code: string;
    raw_material_code: string;
    quantity: number;
    unit_price: number;
    expected_arrival_period_index: number;
    status: string;
  }[];
}

export interface ProductionOverview {
  is_simulated: boolean;
  data_classification: "simulated" | "actual" | "mixed" | "no_data";
  lines: {
    code: string;
    name: string;
    line_type: string;
    regular_hours_per_day: number;
    max_overtime_hours_per_day: number;
    overtime_cost_per_hour: number;
    is_active: boolean;
  }[];
  capabilities: {
    line_code: string;
    product_code: string;
    product_name: string;
    production_rate_per_hour: number;
    production_cost_per_unit: number;
    setup_cost: number;
  }[];
}

export interface InventoryOverview {
  is_simulated: boolean;
  data_classification: "simulated" | "actual" | "mixed" | "no_data";
  zones: {
    warehouse_code: string;
    warehouse_name: string;
    zone_code: string;
    storage_condition: string;
    capacity_volume: number;
    used_volume: number;
    utilization_pct: number;
  }[];
  batches: {
    batch_code: string;
    item_type: string;
    item_code: string;
    item_name: string;
    warehouse_code: string;
    quantity: number;
    unit: string;
    expiration_date: string;
    days_until_expiry: number;
    storage_condition: string;
    status: string;
  }[];
}

export interface OptimizationRun {
  id: number;
  run_code: string;
  name: string;
  scenario_id: number | null;
  status: string;
  objective_strategy: "WEIGHTED" | "COST" | "FULFILLMENT" | "INVENTORY" | "RISK";
  objective_units: string;
  comparison_group_id: string | null;
  solver_name: string;
  solve_time_seconds: number;
  horizon_days: number;
  purchasing_budget: number;
  objective_value: number | null;
  cost_breakdown: Record<string, number>;
  kpis: Record<string, number | null>;
  baseline_kpis: Record<string, number | null>;
  production_plan: {
    period_index: number;
    line_code: string;
    product_code: string;
    quantity: number;
    hours_used: number;
    production_cost: number;
    setup_cost: number;
  }[];
  procurement_plan: {
    order_period_index: number;
    arrival_period_index: number;
    supplier_code: string;
    raw_material_code: string;
    quantity: number;
    unit_price: number;
    total_cost: number;
  }[];
  inventory_trajectory: {
    period_index: number;
    warehouse_code: string;
    item_type: "PRODUCT" | "RAW_MATERIAL";
    item_code: string;
    ending_quantity: number;
    expired_quantity: number;
  }[];
  order_allocations: Record<string, unknown>[];
  validation_report: {
    is_valid: boolean;
    violations: string[];
    max_constraint_residual: number;
  };
  is_simulated: boolean;
  created_at: string;
}

export interface OptimizationRunSummary {
  id: number;
  run_code: string;
  name: string;
  scenario_id: number | null;
  status: string;
  objective_strategy: "WEIGHTED" | "COST" | "FULFILLMENT" | "INVENTORY" | "RISK";
  objective_units: string;
  comparison_group_id: string | null;
  solver_name: string;
  solve_time_seconds: number;
  horizon_days: number;
  purchasing_budget: number;
  objective_value: number | null;
  cost_breakdown: Record<string, number>;
  kpis: Record<string, number | null>;
  baseline_kpis: Record<string, number | null>;
  validation_report: {
    is_valid: boolean;
    violations: string[];
    max_constraint_residual: number;
  };
  is_simulated: boolean;
  created_at: string;
}

export type OptimizationStrategy = "COST" | "FULFILLMENT" | "INVENTORY" | "RISK";

export interface OptimizationAssumptions {
  demand_multiplier?: number;
  budget_multiplier?: number;
  material_price_multiplier?: Record<string, number>;
  supplier_lead_time_delta?: Record<string, number>;
  production_capacity_multiplier?: number;
  raw_material_availability_multiplier?: number;
  minimum_service_level_pct?: number;
  minimum_ending_inventory_by_product?: Record<string, number>;
  minimum_ending_inventory_by_material?: Record<string, number>;
}

export interface OptimizationComparison {
  comparison_id: string;
  results: OptimizationRun[];
  pareto_frontier: string[];
  pareto_dimensions: string[];
}

export interface OptimizationSensitivity {
  comparison_id: string;
  strategy: OptimizationStrategy;
  baseline: OptimizationRun;
  adjusted: OptimizationRun;
  deltas: Record<string, number | null>;
}

export interface Scenario {
  id: number;
  name: string;
  description: string;
  baseline_run_id: number;
  scenario_run_id: number | null;
  status: "RUNNING" | "COMPLETED" | "FAILED";
  overrides: Record<string, unknown>;
  comparison: {
    baseline_run_code: string;
    scenario_run_code: string;
    baseline_status: string;
    scenario_status: string;
    baseline_total_cost: number;
    scenario_total_cost: number;
    total_cost_delta: number;
    baseline_service_level_pct: number;
    scenario_service_level_pct: number;
    service_level_delta_pct: number;
  } | null;
  failure_reason: string | null;
  is_simulated: boolean;
  created_at: string;
}

export interface GovernanceStatus {
  approvals_enabled: boolean;
  detail: string;
}

export interface ApprovalRequest {
  id: number;
  optimization_run_id: number;
  scenario_id: number | null;
  agent_trace_id: number | null;
  status: "PENDING" | "APPROVED" | "REJECTED";
  requested_by: string;
  request_reason: string;
  decision_by: string | null;
  decision_reason: string | null;
  decision_at: string | null;
  is_simulated: boolean;
  created_at: string;
}

export interface GovernanceAuditEvent {
  id: number;
  event_type: string;
  entity_type: string;
  entity_id: number;
  actor_id: string;
  details: Record<string, unknown>;
  is_simulated: boolean;
  created_at: string;
}

export interface GovernanceAgentTrace {
  id: number;
  user_request: string;
  intent: string;
  tool_name: string;
  status: string;
  answer: string;
  tool_result: Record<string, unknown>;
  citations: unknown[];
  warnings: unknown[];
  execution_trace: unknown[];
  is_simulated: boolean;
  created_at: string;
}

export type MonitoringSeverity = "CRITICAL" | "WARNING" | "INFO";
export type MonitoringAlertStatus =
  | "OPEN"
  | "ACKNOWLEDGED"
  | "INVESTIGATING"
  | "RESOLVED"
  | "DISMISSED";

export interface MonitoringAlertEvent {
  id: number;
  event_type: string;
  from_status: string | null;
  to_status: string | null;
  actor_id: string;
  note: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface MonitoringAlert {
  id: number;
  rule_id: string;
  severity: MonitoringSeverity;
  title: string;
  description: string;
  status: MonitoringAlertStatus;
  condition_active: boolean;
  evidence: Record<string, unknown>;
  affected_records: {
    entity_type: string;
    record_id?: number;
    code?: string;
  }[];
  recommended_action: string;
  first_detected_at: string;
  last_detected_at: string;
  occurrence_count: number;
  is_simulated: boolean;
}

export interface MonitoringAlertDetail extends MonitoringAlert {
  events: MonitoringAlertEvent[];
}

export interface MonitoringAlertList {
  items: MonitoringAlert[];
  total: number;
  limit: number;
  offset: number;
}

export interface MonitoringSummary {
  total_active: number;
  condition_active: number;
  by_severity: Record<MonitoringSeverity, number>;
  by_status: Record<MonitoringAlertStatus, number>;
  last_detected_at: string | null;
}

export interface MonitoringStatus {
  enabled: boolean;
  interval_seconds: number;
  detail: string;
}

export interface MonitoringScanResult {
  scanned_at: string;
  candidate_count: number;
  created_count: number;
  updated_count: number;
  inactive_count: number;
}

export interface MonitoringAlertFilters {
  severity?: MonitoringSeverity;
  status?: MonitoringAlertStatus;
  active_only?: boolean;
  limit?: number;
  offset?: number;
}

export interface InvestigationProgress {
  step: string;
  status: string;
  detail?: string;
  timestamp: string;
}

export interface InvestigationToolExecution {
  tool_name: string;
  status: "COMPLETED" | "FAILED" | "SKIPPED";
  input: Record<string, unknown>;
  output: Record<string, unknown> | null;
  error: string | null;
  started_at: string;
  completed_at: string;
  duration_ms: number;
}

export interface Investigation {
  id: number;
  user_request: string;
  status: "PENDING" | "RUNNING" | "COMPLETED" | "PARTIAL" | "FAILED";
  identified_domains: string[];
  related_alert_ids: number[];
  evidence_references: Record<string, unknown>[];
  retrieved_documents: Record<string, unknown>[];
  tool_executions: InvestigationToolExecution[];
  root_causes: Record<string, unknown>[];
  optimization_experiments: Record<string, unknown>[];
  recommended_decisions: Record<string, unknown>[];
  executive_summary: string;
  approval_status: "NOT_REQUIRED" | "PENDING_REVIEW" | "APPROVED" | "REJECTED";
  approval_note: string | null;
  reviewed_at: string | null;
  llm_status: "NOT_USED" | "AVAILABLE" | "UNAVAILABLE";
  progress: InvestigationProgress[];
  warnings: string[];
  error_detail: string | null;
  data_classification: "simulated" | "actual" | "mixed" | "no_data";
  is_simulated: boolean;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface AgentResponse {
  trace_id: number | null;
  intent: string;
  status: "completed" | "llm_unavailable" | "tool_error";
  answer: string;
  tool_name: string;
  tool_result: Record<string, unknown>;
  citations: {
    document_id: string;
    filename: string;
    version: string;
    page_or_section: string;
    source: string;
  }[];
  warnings: string[];
  execution_trace: string[];
}

export interface KnowledgeDocument {
  id: number;
  document_id: string;
  filename: string;
  doc_type: string;
  version: string;
  chunk_count: number;
  is_simulated: boolean;
}

export interface SyntheticImportResult {
  status: string;
  is_simulated: boolean;
  results: {
    dataset_name: string;
    filename: string;
    row_count: number;
    status: "IMPORTED" | "FAILED";
    validation_errors: string[];
  }[];
}

export async function apiFetch<T>(
  path: string,
  options?: RequestInit
): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options?.headers || {}),
    },
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${res.status}: ${text || res.statusText}`);
  }
  return res.json() as Promise<T>;
}

export function fetchHealth(): Promise<HealthResponse> {
  return apiFetch<HealthResponse>("/health");
}

export function fetchMonitoringStatus(): Promise<MonitoringStatus> {
  return apiFetch<MonitoringStatus>("/api/v1/monitoring/status");
}

export function fetchMonitoringSummary(): Promise<MonitoringSummary> {
  return apiFetch<MonitoringSummary>("/api/v1/monitoring/summary");
}

export function fetchMonitoringAlerts(
  filters: MonitoringAlertFilters = {}
): Promise<MonitoringAlertList> {
  const params = new URLSearchParams();
  if (filters.severity) params.set("severity", filters.severity);
  if (filters.status) params.set("status", filters.status);
  if (filters.active_only !== undefined) {
    params.set("active_only", String(filters.active_only));
  }
  if (filters.limit !== undefined) params.set("limit", String(filters.limit));
  if (filters.offset !== undefined) params.set("offset", String(filters.offset));
  const query = params.toString();
  return apiFetch<MonitoringAlertList>(
    `/api/v1/monitoring/alerts${query ? `?${query}` : ""}`
  );
}

export function fetchMonitoringAlert(
  alertId: number
): Promise<MonitoringAlertDetail> {
  return apiFetch<MonitoringAlertDetail>(`/api/v1/monitoring/alerts/${alertId}`);
}

export function runMonitoringScan(): Promise<MonitoringScanResult> {
  return apiFetch<MonitoringScanResult>("/api/v1/monitoring/run", {
    method: "POST",
  });
}

export function updateMonitoringAlertStatus(input: {
  alertId: number;
  status: MonitoringAlertStatus;
  note?: string;
}): Promise<MonitoringAlert> {
  return apiFetch<MonitoringAlert>(
    `/api/v1/monitoring/alerts/${input.alertId}/status`,
    {
      method: "PATCH",
      body: JSON.stringify({
        status: input.status,
        ...(input.note ? { note: input.note } : {}),
      }),
    }
  );
}

export function fetchInvestigations(): Promise<Investigation[]> {
  return apiFetch<Investigation[]>("/api/v1/investigations");
}

export function fetchInvestigation(id: number): Promise<Investigation> {
  return apiFetch<Investigation>(`/api/v1/investigations/${id}`);
}

export function createInvestigation(input: {
  user_request: string;
  horizon_days: number;
  related_alert_ids?: number[];
}): Promise<Investigation> {
  return apiFetch<Investigation>("/api/v1/investigations", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function reviewInvestigation(input: {
  id: number;
  approval_status: "APPROVED" | "REJECTED";
  note: string;
  token: string;
}): Promise<Investigation> {
  return apiFetch<Investigation>(`/api/v1/investigations/${input.id}/review`, {
    method: "PATCH",
    headers: { Authorization: `Bearer ${input.token}` },
    body: JSON.stringify({
      approval_status: input.approval_status,
      note: input.note,
    }),
  });
}

export function fetchOperationalKpis(
  filters: OperationsFilters = {}
): Promise<OperationalKPIs> {
  return apiFetch<OperationalKPIs>(
    `/api/v1/operations/kpis${operationsQueryString(filters)}`
  );
}

export function fetchDemandAnalysis(
  filters: OperationsFilters = {},
  productCode?: string
): Promise<DemandAnalysis> {
  return apiFetch<DemandAnalysis>(
    `/api/v1/operations/demand${operationsQueryString(filters, productCode)}`
  );
}

export function fetchProcurement(): Promise<ProcurementOverview> {
  return apiFetch<ProcurementOverview>("/api/v1/operations/procurement");
}

export function fetchProduction(): Promise<ProductionOverview> {
  return apiFetch<ProductionOverview>("/api/v1/operations/production");
}

export function fetchInventory(): Promise<InventoryOverview> {
  return apiFetch<InventoryOverview>("/api/v1/operations/inventory");
}

export function fetchOptimizationRuns(): Promise<OptimizationRunSummary[]> {
  return apiFetch<OptimizationRunSummary[]>("/api/v1/optimization/runs");
}

export function runOptimization(name: string): Promise<OptimizationRun> {
  return apiFetch<OptimizationRun>("/api/v1/optimization/run", {
    method: "POST",
    body: JSON.stringify({ name, horizon_days: 7 }),
  });
}

export function compareOptimizationStrategies(input: {
  name: string;
  horizon_days: number;
  strategies: OptimizationStrategy[];
  minimum_service_level_pct: number;
  assumptions?: OptimizationAssumptions;
}): Promise<OptimizationComparison> {
  return apiFetch<OptimizationComparison>("/api/v1/optimization/compare", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function runOptimizationSensitivity(input: {
  name: string;
  horizon_days: number;
  strategy: OptimizationStrategy;
  minimum_service_level_pct: number;
  assumptions: OptimizationAssumptions;
}): Promise<OptimizationSensitivity> {
  return apiFetch<OptimizationSensitivity>("/api/v1/optimization/sensitivity", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function fetchScenarios(): Promise<Scenario[]> {
  return apiFetch<Scenario[]>("/api/v1/scenarios");
}

export function fetchGovernanceStatus(): Promise<GovernanceStatus> {
  return apiFetch<GovernanceStatus>("/api/v1/governance/status");
}

function approverHeaders(token: string): HeadersInit {
  return { Authorization: `Bearer ${token}` };
}

export function fetchApprovalRequests(token: string): Promise<ApprovalRequest[]> {
  return apiFetch<ApprovalRequest[]>("/api/v1/governance/approvals", {
    headers: approverHeaders(token),
  });
}

export function fetchGovernanceAudit(token: string): Promise<GovernanceAuditEvent[]> {
  return apiFetch<GovernanceAuditEvent[]>("/api/v1/governance/audit", {
    headers: approverHeaders(token),
  });
}

export function fetchGovernanceTraces(token: string): Promise<GovernanceAgentTrace[]> {
  return apiFetch<GovernanceAgentTrace[]>("/api/v1/governance/traces", {
    headers: approverHeaders(token),
  });
}

export function createApprovalRequest(input: {
  optimization_run_id: number;
  requested_by: string;
  request_reason: string;
}): Promise<ApprovalRequest> {
  return apiFetch<ApprovalRequest>("/api/v1/governance/approvals", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function decideApproval(input: {
  approvalId: number;
  decision: "APPROVED" | "REJECTED";
  reason: string;
  token: string;
}): Promise<ApprovalRequest> {
  return apiFetch<ApprovalRequest>(
    `/api/v1/governance/approvals/${input.approvalId}/decision`,
    {
      method: "POST",
      headers: approverHeaders(input.token),
      body: JSON.stringify({ decision: input.decision, reason: input.reason }),
    }
  );
}

export function createScenario(input: {
  name: string;
  description?: string;
  baseline_run_id: number;
  overrides: Record<string, unknown>;
}): Promise<Scenario> {
  return apiFetch<Scenario>("/api/v1/scenarios", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function fetchCopilotStatus(): Promise<{
  available: boolean;
  model: string;
  model_available: boolean;
  detail: string;
}> {
  return apiFetch("/api/v1/copilot/status");
}

export function sendCopilotMessage(query: string): Promise<AgentResponse> {
  return apiFetch<AgentResponse>("/api/v1/copilot/chat", {
    method: "POST",
    body: JSON.stringify({ query }),
  });
}

export function ingestSyntheticDocuments(): Promise<KnowledgeDocument[]> {
  return apiFetch<KnowledgeDocument[]>("/api/v1/knowledge/ingest/synthetic", {
    method: "POST",
  });
}

export function importSyntheticData(): Promise<SyntheticImportResult> {
  return apiFetch<SyntheticImportResult>("/api/v1/data/import/synthetic", {
    method: "POST",
  });
}
