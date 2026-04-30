# 🔬 ArXiv Knowledge Assistant

**AI-powered research paper assistant** — ingest ArXiv papers, process them (PDF → Markdown → chunks → embeddings), perform hybrid search (BM25 + vector), answer questions via RAG, and evaluate quality with RAGAS metrics.

## Tech Stack

| Component | Technology |
|---|---|
| API | FastAPI (Python 3.14), versioned routes `/api/v1/` |
| Database | PostgreSQL 16 (metadata + Airflow + LangFuse) |
| Search | OpenSearch 2.18 (BM25 + kNN vector hybrid search) |
| Pipeline | Apache Airflow 2.10.5 (orchestration) |
| Agent | DeepAgent (plan → execute → verify) using LangChain |
| LLM | Multi-vendor gateway — Azure OpenAI, Anthropic, GitHub Copilot, Ollama |
| Embeddings | text-embedding-3-small (1536d), BGE-base-en-v1.5 (fallback) |
| Re-ranker | BGE-reranker-v2-m3 (self-hosted, cross-encoder) |
| PDF Processing | PyMuPDF4LLM (text→markdown), PyMuPDF (figure extraction) |
| Observability | LangFuse v4 (self-hosted, OTel-based tracing) |
| Evaluation | RAGAS metrics (correctness, faithfulness, relevancy, context precision) |
| UI | Streamlit |
| Infra | Docker Compose, uv package manager |

## Architecture

```
┌─────────────┐     ┌──────────────┐     ┌──────────────────┐
│  Streamlit  │────▶│  FastAPI     │────▶│  LLM Gateway     │
│  UI         │     │  /api/v1/    │     │  (multi-vendor)  │
└─────────────┘     └──────┬───────┘     └──────────────────┘
                           │
              ┌────────────┼────────────┐
              ▼            ▼            ▼
     ┌──────────────┐ ┌─────────┐ ┌──────────┐
     │  PostgreSQL  │ │OpenSearch│ │ LangFuse │
     │  (metadata)  │ │(hybrid  │ │(traces + │
     │              │ │ search) │ │ evals)   │
     └──────────────┘ └─────────┘ └──────────┘
              ▲
              │
     ┌────────────────┐
     │ Apache Airflow │
     │ (4 DAGs)       │
     └────────────────┘
```

## Quick Start

### 1. Prerequisites

- Docker & Docker Compose
- Python 3.12+
- [uv](https://docs.astral.sh/uv/) (Python package manager)

### 2. Setup

```bash
# Clone and navigate
cd arxiv_knowledge_assistant

# Copy environment config
cp .env.example .env
# Edit .env with your API keys (Azure OpenAI, Anthropic, etc.)

# Install Python dependencies
make install

# Start infrastructure
make infra-up

# Verify all services
make infra-verify

# Pull Ollama models (optional, for local LLM)
make ollama-pull

# Start API server
make api-dev
```

### 3. Verify Services

| Service | URL |
|---|---|
| FastAPI | http://localhost:8000/health |
| FastAPI Docs | http://localhost:8000/docs |
| Airflow UI | http://localhost:8080 (admin/admin) |
| OpenSearch | http://localhost:9200 |
| OpenSearch Dashboards | http://localhost:5601 |
| LangFuse | http://localhost:3000 |
| Ollama | http://localhost:11434 |
| pgAdmin | http://localhost:5050 |

## API Endpoints

### Health
| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Health check (Docker probes) |

### Pipeline (Phase 1)
| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/pipeline/trigger` | Trigger paper ingestion |
| GET | `/api/v1/pipeline/status/{dag_run_id}` | Poll pipeline status |

### Papers (Phase 1)
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/papers` | List ingested papers |
| GET | `/api/v1/papers/{arxiv_id}` | Get paper details + chunks |

### Search & QA (Phase 2)
| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/search` | Hybrid search (BM25 + vector) |
| POST | `/api/v1/qa` | RAG question answering |

### Evaluation (Phase 4)
| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/eval/datasets` | Create evaluation dataset |
| GET | `/api/v1/eval/datasets` | List all datasets |
| GET | `/api/v1/eval/datasets/{arxiv_id}` | Get dataset + items |
| DELETE | `/api/v1/eval/datasets/{arxiv_id}` | Delete dataset |
| POST | `/api/v1/eval/datasets/{arxiv_id}/items` | Add Q&A items |
| POST | `/api/v1/eval/datasets/generate` | Trigger async Q&A generation (→ Airflow DAG, 202) |
| GET | `/api/v1/eval/datasets/generate/{dag_run_id}/status` | Poll generation status |
| POST | `/api/v1/eval/run` | Trigger async evaluation run (→ Airflow DAG, 202) |
| GET | `/api/v1/eval/run/{dag_run_id}/status` | Poll evaluation status + results |

## Airflow DAGs

| DAG ID | Trigger | Tasks | Purpose |
|--------|---------|-------|---------|
| `arxiv_paper_processor` | On-demand via API | 8 tasks | Paper ingestion: fetch → extract → figures → equations → merge → chunk → embed → index |
| `generate_eval_dataset` | On-demand via API | 5 tasks | LLM generates Q&A pairs: validate → retrieve chunks → generate → create dataset → add items |
| `run_eval` | On-demand via API | 5 tasks | RAGAS evaluation: validate → fetch items → evaluate (search+RAG+score) → aggregate → log to LangFuse |
| `eval_rag_quality` | Scheduled (daily 02:00 UTC) | 3 tasks | Thin orchestrator: discover datasets → trigger N `run_eval` runs → report |

**DAG architecture** — `eval_rag_quality` delegates to `run_eval`, ensuring a single evaluation codepath:

```
eval_rag_quality (scheduler)          run_eval (worker)
┌──────────────────────┐              ┌─────────────────────┐
│ discover_datasets    │──triggers──▶ │ validate_inputs     │
│ trigger_eval_runs    │  (N runs)   │ fetch_dataset_items │
│ report_results       │              │ run_evaluations     │
└──────────────────────┘              │ aggregate_results   │
                                      │ log_to_langfuse     │
                                      └─────────────────────┘
```

## Project Structure

```
arxiv_knowledge_assistant/
├── docker-compose.yml              # Infrastructure (Postgres, OpenSearch, Airflow, LangFuse, Ollama)
├── Makefile                        # Common commands
├── pyproject.toml                  # Python dependencies (uv)
├── requirements-airflow.txt        # Airflow-specific dependencies
├── main.py                         # CLI entry point
├── src/
│   ├── main.py                     # FastAPI app factory (lifespan)
│   ├── config.py                   # Pydantic settings (.env)
│   ├── exceptions.py               # Custom exceptions
│   ├── api/
│   │   ├── health.py               # Health check endpoint
│   │   └── v1/                     # Versioned API routes
│   │       ├── pipeline.py         # Pipeline trigger/status
│   │       ├── papers.py           # Paper CRUD
│   │       ├── search.py           # Hybrid search
│   │       ├── qa.py               # RAG question answering
│   │       ├── eval.py             # Evaluation & dataset management
│   │       └── schemas/            # Pydantic request/response models
│   ├── db/
│   │   ├── models.py               # SQLAlchemy models (Paper, Chunk)
│   │   └── session.py              # Async + sync session management
│   ├── llm/
│   │   └── gateway.py              # Multi-vendor LLM gateway (per-task routing)
│   ├── ingestion/                  # Phase 1: Document processing
│   │   ├── fetcher.py              # ArXiv PDF download
│   │   ├── extractor.py            # PDF → Markdown (PyMuPDF4LLM)
│   │   ├── figures.py              # Figure extraction (PyMuPDF)
│   │   ├── equations.py            # Equation processing
│   │   ├── merger.py               # Content merging
│   │   ├── chunker.py              # Semantic chunking
│   │   ├── embedder.py             # Vector embedding
│   │   ├── indexer.py              # OpenSearch indexing
│   │   └── store.py                # DB persistence (Paper/Chunk CRUD)
│   ├── retrieval/                  # Phase 2: Search & RAG
│   │   ├── search.py               # Hybrid search (BM25 + kNN)
│   │   ├── reranker.py             # BGE cross-encoder reranking
│   │   ├── rag.py                  # RAG answer generation
│   │   └── query.py                # Query processing
│   ├── observability/              # Phase 4: Tracing & Evaluation
│   │   ├── langfuse_client.py      # LangFuse singleton client
│   │   ├── dataset_manager.py      # LangFuse dataset CRUD
│   │   ├── dataset_generator.py    # LLM-based Q&A pair generation
│   │   ├── evaluator.py            # RAGAS evaluation engine
│   │   └── metrics.py              # RAGAS metrics + thresholds
│   ├── agent/                      # Phase 3: DeepAgent (planned)
│   ├── tools/                      # Phase 3: Agent tools (planned)
│   └── pipeline/                   # Pipeline utilities
├── dags/                           # Airflow DAGs
│   ├── arxiv_dag.py                # Paper processing pipeline
│   ├── generate_dataset_dag.py     # Q&A dataset generation
│   ├── run_eval_dag.py             # RAGAS evaluation runner
│   └── eval_dag.py                 # Scheduled evaluation orchestrator
├── infra/
│   ├── airflow/Dockerfile          # Custom Airflow image
│   └── postgres/init.sql           # DB initialization (3 databases)
├── scripts/
│   └── verify_infra.sh             # Infrastructure health check
├── docs/
│   ├── conventions.md              # Coding conventions
│   ├── decisions.md                # Architecture decisions
│   ├── design/                     # Design documents
│   │   ├── architecture.md
│   │   ├── api-design.md
│   │   ├── database-schema.md
│   │   ├── llm-gateway.md
│   │   ├── pipeline-design.md
│   │   └── agent-design.md
│   └── phases/                     # Phase implementation plans
│       ├── phase0-environment.md
│       ├── phase1-ingestion.md
│       ├── phase2-retrieval.md
│       ├── phase3-agent.md
│       ├── phase4-observability.md
│       ├── phase5-ui.md
│       └── phase6-hardening.md
└── tests/
    ├── conftest.py                 # Shared fixtures
    ├── unit/                       # Unit tests (mirrors src/)
    │   ├── api/                    # API route tests
    │   └── observability/          # Observability module tests
    ├── integration/                # Integration tests
    └── e2e/                        # End-to-end tests
```

## Key Design Decisions

- **Async-first API, sync DAGs**: FastAPI uses `async/await` for all I/O. Airflow DAGs use sync DB sessions (`get_sync_session()`) because Airflow 2.10.5 pins SQLAlchemy 1.4 which lacks `async_sessionmaker`.
- **Single evaluation codepath**: The `run_eval` DAG is the only place evaluation runs. The scheduled `eval_rag_quality` DAG is a thin orchestrator that triggers `run_eval` per dataset — no duplicated logic.
- **LLM Gateway**: All LLM calls go through `src/llm/gateway.py` with per-task routing (embedding, RAG, evaluation, etc.). Never call providers directly.
- **LangFuse v4 OTel API**: Uses `start_as_current_observation()` context managers for hierarchical tracing, `score_trace()` for metrics. OTel OTLP exporter disabled (no collector needed).
- **Async long-running operations**: Dataset generation and evaluation runs are triggered as Airflow DAGs (202 Accepted) with status polling endpoints — no HTTP timeout risk.

## Development Phases

- [x] **Phase 0**: Environment & Foundation
- [x] **Phase 1**: Document Ingestion Pipeline
- [x] **Phase 2**: Retrieval Pipeline (RAG)
- [ ] **Phase 3**: DeepAgent + Chat Intelligence
- [x] **Phase 4**: Observability & Evaluation
- [ ] **Phase 5**: UI + User Management
- [ ] **Phase 6**: Production Hardening

## Running Tests

```bash
# All tests
uv run pytest

# Unit tests only
uv run pytest tests/unit/ -q

# Observability tests
uv run pytest tests/unit/observability/ -q

# API tests
uv run pytest tests/unit/api/ -q

# With coverage
uv run pytest --cov=src --cov-report=term-missing
```

## Documentation

- [Architecture](docs/design/architecture.md)
- [API Design](docs/design/api-design.md)
- [Database Schema](docs/design/database-schema.md)
- [LLM Gateway](docs/design/llm-gateway.md)
- [Pipeline Design](docs/design/pipeline-design.md)
- [Agent Design](docs/design/agent-design.md)
- [Conventions](docs/conventions.md)
- [Decisions](docs/decisions.md)
