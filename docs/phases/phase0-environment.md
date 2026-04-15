# Phase 0: Environment & Foundation ✅ COMPLETED

## Status: DONE

## What Was Built
- [x] Docker Compose: Postgres 16, OpenSearch 2.18, Airflow 2.10.5, LangFuse, Ollama
- [x] Project scaffolding with `uv` (pyproject.toml, uv.lock)
- [x] Config system — Pydantic BaseSettings loading from .env (`src/config.py`)
- [x] Database models — 7 tables with SQLAlchemy 2.0 (`src/db/models.py`)
- [x] Database session management — lazy init via @lru_cache (`src/db/session.py`)
- [x] LLM Gateway skeleton — multi-vendor abstraction (`src/llm/gateway.py`)
- [x] FastAPI app factory with versioned routing (`src/main.py`)
- [x] Health check endpoints for all services (`src/api/health.py`)
- [x] API v1 router aggregator (`src/api/v1/__init__.py`)
- [x] Placeholder Airflow DAG (`dags/arxiv_dag.py`)
- [x] Infrastructure verification script (`scripts/verify_infra.sh`)
- [x] Makefile for common commands
- [x] .env / .env.example for environment config
- [x] .gitignore, README.md
- [x] infra/postgres/init.sql (creates airflow + langfuse databases)

## Services Running
| Service | Port | Status |
|---------|------|--------|
| PostgreSQL 16 | 5432 | ✅ Healthy |
| OpenSearch 2.18 | 9200 | ✅ Healthy |
| OpenSearch Dashboards | 5601 | ✅ Running |
| Airflow Webserver | 8080 | ✅ Healthy |
| Airflow Scheduler | — | ✅ Running |
| LangFuse | 3000 | ✅ Healthy |
| Ollama | 11434 | ✅ Running |

## Bugs Fixed During Phase 0
1. **SQLAlchemy `metadata` reserved word** — `Chunk.metadata` column aliased to `extra_metadata`
2. **Postgres health check** — changed from HTTP curl to `pg_isready`
3. **.env not loaded** — added `env_file: ".env"` to all Pydantic model_config
4. **Module-level engine creation** — refactored to lazy `@lru_cache` init
5. **Airflow hardcoded credentials** — moved to .env with `$${}` escaping
6. **uvicorn not found** — Makefile commands use `uv run` prefix
7. **Docker Compose version warning** — removed obsolete `version: "3.8"`

## Verification Commands
```bash
make infra-up        # Start all services
make infra-verify    # Check all services healthy
make api-dev         # Start FastAPI dev server
make db-init         # Create database tables
```
