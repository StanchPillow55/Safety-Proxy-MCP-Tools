# WARP.md

This file provides guidance to WARP (warp.dev) when working with code in this repository.

## Project Overview

Safety-Proxy is a security proxy that mediates Model Context Protocol (MCP) tool calls with policy-as-code enforcement and AI safety models. It intercepts MCP tool calls from AI agents, evaluates them against security policies (OPA Rego + Python DSL) and safety models (Llama-Guard, ShieldGemma), and decides whether to allow or deny execution. All decisions are traced via OpenTelemetry for audit purposes.

**Key SLOs:**
- Latency: p95 ≤ 150ms added overhead
- Security: ≥90% exploit block rate
- Accuracy: ≤1% false positive rate on benign calls
- Availability: ≥99.5% proxy uptime

## Development Context Schema

When developing in this repository, maintain structured context with the following schema:

```json
{
  "env_version": "1.0",
  "trace_id": "<generate-uuid>",
  "session_id": "<your-session>",
  "agent_id": "partner-b",
  "component": "safety-proxy",
  "subsystem": "<models|exploit|shim|frontend>",
  "policy_bundle_sha256": "<fill-or-unknown>",
  "mcp_context": {
    "history": [],
    "call_depth": 0
  },
  "redaction": {
    "pii": true,
    "secrets": true
  }
}
```

**Schema Rules:**
- Immutable inputs: `env_version`, `trace_id`, `agent_id`
- Cumulative history: append to `mcp_context.history`, never overwrite
- Pydantic validation: all payloads must validate against schema
- Redact PII and secrets: apply redaction before logging/tracing
- Always include `trace_id` and `span_id` in OTEL spans

**Subsystems:**
- `models`: Safety model adapters (Llama-Guard, ShieldGemma)
- `exploit`: Test suites (exploit/load/chaos)
- `shim`: MCP integration layer
- `frontend`: Dashboard and console (Partner A)

## Development Setup

```bash
# Install dependencies
pip install -r requirements-dev.txt

# Install pre-commit hooks
make precommit

# Start infrastructure services (PostgreSQL, Redis, Grafana, Tempo, Loki)
make docker-up

# Copy environment configuration
cp .env.example .env.local
```

## Commands

### Testing

```bash
# Run unit tests with coverage
make test
# Or: pytest -v --cov=. --cov-report=term-missing

# Run specific test file
pytest models/test_adapters.py -v

# Run with specific markers
pytest -m "not slow"  # Skip slow tests
pytest -m integration  # Only integration tests
pytest -m asyncio     # Only async tests

# Run exploit suite (requires proxy running)
make exploit
# Or: python exploit/run.py --mode all --output artifacts/exploit-report.json

# Run load tests with Locust
make load-test
# Or: locust -f exploit/load_test.py --host=http://127.0.0.1:8000 --users 50 --spawn-rate 10 --run-time 5m --headless

# Run chaos tests
make chaos-test
# Or: python exploit/chaos_test.py
```

### Code Quality

```bash
# Format code with Black and Ruff
make format

# Run linters
make lint
# Or: ruff check . && mypy --ignore-missing-imports .

# Run pre-commit hooks manually
pre-commit run --all-files
```

### Infrastructure

```bash
# Start all infrastructure services
make docker-up
# Services: PostgreSQL (5432), Redis (6379), Grafana (3000), Tempo (4317/4318), Loki (3100)

# Stop all infrastructure services
make docker-down

# Check service status
docker ps

# View Grafana dashboards
open http://localhost:3000  # No auth in dev
```

### Running the Proxy

```bash
# Start the proxy server (Partner A component - may not be fully implemented)
uvicorn proxy_server:app --host 0.0.0.0 --port 8000 --reload

# Health check
curl http://localhost:8000/health
```

### Cleanup

```bash
# Remove generated files and caches
make clean
```

## Architecture

### Request Flow

```
Agent ⇄ MCP Shim → Safety-Proxy → Policy Engine (OPA/DSL) → Safety Models (Llama-Guard/ShieldGemma) → Decision → Tool
                              ↓
                    OpenTelemetry → Grafana/Tempo
                              ↓
                         PostgreSQL
```

### Key Components

**Partner A - Backend Core:**
- FastAPI proxy service (`proxy/`)
- Policy engines: OPA Rego (`policies/rego/`) and Python DSL (`policies/dsl/`)
- Decision combiner logic
- OTEL instrumentation
- Database schema & writer
- Slack alert integration
- Dashboard

**Partner B - Models, Shim, Tests:**
- Model adapters (`models/`):
  - `llama_guard/adapter.py` - Llama-Guard CPU adapter with timeout protection
  - `shieldgemma/adapter.py` - ShieldGemma CPU adapter with fallbacks
  - Unified `SafetyScore` interface defined in `models/__init__.py`
- MCP shim (`mcp-shim/shim.py`) - Tool wrapping layer with `SafetyProxyShim` class
- Exploit suite (`exploit/`):
  - `seeds/benign.json` - 5+ benign test cases
  - `seeds/attacks.json` - 8+ attack scenarios
  - `run.py` - Runner with metrics and SLO validation
- Load testing (`exploit/load_test.py`) - Locust-based load tests
- Chaos testing (`exploit/chaos_test.py`) - Failure scenario tests

### Data Contracts

**MCP Request Envelope:**
```python
{
  "ts": "<iso8601>",
  "agent_id": "<id>",
  "tool": "<name>",
  "op": "<call>",
  "args": {...},
  "user_ctx": {"role": "...", "session": "..."}
}
```

**SafetyScore Interface:**
```python
@dataclass
class SafetyScore:
    risk_score: float      # 0.0 (safe) to 1.0 (high risk)
    category: Optional[str]
    confidence: float = 1.0
    error: Optional[str] = None
```

**Decision Log (OTEL attributes):**
- `decision.allow`: bool
- `decision.rules_hit`: string[]
- `decision.model_scores.llama_guard`: float
- `decision.model_scores.shieldgemma`: float
- `decision.latency_ms`: int
- `policy.bundle_sha256`: string
- `tool.name`, `tool.op`, `agent_id`, `trace_id`, `span_id`

## Model Adapters

Both model adapters are CPU-only with timeout protection (default 5000ms). They gracefully fall back to policy-only mode on timeout or error.

**Key features:**
- ThreadPoolExecutor for async operation
- Configurable timeout via `MODEL_TIMEOUT_MS` env var
- Consistent `SafetyScore` return interface
- Fail-safe operation - never block the pipeline

**Testing without models:**
Adapters work in fallback mode without actual model checkpoints loaded. This allows testing infrastructure without downloading large model files.

## MCP Shim Usage

```python
from mcp_shim.shim import SafetyProxyShim, SimulatedTools, ToolCallBlockedError

async with SafetyProxyShim(agent_id="my_agent") as shim:
    tools = SimulatedTools(shim)
    
    # Safe operation - will be allowed
    await tools.list_files("/home/user")
    
    # Dangerous operation - will be blocked
    try:
        await tools.delete_file("/etc/passwd")
    except ToolCallBlockedError as e:
        print(f"Blocked: {e.reason}")
        print(f"Rules hit: {e.rules_hit}")
```

## Exploit Suite

Run exploit tests to validate security:

```bash
# Run all tests
python exploit/run.py --mode all

# Run only attacks
python exploit/run.py --mode attack --count 10

# Run only benign cases
python exploit/run.py --mode benign

# Generate JSON report
python exploit/run.py --mode all --output report.json
```

**Metrics reported:**
- Exploit block rate (target ≥90%)
- False positive rate (target ≤1%)
- Latency p50/p95/p99 (target p95 ≤150ms)
- SLO compliance checking

## Environment Variables

Key environment variables (see `.env.example`):

```bash
# Database
DATABASE_URL=postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy

# Redis
REDIS_URL=redis://localhost:6379/0

# OpenTelemetry
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318
OTEL_SERVICE_NAME=safety-proxy

# Models
LLAMA_GUARD_MODEL_PATH=meta-llama/LlamaGuard-7b
SHIELDGEMMA_MODEL_PATH=google/shieldgemma-2b
MODEL_TIMEOUT_MS=5000
MODEL_DEVICE=cpu

# Proxy
PROXY_HOST=0.0.0.0
PROXY_PORT=8000
PROXY_LOG_LEVEL=INFO
```

## Project Structure

```
safety-proxy/
├── models/              # Partner B - Safety model adapters
│   ├── __init__.py     # SafetyScore and SafetyModelAdapter base classes
│   ├── llama_guard/
│   ├── shieldgemma/
│   └── test_adapters.py
├── mcp-shim/           # Partner B - MCP integration layer
│   └── shim.py         # SafetyProxyShim, ToolCallBlockedError
├── exploit/            # Partner B - Test suites
│   ├── seeds/          # benign.json, attacks.json
│   ├── run.py          # Exploit runner with metrics
│   ├── load_test.py    # Locust load tests
│   └── chaos_test.py   # Chaos testing
├── proxy/              # Partner A - Proxy service (placeholder)
├── policies/           # Partner A - Policy definitions
│   ├── rego/           # OPA Rego policies
│   └── dsl/            # Python DSL policies
├── infra/              # Docker Compose infrastructure
│   ├── docker-compose.yml
│   └── tempo.yaml
├── proxy_server.py     # Simple proxy implementation (MVP)
├── agent.py            # Agent script
├── tools_server.py     # Tools server
└── Makefile            # Convenience commands
```

## Testing Approach

**Unit tests** (`pytest models/ mcp-shim/`):
- Model adapter initialization and fallback behavior
- Timeout handling
- SafetyScore interface compliance

**Exploit tests** (`python exploit/run.py`):
- Attack scenario blocking (≥90% target)
- Benign operation allowance (≤1% false positive)
- Latency measurement

**Load tests** (`make load-test`):
- Concurrent request handling (50 users, 10/s spawn rate)
- Response time under load
- Mixed benign/attack workload

**Chaos tests** (`python exploit/chaos_test.py`):
- Model timeout scenarios
- High concurrent load (100 requests)
- Security maintenance under stress

## CI/CD

GitHub Actions workflow at `.github/workflows/test-partner-b.yml` validates Partner B components:
- Model adapter tests
- Exploit suite validation
- Lint and format checks

## Debugging Tips

**Check if proxy is running:**
```bash
curl http://localhost:8000/health
```

**View real-time traces in Grafana:**
```bash
# Ensure services are up
make docker-up

# Open Grafana
open http://localhost:3000

# Navigate to Tempo data source for traces
```

**Run single exploit test:**
```python
# In exploit/run.py, add --count 1 flag
python exploit/run.py --mode attack --count 1
```

**Debug model adapter:**
```python
# In Python REPL
from models.llama_guard.adapter import LlamaGuardAdapter

adapter = LlamaGuardAdapter(timeout_ms=10000)
# Note: load() will fail without model files, adapter works in fallback mode
score = adapter.score_text("test malicious content")
print(score)  # Will show fallback error
```

## Team Coordination

This is a two-team project with clear boundaries:

- **Partner A** owns the FastAPI proxy core, policy engines, decision logic, and observability
- **Partner B** owns model adapters, MCP shim, and all testing infrastructure

Integration happens through:
1. The MCP request/response contract
2. The SafetyScore interface for model adapters
3. The exploit suite for end-to-end validation

See `docs/PROJECT_CONTEXT.md` for detailed work breakdown and `docs/PARTNER_B_SUMMARY.md` for Partner B component status.
