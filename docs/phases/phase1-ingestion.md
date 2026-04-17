# Phase 1: Document Ingestion Pipeline

## Status: IN PROGRESS

## Goal
Given an arxiv_id, fully process the paper: download → extract text → extract/analyze figures → convert equations → chunk → embed → index in OpenSearch + store in PostgreSQL.

## Design References
- **API Flows & Sequence Diagrams**: [`docs/design/phase1-api-flows.md`](../design/phase1-api-flows.md)
- **API Design (schemas)**: [`docs/design/api-design.md`](../design/api-design.md)
- **Pipeline Design**: [`docs/design/pipeline-design.md`](../design/pipeline-design.md)
- **Database Schema**: [`docs/design/database-schema.md`](../design/database-schema.md)

## Prerequisites
- Phase 0 complete ✅
- Docker services running
- At least one LLM provider configured (for vision + equation tasks)

## Tasks

### 1.1 ArXiv Fetcher — `src/ingestion/fetcher.py`
- [ ] Download PDF from ArXiv API
- [ ] Extract metadata (title, authors, abstract, categories, published_date)
- [ ] Save PDF to `data/pdfs/{arxiv_id}.pdf`
- [ ] Handle rate limiting (ArXiv API: max 1 request per 3 seconds)
- [ ] Create Pydantic model `PaperMetadata` for return type
- [ ] Insert/update paper record in PostgreSQL (status=processing)
- [ ] Error handling: invalid arxiv_id, network errors, PDF download failures

### 1.2 Text Extractor — `src/ingestion/extractor.py`
- [ ] Use PyMuPDF4LLM (`pymupdf4llm.to_markdown()`) to convert PDF → Markdown
- [ ] Preserve section headings (#, ##, ###), lists, bold/italic
- [ ] Handle multi-column layouts
- [ ] Return full markdown string + page boundary markers

### 1.3 Figure Extractor — `src/ingestion/figures.py`
- [ ] Use PyMuPDF to extract embedded images from PDF pages
- [ ] Save images to `data/figures/{arxiv_id}/fig_{N}.png`
- [ ] Extract caption text (text positioned near/below each figure)
- [ ] Extract surrounding paragraph text (±200 chars for context)
- [ ] Return list of `FigureInfo(image_path, caption, context, page_num)`
- [ ] Skip very small images (logos, icons) — min size threshold

### 1.4 Vision Analyzer — `src/ingestion/figures.py`
- [ ] For each extracted figure, call Vision LLM via gateway
- [ ] Send: image + caption + surrounding context
- [ ] Prompt: "Describe this figure from a research paper. Caption: {caption}. Context: {context}"
- [ ] Use configurable model (VISION_MODEL/VISION_PROVIDER from .env)
- [ ] Store results in PostgreSQL `figure_analyses` table
- [ ] Return figure descriptions

### 1.5 Equation Converter — `src/ingestion/equations.py`
- [ ] Regex find LaTeX equations: `$...$`, `$$...$$`, `\begin{equation}...\end{equation}`
- [ ] For each equation, call LLM to generate natural language description
- [ ] Output format: keep BOTH LaTeX and text description
- [ ] Batch equations where possible to reduce API calls

### 1.6 Content Merger — `src/ingestion/merger.py`
- [ ] Take processed markdown + figure descriptions + equation descriptions
- [ ] Insert figure descriptions inline at the correct positions in the markdown
- [ ] Produce final enriched markdown
- [ ] Store in PostgreSQL `papers.markdown_content`

### 1.7 Section-Aware Chunker — `src/ingestion/chunker.py`
- [ ] Parse markdown by section headings
- [ ] Chunking rules:
  - Abstract as separate chunk (chunk_type="abstract")
  - Body text: 500-1000 tokens per chunk, 100 token overlap
  - Figure descriptions inline within text chunks
  - Tables as separate chunks if standalone (chunk_type="table")
- [ ] Each chunk includes metadata: section_title, page_number, chunk_type, chunk_index
- [ ] Use tiktoken for accurate token counting
- [ ] Return list of `ChunkData` Pydantic models

### 1.8 Embedder — `src/ingestion/embedder.py`
- [ ] Generate embeddings for each chunk via LLM Gateway
- [ ] Batch processing: 100 chunks per API call
- [ ] Primary: text-embedding-3-small (1536 dims)
- [ ] Fallback: BGE-base-en-v1.5 via Ollama
- [ ] Return chunks with embedding vectors attached

### 1.9 OpenSearch Indexer — `src/ingestion/indexer.py`
- [ ] Create `arxiv_chunks` index if not exists (mapping from docs/design/database-schema.md)
- [ ] Bulk index all chunks with vectors + metadata
- [ ] Verify: indexed count matches expected chunk count
- [ ] Return list of opensearch_doc_ids

### 1.10 PostgreSQL Store — `src/ingestion/store.py`
- [ ] Insert chunk records (with opensearch_doc_id reference)
- [ ] Insert figure analysis records
- [ ] Update paper status: processing → completed
- [ ] Update job record: completed_at, status

### 1.11 Airflow DAG — `dags/arxiv_dag.py`
- [ ] Wire all above steps as Airflow PythonOperator tasks
- [ ] BranchPythonOperator for cache check (skip if already processed)
- [ ] Parallel tasks: extract_figures || convert_equations
- [ ] XCom for data passing (file paths, not large data)
- [ ] Retry: 2 attempts, 120 second delay
- [ ] Job progress tracking: update PostgreSQL after each step
- [ ] Error handling: mark job as failed on any task failure

### 1.12 Pipeline API — `src/api/v1/pipeline.py`
- [ ] POST `/api/v1/pipeline/trigger` — trigger pipeline for arxiv_id
  - Validate arxiv_id format
  - Check cache (return "already_completed" if processed + force=false)
  - Create job record in PostgreSQL
  - Trigger Airflow DAG via API
  - Return job_id + status
- [ ] GET `/api/v1/pipeline/status/{job_id}` — get job status + progress
- [ ] GET `/api/v1/pipeline/jobs` — list all jobs (paginated)

### 1.13 Papers API — `src/api/v1/papers.py`
- [ ] GET `/api/v1/papers` — list processed papers (paginated, filterable)
- [ ] GET `/api/v1/papers/{arxiv_id}` — get paper details + markdown content
- [ ] GET `/api/v1/papers/{arxiv_id}/chunks` — get paper chunks
- [ ] DELETE `/api/v1/papers/{arxiv_id}` — delete paper + chunks + OpenSearch docs

### 1.14 Pydantic Schemas — `src/api/v1/schemas/`
- [ ] Pipeline request/response schemas
- [ ] Paper request/response schemas
- [ ] Common pagination schema

### 1.15 Tests
- [ ] Unit: fetcher (mock ArXiv API)
- [ ] Unit: extractor (test PDF → markdown, use small test PDF)
- [ ] Unit: chunker (test section parsing, chunk sizes, overlap)
- [ ] Unit: embedder (mock LLM gateway)
- [ ] Unit: indexer (mock OpenSearch client)
- [ ] Integration: full pipeline for 1 real paper ("1706.03762" — Attention Is All You Need)
- [ ] Integration: API endpoints (trigger, status, papers)
- [ ] Verify: chunks in OpenSearch match chunks in PostgreSQL

## Dependencies to Install
```
pymupdf4llm    # PDF → Markdown
pymupdf        # Figure extraction
tiktoken       # Token counting for chunking
opensearch-py  # OpenSearch client
httpx          # Async HTTP client (ArXiv API)
```

## Verification
```bash
# Trigger pipeline
curl -X POST http://localhost:8000/api/v1/pipeline/trigger \
  -H "Content-Type: application/json" \
  -d '{"arxiv_id": "1706.03762"}'

# Check status
curl http://localhost:8000/api/v1/pipeline/status/1

# Get processed paper
curl http://localhost:8000/api/v1/papers/1706.03762

# Check OpenSearch
curl http://localhost:9200/arxiv_chunks/_count

# Run tests
make test
```

## Completion Criteria
- [ ] Pipeline processes "Attention Is All You Need" (1706.03762) end-to-end
- [ ] Paper visible at GET `/api/v1/papers/1706.03762`
- [ ] Chunks indexed in OpenSearch with embeddings
- [ ] Figures extracted and analyzed
- [ ] Job status tracking works (queued → running → completed)
- [ ] All tests pass
