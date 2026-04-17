# ============================================
# PostgreSQL Store — Persist Pipeline Results
# ============================================

import logging
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from src.db.models import (
    Chunk,
    FigureAnalysis,
    Job,
    JobStatus,
    Paper,
    PaperStatus,
    PipelineStep,
)
from src.exceptions import PaperNotFoundError
from src.ingestion.chunker import ChunkData

logger = logging.getLogger(__name__)


# ============================================
# Async Functions (for FastAPI)
# ============================================


async def get_paper_by_arxiv_id(
    session: AsyncSession,
    arxiv_id: str,
) -> Paper | None:
    """Fetch a paper by ArXiv ID.

    Args:
        session: Async database session.
        arxiv_id: The ArXiv paper ID.

    Returns:
        Paper model instance or None if not found.
    """
    result = await session.execute(
        select(Paper).where(Paper.arxiv_id == arxiv_id)
    )
    return result.scalar_one_or_none()


async def create_or_update_paper(
    session: AsyncSession,
    arxiv_id: str,
    title: str,
    authors: list[str] | None = None,
    abstract: str | None = None,
    categories: list[str] | None = None,
    published_date: str | None = None,
    pdf_path: str | None = None,
    status: PaperStatus = PaperStatus.PENDING,
) -> Paper:
    """Create or update a paper record.

    Args:
        session: Async database session.
        arxiv_id: The ArXiv paper ID.
        title: Paper title.
        authors: List of author names.
        abstract: Paper abstract.
        categories: ArXiv categories.
        published_date: Publication date string.
        pdf_path: Path to downloaded PDF.
        status: Paper status.

    Returns:
        Paper model instance.
    """
    paper = await get_paper_by_arxiv_id(session, arxiv_id)

    if paper is None:
        paper = Paper(
            arxiv_id=arxiv_id,
            title=title,
            authors=authors or [],
            abstract=abstract or "",
            categories=categories or [],
            published_date=published_date or "",
            pdf_path=pdf_path,
            status=status,
        )
        session.add(paper)
    else:
        paper.title = title
        paper.authors = authors or paper.authors
        paper.abstract = abstract or paper.abstract
        paper.categories = categories or paper.categories
        paper.published_date = published_date or paper.published_date
        paper.pdf_path = pdf_path or paper.pdf_path
        paper.status = status

    await session.flush()
    return paper


async def create_job(
    session: AsyncSession,
    paper_id: int,
) -> Job:
    """Create a new pipeline job record.

    Args:
        session: Async database session.
        paper_id: ID of the paper being processed.

    Returns:
        Job model instance.
    """
    job = Job(
        paper_id=paper_id,
        status=JobStatus.QUEUED,
        total_steps=len(PipelineStep),
    )
    session.add(job)
    await session.flush()
    logger.info(f"Created job {job.id} for paper_id={paper_id}")
    return job


async def update_job_status(
    session: AsyncSession,
    job_id: int,
    status: JobStatus,
    current_step: str | None = None,
    error_message: str | None = None,
    airflow_run_id: str | None = None,
) -> None:
    """Update a job's status and progress.

    Args:
        session: Async database session.
        job_id: The job ID to update.
        status: New job status.
        current_step: Current pipeline step name.
        error_message: Error message if failed.
        airflow_run_id: Airflow DAG run ID.
    """
    result = await session.execute(select(Job).where(Job.id == job_id))
    job = result.scalar_one_or_none()

    if job is None:
        logger.error(f"Job {job_id} not found for status update")
        return

    job.status = status
    if current_step is not None:
        job.current_step = current_step
    if error_message is not None:
        job.error_message = error_message
    if airflow_run_id is not None:
        job.airflow_run_id = airflow_run_id
    if status == JobStatus.RUNNING and job.started_at is None:
        job.started_at = datetime.now(timezone.utc)
    if status in (JobStatus.COMPLETED, JobStatus.FAILED):
        job.completed_at = datetime.now(timezone.utc)

    await session.flush()


async def get_job_by_id(
    session: AsyncSession,
    job_id: int,
) -> Job | None:
    """Fetch a job by ID.

    Args:
        session: Async database session.
        job_id: The job ID.

    Returns:
        Job model instance or None.
    """
    result = await session.execute(select(Job).where(Job.id == job_id))
    return result.scalar_one_or_none()


async def store_chunks(
    session: AsyncSession,
    paper_id: int,
    chunks: list[ChunkData],
    opensearch_ids: list[str],
) -> list[Chunk]:
    """Bulk insert chunk records into PostgreSQL.

    Args:
        session: Async database session.
        paper_id: The paper ID.
        chunks: List of ChunkData from the chunker.
        opensearch_ids: Corresponding OpenSearch document IDs.

    Returns:
        List of Chunk model instances.
    """
    db_chunks: list[Chunk] = []

    for chunk, os_id in zip(chunks, opensearch_ids):
        db_chunk = Chunk(
            paper_id=paper_id,
            chunk_index=chunk.chunk_index,
            chunk_text=chunk.chunk_text,
            chunk_type=chunk.chunk_type,
            section_title=chunk.section_title,
            page_num=chunk.page_num,
            opensearch_id=os_id,
            extra_metadata=chunk.metadata,
        )
        session.add(db_chunk)
        db_chunks.append(db_chunk)

    await session.flush()
    logger.info(f"Stored {len(db_chunks)} chunks for paper_id={paper_id}")
    return db_chunks


async def store_figure_analyses(
    session: AsyncSession,
    paper_id: int,
    figure_analyses: list[dict],
) -> list[FigureAnalysis]:
    """Bulk insert figure analysis records.

    Args:
        session: Async database session.
        paper_id: The paper ID.
        figure_analyses: List of dicts with figure analysis data.

    Returns:
        List of FigureAnalysis model instances.
    """
    db_figures: list[FigureAnalysis] = []

    for fa in figure_analyses:
        db_fig = FigureAnalysis(
            paper_id=paper_id,
            figure_num=fa["figure_num"],
            caption=fa.get("caption", ""),
            analysis=fa.get("analysis", ""),
            image_path=fa.get("image_path", ""),
            page_num=fa.get("page_num"),
        )
        session.add(db_fig)
        db_figures.append(db_fig)

    await session.flush()
    logger.info(f"Stored {len(db_figures)} figure analyses for paper_id={paper_id}")
    return db_figures


async def update_paper_markdown(
    session: AsyncSession,
    paper_id: int,
    markdown_content: str,
) -> None:
    """Update a paper's markdown content.

    Args:
        session: Async database session.
        paper_id: The paper ID.
        markdown_content: The enriched markdown content.
    """
    result = await session.execute(select(Paper).where(Paper.id == paper_id))
    paper = result.scalar_one_or_none()

    if paper is None:
        raise PaperNotFoundError(
            message=f"Paper {paper_id} not found",
            detail="Cannot update markdown for non-existent paper",
        )

    paper.markdown_content = markdown_content
    await session.flush()


async def update_paper_status(
    session: AsyncSession,
    paper_id: int,
    status: PaperStatus,
) -> None:
    """Update a paper's processing status.

    Args:
        session: Async database session.
        paper_id: The paper ID.
        status: New PaperStatus value.
    """
    result = await session.execute(select(Paper).where(Paper.id == paper_id))
    paper = result.scalar_one_or_none()

    if paper is not None:
        paper.status = status
        await session.flush()


async def get_paper_chunk_count(
    session: AsyncSession,
    paper_id: int,
) -> int:
    """Get the number of chunks for a paper.

    Args:
        session: Async database session.
        paper_id: The paper ID.

    Returns:
        Chunk count.
    """
    result = await session.execute(
        select(func.count(Chunk.id)).where(Chunk.paper_id == paper_id)
    )
    return result.scalar() or 0


async def get_paper_figure_count(
    session: AsyncSession,
    paper_id: int,
) -> int:
    """Get the number of figure analyses for a paper.

    Args:
        session: Async database session.
        paper_id: The paper ID.

    Returns:
        Figure analysis count.
    """
    result = await session.execute(
        select(func.count(FigureAnalysis.id)).where(FigureAnalysis.paper_id == paper_id)
    )
    return result.scalar() or 0


async def delete_paper_data(
    session: AsyncSession,
    arxiv_id: str,
) -> tuple[int, int]:
    """Delete all data for a paper (chunks, figures, jobs, paper record).

    Args:
        session: Async database session.
        arxiv_id: The ArXiv paper ID.

    Returns:
        Tuple of (chunks_deleted, figures_deleted).

    Raises:
        PaperNotFoundError: If paper is not found.
    """
    paper = await get_paper_by_arxiv_id(session, arxiv_id)
    if paper is None:
        raise PaperNotFoundError(
            message=f"Paper {arxiv_id} not found",
            detail="Cannot delete non-existent paper",
        )

    # Count before deletion
    chunk_count = await get_paper_chunk_count(session, paper.id)
    figure_count = await get_paper_figure_count(session, paper.id)

    # Cascade delete handles chunks, figures, jobs
    await session.delete(paper)
    await session.flush()

    logger.info(
        f"Deleted paper {arxiv_id}: {chunk_count} chunks, {figure_count} figures"
    )
    return chunk_count, figure_count


# ============================================
# Sync Functions (for Airflow)
# ============================================


def sync_update_job_step(
    session: Session,
    job_id: int,
    step: str,
    status: JobStatus = JobStatus.RUNNING,
) -> None:
    """Update job progress synchronously (for Airflow tasks).

    Args:
        session: Sync database session.
        job_id: The job ID.
        step: Current pipeline step name.
        status: Job status (default: RUNNING).
    """
    job = session.query(Job).filter(Job.id == job_id).first()
    if job:
        job.status = status
        job.current_step = step
        if status == JobStatus.RUNNING and job.started_at is None:
            job.started_at = datetime.now(timezone.utc)
        if status in (JobStatus.COMPLETED, JobStatus.FAILED):
            job.completed_at = datetime.now(timezone.utc)
        session.flush()


def sync_update_paper_status(
    session: Session,
    paper_id: int,
    status: PaperStatus,
) -> None:
    """Update paper status synchronously (for Airflow tasks).

    Args:
        session: Sync database session.
        paper_id: The paper ID.
        status: New PaperStatus.
    """
    paper = session.query(Paper).filter(Paper.id == paper_id).first()
    if paper:
        paper.status = status
        session.flush()


def sync_update_paper_markdown(
    session: Session,
    paper_id: int,
    markdown_content: str,
) -> None:
    """Update paper markdown content synchronously (for Airflow).

    Args:
        session: Sync database session.
        paper_id: The paper ID.
        markdown_content: The enriched markdown content.
    """
    paper = session.query(Paper).filter(Paper.id == paper_id).first()
    if paper:
        paper.markdown_content = markdown_content
        session.flush()


def sync_store_figure_analysis(
    session: Session,
    paper_id: int,
    figure_num: int,
    caption: str,
    analysis: str,
    image_path: str,
    page_num: int | None = None,
) -> FigureAnalysis:
    """Store a single figure analysis synchronously (for Airflow per-figure checkpoint).

    Args:
        session: Sync database session.
        paper_id: The paper ID.
        figure_num: The figure number.
        caption: Figure caption.
        analysis: Vision LLM analysis text.
        image_path: Path to the figure image.
        page_num: Page number in the PDF.

    Returns:
        FigureAnalysis model instance.
    """
    fig = FigureAnalysis(
        paper_id=paper_id,
        figure_num=figure_num,
        caption=caption,
        analysis=analysis,
        image_path=image_path,
        page_num=page_num,
    )
    session.add(fig)
    session.flush()
    return fig
