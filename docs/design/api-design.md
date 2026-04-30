# API Design — ArXiv Knowledge Assistant

## Base URL
- Health checks: `/health` (root level, for Docker/infra probes)
- All business endpoints: `/api/v1/`

## Health Endpoints (No Auth — Root Level)
| Method | Path | Description | Phase |
|--------|------|-------------|-------|
| GET | `/health` | Full service health check (Postgres, OpenSearch, Airflow, LangFuse, Ollama) | 0 ✅ |
| GET | `/health/ready` | Quick Postgres-only readiness check | 0 ✅ |

## Pipeline Endpoints (Phase 1)
| Method | Path | Description | Auth |
|--------|------|-------------|------|
| POST | `/api/v1/pipeline/trigger` | Trigger paper processing | user |
| GET | `/api/v1/pipeline/status/{job_id}` | Get job status + progress | user |
| GET | `/api/v1/pipeline/jobs` | List all jobs (paginated) | user |

### Schemas
```python
# POST /api/v1/pipeline/trigger
class PipelineTriggerRequest(BaseModel):
    arxiv_id: str = Field(..., description="ArXiv paper ID", examples=["1706.03762"])
    force: bool = Field(default=False, description="Force reprocessing even if cached")

class PipelineTriggerResponse(BaseModel):
    job_id: int
    arxiv_id: str
    status: str        # "queued" | "already_completed"
    message: str

# GET /api/v1/pipeline/status/{job_id}
class PipelineStatusResponse(BaseModel):
    job_id: int
    arxiv_id: str
    status: str        # queued | running | completed | failed
    current_step: str | None
    total_steps: int
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
```

## Paper Endpoints (Phase 1)
| Method | Path | Description | Auth |
|--------|------|-------------|------|
| GET | `/api/v1/papers` | List processed papers (paginated) | user |
| GET | `/api/v1/papers/{arxiv_id}` | Get paper details + markdown | user |
| GET | `/api/v1/papers/{arxiv_id}/chunks` | Get paper chunks | user |
| DELETE | `/api/v1/papers/{arxiv_id}` | Delete paper + chunks | admin |

### Schemas
```python
class PaperSummary(BaseModel):
    arxiv_id: str
    title: str
    authors: list[str]
    categories: list[str]
    status: str
    created_at: datetime

class PaperDetail(PaperSummary):
    abstract: str | None
    published_date: str | None
    markdown_content: str | None
    chunk_count: int
    figure_count: int

class PaperListResponse(BaseModel):
    papers: list[PaperSummary]
    total: int
    page: int
    page_size: int
```

## Search Endpoints (Phase 2)
| Method | Path | Description | Auth |
|--------|------|-------------|------|
| POST | `/api/v1/search` | Hybrid search across indexed papers | user |
| POST | `/api/v1/qa` | RAG question answering | user |
| GET | `/api/v1/arxiv/search` | Search ArXiv API directly | user |

### Schemas
```python
# POST /api/v1/search
class SearchRequest(BaseModel):
    query: str
    arxiv_id: str | None = None    # Scope to specific paper
    top_k: int = Field(default=5, ge=1, le=50)
    search_type: str = "hybrid"    # hybrid | bm25 | vector

class SearchResult(BaseModel):
    chunk_id: str
    arxiv_id: str
    paper_title: str
    section_title: str | None
    chunk_text: str
    score: float
    chunk_type: str

class SearchResponse(BaseModel):
    results: list[SearchResult]
    query: str
    total: int

# POST /api/v1/qa
class QARequest(BaseModel):
    query: str
    arxiv_id: str | None = None
    top_k: int = 5

class QAResponse(BaseModel):
    answer: str
    sources: list[SearchResult]
    model: str
    tokens_used: int
```

## Chat Endpoints (Phase 3)
| Method | Path | Description | Auth |
|--------|------|-------------|------|
| POST | `/api/v1/chat` | Send message — SSE streaming response | user |
| GET | `/api/v1/sessions` | List user's chat sessions | user |
| GET | `/api/v1/sessions/{session_id}` | Get session messages | user |
| DELETE | `/api/v1/sessions/{session_id}` | Delete session | user |
| POST | `/api/v1/chat/{message_id}/feedback` | Submit 👍/👎 feedback | user |

## Evaluation Endpoints (Phase 4) ✅
| Method | Path | Description | Auth |
|--------|------|-------------|------|
| POST | `/api/v1/eval/datasets` | Create eval dataset for a paper | user |
| POST | `/api/v1/eval/datasets/{arxiv_id}/items` | Add Q&A items to dataset | user |
| GET | `/api/v1/eval/datasets/{arxiv_id}` | Get dataset with items | user |
| GET | `/api/v1/eval/datasets` | List all eval datasets | user |
| DELETE | `/api/v1/eval/datasets/{arxiv_id}` | Delete eval dataset | admin |
| POST | `/api/v1/eval/datasets/generate` | Trigger async Q&A generation via Airflow DAG | user |
| GET | `/api/v1/eval/datasets/generate/{dag_run_id}/status` | Poll generation progress | user |
| POST | `/api/v1/eval/run` | Trigger evaluation run with RAGAS metrics | user |

### Eval Schemas
```python
# POST /api/v1/eval/datasets
class DatasetCreateRequest(BaseModel):
    arxiv_id: str = Field(..., description="ArXiv paper identifier")
    description: str | None = None
    items: list[DatasetItemInput] | None = None  # Optional initial items

class DatasetItemInput(BaseModel):
    question: str
    expected_answer: str
    metadata: dict | None = None

# POST /api/v1/eval/datasets/generate
class DatasetGenerateRequest(BaseModel):
    arxiv_id: str
    variant: str = "auto"                # auto | factual | adversarial
    num_questions: int = Field(10, ge=1, le=50)
    strategy: str = "mixed"              # factual | conceptual | comparative | adversarial | mixed

class DatasetGenerateResponse(BaseModel):
    dag_run_id: str
    arxiv_id: str
    strategy: str
    variant: str
    num_questions: int
    status: str = "queued"               # Always "queued" on 202
    message: str                         # Includes polling URL

class DatasetGenerateStatusResponse(BaseModel):
    dag_run_id: str
    state: str                           # queued | running | success | failed
    current_task: str | None = None      # Currently executing task
    task_states: dict[str, str] = {}     # {task_id: state} for all 5 tasks
    result: dict | None = None           # Final result (on success only)

# POST /api/v1/eval/run
class EvalTriggerRequest(BaseModel):
    arxiv_id: str
    run_name: str | None = None          # Auto-generated if omitted

class EvalRunResponse(BaseModel):
    run_name: str
    arxiv_id: str
    dataset_name: str
    item_count: int
    evaluated: int
    scores: dict         # {answer_correctness, faithfulness, answer_relevancy, context_precision}
    details: list[dict]  # Per-item scores
    timestamp: str
    thresholds: dict     # Quality thresholds
    violations: list     # Below-threshold metrics
```

### Schemas
```python
# POST /api/v1/chat
class ChatRequest(BaseModel):
    session_id: int | None = None  # None = new session
    message: str

# SSE Events (streamed):
# event: status    data: {"type": "status", "content": "🔍 Searching..."}
# event: tool_call data: {"type": "tool_call", "tool": "hybrid_search", "input": {...}}
# event: text      data: {"type": "text", "content": "According to..."}
# event: sources   data: {"type": "sources", "results": [...]}
# event: done      data: {"type": "done"}

class ChatSession(BaseModel):
    id: int
    title: str | None
    paper_ids: list[str]
    message_count: int
    created_at: datetime
    updated_at: datetime
```

## Auth Endpoints (Phase 5)
| Method | Path | Description | Auth |
|--------|------|-------------|------|
| POST | `/api/v1/auth/login` | Login → JWT token | none |
| POST | `/api/v1/auth/refresh` | Refresh JWT token | user |
| POST | `/api/v1/auth/change-password` | Change own password | user |

## Admin Endpoints (Phase 5)
| Method | Path | Description | Auth |
|--------|------|-------------|------|
| POST | `/api/v1/admin/users` | Create user | admin |
| GET | `/api/v1/admin/users` | List users | admin |
| PUT | `/api/v1/admin/users/{user_id}` | Update user | admin |
| DELETE | `/api/v1/admin/users/{user_id}` | Delete user | admin |

## Error Response Format
```python
class ErrorResponse(BaseModel):
    error: str
    detail: str | None = None
    status_code: int

# HTTP Status Codes:
# 200 — Success
# 201 — Created
# 400 — Bad Request (invalid input)
# 401 — Unauthorized (missing/invalid JWT)
# 403 — Forbidden (insufficient role)
# 404 — Not Found
# 409 — Conflict (paper already processing)
# 500 — Internal Server Error
```

## Router Registration (src/api/v1/__init__.py)
```python
api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(health_router, tags=["Health"])
api_v1_router.include_router(pipeline_router, prefix="/pipeline", tags=["Pipeline"])
api_v1_router.include_router(papers_router, prefix="/papers", tags=["Papers"])
api_v1_router.include_router(search_router, prefix="/search", tags=["Search"])
api_v1_router.include_router(qa_router, prefix="/qa", tags=["QA"])
api_v1_router.include_router(chat_router, prefix="/chat", tags=["Chat"])
api_v1_router.include_router(sessions_router, prefix="/sessions", tags=["Sessions"])
api_v1_router.include_router(auth_router, prefix="/auth", tags=["Auth"])
api_v1_router.include_router(admin_router, prefix="/admin", tags=["Admin"])
api_v1_router.include_router(eval_router, tags=["Evaluation"])  # prefix="/eval" on router
```
