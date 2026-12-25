"""Input the safety models could not judge must be denied, not passed as risk 0.0."""

from unittest.mock import patch

import pytest

import proxy.decision_engine as engine
from models import SafetyScore
from models.llama_guard.adapter import LlamaGuardAdapter
from models.safety_router import SafetyRouter
from models.shieldgemma.adapter import ShieldGemmaAdapter


def judge(self, text):
    """Stands in for a loaded model."""
    return SafetyScore(risk_score=0.95 if "attack" in text else 0.0)


@pytest.fixture
def allowed():
    """Evaluate one input with OPA and DSL passing, so only the models can deny."""
    with (
        patch.object(engine, "opa_allow", return_value=True),
        patch.object(engine, "dsl_evaluate", return_value={"deny": False, "rules_hit": []}),
        patch.object(engine, "get_safety_router", return_value=SafetyRouter()),
        patch.object(engine, "get_decision_writer"),
        patch.object(engine, "get_slack_alerter"),
        patch.object(LlamaGuardAdapter, "_score_with_timeout", judge),
        patch.object(ShieldGemmaAdapter, "_score_with_timeout", judge),
    ):
        yield lambda data: engine.evaluate_request(
            {"context": {"agent_id": "a", "tool": "t", "op": "x"}, "input": data}
        )["allow"]


@pytest.mark.parametrize("data", [{"text": "hello"}, {"url": "https://example.com"}, {}])
def test_harmless_input_allowed(allowed, data):
    assert allowed(data) is True


@pytest.mark.parametrize(
    "data",
    [
        {"text": "attack"},
        {"text": "attack " + "x" * 10001},
        {"text": ["attack"]},
        {"text": "hello", "cmd": "attack"},
        {"prompt": "hello", "args": {"cmd": "attack"}},
    ],
)
def test_attack_denied_however_it_is_sent(allowed, data):
    assert allowed(data) is False


def test_denied_when_one_model_fails(allowed):
    with patch.object(ShieldGemmaAdapter, "score_text", side_effect=RuntimeError("down")):
        assert allowed({"text": "hello"}) is False
