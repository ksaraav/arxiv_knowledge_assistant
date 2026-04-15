# 🔬 ArXiv Knowledge Assistant

**Explains research papers with visuals using AI.**

Fetches ArXiv papers, extracts text and figures, uses Vision LLMs to understand diagrams, and generates clear explanations via a chat interface.

## Tech Stack

| Component | Technology |
|---|---|
| API | FastAPI |
| Database | PostgreSQL |
| Search | OpenSearch (BM25 + Vector hybrid) |
| Pipeline | Apache Airflow |
| Agent | DeepAgent (LangChain) |
| LLM | Azure OpenAI / Anthropic / Ollama |
| Observability | LangFuse |
| Evaluation | RAGAS |
| UI | Streamlit |
| Containerization | Docker Compose |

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

### 3. Verify

| Service | URL |
|---|---|
| FastAPI | http://localhost:8000/health |
| FastAPI Docs | http://localhost:8000/docs |
| Airflow UI | http://localhost:8080 (admin/admin) |
| OpenSearch | http://localhost:9200 |
| OpenSearch Dashboards | http://localhost:5601 |
| LangFuse | http://localhost:3000 |
| Ollama | http://localhost:11434 |

## Project Structure

```
arxiv_knowledge_assistant/
├── docker-compose.yml          # Infrastructure services
├── Makefile                    # Common commands
├── pyproject.toml              # Python dependencies
├── .env.example                # Environment template
├── main.py                     # CLI entry point
├── src/
│   ├── main.py                 # FastAPI application
│   ├── config.py               # Settings (Pydantic)
│   ├── api/                    # FastAPI routes
│   │   └── health.py           # Health check endpoint
│   ├── db/                     # Database layer
│   │   ├── models.py           # SQLAlchemy models
│   │   └── session.py          # Session management
│   ├── llm/                    # LLM Gateway
│   │   └── gateway.py          # Multi-vendor abstraction
│   ├── agent/                  # DeepAgent (Phase 3)
│   ├── tools/                  # Agent tools (Phase 3)
│   ├── retrieval/              # RAG pipeline (Phase 2)
│   ├── pipeline/               # Airflow tasks (Phase 1)
│   └── observability/          # LangFuse integration (Phase 4)
├── dags/                       # Airflow DAGs
│   └── arxiv_dag.py            # Paper processing DAG
├── infra/                      # Infrastructure configs
│   └── postgres/init.sql       # DB initialization
├── scripts/                    # Utility scripts
│   └── verify_infra.sh         # Health check script
└── tests/                      # Test suite
```

## Development Phases

- [x] **Phase 0**: Environment & Foundation
- [ ] **Phase 1**: Document Ingestion Pipeline
- [ ] **Phase 2**: Retrieval Pipeline (RAG)
- [ ] **Phase 3**: DeepAgent + Chat Intelligence
- [ ] **Phase 4**: Observability & Evaluation
- [ ] **Phase 5**: UI + User Management
- [ ] **Phase 6**: Production Hardening
