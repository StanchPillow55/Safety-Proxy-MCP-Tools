# app/main.py
"""FastAPI Proxy - MCP Safety Proxy with OPA, DSL, and Model integration."""

import time
import logging
from typing import Any, Optional, List
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, validator
from proxy.decision_engine import evaluate_request
from proxy.telemetry import init_otel, tracer
from proxy.db import init_db

logger = logging.getLogger(__name__)

app = FastAPI(
    title="Safety Proxy",
    version="1.0.0",
    description="MCP Safety Proxy with policy-as-code and AI safety models"
)


class MCPContext(BaseModel):
    """MCP request context."""
    agent_id: str = Field(..., description="Agent identifier")
    tool: str = Field(..., description="Tool name")
    op: str = Field(..., description="Operation name")
    rules: dict[str, Any] = Field(default_factory=dict, description="Additional context rules")
    
    @validator('agent_id', 'tool', 'op')
    def not_empty(cls, v):
        if not v or not v.strip():
            raise ValueError("Field cannot be empty")
        return v


class MCPCallIn(BaseModel):
    """MCP call request payload."""
    request_id: Optional[str] = Field(None, description="Optional request identifier")
    input: dict[str, Any] = Field(..., description="Tool input data")
    context: MCPContext = Field(..., description="Request context")


class DecisionOut(BaseModel):
    """Decision response."""
    allow: bool = Field(..., description="Whether to allow the request")
    rationale: List[str] = Field(..., description="Decision rationale")
    rules_hit: List[str] = Field(..., description="Rules that matched")
    risk: float = Field(..., description="Risk score (0-1)")
    trace_id: str = Field(..., description="Trace ID for observability")
    span_id: str = Field(..., description="Span ID for observability")
    policy_bundle_sha256: str = Field(..., description="SHA256 of policy bundle")
    latency_ms: int = Field(..., description="Total processing latency")
    sources: Optional[List[str]] = Field(None, description="Decision sources (OPA/DSL/MODEL)")


class HealthResponse(BaseModel):
    """Health check response."""
    ok: bool
    status: str = "healthy"
    timestamp: str


class ReadyResponse(BaseModel):
    """Readiness check response."""
    ready: bool
    services: dict[str, bool] = Field(default_factory=dict)


@app.on_event("startup")
async def startup():
    """Initialize services on startup."""
    logger.info("Safety Proxy starting up...")
    
    try:
        init_otel()
        logger.info("OpenTelemetry initialized")
    except Exception as e:
        logger.warning(f"Failed to initialize OTEL: {e}")
    
    try:
        init_db()
        logger.info("Database initialized")
    except Exception as e:
        logger.error(f"Failed to initialize database: {e}")
    
    logger.info("Safety Proxy startup complete")


@app.on_event("shutdown")
async def shutdown():
    """Cleanup on shutdown."""
    logger.info("Safety Proxy shutting down...")


@app.get("/healthz", response_model=HealthResponse)
async def healthz():
    """Health check endpoint."""
    from datetime import datetime
    return {
        "ok": True,
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat() + "Z"
    }


@app.get("/readyz", response_model=ReadyResponse)
async def readyz():
    """Readiness check endpoint."""
    services = {}
    
    # Check database
    try:
        from proxy.db import get_session
        db = get_session()
        db.execute("SELECT 1")
        db.close()
        services["database"] = True
    except Exception as e:
        logger.warning(f"Database not ready: {e}")
        services["database"] = False
    
    # Check if all services are ready
    all_ready = all(services.values())
    
    return {
        "ready": all_ready,
        "services": services
    }


@app.get("/internal/db-info")
def internal_db_info():
    """Internal endpoint used by the Ops UI to locate the database.

    NOTE: This endpoint is for local/dev use only. It returns the DATABASE_URL so the UI
    can connect to the same DB the proxy uses. Do not expose in production.
    """
    from proxy.db import get_database_url, has_table

    return {"database_url": get_database_url(), "tables_created": has_table("decisions")}


@app.post("/mcp/call", response_model=DecisionOut)
async def mcp_call(payload: MCPCallIn, request: Request):
    """
    MCP call endpoint - evaluates safety and returns decision.
    
    Pipeline:
    1. Validate MCP envelope (Pydantic)
    2. Evaluate OPA policies
    3. Evaluate DSL rules
    4. Call safety_router (model scoring)
    5. Combine with fail-safe logic
    6. Persist decision
    7. Return decision with trace info
    """
    t0 = time.time()
    
    try:
        # Start OTEL span
        if tracer:
            with tracer.start_as_current_span("mcp.call") as span:
                span.set_attribute("agent.id", payload.context.agent_id)
                span.set_attribute("tool", payload.context.tool)
                span.set_attribute("op", payload.context.op)
                if payload.request_id:
                    span.set_attribute("request.id", payload.request_id)
                
                # Evaluate request
                dec = evaluate_request(payload, span_context=span)
                
                # Set span attributes
                span.set_attribute("decision.allow", dec.get("allow", False))
                span.set_attribute("decision.risk", dec.get("risk", 0.0))
                span.set_attribute("trace.id", dec.get("trace_id", "unknown"))
                
                for i, r in enumerate(dec.get("rules_hit", [])):
                    span.set_attribute(f"rule.{i}", r)
        else:
            # No tracer available
            dec = evaluate_request(payload)
        
        # Calculate total latency
        latency_ms = int((time.time() - t0) * 1000)
        
        # Log decision
        logger.info(
            f"Decision: allow={dec['allow']}, "
            f"risk={dec['risk']:.2f}, "
            f"latency={latency_ms}ms, "
            f"trace_id={dec.get('trace_id')}"
        )
        
        return {
            "allow": dec["allow"],
            "rationale": dec["rationale"],
            "rules_hit": dec["rules_hit"],
            "risk": dec["risk"],
            "trace_id": dec["trace_id"],
            "span_id": dec["span_id"],
            "policy_bundle_sha256": dec["policy_bundle_sha256"],
            "latency_ms": latency_ms,
            "sources": dec.get("sources", [])
        }
        
    except Exception as e:
        logger.error(f"MCP call error: {e}", exc_info=True)
        
        # Return fail-safe deny
        latency_ms = int((time.time() - t0) * 1000)
        
        return JSONResponse(
            status_code=500,
            content={
                "allow": False,
                "rationale": [f"ERROR:server_error({str(e)[:100]})"],
                "rules_hit": [],
                "risk": 1.0,
                "trace_id": "error",
                "span_id": "error",
                "policy_bundle_sha256": "error",
                "latency_ms": latency_ms,
                "sources": ["ERROR_DENY"]
            }
        )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Global exception handler for unhandled errors."""
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    
    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal server error",
            "message": str(exc)[:200]
        }
    )
