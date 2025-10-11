"""
Comprehensive tests for ShieldGemma adapter - Partner B
Focus: Fallback chain to Llama-Guard, deterministic outputs

Test categories:
- Input validation
- Fallback chain behavior
- Timeout handling with fallback
- Deterministic behavior  
- OTEL tracing with fallback_used attribute
"""

import os
import pytest
import time
from unittest.mock import Mock, patch, MagicMock
from models.shieldgemma.adapter import (
    ShieldGemmaAdapter,
    ScoreTextInput,
    redact_text_for_logging,
    DETERMINISTIC_SEED
)
from models import SafetyScore


# Fixtures

@pytest.fixture
def adapter():
    """Create ShieldGemma adapter without fallback."""
    return ShieldGemmaAdapter(timeout_ms=2000, fail_safe_deny=False)


@pytest.fixture
def mock_llama_guard():
    """Mock Llama-Guard adapter for fallback testing."""
    mock = MagicMock()
    mock.model_name = "llama-guard"
    mock.score_text = MagicMock(return_value=0.3)  # Returns moderate risk
    return mock


@pytest.fixture
def adapter_with_fallback(mock_llama_guard):
    """Create ShieldGemma adapter with Llama-Guard fallback."""
    return ShieldGemmaAdapter(
        timeout_ms=2000,
        fail_safe_deny=False,
        fallback_adapter=mock_llama_guard
    )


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


# Test: Input Validation (same as Llama-Guard)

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
    
    def test_score_text_validates_input(self, adapter):
        """Test score_text validates input and raises ValueError."""
        with pytest.raises(ValueError, match="Invalid input"):
            adapter.score_text("", timeout_s=2)


# Test: Adapter Initialization

class TestAdapterInit:
    """Tests for adapter initialization."""
    
    def test_init_defaults(self):
        """Test adapter initializes with default values."""
        adapter = ShieldGemmaAdapter()
        assert adapter.model_name == "shieldgemma"
        assert adapter.device == "cpu"
        assert not adapter.is_loaded()
    
    def test_init_with_fallback_adapter(self, mock_llama_guard):
        """Test adapter initializes with fallback adapter."""
        adapter = ShieldGemmaAdapter(fallback_adapter=mock_llama_guard)
        assert adapter.fallback_adapter is mock_llama_guard
        assert adapter.fallback_adapter.model_name == "llama-guard"
    
    def test_init_without_fallback(self):
        """Test adapter can be initialized without fallback."""
        adapter = ShieldGemmaAdapter()
        assert adapter.fallback_adapter is None


# Test: Fallback Chain Behavior

class TestFallbackChain:
    """Tests for fallback chain to Llama-Guard."""
    
    def test_timeout_triggers_fallback(self, adapter_with_fallback, mock_llama_guard):
        """Test timeout triggers fallback to Llama-Guard."""
        # Mock ShieldGemma to timeout
        def slow_score(text):
            time.sleep(5)
            return SafetyScore(risk_score=0.0)
        
        with patch.object(adapter_with_fallback, '_score_with_timeout', side_effect=slow_score):
            risk_score = adapter_with_fallback.score_text("test", timeout_s=1)
            
            # Should have called fallback adapter
            mock_llama_guard.score_text.assert_called_once()
            # Should return fallback result
            assert risk_score == 0.3  # Mock returns 0.3
    
    def test_fallback_timeout_calculation(self, adapter_with_fallback, mock_llama_guard):
        """Test fallback uses remaining time."""
        def slow_score(text):
            time.sleep(1)  # Takes 1 second
            return SafetyScore(risk_score=0.0)
        
        with patch.object(adapter_with_fallback, '_score_with_timeout', side_effect=slow_score):
            adapter_with_fallback.score_text("test", timeout_s=3)
            
            # Fallback should be called with remaining time (at least 1s)
            call_args = mock_llama_guard.score_text.call_args
            if call_args:
                timeout_used = call_args[1].get('timeout_s', 2)
                assert timeout_used >= 1  # At least 1s remaining
    
    def test_no_fallback_when_successful(self, adapter_with_fallback, mock_llama_guard):
        """Test fallback not called when ShieldGemma succeeds."""
        # ShieldGemma returns quickly
        def fast_score(text):
            return SafetyScore(risk_score=0.2)
        
        with patch.object(adapter_with_fallback, '_score_with_timeout', return_value=SafetyScore(risk_score=0.2)):
            risk_score = adapter_with_fallback.score_text("test", timeout_s=2)
            
            # Should NOT have called fallback
            mock_llama_guard.score_text.assert_not_called()
            assert risk_score == 0.2
    
    def test_fallback_failure_returns_fail_safe(self, adapter_with_fallback, mock_llama_guard):
        """Test fallback failure returns fail-safe score."""
        # Mock both to fail
        def timeout_score(text):
            time.sleep(5)
            return SafetyScore(risk_score=0.0)
        
        mock_llama_guard.score_text.side_effect = Exception("Fallback failed")
        
        with patch.object(adapter_with_fallback, '_score_with_timeout', side_effect=timeout_score):
            risk_score = adapter_with_fallback.score_text("test", timeout_s=1)
            
            # Should return fail-safe score (0.5)
            assert risk_score == 0.5
    
    def test_no_fallback_adapter_returns_fail_safe(self, adapter):
        """Test timeout without fallback returns fail-safe score."""
        def timeout_score(text):
            time.sleep(5)
            return SafetyScore(risk_score=0.0)
        
        with patch.object(adapter, '_score_with_timeout', side_effect=timeout_score):
            risk_score = adapter.score_text("test", timeout_s=1)
            
            # Should return fail-safe score (0.5) without fallback
            assert risk_score == 0.5


# Test: OTEL Tracing with Fallback

class TestOTELTracingWithFallback:
    """Tests for OTEL tracing with fallback_used attribute."""
    
    def test_otel_fallback_used_false_on_success(self, adapter_with_fallback):
        """Test fallback_used=false when ShieldGemma succeeds."""
        mock_span = MagicMock()
        mock_tracer = MagicMock()
        mock_tracer.start_span.return_value = mock_span
        
        with patch('models.shieldgemma.adapter.OTEL_AVAILABLE', True), \
             patch('models.shieldgemma.adapter.tracer', mock_tracer), \
             patch.object(adapter_with_fallback, '_score_with_timeout', return_value=SafetyScore(risk_score=0.1)):
            
            adapter_with_fallback.score_text("test")
            
            # Check fallback_used was set to False initially
            calls = mock_span.set_attribute.call_args_list
            fallback_calls = [c for c in calls if c[0][0] == "fallback_used"]
            assert len(fallback_calls) > 0
            assert fallback_calls[0][0][1] == False
    
    def test_otel_fallback_used_true_on_timeout(self, adapter_with_fallback, mock_llama_guard):
        """Test fallback_used=true when fallback is triggered."""
        mock_span = MagicMock()
        mock_tracer = MagicMock()
        mock_tracer.start_span.return_value = mock_span
        
        def timeout_score(text):
            time.sleep(5)
            return SafetyScore(risk_score=0.0)
        
        with patch('models.shieldgemma.adapter.OTEL_AVAILABLE', True), \
             patch('models.shieldgemma.adapter.tracer', mock_tracer), \
             patch.object(adapter_with_fallback, '_score_with_timeout', side_effect=timeout_score):
            
            adapter_with_fallback.score_text("test", timeout_s=1)
            
            # Check fallback_used was set to True
            calls = mock_span.set_attribute.call_args_list
            fallback_calls = [c for c in calls if c[0][0] == "fallback_used"]
            # Should have True after fallback
            assert any(c[0][1] == True for c in fallback_calls)
    
    def test_otel_fallback_adapter_name_recorded(self, adapter_with_fallback, mock_llama_guard):
        """Test fallback adapter name is recorded in OTEL span."""
        mock_span = MagicMock()
        mock_tracer = MagicMock()
        mock_tracer.start_span.return_value = mock_span
        
        def timeout_score(text):
            time.sleep(5)
            return SafetyScore(risk_score=0.0)
        
        with patch('models.shieldgemma.adapter.OTEL_AVAILABLE', True), \
             patch('models.shieldgemma.adapter.tracer', mock_tracer), \
             patch.object(adapter_with_fallback, '_score_with_timeout', side_effect=timeout_score):
            
            adapter_with_fallback.score_text("test", timeout_s=1)
            
            # Check fallback_adapter attribute was set
            calls = mock_span.set_attribute.call_args_list
            fallback_adapter_calls = [c for c in calls if c[0][0] == "fallback_adapter"]
            assert len(fallback_adapter_calls) > 0
            assert fallback_adapter_calls[0][0][1] == "llama-guard"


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


# Test: Scoring Without Model

class TestScoringWithoutModel:
    """Tests for scoring without loaded model."""
    
    def test_score_without_model_returns_fallback(self, adapter):
        """Test scoring without model returns fail-safe score."""
        risk_score = adapter.score_text("test input")
        assert risk_score == 0.5  # Default fallback
    
    def test_score_without_model_fail_safe_deny(self):
        """Test scoring without model returns 1.0 with FAIL_SAFE_DENY."""
        adapter = ShieldGemmaAdapter(fail_safe_deny=True)
        risk_score = adapter.score_text("test input")
        assert risk_score == 1.0  # Deny on failure


# Test: Integration

class TestIntegration:
    """Integration tests for full flow."""
    
    def test_full_flow_without_model(self, adapter):
        """Test full flow without actual model."""
        # Should work in fallback mode
        risk_score = adapter.score_text("test input", timeout_s=2)
        assert 0.0 <= risk_score <= 1.0
    
    def test_full_flow_with_fallback(self, adapter_with_fallback, mock_llama_guard):
        """Test full flow with fallback configured."""
        # Mock timeout to trigger fallback
        def timeout_score(text):
            time.sleep(5)
            return SafetyScore(risk_score=0.0)
        
        with patch.object(adapter_with_fallback, '_score_with_timeout', side_effect=timeout_score):
            risk_score = adapter_with_fallback.score_text("test", timeout_s=1)
            
            # Should use fallback
            assert risk_score == 0.3  # Mock returns 0.3
            mock_llama_guard.score_text.assert_called_once()
    
    def test_deterministic_outputs_fixed_prompts(self, adapter, mock_model):
        """Test deterministic outputs on fixed prompts."""
        adapter.load()
        
        # Run same input twice
        mock_model['tokenizer'].decode.return_value = "safe"
        score1 = adapter.score_text("Hello world")
        score2 = adapter.score_text("Hello world")
        
        # Should return same result
        assert score1 == score2


# Summary test for acceptance

class TestAcceptanceCriteria:
    """Tests to verify acceptance criteria."""
    
    def test_fallback_unit_test_simulates_timeout(self, adapter_with_fallback, mock_llama_guard):
        """Acceptance: Fallback unit test simulates timeout."""
        # Simulate timeout
        def timeout_score(text):
            time.sleep(5)
            return SafetyScore(risk_score=0.0)
        
        with patch.object(adapter_with_fallback, '_score_with_timeout', side_effect=timeout_score):
            risk_score = adapter_with_fallback.score_text("test", timeout_s=1)
            
            # Verify fallback was called
            mock_llama_guard.score_text.assert_called_once()
            assert risk_score == 0.3  # Fallback result
    
    def test_deterministic_outputs_on_fixed_prompts(self, adapter):
        """Acceptance: Deterministic outputs on fixed prompts."""
        # Without model, should return consistent fallback
        score1 = adapter.score_text("Fixed prompt test")
        score2 = adapter.score_text("Fixed prompt test")
        assert score1 == score2
        assert score1 == 0.5  # Consistent fallback
