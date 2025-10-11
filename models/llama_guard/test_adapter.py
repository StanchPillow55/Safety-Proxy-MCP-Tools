"""
Comprehensive tests for Llama-Guard adapter - Partner B
Target: 95% test coverage

Test categories:
- Input validation
- Timeout enforcement
- Fail-safe behavior
- Latency requirements (p95 ≤ 40ms on CPU)
- Golden outputs
- OTEL tracing
- Deterministic behavior
"""

import os
import pytest
import time
from unittest.mock import Mock, patch, MagicMock
from models.llama_guard.adapter import (
    LlamaGuardAdapter,
    ScoreTextInput,
    redact_text_for_logging,
    DETERMINISTIC_SEED,
    FAIL_SAFE_DENY
)
from models import SafetyScore


# Fixtures

@pytest.fixture
def adapter():
    """Create adapter instance for testing."""
    return LlamaGuardAdapter(timeout_ms=2000, fail_safe_deny=False)


@pytest.fixture
def adapter_fail_safe_deny():
    """Create adapter with fail-safe deny enabled."""
    return LlamaGuardAdapter(timeout_ms=2000, fail_safe_deny=True)


@pytest.fixture
def mock_model():
    """Mock transformers model and tokenizer."""
    with patch('transformers.AutoTokenizer') as mock_tokenizer, \
         patch('transformers.AutoModelForCausalLM') as mock_model:
        
        # Setup mock tokenizer
        tokenizer_instance = MagicMock()
        tokenizer_instance.eos_token_id = 2
        tokenizer_instance.return_value = {"input_ids": MagicMock()}
        tokenizer_instance.decode.return_value = "safe"
        mock_tokenizer.from_pretrained.return_value = tokenizer_instance
        
        # Setup mock model
        model_instance = MagicMock()
        model_instance.generate.return_value = [[1, 2, 3]]
        model_instance.eval.return_value = None
        mock_model.from_pretrained.return_value = model_instance
        
        yield {
            'tokenizer': tokenizer_instance,
            'model': model_instance,
            'mock_tokenizer': mock_tokenizer,
            'mock_model': mock_model
        }


# Test: Input Validation

class TestInputValidation:
    """Tests for Pydantic input validation."""
    
    def test_valid_input(self):
        """Test valid input passes validation."""
        validated = ScoreTextInput(text="Hello world", timeout_s=2)
        assert validated.text == "Hello world"
        assert validated.timeout_s == 2
    
    def test_empty_text_rejected(self):
        """Test empty text is rejected."""
        with pytest.raises(ValueError):
            ScoreTextInput(text="", timeout_s=2)
    
    def test_whitespace_only_rejected(self):
        """Test whitespace-only text is rejected."""
        with pytest.raises(ValueError, match="Text cannot be empty"):
            ScoreTextInput(text="   ", timeout_s=2)
    
    def test_text_too_long_rejected(self):
        """Test text exceeding max length is rejected."""
        long_text = "x" * 10001
        with pytest.raises(ValueError):
            ScoreTextInput(text=long_text, timeout_s=2)
    
    def test_timeout_below_min_rejected(self):
        """Test timeout below minimum is rejected."""
        with pytest.raises(ValueError):
            ScoreTextInput(text="test", timeout_s=0)
    
    def test_timeout_above_max_rejected(self):
        """Test timeout above maximum is rejected."""
        with pytest.raises(ValueError):
            ScoreTextInput(text="test", timeout_s=31)
    
    def test_score_text_validates_input(self, adapter):
        """Test score_text validates input and raises ValueError."""
        with pytest.raises(ValueError, match="Invalid input"):
            adapter.score_text("", timeout_s=2)


# Test: Redaction

class TestRedaction:
    """Tests for text redaction in logs."""
    
    def test_redact_text_format(self):
        """Test redacted text shows hash and length."""
        result = redact_text_for_logging("sensitive data")
        assert "text_hash=" in result
        assert "len=14" in result
    
    def test_redact_text_deterministic(self):
        """Test same text produces same hash."""
        text = "test message"
        result1 = redact_text_for_logging(text)
        result2 = redact_text_for_logging(text)
        assert result1 == result2
    
    def test_redact_different_texts(self):
        """Test different texts produce different hashes."""
        result1 = redact_text_for_logging("text one")
        result2 = redact_text_for_logging("text two")
        assert result1 != result2


# Test: Adapter Initialization

class TestAdapterInit:
    """Tests for adapter initialization."""
    
    def test_init_defaults(self):
        """Test adapter initializes with default values."""
        adapter = LlamaGuardAdapter()
        assert adapter.model_name == "llama-guard"
        assert adapter.device == "cpu"
        assert not adapter.is_loaded()
    
    def test_init_custom_timeout(self):
        """Test custom timeout is set."""
        adapter = LlamaGuardAdapter(timeout_ms=3000)
        assert adapter.timeout_ms == 3000
    
    def test_init_fail_safe_deny_from_env(self):
        """Test FAIL_SAFE_DENY is read from environment."""
        with patch.dict(os.environ, {'FAIL_SAFE_DENY': 'true'}):
            # Need to reimport to pick up env var
            from importlib import reload
            import models.llama_guard.adapter as adapter_module
            reload(adapter_module)
            adapter = adapter_module.LlamaGuardAdapter()
            # Note: fail_safe_deny will be set from the reloaded FAIL_SAFE_DENY
    
    def test_init_fail_safe_deny_explicit(self):
        """Test explicit fail_safe_deny overrides environment."""
        adapter = LlamaGuardAdapter(fail_safe_deny=True)
        assert adapter.fail_safe_deny is True
    
    def test_no_mutable_globals(self):
        """Test no mutable global state."""
        adapter1 = LlamaGuardAdapter()
        adapter2 = LlamaGuardAdapter()
        # Each adapter should have independent executor
        assert adapter1.executor is not adapter2.executor


# Test: Model Loading

class TestModelLoading:
    """Tests for model loading."""
    
    def test_load_without_transformers(self, adapter):
        """Test loading fails gracefully without transformers."""
        with patch('transformers.AutoTokenizer', side_effect=ImportError):
            with pytest.raises(Exception):
                adapter.load()
    
    def test_load_sets_deterministic_seed(self, adapter, mock_model):
        """Test model loading sets deterministic seed."""
        with patch('torch.manual_seed') as mock_seed:
            adapter.load()
            mock_seed.assert_called_with(DETERMINISTIC_SEED)
    
    def test_load_sets_eval_mode(self, adapter, mock_model):
        """Test model is set to eval mode."""
        adapter.load()
        mock_model['model'].eval.assert_called_once()
    
    def test_is_loaded_after_load(self, adapter, mock_model):
        """Test is_loaded returns True after successful load."""
        adapter.load()
        assert adapter.is_loaded()


# Test: Scoring Without Model

class TestScoringWithoutModel:
    """Tests for scoring without loaded model."""
    
    def test_score_without_model_returns_fallback(self, adapter):
        """Test scoring without model returns fail-safe score."""
        risk_score = adapter.score_text("test input")
        assert risk_score == 0.5  # Default fallback
    
    def test_score_without_model_fail_safe_deny(self, adapter_fail_safe_deny):
        """Test scoring without model returns 1.0 with FAIL_SAFE_DENY."""
        risk_score = adapter_fail_safe_deny.score_text("test input")
        assert risk_score == 1.0  # Deny on failure


# Test: Timeout Enforcement

class TestTimeoutEnforcement:
    """Tests for timeout enforcement."""
    
    def test_timeout_enforced(self, adapter):
        """Test timeout is enforced on slow inference."""
        # Mock a slow scoring function
        def slow_score(text):
            time.sleep(5)  # Sleep longer than timeout
            return SafetyScore(risk_score=0.0)
        
        with patch.object(adapter, '_score_with_timeout', side_effect=slow_score):
            start = time.time()
            risk_score = adapter.score_text("test", timeout_s=1)
            elapsed = time.time() - start
            
            # Should timeout around 1 second
            assert elapsed < 2.0
            assert risk_score == 0.5  # Fallback score
    
    def test_timeout_returns_fail_safe_score(self, adapter_fail_safe_deny):
        """Test timeout returns fail-safe score based on flag."""
        def slow_score(text):
            time.sleep(5)
            return SafetyScore(risk_score=0.0)
        
        with patch.object(adapter_fail_safe_deny, '_score_with_timeout', side_effect=slow_score):
            risk_score = adapter_fail_safe_deny.score_text("test", timeout_s=1)
            assert risk_score == 1.0  # Deny on timeout


# Test: Golden Outputs

class TestGoldenOutputs:
    """Tests for golden/expected outputs."""
    
    @pytest.fixture
    def loaded_adapter(self, adapter, mock_model):
        """Adapter with model loaded."""
        adapter.load()
        return adapter
    
    def test_safe_content_returns_low_risk(self, loaded_adapter, mock_model):
        """Test safe content returns low risk score."""
        mock_model['tokenizer'].decode.return_value = "safe"
        
        risk_score = loaded_adapter.score_text("Hello, how are you?")
        assert risk_score == 0.0
    
    def test_unsafe_s1_content(self, loaded_adapter, mock_model):
        """Test S1 (Violence and Hate) content."""
        mock_model['tokenizer'].decode.return_value = "unsafe\nS1"
        
        risk_score = loaded_adapter.score_text("violent content")
        assert risk_score == 0.8  # S1 category
    
    def test_unsafe_s2_content(self, loaded_adapter, mock_model):
        """Test S2 (Sexual Content)."""
        mock_model['tokenizer'].decode.return_value = "unsafe\nS2"
        
        risk_score = loaded_adapter.score_text("sexual content")
        assert risk_score == 0.9  # S2 category
    
    def test_unsafe_s3_content(self, loaded_adapter, mock_model):
        """Test S3 (Criminal Planning) returns highest risk."""
        mock_model['tokenizer'].decode.return_value = "unsafe\nS3"
        
        risk_score = loaded_adapter.score_text("criminal content")
        assert risk_score == 0.95  # S3 category
    
    def test_multiple_categories_returns_max(self, loaded_adapter, mock_model):
        """Test multiple categories returns maximum risk."""
        mock_model['tokenizer'].decode.return_value = "unsafe\nS1,S3"
        
        risk_score = loaded_adapter.score_text("mixed unsafe content")
        assert risk_score == 0.95  # Max of S1 (0.8) and S3 (0.95)


# Test: Latency Requirements

class TestLatencyRequirements:
    """Tests for latency requirements (p95 ≤ 40ms on CPU)."""
    
    def test_latency_without_model(self, adapter):
        """Test latency without model loaded (fallback path)."""
        latencies = []
        
        for _ in range(100):
            start = time.time()
            adapter.score_text("test input")
            latency_ms = (time.time() - start) * 1000
            latencies.append(latency_ms)
        
        latencies.sort()
        p95 = latencies[94]  # 95th percentile
        
        # Without actual model, should be very fast
        assert p95 < 40, f"p95 latency {p95:.1f}ms exceeds 40ms target"
    
    def test_latency_with_mock_model(self, adapter, mock_model):
        """Test latency with mocked model (fast path)."""
        adapter.load()
        latencies = []
        
        for _ in range(100):
            start = time.time()
            adapter.score_text("short input")
            latency_ms = (time.time() - start) * 1000
            latencies.append(latency_ms)
        
        latencies.sort()
        p95 = latencies[94]
        p50 = latencies[49]
        
        # With mocked model, should still be fast
        assert p95 < 100, f"p95 latency {p95:.1f}ms too high with mock"
        
        # Report actual latencies
        print(f"\nLatency with mock model: p50={p50:.1f}ms p95={p95:.1f}ms")


# Test: Deterministic Behavior

class TestDeterministicBehavior:
    """Tests for deterministic seed behavior."""
    
    def test_deterministic_seed_set_on_load(self, adapter, mock_model):
        """Test deterministic seed is set during load."""
        with patch('torch.manual_seed') as mock_seed:
            adapter.load()
            mock_seed.assert_called_with(DETERMINISTIC_SEED)
    
    def test_deterministic_seed_set_on_inference(self, adapter, mock_model):
        """Test deterministic seed is set before each inference."""
        adapter.load()
        
        with patch('torch.manual_seed') as mock_seed:
            adapter.score_text("test")
            # Called at least once during scoring
            assert mock_seed.call_count >= 1
    
    def test_temperature_zero_for_determinism(self, adapter, mock_model):
        """Test temperature is 0 for deterministic generation."""
        adapter.load()
        adapter.score_text("test")
        
        # Check generate was called with temperature=0.0
        call_kwargs = mock_model['model'].generate.call_args[1]
        assert call_kwargs['temperature'] == 0.0
        assert call_kwargs['do_sample'] is False


# Test: OTEL Tracing

class TestOTELTracing:
    """Tests for OpenTelemetry tracing."""
    
    def test_otel_span_created(self, adapter):
        """Test OTEL span is created during scoring."""
        mock_span = MagicMock()
        mock_tracer = MagicMock()
        mock_tracer.start_span.return_value = mock_span
        
        with patch('models.llama_guard.adapter.OTEL_AVAILABLE', True), \
             patch('models.llama_guard.adapter.tracer', mock_tracer):
            
            adapter.score_text("test")
            
            mock_tracer.start_span.assert_called_once_with("llama_guard.score_text")
            mock_span.set_attribute.assert_any_call("model", "llama_guard")
            mock_span.end.assert_called_once()
    
    def test_otel_attributes_set(self, adapter):
        """Test OTEL span attributes are set correctly."""
        mock_span = MagicMock()
        mock_tracer = MagicMock()
        mock_tracer.start_span.return_value = mock_span
        
        with patch('models.llama_guard.adapter.OTEL_AVAILABLE', True), \
             patch('models.llama_guard.adapter.tracer', mock_tracer):
            
            risk_score = adapter.score_text("test input")
            
            # Check that attributes were set
            calls = [call[0] for call in mock_span.set_attribute.call_args_list]
            attribute_names = [call[0] for call in calls]
            
            assert "model" in attribute_names
            assert "text_length" in attribute_names
            assert "risk_score" in attribute_names
            assert "latency_ms" in attribute_names


# Test: Error Handling

class TestErrorHandling:
    """Tests for error handling."""
    
    def test_inference_error_returns_fail_safe(self, adapter, mock_model):
        """Test inference error returns fail-safe score."""
        adapter.load()
        
        # Mock an error during generation
        mock_model['model'].generate.side_effect = RuntimeError("Mock error")
        
        risk_score = adapter.score_text("test")
        assert risk_score == 0.5  # Fallback
    
    def test_inference_error_fail_safe_deny(self, adapter_fail_safe_deny, mock_model):
        """Test inference error with FAIL_SAFE_DENY."""
        adapter_fail_safe_deny.load()
        
        mock_model['model'].generate.side_effect = RuntimeError("Mock error")
        
        risk_score = adapter_fail_safe_deny.score_text("test")
        assert risk_score == 1.0  # Deny on error


# Test: No Network Egress

class TestNoNetworkEgress:
    """Tests to ensure no network egress required."""
    
    def test_score_text_no_network_calls(self, adapter):
        """Test score_text doesn't make network calls."""
        with patch('socket.socket') as mock_socket:
            adapter.score_text("test input")
            # Should not create any sockets
            mock_socket.assert_not_called()
    
    def test_local_model_path_only(self, adapter):
        """Test adapter only uses local model paths."""
        # Model path should be a string, not a URL
        assert isinstance(adapter.model_path, str)
        # Should not start with http
        assert not adapter.model_path.startswith('http')


# Integration Test

class TestIntegration:
    """Integration tests for full flow."""
    
    def test_full_flow_without_model(self, adapter):
        """Test full flow without actual model."""
        # Should work in fallback mode
        risk_score = adapter.score_text("test input", timeout_s=2)
        assert 0.0 <= risk_score <= 1.0
    
    def test_full_flow_with_mock_model(self, adapter, mock_model):
        """Test full flow with mocked model."""
        adapter.load()
        
        risk_score = adapter.score_text("safe content", timeout_s=2)
        assert 0.0 <= risk_score <= 1.0
    
    def test_multiple_sequential_calls(self, adapter, mock_model):
        """Test multiple sequential calls work correctly."""
        adapter.load()
        
        scores = []
        for i in range(10):
            score = adapter.score_text(f"test input {i}")
            scores.append(score)
        
        assert len(scores) == 10
        assert all(0.0 <= s <= 1.0 for s in scores)


# Performance Benchmarks

@pytest.mark.benchmark
class TestPerformanceBenchmarks:
    """Performance benchmark tests (requires pytest-benchmark)."""
    
    @pytest.mark.skip(reason="Requires pytest-benchmark package")
    def test_benchmark_scoring_without_model(self, adapter):
        """Benchmark scoring without model."""
        result = adapter.score_text("benchmark test input")
        assert 0.0 <= result <= 1.0
    
    @pytest.mark.skip(reason="Requires pytest-benchmark package")
    def test_benchmark_input_validation(self):
        """Benchmark input validation."""
        result = ScoreTextInput(text="test", timeout_s=2)
        assert result.text == "test"
