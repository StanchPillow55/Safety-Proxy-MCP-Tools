# Metrics and autoscaling

`GET /metrics` serves Prometheus metrics. No Prometheus is included; the Compose stack's Grafana
reads the decision log in PostgreSQL instead (see
[infra/grafana/README.md](../infra/grafana/README.md)).

## Metrics

All names start with `safety_proxy_`.

| Metric | Labels | Meaning |
|--------|--------|---------|
| `requests_total` | status, decision, agent_id, tool, operation | Decisions, and requests that failed with a 5xx |
| `request_duration_seconds` | status, decision, tool | Time to decide |
| `requests_in_flight` | | Decisions being made now |
| `risk_score` | decision, agent_id | Combined model risk |
| `policy_duration_seconds` | policy_type, result | Time in OPA and in the built-in rules |
| `policy_hits_total` | policy_type, rule_name, result | Built-in rules that matched |
| `model_duration_seconds` | model_name, status | Inference time |
| `model_score` | model_name, category | Risk from each model |
| `model_errors_total` | model_name, error_type | Models that raised an error |
| `circuit_breaker_state`, `circuit_breaker_trips_total` | breaker_name | See [CIRCUIT_BREAKERS.md](CIRCUIT_BREAKERS.md) |
| `redis_status` | | 1 if Redis answered at startup |
| `usage_*_total` | tenant_id, agent_id | See [BILLING.md](BILLING.md) |

Calls refused before a decision (allowlist, rate limit, authentication, invalid requests) are not
counted. `errors_total`, `decisions_total`, `db_connections` and `policy_bundle` are defined but
nothing sets them.

`agent_id` and `tool` come from callers. Without authentication a caller can create any number of
label values.

Useful queries:

```promql
# Share of calls denied
sum(rate(safety_proxy_requests_total{decision="deny"}[5m])) / sum(rate(safety_proxy_requests_total[5m]))

# p95 decision time
histogram_quantile(0.95, sum by (le) (rate(safety_proxy_request_duration_seconds_bucket[5m])))

# Rules that match most
topk(10, sum by (rule_name) (increase(safety_proxy_policy_hits_total[1h])))
```

## Targets

| | Target |
|---|---|
| p95 decision time | 150 ms |
| 5xx answers | below 0.5% |
| Requests per second | 1000 |

The README has what was measured: p95 20 ms at 64 requests per second on one machine, without
models. 1000 requests per second has not been tested.

## Autoscaling

The Helm chart scales between 3 and 10 pods on CPU (70%) and memory (80%). Both can mislead when
models are loaded, because the weights alone take most of the memory; raise the memory target or
remove it.

It can also scale on latency, request rate and error rate (`autoscaling.customMetrics.enabled`).
That needs Prometheus and the Prometheus Adapter, with adapter rules that produce the metric names
in `infra/helm/templates/hpa.yaml`. Neither kind of scaling has been tried on a cluster.
