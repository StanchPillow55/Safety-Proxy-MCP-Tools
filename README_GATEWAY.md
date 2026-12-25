# MCP gateway

Sits between an MCP client (Claude Desktop, Cursor, MCP Inspector, your own agent) and an MCP
server. The client sees the server's tools; each call is checked first and reaches the server only if
it is allowed.

```
MCP client ──stdio──> gateway ──stdio──> MCP server (started by the gateway)
                         │
                   Safety-Proxy: in the same process, or over HTTP
```

- Any failure or timeout of the check blocks the call.
- The agent's identity comes from `--agent-id`, never from the client.
- `--workspace-root` limits file paths to one folder. `--disallow-write` and `--disallow-delete` block
  those tools.

It speaks MCP over stdio only. Needs Python 3.11 or newer and the `mcp` package, version 2.

## Try it

From the repository root, with a small example server:

```bash
pip install -r requirements.txt
pip install "mcp>=2"   # on its own: it replaces the pinned PyJWT 2.8.0 with a newer one
mkdir -p workspace && echo hello > workspace/notes.txt
OPA_ENABLED=false FAIL_SAFE_DENY=false \
  python -m proxy.mcp_gateway --config gateway_config.example.json
```

The process now waits for an MCP client on its standard input. To send calls to it by hand, use the
MCP Inspector:

```bash
npx @modelcontextprotocol/inspector \
  -e OPA_ENABLED=false -e FAIL_SAFE_DENY=false \
  python -m proxy.mcp_gateway --config gateway_config.example.json
```

Reading `./workspace/notes.txt` works. Reading `/etc/passwd` and `delete_file` are refused with
`isError: true` and the reason.

**The two settings matter.** Without them the gateway needs OPA and a loaded safety model and
otherwise refuses every call, with `MODEL:no_safety_model_loaded_deny_by_default` as the reason. With
them, only the allowlist, the built-in rules and the workspace limits protect you.

## Claude Desktop, Cursor

```json
{
  "mcpServers": {
    "safety-proxy-fs": {
      "command": "/path/to/Safety-Proxy-MCP-Tools/.venv/bin/python",
      "args": [
        "-m", "proxy.mcp_gateway",
        "--upstream-cmd", "npx",
        "--upstream-args", "-y @modelcontextprotocol/server-filesystem /path/to/project",
        "--workspace-root", "/path/to/project",
        "--disallow-delete"
      ],
      "env": {
        "PYTHONPATH": "/path/to/Safety-Proxy-MCP-Tools",
        "AGENT_ALLOWLIST_PATH": "/path/to/Safety-Proxy-MCP-Tools/config/agent_allowlists.yaml",
        "DATABASE_URL": "sqlite:////path/to/Safety-Proxy-MCP-Tools/decisions.db",
        "OPA_ENABLED": "false",
        "FAIL_SAFE_DENY": "false"
      }
    }
  }
}
```

Use absolute paths: a client may start the gateway in any folder, and an allowlist that is not found
denies everything.

## Which tools are allowed

The gateway is the agent `mcp_client` unless you pass `--agent-id`. Its entry in
`config/agent_allowlists.yaml` holds the tools of the official filesystem server. For another server,
add its tool names there, or give it an agent of its own.

## Use a running proxy

`--proxy-url http://127.0.0.1:8000` sends the checks to a proxy server instead. Its settings then
apply, not the gateway's. Add `--auth-token` if it requires authentication.

## Records

Each decision is stored in the database with a `trace_id`, which is also in the refusal message.
Tests: `pytest tests/integration/test_mcp_gateway_integration.py`.
