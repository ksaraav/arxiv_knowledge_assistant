# ============================================
# Common Schemas — Pagination, Response Wrappers
# ============================================

from datetime import datetime

from pydantic import BaseModel, Field


class PaginationParams(BaseModel):
    """Query parameters for paginated endpoints."""

    page: int = Field(default=1, ge=1, description="Page number (1-indexed)")
    page_size: int = Field(default=10, ge=1, le=100, description="Items per page")

    @property
    def offset(self) -> int:
        """Calculate SQL OFFSET from page and page_size."""
        return (self.page - 1) * self.page_size


class PaginatedResponse(BaseModel):
    """Base paginated response."""

    total: int
    page: int
    page_size: int


class ApiResponse(BaseModel):
    """Standard API response wrapper."""

    data: dict | list | None = None
    error: str | None = None


class ErrorResponse(BaseModel):
    """Error response schema."""

    error: str
    detail: str | None = None
    status_code: int
