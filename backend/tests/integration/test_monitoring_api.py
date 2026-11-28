from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base, get_db
from app.main import app
from app.models.monitoring import MonitoringAlert, MonitoringAlertEvent
from app.services.monitoring_service import scan_and_persist_alerts

def _session_from_override():
    generator = app.dependency_overrides[get_db]()
    return generator, next(generator)


def test_monitoring_scan_persists_alerts_without_duplicates(tmp_path: Path) -> None:
    db_file = tmp_path / "monitoring_scan.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    test_session_factory = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    previous_override = app.dependency_overrides.get(get_db)

    def override_get_db():
        session: Session = test_session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        client = TestClient(app)
        imported = client.post("/api/v1/data/import/synthetic")
        assert imported.status_code == 200

        generator, db = _session_from_override()
        try:
            first_time = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
            first = scan_and_persist_alerts(db, first_time)
            first_count = db.scalar(select(func.count(MonitoringAlert.id)))
            second = scan_and_persist_alerts(
                db, datetime(2026, 11, 28, 12, 5, tzinfo=timezone.utc)
            )
            second_count = db.scalar(select(func.count(MonitoringAlert.id)))

            assert first.candidate_count > 0
            assert first.created_count == first.candidate_count
            assert second.candidate_count == first.candidate_count
            assert second.created_count == 0
            assert second.updated_count == first.candidate_count
            assert second_count == first_count
            assert db.scalar(select(func.max(MonitoringAlert.occurrence_count))) == 2
        finally:
            try:
                next(generator)
            except StopIteration:
                pass
    finally:
        if previous_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override
        engine.dispose()


def test_monitoring_api_filters_and_alert_lifecycle(tmp_path: Path) -> None:
    db_file = tmp_path / "monitoring_api.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    test_session_factory = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )

    def override_get_db():
        session: Session = test_session_factory()
        try:
            yield session
        finally:
            session.close()

    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db
    try:
        now = datetime.now(timezone.utc)
        generator, db = _session_from_override()
        try:
            alert = MonitoringAlert(
                rule_id="ORDER_LIKELY_TO_MISS_DEADLINE",
                fingerprint="ORDER_LIKELY_TO_MISS_DEADLINE:order:ORD-101",
                severity="CRITICAL",
                title="Order ORD-101 is projected to miss its deadline",
                description="The latest validated plan leaves 4 boxes unfulfilled.",
                status="OPEN",
                condition_active=True,
                evidence={"unfulfilled_quantity": 4, "unit": "box"},
                affected_records=[
                    {"entity_type": "customer_order", "code": "ORD-101"},
                    {"entity_type": "product", "code": "PROD-001"},
                ],
                recommended_action="Review the order allocation.",
                first_detected_at=now,
                last_detected_at=now,
                occurrence_count=1,
                is_simulated=True,
            )
            db.add(alert)
            db.commit()
            alert_id = alert.id
        finally:
            try:
                next(generator)
            except StopIteration:
                pass

        client = TestClient(app)
        summary = client.get("/api/v1/monitoring/summary")
        assert summary.status_code == 200
        assert summary.json()["total_active"] == 1
        assert summary.json()["by_severity"]["CRITICAL"] == 1

        filtered = client.get(
            "/api/v1/monitoring/alerts",
            params={"severity": "CRITICAL", "rule_id": "ORDER_LIKELY_TO_MISS_DEADLINE"},
        )
        assert filtered.status_code == 200
        assert filtered.json()["total"] == 1
        assert filtered.json()["items"][0]["affected_records"][0]["code"] == "ORD-101"

        for status in ("ACKNOWLEDGED", "INVESTIGATING", "RESOLVED"):
            response = client.patch(
                f"/api/v1/monitoring/alerts/{alert_id}/status",
                json={"status": status, "note": f"Moved to {status.lower()}."},
            )
            assert response.status_code == 200
            assert response.json()["status"] == status

        detail = client.get(f"/api/v1/monitoring/alerts/{alert_id}")
        assert detail.status_code == 200
        assert [event["to_status"] for event in detail.json()["events"]] == [
            "ACKNOWLEDGED",
            "INVESTIGATING",
            "RESOLVED",
        ]
        assert detail.json()["events"][0]["actor_id"] == "manual-api"

        active = client.get("/api/v1/monitoring/alerts")
        assert active.status_code == 200
        assert active.json()["total"] == 0
        all_alerts = client.get(
            "/api/v1/monitoring/alerts",
            params={"active_only": "false"},
        )
        assert all_alerts.status_code == 200
        assert all_alerts.json()["total"] == 1

        invalid_transition = client.patch(
            f"/api/v1/monitoring/alerts/{alert_id}/status",
            json={"status": "ACKNOWLEDGED"},
        )
        assert invalid_transition.status_code == 409
        missing_alert = client.get("/api/v1/monitoring/alerts/9999")
        assert missing_alert.status_code == 404
        with test_session_factory() as db:
            assert db.scalar(select(func.count(MonitoringAlertEvent.id))) == 3
    finally:
        if previous_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override
        engine.dispose()
