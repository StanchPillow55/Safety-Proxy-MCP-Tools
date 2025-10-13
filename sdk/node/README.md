# Safety-Proxy Node.js SDK

Node.js/TypeScript client library for integrating with Safety-Proxy MCP (Model Context Protocol).

## Installation

### From npm

```bash
npm install @safety-proxy/sdk
# or
yarn add @safety-proxy/sdk
```

### From Source

```bash
git clone https://github.com/your-org/safety-proxy.git
cd safety-proxy/sdk/node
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
    // Safe operation - will be allowed
    const result = await client.invokeTool(
      'file_system',
      'read_file',
      { path: '/home/user/document.txt' }
    );
    console.log('File content:', result);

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
      console.error('Model scores:', error.modelScores);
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
- **Automatic validation**: Request/response validation against MCP schema
- **Error handling**: Clear exception types for blocked calls
- **Tracing support**: OpenTelemetry trace/span ID propagation
- **Zero dependencies**: Only requires axios for HTTP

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
const result = await client.invokeTool(
  'http_request',
  'GET',
  { url: 'https://api.example.com/data' },
  { role: 'admin', session: 'abc123' },  // userCtx
  'a'.repeat(32),                        // traceId (32 hex chars)
  'b'.repeat(16)                         // spanId (16 hex chars)
);
```

**`wrapTool(toolName, operation?)`**

Create a wrapper function that mediates tool calls through Safety-Proxy.

```typescript
const readFile = client.wrapTool('file_system', 'read_file');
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
- `modelScores`: Safety model scores

```typescript
try {
  await client.invokeTool('dangerous_tool', 'risky_op', {});
} catch (error) {
  if (error instanceof ToolCallBlockedError) {
    console.log('Tool:', error.tool);
    console.log('Operation:', error.operation);
    console.log('Reason:', error.reason);
    console.log('Rules:', error.rulesHit);
    console.log('Scores:', error.modelScores);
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
const result = await client.invokeTool(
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

const result = await client.invokeTool(
  'api_call',
  'POST',
  { endpoint: '/users', body: { name: 'Alice' } },
  undefined,
  traceId,
  spanId
);
```

## Examples

See the `examples/` directory for complete working examples:

- `basic-usage.ts`: Simple tool invocation
- `wrapper-usage.ts`: Using the `wrapTool` method
- `error-handling.ts`: Handling blocked calls and errors
- `tracing.ts`: OpenTelemetry integration

## Development

### Setup

```bash
# Install dependencies
npm install

# Build TypeScript
npm run build

# Watch mode
npm run watch

# Run tests
npm test

# Lint
npm run lint

# Format
npm run format
```

### Building

```bash
# Compile TypeScript to JavaScript
npm run build

# Output will be in ./dist directory
```

### Publishing

```bash
# Build and publish to npm
npm run prepublishOnly
npm publish
```

## TypeScript Usage

This SDK is written in TypeScript and includes full type definitions:

```typescript
import { 
  SafetyProxyClient, 
  ToolCallBlockedError, 
  MCPRequest, 
  MCPResponse,
  Decision 
} from '@safety-proxy/sdk';

// Types are automatically inferred
const client = new SafetyProxyClient({ agentId: 'my-agent' });

// With explicit types
const result: Record<string, any> = await client.invokeTool(
  'file_system',
  'read_file',
  { path: '/home/user/file.txt' }
);
```

## License

MIT License - see LICENSE file for details.

## Support

- **Documentation**: [https://github.com/your-org/safety-proxy/docs](https://github.com/your-org/safety-proxy/docs)
- **Issues**: [https://github.com/your-org/safety-proxy/issues](https://github.com/your-org/safety-proxy/issues)
- **Security**: See [SECURITY.md](../../docs/SECURITY.md) for security reporting

## Contributing

Contributions are welcome! Please see [CONTRIBUTING.md](../../CONTRIBUTING.md) for guidelines.
