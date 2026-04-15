# ============================================
# FastAPI Application Entry Point
# ============================================

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.config import get_settings
from src.db.session import init_db
from src.api.health import router as health_router
from src.api.v1 import api_v1_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown events."""
    settings = get_settings()
    logger.info(f"Starting {settings.app_name} v{settings.app_version}")

    # Create database tables
    await init_db()
    logger.info("Database tables initialized")

    yield

    logger.info("Shutting down...")


def create_app() -> FastAPI:
    """Application factory."""
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="ArXiv Knowledge Assistant — Explains research papers with visuals",
        lifespan=lifespan,
    )

    # CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # Restrict in production
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Register routers
    # Root-level health check (for Docker/infra probes — no version prefix)
    app.include_router(health_router, tags=["Health"])

    # Versioned API — all business endpoints live under /api/v1
    app.include_router(api_v1_router)

    return app


app = create_app()
