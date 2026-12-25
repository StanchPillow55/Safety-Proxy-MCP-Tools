# Usage and billing

With Redis running, the proxy counts every call it evaluates, per tenant, agent and day (UTC).
Calls refused earlier (rate limit, allowlist, authentication) are not counted. Without Redis
nothing is counted and the usage endpoints answer 503.

`USAGE_TRACKING_ENABLED=false` turns it off. Counters are kept for 90 days.

## Prices

| Counted | Setting | Default |
|---------|---------|---------|
| Request | `PRICE_PER_REQUEST` | $0.001 |
| MB in and out | `PRICE_PER_MB` | $0.01 |
| Policy evaluation (one per request) | `PRICE_PER_POLICY_EVAL` | $0.0001 |
| Model inference (one per loaded model) | `PRICE_PER_MODEL_INFERENCE` | $0.01 |

These are placeholders. Example: 10,000 requests with both models and 1 GB of data cost
$10.00 + $10.24 + $1.00 + $200.00 = $221.24.

## Reports

The endpoints need the `admin` role (see [API.md](API.md)). `tenant_id` defaults to `default`.

```bash
curl 'localhost:8000/admin/usage/report?agent_id=agent-1&start_date=2026-12-01&end_date=2026-12-31'
```

The report has the total, the average per day and one entry per day with usage. Without dates it
covers the current month so far.

## Soft quotas

```bash
curl -X POST localhost:8000/admin/usage/quota -H 'Content-Type: application/json' \
  -d '{"agent_id": "agent-1", "max_requests_per_day": 10000, "max_cost_per_day": "50"}'

curl 'localhost:8000/admin/usage/quota/status?agent_id=agent-1'
```

Limits: `max_requests_per_day`, `max_bytes_per_day`, `max_cost_per_day`. The proxy logs a warning at
80%, 90% and 100% (`warning_threshold_pct`, `critical_threshold_pct`). It does **not** block calls;
the `hard_limit` field in the stored configuration has no effect.

## Reconciliation

```bash
python scripts/reconcile_usage.py --days 7
```

This compares the Redis counters with the decision log for each agent and complete day. It exits 1
if any pair differs by more than 1%, and 2 if Redis or the database cannot be read. Run it before
invoicing. Restarting Redis without persistence, or a failed audit write, shows up here.

## Prometheus

`safety_proxy_usage_requests_total`, `safety_proxy_usage_bytes_total`, `safety_proxy_usage_policy_evaluations_total`,
`safety_proxy_usage_model_inferences_total` and `safety_proxy_usage_latency_seconds_total`, labelled by tenant and agent.

Code: `proxy/quota.py`. Tests: `tests/test_quota.py`, which use an in-memory stand-in for Redis.
