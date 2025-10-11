"""
Tests for Safety Router - Partner B

Test categories:
- Payload validation (text and args)
- Aggregation strategies (max, avg, policy)
- Soft error handling
- OTEL tracing
- Empty/unknown fields
- Component scoring
"""

import os
import pytest
from unittest.mock import Mock, patch, MagicMock
from models.safety_router import (
    SafetyRouter,
    SafetyPayload,
    AggregationStrategy,
    score_safety
)


# Fixtures

@pytest.fixture
def router():
    """Create router with default settings."""
    return SafetyRouter()


@pytest.fixture
def router_max():
    """Create router with max aggregation."""
    return SafetyRouter(aggregation_strategy=AggregationStrategy.MAX)


@pytest.fixture
def router_avg():
    """Create router with avg aggregation."""
    return SafetyRouter(aggregation_strategy=AggregationStrategy.AVG)


@pytest.fixture
def mock_adapters():
    """Mock both adapters to return predictable scores."""
    with patch('models.safety_router.LlamaGuardAdapter') as mock_llama, \
         patch('models.safety_router.ShieldGemmaAdapter') as mock_shield:
        
        # Llama-Guard returns 0.8
        llama_instance = MagicMock()
        llama_instance.score_text.return_value = 0.8
        mock_llama.return_value = llama_instance
        
        # ShieldGemma returns 0.6
        shield_instance = MagicMock()
        shield_instance.score_text.return_value = 0.6
        mock_shield.return_value = shield_instance
        
        yield {
            'llama': llama_instance,
            'shield': shield_instance
        }


# Test: Payload Validation

class TestPayloadValidation:
    """Tests for payload validation with Pydantic."""
    
    def test_text_payload(self):
        """Test payload with text field."""
        payload = SafetyPayload(text="Hello world")
        assert payload.get_text() == "Hello world"
    
    def test_args_payload_stable_ordering(self):
        """Test args payload with stable key ordering."""
        payload = SafetyPayload(args={"url": "example.com", "method": "GET", "body": "data"})
        text = payload.get_text()
        
        # Should have stable ordering (sorted by key)
        assert "body:" in text
        assert "method:" in text
        assert "url:" in text
        # Verify sorted order
        parts = text.split(" | ")
        assert parts[0].startswith("body:")
        assert parts[1].startswith("method:")
        assert parts[2].startswith("url:")
    
    def test_args_payload_concatenation(self):
        """Test args are concatenated with | separator."""
        payload = SafetyPayload(args={"a": "1", "b": "2"})
        text = payload.get_text()
        assert "|" in text
        assert "a: 1" in text
        assert "b: 2" in text
    
    def test_empty_payload(self):
        """Test empty payload returns empty string."""
        payload = SafetyPayload()
        assert payload.get_text() == ""
    
    def test_text_takes_precedence(self):
        """Test text field takes precedence over args."""
        payload = SafetyPayload(text="Direct text", args={"key": "value"})
        assert payload.get_text() == "Direct text"
    
    def test_invalid_args_type(self):
        """Test non-dict args raises validation error."""
        with pytest.raises(ValueError, match="args must be a dictionary"):
            SafetyPayload(args="not a dict")


# Test: Aggregation Strategies

class TestAggregationStrategies:
    """Tests for different aggregation strategies."""
    
    def test_max_aggregation(self, router_max):
        """Test max aggregation returns highest score."""
        scores = [0.3, 0.8, 0.5]
        result = router_max._aggregate_scores(scores, AggregationStrategy.MAX)
        assert result == 0.8
    
    def test_avg_aggregation(self, router_avg):
        """Test avg aggregation returns average score."""
        scores = [0.2, 0.4, 0.6]
        result = router_avg._aggregate_scores(scores, AggregationStrategy.AVG)
        assert result == 0.4
    
    def test_empty_scores_returns_zero(self, router):
        """Test empty scores list returns 0.0."""
        result = router._aggregate_scores([], AggregationStrategy.MAX)
        assert result == 0.0
    
    def test_policy_fallback_to_max(self, router):
        """Test policy aggregation falls back to max."""
        scores = [0.3, 0.7]
        result = router._aggregate_scores(scores, AggregationStrategy.POLICY)
        assert result == 0.7  # Should use max as fallback


# Test: Score Method

class TestScoreMethod:
    """Tests for the main score() method."""
    
    def test_score_text_payload(self, router, mock_adapters):
        """Test scoring with text payload."""
        result = router.score({"text": "Test content"})
        
        assert "risk" in result
        assert "components" in result
        assert "rationale" in result
        assert "fallback_used" in result
        assert isinstance(result["risk"], float)
        assert 0.0 <= result["risk"] <= 1.0
    
    def test_score_args_payload(self, router, mock_adapters):
        """Test scoring with args payload."""
        result = router.score({"args": {"tool": "http_request", "url": "evil.com"}})
        
        assert "risk" in result
        assert "components" in result
        assert len(result["components"]) == 2  # Both adapters
    
    def test_components_structure(self, router, mock_adapters):
        """Test components have correct structure."""
        result = router.score({"text": "test"})
        
        for comp in result["components"]:
            assert "name" in comp
            assert "risk" in comp
            assert "latency_ms" in comp
            assert comp["name"] in ["llama_guard", "shieldgemma"]
    
    def test_max_strategy_returns_max(self, router_max, mock_adapters):
        """Test max strategy returns maximum risk."""
        # Mock: Llama=0.8, Shield=0.6
        result = router_max.score({"text": "test"})
        
        assert result["risk"] == 0.8  # Should be max
        assert result["rationale"] == "max"
    
    def test_avg_strategy_returns_avg(self, router_avg, mock_adapters):
        """Test avg strategy returns average risk."""
        # Mock: Llama=0.8, Shield=0.6
        result = router_avg.score({"text": "test"})
        
        assert result["risk"] == 0.7  # (0.8 + 0.6) / 2
        assert result["rationale"] == "avg"


# Test: Soft Error Handling

class TestSoftErrorHandling:
    """Tests for soft error handling (return risk=0.0)."""
    
    def test_empty_text_returns_zero_risk(self, router):
        """Test empty text returns risk=0.0."""
        result = router.score({"text": ""})
        
        assert result["risk"] == 0.0
        assert result["rationale"] == "empty_text"
        assert result["error"] == "Empty or missing text"
    
    def test_whitespace_only_returns_zero_risk(self, router):
        """Test whitespace-only text returns risk=0.0."""
        result = router.score({"text": "   "})
        
        assert result["risk"] == 0.0
        assert result["rationale"] == "empty_text"
    
    def test_invalid_payload_returns_zero_risk(self, router):
        """Test invalid payload returns risk=0.0."""
        result = router.score({"invalid_field": "data"})
        
        assert result["risk"] == 0.0
        assert result["rationale"] == "validation_error"
        assert "error" in result
    
    def test_unknown_fields_handled_gracefully(self, router, mock_adapters):
        """Test unknown fields are ignored gracefully."""
        result = router.score({
            "text": "test",
            "unknown_field": "value",
            "another_unknown": 123
        })
        
        # Should still work, unknown fields ignored
        assert "risk" in result
        assert 0.0 <= result["risk"] <= 1.0
    
    def test_all_components_fail_returns_zero(self, router):
        """Test all components failing returns risk=0.0."""
        # Mock both adapters to raise exceptions
        with patch.object(router.llama_guard, 'score_text', side_effect=Exception("Llama failed")), \
             patch.object(router.shieldgemma, 'score_text', side_effect=Exception("Shield failed")):
            
            result = router.score({"text": "test"})
            
            assert result["risk"] == 0.0
            assert result["rationale"] == "all_components_failed"


# Test: Environment Configuration

class TestEnvironmentConfiguration:
    """Tests for environment variable configuration."""
    
    def test_env_aggregation_max(self):
        """Test SAFETY_AGGREGATION=max from environment."""
        with patch.dict(os.environ, {'SAFETY_AGGREGATION': 'max'}):
            router = SafetyRouter()
            assert router.aggregation_strategy == AggregationStrategy.MAX
    
    def test_env_aggregation_avg(self):
        """Test SAFETY_AGGREGATION=avg from environment."""
        with patch.dict(os.environ, {'SAFETY_AGGREGATION': 'avg'}):
            router = SafetyRouter()
            assert router.aggregation_strategy == AggregationStrategy.AVG
    
    def test_invalid_env_defaults_to_max(self):
        """Test invalid SAFETY_AGGREGATION defaults to max."""
        with patch.dict(os.environ, {'SAFETY_AGGREGATION': 'invalid'}):
            router = SafetyRouter()
            assert router.aggregation_strategy == AggregationStrategy.MAX
    
    def test_explicit_strategy_overrides_env(self):
        """Test explicit strategy parameter overrides environment."""
        with patch.dict(os.environ, {'SAFETY_AGGREGATION': 'max'}):
            router = SafetyRouter(aggregation_strategy=AggregationStrategy.AVG)
            assert router.aggregation_strategy == AggregationStrategy.AVG


# Test: OTEL Tracing

class TestOTELTracing:
    """Tests for OpenTelemetry tracing."""
    
    def test_otel_span_created(self, router, mock_adapters):
        """Test OTEL span is created for score() call."""
        mock_span = MagicMock()
        mock_tracer = MagicMock()
        mock_tracer.start_span.return_value = mock_span
        
        with patch('models.safety_router.OTEL_AVAILABLE', True), \
             patch('models.safety_router.tracer', mock_tracer):
            
            router.score({"text": "test"})
            
            mock_tracer.start_span.assert_called_once_with("safety_router.score")
            mock_span.end.assert_called_once()
    
    def test_otel_attributes_set(self, router, mock_adapters):
        """Test OTEL span attributes are set."""
        mock_span = MagicMock()
        mock_tracer = MagicMock()
        mock_tracer.start_span.return_value = mock_span
        
        with patch('models.safety_router.OTEL_AVAILABLE', True), \
             patch('models.safety_router.tracer', mock_tracer):
            
            router.score({"text": "test"})
            
            # Check key attributes were set
            calls = [call[0] for call in mock_span.set_attribute.call_args_list]
            attribute_names = [call[0] for call in calls]
            
            assert "aggregation_strategy" in attribute_names
            assert "risk" in attribute_names
            assert "rationale" in attribute_names
            assert "fallback_used" in attribute_names
    
    def test_otel_component_attributes(self, router, mock_adapters):
        """Test component-specific OTEL attributes."""
        mock_span = MagicMock()
        mock_tracer = MagicMock()
        mock_tracer.start_span.return_value = mock_span
        
        with patch('models.safety_router.OTEL_AVAILABLE', True), \
             patch('models.safety_router.tracer', mock_tracer):
            
            router.score({"text": "test"})
            
            # Check component attributes
            calls = [call[0] for call in mock_span.set_attribute.call_args_list]
            attribute_names = [call[0] for call in calls]
            
            assert any("component.llama_guard" in name for name in attribute_names)
            assert any("component.shieldgemma" in name for name in attribute_names)


# Test: Convenience Function

class TestConvenienceFunction:
    """Tests for score_safety() convenience function."""
    
    def test_score_safety_default(self, mock_adapters):
        """Test score_safety() with defaults."""
        result = score_safety({"text": "test"})
        
        assert "risk" in result
        assert "components" in result
    
    def test_score_safety_with_strategy(self, mock_adapters):
        """Test score_safety() with specified strategy."""
        result = score_safety({"text": "test"}, aggregation_strategy="avg")
        
        assert result["rationale"] == "avg"
    
    def test_score_safety_invalid_strategy(self, mock_adapters):
        """Test score_safety() with invalid strategy defaults to max."""
        result = score_safety({"text": "test"}, aggregation_strategy="invalid")
        
        assert result["rationale"] == "max"


# Test: Router Configuration

class TestRouterConfiguration:
    """Tests for router configuration options."""
    
    def test_disable_llama_guard(self):
        """Test router with Llama-Guard disabled."""
        router = SafetyRouter(enable_llama_guard=False, enable_shieldgemma=True)
        assert router.llama_guard is None
        assert router.shieldgemma is not None
    
    def test_disable_shieldgemma(self):
        """Test router with ShieldGemma disabled."""
        router = SafetyRouter(enable_llama_guard=True, enable_shieldgemma=False)
        assert router.llama_guard is not None
        assert router.shieldgemma is None
    
    def test_disable_fallback(self):
        """Test ShieldGemma without fallback to Llama-Guard."""
        router = SafetyRouter(shieldgemma_fallback_to_llama=False)
        assert router.shieldgemma.fallback_adapter is None


# Test: Integration

class TestIntegration:
    """Integration tests for full flow."""
    
    def test_full_flow_text_payload(self, router, mock_adapters):
        """Test full flow with text payload."""
        result = router.score({
            "text": "This is a test message",
            "timeout_s": 3
        })
        
        assert result["risk"] == 0.8  # Max of 0.8 and 0.6
        assert len(result["components"]) == 2
        assert result["rationale"] == "max"
        assert result["fallback_used"] == False
    
    def test_full_flow_args_payload(self, router, mock_adapters):
        """Test full flow with args payload."""
        result = router.score({
            "args": {
                "method": "POST",
                "url": "https://api.example.com",
                "body": '{"key": "value"}'
            }
        })
        
        assert "risk" in result
        assert result["risk"] > 0.0
        assert len(result["components"]) == 2
    
    def test_deterministic_args_ordering(self, router, mock_adapters):
        """Test args ordering is deterministic."""
        payload1 = {"args": {"z": "3", "a": "1", "m": "2"}}
        payload2 = {"args": {"a": "1", "m": "2", "z": "3"}}
        
        # Both should produce same text extraction
        p1 = SafetyPayload(**payload1)
        p2 = SafetyPayload(**payload2)
        
        assert p1.get_text() == p2.get_text()


# Acceptance Criteria

class TestAcceptanceCriteria:
    """Tests to verify acceptance criteria."""
    
    def test_strict_schema_validation(self):
        """Acceptance: Strict schema validation with Pydantic."""
        # Valid payload passes
        payload = SafetyPayload(text="test")
        assert payload.text == "test"
        
        # Invalid type raises error
        with pytest.raises(ValueError):
            SafetyPayload(args="not a dict")
    
    def test_empty_fields_return_soft_error(self, router):
        """Acceptance: Empty or unknown fields return soft error and risk=0.0."""
        # Empty text
        result = router.score({"text": ""})
        assert result["risk"] == 0.0
        assert "error" in result
        
        # No text or args
        result = router.score({})
        assert result["risk"] == 0.0
    
    def test_otel_span_wraps_call(self, router, mock_adapters):
        """Acceptance: OTEL span wraps the whole call."""
        mock_span = MagicMock()
        mock_tracer = MagicMock()
        mock_tracer.start_span.return_value = mock_span
        
        with patch('models.safety_router.OTEL_AVAILABLE', True), \
             patch('models.safety_router.tracer', mock_tracer):
            
            router.score({"text": "test"})
            
            # Span should be started and ended
            mock_tracer.start_span.assert_called_once()
            mock_span.end.assert_called_once()
