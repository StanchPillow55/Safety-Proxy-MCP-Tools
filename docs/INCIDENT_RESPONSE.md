# Rebuilding an incident

For what to do first, see "An attack got through" in the [runbook](RUNBOOK.md). This page is about
finding out what happened.

| Source | Holds | Does not hold |
|--------|-------|---------------|
| `decisions` table | Every decision: time, tenant, agent, tool, operation, rules, scores, `trace_id` | Tool arguments |
| Traces (Tempo) | Steps and timing of one decision, policy hash | Tool arguments |
| Prometheus | Counts and rates by agent and tool | Single calls |

Calls refused by the allowlist, rate limit or authentication are only in the proxy's log.

## 1. Who and when

```sql
SELECT agent_id, tool, decision, count(*), min(timestamp), max(timestamp)
FROM decision_logs
WHERE timestamp > now() - interval '6 hours'
GROUP BY 1, 2, 3 ORDER BY 4 DESC;
```

`decision_logs` is a view for PostgreSQL. In SQLite, use `decisions` with `ts` and `allow`.

## 2. The sequence

```sql
SELECT timestamp, tool, operation, decision, rules_hit, risk_score, trace_id
FROM decision_logs
WHERE agent_id = '<agent>' AND timestamp BETWEEN '<from>' AND '<to>'
ORDER BY timestamp;
```

Look at what was *allowed* around the denials. The allowed calls had an effect.

## 3. One decision

In Grafana, choose Explore, Tempo, and search by attribute, for example
`{ span.agent.id = "<agent>" && span.decision.allow = false }`. The `trace_id` that the proxy
returns is an attribute of the span (`trace_id`), not Tempo's own trace ID.

## 4. Which rules were active

`policy_sha` in the decision identifies the policy files, and `git log -- policies proxy/dsl.py`
shows what changed. Compare the value with other decisions from the time.

## Keep the evidence

Decisions are deleted only by `scripts/ttl_job.py`. If you schedule it, pause it, and export the
rows:

```bash
psql "$DATABASE_URL" -c "\copy (SELECT * FROM decisions WHERE agent_id = '<agent>') TO incident.csv CSV HEADER"
```

`python scripts/incident_drill.py` rehearses this with invented data.
