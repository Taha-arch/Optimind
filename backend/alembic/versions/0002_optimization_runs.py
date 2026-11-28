"""Add optimization_runs table.

Revision ID: 0002_optimization_runs
Revises: 0001_initial
Create Date: 2026-11-27
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_optimization_runs"
down_revision: Union[str, Sequence[str], None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "optimization_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("run_code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("scenario_id", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("solver_name", sa.String(length=64), nullable=False),
        sa.Column("solve_time_seconds", sa.Float(), nullable=False),
        sa.Column("horizon_days", sa.Integer(), nullable=False),
        sa.Column("purchasing_budget", sa.Float(), nullable=False),
        sa.Column("objective_value", sa.Float(), nullable=True),
        sa.Column("objective_weights", sa.JSON(), nullable=False),
        sa.Column("constraints_config", sa.JSON(), nullable=False),
        sa.Column("cost_breakdown", sa.JSON(), nullable=False),
        sa.Column("kpis", sa.JSON(), nullable=False),
        sa.Column("baseline_cost_breakdown", sa.JSON(), nullable=False),
        sa.Column("baseline_kpis", sa.JSON(), nullable=False),
        sa.Column("production_plan", sa.JSON(), nullable=False),
        sa.Column("procurement_plan", sa.JSON(), nullable=False),
        sa.Column("inventory_trajectory", sa.JSON(), nullable=False),
        sa.Column("order_allocations", sa.JSON(), nullable=False),
        sa.Column("line_utilization", sa.JSON(), nullable=False),
        sa.Column("infeasibility_reasons", sa.JSON(), nullable=False),
        sa.Column("validation_report", sa.JSON(), nullable=False),
        sa.Column("is_simulated", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_optimization_runs_run_code"), "optimization_runs", ["run_code"], unique=True)
    op.create_index(op.f("ix_optimization_runs_scenario_id"), "optimization_runs", ["scenario_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_optimization_runs_scenario_id"), table_name="optimization_runs")
    op.drop_index(op.f("ix_optimization_runs_run_code"), table_name="optimization_runs")
    op.drop_table("optimization_runs")
