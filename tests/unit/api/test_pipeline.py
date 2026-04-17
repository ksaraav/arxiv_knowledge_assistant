# ============================================
# Pipeline API Tests
# POST /api/v1/pipeline/trigger
# GET  /api/v1/pipeline/status/{job_id}
# GET  /api/v1/pipeline/jobs
# ============================================

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from src.db.models import Job, JobStatus, Paper, PaperStatus
from src.db.session import get_async_session
from src.main import app


# ============================================
# Fixtures
# ============================================


@pytest.fixture
def mock_session() -> AsyncMock:
    """Mock async DB session with overridable execute results."""
    session = AsyncMock()
    session.commit = AsyncMock()
    session.flush = AsyncMock()
    session.rollback = AsyncMock()
    session.close = AsyncMock()
    return session


@pytest.fixture
def client(mock_session: AsyncMock) -> TestClient:
    """FastAPI test client with mocked DB session."""

    async def _override_session():
        yield mock_session

    app.dependency_overrides[get_async_session] = _override_session
    # Skip DB init on startup
    with patch("src.main.init_db", new_callable=AsyncMock):
        with TestClient(app, raise_server_exceptions=False) as c:
            yield c
    app.dependency_overrides.clear()


def _make_paper(
    arxiv_id: str = "1706.03762",
    status: PaperStatus = PaperStatus.COMPLETED,
) -> Paper:
    """Create a mock Paper ORM object."""
    paper = MagicMock(spec=Paper)
    paper.id = 1
    paper.arxiv_id = arxiv_id
    paper.title = "Attention Is All You Need"
    paper.authors = ["Ashish Vaswani"]
    paper.abstract = "The dominant sequence transduction models..."
    paper.categories = ["cs.CL"]
    paper.published_date = "2017-06-12"
    paper.status = status
    paper.created_at = datetime(2025, 1, 1, tzinfo=timezone.utc)
    paper.updated_at = datetime(2025, 1, 1, tzinfo=timezone.utc)
    return paper


def _make_job(
    job_id: int = 1,
    status: JobStatus = JobStatus.QUEUED,
    current_step: str | None = None,
) -> Job:
    """Create a mock Job ORM object."""
    job = MagicMock(spec=Job)
    job.id = job_id
    job.paper_id = 1
    job.status = status
    job.current_step = current_step
    job.total_steps = 8
    job.error_message = None
    job.airflow_run_id = None
    job.started_at = None
    job.completed_at = None
    job.created_at = datetime(2025, 1, 1, tzinfo=timezone.utc)
    return job


# ============================================
# POST /api/v1/pipeline/trigger
# ============================================


class TestTriggerPipeline:
    """Tests for POST /api/v1/pipeline/trigger."""

    def test_invalid_arxiv_id(self, client: TestClient) -> None:
        """Should return 400 for malformed arxiv_id."""
        response = client.post(
            "/api/v1/pipeline/trigger",
            json={"arxiv_id": "not-a-valid-id"},
        )
        assert response.status_code == 400

    def test_already_completed_paper(
        self, client: TestClient, mock_session: AsyncMock
    ) -> None:
        """Should return 200 with already_completed status."""
        paper = _make_paper(status=PaperStatus.COMPLETED)
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = paper
        mock_session.execute = AsyncMock(return_value=mock_result)

        response = client.post(
            "/api/v1/pipeline/trigger",
            json={"arxiv_id": "1706.03762"},
        )
        # Should be 201 (default) but response_model returns already_completed
        assert response.status_code in (200, 201)
        data = response.json()
        assert data["status"] == "already_completed"

    def test_already_processing_paper(
        self, client: TestClient, mock_session: AsyncMock
    ) -> None:
        """Should return 409 when paper is already being processed."""
        paper = _make_paper(status=PaperStatus.PROCESSING)
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = paper
        mock_session.execute = AsyncMock(return_value=mock_result)

        response = client.post(
            "/api/v1/pipeline/trigger",
            json={"arxiv_id": "1706.03762"},
        )
        assert response.status_code == 409

    @patch("src.api.v1.pipeline.fetch_paper_metadata")
    @patch("src.api.v1.pipeline.create_or_update_paper")
    @patch("src.api.v1.pipeline.create_job")
    @patch("src.api.v1.pipeline._trigger_airflow_dag")
    def test_trigger_new_paper(
        self,
        mock_trigger_dag: AsyncMock,
        mock_create_job: AsyncMock,
        mock_create_paper: AsyncMock,
        mock_fetch_metadata: AsyncMock,
        client: TestClient,
        mock_session: AsyncMock,
    ) -> None:
        """Should create paper + job and trigger DAG for new paper."""
        # No existing paper
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_session.execute = AsyncMock(return_value=mock_result)

        # Mock metadata fetch
        metadata = MagicMock()
        metadata.title = "Attention Is All You Need"
        metadata.authors = ["Ashish Vaswani"]
        metadata.abstract = "The dominant..."
        metadata.categories = ["cs.CL"]
        metadata.published_date = "2017-06-12"
        mock_fetch_metadata.return_value = metadata

        # Mock paper + job creation
        paper = _make_paper(status=PaperStatus.PENDING)
        mock_create_paper.return_value = paper
        job = _make_job()
        mock_create_job.return_value = job

        # Mock airflow trigger
        mock_trigger_dag.return_value = "dag_run_123"

        response = client.post(
            "/api/v1/pipeline/trigger",
            json={"arxiv_id": "1706.03762"},
        )
        assert response.status_code == 201
        data = response.json()
        assert data["status"] == "queued"
        assert data["arxiv_id"] == "1706.03762"
        assert data["job_id"] == 1

    def test_trigger_missing_arxiv_id(self, client: TestClient) -> None:
        """Should return 422 when arxiv_id is missing."""
        response = client.post(
            "/api/v1/pipeline/trigger",
            json={},
        )
        assert response.status_code == 422

    @patch("src.api.v1.pipeline.fetch_paper_metadata")
    def test_paper_not_found_on_arxiv(
        self,
        mock_fetch_metadata: AsyncMock,
        client: TestClient,
        mock_session: AsyncMock,
    ) -> None:
        """Should return 404 when paper doesn't exist on ArXiv."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_session.execute = AsyncMock(return_value=mock_result)

        mock_fetch_metadata.side_effect = Exception("Paper not found on ArXiv")

        response = client.post(
            "/api/v1/pipeline/trigger",
            json={"arxiv_id": "9999.99999"},
        )
        assert response.status_code == 404


# ============================================
# GET /api/v1/pipeline/status/{job_id}
# ============================================


class TestPipelineStatus:
    """Tests for GET /api/v1/pipeline/status/{job_id}."""

    def test_get_status_success(
        self, client: TestClient, mock_session: AsyncMock
    ) -> None:
        """Should return job status with progress info."""
        job = _make_job(status=JobStatus.RUNNING, current_step="extract_text")
        mock_result = MagicMock()
        mock_result.first.return_value = (job, "1706.03762")
        mock_session.execute = AsyncMock(return_value=mock_result)

        response = client.get("/api/v1/pipeline/status/1")
        assert response.status_code == 200
        data = response.json()
        assert data["job_id"] == 1
        assert data["status"] == "running"
        assert data["current_step"] == "extract_text"
        assert data["arxiv_id"] == "1706.03762"

    def test_get_status_not_found(
        self, client: TestClient, mock_session: AsyncMock
    ) -> None:
        """Should return 404 for nonexistent job."""
        mock_result = MagicMock()
        mock_result.first.return_value = None
        mock_session.execute = AsyncMock(return_value=mock_result)

        response = client.get("/api/v1/pipeline/status/999")
        assert response.status_code == 404


# ============================================
# GET /api/v1/pipeline/jobs
# ============================================


class TestListJobs:
    """Tests for GET /api/v1/pipeline/jobs."""

    def test_list_jobs_empty(
        self, client: TestClient, mock_session: AsyncMock
    ) -> None:
        """Should return empty list when no jobs exist."""
        # Count query returns 0
        count_result = MagicMock()
        count_result.scalar.return_value = 0
        # List query returns empty
        list_result = MagicMock()
        list_result.all.return_value = []

        mock_session.execute = AsyncMock(
            side_effect=[count_result, list_result]
        )

        response = client.get("/api/v1/pipeline/jobs")
        assert response.status_code == 200
        data = response.json()
        assert data["jobs"] == []
        assert data["total"] == 0

    def test_list_jobs_with_results(
        self, client: TestClient, mock_session: AsyncMock
    ) -> None:
        """Should return paginated job list."""
        job = _make_job(status=JobStatus.COMPLETED)
        count_result = MagicMock()
        count_result.scalar.return_value = 1
        list_result = MagicMock()
        list_result.all.return_value = [
            (job, "1706.03762", "Attention Is All You Need")
        ]

        mock_session.execute = AsyncMock(
            side_effect=[count_result, list_result]
        )

        response = client.get("/api/v1/pipeline/jobs")
        assert response.status_code == 200
        data = response.json()
        assert len(data["jobs"]) == 1
        assert data["jobs"][0]["arxiv_id"] == "1706.03762"
        assert data["total"] == 1

    def test_list_jobs_invalid_status_filter(
        self, client: TestClient, mock_session: AsyncMock
    ) -> None:
        """Should return 400 for invalid status filter."""
        response = client.get("/api/v1/pipeline/jobs?status=invalid")
        assert response.status_code == 400

    def test_list_jobs_pagination(
        self, client: TestClient, mock_session: AsyncMock
    ) -> None:
        """Should respect page and page_size params."""
        count_result = MagicMock()
        count_result.scalar.return_value = 50
        list_result = MagicMock()
        list_result.all.return_value = []

        mock_session.execute = AsyncMock(
            side_effect=[count_result, list_result]
        )

        response = client.get("/api/v1/pipeline/jobs?page=3&page_size=5")
        assert response.status_code == 200
        data = response.json()
        assert data["page"] == 3
        assert data["page_size"] == 5
        assert data["total"] == 50
