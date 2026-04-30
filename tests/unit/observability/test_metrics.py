# ============================================
# Tests — Metrics
# ============================================
"""Unit tests for src/observability/metrics.py."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.observability.metrics import (
    THRESHOLDS,
    check_thresholds,
    compute_answer_correctness,
    compute_answer_relevancy,
    compute_context_precision,
    compute_faithfulness,
)


@pytest.fixture
def mock_gateway() -> MagicMock:
    """Create a mock LLM gateway that returns numeric scores."""
    gateway = MagicMock()
    mock_chat = AsyncMock()
    mock_chat.ainvoke.return_value = MagicMock(content="0.85")
    gateway.get_chat_model.return_value = mock_chat
    return gateway


class TestComputeMetrics:
    """Tests for individual metric computation."""

    @pytest.mark.asyncio
    async def test_answer_correctness(self, mock_gateway: MagicMock) -> None:
        score = await compute_answer_correctness("gen", "expected", mock_gateway)
        assert score == 0.85

    @pytest.mark.asyncio
    async def test_faithfulness(self, mock_gateway: MagicMock) -> None:
        score = await compute_faithfulness("answer", ["ctx1", "ctx2"], mock_gateway)
        assert score == 0.85

    @pytest.mark.asyncio
    async def test_faithfulness_no_contexts(self, mock_gateway: MagicMock) -> None:
        score = await compute_faithfulness("answer", [], mock_gateway)
        assert score == 0.0

    @pytest.mark.asyncio
    async def test_answer_relevancy(self, mock_gateway: MagicMock) -> None:
        score = await compute_answer_relevancy("question", "answer", mock_gateway)
        assert score == 0.85

    @pytest.mark.asyncio
    async def test_context_precision(self, mock_gateway: MagicMock) -> None:
        score = await compute_context_precision(
            "question", ["ctx1"], "expected", mock_gateway
        )
        assert score == 0.85

    @pytest.mark.asyncio
    async def test_context_precision_no_contexts(self, mock_gateway: MagicMock) -> None:
        score = await compute_context_precision("q", [], "a", mock_gateway)
        assert score == 0.0

    @pytest.mark.asyncio
    async def test_score_clamped_high(self, mock_gateway: MagicMock) -> None:
        mock_chat = AsyncMock()
        mock_chat.ainvoke.return_value = MagicMock(content="1.5")
        mock_gateway.get_chat_model.return_value = mock_chat
        score = await compute_answer_correctness("gen", "exp", mock_gateway)
        assert score == 1.0

    @pytest.mark.asyncio
    async def test_score_parse_failure(self, mock_gateway: MagicMock) -> None:
        mock_chat = AsyncMock()
        mock_chat.ainvoke.return_value = MagicMock(content="not a number")
        mock_gateway.get_chat_model.return_value = mock_chat
        score = await compute_answer_correctness("gen", "exp", mock_gateway)
        assert score == 0.0


class TestCheckThresholds:
    """Tests for threshold checking."""

    def test_all_pass(self) -> None:
        scores = {
            "answer_correctness": 0.9,
            "faithfulness": 0.9,
            "answer_relevancy": 0.9,
            "context_precision": 0.9,
        }
        violations = check_thresholds(scores)
        assert violations == []

    def test_some_fail(self) -> None:
        scores = {
            "answer_correctness": 0.5,
            "faithfulness": 0.9,
            "answer_relevancy": 0.3,
            "context_precision": 0.9,
        }
        violations = check_thresholds(scores)
        assert len(violations) == 2

    def test_missing_metric(self) -> None:
        violations = check_thresholds({})
        assert len(violations) == len(THRESHOLDS)
