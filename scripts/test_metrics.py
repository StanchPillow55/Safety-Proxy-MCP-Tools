#!/usr/bin/env python3
"""Test script to verify Prometheus metrics implementation.

This script tests that:
1. Metrics module can be imported and initialized
2. All metrics are properly defined
3. Metrics can be collected and exported
4. Helper functions work correctly
"""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

def test_metrics_import():
    """Test that metrics module can be imported."""
    try:
        from proxy.metrics import (
            init_metrics,
            get_metrics,
            get_content_type,
            track_request,
            track_policy_evaluation,
            track_model_inference,
            track_error,
            update_policy_bundle_info,
            RequestTracker,
        )
        print("✓ Metrics module imported successfully")
        return True
    except ImportError as e:
        print(f"✗ Failed to import metrics module: {e}")
        return False


def test_metrics_initialization():
    """Test that metrics can be initialized."""
    try:
        from proxy.metrics import init_metrics
        init_metrics()
        print("✓ Metrics initialized successfully")
        return True
    except Exception as e:
        print(f"✗ Failed to initialize metrics: {e}")
        return False


def test_metrics_collection():
    """Test that metrics can be collected."""
    try:
        from proxy.metrics import get_metrics, get_content_type
        metrics = get_metrics()
        content_type = get_content_type()
        
        assert isinstance(metrics, bytes), "Metrics should be bytes"
        assert len(metrics) > 0, "Metrics should not be empty"
        assert "text/plain" in content_type, f"Unexpected content type: {content_type}"
        
        print(f"✓ Metrics collected successfully ({len(metrics)} bytes)")
        return True
    except Exception as e:
        print(f"✗ Failed to collect metrics: {e}")
        return False


def test_metrics_content():
    """Test that metrics contain expected metric names."""
    try:
        from proxy.metrics import get_metrics
        metrics = get_metrics().decode('utf-8')
        
        expected_metrics = [
            "safety_proxy_requests_total",
            "safety_proxy_request_duration_seconds",
            "safety_proxy_requests_in_flight",
            "safety_proxy_errors_total",
            "safety_proxy_decisions_total",
            "safety_proxy_risk_score",
            "safety_proxy_policy_duration_seconds",
            "safety_proxy_policy_hits_total",
            "safety_proxy_model_duration_seconds",
            "safety_proxy_model_score",
            "safety_proxy_model_errors_total",
            "safety_proxy_info",
            "safety_proxy_policy_bundle",
        ]
        
        missing_metrics = []
        for metric in expected_metrics:
            if metric not in metrics:
                missing_metrics.append(metric)
        
        if missing_metrics:
            print(f"✗ Missing metrics: {', '.join(missing_metrics)}")
            return False
        
        print(f"✓ All expected metrics present ({len(expected_metrics)} metrics)")
        return True
    except Exception as e:
        print(f"✗ Failed to check metrics content: {e}")
        return False


def test_track_request():
    """Test that request tracking works."""
    try:
        from proxy.metrics import track_request, get_metrics
        
        # Track a sample request
        track_request(
            status="2xx",
            decision="allow",
            agent_id="test_agent",
            tool="test_tool",
            operation="test_op",
            latency_seconds=0.1,
            risk_score_value=0.2,
        )
        
        # Verify metric was recorded
        metrics = get_metrics().decode('utf-8')
        assert 'safety_proxy_requests_total{' in metrics
        
        print("✓ Request tracking works")
        return True
    except Exception as e:
        print(f"✗ Request tracking failed: {e}")
        return False


def test_track_policy():
    """Test that policy tracking works."""
    try:
        from proxy.metrics import track_policy_evaluation, track_policy_hit
        
        # Track policy evaluation
        track_policy_evaluation(
            policy_type="opa",
            result="allow",
            latency_seconds=0.01,
        )
        
        # Track policy hit
        track_policy_hit(
            policy_type="opa",
            rule_name="test_rule",
            result="allow",
        )
        
        print("✓ Policy tracking works")
        return True
    except Exception as e:
        print(f"✗ Policy tracking failed: {e}")
        return False


def test_track_model():
    """Test that model tracking works."""
    try:
        from proxy.metrics import track_model_inference, track_model_error
        
        # Track model inference
        track_model_inference(
            model_name="llama_guard",
            status="success",
            latency_seconds=0.5,
            score_value=0.3,
            category="safe",
        )
        
        # Track model error
        track_model_error(
            model_name="llama_guard",
            error_type="timeout",
        )
        
        print("✓ Model tracking works")
        return True
    except Exception as e:
        print(f"✗ Model tracking failed: {e}")
        return False


def test_request_tracker_context():
    """Test that RequestTracker context manager works."""
    try:
        from proxy.metrics import RequestTracker
        
        with RequestTracker() as tracker:
            tracker.set_metadata(
                status="2xx",
                decision="allow",
                agent_id="test_agent",
                tool="test_tool",
                operation="test_op",
                risk_score_value=0.1,
            )
        
        print("✓ RequestTracker context manager works")
        return True
    except Exception as e:
        print(f"✗ RequestTracker context manager failed: {e}")
        return False


def test_info_metrics():
    """Test that info metrics work."""
    try:
        from proxy.metrics import update_policy_bundle_info, get_metrics
        from datetime import datetime
        
        # Update policy bundle info
        update_policy_bundle_info(
            bundle_sha256="abcd1234",
            loaded_at=datetime.utcnow().isoformat(),
        )
        
        # Verify metric was recorded
        metrics = get_metrics().decode('utf-8')
        assert 'safety_proxy_policy_bundle_info' in metrics
        
        print("✓ Info metrics work")
        return True
    except Exception as e:
        print(f"✗ Info metrics failed: {e}")
        return False


def main():
    """Run all tests."""
    print("=" * 70)
    print("Testing Prometheus Metrics Implementation")
    print("=" * 70)
    print()
    
    tests = [
        ("Import", test_metrics_import),
        ("Initialization", test_metrics_initialization),
        ("Collection", test_metrics_collection),
        ("Content", test_metrics_content),
        ("Track Request", test_track_request),
        ("Track Policy", test_track_policy),
        ("Track Model", test_track_model),
        ("RequestTracker", test_request_tracker_context),
        ("Info Metrics", test_info_metrics),
    ]
    
    passed = 0
    failed = 0
    
    for name, test_func in tests:
        print(f"\n{name}:")
        try:
            if test_func():
                passed += 1
            else:
                failed += 1
        except Exception as e:
            print(f"✗ Test crashed: {e}")
            failed += 1
    
    print()
    print("=" * 70)
    print(f"Results: {passed} passed, {failed} failed")
    print("=" * 70)
    
    if failed > 0:
        sys.exit(1)
    else:
        print("\n✓ All tests passed!")
        sys.exit(0)


if __name__ == "__main__":
    main()
