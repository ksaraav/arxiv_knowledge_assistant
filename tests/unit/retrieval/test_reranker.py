# ============================================
# Unit Tests — Re-Ranker
# ============================================

import pytest
from unittest.mock import MagicMock, patch

from src.api.v1.schemas.search import SearchResult
from src.retrieval.reranker import rerank


def _make_result(chunk_id: str, text: str, score: float) -> SearchResult:
    """Helper to create a SearchResult."""
    return SearchResult(
        chunk_id=chunk_id,
        arxiv_id="1706.03762",
        paper_title="Test Paper",
        section_title="Section",
        chunk_text=text,
        score=score,
        chunk_type="text",
    )


class TestRerank:
    """Tests for the rerank function."""

    @pytest.mark.asyncio
    async def test_empty_results(self) -> None:
        results = await rerank("test query", [])
        assert results == []

    @pytest.mark.asyncio
    async def test_reranker_unavailable_fallback(self) -> None:
        results = [
            _make_result("1", "chunk a", 0.9),
            _make_result("2", "chunk b", 0.8),
        ]
        with patch("src.retrieval.reranker._load_reranker_model", side_effect=ImportError("no model")):
            reranked = await rerank("test", results, top_k=2)

        assert len(reranked) == 2
        # Should return original order when reranker fails
        assert reranked[0].chunk_id == "1"

    @pytest.mark.asyncio
    async def test_reranker_reorders(self) -> None:
        results = [
            _make_result("1", "irrelevant text", 0.9),
            _make_result("2", "very relevant text", 0.5),
        ]
        mock_model = MagicMock()
        # Reranker gives higher score to second result
        mock_model.predict.return_value = [0.2, 0.95]

        with patch("src.retrieval.reranker._load_reranker_model", return_value=mock_model):
            reranked = await rerank("relevant query", results, top_k=2)

        assert reranked[0].chunk_id == "2"
        assert reranked[0].score == pytest.approx(0.95)

    @pytest.mark.asyncio
    async def test_top_k_limits(self) -> None:
        results = [_make_result(str(i), f"chunk {i}", 0.5) for i in range(10)]
        mock_model = MagicMock()
        mock_model.predict.return_value = list(range(10))

        with patch("src.retrieval.reranker._load_reranker_model", return_value=mock_model):
            reranked = await rerank("test", results, top_k=3)

        assert len(reranked) == 3
