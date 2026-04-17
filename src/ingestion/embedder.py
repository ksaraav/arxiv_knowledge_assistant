# ============================================
# Embedder — Generate Vector Embeddings for Chunks
# ============================================

import logging

from src.config import get_settings
from src.exceptions import EmbeddingError
from src.ingestion.chunker import ChunkData
from src.llm.gateway import LLMGateway

logger = logging.getLogger(__name__)

# Batch size for embedding API calls
EMBEDDING_BATCH_SIZE = 100


async def embed_chunks(
    chunks: list[ChunkData],
    gateway: LLMGateway | None = None,
) -> list[dict]:
    """Generate embeddings for a list of text chunks.

    Processes chunks in batches via the LLM gateway's embedding model.
    Returns chunks paired with their embedding vectors.

    Args:
        chunks: List of ChunkData from the chunker.
        gateway: Optional LLM gateway. Creates one if not provided.

    Returns:
        List of dicts: {chunk: ChunkData, embedding: list[float]}.

    Raises:
        EmbeddingError: If embedding generation fails.
    """
    if not chunks:
        logger.info("No chunks to embed")
        return []

    if gateway is None:
        gateway = LLMGateway()

    settings = get_settings()
    expected_dims = settings.llm.embedding_dimensions

    logger.info(f"Generating embeddings for {len(chunks)} chunks (batch_size={EMBEDDING_BATCH_SIZE})")

    embedding_model = gateway.get_embedding_model()
    results: list[dict] = []

    for i in range(0, len(chunks), EMBEDDING_BATCH_SIZE):
        batch = chunks[i:i + EMBEDDING_BATCH_SIZE]
        texts = [chunk.chunk_text for chunk in batch]

        try:
            embeddings = await embedding_model.aembed_documents(texts)
        except Exception as e:
            raise EmbeddingError(
                message=f"Failed to generate embeddings for batch {i // EMBEDDING_BATCH_SIZE}",
                detail=str(e),
            )

        for chunk, embedding in zip(batch, embeddings):
            # Validate embedding dimensions
            if len(embedding) != expected_dims:
                logger.warning(
                    f"Embedding dimension mismatch: expected {expected_dims}, "
                    f"got {len(embedding)} for chunk {chunk.chunk_index}"
                )

            results.append({
                "chunk": chunk,
                "embedding": embedding,
            })

        logger.info(
            f"Embedded batch {i // EMBEDDING_BATCH_SIZE + 1} "
            f"({len(batch)} chunks)"
        )

    logger.info(f"Generated {len(results)} embeddings")
    return results
