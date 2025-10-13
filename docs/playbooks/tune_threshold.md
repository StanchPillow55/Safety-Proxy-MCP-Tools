# Playbook: Tune Alert Threshold

**Purpose**: Adjust alerting thresholds to reduce noise or catch issues faster  
**Duration**: 15 minutes  
**Risk Level**: Low (affects alerting only, not blocking behavior)  
**Prerequisites**: Access to `.env` configuration and Grafana

---

## When to Use This Playbook

Use this playbook when:
- Receiving too many false alarms
- Missing real incidents (threshold too high)
- SLO targets have changed
- System performance characteristics have shifted

---

## Available Thresholds

| Threshold | Default | What It Controls |
|-----------|---------|------------------|
| `ALERT_THRESHOLD_BLOCK_RATE` | 0.90 (90%) | Minimum block rate before alert |
| `ALERT_THRESHOLD_FP_RATE` | 0.01 (1%) | Maximum false positive rate before alert |
| `ALERT_THRESHOLD_LATENCY_MS` | 150 | Maximum p95 latency (ms) before alert |
| `MODEL_TIMEOUT_MS` | 5000 | Model inference timeout (ms) |
| `RATE_LIMIT_RPM` | 100 | Requests per minute per agent |

---

## Step 1: Analyze Current Performance

### Check Baseline Metrics

```bash
# Check block rate over last 24 hours
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT
  DATE_TRUNC('hour', timestamp) as hour,
  COUNT(*) as total,
  SUM(CASE WHEN decision = 'deny' THEN 1 ELSE 0 END) as blocked,
  ROUND(100.0 * SUM(CASE WHEN decision = 'deny' THEN 1 ELSE 0 END) / COUNT(*), 2) as block_rate_pct
FROM decisions
WHERE timestamp > NOW() - INTERVAL '24 hours'
GROUP BY DATE_TRUNC('hour', timestamp)
ORDER BY hour;
"
```

### Check False Positive Rate

```bash
# Measure false positives from benign test suite
python exploit/run.py --mode benign --count 100 --output /tmp/benign-test.json

# Check results
cat /tmp/benign-test.json | jq '.metrics.false_positive_rate'
```

### Check Latency Distribution

```bash
# Check p50, p95, p99 latency
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT
  PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY latency_ms) as p50_ms,
  PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY latency_ms) as p95_ms,
  PERCENTILE_CONT(0.99) WITHIN GROUP (ORDER BY latency_ms) as p99_ms,
  AVG(latency_ms) as avg_ms,
  MAX(latency_ms) as max_ms
FROM decisions
WHERE timestamp > NOW() - INTERVAL '24 hours';
"
```

---

## Step 2: Determine New Threshold

### Decision Matrix

**Block Rate Alert**:
- **Current**: Alert if <90%
- **Increase (e.g., 92%)**: If you want stricter security monitoring
- **Decrease (e.g., 85%)**: If block rate consistently >90% and alerts are noisy

**False Positive Rate Alert**:
- **Current**: Alert if >1%
- **Increase (e.g., 2%)**: If legitimate use cases trigger false positives
- **Decrease (e.g., 0.5%)**: If you want tighter control on user experience

**Latency Alert**:
- **Current**: Alert if p95 >150ms
- **Increase (e.g., 200ms)**: If system can tolerate higher latency
- **Decrease (e.g., 100ms)**: If you want stricter performance guarantees

### Example Scenarios

**Scenario 1**: Too many false alarms for block rate
```
Observation: Block rate is consistently 93-95%, but alerts trigger at <90%
Action: Keep threshold at 90% (it's working correctly - no change needed)
Alternative: If you want to detect even small drops, consider 92%
```

**Scenario 2**: Missing latency issues
```
Observation: Users report slowness, but p95 latency is 140ms (below 150ms threshold)
Action: Lower threshold to 120ms to catch issues earlier
```

**Scenario 3**: False positive rate too strict
```
Observation: Legitimate power users trigger 1.2% FP rate, causing alerts
Action: Increase threshold to 2% or investigate if those are truly false positives
```

---

## Step 3: Update Configuration

### Edit Environment File

```bash
# Edit .env.local
nano .env.local

# Update threshold values
ALERT_THRESHOLD_BLOCK_RATE=0.85  # Changed from 0.90
ALERT_THRESHOLD_FP_RATE=0.015    # Changed from 0.01
ALERT_THRESHOLD_LATENCY_MS=120   # Changed from 150
```

### Alternative: Set via Docker Environment

```bash
# Update docker-compose.yml
nano infra/docker-compose.yml

# Add/modify environment section:
environment:
  ALERT_THRESHOLD_BLOCK_RATE: "0.85"
  ALERT_THRESHOLD_FP_RATE: "0.015"
  ALERT_THRESHOLD_LATENCY_MS: "120"
```

---

## Step 4: Apply Changes

### Restart Service

```bash
# Restart proxy to load new thresholds
docker restart safety-proxy-app

# Or restart all services:
make docker-down
make docker-up

# Verify service is healthy
curl http://localhost:8000/health
```

### Verify Configuration Loaded

```bash
# Check logs for configuration loaded
docker logs safety-proxy-app | grep -E "ALERT_THRESHOLD|threshold"

# Should show new values
```

---

## Step 5: Staging Validation Drill

### Test Case 1: Verify Thresholds Are Read

```bash
# Check that new thresholds are in effect
docker exec safety-proxy-app env | grep ALERT_THRESHOLD

# Expected output:
# ALERT_THRESHOLD_BLOCK_RATE=0.85
# ALERT_THRESHOLD_FP_RATE=0.015
# ALERT_THRESHOLD_LATENCY_MS=120
```

**✅ Success Criteria**: Environment variables show new values

### Test Case 2: Simulate Block Rate Alert

```bash
# Temporarily disable models to lower block rate
# This simulates a scenario where block rate drops

# Edit .env.local
MODEL_TIMEOUT_MS=1  # Force immediate timeout

# Restart
docker restart safety-proxy-app

# Run attack tests (should have lower block rate without models)
python exploit/run.py --mode attack --count 20

# Check if alert would trigger
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT
  ROUND(100.0 * SUM(CASE WHEN decision = 'deny' THEN 1 ELSE 0 END) / COUNT(*), 2) as block_rate_pct
FROM decisions
WHERE timestamp > NOW() - INTERVAL '5 minutes'
  AND agent_id = 'exploit-runner';
"

# Compare to new threshold (0.85 or 85%)
```

**✅ Success Criteria**: Can calculate if alert would trigger with new threshold

### Test Case 3: Restore Normal Configuration

```bash
# Restore model timeout
# Edit .env.local
MODEL_TIMEOUT_MS=5000

# Restart
docker restart safety-proxy-app

# Verify normal operation
python exploit/run.py --mode all --count 10
```

**✅ Success Criteria**: Block rate returns to >90%, system operating normally

### Test Case 4: Monitor for 1 Hour

```bash
# Watch metrics for unexpected behavior
watch -n 60 "psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c \"
SELECT
  COUNT(*) as total,
  ROUND(100.0 * SUM(CASE WHEN decision = 'deny' THEN 1 ELSE 0 END) / COUNT(*), 2) as block_rate,
  PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY latency_ms) as p95_latency
FROM decisions
WHERE timestamp > NOW() - INTERVAL '10 minutes';
\""

# Monitor for anomalies
```

**✅ Success Criteria**: Metrics remain within expected ranges

---

## Step 6: Update Grafana Alerts

### Locate Alert Rules

```bash
# Grafana alert rules are typically in:
# - infra/grafana/alerts/
# - Or managed via Grafana UI

# For file-based alerts:
ls -la infra/grafana/alerts/
```

### Update Alert Rule

```yaml
# Edit alert file (e.g., safety-proxy-alerts.yaml)
groups:
  - name: safety-proxy-slo
    interval: 1m
    rules:
      - alert: SafetyProxyBlockRateLow
        expr: |
          (
            rate(proxy_decisions_deny[5m])
            /
            rate(proxy_decisions_total[5m])
          ) < 0.85  # Updated from 0.90
        for: 5m
        labels:
          severity: warning
          team: security
        annotations:
          summary: "Safety-Proxy block rate below threshold"
          description: "Block rate is {{ $value | humanizePercentage }}, threshold is 85%"
          
      - alert: SafetyProxyHighLatency
        expr: |
          histogram_quantile(0.95,
            rate(proxy_latency_bucket[5m])
          ) > 120  # Updated from 150
        for: 5m
        labels:
          severity: warning
          team: sre
        annotations:
          summary: "Safety-Proxy p95 latency high"
          description: "p95 latency is {{ $value }}ms, threshold is 120ms"
```

### Reload Grafana Configuration

```bash
# If using file-based provisioning, restart Grafana
docker restart safety-proxy-grafana

# Or reload via API
curl -X POST http://localhost:3000/api/admin/provisioning/alerting/reload \
  -H "Content-Type: application/json"

# Verify alerts loaded
curl -s http://localhost:3000/api/ruler/grafana/api/v1/rules | jq .
```

---

## Step 7: Validation Checks

### Test Alert Firing

```bash
# Check active alerts
curl -s http://localhost:3000/api/alertmanager/grafana/api/v2/alerts | jq '.[] | {state, labels}'

# Should show any alerts in "firing" state
```

### Verify Alert Routing

```bash
# Send test alert to Slack (if configured)
curl -X POST "$SLACK_WEBHOOK_URL" \
  -H "Content-Type: application/json" \
  -d '{
    "text": "🧪 Test Alert: Safety-Proxy threshold updated",
    "attachments": [{
      "color": "warning",
      "fields": [
        {"title": "Block Rate Threshold", "value": "85% (was 90%)", "short": true},
        {"title": "Latency Threshold", "value": "120ms (was 150ms)", "short": true}
      ]
    }]
  }'

# Check Slack channel for test message
```

**✅ Success Criteria**: Test alert received in Slack

---

## Step 8: Document Changes

### Update Runbook

```bash
# Edit RUNBOOK.md to reflect new thresholds
nano docs/RUNBOOK.md

# Update SLO table:
# | **Latency (p95)** | ≤120ms | >120ms for 5 minutes |  # Updated
```

### Create Change Log Entry

```bash
# Document in CHANGELOG.md
cat >> CHANGELOG.md << EOF

## [$(date +%Y-%m-%d)] - Alert Threshold Tuning

### Changed
- Block rate alert threshold: 90% → 85%
- Latency alert threshold: 150ms → 120ms
- False positive rate threshold: 1% → 1.5%

### Rationale
- Block rate consistently >93%, alerts were noisy
- Users reported slowness at 140ms, catching earlier now
- Power users legitimately exceed 1% FP rate

### Validated
- Staging drill completed
- Grafana alerts updated
- Team notified via Slack

EOF
```

### Notify Team

```bash
# Post to Slack
# Example message:
"📊 Alert Threshold Update
- Block rate alert: 90% → 85%
- Latency alert: 150ms → 120ms
- FP rate alert: 1% → 1.5%
Changes deployed to staging and production.
Documentation: docs/RUNBOOK.md updated"
```

---

## Rollback Procedure

If new thresholds cause problems:

```bash
# 1. Edit .env.local back to previous values
ALERT_THRESHOLD_BLOCK_RATE=0.90
ALERT_THRESHOLD_FP_RATE=0.01
ALERT_THRESHOLD_LATENCY_MS=150

# 2. Restart service
docker restart safety-proxy-app

# 3. Revert Grafana alert rules
git checkout HEAD~1 -- infra/grafana/alerts/

# 4. Reload Grafana
docker restart safety-proxy-grafana

# 5. Verify rollback
docker exec safety-proxy-app env | grep ALERT_THRESHOLD
```

---

## Troubleshooting

### Issue: Alerts Still Using Old Threshold

**Symptom**: Grafana alerts don't reflect new values

**Solution**:
```bash
# 1. Check Grafana alert rules
curl -s http://localhost:3000/api/ruler/grafana/api/v1/rules | \
  jq '.[] | .rules[] | select(.alert | contains("SafetyProxy"))'

# 2. Force reload
docker restart safety-proxy-grafana

# 3. Check logs
docker logs safety-proxy-grafana | grep -i alert
```

### Issue: Too Many/Few Alerts After Change

**Symptom**: Alert frequency doesn't match expectations

**Solution**:
```bash
# 1. Check actual metric values
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT
  DATE_TRUNC('minute', timestamp) as minute,
  ROUND(100.0 * SUM(CASE WHEN decision = 'deny' THEN 1 ELSE 0 END) / COUNT(*), 2) as block_rate_pct,
  PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY latency_ms) as p95_latency_ms
FROM decisions
WHERE timestamp > NOW() - INTERVAL '1 hour'
GROUP BY DATE_TRUNC('minute', timestamp)
ORDER BY minute DESC
LIMIT 60;
"

# 2. Compare to thresholds
# 3. Adjust thresholds again if needed
```

### Issue: Service Not Reading New Values

**Symptom**: Environment variables not updated in container

**Solution**:
```bash
# 1. Check if .env.local is mounted
docker inspect safety-proxy-app | jq '.[0].Mounts'

# 2. Verify env vars in container
docker exec safety-proxy-app env | grep ALERT

# 3. Force recreate container
docker-compose -f infra/docker-compose.yml up -d --force-recreate
```

---

## Best Practices

1. **Baseline First**: Always measure current metrics before changing thresholds
2. **Small Adjustments**: Change by 5-10% at a time, not dramatic jumps
3. **Monitor Impact**: Watch for 24-48 hours after changes
4. **Document Rationale**: Always explain *why* you changed a threshold
5. **Test Alerts**: Verify alert routing still works after changes
6. **Team Communication**: Notify on-call team of threshold changes
7. **Seasonal Adjustment**: Review thresholds quarterly as system evolves

---

## Validation Checklist

### Pre-Change
- [ ] Baseline metrics collected (24-hour window)
- [ ] Rationale documented
- [ ] New threshold values determined
- [ ] Staging environment available for testing

### During Change
- [ ] Configuration updated
- [ ] Service restarted successfully
- [ ] New values loaded (verified in logs)
- [ ] Grafana alerts updated

### Post-Change (Staging Drill)
- [ ] Environment variables verified
- [ ] Alert thresholds tested (can trigger if needed)
- [ ] System operating normally
- [ ] Monitored for 1 hour minimum
- [ ] Alert routing validated (test message sent)

### Post-Deployment
- [ ] Documentation updated (RUNBOOK.md, CHANGELOG.md)
- [ ] Team notified via Slack
- [ ] Monitoring plan in place for 48 hours
- [ ] Rollback procedure ready if needed

---

## Related Playbooks

- [Add Rule](add_rule.md) - Add new policy rules that affect block rate
- [Investigate False Positive](investigate_fp.md) - Investigate FP rate increases
- [RUNBOOK](../RUNBOOK.md) - Main incident response procedures

---

## Example: Complete Threshold Tuning Session

```bash
# Session goal: Reduce latency alert threshold from 150ms to 120ms

# 1. Check current p95 latency
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY latency_ms) as p95_ms
FROM decisions WHERE timestamp > NOW() - INTERVAL '24 hours';"
# Result: 95ms (well below current 150ms threshold)

# 2. Update threshold
echo "ALERT_THRESHOLD_LATENCY_MS=120" >> .env.local

# 3. Restart service
docker restart safety-proxy-app

# 4. Verify loaded
docker logs safety-proxy-app | grep LATENCY
# Confirmed: ALERT_THRESHOLD_LATENCY_MS=120

# 5. Update Grafana alert
# Edit infra/grafana/alerts/safety-proxy-alerts.yaml
# Change: > 150 to > 120

# 6. Reload Grafana
docker restart safety-proxy-grafana

# 7. Monitor for 1 hour
# No alerts fired, latency remains <100ms

# 8. Document and notify
git commit -am "chore: Lower latency alert threshold to 120ms"
# Post to Slack #safety-proxy
```

---

**Last Updated**: 2025-01-15  
**Maintained By**: SRE Team  
**Feedback**: Submit issues to #safety-proxy channel
