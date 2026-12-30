"""flats.lot_new_homes: homes built, going up or applied for (FOLLOWUPS 635)

The county roll, the building map and the photos lag the city's permits, so a
lot shown as empty and cheap can already hold a finished apartment house. A
NOTE and a filter, never a colour (2026-10-14-existing-buildings-stay-green).
Filled by ``scripts/flats_new_home_permits.py load`` from
``flats.ingest.new_homes``'s reading.

Revision ID: 0176
Revises: 0175
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0176"
down_revision = "0175"
branch_labels = None
depends_on = None

SCHEMA = "flats"


def upgrade() -> None:
    op.create_table(
        "lot_new_homes",
        sa.Column("lot_id", sa.BigInteger(), sa.ForeignKey(f"{SCHEMA}.lots.id", ondelete="CASCADE"), primary_key=True),
        sa.Column(
            "snapshot_id", sa.BigInteger(), sa.ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("stage", sa.String(10), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("homes", sa.Integer(), nullable=True),
        sa.Column("stage_on", sa.Date(), nullable=False),
        sa.Column("parts", JSONB(), nullable=False),
        sa.Column("source", sa.String(160), nullable=True),
        sa.Column("as_of", sa.Date(), nullable=False),
        schema=SCHEMA,
    )
    op.create_index("ix_flats_lot_new_homes_snapshot_stage", "lot_new_homes", ["snapshot_id", "stage"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_index("ix_flats_lot_new_homes_snapshot_stage", table_name="lot_new_homes", schema=SCHEMA)
    op.drop_table("lot_new_homes", schema=SCHEMA)
