"""
Tests for OTEL tracing, database persistence, and Slack alerting.

Tests cover:
- Database roundtrip for decision persistence
- OTEL span attribute presence
- Slack alert firing on high-severity rules
- p95 persist latency <10ms target
"""
import pytest
import time
import json
from unittest.mock import Mock, patch, MagicMock
from datetime import datetime

# Import modules to test
from proxy.decision_writer import DecisionWriter, get_decision_writer
from proxy.slack_alerter import SlackAlerter, get_slack_alerter, HIGH_SEVERITY_RULES
from proxy.models import Decision, Base
from proxy.db import engine


class TestDecisionWriter:
    """Tests for DecisionWriter and database persistence."""
    
    @pytest.fixture(autouse=True)
    def setup_db(self):
        """Create test database tables."""
        Base.metadata.create_all(bind=engine)
        yield
        # Cleanup after test
        Base.metadata.drop_all(bind=engine)
    
    def test_write_decision_success(self):
        """Test successful decision write to database."""
        writer = DecisionWriter(max_workers=2)
        
        # Write a decision
        future = writer.write_decision(
            agent_id="test_agent",
            tool="read_file",
            op="call",
            allow=True,
            rules_hit=[],
            scores={"risk": 0.1, "llama_guard": 0.05},
            latency_ms=25,
            trace_id="trace-123",
            span_id="span-456",
            policy_sha="abc123"
        )
        
        # Wait for async write to complete
        decision_id = future.result(timeout=5)
        
        assert decision_id is not None
        assert isinstance(decision_id, int)
        
        writer.shutdown()
    
    def test_write_decision_deny_with_rules(self):
        """Test writing a deny decision with rules hit."""
        writer = DecisionWriter()
        
        future = writer.write_decision(
            agent_id="agent_2",
            tool="delete_file",
            op="call",
            allow=False,
            rules_hit=["DSL:critical_path_write", "OPA:deny_system_access"],
            scores={"risk": 0.9, "llama_guard": 0.85, "shieldgemma": 0.92},
            latency_ms=45,
            trace_id="trace-456",
            span_id="span-789",
            policy_sha="def456"
        )
        
        decision_id = future.result(timeout=5)
        assert decision_id is not None
        
        writer.shutdown()
    
    def test_write_latency_tracking(self):
        """Test that write latencies are tracked correctly."""
        writer = DecisionWriter()
        
        # Write multiple decisions
        for i in range(10):
            future = writer.write_decision(
                agent_id=f"agent_{i}",
                tool="test_tool",
                op="call",
                allow=True,
                rules_hit=[],
                scores={"risk": 0.1},
                latency_ms=10,
                trace_id=f"trace-{i}",
                span_id=f"span-{i}",
                policy_sha="test"
            )
            future.result(timeout=5)
        
        # Check statistics
        stats = writer.get_stats()
        
        assert stats["count"] == 10
        assert stats["min"] >= 0
        assert stats["max"] > 0
        assert stats["mean"] > 0
        assert stats["p50"] > 0
        assert stats["p95"] > 0
        assert stats["p99"] > 0
        
        # Check p95 latency
        p95 = writer.get_p95_latency()
        assert p95 > 0
        
        writer.shutdown()
    
    def test_p95_latency_under_10ms(self):
        """Test that p95 write latency is under 10ms target."""
        writer = DecisionWriter(max_workers=4)
        
        # Write 100 decisions to get good p95 measurement
        start = time.time()
        futures = []
        
        for i in range(100):
            future = writer.write_decision(
                agent_id=f"agent_{i}",
                tool="test_tool",
                op="call",
                allow=i % 2 == 0,  # Alternate allow/deny
                rules_hit=[] if i % 2 == 0 else ["test_rule"],
                scores={"risk": 0.5},
                latency_ms=10,
                trace_id=f"trace-{i}",
                span_id=f"span-{i}",
                policy_sha="test"
            )
            futures.append(future)
        
        # Wait for all writes to complete
        for future in futures:
            future.result(timeout=10)
        
        total_time = time.time() - start
        
        # Check p95 latency
        p95 = writer.get_p95_latency()
        
        print(f"\\np95 latency: {p95:.2f}ms")
        print(f"Total time for 100 writes: {total_time:.2f}s")
        print(f"Stats: {writer.get_stats()}")
        
        # Assert p95 is under 10ms target
        assert p95 < 10.0, f"p95 latency {p95:.2f}ms exceeds 10ms target"
        
        writer.shutdown()
    
    def test_db_roundtrip(self):
        """Test complete database roundtrip: write and read."""
        from sqlalchemy.orm import Session
        from proxy.db import SessionLocal
        
        writer = DecisionWriter()
        
        # Write decision
        test_data = {
            "agent_id": "roundtrip_agent",
            "tool": "test_tool",
            "op": "roundtrip",
            "allow": False,
            "rules_hit": ["rule1", "rule2"],
            "scores": {"risk": 0.75, "test": 0.8},
            "latency_ms": 123,
            "trace_id": "trace-roundtrip",
            "span_id": "span-roundtrip",
            "policy_sha": "roundtrip-sha"
        }
        
        future = writer.write_decision(**test_data)
        decision_id = future.result(timeout=5)
        
        # Read back from database
        db = SessionLocal()
        try:
            decision = db.query(Decision).filter(Decision.id == decision_id).first()
            
            assert decision is not None
            assert decision.agent_id == test_data["agent_id"]
            assert decision.tool == test_data["tool"]
            assert decision.op == test_data["op"]
            assert decision.allow == test_data["allow"]
            assert decision.rules_hit == test_data["rules_hit"]
            assert decision.scores == test_data["scores"]
            assert decision.latency_ms == test_data["latency_ms"]
            assert decision.trace_id == test_data["trace_id"]
            assert decision.span_id == test_data["span_id"]
            assert decision.policy_sha == test_data["policy_sha"]
            assert isinstance(decision.ts, datetime)
        finally:
            db.close()
        
        writer.shutdown()


class TestSlackAlerter:
    """Tests for SlackAlerter and high-severity alerting."""
    
    def test_should_alert_high_severity(self):
        """Test that high-severity rules trigger alerts."""
        alerter = SlackAlerter(webhook_url="http://test.slack.com/webhook")
        
        # Test with high-severity rule
        assert alerter.should_alert(["DSL:critical_path_write"])
        assert alerter.should_alert(["OPA:deny_system_access"])
        assert alerter.should_alert(["DSL:code_execution", "other_rule"])
        
        # Test with non-high-severity rules
        assert not alerter.should_alert([])
        assert not alerter.should_alert(["DSL:benign_rule"])
        assert not alerter.should_alert(["other_rule", "another_rule"])
        
        alerter.shutdown()
    
    def test_alert_disabled_without_webhook(self):
        """Test that alerting is disabled without webhook URL."""
        alerter = SlackAlerter(webhook_url=None)
        
        assert not alerter.enabled
        
        # Alert should not raise error, just log warning
        alerter.alert(
            agent_id="test",
            tool="test",
            op="test",
            rules_hit=["DSL:critical_path_write"],
            risk_score=0.9,
            trace_id="test",
            span_id="test"
        )
        
        alerter.shutdown()
    
    @patch('requests.post')
    def test_alert_sends_webhook(self, mock_post):
        """Test that alert sends webhook request."""
        # Mock successful response
        mock_response = Mock()
        mock_response.status_code = 200
        mock_post.return_value = mock_response
        
        alerter = SlackAlerter(webhook_url="http://test.slack.com/webhook")
        
        # Send alert
        alerter.alert(
            agent_id="test_agent",
            tool="delete_file",
            op="call",
            rules_hit=["DSL:critical_path_write", "OPA:deny_system_access"],
            risk_score=0.95,
            trace_id="trace-123",
            span_id="span-456",
            context={"additional": "info"}
        )
        
        # Wait for async alert to process
        time.sleep(0.5)
        
        # Verify webhook was called
        assert mock_post.called
        call_args = mock_post.call_args
        
        # Check webhook URL
        assert call_args[0][0] == "http://test.slack.com/webhook"
        
        # Check message payload
        payload = call_args[1]["json"]
        assert "blocks" in payload
        assert any("High-Severity" in str(block) for block in payload["blocks"])
        
        alerter.shutdown()
    
    @patch('requests.post')
    def test_no_alert_for_non_high_severity(self, mock_post):
        """Test that non-high-severity rules don't trigger alerts."""
        alerter = SlackAlerter(webhook_url="http://test.slack.com/webhook")
        
        # Send alert with non-high-severity rules
        alerter.alert(
            agent_id="test_agent",
            tool="read_file",
            op="call",
            rules_hit=["DSL:benign_rule"],
            risk_score=0.2,
            trace_id="trace-123",
            span_id="span-456"
        )
        
        # Wait a bit
        time.sleep(0.5)
        
        # Verify webhook was NOT called
        assert not mock_post.called
        
        alerter.shutdown()
    
    @patch('requests.post')
    def test_alert_includes_context(self, mock_post):
        """Test that alert includes additional context."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_post.return_value = mock_response
        
        alerter = SlackAlerter(webhook_url="http://test.slack.com/webhook")
        
        context = {
            "rationale": "Critical system file access",
            "sources": "DSL, OPA"
        }
        
        alerter.alert(
            agent_id="test_agent",
            tool="delete_file",
            op="call",
            rules_hit=["DSL:system_file_access"],
            risk_score=0.95,
            trace_id="trace-123",
            span_id="span-456",
            context=context
        )
        
        time.sleep(0.5)
        
        # Check that context is in payload
        payload = mock_post.call_args[1]["json"]
        payload_str = json.dumps(payload)
        assert "Critical system file access" in payload_str
        assert "DSL, OPA" in payload_str
        
        alerter.shutdown()
    
    def test_high_severity_rules_intersection(self):
        """Test that alert correctly identifies high-severity rule intersection."""
        custom_high_sev = {"CUSTOM:high_sev_rule", "CUSTOM:another_high_sev"}
        alerter = SlackAlerter(
            webhook_url="http://test.slack.com/webhook",
            high_severity_rules=custom_high_sev
        )
        
        # Should alert on custom high-severity rules
        assert alerter.should_alert(["CUSTOM:high_sev_rule"])
        assert alerter.should_alert(["CUSTOM:high_sev_rule", "other_rule"])
        assert alerter.should_alert(["CUSTOM:another_high_sev"])
        
        # Should NOT alert on non-matching rules
        assert not alerter.should_alert(["different_rule"])
        assert not alerter.should_alert([])
        
        alerter.shutdown()


class TestOTELIntegration:
    """Tests for OTEL tracing integration."""
    
    @patch('proxy.decision_engine.tracer')
    def test_span_attributes_present(self, mock_tracer):
        """Test that all required OTEL span attributes are set."""
        # Create mock span
        mock_span = MagicMock()
        mock_span_context = MagicMock()
        mock_span_context.trace_id = 12345
        mock_span_context.span_id = 67890
        mock_span.get_span_context.return_value = mock_span_context
        mock_tracer.start_span.return_value = mock_span
        
        # Import and test decision engine
        from proxy.decision_engine import evaluate_request
        
        # Create mock payload
        payload = MagicMock()
        payload.context.model_dump.return_value = {
            "agent_id": "test_agent",
            "tool": "test_tool",
            "op": "test_op"
        }
        payload.input = {"test": "data"}
        
        # Mock all the evaluation functions
        with patch('proxy.decision_engine.opa_allow', return_value=True), \
             patch('proxy.decision_engine.dsl_evaluate', return_value={"deny": False, "rules_hit": []}), \
             patch('proxy.decision_engine.get_safety_router') as mock_router, \
             patch('proxy.decision_engine.get_decision_writer') as mock_writer, \
             patch('proxy.decision_engine.get_slack_alerter') as mock_alerter:
            
            # Mock router
            mock_router_instance = MagicMock()
            mock_router_instance.score.return_value = {"risk": 0.1, "rationale": "low_risk"}
            mock_router.return_value = mock_router_instance
            
            # Mock writer
            mock_writer_instance = MagicMock()
            mock_writer.return_value = mock_writer_instance
            
            # Mock alerter
            mock_alerter_instance = MagicMock()
            mock_alerter.return_value = mock_alerter_instance
            
            # Evaluate request
            result = evaluate_request(payload)
            
            # Verify span attributes were set
            span_attrs = {}
            for call in mock_span.set_attribute.call_args_list:
                key, value = call[0]
                span_attrs[key] = value
            
            # Check required attributes
            assert "agent_id" in span_attrs
            assert "tool" in span_attrs
            assert "op" in span_attrs
            assert "trace_id" in span_attrs
            assert "span_id" in span_attrs
            assert "decision.allow" in span_attrs
            assert "decision.risk" in span_attrs
            assert "decision.rules_hit" in span_attrs
            assert "decision.latency_ms" in span_attrs
            assert "policy.bundle_sha256" in span_attrs
            
            # Verify span was ended
            assert mock_span.end.called


class TestEndToEndIntegration:
    """End-to-end integration tests."""
    
    @pytest.fixture(autouse=True)
    def setup_db(self):
        """Create test database tables."""
        Base.metadata.create_all(bind=engine)
        yield
        Base.metadata.drop_all(bind=engine)
    
    @patch('requests.post')
    def test_high_severity_deny_triggers_alert_and_persistence(self, mock_post):
        """Test that a high-severity deny triggers both DB write and Slack alert."""
        # Mock Slack response
        mock_response = Mock()
        mock_response.status_code = 200
        mock_post.return_value = mock_response
        
        writer = DecisionWriter()
        alerter = SlackAlerter(webhook_url="http://test.slack.com/webhook")
        
        # Simulate a high-severity deny decision
        test_data = {
            "agent_id": "test_agent",
            "tool": "delete_file",
            "op": "call",
            "allow": False,
            "rules_hit": ["DSL:critical_path_write", "OPA:deny_system_access"],
            "scores": {"risk": 0.95},
            "latency_ms": 50,
            "trace_id": "trace-e2e",
            "span_id": "span-e2e",
            "policy_sha": "e2e-test"
        }
        
        # Write decision
        future = writer.write_decision(**test_data)
        decision_id = future.result(timeout=5)
        
        # Send alert
        alerter.alert(
            agent_id=test_data["agent_id"],
            tool=test_data["tool"],
            op=test_data["op"],
            rules_hit=test_data["rules_hit"],
            risk_score=test_data["scores"]["risk"],
            trace_id=test_data["trace_id"],
            span_id=test_data["span_id"]
        )
        
        # Wait for async operations
        time.sleep(1)
        
        # Verify database write
        from proxy.db import SessionLocal
        db = SessionLocal()
        try:
            decision = db.query(Decision).filter(Decision.id == decision_id).first()
            assert decision is not None
            assert decision.allow is False
            assert "DSL:critical_path_write" in decision.rules_hit
        finally:
            db.close()
        
        # Verify Slack alert was sent
        assert mock_post.called
        
        writer.shutdown()
        alerter.shutdown()


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
