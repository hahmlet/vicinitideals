"""email ingest: every set of numbers the OM prints (FOLLOWUPS 268 slice 3)

* ``inbound_emails.om_models`` -- the sets of numbers the reading found (the
  current one, a T-12, the broker's pro forma): each one's name as printed,
  kind, key totals and checks, the one Claude recommends with its reason, and
  the one picked when the deal was made. NULL = the OM printed one set, or it
  was read before this existed: the review page shows it as before.

Email-ingest tables only; no flats.* tables.

Revision ID: 0169
Revises: 0167
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0169"
down_revision = "0168"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("inbound_emails", sa.Column("om_models", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("inbound_emails", "om_models")
