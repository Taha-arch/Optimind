"""FastAPI entrypoint for KPH OptiMind."""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.copilot import router as copilot_router
from app.api.data import router as data_router
from app.api.governance import router as governance_router
from app.api.health import router as health_router
from app.api.investigations import router as investigations_router
from app.api.knowledge import router as knowledge_router
from app.api.monitoring import router as monitoring_router
from app.api.operations import router as operations_router
from app.api.optimization import router as optimization_router
from app.api.scenarios import router as scenarios_router
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.services.monitoring_worker import monitoring_worker

settings = get_settings()
configure_logging(settings.log_level)
logger = get_logger("optimind.app")


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize and cleanly tear down application resources."""
    logger.info(
        "Starting %s (env=%s, simulated_mode=%s)",
        settings.app_name,
        settings.app_env,
        settings.simulated_mode,
    )
    worker_task = (
        asyncio.create_task(
            monitoring_worker(settings.monitoring_interval_seconds),
            name="operational-monitoring-worker",
        )
        if settings.monitoring_enabled
        else None
    )
    try:
        yield
    finally:
        if worker_task is not None:
            worker_task.cancel()
            try:
                await worker_task
            except asyncio.CancelledError:
                pass
        logger.info("Shutting down %s", settings.app_name)


def create_app() -> FastAPI:
    """Application factory for KPH OptiMind."""
    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description="Agentic Operations Research & Decision Intelligence Platform (Simulated Pharmaceutical Operations)",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(health_router)
    application.include_router(data_router)
    application.include_router(operations_router)
    application.include_router(optimization_router)
    application.include_router(knowledge_router)
    application.include_router(monitoring_router)
    application.include_router(copilot_router)
    application.include_router(investigations_router)
    application.include_router(scenarios_router)
    application.include_router(governance_router)
    return application


app = create_app()
