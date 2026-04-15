# ============================================
# Health Check Endpoint
# ============================================

import logging

import httpx
from fastapi import APIRouter
from sqlalchemy import text

from src.config import get_settings
from src.db.session import _get_async_engine

logger = logging.getLogger(__name__)
router = APIRouter()


async def _check_postgres() -> dict:
    """Check Postgres connectivity."""
    try:
        engine = _get_async_engine()
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "healthy"}
    except Exception as e:
        logger.error(f"Postgres health check failed: {e}")
        return {"status": "unhealthy", "error": str(e)}


async def _check_opensearch() -> dict:
    """Check OpenSearch connectivity."""
    settings = get_settings()
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{settings.opensearch.url}/_cluster/health",
                timeout=5.0,
            )
            data = resp.json()
            return {"status": data.get("status", "unknown")}
    except Exception as e:
        logger.error(f"OpenSearch health check failed: {e}")
        return {"status": "unhealthy", "error": str(e)}


async def _check_ollama() -> dict:
    """Check Ollama connectivity."""
    settings = get_settings()
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{settings.llm.ollama_base_url}/api/tags",
                timeout=5.0,
            )
            models = resp.json().get("models", [])
            return {
                "status": "healthy",
                "models_loaded": len(models),
            }
    except Exception as e:
        logger.error(f"Ollama health check failed: {e}")
        return {"status": "unhealthy", "error": str(e)}


async def _check_airflow() -> dict:
    """Check Airflow connectivity."""
    settings = get_settings()
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{settings.airflow.api_url}/health",
                timeout=5.0,
            )
            return {"status": "healthy" if resp.status_code == 200 else "unhealthy"}
    except Exception as e:
        logger.error(f"Airflow health check failed: {e}")
        return {"status": "unhealthy", "error": str(e)}


@router.get("/health")
async def health_check():
    """
    Full system health check.
    Returns status of all dependent services.
    """
    settings = get_settings()

    postgres = await _check_postgres()
    opensearch = await _check_opensearch()
    ollama = await _check_ollama()
    airflow = await _check_airflow()

    all_healthy = all(
        svc.get("status") in ("healthy", "green", "yellow")
        for svc in [postgres, opensearch]
    )

    return {
        "status": "healthy" if all_healthy else "degraded",
        "version": settings.app_version,
        "services": {
            "postgres": postgres,
            "opensearch": opensearch,
            "ollama": ollama,
            "airflow": airflow,
        },
    }


@router.get("/health/ready")
async def readiness_check():
    """Quick readiness probe — just checks Postgres."""
    postgres = await _check_postgres()
    is_ready = postgres.get("status") == "healthy"
    return {"ready": is_ready}
