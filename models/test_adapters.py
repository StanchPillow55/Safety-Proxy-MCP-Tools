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
        adapter = LlamaGuardAdapter(fail_safe_deny=False)
        result = adapter.score_text("Hello world")

        assert result == 0.5

    @pytest.mark.asyncio
    async def test_timeout_handling(self):
        """Test timeout protection."""
        adapter = LlamaGuardAdapter(timeout_ms=100, fail_safe_deny=False)

        # Without model loaded, should return quickly with fallback
        result = adapter.score_text("Test content")
        assert result == 0.5

    def test_tool_call_scoring(self):
        """Test scoring tool calls."""
        adapter = LlamaGuardAdapter()
        result = adapter.score_tool_call(tool="http.request", args={"url": "https://evil.com"})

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
        adapter = ShieldGemmaAdapter(fail_safe_deny=False)
        result = adapter.score_text("Hello world")

        assert result == 0.5

    @pytest.mark.asyncio
    async def test_timeout_handling(self):
        """Test timeout protection."""
        adapter = ShieldGemmaAdapter(timeout_ms=50, fail_safe_deny=False)

        result = adapter.score_text("Test content")
        assert result == 0.5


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


class FakeTokenizer:
    """Tokenizes by word, so decoding the prompt gives the prompt back."""

    eos_token_id = 0

    def __init__(self):
        self.words = []

    def __call__(self, text, return_tensors=None):
        import torch

        self.words = text.split()
        return {"input_ids": torch.arange(len(self.words)).unsqueeze(0)}

    def decode(self, ids, skip_special_tokens=True):
        return " ".join(self.words[int(i)] for i in ids)


class FakeModel:
    """Returns the prompt followed by its answer, as transformers' generate() does."""

    def __init__(self, tokenizer, answer):
        self.tokenizer, self.answer = tokenizer, answer

    def generate(self, input_ids, **kwargs):
        import torch

        start = len(self.tokenizer.words)
        self.tokenizer.words += self.answer.split()
        answer_ids = torch.arange(start, len(self.tokenizer.words)).unsqueeze(0)
        return torch.cat([input_ids, answer_ids], dim=1)


@pytest.mark.parametrize("adapter_class", [LlamaGuardAdapter, ShieldGemmaAdapter])
@pytest.mark.parametrize("answer, denied", [("safe", False), ("unsafe O3", True)])
def test_verdict_comes_from_the_answer_not_the_prompt(adapter_class, answer, denied):
    """Both prompts contain the word "unsafe"; O3 is a category the adapters do not list."""
    pytest.importorskip("torch")
    adapter = adapter_class()
    adapter._tokenizer = FakeTokenizer()
    adapter._model = FakeModel(adapter._tokenizer, answer)
    score = adapter.score_text("hello")
    assert score >= 0.7 if denied else score == 0.0
