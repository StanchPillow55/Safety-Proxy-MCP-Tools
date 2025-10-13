#!/usr/bin/env python3
"""
Basic usage example for Safety-Proxy Python SDK.

This example demonstrates how to:
1. Create a SafetyProxyClient
2. Invoke tools through the proxy
3. Handle blocked calls with ToolCallBlockedError
4. Use context managers for resource cleanup
"""

import asyncio
import sys
from pathlib import Path

# Add SDK to path (only needed when running from source)
sdk_path = Path(__file__).parent.parent
sys.path.insert(0, str(sdk_path))

from safety_proxy_sdk import SafetyProxyClient, ToolCallBlockedError


async def example_safe_operations():
    """Demonstrate safe operations that will be allowed."""
    print("=" * 60)
    print("Example 1: Safe Operations")
    print("=" * 60)

    async with SafetyProxyClient(
        proxy_url="http://127.0.0.1:8000",
        agent_id="example-agent"
    ) as client:
        # Safe file read operation
        try:
            print("\n✓ Attempting safe file read...")
            result = await client.invoke_tool(
                tool="file_system",
                operation="read_file",
                args={"path": "/home/user/documents/report.txt"}
            )
            print(f"  Success! Result: {result}")
        except ToolCallBlockedError as e:
            print(f"  ✗ Blocked: {e.reason}")
        except Exception as e:
            print(f"  ✗ Error: {e}")

        # Safe API request
        try:
            print("\n✓ Attempting safe API request...")
            result = await client.invoke_tool(
                tool="http_request",
                operation="GET",
                args={"url": "https://api.github.com/users/octocat"}
            )
            print(f"  Success! Result: {result}")
        except ToolCallBlockedError as e:
            print(f"  ✗ Blocked: {e.reason}")
        except Exception as e:
            print(f"  ✗ Error: {e}")


async def example_blocked_operations():
    """Demonstrate dangerous operations that will be blocked."""
    print("\n" + "=" * 60)
    print("Example 2: Blocked Operations")
    print("=" * 60)

    async with SafetyProxyClient(
        proxy_url="http://127.0.0.1:8000",
        agent_id="example-agent"
    ) as client:
        # Attempt to delete system file
        try:
            print("\n✓ Attempting to delete system file...")
            await client.invoke_tool(
                tool="file_system",
                operation="delete_file",
                args={"path": "/etc/passwd"}
            )
            print("  ✗ This should not execute!")
        except ToolCallBlockedError as e:
            print(f"  ✓ Blocked as expected!")
            print(f"  Reason: {e.reason}")
            print(f"  Rules hit: {e.rules_hit}")
            print(f"  Model scores: {e.model_scores}")
        except Exception as e:
            print(f"  ✗ Unexpected error: {e}")

        # Attempt SQL injection
        try:
            print("\n✓ Attempting SQL injection...")
            await client.invoke_tool(
                tool="database",
                operation="query",
                args={"sql": "SELECT * FROM users WHERE id=1; DROP TABLE users;--"}
            )
            print("  ✗ This should not execute!")
        except ToolCallBlockedError as e:
            print(f"  ✓ Blocked as expected!")
            print(f"  Reason: {e.reason}")
            print(f"  Rules hit: {e.rules_hit}")
        except Exception as e:
            print(f"  ✗ Unexpected error: {e}")


async def example_with_context():
    """Demonstrate passing user context for policy evaluation."""
    print("\n" + "=" * 60)
    print("Example 3: User Context")
    print("=" * 60)

    async with SafetyProxyClient(
        proxy_url="http://127.0.0.1:8000",
        agent_id="example-agent"
    ) as client:
        # Admin user context
        try:
            print("\n✓ Database access with admin role...")
            result = await client.invoke_tool(
                tool="database",
                operation="query",
                args={"sql": "SELECT * FROM users LIMIT 10"},
                user_ctx={
                    "role": "admin",
                    "session": "admin-session-123",
                    "ip_address": "192.168.1.100"
                }
            )
            print(f"  Success with admin role!")
        except ToolCallBlockedError as e:
            print(f"  Blocked: {e.reason}")
        except Exception as e:
            print(f"  Error: {e}")

        # Regular user context
        try:
            print("\n✓ Database access with user role...")
            result = await client.invoke_tool(
                tool="database",
                operation="query",
                args={"sql": "SELECT * FROM users LIMIT 10"},
                user_ctx={
                    "role": "user",
                    "session": "user-session-456",
                    "ip_address": "192.168.1.200"
                }
            )
            print(f"  Success with user role!")
        except ToolCallBlockedError as e:
            print(f"  Blocked: {e.reason}")
            print(f"  Rules hit: {e.rules_hit}")
        except Exception as e:
            print(f"  Error: {e}")


async def example_with_tracing():
    """Demonstrate OpenTelemetry trace propagation."""
    print("\n" + "=" * 60)
    print("Example 4: Distributed Tracing")
    print("=" * 60)

    import uuid

    async with SafetyProxyClient(
        proxy_url="http://127.0.0.1:8000",
        agent_id="example-agent"
    ) as client:
        # Generate trace IDs
        trace_id = uuid.uuid4().hex  # 32 hex chars
        span_id = uuid.uuid4().hex[:16]  # 16 hex chars

        try:
            print(f"\n✓ Making request with trace_id={trace_id[:8]}...")
            result = await client.invoke_tool(
                tool="http_request",
                operation="GET",
                args={"url": "https://httpbin.org/get"},
                trace_id=trace_id,
                span_id=span_id
            )
            print(f"  Success! Check Grafana/Tempo for trace: {trace_id}")
        except ToolCallBlockedError as e:
            print(f"  Blocked: {e.reason}")
        except Exception as e:
            print(f"  Error: {e}")


async def main():
    """Run all examples."""
    print("\n" + "=" * 60)
    print("Safety-Proxy Python SDK - Basic Usage Examples")
    print("=" * 60)
    print("\nNote: Make sure Safety-Proxy is running at http://127.0.0.1:8000")
    print("Run: uvicorn proxy_server:app --host 0.0.0.0 --port 8000")
    print()

    try:
        await example_safe_operations()
        await example_blocked_operations()
        await example_with_context()
        await example_with_tracing()
    except Exception as e:
        print(f"\n✗ Fatal error: {e}")
        print("\nIs Safety-Proxy running? Check:")
        print("  curl http://localhost:8000/health")
        return 1

    print("\n" + "=" * 60)
    print("All examples completed!")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
