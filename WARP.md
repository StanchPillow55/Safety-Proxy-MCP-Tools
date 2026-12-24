# Notes for coding agents

Start with [README.md](README.md). This file has only what you need to change the code.

| Path | What |
|------|------|
| `proxy/main.py` | HTTP API |
| `proxy/decision_engine.py`, `proxy/combiner.py` | How a decision is made |
| `proxy/dsl.py` | Built-in rules |
| `proxy/middleware/` | Authentication, allowlist, rate limits |
| `proxy/mcp_gateway.py` | MCP gateway |
| `models/` | Llama-Guard and ShieldGemma adapters, and the router that combines them |
| `mcp-shim/`, `sdk/` | Clients |
| `exploit/` | Attack and harmless calls |
| `infra/` | Compose, Helm, migrations, Grafana |

```bash
pytest                                  # before every commit
black . && ruff check .                 # versions are pinned in the quality workflow
```

- **Missing or failing checks deny.** A new way to allow a call needs a setting that is off by
  default, a line in `.env.example` marked `OPT-OUT`, and a test in `tests/test_strict_defaults.py`.
- A client runs a tool only on `allow: true`. Denials are HTTP 200.
- Never log arguments, tokens or connection strings.
- A new column needs a migration in `infra/alembic/versions` as well as the change in
  `proxy/models.py`.
- Put a number into the docs only if a run produced it, and say under which conditions.
