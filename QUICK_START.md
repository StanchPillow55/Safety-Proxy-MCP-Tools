# Safety-Proxy Quick Start Guide

## One-Command Setup

```bash
# Start all infrastructure with health checks and migrations
make infra-start
```

## Manual Setup

```bash
# 1. Start services
docker compose -f infra/docker-compose.yml up -d

# 2. Check status
docker compose -f infra/docker-compose.yml ps

# 3. View logs
docker compose -f infra/docker-compose.yml logs -f
```

## Common Commands

### Infrastructure Management

```bash
make infra-start   # Start all services with verification
make docker-up     # Start services without verification
make docker-down   # Stop all services
make docker-ps     # Show service status
make docker-logs   # Show all logs (follow mode)
```

### Database Migrations

```bash
make migrate               # Run pending migrations
make migrate-create        # Create new migration (interactive)
alembic current            # Show current migration version
alembic history            # Show migration history
alembic upgrade head       # Upgrade to latest
alembic downgrade -1       # Downgrade one version
```

### Testing

```bash
make test          # Run unit tests
make exploit       # Run exploit suite
make load-test     # Run load tests
make chaos-test    # Run chaos tests
```

### Code Quality

```bash
make format        # Format code with Black + Ruff
make lint          # Run linters (Ruff + mypy)
make precommit     # Install pre-commit hooks
```

## Service URLs

| Service | URL | Credentials |
|---------|-----|-------------|
| PostgreSQL | localhost:5432 | user=safetyproxy, password=devpassword |
| Redis | localhost:6379 | (none) |
| Grafana | http://localhost:3000 | Anonymous access enabled |
| Tempo | http://localhost:3200 | (none) |
| Loki | http://localhost:3100 | (none) |
| OTLP gRPC | localhost:4317 | (none) |
| OTLP HTTP | localhost:4318 | (none) |

## Environment Configuration

```bash
# Copy example config
cp .env.example .env.local

# Edit as needed
vim .env.local

# Load environment
export $(cat .env.local | xargs)
```

## Verification

```bash
# Check database connection
docker exec -it safety-proxy-db psql -U safetyproxy -d safetyproxy

# Check migration version
alembic current

# Test database from Python
python -c "from proxy.db import engine; print(engine.url)"
```

## Troubleshooting

### Services Won't Start

```bash
# Check Docker is running
docker info

# Check ports are available
lsof -ti:5432 -ti:6379

# View container logs
docker compose -f infra/docker-compose.yml logs <service>
```

### Migration Errors

```bash
# Check migration logs
docker compose -f infra/docker-compose.yml logs migrations

# Run migrations manually
alembic upgrade head

# Reset database (WARNING: destroys data)
docker compose -f infra/docker-compose.yml down -v
make infra-start
```

### Health Check Failures

```bash
# Test PostgreSQL health
docker exec safety-proxy-db pg_isready -U safetyproxy

# Test Redis health
docker exec safety-proxy-redis redis-cli ping

# Check service status
docker compose -f infra/docker-compose.yml ps
```

## Full Development Workflow

```bash
# 1. Start infrastructure
make infra-start

# 2. Install dependencies
pip install -r requirements-dev.txt

# 3. Run migrations
make migrate

# 4. Run tests
make test

# 5. Start proxy server
python proxy_server.py

# 6. In another terminal, run exploit suite
make exploit

# 7. View Grafana dashboards
open http://localhost:3000
```

## Clean Slate Reset

```bash
# Stop and remove everything (including volumes)
docker compose -f infra/docker-compose.yml down -v

# Restart fresh
make infra-start
```

## Documentation

- **Full P10 details**: `P10_COMPOSE_ENV_MIGRATIONS_SUMMARY.md`
- **CI/CD pipelines**: `docs/CI_CD.md`
- **Project context**: `docs/PROJECT_CONTEXT.md`
- **Environment config**: `.env.example`
- **Workflows**: `.github/workflows/`

## Support

For issues or questions:
1. Check logs: `make docker-logs`
2. Review documentation in `docs/`
3. Check GitHub Issues
4. Consult `P10_COMPOSE_ENV_MIGRATIONS_SUMMARY.md` for detailed troubleshooting
