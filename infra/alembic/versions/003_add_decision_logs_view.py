"""Add the decision_logs view that the Grafana dashboards and alerts read

They were written against a table of this name that never existed.

Revision ID: 003
Revises: 002
Create Date: 2026-12-24 00:00:00

"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create the view. Grafana reads only PostgreSQL, so other databases do without."""
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("""
        CREATE VIEW decision_logs AS
        SELECT
            id,
            ts AS timestamp,
            tenant_id,
            agent_id,
            tool AS tool_name,
            op AS operation,
            CASE WHEN allow THEN 'allow' ELSE 'deny' END AS decision,
            CASE WHEN json_typeof(rules_hit) = 'array' THEN
                (SELECT string_agg(rule, ',') FROM json_array_elements_text(rules_hit) AS rule)
            END AS rules_hit,
            (scores ->> 'model')::float AS risk_score,
            (scores ->> 'llama_guard')::float AS llama_guard_score,
            (scores ->> 'shieldgemma')::float AS shieldgemma_score,
            latency_ms,
            trace_id,
            policy_sha
        FROM decisions
        """)


def downgrade() -> None:
    """Drop the view."""
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP VIEW decision_logs")
