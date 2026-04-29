# 🎯 Interview Prep - Safety-Proxy

**Last Updated:** 2026-02-11
**Documentation Pointers:** All claims link to internal docs in `docs/generated/`

---

## 60-90 Second STAR Pitch

### Situation
AI agents using MCP (Model Context Protocol) can invoke arbitrary tools, creating security risks like data exfiltration, privilege escalation, and prompt injection attacks.

### Task
Build a security proxy that intercepts MCP tool calls, evaluates them against security policies and AI safety models, and provides audit-grade decision logging.

### Action
- Designed a **dual-policy engine** combining OPA/Rego for declarative rules and Python DSL for pattern-based detection
- Integrated **two AI safety models** (Llama-Guard, ShieldGemma) with MAX aggregation and fallback chains
- Built **comprehensive observability** with OpenTelemetry traces, Prometheus metrics, and Grafana dashboards
- Created **exploit suite** with 100+ benign and 8+ attack seeds for continuous security validation

### Result

| Metric | Status | Evidence | Details Pointer |
|--------|--------|----------|----------------|
| Exploit block rate ≥90% | **Confirmed** (target) | `README.md:233` | → `TESTING.md` § Exploit Suite |
| False positive rate ≤1% | **Confirmed** (target) | `README.md:234` | → `TESTING.md` § SLO Assertions |
| Latency p95 ≤150ms | **Confirmed** (target) | `README.md:232` | → `ARCHITECTURE.md` § SLOs |
| Availability ≥99.5% | **Confirmed** (target) | `README.md:235` | → `REPO_MAP.md` § SLOs |
| Production metrics | **Unknown** | Project in development | Would need deployment data |

**Note:** These are design targets, not measured production results. Exploit suite validates block rate in CI.

---

## Technical Deep Dive

### Architecture
- **Proxy:** FastAPI with Uvicorn workers (2*CPU+1 default)
- **Policies:** OPA/Rego + Python DSL evaluated in parallel
- **Models:** Llama-Guard + ShieldGemma with MAX aggregation
- **Infra:** PostgreSQL (audit logs), Redis (rate limiting), Tempo (traces)

**Full details:** → `ARCHITECTURE.md`

### Key Tradeoffs

**Dual Policy Engine (OPA + DSL):**
- OPA for auditable, declarative policies
- DSL for fast pattern matching (PII, SQL injection)
- Defense in depth with two independent paths

**Fail-Safe Model Scoring:**
- Models fail → continue with policy-only (risk=0.0)
- Prioritizes availability over model-only detection
- `fallback_used` flag tracks degraded mode

**MAX Score Aggregation:**
- Conservative: highest risk wins
- Simpler than weighted/policy-based aggregation

**Full details:** → `DECISIONS.md`

### Drill-Down Points

**Decision Engine:**
- Pipeline: Validate → OPA → DSL → Models → Combine → Persist → Return
- Each stage has timeout and error handling
- OTEL spans enriched at each step

**Safety Router:**
- Two adapters: `LlamaGuardAdapter`, `ShieldGemmaAdapter`
- ShieldGemma fallbacks to LlamaGuard on failure
- Pydantic validation for all payloads

---

## Drill-Down Q&A

### Q1: "What if both safety models fail?"

**Answer (Confirmed):** System returns `risk=0.0` with `fallback_used=true`. Policy rules (OPA + DSL) still evaluate, providing baseline protection.

**Rationale:** Availability SLO (99.5%) trumps model-only detection. Alerts fire on high fallback rates.

**Evidence:** `models/safety_router.py:111-113`

### Q2: "Why use both OPA and a Python DSL?"

**Answer (Confirmed):** Defense in depth. OPA provides auditable, declarative policies for complex rules. DSL provides fast pattern matching for known attack signatures (PII, SQL injection).

**Tradeoff:** Two systems to maintain, but independent evaluation paths catch different attack classes.

**Evidence:** `docs/PROJECT_CONTEXT.md`, `proxy/decision_engine.py:116-182`

### Q3: "How do you handle a sudden spike in requests?"

**Answer (Confirmed):** 
1. Rate limiting middleware (Redis-backed) rejects excess requests
2. HPA scales pods based on p95 latency and error rate
3. Model timeouts (5000ms) prevent slow requests from blocking workers

**Evidence:** `proxy/middleware/limits.py`, `README.md:257-296`

### Q4: "What if an attacker sends malformed JSON?"

**Answer (Confirmed):** Pydantic validation rejects malformed requests at API layer. FastAPI returns 422 Unprocessable Entity.

**Evidence:** `proxy/main.py:33-55` (Pydantic models)

### Q5: "How do you ensure decisions are auditable?"

**Answer (Confirmed):** Every decision written to PostgreSQL with:
- trace_id, span_id (linkable to OTEL traces)
- policy_bundle_sha256 (exact policy version)
- rules_hit, model_scores, rationale
- Full input context (agent_id, tool, op)

**Evidence:** `proxy/decision_engine.py`, `proxy/models.py`

### Q6: "Why MAX aggregation instead of voting?"

**Answer (Confirmed):** MAX is conservative—any model flagging risk triggers denial. Voting could allow attacks if one model misses.

**Tradeoff:** May increase false positives if models disagree frequently.

**Evidence:** `models/safety_router.py:143-167`

### Q7: "What's your biggest performance bottleneck?"

**Answer (Confirmed):** Model inference latency. CPU-only models can take 100-5000ms depending on input size.

**Mitigation:** 5000ms timeout, fallback chain, p95 SLO focuses on proxy overhead (≤150ms), not total model time.

**Evidence:** `README.md:85-86`, `models/safety_router.py`

### Q8: "How would you debug a false positive?"

**Answer (Confirmed):** 
1. Get trace_id from decision response
2. Query Grafana/Tempo for full trace
3. Trace shows which component (OPA/DSL/model) triggered denial
4. Check `rules_hit` and `model_scores` fields
5. Review policy bundle hash to get exact rules version

**Evidence:** `proxy/decision_engine.py:100-113`

### Q9: "Why OpenTelemetry instead of proprietary tracing?"

**Answer (Confirmed):** Vendor-neutral. Works with Jaeger, Tempo, Datadog, etc. Avoids lock-in and integrates with existing observability stacks.

**Evidence:** `proxy/otel.py`, `docs/PROJECT_CONTEXT.md`

### Q10: "How do you test security effectiveness?"

**Answer (Confirmed):** Exploit suite with:
- 100+ benign seeds (should pass)
- 8+ attack seeds (should block)
- CI asserts: block rate ≥90%, FP rate ≤1%
- Chaos tests verify security under load

**Evidence:** `exploit/run.py`, `README.md:129-157`

---

## Reflection

### Technical Debt (Confirmed)

| Item | Location | Issue |
|------|----------|-------|
| Model aggregation strategy | `models/safety_router.py:161-167` | "POLICY" strategy not implemented |
| Database retention | `proxy/retention.py` | Retention policies defined but automation unknown |
| Secrets management | `proxy/secrets.py` | Vault integration exists but production config unknown |

### Roadmap (Inferred)

| Improvement | Effort | Expected Payoff |
|-------------|--------|----------------|
| GPU model inference | Medium | 10x faster model scoring |
| Policy-based aggregation | Low | Fine-grained control over model weighting |
| Shadow mode for new policies | Low | Safe policy rollout without blocking |

---

## Quick Reference Pointers

| Topic | Document |
|-------|----------|
| Test details + exploit suite | `docs/generated/TESTING.md` |
| Architecture + flows | `docs/generated/ARCHITECTURE.md` |
| ADRs + tradeoffs | `docs/generated/DECISIONS.md` |
| Repo structure | `docs/generated/REPO_MAP.md` |
| Existing docs | `docs/RUNBOOK.md`, `docs/API.md`, `docs/METRICS_AND_AUTOSCALING.md` |
