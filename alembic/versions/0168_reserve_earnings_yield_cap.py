"""reserve earnings limited to the bond yield (FOLLOWUPS 250 leftover 3)

``operational_inputs.operation_reserve_earnings_yield_capped`` -- when true,
the rate the Operating Reserve earns ("Reserve Interest Earnings") is at most
the bonds' arbitrage yield (source.loan_cost, app/engines/loan_cost.py): the
federal limit on what tax-exempt bond money held in a reserve may earn.
Default false = today's behaviour; no existing row changes.

Deal tables only; no flats.* tables.

Revision ID: 0168
Revises: 0167
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0168"
down_revision = "0167"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "operational_inputs",
        sa.Column(
            "operation_reserve_earnings_yield_capped", sa.Boolean(),
            nullable=False, server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    op.drop_column("operational_inputs", "operation_reserve_earnings_yield_capped")
