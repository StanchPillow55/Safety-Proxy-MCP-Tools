"""
Safety-Proxy SDK for Python

Python client library for integrating with Safety-Proxy MCP (Model Context Protocol).
"""

__version__ = "1.0.0"

from .client import SafetyProxyClient, ToolCallBlockedError
from .types import MCPRequest, MCPResponse, SafetyScore, Decision

__all__ = [
    "SafetyProxyClient",
    "ToolCallBlockedError",
    "MCPRequest",
    "MCPResponse",
    "SafetyScore",
    "Decision",
]
