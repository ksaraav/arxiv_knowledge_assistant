# ============================================
# Search API — POST /api/v1/search
# ============================================

import logging

from fastapi import APIRouter, HTTPException

from src.api.v1.schemas.search import SearchRequest, SearchResponse
from src.retrieval.reranker import rerank
from src.retrieval.search import hybrid_search

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("", response_model=SearchResponse)
async def search_papers(request: SearchRequest) -> SearchResponse:
    """Search indexed papers using hybrid, BM25, or vector search.

    Args:
        request: Search request with query, optional filters, and search type.

    Returns:
        SearchResponse with ranked results.
    """
    try:
        # Initial retrieval (broad)
        results = await hybrid_search(
            query=request.query,
            arxiv_id=request.arxiv_id,
            top_k=max(request.top_k * 4, 20),  # Over-retrieve for reranking
            search_type=request.search_type,
        )

        # Re-rank to final top_k
        reranked = await rerank(
            query=request.query,
            results=results,
            top_k=request.top_k,
        )

        return SearchResponse(
            results=reranked,
            query=request.query,
            total=len(reranked),
        )
    except Exception as e:
        logger.error(f"Search failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))
