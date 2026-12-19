"""the replacement reserve as an account with a balance (FOLLOWUPS 290)

``operational_inputs.replacement_reserve_plan`` -- a property's plan for
its replacement reserve: an opening deposit at closing and planned capital
items by year (``app/engines/reserve_account.py``). NULL = the reserve is
treated as spent, as before.

``operational_outputs.replacement_reserve_account`` -- the account by
year that the cash flow engine writes when a plan has capital items.
NULL otherwise.

Both nullable; no existing row changes. Deal tables only; no flats.* tables.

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


def upgrade() -> None:
    op.add_column("operational_inputs", sa.Column("replacement_reserve_plan", sa.JSON(), nullable=True))
    op.add_column("operational_outputs", sa.Column("replacement_reserve_account", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("operational_outputs", "replacement_reserve_account")
    op.drop_column("operational_inputs", "replacement_reserve_plan")
