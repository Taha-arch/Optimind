"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  AlertTriangle,
  Boxes,
  Bot,
  ChevronLeft,
  ChevronRight,
  Cpu,
  Factory,
  FlaskConical,
  GitCompare,
  Search,
  LayoutDashboard,
  Menu,
  ShieldCheck,
  ShoppingCart,
  TrendingUp,
  X,
} from "lucide-react";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { fetchHealth, fetchMonitoringSummary } from "@/lib/api";

const NAV_GROUPS = [
  {
    label: "Workspace",
    items: [{ href: "/", label: "Command Center", icon: LayoutDashboard }],
  },
  {
    label: "Decisions",
    items: [{ href: "/optimization", label: "Optimization Lab", icon: Cpu }],
  },
  {
    label: "Investigations",
    items: [
      { href: "/investigations", label: "Decision Investigations", icon: Search },
      { href: "/demand", label: "Demand & Orders", icon: TrendingUp },
      { href: "/monitoring", label: "Operational Monitoring", icon: AlertTriangle },
    ],
  },
  {
    label: "Simulations",
    items: [{ href: "/scenarios", label: "Simulations", icon: GitCompare }],
  },
  {
    label: "Knowledge Hub",
    items: [{ href: "/copilot", label: "Operations Copilot", icon: Bot }],
  },
  {
    label: "Operations data",
    items: [
      { href: "/procurement", label: "Procurement", icon: ShoppingCart },
      { href: "/production", label: "Production", icon: Factory },
      { href: "/inventory", label: "Inventory", icon: Boxes },
    ],
  },
  {
    label: "Governance",
    items: [{ href: "/governance", label: "Governance", icon: ShieldCheck }],
  },
];

const PAGE_CONTEXT: Record<string, { title: string; description: string }> = {
  "/": {
    title: "Command Center",
    description: "Operational status, risks, and planning activity",
  },
  "/demand": {
    title: "Demand & Orders",
    description: "Forecast signals, order coverage, and stockout exposure",
  },
  "/monitoring": {
    title: "Operational Monitoring",
    description: "Evidence-backed risk alerts and response tracking",
  },
  "/investigations": {
    title: "Decision Investigations",
    description: "Evidence-led operational analysis and review-ready strategies",
  },
  "/procurement": {
    title: "Procurement",
    description: "Supplier contracts and in-transit commitments",
  },
  "/production": {
    title: "Production Planning",
    description: "Line availability and product capabilities",
  },
  "/inventory": {
    title: "Inventory & Warehouse",
    description: "Batch health, expiry horizons, and storage utilization",
  },
  "/optimization": {
    title: "Optimization Lab",
    description: "Mathematical planning and validated recommendations",
  },
  "/scenarios": {
    title: "Scenario Simulator",
    description: "Stress-test a baseline with isolated assumptions",
  },
  "/copilot": {
    title: "Knowledge Hub",
    description: "Local operations copilot and source-grounded answers",
  },
  "/governance": {
    title: "Governance",
    description: "Human review records and protected audit history",
  },
};

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const health = useQuery({ queryKey: ["health"], queryFn: fetchHealth });
  const monitoringSummary = useQuery({
    queryKey: ["monitoring", "summary"],
    queryFn: fetchMonitoringSummary,
    refetchInterval: 30_000,
  });
  const page = PAGE_CONTEXT[pathname] || (
    pathname.startsWith("/investigations/") ? PAGE_CONTEXT["/investigations"] : PAGE_CONTEXT["/"]
  );
  const alertCount = monitoringSummary.data?.total_active;

  return (
    <div className="app-frame">
      {mobileOpen && (
        <button
          type="button"
          className="sidebar-backdrop"
          aria-label="Close navigation"
          onClick={() => setMobileOpen(false)}
        />
      )}
      <aside
        className={`app-sidebar${collapsed ? " is-collapsed" : ""}${mobileOpen ? " is-mobile-open" : ""}`}
      >
        <div className="sidebar-brand">
          <div className="brand-mark"><FlaskConical size={18} aria-hidden="true" /></div>
          <div className="brand-copy">
            <div className="brand-name">KPH OptiMind</div>
            <div className="brand-caption">Decision intelligence</div>
          </div>
          <button
            type="button"
            className="sidebar-collapse"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            onClick={() => setCollapsed((value) => !value)}
          >
            {collapsed ? <ChevronRight size={16} /> : <ChevronLeft size={16} />}
          </button>
        </div>

        <nav className="sidebar-nav" aria-label="Primary navigation">
          {NAV_GROUPS.map((group) => (
            <div className="nav-group" key={group.label}>
              <div className="nav-group-label">{group.label}</div>
              {group.items.map((item) => {
                const Icon = item.icon;
                const active =
                  pathname === item.href ||
                  (item.href === "/investigations" && pathname.startsWith("/investigations/"));
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    title={collapsed ? item.label : undefined}
                    aria-current={active ? "page" : undefined}
                    onClick={() => setMobileOpen(false)}
                    className={`nav-link${active ? " is-active" : ""}`}
                  >
                    <Icon size={17} aria-hidden="true" />
                    <span className="nav-link-label">{item.label}</span>
                  </Link>
                );
              })}
            </div>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="environment-indicator">
            <span className="environment-dot" />
            <span className="environment-copy">
              {health.data?.simulated_mode === false ? "Live mode" : "Simulated environment"}
            </span>
          </div>
          <p className="environment-detail">Synthetic data · no operational execution</p>
        </div>
      </aside>

      <div className="app-main">
        <header className="topbar">
          <button
            type="button"
            className="mobile-menu-button"
            aria-label={mobileOpen ? "Close navigation" : "Open navigation"}
            onClick={() => setMobileOpen((value) => !value)}
          >
            {mobileOpen ? <X size={19} /> : <Menu size={19} />}
          </button>
          <div className="topbar-context">
            <div className="topbar-title">{page.title}</div>
            <div className="topbar-description">{page.description}</div>
          </div>
          <div className="topbar-actions">
            <div className="topbar-health" title={health.data?.status || "Checking API health"}>
              <span className={`health-dot ${health.data?.status === "ok" ? "is-online" : health.isError ? "is-offline" : ""}`} />
              <span>{health.isLoading ? "Checking services" : health.isError ? "API unavailable" : "API connected"}</span>
            </div>
            <Link
              href="/monitoring"
              className="alert-indicator"
              aria-label={alertCount === undefined ? "Operational alerts" : `${alertCount} operational alerts`}
              title={alertCount === undefined ? "Operational alerts" : `${alertCount} operational alerts`}
            >
              <AlertTriangle size={17} aria-hidden="true" />
              <span>Alerts</span>
              {alertCount !== undefined && alertCount > 0 && <span className="alert-count">{alertCount}</span>}
            </Link>
            <div className="planning-window">
              <Activity size={15} aria-hidden="true" />
              <span>7-day planning window</span>
            </div>
          </div>
        </header>
        <div className="environment-banner">
          <span className="banner-pulse" />
          SIMULATED PHARMACEUTICAL OPERATIONS
          <span className="banner-divider" />
          Solver outputs and operational figures use synthetic data
        </div>
        <main className="app-content">{children}</main>
      </div>
    </div>
  );
}
