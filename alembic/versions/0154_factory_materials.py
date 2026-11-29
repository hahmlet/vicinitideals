"""factory schema: a plan's published buying list and Steph's materials documents

DECISIONS O-pages (Factory-Sim, 2026-11-28): the Materials & Suppliers page moves
to the site as a Materials view under each plan. Its own schema, clear of the
financial model and of flats.*: ``factory.material_lists`` (one row per design
key, the list Factory-Sim publishes) and ``factory.material_docs`` (options,
suppliers, settings, per-item edits and added items, one row per document,
keyed by design key with its version so a new plan version starts empty).

pages-2 (folded in while the branch is unreleased): ``factory.cost_inputs``, the
running-cost inputs Factory-Sim publishes for the Factory tab, one row per key
(the Factory-Sim run config they were built for, ``default`` for the one in
force), replaced on each publish and dated. The tab's what-ifs are not saved.

Follows 0153 (flats lot foundation). Another branch may add a migration before
this merges; re-point ``down_revision`` at merge if it does.

Revision ID: 0154
Revises: 0153
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0154"
down_revision = "0153"
branch_labels = None
depends_on = None

SCHEMA = "factory"


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
    op.create_table(
        "material_lists",
        sa.Column("design_key", sa.String(80), primary_key=True),
        sa.Column("items", JSONB(), nullable=False),
        sa.Column("dormant", JSONB(), nullable=False),
        sa.Column("units", sa.Integer(), nullable=False),
        sa.Column("site", JSONB(), nullable=True),
        sa.Column("source", sa.String(240), nullable=False),
        sa.Column(
            "published_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "material_docs",
        sa.Column("design_key", sa.String(80), primary_key=True),
        sa.Column("collection", sa.String(16), primary_key=True),
        sa.Column("doc_id", sa.String(120), primary_key=True),
        sa.Column("data", JSONB(), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "collection IN ('options', 'suppliers', 'settings', 'items', 'custom')",
            name="ck_factory_material_docs_collection",
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "cost_inputs",
        sa.Column("key", sa.String(80), primary_key=True),
        sa.Column("data", JSONB(), nullable=False),
        sa.Column("source", sa.String(240), nullable=False),
        sa.Column(
            "published_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_table("cost_inputs", schema=SCHEMA)
    op.drop_table("material_docs", schema=SCHEMA)
    op.drop_table("material_lists", schema=SCHEMA)
    op.execute(f"DROP SCHEMA IF EXISTS {SCHEMA}")
