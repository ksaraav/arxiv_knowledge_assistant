# Phase 2 API Flows & Sequence Diagrams

## Overview

Phase 2 has 2 API flows:
1. **Hybrid Search** — User searches indexed papers (BM25 + kNN + RRF + Re-rank)
2. **RAG Question Answering** — User asks a question → grounded answer with citations

---

## Flow 1: Hybrid Search

```
POST /api/v1/search
Body: {"query": "self-attention mechanism", "arxiv_id": null, "top_k": 5, "search_type": "hybrid"}
```

### Sequence Diagram

```
┌──────┐       ┌──────────┐       ┌────────────┐       ┌──────────────┐       ┌───────────┐
│Client│       │ FastAPI  │       │ LLM Gateway│       │  OpenSearch  │       │ Re-Ranker │
│      │       │ /search  │       │ (Embedding)│       │              │       │ (BGE-v2)  │
└──┬───┘       └────┬─────┘       └─────┬──────┘       └──────┬───────┘       └─────┬─────┘
   │                │                    │                     │                     │
   │ POST /search   │                    │                     │                     │
   │ {query,top_k,  │                    │                     │                     │
   │  search_type}  │                    │                     │                     │
   │───────────────>│                    │                     │                     │
   │                │                    │                     │                     │
   │                │ 1. Validate request│                     │                     │
   │                │    (Pydantic)      │                     │                     │
   │                │                    │                     │                     │
   │                │─── [search_type    │                     │                     │
   │                │     == "hybrid"    │                     │                     │
   │                │     or "vector"]   │                     │                     │
   │                │                    │                     │                     │
   │                │ 2. Embed query     │                     │                     │
   │                │    text → vector   │                     │                     │
   │                │───────────────────>│                     │                     │
   │                │   query_vector     │                     │                     │
   │                │   [1536 floats]    │                     │                     │
   │                │<──────────────────│                     │                     │
   │                │                    │                     │                     │
   │                │─── [search_type == "hybrid"]             │                     │
   │                │                    │                     │                     │
   │                │ 3a. BM25 keyword   │                     │                     │
   │                │     search         │                     │                     │
   │                │     (top 20)       │                     │                     │
   │                │────────────────────────────────────────>│                     │
   │                │   bm25_hits        │                     │                     │
   │                │<───────────────────────────────────────│                     │
   │                │                    │                     │                     │
   │                │ 3b. kNN vector     │                     │                     │
   │                │     search         │                     │                     │
   │                │     (top 20)       │                     │                     │
   │                │────────────────────────────────────────>│                     │
   │                │   knn_hits         │                     │                     │
   │                │<───────────────────────────────────────│                     │
   │                │                    │                     │                     │
   │                │ 4. RRF Fusion      │                     │                     │
   │                │    BM25 weight=0.4 │                     │                     │
   │                │    Vec weight=0.6  │                     │                     │
   │                │    Merge & sort    │                     │                     │
   │                │    by combined     │                     │                     │
   │                │    score           │                     │                     │
   │                │                    │                     │                     │
   │                │ 5. Re-rank fused   │                     │                     │
   │                │    results with    │                     │                     │
   │                │    cross-encoder   │                     │                     │
   │                │────────────────────────────────────────────────────────────────>│
   │                │   (query, chunk)   │                     │                     │
   │                │   pairs scored     │                     │                     │
   │                │<──────────────────────────────────────────────────────────────│
   │                │                    │                     │                     │
   │                │ 6. Return top_k    │                     │                     │
   │                │    re-ranked       │                     │                     │
   │                │    results         │                     │                     │
   │                │                    │                     │                     │
   │ 200 OK         │                    │                     │                     │
   │ {results:[     │                    │                     │                     │
   │   {chunk_id,   │                    │                     │                     │
   │    arxiv_id,   │                    │                     │                     │
   │    paper_title,│                    │                     │                     │
   │    chunk_text, │                    │                     │                     │
   │    score},...], │                    │                     │                     │
   │  query, total} │                    │                     │                     │
   │<───────────────│                    │                     │                     │
   │                │                    │                     │                     │
```

### Search Mode Variants

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        Search Type Routing                             │
├─────────────────┬───────────────────────────────────────────────────────┤
│ search_type     │ Behavior                                             │
├─────────────────┼───────────────────────────────────────────────────────┤
│ "bm25"          │ BM25 keyword search only → re-rank → return          │
│                 │ (No embedding step needed)                            │
├─────────────────┼───────────────────────────────────────────────────────┤
│ "vector"        │ Embed query → kNN search only → re-rank → return     │
├─────────────────┼───────────────────────────────────────────────────────┤
│ "hybrid"        │ Embed query → BM25 + kNN → RRF fusion → re-rank     │
│ (default)       │ → return                                             │
└─────────────────┴───────────────────────────────────────────────────────┘
```

### Paper-Scoped Search

When `arxiv_id` is provided, both BM25 and kNN queries add a `term` filter:

```
┌──────┐       ┌──────────┐       ┌──────────────┐
│Client│       │ FastAPI  │       │  OpenSearch  │
└──┬───┘       └────┬─────┘       └──────┬───────┘
   │                │                     │
   │ POST /search   │                     │
   │ {query: "...", │                     │
   │  arxiv_id:     │                     │
   │  "1706.03762"} │                     │
   │───────────────>│                     │
   │                │                     │
   │                │ BM25 with filter:   │
   │                │ {"bool":{"must":[   │
   │                │   {"match":...},    │
   │                │   {"term":{         │
   │                │     "arxiv_id":     │
   │                │     "1706.03762"}}  │
   │                │ ]}}                 │
   │                │────────────────────>│
   │                │                     │
   │                │ kNN with filter:    │
   │                │ {"knn":{"embedding":│
   │                │   {"vector":[...],  │
   │                │    "filter":        │
   │                │     {"term":{       │
   │                │      "arxiv_id":    │
   │                │      "1706.03762"}} │
   │                │ }}}                 │
   │                │────────────────────>│
   │                │                     │
```

---

## Flow 2: RAG Question Answering

```
POST /api/v1/qa
Body: {"query": "How does the transformer handle long sequences?", "arxiv_id": "1706.03762", "top_k": 5}
```

### Sequence Diagram

```
┌──────┐       ┌──────────┐       ┌────────────┐     ┌──────────────┐     ┌───────────┐     ┌──────────┐
│Client│       │ FastAPI  │       │ LLM Gateway│     │  OpenSearch  │     │ Re-Ranker │     │ LLM (QA) │
│      │       │ /qa      │       │ (Embedding)│     │              │     │ (BGE-v2)  │     │ gpt-4o-  │
│      │       │          │       │            │     │              │     │           │     │ mini     │
└──┬───┘       └────┬─────┘       └─────┬──────┘     └──────┬───────┘     └─────┬─────┘     └────┬─────┘
   │                │                    │                   │                   │                │
   │ POST /qa       │                    │                   │                   │                │
   │ {query,        │                    │                   │                   │                │
   │  arxiv_id,     │                    │                   │                   │                │
   │  top_k}        │                    │                   │                   │                │
   │───────────────>│                    │                   │                   │                │
   │                │                    │                   │                   │                │
   │                │ 1. Validate request│                   │                   │                │
   │                │    (Pydantic)      │                   │                   │                │
   │                │                    │                   │                   │                │
   │                │ ╔═══════════════════════════════════════════════════╗       │                │
   │                │ ║  RETRIEVAL STAGE (same as Search Flow)           ║       │                │
   │                │ ╚═══════════════════════════════════════════════════╝       │                │
   │                │                    │                   │                   │                │
   │                │ 2. Embed query     │                   │                   │                │
   │                │───────────────────>│                   │                   │                │
   │                │   query_vector     │                   │                   │                │
   │                │<──────────────────│                   │                   │                │
   │                │                    │                   │                   │                │
   │                │ 3. Hybrid search   │                   │                   │                │
   │                │    (BM25 + kNN     │                   │                   │                │
   │                │     + RRF)         │                   │                   │                │
   │                │───────────────────────────────────────>│                   │                │
   │                │   fused_results    │                   │                   │                │
   │                │<──────────────────────────────────────│                   │                │
   │                │                    │                   │                   │                │
   │                │ 4. Re-rank →       │                   │                   │                │
   │                │    top_k chunks    │                   │                   │                │
   │                │───────────────────────────────────────────────────────────>│                │
   │                │   reranked[0:top_k]│                   │                   │                │
   │                │<─────────────────────────────────────────────────────────│                │
   │                │                    │                   │                   │                │
   │                │ ╔═══════════════════════════════════════════════════════════════════╗      │
   │                │ ║  GENERATION STAGE                                                ║      │
   │                │ ╚═══════════════════════════════════════════════════════════════════╝      │
   │                │                    │                   │                   │                │
   │                │ 5. Build RAG prompt│                   │                   │                │
   │                │    ┌──────────────────────────────────────────────────┐    │                │
   │                │    │ System: "Answer based ONLY on sources.          │    │                │
   │                │    │  Use [1],[2] citations. No hallucination."      │    │                │
   │                │    │                                                  │    │                │
   │                │    │ User: "Sources:                                  │    │                │
   │                │    │  [1] Paper: Attention Is All You Need            │    │                │
   │                │    │      (Section: Introduction)                     │    │                │
   │                │    │      Content: The dominant approach...           │    │                │
   │                │    │  [2] Paper: Attention Is All You Need            │    │                │
   │                │    │      (Section: Self-Attention)                   │    │                │
   │                │    │      Content: Self-attention relates...          │    │                │
   │                │    │                                                  │    │                │
   │                │    │  Question: How does the transformer handle...?   │    │                │
   │                │    │  Provide a grounded answer with citations:"      │    │                │
   │                │    └──────────────────────────────────────────────────┘    │                │
   │                │                    │                   │                   │                │
   │                │ 6. LLM generates   │                   │                   │                │
   │                │    grounded answer  │                   │                   │                │
   │                │───────────────────────────────────────────────────────────────────────────>│
   │                │                    │                   │                   │                │
   │                │   "According to Section 3.2 [1], the transformer                          │
   │                │    uses self-attention to relate different positions                       │
   │                │    of a sequence [2]..."                                                   │
   │                │   usage: {total_tokens: 850}                                              │
   │                │<─────────────────────────────────────────────────────────────────────────│
   │                │                    │                   │                   │                │
   │ 200 OK         │                    │                   │                   │                │
   │ {answer: "...",│                    │                   │                   │                │
   │  sources: [    │                    │                   │                   │                │
   │   {chunk_id,   │                    │                   │                   │                │
   │    arxiv_id,   │                    │                   │                   │                │
   │    chunk_text, │                    │                   │                   │                │
   │    score},...],│                    │                   │                   │                │
   │  model:        │                    │                   │                   │                │
   │   "azure_openai│                    │                   │                   │                │
   │    /gpt-4o-    │                    │                   │                   │                │
   │     mini",     │                    │                   │                   │                │
   │  tokens_used:  │                    │                   │                   │                │
   │   850}         │                    │                   │                   │                │
   │<───────────────│                    │                   │                   │                │
   │                │                    │                   │                   │                │
```

---

## Internal Component: RRF Fusion Detail

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    Reciprocal Rank Fusion (RRF)                             │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  BM25 Results (ranked):          kNN Results (ranked):                      │
│  ┌────┬──────────┬───────┐       ┌────┬──────────┬───────┐                  │
│  │Rank│ Doc ID   │ Score │       │Rank│ Doc ID   │ Score │                  │
│  ├────┼──────────┼───────┤       ├────┼──────────┼───────┤                  │
│  │ 1  │ chunk_A  │ 12.5  │       │ 1  │ chunk_C  │ 0.95  │                  │
│  │ 2  │ chunk_B  │ 10.2  │       │ 2  │ chunk_A  │ 0.91  │                  │
│  │ 3  │ chunk_C  │  8.1  │       │ 3  │ chunk_D  │ 0.88  │                  │
│  │ 4  │ chunk_D  │  6.3  │       │ 4  │ chunk_B  │ 0.82  │                  │
│  └────┴──────────┴───────┘       └────┴──────────┴───────┘                  │
│                                                                             │
│  RRF Formula: score(d) = Σ  weight_i / (k + rank_i)    where k = 60       │
│                                                                             │
│  BM25 weight = 0.4,  Vector weight = 0.6                                   │
│                                                                             │
│  ┌──────────┬──────────────────────┬──────────────────────┬───────────────┐  │
│  │ Doc ID   │ BM25 Contribution    │ Vector Contribution  │ Combined      │  │
│  ├──────────┼──────────────────────┼──────────────────────┼───────────────┤  │
│  │ chunk_A  │ 0.4/(60+1) = 0.00656 │ 0.6/(60+2) = 0.00968│ 0.01624       │  │
│  │ chunk_C  │ 0.4/(60+3) = 0.00635 │ 0.6/(60+1) = 0.00984│ 0.01619       │  │
│  │ chunk_B  │ 0.4/(60+2) = 0.00645 │ 0.6/(60+4) = 0.00938│ 0.01583       │  │
│  │ chunk_D  │ 0.4/(60+4) = 0.00625 │ 0.6/(60+3) = 0.00952│ 0.01577       │  │
│  └──────────┴──────────────────────┴──────────────────────┴───────────────┘  │
│                                                                             │
│  Final Ranking: chunk_A > chunk_C > chunk_B > chunk_D                       │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Internal Component: Re-Ranker Pipeline

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                     Cross-Encoder Re-Ranking                                │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  Input: query + top-20 RRF results                                          │
│                                                                             │
│  ┌─────────────────────────────────────────────────────────┐                │
│  │ BGE-reranker-v2-m3  (loaded once, cached singleton)     │                │
│  │                                                         │                │
│  │  For each (query, chunk_text) pair:                     │                │
│  │    ┌──────────────────────────────────────────────┐     │                │
│  │    │ [CLS] query [SEP] chunk_text [SEP]           │     │                │
│  │    │         ↓                                    │     │                │
│  │    │    Cross-Encoder Transformer                 │     │                │
│  │    │         ↓                                    │     │                │
│  │    │    Relevance Score: 0.0 → 1.0                │     │                │
│  │    └──────────────────────────────────────────────┘     │                │
│  └─────────────────────────────────────────────────────────┘                │
│                                                                             │
│  Scores:                                                                    │
│  ┌──────────┬───────────────┬────────────────┐                              │
│  │ Doc ID   │ RRF Score     │ Reranker Score  │                              │
│  ├──────────┼───────────────┼────────────────┤                              │
│  │ chunk_A  │ 0.01624       │ 0.92           │  ← stays #1                  │
│  │ chunk_C  │ 0.01619       │ 0.45           │  ← drops to #3               │
│  │ chunk_B  │ 0.01583       │ 0.88           │  ← rises to #2               │
│  │ chunk_D  │ 0.01577       │ 0.31           │  ← drops to #4               │
│  └──────────┴───────────────┴────────────────┘                              │
│                                                                             │
│  Output: top_k=5 by reranker score (replaces RRF score)                     │
│                                                                             │
│  Fallback: if model unavailable → return RRF results as-is                  │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Error Scenarios

```
┌──────┐       ┌──────────┐
│Client│       │ FastAPI  │
└──┬───┘       └────┬─────┘
   │                │
   │─── Empty query │
   │───────────────>│
   │ 422 Validation │
   │ {error:        │
   │  "query min    │
   │   length 1"}   │
   │<───────────────│
   │                │
   │─── Index not   │
   │    exists      │
   │───────────────>│
   │ 200 OK         │
   │ {results: [],  │
   │  total: 0}     │
   │<───────────────│
   │                │
   │─── OpenSearch  │
   │    down        │
   │───────────────>│
   │ 500 Internal   │
   │ {detail:       │
   │  "Search       │
   │   failed..."}  │
   │<───────────────│
   │                │
   │─── LLM down    │
   │    (QA only)   │
   │───────────────>│
   │ 500 Internal   │
   │ {detail:       │
   │  "Connection   │
   │   error"}      │
   │<───────────────│
   │                │
   │─── No sources  │
   │    found       │
   │    (QA only)   │
   │───────────────>│
   │ 200 OK         │
   │ {answer: "No   │
   │  relevant      │
   │  sources...",   │
   │  sources: [],   │
   │  model: "none"}│
   │<───────────────│
   │                │
```

---

## Query Rewriter (Optional Enhancement — used internally)

```
┌──────────┐       ┌────────────┐       ┌──────────┐
│ Search/  │       │   Query    │       │ LLM      │
│ QA API   │       │  Rewriter  │       │ (RAG_QA) │
└────┬─────┘       └─────┬──────┘       └────┬─────┘
     │                    │                   │
     │ rewrite_query(     │                   │
     │  "how does it      │                   │
     │   scale?",         │                   │
     │  paper_title=      │                   │
     │  "Attention...")   │                   │
     │───────────────────>│                   │
     │                    │                   │
     │                    │ System: "Rewrite  │
     │                    │  into 2-3 precise │
     │                    │  search queries"  │
     │                    │                   │
     │                    │ User: "Original:  │
     │                    │  how does it      │
     │                    │  scale?           │
     │                    │  Paper: Attention │
     │                    │  Is All You Need" │
     │                    │──────────────────>│
     │                    │                   │
     │                    │ "how does         │
     │                    │  transformer      │
     │                    │  self-attention   │
     │                    │  scale with       │
     │                    │  sequence length  │
     │                    │                   │
     │                    │  computational    │
     │                    │  complexity of    │
     │                    │  attention        │
     │                    │  mechanism"       │
     │                    │<─────────────────│
     │                    │                   │
     │ ["how does it      │                   │
     │   scale?",         │                   │
     │  "how does         │                   │
     │   transformer...", │                   │
     │  "computational    │                   │
     │   complexity..."]  │                   │
     │<──────────────────│                   │
     │                    │                   │
```

---

## Data Flow Summary

```
                         Phase 2: Retrieval Pipeline
┌─────────────────────────────────────────────────────────────────────────────┐
│                                                                             │
│   User Query                                                                │
│      │                                                                      │
│      ▼                                                                      │
│   ┌──────────────┐     ┌──────────────┐                                     │
│   │ Query        │────>│ Embed Query  │                                     │
│   │ (optional    │     │ (LLM Gateway │                                     │
│   │  rewrite)    │     │  → 1536d)    │                                     │
│   └──────────────┘     └──────┬───────┘                                     │
│                               │                                             │
│                    ┌──────────┴──────────┐                                   │
│                    ▼                     ▼                                   │
│              ┌──────────┐         ┌──────────┐                              │
│              │  BM25    │         │   kNN    │                              │
│              │ Keyword  │         │  Vector  │                              │
│              │ Search   │         │  Search  │                              │
│              └─────┬────┘         └────┬─────┘                              │
│                    │                   │                                     │
│                    └─────────┬─────────┘                                     │
│                              ▼                                              │
│                    ┌──────────────────┐                                      │
│                    │    RRF Fusion    │                                      │
│                    │  (BM25=0.4,     │                                      │
│                    │   Vec=0.6)      │                                      │
│                    └────────┬─────────┘                                      │
│                             ▼                                               │
│                    ┌──────────────────┐                                      │
│                    │   Re-Ranker      │                                      │
│                    │ (BGE cross-      │                                      │
│                    │  encoder)        │                                      │
│                    │  20 → top 5      │                                      │
│                    └────────┬─────────┘                                      │
│                             │                                               │
│               ┌─────────────┴──────────────┐                                │
│               ▼                            ▼                                │
│     ┌──────────────────┐        ┌──────────────────┐                        │
│     │  /api/v1/search  │        │   /api/v1/qa     │                        │
│     │  Return ranked   │        │  RAG Generation  │                        │
│     │  chunks          │        │  (grounded answer │                        │
│     │                  │        │   with [1],[2]    │                        │
│     │                  │        │   citations)      │                        │
│     └──────────────────┘        └──────────────────┘                        │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```
