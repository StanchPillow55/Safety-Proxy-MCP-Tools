import json
import os
from typing import Optional

import httpx
import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy import create_engine, text

st.set_page_config(page_title="Ops UI - Safety Proxy", layout="wide")


@st.cache_resource
def get_engine(database_url: Optional[str] = None):
    database_url = database_url or os.getenv("DATABASE_URL", "sqlite:///./decisions.db")
    engine = create_engine(database_url)
    return engine


def query_decisions(engine, where_clause: str = "", params: dict = None, limit: int = 1000):
    params = params or {}
    sql = f"SELECT * FROM decisions {where_clause} ORDER BY ts DESC LIMIT :limit"
    with engine.connect() as conn:
        df = pd.read_sql_query(text(sql), conn, params={**params, "limit": limit})
    return df


def rules_hit_explode(df: pd.DataFrame) -> pd.DataFrame:
    # rules_hit stored as JSON array; make counts by day
    if df.empty:
        return pd.DataFrame()
    # SQLite returns JSON columns as text
    s = df["rules_hit"].apply(lambda x: json.loads(x) if isinstance(x, str) else x or [])
    exploded = s.explode().dropna()
    rules = exploded.value_counts().rename_axis("rule").reset_index(name="count")
    return rules


def latency_stats(df: pd.DataFrame):
    if df.empty or "latency_ms" not in df.columns:
        return None
    ser = pd.to_numeric(df["latency_ms"], errors="coerce").dropna()
    return {"p50": ser.quantile(0.5), "p95": ser.quantile(0.95), "hist": ser}


def fetch_trace(trace_id: str) -> dict:
    tempo = os.getenv("TEMPO_URL")
    if not tempo:
        return {"error": "TEMPO_URL not configured"}
    try:
        url = tempo.rstrip("/") + f"/api/traces/{trace_id}"
        with httpx.Client(timeout=5) as c:
            r = c.get(url)
            r.raise_for_status()
            return r.json()
    except Exception as e:
        return {"error": str(e)}


def main():
    st.title("Safety Proxy — Ops UI")

    engine = get_engine()
    st.sidebar.header("Filters")
    agent_id = st.sidebar.text_input("Agent ID")
    tool = st.sidebar.text_input("Tool")
    op = st.sidebar.text_input("Op")
    allow_opt = st.sidebar.selectbox("Allow", ["all", "allow", "deny"])
    limit = st.sidebar.number_input("Rows", min_value=10, max_value=10000, value=500)

    where_clauses = []
    params = {}
    if agent_id:
        where_clauses.append("agent_id = :agent_id")
        params["agent_id"] = agent_id
    if tool:
        where_clauses.append("tool = :tool")
        params["tool"] = tool
    if op:
        where_clauses.append("op = :op")
        params["op"] = op
    if allow_opt == "allow":
        where_clauses.append("allow")
    if allow_opt == "deny":
        where_clauses.append("NOT allow")

    where_clause = ""
    if where_clauses:
        where_clause = "WHERE " + " AND ".join(where_clauses)

    st.sidebar.markdown("---")
    if st.sidebar.button("Refresh"):
        st.rerun()

    df = query_decisions(engine, where_clause=where_clause, params=params, limit=limit)

    # Main layout
    st.header("Live Decisions")
    col1, col2 = st.columns([3, 1])

    with col1:
        st.subheader("Decisions table")
        st.dataframe(df)
        csv = df.to_csv(index=False)
        json_text = df.to_json(orient="records", date_format="iso")
        st.download_button("Export CSV", csv, file_name="decisions.csv", mime="text/csv")
        st.download_button(
            "Export JSON", json_text, file_name="decisions.json", mime="application/json"
        )

    with col2:
        st.subheader("Quick stats")
        stats = latency_stats(df)
        if stats:
            st.metric("p95 latency (ms)", f"{stats['p95']:.0f}")
            st.metric("p50 latency (ms)", f"{stats['p50']:.0f}")
        st.write("Rows:", len(df))

    # Rule hit heatmap (by count)
    st.subheader("Rule hits")
    rules = rules_hit_explode(df)
    if not rules.empty:
        fig = px.bar(rules, x="rule", y="count", title="Rule hit counts")
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("No rule hits in current view")

    # Latency histogram
    st.subheader("Latency distribution")
    if stats and not stats["hist"].empty:
        fig2 = px.histogram(stats["hist"], nbins=40, title="Latency ms")
        st.plotly_chart(fig2, use_container_width=True)
    else:
        st.info("No latency data")

    # Incident detail view
    st.header("Incident / Trace detail")
    trace_input = st.text_input("Trace ID for detail view")
    if trace_input:
        with st.spinner("Fetching trace..."):
            trace_data = fetch_trace(trace_input)
        if "error" in trace_data:
            st.error(trace_data["error"])
        else:
            st.json(trace_data)


if __name__ == "__main__":
    main()
