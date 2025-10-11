# RUNBOOK

## Running the service locally

1. Create a python virtualenv and install requirements (from repo root):

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

2. Start OPA (local) and load policies from `policies/rego`:

```powershell
# run OPA with local bundle dir
opa run --server --watch --set=decision_logs.console=true
```

3. Run the FastAPI app:

```powershell
uvicorn proxy.main:app --reload --port 8000
```

## OPA query templates

Query the allow decision directly:

curl -X POST http://localhost:8181/v1/data/safety/allow -d '{"input": {"context": {...}, "input": {...}}}'

## DB queries

SELECT * FROM decisions ORDER BY ts DESC LIMIT 20;