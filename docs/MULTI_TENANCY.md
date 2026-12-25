# Tenants

One proxy can serve several customers. The API key in a request decides the tenant.

```bash
cp config/tenants.yaml.example config/tenants.yaml     # then replace the keys
export MULTI_TENANT_ENABLED=true
export TENANTS_CONFIG_PATH=config/tenants.yaml
```

```yaml
tenants:
  - tenant_id: acme-corp
    name: ACME Corporation
    api_keys: [<output of: openssl rand -hex 32>]
    rate_limit_rpm: 100
    rate_limit_burst: 20
    allowed_tools: [read_file, list_files]
```

```bash
curl -X POST localhost:8000/mcp/call -H 'X-API-Key: <key>' -H 'Content-Type: application/json' \
  -d '{"agent_id":"default","tool":"read_file","op":"read","args":{"path":"a.txt"}}'
```

## What a tenant changes

- **Access.** A missing or unknown key, or one of a tenant with `enabled: false`, gets 401.
- **Tools.** A tool must be on the tenant's `allowed_tools` *and* on the agent's list in
  `config/agent_allowlists.yaml`. Leaving `allowed_tools` out applies only the agent's list; an
  empty list allows nothing.
- **Rate limit.** Each tenant has its own limits, counted separately for each of its agents.
- **Records.** Decisions and usage counters carry `tenant_id`.

If the file is missing or invalid, no key is accepted.

## What it does not change

- `policy_bundle_path`, `policy_signing_key_path`, `max_requests_per_day` and `max_storage_mb` are
  read but not enforced. Every tenant is judged by the same policies.
- Decisions share one table. Filter on `tenant_id` in every query you write; nothing does it for
  you.
- The proxy reads the file at startup. Restart it after a change.
- The file holds the keys in plain text. Do not commit it.

The embedded MCP gateway serves one local user and ignores tenants.

Code: `proxy/tenancy.py`, `proxy/middleware/limits.py`. Tests: `tests/test_tenancy.py`.
