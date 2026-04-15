# Phase 4: Observability & Evaluation

## Status: NOT STARTED

## Goal
Full visibility into LLM calls, retrieval quality, cost tracking, prompt versioning via LangFuse, and automated evaluation with RAGAS.

## Prerequisites
- Phase 3 complete (agent working end-to-end)
- LangFuse running (Docker service from Phase 0)

## Tasks

### 4.1 LangFuse Tracing — `src/observability/tracing.py`
- [ ] Initialize LangFuse client from config
- [ ] `@observe` decorator on all LLM calls, tool executions, retrieval
- [ ] Nested spans: chat → agent → planner → tool → llm
- [ ] Track per call: provider, model, input/output tokens, cost, latency
- [ ] Correlate traces with chat sessions (user_id, session_id)

### 4.2 Prompt Management — `src/observability/prompts.py`
- [ ] Migrate all hardcoded prompts to LangFuse prompt registry
- [ ] Prompts to migrate:
  - RAG QA system prompt
  - Vision analysis prompt
  - Equation conversion prompt
  - Intent classification prompt
  - Plan generation prompt
  - Verification prompt
- [ ] Fetch prompts at runtime via `langfuse.get_prompt(name, version)`
- [ ] Support prompt versioning and A/B testing

### 4.3 RAGAS Evaluation — `src/observability/evaluation.py`
- [ ] Automated eval pipeline using RAGAS metrics
- [ ] Metrics: faithfulness, answer relevance, context precision, context recall
- [ ] Curate test dataset: 20+ Q&A pairs from known papers
- [ ] Run eval on schedule (weekly) or on-demand via API
- [ ] Store scores in PostgreSQL `eval_results` table + LangFuse

### 4.4 User Feedback Integration
- [ ] 👍/👎 feedback stored as LangFuse scores linked to traces
- [ ] Aggregate feedback metrics per model, prompt version

### 4.5 Cost Tracking
- [ ] Calculate cost per LLM call based on model pricing
- [ ] Daily/weekly/monthly cost aggregation
- [ ] Alert if daily cost exceeds threshold

### 4.6 Tests
- [ ] Unit: trace creation and span nesting
- [ ] Unit: prompt fetching with fallback to default
- [ ] Integration: RAGAS evaluation on test dataset
- [ ] Verify: traces visible in LangFuse UI (http://localhost:3000)

## Completion Criteria
- [ ] All LLM calls visible as traces in LangFuse
- [ ] Prompts managed via LangFuse (editable without deploy)
- [ ] RAGAS eval runs and stores scores
- [ ] User feedback linked to traces
- [ ] Cost tracking per day/model
