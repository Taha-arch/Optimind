from datetime import datetime, timedelta, timezone

from app.models.optimization import OptimizationRun
from app.services.monitoring_service import _fresh_run


def _run(created_at: datetime) -> OptimizationRun:
    return OptimizationRun(
        run_code="RUN-TEST",
        name="Freshness test",
        status="OPTIMAL",
        solver_name="test",
        solve_time_seconds=0,
        horizon_days=7,
        purchasing_budget=0,
        created_at=created_at,
    )


def test_plan_freshness_uses_max_age_and_rejects_future_timestamps() -> None:
    now = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)

    assert _fresh_run(_run(now - timedelta(hours=23)), now, 24)
    assert not _fresh_run(_run(now - timedelta(hours=25)), now, 24)
    assert not _fresh_run(_run(now + timedelta(minutes=1)), now, 24)
