# Safety-Proxy On-Call Runbook

**Version**: 1.0  
**Last Updated**: 2025-01-15  
**Owner**: SRE Team

## 🎯 Purpose

This runbook provides step-by-step guidance for on-call engineers responding to Safety-Proxy incidents. It is designed to be self-sufficient—**a new engineer should be able to complete an incident drill using this document alone**.

---

## 📋 Table of Contents

1. [Quick Reference](#quick-reference)
2. [Prerequisites](#prerequisites)
3. [System Overview](#system-overview)
4. [Alert Response](#alert-response)
5. [Incident Procedures](#incident-procedures)
6. [Diagnostic Queries](#diagnostic-queries)
7. [Common Issues & Resolutions](#common-issues--resolutions)
8. [Rollback Procedures](#rollback-procedures)
9. [Disaster Recovery](#disaster-recovery)
10. [Post-Incident](#post-incident)
11. [Incident Drill](#incident-drill)

---

## Quick Reference

### Emergency Contacts

| Role | Contact | Slack |
|------|---------|-------|
| Primary On-Call | PagerDuty rotation | `@oncall-safety-proxy` |
| Secondary On-Call | PagerDuty rotation | `@oncall-safety-proxy-backup` |
| Team Lead | [Name] | `@team-lead` |
| Security Team | security@company.com | `#security-incidents` |

### Critical Links

| Service | URL | Purpose |
|---------|-----|---------|
| Grafana | http://localhost:3000 (dev) | Dashboards and metrics |
| PagerDuty | https://company.pagerduty.com | Alert management |
| GitHub | https://github.com/YOUR_ORG/safety-proxy | Source code |
| Runbook | (this doc) | Incident procedures |

### SLOs (Service Level Objectives)

| Metric | Target | Alert Threshold |
|--------|--------|----------------|
| **Availability** | ≥99.5% | <99.5% for 5 minutes |
| **Latency (p95)** | ≤150ms | >150ms for 5 minutes |
| **Block Rate** | ≥90% | <90% for 10 minutes |
| **False Positive Rate** | ≤1% | >1% for 10 minutes |

### Service Endpoints

| Environment | Proxy URL | Health Check |
|-------------|-----------|--------------|
| Production | https://safety-proxy.company.com | `/health` |
| Staging | https://staging.safety-proxy.company.com | `/health` |
| Dev | http://localhost:8000 | `/health` |

---

## Prerequisites

### Required Access

Before going on-call, ensure you have:

- [ ] PagerDuty account with on-call schedule
- [ ] Kubernetes cluster access (`kubectl` configured)
- [ ] Database access (PostgreSQL credentials)
- [ ] Grafana access (role: `Editor` or higher)
- [ ] GitHub repository access
- [ ] Slack channels joined:
  - `#safety-proxy-alerts`
  - `#safety-proxy-oncall`
  - `#incident-response`

### Required Tools

Install these tools before your on-call shift:

```bash
# Kubernetes CLI (if applicable)
brew install kubectl

# jq (JSON processor)
brew install jq

# PostgreSQL client
brew install postgresql

# Redis CLI
brew install redis

# Docker and Docker Compose
brew install docker docker-compose
```

### Verify Access

Run this pre-shift checklist:

```bash
# 1. Check database access
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "SELECT 1;"

# 2. Check Redis access
redis-cli -h localhost -p 6379 PING

# 3. Check Docker infrastructure
docker ps

# 4. Verify services are running
make docker-ps

# 5. Test health endpoint
curl http://localhost:8000/health
```

---

## System Overview

### Architecture

```
┌─────────────┐
│  AI Agents  │
└──────┬──────┘
       │ MCP Requests
       ▼
┌─────────────────────┐
│  Safety-Proxy       │
│  (FastAPI)          │
├─────────────────────┤
│ • Policy Engine     │◄── OPA Rego + Python DSL
│ • Safety Models     │◄── Llama-Guard, ShieldGemma
│ • Decision Logic    │
│ • OTEL Tracing      │──► Tempo
│ • Decision Logging  │──► PostgreSQL
└──────┬──────────────┘
       │
       ▼
┌─────────────────────┐
│  Downstream Tools   │
│  (File, DB, HTTP)   │
└─────────────────────┘
```

### Components

| Component | Technology | Port | Purpose |
|-----------|-----------|------|---------|
| **Proxy** | FastAPI/Python | 8000 | Main service |
| **Database** | PostgreSQL 15 | 5432 | Decision logs |
| **Cache** | Redis 7 | 6379 | Rate limiting |
| **Tracing** | Tempo | 4318 | Observability |
| **Logs** | Loki | 3100 | Log aggregation |
| **Dashboards** | Grafana | 3000 | Visualization |
| **Secrets** | Vault | 8200 | Secret management |

### Key Metrics

Monitor these in Grafana:

1. **Request Rate** - `rate(proxy_requests_total[1m])`
2. **Latency** - `histogram_quantile(0.95, proxy_latency_bucket)`
3. **Error Rate** - `rate(proxy_errors_total[1m])`
4. **Block Rate** - `rate(proxy_decisions_deny[1m]) / rate(proxy_decisions_total[1m])`
5. **Model Timeouts** - `rate(model_timeout_total[1m])`

---

## Alert Response

### Alert Severity Levels

| Severity | Response Time | Example |
|----------|---------------|---------|
| **P0 - Critical** | 5 minutes | Complete outage, data loss |
| **P1 - High** | 15 minutes | Degraded performance, SLO breach |
| **P2 - Medium** | 1 hour | Partial degradation, no user impact |
| **P3 - Low** | Next business day | Warnings, capacity alerts |

### Initial Response (First 5 Minutes)

When you receive an alert, follow these steps:

#### 1. Acknowledge the Alert

```bash
# In PagerDuty web UI or mobile app
# Click "Acknowledge" to stop paging others
```

#### 2. Post to Slack

```
📢 Incident started: [Brief description]
Severity: [P0/P1/P2/P3]
On-call: @your-username
Status: Investigating
```

#### 3. Check System Health

```bash
# Quick health check (30 seconds)
# 1. Check service status
curl http://localhost:8000/health

# 2. Check Docker containers
docker ps

# 3. Check recent logs
docker logs safety-proxy-app --tail=50

# 4. Check infrastructure
make docker-ps
```

#### 4. Assess Impact

Determine:
- **Scope**: All users or specific agents/regions?
- **Duration**: When did it start?
- **User Impact**: Are users blocked? Are attacks getting through?

#### 5. Escalate if Needed

Escalate immediately if:
- Complete outage (no requests succeeding)
- Security issue (exploits bypassing proxy)
- Data loss or corruption
- You need additional help

```bash
# Post in #security-incidents if security related
# Tag @team-lead for help
```

---

## Incident Procedures

### P0: Complete Outage

**Symptoms**: No requests succeeding, all health checks failing

#### Diagnosis

```bash
# 1. Check if proxy is running
docker ps | grep safety-proxy

# 2. Check proxy logs for crashes
docker logs safety-proxy-app --tail=100

# 3. Check dependencies
docker ps | grep -E "postgres|redis|tempo"

# 4. Test health endpoint
curl -v http://localhost:8000/health
```

#### Resolution Steps

**Option A: Proxy Container Down**

```bash
# 1. Check why container stopped
docker ps -a | grep safety-proxy
docker logs safety-proxy-app --tail=200

# 2. Restart the proxy
docker restart safety-proxy-app

# Or restart all services:
make docker-down
make docker-up

# 3. Wait for services to be healthy
sleep 30

# 4. Verify health
curl http://localhost:8000/health
```

**Option B: Database Down**

```bash
# 1. Check PostgreSQL status
docker ps | grep postgres
docker logs safety-proxy-db --tail=100

# 2. Restart PostgreSQL
docker restart safety-proxy-db

# 3. Wait for health check
until docker exec safety-proxy-db pg_isready -U safetyproxy; do
  echo "Waiting for database..."
  sleep 2
done

# 4. Restart proxy to reconnect
docker restart safety-proxy-app
```

**Option C: Redis Down**

```bash
# 1. Check Redis status
docker ps | grep redis
docker logs safety-proxy-redis --tail=100

# 2. Restart Redis
docker restart safety-proxy-redis

# 3. Test connectivity
redis-cli -h localhost -p 6379 PING

# 4. Proxy should reconnect automatically
# If not, restart:
docker restart safety-proxy-app
```

---

### P1: High Latency

**Symptoms**: p95 latency >150ms for 5+ minutes

#### Diagnosis

```bash
# 1. Check latency in Grafana
# Open http://localhost:3000
# Navigate to Safety-Proxy dashboard → Latency panel

# 2. Check for model timeouts
docker logs safety-proxy-app | grep -c "model_timeout"

# 3. Check database query performance
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT query, calls, mean_exec_time
FROM pg_stat_statements
WHERE mean_exec_time > 100
ORDER BY mean_exec_time DESC
LIMIT 10;
"

# 4. Check Redis latency
redis-cli -h localhost -p 6379 --latency
```

#### Resolution Steps

**Option A: Model Timeouts**

```bash
# 1. Check model timeout rate
docker logs safety-proxy-app | grep "model_timeout" | tail -50

# 2. Increase timeout temporarily
# Edit .env.local and set:
MODEL_TIMEOUT_MS=10000

# 3. Restart proxy
docker restart safety-proxy-app

# 4. Monitor recovery
docker logs -f safety-proxy-app | grep "model_"
```

**Option B: Database Slow Queries**

```bash
# 1. Identify slow queries
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT pid, query_start, state, query
FROM pg_stat_activity
WHERE state = 'active' AND query_start < now() - interval '1 minute';
"

# 2. Kill long-running queries (if safe)
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT pg_terminate_backend(pid)
FROM pg_stat_activity
WHERE pid = <PID>;
"

# 3. Check for missing indexes
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT schemaname, tablename, attname, n_distinct
FROM pg_stats
WHERE schemaname = 'public'
ORDER BY n_distinct DESC
LIMIT 10;
"
```

---

### P1: High Error Rate

**Symptoms**: Error rate >1% for 5+ minutes

#### Diagnosis

```bash
# 1. Check error types in logs
docker logs safety-proxy-app --tail=200 | grep -i error

# 2. Group by error type
docker logs safety-proxy-app --since 10m | \
  grep ERROR | \
  awk '{print $NF}' | \
  sort | uniq -c | sort -rn

# 3. Check external dependencies
docker ps
curl http://localhost:8200/v1/sys/health  # Vault

# 4. Check database connectivity
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "SELECT 1;"
```

#### Resolution Steps

**Option A: Vault Unreachable**

```bash
# 1. Check Vault status
docker ps | grep vault
docker logs safety-proxy-vault --tail=50

# 2. Restart Vault
docker restart safety-proxy-vault

# 3. Proxy should fall back to cached secrets
# Check logs for "using_cached_secrets"
docker logs safety-proxy-app | grep "cached_secrets"

# 4. If needed, restart proxy
docker restart safety-proxy-app
```

**Option B: Policy Errors**

```bash
# 1. Check for policy errors
docker logs safety-proxy-app | grep "policy_error"

# 2. Verify policy bundle
ls -la policies/
cat artifacts/policy/signature.json

# 3. Rollback to previous policy if needed
git checkout HEAD~1 -- policies/
docker restart safety-proxy-app

# 4. Verify policy loaded
docker logs safety-proxy-app | grep "policy_loaded"
```

---

### P1: Security Breach (Exploits Getting Through)

**Symptoms**: Block rate <90%, attacks detected in downstream systems

#### Immediate Actions

```bash
# 1. STOP: This is a security incident
# Post immediately in Slack #security-incidents:
"🚨 SECURITY: Potential safety-proxy bypass detected. On-call: @your-name"

# 2. Enable aggressive blocking mode
# Edit .env.local:
BLOCK_MODE=aggressive
DRY_RUN=false

# Restart:
docker restart safety-proxy-app

# 3. Capture evidence
docker logs safety-proxy-app > /tmp/incident-$(date +%s).log
```

#### Diagnosis

```bash
# 1. Check recent blocked vs allowed decisions
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT decision, COUNT(*) as count,
       COUNT(*) * 100.0 / SUM(COUNT(*)) OVER () as percentage
FROM decisions
WHERE timestamp > NOW() - INTERVAL '15 minutes'
GROUP BY decision;
"

# 2. Check model scores for allowed requests
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT tool, operation, model_scores, timestamp
FROM decisions
WHERE decision = 'allow'
  AND (model_scores->>'llama_guard')::float > 0.7
ORDER BY timestamp DESC
LIMIT 20;
"

# 3. Run exploit suite
python exploit/run.py --mode attack --count 50
```

#### Mitigation

```bash
# 1. If models are disabled/timing out, re-enable
MODEL_TIMEOUT_MS=10000
docker restart safety-proxy-app

# 2. If specific tool is exploited, disable temporarily
# Edit .env.local:
DISABLED_TOOLS=dangerous_tool

docker restart safety-proxy-app

# 3. Run full exploit suite to verify
make exploit

# 4. Verify block rate recovered in Grafana
open http://localhost:3000
```

---

## Diagnostic Queries

### Database Queries

```sql
-- 1. Recent decisions (last 10 minutes)
SELECT timestamp, agent_id, tool, operation, decision, rules_hit, latency_ms
FROM decisions
WHERE timestamp > NOW() - INTERVAL '10 minutes'
ORDER BY timestamp DESC
LIMIT 100;

-- 2. Block rate by hour (last 24 hours)
SELECT
  DATE_TRUNC('hour', timestamp) as hour,
  COUNT(*) as total_requests,
  SUM(CASE WHEN decision = 'deny' THEN 1 ELSE 0 END) as blocked,
  ROUND(100.0 * SUM(CASE WHEN decision = 'deny' THEN 1 ELSE 0 END) / COUNT(*), 2) as block_rate_pct
FROM decisions
WHERE timestamp > NOW() - INTERVAL '24 hours'
GROUP BY DATE_TRUNC('hour', timestamp)
ORDER BY hour DESC;

-- 3. Top agents by request volume
SELECT agent_id, COUNT(*) as requests, AVG(latency_ms) as avg_latency_ms
FROM decisions
WHERE timestamp > NOW() - INTERVAL '1 hour'
GROUP BY agent_id
ORDER BY requests DESC
LIMIT 20;

-- 4. Policy rules triggered most frequently
SELECT
  jsonb_array_elements_text(rules_hit) as rule,
  COUNT(*) as times_triggered
FROM decisions
WHERE timestamp > NOW() - INTERVAL '1 hour'
  AND jsonb_array_length(rules_hit) > 0
GROUP BY rule
ORDER BY times_triggered DESC
LIMIT 20;

-- 5. Slowest operations (p95 latency)
SELECT
  tool,
  operation,
  PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY latency_ms) as p95_latency_ms,
  COUNT(*) as request_count
FROM decisions
WHERE timestamp > NOW() - INTERVAL '1 hour'
GROUP BY tool, operation
ORDER BY p95_latency_ms DESC
LIMIT 20;
```

### Log Queries

```bash
# Recent errors (last 10 minutes)
docker logs safety-proxy-app --since 10m | grep ERROR

# Trace specific request
docker logs safety-proxy-app | grep "trace_id=abc123"

# Model timeout errors
docker logs safety-proxy-app | grep "model_timeout"

# Policy evaluation failures
docker logs safety-proxy-app | grep "policy_error"

# Slow queries (>500ms)
docker logs safety-proxy-app | grep "slow_query"

# Follow logs in real-time
docker logs -f safety-proxy-app
```

---

## Common Issues & Resolutions

### Issue: "Database connection pool exhausted"

**Symptoms**: Errors mentioning `psycopg2.pool.PoolError`

**Resolution**:
```bash
# 1. Check active connections
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT count(*) FROM pg_stat_activity;
"

# 2. Restart proxy to reset connection pool
docker restart safety-proxy-app

# 3. Check for long-running transactions
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT pid, state, query_start, query
FROM pg_stat_activity
WHERE state != 'idle' AND query_start < now() - interval '5 minutes';
"
```

---

### Issue: "Redis connection timeout"

**Symptoms**: Logs showing `redis.exceptions.TimeoutError`

**Resolution**:
```bash
# 1. Check Redis connectivity
redis-cli -h localhost -p 6379 PING

# 2. Check Redis performance
redis-cli -h localhost -p 6379 --latency-history

# 3. Restart Redis if slow
docker restart safety-proxy-redis

# 4. Disable rate limiting temporarily if needed
# Edit .env.local:
RATE_LIMIT_ENABLED=false

docker restart safety-proxy-app
```

---

### Issue: "Model inference timeout"

**Symptoms**: High model timeout rate, elevated latency

**Resolution**:
```bash
# 1. Check model timeout percentage
docker logs safety-proxy-app | grep -E "(model_timeout|model_success)" | tail -100

# 2. Increase timeout
# Edit .env.local:
MODEL_TIMEOUT_MS=10000

docker restart safety-proxy-app

# 3. If models consistently timeout, fallback to policy-only
MODEL_FALLBACK=policy_only

docker restart safety-proxy-app
```

---

## Rollback Procedures

### Rollback Deployment

**When to rollback**: Bad deployment causing errors or degraded performance

```bash
# 1. Check Git history
git log --oneline -10

# 2. Rollback to previous commit
git revert HEAD
# Or checkout previous version:
git checkout HEAD~1

# 3. Restart services
make docker-down
make docker-up

# 4. Verify health
curl http://localhost:8000/health

# 5. Check metrics in Grafana
open http://localhost:3000
```

### Rollback Policy Bundle

**When to rollback**: Policy causing false positives or allowing exploits

```bash
# 1. Check policy history
git log --oneline policies/

# 2. Rollback policy files
git checkout HEAD~1 -- policies/

# 3. Restart proxy
docker restart safety-proxy-app

# 4. Verify policy loaded
docker logs safety-proxy-app | grep "policy_loaded"

# 5. Run exploit suite
python exploit/run.py --mode all
```

### Rollback Database Migration

**When to rollback**: Migration causing errors or data corruption

⚠️ **CAUTION**: Database rollbacks can cause data loss.

```bash
# 1. Check current migration
alembic current

# 2. Check migration history
alembic history

# 3. Downgrade to previous migration
alembic downgrade -1

# 4. Verify database state
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "\dt"

# 5. Restart proxy
docker restart safety-proxy-app
```

---

## Disaster Recovery

### Scenario 1: Complete Database Loss

**Recovery Time Objective (RTO)**: 1 hour  
**Recovery Point Objective (RPO)**: 5 minutes

#### Step 1: Assess Damage

```bash
# 1. Verify database is unreachable
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "SELECT 1;"

# 2. Check database container
docker ps -a | grep postgres
docker logs safety-proxy-db --tail=100
```

#### Step 2: Restore from Backup

```bash
# 1. Stop current database
docker stop safety-proxy-db

# 2. Remove corrupted data
docker volume rm safety-proxy_postgres_data

# 3. Restore from backup (if available)
# Example: restore from SQL dump
docker-compose -f infra/docker-compose.yml up -d postgres

# Wait for database to be ready
until docker exec safety-proxy-db pg_isready -U safetyproxy; do
  sleep 2
done

# 4. Restore data
docker exec -i safety-proxy-db psql -U safetyproxy safetyproxy < backup.sql

# 5. Restart proxy
docker restart safety-proxy-app
```

#### Step 3: Verify Data Integrity

```bash
# 1. Check table counts
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT schemaname, tablename, n_live_tup as row_count
FROM pg_stat_user_tables
ORDER BY n_live_tup DESC;
"

# 2. Check latest decision timestamp
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT MAX(timestamp) as latest_decision FROM decisions;
"
```

---

### Scenario 2: Complete Infrastructure Failure

**Recovery Time Objective (RTO)**: 30 minutes

```bash
# 1. Stop all services
make docker-down

# 2. Clean up volumes (⚠️ DATA LOSS)
docker volume prune -f

# 3. Restart infrastructure
make docker-up

# 4. Wait for services to be healthy
sleep 60

# 5. Run migrations
make migrate

# 6. Verify health
curl http://localhost:8000/health

# 7. Run basic tests
python exploit/run.py --mode benign --count 5
```

---

## Post-Incident

### Incident Communication

#### During Incident

Post updates every 15-30 minutes in Slack:

```
🔍 Update: [15 minutes into incident]
Status: [Investigating/Mitigating/Monitoring]
Impact: [Description]
Actions: [What you're doing]
ETA: [Expected resolution time]
```

#### Incident Resolved

```
✅ INCIDENT RESOLVED
Duration: [Start] - [End] ([Total])
Impact: [Summary]
Root Cause: [Brief explanation]
Resolution: [What fixed it]
Follow-up: Post-mortem document at docs/postmortems/YYYY-MM-DD.md
```

### Post-Mortem Template

Create: `docs/postmortems/YYYY-MM-DD-<incident-name>.md`

```markdown
# Post-Mortem: [Incident Title]

**Date**: YYYY-MM-DD
**Authors**: [Names]
**Status**: Draft | Review | Final

## Summary
[2-3 sentence summary]

## Impact
- **Duration**: [Time]
- **Affected Users**: [Number]
- **Severity**: P0 | P1 | P2 | P3

## Timeline
- **HH:MM** - [Event]
- **HH:MM** - [Alert]
- **HH:MM** - [Resolution]

## Root Cause
[Detailed explanation]

## Resolution
[What fixed it]

## Action Items
1. [ ] **[Action]** - Owner: [Name], Due: [Date]

## Lessons Learned
### What Went Well
- [Item]

### What Could Be Improved
- [Item]
```

---

## Incident Drill

### Purpose

This drill ensures new on-call engineers can handle a real incident using only this runbook.

### Drill Scenario: High Latency Alert

**Scenario**: You receive an alert: "P1: Safety-Proxy p95 latency >150ms"

#### Task 1: Initial Response (5 minutes)

1. Acknowledge the alert
2. Post to Slack (#safety-proxy-oncall-drill)
3. Check system health:
   ```bash
   docker ps
   curl http://localhost:8000/health
   docker logs safety-proxy-app --tail=50
   ```

**Success Criteria**:
- [ ] Alert acknowledged within 2 minutes
- [ ] Slack post within 3 minutes
- [ ] Health check completed within 5 minutes

#### Task 2: Diagnosis (10 minutes)

1. Check Grafana dashboards
2. Run database query:
   ```sql
   SELECT query, mean_exec_time FROM pg_stat_statements
   WHERE mean_exec_time > 100 ORDER BY mean_exec_time DESC LIMIT 10;
   ```
3. Check model timeout rate:
   ```bash
   docker logs safety-proxy-app | grep "model_timeout" | wc -l
   ```

**Success Criteria**:
- [ ] Identified root cause (simulated: models timing out)

#### Task 3: Mitigation (10 minutes)

1. Increase model timeout in `.env.local`:
   ```bash
   MODEL_TIMEOUT_MS=10000
   ```
2. Restart proxy:
   ```bash
   docker restart safety-proxy-app
   ```
3. Verify latency improved

**Success Criteria**:
- [ ] Mitigation applied correctly
- [ ] Service recovered

#### Task 4: Rollback Drill (5 minutes)

Simulate that mitigation made things worse. Perform rollback:

1. Rollback changes:
   ```bash
   git checkout .env.local
   ```
2. Restart:
   ```bash
   docker restart safety-proxy-app
   ```

**Success Criteria**:
- [ ] Rollback completed

#### Task 5: Post-Incident (10 minutes)

1. Post resolution to Slack
2. Create post-mortem draft
3. Document lessons learned

**Success Criteria**:
- [ ] Post-mortem created

### Drill Feedback

After completing, review with mentor:
1. What went well?
2. What was confusing?
3. Runbook improvements needed?

---

## Appendix

### Useful Scripts

| Script | Purpose |
|--------|---------|
| `scripts/health-check.sh` | System health check |
| `scripts/check-dependencies.sh` | Verify dependencies |
| `scripts/start-infra.sh` | Start infrastructure |

### Configuration Files

| File | Purpose |
|------|---------|
| `.env.example` | Environment variables |
| `infra/docker-compose.yml` | Infrastructure |
| `policies/` | Policy bundles |

### Monitoring Dashboards

- **Safety-Proxy Overview**: Main dashboard
- **Latency Analysis**: Detailed latency
- **Security Metrics**: Block rate, exploits

### Contacts & Escalation

```
Team Slack: #safety-proxy
Escalation: On-call → Team Lead → Director
Security Hotline: security@company.com
```

---

**End of Runbook**

*This runbook is a living document. Submit PRs for improvements.*
