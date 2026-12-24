# HTTP API

The proxy listens on `http://127.0.0.1:8000`. With `AUTH_ENABLED=true`, send
`Authorization: Bearer <JWT>`. With `MULTI_TENANT_ENABLED=true`, also send `X-API-Key`.

| Endpoint | Purpose |
|----------|---------|
| `POST /mcp/call`, `POST /v1/invoke` | Decide on one tool call (two names for the same thing) |
| `GET /healthz` | The process is up |
| `GET /readyz` | Dependencies are usable; 503 when a required one is not |
| `GET /metrics` | Prometheus metrics |
| `POST /admin/policy/test` | Run the built-in rules on sample calls |
| `POST /admin/policy/validate` | Check a new policy before deploying it |
| `GET /admin/usage/report` | Usage and estimated cost of one agent |
| `POST /admin/usage/quota` | Set an agent's soft quota |
| `GET /admin/usage/quota/status` | Today's usage against the quota |

## Deciding on a call

```json
{"agent_id": "default", "tool": "read_file", "op": "read", "args": {"path": "notes.txt"}}
```

The nested form `{"input": {...}, "context": {"agent_id", "tool", "op"}}` is accepted too.

The proxy decides; it does not run the tool. **Run the tool only if `allow` is `true`.** A policy
denial is a normal HTTP 200 answer:

```json
{
  "allow": false,
  "decision": "deny",
  "rationale": ["DSL:deny"],
  "reason": "DSL:deny",
  "rules_hit": ["workspace:system_path"],
  "risk": 0.5,
  "trace_id": "5a079843-d83e-4bad-999f-36d216b987dc",
  "latency_ms": 0,
  "sources": ["DSL"],
  "error": false
}
```

(Also returned: `span_id`, `policy_bundle_sha256`, `error_category`, `error_message`.)

Other answers never mean allow: 401 no valid token or API key, 403 the agent or tenant may not use
the tool, 413 body too large, 422 malformed request, 429 rate limit, 500 internal error.

Rationales that mean something was missing rather than dangerous:

| Rationale | Cause | Setting that turns the check off |
|-----------|-------|----------------------------------|
| `MODEL:no_safety_model_loaded_deny_by_default` | No model loaded | `FAIL_SAFE_DENY=false` |
| `MODEL:input_not_scored_deny_by_default` | The model had no text to judge | `FAIL_SAFE_DENY=false` |
| `ERROR:no_policy_evaluated_deny_by_default` | Neither OPA nor the rules ran | `ALLOW_WITHOUT_POLICY=true` |
| `ERROR:policy_signature_invalid` | Policy files do not match their signature | `ENABLE_SIGNATURE_VERIFICATION=false` |
| `OPA:deny` with nothing else | OPA denied, or cannot be reached | `OPA_ENABLED=false` |

`schemas/mcp_v1.json` describes the v1 envelopes; `tests/test_contract.py` checks samples of them.
The decision above has more fields than that schema.

## Admin endpoints

They need the `admin` role. While authentication is off, they answer only requests from this
machine, and POSTs must be `application/json`.

`/admin/policy/validate` **runs the Python policy it is given**, so treat access to it as access to
the server.

```bash
curl -X POST localhost:8000/admin/policy/test \
  -H 'Content-Type: application/json' -d @tests/fixtures/sample_envelopes.json

curl -X POST localhost:8000/admin/policy/validate -H 'Content-Type: application/json' -d '{
  "policy_type": "dsl",
  "policy_content": "def evaluate(context, data):\n    return {\"deny\": \"/etc\" in data.get(\"path\", \"\")}",
  "sample_envelopes": [{"context": {"tool": "read_file"}, "input": {"path": "/etc/passwd"}}]
}'
```

`policy_type` is `dsl` or `rego`; `rego` needs the `opa` program on the server. Validating does not
deploy anything.

The usage endpoints are described in [BILLING.md](BILLING.md).
