# Phase 4: Observability & Evaluation

## Status: IN PROGRESS

## Goal
Full visibility into LLM calls, retrieval quality, cost tracking, and automated evaluation with RAGAS-style metrics via LangFuse v4 (OTel-based).

## Prerequisites
- Phase 2 complete (RAG pipeline working end-to-end) ✅
- LangFuse running (Docker service from Phase 0) ✅

## Completed Tasks

### 4.1 LangFuse Client — `src/observability/langfuse_client.py` ✅
- [x] Singleton `get_langfuse_client()` via `@lru_cache`
- [x] Reads connection details from `LangFuseSettings` in config
- [x] Used by all observability modules (dataset_manager, evaluator)

### 4.2 Dataset Manager — `src/observability/dataset_manager.py` ✅
- [x] `verify_paper_ingested()` — async check for `PaperStatus.COMPLETED`
- [x] `create_dataset()` — async, with duplicate check via `client.api.datasets.get()`
- [x] `add_items()` — add Q&A pairs with input/expected_output/metadata
- [x] `get_dataset()` — fetch dataset with items via `client.get_dataset()`
- [x] `list_datasets()` — paginated via `client.api.datasets.list()` (v4 API)
- [x] `delete_dataset()` — REST DELETE via `httpx` (no SDK method in v4)
- [x] `_dataset_name()` — naming convention `eval-{arxiv_id}`

### 4.3 AI Dataset Generator — `src/observability/dataset_generator.py` ✅
- [x] `GenerationStrategy` enum: FACTUAL, CONCEPTUAL, COMPARATIVE, ADVERSARIAL, MIXED
- [x] Per-strategy prompt templates for diverse Q&A generation
- [x] `_retrieve_paper_chunks()` — direct DB query for paper metadata + chunks
  - Fetches title, authors, abstract, categories, published_date
  - Orders by `chunk_index`, samples evenly when > `max_chunks` (15)
  - Formats chunks with `[Section | Type | Page]` headers
- [x] `_generate_qa_pairs()` — structured prompt with full paper overview + chunk excerpts
  - JSON output parsing with markdown code block handling
  - Validates required fields (question, expected_answer)
  - Captures difficulty, category, source_section
- [x] `generate_dataset()` — orchestrates: verify → retrieve → generate → create/reuse dataset → add items

### 4.3b Dataset Generation DAG — `dags/generate_dataset_dag.py` ✅
- [x] On-demand Airflow DAG (`schedule_interval=None`) — triggered via API
- [x] 5-task pipeline with independent retryability:
  1. `validate_paper` — check PaperStatus.COMPLETED
  2. `retrieve_chunks` — fetch metadata + chunks from DB → XCom
  3. `generate_qa_pairs` — LLM call (retries=3, retry_delay=30s, timeout=10min)
  4. `create_dataset` — create/reuse LangFuse dataset
  5. `add_items` — push Q&A pairs to LangFuse
- [x] Crash-safe: each task checkpoints via XCom, resumes from failed task
- [x] Parametrised: arxiv_id, strategy, variant, num_questions
- [x] API triggers DAG → returns `202 Accepted` with `dag_run_id` for polling

### 4.4 RAGAS Metrics — `src/observability/metrics.py` ✅
- [x] LLM-as-judge scoring via `LLMTask.EVALUATION` (temperature=0.0)
- [x] `compute_answer_correctness()` — semantic match generated vs expected (threshold ≥ 0.7)
- [x] `compute_faithfulness()` — answer grounded in contexts (threshold ≥ 0.8)
- [x] `compute_answer_relevancy()` — answer addresses question (threshold ≥ 0.7)
- [x] `compute_context_precision()` — contexts relevant to question (threshold ≥ 0.6)
- [x] `check_thresholds()` — pass/fail report with gap analysis

### 4.5 Evaluator — `src/observability/evaluator.py` ✅ (LangFuse v4)
- [x] `evaluate_dataset()` — full RAG eval loop: search → rerank → generate → score → log
- [x] `_evaluate_single_item()` — per-question evaluation with hierarchical tracing
- [x] LangFuse v4 OTel-based tracing:
  - `client.start_as_current_observation(as_type="span")` context managers
  - Nested spans: `eval-qa` → `retrieval` → `rag-generation` → `scoring`
  - `root_span.score_trace()` for metric logging with `data_type="NUMERIC"`
  - `span.update()` for input/output capture
- [x] `_aggregate_scores()` — average metrics across all items
- [x] Auto-generated `run_name` with UTC timestamp

### 4.6 Eval API — `src/api/v1/eval.py` ✅
- [x] `POST /api/v1/eval/datasets` — create dataset (with optional initial items)
- [x] `POST /api/v1/eval/datasets/{arxiv_id}/items` — add items to existing dataset
- [x] `GET  /api/v1/eval/datasets/{arxiv_id}` — get dataset with items
- [x] `GET  /api/v1/eval/datasets` — list all eval datasets
- [x] `DELETE /api/v1/eval/datasets/{arxiv_id}` — delete dataset
- [x] `POST /api/v1/eval/datasets/generate` — trigger async DAG generation (returns 202 + dag_run_id)
- [x] `GET  /api/v1/eval/datasets/generate/{dag_run_id}/status` — poll generation progress
- [x] `POST /api/v1/eval/run` — trigger evaluation run with threshold checks

### 4.7 Eval DAG — `dags/eval_dag.py` ✅
- [x] Daily 02:00 UTC schedule
- [x] Three tasks: discover_datasets → evaluate_all → generate_report
- [x] Uses `asyncio.run()` for async evaluator in Airflow sync context

### 4.8 Tests — 33 unit tests ✅
- [x] `test_dataset_manager.py` — create, duplicate reject, ingestion check, add items, get, list, delete
- [x] `test_dataset_generator.py` — JSON parse, markdown blocks, invalid items, chunk retrieval, even sampling, strategy validation
- [x] `test_metrics.py` — all 4 metrics, clamping, parse failures, threshold checks

## Remaining Tasks

### 4.9 LangFuse Tracing on RAG Pipeline
- [ ] Add `@observe` decorator or context managers to retrieval/RAG calls in production
- [ ] Track per-call: provider, model, input/output tokens, cost, latency
- [ ] Correlate traces with chat sessions (user_id, session_id)

### 4.10 Prompt Management
- [ ] Migrate hardcoded prompts to LangFuse prompt registry
- [ ] Support prompt versioning and A/B testing
- [ ] Fetch prompts at runtime via `langfuse.get_prompt(name, version)`

### 4.11 User Feedback Integration
- [ ] 👍/👎 feedback stored as LangFuse scores linked to traces
- [ ] Aggregate feedback metrics per model, prompt version

### 4.12 Cost Tracking
- [ ] Calculate cost per LLM call based on model pricing
- [ ] Daily/weekly/monthly cost aggregation
- [ ] Alert if daily cost exceeds threshold

## Module Architecture

```
src/observability/
├── __init__.py                 # Package docstring
├── langfuse_client.py          # Singleton LangFuse client (@lru_cache)
├── dataset_manager.py          # CRUD for LangFuse eval datasets
├── dataset_generator.py        # AI-generated Q&A pairs from paper content
├── metrics.py                  # RAGAS-style LLM-as-judge metrics
└── evaluator.py                # RAG pipeline evaluation with v4 tracing
```

## Sequence Diagrams

### Dataset Generation Flow (Async via Airflow DAG)

```mermaid
sequenceDiagram
    participant User
    participant API as FastAPI /eval/datasets/generate
    participant AF as Airflow
    participant DAG as generate_eval_dataset DAG
    participant DB as PostgreSQL
    participant LLM as LLM Gateway
    participant LF as LangFuse

    User->>API: POST /eval/datasets/generate {arxiv_id, strategy, num_questions}
    API->>API: Validate strategy enum
    API->>AF: POST /dags/generate_eval_dataset/dagRuns {conf}
    AF-->>API: 201 {dag_run_id}
    API-->>User: 202 {dag_run_id, status: "queued"}

    Note over User,API: User polls for status

    User->>API: GET /eval/datasets/generate/{dag_run_id}/status
    API->>AF: GET /dagRuns/{dag_run_id}
    AF-->>API: {state, task_instances}
    API-->>User: {state: "running", current_task: "generate_qa_pairs"}

    Note over DAG,LF: DAG executes 5 tasks

    DAG->>DB: Task 1: validate_paper (check COMPLETED)
    DB-->>DAG: ✓ Paper exists

    DAG->>DB: Task 2: retrieve_chunks (metadata + chunks)
    DB-->>DAG: Paper + chunks → XCom

    DAG->>LLM: Task 3: generate_qa_pairs (retries=3)
    LLM-->>DAG: JSON Q&A pairs → XCom

    DAG->>LF: Task 4: create_dataset
    LF-->>DAG: Dataset created

    DAG->>LF: Task 5: add_items (push Q&A pairs)
    LF-->>DAG: Items created → XCom result

    Note over User,API: Final poll

    User->>API: GET /eval/datasets/generate/{dag_run_id}/status
    API->>AF: GET /dagRuns/{dag_run_id} + XCom
    AF-->>API: {state: "success", result: {...}}
    API-->>User: {state: "success", result: {dataset_name, generated: N}}
```

### Evaluation Run Flow

```mermaid
sequenceDiagram
    participant User
    participant API as FastAPI /eval/run
    participant Eval as evaluator
    participant LF as LangFuse
    participant Search as hybrid_search
    participant Rerank as reranker
    participant RAG as generate_answer
    participant Metrics as metrics

    User->>API: POST /eval/run {arxiv_id}
    API->>Eval: evaluate_dataset(arxiv_id)
    Eval->>LF: get_dataset("eval-{arxiv_id}")
    LF-->>Eval: Dataset with items

    loop For each Q&A item
        Eval->>LF: start_as_current_observation("eval-qa")
        Note over Eval,LF: Root span (becomes trace)

        Eval->>LF: start_as_current_observation("retrieval")
        Eval->>Search: hybrid_search(question, arxiv_id)
        Search-->>Eval: search results
        Eval->>Rerank: rerank(question, results)
        Rerank-->>Eval: top-K contexts

        Eval->>LF: start_as_current_observation("rag-generation")
        Eval->>RAG: generate_answer(question, contexts)
        RAG-->>Eval: generated answer

        Eval->>LF: start_as_current_observation("scoring")
        Eval->>Metrics: compute_answer_correctness()
        Eval->>Metrics: compute_faithfulness()
        Eval->>Metrics: compute_answer_relevancy()
        Eval->>Metrics: compute_context_precision()
        Metrics-->>Eval: 4 scores (0.0-1.0)

        Eval->>LF: root_span.score_trace() × 4 metrics
    end

    Eval->>Eval: _aggregate_scores(all_scores)
    Eval->>LF: flush()
    API->>API: check_thresholds(aggregated)
    API-->>User: 200 {scores, violations, details}
```

### LangFuse v4 Trace Structure

```mermaid
graph TD
    A["eval-qa (root span / trace)"] --> B["retrieval (span)"]
    A --> C["rag-generation (generation)"]
    A --> D["scoring (span)"]

    B --> B1["hybrid_search"]
    B --> B2["rerank"]
    C --> C1["LLM generate_answer"]
    D --> D1["answer_correctness"]
    D --> D2["faithfulness"]
    D --> D3["answer_relevancy"]
    D --> D4["context_precision"]

    A -. "score_trace()" .-> S1["answer_correctness: 0.85"]
    A -. "score_trace()" .-> S2["faithfulness: 0.92"]
    A -. "score_trace()" .-> S3["answer_relevancy: 0.78"]
    A -. "score_trace()" .-> S4["context_precision: 0.71"]
```

### Eval DAG (Airflow) Flow

```mermaid
graph LR
    A["discover_datasets<br/>(list all eval-* datasets)"] --> B["evaluate_all<br/>(run evaluator per dataset)"]
    B --> C["generate_report<br/>(log aggregated scores)"]

    style A fill:#e1f5fe
    style B fill:#fff3e0
    style C fill:#e8f5e9
```

## Class Diagram

```mermaid
classDiagram
    class LangFuseClient {
        +get_langfuse_client() Langfuse
    }

    class DatasetManager {
        +verify_paper_ingested(arxiv_id) async
        +create_dataset(arxiv_id, description) async → dict
        +add_items(arxiv_id, items) → list
        +get_dataset(arxiv_id) → dict
        +list_datasets() → list
        +delete_dataset(arxiv_id) → None
        -_dataset_name(arxiv_id) → str
    }

    class DatasetGenerator {
        +generate_dataset(arxiv_id, variant, num_questions, strategy) async → dict
        -_retrieve_paper_chunks(arxiv_id, max_chunks) async → dict
        -_generate_qa_pairs(paper_data, num_questions, strategy, gateway) async → list
    }

    class GenerationStrategy {
        <<enum>>
        FACTUAL
        CONCEPTUAL
        COMPARATIVE
        ADVERSARIAL
        MIXED
    }

    class Metrics {
        +compute_answer_correctness(generated, expected, gateway) async → float
        +compute_faithfulness(answer, contexts, gateway) async → float
        +compute_answer_relevancy(question, answer, gateway) async → float
        +compute_context_precision(question, contexts, expected, gateway) async → float
        +check_thresholds(scores) → list
        -_llm_score(prompt, gateway) async → float
    }

    class Evaluator {
        +evaluate_dataset(arxiv_id, run_name, gateway) async → dict
        -_evaluate_single_item(question, expected, arxiv_id, ...) async → dict
        -_aggregate_scores(all_scores) → dict
    }

    DatasetGenerator --> DatasetManager : creates/adds items
    DatasetGenerator --> GenerationStrategy : uses strategy
    Evaluator --> DatasetManager : reads dataset
    Evaluator --> Metrics : computes scores
    Evaluator --> LangFuseClient : traces & scores
    DatasetManager --> LangFuseClient : CRUD operations
```

## LangFuse v4 API Mapping

| Old API (v2/v3) | New API (v4 OTel) | Used In |
|------------------|-------------------|---------|
| `client.trace()` | `client.start_as_current_observation(as_type="span")` | evaluator.py |
| `trace.span()` | Nested `client.start_as_current_observation()` | evaluator.py |
| `trace.score()` | `root_span.score_trace(name=, value=, data_type=)` | evaluator.py |
| `span.end()` | Context manager auto-closes | evaluator.py |
| `client.get_datasets()` | `client.api.datasets.list(page=, limit=)` | dataset_manager.py |
| `client.delete_dataset()` | REST DELETE via `httpx` | dataset_manager.py |
| `dataset_item.link()` | Removed — use `run_experiment()` or trace metadata | evaluator.py |
| `client.get_dataset()` | `client.get_dataset(name=)` — still works | evaluator.py |
| `client.create_dataset()` | `client.create_dataset()` — still works | dataset_manager.py |
| `client.create_dataset_item()` | `client.create_dataset_item()` — still works | dataset_manager.py |
| `client.flush()` | `client.flush()` — still works | evaluator.py |

## Completion Criteria
- [x] LangFuse eval datasets — CRUD operations working with v4 API
- [x] AI-generated Q&A with paper context and multi-strategy support
- [x] RAGAS-style metrics — 4 metrics with quality thresholds
- [x] Evaluator runs full RAG pipeline with v4 OTel tracing
- [x] Eval API — 7 endpoints for dataset management and evaluation
- [x] Airflow DAG — scheduled daily evaluation
- [x] 33 unit tests passing
- [ ] Production tracing on live RAG pipeline
- [ ] Prompt management via LangFuse registry
- [ ] User feedback → LangFuse scores
- [ ] Cost tracking and alerts
