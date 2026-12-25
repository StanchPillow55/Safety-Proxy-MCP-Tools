"""Tests for Prometheus metrics module.

These tests verify that:
1. All metrics are properly defined and initialized
2. Metrics can be tracked and collected
3. Incident reconstruction data is properly captured
4. /metrics endpoint works correctly
"""

from datetime import datetime

import pytest

# Import metrics module
from proxy.metrics import (
    RequestTracker,
    get_content_type,
    get_metrics,
    init_metrics,
    track_circuit_breaker_trip,
    track_error,
    track_model_error,
    track_model_inference,
    track_policy_evaluation,
    track_policy_hit,
    track_request,
    update_circuit_breaker_state,
    update_db_connections,
    update_policy_bundle_info,
)


class TestMetricsInitialization:
    """Test metrics module initialization."""

    def test_init_metrics(self):
        """Test that metrics can be initialized."""
        init_metrics()
        # Should not raise exception

    def test_get_metrics_returns_bytes(self):
        """Test that get_metrics returns bytes."""
        metrics = get_metrics()
        assert isinstance(metrics, bytes)
        assert len(metrics) > 0

    def test_get_content_type(self):
        """Test that content type is correct."""
        content_type = get_content_type()
        assert "text/plain" in content_type


class TestRequestMetrics:
    """Test request tracking metrics."""

    def test_track_request(self):
        """Test basic request tracking."""
        track_request(
            status="2xx",
            decision="allow",
            agent_id="test_agent",
            tool="test_tool",
            operation="test_op",
            latency_seconds=0.1,
            risk_score_value=0.2,
        )

        metrics = get_metrics().decode("utf-8")
        assert "safety_proxy_requests_total" in metrics
        assert "safety_proxy_request_duration_seconds" in metrics
        assert "safety_proxy_risk_score" in metrics

    def test_track_request_with_error(self):
        """Test request tracking with error status."""
        track_request(
            status="5xx",
            decision="error",
            agent_id="test_agent",
            tool="test_tool",
            operation="test_op",
            latency_seconds=0.5,
            risk_score_value=1.0,
        )

        metrics = get_metrics().decode("utf-8")
        assert 'status="5xx"' in metrics
        assert 'decision="error"' in metrics

    def test_request_tracker_context_manager(self):
        """Test RequestTracker context manager."""
        with RequestTracker() as tracker:
            tracker.set_metadata(
                status="2xx",
                decision="allow",
                agent_id="test_agent",
                tool="test_tool",
                operation="test_op",
                risk_score_value=0.1,
            )

        metrics = get_metrics().decode("utf-8")
        assert "safety_proxy_requests_total" in metrics

    def test_request_tracker_with_exception(self):
        """Test RequestTracker handles exceptions."""
        try:
            with RequestTracker() as tracker:
                tracker.set_metadata(
                    status="2xx",
                    decision="allow",
                    agent_id="test_agent",
                    tool="test_tool",
                    operation="test_op",
                    risk_score_value=0.1,
                )
                raise ValueError("Test exception")
        except ValueError:
            pass

        # Should have tracked as error
        metrics = get_metrics().decode("utf-8")
        assert "safety_proxy_requests_total" in metrics


class TestPolicyMetrics:
    """Test policy evaluation metrics."""

    def test_track_policy_evaluation(self):
        """Test policy evaluation tracking."""
        track_policy_evaluation(
            policy_type="opa",
            result="allow",
            latency_seconds=0.01,
        )

        metrics = get_metrics().decode("utf-8")
        assert "safety_proxy_policy_duration_seconds" in metrics
        assert 'policy_type="opa"' in metrics

    def test_track_policy_hit(self):
        """Test policy hit tracking."""
        track_policy_hit(
            policy_type="dsl",
            rule_name="test_rule",
            result="deny",
        )

        metrics = get_metrics().decode("utf-8")
        assert "safety_proxy_policy_hits_total" in metrics
        assert 'policy_type="dsl"' in metrics
        assert 'rule_name="test_rule"' in metrics


class TestModelMetrics:
    """Test model inference metrics."""

    def test_track_model_inference(self):
        """Test model inference tracking."""
        track_model_inference(
            model_name="llama_guard",
            status="success",
            latency_seconds=0.5,
            score_value=0.3,
            category="safe",
        )

        metrics = get_metrics().decode("utf-8")
        assert "safety_proxy_model_duration_seconds" in metrics
        assert "safety_proxy_model_score" in metrics
        assert 'model_name="llama_guard"' in metrics

    def test_track_model_error(self):
        """Test model error tracking."""
        track_model_error(
            model_name="shieldgemma",
            error_type="timeout",
        )

        metrics = get_metrics().decode("utf-8")
        assert "safety_proxy_model_errors_total" in metrics
        assert 'model_name="shieldgemma"' in metrics
        assert 'error_type="timeout"' in metrics


class TestSystemMetrics:
    """Test system and infrastructure metrics."""

    def test_update_db_connections(self):
        """Test database connection tracking."""
        update_db_connections(active=5, idle=10)

        metrics = get_metrics().decode("utf-8")
        assert "safety_proxy_db_connections" in metrics

    def test_update_circuit_breaker_state(self):
        """Test circuit breaker state tracking."""
        update_circuit_breaker_state(breaker_name="test_breaker", state=1)

        metrics = get_metrics().decode("utf-8")
        assert "safety_proxy_circuit_breaker_state" in metrics
        assert 'breaker_name="test_breaker"' in metrics

    def test_track_circuit_breaker_trip(self):
        """Test circuit breaker trip tracking."""
        track_circuit_breaker_trip(breaker_name="test_breaker", reason="failure_threshold")

        metrics = get_metrics().decode("utf-8")
        assert "safety_proxy_circuit_breaker_trips_total" in metrics
        assert 'reason="failure_threshold"' in metrics


class TestInfoMetrics:
    """Test info metrics."""

    def test_update_policy_bundle_info(self):
        """Test policy bundle info tracking."""
        update_policy_bundle_info(
            bundle_sha256="abc123def456",
            loaded_at=datetime.utcnow().isoformat(),
        )

        metrics = get_metrics().decode("utf-8")
        assert "safety_proxy_policy_bundle_info" in metrics
        assert "abc123def456" in metrics


class TestIncidentReconstruction:
    """Test metrics support incident reconstruction within 10 minutes."""

    def test_incident_timeline_markers(self):
        """Test that all necessary timeline markers are present."""
        # Simulate an incident scenario
        agent_id = "incident_agent"
        tool = "delete_file"
        operation = "execute"

        # Track the full request lifecycle
        track_request(
            status="2xx",
            decision="deny",
            agent_id=agent_id,
            tool=tool,
            operation=operation,
            latency_seconds=0.15,
            risk_score_value=0.95,
        )

        # Policy evaluation
        track_policy_evaluation(
            policy_type="dsl",
            result="deny",
            latency_seconds=0.01,
        )

        track_policy_hit(
            policy_type="dsl",
            rule_name="dangerous_operation_check",
            result="deny",
        )

        # Model scoring
        track_model_inference(
            model_name="llama_guard",
            status="success",
            latency_seconds=0.08,
            score_value=0.95,
            category="dangerous",
        )

        # Collect all metrics
        metrics = get_metrics().decode("utf-8")

        # Verify incident reconstruction markers
        assert f'agent_id="{agent_id}"' in metrics
        assert f'tool="{tool}"' in metrics
        assert f'operation="{operation}"' in metrics
        assert 'decision="deny"' in metrics
        assert "safety_proxy_risk_score" in metrics
        assert 'policy_type="dsl"' in metrics
        assert 'rule_name="dangerous_operation_check"' in metrics
        assert 'model_name="llama_guard"' in metrics

    def test_error_tracking_for_incidents(self):
        """Test that errors are properly tracked for incident analysis."""
        track_error(
            error_type="model_timeout",
            component="llama_guard",
        )

        track_error(
            error_type="policy_evaluation_failed",
            component="opa",
        )

        metrics = get_metrics().decode("utf-8")

        # Verify error tracking
        assert "safety_proxy_errors_total" in metrics
        assert 'error_type="model_timeout"' in metrics
        assert 'component="llama_guard"' in metrics
        assert 'error_type="policy_evaluation_failed"' in metrics
        assert 'component="opa"' in metrics

    def test_timeline_correlation_data(self):
        """Test that metrics include data for correlating events."""
        # Simulate multiple related requests
        for i in range(3):
            track_request(
                status="2xx",
                decision="deny" if i > 0 else "allow",
                agent_id="suspicious_agent",
                tool="file_access",
                operation="read",
                latency_seconds=0.1 + (i * 0.05),
                risk_score_value=0.3 + (i * 0.3),
            )

        metrics = get_metrics().decode("utf-8")

        # Verify we can correlate by agent
        assert 'agent_id="suspicious_agent"' in metrics

        # Verify we have histograms for latency analysis
        assert "safety_proxy_request_duration_seconds_bucket" in metrics

        # Verify we have counters for rate analysis
        assert "safety_proxy_requests_total" in metrics


class TestMetricsResilience:
    """Test that metrics module is resilient to errors."""

    def test_track_request_with_invalid_data(self):
        """Test that invalid data doesn't break tracking."""
        # Should handle gracefully
        try:
            track_request(
                status="invalid",
                decision="unknown",
                agent_id="",
                tool="",
                operation="",
                latency_seconds=-1.0,
                risk_score_value=2.0,  # Out of range
            )
        except Exception as e:
            pytest.fail(f"Should not raise exception: {e}")

    def test_get_metrics_on_error(self):
        """Test that get_metrics doesn't fail even with errors."""
        metrics = get_metrics()
        assert isinstance(metrics, bytes)


class TestMetricsEndpoint:
    """Test /metrics endpoint compatibility."""

    def test_metrics_format(self):
        """Test that metrics are in Prometheus format."""
        metrics = get_metrics().decode("utf-8")

        # Should have HELP and TYPE declarations
        assert "# HELP" in metrics or "safety_proxy" in metrics

        # Should have metric names
        assert "safety_proxy_requests_total" in metrics

    def test_metrics_content_type(self):
        """Test content type for Prometheus."""
        content_type = get_content_type()
        assert "text/plain" in content_type or "openmetrics" in content_type


if __name__ == "__main__":
    pytest.main([__file__, "-v"])


def test_a_decision_reports_policies_rules_models_and_scores(monkeypatch, tmp_path):
    """The metrics that docs/METRICS_AND_AUTOSCALING.md lists come from real decisions."""
    from types import SimpleNamespace

    import proxy.decision_engine as engine

    saved = {}
    router = SimpleNamespace(
        has_loaded_model=lambda: True,
        score=lambda payload: {
            "risk": 0.1,
            "rationale": "max",
            "components": [
                {"name": "llama_guard", "risk": 0.1, "latency_ms": 20.0, "error": None},
                {"name": "shieldgemma", "risk": 0.0, "latency_ms": 0.0, "error": "timeout"},
            ],
        },
    )
    writer = SimpleNamespace(write_decision=lambda **row: saved.update(row))
    monkeypatch.setenv("OPA_ENABLED", "true")
    monkeypatch.setattr(engine, "opa_allow", lambda _: True)
    monkeypatch.setattr(engine, "get_safety_router", lambda: router)
    monkeypatch.setattr(engine, "get_decision_writer", lambda: writer)

    engine.evaluate_request(
        SimpleNamespace(
            context={"agent_id": "metrics-agent", "tool": "read_file", "op": "read"},
            input={"path": "/etc/shadow"},
        )
    )

    text = get_metrics().decode()
    for line in (
        'safety_proxy_policy_duration_seconds_count{policy_type="opa",result="allow"}',
        'safety_proxy_policy_duration_seconds_count{policy_type="dsl",result="deny"}',
        'safety_proxy_policy_hits_total{policy_type="dsl",result="deny",rule_name="workspace:system_path"}',
        'safety_proxy_model_duration_seconds_count{model_name="llama_guard",status="success"}',
        'safety_proxy_model_errors_total{error_type="timeout",model_name="shieldgemma"}',
        "safety_proxy_requests_in_flight 0.0",
    ):
        assert line in text
    assert saved["scores"]["llama_guard"] == 0.1
    assert "shieldgemma" not in saved["scores"]
