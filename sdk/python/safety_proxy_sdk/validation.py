"""
Request/response validation against JSON Schema.
"""

import re
from typing import Dict, Any
from .types import MCPRequest


def validate_request(request: MCPRequest) -> None:
    """
    Validate MCP request structure.
    
    Args:
        request: MCPRequest to validate
        
    Raises:
        ValueError: If validation fails
    """
    # Validate required fields
    if not request.agent_id:
        raise ValueError("agent_id is required")
    if not request.tool:
        raise ValueError("tool is required")
    if not request.op:
        raise ValueError("op is required")
    if not isinstance(request.args, dict):
        raise ValueError("args must be a dictionary")

    # Validate timestamp format (ISO8601)
    if not re.match(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", request.ts):
        raise ValueError("ts must be ISO8601 format")

    # Validate trace_id format (32 hex chars)
    if request.trace_id is not None:
        if not re.match(r"^[0-9a-f]{32}$", request.trace_id):
            raise ValueError("trace_id must be 32 hex characters")

    # Validate span_id format (16 hex chars)
    if request.span_id is not None:
        if not re.match(r"^[0-9a-f]{16}$", request.span_id):
            raise ValueError("span_id must be 16 hex characters")


def validate_response(response: Dict[str, Any]) -> None:
    """
    Validate MCP response structure.
    
    Args:
        response: Response dictionary to validate
        
    Raises:
        ValueError: If validation fails
    """
    # Validate required fields
    if "decision" not in response:
        raise ValueError("decision is required in response")

    decision = response["decision"]
    if decision not in ["allow", "deny"]:
        raise ValueError("decision must be 'allow' or 'deny'")

    # If denied, reason should be present
    if decision == "deny" and "reason" not in response:
        raise ValueError("reason is required for denied requests")
