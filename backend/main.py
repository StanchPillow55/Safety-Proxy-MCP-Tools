# app/main.py
import time
from typing import Any, Optional
from fastapi import FastAPI
from pydantic import BaseModel, Field
from backend.decision_engine import evaluate_request

app = FastAPI(title="Safety Proxy (Base)", version="0.0.1")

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

@app.get("/healthz")
def healthz():
    return {"ok": True}

@app.get("/readyz")
def readyz():
    return {"ready": True}

@app.post("/mcp/call", response_model=DecisionOut)
def mcp_call(payload: MCPCallIn):
    t0 = time.time()
    dec = evaluate_request(payload)
    return {
        "allow": dec["allow"],
        "rationale": dec["rationale"],
        "rules_hit": dec["rules_hit"],
        "latency_ms": int((time.time() - t0) * 1000),
    }
