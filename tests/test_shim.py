"""Tests for mcp-shim/shim.py: a denied call must never reach the tool."""

import importlib.util
from pathlib import Path

import httpx
import pytest

spec = importlib.util.spec_from_file_location(
    "mcp_shim_basic", Path(__file__).parent.parent / "mcp-shim" / "shim.py"
)
shim_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shim_module)


def make_shim(status, body, sent=None):
    def answer(request):
        if sent is not None:
            sent.append(request)
        return httpx.Response(status, json=body)

    shim = shim_module.SafetyProxyShim(agent_id="a1")
    shim.session = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    return shim


async def test_allowed_call_runs_the_tool():
    shim = make_shim(200, {"allow": True})

    @shim.wrap_tool("math.double")
    async def double(n):
        return n * 2

    assert await double(n=4) == 8


@pytest.mark.parametrize(
    "status, body",
    [
        (200, {"allow": False, "rationale": ["DSL:pii:ssn"], "rules_hit": ["pii:ssn"]}),
        (200, {}),
        (403, {"detail": "Tool not in allowlist"}),
    ],
)
async def test_denied_call_never_runs_the_tool(status, body):
    ran = []
    shim = make_shim(status, body)

    @shim.wrap_tool("math.double")
    async def double(n):
        ran.append(n)

    with pytest.raises(shim_module.ToolCallBlockedError):
        await double(n=4)
    with pytest.raises(shim_module.ToolCallBlockedError):
        await shim_module.SimulatedTools(shim).delete_file("notes.txt")
    assert ran == []


async def test_server_error_is_not_an_allow():
    with pytest.raises(httpx.HTTPStatusError):
        await make_shim(500, {}).call_tool("t", "op", {})


async def test_request_names_the_agent_and_arguments():
    sent = []
    await make_shim(200, {"allow": True}, sent).call_tool("http.request", "GET", {"url": "x"})
    body = sent[0].read().decode()
    assert '"agent_id"' in body and '"a1"' in body and '"url"' in body
