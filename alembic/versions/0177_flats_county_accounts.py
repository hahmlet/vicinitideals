"""Every county account on a lot's ground, and what it does to the price (FOLLOWUPS 636)

Revision ID: 0177
Revises: 0176

One empty table, ``flats.county_accounts``, filled by
``scripts/flats_county_accounts.py``, and eight empty columns on
``flats.lot_prices``, filled by the loader for each new bundle's lots and by
``scripts/flats_backfill_lot_prices.py`` for a copy already live. Until both have
run, every price reads as it did.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0177"
down_revision = "0176"
branch_labels = None
depends_on = None

SCHEMA = "flats"

_PRICE_COLUMNS = (
    ("older_sale", sa.Numeric(16, 2)),
    ("older_sale_month", sa.String(7)),
    ("older_sale_lots", sa.Integer()),
    ("county_now", sa.Numeric(16, 2)),
    ("county_now_as_of", sa.Date()),
    ("county_accounts", sa.Integer()),
    ("unknown_why", sa.String(20)),
    ("price_note", sa.String(20)),
)


def upgrade() -> None:
    op.create_table(
        "county_accounts",
        sa.Column("county", sa.String(20), primary_key=True),
        sa.Column("tlid", sa.String(40), primary_key=True),
        sa.Column("land_value", sa.Numeric(16, 2), nullable=False),
        sa.Column("building_value", sa.Numeric(16, 2), nullable=False),
        sa.Column("accounts", sa.Integer(), nullable=False),
        sa.Column("exempt", sa.Boolean(), nullable=False),
        sa.Column("sale_price", sa.Numeric(16, 2), nullable=True),
        sa.Column("sale_month", sa.String(7), nullable=True),
        sa.Column("sale_deal", sa.String(40), nullable=True),
        sa.Column("as_of", sa.Date(), nullable=False),
        schema=SCHEMA,
    )
    for name, kind in _PRICE_COLUMNS:
        op.add_column("lot_prices", sa.Column(name, kind, nullable=True), schema=SCHEMA)


def downgrade() -> None:
    for name, _ in reversed(_PRICE_COLUMNS):
        op.drop_column("lot_prices", name, schema=SCHEMA)
    op.drop_table("county_accounts", schema=SCHEMA)
