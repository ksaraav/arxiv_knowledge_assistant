# ============================================
# Papers API Tests
# GET    /api/v1/papers
# GET    /api/v1/papers/{arxiv_id}
# GET    /api/v1/papers/{arxiv_id}/chunks
# DELETE /api/v1/papers/{arxiv_id}
# ============================================

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from src.db.models import Chunk, FigureAnalysis, Paper, PaperStatus
from src.db.session import get_async_session
from src.exceptions import PaperNotFoundError
from src.main import app


# ============================================
# Fixtures
# ============================================


@pytest.fixture
def mock_session() -> AsyncMock:
    """Mock async DB session."""
    session = AsyncMock()
    session.commit = AsyncMock()
    session.flush = AsyncMock()
    session.delete = AsyncMock()
    return session


@pytest.fixture
def client(mock_session: AsyncMock) -> TestClient:
    """FastAPI test client with mocked DB session."""

    async def _override_session():
        yield mock_session

    app.dependency_overrides[get_async_session] = _override_session
    with patch("src.main.init_db", new_callable=AsyncMock):
        with TestClient(app, raise_server_exceptions=False) as c:
            yield c
    app.dependency_overrides.clear()


def _make_paper(**overrides) -> MagicMock:
    """Create a mock Paper ORM object."""
    paper = MagicMock(spec=Paper)
    defaults = dict(
        id=1,
        arxiv_id="1706.03762",
        title="Attention Is All You Need",
        authors=["Ashish Vaswani"],
        abstract="The dominant sequence transduction models...",
        categories=["cs.CL"],
        published_date="2017-06-12",
        pdf_path="data/pdfs/1706.03762.pdf",
        markdown_content="# Attention Is All You Need\n\n## Abstract\n...",
        status=PaperStatus.COMPLETED,
        created_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        updated_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
    )
    defaults.update(overrides)
    for k, v in defaults.items():
        setattr(paper, k, v)
    return paper


def _make_chunk(chunk_index: int = 0, **overrides) -> MagicMock:
    """Create a mock Chunk ORM object."""
    chunk = MagicMock(spec=Chunk)
    defaults = dict(
        id=chunk_index + 1,
        paper_id=1,
        chunk_index=chunk_index,
        chunk_text=f"Chunk {chunk_index} text content...",
        chunk_type="text",
        section_title="Introduction",
        page_num=1,
    )
    defaults.update(overrides)
    for k, v in defaults.items():
        setattr(chunk, k, v)
    return chunk


# ============================================
# GET /api/v1/papers
# ============================================


class TestListPapers:
    """Tests for GET /api/v1/papers."""

    def test_list_papers_empty(
        self, client: TestClient, mock_session: AsyncMock
    ) -> None:
        """Should return empty list when no papers exist."""
        count_result = MagicMock()
        count_result.scalar.return_value = 0
        list_result = MagicMock()
        list_result.all.return_value = []

        mock_session.execute = AsyncMock(
            side_effect=[count_result, list_result]
        )

        response = client.get("/api/v1/papers")
        assert response.status_code == 200
        data = response.json()
        assert data["papers"] == []
        assert data["total"] == 0

    def test_list_papers_with_results(
        self, client: TestClient, mock_session: AsyncMock
    ) -> None:
        """Should return paginated paper list with counts."""
        paper = _make_paper()
        paper.status = PaperStatus.COMPLETED

        # 1st call: count query
        count_result = MagicMock()
        count_result.scalar.return_value = 1
        # 2nd call: list query → scalars().all()
        list_result = MagicMock()
        list_result.scalars.return_value.all.return_value = [paper]
        # 3rd call: chunk count for paper
        chunk_count_result = MagicMock()
        chunk_count_result.scalar.return_value = 15
        # 4th call: figure count for paper
        figure_count_result = MagicMock()
        figure_count_result.scalar.return_value = 3

        mock_session.execute = AsyncMock(
            side_effect=[count_result, list_result, chunk_count_result, figure_count_result]
        )

        response = client.get("/api/v1/papers")
        assert response.status_code == 200
        data = response.json()
        assert len(data["papers"]) == 1
        assert data["papers"][0]["arxiv_id"] == "1706.03762"
        assert data["papers"][0]["chunk_count"] == 15
        assert data["papers"][0]["figure_count"] == 3


# ============================================
# GET /api/v1/papers/{arxiv_id}
# ============================================


class TestGetPaper:
    """Tests for GET /api/v1/papers/{arxiv_id}."""

    def test_get_paper_success(
        self, client: TestClient, mock_session: AsyncMock
    ) -> None:
        """Should return full paper detail."""
        paper = _make_paper()
        # First execute: paper query, second: chunk count, third: figure count
        paper_result = MagicMock()
        paper_result.scalar_one_or_none.return_value = paper
        count_result_chunks = MagicMock()
        count_result_chunks.scalar.return_value = 15
        count_result_figures = MagicMock()
        count_result_figures.scalar.return_value = 3

        mock_session.execute = AsyncMock(
            side_effect=[paper_result, count_result_chunks, count_result_figures]
        )

        response = client.get("/api/v1/papers/1706.03762")
        assert response.status_code == 200
        data = response.json()
        assert data["arxiv_id"] == "1706.03762"
        assert data["title"] == "Attention Is All You Need"
        assert data["chunk_count"] == 15
        assert "markdown_content" in data

    def test_get_paper_not_found(
        self, client: TestClient, mock_session: AsyncMock
    ) -> None:
        """Should return 404 for nonexistent paper."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_session.execute = AsyncMock(return_value=mock_result)

        response = client.get("/api/v1/papers/9999.99999")
        assert response.status_code == 404


# ============================================
# GET /api/v1/papers/{arxiv_id}/chunks
# ============================================


class TestGetPaperChunks:
    """Tests for GET /api/v1/papers/{arxiv_id}/chunks."""

    def test_get_chunks_success(
        self, client: TestClient, mock_session: AsyncMock
    ) -> None:
        """Should return chunks for a paper."""
        paper = _make_paper()
        chunks = [_make_chunk(i) for i in range(3)]

        paper_result = MagicMock()
        paper_result.scalar_one_or_none.return_value = paper
        chunks_result = MagicMock()
        chunks_result.scalars.return_value.all.return_value = chunks

        mock_session.execute = AsyncMock(
            side_effect=[paper_result, chunks_result]
        )

        response = client.get("/api/v1/papers/1706.03762/chunks")
        assert response.status_code == 200
        data = response.json()
        assert data["arxiv_id"] == "1706.03762"
        assert len(data["chunks"]) == 3
        assert data["total"] == 3

    def test_get_chunks_paper_not_found(
        self, client: TestClient, mock_session: AsyncMock
    ) -> None:
        """Should return 404 when paper doesn't exist."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_session.execute = AsyncMock(return_value=mock_result)

        response = client.get("/api/v1/papers/9999.99999/chunks")
        assert response.status_code == 404


# ============================================
# DELETE /api/v1/papers/{arxiv_id}
# ============================================


class TestDeletePaper:
    """Tests for DELETE /api/v1/papers/{arxiv_id}."""

    @patch("src.api.v1.papers.delete_paper_chunks", return_value=15)
    @patch("src.api.v1.papers.delete_paper_data", new_callable=AsyncMock, return_value=(15, 3))
    def test_delete_paper_success(
        self,
        mock_delete_pg: AsyncMock,
        mock_delete_os: MagicMock,
        client: TestClient,
        mock_session: AsyncMock,
    ) -> None:
        """Should delete paper and return summary."""
        response = client.delete("/api/v1/papers/1706.03762")
        assert response.status_code == 200
        data = response.json()
        assert data["arxiv_id"] == "1706.03762"
        assert data["chunks_deleted"] == 15
        assert data["figures_deleted"] == 3

    @patch("src.api.v1.papers.delete_paper_chunks", return_value=0)
    @patch("src.api.v1.papers.delete_paper_data", new_callable=AsyncMock)
    def test_delete_paper_not_found(
        self,
        mock_delete_pg: AsyncMock,
        mock_delete_os: MagicMock,
        client: TestClient,
        mock_session: AsyncMock,
    ) -> None:
        """Should return 404 for nonexistent paper."""
        mock_delete_pg.side_effect = PaperNotFoundError(
            message="Paper 9999.99999 not found"
        )

        response = client.delete("/api/v1/papers/9999.99999")
        assert response.status_code == 404
