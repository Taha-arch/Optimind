"""SQLAlchemy ORM model for persisted optimization runs."""

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class OptimizationRun(Base):
    __tablename__ = "optimization_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    scenario_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    objective_strategy: Mapped[str] = mapped_column(String(24), default="WEIGHTED", nullable=False)
    objective_units: Mapped[str] = mapped_column(String(32), default="weighted_cost_score", nullable=False)
    comparison_group_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    solver_name: Mapped[str] = mapped_column(String(64), nullable=False)
    solve_time_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    horizon_days: Mapped[int] = mapped_column(Integer, nullable=False)
    purchasing_budget: Mapped[float] = mapped_column(Float, nullable=False)
    objective_value: Mapped[float | None] = mapped_column(Float, nullable=True)

    objective_weights: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    constraints_config: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    cost_breakdown: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    kpis: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    baseline_cost_breakdown: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    baseline_kpis: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    production_plan: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    procurement_plan: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    inventory_trajectory: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    order_allocations: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    line_utilization: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    infeasibility_reasons: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    validation_report: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
