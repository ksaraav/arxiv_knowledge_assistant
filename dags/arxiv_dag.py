# ============================================
# ArXiv Paper Processing DAG
# Full pipeline: download → extract → analyze → chunk → embed → index
# ============================================

import asyncio
import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path

from airflow import DAG
from airflow.operators.python import BranchPythonOperator, PythonOperator
from airflow.models.param import Param

# Add project root to path for imports
sys.path.insert(0, "/opt/airflow")

logger = logging.getLogger(__name__)

default_args = {
    "owner": "arxiv-assistant",
    "retries": 2,
    "retry_delay": timedelta(minutes=2),
}


# ============================================
# Task Functions
# ============================================


def check_cache(**context):
    """Check if paper is already processed (BranchPythonOperator)."""
    conf = context["dag_run"].conf or {}
    arxiv_id = conf.get("arxiv_id", context["params"].get("arxiv_id"))
    force = conf.get("force", context["params"].get("force", False))
    job_id = conf.get("job_id")

    from src.db.session import _get_sync_session_factory
    from src.db.models import Paper, PaperStatus

    factory = _get_sync_session_factory()
    session = factory()
    try:
        paper = session.query(Paper).filter(Paper.arxiv_id == arxiv_id).first()

        if paper and paper.status == PaperStatus.COMPLETED and not force:
            logger.info(f"Paper {arxiv_id} already completed, skipping")
            return "skip_already_cached"

        if job_id:
            from src.ingestion.store import sync_update_job_step
            from src.db.models import JobStatus
            sync_update_job_step(session, job_id, "check_cache", JobStatus.RUNNING)
            session.commit()

        return "download_pdf"
    finally:
        session.close()


def skip_already_cached(**context):
    """No-op task for cached papers."""
    logger.info("Paper already cached, pipeline skipped")


def download_pdf(**context):
    """Download PDF from ArXiv and save metadata."""
    conf = context["dag_run"].conf or {}
    arxiv_id = conf.get("arxiv_id", context["params"].get("arxiv_id"))
    paper_id = conf.get("paper_id")
    job_id = conf.get("job_id")

    from src.db.session import _get_sync_session_factory
    from src.db.models import Paper, PaperStatus
    from src.ingestion.store import sync_update_job_step

    factory = _get_sync_session_factory()
    session = factory()
    try:
        sync_update_job_step(session, job_id, "download_pdf")
        session.commit()

        from src.ingestion.fetcher import fetch_and_download
        metadata, pdf_path = asyncio.run(fetch_and_download(arxiv_id))

        paper = session.query(Paper).filter(Paper.id == paper_id).first()
        if paper:
            paper.title = metadata.title
            paper.authors = metadata.authors
            paper.abstract = metadata.abstract
            paper.categories = metadata.categories
            paper.published_date = metadata.published_date
            paper.pdf_path = str(pdf_path)
            paper.status = PaperStatus.PROCESSING
            session.commit()

        context["ti"].xcom_push(key="pdf_path", value=str(pdf_path))
        logger.info(f"Downloaded PDF for {arxiv_id}: {pdf_path}")
    except Exception as e:
        _handle_task_failure(session, job_id, paper_id, "download_pdf", e)
        raise
    finally:
        session.close()


def extract_text(**context):
    """Extract markdown text from PDF using PyMuPDF4LLM."""
    conf = context["dag_run"].conf or {}
    paper_id = conf.get("paper_id")
    job_id = conf.get("job_id")
    pdf_path = context["ti"].xcom_pull(task_ids="download_pdf", key="pdf_path")

    from src.db.session import _get_sync_session_factory
    from src.db.models import Paper
    from src.ingestion.store import sync_update_job_step, sync_update_paper_markdown

    factory = _get_sync_session_factory()
    session = factory()
    try:
        paper = session.query(Paper).filter(Paper.id == paper_id).first()
        if paper and paper.markdown_content:
            logger.info(f"Markdown already extracted for paper {paper_id}, skipping")
            return

        sync_update_job_step(session, job_id, "extract_text")
        session.commit()

        from src.ingestion.extractor import extract_markdown
        markdown = extract_markdown(pdf_path)

        sync_update_paper_markdown(session, paper_id, markdown)
        session.commit()
        logger.info(f"Extracted {len(markdown)} chars of markdown for paper {paper_id}")
    except Exception as e:
        _handle_task_failure(session, job_id, paper_id, "extract_text", e)
        raise
    finally:
        session.close()


def extract_and_analyze_figures(**context):
    """Extract figures from PDF and analyze with Vision LLM."""
    conf = context["dag_run"].conf or {}
    arxiv_id = conf.get("arxiv_id", context["params"].get("arxiv_id"))
    paper_id = conf.get("paper_id")
    job_id = conf.get("job_id")
    pdf_path = context["ti"].xcom_pull(task_ids="download_pdf", key="pdf_path")

    from src.db.session import _get_sync_session_factory
    from src.db.models import FigureAnalysis
    from src.ingestion.store import sync_update_job_step, sync_store_figure_analysis

    factory = _get_sync_session_factory()
    session = factory()
    try:
        existing = session.query(FigureAnalysis).filter(
            FigureAnalysis.paper_id == paper_id,
            FigureAnalysis.analysis.isnot(None),
        ).count()

        if existing > 0:
            logger.info(f"Figures already analyzed for paper {paper_id} ({existing})")
            return

        sync_update_job_step(session, job_id, "extract_figures")
        session.commit()

        from src.ingestion.figures import extract_figures, analyze_figures
        figures = extract_figures(pdf_path, arxiv_id)
        logger.info(f"Extracted {len(figures)} figures for {arxiv_id}")

        if not figures:
            return

        sync_update_job_step(session, job_id, "analyze_figures")
        session.commit()

        analyses = asyncio.run(analyze_figures(figures))

        for fa in analyses:
            sync_store_figure_analysis(
                session=session,
                paper_id=paper_id,
                figure_num=fa["figure_num"],
                caption=fa.get("caption", ""),
                analysis=fa.get("analysis", ""),
                image_path=fa.get("image_path", ""),
                page_num=fa.get("page_num"),
            )
            session.commit()

        logger.info(f"Analyzed {len(analyses)} figures for {arxiv_id}")
    except Exception as e:
        _handle_task_failure(session, job_id, paper_id, "analyze_figures", e)
        raise
    finally:
        session.close()


def convert_equations(**context):
    """Find and describe LaTeX equations in the markdown."""
    conf = context["dag_run"].conf or {}
    paper_id = conf.get("paper_id")
    job_id = conf.get("job_id")

    from src.db.session import _get_sync_session_factory
    from src.db.models import Paper
    from src.ingestion.store import sync_update_job_step

    factory = _get_sync_session_factory()
    session = factory()
    try:
        sync_update_job_step(session, job_id, "convert_equations")
        session.commit()

        paper = session.query(Paper).filter(Paper.id == paper_id).first()
        if not paper or not paper.markdown_content:
            return

        from src.ingestion.equations import find_equations, describe_equations, enrich_markdown_with_equations

        equations = find_equations(paper.markdown_content)
        if equations:
            equations = asyncio.run(describe_equations(equations))
            enriched = enrich_markdown_with_equations(paper.markdown_content, equations)
            paper.markdown_content = enriched
            session.commit()
            logger.info(f"Enriched {len(equations)} equations")
    except Exception as e:
        _handle_task_failure(session, job_id, paper_id, "convert_equations", e)
        raise
    finally:
        session.close()


def merge_content(**context):
    """Merge figure descriptions inline into markdown."""
    conf = context["dag_run"].conf or {}
    paper_id = conf.get("paper_id")
    job_id = conf.get("job_id")

    from src.db.session import _get_sync_session_factory
    from src.db.models import Paper, FigureAnalysis
    from src.ingestion.store import sync_update_job_step, sync_update_paper_markdown

    factory = _get_sync_session_factory()
    session = factory()
    try:
        sync_update_job_step(session, job_id, "merge_content")
        session.commit()

        paper = session.query(Paper).filter(Paper.id == paper_id).first()
        if not paper or not paper.markdown_content:
            return

        figures = session.query(FigureAnalysis).filter(
            FigureAnalysis.paper_id == paper_id
        ).order_by(FigureAnalysis.figure_num).all()

        figure_analyses = [
            {
                "figure_num": f.figure_num,
                "analysis": f.analysis,
                "caption": f.caption,
                "page_num": f.page_num,
                "image_path": f.image_path,
            }
            for f in figures
        ]

        from src.ingestion.merger import merge_all_content
        enriched = merge_all_content(paper.markdown_content, figure_analyses)

        sync_update_paper_markdown(session, paper_id, enriched)
        session.commit()
        logger.info(f"Merged content: {len(enriched)} chars")
    except Exception as e:
        _handle_task_failure(session, job_id, paper_id, "merge_content", e)
        raise
    finally:
        session.close()


def chunk_text(**context):
    """Chunk the enriched markdown into retrieval-sized pieces."""
    conf = context["dag_run"].conf or {}
    paper_id = conf.get("paper_id")
    job_id = conf.get("job_id")

    from src.db.session import _get_sync_session_factory
    from src.db.models import Paper, Chunk
    from src.ingestion.store import sync_update_job_step

    factory = _get_sync_session_factory()
    session = factory()
    try:
        existing = session.query(Chunk).filter(Chunk.paper_id == paper_id).count()
        if existing > 0:
            logger.info(f"Chunks exist for paper {paper_id} ({existing})")
            return

        sync_update_job_step(session, job_id, "chunk_text")
        session.commit()

        paper = session.query(Paper).filter(Paper.id == paper_id).first()
        if not paper or not paper.markdown_content:
            return

        from src.ingestion.chunker import chunk_markdown
        chunks = chunk_markdown(paper.markdown_content)

        for chunk in chunks:
            db_chunk = Chunk(
                paper_id=paper_id,
                chunk_index=chunk.chunk_index,
                chunk_text=chunk.chunk_text,
                chunk_type=chunk.chunk_type,
                section_title=chunk.section_title,
                page_num=chunk.page_num,
                extra_metadata=chunk.metadata,
            )
            session.add(db_chunk)

        session.commit()
        logger.info(f"Created {len(chunks)} chunks for paper {paper_id}")
    except Exception as e:
        _handle_task_failure(session, job_id, paper_id, "chunk_text", e)
        raise
    finally:
        session.close()


def embed_chunks_task(**context):
    """Generate embeddings for all chunks."""
    conf = context["dag_run"].conf or {}
    paper_id = conf.get("paper_id")
    job_id = conf.get("job_id")

    from src.db.session import _get_sync_session_factory
    from src.db.models import Chunk as ChunkModel
    from src.ingestion.store import sync_update_job_step

    factory = _get_sync_session_factory()
    session = factory()
    try:
        unembedded = session.query(ChunkModel).filter(
            ChunkModel.paper_id == paper_id,
            ChunkModel.opensearch_id.is_(None),
        ).count()

        if unembedded == 0:
            total = session.query(ChunkModel).filter(ChunkModel.paper_id == paper_id).count()
            if total > 0:
                logger.info(f"All {total} chunks already embedded")
                return

        sync_update_job_step(session, job_id, "embed_chunks")
        session.commit()

        db_chunks = session.query(ChunkModel).filter(
            ChunkModel.paper_id == paper_id,
            ChunkModel.opensearch_id.is_(None),
        ).order_by(ChunkModel.chunk_index).all()

        from src.ingestion.chunker import ChunkData
        from src.ingestion.embedder import embed_chunks

        chunk_data_list = [
            ChunkData(
                chunk_index=c.chunk_index,
                chunk_text=c.chunk_text,
                chunk_type=c.chunk_type or "text",
                section_title=c.section_title or "",
                page_num=c.page_num,
            )
            for c in db_chunks
        ]

        results = asyncio.run(embed_chunks(chunk_data_list))

        embedding_map = {}
        for item in results:
            chunk = item["chunk"]
            embedding_map[chunk.chunk_index] = item["embedding"]

        context["ti"].xcom_push(key="embedding_map", value=embedding_map)
        logger.info(f"Generated {len(results)} embeddings")
    except Exception as e:
        _handle_task_failure(session, job_id, paper_id, "embed_chunks", e)
        raise
    finally:
        session.close()


def index_opensearch(**context):
    """Index chunks with embeddings into OpenSearch."""
    conf = context["dag_run"].conf or {}
    arxiv_id = conf.get("arxiv_id", context["params"].get("arxiv_id"))
    paper_id = conf.get("paper_id")
    job_id = conf.get("job_id")
    embedding_map = context["ti"].xcom_pull(task_ids="embed_chunks", key="embedding_map") or {}

    from src.db.session import _get_sync_session_factory
    from src.db.models import Paper, Chunk as ChunkModel
    from src.ingestion.store import sync_update_job_step

    factory = _get_sync_session_factory()
    session = factory()
    try:
        sync_update_job_step(session, job_id, "index_opensearch")
        session.commit()

        paper = session.query(Paper).filter(Paper.id == paper_id).first()
        if not paper:
            return

        db_chunks = session.query(ChunkModel).filter(
            ChunkModel.paper_id == paper_id,
        ).order_by(ChunkModel.chunk_index).all()

        from src.ingestion.chunker import ChunkData
        from src.ingestion.indexer import bulk_index_chunks

        chunks_with_embeddings = []
        for c in db_chunks:
            embedding = embedding_map.get(c.chunk_index) or embedding_map.get(str(c.chunk_index))
            if embedding is None:
                continue

            chunks_with_embeddings.append({
                "chunk": ChunkData(
                    chunk_index=c.chunk_index,
                    chunk_text=c.chunk_text,
                    chunk_type=c.chunk_type or "text",
                    section_title=c.section_title or "",
                    page_num=c.page_num,
                ),
                "embedding": embedding,
            })

        if not chunks_with_embeddings:
            return

        doc_ids = bulk_index_chunks(
            arxiv_id=arxiv_id,
            paper_title=paper.title,
            authors=paper.authors or [],
            categories=paper.categories or [],
            published_date=paper.published_date or "",
            chunks_with_embeddings=chunks_with_embeddings,
        )

        for c, doc_id in zip(db_chunks, doc_ids):
            c.opensearch_id = doc_id
        session.commit()

        logger.info(f"Indexed {len(doc_ids)} chunks for {arxiv_id}")
    except Exception as e:
        _handle_task_failure(session, job_id, paper_id, "index_opensearch", e)
        raise
    finally:
        session.close()


def finalize(**context):
    """Mark paper and job as completed."""
    conf = context["dag_run"].conf or {}
    paper_id = conf.get("paper_id")
    job_id = conf.get("job_id")

    from src.db.session import _get_sync_session_factory
    from src.db.models import JobStatus, PaperStatus
    from src.ingestion.store import sync_update_job_step, sync_update_paper_status

    factory = _get_sync_session_factory()
    session = factory()
    try:
        sync_update_paper_status(session, paper_id, PaperStatus.COMPLETED)
        sync_update_job_step(session, job_id, "completed", JobStatus.COMPLETED)
        session.commit()
        logger.info(f"Pipeline completed for paper {paper_id}")
    finally:
        session.close()


def _handle_task_failure(session, job_id, paper_id, step, error):
    """Mark job and paper as failed on task error."""
    try:
        from src.db.models import Job, JobStatus, PaperStatus
        from src.ingestion.store import sync_update_paper_status
        from datetime import timezone

        job = session.query(Job).filter(Job.id == job_id).first()
        if job:
            job.status = JobStatus.FAILED
            job.current_step = step
            job.error_message = str(error)[:1000]
            job.completed_at = datetime.now(timezone.utc)

        sync_update_paper_status(session, paper_id, PaperStatus.FAILED)
        session.commit()
    except Exception as e2:
        logger.error(f"Failed to update failure status: {e2}")


# ============================================
# DAG Definition
# ============================================


with DAG(
    dag_id="arxiv_paper_processor",
    default_args=default_args,
    description="Process ArXiv papers: download, extract, analyze, index",
    schedule=None,
    start_date=datetime(2026, 1, 1),
    catchup=False,
    tags=["arxiv", "knowledge-assistant"],
    params={
        "arxiv_id": Param(
            default="1706.03762",
            type="string",
            description="ArXiv paper ID",
        ),
        "force": Param(
            default=False,
            type="boolean",
            description="Force reprocessing (ignore cache)",
        ),
    },
) as dag:

    t_check_cache = BranchPythonOperator(
        task_id="check_cache",
        python_callable=check_cache,
    )

    t_skip = PythonOperator(
        task_id="skip_already_cached",
        python_callable=skip_already_cached,
    )

    t_download = PythonOperator(
        task_id="download_pdf",
        python_callable=download_pdf,
    )

    t_extract_text = PythonOperator(
        task_id="extract_text",
        python_callable=extract_text,
    )

    t_extract_figures = PythonOperator(
        task_id="extract_and_analyze_figures",
        python_callable=extract_and_analyze_figures,
    )

    t_equations = PythonOperator(
        task_id="convert_equations",
        python_callable=convert_equations,
    )

    t_merge = PythonOperator(
        task_id="merge_content",
        python_callable=merge_content,
        trigger_rule="none_failed_min_one_success",
    )

    t_chunk = PythonOperator(
        task_id="chunk_text",
        python_callable=chunk_text,
    )

    t_embed = PythonOperator(
        task_id="embed_chunks",
        python_callable=embed_chunks_task,
    )

    t_index = PythonOperator(
        task_id="index_opensearch",
        python_callable=index_opensearch,
    )

    t_finalize = PythonOperator(
        task_id="finalize",
        python_callable=finalize,
    )

    # DAG flow
    t_check_cache >> [t_download, t_skip]
    t_download >> t_extract_text
    t_extract_text >> [t_extract_figures, t_equations]
    [t_extract_figures, t_equations] >> t_merge
    t_merge >> t_chunk >> t_embed >> t_index >> t_finalize
