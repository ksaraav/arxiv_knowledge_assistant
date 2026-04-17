# ============================================
# Application Configuration
# Uses Pydantic BaseSettings for env var loading
# ============================================

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings


class PostgresSettings(BaseSettings):
    """Postgres connection settings."""

    user: str = Field(default="arxiv_admin", alias="POSTGRES_USER")
    password: str = Field(default="arxiv_secret", alias="POSTGRES_PASSWORD")
    host: str = Field(default="localhost", alias="POSTGRES_HOST")
    port: int = Field(default=5432, alias="POSTGRES_PORT")
    db: str = Field(default="arxiv_knowledge", alias="POSTGRES_DB")

    @property
    def database_url(self) -> str:
        return f"postgresql+asyncpg://{self.user}:{self.password}@{self.host}:{self.port}/{self.db}"

    @property
    def sync_database_url(self) -> str:
        return f"postgresql+psycopg2://{self.user}:{self.password}@{self.host}:{self.port}/{self.db}"

    model_config = {"env_file": ".env", "env_prefix": "", "populate_by_name": True, "extra": "ignore"}


class OpenSearchSettings(BaseSettings):
    """OpenSearch connection settings."""

    host: str = Field(default="localhost", alias="OPENSEARCH_HOST")
    port: int = Field(default=9200, alias="OPENSEARCH_PORT")
    index_name: str = Field(default="arxiv_chunks", alias="OPENSEARCH_INDEX")

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    model_config = {"env_file": ".env", "env_prefix": "", "populate_by_name": True, "extra": "ignore"}


class AirflowSettings(BaseSettings):
    """Airflow connection settings."""

    host: str = Field(default="localhost", alias="AIRFLOW_HOST")
    port: int = Field(default=8080, alias="AIRFLOW_PORT")
    username: str = Field(default="admin", alias="AIRFLOW_USERNAME")
    password: str = Field(default="admin", alias="AIRFLOW_PASSWORD")

    @property
    def api_url(self) -> str:
        return f"http://{self.host}:{self.port}/api/v1"

    model_config = {"env_file": ".env", "env_prefix": "", "populate_by_name": True, "extra": "ignore"}


class LLMProviderConfig(BaseSettings):
    """Configuration for a single LLM provider."""

    provider: str = ""
    model: str = ""


class LLMSettings(BaseSettings):
    """LLM provider settings."""

    # Azure OpenAI
    azure_openai_api_key: str = Field(default="", alias="AZURE_OPENAI_API_KEY")
    azure_openai_endpoint: str = Field(default="", alias="AZURE_OPENAI_ENDPOINT")
    azure_openai_api_version: str = Field(
        default="2024-10-21", alias="AZURE_OPENAI_API_VERSION"
    )

    # Anthropic
    anthropic_api_key: str = Field(default="", alias="ANTHROPIC_API_KEY")

    # GitHub Copilot
    github_token: str = Field(default="", alias="GITHUB_TOKEN")

    # Ollama
    ollama_base_url: str = Field(
        default="http://localhost:11434", alias="OLLAMA_BASE_URL"
    )

    # Model assignments (task → model)
    rag_qa_model: str = Field(default="gpt-4o-mini", alias="RAG_QA_MODEL")
    rag_qa_provider: str = Field(default="azure_openai", alias="RAG_QA_PROVIDER")

    vision_model: str = Field(default="gpt-4o", alias="VISION_MODEL")
    vision_provider: str = Field(default="azure_openai", alias="VISION_PROVIDER")

    planning_model: str = Field(default="gpt-4o", alias="PLANNING_MODEL")
    planning_provider: str = Field(default="azure_openai", alias="PLANNING_PROVIDER")

    embedding_model: str = Field(
        default="text-embedding-3-small", alias="EMBEDDING_MODEL"
    )
    embedding_provider: str = Field(
        default="azure_openai", alias="EMBEDDING_PROVIDER"
    )
    embedding_dimensions: int = Field(
        default=1536, alias="EMBEDDING_DIMENSIONS"
    )

    reranker_model: str = Field(
        default="BAAI/bge-reranker-v2-m3", alias="RERANKER_MODEL"
    )

    model_config = {"env_file": ".env", "env_prefix": "", "populate_by_name": True, "extra": "ignore"}


class LangFuseSettings(BaseSettings):
    """LangFuse observability settings."""

    public_key: str = Field(default="", alias="LANGFUSE_PUBLIC_KEY")
    secret_key: str = Field(default="", alias="LANGFUSE_SECRET_KEY")
    host: str = Field(default="http://localhost:3000", alias="LANGFUSE_HOST")

    model_config = {"env_file": ".env", "env_prefix": "", "populate_by_name": True, "extra": "ignore"}


class AuthSettings(BaseSettings):
    """Authentication settings."""

    secret_key: str = Field(
        default="change-this-to-a-random-secret-key", alias="APP_SECRET_KEY"
    )
    jwt_secret: str = Field(
        default="change-this-to-a-random-jwt-secret", alias="JWT_SECRET_KEY"
    )
    jwt_algorithm: str = "HS256"
    jwt_expiration_minutes: int = 60 * 24  # 24 hours

    # Default admin credentials
    default_admin_username: str = Field(
        default="admin", alias="DEFAULT_ADMIN_USERNAME"
    )
    default_admin_password: str = Field(
        default="admin", alias="DEFAULT_ADMIN_PASSWORD"
    )

    model_config = {"env_file": ".env", "env_prefix": "", "populate_by_name": True, "extra": "ignore"}


class RetrievalSettings(BaseSettings):
    """Retrieval pipeline settings."""

    top_k_search: int = 20
    top_k_rerank: int = 5
    rrf_bm25_weight: float = 0.4
    rrf_vector_weight: float = 0.6
    chunk_size: int = 1000
    chunk_overlap: int = 200

    model_config = {"env_file": ".env", "env_prefix": "RETRIEVAL_", "populate_by_name": True, "extra": "ignore"}


class SchedulerSettings(BaseSettings):
    """Auto-fetch scheduler settings."""

    enabled: bool = Field(default=False, alias="SCHEDULER_ENABLED")
    cron_schedule: str = Field(default="0 2 * * *", alias="SCHEDULER_CRON")
    categories: list[str] = Field(
        default=["cs.AI", "cs.CL", "cs.LG", "cs.CV"],
        alias="SCHEDULER_CATEGORIES",
    )
    max_papers_per_category: int = Field(
        default=10, alias="SCHEDULER_MAX_PAPERS"
    )

    model_config = {"env_file": ".env", "env_prefix": "", "populate_by_name": True, "extra": "ignore"}


class DataSettings(BaseSettings):
    """Data directory settings for PDFs, figures, and other artifacts."""

    base_dir: str = Field(default="data", alias="DATA_BASE_DIR")
    pdfs_dir: str = Field(default="data/pdfs", alias="DATA_PDFS_DIR")
    figures_dir: str = Field(default="data/figures", alias="DATA_FIGURES_DIR")

    model_config = {"env_file": ".env", "env_prefix": "", "populate_by_name": True, "extra": "ignore"}


class Settings(BaseSettings):
    """Root settings — aggregates all sub-settings."""

    app_name: str = "ArXiv Knowledge Assistant"
    app_version: str = "0.1.0"
    debug: bool = Field(default=False, alias="DEBUG")

    postgres: PostgresSettings = PostgresSettings()
    opensearch: OpenSearchSettings = OpenSearchSettings()
    airflow: AirflowSettings = AirflowSettings()
    llm: LLMSettings = LLMSettings()
    langfuse: LangFuseSettings = LangFuseSettings()
    auth: AuthSettings = AuthSettings()
    retrieval: RetrievalSettings = RetrievalSettings()
    scheduler: SchedulerSettings = SchedulerSettings()
    data: DataSettings = DataSettings()

    model_config = {"env_file": ".env", "env_prefix": "", "populate_by_name": True, "extra": "ignore"}


@lru_cache
def get_settings() -> Settings:
    """Get cached application settings. Reads from environment/.env."""
    return Settings()
