# ============================================
# Search & QA Schemas — Phase 2
# ============================================

from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    """Request schema for hybrid search."""

    query: str = Field(..., min_length=1, description="Search query text")
    arxiv_id: str | None = Field(default=None, description="Scope search to a specific paper")
    top_k: int = Field(default=5, ge=1, le=50, description="Number of results to return")
    search_type: str = Field(default="hybrid", description="Search type: hybrid | bm25 | vector")


class SearchResult(BaseModel):
    """A single search result chunk."""

    chunk_id: str
    arxiv_id: str
    paper_title: str
    section_title: str | None = None
    chunk_text: str
    score: float
    chunk_type: str


class SearchResponse(BaseModel):
    """Response schema for search endpoint."""

    results: list[SearchResult]
    query: str
    total: int


class QARequest(BaseModel):
    """Request schema for RAG question answering."""

    query: str = Field(..., min_length=1, description="Question to answer")
    arxiv_id: str | None = Field(default=None, description="Scope to a specific paper")
    top_k: int = Field(default=5, ge=1, le=50, description="Number of source chunks")


class QAResponse(BaseModel):
    """Response schema for QA endpoint."""

    answer: str
    sources: list[SearchResult]
    model: str
    tokens_used: int
