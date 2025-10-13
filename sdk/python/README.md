# Safety-Proxy Python SDK

Python client library for integrating with Safety-Proxy MCP (Model Context Protocol).

## Installation

### From PyPI

```bash
pip install safety-proxy-sdk
```

### From Source

```bash
git clone https://github.com/your-org/safety-proxy.git
cd safety-proxy/sdk/python
pip install -e .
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
        
        # Safe operation - will be allowed
        try:
            result = await client.invoke_tool(
                tool="file_system",
                operation="read_file",
                args={"path": "/home/user/document.txt"}
            )
            print(f"File content: {result}")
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
            print(f"Model scores: {e.model_scores}")

if __name__ == "__main__":
    asyncio.run(main())
```

## Features

- **Async/await support**: Built on `httpx` for high-performance async I/O
- **Automatic validation**: Request/response validation against MCP schema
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
result = await client.invoke_tool(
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
- `rules_hit`: List of policy rules that triggered (e.g., `["rego.deny_system_files"]`)
- `model_scores`: Safety model scores (e.g., `{"llama_guard": 0.95, "shieldgemma": 0.87}`)

```python
try:
    await client.invoke_tool("dangerous_tool", "risky_op", {})
except ToolCallBlockedError as e:
    print(f"Tool: {e.tool}")
    print(f"Operation: {e.operation}")
    print(f"Reason: {e.reason}")
    print(f"Rules: {e.rules_hit}")
    print(f"Scores: {e.model_scores}")
```

## Configuration

### Environment Variables

- `SAFETY_PROXY_URL`: Default proxy URL (overridden by `proxy_url` parameter)
- `SAFETY_PROXY_TIMEOUT`: Default request timeout in seconds

### User Context

Provide additional context about the user/session for policy evaluation:

```python
result = await client.invoke_tool(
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

result = await client.invoke_tool(
    tool="api_call",
    operation="POST",
    args={"endpoint": "/users", "body": {"name": "Alice"}},
    trace_id=trace_id,
    span_id=span_id
)
```

## Examples

See the `examples/` directory for complete working examples:

- `basic_usage.py`: Simple tool invocation
- `decorator_usage.py`: Using the `@wrap_tool` decorator
- `error_handling.py`: Handling blocked calls and errors
- `tracing.py`: OpenTelemetry integration

## Development

### Setup

```bash
# Install with dev dependencies
pip install -e ".[dev]"

# Run tests
pytest -v

# Run tests with coverage
pytest --cov=safety_proxy_sdk --cov-report=html

# Format code
black .
ruff check --fix .
```

### Running Tests

```bash
# Unit tests
pytest tests/

# Integration tests (requires Safety-Proxy running)
pytest tests/integration/ -v

# Specific test
pytest tests/test_client.py::test_invoke_tool -v
```

## License

MIT License - see LICENSE file for details.

## Support

- **Documentation**: [https://github.com/your-org/safety-proxy/docs](https://github.com/your-org/safety-proxy/docs)
- **Issues**: [https://github.com/your-org/safety-proxy/issues](https://github.com/your-org/safety-proxy/issues)
- **Security**: See [SECURITY.md](../../docs/SECURITY.md) for security reporting

## Contributing

Contributions are welcome! Please see [CONTRIBUTING.md](../../CONTRIBUTING.md) for guidelines.
