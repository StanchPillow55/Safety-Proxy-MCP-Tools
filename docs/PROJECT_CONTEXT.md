# Safety-Proxy Project Context

## Objective
Build a Safety-Proxy that mediates MCP tool calls. Enforce policy-as-code + safety models. Emit audit-grade traces. Prove impact by blocking seeded exploits with ≤150 ms p95 overhead.

## Scope
- Intercept MCP requests and tool responses
- Evaluate policies (OPA/Rego or Python DSL)
- Score I/O with Llama-Guard and ShieldGemma adapters
- Decide allow/deny with rationale
- Log OpenTelemetry traces to local Grafana/ELK
- Demo dashboard + exploit suite
- CI with tests, lint, SAST, IaC scan

## Architecture (high level)
```
Agent ⇄ MCP shim → Proxy API (FastAPI) → Policy Engine (OPA/DSL) → Safety Models → Decision (allow/deny) → Tool
```

**Sidecars**: PostgreSQL, Redis, OTel exporters (Tempo/Loki), Slack webhook

## SLOs
- Added latency p95 ≤150 ms
- Exploit block rate ≥90% on seeded set
- False positive rate ≤1% on benign set
- Proxy availability ≥99.5% during demo window

## Team Roles

### Partner A - Backend Core
- FastAPI proxy skeleton + health endpoints
- OPA integration & bundle loader
- Python DSL evaluator
- Decision combiner + rationale
- OTEL instrumentation
- Postgres schema + writer
- Slack alert path
- Dashboard (logs + decisions)

### Partner B - Models, Shim, Tests
- Llama-Guard adapter (CPU)
- ShieldGemma adapter (CPU)
- Timeouts/fallbacks + metrics
- Exploit runner + seed sets
- Load + chaos scripts
- MCP shim for LangChain/OpenAI
- Demo console + policy editor

## Data Contracts

### Intercepted Request (MCP envelope)
```json
{
  "ts": "<iso8601>",
  "agent_id": "<id>",
  "tool": "<name>",
  "op": "<call>",
  "args": {...},
  "user_ctx": {"role": "...", "session": "..."}
}
```

### Decision Log (OTEL attributes)
- decision.allow: bool
- decision.rules_hit: string[]
- decision.model_scores.llama_guard: float
- decision.model_scores.shieldgemma: float
- decision.latency_ms: int
- policy.bundle_sha256: string
- tool.name / op / agent_id / trace_id / span_id

## Free-tier Infrastructure
- Docker Compose local stack
- Postgres in container
- Grafana + Tempo + Loki in containers
- Slack webhook to free workspace
- GitHub Actions for CI (public repo)
- Models: Llama-Guard, ShieldGemma CPU checkpoints local

## Policy Deployment

### Secure Policy Release Workflow

Policy deployments require **signed git tags** and pass comprehensive testing:

#### Requirements
1. **Signed Git Tag**: All policy releases must use GPG-signed tags
   - Format: `policy-vX.Y.Z` (e.g., `policy-v1.0.0`)
   - Unsigned tags → deployment blocked

2. **Automated Testing**: GitHub Actions workflow runs:
   - Policy syntax validation (Rego + DSL)
   - Unit tests (`tests/policy/`)
   - Integration tests via `/admin/policy/test` endpoint
   - OWASP LLM Top-10 coverage verification

3. **Bundle Signing**: Ed25519 signature generated for policy bundle
   - SHA256 hash computed for all policy files
   - Signature includes: hash, timestamp, signer identity
   - Signature artifact attached to release

#### Creating a Policy Release

```bash
# 1. Make policy changes
vim policies/dsl/owasp_llm_top10.py
vim policies/rego/owasp_llm_top10.rego

# 2. Run tests locally
pytest tests/policy/ -v

# 3. Commit changes
git add policies/
git commit -m "feat: add LLM09 overreliance detection"

# 4. Create signed tag (GPG signature required)
git tag -s policy-v1.1.0 -m "Release policy v1.1.0 with LLM09 rules"

# 5. Push tag (triggers deployment workflow)
git push origin policy-v1.1.0
```

#### Deployment Workflow Steps

1. **Tag Verification**: Check GPG signature on tag
2. **Syntax Validation**: Verify Rego and DSL syntax
3. **Unit Tests**: Run `tests/policy/` suite
4. **Integration Tests**: Start proxy and test `/admin/policy/test`
5. **Bundle Hash**: Compute SHA256 of all policy files
6. **Bundle Signing**: Sign with Ed25519 (optional, requires `POLICY_SIGNING_KEY`)
7. **GitHub Release**: Create release with artifacts
8. **Artifacts**: Bundle hash, signature, test results

#### Blocking Conditions

Deployment is **blocked** if:
- ❌ Tag is not GPG-signed
- ❌ Tag doesn't follow `policy-vX.Y.Z` format
- ❌ Policy syntax validation fails
- ❌ Unit tests fail
- ❌ Integration tests fail (policy not blocking attacks)
- ❌ `/admin/policy/test` endpoint fails

#### Security Features

- **Immutable Tags**: Once tagged, policy version cannot be changed
- **Audit Trail**: All deployments logged with signer identity
- **Integrity Checks**: Bundle hash prevents tampering
- **Automated Testing**: Prevents broken policies from deployment
- **OWASP Coverage**: Validates all 10 LLM security categories

#### Verification

Verify a deployed policy bundle:

```bash
# 1. Verify tag signature
git tag -v policy-v1.1.0

# 2. Verify bundle hash
find policies -type f \( -name "*.rego" -o -name "*.py" \) | sort | xargs cat | sha256sum

# 3. Check release artifacts
curl -L https://github.com/USER/REPO/releases/download/policy-v1.1.0/bundle.sha256
```

See `.github/workflows/policy-release.yml` for complete workflow details.
