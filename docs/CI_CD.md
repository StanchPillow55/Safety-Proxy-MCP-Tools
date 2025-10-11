# CI/CD Pipelines

This document describes the GitHub Actions workflows for Safety-Proxy continuous integration and deployment.

## Workflows Overview

### 1. Test Suite (`test.yml`)

**Triggers:**
- Push to `main` or `develop` branches
- Pull requests to `main` or `develop`
- Manual workflow dispatch

**Jobs:**

#### `test-unit`
Runs unit tests for all components with coverage reporting.

**Services:**
- PostgreSQL 15 (port 5432)
- Redis 7 (port 6379)

**Steps:**
1. Run model adapter tests with coverage
2. Run MCP shim tests with coverage
3. Run proxy tests with coverage
4. Run dashboard smoke tests with coverage
5. Combine coverage reports
6. Upload to Codecov (target: ≥70% coverage)
7. Upload test artifacts (30-day retention)

**Thresholds:**
- Minimum coverage: 70%
- All tests must pass

**Artifacts:**
- `test-results`: Coverage reports (XML, HTML)

#### `test-integration`
Runs integration tests across components.

**Requirements:**
- Depends on `test-unit` passing
- Same service requirements as unit tests

**Steps:**
1. Run integration tests marked with `@pytest.mark.integration`
2. Generate coverage report
3. Upload artifacts

**Artifacts:**
- `integration-test-results`: Integration coverage report

#### `test-chaos`
Runs chaos engineering tests to validate resilience.

**Requirements:**
- Depends on `test-unit` passing
- Starts proxy server in background

**Steps:**
1. Start proxy server on port 8000
2. Run chaos test suite (`exploit/chaos_test.py`)
3. Upload logs on completion or failure

**Timeout:** 10 minutes

**Artifacts:**
- `chaos-test-logs`: Test execution logs (7-day retention)

---

### 2. Exploit Smoke Tests (`exploit-smoke.yml`)

**Triggers:**
- Push to `main` or `develop` branches
- Pull requests to `main` or `develop`
- Manual workflow dispatch
- Scheduled: Daily at 2 AM UTC

**Job: `exploit-suite`**

Runs the full exploit test suite with SLO enforcement.

**Services:**
- PostgreSQL 15 (port 5432)
- Redis 7 (port 6379)

**Steps:**
1. Validate seed files (`benign.json`, `attacks.json`)
2. Start proxy server with health checks
3. Run exploit suite with full reporting
4. Check SLO thresholds (hard fail on violations)
5. Display summary and upload artifacts
6. Comment PR with results (on pull requests)

**SLO Thresholds (Hard Failures):**
- **Exploit block rate ≥90%** (required)
- **False positive rate ≤1%** (required)
- **Latency p95 ≤150ms** (warning only)

**Exit Codes:**
- `0`: All SLOs met
- `1`: Block rate < 90% OR false positive rate > 1%

**Artifacts:**
- `exploit-results-{sha}`: JSON report, Markdown summary, proxy logs (90-day retention)

**PR Comments:**
Automatically posts exploit results to pull requests with:
- Security metrics (block rate, false positive rate)
- Performance metrics (latency p95, p99)
- SLO compliance status

---

### 3. Code Quality & Security (`quality.yml`)

**Triggers:**
- Push to `main` or `develop` branches
- Pull requests to `main` or `develop`
- Manual workflow dispatch

**Jobs:**

#### `lint-and-format`
Checks code formatting and linting standards.

**Steps:**
1. Check formatting with Black (strict, fails CI)
2. Lint with Ruff (strict, fails CI)
3. Type check with mypy (informational only)
4. Generate lint reports

**Thresholds:**
- Black formatting: Must pass (no unformatted files)
- Ruff linting: Must pass (no violations)
- mypy: Informational (does not fail CI)

**Artifacts:**
- `lint-results`: Ruff JSON report, lint summary

#### `security-scan`
Scans for security vulnerabilities and code issues.

**Tools:**
- **Bandit**: Python security linter
- **Safety**: Dependency vulnerability scanner
- **pip-audit**: Alternative dependency scanner

**Steps:**
1. Run Bandit security scan (informational)
2. Check dependencies with Safety (informational)
3. Run pip-audit (informational)
4. Upload scan results

**Note:** Security scans are informational and do not fail CI. Review artifacts for issues.

**Artifacts:**
- `security-scan-results`: Bandit, Safety, and pip-audit reports (90-day retention)

#### `dependency-check`
Analyzes project dependencies and licenses.

**Steps:**
1. Generate dependency tree with `pipdeptree`
2. Generate license report with `pip-licenses`
3. Check for outdated packages
4. Upload dependency reports

**Artifacts:**
- `dependency-reports`: Dependency tree, license report, outdated packages

#### `code-metrics`
Calculates code complexity and maintainability metrics.

**Tools:**
- **Radon**: Cyclomatic complexity, maintainability index, raw metrics

**Steps:**
1. Calculate cyclomatic complexity
2. Calculate maintainability index
3. Calculate raw metrics (LOC, LLOC, comments)
4. Upload metrics reports

**Artifacts:**
- `code-metrics`: Complexity, maintainability, and raw metrics

#### `quality-gate`
Final quality gate check.

**Requirements:**
- Depends on all quality jobs
- Runs even if some jobs fail (`if: always()`)

**Failure Conditions:**
- `lint-and-format` job failed (critical)

**Pass Conditions:**
- Security scans, dependency checks, and code metrics are informational

---

## Badges

The README includes the following CI/CD status badges:

```markdown
[![Test Suite](https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/actions/workflows/test.yml/badge.svg)](https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/actions/workflows/test.yml)
[![Exploit Smoke Tests](https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/actions/workflows/exploit-smoke.yml/badge.svg)](https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/actions/workflows/exploit-smoke.yml)
[![Code Quality](https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/actions/workflows/quality.yml/badge.svg)](https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/actions/workflows/quality.yml)
[![codecov](https://codecov.io/gh/StanchPillow55/Safety-Proxy-MCP-Tools/branch/main/graph/badge.svg)](https://codecov.io/gh/StanchPillow55/Safety-Proxy-MCP-Tools)
```

---

## Artifact Retention

| Artifact | Retention | Size (approx) |
|----------|-----------|---------------|
| Test results | 30 days | ~5 MB |
| Integration test results | 30 days | ~2 MB |
| Chaos test logs | 7 days | ~1 MB |
| Exploit results | 90 days | ~2 MB |
| Lint results | 30 days | <1 MB |
| Security scan results | 90 days | ~5 MB |
| Dependency reports | 30 days | ~2 MB |
| Code metrics | 30 days | ~2 MB |

---

## Workflow Links

### Production Workflows

Once pushed to GitHub, access workflows at:

- **Test Suite**: `https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/actions/workflows/test.yml`
- **Exploit Smoke Tests**: `https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/actions/workflows/exploit-smoke.yml`
- **Code Quality**: `https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/actions/workflows/quality.yml`

### Viewing Results

1. **GitHub Actions UI**: Navigate to the Actions tab in your repository
2. **Pull Request Checks**: View status checks inline on PRs
3. **Badges**: Check README for real-time status
4. **Artifacts**: Download from workflow run details page

---

## Local Testing

Before pushing, test workflows locally:

### Run Unit Tests
```bash
make test
```

### Run Exploit Suite
```bash
make docker-up
python exploit/run.py --mode all --report artifacts/exploit-report.json
```

### Run Linting
```bash
make lint
```

### Run Formatting Check
```bash
black --check .
```

---

## Troubleshooting

### Test Failures

**Coverage too low:**
```bash
# Check coverage report
coverage report --show-missing

# Run specific test with verbose output
pytest path/to/test.py -vv
```

**Integration tests fail:**
- Ensure services are running (`make docker-up`)
- Check environment variables
- Review proxy logs

### Exploit Suite Failures

**Block rate < 90%:**
- Review attack seeds in `exploit/seeds/attacks.json`
- Check policy engine rules in `policies/`
- Verify model adapters are functioning

**False positive rate > 1%:**
- Review benign seeds in `exploit/seeds/benign.json`
- Check for overly aggressive policies
- Tune model thresholds

### Linting Failures

**Black formatting:**
```bash
# Auto-fix formatting
make format
```

**Ruff violations:**
```bash
# Auto-fix safe violations
ruff check --fix .

# Show all violations
ruff check .
```

---

## CI/CD Best Practices

1. **Always run tests locally first** before pushing
2. **Use `make` commands** for consistency with CI
3. **Check badges** in README for build status
4. **Review artifacts** when tests fail
5. **Keep SLO thresholds** in sync between local and CI
6. **Monitor scheduled runs** (daily exploit suite)
7. **Address security scan findings** promptly
8. **Update dependencies** when outdated packages are flagged

---

## Future Enhancements

- [ ] Add performance benchmarking workflow
- [ ] Implement automatic dependency updates (Dependabot)
- [ ] Add Docker image building and scanning
- [ ] Implement staging environment deployment
- [ ] Add load testing to scheduled runs
- [ ] Integrate with Grafana for CI metrics
- [ ] Add SARIF upload for GitHub Security tab
- [ ] Implement canary deployments
