# ============================================
# OpenSearch Indexer — Bulk Index Chunks with Vectors
# ============================================

import logging
import uuid

from opensearchpy import OpenSearch

from src.config import get_settings
from src.exceptions import SearchError
from src.ingestion.chunker import ChunkData

logger = logging.getLogger(__name__)

# OpenSearch index mapping for arxiv_chunks
INDEX_MAPPING = {
    "settings": {
        "index": {
            "knn": True,
            "knn.algo_param.ef_search": 256,
        }
    },
    "mappings": {
        "properties": {
            "chunk_id": {"type": "keyword"},
            "arxiv_id": {"type": "keyword"},
            "paper_title": {"type": "text", "analyzer": "standard"},
            "authors": {"type": "keyword"},
            "categories": {"type": "keyword"},
            "published_date": {
                "type": "date",
                "format": "yyyy-MM-dd||yyyy-MM-dd'T'HH:mm:ss",
            },
            "section_title": {"type": "text", "analyzer": "standard"},
            "chunk_type": {"type": "keyword"},
            "chunk_text": {"type": "text", "analyzer": "standard"},
            "chunk_index": {"type": "integer"},
            "page_number": {"type": "integer"},
            "embedding": {
                "type": "knn_vector",
                "dimension": 0,  # Overridden at runtime from settings.llm.embedding_dimensions
                "method": {
                    "name": "hnsw",
                    "space_type": "cosinesimil",
                    "engine": "nmslib",
                    "parameters": {
                        "ef_construction": 256,
                        "m": 16,
                    },
                },
            },
        }
    },
}


def get_opensearch_client() -> OpenSearch:
    """Create an OpenSearch client from settings.

    Returns:
        Configured OpenSearch client instance.
    """
    settings = get_settings()
    return OpenSearch(
        hosts=[{"host": settings.opensearch.host, "port": settings.opensearch.port}],
        http_compress=True,
        use_ssl=False,
        verify_certs=False,
        timeout=60,
    )


def ensure_index_exists(client: OpenSearch | None = None) -> None:
    """Create the arxiv_chunks index if it doesn't exist.

    Args:
        client: Optional OpenSearch client. Creates one if not provided.

    Raises:
        SearchError: If index creation fails.
    """
    if client is None:
        client = get_opensearch_client()

    settings = get_settings()
    index_name = settings.opensearch.index_name

    try:
        if not client.indices.exists(index=index_name):
            # Update dimension from settings
            INDEX_MAPPING["mappings"]["properties"]["embedding"]["dimension"] = (
                settings.llm.embedding_dimensions
            )
            client.indices.create(index=index_name, body=INDEX_MAPPING)
            logger.info(f"Created OpenSearch index: {index_name}")
        else:
            logger.info(f"OpenSearch index already exists: {index_name}")
    except Exception as e:
        raise SearchError(
            message=f"Failed to create OpenSearch index: {index_name}",
            detail=str(e),
        )


def bulk_index_chunks(
    arxiv_id: str,
    paper_title: str,
    authors: list[str],
    categories: list[str],
    published_date: str,
    chunks_with_embeddings: list[dict],
    client: OpenSearch | None = None,
) -> list[str]:
    """Bulk index chunks with embeddings into OpenSearch.

    Uses upsert semantics with chunk UUIDs as document IDs.

    Args:
        arxiv_id: ArXiv paper ID.
        paper_title: Paper title for denormalized search.
        authors: Paper authors list.
        categories: Paper categories list.
        published_date: Paper publication date.
        chunks_with_embeddings: List of {chunk: ChunkData, embedding: list[float]}.
        client: Optional OpenSearch client.

    Returns:
        List of OpenSearch document IDs.

    Raises:
        SearchError: If bulk indexing fails.
    """
    if client is None:
        client = get_opensearch_client()

    settings = get_settings()
    index_name = settings.opensearch.index_name

    ensure_index_exists(client)

    if not chunks_with_embeddings:
        logger.info("No chunks to index")
        return []

    logger.info(f"Bulk indexing {len(chunks_with_embeddings)} chunks for {arxiv_id}")

    doc_ids: list[str] = []
    bulk_body: list[dict] = []

    for item in chunks_with_embeddings:
        chunk: ChunkData = item["chunk"]
        embedding: list[float] = item["embedding"]

        # Generate deterministic document ID
        doc_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{arxiv_id}:{chunk.chunk_index}"))
        doc_ids.append(doc_id)

        # Build bulk action
        bulk_body.append({"index": {"_index": index_name, "_id": doc_id}})
        bulk_body.append({
            "chunk_id": doc_id,
            "arxiv_id": arxiv_id,
            "paper_title": paper_title,
            "authors": authors,
            "categories": categories,
            "published_date": published_date if published_date else None,
            "section_title": chunk.section_title,
            "chunk_type": chunk.chunk_type,
            "chunk_text": chunk.chunk_text,
            "chunk_index": chunk.chunk_index,
            "page_number": chunk.page_num,
            "embedding": embedding,
        })

    try:
        response = client.bulk(body=bulk_body, refresh=True)
    except Exception as e:
        raise SearchError(
            message=f"Failed to bulk index chunks for {arxiv_id}",
            detail=str(e),
        )

    if response.get("errors"):
        error_items = [
            item for item in response.get("items", [])
            if "error" in item.get("index", {})
        ]
        error_count = len(error_items)
        first_error = error_items[0] if error_items else {}
        logger.error(
            f"Bulk index had {error_count} errors. First: {first_error}"
        )
        raise SearchError(
            message=f"Bulk indexing failed for {error_count}/{len(chunks_with_embeddings)} chunks",
            detail=str(first_error),
        )

    logger.info(
        f"Indexed {len(doc_ids)} chunks for {arxiv_id} in {index_name}"
    )
    return doc_ids


def delete_paper_chunks(arxiv_id: str, client: OpenSearch | None = None) -> int:
    """Delete all chunks for a paper from OpenSearch.

    Args:
        arxiv_id: ArXiv paper ID.
        client: Optional OpenSearch client.

    Returns:
        Number of documents deleted.

    Raises:
        SearchError: If deletion fails.
    """
    if client is None:
        client = get_opensearch_client()

    settings = get_settings()
    index_name = settings.opensearch.index_name

    try:
        if not client.indices.exists(index=index_name):
            return 0

        response = client.delete_by_query(
            index=index_name,
            body={"query": {"term": {"arxiv_id": arxiv_id}}},
            refresh=True,
        )
        deleted = response.get("deleted", 0)
        logger.info(f"Deleted {deleted} chunks for {arxiv_id} from OpenSearch")
        return deleted
    except Exception as e:
        raise SearchError(
            message=f"Failed to delete chunks for {arxiv_id}",
            detail=str(e),
        )
