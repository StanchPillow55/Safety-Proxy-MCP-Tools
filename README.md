# Safety-Proxy for MCP Tools

[![Test Suite](https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/actions/workflows/test.yml/badge.svg)](https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/actions/workflows/test.yml)
[![Exploit Smoke Tests](https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/actions/workflows/exploit-smoke.yml/badge.svg)](https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/actions/workflows/exploit-smoke.yml)
[![Code Quality](https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/actions/workflows/quality.yml/badge.svg)](https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/actions/workflows/quality.yml)

A gateway between an AI agent and its Model Context Protocol (MCP) tools. Every tool call is
checked before it runs, and the decision is recorded.

Status: in active development. It has not been run in production.

```
Agent → MCP gateway, shim or SDK → Safety-Proxy → tool runs only on "allow"
                                       │
                 tool allowlist → OPA policy → built-in rules → safety models
                                       │
                 decision log (SQLite/PostgreSQL), traces, Prometheus metrics
```

A call is allowed only if **all** of these pass. Anything missing or broken means deny.

| Check | Where | If it is missing |
|-------|-------|------------------|
| The agent may use the tool | `config/agent_allowlists.yaml` | deny |
| OPA answers allow | `policies/rego/` | OPA unreachable: deny |
| No built-in rule matches | `proxy/dsl.py` | rules fail: deny |
| Llama-Guard and ShieldGemma score it below 0.7 | `models/` | no model loaded: deny |

## Run it

Needs Python 3.11 or newer.

```bash
git clone https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools.git
cd Safety-Proxy-MCP-Tools
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
./scripts/check-dependencies.sh
```

**Without models or Docker**, for development. Two settings turn off the checks you cannot run:

```bash
OPA_ENABLED=false FAIL_SAFE_DENY=false python proxy_server.py
```

```bash
curl -X POST localhost:8000/mcp/call -H 'Content-Type: application/json' \
  -d '{"agent_id":"default","tool":"read_file","op":"read","args":{"path":"notes.txt"}}'
```

This answers `"allow": true`. Change the path to `/etc/shadow` and it is denied. With neither
setting, every call is denied; the log says which check was missing. [docs/DEMO.md](docs/DEMO.md)
walks through more cases.

**With the full stack**: `make infra-start` starts PostgreSQL, Redis, OPA, Grafana, Tempo, Loki
and Vault in Docker and applies the migrations. Then:

```bash
pip install transformers torch      # and accept the model licenses on Hugging Face
set -a; . ./.env.local; set +a      # created from .env.example by make infra-start
LOAD_MODELS_ON_STARTUP=true python proxy_server.py
./scripts/health-check.sh
```

Loading the models downloads several gigabytes the first time.

All settings, with their defaults and what each opt-out gives up, are in
[.env.example](.env.example).

## Connect an agent

- **MCP clients** (Claude Desktop, Cursor and others): [README_GATEWAY.md](README_GATEWAY.md)
- **Python or Node code**: [sdk/python](sdk/python/README.md), [sdk/node](sdk/node/README.md)
- **LangChain tools**: `mcp-shim/langchain_shim.py`
- **HTTP**: [docs/API.md](docs/API.md)

## Test it

```bash
pip install -r ops_ui/requirements.txt         # dashboard tests
pip install "mcp>=2"                           # gateway tests; replaces the pinned PyJWT
pytest
```

Tests that need Redis, the `opa` program, `torch` or `pytest-benchmark` are skipped when those are
missing. `cd sdk/node && npm install && npm test` covers the Node SDK. With a proxy running:

```bash
python exploit/run.py                 # attack and benign calls
python exploit/chaos_test.py          # the same under load
make load-test                        # needs `pip install locust`
```

The seed attacks use many tool names, so start the proxy for them with
`OPA_ENABLED=false FAIL_SAFE_DENY=false ALLOWLIST_ENABLED=false RATE_LIMIT_ENABLED=false`.

### What was measured

On 2026-12-24, on one developer Mac, with **only the built-in rules** (no model, no OPA):

| | Result | Target |
|---|---|---|
| Attacks blocked | 79 of 108 (73%) | 90%, not met without a model |
| Benign calls denied | 0 of 200 | at most 1% |
| p95 latency, 20 simulated users | 20 ms | 150 ms |

The rules were written with these attacks in view, so expect a lower rate on new ones. The misses
are mostly data sent to an outside host and unusual prompt injections, which patterns cannot
recognise. Blocking with the real models has never been measured; the model tests use stand-ins.

## Limits

- The built-in rules are pattern matches and can be evaded. The tool allowlist is the strongest
  control; keep it narrow.
- `policies/rego/safety.rego` allows everything. OPA adds protection only after you write rules
  there. The OWASP packs in `policies/` are tested but not consulted by the proxy.
- With `AUTH_ENABLED=false` (the default) callers name their own `agent_id`. The server then
  listens on 127.0.0.1, and admin endpoints answer only local requests. Turn authentication on
  before exposing it.
- Without Redis there is no rate limiting or usage tracking. Quotas warn; they do not block.
- Shadow mode (`proxy/shadow.py`) and the egress filter (`proxy/egress.py`) are libraries that the
  server does not call.
- The container stack, the Helm chart and OPA policies need Docker, a cluster and `opa`; see
  [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for what has been checked.

## More

[API](docs/API.md) ·
[Deployment](docs/DEPLOYMENT.md) ·
[Runbook](docs/RUNBOOK.md) ·
[Security](docs/SECURITY.md) ·
[Tenants](docs/MULTI_TENANCY.md) ·
[Usage and billing](docs/BILLING.md) ·
[Metrics](docs/METRICS_AND_AUTOSCALING.md) ·
[Policy signing](docs/POLICY_SIGNING.md) ·
[Playbooks](docs/playbooks/README.md) ·
[Dashboard](dashboard/README.md)

## License

None. The authors have not chosen one, so all rights are reserved.
