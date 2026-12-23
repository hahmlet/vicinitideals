"""Deal, Scenario (financial scenario), OperationalInputs, IncomeStream, UseLine, OperatingExpenseLine.

Entity hierarchy:
  Deal          — top-level investment thesis; groups Opportunities + Scenarios
  Scenario      — one financial plan for the deal (was Scenario / the old deals table)
  Project       — post-acquisition dev effort within a Scenario (one per opportunity)

The old `Deal` ORM class is now `Scenario`.  The old `Deal` ORM class is now `Scenario`.
is kept so existing code continues to import without immediate churn.
"""

import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class ProjectType(str, enum.Enum):
    """Scenario type — determines the default milestone sequence and CapEx template."""
    acquisition = "acquisition"
    value_add = "value_add"
    conversion = "conversion"
    new_construction = "new_construction"


class UseLinePhase(str, enum.Enum):
    acquisition = "acquisition"
    pre_construction = "pre_construction"
    construction = "construction"
    renovation = "renovation"
    conversion = "conversion"
    operation = "operation"
    exit = "exit"
    other = "other"


class UseLineTiming(str, enum.Enum):
    first_day = "first_day"              # legacy alias for lump_sum
    spread = "spread"                    # legacy alias for spread_across_range
    lump_sum = "lump_sum"                # fire once at active_from milestone date
    spread_across_range = "spread_across_range"  # amortize across milestone window


class IncomeStreamType(str, enum.Enum):
    residential_rent = "residential_rent"
    commercial_rent = "commercial_rent"
    parking = "parking"
    laundry = "laundry"
    utility_water = "utility_water"
    utility_electric = "utility_electric"
    utility_gas = "utility_gas"
    utility_internet = "utility_internet"
    storage = "storage"
    pet_fee = "pet_fee"
    deposit_forfeit = "deposit_forfeit"
    other = "other"


class DealStatus(str, enum.Enum):
    active = "active"
    archived = "archived"


# ---------------------------------------------------------------------------
# Deal — top-level investment thesis
# ---------------------------------------------------------------------------

class Deal(Base):
    """Top-level deal entity.

    A Deal groups one or more Opportunities (the physical assets being considered)
    with one or more Scenarios (financial plans for how to pursue the deal).
    """

    __tablename__ = "deals"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[DealStatus] = mapped_column(
        String(30), nullable=False, default=DealStatus.active
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Relationships
    organization: Mapped["Organization"] = relationship(  # type: ignore[name-defined]
        "Organization", back_populates="deals"
    )
    created_by: Mapped["User | None"] = relationship(  # type: ignore[name-defined]
        "User", foreign_keys=[created_by_user_id]
    )
    scenarios: Mapped[list["Scenario"]] = relationship(
        "Scenario", back_populates="deal", cascade="all, delete-orphan"
    )


# DealOpportunity (deal_opportunities) removed in migration 0067.
# Stub retained for any lingering runtime references — raises AttributeError on use.
class DealOpportunity:  # type: ignore[no-redef]
    """Removed. Deal→Scenario→Project→Opportunity is now the lineage path."""
    __tablename__ = "deal_opportunities"  # kept so imports don't error at module load


# ---------------------------------------------------------------------------
# Scenario — one financial plan for a Deal (was Scenario / deals table)
# ---------------------------------------------------------------------------

class Scenario(Base):
    """A financial scenario for a Deal — one specific plan for how to pursue it.

    Was previously called Scenario (and stored in the `deals` table).
    Multiple Scenarios can exist per Deal; each represents a different end state
    or financing approach.  The Scenario alias is kept for backward compat.
    """

    __tablename__ = "scenarios"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    deal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("deals.id", ondelete="CASCADE"), nullable=False
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Kept for backward compat / single-project scenarios — canonical location is Project.deal_type
    project_type: Mapped[ProjectType] = mapped_column(String(60), nullable=False)
    # "revenue_opex" (default) | "noi" — controls which income path the cashflow engine uses
    income_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="revenue_opex")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Relationships
    deal: Mapped["Deal"] = relationship("Deal", back_populates="scenarios")
    projects: Mapped[list["Project"]] = relationship(  # type: ignore[name-defined]
        "Project", back_populates="scenario", passive_deletes=True
    )
    capital_modules: Mapped[list["CapitalModule"]] = relationship(  # type: ignore[name-defined]
        "CapitalModule", back_populates="scenario"
    )
    waterfall_tiers: Mapped[list["WaterfallTier"]] = relationship(  # type: ignore[name-defined]
        "WaterfallTier", back_populates="scenario"
    )
    waterfall_results: Mapped[list["WaterfallResult"]] = relationship(  # type: ignore[name-defined]
        "WaterfallResult", back_populates="scenario"
    )
    cash_flows: Mapped[list["CashFlow"]] = relationship(  # type: ignore[name-defined]
        "CashFlow", back_populates="scenario"
    )
    cash_flow_line_items: Mapped[list["CashFlowLineItem"]] = relationship(  # type: ignore[name-defined]
        "CashFlowLineItem", back_populates="scenario"
    )
    workflow_run_manifests: Mapped[list["WorkflowRunManifest"]] = relationship(  # type: ignore[name-defined]
        "WorkflowRunManifest", back_populates="scenario"
    )
    sensitivities: Mapped[list["Sensitivity"]] = relationship(  # type: ignore[name-defined]
        "Sensitivity", back_populates="scenario"
    )
    portfolio_scenarios: Mapped[list["PortfolioProject"]] = relationship(  # type: ignore[name-defined]
        "PortfolioProject", back_populates="scenario"
    )
    operational_outputs: Mapped["OperationalOutputs | None"] = relationship(  # type: ignore[name-defined]
        "OperationalOutputs", back_populates="scenario", uselist=False
    )
    draw_sources: Mapped[list["DrawSource"]] = relationship(  # type: ignore[name-defined]
        "DrawSource", back_populates="scenario", cascade="all, delete-orphan",
        order_by="DrawSource.sort_order",
    )
    snapshots: Mapped[list["ScenarioSnapshot"]] = relationship(
        "ScenarioSnapshot", back_populates="scenario", passive_deletes=True,
        order_by="ScenarioSnapshot.version",
    )
    # Reserve floors for draw schedule validation
    min_reserve_construction: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    min_reserve_operational: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)

    # Market rate context — risk-free rate at time of underwriting (10Y Treasury).
    # Scenario-level: same value across all projects and all Base/Down/Up scenarios.
    # NULL → falls back to settings.default_risk_free_rate_pct (4.25%).
    risk_free_rate_pct: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)

    # Investor's required rate of return / hurdle rate — used by the investor
    # export for DCF NPV and Weighted Equity Multiple.  NULL → defaults to 8.0%.
    discount_rate_pct: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)

    # Deal Health RAG thresholds — per-scenario overrides for the investor export.
    # Keys: occ_green, oer_green, dscr_green, margin_green (all floats).
    # NULL → exporter falls back to HEALTH_THRESHOLD_DEFAULTS keyed by deal_type.
    health_thresholds: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # Source Vehicle selected at deal creation — drives auto-generated CapitalModule settings.
    # No FK: vehicle may live in org_source_vehicles or user_source_vehicles.
    source_vehicle_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)




# ---------------------------------------------------------------------------
# ScenarioSnapshot — audit snapshot captured on every Compute run
# ---------------------------------------------------------------------------

class ScenarioSnapshot(Base):
    """Immutable snapshot of scenario inputs + output metrics captured on each Compute run.

    inputs_json  — full serialized input state (~20–30 KB compact JSON).
    outputs_json — key metric dict: dscr, irr, tpc, noi, equity_required, cap_rate.
    version      — mirrors Scenario.version at the moment this snapshot was created.
    triggered_by — 'compute' (automatic) or 'manual' (reserved for future use).
    label        — optional user-facing checkpoint name (reserved for future use).
    """

    __tablename__ = "scenario_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    scenario_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("scenarios.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    triggered_by: Mapped[str] = mapped_column(
        String(20), nullable=False, default="compute"
    )
    label: Mapped[str | None] = mapped_column(Text, nullable=True)
    inputs_json: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
    )
    outputs_json: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
    )

    # Relationship back to the owning Scenario
    scenario: Mapped["Scenario"] = relationship(
        "Scenario", back_populates="snapshots"
    )


# ---------------------------------------------------------------------------
# OperationalInputs — scalar inputs for the cash flow engine (Project-level)
# ---------------------------------------------------------------------------

class OperationalInputs(Base):
    """Scalar inputs for the cash flow engine — belongs to Project, not Scenario."""

    __tablename__ = "operational_inputs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id"),
        unique=True,
        nullable=False,
    )

    # Unit / area
    unit_count_existing: Mapped[int | None] = mapped_column(Integer, nullable=True)
    unit_count_new: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unit_count_after_conversion: Mapped[int | None] = mapped_column(Integer, nullable=True)
    building_sqft: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    lot_sqft: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)

    # Acquisition (deprecated: use UseLine rows instead — kept for engine compatibility)
    purchase_price: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    closing_costs_pct: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)

    # Hold phase
    hold_phase_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    hold_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    hold_vacancy_rate_pct: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)

    # Entitlement
    entitlement_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    entitlement_cost: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    carrying_cost_pct_annual: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)

    # Construction (deprecated cost fields: use UseLine rows instead — kept for engine compat)
    hard_cost_per_unit: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    soft_cost_pct_of_hard: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    contingency_pct: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    construction_months: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Renovation (deprecated cost field: use UseLine rows instead — kept for engine compat)
    renovation_cost_total: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    renovation_months: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Conversion (deprecated cost fields: use UseLine rows instead — kept for engine compat)
    conversion_cost_per_unit: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    change_of_use_permit_cost: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    income_reduction_pct_during_reno: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)

    # Lease-up
    lease_up_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    initial_occupancy_pct: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    # "linear" (default) or "s_curve" — controls occupancy ramp shape during lease-up
    lease_up_curve: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # S-curve steepness: 1 = flat/linear, 10 = steep S-curve (default 5)
    lease_up_curve_steepness: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)

    # Stabilized operations (deprecated OpEx scalars: use OperatingExpenseLine rows instead)
    opex_per_unit_annual: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    expense_growth_rate_pct_annual: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=3, server_default="3")
    mgmt_fee_pct: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    property_tax_annual: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    insurance_annual: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    capex_reserve_per_unit_annual: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    # The replacement reserve as an account (FOLLOWUPS 290;
    # app/engines/reserve_account.py): {"opening_deposit": $, "items":
    # [{"label", "year", "amount"}]}. None = treated as spent, never tracked.
    replacement_reserve_plan: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    going_in_cap_rate_pct: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)

    # Exit (deprecated scalar: use UseLine with phase=exit instead)
    exit_cap_rate_pct: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=5, server_default="5")
    selling_costs_pct: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    # Manual sale-price override. When set (> 0), the exit/disposition value uses
    # this figure instead of stabilized NOI / exit_cap_rate_pct. Needed for
    # projects whose stabilized NOI is negative (lease-up drag), where the
    # cap-rate formula yields a meaningless or negative sale price. NULL/0 → fall
    # back to cap-rate valuation.
    sale_price_override: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)

    # Milestone tracking
    milestone_dates: Mapped[dict[str, str] | None] = mapped_column(JSON, nullable=True)

    # ── Deal Setup Wizard ────────────────────────────────────────────────────
    # Set by the deal setup wizard before any module work begins.
    deal_setup_complete: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Legacy single-select: "perm_only" | "construction_to_perm" | "construction_and_perm"
    # Superseded by debt_types for new deals; kept for backward compat.
    debt_structure: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # Multi-debt selection: list of funder_type strings in stack order.
    # e.g. ["pre_development_loan", "acquisition_loan", "construction_loan", "permanent_debt"]
    debt_types: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # Per-debt milestone assignments and retirement chain.
    # {funder_type: {"active_from": str, "active_to": str, "retired_by": str|null}}
    debt_milestone_config: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # "gap_fill" | "dscr_capped" | "dual_constraint"
    debt_sizing_mode: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # % of TPC to maintain as minimum balance during construction (only when construction debt)
    construction_floor_pct: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    # months of projected debt service to maintain at stabilization start
    operation_reserve_months: Mapped[int] = mapped_column(Integer, nullable=False, default=6)
    # How the Operating Reserve is sized (FOLLOWUPS 250 B; alembic 0155):
    # "months" (default) = operation_reserve_months × monthly basis;
    # "max_annual_ds" = the largest year's debt service (bond DSRF);
    # "tax_exempt_lesser_of" = least of 10% of the loan, the largest year's DS,
    #   125% of the average year's DS (federal DSRF limit);
    # "fixed" = operation_reserve_fixed_amount.
    operation_reserve_sizing: Mapped[str] = mapped_column(
        String(30), nullable=False, default="months", server_default="months"
    )
    operation_reserve_fixed_amount: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    # Annual % the reserve balance earns, paid into cash flow monthly. NULL = none.
    operation_reserve_earnings_rate_pct: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    # Earnings rate limited to the bonds' arbitrage yield (FOLLOWUPS 250
    # leftover 3; alembic 0168). False = the rate as entered.
    operation_reserve_earnings_yield_capped: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # Per-debt terms — used as wizard staging (engine reads CapitalModule directly).
    # Shape: {funder_type: {rate_pct, amort_years, loan_type, hold_term_years, dscr_min, ltv_pct, ...}}
    debt_terms: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # Asset management fee as % of (NOI - debt service), deducted pre-waterfall
    asset_mgmt_fee_pct: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)

    # ── NOI mode inputs (only used when Scenario.income_mode == 'noi') ──────
    # Annual stabilized NOI entered/pre-filled from listing; NULL = not yet set
    noi_stabilized_input: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    # True when noi_stabilized_input was silently seeded by the KNN comp engine
    # at builder load (income_mode="noi", no listing NOI). Cleared when the
    # user submits the NOI form. Drives the "auto-filled — confirm or override"
    # banner so the value isn't accepted blindly.
    noi_auto_seeded: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    # Annual escalation rate applied month-by-month to the NOI input
    noi_escalation_rate_pct: Mapped[object] = mapped_column(
        Numeric(18, 6), nullable=False, default=Decimal("3")
    )

    # Affordable housing — enables AMI rent tier columns in the Property module
    affordable_housing_project: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )

    # Affordable units for a property tax exemption (FOLLOWUPS 273,
    # app/engines/affordable.py). Off = the engine only reports its answer.
    npl_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    npl_rule_set: Mapped[str] = mapped_column(
        String(60), nullable=False, default="portland_nplte", server_default="portland_nplte"
    )
    # Utility-allowance end uses tenants pay (keys of the rule set's
    # schedule); None = not set (owner pays all utilities).
    npl_tenant_utilities: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # Building-specific utility allowance {beds: $/month}; replaces the schedule.
    npl_ua_override: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    npl_required_fees_monthly: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    npl_water_annual: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    npl_sewer_annual: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Relationships
    project: Mapped["Project"] = relationship(  # type: ignore[name-defined]
        "Project", back_populates="operational_inputs"
    )


# Synonym map for legacy free-text OpEx labels → canonical categories.
# Used by the investor export to fold pre-vocabulary entries into the
# STANDARD_OPEX_CATEGORIES set. Two sources feed this map:
#   1. Engine-emitted hardcoded labels — `app/engines/cashflow.py` writes
#      "Property Tax", "Insurance", "Operating Expenses", "Management Fee",
#      "Carrying Cost" from legacy OperationalInputs scalar fields. These
#      need to project onto the canonical vocabulary so the export's OpEx
#      breakout doesn't show "Property Tax" $0 next to a user-entered
#      "Real Estate Taxes" with the actual value.
#   2. Common user variants observed in legacy seed data (`Subject Model`,
#      etc.) — typos and spelling variants from before the dropdown landed.
# The map is intentionally small; new typos go through Phase B2's dropdown
# enforcement.
OPEX_SYNONYMS: dict[str, str] = {
    # Engine-emitted labels
    "Property Tax": "Real Estate Taxes",
    "Operating Expenses": "Other",
    "Management Fee": "Property Management",
    "Carrying Cost": "Other",
    # Common user variants
    "Property Insurance": "Insurance",
    "Office / Admin": "Administrative",
    "Office/Admin": "Administrative",
    "Payroll & On-Site Staff": "Payroll",
    "On-Site Staff": "Payroll",
    "Garbage / Refuse": "Utilities — Trash",
    "Garbage / Trash": "Utilities — Trash",
    "Garbage": "Utilities — Trash",
    "Trash": "Utilities — Trash",
    "Refuse": "Utilities — Trash",
    "Grabage": "Utilities — Trash",  # known typo in seed data
    "Water / Sewer": "Utilities — Water/Sewer",
    "Water/Sewer": "Utilities — Water/Sewer",
    "Sewer": "Utilities — Water/Sewer",
    "Electric": "Utilities — Electric",
    "Electricity": "Utilities — Electric",
    "Gas": "Utilities — Gas",
    "Natural Gas": "Utilities — Gas",
    "Accounting & Legal": "Accounting",
    "Internet — Common": "Telephone / Internet",
    "Phone / Internet": "Telephone / Internet",
    "Utilities - All": "Utilities — All",
    "Utilities / All": "Utilities — All",
    "CapEx": "CapEx Reserve",
    # Renamed categories — backward compat for existing DB rows
    "Compliance & Legal": "Legal",
}


def normalize_opex_label(label: str | None) -> str:
    """Map a free-text OpEx label to a canonical STANDARD_OPEX_CATEGORIES
    entry, falling back to the trimmed label itself if no synonym match.
    Whitespace is stripped on input — the export already does this for
    label-key dedup, this is the second guard."""
    cleaned = (label or "").strip()
    return OPEX_SYNONYMS.get(cleaned, cleaned)


# Universal multifamily OpEx categories — present on every CRE pro forma
# regardless of the deal's specifics. The investor export's OpEx breakout
# always renders these rows, even when the engine has $0 for them, so a
# missing data point is *visible* to the LP. A CRE professional reading a
# pro forma without a Property Tax line treats it as broken; explicitly
# showing $0 prompts the right "is this configured?" question.
ALWAYS_SHOWN_OPEX_CATEGORIES: tuple[str, ...] = (
    "Real Estate Taxes",
    "Insurance",
    "Property Management",
)


# Standard OpEx categories — controlled vocabulary surfaced in the
# OpEx-line entry UI as a dropdown. Free-text labels are still accepted at
# the DB layer (no constraint), but the UI nudges new entries toward this
# canonical set so the investor export can group by exact label without
# being defeated by typos like "Garbage" vs "Grabage". "Other" is the
# catch-all — anything that doesn't fit the standard list lumps in here.
# Alphabetical. "Other" is the catch-all for anything that doesn't fit.
STANDARD_OPEX_CATEGORIES: tuple[str, ...] = (
    "Accounting",
    "Administrative",
    "Bank/Software Fees",
    "CapEx Reserve",
    "Cleaning & Janitorial",
    "Insurance",
    "Jurisdiction Fees",
    "Landscaping & Snow Removal",
    "Legal",
    "Marketing & Leasing",
    "Other",
    "Payroll",
    "Pest Control",
    "Property Management",
    "Real Estate Taxes",
    "Repairs & Maintenance",
    "Resident Services",
    "Security",
    "Source Compliance",
    "Telephone / Internet",
    "Unit Turnover",
    "Utilities — All",
    "Utilities — Electric",
    "Utilities — Gas",
    "Utilities — Trash",
    "Utilities — Water/Sewer",
)


def _project_total_units(project: object | None) -> int:
    unit_mix = getattr(project, "unit_mix", None) or []
    total_units = 0
    for row in unit_mix:
        if not isinstance(row, dict):
            continue
        try:
            total_units += int(row.get("unit_count") or 0)
        except (TypeError, ValueError):
            continue
    return total_units


def _project_total_sqft(project: object | None) -> Decimal:
    unit_mix = getattr(project, "unit_mix", None) or []
    total_sqft = Decimal("0")
    for row in unit_mix:
        if not isinstance(row, dict):
            continue
        unit_count_raw = row.get("unit_count") or 0
        sqft_raw = row.get("sqft") if row.get("sqft") is not None else row.get("avg_sqft")
        try:
            unit_count = Decimal(str(unit_count_raw))
            sqft = Decimal(str(sqft_raw or 0))
        except (TypeError, ValueError, InvalidOperation):
            continue
        total_sqft += unit_count * sqft
    return total_sqft


#: ``OperatingExpenseLine.per_type`` for a line that is a share of the income
#: collected (EGI); ``per_value`` holds the percent, ``annual_amount`` what it
#: came to at stabilized income when last worked out (FOLLOWUPS 280).
PERCENT_OF_INCOME = "pct_egi"


def is_percent_of_income(line: object) -> bool:
    return getattr(line, "per_type", None) == PERCENT_OF_INCOME


def resolve_opex_annual_amount(
    project: object | None,
    per_type: str | None,
    per_value: object | None,
    annual_amount: object | None = None,
) -> Decimal:
    """Convert an OpEx amount basis into an annual amount.

    Flat entries treat ``per_value`` as the annual amount. Per-unit and
    per-sqft entries scale against the current project's unit mix.
    """
    if per_value is None:
        return Decimal(str(annual_amount or 0))

    per_type_normalized = (per_type or "flat").strip()
    if per_type_normalized == PERCENT_OF_INCOME:
        # A percent is not dollars; the engine works the dollars out.
        return Decimal(str(annual_amount or 0))
    per_value_decimal = Decimal(str(per_value))
    if per_type_normalized == "flat":
        return per_value_decimal
    if per_type_normalized == "per_unit":
        return per_value_decimal * Decimal(_project_total_units(project))
    if per_type_normalized in {"per_sqft_residential", "per_sqft_commercial"}:
        return per_value_decimal * _project_total_sqft(project)
    return Decimal(str(annual_amount or per_value_decimal))


class OperatingExpenseLine(Base):
    __tablename__ = "operating_expense_lines"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id"), nullable=False
    )
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    annual_amount: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    per_value: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    per_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    scale_with_lease_up: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    lease_up_floor_pct: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    escalation_rate_pct_annual: Mapped[object] = mapped_column(
        Numeric(18, 6), nullable=False, default=3
    )
    active_in_phases: Mapped[list[str]] = mapped_column(
        ARRAY(String).with_variant(JSON(), "sqlite"),
        nullable=False,
        default=list,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    project: Mapped["Project"] = relationship(  # type: ignore[name-defined]
        "Project", back_populates="expense_lines"
    )


class IncomeStream(Base):
    __tablename__ = "income_streams"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id"), nullable=False
    )
    stream_type: Mapped[IncomeStreamType] = mapped_column(String(60), nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    unit_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    amount_per_unit_monthly: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    amount_fixed_monthly: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    stabilized_occupancy_pct: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=95)
    bad_debt_pct: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    concessions_pct: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    # Fraction of renovation premium absorbed per month during construction+lease-up
    # (0 = full premium from day one; 1.0 = linear ramp over reno+lease-up timeline)
    renovation_absorption_rate: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    # Discrete capture schedule: JSON list of {year: int, capture_pct: float}
    # e.g. [{"year": 1, "capture_pct": 0}, {"year": 2, "capture_pct": 50}, {"year": 3, "capture_pct": 100}]
    # If set, overrides renovation_absorption_rate with discrete steps (PropRise-style)
    renovation_capture_schedule: Mapped[list | None] = mapped_column(JSON, nullable=True)
    escalation_rate_pct_annual: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    # LTL catchup: target rent to ramp toward (market_rent from UnitMix)
    # When set, escalation is accelerated up to ltl_catchup_cap until target is reached,
    # then reverts to escalation_rate_pct_annual.
    catchup_target_rent: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    active_in_phases: Mapped[list[str]] = mapped_column(
        ARRAY(String).with_variant(JSON(), "sqlite"),
        nullable=False,
        default=list,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    project: Mapped["Project"] = relationship(  # type: ignore[name-defined]
        "Project", back_populates="income_streams"
    )
    cash_flow_line_items: Mapped[list["CashFlowLineItem"]] = relationship(  # type: ignore[name-defined]
        "CashFlowLineItem", back_populates="income_stream"
    )


# UnitMix ORM table removed in migration 0067 — unit_mix is now JSONB on Project.
# Stub retained for any lingering runtime import references.
class UnitMix:  # type: ignore[no-redef]
    """Removed. unit_mix is now a JSONB column on Project."""
    __tablename__ = "unit_mix"


USE_COST_CATEGORIES: tuple[str, ...] = ("acquisition", "soft", "hard")

USE_CATEGORY_LABELS: dict[str, str] = {
    "acquisition": "Acquisition",
    "soft": "Soft Costs",
    "hard": "Hard Costs",
}

USE_CATEGORY_PRESETS: dict[str, tuple[str, ...]] = {
    "acquisition": (
        "All Acquisition Costs",  # catch-all for quick proformas
        "Acquisition Fee",
        "Appraisal",
        "Closing Costs",
        "Environmental Phase I",
        "Legal Fees",
        "Lender Legal",
        "Lender Origination Fee",
        "Purchase Price",
        "Purchase Price Adjustments",
        "Survey",
        "Title Insurance",
    ),
    "soft": (
        "All Soft Costs",  # catch-all for quick proformas
        "Acquisition Interest Reserve",
        "Appraisal",
        "Architect Fees",
        "Builders' Risk Insurance",
        "Building Permits",
        "Capitalized Construction Interest",
        "Civil Engineering",
        "Developer Fee",
        "Lease-Up Reserve",
        "Legal Fees",
        "Lender Legal",
        "Loan Commitment Fee",
        "Marketing & Pre-Leasing",
        "MEP Engineering",
        "Operating Reserve",
        "Origination Fee",
        "Owner's Representative",
        "Performance Bond",
        "Pre-Development Costs",
        "Pre-Development Interest Reserve",
        "Soft Cost Contingency",
        "Structural Engineering",
        "System Development Charges (SDCs)",
        "Title Insurance",
        "Total Finance Costs",
    ),
    "hard": (
        "All Hard Costs",  # catch-all for quick proformas
        "Appliances & Fixtures",
        "Demolition",
        "Electrical",
        "Fire Protection",
        "Foundation & Concrete",
        "Framing & Structure",
        "GC Overhead & Profit",
        "Hard Cost Contingency",
        "Hazmat Abatement",
        "Interior Finishes",
        "Landscaping",
        "Mechanical (HVAC)",
        "Plumbing",
        "Roofing",
        "Site Work & Grading",
        "Windows & Exterior Doors",
    ),
}


class UseLine(Base):
    """A one-time capital expenditure or use-of-funds line item (Project-level)."""

    __tablename__ = "use_lines"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id"), nullable=False
    )
    # Engine-injected reserve use-lines (Interest Reserve, Capitalized
    # Interest, Acq Interest, Lease-Up Reserve) tag the originating
    # CapitalModule so the Underwriting rollup can sum reserves per source.
    # NULL for user-entered uses. Added in migration 0048.
    source_capital_module_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("capital_modules.id", ondelete="SET NULL"),
        nullable=True,
    )
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    # Legacy phase string — nullable; new rows use active_from_milestone_id instead.
    # Engine falls back to this when the FK is NULL (Phase G UI will populate FKs).
    phase: Mapped[str | None] = mapped_column(String(60), nullable=True)
    # Milestone FK timing — preferred over phase string when set
    active_from_milestone_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("milestones.id", ondelete="SET NULL"),
        nullable=True,
    )
    spread_to_milestone_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("milestones.id", ondelete="SET NULL"),
        nullable=True,
    )
    amount: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    timing_type: Mapped[str] = mapped_column(String(20), nullable=False, default="first_day")
    is_deferred: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cost_category: Mapped[str | None] = mapped_column(String(60), nullable=True, default="soft")
    # Frozen at engine auto-create time so user renames don't break the
    # Dev Fee basis inclusion config stored on Source Vehicle presets.
    # NULL on user-added custom rows; classify_basis_bucket() falls back
    # to label patterns then cost_category. See app/engines/dev_fee.py.
    dev_fee_basis_bucket: Mapped[str | None] = mapped_column(String(40), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Source-Use eligibility routing (Phase C). Empty list = permissive (any source may fund).
    # Non-empty list restricts funding to the listed CapitalModule UUIDs only.
    eligible_module_ids: Mapped[list] = mapped_column(
        ARRAY(UUID(as_uuid=True)).with_variant(JSON(), "sqlite"),
        nullable=False,
        default=list,
        server_default="{}",
    )
    # Auto Developer Fee — engine recomputes `amount` each pass from
    # dev_fee_pct * basis (see app/engines/dev_fee.py). One per scenario.
    is_auto_dev_fee: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    dev_fee_pct: Mapped[object | None] = mapped_column(Numeric(8, 4), nullable=True)
    # 'purchase_price' or 'tpc_excl_self'
    dev_fee_basis: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Milestone-weighted release schedule for the Dev Fee.
    # Schema: app.schemas.deal.DevFeeReleaseScheduleSchema —
    # `{weights: [{milestone_id, weight}], final_holdback: {milestone_id, pct}}`.
    # Engine reads this on the auto Dev Fee row to produce a dated receipt
    # timeline. Empty dict = no schedule (existing close-only behavior).
    dev_fee_release_schedule: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
        default=dict,
        server_default="{}",
    )
    # Engine-written display data for the Dev Fee row. Schema:
    # app.schemas.deal.DevFeeBindingContextSchema. Contains binding_source_id,
    # binding_dollar_cap, headroom_by_source, funded_at_close, deferred,
    # per_source_allocation, last_compute_signature, structural_diff_detected,
    # pending_custom_use_decisions. Display-only — never user-written.
    dev_fee_binding_context: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
        default=dict,
        server_default="{}",
    )
    # Auto Acquisition Fee row (sibling to is_auto_dev_fee). Engine emits
    # this row when `dev_fee_acquisition_treatment="separate_fee"` on the
    # Dev Fee row of the same scenario. Amount = `acquisition_fee_pct *
    # purchase_price`. Removed when treatment is changed away.
    is_auto_acquisition_fee: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # Acquisition treatment variant — set only on the auto Dev Fee row.
    # One of: "separate_fee", "split_rate", "excluded". Default at seed
    # comes from settings `dev_fee_acquisition_treatment_<deal_type>`.
    dev_fee_acquisition_treatment: Mapped[str | None] = mapped_column(
        String(16), nullable=True
    )
    # Reduced Dev Fee % applied to the acquisition portion of the basis
    # when `dev_fee_acquisition_treatment="split_rate"`. Null otherwise.
    dev_fee_acquisition_pct: Mapped[object | None] = mapped_column(
        Numeric(8, 4), nullable=True
    )
    # Acquisition Fee target %, set only on the auto Acquisition Fee row.
    # Engine recomputes amount = pct * purchase_price each pass.
    acquisition_fee_pct: Mapped[object | None] = mapped_column(
        Numeric(8, 4), nullable=True
    )
    # Engine-managed Total Finance Costs row (one per CapitalModule).
    # User edit flips this to False; delete then recompute regenerates.
    is_auto_finance_cost: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    project: Mapped["Project"] = relationship(  # type: ignore[name-defined]
        "Project", back_populates="use_lines"
    )
