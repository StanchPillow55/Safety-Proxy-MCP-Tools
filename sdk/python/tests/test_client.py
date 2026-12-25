"""Tests for the SDK against the real proxy application, without a network."""

import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from safety_proxy_sdk import SafetyProxyClient, ToolCallBlockedError


def client_answering(status, body):
    client = SafetyProxyClient(agent_id="a1")
    client._session = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(status, json=body))
    )
    return client


@pytest.fixture
def proxy_client(monkeypatch, tmp_path):
    """A client connected to the proxy itself, with the documented development opt-outs."""
    import proxy.config
    import proxy.decision_engine
    from proxy.main import app

    adapters = ("models.llama_guard.adapter", "models.shieldgemma.adapter")
    for module in ("proxy.decision_engine", *adapters):
        monkeypatch.setattr(f"{module}.FAIL_SAFE_DENY", False)
    monkeypatch.setattr(proxy.decision_engine, "_safety_router", None)
    monkeypatch.setattr(proxy.decision_engine, "opa_allow", lambda *a, **k: True)
    monkeypatch.setenv("AGENT_ALLOWLIST_PATH", "tests/fixtures/gateway_allowlist.yaml")
    monkeypatch.setattr(proxy.config, "_limits_config", None)

    def connect(agent_id):
        client = SafetyProxyClient(agent_id=agent_id)
        client._session = httpx.AsyncClient(transport=httpx.ASGITransport(app=app))
        return client

    yield connect
    monkeypatch.setattr(proxy.config, "_limits_config", None)


async def test_invoke_tool(proxy_client):
    decision = await proxy_client("test-agent").invoke_tool("read_file", "read", {"path": "a.txt"})
    assert decision["allow"] is True


async def test_policy_denial(proxy_client):
    with pytest.raises(ToolCallBlockedError) as error:
        await proxy_client("test-agent").invoke_tool("read_file", "read", {"path": "/etc/shadow"})
    assert "workspace:system_path" in error.value.rules_hit
    assert error.value.reason


async def test_allowlist_denial(proxy_client):
    with pytest.raises(ToolCallBlockedError) as error:
        await proxy_client("test-agent").invoke_tool("no_such_tool", "call", {})
    assert "no_such_tool" in error.value.reason


@pytest.mark.parametrize("validate", [True, False])
@pytest.mark.parametrize("body", [{}, {"decision": "deny", "reason": "x"}, {"decision": "allow"}])
async def test_wrapped_tool_runs_only_on_an_explicit_allow(body, validate):
    client = client_answering(200, body)
    client.validate_schema = validate
    ran = []

    @client.wrap_tool("t", "op")
    async def tool(n):
        ran.append(n)

    with pytest.raises((ToolCallBlockedError, ValueError)):
        await tool(n=1)
    assert ran == []


async def test_wrapped_tool_returns_its_own_result():
    client = client_answering(200, {"allow": True, "decision": "allow"})

    @client.wrap_tool("t", "op")
    async def tool(n):
        return n + 1

    assert await tool(n=1) == 2


def test_settings_from_the_environment(monkeypatch):
    monkeypatch.setenv("SAFETY_PROXY_URL", "http://proxy.example/")
    monkeypatch.setenv("SAFETY_PROXY_TIMEOUT", "5")
    client = SafetyProxyClient()
    assert (client.proxy_url, client.timeout) == ("http://proxy.example", 5.0)
    assert SafetyProxyClient(proxy_url="http://other", timeout=1).timeout == 1
