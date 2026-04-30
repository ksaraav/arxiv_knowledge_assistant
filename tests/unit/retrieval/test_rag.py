# ============================================
# Unit Tests — RAG QA Chain
# ============================================

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from src.api.v1.schemas.search import SearchResult
from src.retrieval.rag import generate_answer, _format_sources


def _make_result(chunk_id: str, text: str) -> SearchResult:
    return SearchResult(
        chunk_id=chunk_id,
        arxiv_id="1706.03762",
        paper_title="Attention Is All You Need",
        section_title="Introduction",
        chunk_text=text,
        score=0.9,
        chunk_type="text",
    )


class TestFormatSources:
    """Tests for source formatting."""

    def test_formats_sources(self) -> None:
        sources = [_make_result("1", "chunk one"), _make_result("2", "chunk two")]
        formatted = _format_sources(sources)
        assert "[1]" in formatted
        assert "[2]" in formatted
        assert "chunk one" in formatted
        assert "Attention Is All You Need" in formatted

    def test_empty_sources(self) -> None:
        assert _format_sources([]) == ""


class TestGenerateAnswer:
    """Tests for RAG answer generation."""

    @pytest.mark.asyncio
    async def test_no_sources(self) -> None:
        response = await generate_answer("test question", [])
        assert "No relevant sources" in response.answer
        assert response.sources == []
        assert response.model == "none"

    @pytest.mark.asyncio
    async def test_generates_answer(self) -> None:
        sources = [_make_result("1", "The transformer uses self-attention.")]

        mock_response = MagicMock()
        mock_response.content = "According to the paper [1], the transformer uses self-attention."
        mock_response.usage_metadata = {"total_tokens": 150}

        mock_chat = AsyncMock(return_value=mock_response)

        mock_gateway = MagicMock()
        mock_model = MagicMock()
        mock_model.ainvoke = mock_chat
        mock_gateway.get_chat_model.return_value = mock_model

        with patch("src.retrieval.rag.get_settings") as mock_settings:
            mock_settings.return_value.llm.rag_qa_provider = "azure_openai"
            mock_settings.return_value.llm.rag_qa_model = "gpt-4o-mini"
            response = await generate_answer(
                "What does the transformer use?",
                sources,
                gateway=mock_gateway,
            )

        assert "[1]" in response.answer
        assert response.tokens_used == 150
        assert len(response.sources) == 1
        assert "azure_openai" in response.model
