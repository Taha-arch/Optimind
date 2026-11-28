"""Persisted operational monitoring alerts and lifecycle events."""

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

ACTIVE_ALERT_STATUSES = ("OPEN", "ACKNOWLEDGED", "INVESTIGATING")


class MonitoringAlert(Base):
    __tablename__ = "monitoring_alerts"
    __table_args__ = (
        CheckConstraint(
            "severity IN ('CRITICAL', 'WARNING', 'INFO')",
            name="ck_monitoring_alert_severity",
        ),
        CheckConstraint(
            "status IN ('OPEN', 'ACKNOWLEDGED', 'INVESTIGATING', 'RESOLVED', 'DISMISSED')",
            name="ck_monitoring_alert_status",
        ),
        Index(
            "uq_monitoring_alert_active_fingerprint",
            "fingerprint",
            unique=True,
            postgresql_where=text(
                "status IN ('OPEN', 'ACKNOWLEDGED', 'INVESTIGATING')"
            ),
            sqlite_where=text(
                "status IN ('OPEN', 'ACKNOWLEDGED', 'INVESTIGATING')"
            ),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rule_id: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="OPEN", index=True, nullable=False)
    condition_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    evidence: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    affected_records: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    recommended_action: Mapped[str] = mapped_column(Text, nullable=False)
    first_detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    last_detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    occurrence_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    events: Mapped[list["MonitoringAlertEvent"]] = relationship(
        back_populates="alert",
        cascade="all, delete-orphan",
        order_by="MonitoringAlertEvent.created_at",
    )


class MonitoringAlertEvent(Base):
    __tablename__ = "monitoring_alert_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    alert_id: Mapped[int] = mapped_column(
        ForeignKey("monitoring_alerts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    to_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    actor_id: Mapped[str] = mapped_column(String(80), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    alert: Mapped[MonitoringAlert] = relationship(back_populates="events")
