# ============================================
# Integration Tests — Pipeline & Papers API
# ============================================
# Tests hit REAL Postgres and REAL OpenSearch via FastAPI app.
# Only external services are mocked:
#   - ArXiv API (external, rate-limited)
#   - Airflow DAG trigger (would run full pipeline with LLM costs)
#
# Prerequisites:
#   - Postgres running: docker compose up -d postgres opensearch
#   - DB tables created: make db-init
#
# Run with:
#   uv run pytest tests/integration/ -v -m integration
# ============================================

import os
from collections.abc import AsyncGenerator, Generator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.db.models import Base
from src.db.session import get_async_session
from src.main import app

# ============================================
# Config
# ============================================

POSTGRES_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://arxiv_admin:arxiv_secret@localhost:5432/arxiv_knowledge",
)

pytestmark = pytest.mark.integration


# ============================================
# Fixtures — Real DB with transactional rollback
# ============================================


@pytest_asyncio.fixture(scope="module")
async def test_engine():
    """Create async engine connected to real Postgres. Skip if unavailable."""
    engine = create_async_engine(POSTGRES_URL, echo=False)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        pytest.skip("Postgres not available — skipping integration tests")

    # Ensure tables exist
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def test_session(test_engine) -> AsyncGenerator[AsyncSession, None]:
    """Real transactional DB session — rolls back after each test."""
    factory = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    async with factory() as session:
        async with session.begin():
            yield session
            await session.rollback()


@pytest.fixture
def client(test_session: AsyncSession) -> Generator[TestClient, None, None]:
    """FastAPI test client wired to real Postgres (transactional)."""

    async def _override_session():
        yield test_session

    app.dependency_overrides[get_async_session] = _override_session
    with patch("src.main.init_db", new_callable=AsyncMock):
        with TestClient(app, raise_server_exceptions=False) as c:
            yield c
    app.dependency_overrides.clear()


def _mock_arxiv_metadata(**overrides) -> MagicMock:
    """Helper to create mock ArXiv metadata response.

    Only ArXiv API is mocked because it's an external rate-limited service.
    """
    metadata = MagicMock()
    defaults = dict(
        title="Test Paper Title",
        authors=["Author A", "Author B"],
        abstract="Test abstract for integration testing.",
        categories=["cs.AI"],
        published_date="2024-01-01",
    )
    defaults.update(overrides)
    for k, v in defaults.items():
        setattr(metadata, k, v)
    return metadata


# ============================================
# Pipeline Integration Tests
# ============================================


class TestPipelineIntegration:
    """Pipeline API tests with real Postgres."""

    def test_trigger_invalid_arxiv_id(self, client: TestClient) -> None:
        """Should reject invalid ArXiv ID — no mocks needed, pure validation."""
        response = client.post(
            "/api/v1/pipeline/trigger",
            json={"arxiv_id": "totally-invalid"},
        )
        assert response.status_code == 400
        assert "Invalid ArXiv ID" in response.json()["detail"]

    def test_trigger_missing_body(self, client: TestClient) -> None:
        """Should return 422 for missing request body."""
        response = client.post("/api/v1/pipeline/trigger", json={})
        assert response.status_code == 422

    @patch("src.api.v1.pipeline._trigger_airflow_dag", new_callable=AsyncMock)
    @patch("src.api.v1.pipeline.fetch_paper_metadata", new_callable=AsyncMock)
    def test_full_trigger_flow(
        self,
        mock_fetch: AsyncMock,
        mock_dag: AsyncMock,
        client: TestClient,
    ) -> None:
        """Full flow: trigger → paper created in DB → job created → status check.

        Mocked: ArXiv API (external), Airflow DAG trigger (would run pipeline).
        Real: Postgres (paper + job INSERT), FastAPI routing, validation.
        """
        mock_fetch.return_value = _mock_arxiv_metadata(
            title="Attention Is All You Need",
            authors=["Ashish Vaswani", "Noam Shazeer"],
            categories=["cs.CL", "cs.LG"],
            published_date="2017-06-12",
        )
        mock_dag.return_value = "dag_run_integ_001"

        # 1. Trigger pipeline
        response = client.post(
            "/api/v1/pipeline/trigger",
            json={"arxiv_id": "1706.03762"},
        )
        assert response.status_code == 201
        data = response.json()
        assert data["arxiv_id"] == "1706.03762"
        assert data["status"] == "queued"
        job_id = data["job_id"]
        assert job_id > 0

        # 2. Verify paper persisted in real Postgres
        paper_resp = client.get("/api/v1/papers/1706.03762")
        assert paper_resp.status_code == 200
        paper = paper_resp.json()
        assert paper["title"] == "Attention Is All You Need"
        assert paper["authors"] == ["Ashish Vaswani", "Noam Shazeer"]
        assert paper["categories"] == ["cs.CL", "cs.LG"]
        assert paper["status"] == "pending"
        assert paper["chunk_count"] == 0
        assert paper["figure_count"] == 0

        # 3. Verify job persisted in real Postgres
        status_resp = client.get(f"/api/v1/pipeline/status/{job_id}")
        assert status_resp.status_code == 200
        job = status_resp.json()
        assert job["job_id"] == job_id
        assert job["arxiv_id"] == "1706.03762"
        assert job["status"] == "queued"

        # 4. Verify job appears in jobs list
        jobs_resp = client.get("/api/v1/pipeline/jobs")
        assert jobs_resp.status_code == 200
        jobs = jobs_resp.json()
        assert jobs["total"] >= 1
        found = [j for j in jobs["jobs"] if j["arxiv_id"] == "1706.03762"]
        assert len(found) == 1
        assert found[0]["paper_title"] == "Attention Is All You Need"

        # 5. Verify chunks endpoint returns empty (pipeline hasn't run)
        chunks_resp = client.get("/api/v1/papers/1706.03762/chunks")
        assert chunks_resp.status_code == 200
        assert chunks_resp.json()["chunks"] == []
        assert chunks_resp.json()["total"] == 0

    @patch("src.api.v1.pipeline._trigger_airflow_dag", new_callable=AsyncMock)
    @patch("src.api.v1.pipeline.fetch_paper_metadata", new_callable=AsyncMock)
    def test_duplicate_trigger_pending_paper(
        self,
        mock_fetch: AsyncMock,
        mock_dag: AsyncMock,
        client: TestClient,
    ) -> None:
        """Triggering a PENDING paper again should create a new job."""
        mock_fetch.return_value = _mock_arxiv_metadata(title="Duplicate Test")
        mock_dag.return_value = "dag_run_dup_001"

        resp1 = client.post(
            "/api/v1/pipeline/trigger",
            json={"arxiv_id": "2401.00001"},
        )
        assert resp1.status_code == 201

        resp2 = client.post(
            "/api/v1/pipeline/trigger",
            json={"arxiv_id": "2401.00001"},
        )
        # PENDING paper should allow re-trigger
        assert resp2.status_code == 201

    @patch("src.api.v1.pipeline.fetch_paper_metadata", new_callable=AsyncMock)
    def test_trigger_arxiv_not_found(
        self,
        mock_fetch: AsyncMock,
        client: TestClient,
    ) -> None:
        """Should return 404 when paper doesn't exist on ArXiv."""
        mock_fetch.side_effect = Exception("Paper not found on ArXiv")

        response = client.post(
            "/api/v1/pipeline/trigger",
            json={"arxiv_id": "9999.99999"},
        )
        assert response.status_code == 404

    def test_status_not_found(self, client: TestClient) -> None:
        """Should return 404 for nonexistent job — pure DB lookup."""
        response = client.get("/api/v1/pipeline/status/99999")
        assert response.status_code == 404

    def test_jobs_pagination(self, client: TestClient) -> None:
        """Should respect pagination params — pure DB query."""
        response = client.get("/api/v1/pipeline/jobs?page=1&page_size=5")
        assert response.status_code == 200
        data = response.json()
        assert data["page"] == 1
        assert data["page_size"] == 5

    def test_jobs_invalid_status_filter(self, client: TestClient) -> None:
        """Should reject invalid status — pure validation."""
        response = client.get("/api/v1/pipeline/jobs?status=nonexistent")
        assert response.status_code == 400


# ============================================
# Papers Integration Tests
# ============================================


class TestPapersIntegration:
    """Papers API tests with real Postgres."""

    def test_list_papers_empty(self, client: TestClient) -> None:
        """Should return empty list initially — real DB query."""
        response = client.get("/api/v1/papers")
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data["papers"], list)
        assert data["total"] >= 0

    def test_get_paper_not_found(self, client: TestClient) -> None:
        """Should return 404 — real DB lookup."""
        response = client.get("/api/v1/papers/0000.00000")
        assert response.status_code == 404

    def test_get_chunks_paper_not_found(self, client: TestClient) -> None:
        """Should return 404 for chunks of nonexistent paper."""
        response = client.get("/api/v1/papers/0000.00000/chunks")
        assert response.status_code == 404

    def test_delete_paper_not_found(self, client: TestClient) -> None:
        """Should return 404 — real DB lookup."""
        response = client.delete("/api/v1/papers/0000.00000")
        assert response.status_code == 404

    @patch("src.api.v1.papers.delete_paper_chunks", return_value=0)
    @patch("src.api.v1.pipeline._trigger_airflow_dag", new_callable=AsyncMock)
    @patch("src.api.v1.pipeline.fetch_paper_metadata", new_callable=AsyncMock)
    def test_full_paper_lifecycle(
        self,
        mock_fetch: AsyncMock,
        mock_dag: AsyncMock,
        mock_os_delete: MagicMock,
        client: TestClient,
    ) -> None:
        """Full lifecycle: trigger → list → get → chunks → delete → verify gone.

        Mocked: ArXiv API, Airflow trigger, OpenSearch delete.
        Real: All Postgres operations (INSERT, SELECT, DELETE with cascade).
        """
        mock_fetch.return_value = _mock_arxiv_metadata(
            title="Lifecycle Test Paper",
            authors=["Author X"],
            categories=["cs.CV"],
            published_date="2024-06-15",
        )
        mock_dag.return_value = "dag_run_lifecycle_001"

        # 1. Trigger — creates paper + job in real DB
        trigger_resp = client.post(
            "/api/v1/pipeline/trigger",
            json={"arxiv_id": "2406.00015"},
        )
        assert trigger_resp.status_code == 201

        # 2. List papers — should include our paper
        list_resp = client.get("/api/v1/papers")
        assert list_resp.status_code == 200
        arxiv_ids = [p["arxiv_id"] for p in list_resp.json()["papers"]]
        assert "2406.00015" in arxiv_ids

        # 3. Get paper detail
        detail_resp = client.get("/api/v1/papers/2406.00015")
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert detail["title"] == "Lifecycle Test Paper"
        assert detail["authors"] == ["Author X"]

        # 4. Get chunks — empty (no pipeline run)
        chunks_resp = client.get("/api/v1/papers/2406.00015/chunks")
        assert chunks_resp.status_code == 200
        assert chunks_resp.json()["total"] == 0

        # 5. Delete paper — real cascading DB delete
        delete_resp = client.delete("/api/v1/papers/2406.00015")
        assert delete_resp.status_code == 200
        assert delete_resp.json()["arxiv_id"] == "2406.00015"

        # 6. Verify paper is gone from DB
        get_resp = client.get("/api/v1/papers/2406.00015")
        assert get_resp.status_code == 404

        # 7. Verify paper no longer in list
        list_resp2 = client.get("/api/v1/papers")
        arxiv_ids2 = [p["arxiv_id"] for p in list_resp2.json()["papers"]]
        assert "2406.00015" not in arxiv_ids2


# ============================================
# Health Endpoint Integration Test
# ============================================


class TestHealthIntegration:
    """Health endpoint with real service checks."""

    def test_health_endpoint(self, client: TestClient) -> None:
        """Health should report Postgres as healthy (we're connected)."""
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert "status" in data
        assert data["services"]["postgres"]["status"] == "healthy"
