"""Single-process periodic worker for operational monitoring."""

from __future__ import annotations

import asyncio

from app.core.logging import get_logger
from app.services.monitoring_service import (
    MonitoringScanInProgressError,
    run_monitoring_cycle,
)

logger = get_logger("optimind.monitoring.worker")


async def monitoring_worker(interval_seconds: int) -> None:
    """Run an initial scan and repeat at the configured interval until cancelled."""
    while True:
        try:
            result = await asyncio.to_thread(run_monitoring_cycle)
        except MonitoringScanInProgressError:
            logger.info("Skipping monitoring cycle because another scan is running.")
        except Exception:
            logger.exception("Operational monitoring scan failed.")
        else:
            logger.info(
                "Operational monitoring scan completed: candidates=%d created=%d updated=%d cleared=%d",
                result.candidate_count,
                result.created_count,
                result.updated_count,
                result.inactive_count,
            )
        await asyncio.sleep(interval_seconds)
