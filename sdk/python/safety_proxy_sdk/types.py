"""
Type definitions for Safety-Proxy SDK.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class Decision(str, Enum):
    """Policy decision outcome."""

    ALLOW = "allow"
    DENY = "deny"


@dataclass
class SafetyScore:
    """Safety model evaluation score."""

    risk_score: float  # 0.0 (safe) to 1.0 (high risk)
    category: Optional[str] = None
    confidence: float = 1.0
    error: Optional[str] = None


@dataclass
class MCPRequest:
    """MCP tool invocation request."""

    ts: str  # ISO8601 timestamp
    agent_id: str
    tool: str
    op: str
    args: Dict[str, Any]
    user_ctx: Optional[Dict[str, Any]] = None
    trace_id: Optional[str] = None
    span_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        result = {
            "ts": self.ts,
            "agent_id": self.agent_id,
            "tool": self.tool,
            "op": self.op,
            "args": self.args,
        }
        if self.user_ctx is not None:
            result["user_ctx"] = self.user_ctx
        if self.trace_id is not None:
            result["trace_id"] = self.trace_id
        if self.span_id is not None:
            result["span_id"] = self.span_id
        return result


@dataclass
class MCPResponse:
    """MCP tool invocation response."""

    decision: Decision
    allow: bool = False
    result: Optional[Dict[str, Any]] = None
    reason: Optional[str] = None
    rules_hit: List[str] = field(default_factory=list)
    model_scores: Dict[str, float] = field(default_factory=dict)
    latency_ms: Optional[int] = None
    trace_id: Optional[str] = None
    span_id: Optional[str] = None
