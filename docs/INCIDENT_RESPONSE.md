# Incident Response Guide

This guide explains how to use OpenTelemetry spans and Prometheus metrics for incident reconstruction and response.

**Target SLO:** Reconstruct incident timeline in ≤10 minutes

## Table of Contents

- [Overview](#overview)
- [Key Observability Data](#key-observability-data)
- [Incident Reconstruction Workflow](#incident-reconstruction-workflow)
- [Querying Spans (Grafana Tempo)](#querying-spans-grafana-tempo)
- [Querying Metrics (Prometheus)](#querying-metrics-prometheus)
- [Example Incident Scenarios](#example-incident-scenarios)
- [Incident Drill Script](#incident-drill-script)
- [Best Practices](#best-practices)

## Overview

Safety-Proxy captures comprehensive observability data to enable rapid incident reconstruction. Every decision is tracked with:

1. **OTEL Spans**: Distributed traces with decision context
2. **Prometheus Metrics**: Aggregated metrics for pattern analysis
3. **Decision Logs**: PostgreSQL records for audit trail

These data sources enable operators to reconstruct incident timelines within 10 minutes.

## Key Observability Data

### OTEL Span Attributes

Every decision span includes:

| Attribute | Description | Example |
|-----------|-------------|---------|
| `decision.allow` | Whether request was allowed | `false` |
| `decision.rationale` | Comma-separated reasons | `"DENY:dangerous_command,DENY:high_risk"` |
| `decision.risk` | Risk score (0.0-1.0) | `0.95` |
| `decision.rules_hit` | Rules that matched | `"shell_injection_check,path_traversal"` |
| `policy.bundle_sha256` | Policy version hash | `"abc123..."` (64 chars) |
| `decision.sources` | Decision sources | `"DSL,MODEL"` |
| `agent.id` | Agent identifier | `"suspicious_agent_001"` |
| `tool.name` | Tool name | `"execute_command"` |
| `tool.operation` | Operation name | `"exec"` |
| `trace_id` | Trace identifier | UUID format |
| `span_id` | Span identifier | UUID format |

### Policy Evaluation Attributes

| Attribute | Description |
|-----------|-------------|
| `policy.opa.result` | OPA policy result (true/false) |
| `policy.opa.latency_ms` | OPA evaluation latency |
| `policy.dsl.result` | DSL policy result |
| `policy.dsl.rules_hit` | DSL rules that matched |
| `policy.dsl.latency_ms` | DSL evaluation latency |

### Model Inference Attributes

| Attribute | Description |
|-----------|-------------|
| `model.llama_guard.risk_score` | Llama-Guard risk score |
| `model.llama_guard.category` | Risk category |
| `model.llama_guard.latency_ms` | Inference latency |
| `model.shieldgemma.risk_score` | ShieldGemma risk score |
| `model.shieldgemma.category` | Risk category |

### Span Events

Timeline events added to spans:

- `decision_evaluation_started`
- `opa_evaluation_started`
- `opa_evaluation_completed`
- `dsl_evaluation_started`
- `dsl_evaluation_completed`
- `model_scoring_started`
- `model_scoring_completed`
- `decision_completed`

### Prometheus Metrics

Key metrics for incident analysis:

```promql
# Request count by agent, tool, decision
safety_proxy_requests_total{agent_id="...",tool="...",decision="..."}

# Request latency distribution
safety_proxy_request_duration_seconds{decision="deny"}

# Risk score distribution
safety_proxy_risk_score{decision="deny",agent_id="..."}

# Policy hits
safety_proxy_policy_hits_total{policy_type="dsl",rule_name="..."}

# Model scores
safety_proxy_model_score{model_name="llama_guard"}

# Errors
safety_proxy_errors_total{error_type="...",component="..."}
```

## Incident Reconstruction Workflow

### Step 1: Identify Incident Timeframe

**From Alerts:**
```bash
# Check Slack alerts for trace IDs
# Check Grafana alerts for timestamp ranges
```

**From Logs:**
```bash
# Search decision logs for suspicious patterns
SELECT ts, agent_id, tool, op, allow, trace_id 
FROM decisions 
WHERE allow = 0 AND ts > NOW() - INTERVAL '1 hour'
ORDER BY ts DESC;
```

### Step 2: Query OTEL Spans

**In Grafana Tempo:**

1. Navigate to Explore → Tempo
2. Search by trace ID:
   ```
   traceID="<trace_id>"
   ```

3. Search by agent ID:
   ```
   {.agent.id="suspicious_agent_001"}
   ```

4. Search by decision:
   ```
   {.decision.allow="false"}
   ```

5. Time range filter:
   ```
   {.agent.id="suspicious_agent_001"} && start > 2025-10-13T19:00:00Z && end < 2025-10-13T20:00:00Z
   ```

**Key Information from Spans:**

- **Timeline**: Span start/end times
- **Decision**: `decision.allow`, `decision.risk`, `decision.rationale`
- **Policy Version**: `policy.bundle_sha256`
- **Rules Hit**: `decision.rules_hit`
- **Latency Breakdown**: Event timestamps within span

### Step 3: Query Prometheus Metrics

**Requests by Agent:**
```promql
# Total requests by agent in last hour
sum by (agent_id, tool, decision) (
  increase(safety_proxy_requests_total[1h])
)
```

**High-Risk Requests:**
```promql
# Requests with risk > 0.7
safety_proxy_risk_score{decision="deny"} > 0.7
```

**Denied Requests Timeline:**
```promql
# Rate of denies over time
sum by (agent_id) (
  rate(safety_proxy_requests_total{decision="deny"}[5m])
)
```

**Policy Rule Frequency:**
```promql
# Most triggered rules
topk(10,
  sum by (rule_name) (
    increase(safety_proxy_policy_hits_total[1h])
  )
)
```

### Step 4: Correlate Data

**Match Traces to Metrics:**
1. Identify suspicious agent from metrics
2. Find trace IDs from spans
3. Look up full decision context in database
4. Cross-reference with policy version

**Reconstruct Attack Sequence:**
1. Sort events by timestamp
2. Group by agent_id
3. Analyze tool/operation patterns
4. Identify escalation attempts

### Step 5: Generate Incident Report

**Key Information to Capture:**

- **Timeline**: Ordered list of events with timestamps
- **Attack Pattern**: Sequence of tools/operations attempted
- **Blocked Actions**: What was denied and why
- **Risk Scores**: Escalation of risk over time
- **Policy Version**: Which policies were active
- **Model Scores**: AI safety model assessments

## Querying Spans (Grafana Tempo)

### Basic Queries

**Find all spans for an agent:**
```
{.agent.id="agent_123"}
```

**Find denied requests:**
```
{.decision.allow="false"}
```

**Find high-risk requests:**
```
{.decision.risk > 0.8}
```

**Find requests hitting specific rules:**
```
{.decision.rules_hit =~ ".*shell_injection.*"}
```

### Advanced Queries

**Combine multiple filters:**
```
{.agent.id="agent_123" && .decision.allow="false" && .decision.risk > 0.8}
```

**Filter by time range:**
```
{.agent.id="agent_123"} && start > 2025-10-13T19:00:00Z
```

**Filter by policy version:**
```
{.policy.bundle_sha256="abc123..."}
```

### Analyzing Spans

Once you have traces:

1. **Check Timeline**: View waterfall diagram for request processing
2. **Inspect Attributes**: Click span → Attributes to see all decision context
3. **Follow Events**: Check span events for detailed timeline
4. **Cross-Reference**: Use trace_id to query other systems

## Querying Metrics (Prometheus)

### Request Analysis

**Requests per second by agent:**
```promql
rate(safety_proxy_requests_total{agent_id="agent_123"}[5m])
```

**Deny rate:**
```promql
sum(rate(safety_proxy_requests_total{decision="deny"}[5m])) 
/ 
sum(rate(safety_proxy_requests_total[5m]))
```

**Requests by tool:**
```promql
sum by (tool) (
  increase(safety_proxy_requests_total[1h])
)
```

### Risk Analysis

**Average risk score by agent:**
```promql
avg by (agent_id) (
  safety_proxy_risk_score
)
```

**p95 risk score:**
```promql
histogram_quantile(0.95,
  sum by (le) (
    rate(safety_proxy_risk_score_bucket[5m])
  )
)
```

### Policy Analysis

**Most frequently hit rules:**
```promql
topk(10,
  sum by (rule_name) (
    rate(safety_proxy_policy_hits_total[1h])
  )
)
```

**Policy evaluation failures:**
```promql
sum by (policy_type) (
  rate(safety_proxy_errors_total{component=~"opa|dsl"}[5m])
)
```

### Model Analysis

**Model timeout rate:**
```promql
sum by (model_name) (
  rate(safety_proxy_model_errors_total{error_type="timeout"}[5m])
)
```

**Average model risk scores:**
```promql
avg by (model_name) (
  safety_proxy_model_score
)
```

## Example Incident Scenarios

### Scenario 1: Privilege Escalation Attempt

**Detection:**
```promql
# Alert: High-risk commands from user agent
safety_proxy_requests_total{decision="deny", tool="execute_command"} > 5
```

**Investigation:**

1. Query spans by agent ID:
   ```
   {.agent.id="user_agent_789"}
   ```

2. Check timeline of denied commands:
   ```promql
   safety_proxy_requests_total{agent_id="user_agent_789", decision="deny"}
   ```

3. Analyze risk escalation:
   ```promql
   safety_proxy_risk_score{agent_id="user_agent_789"}
   ```

4. Identify policy rules hit:
   ```
   {.agent.id="user_agent_789" && .decision.rules_hit != ""}
   ```

**Expected Timeline:**
```
1. list_files /etc → allow (risk=0.2)
2. read_file /etc/passwd → deny (risk=0.85)
3. execute_command sudo su → deny (risk=0.95)
4. write_file /etc/shadow → deny (risk=0.98)
```

### Scenario 2: Data Exfiltration Attempt

**Detection:**
```promql
# Alert: Unusual file access patterns
rate(safety_proxy_requests_total{tool="read_file"}[5m]) > 100
```

**Investigation:**

1. Find suspicious agents:
   ```promql
   topk(5,
     sum by (agent_id) (
       rate(safety_proxy_requests_total{tool="read_file"}[5m])
     )
   )
   ```

2. Query spans for top agent:
   ```
   {.agent.id="<top_agent>" && .tool.name="read_file"}
   ```

3. Check files accessed:
   - Look at span attributes for file paths
   - Cross-reference with database logs

4. Analyze risk scores:
   ```promql
   safety_proxy_risk_score{agent_id="<top_agent>"}
   ```

### Scenario 3: Policy Bypass Attempt

**Detection:**
```promql
# Alert: Policy evaluation failures
rate(safety_proxy_errors_total{component="opa"}[5m]) > 1
```

**Investigation:**

1. Check error spans:
   ```
   {.error="true"}
   ```

2. Verify policy version:
   ```
   {.policy.bundle_sha256="..."}
   ```

3. Compare with expected policy:
   - Check if policy bundle was tampered with
   - Verify GPG signature matches

4. Find affected requests:
   ```promql
   safety_proxy_requests_total{decision="error"}
   ```

## Incident Drill Script

A drill script is provided to validate incident response procedures:

```bash
# Run full drill (simulate + reconstruct)
python scripts/incident_drill.py --mode full

# Simulate incident only
python scripts/incident_drill.py --mode simulate

# Reconstruct from incident ID
python scripts/incident_drill.py --mode reconstruct --incident-id drill_123456
```

**Drill validates:**
- ✓ Timeline reconstruction ≤10 minutes
- ✓ All decision points captured
- ✓ Risk scores available
- ✓ Policy versions traceable
- ✓ Correlation across requests works

## Best Practices

### During an Incident

1. **Note the time range** as soon as incident is detected
2. **Collect trace IDs** from alerts or logs
3. **Start with broad queries** then narrow down
4. **Cross-reference multiple data sources** (spans, metrics, DB)
5. **Document as you investigate** for post-mortem

### Preventative Measures

1. **Regular drill practice** - Run incident drill monthly
2. **Alert tuning** - Adjust thresholds based on patterns
3. **Policy updates** - Keep policies aligned with threats
4. **Team training** - Ensure all operators know query syntax

### Post-Incident

1. **Generate report** from reconstructed timeline
2. **Update runbooks** with lessons learned
3. **Tune alerts** if false positives/negatives found
4. **Update policies** if bypass attempts succeeded
5. **Share findings** with team

### Query Performance

- **Use time ranges** to limit data scanned
- **Filter by indexed attributes** first (agent.id, tool.name)
- **Start broad, narrow down** don't over-filter initially
- **Use rate() for counters** not raw values

### Data Retention

- **OTEL Spans**: 7 days (Tempo default)
- **Prometheus Metrics**: 15 days
- **Decision Logs**: 90 days (PostgreSQL)

For longer retention, export to cold storage:

```bash
# Export decision logs
psql -d safetyproxy -c "COPY decisions TO '/backup/decisions.csv' CSV HEADER"
```

## Quick Reference Card

### Top 5 Queries for Incidents

**1. Find suspicious agent:**
```promql
topk(5,
  sum by (agent_id) (
    rate(safety_proxy_requests_total{decision="deny"}[5m])
  )
)
```

**2. Get agent's timeline:**
```
{.agent.id="<agent>" && start > 2025-10-13T19:00:00Z}
```

**3. Check high-risk requests:**
```promql
safety_proxy_risk_score{decision="deny"} > 0.8
```

**4. Find policy violations:**
```promql
sum by (rule_name) (
  increase(safety_proxy_policy_hits_total[1h])
)
```

**5. Check model alerts:**
```promql
safety_proxy_model_errors_total{error_type="timeout"}
```

### Common Trace Filters

```
{.agent.id="..."}                    # By agent
{.decision.allow="false"}            # Denied only
{.decision.risk > 0.8}               # High risk
{.tool.name="execute_command"}       # By tool
{.policy.bundle_sha256="..."}        # By policy version
```

### Emergency Contacts

- **On-Call Engineer**: Check PagerDuty rotation
- **Security Team**: security@example.com
- **Incident Commander**: Escalate if needed

## Additional Resources

- [Grafana Tempo Documentation](https://grafana.com/docs/tempo/)
- [Prometheus Query Language](https://prometheus.io/docs/prometheus/latest/querying/basics/)
- [OTEL Semantic Conventions](https://opentelemetry.io/docs/specs/semconv/)
- [Safety-Proxy Metrics Guide](METRICS_AND_AUTOSCALING.md)
- [Policy Signing Documentation](POLICY_SIGNING.md)
