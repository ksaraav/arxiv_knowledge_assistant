# ============================================
# LLM Gateway — Multi-Vendor Abstraction
# Supports: Azure OpenAI, Anthropic, GitHub Copilot, Ollama
# Configurable per task: RAG QA, Vision, Planning, Embedding
# ============================================

import logging
from abc import ABC, abstractmethod
from enum import Enum

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage

from src.config import LLMSettings, get_settings

logger = logging.getLogger(__name__)


class LLMTask(str, Enum):
    """Task types — each can be routed to a different model."""

    RAG_QA = "rag_qa"
    VISION = "vision"
    PLANNING = "planning"
    EMBEDDING = "embedding"
    EVALUATION = "evaluation"


class LLMProvider(ABC):
    """Abstract base for LLM providers."""

    @abstractmethod
    def get_chat_model(self, model: str, **kwargs) -> BaseChatModel:
        """Return a LangChain chat model instance."""
        ...

    @abstractmethod
    def get_embedding_model(self, model: str, **kwargs):
        """Return a LangChain embedding model instance."""
        ...

    @abstractmethod
    def is_available(self) -> bool:
        """Check if this provider is configured and reachable."""
        ...


class AzureOpenAIProvider(LLMProvider):
    """Azure OpenAI provider."""

    def __init__(self, settings: LLMSettings):
        self.settings = settings

    def get_chat_model(self, model: str, **kwargs) -> BaseChatModel:
        from langchain_openai import AzureChatOpenAI

        return AzureChatOpenAI(
            azure_deployment=model,
            azure_endpoint=self.settings.azure_openai_endpoint,
            api_key=self.settings.azure_openai_api_key,
            api_version=self.settings.azure_openai_api_version,
            **kwargs,
        )

    def get_embedding_model(self, model: str, **kwargs):
        from langchain_openai import AzureOpenAIEmbeddings

        return AzureOpenAIEmbeddings(
            azure_deployment=model,
            azure_endpoint=self.settings.azure_openai_endpoint,
            api_key=self.settings.azure_openai_api_key,
            api_version=self.settings.azure_openai_api_version,
            **kwargs,
        )

    def is_available(self) -> bool:
        return bool(
            self.settings.azure_openai_api_key
            and self.settings.azure_openai_endpoint
        )


class AnthropicProvider(LLMProvider):
    """Anthropic Claude provider."""

    def __init__(self, settings: LLMSettings):
        self.settings = settings

    def get_chat_model(self, model: str, **kwargs) -> BaseChatModel:
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(
            model=model,
            api_key=self.settings.anthropic_api_key,
            **kwargs,
        )

    def get_embedding_model(self, model: str, **kwargs):
        raise NotImplementedError("Anthropic does not provide embedding models.")

    def is_available(self) -> bool:
        return bool(self.settings.anthropic_api_key)


class OllamaProvider(LLMProvider):
    """Ollama local LLM provider."""

    def __init__(self, settings: LLMSettings):
        self.settings = settings

    def get_chat_model(self, model: str, **kwargs) -> BaseChatModel:
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=model,
            base_url=self.settings.ollama_base_url,
            **kwargs,
        )

    def get_embedding_model(self, model: str, **kwargs):
        from langchain_ollama import OllamaEmbeddings

        return OllamaEmbeddings(
            model=model,
            base_url=self.settings.ollama_base_url,
            **kwargs,
        )

    def is_available(self) -> bool:
        import httpx

        try:
            resp = httpx.get(f"{self.settings.ollama_base_url}/api/tags", timeout=5)
            return resp.status_code == 200
        except Exception:
            return False


class LLMGateway:
    """
    Multi-vendor LLM gateway with per-task routing and fallback.

    Usage:
        gateway = LLMGateway()
        chat_model = gateway.get_chat_model(LLMTask.RAG_QA)
        embeddings = gateway.get_embedding_model()
    """

    def __init__(self, settings: LLMSettings | None = None):
        self.settings = settings or get_settings().llm
        self._providers: dict[str, LLMProvider] = {}
        self._init_providers()

    def _init_providers(self):
        """Initialize all configured providers."""
        self._providers["azure_openai"] = AzureOpenAIProvider(self.settings)
        self._providers["anthropic"] = AnthropicProvider(self.settings)
        self._providers["ollama"] = OllamaProvider(self.settings)

    def _get_provider(self, provider_name: str) -> LLMProvider:
        """Get a provider by name."""
        if provider_name not in self._providers:
            raise ValueError(
                f"Unknown provider: {provider_name}. "
                f"Available: {list(self._providers.keys())}"
            )
        return self._providers[provider_name]

    def _get_task_config(self, task: LLMTask) -> tuple[str, str]:
        """Get (provider, model) for a task from config."""
        task_map = {
            LLMTask.RAG_QA: (self.settings.rag_qa_provider, self.settings.rag_qa_model),
            LLMTask.VISION: (self.settings.vision_provider, self.settings.vision_model),
            LLMTask.PLANNING: (
                self.settings.planning_provider,
                self.settings.planning_model,
            ),
            LLMTask.EMBEDDING: (
                self.settings.embedding_provider,
                self.settings.embedding_model,
            ),
            # Evaluation reuses RAG_QA model for LLM-as-judge scoring
            LLMTask.EVALUATION: (
                self.settings.rag_qa_provider,
                self.settings.rag_qa_model,
            ),
        }
        return task_map[task]

    def get_chat_model(self, task: LLMTask, **kwargs) -> BaseChatModel:
        """
        Get a chat model for the specified task.
        Falls back to next available provider if primary fails.

        Args:
            task: The LLM task type (RAG_QA, VISION, PLANNING)
            **kwargs: Additional kwargs passed to the model

        Returns:
            LangChain BaseChatModel instance
        """
        provider_name, model = self._get_task_config(task)
        provider = self._get_provider(provider_name)

        if provider.is_available():
            logger.info(f"Using {provider_name}/{model} for {task.value}")
            return provider.get_chat_model(model, **kwargs)

        # Fallback chain
        logger.warning(
            f"Primary provider {provider_name} not available for {task.value}, "
            f"trying fallbacks..."
        )
        return self._fallback_chat_model(task, exclude=provider_name, **kwargs)

    def _fallback_chat_model(
        self, task: LLMTask, exclude: str = "", **kwargs
    ) -> BaseChatModel:
        """Try fallback providers in order."""
        fallback_order = ["azure_openai", "anthropic", "ollama"]

        for name in fallback_order:
            if name == exclude:
                continue
            provider = self._providers[name]
            if provider.is_available():
                # Use a reasonable default model for each provider
                fallback_models = {
                    "azure_openai": "gpt-4o-mini",
                    "anthropic": "claude-sonnet-4-20250514",
                    "ollama": "llama3.1:8b",
                }
                model = fallback_models[name]
                logger.info(f"Falling back to {name}/{model} for {task.value}")
                return provider.get_chat_model(model, **kwargs)

        raise RuntimeError(
            f"No LLM provider available for task {task.value}. "
            f"Please configure at least one provider in .env"
        )

    def get_embedding_model(self, **kwargs):
        """Get the configured embedding model."""
        provider_name, model = self._get_task_config(LLMTask.EMBEDDING)
        provider = self._get_provider(provider_name)

        if provider.is_available():
            logger.info(f"Using {provider_name}/{model} for embeddings")
            return provider.get_embedding_model(model, **kwargs)

        # Fallback to Ollama embeddings
        logger.warning(
            f"Primary embedding provider {provider_name} not available, "
            f"falling back to Ollama."
        )
        ollama = self._providers["ollama"]
        if ollama.is_available():
            return ollama.get_embedding_model("nomic-embed-text", **kwargs)

        raise RuntimeError(
            "No embedding provider available. "
            "Please configure Azure OpenAI or Ollama."
        )

    def list_available_providers(self) -> dict[str, bool]:
        """List all providers and their availability."""
        return {
            name: provider.is_available()
            for name, provider in self._providers.items()
        }
