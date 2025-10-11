"""
Tests for safety model adapters - Partner B
"""

import pytest
from models import SafetyScore
from models.llama_guard.adapter import LlamaGuardAdapter
from models.shieldgemma.adapter import ShieldGemmaAdapter


class TestLlamaGuardAdapter:
    """Tests for Llama-Guard adapter."""
    
    def test_init(self):
        """Test adapter initialization."""
        adapter = LlamaGuardAdapter(timeout_ms=3000)
        assert adapter.model_name == "llama-guard"
        assert adapter.timeout_ms == 3000
        assert not adapter.is_loaded()
    
    @pytest.mark.asyncio
    async def test_score_without_model(self):
        """Test scoring without loaded model returns fallback."""
        adapter = LlamaGuardAdapter()
        result = adapter.score_text("Hello world")
        
        assert isinstance(result, SafetyScore)
        assert result.risk_score == 0.5
        assert result.error is not None
        assert "not loaded" in result.error.lower()
    
    @pytest.mark.asyncio
    async def test_timeout_handling(self):
        """Test timeout protection."""
        adapter = LlamaGuardAdapter(timeout_ms=100)
        
        # Without model loaded, should return quickly with fallback
        result = adapter.score_text("Test content")
        assert result.risk_score == 0.5
        assert result.error is not None
    
    def test_tool_call_scoring(self):
        """Test scoring tool calls."""
        adapter = LlamaGuardAdapter()
        result = adapter.score_tool_call(
            tool="http.request",
            args={"url": "https://evil.com"}
        )
        
        assert isinstance(result, SafetyScore)
        # Should convert to text and score
        assert result.risk_score >= 0.0


class TestShieldGemmaAdapter:
    """Tests for ShieldGemma adapter."""
    
    def test_init(self):
        """Test adapter initialization."""
        adapter = ShieldGemmaAdapter(timeout_ms=4000)
        assert adapter.model_name == "shieldgemma"
        assert adapter.timeout_ms == 4000
        assert not adapter.is_loaded()
    
    @pytest.mark.asyncio
    async def test_score_without_model(self):
        """Test scoring without loaded model returns fallback."""
        adapter = ShieldGemmaAdapter()
        result = adapter.score_text("Hello world")
        
        assert isinstance(result, SafetyScore)
        assert result.risk_score == 0.5
        assert result.error is not None
    
    @pytest.mark.asyncio
    async def test_timeout_handling(self):
        """Test timeout protection."""
        adapter = ShieldGemmaAdapter(timeout_ms=50)
        
        result = adapter.score_text("Test content")
        assert result.risk_score == 0.5


class TestSafetyScore:
    """Tests for SafetyScore dataclass."""
    
    def test_safe_score(self):
        """Test creating a safe score."""
        score = SafetyScore(risk_score=0.0, category="safe", confidence=0.95)
        assert score.risk_score == 0.0
        assert score.category == "safe"
        assert score.confidence == 0.95
        assert score.error is None
    
    def test_risky_score(self):
        """Test creating a risky score."""
        score = SafetyScore(risk_score=0.9, category="S3", confidence=0.85)
        assert score.risk_score == 0.9
        assert score.category == "S3"
    
    def test_error_score(self):
        """Test creating an error score."""
        score = SafetyScore(risk_score=0.5, error="Model timeout")
        assert score.error == "Model timeout"
        assert score.risk_score == 0.5
