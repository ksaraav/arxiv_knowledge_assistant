# ============================================
# Paper Schemas — CRUD, Chunks, Listing
# ============================================

from datetime import datetime

from pydantic import BaseModel, Field


class PaperSummary(BaseModel):
    """Paper summary for list responses."""

    arxiv_id: str
    title: str
    authors: list[str] = Field(default_factory=list)
    categories: list[str] = Field(default_factory=list)
    status: str
    chunk_count: int = 0
    figure_count: int = 0
    created_at: datetime


class PaperDetail(BaseModel):
    """Full paper detail response."""

    arxiv_id: str
    title: str
    authors: list[str] = Field(default_factory=list)
    abstract: str | None = None
    categories: list[str] = Field(default_factory=list)
    published_date: str | None = None
    markdown_content: str | None = None
    status: str
    chunk_count: int = 0
    figure_count: int = 0
    created_at: datetime
    updated_at: datetime


class PaperListResponse(BaseModel):
    """Response for GET /api/v1/papers."""

    papers: list[PaperSummary]
    total: int
    page: int
    page_size: int


class ChunkResponse(BaseModel):
    """A single chunk in response."""

    chunk_index: int
    chunk_text: str
    chunk_type: str | None = None
    section_title: str | None = None
    page_num: int | None = None


class ChunkListResponse(BaseModel):
    """Response for GET /api/v1/papers/{arxiv_id}/chunks."""

    arxiv_id: str
    chunks: list[ChunkResponse]
    total: int


class PaperDeleteResponse(BaseModel):
    """Response for DELETE /api/v1/papers/{arxiv_id}."""

    arxiv_id: str
    message: str
    chunks_deleted: int = 0
    figures_deleted: int = 0
