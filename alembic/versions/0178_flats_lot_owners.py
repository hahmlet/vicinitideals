"""flats.lot_owners: the type of owner a lot has (FOLLOWUPS 620)

Steph 2026-12-31: a filter on the Lots page that leaves out churches, nonprofits
and public owners. A type only, never a name, and never a colour. One empty
table, filled by ``scripts/flats_owner_types.py load`` from
``flats/config/owner_types.csv``; until it is, the filter leaves nothing out and
the page says so.

Revision ID: 0178
Revises: 0177
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0178"
down_revision = "0177"
branch_labels = None
depends_on = None

SCHEMA = "flats"


def upgrade() -> None:
    op.create_table(
        "lot_owners",
        sa.Column("lot_id", sa.BigInteger(), sa.ForeignKey(f"{SCHEMA}.lots.id", ondelete="CASCADE"), primary_key=True),
        sa.Column(
            "snapshot_id", sa.BigInteger(), sa.ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("kind", sa.String(20), nullable=False),
        schema=SCHEMA,
    )
    op.create_index("ix_flats_lot_owners_snapshot", "lot_owners", ["snapshot_id"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_index("ix_flats_lot_owners_snapshot", table_name="lot_owners", schema=SCHEMA)
    op.drop_table("lot_owners", schema=SCHEMA)
