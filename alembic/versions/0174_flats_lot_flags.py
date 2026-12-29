"""flats.lot_flags: per run, the lots that carry a flag the Lots page filters by.

FOLLOWUPS 594. ``runs.lot_flag_codes`` names the codes a run's rows were filled
for; NULL, as on every run here, keeps the page reading the results' JSON.
Nothing is filled by the migration: ``scripts/flats_backfill_lot_flags.py``
fills the kept runs after the deploy. Taking it back loses nothing that the
results do not still hold.

Revision ID: 0174
Revises: 0173
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0174"
down_revision = "0173"
branch_labels = None
depends_on = None

SCHEMA = "flats"


def upgrade() -> None:
    op.create_table(
        "lot_flags",
        sa.Column("run_id", sa.BigInteger(), sa.ForeignKey(f"{SCHEMA}.runs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("code", sa.String(60), primary_key=True),
        sa.Column("reason", sa.String(80), primary_key=True),
        sa.Column("lot_id", sa.BigInteger(), sa.ForeignKey(f"{SCHEMA}.lots.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("design_key", sa.String(80), primary_key=True),
        schema=SCHEMA,
    )
    op.add_column("runs", sa.Column("lot_flag_codes", postgresql.ARRAY(sa.Text()), nullable=True), schema=SCHEMA)


def downgrade() -> None:
    op.drop_column("runs", "lot_flag_codes", schema=SCHEMA)
    op.drop_table("lot_flags", schema=SCHEMA)
