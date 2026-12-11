"""email ingest: OM reader sources + preset by forwarding address (FOLLOWUPS 258)

* ``inbound_emails.to_address`` -- the address the email was forwarded to.
* ``inbound_emails.preset`` -- the deal type that address names
  (a ProjectType value), NULL = pick on the review page.
* ``inbound_emails.reader_notes`` -- notes the OM reader left (conflicting
  figures, pages it could not cite).
* ``email_deal_suggestions.printed_value`` / ``source_state`` /
  ``source_task_id`` / ``source_page`` / ``source_quote`` / ``source_boxes``
  -- where each suggested number sits in the OM, so the review page can draw
  the page with a box around it.

Email-ingest tables only; no flats.* tables. Another branch may add a
migration before this merges; re-point ``down_revision`` at merge if it does.

Revision ID: 0156
Revises: 0155
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0156"
down_revision = "0155"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("inbound_emails", sa.Column("to_address", sa.Text(), nullable=True))
    op.add_column("inbound_emails", sa.Column("preset", sa.String(30), nullable=True))
    op.add_column(
        "inbound_emails",
        sa.Column("reader_notes", postgresql.JSONB(), nullable=False,
                  server_default=sa.text("'[]'::jsonb")),
    )
    op.add_column("email_deal_suggestions", sa.Column("printed_value", sa.Text(), nullable=True))
    op.add_column("email_deal_suggestions", sa.Column("source_state", sa.String(20), nullable=True))
    op.add_column("email_deal_suggestions", sa.Column("source_task_id", sa.Text(), nullable=True))
    op.add_column("email_deal_suggestions", sa.Column("source_page", sa.Integer(), nullable=True))
    op.add_column("email_deal_suggestions", sa.Column("source_quote", sa.Text(), nullable=True))
    op.add_column("email_deal_suggestions", sa.Column("source_boxes", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    for col in ("source_boxes", "source_quote", "source_page", "source_task_id",
                "source_state", "printed_value"):
        op.drop_column("email_deal_suggestions", col)
    for col in ("reader_notes", "preset", "to_address"):
        op.drop_column("inbound_emails", col)
