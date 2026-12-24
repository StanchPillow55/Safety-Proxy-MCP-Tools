# Add a rule

First ask whether the tool is needed at all. Taking it out of the agent's list in
`config/agent_allowlists.yaml` is stronger than any pattern.

## A built-in rule (Python)

Rules in `proxy/dsl.py` always run, without OPA. Text patterns go into one of the rule lists:

```python
SECRETS_RULES = [
    ...,
    {
        "id": "secrets:example_token",
        "field": "input.text",
        "regex": r"\bextok_[A-Za-z0-9]{32}\b",
        "severity": "high",
        "description": "Example service token",
        "owasp": "LLM06",
    },
]
```

High-severity prompt injection, secret and PII rules are applied to every argument, not only `text`.
Checks that depend on the kind of argument (path, URL, command, query) belong in `_check_arguments`.

Add a call that must be denied *and* a similar harmless one to `tests/test_dsl.py`, then:

```bash
pytest tests/test_dsl.py
python exploit/run.py --mode benign      # needs a running proxy; expect 0 denied
```

## An OPA rule (Rego)

The proxy asks OPA for `data.safety.allow` and passes `input.context` (`agent_id`, `tool`, `op`) and
`input.input` (the arguments). The shipped `policies/rego/safety.rego` always allows; add conditions
there:

```rego
package safety

default allow := true

allow := false {
    input.context.tool == "write_file"
    startswith(input.input.path, "/srv/shared/")
}
```

```bash
opa check policies/rego/safety.rego
echo '{"context": {"tool": "write_file"}, "input": {"path": "/srv/shared/a"}}' > /tmp/call.json
opa eval -d policies/rego/safety.rego -i /tmp/call.json data.safety.allow      # false
docker compose -f infra/docker-compose.yml restart opa
```

This example uses the syntax of OPA 0.70, the version in the Compose file. It has not been run here,
because `opa` was not installed. Files in other packages, such as the OWASP pack, have no effect on
decisions unless `safety.allow` refers to them.

If policies are signed, sign again: [POLICY_SIGNING.md](../POLICY_SIGNING.md).

## After deploying

Watch for unexpected denials:

```sql
SELECT rules_hit, tool, count(*) FROM decision_logs
WHERE decision = 'deny' AND timestamp > now() - interval '1 hour'
GROUP BY 1, 2 ORDER BY 3 DESC;
```

To undo it, revert the commit and restart.
