"""What a lot sold for lately, beside its price inputs (FOLLOWUPS 620)

Revision ID: 0175
Revises: 0174

Three empty columns on ``flats.lot_prices``. The loader fills them for each new
bundle's lots; ``scripts/flats_backfill_lot_prices.py`` fills a copy already live.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0175"
down_revision = "0174"
branch_labels = None
depends_on = None

SCHEMA = "flats"


def upgrade() -> None:
    op.add_column("lot_prices", sa.Column("recent_sale", sa.Numeric(16, 2), nullable=True), schema=SCHEMA)
    op.add_column("lot_prices", sa.Column("recent_sale_month", sa.String(7), nullable=True), schema=SCHEMA)
    op.add_column("lot_prices", sa.Column("recent_sale_lots", sa.Integer(), nullable=True), schema=SCHEMA)


def downgrade() -> None:
    op.drop_column("lot_prices", "recent_sale_lots", schema=SCHEMA)
    op.drop_column("lot_prices", "recent_sale_month", schema=SCHEMA)
    op.drop_column("lot_prices", "recent_sale", schema=SCHEMA)
