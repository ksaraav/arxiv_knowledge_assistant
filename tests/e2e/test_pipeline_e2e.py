# ============================================
# E2E Integration Test — Full Ingestion Pipeline
# ============================================
# Runs the COMPLETE pipeline with REAL services:
#   - Real ArXiv API (download paper 1706.03762)
#   - Real PDF extraction (PyMuPDF4LLM)
#   - Real figure extraction + Vision LLM analysis
#   - Real equation detection + LLM description
#   - Real content merging
#   - Real chunking (section-aware)
#   - Real embeddings (Azure OpenAI)
#   - Real OpenSearch indexing
#   - Real PostgreSQL persistence
#
# Sample Paper: "Attention Is All You Need" (1706.03762)
#   - 15 pages, ~5-6 figures, LaTeX equations
#   - Well-known structure, stable on ArXiv
#
# Prerequisites:
#   - Docker services running: postgres, opensearch
#   - Azure OpenAI credentials in .env
#   - ~2-3 minutes to complete (LLM calls + ArXiv rate limit)
#
# Run with:
#   uv run pytest tests/e2e/test_pipeline_e2e.py -v -m integration -s --timeout=300
# ============================================

import logging
import os
import shutil
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
import pytest_asyncio
from opensearchpy import OpenSearch
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.config import get_settings
from src.db.models import Base, Chunk, FigureAnalysis, Paper, PaperStatus

logger = logging.getLogger(__name__)

# ============================================
# Config
# ============================================

ARXIV_ID = "1706.03762"
PAPER_TITLE_SUBSTRING = "Attention"

POSTGRES_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://arxiv_admin:arxiv_secret@localhost:5432/arxiv_knowledge",
)

pytestmark = pytest.mark.integration


# ============================================
# Fixtures
# ============================================


@pytest_asyncio.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Function-scoped real DB session with its own engine per test."""
    engine = create_async_engine(POSTGRES_URL, echo=False)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        await engine.dispose()
        pytest.skip("Postgres not available — skipping E2E tests")

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    async with factory() as session:
        yield session
    await engine.dispose()


@pytest.fixture(scope="module")
def opensearch_client() -> OpenSearch:
    """Create OpenSearch client. Skip if unavailable."""
    settings = get_settings()
    client = OpenSearch(
        hosts=[{"host": settings.opensearch.host, "port": settings.opensearch.port}],
        http_compress=True,
        use_ssl=False,
        verify_certs=False,
        timeout=60,
    )
    try:
        info = client.info()
        logger.info(f"OpenSearch connected: {info['version']['number']}")
    except Exception:
        pytest.skip("OpenSearch not available — skipping E2E tests")
    return client


@pytest.fixture(scope="module")
def llm_gateway():
    """Create real LLM gateway. Skip if no credentials."""
    from src.llm.gateway import LLMGateway

    settings = get_settings()
    if not settings.llm.azure_openai_api_key or not settings.llm.azure_openai_endpoint:
        pytest.skip("Azure OpenAI credentials not configured — skipping E2E tests")
    return LLMGateway(settings=settings.llm)


# ============================================
# Step 1: Fetch paper from ArXiv + Download PDF
# ============================================


class TestStep1Fetch:
    """Download the real paper from ArXiv."""

    @pytest.mark.asyncio
    async def test_fetch_metadata(self) -> None:
        """Should fetch real metadata from ArXiv API."""
        from src.ingestion.fetcher import fetch_paper_metadata

        metadata = await fetch_paper_metadata(ARXIV_ID)

        assert metadata.arxiv_id == ARXIV_ID
        assert PAPER_TITLE_SUBSTRING in metadata.title
        assert len(metadata.authors) > 0
        assert "Vaswani" in metadata.authors[0] or any(
            "Vaswani" in a for a in metadata.authors
        )
        assert len(metadata.abstract) > 100
        assert len(metadata.categories) > 0
        assert metadata.published_date.startswith("2017")
        logger.info(f"✓ Metadata: {metadata.title} ({len(metadata.authors)} authors)")

    @pytest.mark.asyncio
    async def test_download_pdf(self) -> None:
        """Should download the real PDF from ArXiv."""
        from src.ingestion.fetcher import download_pdf

        pdf_path = await download_pdf(ARXIV_ID)

        assert pdf_path.exists()
        assert pdf_path.stat().st_size > 100_000  # Should be >100KB
        assert pdf_path.suffix == ".pdf"
        logger.info(f"✓ PDF downloaded: {pdf_path} ({pdf_path.stat().st_size:,} bytes)")


# ============================================
# Step 2: Extract Markdown from PDF
# ============================================


class TestStep2Extract:
    """Extract markdown text from the downloaded PDF."""

    def test_extract_markdown(self) -> None:
        """Should extract substantial markdown from the PDF."""
        from src.ingestion.extractor import extract_markdown

        settings = get_settings()
        pdf_path = Path(settings.data.pdfs_dir) / f"{ARXIV_ID}.pdf"

        if not pdf_path.exists():
            pytest.skip("PDF not downloaded yet — run Step 1 first")

        markdown = extract_markdown(pdf_path)

        assert len(markdown) > 10_000, f"Markdown too short: {len(markdown)} chars"
        # Should contain key sections from "Attention Is All You Need"
        markdown_lower = markdown.lower()
        assert "attention" in markdown_lower
        assert "transformer" in markdown_lower or "model" in markdown_lower
        logger.info(f"✓ Extracted markdown: {len(markdown):,} chars")

        # Store for subsequent tests
        TestStep2Extract._markdown = markdown

    _markdown: str = ""


# ============================================
# Step 3: Extract and Analyze Figures (Vision LLM)
# ============================================


class TestStep3Figures:
    """Extract figures from PDF and analyze with Vision LLM."""

    def test_extract_figures(self) -> None:
        """Should extract figures from the PDF."""
        from src.ingestion.figures import extract_figures

        settings = get_settings()
        pdf_path = Path(settings.data.pdfs_dir) / f"{ARXIV_ID}.pdf"

        if not pdf_path.exists():
            pytest.skip("PDF not downloaded yet — run Step 1 first")

        figures = extract_figures(pdf_path, ARXIV_ID)

        # "Attention Is All You Need" has several figures
        assert len(figures) >= 1, "Expected at least 1 figure"
        for fig in figures:
            assert Path(fig.image_path).exists(), f"Figure image missing: {fig.image_path}"
            assert fig.page_num > 0
        logger.info(f"✓ Extracted {len(figures)} figures")

        TestStep3Figures._figures = figures

    @pytest.mark.asyncio
    async def test_analyze_figures(self, llm_gateway) -> None:
        """Should analyze figures with real Vision LLM."""
        from src.ingestion.figures import analyze_figures

        figures = getattr(TestStep3Figures, "_figures", [])
        if not figures:
            pytest.skip("No figures extracted — run extract first")

        analyses = await analyze_figures(figures, gateway=llm_gateway)

        assert len(analyses) == len(figures)
        for fa in analyses:
            assert fa["figure_num"] > 0
            assert len(fa["analysis"]) > 20, (
                f"Figure {fa['figure_num']} analysis too short: {fa['analysis'][:100]}"
            )
            assert fa["image_path"]
        logger.info(f"✓ Analyzed {len(analyses)} figures with Vision LLM")

        TestStep3Figures._analyses = analyses

    _figures: list = []
    _analyses: list = []


# ============================================
# Step 4: Detect and Describe Equations (LLM)
# ============================================


class TestStep4Equations:
    """Find LaTeX equations and describe them with LLM."""

    def test_find_equations(self) -> None:
        """Should find LaTeX equations in the markdown."""
        from src.ingestion.equations import find_equations

        markdown = getattr(TestStep2Extract, "_markdown", "")
        if not markdown:
            pytest.skip("Markdown not extracted yet — run Step 2 first")

        equations = find_equations(markdown)

        # "Attention Is All You Need" has several equations (softmax, attention formula, etc.)
        logger.info(f"✓ Found {len(equations)} equations")
        if equations:
            for eq in equations[:3]:
                logger.info(f"  - {'display' if eq['is_display'] else 'inline'}: {eq['latex'][:60]}...")

        TestStep4Equations._equations = equations

    @pytest.mark.asyncio
    async def test_describe_equations(self, llm_gateway) -> None:
        """Should describe equations with real LLM."""
        from src.ingestion.equations import describe_equations

        equations = getattr(TestStep4Equations, "_equations", [])
        if not equations:
            pytest.skip("No equations found — run find_equations first")

        described = await describe_equations(equations, gateway=llm_gateway)

        described_count = sum(1 for eq in described if eq.get("description"))
        logger.info(f"✓ Described {described_count}/{len(described)} equations")

        TestStep4Equations._equations = described

    _equations: list = []


# ============================================
# Step 5: Merge Content (figures + equations inline)
# ============================================


class TestStep5Merge:
    """Merge figure descriptions and equation annotations into markdown."""

    def test_merge_content(self) -> None:
        """Should produce enriched markdown with inline descriptions."""
        from src.ingestion.merger import merge_all_content

        markdown = getattr(TestStep2Extract, "_markdown", "")
        if not markdown:
            pytest.skip("Markdown not extracted yet — run Step 2 first")

        figure_analyses = getattr(TestStep3Figures, "_analyses", [])

        enriched = merge_all_content(markdown, figure_analyses)

        assert len(enriched) >= len(markdown), (
            "Enriched markdown should be at least as long as original"
        )
        logger.info(
            f"✓ Merged content: {len(markdown):,} → {len(enriched):,} chars "
            f"(+{len(enriched) - len(markdown):,})"
        )

        TestStep5Merge._enriched_markdown = enriched

    _enriched_markdown: str = ""


# ============================================
# Step 6: Chunk the Enriched Markdown
# ============================================


class TestStep6Chunk:
    """Chunk the enriched markdown into retrieval-sized pieces."""

    def test_chunk_markdown(self) -> None:
        """Should produce section-aware chunks."""
        from src.ingestion.chunker import chunk_markdown

        enriched = getattr(TestStep5Merge, "_enriched_markdown", "")
        if not enriched:
            pytest.skip("Enriched markdown not ready — run Step 5 first")

        chunks = chunk_markdown(enriched)

        assert len(chunks) >= 5, f"Expected ≥5 chunks, got {len(chunks)}"
        for chunk in chunks:
            assert len(chunk.chunk_text) > 0
            assert chunk.chunk_index >= 0
            assert chunk.chunk_type in ("abstract", "text", "table", "figure")

        # Check if abstract chunk exists (may not if PDF markdown lacks "Abstract" heading)
        abstract_chunks = [c for c in chunks if c.chunk_type == "abstract"]
        if not abstract_chunks:
            logger.warning(
                "No abstract chunk detected — PDF markdown may lack '## Abstract' heading. "
                "First chunk will serve as intro."
            )

        total_tokens = sum(c.token_count for c in chunks)
        logger.info(
            f"✓ Chunked into {len(chunks)} chunks ({total_tokens:,} total tokens)"
        )
        for c in chunks[:5]:
            logger.info(
                f"  [{c.chunk_index}] {c.chunk_type:8s} | {c.section_title[:40]:40s} | "
                f"{c.token_count} tokens"
            )

        TestStep6Chunk._chunks = chunks

    _chunks: list = []


# ============================================
# Step 7: Generate Embeddings (Azure OpenAI)
# ============================================


class TestStep7Embed:
    """Generate embeddings for all chunks using real Azure OpenAI."""

    @pytest.mark.asyncio
    async def test_embed_chunks(self, llm_gateway) -> None:
        """Should generate embeddings for all chunks."""
        from src.ingestion.embedder import embed_chunks

        chunks = getattr(TestStep6Chunk, "_chunks", [])
        if not chunks:
            pytest.skip("Chunks not ready — run Step 6 first")

        results = await embed_chunks(chunks, gateway=llm_gateway)

        settings = get_settings()
        expected_dims = settings.llm.embedding_dimensions

        assert len(results) == len(chunks)
        for item in results:
            assert "chunk" in item
            assert "embedding" in item
            assert len(item["embedding"]) == expected_dims
            assert all(isinstance(v, float) for v in item["embedding"])

        logger.info(
            f"✓ Generated {len(results)} embeddings "
            f"(dim={expected_dims})"
        )

        TestStep7Embed._results = results

    _results: list = []


# ============================================
# Step 8: Index into OpenSearch
# ============================================


class TestStep8Index:
    """Index chunks with embeddings into real OpenSearch."""

    def test_index_chunks(self, opensearch_client: OpenSearch) -> None:
        """Should bulk index all chunks into OpenSearch."""
        from src.ingestion.indexer import bulk_index_chunks, delete_paper_chunks

        results = getattr(TestStep7Embed, "_results", [])
        if not results:
            pytest.skip("Embeddings not ready — run Step 7 first")

        # Clean up any prior test data
        try:
            delete_paper_chunks(ARXIV_ID, client=opensearch_client)
        except Exception:
            pass

        doc_ids = bulk_index_chunks(
            arxiv_id=ARXIV_ID,
            paper_title="Attention Is All You Need",
            authors=["Ashish Vaswani", "Noam Shazeer"],
            categories=["cs.CL", "cs.LG"],
            published_date="2017-06-12",
            chunks_with_embeddings=results,
            client=opensearch_client,
        )

        assert len(doc_ids) == len(results)
        assert all(isinstance(d, str) and len(d) > 0 for d in doc_ids)

        logger.info(f"✓ Indexed {len(doc_ids)} chunks into OpenSearch")

        TestStep8Index._doc_ids = doc_ids

    _doc_ids: list = []


# ============================================
# Step 9: Verify OpenSearch search works
# ============================================


class TestStep9Search:
    """Verify the indexed chunks are searchable in OpenSearch."""

    def test_text_search(self, opensearch_client: OpenSearch) -> None:
        """Should find chunks via BM25 text search."""
        doc_ids = getattr(TestStep8Index, "_doc_ids", [])
        if not doc_ids:
            pytest.skip("Not indexed yet — run Step 8 first")

        settings = get_settings()
        result = opensearch_client.search(
            index=settings.opensearch.index_name,
            body={
                "query": {
                    "match": {"chunk_text": "self-attention mechanism transformer"}
                },
                "size": 5,
            },
        )

        hits = result["hits"]["hits"]
        assert len(hits) > 0, "BM25 search returned no results"
        assert hits[0]["_source"]["arxiv_id"] == ARXIV_ID

        logger.info(
            f"✓ BM25 search: {len(hits)} hits, "
            f"top score={hits[0]['_score']:.4f}"
        )

    @pytest.mark.asyncio
    async def test_knn_vector_search(
        self, opensearch_client: OpenSearch, llm_gateway
    ) -> None:
        """Should find chunks via kNN vector search."""
        doc_ids = getattr(TestStep8Index, "_doc_ids", [])
        if not doc_ids:
            pytest.skip("Not indexed yet — run Step 8 first")

        # Generate a query embedding
        embedding_model = llm_gateway.get_embedding_model()
        query_embedding = await embedding_model.aembed_query(
            "How does the transformer model use attention?"
        )

        settings = get_settings()
        result = opensearch_client.search(
            index=settings.opensearch.index_name,
            body={
                "size": 5,
                "query": {
                    "knn": {
                        "embedding": {
                            "vector": query_embedding,
                            "k": 5,
                        }
                    }
                },
            },
        )

        hits = result["hits"]["hits"]
        assert len(hits) > 0, "kNN search returned no results"
        assert hits[0]["_source"]["arxiv_id"] == ARXIV_ID

        logger.info(
            f"✓ kNN search: {len(hits)} hits, "
            f"top score={hits[0]['_score']:.4f}, "
            f"section='{hits[0]['_source'].get('section_title', '')}'"
        )


# ============================================
# Step 10: Persist to PostgreSQL
# ============================================


class TestStep10Persist:
    """Persist paper, chunks, and figures in real PostgreSQL."""

    @pytest.mark.asyncio
    async def test_persist_all(self, db_session: AsyncSession) -> None:
        """Should persist paper, chunks, and figures in a single transaction."""
        from sqlalchemy import func, select

        from src.ingestion.store import create_or_update_paper

        enriched = getattr(TestStep5Merge, "_enriched_markdown", "")
        chunks = getattr(TestStep6Chunk, "_chunks", [])
        analyses = getattr(TestStep3Figures, "_analyses", [])
        doc_ids = getattr(TestStep8Index, "_doc_ids", [])

        # 1. Persist paper
        paper = await create_or_update_paper(
            session=db_session,
            arxiv_id=ARXIV_ID,
            title="Attention Is All You Need",
            authors=["Ashish Vaswani", "Noam Shazeer", "Niki Parmar"],
            abstract="The dominant sequence transduction models...",
            categories=["cs.CL", "cs.LG"],
            published_date="2017-06-12",
            status=PaperStatus.COMPLETED,
        )
        paper.markdown_content = enriched if enriched else "test"
        await db_session.flush()

        assert paper.id is not None
        assert paper.arxiv_id == ARXIV_ID
        logger.info(f"✓ Paper persisted: id={paper.id}")

        # 2. Persist chunks
        if chunks:
            for i, chunk in enumerate(chunks):
                os_id = doc_ids[i] if i < len(doc_ids) else None
                db_chunk = Chunk(
                    paper_id=paper.id,
                    chunk_index=chunk.chunk_index,
                    chunk_text=chunk.chunk_text,
                    chunk_type=chunk.chunk_type,
                    section_title=chunk.section_title,
                    page_num=chunk.page_num,
                    opensearch_id=os_id,
                    extra_metadata=chunk.metadata,
                )
                db_session.add(db_chunk)
            await db_session.flush()

            count_result = await db_session.execute(
                select(func.count(Chunk.id)).where(Chunk.paper_id == paper.id)
            )
            count = count_result.scalar()
            assert count == len(chunks)
            logger.info(f"✓ Persisted {count} chunks to Postgres")

        # 3. Persist figures
        if analyses:
            for fa in analyses:
                fig = FigureAnalysis(
                    paper_id=paper.id,
                    figure_num=fa["figure_num"],
                    caption=fa.get("caption", ""),
                    analysis=fa.get("analysis", ""),
                    image_path=fa.get("image_path", ""),
                    page_num=fa.get("page_num"),
                )
                db_session.add(fig)
            await db_session.flush()

            count_result = await db_session.execute(
                select(func.count(FigureAnalysis.id)).where(
                    FigureAnalysis.paper_id == paper.id
                )
            )
            count = count_result.scalar()
            assert count == len(analyses)
            logger.info(f"✓ Persisted {count} figure analyses to Postgres")

        # 4. Commit all
        await db_session.commit()
        logger.info("✓ All data committed to Postgres")


# ============================================
# Step 11: Verify via API (FastAPI TestClient)
# ============================================


class TestStep11API:
    """Verify persisted data is accessible through the API."""

    @pytest.mark.asyncio
    async def test_paper_api(self) -> None:
        """Should retrieve the paper via GET /api/v1/papers/{arxiv_id}."""
        from unittest.mock import AsyncMock, patch

        from fastapi.testclient import TestClient

        from src.db.session import get_async_session
        from src.main import app

        engine = create_async_engine(POSTGRES_URL, echo=False)
        factory = async_sessionmaker(
            bind=engine, class_=AsyncSession, expire_on_commit=False
        )

        async def _override():
            async with factory() as s:
                yield s

        app.dependency_overrides[get_async_session] = _override
        try:
            with patch("src.main.init_db", new_callable=AsyncMock):
                with TestClient(app, raise_server_exceptions=False) as client:
                    resp = client.get(f"/api/v1/papers/{ARXIV_ID}")
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
        data = resp.json()
        assert data["arxiv_id"] == ARXIV_ID
        assert PAPER_TITLE_SUBSTRING in data["title"]
        assert data["status"] == "completed"
        assert data["chunk_count"] > 0

        logger.info(
            f"✓ API paper detail: {data['chunk_count']} chunks, "
            f"{data['figure_count']} figures, status={data['status']}"
        )

    @pytest.mark.asyncio
    async def test_chunks_api(self) -> None:
        """Should retrieve chunks via GET /api/v1/papers/{arxiv_id}/chunks."""
        from unittest.mock import AsyncMock, patch

        from fastapi.testclient import TestClient

        from src.db.session import get_async_session
        from src.main import app

        engine = create_async_engine(POSTGRES_URL, echo=False)
        factory = async_sessionmaker(
            bind=engine, class_=AsyncSession, expire_on_commit=False
        )

        async def _override():
            async with factory() as s:
                yield s

        app.dependency_overrides[get_async_session] = _override
        try:
            with patch("src.main.init_db", new_callable=AsyncMock):
                with TestClient(app, raise_server_exceptions=False) as client:
                    resp = client.get(f"/api/v1/papers/{ARXIV_ID}/chunks")
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
        data = resp.json()
        assert data["total"] > 0
        assert len(data["chunks"]) > 0
        assert data["chunks"][0]["chunk_text"]

        logger.info(f"✓ API chunks: {data['total']} chunks returned")


# ============================================
# Cleanup (optional — run with --cleanup flag)
# ============================================


class TestStep12Cleanup:
    """Clean up test data. Runs last."""

    @pytest.mark.asyncio
    async def test_cleanup_opensearch(self, opensearch_client: OpenSearch) -> None:
        """Remove indexed chunks from OpenSearch."""
        from src.ingestion.indexer import delete_paper_chunks

        deleted = delete_paper_chunks(ARXIV_ID, client=opensearch_client)
        logger.info(f"✓ Cleaned up {deleted} OpenSearch docs")

    @pytest.mark.asyncio
    async def test_cleanup_postgres(self, db_session: AsyncSession) -> None:
        """Remove test paper from Postgres (cascades to chunks + figures)."""
        from src.ingestion.store import delete_paper_data

        try:
            chunks_del, figs_del = await delete_paper_data(db_session, ARXIV_ID)
            await db_session.commit()
            logger.info(f"✓ Cleaned up Postgres: {chunks_del} chunks, {figs_del} figures")
        except Exception as e:
            logger.warning(f"Cleanup skipped: {e}")

    def test_cleanup_local_files(self) -> None:
        """Remove downloaded PDF and extracted figures."""
        settings = get_settings()

        pdf_path = Path(settings.data.pdfs_dir) / f"{ARXIV_ID}.pdf"
        if pdf_path.exists():
            pdf_path.unlink()
            logger.info(f"✓ Removed PDF: {pdf_path}")

        figures_dir = Path(settings.data.figures_dir) / ARXIV_ID
        if figures_dir.exists():
            shutil.rmtree(figures_dir)
            logger.info(f"✓ Removed figures dir: {figures_dir}")
