# ============================================
# Hybrid Search — BM25 + kNN + RRF
# ============================================

import logging
from enum import Enum

from opensearchpy import OpenSearch

from src.api.v1.schemas.search import SearchResult
from src.config import get_settings
from src.exceptions import SearchError
from src.ingestion.indexer import get_opensearch_client
from src.llm.gateway import LLMGateway

logger = logging.getLogger(__name__)


class SearchType(str, Enum):
    """Supported search modes."""

    HYBRID = "hybrid"
    BM25 = "bm25"
    VECTOR = "vector"


async def embed_query(query: str, gateway: LLMGateway | None = None) -> list[float]:
    """Generate embedding vector for a search query.

    Args:
        query: The search query text.
        gateway: Optional LLM gateway instance.

    Returns:
        Embedding vector as list of floats.
    """
    if gateway is None:
        gateway = LLMGateway()
    embedding_model = gateway.get_embedding_model()
    vector = await embedding_model.aembed_query(query)
    return vector


def _build_bm25_query(
    query: str,
    arxiv_id: str | None = None,
    top_k: int = 20,
) -> dict:
    """Build a BM25 keyword search query.

    Args:
        query: Search query text.
        arxiv_id: Optional paper ID filter.
        top_k: Number of results.

    Returns:
        OpenSearch query body.
    """
    must_clauses: list[dict] = [
        {"match": {"chunk_text": {"query": query, "operator": "or"}}}
    ]
    if arxiv_id:
        must_clauses.append({"term": {"arxiv_id": arxiv_id}})

    return {
        "size": top_k,
        "query": {"bool": {"must": must_clauses}},
        "_source": {
            "excludes": ["embedding"]
        },
    }


def _build_knn_query(
    query_vector: list[float],
    arxiv_id: str | None = None,
    top_k: int = 20,
) -> dict:
    """Build a kNN vector search query.

    Args:
        query_vector: Query embedding vector.
        arxiv_id: Optional paper ID filter.
        top_k: Number of results.

    Returns:
        OpenSearch query body.
    """
    knn_filter: list[dict] = []
    if arxiv_id:
        knn_filter.append({"term": {"arxiv_id": arxiv_id}})

    body: dict = {
        "size": top_k,
        "query": {
            "knn": {
                "embedding": {
                    "vector": query_vector,
                    "k": top_k,
                }
            }
        },
        "_source": {
            "excludes": ["embedding"]
        },
    }
    # NMSLIB engine does not support kNN filters — use post_filter instead
    if knn_filter:
        body["post_filter"] = {"bool": {"must": knn_filter}}
        # Over-retrieve to compensate for post-filtering
        body["size"] = top_k * 3
        body["query"]["knn"]["embedding"]["k"] = top_k * 3
    return body


def _rrf_fuse(
    bm25_hits: list[dict],
    knn_hits: list[dict],
    bm25_weight: float = 0.4,
    vector_weight: float = 0.6,
    k: int = 60,
) -> list[dict]:
    """Combine BM25 and kNN results using Reciprocal Rank Fusion.

    Args:
        bm25_hits: BM25 search hits.
        knn_hits: kNN search hits.
        bm25_weight: Weight for BM25 scores.
        vector_weight: Weight for vector scores.
        k: RRF constant (default 60).

    Returns:
        Fused and sorted list of hits with combined scores.
    """
    scores: dict[str, float] = {}
    doc_map: dict[str, dict] = {}

    for rank, hit in enumerate(bm25_hits):
        doc_id = hit["_id"]
        scores[doc_id] = scores.get(doc_id, 0.0) + bm25_weight / (k + rank + 1)
        doc_map[doc_id] = hit

    for rank, hit in enumerate(knn_hits):
        doc_id = hit["_id"]
        scores[doc_id] = scores.get(doc_id, 0.0) + vector_weight / (k + rank + 1)
        doc_map[doc_id] = hit

    sorted_ids = sorted(scores.keys(), key=lambda x: scores[x], reverse=True)
    result = []
    for doc_id in sorted_ids:
        hit = doc_map[doc_id]
        hit["_score"] = scores[doc_id]
        result.append(hit)
    return result


def _hits_to_results(hits: list[dict]) -> list[SearchResult]:
    """Convert OpenSearch hits to SearchResult models.

    Args:
        hits: List of OpenSearch hit dicts.

    Returns:
        List of SearchResult Pydantic models.
    """
    results: list[SearchResult] = []
    for hit in hits:
        src = hit.get("_source", {})
        results.append(SearchResult(
            chunk_id=src.get("chunk_id", hit["_id"]),
            arxiv_id=src.get("arxiv_id", ""),
            paper_title=src.get("paper_title", ""),
            section_title=src.get("section_title"),
            chunk_text=src.get("chunk_text", ""),
            score=hit.get("_score", 0.0),
            chunk_type=src.get("chunk_type", "text"),
        ))
    return results


async def hybrid_search(
    query: str,
    arxiv_id: str | None = None,
    top_k: int = 20,
    search_type: str = "hybrid",
    gateway: LLMGateway | None = None,
    client: OpenSearch | None = None,
) -> list[SearchResult]:
    """Execute a search against the OpenSearch index.

    Supports BM25, kNN vector, or hybrid (RRF fusion) search modes.

    Args:
        query: Search query text.
        arxiv_id: Optional paper ID to scope search.
        top_k: Number of results to return.
        search_type: One of 'hybrid', 'bm25', 'vector'.
        gateway: Optional LLM gateway for embeddings.
        client: Optional OpenSearch client.

    Returns:
        List of SearchResult ordered by relevance.

    Raises:
        SearchError: If the search query fails.
    """
    if client is None:
        client = get_opensearch_client()

    settings = get_settings()
    index_name = settings.opensearch.index_name

    if not client.indices.exists(index=index_name):
        logger.warning(f"Index {index_name} does not exist, returning empty results")
        return []

    try:
        mode = SearchType(search_type)
    except ValueError:
        mode = SearchType.HYBRID

    try:
        if mode == SearchType.BM25:
            body = _build_bm25_query(query, arxiv_id, top_k)
            resp = client.search(index=index_name, body=body)
            hits = resp["hits"]["hits"]
            return _hits_to_results(hits)

        if mode == SearchType.VECTOR:
            query_vector = await embed_query(query, gateway)
            body = _build_knn_query(query_vector, arxiv_id, top_k)
            resp = client.search(index=index_name, body=body)
            hits = resp["hits"]["hits"]
            return _hits_to_results(hits)

        # Hybrid: run both and fuse with RRF
        retrieval_k = settings.retrieval.top_k_search
        query_vector = await embed_query(query, gateway)

        bm25_body = _build_bm25_query(query, arxiv_id, retrieval_k)
        knn_body = _build_knn_query(query_vector, arxiv_id, retrieval_k)

        bm25_resp = client.search(index=index_name, body=bm25_body)
        knn_resp = client.search(index=index_name, body=knn_body)

        bm25_hits = bm25_resp["hits"]["hits"]
        knn_hits = knn_resp["hits"]["hits"]

        fused = _rrf_fuse(
            bm25_hits,
            knn_hits,
            bm25_weight=settings.retrieval.rrf_bm25_weight,
            vector_weight=settings.retrieval.rrf_vector_weight,
        )
        return _hits_to_results(fused[:top_k])

    except SearchError:
        raise
    except Exception as e:
        raise SearchError(
            message=f"Search failed for query: {query[:100]}",
            detail=str(e),
        )
