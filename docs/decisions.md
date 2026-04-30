# Technical Decisions Log

All architecture and technology decisions for the ArXiv Knowledge Assistant.

## Decisions

| # | Area | Decision | Choice | Alternatives Considered | Reason |
|---|------|----------|--------|------------------------|--------|
| 1 | API | Framework | FastAPI | Flask, Django | Async native, auto OpenAPI docs, Pydantic integration |
| 2 | DB | Metadata Store | PostgreSQL 16 | SQLite, MySQL | Reliable, JSONB support, shared with LangFuse/Airflow |
| 3 | Search | Search Engine | OpenSearch 2.18 | Elasticsearch, Pinecone, Weaviate | BM25 + kNN hybrid, open-source, self-hosted, no cost |
| 4 | Pipeline | Orchestration | Apache Airflow 2.10 | Celery, Prefect, custom | DAG-based, retry/backfill, monitoring UI, industry standard |
| 5 | Agent | Pattern | DeepAgent (Plan/Execute/Verify) | ReAct, simple chain | Structured reasoning, tool orchestration, verification step |
| 6 | Agent | Framework | LangChain | LlamaIndex, custom | Rich tool ecosystem, memory abstractions, LangFuse callbacks |
| 7 | LLM | Provider Strategy | Multi-vendor gateway | Single vendor | Fallback chain, cost optimization, no vendor lock-in |
| 8 | LLM | Per-Task Models | Separate config per task | One model for all | Different cost/quality tradeoffs: vision needs GPT-4o, QA can use mini |
| 9 | Embedding | Primary Model | text-embedding-3-small (1536d) | ada-002, BGE-large | Good quality, cheap ($0.02/1M tokens), widely used |
| 10 | Embedding | Fallback Model | BGE-base-en-v1.5 (768d) | None | Free, self-hosted via Ollama, no API dependency |
| 11 | Retrieval | Re-ranker | BGE-reranker-v2-m3 | Cohere Rerank, no reranker | Free, multilingual, cross-encoder quality boost |
| 12 | Retrieval | Fusion | RRF (BM25=0.4, Vector=0.6) | Linear combination | Robust, parameter-free ranking, well-studied |
| 13 | PDF | Text Extraction | PyMuPDF4LLM | Firecrawl, Docling, pdfplumber | Best Markdown output, preserves structure, free, local |
| 14 | PDF | Figure Extraction | PyMuPDF | pdf2image, custom OCR | Native image extraction, fast, no dependencies |
| 15 | PDF | Figure Analysis | Vision LLM (per-figure) | OCR, full-page screenshot | Cost-effective (only figures, not full pages), better quality |
| 16 | PDF | Equation Handling | Keep LaTeX + add text description | Strip LaTeX, only text | Best for both search (text) and LLM reasoning (LaTeX) |
| 17 | PDF | Table Handling | Markdown format | HTML, CSV, custom parser | LLMs understand Markdown tables, preserves in-context |
| 18 | PDF | Reference Sections | Skip (don't chunk) | Parse as structured data | Avoids search noise, can add as feature later |
| 19 | Chunking | Abstract | Separate chunk (type=abstract) | Include in body text | Self-contained, different search intent |
| 20 | Chunking | Figures | Inline with surrounding text | Separate figure chunks | Preserves context for retrieval |
| 21 | Chunking | Strategy | Section-aware, 500-1000 tokens | Fixed-size, semantic | Respects document structure, configurable |
| 22 | Observability | Platform | LangFuse (self-hosted) | LangSmith, custom | Open-source, framework-agnostic, prompt management, self-hosted |
| 23 | Evaluation | Framework | RAGAS via LangFuse | TruLens, custom | Faithfulness + relevance + context precision, LangFuse integration |
| 24 | Prompts | Management | LangFuse prompt versioning | Config files, code | Version control, A/B testing, no-deploy updates, UI editor |
| 25 | Frontend | Framework | Streamlit | React, Gradio | Fast to build, Python-native, good for demos/internal tools |
| 26 | Auth | Strategy | JWT + roles (admin/user) | OAuth, API keys only | Simple, stateless, standard, sufficient for this use case |
| 27 | Infra | Deployment | Docker Compose | K8s, cloud-native | Local-first development, all-in-one, zero cloud cost |
| 28 | Python | Package Manager | uv | pip, poetry, conda | Fast, modern, lockfile, compatible with pyproject.toml |
| 29 | Scope | ArXiv Categories | All categories supported | Restrict to CS only | No technical blockers, configurable per-category auto-fetch |
| 30 | Scheduling | Auto-Fetch | Daily, configurable categories | Manual only | Pre-process trending papers, builds knowledge base over time |
| 31 | Cache | Strategy | PostgreSQL paper-level (arxiv_id) | Redis, file-based | ArXiv papers are immutable — no change detection needed, simple |
| 32 | DB | Session Management | Lazy init via @lru_cache | Module-level, dependency injection | Avoids import-time .env loading issues, testable |
| 33 | API | Versioning | /api/v1/ prefix | URL versioning, header | Clear, standard, allows future v2 without breaking clients |
| 34 | Pipeline | Persistence Strategy | DB as truth + volume mount for files | Redis cache, file-only | ArXiv papers immutable; PostgreSQL tracks state, Docker volume holds PDFs/images; idempotent tasks check DB before re-processing |
| 35 | Pipeline | Figure Merging | Inline replacement at exact position | Append at end, separate chunks | Preserves reading context for chunking; regex replaces `![](img)` placeholders with blockquote descriptions |
| 36 | Pipeline | Task Idempotency | Checkpoint per task via DB state | No checkpoints, full re-run | Each Airflow task checks DB output before processing; safe on retry/restart; commit per figure for partial recovery |
| 37 | Observability | LangFuse SDK Version | v4 (OTel-based) | v2/v3 (legacy decorator) | v4 is current release; OTel-native context propagation; automatic span nesting; future-proof |
| 38 | Observability | Tracing API | `start_as_current_observation()` context manager | `@observe` decorator, `client.trace()` | Context manager gives explicit control over span lifecycle; works well in async evaluation loops; auto-closes spans |
| 39 | Observability | Scoring API | `root_span.score_trace()` + `langfuse.create_score()` | `trace.score()` (removed in v4) | v4 scores via span object methods or standalone `create_score()`; `score_trace()` attaches to trace level |
| 40 | Observability | Dataset List API | `client.api.datasets.list(page=, limit=)` | `client.get_datasets()` (removed in v4) | v4 exposes paginated low-level API; returns `PaginatedDatasets` with `.data` and `.meta` |
| 41 | Observability | Dataset Delete API | REST DELETE via `httpx` | `client.delete_dataset()` (removed in v4) | No SDK method exists in v4; direct HTTP call to `DELETE /api/public/datasets/{id}` |
| 42 | Observability | Duplicate Dataset Check | `client.api.datasets.get(dataset_name=)` raises on not found | `try/except` on `create_dataset` | Explicit check before creation; clearer error messages; avoids silent overwrites |
| 43 | Evaluation | Metrics Approach | LLM-as-judge (RAGAS-style) | RAGAS library directly, embedding similarity | Custom prompts give full control over scoring criteria; no heavy dependency; temperature=0.0 for consistency |
| 44 | Evaluation | Q&A Generation | LLM generates from paper chunks | Manual curation only | Scalable to any paper; 5 strategy types (factual/conceptual/comparative/adversarial/mixed); human review optional |
| 45 | Evaluation | Chunk Retrieval for Generation | Direct DB query (SQLAlchemy) | `hybrid_search()` from retrieval module | Avoids circular import; ensures ALL chunks available (not just search-relevant); even sampling across paper |
| 46 | Evaluation | Eval Scheduling | Airflow DAG (daily 02:00 UTC) | Cron job, manual only | Consistent with pipeline orchestration; monitoring UI; retry/alerting built in |
| 47 | Evaluation | Dataset Generation Execution | Airflow DAG (on-demand, async) | Sync API, BackgroundTasks, Celery | Crash-safe with task-level resume; retryable LLM calls (3 retries); consistent trigger→poll pattern with pipeline; zero new infra |
