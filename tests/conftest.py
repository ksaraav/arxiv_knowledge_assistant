# ============================================
# Test Fixtures — ArXiv Knowledge Assistant
# ============================================

import pytest
import pytest_asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from httpx import AsyncClient

# ============================================
# Constants
# ============================================

TEST_ARXIV_ID = "1706.03762"  # Attention Is All You Need
TEST_PAPER_TITLE = "Attention Is All You Need"


# ============================================
# Database Fixtures
# ============================================

@pytest_asyncio.fixture
async def mock_async_session() -> AsyncMock:
    """Mock async database session for unit tests."""
    session = AsyncMock(spec=AsyncSession)
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    session.close = AsyncMock()
    return session


# ============================================
# HTTP Client Fixtures
# ============================================

@pytest.fixture
def mock_httpx_client() -> AsyncMock:
    """Mock httpx async client for ArXiv API calls."""
    client = AsyncMock()
    return client


# ============================================
# LLM Gateway Fixtures
# ============================================

@pytest.fixture
def mock_llm_gateway() -> MagicMock:
    """Mock LLM gateway that returns predetermined responses."""
    gateway = MagicMock()
    
    # Mock chat model
    mock_chat = AsyncMock()
    mock_chat.ainvoke = AsyncMock(return_value=MagicMock(content="Mock LLM response"))
    gateway.get_chat_model = MagicMock(return_value=mock_chat)
    
    # Mock embedding model
    mock_embed = AsyncMock()
    mock_embed.aembed_documents = AsyncMock(return_value=[[0.1] * 1536])
    mock_embed.aembed_query = AsyncMock(return_value=[0.1] * 1536)
    gateway.get_embedding_model = MagicMock(return_value=mock_embed)
    
    return gateway


# ============================================
# OpenSearch Fixtures
# ============================================

@pytest.fixture
def mock_opensearch_client() -> MagicMock:
    """Mock OpenSearch client for search/indexing tests."""
    client = MagicMock()
    client.index = MagicMock(return_value={"result": "created", "_id": "test_doc_1"})
    client.bulk = MagicMock(return_value={"errors": False, "items": []})
    client.search = MagicMock(return_value={
        "hits": {
            "total": {"value": 0},
            "hits": [],
        }
    })
    client.indices.exists = MagicMock(return_value=False)
    client.indices.create = MagicMock(return_value={"acknowledged": True})
    return client


# ============================================
# Sample Data Fixtures
# ============================================

@pytest.fixture
def sample_paper_metadata() -> dict:
    """Sample paper metadata as returned by ArXiv API."""
    return {
        "arxiv_id": TEST_ARXIV_ID,
        "title": TEST_PAPER_TITLE,
        "authors": [
            "Ashish Vaswani", "Noam Shazeer", "Niki Parmar",
            "Jakob Uszkoreit", "Llion Jones", "Aidan N. Gomez",
            "Lukasz Kaiser", "Illia Polosukhin",
        ],
        "abstract": "The dominant sequence transduction models are based on complex...",
        "categories": ["cs.CL", "cs.LG"],
        "published_date": "2017-06-12",
        "pdf_url": f"https://arxiv.org/pdf/{TEST_ARXIV_ID}.pdf",
    }


@pytest.fixture
def sample_markdown_content() -> str:
    """Sample markdown extracted from a paper."""
    return """# Attention Is All You Need

## Abstract

The dominant sequence transduction models are based on complex recurrent or convolutional neural networks.

## 1 Introduction

The dominant sequence transduction models are based on complex recurrent or convolutional neural networks that include an encoder and a decoder.

## 2 Background

Neural sequence transduction models have a common structure with an encoder-decoder architecture.

## 3 Model Architecture

### 3.1 Encoder and Decoder Stacks

The encoder maps an input sequence of symbol representations to a sequence of continuous representations.

### 3.2 Attention

An attention function can be described as mapping a query and a set of key-value pairs to an output.

## 4 Why Self-Attention

In this section we compare various aspects of self-attention layers to recurrent and convolutional layers.
"""


@pytest.fixture
def sample_chunks() -> list[dict]:
    """Sample chunks as produced by the chunker."""
    return [
        {
            "chunk_index": 0,
            "chunk_text": "The dominant sequence transduction models are based on complex...",
            "chunk_type": "abstract",
            "section_title": "Abstract",
            "page_num": 1,
        },
        {
            "chunk_index": 1,
            "chunk_text": "The dominant sequence transduction models are based on complex recurrent or convolutional...",
            "chunk_type": "text",
            "section_title": "1 Introduction",
            "page_num": 1,
        },
        {
            "chunk_index": 2,
            "chunk_text": "An attention function can be described as mapping a query and a set of key-value pairs...",
            "chunk_type": "text",
            "section_title": "3.2 Attention",
            "page_num": 3,
        },
    ]
