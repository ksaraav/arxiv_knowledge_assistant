# Phase 1 API Flows & Sequence Diagrams

## Overview

Phase 1 has 4 distinct flows:
1. **Pipeline Trigger** — User submits arxiv_id → pipeline starts
2. **Pipeline Status** — User polls job progress
3. **Paper Browse** — User lists/views processed papers
4. **Airflow Pipeline** — Internal processing (download → index)

---

## Flow 1: Trigger Pipeline

```
POST /api/v1/pipeline/trigger
Body: {"arxiv_id": "1706.03762", "force": false}
```

### Sequence Diagram

```
┌──────┐          ┌──────────┐          ┌────────────┐        ┌──────────┐        ┌─────────┐
│Client│          │ FastAPI  │          │ PostgreSQL │        │ Airflow  │        │ ArXiv   │
│      │          │ /pipeline│          │            │        │ API      │        │ API     │
└──┬───┘          └────┬─────┘          └─────┬──────┘        └────┬─────┘        └────┬────┘
   │                   │                      │                    │                   │
   │ POST /trigger     │                      │                    │                   │
   │ {arxiv_id,force}  │                      │                    │                   │
   │──────────────────>│                      │                    │                   │
   │                   │                      │                    │                   │
   │                   │ 1. Validate arxiv_id │                    │                   │
   │                   │    (regex check)     │                    │                   │
   │                   │                      │                    │                   │
   │                   │ 2. SELECT paper      │                    │                   │
   │                   │    WHERE arxiv_id=?  │                    │                   │
   │                   │─────────────────────>│                    │                   │
   │                   │    paper or null     │                    │                   │
   │                   │<─────────────────────│                    │                   │
   │                   │                      │                    │                   │
   │                   │─── [if paper exists  │                    │                   │
   │                   │     & status=completed                    │                   │
   │                   │     & force=false]   │                    │                   │
   │                   │                      │                    │                   │
   │  200 already_done │                      │                    │                   │
   │  {status:         │                      │                    │                   │
   │   "already_       │                      │                    │                   │
   │    completed"}    │                      │                    │                   │
   │<──────────────────│                      │                    │                   │
   │                   │                      │                    │                   │
   │                   │─── [if paper exists  │                    │                   │
   │                   │     & status=processing]                  │                   │
   │                   │                      │                    │                   │
   │  409 conflict     │                      │                    │                   │
   │  {error:          │                      │                    │                   │
   │   "already_       │                      │                    │                   │
   │    processing"}   │                      │                    │                   │
   │<──────────────────│                      │                    │                   │
   │                   │                      │                    │                   │
   │                   │─── [if new paper     │                    │                   │
   │                   │     or force=true]   │                    │                   │
   │                   │                      │                    │                   │
   │                   │ 3. Validate arxiv_id │                    │                   │
   │                   │    exists on ArXiv   │                    │                   │
   │                   │───────────────────────────────────────────────────────────────>│
   │                   │                      │                    │   metadata        │
   │                   │<──────────────────────────────────────────────────────────────│
   │                   │                      │                    │                   │
   │                   │ 4. INSERT/UPDATE     │                    │                   │
   │                   │    paper (status=    │                    │                   │
   │                   │    pending)          │                    │                   │
   │                   │─────────────────────>│                    │                   │
   │                   │    paper_id          │                    │                   │
   │                   │<─────────────────────│                    │                   │
   │                   │                      │                    │                   │
   │                   │ 5. INSERT job        │                    │                   │
   │                   │    (status=queued)   │                    │                   │
   │                   │─────────────────────>│                    │                   │
   │                   │    job_id            │                    │                   │
   │                   │<─────────────────────│                    │                   │
   │                   │                      │                    │                   │
   │                   │ 6. Trigger DAG       │                    │                   │
   │                   │    arxiv_paper_      │                    │                   │
   │                   │    processor         │                    │                   │
   │                   │    conf={arxiv_id,   │                    │                   │
   │                   │     job_id,paper_id} │                    │                   │
   │                   │──────────────────────────────────────────>│                   │
   │                   │                      │                    │                   │
   │                   │                      │   dag_run_id       │                   │
   │                   │<─────────────────────────────────────────│                   │
   │                   │                      │                    │                   │
   │                   │ 7. UPDATE job SET    │                    │                   │
   │                   │    airflow_run_id    │                    │                   │
   │                   │─────────────────────>│                    │                   │
   │                   │                      │                    │                   │
   │  201 created      │                      │                    │                   │
   │  {job_id,         │                      │                    │                   │
   │   arxiv_id,       │                      │                    │                   │
   │   status:"queued"}│                      │                    │                   │
   │<──────────────────│                      │                    │                   │
   │                   │                      │                    │                   │
```

### Decision Points

```
                        ┌─────────────────────────┐
                        │  POST /pipeline/trigger  │
                        │  {arxiv_id, force}       │
                        └────────────┬────────────┘
                                     │
                        ┌────────────▼────────────┐
                        │  Validate arxiv_id      │
                        │  regex: \d{4}\.\d{4,5}  │
                        └────────────┬────────────┘
                                     │
                              ┌──────▼──────┐
                              │ Valid?      │
                              └──┬──────┬───┘
                           No   │      │  Yes
                    ┌───────────▼┐  ┌──▼──────────────┐
                    │ 400 Bad    │  │ Query DB for     │
                    │ Request    │  │ existing paper   │
                    └────────────┘  └──┬──────────────┘
                                       │
                              ┌────────▼────────┐
                              │ Paper exists?   │
                              └──┬──────────┬───┘
                           No   │          │  Yes
                    ┌───────────▼┐    ┌────▼──────────────┐
                    │ Validate   │    │ status=completed  │
                    │ on ArXiv   │    │ && force=false?   │
                    │ API        │    └──┬─────────────┬──┘
                    └───┬────────┘ Yes  │             │  No
                        │    ┌──────────▼──┐    ┌─────▼────────────┐
                  ┌─────▼┐   │ 200 already │    │ status=          │
                  │Found?│   │ completed   │    │ processing?      │
                  └┬───┬─┘   └─────────────┘    └──┬────────────┬──┘
              No   │   │ Yes                  Yes  │            │  No
         ┌─────────▼┐ │                  ┌─────────▼──┐   ┌────▼────────┐
         │ 404 Not  │ │                  │ 409 already│   │ Reset paper │
         │ found on │ │                  │ processing │   │ status=     │
         │ ArXiv    │ │                  └────────────┘   │ pending     │
         └──────────┘ │                                   │ (force=true │
                      │                                   │  or failed) │
                      │                                   └──────┬──────┘
                      │                                          │
                      └──────────────────┬───────────────────────┘
                                         │
                            ┌────────────▼────────────┐
                            │ Create paper record     │
                            │ Create job record       │
                            │ Trigger Airflow DAG     │
                            │ Return 201 {job_id}     │
                            └─────────────────────────┘
```

---

## Flow 2: Check Pipeline Status

```
GET /api/v1/pipeline/status/{job_id}
```

### Sequence Diagram

```
┌──────┐          ┌──────────┐          ┌────────────┐
│Client│          │ FastAPI  │          │ PostgreSQL │
│      │          │ /pipeline│          │            │
└──┬───┘          └────┬─────┘          └─────┬──────┘
   │                   │                      │
   │ GET /status/42    │                      │
   │──────────────────>│                      │
   │                   │                      │
   │                   │ SELECT j.*, p.arxiv_id
   │                   │ FROM jobs j           │
   │                   │ JOIN papers p          │
   │                   │ WHERE j.id = 42       │
   │                   │─────────────────────>│
   │                   │                      │
   │                   │   job + paper data   │
   │                   │<─────────────────────│
   │                   │                      │
   │                   │─── [if job not found]│
   │  404 not found    │                      │
   │<──────────────────│                      │
   │                   │                      │
   │                   │─── [if job found]    │
   │  200 OK           │                      │
   │  {job_id: 42,     │                      │
   │   arxiv_id:       │                      │
   │    "1706.03762",  │                      │
   │   status:         │                      │
   │    "running",     │                      │
   │   current_step:   │                      │
   │    "analyze_      │                      │
   │     figures",     │                      │
   │   total_steps: 8, │                      │
   │   error: null,    │                      │
   │   started_at:     │                      │
   │    "...",         │                      │
   │   completed_at:   │                      │
   │    null}          │                      │
   │<──────────────────│                      │
   │                   │                      │
```

### Client Polling Pattern (for future Agent use)

```
┌──────┐          ┌──────────┐
│Client│          │ FastAPI  │
└──┬───┘          └────┬─────┘
   │                   │
   │ POST /trigger     │
   │──────────────────>│
   │ 201 {job_id: 42}  │
   │<──────────────────│
   │                   │
   │ GET /status/42    │           ┐
   │──────────────────>│           │
   │ {status: "queued"}│           │
   │<──────────────────│           │
   │                   │           │
   │ ⏳ wait 10s       │           │  Polling
   │                   │           │  Loop
   │ GET /status/42    │           │
   │──────────────────>│           │
   │ {status:"running",│           │
   │  step:"extract_   │           │
   │       text"}      │           │
   │<──────────────────│           │
   │                   │           │
   │ ⏳ wait 10s       │           │
   │                   │           │
   │ GET /status/42    │           │
   │──────────────────>│           │
   │ {status:          │           │
   │  "completed"}     │           │
   │<──────────────────│           ┘
   │                   │
   │ GET /papers/      │
   │  1706.03762       │
   │──────────────────>│
   │ {paper details}   │
   │<──────────────────│
   │                   │
```

---

## Flow 3: List Jobs

```
GET /api/v1/pipeline/jobs?page=1&page_size=10&status=running
```

### Sequence Diagram

```
┌──────┐          ┌──────────┐          ┌────────────┐
│Client│          │ FastAPI  │          │ PostgreSQL │
│      │          │ /pipeline│          │            │
└──┬───┘          └────┬─────┘          └─────┬──────┘
   │                   │                      │
   │ GET /jobs?        │                      │
   │  page=1&          │                      │
   │  status=running   │                      │
   │──────────────────>│                      │
   │                   │                      │
   │                   │ SELECT j.*, p.arxiv_id,
   │                   │        p.title        │
   │                   │ FROM jobs j           │
   │                   │ JOIN papers p          │
   │                   │ WHERE j.status=?      │
   │                   │ ORDER BY created_at   │
   │                   │ LIMIT 10 OFFSET 0     │
   │                   │─────────────────────>│
   │                   │                      │
   │                   │ SELECT COUNT(*)       │
   │                   │ FROM jobs             │
   │                   │ WHERE status=?        │
   │                   │─────────────────────>│
   │                   │                      │
   │  200 OK           │                      │
   │  {jobs: [...],    │                      │
   │   total: 5,       │                      │
   │   page: 1,        │                      │
   │   page_size: 10}  │                      │
   │<──────────────────│                      │
   │                   │                      │
```

---

## Flow 4: Browse Papers

```
GET /api/v1/papers
GET /api/v1/papers/{arxiv_id}
GET /api/v1/papers/{arxiv_id}/chunks
DELETE /api/v1/papers/{arxiv_id}
```

### List Papers

```
┌──────┐          ┌──────────┐          ┌────────────┐
│Client│          │ FastAPI  │          │ PostgreSQL │
│      │          │ /papers  │          │            │
└──┬───┘          └────┬─────┘          └─────┬──────┘
   │                   │                      │
   │ GET /papers?      │                      │
   │  page=1&          │                      │
   │  status=completed │                      │
   │──────────────────>│                      │
   │                   │                      │
   │                   │ SELECT p.*,           │
   │                   │   COUNT(c.id) as      │
   │                   │    chunk_count,       │
   │                   │   COUNT(f.id) as      │
   │                   │    figure_count       │
   │                   │ FROM papers p         │
   │                   │ LEFT JOIN chunks c    │
   │                   │ LEFT JOIN             │
   │                   │  figure_analyses f    │
   │                   │ WHERE status=?        │
   │                   │ GROUP BY p.id         │
   │                   │ LIMIT 10 OFFSET 0     │
   │                   │─────────────────────>│
   │                   │                      │
   │  200 OK           │                      │
   │  {papers: [       │                      │
   │    {arxiv_id,     │                      │
   │     title,        │                      │
   │     authors,      │                      │
   │     status,       │                      │
   │     chunk_count,  │                      │
   │     figure_count} │                      │
   │   ],              │                      │
   │   total: 25,      │                      │
   │   page: 1}        │                      │
   │<──────────────────│                      │
   │                   │                      │
```

### Get Paper Detail

```
┌──────┐          ┌──────────┐          ┌────────────┐
│Client│          │ FastAPI  │          │ PostgreSQL │
│      │          │ /papers  │          │            │
└──┬───┘          └────┬─────┘          └─────┬──────┘
   │                   │                      │
   │ GET /papers/      │                      │
   │  1706.03762       │                      │
   │──────────────────>│                      │
   │                   │                      │
   │                   │ SELECT p.*            │
   │                   │ FROM papers           │
   │                   │ WHERE arxiv_id=?      │
   │                   │─────────────────────>│
   │                   │                      │
   │                   │ SELECT COUNT(*)       │
   │                   │ FROM chunks           │
   │                   │ WHERE paper_id=?      │
   │                   │─────────────────────>│
   │                   │                      │
   │                   │ SELECT COUNT(*)       │
   │                   │ FROM figure_analyses  │
   │                   │ WHERE paper_id=?      │
   │                   │─────────────────────>│
   │                   │                      │
   │  200 OK           │                      │
   │  {arxiv_id,       │                      │
   │   title,          │                      │
   │   authors,        │                      │
   │   abstract,       │                      │
   │   markdown_       │                      │
   │    content,       │                      │
   │   chunk_count: 45,│                      │
   │   figure_count: 8}│                      │
   │<──────────────────│                      │
   │                   │                      │
```

### Get Paper Chunks

```
┌──────┐          ┌──────────┐          ┌────────────┐
│Client│          │ FastAPI  │          │ PostgreSQL │
│      │          │ /papers  │          │            │
└──┬───┘          └────┬─────┘          └─────┬──────┘
   │                   │                      │
   │ GET /papers/      │                      │
   │  1706.03762/      │                      │
   │  chunks?          │                      │
   │  chunk_type=text  │                      │
   │──────────────────>│                      │
   │                   │                      │
   │                   │ SELECT p.id           │
   │                   │ FROM papers           │
   │                   │ WHERE arxiv_id=?      │
   │                   │─────────────────────>│
   │                   │                      │
   │                   │ SELECT c.*            │
   │                   │ FROM chunks c         │
   │                   │ WHERE paper_id=?      │
   │                   │  AND chunk_type=?     │
   │                   │ ORDER BY chunk_index  │
   │                   │─────────────────────>│
   │                   │                      │
   │  200 OK           │                      │
   │  {chunks: [       │                      │
   │    {chunk_index,  │                      │
   │     chunk_text,   │                      │
   │     chunk_type,   │                      │
   │     section_title,│                      │
   │     page_num}     │                      │
   │   ],              │                      │
   │   total: 45}      │                      │
   │<──────────────────│                      │
   │                   │                      │
```

### Delete Paper

```
┌──────┐          ┌──────────┐          ┌────────────┐        ┌────────────┐
│Client│          │ FastAPI  │          │ PostgreSQL │        │ OpenSearch │
│      │          │ /papers  │          │            │        │            │
└──┬───┘          └────┬─────┘          └─────┬──────┘        └─────┬──────┘
   │                   │                      │                     │
   │ DELETE /papers/   │                      │                     │
   │  1706.03762       │                      │                     │
   │──────────────────>│                      │                     │
   │                   │                      │                     │
   │                   │ SELECT p.id           │                     │
   │                   │ FROM papers           │                     │
   │                   │ WHERE arxiv_id=?      │                     │
   │                   │─────────────────────>│                     │
   │                   │                      │                     │
   │                   │─── [not found]       │                     │
   │  404 not found    │                      │                     │
   │<──────────────────│                      │                     │
   │                   │                      │                     │
   │                   │─── [found]           │                     │
   │                   │                      │                     │
   │                   │ SELECT opensearch_id  │                     │
   │                   │ FROM chunks           │                     │
   │                   │ WHERE paper_id=?      │                     │
   │                   │─────────────────────>│                     │
   │                   │                      │                     │
   │                   │ DELETE FROM           │                     │
   │                   │  arxiv_chunks         │                     │
   │                   │  WHERE arxiv_id=?     │                     │
   │                   │────────────────────────────────────────────>│
   │                   │                      │                     │
   │                   │ DELETE FROM chunks    │                     │
   │                   │ WHERE paper_id=?      │                     │
   │                   │ (cascade: figures,    │                     │
   │                   │  jobs also deleted)   │                     │
   │                   │─────────────────────>│                     │
   │                   │                      │                     │
   │                   │ DELETE FROM papers    │                     │
   │                   │ WHERE id=?            │                     │
   │                   │─────────────────────>│                     │
   │                   │                      │                     │
   │                   │ Delete files from     │                     │
   │                   │ volume (optional)     │                     │
   │                   │                      │                     │
   │  200 OK           │                      │                     │
   │  {message:        │                      │                     │
   │   "deleted"}      │                      │                     │
   │<──────────────────│                      │                     │
   │                   │                      │                     │
```

---

## Flow 5: Airflow Pipeline (Internal)

This is the core processing flow triggered by Flow 1.

### Full Pipeline Sequence

```
┌─────────┐    ┌────────────┐    ┌──────────┐    ┌────────────┐    ┌──────────┐    ┌─────────┐
│ Airflow │    │ PostgreSQL │    │  Volume  │    │   ArXiv    │    │Vision LLM│    │OpenSearch│
│ DAG     │    │            │    │ (files)  │    │   API      │    │(Gateway) │    │          │
└────┬────┘    └─────┬──────┘    └────┬─────┘    └─────┬──────┘    └────┬─────┘    └────┬─────┘
     │               │               │                 │                │               │
     │ ═══════════════════════════════════════════════════════════════════════════════════
     │ STEP 1: CHECK CACHE
     │ ═══════════════════════════════════════════════════════════════════════════════════
     │               │               │                 │                │               │
     │ SELECT paper  │               │                 │                │               │
     │ WHERE arxiv_id│               │                 │                │               │
     │ AND status=   │               │                 │                │               │
     │  completed    │               │                 │                │               │
     │──────────────>│               │                 │                │               │
     │  result       │               │                 │                │               │
     │<──────────────│               │                 │                │               │
     │               │               │                 │                │               │
     │─[cached &     │               │                 │                │               │
     │  !force]──> SKIP (BranchOperator → end)         │                │               │
     │               │               │                 │                │               │
     │ ═══════════════════════════════════════════════════════════════════════════════════
     │ STEP 2: DOWNLOAD PDF
     │ ═══════════════════════════════════════════════════════════════════════════════════
     │               │               │                 │                │               │
     │ UPDATE job    │               │                 │                │               │
     │ SET step=     │               │                 │                │               │
     │  download_pdf │               │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │ Check PDF     │               │                 │                │               │
     │ exists?       │               │                 │                │               │
     │───────────────────────────────>│                 │                │               │
     │               │               │                 │                │               │
     │─[exists]──> skip download     │                 │                │               │
     │               │               │                 │                │               │
     │─[!exists]──> GET /pdf/{id}    │                 │                │               │
     │───────────────────────────────────────────────>│                │               │
     │               │               │    PDF bytes    │                │               │
     │<──────────────────────────────────────────────│                │               │
     │               │               │                 │                │               │
     │ Save PDF      │               │                 │                │               │
     │───────────────────────────────>│                 │                │               │
     │               │  {arxiv_id}.pdf                 │                │               │
     │               │               │                 │                │               │
     │ UPDATE paper  │               │                 │                │               │
     │ SET status=   │               │                 │                │               │
     │  processing,  │               │                 │                │               │
     │ title,authors │               │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │ XCom push:    │               │                 │                │               │
     │ pdf_path      │               │                 │                │               │
     │               │               │                 │                │               │
     │ ═══════════════════════════════════════════════════════════════════════════════════
     │ STEP 3: EXTRACT TEXT
     │ ═══════════════════════════════════════════════════════════════════════════════════
     │               │               │                 │                │               │
     │ UPDATE job    │               │                 │                │               │
     │ SET step=     │               │                 │                │               │
     │  extract_text │               │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │ Check paper.  │               │                 │                │               │
     │ markdown_     │               │                 │                │               │
     │ content?      │               │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │─[exists]──> skip extraction   │                 │                │               │
     │               │               │                 │                │               │
     │─[null]─> Read PDF             │                 │                │               │
     │───────────────────────────────>│                 │                │               │
     │               │               │                 │                │               │
     │ PyMuPDF4LLM   │               │                 │                │               │
     │ to_markdown()  │               │                 │                │               │
     │               │               │                 │                │               │
     │ UPDATE paper  │               │                 │                │               │
     │ SET markdown_ │               │                 │                │               │
     │ content=...   │               │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │ ═══════════════════════════════════════════════════════════════════════════════════
     │ STEP 4 & 5: EXTRACT + ANALYZE FIGURES  (parallel with STEP 6)
     │ ═══════════════════════════════════════════════════════════════════════════════════
     │               │               │                 │                │               │
     │ UPDATE job    │               │                 │                │               │
     │ SET step=     │               │                 │                │               │
     │ extract_figures│              │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │ Check figure_ │               │                 │                │               │
     │ analyses WHERE│               │                 │                │               │
     │ paper_id=?    │               │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │─[all exist]──> skip extraction│                 │                │               │
     │               │               │                 │                │               │
     │─[none/partial]                │                 │                │               │
     │               │               │                 │                │               │
     │ Read PDF, extract images      │                 │                │               │
     │───────────────────────────────>│                 │                │               │
     │               │               │                 │                │               │
     │ For EACH figure:              │                 │                │               │
     │ ┌─────────────────────────────────────────────────────────────┐ │               │
     │ │ Save image   │              │                 │              │ │               │
     │ │──────────────────────────────>│                │              │ │               │
     │ │              │               │                │              │ │               │
     │ │ INSERT       │               │                │              │ │               │
     │ │ figure_analysis              │                │              │ │               │
     │ │ (analysis=   │               │                │              │ │               │
     │ │  NULL)       │               │                │              │ │               │
     │ │─────────────>│               │                │              │ │               │
     │ └─────────────────────────────────────────────────────────────┘ │               │
     │               │               │                 │                │               │
     │ UPDATE job    │               │                 │                │               │
     │ SET step=     │               │                 │                │               │
     │ analyze_figures               │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │ SELECT WHERE  │               │                 │                │               │
     │ analysis IS   │               │                 │                │               │
     │ NULL          │               │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │ For EACH unanalyzed figure:   │                 │                │               │
     │ ┌─────────────────────────────────────────────────────────────┐ │               │
     │ │ Read image   │              │                 │              │ │               │
     │ │──────────────────────────────>│                │              │ │               │
     │ │              │               │                │              │ │               │
     │ │ Vision LLM   │              │                 │              │ │               │
     │ │ analyze(img,  │             │                 │              │ │               │
     │ │  caption,     │             │                 │              │ │               │
     │ │  context)     │             │                 │              │ │               │
     │ │──────────────────────────────────────────────────────────>│ │ │               │
     │ │              │               │                │   description│ │               │
     │ │<─────────────────────────────────────────────────────────│ │ │               │
     │ │              │               │                │              │ │               │
     │ │ UPDATE figure│               │                │              │ │               │
     │ │ SET analysis=│               │                │              │ │               │
     │ │  description │               │                │              │ │               │
     │ │─────────────>│  ← commit per figure (checkpoint!)           │ │               │
     │ └─────────────────────────────────────────────────────────────┘ │               │
     │               │               │                 │                │               │
     │ ═══════════════════════════════════════════════════════════════════════════════════
     │ STEP 6: CONVERT EQUATIONS  (parallel with STEP 4&5)
     │ ═══════════════════════════════════════════════════════════════════════════════════
     │               │               │                 │                │               │
     │ (runs in parallel with figure extraction/analysis)              │               │
     │ Regex find LaTeX → LLM describe → keep both                    │               │
     │               │               │                 │                │               │
     │ ═══════════════════════════════════════════════════════════════════════════════════
     │ STEP 7: MERGE CONTENT (inline figure descriptions)
     │ ═══════════════════════════════════════════════════════════════════════════════════
     │               │               │                 │                │               │
     │ UPDATE job    │               │                 │                │               │
     │ SET step=     │               │                 │                │               │
     │  merge_content│               │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │ Read markdown │               │                 │                │               │
     │ from paper    │               │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │ Read figure   │               │                 │                │               │
     │ analyses      │               │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │ REPLACE image │               │                 │                │               │
     │ placeholders  │               │                 │                │               │
     │ with inline   │               │                 │                │               │
     │ descriptions  │               │                 │                │               │
     │ (at exact     │               │                 │                │               │
     │  position)    │               │                 │                │               │
     │               │               │                 │                │               │
     │ UPDATE paper  │               │                 │                │               │
     │ SET markdown_ │               │                 │                │               │
     │ content=      │               │                 │                │               │
     │ enriched_md   │               │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │ ═══════════════════════════════════════════════════════════════════════════════════
     │ STEP 8: CHUNK TEXT
     │ ═══════════════════════════════════════════════════════════════════════════════════
     │               │               │                 │                │               │
     │ UPDATE job    │               │                 │                │               │
     │ SET step=     │               │                 │                │               │
     │  chunk_text   │               │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │ Check chunks  │               │                 │                │               │
     │ WHERE paper_id│               │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │─[exist]──> skip chunking      │                 │                │               │
     │               │               │                 │                │               │
     │─[none]──> Section-aware chunking                │                │               │
     │  Parse headings, split by     │                 │                │               │
     │  500-1000 tokens, 100 overlap │                 │                │               │
     │  Abstract=separate chunk      │                 │                │               │
     │               │               │                 │                │               │
     │ INSERT chunks │               │                 │                │               │
     │ (batch)       │               │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │ ═══════════════════════════════════════════════════════════════════════════════════
     │ STEP 9: EMBED CHUNKS
     │ ═══════════════════════════════════════════════════════════════════════════════════
     │               │               │                 │                │               │
     │ UPDATE job    │               │                 │                │               │
     │ SET step=     │               │                 │                │               │
     │  embed_chunks │               │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │ SELECT chunks │               │                 │                │               │
     │ WHERE paper_id│               │                 │                │               │
     │ AND opensearch│               │                 │                │               │
     │ _id IS NULL   │               │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │─[none]──> all embedded, skip  │                 │                │               │
     │               │               │                 │                │               │
     │─[has null]──> Generate embeddings (batch 100)   │                │               │
     │               │               │                 │                │               │
     │ ═══════════════════════════════════════════════════════════════════════════════════
     │ STEP 10: INDEX OPENSEARCH
     │ ═══════════════════════════════════════════════════════════════════════════════════
     │               │               │                 │                │               │
     │ UPDATE job    │               │                 │                │               │
     │ SET step=     │               │                 │                │               │
     │ index_opensearch              │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │ Create index  │               │                 │                │               │
     │ if not exists │               │                 │                │               │
     │──────────────────────────────────────────────────────────────────────────────────>│
     │               │               │                 │                │               │
     │ Bulk index    │               │                 │                │               │
     │ chunks with   │               │                 │                │               │
     │ vectors       │               │                 │                │               │
     │ (doc_id =     │               │                 │                │               │
     │  chunk UUID   │               │                 │                │               │
     │  = upsert)    │               │                 │                │               │
     │──────────────────────────────────────────────────────────────────────────────────>│
     │               │               │                 │                │               │
     │ UPDATE chunks │               │                 │                │               │
     │ SET opensearch│               │                 │                │               │
     │ _id = doc_ids │               │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │ ═══════════════════════════════════════════════════════════════════════════════════
     │ STEP 11: FINALIZE
     │ ═══════════════════════════════════════════════════════════════════════════════════
     │               │               │                 │                │               │
     │ UPDATE paper  │               │                 │                │               │
     │ SET status=   │               │                 │                │               │
     │  completed    │               │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │ UPDATE job    │               │                 │                │               │
     │ SET status=   │               │                 │                │               │
     │  completed,   │               │                 │                │               │
     │ completed_at= │               │                 │                │               │
     │  now()        │               │                 │                │               │
     │──────────────>│               │                 │                │               │
     │               │               │                 │                │               │
     │ ✅ DONE       │               │                 │                │               │
     │               │               │                 │                │               │
```

---

## Flow 6: End-to-End User Journey

Complete flow from user request to viewing results.

```
┌──────┐          ┌──────────┐          ┌─────────┐          ┌────────────┐
│User  │          │ FastAPI  │          │ Airflow │          │ PostgreSQL │
│      │          │          │          │         │          │ +OpenSearch │
└──┬───┘          └────┬─────┘          └────┬────┘          └─────┬──────┘
   │                   │                     │                     │
   │ 1. POST /pipeline/trigger               │                     │
   │   {arxiv_id: "1706.03762"}              │                     │
   │──────────────────>│                     │                     │
   │                   │                     │                     │
   │                   │ Validate + create   │                     │
   │                   │ job + trigger DAG   │                     │
   │                   │────────────────────>│                     │
   │                   │                     │                     │
   │ {job_id: 42,      │                     │                     │
   │  status: "queued"}│                     │                     │
   │<──────────────────│                     │                     │
   │                   │                     │                     │
   │                   │                     │ Pipeline runs...    │
   │                   │                     │ download → extract  │
   │                   │                     │ → figures → merge   │
   │                   │                     │ → chunk → embed     │
   │                   │                     │ → index             │
   │                   │                     │────────────────────>│
   │                   │                     │                     │
   │ 2. GET /pipeline/status/42              │                     │
   │──────────────────>│                     │                     │
   │                   │─────────────────────────────────────────>│
   │ {status: "running",                     │                     │
   │  step: "analyze_figures"}               │                     │
   │<──────────────────│                     │                     │
   │                   │                     │                     │
   │ ⏳ ... wait ...   │                     │                     │
   │                   │                     │                     │
   │ 3. GET /pipeline/status/42              │                     │
   │──────────────────>│                     │                     │
   │ {status: "completed"}                   │                     │
   │<──────────────────│                     │                     │
   │                   │                     │                     │
   │ 4. GET /papers/1706.03762               │                     │
   │──────────────────>│                     │                     │
   │                   │─────────────────────────────────────────>│
   │ {title: "Attention│Is All You Need",    │                     │
   │  authors: [...],  │                     │                     │
   │  abstract: "...", │                     │                     │
   │  markdown_content:│"...",               │                     │
   │  chunk_count: 45, │                     │                     │
   │  figure_count: 8} │                     │                     │
   │<──────────────────│                     │                     │
   │                   │                     │                     │
   │ 5. GET /papers/1706.03762/chunks        │                     │
   │──────────────────>│                     │                     │
   │ {chunks: [45 chunks with text,          │                     │
   │  sections, types]}│                     │                     │
   │<──────────────────│                     │                     │
   │                   │                     │                     │
```

---

## Error Flows

### ArXiv ID Not Found

```
┌──────┐          ┌──────────┐          ┌──────────┐
│Client│          │ FastAPI  │          │ ArXiv API│
└──┬───┘          └────┬─────┘          └────┬─────┘
   │                   │                     │
   │ POST /trigger     │                     │
   │ {arxiv_id:        │                     │
   │  "9999.99999"}    │                     │
   │──────────────────>│                     │
   │                   │ Validate on ArXiv   │
   │                   │────────────────────>│
   │                   │    404 not found    │
   │                   │<────────────────────│
   │                   │                     │
   │ 404               │                     │
   │ {error: "Paper    │                     │
   │  9999.99999 not   │                     │
   │  found on ArXiv"} │                     │
   │<──────────────────│                     │
```

### Pipeline Failure

```
┌─────────┐    ┌────────────┐
│ Airflow │    │ PostgreSQL │
└────┬────┘    └─────┬──────┘
     │               │
     │ Task fails    │
     │ (e.g., Vision │
     │  LLM timeout) │
     │               │
     │ Retry 1/2     │
     │ (wait 120s)   │
     │               │
     │ Retry 2/2     │
     │ (fails again) │
     │               │
     │ UPDATE job    │
     │ SET status=   │
     │  failed,      │
     │ error_message=│
     │  "Vision LLM  │
     │   timeout     │
     │   after 2     │
     │   retries"    │
     │──────────────>│
     │               │
     │ UPDATE paper  │
     │ SET status=   │
     │  failed       │
     │──────────────>│

─── Later, user checks ───

┌──────┐          ┌──────────┐          ┌────────────┐
│Client│          │ FastAPI  │          │ PostgreSQL │
└──┬───┘          └────┬─────┘          └─────┬──────┘
   │                   │                      │
   │ GET /status/42    │                      │
   │──────────────────>│                      │
   │                   │──────────────────────>│
   │ {status: "failed",│                      │
   │  error: "Vision   │                      │
   │  LLM timeout...", │                      │
   │  current_step:    │                      │
   │  "analyze_figures"}                      │
   │<──────────────────│                      │

─── User retriggers with force ───

   │ POST /trigger     │                      │
   │ {arxiv_id:        │                      │
   │  "1706.03762",    │                      │
   │  force: true}     │                      │
   │──────────────────>│                      │
   │                   │                      │
   │ 201 {job_id: 43}  │ ← New job, resumes  │
   │<──────────────────│   from checkpoints   │
```

---

## Summary of All Phase 1 API Endpoints

```
┌───────────┬────────────────────────────────┬────────┬────────────────────────┐
│ Method    │ Path                            │ Status │ Response               │
├───────────┼────────────────────────────────┼────────┼────────────────────────┤
│ POST      │ /api/v1/pipeline/trigger       │ 201    │ {job_id, status}       │
│           │                                │ 200    │ {already_completed}    │
│           │                                │ 400    │ {invalid arxiv_id}     │
│           │                                │ 404    │ {not found on ArXiv}   │
│           │                                │ 409    │ {already processing}   │
├───────────┼────────────────────────────────┼────────┼────────────────────────┤
│ GET       │ /api/v1/pipeline/status/{id}   │ 200    │ {job details}          │
│           │                                │ 404    │ {job not found}        │
├───────────┼────────────────────────────────┼────────┼────────────────────────┤
│ GET       │ /api/v1/pipeline/jobs          │ 200    │ {paginated job list}   │
├───────────┼────────────────────────────────┼────────┼────────────────────────┤
│ GET       │ /api/v1/papers                 │ 200    │ {paginated paper list}  │
├───────────┼────────────────────────────────┼────────┼────────────────────────┤
│ GET       │ /api/v1/papers/{arxiv_id}      │ 200    │ {paper detail}         │
│           │                                │ 404    │ {not found}            │
├───────────┼────────────────────────────────┼────────┼────────────────────────┤
│ GET       │ /api/v1/papers/{id}/chunks     │ 200    │ {chunk list}           │
│           │                                │ 404    │ {paper not found}      │
├───────────┼────────────────────────────────┼────────┼────────────────────────┤
│ DELETE    │ /api/v1/papers/{arxiv_id}      │ 200    │ {deleted}              │
│           │                                │ 404    │ {not found}            │
└───────────┴────────────────────────────────┴────────┴────────────────────────┘
```
