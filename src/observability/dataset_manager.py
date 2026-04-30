# ============================================
# Dataset Manager — LangFuse Eval Datasets
# ============================================
"""Manage evaluation datasets in LangFuse.

Each dataset is named after an arxiv_id (e.g., "eval-1706.03762")
and contains question/ground-truth-answer pairs for RAG evaluation.
"""

import logging

import httpx

from src.config import get_settings
from src.db.models import PaperStatus
from src.db.session import get_async_session
from src.ingestion.store import get_paper_by_arxiv_id
from src.observability.langfuse_client import get_langfuse_client

logger = logging.getLogger(__name__)

DATASET_PREFIX = "eval"


def _dataset_name(arxiv_id: str) -> str:
    """Generate a consistent dataset name for an arxiv paper.

    Args:
        arxiv_id: The ArXiv paper identifier.

    Returns:
        Dataset name string, e.g. "eval-1706.03762".
    """
    return f"{DATASET_PREFIX}-{arxiv_id}"


async def verify_paper_ingested(arxiv_id: str) -> None:
    """Verify that a paper has been fully ingested before creating a dataset.

    Args:
        arxiv_id: The ArXiv paper identifier.

    Raises:
        ValueError: If the paper is not found or not fully ingested.
    """
    async for session in get_async_session():
        paper = await get_paper_by_arxiv_id(session, arxiv_id)
        if paper is None:
            raise ValueError(
                f"Paper {arxiv_id} not found. Ingest it first via the pipeline."
            )
        if paper.status != PaperStatus.COMPLETED:
            raise ValueError(
                f"Paper {arxiv_id} has status '{paper.status.value}', "
                f"expected 'completed'. Wait for ingestion to finish."
            )
        return


async def create_dataset(
    arxiv_id: str,
    description: str | None = None,
) -> dict:
    """Create a new evaluation dataset for a paper in LangFuse.

    Args:
        arxiv_id: The ArXiv paper identifier.
        description: Optional description for the dataset.

    Returns:
        Dict with dataset metadata (name, id, arxiv_id).

    Raises:
        ValueError: If the paper has not been ingested.
        ValueError: If a dataset already exists for this arxiv_id.
    """
    await verify_paper_ingested(arxiv_id)

    client = get_langfuse_client()
    name = _dataset_name(arxiv_id)

    # Check if dataset already exists
    try:
        existing = client.api.datasets.get(dataset_name=name)
        raise ValueError(
            f"Dataset '{name}' already exists (id={existing.id}). "
            f"Use add_items() to add more questions, or delete it first."
        )
    except Exception as e:
        # If it's our own ValueError, re-raise
        if isinstance(e, ValueError):
            raise
        # Otherwise dataset doesn't exist — proceed with creation

    dataset = client.create_dataset(
        name=name,
        description=description or f"Evaluation dataset for paper {arxiv_id}",
        metadata={"arxiv_id": arxiv_id, "created_by": "system"},
    )

    logger.info(f"Created dataset: {name} (id={dataset.id})")
    return {
        "name": dataset.name,
        "id": dataset.id,
        "arxiv_id": arxiv_id,
    }


def add_items(
    arxiv_id: str,
    items: list[dict],
) -> list[dict]:
    """Add question/answer pairs to an evaluation dataset.

    Args:
        arxiv_id: The ArXiv paper identifier.
        items: List of dicts with 'question' and 'expected_answer' keys.
            Optional: 'metadata' dict for additional context.

    Returns:
        List of created item dicts with IDs.

    Raises:
        ValueError: If items list is empty or missing required fields.
    """
    if not items:
        raise ValueError("Items list cannot be empty")

    client = get_langfuse_client()
    name = _dataset_name(arxiv_id)

    created: list[dict] = []
    for i, item in enumerate(items):
        if "question" not in item or "expected_answer" not in item:
            raise ValueError(
                f"Item {i} missing required fields: 'question', 'expected_answer'"
            )

        dataset_item = client.create_dataset_item(
            dataset_name=name,
            input={"question": item["question"], "arxiv_id": arxiv_id},
            expected_output={"answer": item["expected_answer"]},
            metadata=item.get("metadata", {}),
        )
        created.append({
            "id": dataset_item.id,
            "question": item["question"],
            "expected_answer": item["expected_answer"],
        })

    logger.info(f"Added {len(created)} items to dataset: {name}")
    return created


def get_dataset(arxiv_id: str) -> dict:
    """Retrieve a dataset and its items from LangFuse.

    Args:
        arxiv_id: The ArXiv paper identifier.

    Returns:
        Dict with dataset metadata and items list.
    """
    client = get_langfuse_client()
    name = _dataset_name(arxiv_id)

    dataset = client.get_dataset(name=name)
    items = [
        {
            "id": item.id,
            "question": item.input.get("question", ""),
            "expected_answer": item.expected_output.get("answer", ""),
            "metadata": item.metadata or {},
        }
        for item in dataset.items
    ]

    logger.info(f"Retrieved dataset: {name} ({len(items)} items)")
    return {
        "name": dataset.name,
        "id": dataset.id,
        "arxiv_id": arxiv_id,
        "items": items,
        "item_count": len(items),
    }


def list_datasets() -> list[dict]:
    """List all evaluation datasets in LangFuse.

    Returns:
        List of dataset summary dicts with name, id, arxiv_id.
    """
    client = get_langfuse_client()

    result: list[dict] = []
    page = 1

    while True:
        response = client.api.datasets.list(page=page, limit=50)
        for ds in response.data:
            if ds.name.startswith(f"{DATASET_PREFIX}-"):
                arxiv_id = ds.name.replace(f"{DATASET_PREFIX}-", "", 1)
                result.append({
                    "name": ds.name,
                    "id": ds.id,
                    "arxiv_id": arxiv_id,
                })

        if response.meta.total_pages <= page:
            break
        page += 1

    return result


def delete_dataset(arxiv_id: str) -> bool:
    """Delete an evaluation dataset from LangFuse.

    Note: LangFuse v4 SDK does not expose a delete_dataset method.
    Uses the REST API directly via httpx.

    Args:
        arxiv_id: The ArXiv paper identifier.

    Returns:
        True if deleted successfully.

    Raises:
        RuntimeError: If deletion fails.
    """
    settings = get_settings()
    name = _dataset_name(arxiv_id)

    # First get the dataset ID
    client = get_langfuse_client()
    try:
        dataset = client.api.datasets.get(dataset_name=name)
    except Exception as e:
        raise ValueError(f"Dataset '{name}' not found: {e}")

    # Use REST API to delete
    url = f"{settings.langfuse.host}/api/public/datasets/{dataset.id}"
    response = httpx.delete(
        url,
        auth=(settings.langfuse.public_key, settings.langfuse.secret_key),
        timeout=30,
    )

    if response.status_code in (200, 204):
        logger.info(f"Deleted dataset: {name}")
        return True
    else:
        raise RuntimeError(
            f"Failed to delete dataset '{name}': "
            f"HTTP {response.status_code} — {response.text}"
        )
