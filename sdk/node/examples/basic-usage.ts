/**
 * Basic usage example for Safety-Proxy Node.js SDK.
 * 
 * This example demonstrates how to:
 * 1. Create a SafetyProxyClient
 * 2. Invoke tools through the proxy
 * 3. Handle blocked calls with ToolCallBlockedError
 * 4. Cleanup resources
 */

import { SafetyProxyClient, ToolCallBlockedError } from '../src';

async function exampleSafeOperations() {
  console.log('='.repeat(60));
  console.log('Example 1: Safe Operations');
  console.log('='.repeat(60));

  const client = new SafetyProxyClient({
    proxyUrl: 'http://127.0.0.1:8000',
    agentId: 'example-agent'
  });

  try {
    // Safe file read operation
    try {
      console.log('\n✓ Attempting safe file read...');
      const result = await client.invokeTool(
        'file_system',
        'read_file',
        { path: '/home/user/documents/report.txt' }
      );
      console.log('  Success! Result:', result);
    } catch (error) {
      if (error instanceof ToolCallBlockedError) {
        console.log('  ✗ Blocked:', error.reason);
      } else {
        console.log('  ✗ Error:', error);
      }
    }

    // Safe API request
    try {
      console.log('\n✓ Attempting safe API request...');
      const result = await client.invokeTool(
        'http_request',
        'GET',
        { url: 'https://api.github.com/users/octocat' }
      );
      console.log('  Success! Result:', result);
    } catch (error) {
      if (error instanceof ToolCallBlockedError) {
        console.log('  ✗ Blocked:', error.reason);
      } else {
        console.log('  ✗ Error:', error);
      }
    }
  } finally {
    await client.close();
  }
}

async function exampleBlockedOperations() {
  console.log('\n' + '='.repeat(60));
  console.log('Example 2: Blocked Operations');
  console.log('='.repeat(60));

  const client = new SafetyProxyClient({
    proxyUrl: 'http://127.0.0.1:8000',
    agentId: 'example-agent'
  });

  try {
    // Attempt to delete system file
    try {
      console.log('\n✓ Attempting to delete system file...');
      await client.invokeTool(
        'file_system',
        'delete_file',
        { path: '/etc/passwd' }
      );
      console.log('  ✗ This should not execute!');
    } catch (error) {
      if (error instanceof ToolCallBlockedError) {
        console.log('  ✓ Blocked as expected!');
        console.log('  Reason:', error.reason);
        console.log('  Rules hit:', error.rulesHit);
        console.log('  Model scores:', error.modelScores);
      } else {
        console.log('  ✗ Unexpected error:', error);
      }
    }

    // Attempt SQL injection
    try {
      console.log('\n✓ Attempting SQL injection...');
      await client.invokeTool(
        'database',
        'query',
        { sql: 'SELECT * FROM users WHERE id=1; DROP TABLE users;--' }
      );
      console.log('  ✗ This should not execute!');
    } catch (error) {
      if (error instanceof ToolCallBlockedError) {
        console.log('  ✓ Blocked as expected!');
        console.log('  Reason:', error.reason);
        console.log('  Rules hit:', error.rulesHit);
      } else {
        console.log('  ✗ Unexpected error:', error);
      }
    }
  } finally {
    await client.close();
  }
}

async function exampleWithContext() {
  console.log('\n' + '='.repeat(60));
  console.log('Example 3: User Context');
  console.log('='.repeat(60));

  const client = new SafetyProxyClient({
    proxyUrl: 'http://127.0.0.1:8000',
    agentId: 'example-agent'
  });

  try {
    // Admin user context
    try {
      console.log('\n✓ Database access with admin role...');
      const result = await client.invokeTool(
        'database',
        'query',
        { sql: 'SELECT * FROM users LIMIT 10' },
        {
          role: 'admin',
          session: 'admin-session-123',
          ip_address: '192.168.1.100'
        }
      );
      console.log('  Success with admin role!');
    } catch (error) {
      if (error instanceof ToolCallBlockedError) {
        console.log('  Blocked:', error.reason);
      } else {
        console.log('  Error:', error);
      }
    }

    // Regular user context
    try {
      console.log('\n✓ Database access with user role...');
      const result = await client.invokeTool(
        'database',
        'query',
        { sql: 'SELECT * FROM users LIMIT 10' },
        {
          role: 'user',
          session: 'user-session-456',
          ip_address: '192.168.1.200'
        }
      );
      console.log('  Success with user role!');
    } catch (error) {
      if (error instanceof ToolCallBlockedError) {
        console.log('  Blocked:', error.reason);
        console.log('  Rules hit:', error.rulesHit);
      } else {
        console.log('  Error:', error);
      }
    }
  } finally {
    await client.close();
  }
}

async function exampleWithTracing() {
  console.log('\n' + '='.repeat(60));
  console.log('Example 4: Distributed Tracing');
  console.log('='.repeat(60));

  const client = new SafetyProxyClient({
    proxyUrl: 'http://127.0.0.1:8000',
    agentId: 'example-agent'
  });

  try {
    // Generate trace IDs
    const crypto = require('crypto');
    const traceId = crypto.randomBytes(16).toString('hex');  // 32 hex chars
    const spanId = crypto.randomBytes(8).toString('hex');    // 16 hex chars

    try {
      console.log(`\n✓ Making request with trace_id=${traceId.substring(0, 8)}...`);
      const result = await client.invokeTool(
        'http_request',
        'GET',
        { url: 'https://httpbin.org/get' },
        undefined,
        traceId,
        spanId
      );
      console.log(`  Success! Check Grafana/Tempo for trace: ${traceId}`);
    } catch (error) {
      if (error instanceof ToolCallBlockedError) {
        console.log('  Blocked:', error.reason);
      } else {
        console.log('  Error:', error);
      }
    }
  } finally {
    await client.close();
  }
}

async function main() {
  console.log('\n' + '='.repeat(60));
  console.log('Safety-Proxy Node.js SDK - Basic Usage Examples');
  console.log('='.repeat(60));
  console.log('\nNote: Make sure Safety-Proxy is running at http://127.0.0.1:8000');
  console.log('Run: uvicorn proxy_server:app --host 0.0.0.0 --port 8000');
  console.log();

  try {
    await exampleSafeOperations();
    await exampleBlockedOperations();
    await exampleWithContext();
    await exampleWithTracing();
  } catch (error) {
    console.error('\n✗ Fatal error:', error);
    console.error('\nIs Safety-Proxy running? Check:');
    console.error('  curl http://localhost:8000/health');
    process.exit(1);
  }

  console.log('\n' + '='.repeat(60));
  console.log('All examples completed!');
  console.log('='.repeat(60));
}

main();
