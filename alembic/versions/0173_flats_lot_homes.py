"""flats.lot_homes: how many homes are shown to fit on a lot together.

FOLLOWUPS 561. Divides the price per home, never a colour. Filled by
``scripts/flats_second_buildings.py load``. An empty table reads as four homes
on every lot, as before.

0171 is the factory viewer's; whichever merges second re-points its
``down_revision``.

Revision ID: 0173
Revises: 0172
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0173"
down_revision = "0172"
branch_labels = None
depends_on = None

SCHEMA = "flats"
INDEX = "ix_flats_lot_homes_snapshot"


def upgrade() -> None:
    op.create_table(
        "lot_homes",
        sa.Column("lot_id", sa.BigInteger(), sa.ForeignKey(f"{SCHEMA}.lots.id", ondelete="CASCADE"), primary_key=True),
        sa.Column(
            "snapshot_id", sa.BigInteger(), sa.ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("homes", sa.Integer(), nullable=False),
        sa.Column("why", sa.String(40), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("how", sa.String(120), nullable=True),
        sa.Column("plan", postgresql.JSONB(), nullable=True),
        sa.Column("measured", postgresql.JSONB(), nullable=True),
        sa.Column("zone", sa.String(60), nullable=True),
        sa.Column("area_sqft", sa.Numeric(14, 2), nullable=True),
        sa.Column("code_sha", sa.String(40), nullable=True),
        sa.Column("checked_on", sa.Date(), nullable=True),
        schema=SCHEMA,
    )
    op.create_index(INDEX, "lot_homes", ["snapshot_id", "homes"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_index(INDEX, table_name="lot_homes", schema=SCHEMA)
    op.drop_table("lot_homes", schema=SCHEMA)
