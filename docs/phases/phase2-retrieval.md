# Phase 2: Retrieval Pipeline (RAG)

## Status: NOT STARTED

## Goal
Given a query (optionally scoped to a paper), retrieve relevant chunks using hybrid search, re-rank them, and generate a grounded answer with citations.

## Prerequisites
- Phase 1 complete (papers indexed in OpenSearch with embeddings)
- At least one paper processed and indexed

## Tasks

### 2.1 Hybrid Search — `src/retrieval/search.py`
- [ ] BM25 keyword search on `chunk_text` field
- [ ] kNN vector search on `embedding` field
- [ ] Hybrid search combining both via OpenSearch hybrid query
- [ ] RRF (Reciprocal Rank Fusion) for score combination
  - Configurable weights: BM25=0.4, Vector=0.6 (from RetrievalSettings)
- [ ] Support filtering by: arxiv_id, chunk_type, categories
- [ ] Configurable top_k (default: 20 for initial retrieval)
- [ ] Return `SearchResult` Pydantic models with scores

### 2.2 Query Rewriter — `src/retrieval/query.py`
- [ ] LLM rewrites user query for better retrieval
- [ ] Handles: follow-up questions, ambiguous terms, abbreviations
- [ ] Uses chat history context when available
- [ ] Example: "how does it scale?" → "how does transformer self-attention scale with sequence length?"
- [ ] Generates 2-3 query variations for broader recall

### 2.3 Re-Ranker — `src/retrieval/reranker.py`
- [ ] Load BGE-reranker-v2-m3 model (cached, load once via singleton)
- [ ] Cross-encoder scoring: (query, chunk) → relevance score
- [ ] Re-rank hybrid search results → final top-K (default: 5)
- [ ] Configurable: swap to Cohere Rerank or other models via config
- [ ] Fallback: if reranker unavailable, return hybrid results as-is

### 2.4 RAG QA Chain — `src/retrieval/rag.py`
- [ ] Takes query + retrieved+reranked chunks
- [ ] LLM generates grounded answer with inline citations
- [ ] Citation format: "According to Section 3.2 [1]..."
- [ ] Source attribution in response metadata
- [ ] Uses configurable model (RAG_QA_MODEL/RAG_QA_PROVIDER)
- [ ] System prompt ensures grounding — no hallucination beyond sources

### 2.5 Search API — `src/api/v1/search.py`
- [ ] POST `/api/v1/search` — hybrid search with optional paper scope
  - Input: query, arxiv_id (optional), top_k, search_type (hybrid/bm25/vector)
  - Output: ranked results with scores
- [ ] GET `/api/v1/arxiv/search?q=...` — pass-through to ArXiv API

### 2.6 QA API — `src/api/v1/qa.py`
- [ ] POST `/api/v1/qa` — RAG question answering
  - Input: query, arxiv_id (optional), top_k
  - Output: answer, sources, model, tokens_used

### 2.7 Tests
- [ ] Unit: each search mode (bm25, vector, hybrid) with mock OpenSearch
- [ ] Unit: reranker scoring with known inputs
- [ ] Unit: RAG chain with mock LLM
- [ ] Integration: search returns relevant chunks for known queries
- [ ] Integration: QA endpoint returns grounded answers
- [ ] Quality: known queries → expected chunks in top-5

## Completion Criteria
- [ ] Hybrid search returns relevant chunks for test queries
- [ ] Re-ranker improves result quality (top-5 more relevant than without)
- [ ] RAG QA generates answers grounded in retrieved chunks
- [ ] Citations reference actual source sections
- [ ] API endpoints work correctly
- [ ] All tests pass
