# app/main.py
import time
from typing import Any, Optional
from fastapi import FastAPI, Request
from pydantic import BaseModel, Field
from proxy.decision_engine import evaluate_request
from proxy.telemetry import init_otel, tracer
from proxy.db import init_db

app = FastAPI(title="Safety Proxy (Base)", version="0.1.0")


class MCPContext(BaseModel):
    agent_id: str
    tool: str
    op: str
    rules: dict[str, Any] = Field(default_factory=dict)


class MCPCallIn(BaseModel):
    request_id: Optional[str] = None
    input: dict[str, Any]
    context: MCPContext


class DecisionOut(BaseModel):
    allow: bool
    rationale: list[str]
    rules_hit: list[str]
    latency_ms: int


@app.on_event("startup")
def startup():
    init_otel()
    init_db()


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/readyz")
def readyz():
    # simple readiness: DB available (init_db created tables)
    return {"ready": True}


@app.get("/internal/db-info")
def internal_db_info():
    """Internal endpoint used by the Ops UI to locate the database.

    NOTE: This endpoint is for local/dev use only. It returns the DATABASE_URL so the UI
    can connect to the same DB the proxy uses. Do not expose in production.
    """
    from proxy.db import get_database_url, has_table

    return {"database_url": get_database_url(), "tables_created": has_table("decisions")}


@app.post("/mcp/call", response_model=DecisionOut)
def mcp_call(payload: MCPCallIn, request: Request):
    t0 = time.time()
    # start a server span
    with tracer.start_as_current_span("mcp.call") as span:
        span.set_attribute("agent.id", payload.context.agent_id)
        span.set_attribute("tool", payload.context.tool)
        span.set_attribute("op", payload.context.op)
        dec = evaluate_request(payload)
        span.set_attribute("decision.allow", dec.get("allow", False))
        for i, r in enumerate(dec.get("rules_hit", [])):
            span.set_attribute(f"rule.{i}", r)

    return {
        "allow": dec["allow"],
        "rationale": dec["rationale"],
        "rules_hit": dec["rules_hit"],
        "latency_ms": int((time.time() - t0) * 1000),
    }
