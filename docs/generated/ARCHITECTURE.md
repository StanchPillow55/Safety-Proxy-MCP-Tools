# 🏗️ Architecture - Safety-Proxy

---

## High-Level Overview

```mermaid
flowchart TB
    subgraph Clients["Client Layer"]
        Agent[AI Agent]
        Shim[MCP Shim]
    end
    
    subgraph Proxy["Safety-Proxy (FastAPI)"]
        API[API Endpoint<br/>/mcp/call]
        Engine[Decision Engine]
        Combiner[Decision Combiner]
    end
    
    subgraph Policies["Policy Engines"]
        OPA[OPA/Rego]
        DSL[Python DSL]
    end
    
    subgraph Models["Safety Models"]
        Router[Safety Router]
        LG[Llama-Guard]
        SG[ShieldGemma]
    end
    
    subgraph Infra["Infrastructure"]
        PG[(PostgreSQL)]
        Redis[(Redis)]
        OTEL[OpenTelemetry]
        Grafana[Grafana]
    end
    
    Agent -->|MCP Call| Shim
    Shim -->|HTTP POST| API
    API --> Engine
    Engine --> OPA
    Engine --> DSL
    Engine --> Router
    Router --> LG
    Router --> SG
    Engine --> Combiner
    Combiner -->|Decision| API
    
    Engine -->|Traces| OTEL
    Engine -->|Decisions| PG
    OTEL --> Grafana
```

**Evidence:** `README.md:66-72`, `docs/PROJECT_CONTEXT.md`

---

## 🧩 Major Components

### 1. FastAPI Proxy Server (`proxy/main.py`)
**Lines:** ~300 | **Evidence:** `proxy/main.py:1-200`

**Responsibilities:**
- HTTP endpoint routing
- Request validation (Pydantic)
- Middleware: Auth, Rate Limiting
- Health/readiness checks
- Prometheus metrics exposure

**Key Endpoints:**
| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/mcp/call` | POST | Main decision endpoint |
| `/healthz` | GET | Liveness probe |
| `/readyz` | GET | Readiness probe (checks deps) |
| `/metrics` | GET | Prometheus metrics |
| `/internal/db-info` | GET | Dev-only DB info |

### 2. Decision Engine (`proxy/decision_engine.py`)
**Lines:** ~300 | **Evidence:** `proxy/decision_engine.py:81-200`

**Pipeline:**
1. Extract context (agent_id, tool, op)
2. Generate trace_id/span_id
3. Evaluate OPA policies
4. Evaluate Python DSL rules
5. Call SafetyRouter for model scores
6. Combine results with fail-safe logic
7. Persist decision to PostgreSQL
8. Return decision with rationale

**Fail-Safe Logic:**
- If OPA fails → continue with DSL + models
- If models timeout → use policy-only mode
- Any component error → logged, not blocking

### 3. Safety Router (`models/safety_router.py`)
**Lines:** ~300 | **Evidence:** `models/safety_router.py:87-200`

**Purpose:** Orchestrate multiple safety model adapters

**Adapters:**
- `LlamaGuardAdapter` — Meta's Llama-Guard model (CPU)
- `ShieldGemmaAdapter` — Google's ShieldGemma model (CPU)

**Aggregation Strategies:**
- `MAX` — Take highest risk score (default)
- `AVG` — Average all scores
- `POLICY` — Reserved for future

**Fallback Chain:**
- If ShieldGemma fails → fallback to Llama-Guard
- If all models fail → return risk=0.0 with `fallback_used=true`

### 4. Policy Engines

#### OPA/Rego (`proxy/opa_client.py`)
- Evaluates Rego policy bundles
- Bundle hash tracked for versioning
- Results: `{allow: bool, rules_hit: []}`

#### Python DSL (`proxy/dsl.py`)
- Pattern-based rules (PII detection, path traversal, etc.)
- Faster than OPA for simple checks
- Results: `{deny: bool, rules_hit: []}`

### 5. Decision Combiner (`proxy/combiner.py`)
**Lines:** ~300 | **Evidence:** `proxy/combiner.py`

**Logic:**
```python
# Deny if any source says deny
if dsl_result.deny or not opa_result.allow:
    allow = False
    
# Deny if model risk exceeds threshold
if model_risk > RISK_THRESHOLD:
    allow = False
```

**Risk Threshold:** Configurable (default 0.5)

---

## 💾 Data Model

### Core Tables

```
decisions
├── id (UUID, PK)
├── trace_id (VARCHAR)
├── agent_id (VARCHAR)
├── tool (VARCHAR)
├── op (VARCHAR)
├── allow (BOOLEAN)
├── risk (FLOAT)
├── rationale (TEXT)
├── rules_hit (JSONB)
├── model_scores (JSONB)
├── policy_bundle_sha256 (VARCHAR)
├── latency_ms (INT)
├── created_at (TIMESTAMPTZ)
```

**Evidence:** `proxy/models.py`, `proxy/db.py`

---

## 🔄 Key Flows

### MCP Call Flow
```
1. Agent → MCP Shim → POST /mcp/call
2. Auth middleware validates API key
3. Rate limit middleware checks quotas
4. Decision engine evaluates:
   a. OPA policies (Rego)
   b. DSL rules (Python)
   c. Safety models (Llama-Guard, ShieldGemma)
5. Combiner produces final decision
6. Decision persisted to PostgreSQL
7. OTEL span enriched and exported
8. Response returned to agent
```

### Model Scoring Flow
```
SafetyRouter.score(payload)
    │
    ├─▶ Validate payload (Pydantic)
    ├─▶ Extract text from payload
    │
    ├─▶ LlamaGuardAdapter.score(text)
    │     └─▶ Returns {risk, latency_ms, error?}
    │
    ├─▶ ShieldGemmaAdapter.score(text)
    │     ├─▶ Primary model call
    │     └─▶ If fails → fallback to LlamaGuard
    │
    ├─▶ Aggregate scores (MAX or AVG)
    └─▶ Return SafetyResult
```

---

## ⚙️ Operational Concerns

### Observability
- **Traces:** OpenTelemetry → Tempo → Grafana
- **Logs:** Structured JSON → Loki → Grafana
- **Metrics:** Prometheus → Grafana dashboards

**Key Metrics:**
- `safety_proxy_requests_total` — Request count by status/decision
- `safety_proxy_request_duration_seconds` — Latency histogram
- `safety_proxy_decisions_total` — Decision outcomes
- `safety_proxy_model_duration_seconds` — Model inference latency

**Evidence:** `proxy/metrics.py`, `README.md:248-256`

### Error Handling
- Model timeouts: 5000ms default, configurable
- OPA failures: Logged, evaluation continues
- Database failures: Decisions still returned, logging degraded

### Rate Limiting
- Middleware-based (`proxy/middleware/limits.py`)
- Redis-backed token bucket
- Configurable per-agent limits

---

## 📈 Scaling Considerations

### Current Architecture
- Single FastAPI instance with multiple workers
- Uvicorn workers: `2 * CPU + 1` (default)
- Model inference on CPU (no GPU required)

### Bottlenecks
1. **Model inference latency** — Mitigated by timeout + fallback
2. **PostgreSQL writes** — Async writes, connection pooling
3. **OPA evaluation** — Bundle cached in memory

### Kubernetes Autoscaling
- HPA based on CPU, memory, custom metrics
- Scale triggers: p95 latency > 150ms, error rate > 0.5%
- Min replicas: 3, Max: 10

**Evidence:** `README.md:257-296`, `docs/METRICS_AND_AUTOSCALING.md`
