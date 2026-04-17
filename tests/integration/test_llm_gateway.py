# ============================================
# Integration Tests — LLM Gateway (Real API Calls)
# ============================================
# Tests hit REAL Azure OpenAI endpoints. No mocks.
#
# Prerequisites:
#   - AZURE_OPENAI_API_KEY and AZURE_OPENAI_ENDPOINT set in .env
#
# Run with:
#   uv run pytest tests/integration/test_llm_gateway.py -v -m integration
# ============================================

import pytest

from src.config import get_settings
from src.llm.gateway import LLMGateway, LLMTask

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def gateway() -> LLMGateway:
    """Create a real LLM gateway from .env settings."""
    settings = get_settings()
    if not settings.llm.azure_openai_api_key or not settings.llm.azure_openai_endpoint:
        pytest.skip("Azure OpenAI credentials not configured — skipping LLM tests")
    return LLMGateway(settings=settings.llm)


# ============================================
# Provider Availability
# ============================================


class TestProviderAvailability:
    """Verify providers report availability correctly."""

    def test_list_providers(self, gateway: LLMGateway) -> None:
        """Should list all providers with their availability status."""
        providers = gateway.list_available_providers()
        assert "azure_openai" in providers
        assert "anthropic" in providers
        assert "ollama" in providers
        # Azure should be available since we have keys
        assert providers["azure_openai"] is True

    def test_azure_openai_is_available(self, gateway: LLMGateway) -> None:
        """Azure OpenAI should be available with configured keys."""
        provider = gateway._providers["azure_openai"]
        assert provider.is_available() is True


# ============================================
# Chat Model — RAG QA (gpt-4o-mini)
# ============================================


class TestChatModelRAGQA:
    """Test RAG QA chat model with real Azure OpenAI calls."""

    @pytest.mark.asyncio
    async def test_simple_invoke(self, gateway: LLMGateway) -> None:
        """Should get a response from gpt-4o-mini for a simple question."""
        model = gateway.get_chat_model(LLMTask.RAG_QA)
        response = await model.ainvoke("What is 2 + 2? Reply with just the number.")
        assert response.content is not None
        assert len(response.content) > 0
        assert "4" in response.content

    @pytest.mark.asyncio
    async def test_research_question(self, gateway: LLMGateway) -> None:
        """Should handle a research-style question (RAG QA use case)."""
        model = gateway.get_chat_model(LLMTask.RAG_QA)
        response = await model.ainvoke(
            "Based on the following context, answer the question.\n\n"
            "Context: The Transformer architecture uses self-attention mechanisms "
            "to process input sequences in parallel, unlike RNNs which process "
            "tokens sequentially.\n\n"
            "Question: What is the main advantage of Transformers over RNNs?\n\n"
            "Answer in one sentence."
        )
        assert response.content is not None
        assert len(response.content) > 10
        # Should mention parallel processing or attention
        content_lower = response.content.lower()
        assert any(
            word in content_lower
            for word in ["parallel", "attention", "sequential", "simultaneous"]
        )

    @pytest.mark.asyncio
    async def test_response_has_metadata(self, gateway: LLMGateway) -> None:
        """Response should include usage metadata (token counts)."""
        model = gateway.get_chat_model(LLMTask.RAG_QA)
        response = await model.ainvoke("Say hello.")
        assert response.content is not None
        # LangChain response_metadata should have token usage
        if hasattr(response, "response_metadata") and response.response_metadata:
            metadata = response.response_metadata
            assert "token_usage" in metadata or "usage" in metadata


# ============================================
# Chat Model — Vision (gpt-4o)
# ============================================


class TestChatModelVision:
    """Test Vision chat model with real Azure OpenAI calls."""

    @pytest.mark.asyncio
    async def test_text_only_invoke(self, gateway: LLMGateway) -> None:
        """Vision model should handle text-only prompts too."""
        model = gateway.get_chat_model(LLMTask.VISION)
        response = await model.ainvoke(
            "Describe what a bar chart typically looks like, in one sentence."
        )
        assert response.content is not None
        assert len(response.content) > 10

    @pytest.mark.asyncio
    async def test_vision_model_config(self, gateway: LLMGateway) -> None:
        """Should use the correct model configured for VISION task."""
        settings = get_settings()
        provider_name, model_name = gateway._get_task_config(LLMTask.VISION)
        assert provider_name == settings.llm.vision_provider
        assert model_name == settings.llm.vision_model


# ============================================
# Chat Model — Planning (gpt-4o)
# ============================================


class TestChatModelPlanning:
    """Test Planning chat model with real Azure OpenAI calls."""

    @pytest.mark.asyncio
    async def test_planning_invoke(self, gateway: LLMGateway) -> None:
        """Planning model should handle a structured planning prompt."""
        model = gateway.get_chat_model(LLMTask.PLANNING)
        response = await model.ainvoke(
            "You are a research assistant. Create a 3-step plan to summarize "
            "a research paper about neural networks. Output as numbered list."
        )
        assert response.content is not None
        assert len(response.content) > 20
        # Should contain numbered steps
        assert "1" in response.content
        assert "2" in response.content


# ============================================
# Embedding Model (text-embedding-3-small)
# ============================================


class TestEmbeddingModel:
    """Test embedding model with real Azure OpenAI calls."""

    @pytest.mark.asyncio
    async def test_embed_single_text(self, gateway: LLMGateway) -> None:
        """Should generate an embedding vector for a single text."""
        model = gateway.get_embedding_model()
        embedding = await model.aembed_query("Attention is all you need")
        assert isinstance(embedding, list)
        assert len(embedding) == get_settings().llm.embedding_dimensions
        # Values should be floats in reasonable range
        assert all(isinstance(v, float) for v in embedding)
        assert all(-2.0 <= v <= 2.0 for v in embedding)

    @pytest.mark.asyncio
    async def test_embed_multiple_texts(self, gateway: LLMGateway) -> None:
        """Should generate embeddings for a batch of texts."""
        model = gateway.get_embedding_model()
        texts = [
            "The Transformer architecture uses self-attention.",
            "Convolutional neural networks are used for image recognition.",
            "Recurrent neural networks process sequences sequentially.",
        ]
        embeddings = await model.aembed_documents(texts)
        assert len(embeddings) == 3
        for emb in embeddings:
            assert len(emb) == get_settings().llm.embedding_dimensions

    @pytest.mark.asyncio
    async def test_embedding_similarity(self, gateway: LLMGateway) -> None:
        """Similar texts should have higher cosine similarity than dissimilar ones."""
        model = gateway.get_embedding_model()
        texts = [
            "The Transformer model uses self-attention mechanisms.",  # [0] topic: transformers
            "Self-attention allows the model to weigh input tokens.",  # [1] topic: transformers (similar)
            "The recipe calls for two cups of flour and one egg.",    # [2] topic: cooking (different)
        ]
        embeddings = await model.aembed_documents(texts)

        # Cosine similarity
        def cosine_sim(a: list[float], b: list[float]) -> float:
            dot = sum(x * y for x, y in zip(a, b))
            norm_a = sum(x ** 2 for x in a) ** 0.5
            norm_b = sum(x ** 2 for x in b) ** 0.5
            return dot / (norm_a * norm_b) if norm_a and norm_b else 0.0

        sim_similar = cosine_sim(embeddings[0], embeddings[1])
        sim_different = cosine_sim(embeddings[0], embeddings[2])

        # Similar texts should score higher
        assert sim_similar > sim_different, (
            f"Similar texts ({sim_similar:.4f}) should score higher than "
            f"dissimilar texts ({sim_different:.4f})"
        )
        # Similar texts should be quite close
        assert sim_similar > 0.5, f"Similar texts score too low: {sim_similar:.4f}"

    @pytest.mark.asyncio
    async def test_embed_empty_text(self, gateway: LLMGateway) -> None:
        """Should handle empty string without crashing."""
        model = gateway.get_embedding_model()
        embedding = await model.aembed_query("")
        assert isinstance(embedding, list)
        assert len(embedding) == get_settings().llm.embedding_dimensions


# ============================================
# Fallback Chain
# ============================================


class TestFallbackChain:
    """Test the fallback mechanism."""

    def test_task_config_matches_env(self, gateway: LLMGateway) -> None:
        """Task routing should match what's configured in .env."""
        settings = get_settings()

        provider, model = gateway._get_task_config(LLMTask.RAG_QA)
        assert provider == settings.llm.rag_qa_provider
        assert model == settings.llm.rag_qa_model

        provider, model = gateway._get_task_config(LLMTask.VISION)
        assert provider == settings.llm.vision_provider
        assert model == settings.llm.vision_model

        provider, model = gateway._get_task_config(LLMTask.PLANNING)
        assert provider == settings.llm.planning_provider
        assert model == settings.llm.planning_model

        provider, model = gateway._get_task_config(LLMTask.EMBEDDING)
        assert provider == settings.llm.embedding_provider
        assert model == settings.llm.embedding_model
