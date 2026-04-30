# ============================================
# Re-Ranker — Cross-Encoder Relevance Scoring
# ============================================

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

from src.api.v1.schemas.search import SearchResult
from src.config import get_settings

logger = logging.getLogger(__name__)

# Dedicated thread pool for CPU-bound reranker inference
# Prevents blocking the async event loop under concurrent load
_reranker_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="reranker")


@lru_cache(maxsize=1)
def _load_reranker_model():
    """Load the cross-encoder reranker model (cached singleton).

    Returns:
        A sentence-transformers CrossEncoder model instance.

    Raises:
        ImportError: If sentence-transformers is not installed.
    """
    from sentence_transformers import CrossEncoder

    settings = get_settings()
    model_name = settings.llm.reranker_model
    logger.info(f"Loading reranker model: {model_name}")
    model = CrossEncoder(model_name)
    logger.info(f"Reranker model loaded: {model_name}")
    return model


async def rerank(
    query: str,
    results: list[SearchResult],
    top_k: int | None = None,
) -> list[SearchResult]:
    """Re-rank search results using cross-encoder scoring.

    Scores each (query, chunk_text) pair and returns the top-K
    results sorted by relevance. Falls back to original results
    if the reranker is unavailable.

    Args:
        query: The search query.
        results: Initial search results to re-rank.
        top_k: Number of results to return. Defaults to config value.

    Returns:
        Re-ranked list of SearchResult ordered by relevance.
    """
    if not results:
        return results

    settings = get_settings()
    if top_k is None:
        top_k = settings.retrieval.top_k_rerank

    try:
        model = _load_reranker_model()
    except Exception as e:
        logger.warning(f"Reranker unavailable, returning original results: {e}")
        return results[:top_k]

    try:
        pairs = [(query, r.chunk_text) for r in results]

        # Run CPU-bound inference in thread pool to avoid blocking event loop
        loop = asyncio.get_event_loop()
        scores = await loop.run_in_executor(_reranker_executor, model.predict, pairs)

        scored = list(zip(results, scores))
        scored.sort(key=lambda x: x[1], reverse=True)

        reranked: list[SearchResult] = []
        for result, score in scored[:top_k]:
            reranked.append(result.model_copy(update={"score": float(score)}))

        logger.info(
            f"Reranked {len(results)} results → top {len(reranked)}"
        )
        return reranked

    except Exception as e:
        logger.warning(f"Reranking failed, returning original results: {e}")
        return results[:top_k]
