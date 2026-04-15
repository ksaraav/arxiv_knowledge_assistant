# Pipeline Design — ArXiv Knowledge Assistant

## Overview
The ingestion pipeline processes ArXiv papers end-to-end: download PDF → extract text → extract/analyze figures → convert equations → chunk → embed → index. Orchestrated by Apache Airflow.

## Pipeline DAG
```
                    ┌──────────────────┐
                    │  check_cache     │ Branch: skip if already processed
                    └────────┬─────────┘
                             │
                    ┌────────▼─────────┐
                    │  download_pdf    │ ArXiv API → local storage
                    └────────┬─────────┘
                             │
                    ┌────────▼─────────┐
                    │  extract_text    │ PyMuPDF4LLM → Markdown
                    └────────┬─────────┘
                             │
              ┌──────────────┼──────────────┐
              │                             │
     ┌────────▼─────────┐       ┌──────────▼───────────┐
     │  extract_figures  │       │  convert_equations   │
     │  (PyMuPDF)        │       │  (LLM: LaTeX→text)   │
     └────────┬──────────┘       └──────────┬───────────┘
              │                             │
     ┌────────▼──────────┐                  │
     │ analyze_figures   │                  │
     │ (Vision LLM)      │                  │
     └────────┬──────────┘                  │
              │                             │
              └──────────────┬──────────────┘
                             │
                    ┌────────▼─────────┐
                    │  merge_content   │ Inline figure descriptions
                    └────────┬─────────┘
                             │
                    ┌────────▼─────────┐
                    │  chunk_text      │ Section-aware chunking
                    └────────┬─────────┘
                             │
                    ┌────────▼─────────┐
                    │  embed_chunks    │ text-embedding-3-small
                    └────────┬─────────┘
                             │
              ┌──────────────┼──────────────┐
              │                             │
     ┌────────▼──────────┐      ┌──────────▼───────────┐
     │ index_opensearch   │      │  store_postgres      │
     │ (bulk index)       │      │  (paper + chunks)    │
     └───────────────────┘      └──────────────────────┘
```

## Pipeline Steps Detail

### 1. check_cache
- Query PostgreSQL: does paper with this arxiv_id exist with status=completed?
- If yes + force=false → skip pipeline (BranchOperator → mark completed)
- If yes + force=true → delete existing data, reprocess
- If no → continue pipeline

### 2. download_pdf
- Call ArXiv API to get paper metadata (title, authors, abstract, categories)
- Download PDF to `data/pdfs/{arxiv_id}.pdf`
- Rate limiting: 1 request per 3 seconds (ArXiv requirement)
- Store metadata in PostgreSQL papers table (status=processing)
- XCom: push pdf_path, paper_metadata

### 3. extract_text
- Use PyMuPDF4LLM to convert PDF → Markdown
- Preserves: section headings, lists, bold/italic, tables
- Handles multi-column layouts
- XCom: push markdown_text (or file path for large papers)

### 4. extract_figures (parallel with convert_equations)
- Use PyMuPDF to extract embedded images from PDF
- For each figure:
  - Extract image data → save to `data/figures/{arxiv_id}/fig_{N}.png`
  - Extract caption text (text below/near figure)
  - Extract surrounding paragraph text (context for vision LLM)
- XCom: push list of figure metadata (path, caption, context, page)

### 5. analyze_figures (after extract_figures)
- For each extracted figure, call Vision LLM
- Prompt includes: figure image + caption + surrounding context
- Model: configurable (VISION_MODEL / VISION_PROVIDER in .env)
- Cache results in PostgreSQL figure_analyses table
- XCom: push figure descriptions

### 6. convert_equations (parallel with extract_figures)
- Regex find LaTeX equations: `$...$`, `$$...$$`, `\begin{equation}`
- For each equation, call LLM to generate natural language description
- Keep BOTH LaTeX and text description:
  ```
  **Equation**: $E = mc^2$
  **Description**: Energy equals mass times the speed of light squared
  ```
- XCom: push markdown with equation descriptions added

### 7. merge_content
- Take processed markdown + figure descriptions + equation descriptions
- Insert figure descriptions inline at correct positions
- Produce final enriched markdown
- Store in PostgreSQL papers.markdown_content

### 8. chunk_text
- Parse markdown by section headings (#, ##, ###)
- Chunk rules:
  - Abstract → separate chunk (chunk_type="abstract")
  - Body text → 500-1000 tokens per chunk, 100 token overlap
  - Figures inline in text chunks (or standalone if large)
  - Tables → separate chunks if standalone (chunk_type="table")
- Each chunk carries metadata: section_title, page_number, chunk_type, chunk_index
- XCom: push chunks list (or file path)

### 9. embed_chunks
- Generate embedding for each chunk using configured model
- Batch processing: 100 chunks per API call
- Primary: text-embedding-3-small (1536 dims)
- Fallback: BGE-base-en-v1.5 via Ollama if primary fails
- XCom: push chunks with embedding vectors

### 10. index_opensearch
- Create `arxiv_chunks` index if not exists (mapping from database-schema.md)
- Bulk index all chunks with vectors + metadata
- Verify: indexed count == expected chunk count
- Store opensearch_doc_id references

### 11. store_postgres
- Insert chunk records (with opensearch_doc_id)
- Insert figure analysis records
- Update paper status: processing → completed
- Update job: current_step → completed, completed_at

## Airflow Configuration
- **DAG ID**: `arxiv_paper_processor`
- **Executor**: LocalExecutor
- **Schedule**: None (triggered via API) + daily auto-fetch DAG (Phase 6)
- **Retries**: 2 per task, 2 minute delay
- **XCom**: Pass file paths for large data, not the data itself
- **Shared DB**: Reads/writes to `arxiv_knowledge` PostgreSQL database

## File Storage
```
data/
├── pdfs/
│   └── {arxiv_id}.pdf
└── figures/
    └── {arxiv_id}/
        ├── fig_1.png
        ├── fig_2.png
        └── ...
```

## Job Tracking
Airflow tasks update the PostgreSQL `jobs` table after each step:
```python
# Each task calls:
update_job_progress(job_id, step="extract_text", status="running")
# ... do work ...
update_job_progress(job_id, step="extract_text", status="step_completed")
```

This allows the Agent (Phase 3) to poll job status and stream progress to the user.

## Implementation Files (Phase 1)
```
src/ingestion/
├── __init__.py
├── fetcher.py       # ArXiv API client + PDF download
├── extractor.py     # PDF → Markdown (PyMuPDF4LLM)
├── figures.py       # Figure extraction + Vision LLM analysis
├── equations.py     # LaTeX equation conversion
├── merger.py        # Inline figure/equation merging
├── chunker.py       # Section-aware chunking
├── embedder.py      # Embedding generation
├── indexer.py       # OpenSearch bulk indexing
└── store.py         # PostgreSQL storage
dags/
└── arxiv_dag.py     # Airflow DAG wiring all steps
src/api/v1/
├── pipeline.py      # POST trigger, GET status endpoints
└── papers.py        # Paper CRUD endpoints
```
