# Safety-Proxy SDK Quick Start

## Python

### Installation
```bash
pip install safety-proxy-sdk
```

### Basic Usage
```python
import asyncio
from safety_proxy_sdk import SafetyProxyClient, ToolCallBlockedError

async def main():
    async with SafetyProxyClient(agent_id="my-agent") as client:
        try:
            result = await client.invoke_tool(
                "file_system",
                "read_file",
                {"path": "/home/user/file.txt"}
            )
            print(result)
        except ToolCallBlockedError as e:
            print(f"Blocked: {e.reason}")

asyncio.run(main())
```

### Run Example
```bash
cd sdk/python/examples
python basic_usage.py
```

---

## Node.js

### Installation
```bash
npm install @safety-proxy/sdk
```

### Basic Usage
```typescript
import { SafetyProxyClient, ToolCallBlockedError } from '@safety-proxy/sdk';

async function main() {
  const client = new SafetyProxyClient({ agentId: 'my-agent' });
  
  try {
    const result = await client.invokeTool(
      'file_system',
      'read_file',
      { path: '/home/user/file.txt' }
    );
    console.log(result);
  } catch (error) {
    if (error instanceof ToolCallBlockedError) {
      console.log('Blocked:', error.reason);
    }
  } finally {
    await client.close();
  }
}

main();
```

### Run Example
```bash
cd sdk/node
npm install
npm run build
npx ts-node examples/basic-usage.ts
```

---

## Prerequisites

Both SDKs require Safety-Proxy to be running:

```bash
# Start Safety-Proxy
uvicorn proxy_server:app --host 0.0.0.0 --port 8000

# Check health
curl http://localhost:8000/health
```

---

## Documentation

- **Python SDK**: [sdk/python/README.md](python/README.md)
- **Node.js SDK**: [sdk/node/README.md](node/README.md)
- **Full Documentation**: [sdk/README.md](README.md)
- **Implementation Details**: [docs/SDK_IMPLEMENTATION.md](../docs/SDK_IMPLEMENTATION.md)
