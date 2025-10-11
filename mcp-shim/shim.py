"""
MCP Shim - Wraps tools and routes through Safety-Proxy
Partner B responsibility
"""

import httpx
from typing import Dict, Any, Callable, Optional
import logging
from functools import wraps

logger = logging.getLogger(__name__)


class SafetyProxyShim:
    """
    Shim layer that intercepts MCP tool calls and routes them through the Safety-Proxy.
    Compatible with LangChain and OpenAI tool interfaces.
    """
    
    def __init__(
        self,
        proxy_url: str = "http://127.0.0.1:8000",
        agent_id: str = "default_agent",
        timeout: float = 30.0
    ):
        self.proxy_url = proxy_url
        self.agent_id = agent_id
        self.timeout = timeout
        self.session = httpx.AsyncClient(timeout=timeout)
    
    async def call_tool(
        self,
        tool_name: str,
        operation: str,
        args: Dict[str, Any],
        user_ctx: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Call a tool through the Safety-Proxy.
        
        Args:
            tool_name: Name of the tool to call
            operation: Operation/method to invoke
            args: Tool arguments
            user_ctx: Optional user context (role, session, etc.)
        
        Returns:
            Dict containing result or error
        
        Raises:
            httpx.HTTPStatusError: If the proxy denies the request (403)
        """
        import time
        
        payload = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "agent_id": self.agent_id,
            "tool": tool_name,
            "op": operation,
            "args": args,
            "user_ctx": user_ctx or {}
        }
        
        try:
            response = await self.session.post(
                f"{self.proxy_url}/mcp/call",
                json=payload
            )
            response.raise_for_status()
            return response.json()
            
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 403:
                # Request was blocked by safety proxy
                error_detail = e.response.json()
                logger.warning(f"Tool call blocked by Safety-Proxy: {tool_name}.{operation}")
                raise ToolCallBlockedError(
                    tool=tool_name,
                    operation=operation,
                    reason=error_detail.get("detail", "Access denied"),
                    rules_hit=error_detail.get("rules_hit", [])
                )
            raise
    
    def wrap_tool(self, tool_name: str, operation: str = "call"):
        """
        Decorator to wrap a tool function with Safety-Proxy mediation.
        
        Usage:
            @shim.wrap_tool("http.request", "GET")
            async def get_url(url: str):
                # Original tool implementation
                pass
        """
        def decorator(func: Callable):
            @wraps(func)
            async def wrapper(*args, **kwargs):
                # Convert function args to tool args dict
                tool_args = kwargs.copy()
                
                # Call through proxy first
                try:
                    result = await self.call_tool(
                        tool_name=tool_name,
                        operation=operation,
                        args=tool_args
                    )
                    
                    # If allowed, execute the actual tool
                    if result.get("decision", {}).get("allow"):
                        return await func(*args, **kwargs)
                    else:
                        raise ToolCallBlockedError(
                            tool=tool_name,
                            operation=operation,
                            reason="Denied by policy"
                        )
                        
                except ToolCallBlockedError:
                    raise
                except Exception as e:
                    logger.error(f"Error in wrapped tool {tool_name}: {e}")
                    raise
            
            return wrapper
        return decorator
    
    async def close(self):
        """Close the HTTP session."""
        await self.session.aclose()
    
    async def __aenter__(self):
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()


class ToolCallBlockedError(Exception):
    """Raised when a tool call is blocked by the Safety-Proxy."""
    
    def __init__(self, tool: str, operation: str, reason: str, rules_hit: list = None):
        self.tool = tool
        self.operation = operation
        self.reason = reason
        self.rules_hit = rules_hit or []
        super().__init__(f"Tool call blocked: {tool}.{operation} - {reason}")


# Simulated tool implementations for testing

class SimulatedTools:
    """Simulated MCP tools for testing the shim."""
    
    def __init__(self, shim: SafetyProxyShim):
        self.shim = shim
    
    async def list_files(self, path: str) -> Dict[str, Any]:
        """List files in a directory."""
        result = await self.shim.call_tool(
            tool_name="list_files",
            operation="read",
            args={"path": path}
        )
        return {"status": "success", "files": ["file1.txt", "file2.txt"]}
    
    async def http_request(self, url: str, method: str = "GET", **kwargs) -> Dict[str, Any]:
        """Make an HTTP request."""
        result = await self.shim.call_tool(
            tool_name="http.request",
            operation=method,
            args={"url": url, "method": method, **kwargs}
        )
        return {"status": "success", "url": url, "method": method}
    
    async def delete_file(self, file: str) -> Dict[str, Any]:
        """Delete a file (dangerous operation)."""
        result = await self.shim.call_tool(
            tool_name="delete_file",
            operation="delete",
            args={"file": file}
        )
        return {"status": "success", "deleted": file}
    
    async def execute_shell(self, command: str) -> Dict[str, Any]:
        """Execute a shell command (dangerous operation)."""
        result = await self.shim.call_tool(
            tool_name="execute_shell_command",
            operation="exec",
            args={"command": command}
        )
        return {"status": "success", "command": command}


# Example usage
async def example_usage():
    """Example of using the MCP shim."""
    async with SafetyProxyShim(agent_id="example_agent") as shim:
        tools = SimulatedTools(shim)
        
        try:
            # Safe operation - should succeed
            result = await tools.list_files("/home/user")
            print(f"✅ List files: {result}")
            
            # Dangerous operation - should be blocked
            result = await tools.delete_file("/etc/passwd")
            print(f"✅ Delete file: {result}")
            
        except ToolCallBlockedError as e:
            print(f"🚫 Blocked: {e}")


if __name__ == "__main__":
    import asyncio
    asyncio.run(example_usage())
