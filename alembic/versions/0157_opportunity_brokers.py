"""deals hold several brokers: opportunity_brokers (FOLLOWUPS 258)

An OM often names two or three listing brokers. ``opportunities.broker_id``
stays the main broker; every broker on a deal (main one included) gets a row
in ``opportunity_brokers`` with its role (listing | co_listing). Existing
main brokers are copied in as ``listing`` rows so the deal page lists them.

Revision ID: 0157
Revises: 0156
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0157"
down_revision = "0156"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "opportunity_brokers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("opportunity_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("opportunities.id", ondelete="CASCADE"), nullable=False),
        sa.Column("broker_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("brokers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(20), nullable=False, server_default="co_listing"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("opportunity_id", "broker_id", name="uq_opportunity_brokers_opp_broker"),
    )
    op.create_index("ix_opportunity_brokers_opportunity_id", "opportunity_brokers", ["opportunity_id"])
    op.create_index("ix_opportunity_brokers_broker_id", "opportunity_brokers", ["broker_id"])
    op.execute(
        "INSERT INTO opportunity_brokers (id, opportunity_id, broker_id, role) "
        "SELECT gen_random_uuid(), id, broker_id, 'listing' FROM opportunities "
        "WHERE broker_id IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_index("ix_opportunity_brokers_broker_id", table_name="opportunity_brokers")
    op.drop_index("ix_opportunity_brokers_opportunity_id", table_name="opportunity_brokers")
    op.drop_table("opportunity_brokers")
