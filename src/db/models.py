# ============================================
# SQLAlchemy Database Models
# ============================================

import enum
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    """Base class for all models."""

    pass


# ============================================
# Enums
# ============================================


class PaperStatus(str, enum.Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class JobStatus(str, enum.Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class PipelineStep(str, enum.Enum):
    DOWNLOAD_PDF = "download_pdf"
    EXTRACT_TEXT = "extract_text"
    EXTRACT_FIGURES = "extract_figures"
    ANALYZE_FIGURES = "analyze_figures"
    CHUNK_TEXT = "chunk_text"
    EMBED_CHUNKS = "embed_chunks"
    INDEX_OPENSEARCH = "index_opensearch"
    STORE_POSTGRES = "store_postgres"


class UserRole(str, enum.Enum):
    ADMIN = "admin"
    USER = "user"


# ============================================
# Models
# ============================================


class User(Base):
    """Application users with role-based access."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(100), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(Enum(UserRole), nullable=False, default=UserRole.USER)
    is_active = Column(Boolean, default=True)
    must_change_password = Column(Boolean, default=False)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    sessions = relationship("ChatSession", back_populates="user")

    def __repr__(self) -> str:
        return f"<User(username={self.username}, role={self.role})>"


class Paper(Base):
    """ArXiv papers — metadata and processed content."""

    __tablename__ = "papers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    arxiv_id = Column(String(50), unique=True, nullable=False, index=True)
    title = Column(Text, nullable=False)
    authors = Column(JSONB, default=list)
    abstract = Column(Text)
    categories = Column(JSONB, default=list)
    published_date = Column(String(20))
    pdf_path = Column(Text)
    markdown_content = Column(Text)
    status = Column(
        Enum(PaperStatus), nullable=False, default=PaperStatus.PENDING
    )
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    chunks = relationship("Chunk", back_populates="paper", cascade="all, delete-orphan")
    figures = relationship(
        "FigureAnalysis", back_populates="paper", cascade="all, delete-orphan"
    )
    jobs = relationship("Job", back_populates="paper", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<Paper(arxiv_id={self.arxiv_id}, status={self.status})>"


class Chunk(Base):
    """Text chunks indexed in OpenSearch for retrieval."""

    __tablename__ = "chunks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    paper_id = Column(Integer, ForeignKey("papers.id"), nullable=False, index=True)
    chunk_index = Column(Integer, nullable=False)
    chunk_text = Column(Text, nullable=False)
    chunk_type = Column(String(50))  # abstract, text, figure, equation, table
    section_title = Column(Text)
    page_num = Column(Integer)
    figure_num = Column(Integer)
    opensearch_id = Column(String(100))
    extra_metadata = Column("metadata", JSONB, default=dict)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    paper = relationship("Paper", back_populates="chunks")

    def __repr__(self) -> str:
        return f"<Chunk(paper_id={self.paper_id}, index={self.chunk_index}, type={self.chunk_type})>"


class FigureAnalysis(Base):
    """Vision LLM analysis of paper figures — cached per figure."""

    __tablename__ = "figure_analyses"

    id = Column(Integer, primary_key=True, autoincrement=True)
    paper_id = Column(Integer, ForeignKey("papers.id"), nullable=False, index=True)
    figure_num = Column(Integer, nullable=False)
    caption = Column(Text)
    analysis = Column(Text)
    image_path = Column(Text)
    page_num = Column(Integer)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    paper = relationship("Paper", back_populates="figures")

    def __repr__(self) -> str:
        return f"<FigureAnalysis(paper_id={self.paper_id}, figure_num={self.figure_num})>"


class Job(Base):
    """Pipeline job tracking — Airflow DAG runs."""

    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    paper_id = Column(Integer, ForeignKey("papers.id"), nullable=False, index=True)
    airflow_run_id = Column(String(200))
    status = Column(Enum(JobStatus), nullable=False, default=JobStatus.QUEUED)
    current_step = Column(String(50))
    total_steps = Column(Integer, default=8)
    error_message = Column(Text)
    started_at = Column(DateTime(timezone=True))
    completed_at = Column(DateTime(timezone=True))
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    paper = relationship("Paper", back_populates="jobs")

    def __repr__(self) -> str:
        return f"<Job(paper_id={self.paper_id}, status={self.status})>"


class ChatSession(Base):
    """Chat sessions for conversation memory."""

    __tablename__ = "chat_sessions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(200))
    messages = Column(JSONB, default=list)
    paper_ids = Column(JSONB, default=list)  # Papers discussed in this session
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    user = relationship("User", back_populates="sessions")

    def __repr__(self) -> str:
        return f"<ChatSession(id={self.id}, user_id={self.user_id})>"


class EvalResult(Base):
    """RAGAS evaluation results linked to LangFuse traces."""

    __tablename__ = "eval_results"

    id = Column(Integer, primary_key=True, autoincrement=True)
    trace_id = Column(String(200))  # LangFuse trace ID
    query = Column(Text)
    response = Column(Text)
    faithfulness = Column(String(10))  # Store as string to avoid float issues
    relevance = Column(String(10))
    context_precision = Column(String(10))
    latency_ms = Column(Integer)
    cost_usd = Column(String(20))
    llm_model = Column(String(100))
    prompt_version = Column(String(50))
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )

    def __repr__(self) -> str:
        return f"<EvalResult(trace_id={self.trace_id}, faithfulness={self.faithfulness})>"
