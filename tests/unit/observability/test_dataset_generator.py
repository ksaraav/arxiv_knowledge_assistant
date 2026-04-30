# ============================================
# Tests — Dataset Generator
# ============================================
"""Unit tests for src/observability/dataset_generator.py."""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.observability.dataset_generator import (
    GenerationStrategy,
    _generate_qa_pairs,
    _retrieve_paper_chunks,
)


def _mock_paper_data(chunks_text: str = "Some paper text.") -> dict:
    """Helper to build mock paper_data dict for tests."""
    return {
        "paper": {
            "title": "Attention Is All You Need",
            "authors": "Vaswani et al.",
            "abstract": "We propose a new architecture.",
            "published_date": "2017-06-12",
            "categories": "cs.CL, cs.LG",
            "arxiv_id": "1706.03762",
        },
        "chunks_text": chunks_text,
        "total_chunks": 1,
        "sampled_chunks": 1,
    }


class TestGenerateQaPairs:
    """Tests for LLM-based Q&A generation."""

    @pytest.mark.asyncio
    async def test_parses_valid_json_response(self) -> None:
        """Should parse well-formed JSON from LLM."""
        qa_data = [
            {
                "question": "What is the Transformer?",
                "expected_answer": "A model based on attention.",
                "difficulty": "easy",
                "category": "factual",
            },
            {
                "question": "How many heads are used?",
                "expected_answer": "Eight parallel attention heads.",
                "difficulty": "medium",
                "category": "factual",
            },
        ]

        mock_response = MagicMock()
        mock_response.content = json.dumps(qa_data)

        mock_chat_model = AsyncMock()
        mock_chat_model.ainvoke.return_value = mock_response

        mock_gateway = MagicMock()
        mock_gateway.get_chat_model.return_value = mock_chat_model

        result = await _generate_qa_pairs(
            paper_data=_mock_paper_data("Some paper text about transformers."),
            num_questions=2,
            strategy=GenerationStrategy.FACTUAL,
            gateway=mock_gateway,
        )

        assert len(result) == 2
        assert result[0]["question"] == "What is the Transformer?"
        assert result[1]["expected_answer"] == "Eight parallel attention heads."

    @pytest.mark.asyncio
    async def test_handles_markdown_code_block(self) -> None:
        """Should extract JSON from markdown code block."""
        qa_data = [{"question": "Q?", "expected_answer": "A."}]

        mock_response = MagicMock()
        mock_response.content = f"```json\n{json.dumps(qa_data)}\n```"

        mock_chat_model = AsyncMock()
        mock_chat_model.ainvoke.return_value = mock_response

        mock_gateway = MagicMock()
        mock_gateway.get_chat_model.return_value = mock_chat_model

        result = await _generate_qa_pairs(
            paper_data=_mock_paper_data(),
            num_questions=1,
            strategy=GenerationStrategy.MIXED,
            gateway=mock_gateway,
        )

        assert len(result) == 1
        assert result[0]["question"] == "Q?"

    @pytest.mark.asyncio
    async def test_skips_invalid_items(self) -> None:
        """Should skip items missing required fields."""
        qa_data = [
            {"question": "Valid?", "expected_answer": "Yes."},
            {"question": "Missing answer field"},
            {"expected_answer": "Missing question field"},
        ]

        mock_response = MagicMock()
        mock_response.content = json.dumps(qa_data)

        mock_chat_model = AsyncMock()
        mock_chat_model.ainvoke.return_value = mock_response

        mock_gateway = MagicMock()
        mock_gateway.get_chat_model.return_value = mock_chat_model

        result = await _generate_qa_pairs(
            paper_data=_mock_paper_data(),
            num_questions=3,
            strategy=GenerationStrategy.FACTUAL,
            gateway=mock_gateway,
        )

        assert len(result) == 1

    @pytest.mark.asyncio
    async def test_returns_empty_on_invalid_json(self) -> None:
        """Should return empty list on unparseable response."""
        mock_response = MagicMock()
        mock_response.content = "This is not JSON at all."

        mock_chat_model = AsyncMock()
        mock_chat_model.ainvoke.return_value = mock_response

        mock_gateway = MagicMock()
        mock_gateway.get_chat_model.return_value = mock_chat_model

        result = await _generate_qa_pairs(
            paper_data=_mock_paper_data(),
            num_questions=5,
            strategy=GenerationStrategy.MIXED,
            gateway=mock_gateway,
        )

        assert result == []

    @pytest.mark.asyncio
    async def test_returns_empty_on_llm_error(self) -> None:
        """Should return empty list when LLM call fails."""
        mock_gateway = MagicMock()
        mock_gateway.get_chat_model.side_effect = RuntimeError("No provider")

        result = await _generate_qa_pairs(
            paper_data=_mock_paper_data(),
            num_questions=5,
            strategy=GenerationStrategy.CONCEPTUAL,
            gateway=mock_gateway,
        )

        assert result == []


class TestRetrievePaperChunks:
    """Tests for chunk retrieval from DB."""

    @pytest.mark.asyncio
    async def test_retrieves_and_concatenates_chunks(self) -> None:
        """Should fetch chunks from DB and return paper data dict."""
        mock_chunk1 = MagicMock()
        mock_chunk1.chunk_text = "Chunk one text"
        mock_chunk1.chunk_index = 0
        mock_chunk1.section_title = "Abstract"
        mock_chunk1.chunk_type = "text"
        mock_chunk1.page_num = 1

        mock_chunk2 = MagicMock()
        mock_chunk2.chunk_text = "Chunk two text"
        mock_chunk2.chunk_index = 1
        mock_chunk2.section_title = "Methods"
        mock_chunk2.chunk_type = "text"
        mock_chunk2.page_num = 3

        mock_paper = MagicMock()
        mock_paper.id = 1
        mock_paper.title = "Attention Is All You Need"
        mock_paper.authors = ["Vaswani", "Shazeer"]
        mock_paper.abstract = "We propose the Transformer."
        mock_paper.published_date = "2017-06-12"
        mock_paper.categories = ["cs.CL"]

        mock_scalars = MagicMock()
        mock_scalars.all.return_value = [mock_chunk1, mock_chunk2]

        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars

        mock_session = AsyncMock()
        mock_session.execute.return_value = mock_result

        async def mock_get_session():
            yield mock_session

        with patch(
            "src.observability.dataset_generator.get_async_session",
            mock_get_session,
        ), patch(
            "src.observability.dataset_generator.get_paper_by_arxiv_id",
            new_callable=AsyncMock,
            return_value=mock_paper,
        ):
            result = await _retrieve_paper_chunks("1706.03762")

        assert "paper" in result
        assert result["paper"]["title"] == "Attention Is All You Need"
        assert result["paper"]["abstract"] == "We propose the Transformer."
        assert "Chunk one text" in result["chunks_text"]
        assert "Chunk two text" in result["chunks_text"]
        assert "Section: Abstract" in result["chunks_text"]
        assert "Section: Methods" in result["chunks_text"]
        assert result["sampled_chunks"] == 2

    @pytest.mark.asyncio
    async def test_returns_empty_when_paper_not_found(self) -> None:
        """Should return empty dict when paper doesn't exist."""
        mock_session = AsyncMock()

        async def mock_get_session():
            yield mock_session

        with patch(
            "src.observability.dataset_generator.get_async_session",
            mock_get_session,
        ), patch(
            "src.observability.dataset_generator.get_paper_by_arxiv_id",
            new_callable=AsyncMock,
            return_value=None,
        ):
            result = await _retrieve_paper_chunks("9999.99999")

        assert result == {}

    @pytest.mark.asyncio
    async def test_samples_evenly_when_too_many_chunks(self) -> None:
        """Should sample evenly across paper when chunks exceed max."""
        chunks = []
        for i in range(30):
            c = MagicMock()
            c.chunk_text = f"Chunk {i}"
            c.chunk_index = i
            c.section_title = f"Section {i}"
            c.chunk_type = "text"
            c.page_num = i
            chunks.append(c)

        mock_paper = MagicMock()
        mock_paper.id = 1
        mock_paper.title = "Test Paper"
        mock_paper.authors = ["Author"]
        mock_paper.abstract = "Abstract text."
        mock_paper.published_date = "2024-01-01"
        mock_paper.categories = ["cs.AI"]

        mock_scalars = MagicMock()
        mock_scalars.all.return_value = chunks

        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars

        mock_session = AsyncMock()
        mock_session.execute.return_value = mock_result

        async def mock_get_session():
            yield mock_session

        with patch(
            "src.observability.dataset_generator.get_async_session",
            mock_get_session,
        ), patch(
            "src.observability.dataset_generator.get_paper_by_arxiv_id",
            new_callable=AsyncMock,
            return_value=mock_paper,
        ):
            result = await _retrieve_paper_chunks("1706.03762", max_chunks=5)

        # Should have exactly 5 chunks separated by ---
        parts = result["chunks_text"].split("\n\n---\n\n")
        assert len(parts) == 5
        assert result["sampled_chunks"] == 5


class TestGenerationStrategy:
    """Tests for strategy enum."""

    def test_all_strategies_have_prompts(self) -> None:
        """Every strategy should have a corresponding prompt."""
        from src.observability.dataset_generator import _STRATEGY_PROMPTS

        for strategy in GenerationStrategy:
            assert strategy in _STRATEGY_PROMPTS

    def test_strategy_from_string(self) -> None:
        """Should create strategy from string value."""
        assert GenerationStrategy("factual") == GenerationStrategy.FACTUAL
        assert GenerationStrategy("adversarial") == GenerationStrategy.ADVERSARIAL

    def test_invalid_strategy_raises(self) -> None:
        """Should raise ValueError for invalid strategy."""
        with pytest.raises(ValueError):
            GenerationStrategy("nonexistent")
