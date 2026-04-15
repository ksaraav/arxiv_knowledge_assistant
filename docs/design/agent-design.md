# DeepAgent Design — ArXiv Knowledge Assistant

## Overview
The DeepAgent is a conversational AI agent built on the Plan → Execute → Verify pattern using LangChain. It orchestrates multiple tools to answer complex research questions, handles multi-turn conversations, and manages asynchronous operations like paper processing.

## Architecture
```
┌───────────────────────────────────────────────────────┐
│                    DeepAgent                           │
│                                                        │
│  ┌────────────┐  ┌────────────┐  ┌────────────┐      │
│  │  Intent    │→ │  Planner   │→ │  Executor  │→ ... │
│  │ Classifier │  │  (LLM)     │  │  (Tools)   │      │
│  └────────────┘  └────────────┘  └─────┬──────┘      │
│                                         │              │
│                                  ┌──────▼──────┐      │
│                                  │  Verifier   │      │
│                                  │  (Grounding │      │
│                                  │   Check)    │      │
│                                  └─────────────┘      │
│                                                        │
│  Tools:                                                │
│  ┌─────────────┐ ┌──────────────┐ ┌───────────────┐  │
│  │arxiv_search │ │hybrid_search │ │paper_qa (RAG) │  │
│  ├─────────────┤ ├──────────────┤ ├───────────────┤  │
│  │pipeline_    │ │check_job_    │ │paper_info     │  │
│  │trigger      │ │status        │ │               │  │
│  └─────────────┘ └──────────────┘ └───────────────┘  │
│                                                        │
│  Memory:                                               │
│  ┌─────────────────────────────────────────────────┐  │
│  │ PostgreSQL chat_sessions (sliding window +      │  │
│  │ summary for long conversations)                  │  │
│  └─────────────────────────────────────────────────┘  │
└───────────────────────────────────────────────────────┘
```

## RAG QA vs DeepAgent

| Aspect | RAG QA (Phase 2) | DeepAgent (Phase 3) |
|--------|-------------------|---------------------|
| Flow | Fixed: rewrite → search → rerank → generate | Dynamic: plan → execute N tools → verify |
| Stateful | No (each query independent) | Yes (conversation history, sessions) |
| Tools | None — it IS the search+generate pipeline | 6+ tools including RAG QA as one tool |
| Decisions | None — always same 4 steps | Plans different steps per intent |
| Multi-turn | No | Yes |
| Streaming | Simple | Rich (status + tool calls + text via SSE) |

**Key insight**: RAG QA is ONE TOOL that the DeepAgent can call. The Agent decides WHEN and HOW to use it.

## Intent Types
```python
class UserIntent(str, Enum):
    SEARCH_PAPERS   = "search_papers"     # Find papers on a topic
    EXPLAIN_PAPER   = "explain_paper"     # Explain a specific paper
    ASK_QUESTION    = "ask_question"      # Question about indexed content
    COMPARE_PAPERS  = "compare_papers"    # Compare two or more papers
    CHECK_STATUS    = "check_status"      # Check pipeline/job status
    GENERAL_CHAT    = "general_chat"      # General AI/ML discussion
```

## Tool Definitions

### arxiv_search
- **Purpose**: Search ArXiv API for papers by query/title
- **Input**: `query: str, max_results: int = 5`
- **Output**: List of paper metadata (arxiv_id, title, authors, abstract)
- **Used when**: User asks about a topic or paper not in our system

### hybrid_search
- **Purpose**: Search indexed papers via OpenSearch (BM25 + vector + RRF)
- **Input**: `query: str, arxiv_id: str | None, top_k: int = 5`
- **Output**: Ranked chunks with scores
- **Used when**: User asks a question about indexed content

### paper_qa (RAG pipeline)
- **Purpose**: Full RAG QA — search + rerank + generate grounded answer
- **Input**: `query: str, arxiv_id: str | None`
- **Output**: Answer with citations and sources
- **Used when**: Agent needs to answer a specific question from paper content

### pipeline_trigger
- **Purpose**: Trigger Airflow DAG to process a paper
- **Input**: `arxiv_id: str, force: bool = False`
- **Output**: job_id, status
- **Used when**: Paper not in system, needs to be processed

### check_job_status
- **Purpose**: Poll pipeline job progress
- **Input**: `job_id: int`
- **Output**: status, current_step, progress
- **Used when**: Waiting for pipeline to complete

### paper_info
- **Purpose**: Get paper metadata and summary from PostgreSQL
- **Input**: `arxiv_id: str`
- **Output**: Paper details (title, authors, abstract, status, chunk_count)
- **Used when**: Agent needs to check if paper exists / is processed

## Unindexed Paper Flow
When a user asks about a paper that is NOT in our system:

```
1. Agent checks PostgreSQL → NOT FOUND
2. Agent searches ArXiv API → FOUND match(es)
   - 1 high-confidence match → auto-trigger pipeline
   - Multiple matches → ask user to pick
   - 0 matches → ask for arxiv_id
3. Agent triggers Airflow pipeline → gets job_id
4. Agent streams interim answer from LLM general knowledge
5. Agent polls job status every 10 seconds via PostgreSQL
6. Pipeline completes → Agent runs RAG QA on new paper
7. Agent streams final grounded answer with citations
```

## Conversation Memory
- **Storage**: PostgreSQL `chat_sessions` table (JSONB messages)
- **Context window**: Last N messages (configurable, default 20)
- **Long conversations**: Summarize older messages with LLM
- **Paper tracking**: `paper_ids` field tracks papers discussed per session
- **Reference resolution**: "paper #2" resolves to paper from previous turn

## SSE Streaming Events
```
event: status      → "🔍 Searching ArXiv..."
event: tool_call   → {"tool": "arxiv_search", "input": {...}}
event: tool_result  → {"tool": "arxiv_search", "result": [...]}
event: status      → "⏳ Processing paper... Step 3/8"
event: text        → "According to Section 4.2 [1]..."
event: sources     → [{"chunk_id": ..., "section": ..., "score": ...}]
event: done        → stream complete
```

## Implementation Files (Phase 3)
```
src/agent/
├── __init__.py
├── agent.py              # Main agent orchestrator
├── planner.py            # Intent classification + plan generation
├── executor.py           # Tool execution + polling loop
├── verifier.py           # Grounding check
├── memory.py             # Conversation memory (PostgreSQL-backed)
└── tools/
    ├── __init__.py
    ├── arxiv_search.py   # ArXiv API search tool
    ├── hybrid_search.py  # OpenSearch hybrid search tool
    ├── paper_qa.py       # RAG QA tool (calls Phase 2 pipeline)
    ├── pipeline_trigger.py  # Trigger Airflow pipeline tool
    ├── check_status.py   # Poll job status tool
    └── paper_info.py     # Paper metadata lookup tool
```
