# Safety-Proxy Node.js SDK

The client asks Safety-Proxy whether an agent may make a tool call. The proxy answers allow or
deny; it does not run the tool. Your code runs it, and only after an allow.

## Installation

Not published on npm. From a checkout of this repository:

```bash
cd sdk/node
npm install
npm run build
npm link
```

## Quick Start

```typescript
import { SafetyProxyClient, ToolCallBlockedError } from '@safety-proxy/sdk';

async function main() {
  const client = new SafetyProxyClient({
    proxyUrl: 'http://127.0.0.1:8000',
    agentId: 'my-agent'
  });

  try {
    // Allowed only if 'my-agent' may use this tool (see config/agent_allowlists.yaml)
    const decision = await client.invokeTool(
      'read_file',
      'read',
      { path: '/home/user/document.txt' }
    );
    console.log('Allowed, trace', decision.trace_id);

    // Dangerous operation - will be blocked
    await client.invokeTool(
      'file_system',
      'delete_file',
      { path: '/etc/passwd' }
    );
  } catch (error) {
    if (error instanceof ToolCallBlockedError) {
      console.error('Blocked:', error.reason);
      console.error('Rules hit:', error.rulesHit);
    } else {
      console.error('Error:', error);
    }
  } finally {
    await client.close();
  }
}

main();
```

## Features

- **TypeScript support**: Full type definitions included
- **Async/await**: Built on modern async patterns with axios
- **Automatic validation**: Request/response validation of required fields
- **Error handling**: Clear exception types for blocked calls
- **Tracing support**: OpenTelemetry trace/span ID propagation
- **One dependency**: axios

## API Reference

### SafetyProxyClient

Main client class for interacting with Safety-Proxy.

```typescript
const client = new SafetyProxyClient({
  proxyUrl: 'http://127.0.0.1:8000',  // Safety-Proxy URL
  agentId: 'my-agent',                // Unique agent identifier
  timeout: 30000,                     // Request timeout (milliseconds)
  validateSchema: true                // Enable schema validation
});
```

#### Methods

**`invokeTool(tool, operation, args, userCtx?, traceId?, spanId?)`**

Invoke a tool through Safety-Proxy.

```typescript
const decision = await client.invokeTool(
  'http_request',
  'GET',
  { url: 'https://api.example.com/data' },
  { role: 'admin', session: 'abc123' },  // userCtx
  'a'.repeat(32),                        // traceId (32 hex chars)
  'b'.repeat(16)                         // spanId (16 hex chars)
);
```

**`wrapTool(toolName, operation, tool)`**

Wrap a function so that it runs only when Safety-Proxy allows the call.

```typescript
const readFile = client.wrapTool('read_file', 'read', ({ path }) => fs.readFile(path, 'utf8'));
const content = await readFile({ path: '/home/user/file.txt' });
```

**`close()`**

Close the HTTP client and cleanup resources.

```typescript
await client.close();
```

### ToolCallBlockedError

Exception raised when a tool call is blocked by Safety-Proxy.

**Properties:**
- `tool`: Tool name that was blocked
- `operation`: Operation that was blocked
- `reason`: Human-readable reason for blocking
- `rulesHit`: List of policy rules that triggered

```typescript
try {
  await client.invokeTool('dangerous_tool', 'risky_op', {});
} catch (error) {
  if (error instanceof ToolCallBlockedError) {
    console.log('Tool:', error.tool);
    console.log('Operation:', error.operation);
    console.log('Reason:', error.reason);
    console.log('Rules:', error.rulesHit);
  }
}
```

## Configuration

### Environment Variables

- `SAFETY_PROXY_URL`: Default proxy URL
- `SAFETY_PROXY_TIMEOUT`: Default request timeout in milliseconds

### User Context

Provide additional context about the user/session for policy evaluation:

```typescript
const decision = await client.invokeTool(
  'database',
  'query',
  { sql: 'SELECT * FROM users' },
  {
    role: 'admin',
    session: 'session-123',
    ip_address: '192.168.1.1',
    organization: 'acme-corp'
  }
);
```

### Distributed Tracing

Propagate trace IDs for end-to-end observability:

```typescript
import { randomBytes } from 'crypto';

const traceId = randomBytes(16).toString('hex');  // 32 hex chars
const spanId = randomBytes(8).toString('hex');    // 16 hex chars

const decision = await client.invokeTool(
  'api_call',
  'POST',
  { endpoint: '/users', body: { name: 'Alice' } },
  undefined,
  traceId,
  spanId
);
```

## Example

`examples/basic-usage.ts`, with a proxy running at http://127.0.0.1:8000.

## Tests

```bash
npm install
npm test        # builds, then runs against a local stand-in server
```
