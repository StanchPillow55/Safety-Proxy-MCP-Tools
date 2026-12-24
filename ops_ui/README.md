# Ops UI

One page with recent decisions, rule counts and latency. [dashboard/](../dashboard/README.md) shows
the same and more; this one can also fetch a trace from Tempo.

```bash
pip install -r ops_ui/requirements.txt
streamlit run ops_ui/streamlit_app.py
```

Run it from the repository root. It reads `DATABASE_URL` (default `sqlite:///./decisions.db`, the
proxy's own default) and, for traces, `TEMPO_URL`. It has no login; keep it on your machine.
