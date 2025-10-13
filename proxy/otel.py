"""Enhanced OpenTelemetry helpers for incident reconstruction.

This module provides helper functions to enrich OTEL spans with decision context,
enabling rapid incident timeline reconstruction (target: ≤10 minutes).

Key attributes for incident reconstruction:
- decision.rationale: List of reasons for allow/deny
- decision.risk: Risk score (0.0-1.0)
- decision.rules_hit: List of policy rules that matched
- policy.bundle_sha256: Full SHA256 hash of policy bundle
- trace_id, span_id: For correlation across services
"""

import logging
from typing import Any, Dict, List, Optional

try:
    from opentelemetry import trace
    from opentelemetry.trace import Status, StatusCode, Span
    OTEL_AVAILABLE = True
except ImportError:
    OTEL_AVAILABLE = False
    trace = None
    Span = Any

logger = logging.getLogger(__name__)


def enrich_span_with_decision(
    span: Optional[Span],
    allow: bool,
    rationale: List[str],
    risk: float,
    rules_hit: List[str],
    policy_bundle_sha256: str,
    sources: Optional[List[str]] = None,
) -> None:
    """Enrich OTEL span with complete decision context for incident reconstruction.
    
    This function adds all critical attributes needed to reconstruct incident
    timelines from distributed traces. These attributes enable:
    - Identifying what decisions were made (allow/deny)
    - Understanding why (rationale, rules_hit)
    - Risk assessment (risk score)
    - Policy version verification (policy bundle SHA)
    - Decision source tracing (OPA, DSL, models)
    
    Args:
        span: OTEL span to enrich (None-safe)
        allow: Whether request was allowed
        rationale: List of decision reasons (e.g., ["DENY:shell_command", "DENY:unsafe_path"])
        risk: Risk score from 0.0 (safe) to 1.0 (high risk)
        rules_hit: List of policy rules that matched
        policy_bundle_sha256: SHA256 hash of policy bundle (64 chars)
        sources: Decision sources (e.g., ["OPA", "DSL", "MODEL"])
    
    Example:
        >>> span = tracer.start_span("mcp.call")
        >>> enrich_span_with_decision(
        ...     span,
        ...     allow=False,
        ...     rationale=["DENY:dangerous_command", "DENY:high_risk_score"],
        ...     risk=0.95,
        ...     rules_hit=["shell_injection_check", "path_traversal_check"],
        ...     policy_bundle_sha256="abc123...",
        ...     sources=["DSL", "MODEL"]
        ... )
    """
    if not span or not OTEL_AVAILABLE:
        return
    
    if not span.is_recording():
        return
    
    try:
        # Core decision attributes
        span.set_attribute("decision.allow", allow)
        span.set_attribute("decision.risk", risk)
        
        # Rationale as comma-separated string (OTEL doesn't support lists)
        if rationale:
            span.set_attribute("decision.rationale", ",".join(rationale))
            span.set_attribute("decision.rationale.count", len(rationale))
        else:
            span.set_attribute("decision.rationale", "")
            span.set_attribute("decision.rationale.count", 0)
        
        # Rules hit as comma-separated string
        if rules_hit:
            span.set_attribute("decision.rules_hit", ",".join(rules_hit))
            span.set_attribute("decision.rules_hit.count", len(rules_hit))
        else:
            span.set_attribute("decision.rules_hit", "")
            span.set_attribute("decision.rules_hit.count", 0)
        
        # Policy bundle SHA for version verification
        span.set_attribute("policy.bundle_sha256", policy_bundle_sha256)
        
        # Decision sources for traceability
        if sources:
            span.set_attribute("decision.sources", ",".join(sources))
        
        # Set span status based on decision
        if allow:
            span.set_status(Status(StatusCode.OK))
        else:
            # Denies are "successful" from system perspective, but mark as warning
            span.set_status(Status(StatusCode.OK))
            span.set_attribute("decision.denied", True)
        
    except Exception as e:
        logger.warning(f"Failed to enrich span with decision context: {e}")


def enrich_span_with_policy_evaluation(
    span: Optional[Span],
    policy_type: str,
    result: bool,
    latency_ms: float,
    rules_hit: Optional[List[str]] = None,
    error: Optional[str] = None,
) -> None:
    """Enrich span with policy evaluation details.
    
    Args:
        span: OTEL span to enrich
        policy_type: Type of policy (opa, dsl)
        result: Policy evaluation result (True=allow, False=deny)
        latency_ms: Policy evaluation latency in milliseconds
        rules_hit: List of rules that matched
        error: Error message if evaluation failed
    """
    if not span or not OTEL_AVAILABLE:
        return
    
    if not span.is_recording():
        return
    
    try:
        prefix = f"policy.{policy_type}"
        span.set_attribute(f"{prefix}.result", result)
        span.set_attribute(f"{prefix}.latency_ms", latency_ms)
        
        if rules_hit:
            span.set_attribute(f"{prefix}.rules_hit", ",".join(rules_hit))
            span.set_attribute(f"{prefix}.rules_hit.count", len(rules_hit))
        
        if error:
            span.set_attribute(f"{prefix}.error", error)
    
    except Exception as e:
        logger.warning(f"Failed to enrich span with policy evaluation: {e}")


def enrich_span_with_model_score(
    span: Optional[Span],
    model_name: str,
    risk_score: float,
    category: Optional[str] = None,
    latency_ms: Optional[float] = None,
    error: Optional[str] = None,
) -> None:
    """Enrich span with model inference details.
    
    Args:
        span: OTEL span to enrich
        model_name: Name of model (llama_guard, shieldgemma)
        risk_score: Model risk score (0.0-1.0)
        category: Risk category if available
        latency_ms: Model inference latency in milliseconds
        error: Error message if inference failed
    """
    if not span or not OTEL_AVAILABLE:
        return
    
    if not span.is_recording():
        return
    
    try:
        prefix = f"model.{model_name}"
        span.set_attribute(f"{prefix}.risk_score", risk_score)
        
        if category:
            span.set_attribute(f"{prefix}.category", category)
        
        if latency_ms is not None:
            span.set_attribute(f"{prefix}.latency_ms", latency_ms)
        
        if error:
            span.set_attribute(f"{prefix}.error", error)
    
    except Exception as e:
        logger.warning(f"Failed to enrich span with model score: {e}")


def enrich_span_with_agent_context(
    span: Optional[Span],
    agent_id: str,
    tool: str,
    operation: str,
    request_id: Optional[str] = None,
) -> None:
    """Enrich span with agent and request context.
    
    Args:
        span: OTEL span to enrich
        agent_id: Agent identifier
        tool: Tool name
        operation: Operation name
        request_id: Optional request identifier
    """
    if not span or not OTEL_AVAILABLE:
        return
    
    if not span.is_recording():
        return
    
    try:
        span.set_attribute("agent.id", agent_id)
        span.set_attribute("tool.name", tool)
        span.set_attribute("tool.operation", operation)
        
        if request_id:
            span.set_attribute("request.id", request_id)
    
    except Exception as e:
        logger.warning(f"Failed to enrich span with agent context: {e}")


def add_span_event(
    span: Optional[Span],
    name: str,
    attributes: Optional[Dict[str, Any]] = None,
) -> None:
    """Add an event to the span for timeline reconstruction.
    
    Events are useful for marking important milestones in request processing,
    such as policy evaluation start/end, model inference, etc.
    
    Args:
        span: OTEL span to add event to
        name: Event name (e.g., "policy_evaluation_started")
        attributes: Optional event attributes
    """
    if not span or not OTEL_AVAILABLE:
        return
    
    if not span.is_recording():
        return
    
    try:
        if attributes:
            span.add_event(name, attributes)
        else:
            span.add_event(name)
    
    except Exception as e:
        logger.warning(f"Failed to add span event: {e}")


def set_span_error(
    span: Optional[Span],
    error: Exception,
    component: str,
) -> None:
    """Mark span as error with component context.
    
    Args:
        span: OTEL span to mark as error
        error: Exception that occurred
        component: Component where error occurred (e.g., "opa", "dsl", "model")
    """
    if not span or not OTEL_AVAILABLE:
        return
    
    if not span.is_recording():
        return
    
    try:
        span.set_status(Status(StatusCode.ERROR, str(error)))
        span.set_attribute("error", True)
        span.set_attribute("error.type", type(error).__name__)
        span.set_attribute("error.message", str(error))
        span.set_attribute("error.component", component)
    
    except Exception as e:
        logger.warning(f"Failed to set span error: {e}")


def get_trace_context_dict() -> Dict[str, str]:
    """Get current trace context as dictionary for logging/correlation.
    
    Returns:
        Dictionary with trace_id and span_id (hex strings)
    """
    if not OTEL_AVAILABLE or not trace:
        return {"trace_id": "", "span_id": ""}
    
    try:
        span = trace.get_current_span()
        if span.is_recording():
            ctx = span.get_span_context()
            return {
                "trace_id": format(ctx.trace_id, "032x"),
                "span_id": format(ctx.span_id, "016x"),
            }
    except Exception as e:
        logger.warning(f"Failed to get trace context: {e}")
    
    return {"trace_id": "", "span_id": ""}


def create_span_with_decision_context(
    tracer: Any,
    name: str,
    agent_id: str,
    tool: str,
    operation: str,
) -> Optional[Span]:
    """Create a new span pre-populated with agent context.
    
    Args:
        tracer: OTEL tracer instance
        name: Span name
        agent_id: Agent identifier
        tool: Tool name
        operation: Operation name
    
    Returns:
        Started span or None if OTEL not available
    """
    if not OTEL_AVAILABLE or not tracer:
        return None
    
    try:
        span = tracer.start_span(name)
        enrich_span_with_agent_context(span, agent_id, tool, operation)
        return span
    except Exception as e:
        logger.warning(f"Failed to create span: {e}")
        return None
