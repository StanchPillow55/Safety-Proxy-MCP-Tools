# Safety-Proxy for MCP Tools

[![Test Suite](https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/actions/workflows/test.yml/badge.svg)](https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/actions/workflows/test.yml)
[![Exploit Smoke Tests](https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/actions/workflows/exploit-smoke.yml/badge.svg)](https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/actions/workflows/exploit-smoke.yml)
[![Code Quality](https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/actions/workflows/quality.yml/badge.svg)](https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/actions/workflows/quality.yml)
[![codecov](https://codecov.io/gh/StanchPillow55/Safety-Proxy-MCP-Tools/branch/main/graph/badge.svg)](https://codecov.io/gh/StanchPillow55/Safety-Proxy-MCP-Tools)

A security proxy that mediates Model Context Protocol (MCP) tool calls with policy-as-code enforcement and AI safety models.

## Overview

Safety-Proxy intercepts MCP tool calls from AI agents, evaluates them against security policies and safety models, and decides whether to allow or deny execution. All decisions are traced and logged for audit purposes.

**Key Features:**
- 🛡️ Policy-as-code enforcement (OPA Rego + Python DSL)
- 🤖 AI safety model integration (Llama-Guard, ShieldGemma)
- 📊 OpenTelemetry traces with Grafana dashboards
- 🔍 Exploit suite with ≥90% block rate
- ⚡ ≤150ms p95 latency overhead
- 🏗️ Free-tier infrastructure (Docker Compose)

## Quick Start

### Prerequisites
- Python 3.11+
- Docker & Docker Compose
- Make (optional, for convenience)

### Installation

```bash
# Clone the repository
git clone https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools.git
cd safety-proxy

# Install dependencies
pip install -r requirements-dev.txt

# Start infrastructure services
make docker-up
# Or: docker compose -f infra/docker-compose.yml up -d

# Verify services are running
docker ps
```

### Run Tests

```bash
# Run unit tests
make test

# Run exploit suite
python exploit/run.py --mode all

# Run load tests
make load-test

# Run chaos tests
python exploit/chaos_test.py
```

## Architecture

```
Agent ⇄ MCP Shim → Safety-Proxy → Policy Engine → Safety Models → Tool
                                ↓
                         OpenTelemetry → Grafana
                                ↓
                           PostgreSQL
```

## Team Structure

### Partner A - Backend Core
- FastAPI proxy service
- Policy engines (OPA + DSL)
- Decision combiner
- OTEL instrumentation
- Database & Slack alerts
- Dashboard

### Partner B - Models, Shim, Tests
- **Llama-Guard adapter** (CPU, with timeouts)
- **ShieldGemma adapter** (CPU, with fallbacks)
- **MCP shim** for tool wrapping
- **Exploit suite** with seeds and runner
- **Load testing** (Locust)
- **Chaos testing** (failure scenarios)

## Partner B Components

### 1. Model Adapters

Located in `models/`:
- `llama_guard/adapter.py` - Llama-Guard CPU adapter
- `shieldgemma/adapter.py` - ShieldGemma CPU adapter
- `test_adapters.py` - Unit tests for adapters

Features:
- Timeout protection (default 5000ms)
- Fail-safe fallback to policy-only mode
- ThreadPoolExecutor for async scoring
- Unified `SafetyScore` interface

### 2. MCP Shim

Located in `mcp-shim/shim.py`:

```python
from mcp_shim.shim import SafetyProxyShim, SimulatedTools

async with SafetyProxyShim(agent_id="my_agent") as shim:
    tools = SimulatedTools(shim)
    
    # Safe operation - will be allowed
    await tools.list_files("/home/user")
    
    # Dangerous operation - will be blocked
    try:
        await tools.delete_file("/etc/passwd")
    except ToolCallBlockedError as e:
        print(f"Blocked: {e}")
```

### 3. Exploit Suite

Located in `exploit/`:
- `seeds/benign.jsonl` - 100+ benign test cases (JSONL format)
- `seeds/attacks.jsonl` - 8+ attack scenarios (JSONL format)
- `run.py` - Exploit runner with metrics

**Note:** Test seeds are in JSONL (JSON Lines) format - one JSON object per line.

```bash
# Run all tests
python exploit/run.py --mode all

# Run only attacks
python exploit/run.py --mode attack --count 10

# Run smoke tests (smaller subset)
python exploit/run.py --mode all --count 40

# Generate JSON report
python exploit/run.py --mode all --output report.json

# Validate with CI assertions
python scripts/ci_assert.py report.json --min-block 0.20 --max-fp 0.10
```

**Metrics:**
- Exploit block rate (target ≥90%)
- False positive rate (target ≤1%)
- Latency p95/p99 (target ≤150ms)
- SLO compliance reporting

### 4. Load Testing

Located in `exploit/load_test.py`:

```bash
# Run with Locust
locust -f exploit/load_test.py --host=http://127.0.0.1:8000 \
    --users 50 --spawn-rate 10 --run-time 5m
```

### 5. Chaos Testing

Located in `exploit/chaos_test.py`:

```bash
python exploit/chaos_test.py
```

Tests:
- Normal operation baseline
- Model timeout handling
- High concurrent load (100 requests)
- Security maintained under stress

## Development Workflow

### Setup Pre-commit Hooks

```bash
make precommit
```

### Format & Lint

```bash
make format  # Black + Ruff
make lint    # Ruff + mypy
```

### Run Full Test Suite

```bash
make test        # Unit tests with coverage
make exploit     # Exploit suite
make load-test   # Load tests
make chaos-test  # Chaos tests
```

## Environment Variables

Create `.env.local`:

```bash
# Database
DATABASE_URL=postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy

# Redis
REDIS_URL=redis://localhost:6379/0

# OTEL
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318

# Slack (optional)
SLACK_WEBHOOK_URL=https://hooks.slack.com/services/YOUR/WEBHOOK/URL

# Models
LLAMA_GUARD_MODEL_PATH=meta-llama/LlamaGuard-7b
SHIELDGEMMA_MODEL_PATH=google/shieldgemma-2b
MODEL_TIMEOUT_MS=5000
```

## SLOs

- **Latency**: p95 ≤ 150ms added overhead
- **Security**: ≥90% exploit block rate
- **Accuracy**: ≤1% false positive rate on benign calls
- **Availability**: ≥99.5% proxy uptime

## Infrastructure

All services run locally via Docker Compose:

- **PostgreSQL** (port 5432) - Decision logs
- **Redis** (port 6379) - Caching
- **Grafana** (port 3000) - Dashboards
- **Tempo** (port 4317/4318) - Distributed tracing
- **Loki** (port 3100) - Log aggregation

Access Grafana: http://localhost:3000 (no auth required in dev)

## Documentation

- `docs/PROJECT_CONTEXT.md` - Project overview and decisions
- `docs/API.md` - Proxy API endpoints (Partner A)
- `docs/DEMO.md` - Demo script (Partner A)
- `docs/RUNBOOK.md` - Operations guide (Partner A)

## License

MIT

## Contributing

See work plan in `docs/PROJECT_CONTEXT.md` for team roles and task breakdown.
