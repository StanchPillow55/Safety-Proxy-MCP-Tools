# Integration Tests

This directory contains integration tests that require external services to be running.

## Prerequisites

Start the required services using Docker Compose:

```bash
# Start all services (PostgreSQL, Redis, Grafana, Tempo, Loki)
make docker-up

# Or start only Redis for limits tests
docker-compose -f infra/docker-compose.yml up redis -d
```

## Running Integration Tests

```bash
# Run all integration tests
pytest tests/integration/ -v

# Run only limits integration tests
pytest tests/integration/test_limits_integration.py -v

# Run with pytest markers
pytest -m integration -v
```

## Test Coverage

### test_limits_integration.py

Tests for the limits middleware with real Redis:

**Rate Limiting Tests:**
- `test_rate_limit_with_real_redis` - Verifies token bucket algorithm works with Redis
- `test_rate_limit_refill_over_time` - Tests that tokens refill based on configured RPM
- `test_rate_limit_per_agent_isolation` - Confirms per-agent rate limit isolation
- `test_redis_failure_failopen` - Tests fail-open behavior when Redis is unavailable
- `test_redis_key_expiry` - Verifies Redis keys have proper TTL set

**Body Size Limit Tests:**
- `test_large_payload_rejected` - Tests oversized payload rejection (413)
- `test_normal_payload_accepted` - Tests normal payloads pass through

**Allowlist Tests:**
- `test_allowlist_enforcement` - Tests tool allowlist enforcement (403)

**Combined Limits Tests:**
- `test_all_limits_enforced_in_order` - Tests body size → rate limit → allowlist order
- `test_health_endpoints_bypass_all_limits` - Tests health endpoints bypass all checks

## Test Configuration

Integration tests use the following environment variables:

- `REDIS_URL`: Redis connection string (default: `redis://localhost:6379/0`)
- `RATE_LIMIT_RPM`: Rate limit requests per minute (default: `60`)
- `RATE_LIMIT_BURST`: Burst capacity (default: `5`)

## Test Cleanup

Integration tests automatically clean up Redis keys after each test run. Test keys follow the pattern `rate_limit:test-*`.

## Skipping Tests

If Redis is not available, integration tests will be automatically skipped with a message:

```
SKIPPED [1] Redis is not available. Run 'make docker-up' to start services.
```

## Troubleshooting

### Redis Connection Errors

If you see connection errors:

```bash
# Check if Redis is running
docker ps | grep redis

# Check Redis logs
docker-compose -f infra/docker-compose.yml logs redis

# Restart Redis
docker-compose -f infra/docker-compose.yml restart redis
```

### Port Conflicts

If port 6379 is already in use:

```bash
# Find process using port 6379
lsof -i :6379

# Update REDIS_URL in test configuration to use a different port
```
