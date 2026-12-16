"""email ingest: an OM already sent is not read again (FOLLOWUPS 275)

``inbound_emails.duplicate_of_id`` -- the earlier job that holds the same
files. Such a job has status ``duplicate``: nothing was read, and the OM inbox
links it to the earlier one.

The file hashes it is matched on live in ``attachments_meta[].sha256`` (no
column); rows from before this have none and are filled by
``scripts/om_backfill_file_hashes.py``.

Email-ingest tables only; no flats.* tables.

Revision ID: 0162
Revises: 0161
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0162"
down_revision = "0161"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "inbound_emails",
        sa.Column(
            "duplicate_of_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("inbound_emails.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("inbound_emails", "duplicate_of_id")
