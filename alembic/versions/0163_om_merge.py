"""email ingest: merge a newer OM into an earlier row or a deal (FOLLOWUPS 275)

``inbound_emails.merge_info`` -- what was merged and how to undo it:
``{"rows": [{"id", "sent", "what", "filled", "added"}], "deal": {"opportunity_id",
"scenario_id", "at", "taken"}}``. A row folded under a newer one has status
``merged`` and ``duplicate_of_id`` set to it.

Email-ingest tables only; no flats.* tables.

Revision ID: 0163
Revises: 0162
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0163"
down_revision = "0162"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("inbound_emails", sa.Column("merge_info", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("inbound_emails", "merge_info")
