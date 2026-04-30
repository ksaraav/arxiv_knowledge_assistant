# ============================================
# QA API — POST /api/v1/qa
# ============================================

import logging

from fastapi import APIRouter, HTTPException

from src.api.v1.schemas.search import QARequest, QAResponse
from src.retrieval.rag import generate_answer
from src.retrieval.reranker import rerank
from src.retrieval.search import hybrid_search

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("", response_model=QAResponse)
async def question_answer(request: QARequest) -> QAResponse:
    """Answer a question using RAG over indexed papers.

    Retrieves relevant chunks via hybrid search, re-ranks them,
    and generates a grounded answer with citations.

    Args:
        request: QA request with query and optional paper scope.

    Returns:
        QAResponse with answer, sources, model info, and token count.
    """
    try:
        # Retrieve chunks
        results = await hybrid_search(
            query=request.query,
            arxiv_id=request.arxiv_id,
            top_k=max(request.top_k * 4, 20),
            search_type="hybrid",
        )

        # Re-rank
        reranked = await rerank(
            query=request.query,
            results=results,
            top_k=request.top_k,
        )

        # Generate grounded answer
        answer = await generate_answer(
            query=request.query,
            sources=reranked,
        )

        return answer
    except Exception as e:
        logger.error(f"QA failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))
