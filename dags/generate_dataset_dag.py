# ============================================
# Generate Dataset DAG — AI Q&A Pair Generation
# ============================================
"""Airflow DAG for generating evaluation Q&A datasets from papers.

Triggered on-demand via API (POST /eval/datasets/generate).
Each task is independently retryable, so a crash or LLM failure
only requires re-running from the failed task — not the whole pipeline.

Tasks:
1. validate_paper — Confirm paper is ingested with COMPLETED status
2. retrieve_chunks — Fetch paper metadata + chunks from DB
3. generate_qa_pairs — LLM generates Q&A pairs (retryable)
4. create_dataset — Create or reuse LangFuse dataset
5. add_items — Push Q&A pairs to LangFuse dataset
"""

import asyncio
import json
import logging
import sys
from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.models.param import Param

# Add project root to path for imports
sys.path.insert(0, "/opt/airflow")

logger = logging.getLogger(__name__)

default_args = {
    "owner": "arxiv-assistant",
    "depends_on_past": False,
    "email_on_failure": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=2),
}


# ============================================
# Task Functions
# ============================================


def validate_paper(**context: dict) -> None:
    """Validate that the paper exists and is fully ingested.

    Reads arxiv_id from DAG run conf and checks PaperStatus.COMPLETED.
    Pushes paper metadata to XCom for downstream tasks.

    Uses sync DB session — Airflow pins SQLAlchemy 1.4 which lacks
    async_sessionmaker.

    Raises:
        ValueError: If paper not found or not completed.
    """
    from sqlalchemy import select

    from src.db.models import Paper, PaperStatus
    from src.db.session import get_sync_session

    conf = context["dag_run"].conf or {}
    arxiv_id = conf.get("arxiv_id", context["params"].get("arxiv_id"))

    if not arxiv_id:
        raise ValueError("arxiv_id is required")

    for session in get_sync_session():
        result = session.execute(
            select(Paper).where(Paper.arxiv_id == arxiv_id)
        )
        paper = result.scalar_one_or_none()

        if paper is None:
            raise ValueError(
                f"Paper {arxiv_id} not found. Ingest it first via the pipeline."
            )
        if paper.status != PaperStatus.COMPLETED:
            raise ValueError(
                f"Paper {arxiv_id} has status '{paper.status.value}', "
                f"expected 'completed'. Wait for ingestion to finish."
            )

    logger.info(f"Paper {arxiv_id} validated — status: COMPLETED")
    context["ti"].xcom_push(key="arxiv_id", value=arxiv_id)
    context["ti"].xcom_push(key="strategy", value=conf.get("strategy", "mixed"))
    context["ti"].xcom_push(key="variant", value=conf.get("variant", "auto"))
    context["ti"].xcom_push(key="num_questions", value=conf.get("num_questions", 10))


def retrieve_chunks(**context: dict) -> None:
    """Retrieve paper metadata and chunks from the database.

    Uses sync DB session — Airflow pins SQLAlchemy 1.4 which lacks
    async_sessionmaker.

    Fetches paper details and chunks, formats them for LLM consumption.
    Pushes paper_data dict to XCom (JSON-serialised).
    """
    from sqlalchemy import select

    from src.db.models import Chunk, Paper
    from src.db.session import get_sync_session

    arxiv_id = context["ti"].xcom_pull(task_ids="validate_paper", key="arxiv_id")

    for session in get_sync_session():
        result = session.execute(
            select(Paper).where(Paper.arxiv_id == arxiv_id)
        )
        paper = result.scalar_one_or_none()

        if paper is None:
            raise RuntimeError(f"Paper {arxiv_id} not found")

        result = session.execute(
            select(Chunk)
            .where(Chunk.paper_id == paper.id)
            .order_by(Chunk.chunk_index)
        )
        chunks = result.scalars().all()

        if not chunks:
            raise RuntimeError(
                f"No chunks found for paper {arxiv_id}. "
                f"Ensure the paper has been indexed."
            )

        max_chunks = 30
        if len(chunks) > max_chunks:
            step = len(chunks) / max_chunks
            sampled = [chunks[int(i * step)] for i in range(max_chunks)]
        else:
            sampled = list(chunks)

        # Format chunks with section context (must access attributes while session open)
        formatted_parts: list[str] = []
        for c in sampled:
            header_parts: list[str] = []
            if c.section_title:
                header_parts.append(f"Section: {c.section_title}")
            if c.chunk_type:
                header_parts.append(f"Type: {c.chunk_type}")
            if c.page_num is not None:
                header_parts.append(f"Page: {c.page_num}")
            header = " | ".join(header_parts) if header_parts else "Unknown section"
            formatted_parts.append(f"[{header}]\n{c.chunk_text}")

        # Extract paper metadata (must access attributes while session open)
        authors = paper.authors or []
        if isinstance(authors, list):
            authors_str = ", ".join(authors[:10])
            if len(authors) > 10:
                authors_str += f" (+{len(authors) - 10} more)"
        else:
            authors_str = str(authors)

        categories = paper.categories or []
        categories_str = ", ".join(categories) if isinstance(categories, list) else str(categories)

        paper_data = {
            "paper": {
                "title": paper.title or "Unknown",
                "authors": authors_str,
                "abstract": paper.abstract or "Not available",
                "published_date": paper.published_date or "Unknown",
                "categories": categories_str,
                "arxiv_id": arxiv_id,
            },
            "chunks_text": "\n\n---\n\n".join(formatted_parts),
            "total_chunks": len(chunks),
            "sampled_chunks": len(sampled),
        }

    context["ti"].xcom_push(key="paper_data", value=paper_data)

    logger.info(
        f"Retrieved {paper_data['sampled_chunks']}/{paper_data['total_chunks']} "
        f"chunks for {arxiv_id}"
    )


def generate_qa_pairs(**context: dict) -> None:
    """Generate Q&A pairs via LLM.

    This is the most failure-prone task (LLM call). Airflow will
    retry on failure with configurable backoff.

    Pushes generated qa_pairs list to XCom.
    """
    from src.llm.gateway import LLMGateway
    from src.observability.dataset_generator import (
        GenerationStrategy,
        _generate_qa_pairs,
    )

    paper_data = context["ti"].xcom_pull(task_ids="retrieve_chunks", key="paper_data")
    strategy_str = context["ti"].xcom_pull(task_ids="validate_paper", key="strategy")
    num_questions = context["ti"].xcom_pull(task_ids="validate_paper", key="num_questions")

    strategy = GenerationStrategy(strategy_str)
    gateway = LLMGateway()

    qa_pairs = asyncio.run(
        _generate_qa_pairs(
            paper_data=paper_data,
            num_questions=num_questions,
            strategy=strategy,
            gateway=gateway,
        )
    )

    if not qa_pairs:
        raise RuntimeError(
            f"LLM failed to generate Q&A pairs. "
            f"Strategy: {strategy_str}, requested: {num_questions}"
        )

    context["ti"].xcom_push(key="qa_pairs", value=qa_pairs)

    logger.info(
        f"Generated {len(qa_pairs)}/{num_questions} Q&A pairs "
        f"(strategy={strategy_str})"
    )


def create_dataset(**context: dict) -> None:
    """Create or reuse the LangFuse evaluation dataset.

    Uses LangFuse client directly — avoids async DB calls that
    fail under Airflow's SQLAlchemy 1.4 (no async_sessionmaker).
    Paper validation was already done in validate_paper task.

    If the dataset already exists, logs info and continues.
    Pushes dataset_info to XCom.
    """
    from src.observability.dataset_manager import _dataset_name
    from src.observability.langfuse_client import get_langfuse_client

    arxiv_id = context["ti"].xcom_pull(task_ids="validate_paper", key="arxiv_id")
    strategy_str = context["ti"].xcom_pull(task_ids="validate_paper", key="strategy")

    client = get_langfuse_client()
    name = _dataset_name(arxiv_id)
    description = (
        f"Auto-generated ({strategy_str}) evaluation dataset "
        f"for paper {arxiv_id}"
    )

    # Check if dataset already exists
    try:
        existing = client.api.datasets.get(dataset_name=name)
        logger.info(f"Dataset '{name}' already exists (id={existing.id}), reusing it")
        dataset_info = {
            "name": existing.name,
            "id": existing.id,
            "arxiv_id": arxiv_id,
        }
    except Exception:
        # Dataset doesn't exist — create it
        dataset = client.create_dataset(
            name=name,
            description=description,
            metadata={"arxiv_id": arxiv_id, "created_by": "system"},
        )
        logger.info(f"Created dataset: {name} (id={dataset.id})")
        dataset_info = {
            "name": dataset.name,
            "id": dataset.id,
            "arxiv_id": arxiv_id,
        }

    context["ti"].xcom_push(key="dataset_info", value=dataset_info)


def add_items(**context: dict) -> None:
    """Add generated Q&A pairs to the LangFuse dataset.

    Reads qa_pairs from XCom and pushes them to LangFuse.
    This task is idempotent — duplicate items are handled by LangFuse.
    """
    from src.observability.dataset_manager import add_items as add_lf_items

    arxiv_id = context["ti"].xcom_pull(task_ids="validate_paper", key="arxiv_id")
    variant = context["ti"].xcom_pull(task_ids="validate_paper", key="variant")
    strategy_str = context["ti"].xcom_pull(task_ids="validate_paper", key="strategy")
    qa_pairs = context["ti"].xcom_pull(task_ids="generate_qa_pairs", key="qa_pairs")
    dataset_info = context["ti"].xcom_pull(task_ids="create_dataset", key="dataset_info")

    items_to_add = [
        {
            "question": qa["question"],
            "expected_answer": qa["expected_answer"],
            "metadata": {
                "difficulty": qa.get("difficulty", "medium"),
                "category": qa.get("category", strategy_str),
                "source_section": qa.get("source_section", "unknown"),
                "generated_by": "llm",
                "strategy": strategy_str,
                "variant": variant,
            },
        }
        for qa in qa_pairs
    ]

    created_items = add_lf_items(arxiv_id=arxiv_id, items=items_to_add)

    result = {
        "arxiv_id": arxiv_id,
        "variant": variant,
        "dataset_name": dataset_info["name"],
        "strategy": strategy_str,
        "requested": len(qa_pairs),
        "generated": len(created_items),
    }
    context["ti"].xcom_push(key="result", value=result)

    logger.info(
        f"Added {len(created_items)} Q&A pairs to dataset "
        f"{dataset_info['name']} (variant={variant})"
    )


# ============================================
# DAG Definition
# ============================================

with DAG(
    dag_id="generate_eval_dataset",
    default_args=default_args,
    description="Generate AI Q&A evaluation dataset from paper content",
    schedule_interval=None,  # On-demand only — triggered via API
    start_date=datetime(2025, 1, 1),
    catchup=False,
    tags=["evaluation", "observability", "generation"],
    params={
        "arxiv_id": Param(
            default="",
            type="string",
            description="ArXiv paper identifier (e.g., 1706.03762)",
        ),
        "strategy": Param(
            default="mixed",
            type="string",
            description="Generation strategy: factual, conceptual, comparative, adversarial, mixed",
        ),
        "variant": Param(
            default="auto",
            type="string",
            description="Dataset variant name",
        ),
        "num_questions": Param(
            default=10,
            type="integer",
            description="Number of Q&A pairs to generate (1-50)",
        ),
    },
    render_template_as_native_obj=True,
) as dag:

    t_validate = PythonOperator(
        task_id="validate_paper",
        python_callable=validate_paper,
    )

    t_retrieve = PythonOperator(
        task_id="retrieve_chunks",
        python_callable=retrieve_chunks,
        execution_timeout=timedelta(minutes=5),
    )

    t_generate = PythonOperator(
        task_id="generate_qa_pairs",
        python_callable=generate_qa_pairs,
        retries=3,
        retry_delay=timedelta(seconds=30),
        execution_timeout=timedelta(minutes=10),
    )

    t_create_ds = PythonOperator(
        task_id="create_dataset",
        python_callable=create_dataset,
    )

    t_add_items = PythonOperator(
        task_id="add_items",
        python_callable=add_items,
    )

    t_validate >> t_retrieve >> t_generate >> t_create_ds >> t_add_items
