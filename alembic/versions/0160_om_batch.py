"""email ingest: OM batches, one job per property (FOLLOWUPS 272)

* ``inbound_emails.parent_id`` -- set on a job split out of an email or an
  upload that carried several properties; the parent keeps status ``split``
  and each child is read, checked and reviewed on its own.
* ``inbound_emails.source`` -- ``email`` (forwarded) or ``upload`` (dropped
  onto the OM inbox page).
* ``inbound_emails.notified_at`` -- when the one reply for a split email went
  out, so it is sent once, after every job in it is done.
* ``inbound_emails.message_id`` -- the forwarded email's Message-ID, kept so
  the reply threads under it (the raw MIME is dropped after parsing).

Email-ingest tables only; no flats.* tables.

Revision ID: 0160
Revises: 0159
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0160"
down_revision = "0159"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "inbound_emails",
        sa.Column(
            "parent_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("inbound_emails.id", ondelete="CASCADE"),
            nullable=True,
        ),
    )
    op.create_index("ix_inbound_emails_parent_id", "inbound_emails", ["parent_id"])
    op.add_column(
        "inbound_emails",
        sa.Column("source", sa.String(20), nullable=False, server_default="email"),
    )
    op.add_column(
        "inbound_emails",
        sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("inbound_emails", sa.Column("message_id", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("inbound_emails", "message_id")
    op.drop_column("inbound_emails", "notified_at")
    op.drop_column("inbound_emails", "source")
    op.drop_index("ix_inbound_emails_parent_id", table_name="inbound_emails")
    op.drop_column("inbound_emails", "parent_id")
