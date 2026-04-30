# ============================================
# API v1 Router — Aggregates all v1 endpoints
# ============================================

from fastapi import APIRouter

from src.api.v1.pipeline import router as pipeline_router
from src.api.v1.papers import router as papers_router
from src.api.v1.search import router as search_router
from src.api.v1.qa import router as qa_router
from src.api.v1.eval import eval_router

api_v1_router = APIRouter(prefix="/api/v1")

# Phase 1 routes
api_v1_router.include_router(pipeline_router, prefix="/pipeline", tags=["Pipeline"])
api_v1_router.include_router(papers_router, prefix="/papers", tags=["Papers"])

# Phase 2 routes
api_v1_router.include_router(search_router, prefix="/search", tags=["Search"])
api_v1_router.include_router(qa_router, prefix="/qa", tags=["QA"])

# Phase 4 routes
api_v1_router.include_router(eval_router)
# api_v1_router.include_router(chat_router, prefix="/chat", tags=["Chat"])
# api_v1_router.include_router(sessions_router, prefix="/sessions", tags=["Sessions"])

# Future Phase 5 routes:
# api_v1_router.include_router(auth_router, prefix="/auth", tags=["Auth"])
# api_v1_router.include_router(admin_router, prefix="/admin", tags=["Admin"])
