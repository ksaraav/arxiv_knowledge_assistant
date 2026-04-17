# ============================================
# Papers API — CRUD for Processed Papers
# GET    /api/v1/papers
# GET    /api/v1/papers/{arxiv_id}
# GET    /api/v1/papers/{arxiv_id}/chunks
# DELETE /api/v1/papers/{arxiv_id}
# ============================================

import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.v1.schemas.papers import (
    ChunkListResponse,
    ChunkResponse,
    PaperDeleteResponse,
    PaperDetail,
    PaperListResponse,
    PaperSummary,
)
from src.db.models import Chunk, FigureAnalysis, Paper, PaperStatus
from src.db.session import get_async_session
from src.exceptions import PaperNotFoundError
from src.ingestion.indexer import delete_paper_chunks
from src.ingestion.store import delete_paper_data

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get(
    "",
    response_model=PaperListResponse,
    summary="List processed papers",
)
async def list_papers(
    page: int = Query(default=1, ge=1, description="Page number"),
    page_size: int = Query(default=10, ge=1, le=100, description="Items per page"),
    status: str | None = Query(default=None, description="Filter by status"),
    session: AsyncSession = Depends(get_async_session),
) -> PaperListResponse:
    """List papers with pagination and optional status filter.

    Args:
        page: Page number (1-indexed).
        page_size: Number of items per page.
        status: Optional status filter.
        session: Async database session.

    Returns:
        PaperListResponse with paginated paper list.
    """
    # Base queries
    query = select(Paper)
    count_query = select(func.count(Paper.id))

    # Apply status filter
    if status:
        try:
            status_enum = PaperStatus(status)
            query = query.where(Paper.status == status_enum)
            count_query = count_query.where(Paper.status == status_enum)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid status: {status}. Use: pending, processing, completed, failed",
            )

    # Get total count
    total_result = await session.execute(count_query)
    total = total_result.scalar() or 0

    # Apply pagination
    offset = (page - 1) * page_size
    query = query.order_by(Paper.created_at.desc()).offset(offset).limit(page_size)

    result = await session.execute(query)
    papers = result.scalars().all()

    # Get chunk and figure counts for each paper
    paper_summaries: list[PaperSummary] = []
    for paper in papers:
        chunk_count = await _get_chunk_count(session, paper.id)
        figure_count = await _get_figure_count(session, paper.id)

        paper_summaries.append(PaperSummary(
            arxiv_id=paper.arxiv_id,
            title=paper.title,
            authors=paper.authors or [],
            categories=paper.categories or [],
            status=paper.status.value,
            chunk_count=chunk_count,
            figure_count=figure_count,
            created_at=paper.created_at,
        ))

    return PaperListResponse(
        papers=paper_summaries,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/{arxiv_id}",
    response_model=PaperDetail,
    summary="Get paper details",
)
async def get_paper(
    arxiv_id: str,
    session: AsyncSession = Depends(get_async_session),
) -> PaperDetail:
    """Get full details of a processed paper.

    Args:
        arxiv_id: The ArXiv paper ID.
        session: Async database session.

    Returns:
        PaperDetail with full paper information.
    """
    result = await session.execute(
        select(Paper).where(Paper.arxiv_id == arxiv_id)
    )
    paper = result.scalar_one_or_none()

    if paper is None:
        raise HTTPException(status_code=404, detail=f"Paper {arxiv_id} not found")

    chunk_count = await _get_chunk_count(session, paper.id)
    figure_count = await _get_figure_count(session, paper.id)

    return PaperDetail(
        arxiv_id=paper.arxiv_id,
        title=paper.title,
        authors=paper.authors or [],
        abstract=paper.abstract,
        categories=paper.categories or [],
        published_date=paper.published_date,
        markdown_content=paper.markdown_content,
        status=paper.status.value,
        chunk_count=chunk_count,
        figure_count=figure_count,
        created_at=paper.created_at,
        updated_at=paper.updated_at,
    )


@router.get(
    "/{arxiv_id}/chunks",
    response_model=ChunkListResponse,
    summary="Get paper chunks",
)
async def get_paper_chunks(
    arxiv_id: str,
    chunk_type: str | None = Query(default=None, description="Filter by chunk type"),
    session: AsyncSession = Depends(get_async_session),
) -> ChunkListResponse:
    """Get all chunks for a paper, optionally filtered by type.

    Args:
        arxiv_id: The ArXiv paper ID.
        chunk_type: Optional filter (abstract, text, table, figure).
        session: Async database session.

    Returns:
        ChunkListResponse with the paper's chunks.
    """
    # Get paper
    paper_result = await session.execute(
        select(Paper.id).where(Paper.arxiv_id == arxiv_id)
    )
    paper_id = paper_result.scalar_one_or_none()

    if paper_id is None:
        raise HTTPException(status_code=404, detail=f"Paper {arxiv_id} not found")

    # Build chunk query
    query = (
        select(Chunk)
        .where(Chunk.paper_id == paper_id)
        .order_by(Chunk.chunk_index)
    )

    if chunk_type:
        query = query.where(Chunk.chunk_type == chunk_type)

    result = await session.execute(query)
    chunks = result.scalars().all()

    chunk_responses = [
        ChunkResponse(
            chunk_index=c.chunk_index,
            chunk_text=c.chunk_text,
            chunk_type=c.chunk_type,
            section_title=c.section_title,
            page_num=c.page_num,
        )
        for c in chunks
    ]

    return ChunkListResponse(
        arxiv_id=arxiv_id,
        chunks=chunk_responses,
        total=len(chunk_responses),
    )


@router.delete(
    "/{arxiv_id}",
    response_model=PaperDeleteResponse,
    summary="Delete a paper and all associated data",
)
async def delete_paper(
    arxiv_id: str,
    session: AsyncSession = Depends(get_async_session),
) -> PaperDeleteResponse:
    """Delete a paper and all associated data (chunks, figures, jobs).

    Also removes chunks from OpenSearch index.

    Args:
        arxiv_id: The ArXiv paper ID.
        session: Async database session.

    Returns:
        PaperDeleteResponse with deletion counts.
    """
    # Delete from OpenSearch first
    try:
        os_deleted = delete_paper_chunks(arxiv_id)
        logger.info(f"Deleted {os_deleted} OpenSearch docs for {arxiv_id}")
    except Exception as e:
        logger.warning(f"Failed to delete OpenSearch docs for {arxiv_id}: {e}")

    # Delete from PostgreSQL (cascades to chunks, figures, jobs)
    try:
        chunks_deleted, figures_deleted = await delete_paper_data(session, arxiv_id)
    except PaperNotFoundError:
        raise HTTPException(status_code=404, detail=f"Paper {arxiv_id} not found")

    await session.commit()

    return PaperDeleteResponse(
        arxiv_id=arxiv_id,
        message=f"Paper {arxiv_id} and all associated data deleted",
        chunks_deleted=chunks_deleted,
        figures_deleted=figures_deleted,
    )


async def _get_chunk_count(session: AsyncSession, paper_id: int) -> int:
    """Get chunk count for a paper.

    Args:
        session: Async database session.
        paper_id: The paper ID.

    Returns:
        Number of chunks.
    """
    result = await session.execute(
        select(func.count(Chunk.id)).where(Chunk.paper_id == paper_id)
    )
    return result.scalar() or 0


async def _get_figure_count(session: AsyncSession, paper_id: int) -> int:
    """Get figure analysis count for a paper.

    Args:
        session: Async database session.
        paper_id: The paper ID.

    Returns:
        Number of figure analyses.
    """
    result = await session.execute(
        select(func.count(FigureAnalysis.id)).where(FigureAnalysis.paper_id == paper_id)
    )
    return result.scalar() or 0
