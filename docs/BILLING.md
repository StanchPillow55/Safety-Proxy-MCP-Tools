# Billing and Usage Tracking

**Version**: 1.0  
**Last Updated**: 2025-01-15  
**Accuracy Target**: ≤1% variance from request logs

---

## Overview

Safety-Proxy tracks usage metrics for billing purposes with:
- **Per-agent/tenant usage tracking** (Redis-backed atomic counters)
- **Soft quota enforcement** with warnings (80%, 90%, 100%)
- **Usage report generation** for billing cycles
- **Accuracy validation** (within 1% of request logs)
- **Reconciliation process** between Redis and PostgreSQL

### Billing Dimensions

| Dimension | Unit | Default Price | Description |
|-----------|------|---------------|-------------|
| **Requests** | per request | $0.001 | Number of tool calls processed |
| **Data Transfer** | per MB | $0.01 | Request + response bytes |
| **Policy Evaluations** | per evaluation | $0.0001 | OPA/DSL policy checks |
| **Model Inferences** | per inference | $0.01 | LLM safety model calls |

---

## Quick Start

### 1. Enable Usage Tracking

```bash
export USAGE_TRACKING_ENABLED=true
export REDIS_URL=redis://localhost:6379/0

# Optional: Custom pricing
export PRICE_PER_REQUEST=0.001
export PRICE_PER_MB=0.01
export PRICE_PER_POLICY_EVAL=0.0001
export PRICE_PER_MODEL_INFERENCE=0.01
```

### 2. Track Usage (Automatic)

```python
from proxy.quota import get_usage_tracker
from proxy.metrics import track_usage

tracker = get_usage_tracker()

# Automatically tracked for each request
status = tracker.track_request(
    tenant_id="acme-corp",
    agent_id="agent-1",
    bytes_in=1024,
    bytes_out=2048,
    latency_ms=150,
    decision="allow",
    policy_evaluations=1,
    model_inferences=2,
)

# Prometheus metrics automatically emitted
track_usage(
    tenant_id="acme-corp",
    agent_id="agent-1",
    decision="allow",
    bytes_in=1024,
    bytes_out=2048,
    latency_seconds=0.150,
    policy_evaluations=1,
    model_inferences=2,
    model_name="llama_guard",
)
```

### 3. Generate Usage Reports

```python
from datetime import date
from proxy.quota import get_usage_tracker

tracker = get_usage_tracker()

# Monthly report
report = tracker.generate_usage_report(
    tenant_id="acme-corp",
    agent_id="agent-1",
    start_date=date(2025, 1, 1),
    end_date=date(2025, 1, 31),
)

print(f"Total requests: {report['usage']['request_count']}")
print(f"Estimated cost: ${report['usage']['estimated_cost']:.2f}")
```

---

## Usage Metrics

### Data Model

```python
@dataclass
class UsageMetrics:
    # Identifiers
    agent_id: str
    tenant_id: str
    period: str  # YYYY-MM-DD
    
    # Core metrics
    request_count: int
    bytes_in: int
    bytes_out: int
    total_latency_ms: int
    
    # Decision metrics
    decisions_allowed: int
    decisions_denied: int
    policy_evaluations: int
    model_inferences: int
    
    # Cost
    estimated_cost: Decimal  # in cents
```

### Storage Architecture

```
┌─────────────┐         ┌─────────────┐         ┌─────────────┐
│   Request   │  ──1──> │    Redis    │  ──2──> │ Prometheus  │
│             │         │  (Atomic)   │         │  (Metrics)  │
└─────────────┘         └─────────────┘         └─────────────┘
                               │
                               │ 3 (Reconciliation)
                               ↓
                        ┌─────────────┐
                        │ PostgreSQL  │
                        │ (decisions) │
                        └─────────────┘
```

1. **Redis**: Real-time atomic counters (90-day TTL)
2. **Prometheus**: Time-series metrics for monitoring
3. **PostgreSQL**: Historical decision logs for reconciliation

---

## Redis Schema

### Usage Keys

```
usage:tenant:{tenant_id}:agent:{agent_id}:date:{YYYY-MM-DD}
```

**Fields** (Redis Hash):
```
request_count: 1523
bytes_in: 1048576
bytes_out: 2097152
total_latency_ms: 150000
decisions_allowed: 1450
decisions_denied: 73
policy_evaluations: 1523
model_inferences: 3046
```

### Quota Config Keys

```
quota:config:tenant:{tenant_id}:agent:{agent_id}
```

**Value** (JSON):
```json
{
  "max_requests_per_day": 10000,
  "max_bytes_per_day": 104857600,
  "max_cost_per_day": 100.00,
  "warning_threshold_pct": 80,
  "critical_threshold_pct": 90,
  "hard_limit": false
}
```

---

## Soft Quotas

### Quota Configuration

```python
from proxy.quota import QuotaConfig, get_usage_tracker
from decimal import Decimal

tracker = get_usage_tracker()

# Set quota for tenant/agent
config = QuotaConfig(
    max_requests_per_day=10000,
    max_bytes_per_day=100 * 1024 * 1024,  # 100 MB
    max_cost_per_day=Decimal("100.00"),    # $100
    warning_threshold_pct=80,
    critical_threshold_pct=90,
    hard_limit=False,  # Soft quota (warnings only)
)

tracker.set_quota_config("acme-corp", "agent-1", config)
```

### Quota Warnings

| Utilization | Status | Action |
|-------------|--------|--------|
| < 80% | Normal | None |
| 80-89% | Warning | Log warning, emit metric |
| 90-99% | Critical | Log critical, emit alert |
| ≥ 100% | Exceeded | Log exceeded, emit alert (but don't block if `hard_limit=False`) |

### Quota Status Response

```json
{
  "usage": {
    "agent_id": "agent-1",
    "tenant_id": "acme-corp",
    "period": "2025-01-15",
    "request_count": 8500,
    "bytes_in": 85000000,
    "bytes_out": 90000000,
    "estimated_cost": 85.50
  },
  "config": {
    "max_requests_per_day": 10000,
    "max_bytes_per_day": 104857600,
    "max_cost_per_day": 100.00,
    "warning_threshold_pct": 80,
    "critical_threshold_pct": 90,
    "hard_limit": false
  },
  "warnings": [
    "Request quota warning: 85.0% used",
    "Cost quota warning: 85.5% used"
  ],
  "exceeded": false,
  "utilization": {
    "requests": 85.0,
    "bytes": 83.4,
    "cost": 85.5
  }
}
```

---

## Usage Reports

### Generate Monthly Report

```python
from datetime import date
from proxy.quota import get_usage_tracker

tracker = get_usage_tracker()

report = tracker.generate_usage_report(
    tenant_id="acme-corp",
    agent_id="agent-1",
    start_date=date(2025, 1, 1),
    end_date=date(2025, 1, 31),
)
```

### Report Format

```json
{
  "report_generated_at": "2025-02-01T00:00:00Z",
  "period": {
    "start_date": "2025-01-01",
    "end_date": "2025-01-31",
    "days": 31
  },
  "tenant_id": "acme-corp",
  "agent_id": "agent-1",
  "usage": {
    "agent_id": "agent-1",
    "tenant_id": "acme-corp",
    "period": "2025-01-01..2025-01-31",
    "request_count": 250000,
    "bytes_in": 2560000000,
    "bytes_out": 5120000000,
    "total_latency_ms": 37500000,
    "avg_latency_ms": 150.0,
    "decisions_allowed": 245000,
    "decisions_denied": 5000,
    "policy_evaluations": 250000,
    "model_inferences": 500000,
    "estimated_cost": 2750.00
  },
  "daily_breakdown": [
    {
      "agent_id": "agent-1",
      "tenant_id": "acme-corp",
      "period": "2025-01-01",
      "request_count": 8000,
      "bytes_in": 80000000,
      "bytes_out": 160000000,
      "estimated_cost": 88.00
    },
    // ... more days
  ]
}
```

---

## Prometheus Metrics

### Usage Metrics (Billing Dimensions)

```promql
# Total requests per agent/tenant
safety_proxy_usage_requests_total{tenant_id="acme-corp",agent_id="agent-1",decision="allow"}

# Total bytes processed
safety_proxy_usage_bytes_total{tenant_id="acme-corp",agent_id="agent-1",direction="in"}
safety_proxy_usage_bytes_total{tenant_id="acme-corp",agent_id="agent-1",direction="out"}

# Total policy evaluations
safety_proxy_usage_policy_evaluations_total{tenant_id="acme-corp",agent_id="agent-1"}

# Total model inferences
safety_proxy_usage_model_inferences_total{tenant_id="acme-corp",agent_id="agent-1",model_name="llama_guard"}

# Total latency seconds
safety_proxy_usage_latency_seconds_total{tenant_id="acme-corp",agent_id="agent-1"}
```

### Grafana Queries

```promql
# Requests per day
sum by (tenant_id, agent_id) (
  increase(safety_proxy_usage_requests_total[1d])
)

# Bytes per day (GB)
sum by (tenant_id, agent_id) (
  increase(safety_proxy_usage_bytes_total[1d])
) / 1024 / 1024 / 1024

# Estimated daily cost (requests * $0.001)
sum by (tenant_id, agent_id) (
  increase(safety_proxy_usage_requests_total[1d]) * 0.001
)

# Average latency per request
sum by (tenant_id, agent_id) (
  increase(safety_proxy_usage_latency_seconds_total[1d])
) / sum by (tenant_id, agent_id) (
  increase(safety_proxy_usage_requests_total[1d])
)
```

---

## Accuracy Validation

### Target: ≤1% Variance

Usage reports must match PostgreSQL decision logs within 1% accuracy.

### Validation Query

```sql
-- Compare Redis usage with PostgreSQL logs
WITH redis_usage AS (
    SELECT 
        '{tenant_id}' as tenant_id,
        '{agent_id}' as agent_id,
        {request_count} as redis_count
),
pg_usage AS (
    SELECT
        tenant_id,
        agent_id,
        COUNT(*) as pg_count
    FROM decisions
    WHERE tenant_id = '{tenant_id}'
      AND agent_id = '{agent_id}'
      AND ts::date BETWEEN '{start_date}' AND '{end_date}'
    GROUP BY tenant_id, agent_id
)
SELECT
    r.tenant_id,
    r.agent_id,
    r.redis_count,
    COALESCE(p.pg_count, 0) as pg_count,
    ABS(r.redis_count - COALESCE(p.pg_count, 0)) as diff,
    ROUND(100.0 * ABS(r.redis_count - COALESCE(p.pg_count, 0)) / NULLIF(COALESCE(p.pg_count, 0), 0), 2) as variance_pct,
    CASE
        WHEN ABS(r.redis_count - COALESCE(p.pg_count, 0)) <= GREATEST(r.redis_count, COALESCE(p.pg_count, 0)) * 0.01
        THEN 'PASS'
        ELSE 'FAIL'
    END as accuracy_check
FROM redis_usage r
LEFT JOIN pg_usage p ON r.tenant_id = p.tenant_id AND r.agent_id = p.agent_id;
```

### Reconciliation Process

Run nightly to ensure accuracy:

```python
from datetime import date, timedelta
from proxy.quota import get_usage_tracker
from proxy.db import SessionLocal
from proxy.models import Decision

def reconcile_usage(tenant_id: str, agent_id: str, date_str: str) -> Dict:
    """Reconcile Redis usage with PostgreSQL logs.
    
    Returns:
        Reconciliation report with variance
    """
    tracker = get_usage_tracker()
    
    # Get Redis usage
    redis_usage = tracker.get_usage(tenant_id, agent_id, date_str)
    
    # Get PostgreSQL count
    db = SessionLocal()
    try:
        pg_count = db.query(Decision).filter(
            Decision.tenant_id == tenant_id,
            Decision.agent_id == agent_id,
            Decision.ts >= f"{date_str} 00:00:00",
            Decision.ts < f"{date_str} 23:59:59"
        ).count()
    finally:
        db.close()
    
    # Calculate variance
    diff = abs(redis_usage.request_count - pg_count)
    variance_pct = (diff / pg_count * 100) if pg_count > 0 else 0
    
    result = {
        "tenant_id": tenant_id,
        "agent_id": agent_id,
        "date": date_str,
        "redis_count": redis_usage.request_count,
        "pg_count": pg_count,
        "diff": diff,
        "variance_pct": variance_pct,
        "accuracy_check": "PASS" if variance_pct <= 1.0 else "FAIL",
    }
    
    if result["accuracy_check"] == "FAIL":
        logger.error(f"Accuracy check failed: {result}")
    
    return result
```

### Accuracy Guarantees

- **Redis is source of truth** for real-time usage
- **PostgreSQL validates accuracy** via reconciliation
- **Discrepancies > 1%** trigger alerts
- **Manual review** required for failed reconciliations

---

## Cost Calculation

### Formula

```python
def calculate_cost(usage: UsageMetrics) -> Decimal:
    cost = Decimal("0.00")
    
    # Request cost
    cost += Decimal(usage.request_count) * PRICE_PER_REQUEST
    
    # Data transfer cost (per MB)
    total_mb = Decimal(usage.bytes_in + usage.bytes_out) / Decimal(1024 * 1024)
    cost += total_mb * PRICE_PER_MB
    
    # Policy evaluation cost
    cost += Decimal(usage.policy_evaluations) * PRICE_PER_POLICY_EVAL
    
    # Model inference cost
    cost += Decimal(usage.model_inferences) * PRICE_PER_MODEL_INFERENCE
    
    return cost.quantize(Decimal("0.01"))  # Round to cents
```

### Example Calculation

```
Usage:
- 10,000 requests
- 1 GB data transfer (512 MB in + 512 MB out)
- 10,000 policy evaluations (1 per request)
- 20,000 model inferences (2 per request)

Cost:
- Requests: 10,000 × $0.001 = $10.00
- Data: 1,024 MB × $0.01 = $10.24
- Policy: 10,000 × $0.0001 = $1.00
- Models: 20,000 × $0.01 = $200.00
─────────────────────────────────────
Total: $221.24
```

---

## API Reference

### Usage Tracker

```python
from proxy.quota import get_usage_tracker

tracker = get_usage_tracker()

# Track request
status = tracker.track_request(
    tenant_id="acme-corp",
    agent_id="agent-1",
    bytes_in=1024,
    bytes_out=2048,
    latency_ms=150,
    decision="allow",
    policy_evaluations=1,
    model_inferences=2,
)

# Get usage for single day
usage = tracker.get_usage("acme-corp", "agent-1", "2025-01-15")

# Get usage for date range
usage_list = tracker.get_usage_range(
    "acme-corp", "agent-1",
    start_date=date(2025, 1, 1),
    end_date=date(2025, 1, 31),
)

# Aggregate usage
aggregated = tracker.aggregate_usage(usage_list)

# Generate report
report = tracker.generate_usage_report(
    tenant_id="acme-corp",
    agent_id="agent-1",
    start_date=date(2025, 1, 1),
    end_date=date(2025, 1, 31),
)
```

### Quota Configuration

```python
from proxy.quota import QuotaConfig, get_usage_tracker
from decimal import Decimal

tracker = get_usage_tracker()

# Set quota
config = QuotaConfig(
    max_requests_per_day=10000,
    max_bytes_per_day=100 * 1024 * 1024,
    max_cost_per_day=Decimal("100.00"),
    warning_threshold_pct=80,
    critical_threshold_pct=90,
    hard_limit=False,
)
tracker.set_quota_config("acme-corp", "agent-1", config)

# Get quota
config = tracker.get_quota_config("acme-corp", "agent-1")
```

---

## Admin Endpoints

### Get Usage Report

```http
GET /admin/usage/report?tenant_id=acme-corp&agent_id=agent-1&start_date=2025-01-01&end_date=2025-01-31
Authorization: Bearer <admin-token>
```

**Response:**
```json
{
  "report_generated_at": "2025-02-01T00:00:00Z",
  "period": {
    "start_date": "2025-01-01",
    "end_date": "2025-01-31",
    "days": 31
  },
  "tenant_id": "acme-corp",
  "agent_id": "agent-1",
  "usage": {
    "request_count": 250000,
    "estimated_cost": 2750.00
  }
}
```

### Set Quota

```http
POST /admin/usage/quota
Authorization: Bearer <admin-token>
Content-Type: application/json

{
  "tenant_id": "acme-corp",
  "agent_id": "agent-1",
  "max_requests_per_day": 10000,
  "max_bytes_per_day": 104857600,
  "max_cost_per_day": 100.00,
  "warning_threshold_pct": 80,
  "critical_threshold_pct": 90,
  "hard_limit": false
}
```

### Get Quota Status

```http
GET /admin/usage/quota/status?tenant_id=acme-corp&agent_id=agent-1
Authorization: Bearer <admin-token>
```

**Response:**
```json
{
  "usage": {
    "request_count": 8500,
    "estimated_cost": 85.50
  },
  "config": {
    "max_requests_per_day": 10000,
    "max_cost_per_day": 100.00
  },
  "warnings": [
    "Request quota warning: 85.0% used"
  ],
  "exceeded": false,
  "utilization": {
    "requests": 85.0,
    "cost": 85.5
  }
}
```

---

## Billing Cycle

### Monthly Billing Process

1. **End of Month** (Day 1 of next month):
   - Generate usage reports for all agents/tenants
   - Export to CSV/JSON
   - Validate accuracy (reconcile with PostgreSQL)

2. **Accuracy Validation**:
   - Compare Redis counters with PostgreSQL decision logs
   - Flag discrepancies > 1%
   - Manual review for failed validations

3. **Invoice Generation**:
   - Calculate total cost per tenant
   - Apply any credits/discounts
   - Generate invoices

4. **Data Retention**:
   - Redis: 90-day TTL (auto-expire)
   - PostgreSQL: 7-year retention
   - Reports: Archive to S3/GCS

### Automated Reconciliation

```bash
# Run nightly reconciliation
0 2 * * * /usr/local/bin/reconcile-usage.py --date=$(date -d yesterday +%Y-%m-%d)
```

---

## Troubleshooting

### Issue: Usage Count Mismatch

```python
# Check Redis vs PostgreSQL
from proxy.quota import get_usage_tracker
from proxy.db import SessionLocal
from proxy.models import Decision

tracker = get_usage_tracker()

# Redis count
redis_usage = tracker.get_usage("acme-corp", "agent-1", "2025-01-15")
print(f"Redis: {redis_usage.request_count}")

# PostgreSQL count
db = SessionLocal()
pg_count = db.query(Decision).filter(
    Decision.tenant_id == "acme-corp",
    Decision.agent_id == "agent-1",
    Decision.ts >= "2025-01-15 00:00:00",
    Decision.ts < "2025-01-15 23:59:59"
).count()
print(f"PostgreSQL: {pg_count}")

# Variance
variance = abs(redis_usage.request_count - pg_count) / pg_count * 100
print(f"Variance: {variance:.2f}%")
```

### Issue: Redis Connection Failed

```python
tracker = get_usage_tracker()

if not tracker.enabled:
    print("Usage tracking disabled - Redis connection failed")
    # Fallback: Query PostgreSQL directly for usage
```

### Issue: Quota Not Enforced

```python
# Check quota config
config = tracker.get_quota_config("acme-corp", "agent-1")
print(f"Max requests: {config.max_requests_per_day}")
print(f"Hard limit: {config.hard_limit}")

# If hard_limit=False, quotas are soft (warnings only)
```

---

## Performance

### Redis Operations

- **Write latency**: <1ms (HINCRBY with pipeline)
- **Read latency**: <2ms (HGETALL)
- **Memory per agent/day**: ~200 bytes

### Scalability

- **100 tenants** × 10 agents × 90 days = 90,000 keys
- **Memory**: 90,000 × 200 bytes = 18 MB
- **Auto-expire**: Keys TTL after 90 days

---

## References

- Source: `proxy/quota.py`
- Metrics: `proxy/metrics.py`
- Tests: `tests/test_quota.py`
- Reconciliation: `scripts/reconcile_usage.py`

**Maintained By**: Billing Team & Platform Team  
**Review Frequency**: Monthly  
**Next Review**: 2025-02-15
