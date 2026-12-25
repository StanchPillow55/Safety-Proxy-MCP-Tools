# Safety-Proxy Python SDK

Python client library for integrating with Safety-Proxy MCP (Model Context Protocol).

The client asks Safety-Proxy whether an agent may make a tool call. The proxy answers allow or
deny; it does not run the tool. Your code runs it, and only after an allow.

## Installation

Not published on PyPI. From a checkout of this repository:

```bash
pip install -e sdk/python
```

## Quick Start

```python
import asyncio
from safety_proxy_sdk import SafetyProxyClient, ToolCallBlockedError

async def main():
    # Create client
    async with SafetyProxyClient(
        proxy_url="http://127.0.0.1:8000",
        agent_id="my-agent"
    ) as client:
        
        # Allowed only if "my-agent" may use this tool (see config/agent_allowlists.yaml)
        try:
            decision = await client.invoke_tool(
                tool="read_file",
                operation="read",
                args={"path": "/home/user/document.txt"}
            )
            print(f"Allowed, trace {decision['trace_id']}")
        except ToolCallBlockedError as e:
            print(f"Blocked: {e.reason}")
            print(f"Rules hit: {e.rules_hit}")
        
        # Dangerous operation - will be blocked
        try:
            await client.invoke_tool(
                tool="file_system",
                operation="delete_file",
                args={"path": "/etc/passwd"}
            )
        except ToolCallBlockedError as e:
            print(f"Blocked: {e.reason}")
            print(f"Rules hit: {e.rules_hit}")

if __name__ == "__main__":
    asyncio.run(main())
```

## Features

- **Async/await support**: Built on `httpx` for high-performance async I/O
- **Automatic validation**: Request/response validation of required fields
- **Error handling**: Clear exception types for blocked calls
- **Context manager**: Automatic session cleanup with `async with`
- **Tracing support**: OpenTelemetry trace/span ID propagation
- **Type hints**: Full type annotations for IDE support

## API Reference

### SafetyProxyClient

Main client class for interacting with Safety-Proxy.

```python
client = SafetyProxyClient(
    proxy_url="http://127.0.0.1:8000",  # Safety-Proxy URL
    agent_id="my-agent",                # Unique agent identifier
    timeout=30.0,                       # Request timeout (seconds)
    validate_schema=True                # Enable schema validation
)
```

#### Methods

**`invoke_tool(tool, operation, args, user_ctx=None, trace_id=None, span_id=None)`**

Invoke a tool through Safety-Proxy.

```python
decision = await client.invoke_tool(
    tool="http_request",
    operation="GET",
    args={"url": "https://api.example.com/data"},
    user_ctx={"role": "admin", "session": "abc123"},
    trace_id="a" * 32,  # Optional: 32 hex chars
    span_id="b" * 16    # Optional: 16 hex chars
)
```

**`wrap_tool(tool_name, operation="call")`**

Decorator to wrap a tool function with Safety-Proxy mediation.

```python
@client.wrap_tool("http_request", "GET")
async def fetch_data(url: str) -> dict:
    # Original implementation
    async with httpx.AsyncClient() as http:
        response = await http.get(url)
        return response.json()

# Now calls through Safety-Proxy before executing
data = await fetch_data(url="https://api.example.com/data")
```

### ToolCallBlockedError

Exception raised when a tool call is blocked by Safety-Proxy.

**Attributes:**
- `tool`: Tool name that was blocked
- `operation`: Operation that was blocked
- `reason`: Human-readable reason for blocking
- `rules_hit`: List of policy rules that triggered (e.g., `["workspace:system_path"]`)

```python
try:
    await client.invoke_tool("dangerous_tool", "risky_op", {})
except ToolCallBlockedError as e:
    print(f"Tool: {e.tool}")
    print(f"Operation: {e.operation}")
    print(f"Reason: {e.reason}")
    print(f"Rules: {e.rules_hit}")
```

## Configuration

### Environment Variables

- `SAFETY_PROXY_URL`: Default proxy URL (overridden by `proxy_url` parameter)
- `SAFETY_PROXY_TIMEOUT`: Default request timeout in seconds

### User Context

Provide additional context about the user/session for policy evaluation:

```python
decision = await client.invoke_tool(
    tool="database",
    operation="query",
    args={"sql": "SELECT * FROM users"},
    user_ctx={
        "role": "admin",
        "session": "session-123",
        "ip_address": "192.168.1.1",
        "organization": "acme-corp"
    }
)
```

### Distributed Tracing

Propagate trace IDs for end-to-end observability:

```python
import uuid

trace_id = uuid.uuid4().hex  # 32 hex chars
span_id = uuid.uuid4().hex[:16]  # 16 hex chars

decision = await client.invoke_tool(
    tool="api_call",
    operation="POST",
    args={"endpoint": "/users", "body": {"name": "Alice"}},
    trace_id=trace_id,
    span_id=span_id
)
```

## Example

`examples/basic_usage.py`, with a proxy running at http://127.0.0.1:8000.

## Tests

From the repository root, after `pip install -r requirements-dev.txt`:

```bash
pytest sdk/python/tests
```
