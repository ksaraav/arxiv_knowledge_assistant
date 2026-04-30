# ============================================
# ArXiv Knowledge Assistant — Makefile
# ============================================

.PHONY: help infra-up infra-down infra-status infra-verify infra-logs \
        infra-logs-tabs infra-build api-dev install test clean

# Default target
help: ## Show this help
	@echo ""
	@echo "ArXiv Knowledge Assistant"
	@echo "========================"
	@echo ""
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'
	@echo ""

# --- Infrastructure ---

infra-up: ## Start all infrastructure services
	docker compose up -d --build
	@echo ""
	@echo "⏳ Waiting for services to be healthy..."
	@sleep 45
	@bash scripts/verify_infra.sh

infra-down: ## Stop all infrastructure services
	docker compose down

infra-build: ## Rebuild custom Docker images (Airflow)
	docker compose build --no-cache

infra-destroy: ## Stop and remove all data (volumes)
	docker compose down -v
	@echo "🗑️  All data volumes removed"

infra-status: ## Show infrastructure status
	docker compose ps

infra-verify: ## Verify all services are healthy
	@bash scripts/verify_infra.sh

infra-logs: ## Tail infrastructure logs
	docker compose logs -f --tail=50

infra-logs-postgres: ## Tail Postgres logs
	docker compose logs -f --tail=50 postgres

infra-logs-opensearch: ## Tail OpenSearch logs
	docker compose logs -f --tail=50 opensearch

infra-logs-airflow: ## Tail Airflow logs
	docker compose logs -f --tail=50 airflow-webserver airflow-scheduler

infra-logs-langfuse: ## Tail LangFuse logs
	docker compose logs -f --tail=50 langfuse

DOCKER_COMPOSE := docker compose
SERVICES := postgres opensearch airflow-webserver airflow-scheduler langfuse ollama

infra-logs-tabs: ## Open each container's logs in iTerm2 split panes (single tab)
	@echo "📋 Opening logs in iTerm2 split panes..."
	@osascript \
		-e 'tell application "iTerm2"' \
		-e '  tell current window' \
		-e '    tell current session' \
		-e '      write text "cd $(CURDIR) && $(DOCKER_COMPOSE) logs -f --tail=50 postgres"' \
		-e '      set s2 to (split vertically with default profile)' \
		-e '      tell s2' \
		-e '        write text "cd $(CURDIR) && $(DOCKER_COMPOSE) logs -f --tail=50 opensearch"' \
		-e '      end tell' \
		-e '      set s3 to (split horizontally with default profile)' \
		-e '      tell s3' \
		-e '        write text "cd $(CURDIR) && $(DOCKER_COMPOSE) logs -f --tail=50 airflow-webserver"' \
		-e '      end tell' \
		-e '    end tell' \
		-e '    tell s2' \
		-e '      set s4 to (split horizontally with default profile)' \
		-e '      tell s4' \
		-e '        write text "cd $(CURDIR) && $(DOCKER_COMPOSE) logs -f --tail=50 airflow-scheduler"' \
		-e '      end tell' \
		-e '    end tell' \
		-e '    tell s3' \
		-e '      set s5 to (split vertically with default profile)' \
		-e '      tell s5' \
		-e '        write text "cd $(CURDIR) && $(DOCKER_COMPOSE) logs -f --tail=50 langfuse"' \
		-e '      end tell' \
		-e '    end tell' \
		-e '    tell s4' \
		-e '      set s6 to (split vertically with default profile)' \
		-e '      tell s6' \
		-e '        write text "cd $(CURDIR) && $(DOCKER_COMPOSE) logs -f --tail=50 ollama"' \
		-e '      end tell' \
		-e '    end tell' \
		-e '  end tell' \
		-e 'end tell'
	@echo "✅ Opened 6 split panes in single iTerm2 tab"

# --- Application ---

install: ## Install Python dependencies
	uv sync

api-dev: ## Run FastAPI dev server (verbose request logging)
	DEBUG=false uv run uvicorn src.main:app --reload --host 0.0.0.0 --port 8000 --log-level debug

# --- Ollama Models ---

ollama-pull: ## Pull default Ollama models
	docker compose exec ollama ollama pull gemma4:e4b
	docker compose exec ollama ollama pull nomic-embed-text
	@echo "✅ Models pulled"

ollama-list: ## List Ollama models
	docker compose exec ollama ollama list

# --- Database ---

db-init: ## Initialize database tables
	uv run python -c "from src.db.session import init_db_sync; init_db_sync()"
	@echo "✅ Database tables created"

# --- Testing ---

test: ## Run unit tests only
	uv run pytest tests/ -v

test-integration: ## Run integration tests (requires running infra)
	uv run pytest tests/integration/ -v -m integration

test-all: ## Run all tests (unit + integration)
	uv run pytest tests/ -v -m ""

test-infra: ## Test infrastructure connectivity
	@bash scripts/verify_infra.sh

# --- Cleanup ---

clean: ## Remove Python cache files
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
	@echo "✅ Cleaned"
