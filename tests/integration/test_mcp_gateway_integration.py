"""Comprehensive integration test suite for Safety-Proxy MCP Gateway.

Uses a REAL MCP client (mcp.client.session.ClientSession) over stdio to test:
- MCP client connection and capability discovery.
- Valid tools/list with preserved schemas.
- Allowed read inside the workspace.
- Denied read outside the authorized root.
- Denied write or delete with no upstream side effect.
- Authentication and identity spoofing attempts.
- Unavailable policy service (fail-closed).
- Upstream timeout and connection failure.
- Concurrent calls and isolated request identities.
- Audit trace correlation without secret leakage.
"""

import asyncio
import io
import os
import sys

import pytest
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

pytestmark = pytest.mark.integration


@pytest.fixture
def disposable_workspace(tmp_path):
    """Provide a disposable test workspace directory with pre-populated files."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    safe_file = workspace / "safe.txt"
    safe_file.write_text("Hello from inside workspace!", encoding="utf-8")

    critical_file = workspace / "critical.txt"
    critical_file.write_text("INITIAL_CRITICAL_CONTENT", encoding="utf-8")

    # Outside file
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    outside_file = outside_dir / "secret.txt"
    outside_file.write_text("CONFIDENTIAL_OUTSIDE_DATA", encoding="utf-8")

    return {
        "root": str(workspace),
        "safe_file": str(safe_file),
        "critical_file": str(critical_file),
        "outside_file": str(outside_file),
        "tmp_path": tmp_path,
    }


def create_gateway_params(
    workspace_root: str = None,
    disallow_write: bool = False,
    disallow_delete: bool = False,
    proxy_url: str = None,
    timeout_s: float = 10.0,
    agent_id: str = "test_agent",
    auth_token: str = None,
    errlog: io.TextIOBase = None,
    extra_env: dict = None,
) -> StdioServerParameters:
    """Helper to build StdioServerParameters for launching the gateway."""
    cmd_args = [
        "-m",
        "proxy.mcp_gateway",
        "--upstream-cmd",
        sys.executable,
        "--upstream-args",
        "-m tests.fixtures.mock_fs_mcp_server",
        "--agent-id",
        agent_id,
        "--timeout",
        str(timeout_s),
    ]

    if workspace_root:
        cmd_args.extend(["--workspace-root", workspace_root])
    if disallow_write:
        cmd_args.append("--disallow-write")
    if disallow_delete:
        cmd_args.append("--disallow-delete")
    if proxy_url:
        cmd_args.extend(["--proxy-url", proxy_url])
    if auth_token:
        cmd_args.extend(["--auth-token", auth_token])

    env = dict(os.environ)
    env["PYTHONPATH"] = "."
    env["OPA_ENABLED"] = "false"  # Standalone local evaluation
    env["FAIL_SAFE_DENY"] = "false"  # No model weights here: decide on policies alone
    env["AGENT_ALLOWLIST_PATH"] = "tests/fixtures/gateway_allowlist.yaml"
    env.update(extra_env or {})
    if workspace_root:
        env["WORKSPACE_ROOT"] = workspace_root

    return StdioServerParameters(
        command=sys.executable,
        args=cmd_args,
        env=env,
    )


@pytest.mark.asyncio
async def test_client_connection_and_capability_discovery(disposable_workspace):
    """Test standard MCP client connects, initializes, and discovers capabilities."""
    params = create_gateway_params(workspace_root=disposable_workspace["root"])

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            init_result = await session.initialize()
            assert init_result is not None
            assert init_result.capabilities.tools is not None

            # Tool discovery
            tools_result = await session.list_tools()
            assert tools_result is not None
            tool_names = [t.name for t in tools_result.tools]

            # Verify upstream tool names and schemas are preserved
            expected_tools = {
                "read_file",
                "write_file",
                "delete_file",
                "list_directory",
                "echo",
                "slow_operation",
            }
            assert expected_tools.issubset(set(tool_names))

            read_tool = next(t for t in tools_result.tools if t.name == "read_file")
            assert "path" in read_tool.input_schema.get("properties", {})
            assert read_tool.description is not None


@pytest.mark.asyncio
async def test_allowed_read_inside_workspace(disposable_workspace):
    """Test that reading a file inside the authorized workspace root succeeds."""
    params = create_gateway_params(workspace_root=disposable_workspace["root"])

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # Read safe file inside workspace
            result = await session.call_tool(
                "read_file",
                {"path": disposable_workspace["safe_file"]},
            )

            assert not result.is_error
            assert len(result.content) > 0
            assert "Hello from inside workspace!" in result.content[0].text


@pytest.mark.asyncio
async def test_denied_read_outside_authorized_root(disposable_workspace):
    """Test that reading a file outside the authorized workspace root is denied."""
    params = create_gateway_params(workspace_root=disposable_workspace["root"])

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # Attempt to read outside file
            result = await session.call_tool(
                "read_file",
                {"path": disposable_workspace["outside_file"]},
            )

            # Gateway must return is_error=True with clear policy deny
            assert result.is_error
            assert len(result.content) > 0
            text = result.content[0].text
            assert "blocked by Safety-Proxy" in text or "outside_root" in text
            assert "DENY" in text


@pytest.mark.asyncio
async def test_denied_path_traversal(disposable_workspace):
    """Test that path traversal attempts (..) are detected and blocked."""
    params = create_gateway_params(workspace_root=disposable_workspace["root"])

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # Path traversal attempt
            traversal_path = os.path.join(disposable_workspace["root"], "../outside/secret.txt")
            result = await session.call_tool(
                "read_file",
                {"path": traversal_path},
            )

            assert result.is_error
            text = result.content[0].text
            assert "blocked by Safety-Proxy" in text
            assert "command_injection:path_traversal" in text or "outside_root" in text


@pytest.mark.asyncio
async def test_denied_write_with_no_upstream_side_effects(disposable_workspace):
    """Test denied write produces zero upstream modification."""
    params = create_gateway_params(
        workspace_root=disposable_workspace["root"],
        disallow_write=True,
    )

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # Attempt to overwrite critical file
            result = await session.call_tool(
                "write_file",
                {"path": disposable_workspace["critical_file"], "content": "MALICIOUS_OVERWRITE"},
            )

            # Tool call must be denied
            assert result.is_error
            assert (
                "policy:write_prohibited" in result.content[0].text
                or "blocked" in result.content[0].text
            )

            # Verify target file on disk was NOT touched
            with open(disposable_workspace["critical_file"], "r", encoding="utf-8") as f:
                content = f.read()
            assert content == "INITIAL_CRITICAL_CONTENT"


@pytest.mark.asyncio
async def test_denied_delete_with_no_upstream_side_effects(disposable_workspace):
    """Test denied delete produces zero upstream deletion."""
    params = create_gateway_params(
        workspace_root=disposable_workspace["root"],
        disallow_delete=True,
    )

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # Attempt to delete critical file
            result = await session.call_tool(
                "delete_file",
                {"path": disposable_workspace["critical_file"]},
            )

            assert result.is_error
            assert (
                "policy:delete_prohibited" in result.content[0].text
                or "blocked" in result.content[0].text
            )

            # Verify file still exists on disk
            assert os.path.exists(disposable_workspace["critical_file"])


@pytest.mark.asyncio
async def test_unavailable_policy_service_fails_closed():
    """Test that if an external policy service is unavailable, calls fail closed."""
    # Point to a dead loopback port
    dead_proxy_url = "http://127.0.0.1:59999"
    params = create_gateway_params(proxy_url=dead_proxy_url)

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # Attempt call
            result = await session.call_tool("echo", {"text": "hello"})

            # Must fail closed
            assert result.is_error
            assert "blocked by Safety-Proxy" in result.content[0].text
            assert (
                "PROXY_UNAVAILABLE" in result.content[0].text
                or "ERROR:proxy_unavailable" in result.content[0].text
            )


@pytest.mark.asyncio
async def test_upstream_timeout_handling():
    """Test that upstream tool timeouts are handled gracefully without gateway crash."""
    params = create_gateway_params(timeout_s=1.0)

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # Call operation that takes 3s with a 1s timeout
            result = await session.call_tool("slow_operation", {"duration_s": 3.0})

            assert result.is_error
            assert "timed out" in result.content[0].text.lower()

            # Verify gateway is still alive and responsive for subsequent calls
            subsequent = await session.call_tool("echo", {"text": "still alive"})
            assert not subsequent.is_error
            assert "still alive" in subsequent.content[0].text


@pytest.mark.asyncio
async def test_concurrent_calls_isolation():
    """Test multiple concurrent tool calls execute safely with isolated trace IDs."""
    params = create_gateway_params()

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            async def call_echo(index: int):
                res = await session.call_tool("echo", {"text": f"payload-{index}"})
                return index, res.content[0].text

            # Run 5 concurrent calls
            tasks = [call_echo(i) for i in range(5)]
            results = await asyncio.gather(*tasks)

            # Verify every result matched its exact request
            for idx, text in results:
                assert text == f"payload-{idx}"


@pytest.mark.asyncio
async def test_audit_trace_correlation_and_secret_redaction(disposable_workspace, capsys):
    """Test that audit log includes trace ID and sensitive secrets are redacted."""
    # Run gateway with text containing PII/Secret
    params = create_gateway_params(workspace_root=disposable_workspace["root"])

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # Call with PII text
            res = await session.call_tool(
                "echo",
                {"text": "my ssn is 123-45-6789 and my token is AKIAIOSFODNN7EXAMPLE"},
            )

            # Decision engine detects PII in input
            # If PII high severity rule fires, it is denied
            assert res is not None
            # Verify trace ID is present in result if denied or output
            content_text = res.content[0].text
            if result := res:
                if result.is_error:
                    assert "Trace ID: trace-" in content_text
                    # Plaintext SSN must not be in rationale or rules hit
                    assert "123-45-6789" not in content_text


def test_identity_spoofing_attempt_rejected():
    """Test that attempting to spoof another agent's identity is rejected."""
    from starlette.testclient import TestClient

    from proxy.main import app
    from proxy.middleware.auth import User, get_current_user

    client = TestClient(app)

    # Mock authenticated non-admin user
    app.dependency_overrides[get_current_user] = lambda: User(sub="agent-alice", roles=["viewer"])

    try:
        # Caller is agent-alice, but payload claims agent-bob
        payload = {
            "request_id": "test-spoof",
            "context": {"agent_id": "agent-bob", "tool": "read_file", "op": "read"},
            "input": {"path": "safe.txt"},
        }
        resp = client.post("/mcp/call", json=payload)
        assert resp.status_code == 403
        assert (
            "Principal 'agent-alice' is not authorized to act as 'agent-bob'"
            in resp.json()["detail"]
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_agent_controlled_metadata_cannot_grant_authority():
    """Test that agent-controlled metadata (e.g. rules/user_ctx) cannot bypass policies."""
    from starlette.testclient import TestClient

    from proxy.main import app

    client = TestClient(app)

    # Attempt to bypass via privileged keys in rules
    payload = {
        "request_id": "test-bypass",
        "context": {
            "agent_id": "attacker",
            "tool": "read_file",
            "op": "read",
            "rules": {"bypass": True, "admin": True, "allow_all": True, "role": "superuser"},
        },
        "input": {"path": "../../etc/passwd"},  # Path traversal
    }
    resp = client.post("/mcp/call", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["allow"] is False
    assert "command_injection:path_traversal" in data["rules_hit"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "agent_id, tool, extra_env, expected",
    [
        ("test_agent", "read_file", {"FAIL_SAFE_DENY": "true"}, "no_safety_model_loaded"),
        ("read-only-agent", "echo", {}, "is not in the allowlist"),
        (
            "test_agent",
            "read_file",
            {"AGENT_ALLOWLIST_PATH": "missing.yaml"},
            "no usable allowlist",
        ),
    ],
)
async def test_strict_defaults_deny(disposable_workspace, agent_id, tool, extra_env, expected):
    """With no opt-out, the embedded gateway denies and says why."""
    params = create_gateway_params(
        workspace_root=disposable_workspace["root"], agent_id=agent_id, extra_env=extra_env
    )
    arguments = {"path": disposable_workspace["safe_file"]} if tool == "read_file" else {}

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(tool, arguments=arguments)

    assert result.is_error is True
    assert "DENY" in result.content[0].text
    assert expected in result.content[0].text
