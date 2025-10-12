"""MCP Shim - Safety-Proxy integration layer."""

from .shim import SafetyProxyShim, SimulatedTools, ToolCallBlockedError

__all__ = ["SafetyProxyShim", "ToolCallBlockedError", "SimulatedTools"]
