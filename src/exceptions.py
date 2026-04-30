# ============================================
# Custom Exceptions — ArXiv Knowledge Assistant
# ============================================


class ArxivAssistantError(Exception):
    """Base exception for the application."""

    def __init__(self, message: str, detail: str | None = None) -> None:
        self.message = message
        self.detail = detail
        super().__init__(self.message)


# --- Paper Errors ---

class PaperNotFoundError(ArxivAssistantError):
    """Raised when a paper is not found in the database."""
    pass


class PaperAlreadyExistsError(ArxivAssistantError):
    """Raised when attempting to create a paper that already exists."""
    pass


class PaperProcessingError(ArxivAssistantError):
    """Raised when paper processing fails."""
    pass


# --- Pipeline Errors ---

class PipelineError(ArxivAssistantError):
    """Raised when the ingestion pipeline fails."""
    pass


class PipelineAlreadyRunningError(ArxivAssistantError):
    """Raised when a pipeline is already running for the given paper."""
    pass


# --- ArXiv API Errors ---

class ArxivFetchError(ArxivAssistantError):
    """Raised when fetching from ArXiv API fails."""
    pass


class ArxivRateLimitError(ArxivAssistantError):
    """Raised when ArXiv API rate limit is hit."""
    pass


class InvalidArxivIdError(ArxivAssistantError):
    """Raised when an invalid ArXiv ID is provided."""
    pass


# --- PDF Processing Errors ---

class PDFExtractionError(ArxivAssistantError):
    """Raised when PDF text or figure extraction fails."""
    pass


class FigureAnalysisError(ArxivAssistantError):
    """Raised when vision LLM figure analysis fails."""
    pass


# --- LLM Errors ---

class LLMProviderError(ArxivAssistantError):
    """Raised when an LLM provider call fails."""
    pass


class LLMProviderUnavailableError(ArxivAssistantError):
    """Raised when no LLM provider is available for a task."""
    pass


class EmbeddingError(ArxivAssistantError):
    """Raised when embedding generation fails."""
    pass


# --- Search Errors ---

class SearchError(ArxivAssistantError):
    """Raised when OpenSearch query fails."""
    pass


class RerankerError(ArxivAssistantError):
    """Raised when re-ranking fails."""
    pass


class RAGError(ArxivAssistantError):
    """Raised when RAG answer generation fails."""
    pass


class IndexError(ArxivAssistantError):
    """Raised when OpenSearch indexing fails."""
    pass


# --- Job Errors ---

class JobNotFoundError(ArxivAssistantError):
    """Raised when a job is not found."""
    pass


# --- Auth Errors ---

class AuthenticationError(ArxivAssistantError):
    """Raised when authentication fails."""
    pass


class AuthorizationError(ArxivAssistantError):
    """Raised when user lacks required permissions."""
    pass
