# ============================================
# FastAPI Application Entry Point
# ============================================

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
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

    # Preload LLM gateway (validates provider availability)
    from src.llm.gateway import LLMGateway
    gateway = LLMGateway()
    available = gateway.list_available_providers()
    logger.info(f"LLM providers: {available}")

    # Preload reranker model (heavy download on first load)
    try:
        from src.retrieval.reranker import _load_reranker_model
        _load_reranker_model()
        logger.info("Reranker model preloaded")
    except Exception as e:
        logger.warning(f"Reranker model not available (will fallback): {e}")

    # Warm up embedding model (triggers lazy Azure client init)
    try:
        embedding_model = gateway.get_embedding_model()
        await embedding_model.aembed_query("warmup")
        logger.info("Embedding model warmed up")
    except Exception as e:
        logger.warning(f"Embedding model warmup failed: {e}")

    yield

    logger.info("Shutting down...")


def create_app() -> FastAPI:
    """Application factory."""
    settings = get_settings()

    # Configure logging level
    log_level = logging.DEBUG if settings.debug else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="ArXiv Knowledge Assistant — Explains research papers with visuals",
        lifespan=lifespan,
    )

    # Request logging middleware
    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        """Log every request with method, path, status, and duration."""
        start = time.perf_counter()
        body = None
        if request.method in ("POST", "PUT", "PATCH"):
            try:
                body = await request.body()
                body = body.decode("utf-8")[:500] if body else None
            except Exception:
                body = None

        response = await call_next(request)

        duration_ms = (time.perf_counter() - start) * 1000
        log_msg = (
            f"{request.method} {request.url.path} → {response.status_code} "
            f"({duration_ms:.1f}ms)"
        )
        if request.query_params:
            log_msg += f" query={dict(request.query_params)}"
        if body:
            log_msg += f" body={body}"

        if response.status_code >= 500:
            logger.error(log_msg)
        elif response.status_code >= 400:
            logger.warning(log_msg)
        else:
            logger.info(log_msg)

        return response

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
