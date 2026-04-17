# ============================================
# Pipeline Schemas — Trigger, Status, Jobs
# ============================================

from datetime import datetime

from pydantic import BaseModel, Field


class PipelineTriggerRequest(BaseModel):
    """Request body for POST /api/v1/pipeline/trigger."""

    arxiv_id: str = Field(
        ...,
        description="ArXiv paper ID (e.g. '1706.03762' or '2301.00001v2')",
        examples=["1706.03762"],
    )
    force: bool = Field(
        default=False,
        description="Force reprocessing even if paper is already completed",
    )


class PipelineTriggerResponse(BaseModel):
    """Response for POST /api/v1/pipeline/trigger."""

    job_id: int
    arxiv_id: str
    status: str
    message: str


class PipelineStatusResponse(BaseModel):
    """Response for GET /api/v1/pipeline/status/{job_id}."""

    job_id: int
    arxiv_id: str
    status: str
    current_step: str | None = None
    total_steps: int = 8
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


class JobSummary(BaseModel):
    """Summary of a job in list responses."""

    job_id: int
    arxiv_id: str
    paper_title: str | None = None
    status: str
    current_step: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class JobListResponse(BaseModel):
    """Response for GET /api/v1/pipeline/jobs."""

    jobs: list[JobSummary]
    total: int
    page: int
    page_size: int
