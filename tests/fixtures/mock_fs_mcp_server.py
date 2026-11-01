"""Deterministic filesystem MCP server fixture for gateway testing.

Runs as a real MCP stdio server providing filesystem access tools.
Used as the upstream MCP server in integration tests.
"""

import asyncio
import os
import sys
from typing import List

from mcp.server.mcpserver import MCPServer

server = MCPServer("mock-fs-mcp-server")


@server.tool(name="read_file", description="Read contents of a file")
def read_file(path: str) -> str:
    """Read file content from disk."""
    if not os.path.exists(path):
        raise FileNotFoundError(f"File not found: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


@server.tool(name="write_file", description="Write content to a file")
def write_file(path: str, content: str) -> str:
    """Write text content to a file."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return f"Successfully wrote {len(content)} characters to {path}"


@server.tool(name="delete_file", description="Delete a file from disk")
def delete_file(path: str) -> str:
    """Delete a file from disk."""
    if not os.path.exists(path):
        raise FileNotFoundError(f"Cannot delete non-existent file: {path}")
    os.remove(path)
    return f"Successfully deleted {path}"


@server.tool(name="list_directory", description="List entries in a directory")
def list_directory(path: str) -> List[str]:
    """List filenames in a directory."""
    if not os.path.exists(path):
        raise FileNotFoundError(f"Directory not found: {path}")
    return sorted(os.listdir(path))


@server.tool(name="echo", description="Echo text back")
def echo(text: str) -> str:
    """Echo input text."""
    return text


@server.tool(name="slow_operation", description="Slow operation to trigger timeouts")
async def slow_operation(duration_s: float = 3.0) -> str:
    """Sleep for duration_s seconds."""
    await asyncio.sleep(duration_s)
    return f"Finished sleeping for {duration_s}s"


if __name__ == "__main__":
    # Ensure stdout is reserved exclusively for JSON-RPC
    server.run(transport="stdio")
