"""Affordable units for a property tax exemption (FOLLOWUPS 273)

Per-project inputs on ``operational_inputs`` (all default to today's
behaviour -- the toggle is off, so no deal moves):

* ``npl_enabled`` -- apply the best mix to the cash flow (rents capped,
  exempt share of property tax off, RAMP water/sewer credit).
* ``npl_rule_set`` -- which program's rules (``portland_nplte``).
* ``npl_tenant_utilities`` -- utility-allowance end uses tenants pay (JSON
  list of keys); NULL = not set (owner pays all, no allowance).
* ``npl_ua_override`` -- building-specific allowance {beds: $/month}.
* ``npl_required_fees_monthly`` -- required fees per unit (RUBS, tech fee),
  counted inside the rent limit.
* ``npl_water_annual`` / ``npl_sewer_annual`` -- the property's water and
  sewer + stormwater cost a year, for the RAMP credit.

``operational_outputs.affordable_analysis`` -- the engine's per-unit-type
answer (JSON), written on every compute.

Financial-model only; no flats.* tables. Re-point ``down_revision`` at merge
if another branch adds a migration first.

Revision ID: 0161
Revises: 0160
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0161"
down_revision = "0160"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("operational_inputs", sa.Column(
        "npl_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("operational_inputs", sa.Column(
        "npl_rule_set", sa.String(60), nullable=False, server_default="portland_nplte"))
    op.add_column("operational_inputs", sa.Column("npl_tenant_utilities", sa.JSON(), nullable=True))
    op.add_column("operational_inputs", sa.Column("npl_ua_override", sa.JSON(), nullable=True))
    op.add_column("operational_inputs", sa.Column(
        "npl_required_fees_monthly", sa.Numeric(18, 6), nullable=True))
    op.add_column("operational_inputs", sa.Column("npl_water_annual", sa.Numeric(18, 6), nullable=True))
    op.add_column("operational_inputs", sa.Column("npl_sewer_annual", sa.Numeric(18, 6), nullable=True))
    op.add_column("operational_outputs", sa.Column("affordable_analysis", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("operational_outputs", "affordable_analysis")
    for col in ("npl_sewer_annual", "npl_water_annual", "npl_required_fees_monthly",
                "npl_ua_override", "npl_tenant_utilities", "npl_rule_set", "npl_enabled"):
        op.drop_column("operational_inputs", col)
