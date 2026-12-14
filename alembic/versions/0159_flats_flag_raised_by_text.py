"""flag history: raised_by holds a sentence, not 80 characters (FOLLOWUPS 80 (e))

``flats.flag_instances.raised_by`` keeps the screen reason a flag stands for.
Reasons are sentences: SIDE-YARD-PARKING-SILENT's runs to 121 characters.
From run 124 (the first run carrying it) the nightly sync's insert failed on
the String(80) limit, rolled back, and the flag history stood still at run
122. Widening to text loses nothing; no row is rewritten.

Revision ID: 0159
Revises: 0158
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0159"
down_revision = "0158"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "flag_instances",
        "raised_by",
        schema="flats",
        type_=sa.Text(),
        existing_type=sa.String(80),
        existing_nullable=False,
    )


def downgrade() -> None:
    # A reason longer than 80 characters is cut, not refused: the column is
    # a note on the history, and the run itself keeps the whole sentence.
    op.execute("UPDATE flats.flag_instances SET raised_by = left(raised_by, 80) WHERE length(raised_by) > 80")
    op.alter_column(
        "flag_instances",
        "raised_by",
        schema="flats",
        type_=sa.String(80),
        existing_type=sa.Text(),
        existing_nullable=False,
    )
