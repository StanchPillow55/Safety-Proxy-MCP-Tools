from datetime import datetime

from sqlalchemy import DDL, JSON, Boolean, Column, DateTime, Index, Integer, String, event
from sqlalchemy.ext.declarative import declarative_base

Base = declarative_base()


class Decision(Base):
    """Decision log for MCP tool call evaluation.

    Records every decision made by the safety proxy with full context
    for audit, analysis, and compliance purposes.

    Multi-tenant support: tenant_id provides data partitioning.
    """

    __tablename__ = "decisions"

    id = Column(Integer, primary_key=True, index=True)
    ts = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    tenant_id = Column(
        String, nullable=False, default="default", index=True
    )  # Tenant for data partitioning
    agent_id = Column(String, nullable=True, index=True)
    tool = Column(String, nullable=True, index=True)
    op = Column(String, nullable=True)
    allow = Column(Boolean, nullable=False, index=True)  # True=allow, False=deny
    rules_hit = Column(JSON, nullable=True)  # List of rule names that triggered
    scores = Column(
        JSON, nullable=True
    )  # Model scores: {"llama_guard": 0.1, "shieldgemma": 0.2, "combined": 0.15}
    latency_ms = Column(Integer, nullable=True)  # Decision latency in milliseconds
    trace_id = Column(String, nullable=True, index=True)  # OTEL trace ID for correlation
    span_id = Column(String, nullable=True)  # OTEL span ID
    policy_sha = Column(String, nullable=True, index=True)  # Policy bundle SHA256

    # Composite indexes for common queries including tenant partitioning
    __table_args__ = (
        Index("idx_tenant_ts", "tenant_id", "ts"),  # Tenant-scoped time queries
        Index("idx_tenant_agent", "tenant_id", "agent_id"),  # Tenant-scoped agent queries
        Index("idx_ts_agent", "ts", "agent_id"),  # Legacy index
        Index("idx_ts_allow", "ts", "allow"),  # Legacy index
        Index("idx_trace_span", "trace_id", "span_id"),  # Trace correlation
    )


# Migration 003 adds this view for Grafana. PostgreSQL will not drop the table while it exists.
event.listen(
    Decision.__table__,
    "before_drop",
    DDL("DROP VIEW IF EXISTS decision_logs").execute_if(dialect="postgresql"),
)
