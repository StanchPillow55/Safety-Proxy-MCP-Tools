"""
Safety-Proxy Client

Main client class for interacting with Safety-Proxy.
"""

import logging
import os
from datetime import datetime, timezone
from functools import wraps
from typing import Any, Dict, Optional

import httpx

from .types import MCPRequest
from .validation import validate_request, validate_response

logger = logging.getLogger(__name__)


class SafetyProxyClient:
    """
    Client for Safety-Proxy MCP integration.

    Handles tool call mediation through Safety-Proxy with automatic
    request/response validation against JSON Schema.

    Example:
        >>> async with SafetyProxyClient(agent_id="my-agent") as client:
        ...     result = await client.invoke_tool(
        ...         tool="file_system",
        ...         operation="read_file",
        ...         args={"path": "/home/user/file.txt"}
        ...     )
    """

    def __init__(
        self,
        proxy_url: Optional[str] = None,
        agent_id: str = "default_agent",
        timeout: Optional[float] = None,
        validate_schema: bool = True,
    ):
        """
        Initialize Safety-Proxy client.

        Args:
            proxy_url: URL of the Safety-Proxy service (default: SAFETY_PROXY_URL, then
                http://127.0.0.1:8000)
            agent_id: Unique identifier for this agent
            timeout: Request timeout in seconds (default: SAFETY_PROXY_TIMEOUT, then 30)
            validate_schema: Whether to validate requests/responses against schema
        """
        self.proxy_url = (
            proxy_url or os.getenv("SAFETY_PROXY_URL") or "http://127.0.0.1:8000"
        ).rstrip("/")
        self.agent_id = agent_id
        self.timeout = (
            timeout if timeout is not None else float(os.getenv("SAFETY_PROXY_TIMEOUT", "30"))
        )
        self.validate_schema = validate_schema
        self._session: Optional[httpx.AsyncClient] = None

    @property
    def session(self) -> httpx.AsyncClient:
        """Get or create HTTP session."""
        if self._session is None:
            self._session = httpx.AsyncClient(timeout=self.timeout)
        return self._session

    async def invoke_tool(
        self,
        tool: str,
        operation: str,
        args: Dict[str, Any],
        user_ctx: Optional[Dict[str, Any]] = None,
        trace_id: Optional[str] = None,
        span_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Invoke a tool through Safety-Proxy.

        Args:
            tool: Tool name (e.g., "file_system")
            operation: Operation to perform (e.g., "read_file")
            args: Tool-specific arguments
            user_ctx: Optional user context (role, session, etc.)
            trace_id: Optional distributed trace ID (32 hex chars)
            span_id: Optional span ID for tracing (16 hex chars)

        Returns:
            The proxy's decision if allowed. The proxy does not run the tool; the caller does.

        Raises:
            ToolCallBlockedError: If the call is blocked by safety policy
            httpx.HTTPError: If there's a network/server error
            ValueError: If request validation fails
        """
        # Build request
        request = MCPRequest(
            ts=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            agent_id=self.agent_id,
            tool=tool,
            op=operation,
            args=args,
            user_ctx=user_ctx,
            trace_id=trace_id,
            span_id=span_id,
        )

        # Validate request
        if self.validate_schema:
            validate_request(request)

        # Send to proxy
        try:
            response = await self.session.post(
                f"{self.proxy_url}/v1/invoke",
                json=request.to_dict(),
            )
            response.raise_for_status()
            response_data = response.json()

            # Validate response
            if self.validate_schema:
                validate_response(response_data)

            # Check decision
            if response_data.get("allow") is not True:
                raise ToolCallBlockedError(
                    tool=tool,
                    operation=operation,
                    reason=response_data.get("reason") or "Access denied",
                    rules_hit=response_data.get("rules_hit", []),
                    model_scores=response_data.get("model_scores", {}),
                )

            return response_data

        except httpx.HTTPStatusError as e:
            if e.response.status_code == 403:
                # Blocked by policy
                error_data = e.response.json() if e.response.text else {}
                raise ToolCallBlockedError(
                    tool=tool,
                    operation=operation,
                    reason=error_data.get("message") or error_data.get("detail") or "Access denied",
                    rules_hit=[],
                )
            raise

    def wrap_tool(self, tool_name: str, operation: str = "call"):
        """
        Decorator to wrap a tool function with Safety-Proxy mediation.

        Usage:
            >>> @client.wrap_tool("http_request", "GET")
            ... async def get_url(url: str) -> dict:
            ...     # Original implementation
            ...     return {"content": "..."}
        """

        def decorator(func):
            @wraps(func)
            async def wrapper(*args, **kwargs):
                # Extract tool args from function kwargs
                tool_args = kwargs.copy()

                # Call through proxy
                await self.invoke_tool(tool=tool_name, operation=operation, args=tool_args)

                # If allowed, execute actual function
                return await func(*args, **kwargs)

            return wrapper

        return decorator

    async def close(self):
        """Close the HTTP session."""
        if self._session is not None:
            await self._session.aclose()
            self._session = None

    async def __aenter__(self):
        """Async context manager entry."""
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit."""
        await self.close()


class ToolCallBlockedError(Exception):
    """Raised when a tool call is blocked by Safety-Proxy."""

    def __init__(
        self,
        tool: str,
        operation: str,
        reason: str,
        rules_hit: list = None,
        model_scores: dict = None,
    ):
        """
        Initialize ToolCallBlockedError.

        Args:
            tool: Tool name that was blocked
            operation: Operation that was blocked
            reason: Human-readable reason for blocking
            rules_hit: List of policy rules that triggered
            model_scores: Safety model scores
        """
        self.tool = tool
        self.operation = operation
        self.reason = reason
        self.rules_hit = rules_hit or []
        self.model_scores = model_scores or {}
        super().__init__(f"Tool call blocked: {tool}.{operation} - {reason}")
