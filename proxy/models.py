from sqlalchemy import Column, Integer, String, JSON, DateTime, Float, Boolean, Index
from sqlalchemy.ext.declarative import declarative_base
from datetime import datetime

Base = declarative_base()


class Decision(Base):
    """Decision log for MCP tool call evaluation.
    
    Records every decision made by the safety proxy with full context
    for audit, analysis, and compliance purposes.
    """
    __tablename__ = "decisions"
    
    id = Column(Integer, primary_key=True, index=True)
    ts = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    agent_id = Column(String, nullable=True, index=True)
    tool = Column(String, nullable=True, index=True)
    op = Column(String, nullable=True)
    allow = Column(Boolean, nullable=False, index=True)  # True=allow, False=deny
    rules_hit = Column(JSON, nullable=True)  # List of rule names that triggered
    scores = Column(JSON, nullable=True)  # Model scores: {"llama_guard": 0.1, "shieldgemma": 0.2, "combined": 0.15}
    latency_ms = Column(Integer, nullable=True)  # Decision latency in milliseconds
    trace_id = Column(String, nullable=True, index=True)  # OTEL trace ID for correlation
    span_id = Column(String, nullable=True)  # OTEL span ID
    policy_sha = Column(String, nullable=True, index=True)  # Policy bundle SHA256
    
    # Composite indexes for common queries
    __table_args__ = (
        Index('idx_ts_agent', 'ts', 'agent_id'),
        Index('idx_ts_allow', 'ts', 'allow'),
        Index('idx_trace_span', 'trace_id', 'span_id'),
    )
