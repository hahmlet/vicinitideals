"""factory.viewer_homes, factory.plan_feedback: the 3D home viewer's data and its notes

The page ``/flats/plans/{design_key}/3d`` shows a plan's home in 3D. Factory-Sim
publishes one file per home size; each is one row, replaced on each publish.
Keyed by the full design key, so a new plan version starts empty.

``plan_feedback`` holds the notes the editor account sends from that page; their
pictures are files, not rows.

Another branch may add a migration before this merges; re-point
``down_revision`` at merge if it does.

Revision ID: 0171
Revises: 0170
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0171"
down_revision = "0170"
branch_labels = None
depends_on = None

SCHEMA = "factory"


def upgrade() -> None:
    op.create_table(
        "viewer_homes",
        sa.Column("design_key", sa.String(80), primary_key=True),
        sa.Column("size", sa.String(24), primary_key=True),
        sa.Column("sizes", JSONB(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("source", sa.String(60), nullable=False),
        sa.Column(
            "published_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "plan_feedback",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("design_key", sa.String(80), nullable=False),
        sa.Column("note_id", sa.String(32), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("settings", JSONB(), nullable=False),
        sa.Column("pictures", JSONB(), nullable=False),
        sa.Column("account_id", UUID(as_uuid=True), nullable=False),
        sa.Column("account", sa.String(320), nullable=False),
        sa.Column(
            "received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("account_id", "note_id", name="uq_factory_plan_feedback_note"),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_table("plan_feedback", schema=SCHEMA)
    op.drop_table("viewer_homes", schema=SCHEMA)
