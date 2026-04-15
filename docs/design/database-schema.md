# Database Schema — ArXiv Knowledge Assistant

## PostgreSQL Tables

### users
| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| id | INTEGER | PK, autoincrement | |
| username | VARCHAR(100) | Unique, not null, indexed | |
| password_hash | VARCHAR(255) | Not null | bcrypt hash |
| role | ENUM(admin, user) | Not null, default: user | UserRole enum |
| is_active | BOOLEAN | Default: true | |
| must_change_password | BOOLEAN | Default: false | Force change on first login |
| created_at | TIMESTAMP(tz) | Auto | |
| updated_at | TIMESTAMP(tz) | Auto, on update | |

Relationships: `sessions` → ChatSession (one-to-many)

### papers
| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| id | INTEGER | PK, autoincrement | |
| arxiv_id | VARCHAR(50) | Unique, not null, indexed | e.g., "1706.03762" |
| title | TEXT | Not null | |
| authors | JSONB | Default: [] | List of author names |
| abstract | TEXT | | |
| categories | JSONB | Default: [] | ArXiv categories |
| published_date | VARCHAR(20) | | |
| pdf_path | TEXT | | Local path to downloaded PDF |
| markdown_content | TEXT | | Full processed markdown |
| status | ENUM | Not null, default: pending | PaperStatus enum |
| created_at | TIMESTAMP(tz) | Auto | |
| updated_at | TIMESTAMP(tz) | Auto, on update | |

Status values: `pending` → `processing` → `completed` | `failed`

Relationships: `chunks`, `figures`, `jobs` (one-to-many, cascade delete)

### chunks
| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| id | INTEGER | PK, autoincrement | |
| paper_id | INTEGER | FK → papers.id, indexed | |
| chunk_index | INTEGER | Not null | Order within paper |
| chunk_text | TEXT | Not null | Chunk content |
| chunk_type | VARCHAR(50) | | abstract, text, figure, equation, table |
| section_title | TEXT | | Section heading |
| page_num | INTEGER | | |
| figure_num | INTEGER | | If chunk_type is figure |
| opensearch_id | VARCHAR(100) | | Reference to OpenSearch doc |
| metadata | JSONB | Default: {} | Extra metadata (column alias: extra_metadata in code) |
| created_at | TIMESTAMP(tz) | Auto | |

Note: The `metadata` column is accessed as `extra_metadata` in SQLAlchemy to avoid conflict with DeclarativeBase reserved attribute.

### figure_analyses
| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| id | INTEGER | PK, autoincrement | |
| paper_id | INTEGER | FK → papers.id, indexed | |
| figure_num | INTEGER | Not null | |
| caption | TEXT | | Original caption from paper |
| analysis | TEXT | | Vision LLM description |
| image_path | TEXT | | Path to extracted image |
| page_num | INTEGER | | |
| created_at | TIMESTAMP(tz) | Auto | |

### jobs
| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| id | INTEGER | PK, autoincrement | |
| paper_id | INTEGER | FK → papers.id, indexed | |
| airflow_run_id | VARCHAR(200) | | Airflow DAG run ID |
| status | ENUM | Not null, default: queued | JobStatus enum |
| current_step | VARCHAR(50) | | Current PipelineStep |
| total_steps | INTEGER | Default: 8 | |
| error_message | TEXT | | If failed |
| started_at | TIMESTAMP(tz) | | |
| completed_at | TIMESTAMP(tz) | | |
| created_at | TIMESTAMP(tz) | Auto | |

Pipeline steps (8 total): `download_pdf` → `extract_text` → `extract_figures` → `analyze_figures` → `chunk_text` → `embed_chunks` → `index_opensearch` → `store_postgres`

### chat_sessions
| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| id | INTEGER | PK, autoincrement | |
| user_id | INTEGER | FK → users.id, indexed | |
| title | VARCHAR(200) | | Auto-generated from first message |
| messages | JSONB | Default: [] | Chat history |
| paper_ids | JSONB | Default: [] | Papers discussed in session |
| created_at | TIMESTAMP(tz) | Auto | |
| updated_at | TIMESTAMP(tz) | Auto, on update | |

### eval_results
| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| id | INTEGER | PK, autoincrement | |
| trace_id | VARCHAR(200) | | LangFuse trace ID |
| query | TEXT | | User query |
| response | TEXT | | Generated response |
| faithfulness | VARCHAR(10) | | RAGAS score (0.0-1.0) |
| relevance | VARCHAR(10) | | RAGAS score |
| context_precision | VARCHAR(10) | | RAGAS score |
| latency_ms | INTEGER | | Response latency |
| created_at | TIMESTAMP(tz) | Auto | |

## Enums (defined in src/db/models.py)

```python
class PaperStatus(str, Enum):   # pending, processing, completed, failed
class JobStatus(str, Enum):     # queued, running, completed, failed
class PipelineStep(str, Enum):  # download_pdf, extract_text, extract_figures,
                                # analyze_figures, chunk_text, embed_chunks,
                                # index_opensearch, store_postgres
class UserRole(str, Enum):      # admin, user
```

## OpenSearch Index: `arxiv_chunks`

```json
{
  "settings": {
    "index": {
      "knn": true,
      "knn.algo_param.ef_search": 256
    }
  },
  "mappings": {
    "properties": {
      "chunk_id":       { "type": "keyword" },
      "arxiv_id":       { "type": "keyword" },
      "paper_title":    { "type": "text", "analyzer": "standard" },
      "authors":        { "type": "keyword" },
      "categories":     { "type": "keyword" },
      "published_date": { "type": "date", "format": "yyyy-MM-dd||yyyy-MM-dd'T'HH:mm:ss" },
      "section_title":  { "type": "text", "analyzer": "standard" },
      "chunk_type":     { "type": "keyword" },
      "chunk_text":     { "type": "text", "analyzer": "standard" },
      "chunk_index":    { "type": "integer" },
      "page_number":    { "type": "integer" },
      "embedding": {
        "type": "knn_vector",
        "dimension": 1536,
        "method": {
          "name": "hnsw",
          "space_type": "cosinesimil",
          "engine": "nmslib",
          "parameters": {
            "ef_construction": 256,
            "m": 16
          }
        }
      }
    }
  }
}
```

### Hybrid Search Query Template
```json
{
  "size": 20,
  "query": {
    "hybrid": {
      "queries": [
        { "match": { "chunk_text": { "query": "<user_query>" } } },
        { "knn": { "embedding": { "vector": [<query_embedding>], "k": 20 } } }
      ]
    }
  }
}
```

RRF fusion weights: BM25=0.4, Vector=0.6 (configurable in `src/config.py` RetrievalSettings).
