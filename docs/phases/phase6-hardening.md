# Phase 6: Production Hardening

## Status: NOT STARTED

## Goal
Daily scheduled processing, error handling, rate limiting, structured logging, security audit, performance tuning, and comprehensive testing.

## Prerequisites
- Phases 0-5 complete

## Tasks

### 6.1 Scheduled Auto-Fetch DAG
- [ ] New Airflow DAG: `arxiv_daily_fetch`
- [ ] Daily schedule (configurable via SCHEDULER_CRON in .env)
- [ ] Fetch latest papers from configurable categories (cs.AI, cs.CL, cs.LG, cs.CV)
- [ ] Max papers per category per day (configurable)
- [ ] Auto-trigger ingestion pipeline for each new paper

### 6.2 LLM Fallback Chain
- [ ] Implement automatic fallback in LLM Gateway
- [ ] Chain: azure_openai → anthropic → ollama
- [ ] Per-task fallback configuration
- [ ] Circuit breaker: if provider fails N times, skip for M minutes
- [ ] Log all fallback events

### 6.3 Rate Limiting
- [ ] Per-user rate limits on API endpoints
- [ ] Configurable limits: requests/minute, requests/hour
- [ ] Rate limit headers in responses (X-RateLimit-*)
- [ ] Separate limits for search, QA, chat, pipeline trigger

### 6.4 Structured Logging
- [ ] JSON format for all log output
- [ ] Correlation IDs (request_id) across logs
- [ ] Log levels: DEBUG/INFO/WARNING/ERROR
- [ ] Sensitive data masking (API keys, passwords)

### 6.5 Error Handling
- [ ] Custom exception classes in `src/exceptions.py`
- [ ] Global FastAPI exception handlers
- [ ] Retry with exponential backoff for external calls
- [ ] Graceful degradation when services are down

### 6.6 Security Hardening
- [ ] Environment variable audit (no secrets in code)
- [ ] CORS configuration for production
- [ ] SQL injection protection review
- [ ] JWT secret rotation support
- [ ] HTTPS configuration docs

### 6.7 Performance Tuning
- [ ] PostgreSQL connection pooling optimization
- [ ] OpenSearch index tuning (refresh interval, replicas)
- [ ] LLM response caching for repeated queries
- [ ] Async I/O review (no blocking calls in async context)

### 6.8 Infrastructure
- [ ] Docker health checks for all services
- [ ] PostgreSQL backup script
- [ ] OpenSearch snapshot configuration
- [ ] Volume management and cleanup

### 6.9 Testing
- [ ] End-to-end test suite: full user journey
- [ ] Load testing: concurrent users
- [ ] Chaos testing: service unavailability handling
- [ ] Test coverage report (target: 80%+)

### 6.10 Documentation
- [ ] API documentation (Swagger auto-generated + custom)
- [ ] Deployment guide
- [ ] Configuration reference
- [ ] Troubleshooting guide

## Completion Criteria
- [ ] Daily auto-fetch processes new papers
- [ ] LLM fallback works transparently
- [ ] Rate limiting prevents abuse
- [ ] Structured logs are queryable
- [ ] All error paths handled gracefully
- [ ] Security review passed
- [ ] 80%+ test coverage
- [ ] Documentation complete
