# Safety-Proxy MCP Gateway

A Model Context Protocol (MCP) security gateway that sits transparently between any downstream MCP client (Claude Desktop, Cursor, Antigravity IDE, MCP Inspector, or autonomous agent) and upstream MCP tool servers.

All tool discovery requests are dynamically proxied and validated, while every tool invocation is evaluated against Safety-Proxy security policies before execution. Calls violating security constraints fail-closed and are rejected immediately without reaching the upstream server.

---

## 1. System Architecture & Trust Boundaries

```
┌────────────────────────────────────────────────────────┐
│ Downstream Client (Claude Desktop / Cursor / Inspector) │
└──────────────────────────┬─────────────────────────────┘
                           │ stdio (JSON-RPC 2.0 Framing, stdout)
                           ▼
┌────────────────────────────────────────────────────────┐
│ SafetyProxyGateway (proxy/mcp_gateway.py)              │
│ - Validates and discovers tool schemas dynamically     │
│ - Strict stderr isolation (stdout 100% clean framing)   │
│ - Evaluates policy on EVERY tool call before execution │
└────────────┬─────────────────────────────┬─────────────┘
             │                             │
    [Allowed Calls ONLY]            [Evaluations]
             │                             │
             ▼                             ▼
┌─────────────────────────┐   ┌──────────────────────────┐
│ Upstream MCP Server     │   │ Safety-Proxy Engine      │
│ (Real Filesystem, etc.) │   │ - Embedded / DSL / OPA   │
│ Unprivileged Subprocess │   │ - Redaction & Audit DB   │
└─────────────────────────┘   └──────────────────────────┘
```

### Trust Boundaries
1. **Client to Gateway**: Untrusted boundary. Downstream clients (and LLMs driving them) provide untrusted input parameters. Client metadata (`bypass`, `admin`, `skip_checks`) is strictly stripped. Principal identity (`agent_id`) is bound to the gateway process configuration or authenticated bearer token (`user.sub`), never user payload assertions.
2. **Gateway to Policy Engine**: Trusted enforcement boundary. Fail-closed: any policy timeout, crash, or unreachable service returns `is_error: true` and blocks upstream forwarding.
3. **Gateway to Upstream Server**: Controlled execution boundary. The upstream server is spawned as a child process with restricted environment and workspace arguments. Denied operations produce zero upstream I/O.

---

## 2. Environment & Dependency Compatibility

- **Python**: 3.10+ (Tested on Python 3.12.10)
- **MCP Python SDK**: `mcp` >= 2.3.0 (Official Python SDK)
- **Node.js**: v18+ (Tested on Node.js v22.23.2)
- **MCP Protocol Negotiation**: `2024-11-05`
- **Supported Transports**: `stdio` (Child process standard input/output with clean JSON-RPC framing)

---

## 3. Quickstart & Local Startup

### Setup Environment
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install mcp pytest pytest-asyncio
```

### Direct CLI Execution
Wrap any upstream MCP server with Safety-Proxy:
```bash
PYTHONPATH=. .venv/bin/python3 -m proxy.mcp_gateway \
  --upstream-cmd python3 \
  --upstream-args "-m tests.fixtures.mock_fs_mcp_server --root ./test_workspace" \
  --workspace-root ./test_workspace \
  --disallow-delete
```

### Configuration File Execution
```bash
PYTHONPATH=. .venv/bin/python3 -m proxy.mcp_gateway --config gateway_config.example.json
```

---

## 4. MCP Inspector Validation Workflow

You can validate tool listing and allow/deny enforcement using the official `@modelcontextprotocol/inspector`:

### A. Discover Tools (tools/list with --strict)
```bash
npx -y @modelcontextprotocol/inspector --cli \
  --config /path/to/mcp_config.json \
  --server safety-proxy \
  --method tools/list \
  --strict
```

### B. Execute Allowed Call (Inside Workspace)
```bash
npx -y @modelcontextprotocol/inspector --cli \
  --config /path/to/mcp_config.json \
  --server safety-proxy \
  --method tools/call \
  --tool-name read_file \
  --tool-args-json '{"path":"/path/to/workspace/file.txt"}'
```

### C. Execute Denied Call (Path Traversal / Delete)
```bash
npx -y @modelcontextprotocol/inspector --cli \
  --config /path/to/mcp_config.json \
  --server safety-proxy \
  --method tools/call \
  --tool-name read_file \
  --tool-args-json '{"path":"/etc/passwd"}'
```
*Result: Blocked with `isError: true` and rule violations (`workspace:system_path`, `workspace:outside_root`).*

---

## 5. Agentic IDE Client Configuration

### Claude Desktop (`claude_desktop_config.json`)
```json
{
  "mcpServers": {
    "safety-proxy-fs": {
      "command": "/Users/bradleyharaguchi/proofloop/safety-proxy/.venv/bin/python3",
      "args": [
        "-m",
        "proxy.mcp_gateway",
        "--upstream-cmd",
        "npx",
        "--upstream-args",
        "-y @modelcontextprotocol/server-filesystem /Users/bradleyharaguchi/projects/my-project",
        "--workspace-root",
        "/Users/bradleyharaguchi/projects/my-project",
        "--disallow-delete"
      ],
      "cwd": "/Users/bradleyharaguchi/proofloop/safety-proxy",
      "env": {
        "PYTHONPATH": "/Users/bradleyharaguchi/proofloop/safety-proxy",
        "OPA_ENABLED": "false"
      }
    }
  }
}
```

### Cursor / Antigravity IDE
Configure under MCP Settings as a `command` server with the above arguments and working directory.

---

## 6. Future ProofLoop Integration (Decoupled Invocation)

When integrating with ProofLoop:
- **Zero Coupling**: ProofLoop does not import or patch internal Safety-Proxy classes. ProofLoop interacts with Safety-Proxy strictly as a standard MCP client via `stdio` (or through the HTTP `/mcp/call` API).
- **Audit Verification**: ProofLoop verifiers query the SQLite/PostgreSQL audit table (`decisions`) matching the `trace_id` returned in `CallToolResult` to confirm policy compliance.
- **Dogfood Validation**: The dogfood workspace at `/Users/bradleyharaguchi/proofloop/dogfood/Safety-Proxy-MCP-Tools` contains intentional policy regressions that ProofLoop test harnesses can target without altering canonical production code.
