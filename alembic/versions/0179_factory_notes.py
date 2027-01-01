"""factory.material_docs takes a ``notes`` collection: feedback on an item of a plan's materials

The Materials view's feedback button keeps each note beside Steph's other documents
for the plan. Only the collection check changes. Going back removes the notes: the
old check does not allow them.

Follows 0178. Another branch may add a migration before this merges; re-point
``down_revision`` at merge if it does.

Revision ID: 0179
Revises: 0178
"""

from __future__ import annotations

from alembic import op

revision = "0179"
down_revision = "0178"
branch_labels = None
depends_on = None

NAME = "ck_factory_material_docs_collection"
OLD = "collection IN ('options', 'suppliers', 'settings', 'items', 'custom')"
NEW = "collection IN ('options', 'suppliers', 'settings', 'items', 'custom', 'notes')"


def upgrade() -> None:
    op.drop_constraint(NAME, "material_docs", schema="factory", type_="check")
    op.create_check_constraint(NAME, "material_docs", NEW, schema="factory")


def downgrade() -> None:
    op.execute("DELETE FROM factory.material_docs WHERE collection = 'notes'")
    op.drop_constraint(NAME, "material_docs", schema="factory", type_="check")
    op.create_check_constraint(NAME, "material_docs", OLD, schema="factory")
