# Ops UI (Streamlit)

This folder contains a Streamlit-based operations UI for the Safety Proxy project.

How to run:

```powershell
cd ops_ui
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run streamlit_app.py
```

The UI reads decision data from the `DATABASE_URL` environment variable (defaults to sqlite:///../decisions.db).
