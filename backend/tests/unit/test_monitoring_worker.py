import asyncio
from datetime import datetime, timezone
from threading import Event

import pytest

from app.services import monitoring_worker as worker
from app.services.monitoring_service import MonitoringScanOutcome


@pytest.mark.asyncio
async def test_worker_runs_an_initial_scan_and_cancels_cleanly(monkeypatch) -> None:
    called = Event()
    now = datetime.now(timezone.utc)
    outcome = MonitoringScanOutcome(now, 0, 0, 0, 0)

    def run_once():
        called.set()
        return outcome

    monkeypatch.setattr(worker, "run_monitoring_cycle", run_once)
    task = asyncio.create_task(worker.monitoring_worker(interval_seconds=300))
    completed = await asyncio.to_thread(called.wait, 2)

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert completed
