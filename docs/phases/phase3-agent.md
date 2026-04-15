# Phase 3: DeepAgent + Chat Intelligence

## Status: NOT STARTED

## Goal
Build an intelligent conversational agent that plans multi-step actions, executes tools (search, fetch, QA), verifies answers, and maintains conversation context. Handles unindexed papers by triggering the pipeline and polling for completion.

## Prerequisites
- Phase 1 complete (ingestion pipeline working)
- Phase 2 complete (RAG QA working)

## Tasks

### 3.1 Agent Tools — `src/agent/tools/`
- [ ] `arxiv_search.py` — search ArXiv API for papers by query
- [ ] `hybrid_search.py` — search indexed papers via OpenSearch
- [ ] `paper_qa.py` — RAG QA (calls Phase 2 pipeline)
- [ ] `pipeline_trigger.py` — trigger paper processing
- [ ] `check_status.py` — check pipeline job status
- [ ] `paper_info.py` — get paper metadata/status from PostgreSQL

### 3.2 Intent Classifier + Planner — `src/agent/planner.py`
- [ ] Classify user message intent: search, explain, question, compare, status, general
- [ ] Generate execution plan: which tools in what order
- [ ] Adaptive planning: adjust plan based on intermediate results
- [ ] Uses configurable model (PLANNING_MODEL/PLANNING_PROVIDER)

### 3.3 Tool Executor — `src/agent/executor.py`
- [ ] Execute planned tool calls sequentially
- [ ] Async polling loop for pipeline wait (10s interval, 5min timeout)
- [ ] Stream progress events via SSE
- [ ] Handle tool errors gracefully

### 3.4 Answer Verifier — `src/agent/verifier.py`
- [ ] Check if answer is grounded in retrieved chunks
- [ ] Flag potential hallucinations
- [ ] Request re-generation if quality check fails

### 3.5 Conversation Memory — `src/agent/memory.py`
- [ ] Store/retrieve chat history from PostgreSQL chat_sessions
- [ ] Sliding window: last N messages (configurable)
- [ ] Summary for long conversations
- [ ] Paper reference resolution ("paper #2", "the second one")

### 3.6 Agent Orchestrator — `src/agent/agent.py`
- [ ] Main entry point: handle_message(session_id, message) → AsyncGenerator
- [ ] Wire: classify → plan → execute → verify → respond
- [ ] Handle unindexed paper flow (search ArXiv → trigger → poll → QA)
- [ ] Provide interim answers while pipeline processes

### 3.7 Chat API — `src/api/v1/chat.py`
- [ ] POST `/api/v1/chat` — SSE streaming chat
- [ ] POST `/api/v1/chat/{message_id}/feedback` — submit 👍/👎

### 3.8 Sessions API — `src/api/v1/sessions.py`
- [ ] GET `/api/v1/sessions` — list user's chat sessions
- [ ] GET `/api/v1/sessions/{session_id}` — get session messages
- [ ] DELETE `/api/v1/sessions/{session_id}` — delete session

### 3.9 Tests
- [ ] Unit: each tool with mocked dependencies
- [ ] Unit: planner with mocked LLM responses
- [ ] Unit: memory save/retrieve
- [ ] Integration: full chat flow — ask about indexed paper
- [ ] Integration: full chat flow — ask about unindexed paper (triggers pipeline)
- [ ] Integration: multi-turn conversation with context

## Design Reference
See `docs/design/agent-design.md` for detailed architecture.

## Completion Criteria
- [ ] Agent answers questions about indexed papers with citations
- [ ] Agent handles unindexed papers (trigger + wait + answer)
- [ ] Multi-turn conversations work (context preserved)
- [ ] SSE streaming shows tool calls + progress + answer
- [ ] Feedback endpoint stores user ratings
- [ ] All tests pass
