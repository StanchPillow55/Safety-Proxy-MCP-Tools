# app/main.py
"""FastAPI Proxy - MCP Safety Proxy with OPA, DSL, and Model integration."""

import json
import logging
import time
from datetime import date
from decimal import Decimal
from typing import Any, List, Optional, Union

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, validator

from proxy.config import get_limits_config
from proxy.db import init_db
from proxy.decision_engine import evaluate_request, get_safety_router, load_models_if_configured
from proxy.metrics import get_content_type, get_metrics, init_metrics, track_request
from proxy.middleware.auth import AuthMiddleware, User, get_current_user, require_role
from proxy.middleware.limits import LimitsMiddleware, tool_denied_response
from proxy.quota import QuotaConfig, UsageTracker, get_usage_tracker, record_usage
from proxy.telemetry import init_otel, tracer
from proxy.tenancy import get_tenant_manager, set_current_tenant

logger = logging.getLogger(__name__)

app = FastAPI(
    title="Safety Proxy",
    version="1.0.0",
    description="MCP Safety Proxy with policy-as-code and AI safety models",
)

# Add middlewares (order matters: first added = outermost layer)
# Limits middleware runs first (body size, rate limiting, allowlists)
app.add_middleware(LimitsMiddleware)
# Authentication middleware runs after limits
app.add_middleware(AuthMiddleware)


class MCPContext(BaseModel):
    """MCP request context."""

    agent_id: str = Field(..., description="Agent identifier")
    tool: str = Field(..., description="Tool name")
    op: str = Field(..., description="Operation name")
    rules: dict[str, Any] = Field(default_factory=dict, description="Additional context rules")

    @validator("agent_id", "tool", "op")
    def not_empty(cls, v):
        if not v or not v.strip():
            raise ValueError("Field cannot be empty")
        return v


class MCPCallIn(BaseModel):
    """MCP call request payload (nested envelope format)."""

    request_id: Optional[str] = Field(None, description="Optional request identifier")
    input: dict[str, Any] = Field(..., description="Tool input data")
    context: MCPContext = Field(..., description="Request context")


class MCPRequestV1(BaseModel):
    """Flat MCP v1 request format from schemas/mcp_v1.json."""

    ts: Optional[str] = Field(None, description="Request timestamp")
    agent_id: str = Field(..., description="Agent identifier")
    tool: str = Field(..., description="Tool name")
    op: str = Field(..., description="Operation name")
    args: dict[str, Any] = Field(default_factory=dict, description="Tool arguments")
    user_ctx: Optional[dict[str, Any]] = Field(None, description="User/agent context")
    trace_id: Optional[str] = Field(None, description="Optional trace ID")
    span_id: Optional[str] = Field(None, description="Optional span ID")


class DecisionOut(BaseModel):
    """Decision response conforming to both internal DecisionOut and schemas/mcp_v1.json."""

    allow: bool = Field(..., description="Whether to allow the request")
    decision: str = Field("allow", description="Allow or deny string ('allow'|'deny')")
    rationale: List[str] = Field(..., description="Decision rationale")
    reason: Optional[str] = Field(None, description="Rationale as one line, when denied")
    rules_hit: List[str] = Field(..., description="Rules that matched")
    risk: float = Field(..., description="Risk score (0-1)")
    trace_id: str = Field(..., description="Trace ID for observability")
    span_id: str = Field(..., description="Span ID for observability")
    policy_bundle_sha256: str = Field(..., description="SHA256 of policy bundle")
    latency_ms: int = Field(..., description="Total processing latency")
    sources: Optional[List[str]] = Field(None, description="Decision sources (OPA/DSL/MODEL)")
    error: bool = Field(False, description="Whether an error occurred")
    error_category: Optional[str] = Field(None, description="Error category if applicable")
    error_message: Optional[str] = Field(None, description="Error message if applicable")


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
        init_metrics()
        logger.info("Prometheus metrics initialized")
    except Exception as e:
        logger.warning(f"Failed to initialize metrics: {e}")

    try:
        init_db()
        logger.info("Database initialized")
    except Exception as e:
        logger.error(f"Failed to initialize database: {e}")

    load_models_if_configured()
    get_usage_tracker()  # Connect now: a missing Redis would otherwise stall the first calls

    logger.info("Safety Proxy startup complete")


@app.on_event("shutdown")
async def shutdown():
    """Cleanup on shutdown."""
    logger.info("Safety Proxy shutting down...")


@app.get("/healthz", response_model=HealthResponse)
async def healthz():
    """Health check endpoint - basic liveness check.

    Returns 200 if process is alive and responding.
    Does not check dependencies.
    """
    from proxy.health import check_health

    return check_health()


@app.get("/readyz")
async def readyz():
    """Readiness check endpoint - comprehensive dependency checks.

    Checks critical dependencies:
    - Database (required)
    - OPA policy engine (required)
    - Safety models (degraded ok)
    - Redis (optional)
    - Vault (optional)

    Returns 200 if ready, 503 if not ready.
    """
    from fastapi.responses import JSONResponse

    from proxy.health import check_readiness

    result = check_readiness()
    status_code = 200 if result["ready"] else 503

    return JSONResponse(content=result, status_code=status_code)


@app.get("/metrics")
async def metrics():
    """Prometheus metrics endpoint.

    Exposes metrics for scraping by Prometheus, including:
    - Request counts and latencies
    - Decision outcomes and risk scores
    - Policy and model evaluation metrics
    - System resource usage

    This endpoint is used by Prometheus for monitoring and by the HPA for autoscaling.
    """
    from fastapi.responses import Response

    metrics_data = get_metrics()
    return Response(content=metrics_data, media_type=get_content_type())


@app.get("/internal/db-info")
def internal_db_info():
    """Internal endpoint used by the Ops UI to locate the database.

    NOTE: This endpoint is for local/dev use only. It returns the DATABASE_URL so the UI
    can connect to the same DB the proxy uses. Do not expose in production.
    """
    from proxy.db import get_database_url, has_table

    return {"database_url": get_database_url(), "tables_created": has_table("decisions")}


def admin_access(request: Request):
    """Without authentication, admin endpoints answer only to this machine.

    /admin/policy/validate runs the Python it is given. The content type rule stops a web page
    open in a local browser, which can only send JSON after a CORS check the proxy refuses.
    """
    from proxy.middleware.auth import auth_config

    if auth_config.enabled:
        return  # require_role checks the token
    host = request.client.host if request.client else ""
    is_local = host in ("127.0.0.1", "::1", "testclient")
    content_type = request.headers.get("content-type", "").split(";")[0].strip()
    if not is_local or (request.method == "POST" and content_type != "application/json"):
        logger.warning(f"Refused {request.url.path} from {host}: authentication is off")
        raise HTTPException(
            status_code=403,
            detail="Admin endpoints need AUTH_ENABLED=true, or a local JSON request",
        )


@app.post("/v1/invoke", response_model=DecisionOut)
@app.post("/mcp/call", response_model=DecisionOut)
async def mcp_call(
    payload: Union[MCPCallIn, MCPRequestV1],
    request: Request,
    background_tasks: BackgroundTasks,
    user: Optional[User] = Depends(get_current_user),
):
    """
    MCP call endpoint - evaluates safety and returns decision.

    Pipeline:
    1. Validate MCP envelope (canonical or v1 format)
    2. Bind trusted principal identity and prevent spoofing
    3. Strip agent-controlled metadata that attempts to grant authority
    4. Redact sensitive values for audit logging
    5. Evaluate OPA policies
    6. Evaluate DSL rules
    7. Call safety_router (model scoring)
    8. Combine with fail-safe logic
    9. Persist decision
    10. Return canonical decision
    """
    t0 = time.time()

    # Convert flat MCPRequestV1 format to canonical MCPCallIn
    if isinstance(payload, MCPRequestV1):
        call_in = MCPCallIn(
            request_id=payload.trace_id,
            input=payload.args,
            context=MCPContext(
                agent_id=payload.agent_id,
                tool=payload.tool,
                op=payload.op,
                rules=payload.user_ctx or {},
            ),
        )
    else:
        call_in = payload

    # 1. Bind trusted principal identity and prevent identity spoofing
    from proxy.middleware.auth import auth_config

    if auth_config.enabled:
        if not user:
            logger.warning("Unauthenticated request to /mcp/call rejected")
            raise HTTPException(status_code=401, detail="Authentication required")
        if not user.is_admin() and call_in.context.agent_id != user.sub:
            logger.warning(
                f"Identity spoofing attempt detected: principal '{user.sub}' claimed agent '{call_in.context.agent_id}'"
            )
            raise HTTPException(
                status_code=403,
                detail=f"Forbidden: Principal '{user.sub}' is not authorized to act as '{call_in.context.agent_id}'",
            )
    elif (
        user
        and not user.is_admin()
        and call_in.context.agent_id not in ("default_agent", "default-agent", user.sub)
    ):
        logger.warning(
            f"Identity mismatch with token: principal '{user.sub}' claimed agent '{call_in.context.agent_id}'"
        )
        raise HTTPException(
            status_code=403,
            detail=f"Forbidden: Principal '{user.sub}' is not authorized to act as '{call_in.context.agent_id}'",
        )

    # Tool allowlist, on the parsed request, so no request format can avoid it
    denial_reason = get_limits_config().tool_denial_reason(
        call_in.context.agent_id, call_in.context.tool
    )
    if denial_reason:
        return tool_denied_response(call_in.context.agent_id, call_in.context.tool, denial_reason)

    # The tenant that the limits middleware found from the API key; None without multi-tenancy
    tenant = getattr(request.state, "tenant", None)
    if tenant:
        allowed, reason = get_tenant_manager().validate_tenant_access(
            tenant, call_in.context.tool, call_in.context.agent_id
        )
        if not allowed:
            return tool_denied_response(call_in.context.agent_id, call_in.context.tool, reason)
    set_current_tenant(tenant)

    # 2. Prevent agent-controlled metadata from granting authority
    FORBIDDEN_METADATA = {
        "bypass",
        "skip_checks",
        "admin",
        "privileged",
        "role",
        "allow_all",
        "override",
    }
    if call_in.context.rules:
        call_in.context.rules = {
            k: v for k, v in call_in.context.rules.items() if k.lower() not in FORBIDDEN_METADATA
        }

    # 3. Redact sensitive values before logging
    from proxy.logging import redact_data

    logger.info(
        f"Evaluating MCP call: agent={call_in.context.agent_id}, tool={call_in.context.tool}, op={call_in.context.op}"
    )
    logger.debug(f"Redacted input: {redact_data(call_in.input)}")

    try:
        # Start OTEL span
        if tracer:
            with tracer.start_as_current_span("mcp.call") as span:
                span.set_attribute("agent.id", call_in.context.agent_id)
                span.set_attribute("tool", call_in.context.tool)
                span.set_attribute("op", call_in.context.op)
                if call_in.request_id:
                    span.set_attribute("request.id", call_in.request_id)

                # Evaluate request
                dec = evaluate_request(call_in, span_context=span)

                # Set span attributes
                span.set_attribute("decision.allow", dec.get("allow", False))
                span.set_attribute("decision.risk", dec.get("risk", 0.0))
                span.set_attribute("trace.id", dec.get("trace_id", "unknown"))

                for i, r in enumerate(dec.get("rules_hit", [])):
                    span.set_attribute(f"rule.{i}", r)
        else:
            # No tracer available
            dec = evaluate_request(call_in)

        # Calculate total latency
        latency_ms = int((time.time() - t0) * 1000)
        latency_seconds = time.time() - t0

        # Track Prometheus metrics
        try:
            decision_str = "allow" if dec["allow"] else "deny"
            track_request(
                status="2xx",
                decision=decision_str,
                agent_id=call_in.context.agent_id,
                tool=call_in.context.tool,
                operation=call_in.context.op,
                latency_seconds=latency_seconds,
                risk_score_value=dec["risk"],
            )
        except Exception as metrics_err:
            logger.warning(f"Failed to track metrics: {metrics_err}")

        # Log decision
        logger.info(
            f"Decision: allow={dec['allow']}, "
            f"risk={dec['risk']:.2f}, "
            f"latency={latency_ms}ms, "
            f"trace_id={dec.get('trace_id')}"
        )

        error_category = None
        if dec.get("error"):
            if "OPA" in str(dec.get("error_message", "")):
                error_category = "POLICY_SERVICE_UNAVAILABLE"
            elif "model" in str(dec.get("error_message", "")).lower():
                error_category = "MODEL_ERROR"
            else:
                error_category = "POLICY_ERROR"

        decision_str = "allow" if dec["allow"] else "deny"
        result = {
            "allow": dec["allow"],
            "decision": decision_str,
            "rationale": dec["rationale"],
            "reason": None if dec["allow"] else "; ".join(dec["rationale"]) or "Denied by policy",
            "rules_hit": dec["rules_hit"],
            "risk": dec["risk"],
            "trace_id": dec["trace_id"],
            "span_id": dec["span_id"],
            "policy_bundle_sha256": dec["policy_bundle_sha256"],
            "latency_ms": latency_ms,
            "sources": dec.get("sources", []),
            "error": dec.get("error", False),
            "error_category": error_category,
            "error_message": dec.get("error_message"),
        }
        # After the response is sent, so a slow Redis does not delay the decision
        background_tasks.add_task(
            record_usage,
            tenant_id=tenant.tenant_id if tenant else "default",
            agent_id=call_in.context.agent_id,
            decision=decision_str,
            bytes_in=len(await request.body()),
            bytes_out=len(json.dumps(result)),
            latency_ms=latency_ms,
            model_inferences=get_safety_router().loaded_model_count(),
        )
        return result

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"MCP call error: {e}", exc_info=True)

        # Return fail-safe deny
        latency_ms = int((time.time() - t0) * 1000)
        latency_seconds = time.time() - t0

        # Track error metrics
        try:
            track_request(
                status="5xx",
                decision="error",
                agent_id=call_in.context.agent_id if call_in and call_in.context else "unknown",
                tool=call_in.context.tool if call_in and call_in.context else "unknown",
                operation=call_in.context.op if call_in and call_in.context else "unknown",
                latency_seconds=latency_seconds,
                risk_score_value=1.0,
            )
        except Exception as metrics_err:
            logger.warning(f"Failed to track error metrics: {metrics_err}")

        return JSONResponse(
            status_code=500,
            content={
                "allow": False,
                "decision": "deny",
                "rationale": [f"ERROR:server_error({str(e)[:100]})"],
                "rules_hit": [],
                "risk": 1.0,
                "trace_id": "error",
                "span_id": "error",
                "policy_bundle_sha256": "error",
                "latency_ms": latency_ms,
                "sources": ["ERROR_DENY"],
                "error": True,
                "error_category": "INTERNAL_SERVER_ERROR",
                "error_message": str(e),
            },
        )


@app.post("/admin/policy/validate", dependencies=[Depends(admin_access)])
@require_role("admin")
async def policy_validate(request: Request, user: User = Depends(get_current_user)):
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
    import os
    import tempfile
    from datetime import datetime

    try:
        body = await request.json()
        policy_type = body.get("policy_type")
        policy_content = body.get("policy_content")
        sample_envelopes = body.get("sample_envelopes", [])

        if not policy_type or policy_type not in ["rego", "dsl"]:
            return JSONResponse(
                status_code=400, content={"error": "policy_type must be 'rego' or 'dsl'"}
            )

        if not policy_content:
            return JSONResponse(status_code=400, content={"error": "policy_content is required"})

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
                with tempfile.NamedTemporaryFile(mode="w", suffix=".rego", delete=False) as f:
                    f.write(policy_content)
                    temp_path = f.name

                try:
                    # Use OPA check command to validate syntax
                    import subprocess

                    result = subprocess.run(
                        ["opa", "check", temp_path], capture_output=True, text=True, timeout=5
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
                    except OSError:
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

                            test_results.append(
                                {"envelope_index": i, "success": True, "result": result}
                            )
                        except Exception as e:
                            test_results.append(
                                {"envelope_index": i, "success": False, "error": str(e)}
                            )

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
            "test_results": test_results,
        }

    except Exception as e:
        logger.error(f"Policy validation error: {e}", exc_info=True)
        return JSONResponse(
            status_code=500, content={"error": "Policy validation failed", "message": str(e)}
        )


@app.post("/admin/policy/test", dependencies=[Depends(admin_access)])
@require_role("admin")
async def policy_test(request: Request, user: User = Depends(get_current_user)):
    """
    Test endpoint for offline policy evaluation.

    Input: {"sample_envelopes": [{"input": {...}, "context": {...}}, ...]}

    Behavior:
    - Load current policies from disk
    - Evaluate each envelope offline (no tool calls, no model calls)
    - Return summary with allow_rate, denies_by_rule, bundle_hash

    This endpoint NEVER triggers actual tool calls - it's purely for testing.
    """
    from datetime import datetime

    from proxy.combiner import DecisionCombiner
    from proxy.dsl import dsl_evaluate
    from proxy.policy_manager import get_policy_manager

    try:
        # Parse request body
        body = await request.json()
        sample_envelopes = body.get("sample_envelopes", [])

        if not sample_envelopes:
            return JSONResponse(
                status_code=400,
                content={"error": "sample_envelopes is required and must be non-empty"},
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
                    model_error=model_error,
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

                results.append(
                    {
                        "envelope_index": i,
                        "tool": tool,
                        "allow": decision.allow,
                        "rationale": decision.rationale,
                        "rules_hit": decision.rules_hit,
                        "risk": decision.risk,
                    }
                )

            except Exception as e:
                logger.error(f"Error evaluating envelope {i}: {e}")
                results.append({"envelope_index": i, "error": str(e), "allow": False})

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
                "p95": round(
                    (
                        sorted_risks[int(len(sorted_risks) * 0.95)]
                        if len(sorted_risks) > 1
                        else sorted_risks[0]
                    ),
                    4,
                ),
                "p99": round(
                    (
                        sorted_risks[int(len(sorted_risks) * 0.99)]
                        if len(sorted_risks) > 1
                        else sorted_risks[0]
                    ),
                    4,
                ),
            }

        # Sort denies_by_rule by count
        denies_by_rule_sorted = sorted(denies_by_rule.items(), key=lambda x: x[1], reverse=True)

        # Calculate rule hit frequency (percent of total)
        rule_frequency = [
            {
                "rule": rule,
                "count": count,
                "frequency": round(count / total, 4) if total > 0 else 0.0,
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
                "allow_rate": round(allow_rate, 4),
            },
            "risk_statistics": risk_stats,
            "rule_frequency": rule_frequency,
            "denies_by_rule": [
                {"rule": rule, "count": count} for rule, count in denies_by_rule_sorted
            ],
            "owasp_categories_hit": [
                {"category": cat, "count": count}
                for cat, count in sorted(owasp_categories_hit.items())
            ],
            "results": results,
        }

    except Exception as e:
        logger.error(f"Policy test error: {e}", exc_info=True)
        return JSONResponse(
            status_code=500, content={"error": "Policy test failed", "message": str(e)}
        )


@app.get("/admin/usage/report", dependencies=[Depends(admin_access)])
@require_role("admin")
async def usage_report(
    request: Request,
    tenant_id: str = "default",
    agent_id: str = "",
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    user: User = Depends(get_current_user),
):
    """Usage of one agent over a date range (default: this month so far)."""
    if not agent_id:
        raise HTTPException(status_code=400, detail="agent_id is required")
    return _usage_tracker_or_503().generate_usage_report(tenant_id, agent_id, start_date, end_date)


class QuotaIn(BaseModel):
    """Daily quota for one agent. A limit left out is not checked."""

    tenant_id: str = "default"
    agent_id: str
    max_requests_per_day: Optional[int] = Field(None, gt=0)
    max_bytes_per_day: Optional[int] = Field(None, gt=0)
    max_cost_per_day: Optional[Decimal] = Field(None, gt=0)
    warning_threshold_pct: int = Field(80, ge=1, le=100)
    critical_threshold_pct: int = Field(90, ge=1, le=100)


@app.post("/admin/usage/quota", dependencies=[Depends(admin_access)])
@require_role("admin")
async def set_quota(quota: QuotaIn, request: Request, user: User = Depends(get_current_user)):
    """Set an agent's soft quota. Exceeding it logs a warning; requests are not blocked."""
    config = QuotaConfig(**quota.model_dump(exclude={"tenant_id", "agent_id"}))
    tracker = _usage_tracker_or_503()
    tracker.set_quota_config(quota.tenant_id, quota.agent_id, config)
    return tracker.get_quota_config(quota.tenant_id, quota.agent_id).to_dict()


@app.get("/admin/usage/quota/status", dependencies=[Depends(admin_access)])
@require_role("admin")
async def quota_status(
    request: Request,
    agent_id: str,
    tenant_id: str = "default",
    user: User = Depends(get_current_user),
):
    """Today's usage of one agent against its quota."""
    return _usage_tracker_or_503().get_quota_status(tenant_id, agent_id).to_dict()


def _usage_tracker_or_503() -> UsageTracker:
    """The usage tracker, or 503: without Redis every figure would read as zero."""
    tracker = get_usage_tracker()
    if not tracker.enabled:
        raise HTTPException(status_code=503, detail="Usage tracking is off or Redis is unavailable")
    return tracker


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Global exception handler for unhandled errors."""
    logger.error(f"Unhandled exception: {exc}", exc_info=True)

    return JSONResponse(
        status_code=500, content={"error": "Internal server error", "message": str(exc)[:200]}
    )
