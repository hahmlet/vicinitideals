"""operational outputs: where each year's cash goes (FOLLOWUPS 285)

``operational_outputs.yearly_cash`` -- the table the waterfall engine
writes: each projection year's cash from NOI down to who was paid
(``app/engines/yearly_cash.py``). Nullable; existing rows stay NULL until
the deal is next calculated.

Deal tables only; no flats.* tables.

Revision ID: 0166
Revises: 0165
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0166"
down_revision = "0165"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("operational_outputs", sa.Column("yearly_cash", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("operational_outputs", "yearly_cash")
