"""operational_inputs: Operating Reserve sizing rule + earnings (FOLLOWUPS 250 B)

Generic reserve settings on the existing Operating Reserve, so a bond's debt
service reserve fund (one year's maximum debt service, or the federal
lesser-of test) and any reserve that earns interest can be modelled without a
new reserve type:

* ``operation_reserve_sizing`` -- "months" (default, today's behaviour: months
  of debt service), "max_annual_ds" (the largest year's debt service),
  "tax_exempt_lesser_of" (least of 10% of the loan, the largest year's debt
  service, 125% of the average year's), or "fixed" (a typed amount).
* ``operation_reserve_fixed_amount`` -- the amount for "fixed".
* ``operation_reserve_earnings_rate_pct`` -- annual % the reserve balance earns;
  paid into the deal's cash flow monthly. NULL = no earnings (today).

Financial-model only; no flats.* tables. Another branch may add a migration
before this merges; re-point ``down_revision`` at merge if it does.

Revision ID: 0155
Revises: 0154
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0155"
down_revision = "0154"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "operational_inputs",
        sa.Column("operation_reserve_sizing", sa.String(30), nullable=False,
                  server_default="months"),
    )
    op.add_column(
        "operational_inputs",
        sa.Column("operation_reserve_fixed_amount", sa.Numeric(18, 6), nullable=True),
    )
    op.add_column(
        "operational_inputs",
        sa.Column("operation_reserve_earnings_rate_pct", sa.Numeric(18, 6), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("operational_inputs", "operation_reserve_earnings_rate_pct")
    op.drop_column("operational_inputs", "operation_reserve_fixed_amount")
    op.drop_column("operational_inputs", "operation_reserve_sizing")
