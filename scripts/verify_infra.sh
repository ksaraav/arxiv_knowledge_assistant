#!/usr/bin/env bash
# ============================================
# Verify all infrastructure services are running
# Usage: bash scripts/verify_infra.sh
# ============================================

set -e

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

check_service() {
    local name=$1
    local url=$2
    local expected=$3

    printf "  %-25s" "$name"
    if curl -sf --max-time 5 "$url" > /dev/null 2>&1; then
        echo -e "${GREEN}✅ Healthy${NC}"
        return 0
    else
        echo -e "${RED}❌ Unreachable${NC}"
        return 1
    fi
}

echo ""
echo "============================================"
echo "  ArXiv Knowledge Assistant — Infra Check"
echo "============================================"
echo ""

failures=0

echo "🔍 Checking services..."
echo ""

# Postgres uses its own protocol, not HTTP — check via TCP or pg_isready
printf "  %-25s" "PostgreSQL"
if command -v pg_isready > /dev/null 2>&1; then
    if pg_isready -h localhost -p 5432 -U arxiv_admin -q > /dev/null 2>&1; then
        echo -e "${GREEN}✅ Healthy${NC}"
    else
        echo -e "${RED}❌ Unreachable${NC}"
        ((failures++))
    fi
elif docker compose exec -T postgres pg_isready -U arxiv_admin -q > /dev/null 2>&1; then
    echo -e "${GREEN}✅ Healthy${NC}"
else
    # Fallback: TCP port check
    if (echo > /dev/tcp/localhost/5432) 2>/dev/null; then
        echo -e "${GREEN}✅ Healthy (TCP)${NC}"
    else
        echo -e "${RED}❌ Unreachable${NC}"
        ((failures++))
    fi
fi

check_service "OpenSearch" "http://localhost:9200/_cluster/health" || ((failures++))
check_service "OpenSearch Dashboards" "http://localhost:5601" || ((failures++))
check_service "Airflow Webserver" "http://localhost:8080/health" || ((failures++))
check_service "LangFuse" "http://localhost:3000/api/public/health" || ((failures++))
check_service "Ollama" "http://localhost:11434/api/tags" || ((failures++))

echo ""
echo "============================================"
if [ $failures -eq 0 ]; then
    echo -e "${GREEN}  All services healthy! ✅${NC}"
else
    echo -e "${RED}  $failures service(s) unhealthy ❌${NC}"
fi
echo "============================================"
echo ""

# Show Docker container status
echo "🐳 Docker containers:"
echo ""
docker compose ps --format "table {{.Name}}\t{{.Status}}\t{{.Ports}}" 2>/dev/null || \
    docker-compose ps 2>/dev/null || \
    echo "  Could not list containers"
echo ""
