"""Add tenant_id to decisions

The model has had this column since multi-tenancy was added, but no migration created it,
so on a migrated database every decision failed to be written.

Revision ID: 002
Revises: 001
Create Date: 2026-12-24 00:00:00

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add the column, giving existing rows the default tenant."""
    op.add_column(
        "decisions",
        sa.Column("tenant_id", sa.String(), nullable=False, server_default="default"),
    )
    op.create_index("ix_decisions_tenant_id", "decisions", ["tenant_id"], unique=False)
    op.create_index("idx_tenant_ts", "decisions", ["tenant_id", "ts"], unique=False)
    op.create_index("idx_tenant_agent", "decisions", ["tenant_id", "agent_id"], unique=False)


def downgrade() -> None:
    """Remove the column and its indexes."""
    op.drop_index("idx_tenant_agent", table_name="decisions")
    op.drop_index("idx_tenant_ts", table_name="decisions")
    op.drop_index("ix_decisions_tenant_id", table_name="decisions")
    op.drop_column("decisions", "tenant_id")
