# Investigate a false positive

A harmless call was denied. Ask for its `trace_id`, or for the agent, tool and time.

1. **Find the decision.** Search the trace ID in the [dashboard](../../dashboard/README.md), or:
   ```sql
   SELECT ts, agent_id, tool, op, rules_hit, scores FROM decisions WHERE trace_id = '<id>';
   ```
   No row means it was refused earlier: HTTP 401 (token or tenant key), 403 (allowlist), 413 (size)
   or 429 (rate limit).

2. **See who denied it.**

   | You see | It was |
   |---------|--------|
   | `rules_hit` is not empty | A built-in rule with that name in `proxy/dsl.py` |
   | `rules_hit` is empty, `scores.model` is 1 | No model, or the model failed. See the [runbook](../RUNBOOK.md) |
   | `rules_hit` is empty, `scores.model` is 0.7 or more | A safety model |
   | Neither | OPA, or an unreachable OPA |

3. **Reproduce it.** Arguments are not stored, so you need them from the caller:
   ```bash
   curl -X POST localhost:8000/mcp/call -H 'Content-Type: application/json' \
     -d '{"agent_id": "default", "tool": "<tool>", "op": "<op>", "args": {}}'
   ```

4. **Fix the cause.** Narrow the pattern, and add the call to `tests/test_dsl.py` and
   `exploit/seeds/benign.jsonl`. For a model, see [tune_threshold.md](tune_threshold.md). Do not turn
   a check off for everyone to fix one call.

5. **Check both directions.** `pytest tests/test_dsl.py`, then `python exploit/run.py`: no harmless
   call denied, and no fewer attacks blocked than before.
