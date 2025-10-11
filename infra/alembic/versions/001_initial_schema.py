"""Initial database schema

Revision ID: 001
Revises: 
Create Date: 2025-01-11 00:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create initial decisions table with indexes."""
    # Create decisions table
    op.create_table(
        "decisions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ts", sa.DateTime(), nullable=False),
        sa.Column("agent_id", sa.String(), nullable=True),
        sa.Column("tool", sa.String(), nullable=True),
        sa.Column("op", sa.String(), nullable=True),
        sa.Column("allow", sa.Boolean(), nullable=False),
        sa.Column("rules_hit", sa.JSON(), nullable=True),
        sa.Column("scores", sa.JSON(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("trace_id", sa.String(), nullable=True),
        sa.Column("span_id", sa.String(), nullable=True),
        sa.Column("policy_sha", sa.String(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    
    # Create indexes for efficient querying
    op.create_index("ix_decisions_id", "decisions", ["id"], unique=False)
    op.create_index("ix_decisions_ts", "decisions", ["ts"], unique=False)
    op.create_index("ix_decisions_agent_id", "decisions", ["agent_id"], unique=False)
    op.create_index("ix_decisions_tool", "decisions", ["tool"], unique=False)
    op.create_index("ix_decisions_allow", "decisions", ["allow"], unique=False)
    op.create_index("ix_decisions_trace_id", "decisions", ["trace_id"], unique=False)
    op.create_index("ix_decisions_policy_sha", "decisions", ["policy_sha"], unique=False)
    
    # Composite indexes for common query patterns
    op.create_index("idx_ts_agent", "decisions", ["ts", "agent_id"], unique=False)
    op.create_index("idx_ts_allow", "decisions", ["ts", "allow"], unique=False)
    op.create_index("idx_trace_span", "decisions", ["trace_id", "span_id"], unique=False)


def downgrade() -> None:
    """Drop decisions table and all indexes."""
    op.drop_index("idx_trace_span", table_name="decisions")
    op.drop_index("idx_ts_allow", table_name="decisions")
    op.drop_index("idx_ts_agent", table_name="decisions")
    op.drop_index("ix_decisions_policy_sha", table_name="decisions")
    op.drop_index("ix_decisions_trace_id", table_name="decisions")
    op.drop_index("ix_decisions_allow", table_name="decisions")
    op.drop_index("ix_decisions_tool", table_name="decisions")
    op.drop_index("ix_decisions_agent_id", table_name="decisions")
    op.drop_index("ix_decisions_ts", table_name="decisions")
    op.drop_index("ix_decisions_id", table_name="decisions")
    op.drop_table("decisions")
