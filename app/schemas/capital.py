"""
Capital stack Pydantic schemas.

These are stored as JSONB in CapitalModule.source / .carry / .exit_terms columns.
They are also used as standalone validation schemas for the capital stack engine.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.vocab import CarryTypeLiteral, DayCountLiteral

_EXAMPLE_MODEL_ID = "44444444-4444-4444-4444-444444444444"
_EXAMPLE_CAPITAL_MODULE_ID = "99999999-9999-9999-9999-999999999999"
_EXAMPLE_WATERFALL_TIER_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
_EXAMPLE_CREATED_AT = "2026-04-03T12:00:00Z"


def _example_config(example: dict[str, object], *, from_attributes: bool = False) -> ConfigDict:
    config: dict[str, object] = {"json_schema_extra": {"examples": [example]}}
    if from_attributes:
        config["from_attributes"] = True
    return ConfigDict(**config)


# ---------------------------------------------------------------------------
# Sub-schemas stored inside CapitalSourceSchema
# ---------------------------------------------------------------------------

class CapitalDraw(BaseModel):
    label: str
    amount: Decimal
    date: date
    io_rate_pct: float


# ---------------------------------------------------------------------------
# Column-level JSONB schemas (map to CapitalModule ORM columns)
# ---------------------------------------------------------------------------

class CapitalSourceSchema(BaseModel):
    """Source (principal) config for a CapitalModule.

    ``extra="allow"`` preserves engine-written keys that aren't declared
    here: ``auto_size``, ``is_bridge``, ``construction_retirement``,
    ``ltv_pct``, ``sizing_approach``, ``fixed_amount``, etc.  These live
    in the JSONB column and must survive a JSON export/import round-trip.
    """

    model_config = ConfigDict(extra="allow")

    amount: Decimal | None = None
    # Cap for grant/forgivable_loan/tax_credit sources with eligibility set.
    # When `maximum` is non-null AND at least one Use has this module's ID in
    # `use_lines.eligible_module_ids`, the engine computes `amount` =
    # min(maximum, sum of eligible Use remaining buckets). When `maximum` is
    # null, `amount` is the user-entered fixed contribution (legacy behavior).
    maximum: Decimal | None = None
    pct_of_total_cost: float | None = None
    interest_rate_pct: float | None = None
    # Per-Source override for the auto Total Finance Costs UseLine. When NULL,
    # the engine falls back to DEFAULT_FINANCE_COST_PCT (currently 2.0%).
    # Folded into the auto-size divisor algebraically so the override resolves
    # without iteration (see cashflow.py auto-FC writeback + divisor fold-in).
    finance_cost_pct: float | None = None
    funding_date_trigger: str = ""
    draws: list[CapitalDraw] = []
    notes: str = ""
    # ── Phase B (multi-debt path) fields ─────────────────────────────────
    auto_size: bool | None = None
    is_bridge: bool | None = None
    construction_retirement: Any = None
    ltv_pct: float | None = None
    sizing_approach: str | None = None
    fixed_amount: float | None = None
    # Refi: cap rate override for property valuation at refi (defaults to going-in cap)
    refi_cap_rate_pct: float | None = None
    # Prepay penalty as % of outstanding balloon balance at payoff
    prepay_penalty_pct: float | None = None
    # Modeled hold period in years for the loan. Required when the parent
    # CapitalModule has vehicle_type == "debt" — the cashflow
    # engine reads this as the loan's balloon point and the deal-level
    # horizon resolver takes MAX across all perm-debt modules.
    hold_term_years: int | None = None
    # Minimum DSCR floor for sizing. Used by the DSCR-capped auto-sizer when
    # this module is the perm loan being sized. Falls back to 1.20 if unset.
    dscr_min: float | None = None
    # "fully_drawn" — full principal outstanding from day one (bond, term note).
    # "draw_down"   — principal draws evenly across the carry period (construction loan).
    # None — falls back to carry-type convention: IR→draw_down, CI→fully_drawn.
    draw_type: str | None = None
    # Price investors pay per $100 of face value (bonds sold at a discount,
    # e.g. 94). ``amount`` stays the face (par) amount — what is owed and what
    # interest is charged on. The discount ``par × (100 − price)/100`` becomes
    # an "Original Issue Discount" Use funded out of par, so cash received is
    # ``par × price/100``. Blank / 100 = sold at par. Above 100 (a premium,
    # up to 150) the same row is negative, "Original Issue Premium": the
    # extra cash reduces what must be raised (FOLLOWUPS 250 leftover 1).
    issue_price_pct: Decimal | None = Field(default=None, gt=0, le=150)
    # Paid from leftover cash instead of on a schedule (FOLLOWUPS 250 D,
    # e.g. a seller note): {"share_pct": 100, "compounds": false,
    # "rate_pct": <default interest_rate_pct>}. Absent = scheduled payments.
    # The engine ignores the loan's carry; app/engines/equity_flows.py.
    leftover_cash: dict | None = None

    # ── Float-earnings (Day-1-draw deposit interest) fields ──────────────
    # On a *parent* source (vehicle_type debt/forgivable_loan/grant with
    # draw_type="fully_drawn"): user toggle that opts the source's drawn-but-
    # unspent balance into Treasury-yield earnings modeling. Off by default.
    balance_earns_interest: bool | None = None

    # The remaining fields apply only to sources whose vehicle_type ==
    # "float_earnings". They are zero-impact on other source types.
    parent_module_id: uuid.UUID | None = None
    yield_pct: Decimal | None = None  # annual %, user-entered
    # User-chosen split of total earnings. Must sum to 100.
    # Phase A constraint: dev_fee split forced to 0 until Dev Fee balance
    # modeling lands (see developer-fee-multi-source plan).
    dev_fee_split_pct: Decimal | None = None
    debt_paydown_split_pct: Decimal | None = None
    # Where/when the paydown event hits.
    paydown_debt_module_id: uuid.UUID | None = None
    paydown_milestone_id: uuid.UUID | None = None


class LoanPaymentsSchema(BaseModel):
    """``carry.payments`` — payment calendar and amortization shape.

    Every field is optional; all defaults = monthly mortgage-style P&I, the
    engine's long-standing behaviour. Full semantics:
    ``app/engines/loan_schedule.py``.
    """

    model_config = ConfigDict(extra="allow")

    # How often interest is paid / how often principal is paid (months).
    interest_every_months: Literal[1, 3, 6, 12] = 1
    principal_every_months: Literal[1, 3, 6, 12] = 1
    # level           — same total payment each principal interval (annuity)
    # equal_principal — same principal each interval (straight-line)
    # custom          — ``principal_schedule_pct`` per principal payment
    amortization: Literal["level", "equal_principal", "custom"] = "level"
    # custom: % of the balance at amortization start, one entry per principal
    # payment. What the list leaves unpaid is due with the last interval.
    principal_schedule_pct: list[Decimal] = []
    # Round each principal payment to this increment (e.g. 5000 for bonds);
    # the final payment clears the remaining balance.
    principal_round_to: Decimal | None = Field(default=None, ge=0)


class CapitalCarrySchema(BaseModel):
    """Carry config for a CapitalModule.

    Supports two shapes:

    1. **Flat** (single carry across all phases):
       ``{"carry_type": "interest_reserve", "io_rate_pct": 6.5, ...}``

    2. **Phased** (different carry per life-cycle phase, e.g. io_then_pi):
       ``{"phases": [
            {"name": "construction", "carry_type": "interest_reserve", "io_rate_pct": 6},
            {"name": "operation",    "carry_type": "pi", "amort_term_years": 30, "io_rate_pct": 5},
          ]}``

    Both `carry_type` and `phases` are optional at the top level so either
    shape validates cleanly.  ``extra="allow"`` preserves any future
    engine-specific keys (draw_schedule, interest_accrual_method, etc.)
    on round-trip through the JSON exporter so deals survive Phase 1 /
    Phase 2 feature additions without schema churn.
    """

    model_config = ConfigDict(extra="allow")

    carry_type: CarryTypeLiteral | None = None
    io_period_months: int | None = None
    io_to_pi_trigger: str | None = None
    payment_frequency: Literal["monthly", "quarterly", "annual", "at_exit"] = "monthly"
    capitalized: bool = False

    # ── Phase 1 (carry type rewrite) ─────────────────────────────────────
    # Annual interest rate for io_only / interest_reserve / capitalized_interest
    # / pi construction phases.  The engine reads this from both the flat and
    # phased shapes.  Prior to this field being declared on the schema,
    # Pydantic silently dropped it on serialization and Phase 1 exports lost
    # rate data.
    io_rate_pct: float | None = None

    # Amortization term in years for pi carry types.  Also used by the
    # operation phase of io_then_pi.
    amort_term_years: int | None = None

    # Interest day-count convention — matches the lender's loan documents.
    # "30_360": 30 days/month, 360-day year (most common).
    # "actual_365": actual days, 365-day year.
    # "actual_360": actual days, 360-day year (highest effective rate).
    # NULL treated as "30_360" by the engine and exporter.
    day_count: DayCountLiteral | None = None

    # Phased carry (io_then_pi etc.).  Each phase is a dict with at least
    # {name, carry_type} plus optional {io_rate_pct, amort_term_years, ...}.
    # Kept as list[dict] rather than a strict sub-model so we don't silently
    # drop keys the engine adds in future rewrites.
    phases: list[dict] | None = None

    # ── Flexible carry schedule (N-phase, supersedes `phases` when present) ──
    # Ordered list of carry phases; each phase is active until the next starts.
    # Duration types:
    #   {"type": "months", "months": N}  — fixed N months from phase start
    #   {"type": "milestone", "milestone_key": "construction"}  — ends when
    #       that milestone phase begins (keys: close, pre_development,
    #       construction, operation_lease_up, operation_stabilized)
    #   {"type": "remainder"}  — extends to loan maturity; must be last
    # Example: IR during construction → IO during lease-up → PI amortization:
    #   [{"label": "IR", "carry_type": "interest_reserve",
    #     "duration": {"type": "milestone", "milestone_key": "operation_lease_up"},
    #     "rate_pct": 7.5},
    #    {"label": "IO", "carry_type": "io_only",
    #     "duration": {"type": "months", "months": 12}, "rate_pct": 6.5},
    #    {"label": "PI", "carry_type": "pi",
    #     "duration": {"type": "remainder"}, "rate_pct": 6.5, "amort_term_years": 30}]
    schedule: list[dict] | None = None

    # Payment calendar + amortization shape (bonds, annual-pay notes,
    # straight-line bank loans). Applies to the loan's IO / PI phases.
    payments: LoanPaymentsSchema | None = None


class CapitalExitSchema(BaseModel):
    # ``extra="allow"`` keeps ``vehicle`` (maturity / sale / the loan that
    # retires this one) and any other stored key through an export, a saved
    # template or a snapshot; without it a restored loan fell back to the
    # engine's default pick of what retires it.
    model_config = ConfigDict(extra="allow")

    exit_type: Literal[
        "full_payoff", "tranche_payoff", "equity_conversion", "profit_share", "forgiven"
    ]
    trigger: str | None = None
    tranches: list[dict] | None = None
    equity_conversion_pct: float | None = None
    profit_share_pct: float | None = None
    notes: str = ""


# ---------------------------------------------------------------------------
# CapitalModule CRUD schemas
# ---------------------------------------------------------------------------

class CapitalFeeTermsSchema(BaseModel):
    """Developer Fee per-Source rule, stored as JSONB on CapitalModule.fee_terms.

    Every field is optional — null/missing means "no cap of this kind".

    Standard cost categories the engine recognizes for ``basis_exclusions``:
    ``acquisition``, ``hard_costs``, ``soft_costs``, ``financing_fees``,
    ``interest_reserve``, ``operating_reserves``, ``developer_overhead``,
    ``consulting_fees``. ``basis_inclusions_override`` is a forward-looking
    escape hatch that, when set, replaces the inclusion logic entirely.

    ``extra="allow"`` preserves engine-written keys for round-trip safety.
    """

    model_config = ConfigDict(extra="allow")

    max_pct: Decimal | None = None
    per_unit_cap: Decimal | None = None
    absolute_cap: Decimal | None = None
    basis_exclusions: list[str] = Field(default_factory=list)
    basis_inclusions_override: list[str] | None = None
    regulated: bool = False
    notes: str | None = None


class CapitalModuleBase(BaseModel):
    label: str
    vehicle_type: str | None = None
    equity_role: str | None = None
    stack_position: int = 0
    source: CapitalSourceSchema | None = None
    carry: CapitalCarrySchema | None = None
    exit_terms: CapitalExitSchema | None = None
    fee_terms: CapitalFeeTermsSchema | None = None
    fee_terms_inherited_from_type: bool = True
    active_phase_start: str | None = None
    active_phase_end: str | None = None
    # ── deal-json-v3 round-trip fields (mirror ORM CapitalModule) ────────
    # Milestone FK timing — preferred over the phase strings when set.
    # Restore helpers remap these to the NEW milestone IDs on import/revert.
    active_from_milestone_id: uuid.UUID | None = None
    active_to_milestone_id: uuid.UUID | None = None
    # FK to unified source_vehicles table (nullable).
    source_vehicle_id: uuid.UUID | None = None
    # Source-Use eligibility routing (Phase C). Empty list = permissive.
    eligible_use_tags: list[str] = Field(default_factory=list)

    @field_validator("exit_terms", mode="before")
    @classmethod
    def _empty_exit_terms_are_none(cls, value: object) -> object:
        """A stored ``{}`` means no exit terms, the same as none at all."""
        return None if value == {} else value


class CapitalModuleCreate(CapitalModuleBase):
    scenario_id: uuid.UUID

    @model_validator(mode="after")
    def _require_debt_hold_term(self) -> "CapitalModuleCreate":
        vt = (self.vehicle_type or "").replace("VehicleType.", "")
        if vt == "debt":
            hold = self.source.hold_term_years if self.source is not None else None
            if hold is None or hold <= 0:
                raise ValueError(
                    "debt CapitalModule requires source.hold_term_years > 0"
                )
        return self

    model_config = _example_config(
        {
            "scenario_id": _EXAMPLE_MODEL_ID,
            "label": "Senior Loan",
            "vehicle_type": "debt",
            "stack_position": 1,
            "source": {
                "amount": "850000",
                "interest_rate_pct": 6.5,
                "funding_date_trigger": "construction_start",
            },
            "carry": {
                "carry_type": "io_only",
                "io_period_months": 12,
                "payment_frequency": "monthly",
                "capitalized": False,
            },
            "exit_terms": {
                "exit_type": "full_payoff",
                "trigger": "sale",
                "notes": "Pay off at disposition",
            },
            "active_phase_start": "acquisition",
            "active_phase_end": "exit",
        }
    )


class CapitalModuleUpdate(BaseModel):
    label: str | None = None
    vehicle_type: str | None = None
    equity_role: str | None = None
    stack_position: int | None = None
    source: CapitalSourceSchema | None = None
    carry: CapitalCarrySchema | None = None
    exit_terms: CapitalExitSchema | None = None
    fee_terms: CapitalFeeTermsSchema | None = None
    fee_terms_inherited_from_type: bool | None = None
    active_phase_start: str | None = None
    active_phase_end: str | None = None

    model_config = _example_config(
        {
            "label": "Senior Loan - Requoted",
            "source": {"amount": "900000", "interest_rate_pct": 6.1},
            "carry": {"carry_type": "pi", "payment_frequency": "monthly", "capitalized": False},
        }
    )


class CapitalModuleRead(CapitalModuleBase):
    id: uuid.UUID
    scenario_id: uuid.UUID
    created_at: datetime

    model_config = _example_config(
        {
            "id": _EXAMPLE_CAPITAL_MODULE_ID,
            "scenario_id": _EXAMPLE_MODEL_ID,
            "label": "Senior Loan",
            "vehicle_type": "debt",
            "stack_position": 1,
            "source": {"amount": "850000", "interest_rate_pct": 6.5},
            "carry": {"carry_type": "io_only", "payment_frequency": "monthly", "capitalized": False},
            "exit_terms": {"exit_type": "full_payoff", "trigger": "sale"},
            "active_phase_start": "acquisition",
            "active_phase_end": "exit",
            "created_at": _EXAMPLE_CREATED_AT,
        },
        from_attributes=True,
    )


# ---------------------------------------------------------------------------
# WaterfallTier CRUD schemas
# ---------------------------------------------------------------------------

class WaterfallTierBase(BaseModel):
    priority: int
    tier_type: str
    # Waterfall is per-project going forward (nullable during backfill).
    # Included for deal-json-v3 round-trip; import remaps to the new project.
    project_id: uuid.UUID | None = None
    irr_hurdle_pct: Decimal | None = None
    lp_split_pct: Decimal = Decimal("0")
    gp_split_pct: Decimal = Decimal("0")
    description: str | None = None
    capital_module_id: uuid.UUID | None = None
    # DDF-specific fields (ignored for non-DDF tier types)
    max_pct_of_distributable: Decimal | None = None
    interest_rate_pct: Decimal | None = None


class WaterfallTierCreate(WaterfallTierBase):
    scenario_id: uuid.UUID

    model_config = _example_config(
        {
            "scenario_id": _EXAMPLE_MODEL_ID,
            "capital_module_id": _EXAMPLE_CAPITAL_MODULE_ID,
            "priority": 1,
            "tier_type": "return_of_equity",
            "irr_hurdle_pct": "8.0",
            "lp_split_pct": "90",
            "gp_split_pct": "10",
            "description": "Return sponsor equity first",
        }
    )


class WaterfallTierUpdate(BaseModel):
    priority: int | None = None
    tier_type: str | None = None
    irr_hurdle_pct: Decimal | None = None
    lp_split_pct: Decimal | None = None
    gp_split_pct: Decimal | None = None
    description: str | None = None
    capital_module_id: uuid.UUID | None = None
    max_pct_of_distributable: Decimal | None = None
    interest_rate_pct: Decimal | None = None

    model_config = _example_config(
        {
            "irr_hurdle_pct": "10.0",
            "lp_split_pct": "85",
            "gp_split_pct": "15",
            "description": "Promote after the preferred return clears.",
        }
    )


class WaterfallTierRead(WaterfallTierBase):
    id: uuid.UUID
    scenario_id: uuid.UUID

    model_config = _example_config(
        {
            "id": _EXAMPLE_WATERFALL_TIER_ID,
            "scenario_id": _EXAMPLE_MODEL_ID,
            "capital_module_id": _EXAMPLE_CAPITAL_MODULE_ID,
            "priority": 1,
            "tier_type": "return_of_equity",
            "irr_hurdle_pct": "8.0",
            "lp_split_pct": "90",
            "gp_split_pct": "10",
            "description": "Return sponsor equity first",
        },
        from_attributes=True,
    )


# ---------------------------------------------------------------------------
# DrawSource CRUD schemas
# ---------------------------------------------------------------------------

class DrawSourceBase(BaseModel):
    project_id: uuid.UUID | None = None
    sort_order: int = 0
    label: str
    source_type: str = "equity"
    draw_every_n_months: int = 1
    annual_interest_rate: Decimal = Decimal("0")
    active_from_milestone: str
    active_to_milestone: str
    active_from_offset_days: int = 0
    active_to_offset_days: int = 0
    total_commitment: Decimal | None = None
    capital_module_id: uuid.UUID | None = None


class DrawSourceCreate(BaseModel):
    """REST create shape — scenario comes from the URL path.

    ``sort_order=None`` appends the source after the scenario's current
    maximum (mirrors the builder UI's Add Source behavior)."""

    project_id: uuid.UUID | None = None
    sort_order: int | None = None
    label: str
    source_type: str = "equity"
    draw_every_n_months: int = 1
    annual_interest_rate: Decimal = Decimal("0")
    active_from_milestone: str
    active_to_milestone: str
    active_from_offset_days: int = 0
    active_to_offset_days: int = 0
    total_commitment: Decimal | None = None
    capital_module_id: uuid.UUID | None = None

    model_config = _example_config(
        {
            "label": "LP Equity",
            "source_type": "equity",
            "draw_every_n_months": 1,
            "active_from_milestone": "close",
            "active_to_milestone": "construction",
            "total_commitment": "2500000",
        }
    )


class DrawSourceUpdate(BaseModel):
    """Partial update — only provided fields are applied."""

    project_id: uuid.UUID | None = None
    sort_order: int | None = None
    label: str | None = None
    source_type: str | None = None
    draw_every_n_months: int | None = None
    annual_interest_rate: Decimal | None = None
    active_from_milestone: str | None = None
    active_to_milestone: str | None = None
    active_from_offset_days: int | None = None
    active_to_offset_days: int | None = None
    total_commitment: Decimal | None = None
    capital_module_id: uuid.UUID | None = None

    model_config = _example_config(
        {
            "active_from_milestone": "construction",
            "active_to_milestone": "operation_stabilized",
        }
    )


class DrawSourceRead(DrawSourceBase):
    """Read/export shape for DrawSource — used by the deal-json-v3 exporter."""

    id: uuid.UUID
    scenario_id: uuid.UUID

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# WaterfallResult CRUD schemas
# ---------------------------------------------------------------------------

class WaterfallResultBase(BaseModel):
    period: int
    cash_distributed: Decimal = Decimal("0")
    cumulative_distributed: Decimal = Decimal("0")
    party_irr_pct: Decimal | None = None


class WaterfallResultCreate(WaterfallResultBase):
    scenario_id: uuid.UUID
    tier_id: uuid.UUID
    capital_module_id: uuid.UUID


class WaterfallResultRead(WaterfallResultBase):
    id: uuid.UUID
    scenario_id: uuid.UUID
    tier_id: uuid.UUID
    capital_module_id: uuid.UUID

    model_config = {"from_attributes": True}


class InvestorDistributionPeriodRead(BaseModel):
    period: int
    cash_distributed: Decimal = Decimal("0")
    cumulative_distributed: Decimal = Decimal("0")


class InvestorDistributionSummaryRead(BaseModel):
    capital_module_id: uuid.UUID
    investor_name: str
    vehicle_type: str | None = None
    stack_position: int
    committed_capital: Decimal | None = None
    total_cash_distributed: Decimal = Decimal("0")
    ending_cumulative_distributed: Decimal = Decimal("0")
    latest_party_irr_pct: Decimal | None = None
    equity_multiple: Decimal | None = None
    cash_on_cash_year_1_pct: Decimal | None = None
    share_of_total_distributions_pct: Decimal | None = None
    timeline: list[InvestorDistributionPeriodRead] = Field(default_factory=list)


class WaterfallDistributionReportRead(BaseModel):
    scenario_id: uuid.UUID
    investor_count: int = 0
    total_cash_distributed: Decimal = Decimal("0")
    investors: list[InvestorDistributionSummaryRead] = Field(default_factory=list)

    model_config = _example_config(
        {
            "scenario_id": _EXAMPLE_MODEL_ID,
            "investor_count": 1,
            "total_cash_distributed": "27000",
            "investors": [
                {
                    "capital_module_id": _EXAMPLE_CAPITAL_MODULE_ID,
                    "investor_name": "LP Equity",
                    "vehicle_type": "equity",
                    "stack_position": 1,
                    "committed_capital": "40000",
                    "total_cash_distributed": "27000",
                    "ending_cumulative_distributed": "27000",
                    "latest_party_irr_pct": "14.2",
                    "equity_multiple": "0.675",
                    "cash_on_cash_year_1_pct": "50.0",
                    "share_of_total_distributions_pct": "100.0",
                    "timeline": [
                        {
                            "period": 1,
                            "cash_distributed": "5000",
                            "cumulative_distributed": "5000",
                        }
                    ],
                }
            ],
        }
    )



