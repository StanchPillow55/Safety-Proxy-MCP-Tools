# Safety-Proxy Production Launch Checklist

**Version**: 1.0  
**Last Updated**: 2025-01-15  
**Target**: Zero P0 incidents during 7-day shadow soak

---

## Overview

This checklist ensures safe production rollout of Safety-Proxy with zero P0 incidents. All items must be completed and signed off before production launch.

**Rollout Strategy**: Shadow Mode → Staged Rollout → Full Production

**Timeline**: Minimum 14 days from shadow start to full production

---

## Table of Contents

1. [Pre-Launch Validation](#pre-launch-validation)
2. [Shadow Mode Testing](#shadow-mode-testing)
3. [Staged Rollout](#staged-rollout)
4. [Monitoring & Alerting](#monitoring--alerting)
5. [Rollback Procedures](#rollback-procedures)
6. [Sign-Off Requirements](#sign-off-requirements)
7. [P0 Incident Definition](#p0-incident-definition)
8. [Success Criteria](#success-criteria)

---

## Pre-Launch Validation

### ✅ Code Quality

- [ ] **Unit tests passing** (≥90% coverage)
  ```bash
  pytest --cov=proxy --cov-report=term-missing
  # Required: Coverage ≥90%
  ```

- [ ] **Integration tests passing** (all scenarios)
  ```bash
  pytest tests/integration/ -v
  # Required: 100% pass rate
  ```

- [ ] **Exploit suite validation** (≥90% block rate, ≤1% FP rate)
  ```bash
  python exploit/run.py --mode all
  # Required: Block rate ≥90%, FP rate ≤1%
  ```

- [ ] **Load testing** (1000 RPS sustained)
  ```bash
  locust -f exploit/load_test.py --host=http://staging.proxy --users 1000 --run-time 10m
  # Required: p95 latency ≤150ms, error rate <0.1%
  ```

- [ ] **Chaos testing** (failure scenarios)
  ```bash
  python exploit/chaos_test.py
  # Required: No cascading failures, graceful degradation
  ```

- [ ] **Security scan** (no critical/high vulns)
  ```bash
  bandit -r proxy/
  safety check
  # Required: No critical or high severity issues
  ```

### ✅ Infrastructure

- [ ] **PostgreSQL tuned** (connection pooling, indexes)
  ```sql
  -- Verify indexes
  SELECT schemaname, tablename, indexname FROM pg_indexes WHERE tablename = 'decisions';
  -- Required: idx_tenant_ts, idx_tenant_agent, idx_trace_span
  ```

- [ ] **Redis configured** (persistence, max memory)
  ```bash
  redis-cli INFO memory
  # Required: maxmemory-policy=allkeys-lru, maxmemory=2gb
  ```

- [ ] **Tempo/Loki running** (trace & log ingestion)
  ```bash
  curl http://tempo:3200/ready
  curl http://loki:3100/ready
  # Required: Both return 200 OK
  ```

- [ ] **Grafana dashboards** (imported and configured)
  ```
  Required dashboards:
  - Overview (requests, latency, errors)
  - Policy Performance
  - Model Performance
  - Shadow Mode Comparison
  - Usage & Billing
  ```

- [ ] **Alerts configured** (PagerDuty/Slack)
  ```
  Required alerts:
  - p95 latency >150ms (5min)
  - Error rate >0.5% (2min)
  - Decision mismatch rate >1% (shadow mode)
  - Shadow error rate >0.1%
  ```

### ✅ Configuration

- [ ] **Environment variables validated**
  ```bash
  # Production .env
  DATABASE_URL=postgresql://...
  REDIS_URL=redis://...
  OTEL_EXPORTER_OTLP_ENDPOINT=http://tempo:4318
  SHADOW_MODE_ENABLED=true
  SHADOW_SAMPLING_RATE=0.01  # Start at 1%
  MULTI_TENANT_ENABLED=true
  USAGE_TRACKING_ENABLED=true
  ```

- [ ] **Policy bundles signed** (SHA256 verified)
  ```bash
  python scripts/sign_policy.py --verify policies/rego/owasp_llm_top10.rego
  # Required: Signature valid, SHA256 matches
  ```

- [ ] **Secrets rotated** (API keys, DB passwords)
  ```bash
  # All secrets <90 days old
  # Required: Production secrets never used in staging
  ```

- [ ] **Rate limits configured** (per tenant/agent)
  ```yaml
  # config/tenants.yaml
  tenants:
    - tenant_id: acme-corp
      rate_limit_rpm: 100
      max_requests_per_day: 10000
  ```

### ✅ Documentation

- [ ] **Runbook complete** (`docs/RUNBOOK.md`)
- [ ] **Architecture documented** (`docs/ARCHITECTURE.md`)
- [ ] **API reference updated** (`docs/API.md`)
- [ ] **Multi-tenancy guide** (`docs/MULTI_TENANCY.md`)
- [ ] **Billing guide** (`docs/BILLING.md`)
- [ ] **Incident response plan** (`docs/INCIDENT_RESPONSE.md`)

**Sign-Off**: _______________ (Tech Lead) Date: ___________

---

## Shadow Mode Testing

### Phase 1: Initial Shadow (1% Traffic, 24 Hours)

**Start Date**: ___________ **End Date**: ___________

- [ ] **Enable shadow mode**
  ```bash
  export SHADOW_MODE_ENABLED=true
  export SHADOW_SAMPLING_RATE=0.01  # 1%
  kubectl rollout restart deployment/safety-proxy
  ```

- [ ] **Verify shadow logging**
  ```bash
  # Check logs for shadow comparisons
  kubectl logs -l app=safety-proxy | grep "shadow_comparison"
  # Required: Seeing shadow logs with 1% of traffic
  ```

- [ ] **Monitor divergence rate** (target: <5%)
  ```promql
  sum(shadow_diverged_total) / sum(shadow_comparisons_total)
  # Required: <5% divergence rate
  ```

- [ ] **Monitor decision mismatches** (target: <1%)
  ```promql
  sum(shadow_decision_mismatches_total) / sum(shadow_comparisons_total)
  # Required: <1% decision mismatch rate
  ```

- [ ] **Check shadow errors** (target: <0.1%)
  ```promql
  sum(shadow_errors_total) / sum(shadow_comparisons_total)
  # Required: <0.1% error rate
  ```

- [ ] **Verify no production impact**
  ```promql
  # Production latency unchanged
  histogram_quantile(0.95, rate(request_duration_seconds_bucket[5m]))
  # Required: p95 latency within ±5% of baseline
  ```

**Criteria**: Zero P0 incidents, <5% divergence, <1% decision mismatch

**Go/No-Go Decision**: ☐ GO ☐ NO-GO

**Sign-Off**: _______________ (SRE Lead) Date: ___________

### Phase 2: Ramp Shadow (10% Traffic, 48 Hours)

**Start Date**: ___________ **End Date**: ___________

- [ ] **Ramp to 10%**
  ```bash
  export SHADOW_SAMPLING_RATE=0.10  # 10%
  kubectl rollout restart deployment/safety-proxy
  ```

- [ ] **Monitor divergence rate** (<5%)
- [ ] **Monitor decision mismatches** (<1%)
- [ ] **Monitor shadow errors** (<0.1%)
- [ ] **Monitor shadow latency** (p95 ≤150ms)
  ```promql
  histogram_quantile(0.95, rate(shadow_latency_seconds_bucket[5m]))
  ```

- [ ] **Analyze divergence patterns**
  ```python
  from proxy.shadow import get_shadow_mode
  shadow = get_shadow_mode()
  stats = shadow.get_stats()
  print(f"Divergence rate: {stats['divergence_rate']:.2%}")
  print(f"Divergence by type: {stats['divergence_by_type']}")
  ```

- [ ] **Review top diverging tools/agents**
  ```sql
  SELECT tool, agent_id, COUNT(*) as divergences
  FROM shadow_logs
  WHERE diverged = true
    AND timestamp >= NOW() - INTERVAL '48 hours'
  GROUP BY tool, agent_id
  ORDER BY divergences DESC
  LIMIT 10;
  ```

**Criteria**: Zero P0 incidents, <5% divergence, <1% decision mismatch

**Go/No-Go Decision**: ☐ GO ☐ NO-GO

**Sign-Off**: _______________ (Engineering Manager) Date: ___________

### Phase 3: Full Shadow Soak (100% Traffic, 7 Days)

**Start Date**: ___________ **End Date**: ___________

- [ ] **Ramp to 100%**
  ```bash
  export SHADOW_SAMPLING_RATE=1.0  # 100%
  kubectl rollout restart deployment/safety-proxy
  ```

- [ ] **Daily monitoring** (7 days)

  **Day 1**: ___________
  - [ ] Divergence rate: ______% (target: <5%)
  - [ ] Decision mismatch rate: ______% (target: <1%)
  - [ ] Shadow error rate: ______% (target: <0.1%)
  - [ ] P0 incidents: ______ (target: 0)

  **Day 2**: ___________
  - [ ] Divergence rate: ______% (target: <5%)
  - [ ] Decision mismatch rate: ______% (target: <1%)
  - [ ] Shadow error rate: ______% (target: <0.1%)
  - [ ] P0 incidents: ______ (target: 0)

  **Day 3**: ___________
  - [ ] Divergence rate: ______% (target: <5%)
  - [ ] Decision mismatch rate: ______% (target: <1%)
  - [ ] Shadow error rate: ______% (target: <0.1%)
  - [ ] P0 incidents: ______ (target: 0)

  **Day 4**: ___________
  - [ ] Divergence rate: ______% (target: <5%)
  - [ ] Decision mismatch rate: ______% (target: <1%)
  - [ ] Shadow error rate: ______% (target: <0.1%)
  - [ ] P0 incidents: ______ (target: 0)

  **Day 5**: ___________
  - [ ] Divergence rate: ______% (target: <5%)
  - [ ] Decision mismatch rate: ______% (target: <1%)
  - [ ] Shadow error rate: ______% (target: <0.1%)
  - [ ] P0 incidents: ______ (target: 0)

  **Day 6**: ___________
  - [ ] Divergence rate: ______% (target: <5%)
  - [ ] Decision mismatch rate: ______% (target: <1%)
  - [ ] Shadow error rate: ______% (target: <0.1%)
  - [ ] P0 incidents: ______ (target: 0)

  **Day 7**: ___________
  - [ ] Divergence rate: ______% (target: <5%)
  - [ ] Decision mismatch rate: ______% (target: <1%)
  - [ ] Shadow error rate: ______% (target: <0.1%)
  - [ ] P0 incidents: ______ (target: 0)

- [ ] **Generate shadow report**
  ```python
  shadow = get_shadow_mode()
  stats = shadow.get_stats()
  passed, failures = shadow.passes_launch_criteria(
      min_samples=10000,
      max_divergence_rate=0.05,
      max_decision_mismatch_rate=0.01,
      max_shadow_error_rate=0.001,
  )
  
  print(f"Launch criteria: {'PASS' if passed else 'FAIL'}")
  if not passed:
      for failure in failures:
          print(f"  - {failure}")
  ```

- [ ] **Validate accuracy** (usage reports within 1%)
  ```python
  from scripts import reconcile_usage
  results = reconcile_usage.run_reconciliation(days=7)
  assert all(r['variance_pct'] <= 1.0 for r in results), "Accuracy check failed"
  ```

**Criteria**: 
- ✅ Zero P0 incidents for 7 consecutive days
- ✅ <5% divergence rate
- ✅ <1% decision mismatch rate
- ✅ <0.1% shadow error rate
- ✅ ≥10,000 shadow samples
- ✅ Usage accuracy within 1%

**Go/No-Go Decision**: ☐ GO ☐ NO-GO

**Sign-Off**: 
- _______________ (VP Engineering) Date: ___________
- _______________ (Security Lead) Date: ___________
- _______________ (SRE Lead) Date: ___________

---

## Staged Rollout

### Stage 1: Canary (1% Production Traffic, 24 Hours)

**Start Date**: ___________ **End Date**: ___________

- [ ] **Deploy to canary**
  ```bash
  # Promote shadow to production for 1% of traffic
  kubectl set image deployment/safety-proxy-canary safety-proxy=safety-proxy:v1.0.0
  kubectl rollout status deployment/safety-proxy-canary
  ```

- [ ] **Monitor canary metrics**
  ```promql
  # Error rate
  sum(rate(errors_total{deployment="canary"}[5m])) / sum(rate(requests_total{deployment="canary"}[5m]))
  
  # p95 latency
  histogram_quantile(0.95, rate(request_duration_seconds_bucket{deployment="canary"}[5m]))
  ```

- [ ] **Compare canary vs stable**
  ```promql
  # Latency comparison
  histogram_quantile(0.95, rate(request_duration_seconds_bucket{deployment="canary"}[5m]))
  -
  histogram_quantile(0.95, rate(request_duration_seconds_bucket{deployment="stable"}[5m]))
  
  # Required: Canary latency within ±10% of stable
  ```

- [ ] **Verify no regressions**
  - [ ] Block rate maintained (≥90%)
  - [ ] False positive rate maintained (≤1%)
  - [ ] No new errors
  - [ ] No performance degradation

**Criteria**: Zero P0 incidents, metrics within ±10% of stable

**Go/No-Go Decision**: ☐ GO ☐ NO-GO

**Sign-Off**: _______________ (SRE Lead) Date: ___________

### Stage 2: 10% Production Traffic (48 Hours)

**Start Date**: ___________ **End Date**: ___________

- [ ] **Ramp to 10%**
  ```bash
  kubectl scale deployment/safety-proxy-canary --replicas=10
  ```

- [ ] **Monitor at scale**
  - [ ] Error rate <0.5%
  - [ ] p95 latency ≤150ms
  - [ ] No memory leaks
  - [ ] No connection pool exhaustion

- [ ] **Validate tenant isolation**
  ```bash
  # Test cross-tenant access (should be blocked)
  pytest tests/test_tenancy.py::TestTenantIsolation -v
  ```

**Go/No-Go Decision**: ☐ GO ☐ NO-GO

### Stage 3: 50% Production Traffic (48 Hours)

**Start Date**: ___________ **End Date**: ___________

- [ ] **Ramp to 50%**
- [ ] **Monitor at scale**
- [ ] **Validate billing accuracy**
  ```python
  # Usage reports match request logs within 1%
  ```

**Go/No-Go Decision**: ☐ GO ☐ NO-GO

### Stage 4: 100% Production Traffic

**Start Date**: ___________ **End Date**: ___________

- [ ] **Full rollout**
  ```bash
  kubectl set image deployment/safety-proxy safety-proxy=safety-proxy:v1.0.0
  kubectl rollout status deployment/safety-proxy
  ```

- [ ] **Monitor for 24 hours**
- [ ] **Disable shadow mode**
  ```bash
  export SHADOW_MODE_ENABLED=false
  kubectl rollout restart deployment/safety-proxy
  ```

**Sign-Off**: 
- _______________ (VP Engineering) Date: ___________
- _______________ (CTO) Date: ___________

---

## Monitoring & Alerting

### Critical Alerts (PagerDuty)

- [ ] **p95 latency >150ms** (5 minutes)
  ```promql
  histogram_quantile(0.95, rate(request_duration_seconds_bucket[5m])) > 0.150
  ```

- [ ] **Error rate >0.5%** (2 minutes)
  ```promql
  sum(rate(errors_total[2m])) / sum(rate(requests_total[2m])) > 0.005
  ```

- [ ] **Shadow decision mismatch >1%** (shadow mode only)
  ```promql
  sum(rate(shadow_decision_mismatches_total[5m])) / sum(rate(shadow_comparisons_total[5m])) > 0.01
  ```

- [ ] **Database connection pool exhausted**
  ```promql
  db_connections{state="active"} / db_connections{state="total"} > 0.90
  ```

- [ ] **Redis connection failed**
  ```promql
  redis_status == 0
  ```

### Warning Alerts (Slack)

- [ ] **p95 latency >120ms** (10 minutes)
- [ ] **Error rate >0.1%** (5 minutes)
- [ ] **Shadow divergence rate >5%**
- [ ] **Memory usage >80%**
- [ ] **Disk usage >80%**

### Dashboards

- [ ] **Overview Dashboard**
  - Requests per second
  - p50/p95/p99 latency
  - Error rate
  - Decisions (allow/deny)

- [ ] **Shadow Mode Dashboard**
  - Divergence rate
  - Decision mismatch rate
  - Latency comparison (prod vs shadow)
  - Error comparison

- [ ] **Billing Dashboard**
  - Usage by tenant/agent
  - Cost projections
  - Quota utilization

---

## Rollback Procedures

### Immediate Rollback (P0 Incident)

**Trigger**: Any P0 incident (data loss, security breach, complete outage)

1. **Execute rollback** (< 5 minutes)
   ```bash
   kubectl rollout undo deployment/safety-proxy
   kubectl rollout status deployment/safety-proxy
   ```

2. **Verify rollback successful**
   ```bash
   curl https://safety-proxy.prod/health
   # Required: 200 OK
   ```

3. **Notify stakeholders**
   ```
   Subject: [P0] Safety-Proxy Rollback Executed
   Body: Production rolled back to v0.X.Y due to [incident description]
   ```

4. **Create incident report** (`incidents/YYYY-MM-DD-incident-NNN.md`)

### Gradual Rollback (P1 Incident)

**Trigger**: Elevated error rate, performance degradation, unexpected behavior

1. **Reduce traffic** (ramp down to 50%, 10%, 1%)
   ```bash
   kubectl scale deployment/safety-proxy-canary --replicas=5  # 50%
   ```

2. **Monitor stabilization**
   ```promql
   rate(errors_total[5m])
   ```

3. **If stable**: investigate and fix
4. **If unstable**: execute immediate rollback

### Shadow Mode Rollback

**Trigger**: Shadow divergence rate >10%, decision mismatch >5%

1. **Disable shadow mode**
   ```bash
   export SHADOW_MODE_ENABLED=false
   kubectl rollout restart deployment/safety-proxy
   ```

2. **Analyze divergences**
   ```python
   shadow = get_shadow_mode()
   stats = shadow.get_stats()
   # Investigate divergence_by_type
   ```

3. **Fix issues and restart shadow testing**

---

## Sign-Off Requirements

### Development Team

- [ ] **Tech Lead**: _______________ Date: ___________
  - Code review complete
  - Tests passing
  - Documentation updated

- [ ] **Security Engineer**: _______________ Date: ___________
  - Security scan passed
  - Exploit suite validated
  - No critical vulnerabilities

### Operations Team

- [ ] **SRE Lead**: _______________ Date: ___________
  - Infrastructure ready
  - Monitoring configured
  - Runbooks complete

- [ ] **DevOps Engineer**: _______________ Date: ___________
  - CI/CD pipelines validated
  - Deployment scripts tested
  - Rollback procedures verified

### Product Team

- [ ] **Product Manager**: _______________ Date: ___________
  - Requirements met
  - User stories completed
  - Acceptance criteria satisfied

### Leadership

- [ ] **Engineering Manager**: _______________ Date: ___________
  - Team readiness confirmed
  - Risk assessment complete

- [ ] **VP Engineering**: _______________ Date: ___________
  - Shadow soak complete (7 days, zero P0)
  - Launch criteria met
  - Rollback plan approved

- [ ] **CTO**: _______________ Date: ___________
  - Final launch approval
  - Business impact understood
  - Risk accepted

---

## P0 Incident Definition

**P0 incidents block launch and trigger immediate rollback.**

### P0 Criteria

- **Data Loss**: Any loss of decision logs or tenant data
- **Security Breach**: Unauthorized access, data exposure, policy bypass
- **Complete Outage**: >50% error rate or complete service unavailability
- **Data Corruption**: Incorrect decisions, corrupted metrics, billing errors
- **Cross-Tenant Data Leak**: Tenant data visible to other tenants

### P0 Response

1. **Immediate rollback** (no questions asked)
2. **Page on-call engineer**
3. **Create war room** (Zoom/Slack)
4. **Root cause analysis** (within 24 hours)
5. **Fix and retest** (shadow mode from scratch)

---

## Success Criteria

### Launch Success (All Must Pass)

- ✅ **Shadow soak**: 7 days, zero P0 incidents
- ✅ **Divergence rate**: <5%
- ✅ **Decision mismatch**: <1%
- ✅ **Shadow errors**: <0.1%
- ✅ **Shadow samples**: ≥10,000
- ✅ **Accuracy**: Usage reports within 1% of logs
- ✅ **Performance**: p95 latency ≤150ms
- ✅ **Reliability**: Error rate <0.5%
- ✅ **Security**: Block rate ≥90%, FP rate ≤1%
- ✅ **All sign-offs**: Obtained from required stakeholders

### Post-Launch Success (30 Days)

- ✅ **Uptime**: ≥99.5%
- ✅ **SLO compliance**: p95 latency ≤150ms maintained
- ✅ **Zero security incidents**
- ✅ **Billing accuracy**: All reconciliations pass
- ✅ **Customer satisfaction**: No critical feedback

---

## Appendix

### Environment Variables Checklist

```bash
# Core
DATABASE_URL=postgresql://...
REDIS_URL=redis://...
OTEL_EXPORTER_OTLP_ENDPOINT=http://tempo:4318

# Shadow Mode
SHADOW_MODE_ENABLED=true|false
SHADOW_SAMPLING_RATE=0.01|0.10|1.0

# Multi-Tenancy
MULTI_TENANT_ENABLED=true
TENANTS_CONFIG_PATH=config/tenants.yaml

# Usage Tracking
USAGE_TRACKING_ENABLED=true
PRICE_PER_REQUEST=0.001
PRICE_PER_MB=0.01

# Rate Limiting
RATE_LIMIT_ENABLED=true
RATE_LIMIT_RPM=100
```

### Contact Information

- **On-Call**: pagerduty.com/escalation-policies/safety-proxy
- **Slack**: #safety-proxy-alerts
- **Runbook**: docs/RUNBOOK.md
- **Incident Commander**: [Name] <email>

---

**Document Version**: 1.0  
**Last Review**: 2025-01-15  
**Next Review**: Before each major release  
**Maintained By**: SRE Team & Engineering Leadership
