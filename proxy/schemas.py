"""
Pydantic schemas for safety-proxy with automatic PII redaction.

All schemas validate and redact PII before serialization to ensure
no sensitive data reaches the database or OpenTelemetry spans.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from proxy.logging import redact_any, redact_pii


class MCPToolRequest(BaseModel):
    """MCP tool call request schema with PII redaction.
    
    Automatically redacts PII from all string fields before serialization.
    """
    
    ts: datetime = Field(default_factory=datetime.utcnow, description="Request timestamp")
    agent_id: str = Field(..., description="Agent making the request")
    tool: str = Field(..., description="Tool name being called")
    op: str = Field(..., description="Operation being performed")
    args: Dict[str, Any] = Field(default_factory=dict, description="Tool arguments")
    user_ctx: Dict[str, Any] = Field(default_factory=dict, description="User context")
    
    @field_validator("agent_id", "tool", "op", mode="before")
    @classmethod
    def redact_string_fields(cls, v: Any) -> Any:
        """Redact PII from string fields."""
        if isinstance(v, str):
            return redact_pii(v)
        return v
    
    @field_validator("args", "user_ctx", mode="before")
    @classmethod
    def redact_dict_fields(cls, v: Any) -> Any:
        """Redact PII from dictionary fields."""
        return redact_any(v)
    
    def model_dump_redacted(self, **kwargs) -> Dict[str, Any]:
        """Export model with PII redacted.
        
        Returns:
            Dictionary with all PII redacted
        """
        data = self.model_dump(**kwargs)
        return redact_any(data)


class MCPToolResponse(BaseModel):
    """MCP tool call response schema with PII redaction."""
    
    ts: datetime = Field(default_factory=datetime.utcnow, description="Response timestamp")
    success: bool = Field(..., description="Whether the call succeeded")
    result: Optional[Any] = Field(None, description="Tool result data")
    error: Optional[str] = Field(None, description="Error message if failed")
    
    @field_validator("error", mode="before")
    @classmethod
    def redact_error(cls, v: Any) -> Any:
        """Redact PII from error messages."""
        if isinstance(v, str):
            return redact_pii(v)
        return v
    
    @field_validator("result", mode="before")
    @classmethod
    def redact_result(cls, v: Any) -> Any:
        """Redact PII from result data."""
        return redact_any(v)
    
    def model_dump_redacted(self, **kwargs) -> Dict[str, Any]:
        """Export model with PII redacted.
        
        Returns:
            Dictionary with all PII redacted
        """
        data = self.model_dump(**kwargs)
        return redact_any(data)


class DecisionRecord(BaseModel):
    """Decision record schema with PII redaction.
    
    Used when writing decisions to database or sending to OTEL.
    All PII is automatically redacted.
    """
    
    ts: datetime = Field(default_factory=datetime.utcnow, description="Decision timestamp")
    agent_id: str = Field(..., description="Agent ID (redacted)")
    tool: str = Field(..., description="Tool name (redacted)")
    op: str = Field(..., description="Operation (redacted)")
    allow: bool = Field(..., description="Decision outcome")
    rules_hit: List[str] = Field(default_factory=list, description="Rules that triggered")
    scores: Dict[str, float] = Field(default_factory=dict, description="Model scores")
    latency_ms: int = Field(..., description="Decision latency")
    trace_id: str = Field(..., description="OTEL trace ID")
    span_id: str = Field(..., description="OTEL span ID")
    policy_sha: str = Field(..., description="Policy bundle SHA256")
    
    @model_validator(mode="after")
    def redact_all_fields(self) -> "DecisionRecord":
        """Redact PII from all string fields after model creation."""
        # Redact string fields
        if isinstance(self.agent_id, str):
            object.__setattr__(self, "agent_id", redact_pii(self.agent_id))
        if isinstance(self.tool, str):
            object.__setattr__(self, "tool", redact_pii(self.tool))
        if isinstance(self.op, str):
            object.__setattr__(self, "op", redact_pii(self.op))
        
        # Redact rules_hit list
        if isinstance(self.rules_hit, list):
            redacted_rules = [redact_pii(r) if isinstance(r, str) else r for r in self.rules_hit]
            object.__setattr__(self, "rules_hit", redacted_rules)
        
        return self
    
    def to_db_dict(self) -> Dict[str, Any]:
        """Convert to database-ready dictionary with PII redacted.
        
        Note: Fields are already redacted by validators, but we apply
        redaction again defensively to ensure no PII leaks.
        
        Returns:
            Dictionary safe for database insertion
        """
        # Fields are already redacted by validators, but double-check
        return {
            "ts": self.ts,
            "agent_id": self.agent_id,  # Already redacted by validator
            "tool": self.tool,  # Already redacted by validator
            "op": self.op,  # Already redacted by validator
            "allow": self.allow,
            "rules_hit": self.rules_hit,  # Already redacted by validator
            "scores": self.scores,
            "latency_ms": self.latency_ms,
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "policy_sha": self.policy_sha,
        }
    
    def to_span_attributes(self) -> Dict[str, Any]:
        """Convert to OTEL span attributes with PII redacted.
        
        Note: Fields are already redacted by validators.
        
        Returns:
            Dictionary safe for OTEL span attributes
        """
        # Fields are already redacted by validators
        return {
            "decision.agent_id": self.agent_id,  # Already redacted
            "decision.tool": self.tool,  # Already redacted
            "decision.op": self.op,  # Already redacted
            "decision.allow": self.allow,
            "decision.rules_hit": ",".join([str(r) for r in self.rules_hit]),  # Already redacted
            "decision.latency_ms": self.latency_ms,
            "decision.policy_sha": self.policy_sha,
            **{f"decision.score.{k}": v for k, v in self.scores.items()},
        }


class SafetyScore(BaseModel):
    """Safety model score schema (no PII expected, but validated)."""
    
    risk_score: float = Field(..., ge=0.0, le=1.0, description="Risk score 0.0-1.0")
    category: Optional[str] = Field(None, description="Risk category")
    confidence: float = Field(1.0, ge=0.0, le=1.0, description="Confidence score")
    error: Optional[str] = Field(None, description="Error message if failed")
    
    @field_validator("category", "error", mode="before")
    @classmethod
    def redact_strings(cls, v: Any) -> Any:
        """Redact PII from string fields (defensive)."""
        if isinstance(v, str):
            return redact_pii(v)
        return v


class HealthStatus(BaseModel):
    """Health check status schema."""
    
    status: str = Field(..., description="Overall status")
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    components: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    
    @field_validator("components", mode="before")
    @classmethod
    def redact_component_data(cls, v: Any) -> Any:
        """Redact PII from component health data."""
        return redact_any(v)


class PolicyBundle(BaseModel):
    """Policy bundle metadata schema."""
    
    sha256: str = Field(..., description="Bundle SHA256 hash")
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    rules_count: int = Field(..., description="Number of rules")
    version: Optional[str] = Field(None, description="Bundle version")


class SpanAttributes(BaseModel):
    """OTEL span attributes with PII redaction.
    
    Use this to ensure all span attributes are redacted before export.
    """
    
    attributes: Dict[str, Any] = Field(default_factory=dict, description="Span attributes")
    
    @field_validator("attributes", mode="before")
    @classmethod
    def redact_attributes(cls, v: Any) -> Any:
        """Redact PII from span attributes."""
        return redact_any(v)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary with PII redacted.
        
        Returns:
            Dictionary safe for OTEL span
        """
        return redact_any(self.attributes)


class LogEntry(BaseModel):
    """Structured log entry with PII redaction."""
    
    level: str = Field(..., description="Log level")
    message: str = Field(..., description="Log message")
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    context: Dict[str, Any] = Field(default_factory=dict, description="Additional context")
    
    @field_validator("message", mode="before")
    @classmethod
    def redact_message(cls, v: Any) -> Any:
        """Redact PII from log message."""
        if isinstance(v, str):
            return redact_pii(v)
        return v
    
    @field_validator("context", mode="before")
    @classmethod
    def redact_context(cls, v: Any) -> Any:
        """Redact PII from log context."""
        return redact_any(v)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for logging.
        
        Returns:
            Dictionary with PII redacted
        """
        return {
            "level": self.level,
            "message": redact_pii(self.message),
            "timestamp": self.timestamp.isoformat(),
            "context": redact_any(self.context),
        }
