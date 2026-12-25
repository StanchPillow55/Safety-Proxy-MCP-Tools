# Runbook

## Look first

```bash
./scripts/health-check.sh             # or: ./scripts/health-check.sh http://host:8000
make docker-ps
make docker-logs
```

`health-check.sh` prints one line per dependency and exits 0 (ready), 1 (not ready) or 2 (no
answer). Before a first start, `./scripts/check-dependencies.sh` lists what the machine lacks.

## Every call is denied

That is the design when a check is missing. The answer's `rationale` says which one:

| `rationale` | Do |
|-------------|----|
| `MODEL:no_safety_model_loaded_deny_by_default` | Load the models (`LOAD_MODELS_ON_STARTUP=true`), or accept policies alone with `FAIL_SAFE_DENY=false`. If only one model is loaded, turn the other off (`LLAMA_GUARD_ENABLED` or `SHIELDGEMMA_ENABLED`) |
| `OPA:deny`, no `rules_hit` | Is OPA up? `curl localhost:8181/health`. After repeated failures a circuit breaker denies for a while; see [CIRCUIT_BREAKERS.md](CIRCUIT_BREAKERS.md) |
| `ERROR:no_policy_evaluated_deny_by_default` | Both OPA and the rules failed or are off; the log has the error |
| HTTP 403 "not in the allowlist" | Add the tool to the agent in `config/agent_allowlists.yaml` and restart |
| HTTP 401 | Token or tenant key |

## One good call is denied

Follow [playbooks/investigate_fp.md](playbooks/investigate_fp.md).

## An attack got through

1. Stop the agent, or take its tools away in `config/agent_allowlists.yaml` and restart.
   `allowed_tools: []` allows nothing.
2. Find what it did:
   ```sql
   SELECT ts, tool, op, allow, rules_hit, scores, trace_id
   FROM decisions WHERE agent_id = '<agent>' ORDER BY ts DESC LIMIT 100;
   ```
   Arguments are not stored. The trace has the timing and the rule results; the tool's own logs
   have the arguments.
3. Check that no opt-out is set: `env | grep -E 'FAIL_SAFE_DENY|ALLOW|OPA_ENABLED|AUTH_ENABLED'`.
4. Add a rule ([playbooks/add_rule.md](playbooks/add_rule.md)) and the attack to
   `exploit/seeds/attacks.jsonl`.

[INCIDENT_RESPONSE.md](INCIDENT_RESPONSE.md) has queries for rebuilding the timeline.

## Slow answers

Model inference dominates; the rules take a few milliseconds.

- `curl localhost:8000/metrics | grep duration` shows where the time goes.
- `MODEL_TIMEOUT_MS` bounds a model call. A timeout counts as a denial, so lowering it causes more
  denials.
- `MODEL_DEVICE=cuda` or `mps`, or more replicas. Each worker process loads its own models.

## A dependency is down

| Down | Effect | Do |
|------|--------|----|
| Database | Decisions still work, but are **not recorded**; `/readyz` fails | `docker compose -f infra/docker-compose.yml restart postgres`; look for "Failed to write decision" |
| Redis | No rate limits, no usage counts | Restart Redis, then the proxy: it connects only at startup |
| OPA | Everything is denied | Restart OPA |
| Tempo | No traces | Nothing urgent |

## Database

```bash
alembic current
alembic upgrade head
alembic downgrade -1                    # take a backup first
docker compose -f infra/docker-compose.yml exec -T postgres \
  pg_dump -U safetyproxy safetyproxy > backup.sql
```

Without `DATABASE_URL`, the proxy creates `./decisions.db` itself.

`python scripts/ttl_job.py --dry-run` shows how many decisions are older than `RETENTION_TTL_DAYS`
(90); without `--dry-run` it deletes them. Schedule it yourself. To delete everything about one
request, call `delete_by_trace_id` in `proxy/retention.py`.

## Roll back

A release: deploy the previous image tag, or `helm rollback <release>`. A rule: `git revert` the
commit and redeploy. Afterwards run `./scripts/health-check.sh` and `python exploit/run.py`.

## Practise

`python scripts/incident_drill.py` creates a burst of suspicious decisions and rehearses finding them
again.
