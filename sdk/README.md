# Safety-Proxy SDKs

Official client libraries for integrating with Safety-Proxy MCP (Model Context Protocol).

## Available SDKs

### Python SDK

Python client library with async/await support.

- **Location**: `sdk/python/`
- **Package**: `safety-proxy-sdk`
- **Documentation**: [Python README](python/README.md)
- **Installation**: `pip install safety-proxy-sdk`

**Quick Start:**
```python
from safety_proxy_sdk import SafetyProxyClient, ToolCallBlockedError

async with SafetyProxyClient(agent_id="my-agent") as client:
    result = await client.invoke_tool("file_system", "read_file", {"path": "/home/user/file.txt"})
```

### Node.js SDK

TypeScript/JavaScript client library with full type support.

- **Location**: `sdk/node/`
- **Package**: `@safety-proxy/sdk`
- **Documentation**: [Node.js README](node/README.md)
- **Installation**: `npm install @safety-proxy/sdk`

**Quick Start:**
```typescript
import { SafetyProxyClient } from '@safety-proxy/sdk';

const client = new SafetyProxyClient({ agentId: 'my-agent' });
const result = await client.invokeTool('file_system', 'read_file', { path: '/home/user/file.txt' });
```

## Features

Both SDKs provide:

- ✅ **Simple API**: Clean, intuitive interface for tool invocation
- ✅ **Type Safety**: Full type definitions (Python type hints, TypeScript)
- ✅ **Schema Validation**: Automatic request/response validation
- ✅ **Error Handling**: Clear exception types for blocked calls
- ✅ **Tracing Support**: OpenTelemetry trace/span ID propagation
- ✅ **User Context**: Pass session/role info for policy evaluation
- ✅ **Async/Await**: Modern async patterns in both languages

## Architecture

```
┌─────────────┐
│   Your App  │
└──────┬──────┘
       │ (SDK)
       ▼
┌─────────────────┐
│  Safety-Proxy   │
├─────────────────┤
│ Policy Engine   │ ← OPA Rego + Python DSL
│ Safety Models   │ ← Llama-Guard + ShieldGemma
│ Decision Logic  │
└──────┬──────────┘
       │
       ▼
┌─────────────┐
│    Tools    │
└─────────────┘
```

## Usage Patterns

### 1. Direct Invocation

Call tools directly through the SDK:

**Python:**
```python
result = await client.invoke_tool("database", "query", {"sql": "SELECT * FROM users"})
```

**Node.js:**
```typescript
const result = await client.invokeTool('database', 'query', { sql: 'SELECT * FROM users' });
```

### 2. Tool Wrapping

Wrap existing tool functions with safety mediation:

**Python:**
```python
@client.wrap_tool("http_request", "GET")
async def fetch_url(url: str):
    return await httpx.get(url)
```

**Node.js:**
```typescript
const fetchUrl = client.wrapTool('http_request', 'GET');
const data = await fetchUrl({ url: 'https://api.example.com' });
```

### 3. Context Propagation

Pass user context for policy evaluation:

**Python:**
```python
result = await client.invoke_tool(
    "admin_tool", "action", {},
    user_ctx={"role": "admin", "session": "abc123"}
)
```

**Node.js:**
```typescript
const result = await client.invokeTool(
  'admin_tool', 'action', {},
  { role: 'admin', session: 'abc123' }
);
```

### 4. Distributed Tracing

Propagate trace IDs for end-to-end observability:

**Python:**
```python
import uuid
trace_id = uuid.uuid4().hex
result = await client.invoke_tool("tool", "op", {}, trace_id=trace_id)
```

**Node.js:**
```typescript
import { randomBytes } from 'crypto';
const traceId = randomBytes(16).toString('hex');
const result = await client.invokeTool('tool', 'op', {}, undefined, traceId);
```

## Error Handling

Both SDKs raise/throw a `ToolCallBlockedError` when a tool call is blocked:

**Python:**
```python
try:
    await client.invoke_tool("dangerous_tool", "risky_op", {})
except ToolCallBlockedError as e:
    print(f"Blocked: {e.reason}")
    print(f"Rules: {e.rules_hit}")
    print(f"Scores: {e.model_scores}")
```

**Node.js:**
```typescript
try {
  await client.invokeTool('dangerous_tool', 'risky_op', {});
} catch (error) {
  if (error instanceof ToolCallBlockedError) {
    console.log('Blocked:', error.reason);
    console.log('Rules:', error.rulesHit);
    console.log('Scores:', error.modelScores);
  }
}
```

## Examples

Each SDK includes working examples:

- **Python**: `sdk/python/examples/basic_usage.py`
- **Node.js**: `sdk/node/examples/basic-usage.ts`

Run examples:
```bash
# Python
cd sdk/python/examples
python basic_usage.py

# Node.js
cd sdk/node
npm install
npm run build
npx ts-node examples/basic-usage.ts
```

## Development

### Python SDK

```bash
cd sdk/python
pip install -e ".[dev]"
pytest
```

### Node.js SDK

```bash
cd sdk/node
npm install
npm run build
npm test
```

## Publishing

### Python SDK to PyPI

```bash
cd sdk/python
python setup.py sdist bdist_wheel
twine upload dist/*
```

### Node.js SDK to npm

```bash
cd sdk/node
npm run build
npm publish
```

## Support

- **Issues**: [GitHub Issues](https://github.com/your-org/safety-proxy/issues)
- **Security**: See [SECURITY.md](../docs/SECURITY.md)
- **Documentation**: [Project Docs](../docs/)

## License

MIT License - see [LICENSE](../LICENSE) for details.
