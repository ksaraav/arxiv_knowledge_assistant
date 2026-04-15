# System Architecture — ArXiv Knowledge Assistant

## High-Level Architecture

```
┌──────────────┐     ┌──────────────┐     ┌─────────────────┐
│  Streamlit   │────▶│   FastAPI    │────▶│   DeepAgent     │
│  (UI)        │◀────│   /api/v1/   │◀────│   (LangChain)   │
└──────────────┘     └──────┬───────┘     └────────┬────────┘
                            │                       │
                    ┌───────┴───────┐       ┌──────┴──────┐
                    │               │       │             │
              ┌─────▼─────┐  ┌─────▼─────┐ │  ┌──────────▼──────────┐
              │ PostgreSQL │  │ OpenSearch │ │  │    LLM Gateway      │
              │ (metadata) │  │ (search)  │ │  │ Azure|Anthropic|    │
              └────────────┘  └───────────┘ │  │ GH Copilot|Ollama   │
                                            │  └─────────────────────┘
                                     ┌──────▼──────┐
                                     │   Airflow   │
                                     │  (pipeline) │
                                     └──────┬──────┘
                                            │
                              ┌─────────────┼─────────────┐
                              │             │             │
                        ┌─────▼───┐   ┌────▼────┐  ┌────▼─────┐
                        │ ArXiv   │   │ PyMuPDF │  │ Vision   │
                        │ API     │   │ (PDF)   │  │ LLM      │
                        └─────────┘   └─────────┘  └──────────┘
```

## Data Flows

### 1. Paper Ingestion (Airflow Pipeline)
```
ArXiv API → Download PDF → Extract Text (PyMuPDF4LLM)
  → Extract Figures (PyMuPDF) → Analyze Figures (Vision LLM)
  → Convert Equations (LLM) → Merge Inline
  → Section-Aware Chunking → Generate Embeddings
  → Index in OpenSearch + Store in PostgreSQL
```

### 2. User Query (RAG Pipeline)
```
User Query → Query Rewriting (LLM)
  → Hybrid Search (BM25 + kNN Vector) → RRF Fusion
  → Re-ranking (BGE-reranker-v2-m3) → Top-K Chunks
  → RAG Generation (LLM) → Grounded Answer with Citations
```

### 3. Agent Flow (DeepAgent)
```
User Message → Intent Classification
  → Planner (what tools to use, what order?)
  → Executor (run tools: search, fetch, qa, trigger pipeline)
  → Verifier (is answer grounded in sources?)
  → Response to User (with citations + sources)
```

### 4. Unindexed Paper Flow (Agent-Driven)
```
User asks about unknown paper
  → Agent checks PostgreSQL (not found)
  → Agent searches ArXiv API (found match)
  → Agent triggers Airflow pipeline
  → Agent polls job status via PostgreSQL
  → Agent provides interim answer from LLM knowledge
  → Pipeline completes → Agent runs RAG QA on new paper
  → Final grounded answer with citations
```

## Service Ports
| Service | Port | URL |
|---------|------|-----|
| FastAPI | 8000 | http://localhost:8000 |
| PostgreSQL | 5432 | postgresql://localhost:5432 |
| OpenSearch | 9200 | http://localhost:9200 |
| OpenSearch Dashboards | 5601 | http://localhost:5601 |
| Airflow | 8080 | http://localhost:8080 |
| LangFuse | 3000 | http://localhost:3000 |
| Ollama | 11434 | http://localhost:11434 |
| Streamlit | 8501 | http://localhost:8501 |

## Infrastructure
All services run via Docker Compose. See `docker-compose.yml`.

PostgreSQL hosts 3 databases:
- `arxiv_knowledge` — Application metadata
- `airflow` — Airflow backend
- `langfuse` — LangFuse backend

Created via `infra/postgres/init.sql`.

## Related Docs
- Database Schema: `docs/design/database-schema.md`
- API Endpoints: `docs/design/api-design.md`
- LLM Gateway: `docs/design/llm-gateway.md`
- Agent Design: `docs/design/agent-design.md`
- Pipeline Design: `docs/design/pipeline-design.md`
