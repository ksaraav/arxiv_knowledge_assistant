# ============================================
# Eval Schemas — Request/Response Models
# ============================================
"""Pydantic schemas for evaluation API endpoints."""

from pydantic import BaseModel, Field


class DatasetItemInput(BaseModel):
    """A single question/answer pair for evaluation."""

    question: str = Field(..., description="The evaluation question")
    expected_answer: str = Field(..., description="Ground truth answer")
    metadata: dict | None = Field(default=None, description="Optional metadata")


class DatasetCreateRequest(BaseModel):
    """Request to create a new evaluation dataset."""

    arxiv_id: str = Field(..., description="ArXiv paper identifier")
    description: str | None = Field(default=None, description="Dataset description")
    items: list[DatasetItemInput] | None = Field(
        default=None, description="Optional initial items"
    )


class DatasetAddItemsRequest(BaseModel):
    """Request to add items to an existing dataset."""

    items: list[DatasetItemInput] = Field(
        ..., min_length=1, description="Items to add"
    )


class DatasetResponse(BaseModel):
    """Response containing dataset information."""

    name: str
    id: str
    arxiv_id: str
    items: list[dict] | None = None
    item_count: int | None = None


class EvalTriggerRequest(BaseModel):
    """Request to trigger an evaluation run."""

    arxiv_id: str = Field(..., description="ArXiv paper identifier to evaluate")
    run_name: str | None = Field(
        default=None, description="Optional custom run name"
    )
    max_questions: int = Field(
        default=0,
        ge=0,
        description="Max questions to evaluate (0 = all)",
    )


class EvalRunResponse(BaseModel):
    """Response from triggering an async evaluation run."""

    dag_run_id: str
    arxiv_id: str
    run_name: str | None = None
    status: str = "queued"
    message: str


class EvalRunStatusResponse(BaseModel):
    """Response from polling evaluation run status."""

    dag_run_id: str
    state: str  # queued | running | success | failed
    current_task: str | None = None
    task_states: dict[str, str] = {}
    result: dict | None = None


class DatasetGenerateRequest(BaseModel):
    """Request to auto-generate an evaluation dataset."""

    arxiv_id: str = Field(..., description="ArXiv paper identifier")
    variant: str = Field(
        default="auto",
        description="Dataset variant name (e.g., 'auto', 'factual', 'adversarial')",
    )
    num_questions: int = Field(
        default=10,
        ge=1,
        le=50,
        description="Number of Q&A pairs to generate",
    )
    strategy: str = Field(
        default="mixed",
        description="Generation strategy: factual, conceptual, comparative, adversarial, mixed",
    )


class DatasetGenerateResponse(BaseModel):
    """Response from triggering async dataset generation."""

    dag_run_id: str
    arxiv_id: str
    strategy: str
    variant: str
    num_questions: int
    status: str = "queued"
    message: str


class DatasetGenerateStatusResponse(BaseModel):
    """Response from polling dataset generation status."""

    dag_run_id: str
    state: str  # queued | running | success | failed
    current_task: str | None = None
    task_states: dict[str, str] = {}
    result: dict | None = None
