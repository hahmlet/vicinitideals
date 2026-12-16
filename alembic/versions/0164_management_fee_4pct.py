"""Rockwood CDC's standard property management fee: 4% (was the 5% baseline)

Revision ID: 0164
Revises: 0163
Create Date: 2026-12-16

Steph, 2026-12-16 (FOLLOWUPS 280). Only the organization setting: it is read
when a new deal is made, so no existing deal changes.
"""

from __future__ import annotations

from alembic import op

revision = "0164"
down_revision = "0163"
branch_labels = None
depends_on = None

_ORG = "name = 'Rockwood CDC'"


def upgrade() -> None:
    op.execute(f"""
        INSERT INTO org_settings (id, org_id, field_key, value)
        SELECT gen_random_uuid(), id, 'management_fee_pct', '4.0' FROM organizations WHERE {_ORG}
        ON CONFLICT (org_id, field_key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()
    """)


def downgrade() -> None:
    op.execute(f"""
        DELETE FROM org_settings WHERE field_key = 'management_fee_pct'
        AND org_id IN (SELECT id FROM organizations WHERE {_ORG})
    """)
