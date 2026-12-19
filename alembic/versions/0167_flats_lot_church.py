"""flats.lot_church: church land, a tag beside the lot (FOLLOWUPS 293)

Steph 2026-12-18: big built lots go on hold from the scans, church land
never does (churches divest land), and she filters on it. A TAG, never a
colour: churches are not institutional land (2026-10-06). Filled by
``scripts/flats_lot_church.py load`` from ``flats.ingest.church``'s reading.

Revision ID: 0167
Revises: 0166
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0167"
down_revision = "0166"
branch_labels = None
depends_on = None

SCHEMA = "flats"


def upgrade() -> None:
    op.create_table(
        "lot_church",
        sa.Column("lot_id", sa.BigInteger(), sa.ForeignKey(f"{SCHEMA}.lots.id", ondelete="CASCADE"), primary_key=True),
        sa.Column(
            "snapshot_id", sa.BigInteger(), sa.ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("how", sa.String(10), nullable=False),
        sa.Column("share", sa.Numeric(6, 4), nullable=True),
        sa.Column("source", sa.String(80), nullable=True),
        sa.Column("name", sa.String(255), nullable=True),
        sa.Column("religion", sa.String(60), nullable=True),
        schema=SCHEMA,
    )
    op.create_index("ix_flats_lot_church_snapshot", "lot_church", ["snapshot_id"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_index("ix_flats_lot_church_snapshot", table_name="lot_church", schema=SCHEMA)
    op.drop_table("lot_church", schema=SCHEMA)
