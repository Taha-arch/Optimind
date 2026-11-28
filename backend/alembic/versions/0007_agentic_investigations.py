"""Persist agentic operational investigations.

Revision ID: 0007_agentic_investigations
Revises: 0006_proactive_monitoring
Create Date: 2026-11-28
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0007_agentic_investigations"
down_revision: Union[str, Sequence[str], None] = "0006_proactive_monitoring"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "investigations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_request", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("identified_domains", sa.JSON(), nullable=False),
        sa.Column("related_alert_ids", sa.JSON(), nullable=False),
        sa.Column("evidence_references", sa.JSON(), nullable=False),
        sa.Column("retrieved_documents", sa.JSON(), nullable=False),
        sa.Column("tool_executions", sa.JSON(), nullable=False),
        sa.Column("root_causes", sa.JSON(), nullable=False),
        sa.Column("optimization_experiments", sa.JSON(), nullable=False),
        sa.Column("recommended_decisions", sa.JSON(), nullable=False),
        sa.Column("executive_summary", sa.Text(), nullable=False),
        sa.Column("approval_status", sa.String(length=24), nullable=False),
        sa.Column("approval_note", sa.Text(), nullable=True),
        sa.Column("reviewed_by", sa.String(length=80), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("llm_status", sa.String(length=24), nullable=False),
        sa.Column("progress", sa.JSON(), nullable=False),
        sa.Column("warnings", sa.JSON(), nullable=False),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column("data_classification", sa.String(length=16), nullable=False),
        sa.Column("is_simulated", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_investigations_status"), "investigations", ["status"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_investigations_status"), table_name="investigations")
    op.drop_table("investigations")
