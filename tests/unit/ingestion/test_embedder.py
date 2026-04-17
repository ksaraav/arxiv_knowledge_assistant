# ============================================
# Unit Tests — Embedder
# ============================================

import pytest
from unittest.mock import AsyncMock, MagicMock

from src.ingestion.chunker import ChunkData
from src.ingestion.embedder import embed_chunks


class TestEmbedChunks:
    """Tests for chunk embedding."""

    @pytest.mark.asyncio
    async def test_empty_chunks(self):
        result = await embed_chunks([])
        assert result == []

    @pytest.mark.asyncio
    async def test_embeds_chunks_with_mock_gateway(self):
        gateway = MagicMock()
        mock_embed = AsyncMock()
        mock_embed.aembed_documents = AsyncMock(return_value=[[0.1] * 1536, [0.2] * 1536])
        gateway.get_embedding_model = MagicMock(return_value=mock_embed)

        chunks = [
            ChunkData(chunk_index=0, chunk_text="First chunk text", chunk_type="text"),
            ChunkData(chunk_index=1, chunk_text="Second chunk text", chunk_type="text"),
        ]

        results = await embed_chunks(chunks, gateway=gateway)

        assert len(results) == 2
        assert len(results[0]["embedding"]) == 1536
        assert results[0]["chunk"].chunk_index == 0
        assert results[1]["chunk"].chunk_index == 1
