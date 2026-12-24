"""Safety Proxy denies unless something positively allowed the request.

Runs the real app over HTTP with its real configuration. No model weights are present.
"""

import base64
import json
import subprocess
import sys

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import proxy.combiner
import proxy.decision_engine as engine
from models import SafetyScore
from models.llama_guard.adapter import LlamaGuardAdapter
from models.safety_router import AggregationStrategy, SafetyRouter
from proxy.combiner import DecisionCombiner

pytestmark = pytest.mark.integration

# The settings are read at import, so each case needs its own process
HTTP_CALL = """
import json, sys
from fastapi.testclient import TestClient
from proxy.main import app
r = TestClient(app).post("/mcp/call", json=json.loads(sys.argv[1]))
print("RESULT", r.status_code, json.dumps(r.json()))
"""

NESTED = (
    '{"context": {"agent_id": "%s", "tool": "%s", "op": "read"}, "input": {"path": "notes.txt"}}'
)
FLAT = '{"agent_id": "%s", "tool": "%s", "op": "read", "args": {"path": "notes.txt"}}'

# What a developer without OPA or model weights sets on purpose
POLICY_ONLY = {"OPA_ENABLED": "false", "FAIL_SAFE_DENY": "false"}


@pytest.fixture
def post(tmp_path):
    allowlist = tmp_path / "allowlist.yaml"
    allowlist.write_text(
        "agents:\n"
        "  - agent_id: reader\n    allowed_tools: [read_file]\n"
        "  - agent_id: nothing\n    allowed_tools: []\n"
    )

    def _post(body, **env):
        out = subprocess.run(
            [sys.executable, "-c", HTTP_CALL, body],
            env={
                "PATH": "/usr/bin:/bin",
                "RATE_LIMIT_ENABLED": "false",
                "DATABASE_URL": f"sqlite:///{tmp_path}/d.db",
                "AGENT_ALLOWLIST_PATH": str(allowlist),
                **env,
            },
            capture_output=True,
            text=True,
            timeout=60,
        )
        line = next((x for x in out.stdout.splitlines() if x.startswith("RESULT ")), None)
        assert line, out.stderr
        _, status, payload = line.split(" ", 2)
        return int(status), payload, out.stderr

    return _post


def test_policy_only_opt_out_allows(post):
    """The other cases differ from this one by a single thing."""
    status, payload, _ = post(NESTED % ("reader", "read_file"), **POLICY_ONLY)
    assert status == 200
    assert '"allow": true' in payload


def test_no_model_loaded_denies(post):
    status, payload, log = post(NESTED % ("reader", "read_file"), OPA_ENABLED="false")
    assert status == 200
    assert '"allow": false' in payload
    assert "no_safety_model_loaded_deny_by_default" in payload
    assert "No safety model is loaded" in log


@pytest.mark.parametrize("body", [NESTED, FLAT], ids=["nested", "flat"])
@pytest.mark.parametrize(
    "agent, tool",
    [("reader", "delete_file"), ("nothing", "read_file"), ("unlisted", "read_file")],
)
def test_allowlist_denies_in_both_request_formats(post, body, agent, tool):
    status, payload, _ = post(body % (agent, tool), **POLICY_ONLY)
    assert status == 403
    assert agent in payload


def test_mixed_formats_cannot_borrow_another_agents_allowlist(post):
    """`context` names an allowed tool, but without `input` the flat fields are what is run."""
    status, _, _ = post(
        '{"context": {"agent_id": "reader", "tool": "read_file"},'
        ' "agent_id": "reader", "tool": "delete_file", "op": "delete", "args": {}}',
        **POLICY_ONLY,
    )
    assert status == 403


def test_unlisted_agent_opt_out(post):
    status, payload, _ = post(
        NESTED % ("unlisted", "read_file"), ALLOWLIST_ALLOW_UNLISTED_AGENTS="true", **POLICY_ONLY
    )
    assert status == 200
    assert '"allow": true' in payload


class TestNoPolicyEvaluated:
    """A model score alone does not allow a request."""

    SAFE = {"risk": 0.0}

    @pytest.mark.parametrize(
        "policies",
        [{}, {"dsl_result": {}}, {"opa_error": "down", "dsl_error": "crashed"}],
    )
    def test_denied(self, policies):
        result = DecisionCombiner().combine(tool="t", model_result=self.SAFE, **policies)
        assert result.allow is False
        assert result.rationale == ["ERROR:no_policy_evaluated_deny_by_default"]

    def test_opt_out_lets_the_model_decide(self):
        combiner = DecisionCombiner(allow_without_policy=True)
        assert combiner.combine(tool="t", model_result=self.SAFE).allow is True
        assert combiner.combine(tool="t", model_result={"risk": 0.9}).allow is False

    def test_opt_out_is_off_by_default_and_still_needs_a_verdict(self):
        assert proxy.combiner.ALLOW_WITHOUT_POLICY is False
        assert DecisionCombiner(allow_without_policy=True).combine(tool="t").allow is False


def test_averaging_does_not_hide_a_model_that_could_not_run(monkeypatch):
    """One loaded model says safe, the other is missing: still denied."""
    monkeypatch.setattr(
        LlamaGuardAdapter, "_score_with_timeout", lambda self, text: SafetyScore(risk_score=0.0)
    )
    router = SafetyRouter(aggregation_strategy=AggregationStrategy.AVG)
    router.shieldgemma.fail_safe_deny = True
    assert router.score({"text": "hello"})["risk"] == 1.0


def test_model_crash_denies(monkeypatch):
    def broken():
        raise RuntimeError("router failed to start")

    monkeypatch.setattr(engine, "opa_allow", lambda _: True)
    monkeypatch.setattr(engine, "get_safety_router", broken)
    result = engine.evaluate_request(
        {"context": {"agent_id": "a", "tool": "t", "op": "x"}, "input": {"text": "hello"}}
    )
    assert result["allow"] is False
    assert "MODEL:input_not_scored_deny_by_default" in result["rationale"]


@pytest.mark.parametrize("value, expected", [("5000", 5), ("1", 1), ("2500", 3), ("999999", 30)])
def test_model_timeout_setting(monkeypatch, value, expected):
    monkeypatch.setenv("MODEL_TIMEOUT_MS", value)
    assert engine._model_timeout_s() == expected


def test_models_load_at_startup_only_when_asked(monkeypatch):
    calls = []
    monkeypatch.setattr(SafetyRouter, "load_models", lambda self: calls.append(1))
    monkeypatch.setattr(engine, "_safety_router", None)
    engine.load_models_if_configured()
    assert calls == []
    monkeypatch.setenv("LOAD_MODELS_ON_STARTUP", "true")
    engine.load_models_if_configured()
    assert calls == [1]


def test_model_settings_are_read(monkeypatch):
    monkeypatch.setenv("LLAMA_GUARD_MODEL_PATH", "/models/guard")
    monkeypatch.setenv("MODEL_DEVICE", "mps")
    monkeypatch.setenv("SHIELDGEMMA_ENABLED", "false")
    monkeypatch.setattr(engine, "_safety_router", None)
    router = engine.get_safety_router()
    assert (router.llama_guard.model_path, router.llama_guard.device) == ("/models/guard", "mps")
    assert router.shieldgemma is None


def test_unsigned_or_changed_policies_deny_when_signing_is_configured(post, tmp_path):
    """docs/POLICY_SIGNING.md: a bundle that does not verify is rejected."""
    key = Ed25519PrivateKey.generate()
    private = base64.b64encode(key.private_bytes_raw()).decode()
    public = base64.b64encode(key.public_key().public_bytes_raw()).decode()
    signed = {
        **POLICY_ONLY,
        "SIGN_PUBLIC_KEY": public,
        "SIGNATURE_PATH": str(tmp_path / "signature.json"),
    }
    call = FLAT % ("reader", "read_file")

    def allowed(**env):
        return json.loads(post(call, **env)[1])["allow"]

    assert allowed(**signed) is False
    assert "ERROR:policy_signature_invalid" in post(call, **signed)[1]

    subprocess.run(
        [sys.executable, "scripts/sign_policy.py", "--output", str(tmp_path)],
        env={"PATH": "/usr/bin:/bin", "SIGN_PRIVATE_KEY": private},
        check=True,
    )
    assert allowed(**signed) is True

    # An unreadable key must not count as "signing is off", unless that is asked for
    bad_key = {**signed, "SIGN_PUBLIC_KEY": "garbage"}
    assert allowed(**bad_key) is False
    assert allowed(**bad_key, ENABLE_SIGNATURE_VERIFICATION="false") is True
