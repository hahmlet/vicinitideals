"""operational outputs: what the sponsor's side receives (FOLLOWUPS 285)

``operational_outputs.sponsor_earnings`` -- the table the waterfall engine
writes: cash to the sponsor's side at closing and in each year, by source,
and what it put in (``app/engines/sponsor_earnings.py``). Nullable; existing
rows stay NULL until the deal is next calculated.

Deal tables only; no flats.* tables.

Revision ID: 0165
Revises: 0164
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0165"
down_revision = "0164"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("operational_outputs", sa.Column("sponsor_earnings", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("operational_outputs", "sponsor_earnings")
