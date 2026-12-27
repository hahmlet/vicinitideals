"""flats.lot_vacant: is a vacant lot really vacant, and do nearby sales back its price?

FOLLOWUPS 550. Labels beside the lot, never a colour (ruling
2026-12-27-vacant-means-no-economic-value). Filled by
``scripts/flats_vacant_lots.py load``. An empty table reads as "vacant, not
confirmed" on every vacant lot.

0171 is the factory viewer's (branch factory viewer); whichever merges second
re-points its ``down_revision``.

Revision ID: 0172
Revises: 0170
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0172"
down_revision = "0170"
branch_labels = None
depends_on = None

SCHEMA = "flats"
INDEX = "ix_flats_lot_vacant_snapshot_status"


def upgrade() -> None:
    op.create_table(
        "lot_vacant",
        sa.Column("lot_id", sa.BigInteger(), sa.ForeignKey(f"{SCHEMA}.lots.id", ondelete="CASCADE"), primary_key=True),
        sa.Column(
            "snapshot_id", sa.BigInteger(), sa.ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("reason", sa.String(40), nullable=False),
        sa.Column("parking", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("next_door", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("near_amount", sa.Numeric(16, 2), nullable=True),
        sa.Column("near_low", sa.Numeric(16, 2), nullable=True),
        sa.Column("near_high", sa.Numeric(16, 2), nullable=True),
        sa.Column("near_count", sa.Integer(), nullable=True),
        sa.Column("near_miles", sa.Numeric(6, 2), nullable=True),
        sa.Column("near_as_of", sa.String(7), nullable=True),
        sa.Column("agrees", sa.Boolean(), nullable=True),
        sa.Column("source", sa.String(160), nullable=True),
        sa.Column("checked_on", sa.Date(), nullable=True),
        schema=SCHEMA,
    )
    op.create_index(INDEX, "lot_vacant", ["snapshot_id", "status"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_index(INDEX, table_name="lot_vacant", schema=SCHEMA)
    op.drop_table("lot_vacant", schema=SCHEMA)
