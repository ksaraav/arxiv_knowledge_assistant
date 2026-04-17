# ============================================
# Pipeline API — Trigger, Status, Jobs
# POST /api/v1/pipeline/trigger
# GET  /api/v1/pipeline/status/{job_id}
# GET  /api/v1/pipeline/jobs
# ============================================

import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.v1.schemas.pipeline import (
    JobListResponse,
    JobSummary,
    PipelineStatusResponse,
    PipelineTriggerRequest,
    PipelineTriggerResponse,
)
from src.config import get_settings
from src.db.models import Job, JobStatus, Paper, PaperStatus
from src.db.session import get_async_session
from src.exceptions import InvalidArxivIdError
from src.ingestion.fetcher import fetch_paper_metadata, validate_arxiv_id
from src.ingestion.store import create_job, create_or_update_paper

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post(
    "/trigger",
    response_model=PipelineTriggerResponse,
    status_code=201,
    summary="Trigger paper processing pipeline",
    responses={
        200: {"description": "Paper already completed"},
        400: {"description": "Invalid ArXiv ID"},
        404: {"description": "Paper not found on ArXiv"},
        409: {"description": "Paper already being processed"},
    },
)
async def trigger_pipeline(
    request: PipelineTriggerRequest,
    session: AsyncSession = Depends(get_async_session),
) -> PipelineTriggerResponse:
    """Trigger the ingestion pipeline for an ArXiv paper.

    Validates the arxiv_id, checks cache, creates paper + job records,
    and triggers the Airflow DAG.

    Args:
        request: PipelineTriggerRequest with arxiv_id and force flag.
        session: Async database session.

    Returns:
        PipelineTriggerResponse with job_id and status.
    """
    # 1. Validate arxiv_id format
    try:
        arxiv_id = validate_arxiv_id(request.arxiv_id)
    except InvalidArxivIdError as e:
        raise HTTPException(status_code=400, detail=e.message)

    # 2. Check existing paper in DB
    result = await session.execute(
        select(Paper).where(Paper.arxiv_id == arxiv_id)
    )
    existing_paper = result.scalar_one_or_none()

    if existing_paper and not request.force:
        # Already completed — return 200
        if existing_paper.status == PaperStatus.COMPLETED:
            return PipelineTriggerResponse(
                job_id=0,
                arxiv_id=arxiv_id,
                status="already_completed",
                message=f"Paper {arxiv_id} is already processed. Use force=true to reprocess.",
            )

        # Currently processing — return 409
        if existing_paper.status == PaperStatus.PROCESSING:
            raise HTTPException(
                status_code=409,
                detail=f"Paper {arxiv_id} is already being processed",
            )

    # 3. Validate paper exists on ArXiv
    try:
        metadata = await fetch_paper_metadata(arxiv_id)
    except Exception as e:
        if "not found" in str(e).lower():
            raise HTTPException(
                status_code=404,
                detail=f"Paper {arxiv_id} not found on ArXiv",
            )
        raise HTTPException(status_code=502, detail=str(e))

    # 4. Create/update paper record
    paper = await create_or_update_paper(
        session=session,
        arxiv_id=arxiv_id,
        title=metadata.title,
        authors=metadata.authors,
        abstract=metadata.abstract,
        categories=metadata.categories,
        published_date=metadata.published_date,
        status=PaperStatus.PENDING,
    )

    # 5. Create job record
    job = await create_job(session, paper.id)

    # 6. Trigger Airflow DAG
    airflow_run_id = await _trigger_airflow_dag(
        arxiv_id=arxiv_id,
        paper_id=paper.id,
        job_id=job.id,
    )

    # 7. Update job with airflow_run_id
    if airflow_run_id:
        job.airflow_run_id = airflow_run_id
        await session.flush()

    await session.commit()

    return PipelineTriggerResponse(
        job_id=job.id,
        arxiv_id=arxiv_id,
        status="queued",
        message=f"Pipeline triggered for paper {arxiv_id}",
    )


@router.get(
    "/status/{job_id}",
    response_model=PipelineStatusResponse,
    summary="Get pipeline job status",
)
async def get_pipeline_status(
    job_id: int,
    session: AsyncSession = Depends(get_async_session),
) -> PipelineStatusResponse:
    """Get the status and progress of a pipeline job.

    Args:
        job_id: The job ID to check.
        session: Async database session.

    Returns:
        PipelineStatusResponse with job details.
    """
    result = await session.execute(
        select(Job, Paper.arxiv_id)
        .join(Paper, Job.paper_id == Paper.id)
        .where(Job.id == job_id)
    )
    row = result.first()

    if row is None:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

    job, arxiv_id = row

    return PipelineStatusResponse(
        job_id=job.id,
        arxiv_id=arxiv_id,
        status=job.status.value,
        current_step=job.current_step,
        total_steps=job.total_steps or 8,
        error_message=job.error_message,
        started_at=job.started_at,
        completed_at=job.completed_at,
        created_at=job.created_at,
    )


@router.get(
    "/jobs",
    response_model=JobListResponse,
    summary="List pipeline jobs",
)
async def list_jobs(
    page: int = Query(default=1, ge=1, description="Page number"),
    page_size: int = Query(default=10, ge=1, le=100, description="Items per page"),
    status: str | None = Query(default=None, description="Filter by status"),
    session: AsyncSession = Depends(get_async_session),
) -> JobListResponse:
    """List all pipeline jobs with pagination and optional status filter.

    Args:
        page: Page number (1-indexed).
        page_size: Number of items per page.
        status: Optional status filter (queued, running, completed, failed).
        session: Async database session.

    Returns:
        JobListResponse with paginated job list.
    """
    # Base query
    query = (
        select(Job, Paper.arxiv_id, Paper.title)
        .join(Paper, Job.paper_id == Paper.id)
    )
    count_query = select(func.count(Job.id))

    # Apply status filter
    if status:
        try:
            status_enum = JobStatus(status)
            query = query.where(Job.status == status_enum)
            count_query = count_query.where(Job.status == status_enum)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid status: {status}. Use: queued, running, completed, failed",
            )

    # Get total count
    total_result = await session.execute(count_query)
    total = total_result.scalar() or 0

    # Apply pagination
    offset = (page - 1) * page_size
    query = query.order_by(Job.created_at.desc()).offset(offset).limit(page_size)

    result = await session.execute(query)
    rows = result.all()

    jobs = [
        JobSummary(
            job_id=job.id,
            arxiv_id=arxiv_id,
            paper_title=title,
            status=job.status.value,
            current_step=job.current_step,
            created_at=job.created_at,
            completed_at=job.completed_at,
        )
        for job, arxiv_id, title in rows
    ]

    return JobListResponse(
        jobs=jobs,
        total=total,
        page=page,
        page_size=page_size,
    )


async def _trigger_airflow_dag(
    arxiv_id: str,
    paper_id: int,
    job_id: int,
) -> str | None:
    """Trigger the Airflow DAG for paper processing.

    Args:
        arxiv_id: The ArXiv paper ID.
        paper_id: Database paper ID.
        job_id: Database job ID.

    Returns:
        Airflow DAG run ID, or None if trigger failed.
    """
    settings = get_settings()
    dag_id = "arxiv_paper_processor"
    url = f"{settings.airflow.api_url}/dags/{dag_id}/dagRuns"

    conf = {
        "arxiv_id": arxiv_id,
        "paper_id": paper_id,
        "job_id": job_id,
    }

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                url,
                json={"conf": conf},
                auth=(settings.airflow.username, settings.airflow.password),
                headers={"Content-Type": "application/json"},
            )

            if response.status_code in (200, 201):
                data = response.json()
                run_id = data.get("dag_run_id", "")
                logger.info(f"Triggered Airflow DAG {dag_id}: run_id={run_id}")
                return run_id
            else:
                logger.error(
                    f"Failed to trigger Airflow DAG: {response.status_code} {response.text}"
                )
                return None
    except Exception as e:
        logger.error(f"Failed to trigger Airflow DAG: {e}")
        return None
