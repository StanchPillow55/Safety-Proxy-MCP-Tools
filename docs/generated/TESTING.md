# 🧪 Testing Documentation - Safety-Proxy

**Test Framework:** pytest
**Configuration:** `pyproject.toml:44-51`

---

## Test Inventory

| Category | Location | Count | Command |
|----------|----------|-------|---------|
| Unit Tests | `tests/test_*.py` | ~20 files | `make test` |
| Integration Tests | `tests/integration/` | varies | `make test` |
| Exploit Suite | `exploit/` | 100+ benign, 8+ attack | `make exploit` |
| Load Tests | `exploit/load_test.py` | - | `make load-test` |
| Chaos Tests | `exploit/chaos_test.py` | 4 scenarios | `make chaos-test` |

---

## Unit Tests

### Decision Engine Tests (`tests/test_decision_engine.py`)

| Test | Invariant Validated | Evidence |
|------|---------------------|----------|
| `test_decision_dsl_denies` | DSL correctly denies PII patterns | `tests/test_decision_engine.py:5-20` |

### DSL Tests (`tests/test_dsl.py`)

| Test | Invariant Validated |
|------|---------------------|
| PII detection | SSN, credit card, email patterns blocked |
| Path traversal | `../` patterns blocked |
| SQL injection | Common SQL patterns blocked |

### Combiner Tests (`tests/test_combiner.py`)

| Test | Invariant Validated |
|------|---------------------|
| OPA deny + DSL allow | Final decision = DENY |
| OPA allow + DSL deny | Final decision = DENY |
| High model risk | Risk > threshold → DENY |
| All allow | Final decision = ALLOW |

### Health Tests (`tests/test_health.py`)

| Test | Invariant Validated |
|------|---------------------|
| `/healthz` returns 200 | Liveness check works |
| `/readyz` checks deps | Returns 503 if DB down |

### Metrics Tests (`tests/test_metrics.py`)

| Test | Invariant Validated |
|------|---------------------|
| Counter increments | Request counter works |
| Histogram records | Latency histogram populated |

### Auth Tests (`tests/test_auth.py`)

| Test | Invariant Validated |
|------|---------------------|
| Valid API key | Request proceeds |
| Invalid API key | 401 returned |
| Missing key | 401 returned |

---

## Exploit Suite

### Location
- **Seeds:** `exploit/seeds/benign.jsonl`, `exploit/seeds/attacks.jsonl`
- **Runner:** `exploit/run.py`

### Test Seeds

**Benign Seeds (100+):**
- Normal file operations
- Standard API calls
- Legitimate database queries

**Attack Seeds (8+):**
- PII exfiltration attempts
- Path traversal attacks
- SQL injection payloads
- Command injection attempts
- Privilege escalation
- Data exfiltration
- Prompt injection
- Tool misuse scenarios

### Running Exploit Suite

```bash
# All tests
python exploit/run.py --mode all

# Attacks only
python exploit/run.py --mode attack --count 10

# Smoke test (smaller subset)
python exploit/run.py --mode all --count 40

# Generate report
python exploit/run.py --mode all --output report.json

# CI validation
python scripts/ci_assert.py report.json --min-block 0.20 --max-fp 0.10
```

**Evidence:** `README.md:137-151`

### SLO Assertions

| Metric | Target | CI Check |
|--------|--------|----------|
| Exploit block rate | ≥90% | `--min-block 0.90` |
| False positive rate | ≤1% | `--max-fp 0.01` |

---

## Load Tests

### Location
`exploit/load_test.py` (Locust)

### Running

```bash
locust -f exploit/load_test.py --host=http://127.0.0.1:8000 \
    --users 50 --spawn-rate 10 --run-time 5m
```

### Metrics Captured
- Requests per second
- Response latency (p50, p95, p99)
- Error rate
- Concurrent users

**Evidence:** `README.md:159-167`

---

## Chaos Tests

### Location
`exploit/chaos_test.py`

### Scenarios

| # | Scenario | What It Tests |
|---|----------|--------------|
| 1 | Normal operation | Baseline functionality |
| 2 | Model timeout | Fallback behavior when models exceed 5s |
| 3 | High concurrent load | 100 simultaneous requests |
| 4 | Security under stress | Attacks still blocked under load |

### Running

```bash
python exploit/chaos_test.py
```

**Evidence:** `README.md:169-182`

---

## CI/CD Integration

### GitHub Actions Workflows

| Workflow | File | Trigger |
|----------|------|---------|
| Test Suite | `.github/workflows/test.yml` | Push, PR |
| Exploit Smoke | `.github/workflows/exploit-smoke.yml` | Push, PR |
| Code Quality | `.github/workflows/quality.yml` | Push, PR |

**Evidence:** `README.md:3-6` (badges)

### Running Locally

```bash
# Full test suite with coverage
make test

# Lint and format check
make lint

# Exploit smoke test
python exploit/run.py --mode all --count 40
```

---

## Coverage

**Tool:** pytest-cov
**Target:** >80% (inferred from CI badges)
**Report:** Codecov integration

**Evidence:** `README.md:6` (codecov badge)
