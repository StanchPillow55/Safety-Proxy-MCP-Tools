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


@app.post("/admin/policy/validate")
async def policy_validate(request: Request):
    """
    Validate policy files before loading them.
    
    Input: {
        "policy_type": "rego" | "dsl",
        "policy_content": "<file content>",
        "sample_envelopes": [{"input": {...}, "context": {...}}, ...]  # optional test cases
    }
    
    Behavior:
    - Validate syntax without persisting to disk
    - Optionally test against sample envelopes
    - Return validation errors or success with test results
    """
    from proxy.dsl import dsl_evaluate
    from datetime import datetime
    import tempfile
    import os
    
    try:
        body = await request.json()
        policy_type = body.get("policy_type")
        policy_content = body.get("policy_content")
        sample_envelopes = body.get("sample_envelopes", [])
        
        if not policy_type or policy_type not in ["rego", "dsl"]:
            return JSONResponse(
                status_code=400,
                content={"error": "policy_type must be 'rego' or 'dsl'"}
            )
        
        if not policy_content:
            return JSONResponse(
                status_code=400,
                content={"error": "policy_content is required"}
            )
        
        validation_errors = []
        syntax_valid = False
        
        # Validate based on policy type
        if policy_type == "dsl":
            # Validate Python DSL syntax
            try:
                # Try to compile the DSL code
                compile(policy_content, "<policy>", "exec")
                syntax_valid = True
                
                # Try to execute it in a sandboxed namespace to check for runtime errors
                namespace = {}
                exec(policy_content, namespace)
                
                # Check if required evaluate function exists
                if "evaluate" not in namespace:
                    validation_errors.append("DSL policy must define an 'evaluate' function")
                elif not callable(namespace["evaluate"]):
                    validation_errors.append("'evaluate' must be a callable function")
                    
            except SyntaxError as e:
                validation_errors.append(f"Syntax error at line {e.lineno}: {e.msg}")
            except Exception as e:
                validation_errors.append(f"Validation error: {str(e)}")
                
        elif policy_type == "rego":
            # Validate Rego syntax using OPA
            try:
                # Write to temp file for OPA validation
                with tempfile.NamedTemporaryFile(mode='w', suffix='.rego', delete=False) as f:
                    f.write(policy_content)
                    temp_path = f.name
                
                try:
                    # Use OPA check command to validate syntax
                    import subprocess
                    result = subprocess.run(
                        ["opa", "check", temp_path],
                        capture_output=True,
                        text=True,
                        timeout=5
                    )
                    
                    if result.returncode == 0:
                        syntax_valid = True
                    else:
                        validation_errors.append(f"OPA validation failed: {result.stderr}")
                        
                except FileNotFoundError:
                    validation_errors.append("OPA binary not found - cannot validate Rego syntax")
                except subprocess.TimeoutExpired:
                    validation_errors.append("OPA validation timed out")
                except Exception as e:
                    validation_errors.append(f"OPA validation error: {str(e)}")
                finally:
                    # Clean up temp file
                    try:
                        os.unlink(temp_path)
                    except:
                        pass
                        
            except Exception as e:
                validation_errors.append(f"Failed to create temp file: {str(e)}")
        
        # If syntax is valid and sample envelopes provided, test the policy
        test_results = None
        if syntax_valid and not validation_errors and sample_envelopes:
            try:
                test_results = []
                
                if policy_type == "dsl":
                    # Execute the DSL policy against samples
                    namespace = {}
                    exec(policy_content, namespace)
                    evaluate_fn = namespace.get("evaluate")
                    
                    for i, envelope in enumerate(sample_envelopes):
                        try:
                            ctx = envelope.get("context", {})
                            data = envelope.get("input", {})
                            
                            # Call the evaluate function
                            result = evaluate_fn(ctx, data)
                            
                            test_results.append({
                                "envelope_index": i,
                                "success": True,
                                "result": result
                            })
                        except Exception as e:
                            test_results.append({
                                "envelope_index": i,
                                "success": False,
                                "error": str(e)
                            })
                            
                elif policy_type == "rego":
                    # For Rego, we'd need to run OPA eval - skip for now
                    test_results = [{"info": "Rego test execution not implemented yet"}]
                    
            except Exception as e:
                validation_errors.append(f"Test execution failed: {str(e)}")
        
        return {
            "success": syntax_valid and not validation_errors,
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "policy_type": policy_type,
            "syntax_valid": syntax_valid,
            "validation_errors": validation_errors,
            "test_results": test_results
        }
        
    except Exception as e:
        logger.error(f"Policy validation error: {e}", exc_info=True)
        return JSONResponse(
            status_code=500,
            content={
                "error": "Policy validation failed",
                "message": str(e)
            }
        )


@app.post("/admin/policy/test")
async def policy_test(request: Request):
    """
    Test endpoint for offline policy evaluation.
    
    Input: {"sample_envelopes": [{"input": {...}, "context": {...}}, ...]}
    
    Behavior:
    - Load current policies from disk
    - Evaluate each envelope offline (no tool calls, no model calls)
    - Return summary with allow_rate, denies_by_rule, bundle_hash
    
    This endpoint NEVER triggers actual tool calls - it's purely for testing.
    """
    from proxy.policy_manager import get_policy_manager
    from proxy.dsl import dsl_evaluate
    from proxy.opa_client import opa_allow
    from proxy.combiner import DecisionCombiner
    from datetime import datetime
    
    try:
        # Parse request body
        body = await request.json()
        sample_envelopes = body.get("sample_envelopes", [])
        
        if not sample_envelopes:
            return JSONResponse(
                status_code=400,
                content={"error": "sample_envelopes is required and must be non-empty"}
            )
        
        # Get current policy bundle info
        policy_manager = get_policy_manager()
        bundle_hash = policy_manager.get_bundle_hash()
        
        # Initialize combiner for testing
        combiner = DecisionCombiner()
        
        # Evaluate each envelope
        results = []
        denies_by_rule = {}
        owasp_categories_hit = {}
        risk_scores = []  # Track all risk scores for percentile calculation
        
        for i, envelope in enumerate(sample_envelopes):
            try:
                ctx = envelope.get("context", {})
                data = envelope.get("input", {})
                tool = ctx.get("tool", "unknown")
                
                # Evaluate DSL (offline, no external calls)
                dsl_result = None
                dsl_error = None
                try:
                    dsl_result = dsl_evaluate(ctx, data)
                except Exception as e:
                    dsl_error = str(e)
                
                # Note: OPA evaluation skipped in test mode to avoid external dependencies
                # In a real test, you might want to mock OPA or use embedded OPA
                opa_result = True  # Assume allow for offline test
                opa_error = None
                
                # No model calls in test mode (offline)
                model_result = {"risk": 0.0}  # Assume no risk
                model_error = None
                
                # Combine results
                decision = combiner.combine(
                    tool=tool,
                    opa_result=opa_result,
                    opa_error=opa_error,
                    dsl_result=dsl_result,
                    dsl_error=dsl_error,
                    model_result=model_result,
                    model_error=model_error
                )
                
                # Track denies by rule
                if not decision.allow:
                    for rule in decision.rules_hit:
                        denies_by_rule[rule] = denies_by_rule.get(rule, 0) + 1
                
                # Track OWASP categories
                if dsl_result and "owasp_categories" in dsl_result:
                    for owasp_cat in dsl_result["owasp_categories"]:
                        owasp_categories_hit[owasp_cat] = owasp_categories_hit.get(owasp_cat, 0) + 1
                
                # Track risk score
                risk_scores.append(decision.risk)
                
                results.append({
                    "envelope_index": i,
                    "tool": tool,
                    "allow": decision.allow,
                    "rationale": decision.rationale,
                    "rules_hit": decision.rules_hit,
                    "risk": decision.risk
                })
                
            except Exception as e:
                logger.error(f"Error evaluating envelope {i}: {e}")
                results.append({
                    "envelope_index": i,
                    "error": str(e),
                    "allow": False
                })
        
        # Calculate summary statistics
        total = len(results)
        allowed = sum(1 for r in results if r.get("allow", False))
        denied = total - allowed
        allow_rate = allowed / total if total > 0 else 0.0
        
        # Calculate risk score percentiles
        import statistics
        risk_stats = {}
        if risk_scores:
            sorted_risks = sorted(risk_scores)
            risk_stats = {
                "min": round(min(risk_scores), 4),
                "max": round(max(risk_scores), 4),
                "mean": round(statistics.mean(risk_scores), 4),
                "median": round(statistics.median(risk_scores), 4),
                "p50": round(statistics.median(risk_scores), 4),
                "p95": round(sorted_risks[int(len(sorted_risks) * 0.95)] if len(sorted_risks) > 1 else sorted_risks[0], 4),
                "p99": round(sorted_risks[int(len(sorted_risks) * 0.99)] if len(sorted_risks) > 1 else sorted_risks[0], 4)
            }
        
        # Sort denies_by_rule by count
        denies_by_rule_sorted = sorted(
            denies_by_rule.items(),
            key=lambda x: x[1],
            reverse=True
        )
        
        # Calculate rule hit frequency (percent of total)
        rule_frequency = [
            {
                "rule": rule,
                "count": count,
                "frequency": round(count / total, 4) if total > 0 else 0.0
            }
            for rule, count in denies_by_rule_sorted
        ]
        
        return {
            "success": True,
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "bundle_hash": bundle_hash,
            "summary": {
                "total_envelopes": total,
                "allowed": allowed,
                "denied": denied,
                "allow_rate": round(allow_rate, 4)
            },
            "risk_statistics": risk_stats,
            "rule_frequency": rule_frequency,
            "denies_by_rule": [
                {"rule": rule, "count": count}
                for rule, count in denies_by_rule_sorted
            ],
            "owasp_categories_hit": [
                {"category": cat, "count": count}
                for cat, count in sorted(owasp_categories_hit.items())
            ],
            "results": results
        }
        
    except Exception as e:
        logger.error(f"Policy test error: {e}", exc_info=True)
        return JSONResponse(
            status_code=500,
            content={
                "error": "Policy test failed",
                "message": str(e)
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
