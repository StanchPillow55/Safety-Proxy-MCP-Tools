# Dashboard

```bash
pip install -r ops_ui/requirements.txt
streamlit run dashboard/app.py          # from the repository root; http://localhost:8501
```

| Page | What it does |
|------|--------------|
| Dashboard | Recent decisions with filters, trace search, export, rule counts, latency, timeline |
| Demo Console | Sends example calls, or your own, to the proxy and shows the answer |
| Policy Editor | Runs a Python policy against test calls. It deploys nothing |
| Documentation | Short help |

| Setting | Default |
|---------|---------|
| `PROXY_URL` | `http://127.0.0.1:8000` |
| `DATABASE_URL` | `sqlite:///./decisions.db`, which is also the proxy's default. Use the proxy's value |

The Demo Console acts as the agent `demo_console`, whose tools are listed in
`config/agent_allowlists.yaml`. For its harmless examples to be allowed, the proxy needs models and
OPA, or the development settings in the main README.

Limits: there is no login, so do not put it on a network. Exports are written to the current folder.
The Policy Editor works only while the proxy runs without authentication on the same machine; the
dashboard sends no token.

Tests: `pytest tests/test_dashboard_smoke.py`.
