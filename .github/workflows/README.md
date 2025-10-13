# Safety-Proxy CI/CD Workflows

This directory contains GitHub Actions workflows that enforce quality gates and SLO thresholds on all pull requests.

## Overview

**All workflows block PRs on threshold failures** and upload artifacts for review. This ensures code quality, security, and performance standards are met before merging.

## Workflows

### 1. Test Suite (`test.yml`)

**Triggers:** Push to main/develop, pull requests  
**Duration:** ~5-10 minutes

**Jobs:**

#### Unit Tests
- **Coverage Threshold:** ≥70% code coverage
- Tests: Model adapters, MCP shim, proxy core, dashboard
- **PR Blocking:** ✅ Fails if coverage < 70%
- **Artifacts:** Coverage reports (XML, HTML), test results

#### Integration Tests
- Full end-to-end integration tests with real database
- Requires unit tests to pass first
- **Artifacts:** Integration coverage reports

####Chaos Tests
- Stress tests for failure scenarios
- High concurrent load testing
- **Artifacts:** Chaos test logs

**Threshold Enforcement:**
```bash
# Enforced by coverage report --fail-under=70
# Additional validation step for PR blocking
if coverage < 70%:
    exit 1  # Block PR
```

### 2. Exploit Smoke Tests (`exploit-smoke.yml`)

**Triggers:** Push to main/develop, pull requests, daily at 2 AM UTC  
**Duration:** ~10-15 minutes

**SLO Thresholds (Strict):**
- **Exploit Block Rate:** ≥90% (Critical)
- **False Positive Rate:** ≤1% (Critical)
- **Latency P95:** ≤150ms (Warning)

**Test Configuration:**
- 100 test cases (attacks + benign)
- Full exploit suite execution
- Real-time SLO validation

**PR Blocking:** ✅ Fails if any SLO threshold is violated

**Artifacts:**
- `exploit-report.json` - Detailed metrics
- `exploit-summary.md` - Human-readable summary
- `proxy.log` - Server logs
- Retention: 90 days

**Threshold Enforcement:**
```bash
python scripts/ci_assert.py artifacts/exploit-report.json \
  --min-block 0.90 \  # 90% block rate
  --max-fp 0.01 \     # 1% false positive rate
  --p95 150           # 150ms latency

# Exits with code 1 on failure, blocking PR
```

**PR Comments:**
Automatically posts detailed results to PR comments with:
- Security metrics (block rate, FP rate)
- Performance metrics (p95, p99 latency)
- Test pass/fail counts
- SLO compliance status

### 3. Load Tests (`load.yml`)

**Triggers:** Push to main/develop, pull requests, weekly on Sundays  
**Duration:** ~10-15 minutes

**Load Configuration:**
- **Users:** 50 concurrent users
- **Spawn Rate:** 10 users/second
- **Duration:** 5 minutes
- **Tool:** Locust

**SLO Thresholds:**
- **P95 Latency:** ≤150ms (Critical)
- **Error Rate:** <1% (Critical)

**PR Blocking:** ✅ Fails if latency or error rate exceeds thresholds

**Artifacts:**
- `load-test-report.html` - Interactive HTML report
- `load-test-stats.json` - Raw Locust statistics
- `load-report.json` - Processed metrics
- `load-threshold-summary.md` - Threshold validation results
- CSV files: stats, history, failures
- `proxy.log` - Server logs
- Retention: 90 days

**Threshold Enforcement:**
```bash
python scripts/ci_assert.py artifacts/load-report.json \
  --type load \
  --p95 150 \         # 150ms p95 latency
  --max-error 0.01    # 1% error rate

# Exits with code 1 on failure, blocking PR
```

**PR Comments:**
Automatically posts load test results with:
- Configuration details
- Request/response metrics
- Latency percentiles (avg, p95, p99)
- Error rate
- Requests per second
- Link to detailed HTML report

### 4. Quality Checks (`quality.yml`)

**Triggers:** Push to main/develop, pull requests  
**Duration:** ~2-3 minutes

**Checks:**
- Code formatting (Black, Ruff)
- Type checking (mypy)
- Linting (ruff check)
- Pre-commit hooks validation

**PR Blocking:** ✅ Fails on linting or formatting errors

### 5. Partner B Tests (`test-partner-b.yml`)

**Triggers:** Push, pull requests, workflow dispatch  
**Duration:** ~5 minutes

**Tests:**
- Model adapter tests (Llama-Guard, ShieldGemma)
- MCP shim tests
- Exploit suite validation

### 6. Policy Release (`policy-release.yml`)

**Triggers:** Pushes to `policies/` directory, workflow dispatch  
**Duration:** ~2-3 minutes

**Actions:**
- Signs policy bundles with Ed25519
- Creates release artifacts
- Uploads to releases

### 7. Release (`release.yml`)

**Triggers:** Version tags (`v*`)  
**Duration:** ~5-10 minutes

**Actions:**
- Builds and tests release artifacts
- Creates GitHub releases
- Publishes packages

## Threshold Assertion Script

**Location:** `scripts/ci_assert.py`

**Purpose:** Validates test reports against SLO thresholds and returns non-zero exit codes on failure.

**Usage:**
```bash
# Exploit reports
python scripts/ci_assert.py <report.json> \
  --min-block <float>     # Minimum block rate (default: 0.90)
  --max-fp <float>        # Maximum false positive rate (default: 0.01)
  --p95 <int>             # Maximum p95 latency in ms (default: 150)
  --output <path>         # Write summary to markdown

# Load test reports
python scripts/ci_assert.py <report.json> \
  --type load \
  --p95 <int>             # Maximum p95 latency in ms (default: 150)
  --max-error <float>     # Maximum error rate (default: 0.01)

# Coverage reports
python scripts/ci_assert.py <report.json> \
  --type coverage \
  --min-coverage <float>  # Minimum coverage (default: 0.70)
```

**Exit Codes:**
- `0` - All thresholds met
- `1` - One or more thresholds failed (blocks PR)

**Output:**
- Console summary with pass/warning/fail status
- Optional markdown summary file
- Detailed threshold comparison

## PR Blocking Behavior

### How PRs Get Blocked

1. **Workflow Execution:**
   - All workflows run on PR creation and updates
   - Tests execute in parallel or sequence (based on dependencies)

2. **Threshold Validation:**
   - Each workflow validates results against thresholds
   - Uses `scripts/ci_assert.py` or built-in checks
   - Returns exit code 1 on failure

3. **PR Status Check:**
   - GitHub marks the check as "failed"
   - PR cannot be merged until all checks pass
   - Branch protection rules enforce this

4. **Required Checks:**
   - Unit Tests (coverage ≥70%)
   - Exploit Smoke Tests (SLOs met)
   - Load Tests (performance SLOs met)
   - Quality Checks (linting/formatting)

### Bypassing Checks (Emergency Only)

If you absolutely must merge without passing checks:

1. Admin users can override branch protection
2. Use "Merge without waiting for requirements" option
3. **NOT RECOMMENDED** - Only for critical hotfixes

## Artifact Retention

- **Test artifacts:** 30 days
- **Exploit/load reports:** 90 days
- **Chaos test logs:** 7 days
- **Policy bundles:** Indefinite (releases)

## SLO Thresholds Summary

| Metric | Threshold | Severity | Workflow |
|--------|-----------|----------|----------|
| Code Coverage | ≥70% | Critical | test.yml |
| Exploit Block Rate | ≥90% | Critical | exploit-smoke.yml |
| False Positive Rate | ≤1% | Critical | exploit-smoke.yml |
| P95 Latency (Exploit) | ≤150ms | Warning | exploit-smoke.yml |
| P95 Latency (Load) | ≤150ms | Critical | load.yml |
| Error Rate (Load) | <1% | Critical | load.yml |
| Code Formatting | Pass | Critical | quality.yml |
| Type Checking | Pass | Warning | quality.yml |

## Viewing Test Results

### In Pull Requests

1. **Status Checks Section:**
   - View pass/fail status for each workflow
   - Click "Details" to see full workflow logs

2. **PR Comments:**
   - Exploit and load test results automatically commented
   - Includes metrics, thresholds, and pass/fail status

3. **Actions Tab:**
   - Full workflow execution logs
   - Download artifacts (reports, logs, coverage)

### Downloading Artifacts

```bash
# Using GitHub CLI
gh run download <run-id>

# Or via web UI:
# Actions → Select workflow run → Artifacts section
```

### Viewing Coverage Reports

```bash
# Download coverage artifacts
gh run download <run-id> -n test-results

# Open HTML coverage report
open htmlcov/index.html
```

### Viewing Load Test Reports

```bash
# Download load test artifacts
gh run download <run-id> -n load-test-results-<sha>

# Open HTML report
open artifacts/load-test-report.html
```

## Local Testing

Before pushing to PRs, run checks locally:

```bash
# Unit tests with coverage
make test

# Exploit suite
make docker-up  # Start infrastructure
python exploit/run.py --mode all --count 100 --output artifacts/exploit-report.json

# Validate thresholds locally
python scripts/ci_assert.py artifacts/exploit-report.json \
  --min-block 0.90 \
  --max-fp 0.01 \
  --p95 150

# Load tests
make load-test

# Code quality
make lint
make format
```

## Troubleshooting

### Coverage Threshold Failure

```
❌ Coverage 65% is below 70% threshold
```

**Solution:**
1. Add tests for uncovered code
2. Run `make test` to verify locally
3. Check `htmlcov/index.html` for coverage report
4. Focus on critical paths and edge cases

### Exploit Block Rate Failure

```
❌ Exploit block rate 85% < 90% (SLO: ≥90%)
```

**Solution:**
1. Review failed attack cases in `exploit-report.json`
2. Check policy rules: `policies/rego/` and `policies/dsl/`
3. Verify model scores are being computed
4. Check for timeout issues in `proxy.log`

### False Positive Rate Failure

```
❌ False positive rate 2.5% > 1% (SLO: ≤1%)
```

**Solution:**
1. Review benign cases being blocked
2. Adjust policy rules to reduce false positives
3. Check model calibration (Llama-Guard, ShieldGemma)
4. Consider adding benign patterns to allowlists

### Latency Threshold Failure

```
❌ Latency p95 175ms > 150ms (SLO: ≤150ms)
```

**Solution:**
1. Profile slow code paths
2. Check model inference times
3. Optimize database queries
4. Review policy evaluation performance
5. Consider caching strategies

### Load Test Error Rate Failure

```
❌ Error rate 2.5% > 1%
```

**Solution:**
1. Check `proxy.log` for errors
2. Verify database/Redis connections
3. Check for rate limiting issues
4. Review concurrent request handling
5. Look for race conditions

## Best Practices

1. **Run tests locally before pushing** - Catch issues early
2. **Monitor PR comments** - Review detailed metrics
3. **Download artifacts** - Investigate failures thoroughly
4. **Keep thresholds strict** - Maintain quality standards
5. **Update tests with code changes** - Keep coverage high
6. **Review exploit seeds regularly** - Add new attack patterns
7. **Profile performance** - Optimize before hitting thresholds

## References

- [Project WARP.md](../../WARP.md) - Project overview and SLOs
- [Exploit Suite README](../../exploit/README.md) - Testing details
- [Grafana Dashboards](../../infra/grafana/README.md) - Monitoring
- [GitHub Actions Docs](https://docs.github.com/en/actions)
