# GitHub Copilot Instructions — ArXiv Knowledge Assistant

## Project
AI-powered research paper assistant: ingest ArXiv papers → process (PDF→Markdown→chunks→embeddings) → hybrid search (BM25+vector) → RAG QA → conversational DeepAgent.

## Tech Stack
- **API**: FastAPI (Python 3.14), versioned routes `/api/v1/`
- **DB**: PostgreSQL 16 (metadata), OpenSearch 2.18 (search + kNN vectors)
- **Pipeline**: Apache Airflow 2.10.5 (paper ingestion orchestration)
- **Agent**: DeepAgent (plan → execute → verify) using LangChain
- **LLM**: Multi-vendor gateway — Azure OpenAI, Anthropic, GitHub Copilot, Ollama
- **Embedding**: text-embedding-3-small (1536d primary), BGE-base-en-v1.5 (fallback)
- **Re-ranker**: BGE-reranker-v2-m3 (self-hosted)
- **PDF**: PyMuPDF4LLM (text→markdown), PyMuPDF (figure extraction)
- **Observability**: LangFuse (self-hosted), RAGAS evaluation
- **UI**: Streamlit
- **Infra**: Docker Compose, uv package manager

## Project Structure
```
src/
├── main.py, config.py           # App factory, Pydantic settings (.env)
├── api/v1/                      # Versioned API routes
│   ├── pipeline.py              # Pipeline trigger/status (Phase 1)
│   ├── papers.py                # Paper CRUD (Phase 1)
│   ├── search.py, qa.py         # Search + RAG (Phase 2)
│   ├── chat.py, sessions.py     # Chat agent (Phase 3)
│   └── admin.py, auth.py        # Auth + admin (Phase 5)
├── db/models.py, session.py     # SQLAlchemy models, DB sessions (lazy init)
├── llm/gateway.py               # Multi-vendor LLM gateway (per-task routing)
├── ingestion/                   # Phase 1: fetcher, extractor, figures, chunker, embedder, indexer
├── retrieval/                   # Phase 2: hybrid search, reranker, RAG chain
├── agent/                       # Phase 3: DeepAgent planner, executor, verifier, tools/
├── auth/                        # Phase 5: JWT, dependencies, service
└── observability/               # Phase 4: LangFuse tracing, RAGAS eval, prompts
dags/arxiv_dag.py                # Airflow DAG
ui/app.py                        # Streamlit (Phase 5)
tests/unit/, integration/, e2e/  # Tests mirror src/ structure
```

## Coding Rules
- Type hints on ALL functions (params + return types)
- `async/await` for ALL I/O (DB, HTTP, LLM calls)
- Pydantic models for ALL request/response schemas
- Config via `get_settings()` from `src/config.py` — never hardcode
- LLM calls via `src/llm/gateway.py` — never call providers directly
- Google-style docstrings on all public functions
- Absolute imports: `from src.config import get_settings`
- Custom exceptions in `src/exceptions.py`
- Structured logging with `logging.getLogger(__name__)`
- Tests use pytest + pytest-asyncio, fixtures for DB/LLM mocks

## API Pattern
- All business routes under `/api/v1/` (health at root for Docker probes)
- Pydantic schemas for request/response validation
- Consistent response: `{"data": ..., "error": null}`
- Streaming via SSE for chat endpoints

## DB Pattern
- SQLAlchemy 2.0 async, models in `src/db/models.py`
- Lazy engine init via `@lru_cache` in `src/db/session.py`
- `get_async_session()` for FastAPI, `get_sync_session()` for Airflow

## Reference Docs (use #file to reference)
- Architecture: `docs/design/architecture.md`
- DB Schema: `docs/design/database-schema.md`
- API Design: `docs/design/api-design.md`
- LLM Gateway: `docs/design/llm-gateway.md`
- Agent Design: `docs/design/agent-design.md`
- Pipeline Design: `docs/design/pipeline-design.md`
- Phase Plans: `docs/phases/phase{0-6}-*.md`
- Conventions: `docs/conventions.md`
- Decisions: `docs/decisions.md`

## Current Phase
**Phase 1: Document Ingestion Pipeline** — see `docs/phases/phase1-ingestion.md`
