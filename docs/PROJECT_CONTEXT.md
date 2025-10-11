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
