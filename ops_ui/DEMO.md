# Ops UI Demo

Saved queries (examples) — put these into the filter sidebar to reproduce demos.

1) High severity denies last 24h

WHERE allow = 0 AND json_extract(rules_hit, '$') IS NOT NULL

2) Top rule hits (last 7 days)

WHERE ts >= datetime('now', '-7 days')

3) Latency regressions (p95 > 100ms)

WHERE latency_ms > 100

Running against Postgres / Loki / Tempo

- Set `DATABASE_URL` to your Postgres datasource (e.g. postgres://user:pass@localhost:5432/db)
- Set `TEMPO_URL` to your Tempo instance (e.g. http://localhost:3100)
- Loki is used externally by Grafana — this UI expects traces from Tempo and decisions from Postgres.
