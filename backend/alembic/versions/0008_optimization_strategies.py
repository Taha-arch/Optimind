"""Persist optimization strategy and comparison group metadata.

Revision ID: 0008_optimization_strategies
Revises: 0007_agentic_investigations
Create Date: 2026-11-28
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0008_optimization_strategies"
down_revision: Union[str, Sequence[str], None] = "0007_agentic_investigations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "optimization_runs",
        sa.Column("objective_strategy", sa.String(length=24), nullable=False, server_default="WEIGHTED"),
    )
    op.add_column(
        "optimization_runs",
        sa.Column("objective_units", sa.String(length=32), nullable=False, server_default="weighted_cost_score"),
    )
    op.add_column(
        "optimization_runs",
        sa.Column("comparison_group_id", sa.String(length=36), nullable=True),
    )
    op.create_index(
        op.f("ix_optimization_runs_comparison_group_id"),
        "optimization_runs",
        ["comparison_group_id"],
        unique=False,
    )
    # SQLite cannot DROP COLUMN defaults with ALTER COLUMN.  These defaults
    # were only needed while the columns were backfilled and are unnecessary
    # for PostgreSQL or SQLite after the migration.
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        op.alter_column("optimization_runs", "objective_strategy", server_default=None)
        op.alter_column("optimization_runs", "objective_units", server_default=None)


def downgrade() -> None:
    op.drop_index(
        op.f("ix_optimization_runs_comparison_group_id"),
        table_name="optimization_runs",
    )
    op.drop_column("optimization_runs", "comparison_group_id")
    op.drop_column("optimization_runs", "objective_units")
    op.drop_column("optimization_runs", "objective_strategy")
