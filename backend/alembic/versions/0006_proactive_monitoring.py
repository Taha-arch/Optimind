"""Persist deterministic operational monitoring alerts and lifecycle events.

Revision ID: 0006_proactive_monitoring
Revises: 0005_governance
Create Date: 2026-11-28
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006_proactive_monitoring"
down_revision: Union[str, Sequence[str], None] = "0005_governance"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ACTIVE_STATUSES = "status IN ('OPEN', 'ACKNOWLEDGED', 'INVESTIGATING')"


def upgrade() -> None:
    op.create_table(
        "monitoring_alerts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("rule_id", sa.String(length=80), nullable=False),
        sa.Column("fingerprint", sa.String(length=255), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("condition_active", sa.Boolean(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("affected_records", sa.JSON(), nullable=False),
        sa.Column("recommended_action", sa.Text(), nullable=False),
        sa.Column("first_detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("occurrence_count", sa.Integer(), nullable=False),
        sa.Column("is_simulated", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "severity IN ('CRITICAL', 'WARNING', 'INFO')",
            name="ck_monitoring_alert_severity",
        ),
        sa.CheckConstraint(
            "status IN ('OPEN', 'ACKNOWLEDGED', 'INVESTIGATING', 'RESOLVED', 'DISMISSED')",
            name="ck_monitoring_alert_status",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_monitoring_alerts_rule_id"),
        "monitoring_alerts",
        ["rule_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_monitoring_alerts_fingerprint"),
        "monitoring_alerts",
        ["fingerprint"],
        unique=False,
    )
    op.create_index(
        op.f("ix_monitoring_alerts_severity"),
        "monitoring_alerts",
        ["severity"],
        unique=False,
    )
    op.create_index(
        op.f("ix_monitoring_alerts_status"),
        "monitoring_alerts",
        ["status"],
        unique=False,
    )
    op.create_index(
        "uq_monitoring_alert_active_fingerprint",
        "monitoring_alerts",
        ["fingerprint"],
        unique=True,
        postgresql_where=sa.text(ACTIVE_STATUSES),
        sqlite_where=sa.text(ACTIVE_STATUSES),
    )
    op.create_table(
        "monitoring_alert_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("alert_id", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("from_status", sa.String(length=24), nullable=True),
        sa.Column("to_status", sa.String(length=24), nullable=True),
        sa.Column("actor_id", sa.String(length=80), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["alert_id"], ["monitoring_alerts.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_monitoring_alert_events_alert_id"),
        "monitoring_alert_events",
        ["alert_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_monitoring_alert_events_alert_id"),
        table_name="monitoring_alert_events",
    )
    op.drop_table("monitoring_alert_events")
    op.drop_index(
        "uq_monitoring_alert_active_fingerprint",
        table_name="monitoring_alerts",
    )
    op.drop_index(
        op.f("ix_monitoring_alerts_status"),
        table_name="monitoring_alerts",
    )
    op.drop_index(
        op.f("ix_monitoring_alerts_severity"),
        table_name="monitoring_alerts",
    )
    op.drop_index(
        op.f("ix_monitoring_alerts_fingerprint"),
        table_name="monitoring_alerts",
    )
    op.drop_index(
        op.f("ix_monitoring_alerts_rule_id"),
        table_name="monitoring_alerts",
    )
    op.drop_table("monitoring_alerts")
