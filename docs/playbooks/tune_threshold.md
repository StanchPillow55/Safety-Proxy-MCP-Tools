# Change a threshold

| What | Where | Default |
|------|-------|---------|
| Model risk at which a call is denied | `RISK_THRESHOLD` | 0.7 |
| Time allowed for a model | `MODEL_TIMEOUT_MS` | see `.env.example` |
| Calls per agent | `RATE_LIMIT_RPM`, `RATE_LIMIT_BURST` | see `.env.example` |
| Alert on p95 latency, on many denials | `infra/grafana-provisioning/alerting/slo-alerts.yaml` | 150 ms, 100 in 5 minutes |
| Limits for merging | `.github/workflows/`, the options of `scripts/ci_assert.py` | |

`RISK_THRESHOLD` decides what gets through. Raising it allows more. The Llama-Guard scores are fixed
per category and start at 0.7, so 0.75 already lets a whole category (weapons) pass.

1. Measure first: `python exploit/run.py --report artifacts/before.json` against a proxy with your
   models.
2. Change the value in the environment and restart. For alerts, edit the file and restart Grafana.
3. Measure again and compare the block rate and the false positive rate. Keep the change only if
   both are acceptable.
4. To undo it, restore the old value and restart.
