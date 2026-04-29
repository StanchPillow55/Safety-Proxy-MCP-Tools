# 🗺️ Repo Map - Safety-Proxy

**What it is:** A security proxy that mediates Model Context Protocol (MCP) tool calls with policy-as-code enforcement (OPA Rego + Python DSL) and AI safety models (Llama-Guard, ShieldGemma).
**Evidence:** `README.md:8`

**Who it's for:** Teams deploying AI agents that need audit-grade security controls over tool invocations.

---

## 📁 Key Directories

| Directory | Purpose | Evidence |
|-----------|---------|----------|
| `proxy/` | FastAPI server + decision engine | `proxy/main.py`, `proxy/decision_engine.py` |
| `models/` | Safety model adapters | `models/llama_guard/`, `models/shieldgemma/` |
| `exploit/` | Security test suite (benign + attack seeds) | `exploit/run.py`, `exploit/seeds/` |
| `infra/` | Docker Compose + Helm charts | `infra/docker-compose.yml`, `infra/helm/` |
| `policies/` | OPA Rego policy bundles | `policies/` |
| `tests/` | Unit + integration tests | `tests/test_*.py` |
| `docs/` | Project documentation | `docs/*.md` |
| `dashboard/` | Ops UI for decisions | `dashboard/` |
| `sdk/` | Client SDK | `sdk/` |

---

## 🚪 Entry Points

### Server
- **Main server:** `proxy_server.py:21-80` — Uvicorn entrypoint
- **FastAPI app:** `proxy/main.py:21-25` — App definition
- **Decision endpoint:** `proxy/main.py:182-200` — `POST /mcp/call`

### Key Modules
- **Decision Engine:** `proxy/decision_engine.py:81` — `evaluate_request()`
- **Safety Router:** `models/safety_router.py:87-142` — Model orchestration
- **Policy Manager:** `proxy/policy_manager.py` — OPA bundle loading
- **DSL Evaluator:** `proxy/dsl.py` — Python policy DSL

---

## ⚙️ How to Run/Build/Test

### Server
```bash
# Install dependencies
pip install -r requirements-dev.txt

# Start infrastructure
make docker-up  # or: docker compose -f infra/docker-compose.yml up -d

# Start server
python proxy_server.py  # Runs on http://localhost:8000
```
**Evidence:** `README.md:32-46`, `proxy_server.py:21-68`

### Tests
```bash
make test           # Unit tests with coverage
make exploit        # Exploit suite (attack + benign)
make load-test      # Locust load tests
make chaos-test     # Failure scenario tests
```
**Evidence:** `README.md:48-62`, `pyproject.toml:44-51`

### Lint/Format
```bash
make format   # Black + Ruff
make lint     # Ruff + mypy
make precommit # Setup pre-commit hooks
```
**Evidence:** `README.md:183-196`

---

## 🔑 Configuration

**Primary config:** `.env.local` (see `README.md:209-228`)

| Variable | Purpose | Default |
|----------|---------|---------|
| `DATABASE_URL` | PostgreSQL connection | Required |
| `REDIS_URL` | Redis cache | `redis://localhost:6379/0` |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | OpenTelemetry collector | `http://localhost:4318` |
| `MODEL_TIMEOUT_MS` | Safety model timeout | 5000 |
| `SLACK_WEBHOOK_URL` | Alert destination | Optional |

---

## 📊 SLOs

| Metric | Target | Evidence |
|--------|--------|----------|
| Latency p95 | ≤150ms overhead | `README.md:232` |
| Exploit block rate | ≥90% | `README.md:233` |
| False positive rate | ≤1% | `README.md:234` |
| Availability | ≥99.5% | `README.md:235` |
