# Integration tests

```bash
pytest -m integration
```

| Test file | Needs | Without it |
|-----------|-------|------------|
| `test_limits_integration.py` | Redis at `REDIS_URL` (default `redis://localhost:6379/0`) | The Redis tests are skipped |
| `test_grafana_queries.py` | `DATABASE_URL` naming an empty or migrated PostgreSQL | Skipped |
| `test_mcp_gateway_integration.py` | The `mcp` package | Fails to import |

`make docker-up` starts Redis and PostgreSQL. The PostgreSQL tests create tables, so do not point them
at a database you need.
