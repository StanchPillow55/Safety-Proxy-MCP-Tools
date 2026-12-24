# Grafana

`make docker-up` starts Grafana at http://localhost:3000, without login, with these dashboards:

- **SLO**: latency and decisions
- **Security metrics**: denied tools, rules, model risk, agents

They read the `decision_logs` view in PostgreSQL, so they need the migrations (the Compose stack
applies them) and a proxy with `DATABASE_URL` set to that database. A proxy on its default SQLite
file does not appear here; use [dashboard/](../../dashboard/README.md) for that.

Two alerts are defined in `infra/grafana-provisioning/alerting/slo-alerts.yaml`: p95 latency above
150 ms, and more than 100 denials in 5 minutes. They go to Slack if `SLACK_WEBHOOK_URL` was set
when Grafana started.

There is no panel for the share of attacks blocked or for false positives. Live traffic does not
say which calls are attacks; `python exploit/run.py` measures both with known calls.

`tests/integration/test_grafana_queries.py` runs every query against PostgreSQL. Loading the
dashboards and alerts in Grafana itself, and sending to Slack, have not been checked.

After editing a file, restart Grafana:
`docker compose -f infra/docker-compose.yml restart grafana`.
