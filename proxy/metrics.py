"""Prometheus metrics for Safety-Proxy.

This module provides Prometheus metrics for monitoring proxy performance, including:
- Request counts with success/error status
- Request latency histograms (p50, p95, p99)
- Decision outcomes (allow/deny)
- Model scores and latencies
- System resource usage

Metrics are exposed on the /metrics endpoint for scraping by Prometheus.
These metrics are used by the Horizontal Pod Autoscaler (HPA) to scale the proxy
based on latency and throughput.

SLO Targets:
- p95 latency ≤ 150ms at 1k RPS
- <0.5% 5xx errors
- ≥99.5% availability
"""

import logging
import os
import time
from typing import Dict, Optional

from prometheus_client import (
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    Info,
    generate_latest,
    CONTENT_TYPE_LATEST,
)

logger = logging.getLogger(__name__)

# Create a custom registry for safety-proxy metrics
# This allows us to avoid conflicts with other Prometheus instrumentations
registry = CollectorRegistry()

# =============================================================================
# Request Metrics
# =============================================================================

# Total request count with labels for status and decision
request_total = Counter(
    "safety_proxy_requests_total",
    "Total number of MCP requests processed",
    labelnames=["status", "decision", "agent_id", "tool", "operation"],
    registry=registry,
)

# Request latency histogram
# Buckets optimized for 150ms p95 SLO target
request_latency_seconds = Histogram(
    "safety_proxy_request_duration_seconds",
    "Request processing latency in seconds",
    labelnames=["status", "decision", "tool"],
    buckets=[0.01, 0.025, 0.05, 0.075, 0.1, 0.15, 0.2, 0.3, 0.5, 1.0, 2.0, 5.0],
    registry=registry,
)

# Error counter by type
errors_total = Counter(
    "safety_proxy_errors_total",
    "Total number of errors by type",
    labelnames=["error_type", "component"],
    registry=registry,
)

# =============================================================================
# Decision Metrics
# =============================================================================

# Decision outcomes
decision_total = Counter(
    "safety_proxy_decisions_total",
    "Total number of decisions by outcome",
    labelnames=["decision", "reason", "agent_id"],
    registry=registry,
)

# Risk score distribution
risk_score = Histogram(
    "safety_proxy_risk_score",
    "Risk score distribution (0.0 to 1.0)",
    labelnames=["decision", "agent_id"],
    buckets=[0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
    registry=registry,
)

# =============================================================================
# Policy Engine Metrics
# =============================================================================

# Policy evaluation latency
policy_latency_seconds = Histogram(
    "safety_proxy_policy_duration_seconds",
    "Policy evaluation latency in seconds",
    labelnames=["policy_type", "result"],
    buckets=[0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5],
    registry=registry,
)

# Policy hits
policy_hits_total = Counter(
    "safety_proxy_policy_hits_total",
    "Total number of policy rule hits",
    labelnames=["policy_type", "rule_name", "result"],
    registry=registry,
)

# =============================================================================
# Model Metrics
# =============================================================================

# Model inference latency
model_latency_seconds = Histogram(
    "safety_proxy_model_duration_seconds",
    "Model inference latency in seconds",
    labelnames=["model_name", "status"],
    buckets=[0.01, 0.05, 0.1, 0.5, 1.0, 2.0, 5.0, 10.0],
    registry=registry,
)

# Model scores
model_score = Histogram(
    "safety_proxy_model_score",
    "Model safety score distribution",
    labelnames=["model_name", "category"],
    buckets=[0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
    registry=registry,
)

# Model timeouts/errors
model_errors_total = Counter(
    "safety_proxy_model_errors_total",
    "Total number of model errors",
    labelnames=["model_name", "error_type"],
    registry=registry,
)

# =============================================================================
# System Resource Metrics
# =============================================================================

# In-flight requests
requests_in_flight = Gauge(
    "safety_proxy_requests_in_flight",
    "Number of requests currently being processed",
    registry=registry,
)

# Database connection pool metrics
db_connections = Gauge(
    "safety_proxy_db_connections",
    "Number of active database connections",
    labelnames=["state"],
    registry=registry,
)

# Redis connection status
redis_status = Gauge(
    "safety_proxy_redis_status",
    "Redis connection status (1=connected, 0=disconnected)",
    registry=registry,
)

# Policy bundle info
policy_bundle_info = Info(
    "safety_proxy_policy_bundle",
    "Current policy bundle metadata",
    registry=registry,
)

# Service info
service_info = Info(
    "safety_proxy_info",
    "Safety-Proxy service metadata",
    registry=registry,
)

# =============================================================================
# Circuit Breaker Metrics
# =============================================================================

# Circuit breaker state
circuit_breaker_state = Gauge(
    "safety_proxy_circuit_breaker_state",
    "Circuit breaker state (0=closed, 1=open, 2=half-open)",
    labelnames=["breaker_name"],
    registry=registry,
)

# Circuit breaker trips
circuit_breaker_trips_total = Counter(
    "safety_proxy_circuit_breaker_trips_total",
    "Total number of circuit breaker trips",
    labelnames=["breaker_name", "reason"],
    registry=registry,
)

# =============================================================================
# Usage Metrics (for Billing)
# =============================================================================

# Per-agent request count (billing dimension)
usage_requests_total = Counter(
    "safety_proxy_usage_requests_total",
    "Total requests per agent/tenant for billing",
    labelnames=["tenant_id", "agent_id", "decision"],
    registry=registry,
)

# Per-agent bytes processed (billing dimension)
usage_bytes_total = Counter(
    "safety_proxy_usage_bytes_total",
    "Total bytes processed per agent/tenant for billing",
    labelnames=["tenant_id", "agent_id", "direction"],  # direction: in/out
    registry=registry,
)

# Per-agent policy evaluations (billing dimension)
usage_policy_evaluations_total = Counter(
    "safety_proxy_usage_policy_evaluations_total",
    "Total policy evaluations per agent/tenant for billing",
    labelnames=["tenant_id", "agent_id"],
    registry=registry,
)

# Per-agent model inferences (billing dimension)
usage_model_inferences_total = Counter(
    "safety_proxy_usage_model_inferences_total",
    "Total model inferences per agent/tenant for billing",
    labelnames=["tenant_id", "agent_id", "model_name"],
    registry=registry,
)

# Per-agent latency (billing dimension)
usage_latency_seconds_total = Counter(
    "safety_proxy_usage_latency_seconds_total",
    "Total latency seconds per agent/tenant for billing",
    labelnames=["tenant_id", "agent_id"],
    registry=registry,
)


# =============================================================================
# Helper Functions
# =============================================================================


def init_metrics():
    """Initialize metrics with default values and service info."""
    try:
        # Set service info
        service_info.info(
            {
                "version": os.getenv("SERVICE_VERSION", "unknown"),
                "environment": os.getenv("ENVIRONMENT", "dev"),
                "service_name": "safety-proxy",
            }
        )

        # Initialize in-flight requests to 0
        requests_in_flight.set(0)

        # Initialize Redis status to 0 (will be updated by health checks)
        redis_status.set(0)

        logger.info("Prometheus metrics initialized")
    except Exception as e:
        logger.error(f"Failed to initialize metrics: {e}")


def update_policy_bundle_info(bundle_sha256: str, loaded_at: str):
    """Update policy bundle info metric.

    Args:
        bundle_sha256: SHA256 hash of the current policy bundle
        loaded_at: ISO8601 timestamp of when bundle was loaded
    """
    try:
        policy_bundle_info.info(
            {
                "sha256": bundle_sha256,
                "loaded_at": loaded_at,
            }
        )
    except Exception as e:
        logger.error(f"Failed to update policy bundle info: {e}")


def track_request(
    status: str,
    decision: str,
    agent_id: str,
    tool: str,
    operation: str,
    latency_seconds: float,
    risk_score_value: float,
):
    """Track a completed request with all relevant metrics.

    Args:
        status: HTTP status category (2xx, 4xx, 5xx)
        decision: Decision outcome (allow, deny, error)
        agent_id: Agent identifier
        tool: Tool name
        operation: Operation name
        latency_seconds: Total request latency in seconds
        risk_score_value: Risk score (0.0 to 1.0)
    """
    try:
        # Increment request counter
        request_total.labels(
            status=status, decision=decision, agent_id=agent_id, tool=tool, operation=operation
        ).inc()

        # Track latency
        request_latency_seconds.labels(status=status, decision=decision, tool=tool).observe(
            latency_seconds
        )

        # Track risk score
        risk_score.labels(decision=decision, agent_id=agent_id).observe(risk_score_value)

    except Exception as e:
        logger.error(f"Failed to track request metrics: {e}")


def track_policy_evaluation(policy_type: str, result: str, latency_seconds: float):
    """Track policy evaluation metrics.

    Args:
        policy_type: Type of policy (opa, dsl)
        result: Evaluation result (allow, deny, error)
        latency_seconds: Policy evaluation latency in seconds
    """
    try:
        policy_latency_seconds.labels(policy_type=policy_type, result=result).observe(
            latency_seconds
        )
    except Exception as e:
        logger.error(f"Failed to track policy metrics: {e}")


def track_policy_hit(policy_type: str, rule_name: str, result: str):
    """Track policy rule hit.

    Args:
        policy_type: Type of policy (opa, dsl)
        rule_name: Name of the rule that matched
        result: Rule result (allow, deny)
    """
    try:
        policy_hits_total.labels(
            policy_type=policy_type, rule_name=rule_name, result=result
        ).inc()
    except Exception as e:
        logger.error(f"Failed to track policy hit: {e}")


def track_model_inference(
    model_name: str, status: str, latency_seconds: float, score_value: Optional[float] = None, category: Optional[str] = None
):
    """Track model inference metrics.

    Args:
        model_name: Name of the model (llama_guard, shieldgemma)
        status: Inference status (success, timeout, error)
        latency_seconds: Inference latency in seconds
        score_value: Model risk score (0.0 to 1.0), if available
        category: Risk category, if available
    """
    try:
        model_latency_seconds.labels(model_name=model_name, status=status).observe(
            latency_seconds
        )

        if score_value is not None:
            cat = category or "unknown"
            model_score.labels(model_name=model_name, category=cat).observe(score_value)

    except Exception as e:
        logger.error(f"Failed to track model metrics: {e}")


def track_model_error(model_name: str, error_type: str):
    """Track model error.

    Args:
        model_name: Name of the model
        error_type: Type of error (timeout, load_error, inference_error)
    """
    try:
        model_errors_total.labels(model_name=model_name, error_type=error_type).inc()
    except Exception as e:
        logger.error(f"Failed to track model error: {e}")


def track_error(error_type: str, component: str):
    """Track an error occurrence.

    Args:
        error_type: Type of error (validation, timeout, internal, etc.)
        component: Component where error occurred
    """
    try:
        errors_total.labels(error_type=error_type, component=component).inc()
    except Exception as e:
        logger.error(f"Failed to track error: {e}")


def update_db_connections(active: int, idle: int):
    """Update database connection pool metrics.

    Args:
        active: Number of active connections
        idle: Number of idle connections
    """
    try:
        db_connections.labels(state="active").set(active)
        db_connections.labels(state="idle").set(idle)
    except Exception as e:
        logger.error(f"Failed to update db connection metrics: {e}")


def update_circuit_breaker_state(breaker_name: str, state: int):
    """Update circuit breaker state metric.

    Args:
        breaker_name: Name of the circuit breaker
        state: State (0=closed, 1=open, 2=half-open)
    """
    try:
        circuit_breaker_state.labels(breaker_name=breaker_name).set(state)
    except Exception as e:
        logger.error(f"Failed to update circuit breaker state: {e}")


def track_circuit_breaker_trip(breaker_name: str, reason: str):
    """Track a circuit breaker trip.

    Args:
        breaker_name: Name of the circuit breaker
        reason: Reason for trip (failure_threshold, timeout, etc.)
    """
    try:
        circuit_breaker_trips_total.labels(breaker_name=breaker_name, reason=reason).inc()
    except Exception as e:
        logger.error(f"Failed to track circuit breaker trip: {e}")


class RequestTracker:
    """Context manager for tracking request metrics."""

    def __init__(self):
        self.start_time = None
        self.status = "unknown"
        self.decision = "unknown"
        self.agent_id = "unknown"
        self.tool = "unknown"
        self.operation = "unknown"
        self.risk_score_value = 0.0

    def __enter__(self):
        """Start tracking a request."""
        self.start_time = time.time()
        requests_in_flight.inc()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Complete tracking a request."""
        try:
            latency_seconds = time.time() - self.start_time
            requests_in_flight.dec()

            # If exception occurred, mark as error
            if exc_type is not None:
                self.status = "5xx"
                self.decision = "error"

            # Track metrics
            track_request(
                status=self.status,
                decision=self.decision,
                agent_id=self.agent_id,
                tool=self.tool,
                operation=self.operation,
                latency_seconds=latency_seconds,
                risk_score_value=self.risk_score_value,
            )
        except Exception as e:
            logger.error(f"Failed to track request in context manager: {e}")

        # Don't suppress exceptions
        return False

    def set_metadata(
        self, status: str, decision: str, agent_id: str, tool: str, operation: str, risk_score_value: float
    ):
        """Set request metadata for tracking."""
        self.status = status
        self.decision = decision
        self.agent_id = agent_id
        self.tool = tool
        self.operation = operation
        self.risk_score_value = risk_score_value


def get_metrics() -> bytes:
    """Generate Prometheus metrics in text format.

    Returns:
        Metrics in Prometheus text format
    """
    try:
        return generate_latest(registry)
    except Exception as e:
        logger.error(f"Failed to generate metrics: {e}")
        return b""


def get_content_type() -> str:
    """Get the Prometheus metrics content type.

    Returns:
        Content type string
    """
    return CONTENT_TYPE_LATEST


def track_usage(
    tenant_id: str,
    agent_id: str,
    decision: str,
    bytes_in: int,
    bytes_out: int,
    latency_seconds: float,
    policy_evaluations: int = 1,
    model_inferences: int = 0,
    model_name: Optional[str] = None,
):
    """Track usage metrics for billing.
    
    Args:
        tenant_id: Tenant identifier
        agent_id: Agent identifier
        decision: Decision outcome (allow/deny)
        bytes_in: Request size in bytes
        bytes_out: Response size in bytes
        latency_seconds: Total latency in seconds
        policy_evaluations: Number of policy evaluations
        model_inferences: Number of model inferences
        model_name: Model name if inference was used
    """
    try:
        # Track request
        usage_requests_total.labels(
            tenant_id=tenant_id, agent_id=agent_id, decision=decision
        ).inc()
        
        # Track bytes
        usage_bytes_total.labels(
            tenant_id=tenant_id, agent_id=agent_id, direction="in"
        ).inc(bytes_in)
        usage_bytes_total.labels(
            tenant_id=tenant_id, agent_id=agent_id, direction="out"
        ).inc(bytes_out)
        
        # Track policy evaluations
        usage_policy_evaluations_total.labels(
            tenant_id=tenant_id, agent_id=agent_id
        ).inc(policy_evaluations)
        
        # Track model inferences
        if model_inferences > 0 and model_name:
            usage_model_inferences_total.labels(
                tenant_id=tenant_id, agent_id=agent_id, model_name=model_name
            ).inc(model_inferences)
        
        # Track latency
        usage_latency_seconds_total.labels(
            tenant_id=tenant_id, agent_id=agent_id
        ).inc(latency_seconds)
        
    except Exception as e:
        logger.error(f"Failed to track usage metrics: {e}")
