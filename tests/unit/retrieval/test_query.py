# ============================================
# Unit Tests — Query Rewriter
# ============================================

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from src.retrieval.query import rewrite_query


class TestRewriteQuery:
    """Tests for query rewriting."""

    @pytest.mark.asyncio
    async def test_returns_original_on_failure(self) -> None:
        mock_gateway = MagicMock()
        mock_gateway.get_chat_model.side_effect = RuntimeError("no provider")

        result = await rewrite_query("test query", gateway=mock_gateway)
        assert result == ["test query"]

    @pytest.mark.asyncio
    async def test_includes_original_query(self) -> None:
        mock_response = MagicMock()
        mock_response.content = "rewritten query 1\nrewritten query 2"

        mock_model = MagicMock()
        mock_model.ainvoke = AsyncMock(return_value=mock_response)

        mock_gateway = MagicMock()
        mock_gateway.get_chat_model.return_value = mock_model

        result = await rewrite_query("how does it scale?", gateway=mock_gateway)
        assert result[0] == "how does it scale?"
        assert len(result) == 3

    @pytest.mark.asyncio
    async def test_with_paper_context(self) -> None:
        mock_response = MagicMock()
        mock_response.content = "transformer scaling"

        mock_model = MagicMock()
        mock_model.ainvoke = AsyncMock(return_value=mock_response)

        mock_gateway = MagicMock()
        mock_gateway.get_chat_model.return_value = mock_model

        result = await rewrite_query(
            "how does it scale?",
            paper_title="Attention Is All You Need",
            gateway=mock_gateway,
        )
        assert len(result) >= 1
