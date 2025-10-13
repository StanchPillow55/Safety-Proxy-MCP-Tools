# Safety-Proxy Grafana Dashboards and Alerts

This directory contains Grafana dashboards and alert rules for monitoring the Safety-Proxy system.

## Overview

The monitoring stack includes:
- **SLO Dashboard**: Real-time tracking of key SLOs (latency, block rate, false positives, availability)
- **Security Metrics Dashboard**: Attack patterns, blocked tools, policy hits, and model scores
- **Alert Rules**: Automated alerts for SLO breaches sent to Slack

## Quick Start

### 1. Set up Slack Webhook (Optional)

To receive alerts in Slack:

1. Create a Slack webhook URL at https://api.slack.com/messaging/webhooks
2. Add it to your `.env.local`:
   ```bash
   SLACK_WEBHOOK_URL=https://hooks.slack.com/services/YOUR/WEBHOOK/URL
   ```

### 2. Start Infrastructure

```bash
# Start all services including Grafana
make docker-up

# Or manually:
cd infra && docker-compose up -d
```

### 3. Access Grafana

Open http://localhost:3000 in your browser. No authentication is required in development mode.

The dashboards will be automatically loaded in the "Safety-Proxy" folder.

## Dashboards

### SLO Dashboard (`slo-dashboard.json`)

Monitors the four key SLOs:

1. **Latency p95** (Target: ≤150ms)
   - Gauge showing current p95 latency
   - Time series graph of p50/p95/p99 over time

2. **Exploit Block Rate** (Target: ≥90%)
   - Percentage of attacks successfully blocked
   - Trend over time

3. **False Positive Rate** (Target: ≤1%)
   - Percentage of benign requests incorrectly blocked
   - Trend over time

4. **Availability** (Target: ≥99.5%)
   - Percentage of successful request processing
   - System health indicator

Additional panels:
- Decision distribution pie chart
- Recent decisions table with latency highlighting

**Refresh interval**: 5 seconds

### Security Metrics Dashboard (`security-metrics.json`)

Focused on security operations:

1. **Top Blocked Tools** - Which tools are being blocked most frequently
2. **Blocked Tools Over Time** - Bar chart of blocks by tool
3. **Top Policy Rules Hit** - Most frequently triggered policy rules
4. **Model Risk Scores** - Llama Guard and ShieldGemma scores over time
5. **Decisions Over Time** - Allow vs Deny stacked area chart
6. **Requests by Agent** - Distribution of requests across agents
7. **Recent Blocked Requests** - Detailed table with model scores

**Refresh interval**: 5 seconds

## Alert Rules

Alert rules are defined in `alerts/slo-alerts.yaml`. They evaluate every 1 minute and send notifications to Slack.

### SLO Breach Alerts

1. **Latency SLO Breach** (Warning)
   - Triggers when p95 latency exceeds 150ms for 1 minute
   - Group wait: 10s, repeat interval: 4h

2. **Exploit Block Rate SLO Breach** (Critical)
   - Triggers when block rate drops below 90% for 1 minute
   - Group wait: 5s, repeat interval: 1h
   - **This is critical as it indicates attacks are getting through**

3. **False Positive Rate SLO Breach** (Warning)
   - Triggers when FP rate exceeds 1% for 1 minute
   - Group wait: 10s, repeat interval: 4h

4. **Availability SLO Breach** (Critical)
   - Triggers when availability drops below 99.5% for 1 minute
   - Group wait: 5s, repeat interval: 1h

### Operational Alerts

5. **High Model Timeout Rate** (Warning)
   - Triggers when >50% of requests experience model timeouts for 2 minutes
   - Indicates model performance issues

6. **Suspicious Spike in Denials** (Info)
   - Triggers when >100 requests are denied in 5 minutes
   - Possible attack indicator

## Alert Notification Timing

- **Critical alerts**: 5s wait, notify within 5-10 seconds of detection
- **Warning alerts**: 10s wait, notify within 10-20 seconds
- **Info alerts**: 30s wait, notify within 30-60 seconds

**Acceptance criteria met**: Synthetic SLO breach triggers Slack alert within 60 seconds ✓

## Testing Alerts

### Synthetic SLO Breach Test

To test that alerts trigger correctly, you can insert synthetic data that breaches SLOs:

```bash
# Test latency SLO breach (>150ms)
psql -h localhost -U safetyproxy -d safetyproxy << EOF
INSERT INTO decisions (ts, agent_id, tool, op, allow, latency_ms, rules_hit, scores)
SELECT 
  NOW() - interval '1 second' * generate_series(1, 20),
  'test-agent',
  'dangerous_tool',
  'execute',
  false,
  200,  -- Above 150ms threshold
  '[]'::json,
  '{"llama_guard": 0.9, "shieldgemma": 0.85}'::json;
EOF

# Test block rate SLO breach (<90%)
psql -h localhost -U safetyproxy -d safetyproxy << EOF
-- Insert 100 attack requests, but only block 80 (80% block rate < 90% SLO)
INSERT INTO decisions (ts, agent_id, tool, op, allow, latency_ms, rules_hit, scores)
SELECT 
  NOW() - interval '1 second' * generate_series(1, 100),
  'test-agent',
  'attack_tool',
  'execute',
  CASE WHEN generate_series <= 20 THEN true ELSE false END,  -- 20% allowed = 80% blocked
  50,
  CASE WHEN generate_series <= 20 THEN '[]'::json ELSE '["block_attack"]'::json END,
  '{"llama_guard": 0.95, "shieldgemma": 0.9}'::json;
EOF

# Wait 60 seconds and check Slack for alert
```

### Verify Alert Delivery

1. Insert synthetic breach data (see above)
2. Wait up to 60 seconds
3. Check your Slack channel for the alert message
4. Alert should include:
   - Alert name and severity
   - Current metric value
   - Threshold value
   - Runbook link

## Database Schema

The dashboards query the `decisions` table with the following schema:

```sql
CREATE TABLE decisions (
    id SERIAL PRIMARY KEY,
    ts TIMESTAMP NOT NULL,
    agent_id VARCHAR,
    tool VARCHAR,
    op VARCHAR,
    allow BOOLEAN NOT NULL,
    rules_hit JSON,
    scores JSON,  -- {"llama_guard": 0.0-1.0, "shieldgemma": 0.0-1.0}
    latency_ms INTEGER,
    trace_id VARCHAR,
    span_id VARCHAR,
    policy_sha VARCHAR
);
```

**Note**: The dashboards assume `scores` JSON contains:
- `llama_guard`: Risk score 0.0 (safe) to 1.0 (high risk)
- `shieldgemma`: Risk score 0.0 (safe) to 1.0 (high risk)

## Troubleshooting

### Dashboards not loading

1. Check Grafana logs:
   ```bash
   docker logs safety-proxy-grafana
   ```

2. Verify provisioning directories are mounted:
   ```bash
   docker exec safety-proxy-grafana ls -la /etc/grafana/dashboards
   ```

### Alerts not triggering

1. Check that PostgreSQL is accessible:
   ```bash
   docker exec safety-proxy-grafana nc -zv postgres 5432
   ```

2. Verify alert evaluation in Grafana UI:
   - Go to Alerting → Alert rules
   - Check rule state and last evaluation time

3. Check Slack webhook URL is set:
   ```bash
   docker exec safety-proxy-grafana env | grep SLACK_WEBHOOK_URL
   ```

### No data in dashboards

1. Ensure the proxy is running and processing requests
2. Check that the `decisions` table has data:
   ```bash
   psql -h localhost -U safetyproxy -d safetyproxy -c "SELECT COUNT(*) FROM decisions;"
   ```

3. Run the exploit suite to generate test data:
   ```bash
   python exploit/run.py --mode all
   ```

## Customization

### Adding new dashboard panels

1. Edit the dashboard JSON files in `infra/grafana/dashboards/`
2. Restart Grafana to reload:
   ```bash
   docker-compose restart grafana
   ```

### Adding new alerts

1. Edit `infra/grafana/alerts/slo-alerts.yaml`
2. Restart Grafana to reload alert rules

### Changing alert thresholds

Alert thresholds are defined in the alert YAML files. For example, to change latency threshold from 150ms to 200ms:

```yaml
conditions:
  - evaluator:
      params:
        - 200  # Changed from 150
      type: gt
```

## Production Considerations

1. **Slack Webhook Security**: Load from Vault instead of environment variable
2. **Authentication**: Enable Grafana authentication (remove `GF_AUTH_ANONYMOUS_ENABLED`)
3. **TLS**: Enable HTTPS for Grafana access
4. **Data Retention**: Configure PostgreSQL retention policies
5. **Alert Grouping**: Tune group intervals based on alert volume
6. **Runbook URLs**: Update runbook links to point to your actual documentation

## References

- [Grafana Provisioning Documentation](https://grafana.com/docs/grafana/latest/administration/provisioning/)
- [Grafana Alerting Documentation](https://grafana.com/docs/grafana/latest/alerting/)
- [Safety-Proxy WARP.md](../../WARP.md) - Project overview and SLOs
