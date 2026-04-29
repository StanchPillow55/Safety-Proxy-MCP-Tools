# 📋 Architectural Decisions - Safety-Proxy

---

## ADR-1: Dual Policy Engine (OPA + Python DSL)

**Decision:** Use both OPA/Rego and a Python DSL for policy evaluation

**Evidence:** `proxy/decision_engine.py:116-182` (OPA + DSL evaluation), `docs/PROJECT_CONTEXT.md`

**Tradeoffs:**
- ✅ OPA: Industry-standard, declarative, auditable policies
- ✅ DSL: Faster for simple pattern matching, Python ecosystem
- ✅ Defense in depth: Two independent evaluation paths
- ⚠️ Maintenance of two policy formats
- ⚠️ Complexity in combining results

**Implications:**
- Policy updates may need to be synchronized
- Combiner logic must handle partial failures

---

## ADR-2: Fail-Open vs Fail-Close Model Safety

**Decision:** Fail-safe to policy-only mode when models timeout/error

**Evidence:** `models/safety_router.py:111-113` — "If all models fail → return risk=0.0 with fallback_used=true"

**Tradeoffs:**
- ✅ Availability: Proxy stays operational during model issues
- ✅ Observability: `fallback_used` flag tracks degraded mode
- ⚠️ Security risk: Model-only attacks could pass during fallback
- ⚠️ Must monitor fallback rate closely

**Alternatives Considered:**
- Fail-close (block all during model failure) — Rejected due to availability SLO

**Implications:**
- Must have alerting on high fallback rates
- Policy rules must be sufficient standalone protection

---

## ADR-3: MAX Aggregation for Model Scores

**Decision:** Use MAX (highest risk) as default aggregation strategy

**Evidence:** `models/safety_router.py:143-167` — `AggregationStrategy.MAX`

**Tradeoffs:**
- ✅ Conservative: Any model flagging risk triggers denial
- ✅ Simple: No tuning required
- ⚠️ May increase false positives if models disagree
- ⚠️ One overly sensitive model dominates decisions

**Alternatives:**
- AVG: Smoother but may miss single-model detections
- POLICY: Future work for rule-based aggregation

---

## ADR-4: CPU-Only Model Inference

**Decision:** Run Llama-Guard and ShieldGemma on CPU, no GPU requirement

**Evidence:** `README.md:85-86` — "Llama-Guard adapter (CPU)", "ShieldGemma adapter (CPU)"

**Tradeoffs:**
- ✅ Free-tier friendly: No GPU costs
- ✅ Simpler deployment: Standard containers
- ⚠️ Latency: Higher than GPU inference
- ⚠️ 5000ms timeout may be reached under load

**Mitigations:**
- Aggressive timeouts (5000ms default)
- Fallback chain between models
- p95 ≤150ms SLO focuses on total overhead, not model time

---

## ADR-5: OpenTelemetry for All Traces

**Decision:** Instrument entire pipeline with OpenTelemetry

**Evidence:** `proxy/otel.py`, `proxy/decision_engine.py:100-113`

**Tradeoffs:**
- ✅ Vendor-neutral: Works with Jaeger, Tempo, Datadog
- ✅ Rich context: Agent, tool, decision attributes on spans
- ✅ Incident reconstruction: Full trace of decision path
- ⚠️ Performance overhead (~1-5ms per request)
- ⚠️ Storage costs for high-volume traces

**Implications:**
- All decisions traceable back to agent/tool/input
- Supports compliance and audit requirements

---

## ADR-6: Middleware-Based Rate Limiting

**Decision:** Implement rate limiting as FastAPI middleware with Redis backend

**Evidence:** `proxy/main.py:29` — `app.add_middleware(LimitsMiddleware)`

**Tradeoffs:**
- ✅ Centralized: All endpoints protected
- ✅ Configurable: Per-agent limits
- ✅ Redis: Distributed state for multi-worker
- ⚠️ Redis dependency adds failure mode
- ⚠️ Middleware order matters

---

## ADR-7: PostgreSQL for Decision Audit Log

**Decision:** Store all decisions in PostgreSQL with full context

**Evidence:** `proxy/decision_engine.py`, `proxy/models.py`

**Tradeoffs:**
- ✅ Durability: Audit-grade persistence
- ✅ Queryable: SQL for analysis and reporting
- ✅ Schema: Structured decision records
- ⚠️ Write latency on hot path
- ⚠️ Storage growth over time

**Mitigations:**
- Async writes (not blocking response)
- Retention policies for old records

---

## ADR-8: JSONL Format for Test Seeds

**Decision:** Store exploit seeds as JSONL (JSON Lines) format

**Evidence:** `README.md:134` — "Test seeds are in JSONL format"

**Tradeoffs:**
- ✅ Streamable: Process line by line
- ✅ Git-friendly: Line-based diffs
- ✅ Simple: One JSON object per line
- ⚠️ Not as human-readable as YAML
