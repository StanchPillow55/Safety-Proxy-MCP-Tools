#!/usr/bin/env bash
# Safety-Proxy Infrastructure Startup Script
# One-command setup with health checks and migration verification

set -e

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo -e "${BLUE}═══════════════════════════════════════════════════════════════${NC}"
echo -e "${BLUE}  Safety-Proxy Infrastructure Startup${NC}"
echo -e "${BLUE}═══════════════════════════════════════════════════════════════${NC}"
echo ""

# Change to project root
cd "$(dirname "$0")/.."

# Check if .env.local exists, create from example if not
if [ ! -f .env.local ]; then
    echo -e "${YELLOW}⚠️  .env.local not found, creating from .env.example...${NC}"
    cp .env.example .env.local
    echo -e "${GREEN}✅ Created .env.local${NC}"
    echo -e "${YELLOW}   Review and customize .env.local if needed${NC}"
    echo ""
fi

# Stop any existing containers
echo -e "${YELLOW}🛑 Stopping existing containers...${NC}"
docker compose -f infra/docker-compose.yml down 2>/dev/null || true
echo ""

# Start infrastructure
echo -e "${GREEN}🚀 Starting infrastructure services...${NC}"
docker compose -f infra/docker-compose.yml up -d

echo ""
echo -e "${BLUE}⏳ Waiting for services to be healthy...${NC}"
echo ""

# Function to check service health
check_health() {
    local service=$1
    local max_attempts=30
    local attempt=1
    
    while [ $attempt -le $max_attempts ]; do
        if docker compose -f infra/docker-compose.yml ps | grep "$service" | grep -q "(healthy)"; then
            echo -e "${GREEN}✅ $service is healthy${NC}"
            return 0
        fi
        
        if [ $((attempt % 5)) -eq 0 ]; then
            echo -e "${YELLOW}   Still waiting for $service... ($attempt/$max_attempts)${NC}"
        fi
        
        sleep 2
        attempt=$((attempt + 1))
    done
    
    echo -e "${RED}❌ $service failed to become healthy${NC}"
    return 1
}

# Check database health
check_health "postgres"

# Check Redis health
check_health "redis"

# Check migration completion
echo -e "${BLUE}🔄 Checking database migrations...${NC}"
MIGRATION_STATUS=$(docker compose -f infra/docker-compose.yml ps migrations --format json | python3 -c "import sys, json; data = json.load(sys.stdin); print(data.get('State', 'unknown'))" 2>/dev/null || echo "unknown")

if [ "$MIGRATION_STATUS" = "exited" ]; then
    MIGRATION_EXIT_CODE=$(docker compose -f infra/docker-compose.yml ps migrations --format json | python3 -c "import sys, json; data = json.load(sys.stdin); print(data.get('ExitCode', 1))" 2>/dev/null || echo "1")
    
    if [ "$MIGRATION_EXIT_CODE" = "0" ]; then
        echo -e "${GREEN}✅ Database migrations completed successfully${NC}"
    else
        echo -e "${RED}❌ Database migrations failed${NC}"
        echo -e "${YELLOW}   Check logs with: docker compose -f infra/docker-compose.yml logs migrations${NC}"
        exit 1
    fi
else
    echo -e "${YELLOW}⚠️  Migration status: $MIGRATION_STATUS${NC}"
fi

# Check Tempo (non-critical)
echo -e "${BLUE}🔍 Checking observability services...${NC}"
check_health "tempo" || echo -e "${YELLOW}   Tempo is optional, continuing...${NC}"

# Check Loki (non-critical)
check_health "loki" || echo -e "${YELLOW}   Loki is optional, continuing...${NC}"

# Check Grafana (non-critical)
check_health "grafana" || echo -e "${YELLOW}   Grafana is optional, continuing...${NC}"

echo ""
echo -e "${GREEN}═══════════════════════════════════════════════════════════════${NC}"
echo -e "${GREEN}  ✅ Infrastructure is ready!${NC}"
echo -e "${GREEN}═══════════════════════════════════════════════════════════════${NC}"
echo ""

# Display service URLs
echo -e "${BLUE}📊 Service URLs:${NC}"
echo -e "   • PostgreSQL:      localhost:5432"
echo -e "   • Redis:           localhost:6379"
echo -e "   • Grafana:         http://localhost:3000"
echo -e "   • Tempo:           http://localhost:3200"
echo -e "   • Loki:            http://localhost:3100"
echo -e "   • OTLP gRPC:       localhost:4317"
echo -e "   • OTLP HTTP:       localhost:4318"
echo ""

# Display credentials
echo -e "${BLUE}🔑 Credentials:${NC}"
echo -e "   • PostgreSQL:      user=safetyproxy, password=devpassword, db=safetyproxy"
echo -e "   • Grafana:         Anonymous access enabled (no login required)"
echo ""

# Show quick commands
echo -e "${BLUE}📝 Quick commands:${NC}"
echo -e "   • View logs:       docker compose -f infra/docker-compose.yml logs -f"
echo -e "   • Stop services:   docker compose -f infra/docker-compose.yml down"
echo -e "   • Restart:         docker compose -f infra/docker-compose.yml restart"
echo -e "   • Run migrations:  alembic upgrade head"
echo -e "   • Check status:    docker compose -f infra/docker-compose.yml ps"
echo ""

echo -e "${GREEN}🎉 Ready to start the Safety-Proxy server!${NC}"
echo -e "   Run: ${YELLOW}python proxy_server.py${NC}"
echo ""
