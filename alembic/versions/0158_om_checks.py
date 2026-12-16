"""email ingest: the OM reading's arithmetic ties (FOLLOWUPS 267)

* ``inbound_emails.om_checks`` -- the checks run on the reading (expense lines
  against the total, income less expenses against NOI, the cap rate, the rent
  roll against the unit count and gross rent), whether a second look ran, and
  what the OM did not print. NULL = read before the checks existed.

Email-ingest tables only; no flats.* tables.

Revision ID: 0158
Revises: 0157
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0158"
down_revision = "0157"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("inbound_emails", sa.Column("om_checks", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("inbound_emails", "om_checks")
