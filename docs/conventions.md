# Coding Conventions — ArXiv Knowledge Assistant

## Python Style

### Type Hints — Always Required
```python
# ✅ Good
async def search_papers(query: str, top_k: int = 5) -> list[SearchResult]:
    """Search for papers matching the query."""
    ...

# ❌ Bad — missing type hints
async def search_papers(query, top_k=5):
    ...
```

### Async — All I/O Operations
```python
# ✅ Good — async for DB, HTTP, LLM calls
async def get_paper(arxiv_id: str) -> Paper | None:
    async with get_async_session() as session:
        result = await session.execute(
            select(Paper).where(Paper.arxiv_id == arxiv_id)
        )
        return result.scalar_one_or_none()

# ❌ Bad — blocking I/O in async context
def get_paper(arxiv_id: str) -> Paper:
    result = session.execute(...)  # blocks event loop!
```

### Pydantic Models — All API Schemas
```python
# ✅ Good — typed, validated, documented
class PipelineTriggerRequest(BaseModel):
    arxiv_id: str = Field(
        ..., description="ArXiv paper ID", examples=["1706.03762"]
    )
    force: bool = Field(
        default=False, description="Force reprocessing even if cached"
    )

class PipelineTriggerResponse(BaseModel):
    job_id: int
    status: str
    message: str
```

### Config Access — Always via get_settings()
```python
# ✅ Good
from src.config import get_settings
settings = get_settings()
db_url = settings.postgres.database_url

# ❌ Bad — hardcoded
db_url = "postgresql://localhost:5432/arxiv"
```

### LLM Calls — Always via Gateway
```python
# ✅ Good
from src.llm.gateway import LLMGateway, LLMTask
gateway = LLMGateway()
model = gateway.get_chat_model(LLMTask.RAG_QA)
response = await model.ainvoke(messages)

# ❌ Bad — direct provider call
from openai import OpenAI
client = OpenAI()
response = client.chat.completions.create(...)
```

### Error Handling
```python
# ✅ Good — custom exceptions with context
from src.exceptions import PaperNotFoundError, PipelineError

async def get_paper(arxiv_id: str) -> Paper:
    paper = await repo.find_by_arxiv_id(arxiv_id)
    if not paper:
        raise PaperNotFoundError(f"Paper {arxiv_id} not found")
    return paper

# ❌ Bad — generic exceptions
raise Exception("not found")
```

### Logging
```python
import logging
logger = logging.getLogger(__name__)

# ✅ Good — structured with context
logger.info("Processing paper", extra={"arxiv_id": arxiv_id, "step": "extract_text"})
logger.error("Pipeline failed", extra={"arxiv_id": arxiv_id, "error": str(e)})

# ❌ Bad — f-string with sensitive data
logger.info(f"Connecting with password {password}")
```

### Docstrings — Google Style
```python
async def hybrid_search(
    query: str,
    arxiv_id: str | None = None,
    top_k: int = 20,
) -> list[SearchResult]:
    """Perform hybrid BM25 + vector search on indexed papers.

    Combines keyword and semantic search using Reciprocal Rank Fusion.

    Args:
        query: User's search query.
        arxiv_id: Optional paper ID to scope search.
        top_k: Number of results to return.

    Returns:
        Ranked list of search results with scores.

    Raises:
        SearchError: If OpenSearch is unavailable.
    """
```

## Naming Conventions

| Element | Convention | Example |
|---------|-----------|---------|
| Files | snake_case | `arxiv_fetcher.py` |
| Classes | PascalCase | `PipelineTriggerRequest` |
| Functions/Methods | snake_case | `get_paper()` |
| Constants | UPPER_SNAKE_CASE | `MAX_CHUNK_SIZE` |
| API URLs | kebab-case | `/api/v1/pipeline/trigger` |
| DB Tables | snake_case | `chat_sessions` |
| DB Columns | snake_case | `arxiv_id` |
| Env Variables | UPPER_SNAKE_CASE | `POSTGRES_HOST` |

## Imports
```python
# Order: stdlib → third-party → local
# Use absolute imports

import logging                          # 1. Standard library
from datetime import datetime

from fastapi import APIRouter, Depends  # 2. Third-party
from pydantic import BaseModel
from sqlalchemy import select

from src.config import get_settings     # 3. Local
from src.db.models import Paper
from src.db.session import get_async_session
```

## API Design

### Route Pattern
```python
router = APIRouter()

@router.post("/trigger", response_model=PipelineTriggerResponse)
async def trigger_pipeline(
    request: PipelineTriggerRequest,
    session: AsyncSession = Depends(get_async_session),
) -> PipelineTriggerResponse:
    """Trigger paper processing pipeline."""
    ...
```

### Response Format
```python
# Success
{"data": {...}, "error": null}

# Error
{"error": "Paper not found", "detail": "No paper with arxiv_id 1234.56789", "status_code": 404}
```

### HTTP Status Codes
- `200` — Success
- `201` — Created (new resource)
- `400` — Bad Request (invalid input)
- `401` — Unauthorized (missing/invalid JWT)
- `403` — Forbidden (insufficient role)
- `404` — Not Found
- `409` — Conflict (e.g., paper already processing)
- `500` — Internal Server Error

## Database

### Session Usage
```python
# FastAPI endpoints — use dependency injection
@router.get("/papers/{arxiv_id}")
async def get_paper(
    arxiv_id: str,
    session: AsyncSession = Depends(get_async_session),
):
    result = await session.execute(
        select(Paper).where(Paper.arxiv_id == arxiv_id)
    )
    paper = result.scalar_one_or_none()
    ...

# Airflow tasks — use sync session
def extract_text_task(**context):
    with get_sync_session() as session:
        paper = session.query(Paper).filter_by(arxiv_id=arxiv_id).first()
        ...
```

## Testing

### File Structure — Mirrors Source
```
tests/
├── conftest.py                    # Shared fixtures
├── unit/
│   ├── ingestion/
│   │   ├── test_fetcher.py
│   │   ├── test_chunker.py
│   │   └── test_embedder.py
│   ├── retrieval/
│   │   ├── test_search.py
│   │   └── test_reranker.py
│   └── agent/
│       ├── test_planner.py
│       └── test_tools.py
├── integration/
│   ├── test_pipeline.py
│   ├── test_search_api.py
│   └── test_chat_api.py
└── e2e/
    └── test_full_journey.py
```

### Test Pattern
```python
import pytest
from unittest.mock import AsyncMock, patch

@pytest.mark.asyncio
async def test_search_returns_results():
    """Hybrid search should return ranked results."""
    # Arrange
    mock_client = AsyncMock()
    mock_client.search.return_value = {
        "hits": {"hits": [{"_source": {...}, "_score": 0.9}]}
    }

    # Act
    results = await hybrid_search("attention mechanism", client=mock_client)

    # Assert
    assert len(results) > 0
    assert results[0].score > 0.5
    mock_client.search.assert_called_once()
```

### Fixtures
```python
# tests/conftest.py
@pytest.fixture
async def db_session():
    """Provide a test database session with rollback."""
    ...

@pytest.fixture
def mock_llm_gateway():
    """Mock LLM gateway that returns predetermined responses."""
    ...

@pytest.fixture
def test_client(app):
    """FastAPI test client."""
    ...
```

## Git Conventions
- Branch naming: `phase-1/task-1.1-arxiv-fetcher`
- Commit messages: `feat(ingestion): add ArXiv PDF fetcher`
- Prefixes: `feat`, `fix`, `refactor`, `test`, `docs`, `chore`
- PR per task or small group of related tasks

## Observability (LangFuse v4)

### Client Access — Always via Singleton
```python
# ✅ Good
from src.observability.langfuse_client import get_langfuse_client
client = get_langfuse_client()

# ❌ Bad — direct instantiation
from langfuse import Langfuse
client = Langfuse(public_key=..., secret_key=...)
```

### Tracing — Context Manager (v4 OTel API)
```python
# ✅ Good — v4 context manager with auto-close
with client.start_as_current_observation(
    as_type="span", name="my-operation", input={...}
) as span:
    result = await do_work()
    span.update(output=result)

# ✅ Good — nested spans (auto-parented)
with client.start_as_current_observation(as_type="span", name="parent") as parent:
    with client.start_as_current_observation(as_type="span", name="child") as child:
        child.update(output="done")

# ❌ Bad — v2/v3 trace API (removed in v4)
trace = client.trace(name="my-trace")  # AttributeError in v4
trace.span(name="child")              # AttributeError in v4
```

### Scoring — v4 Methods
```python
# ✅ Good — score via span object
root_span.score_trace(name="accuracy", value=0.9, data_type="NUMERIC")

# ✅ Good — standalone score
client.create_score(name="accuracy", value=0.9, trace_id="...")

# ❌ Bad — v2/v3 score API (removed in v4)
trace.score(name="accuracy", value=0.9)  # AttributeError
```

### Dataset API — v4 Compatibility
```python
# ✅ Good — v4 paginated list
result = client.api.datasets.list(page=1, limit=50)
datasets = result.data

# ✅ Good — v4 get by name (for existence check)
client.api.datasets.get(dataset_name="eval-1706.03762")

# ✅ Good — delete via REST (no SDK method in v4)
async with httpx.AsyncClient() as http_client:
    await http_client.delete(f"{host}/api/public/datasets/{dataset_id}", ...)

# ❌ Bad — v2/v3 methods (removed in v4)
client.get_datasets()      # AttributeError
client.delete_dataset(id)  # AttributeError
```
