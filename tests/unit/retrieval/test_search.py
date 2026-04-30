# ============================================
# Unit Tests — Hybrid Search
# ============================================

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from src.api.v1.schemas.search import SearchResult
from src.retrieval.search import (
    SearchType,
    _build_bm25_query,
    _build_knn_query,
    _rrf_fuse,
    _hits_to_results,
    hybrid_search,
)


class TestBuildBM25Query:
    """Tests for BM25 query building."""

    def test_basic_query(self) -> None:
        body = _build_bm25_query("transformer attention", top_k=10)
        assert body["size"] == 10
        must = body["query"]["bool"]["must"]
        assert len(must) == 1
        assert must[0]["match"]["chunk_text"]["query"] == "transformer attention"

    def test_with_arxiv_filter(self) -> None:
        body = _build_bm25_query("attention", arxiv_id="1706.03762", top_k=5)
        must = body["query"]["bool"]["must"]
        assert len(must) == 2
        assert must[1]["term"]["arxiv_id"] == "1706.03762"

    def test_excludes_embedding(self) -> None:
        body = _build_bm25_query("test")
        assert "embedding" in body["_source"]["excludes"]


class TestBuildKNNQuery:
    """Tests for kNN query building."""

    def test_basic_query(self) -> None:
        vec = [0.1] * 1536
        body = _build_knn_query(vec, top_k=10)
        assert body["size"] == 10
        assert body["query"]["knn"]["embedding"]["vector"] == vec
        assert body["query"]["knn"]["embedding"]["k"] == 10

    def test_with_arxiv_filter(self) -> None:
        vec = [0.1] * 1536
        body = _build_knn_query(vec, arxiv_id="1706.03762", top_k=5)
        # NMSLIB uses post_filter instead of inline kNN filter
        filt = body["post_filter"]["bool"]["must"]
        assert filt[0]["term"]["arxiv_id"] == "1706.03762"


class TestRRFFuse:
    """Tests for RRF fusion."""

    def test_fuses_results(self) -> None:
        bm25_hits = [
            {"_id": "a", "_source": {"chunk_text": "a"}, "_score": 10.0},
            {"_id": "b", "_source": {"chunk_text": "b"}, "_score": 5.0},
        ]
        knn_hits = [
            {"_id": "b", "_source": {"chunk_text": "b"}, "_score": 0.9},
            {"_id": "c", "_source": {"chunk_text": "c"}, "_score": 0.8},
        ]
        fused = _rrf_fuse(bm25_hits, knn_hits, bm25_weight=0.4, vector_weight=0.6)
        assert len(fused) == 3
        # "b" appears in both, should have highest combined score
        assert fused[0]["_id"] == "b"

    def test_empty_inputs(self) -> None:
        assert _rrf_fuse([], []) == []


class TestHitsToResults:
    """Tests for converting hits to SearchResult."""

    def test_converts_hits(self) -> None:
        hits = [{
            "_id": "doc1",
            "_score": 0.95,
            "_source": {
                "chunk_id": "doc1",
                "arxiv_id": "1706.03762",
                "paper_title": "Attention Is All You Need",
                "section_title": "Introduction",
                "chunk_text": "The dominant approach...",
                "chunk_type": "text",
            },
        }]
        results = _hits_to_results(hits)
        assert len(results) == 1
        assert results[0].arxiv_id == "1706.03762"
        assert results[0].score == 0.95


class TestHybridSearch:
    """Tests for the main hybrid_search function."""

    @pytest.mark.asyncio
    async def test_bm25_mode(self) -> None:
        mock_client = MagicMock()
        mock_client.indices.exists.return_value = True
        mock_client.search.return_value = {
            "hits": {"hits": [{
                "_id": "1", "_score": 5.0,
                "_source": {
                    "chunk_id": "1", "arxiv_id": "123", "paper_title": "Test",
                    "chunk_text": "hello", "chunk_type": "text",
                },
            }]}
        }

        with patch("src.retrieval.search.get_settings") as mock_settings:
            mock_settings.return_value.opensearch.index_name = "test_index"
            results = await hybrid_search(
                "test query", search_type="bm25", client=mock_client
            )

        assert len(results) == 1
        assert results[0].chunk_text == "hello"

    @pytest.mark.asyncio
    async def test_empty_index(self) -> None:
        mock_client = MagicMock()
        mock_client.indices.exists.return_value = False

        with patch("src.retrieval.search.get_settings") as mock_settings:
            mock_settings.return_value.opensearch.index_name = "test_index"
            results = await hybrid_search("test", client=mock_client)

        assert results == []

    @pytest.mark.asyncio
    async def test_vector_mode(self) -> None:
        mock_client = MagicMock()
        mock_client.indices.exists.return_value = True
        mock_client.search.return_value = {"hits": {"hits": []}}

        mock_gateway = MagicMock()
        mock_embed = AsyncMock(return_value=[0.1] * 1536)
        mock_gateway.get_embedding_model.return_value.aembed_query = mock_embed

        with patch("src.retrieval.search.get_settings") as mock_settings:
            mock_settings.return_value.opensearch.index_name = "test_index"
            results = await hybrid_search(
                "test", search_type="vector",
                gateway=mock_gateway, client=mock_client,
            )

        assert results == []
        mock_embed.assert_awaited_once()
