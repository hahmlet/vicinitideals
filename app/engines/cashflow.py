from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any
from uuid import UUID

_DIAG_ENABLED = os.environ.get("VD_DIAG_AUTOSIZE") == "1"

# Acquisition deals (turnkey rentals: acquisition → stabilized, no lease-up
# phase) get a short proof window starting at stabilization. The window is
# narrow because there is no ramp risk to model — it just sanity-checks that
# the Operating Reserve, perm debt service, and stabilized OpEx balance for
# the first months after close.
_ACQUISITION_PROOF_MONTHS = 3


def _diag(msg: str) -> None:
    """Diagnostic trace for auto-sizing — gated on VD_DIAG_AUTOSIZE=1 env var.

    Off by default; enable temporarily via env to debug sizing issues.
    """
    if _DIAG_ENABLED:
        print(f"[VD_DIAG] {msg}", flush=True)

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.attributes import set_committed_value as _set_committed_value

from app.models.cashflow import (
    CashFlow,
    CashFlowLineItem,
    LineItemCategory,
    OperationalOutputs,
    PeriodType,
)
from app.models.capital import CapitalModule, CapitalModuleProject
from app.models.capital_draw_event import CapitalDrawEvent, DrawAllocationReason
from app.models.deal import (
    IncomeStream,
    OperatingExpenseLine,
    OperationalInputs,
    Scenario,
    UseLine,
    is_percent_of_income,
    normalize_opex_label,
)
from app.models.milestone import Milestone, MilestoneType
from app.models.project import Project
from app.models.manifest import WorkflowRunManifest
from app.engines.draw_engine import compute_period_draw_inflow
from app.engines.interest import period_interest_months
from app.engines.period_engine import compound_accrual
from app.engines.bank_account import simulate as _bank_account_simulate
from app.engines.bank_account_extractor import (
    extract_full_window_proof,
    extract_operating_proof_window,
)
from app.engines.newton_solve import solve_principal_for_dscr
from app.engines.equity_flows import (
    FIRST_MONTH_KEY as _FIRST_MONTH_KEY,
    PAYOFF_LABEL_PREFIX,
    calendar_step_fees as _calendar_step_fees,
    equity_series as _equity_series,
    funders_in_stack_order as _funders_in_stack_order,
    held_reserves as _held_reserves,
    leftover_cash_terms as _leftover_cash_terms,
    unlevered_series as _unlevered_series,
)
from app.engines.loan_schedule import (
    PaymentTerms as _PaymentTerms,
    build_loan_schedule as _build_loan_schedule,
    has_custom_payments as _has_custom_payments,
    monthly_equivalent_ds_per_dollar as _monthly_equivalent_ds_per_dollar,
    payment_terms_from_carry as _payment_terms_from_carry,
    schedule_from_legacy_carry as _schedule_from_legacy_carry,
    LinkedMember as _LinkedMember,
    linked_largest_payment as _linked_largest_payment,
    linked_principal_plans as _linked_principal_plans,
)
from app.engines.loan_cost import Payment as _LCPayment, loan_cost_summary as _loan_cost_summary
from app.engines.underwriting_noi import (
    DealFigures as _UWDealFigures,
    terms_from_source as _uw_terms_from_source,
    underwrite as _uw_underwrite,
)
from app.engines.refi_test import (
    plan_replacement as _plan_replacement,
    read_refi_test as _read_refi_test,
    read_replacement as _read_replacement,
    run_refi_test as _run_refi_test,
)
from app.engines.conversion import (
    conversion_loan_month as _conversion_loan_month,
    plan_pay_down as _plan_pay_down,
    read_conversion as _read_conversion,
    read_pay_down as _read_pay_down,
    run_conversion_test as _run_conversion_test,
)
from app.engines import issue_summary as _issue_summary
from app.engines.reserve_account import (
    OPENING_LABEL as _RESERVE_OPENING_LABEL,
    RETURNED_LABEL as _RESERVE_RETURNED_LABEL,
    read_plan as _read_reserve_plan,
    run_account as _run_reserve_account,
)
from app.engines.reserve_fund import (
    LABEL_SUFFIX as _RESERVE_FUND_SUFFIX,
    RELEASE_SUFFIX as _RESERVE_FUND_RELEASE_SUFFIX,
    TAX_ESCROW_RELEASE_SUFFIX as _TAX_ESCROW_RELEASE_SUFFIX,
    TAX_ESCROW_SUFFIX as _TAX_ESCROW_SUFFIX,
    read_reserve_fund as _read_reserve_fund,
    read_tax_escrow as _read_tax_escrow,
)
from app.data.affordable_rules import BUILTIN_RULE_SETS as _BUILTIN_AFFORDABLE_RULES
from app.engines.tax_checks import (
    RESULT_KEY as _TAX_RESULT_KEY,
    PropertyFacts as _TaxPropertyFacts,
    read_tax_facts as _read_tax_facts,
    run_tax_checks as _run_tax_checks,
)
from app.engines.stack_tests import (
    ROLE_GROUP as _STACK_GROUP,
    ROLE_LEFTOVER as _STACK_LEFTOVER,
    ROLE_SCHEDULED as _STACK_SCHEDULED,
    ROLE_TESTED as _STACK_TESTED,
    StackLoan as _StackLoan,
    read_financing_group as _financing_group,
    read_stack_tests as _read_stack_tests,
    read_tax_status as _tax_status,
    run_stack_tests as _run_stack_tests,
)
from app.engines.sizing_tests import (
    level_payment_factor as _level_payment_factor,
    property_value as _st_property_value,
    sizing_rate_pct as _st_sizing_rate_pct,
    read_sizing_tests as _st_from_source,
)
from app.engines.variable_rate import (
    CAP_LINE_SUFFIX as _RATE_CAP_SUFFIX,
    ESCROW_FEE_LABEL as _VR_ESCROW_LABEL,
    RESULT_KEY as _VR_RESULT_KEY,
    apply_rate as _vr_apply_rate,
    build_result as _vr_build_result,
    read_variable_rate as _read_variable_rate,
)
from app.engines.loan_fees import (
    fees_by_loan_month as _fees_by_loan_month,
    fees_from_source as _fees_from_source,
    percent_only as _fees_percent_only,
    monthly_rate_per_dollar as _fee_rate_per_dollar,
    permanent as _permanent_fees,
    prefunded_fees as _prefunded_fees,
)
from types import SimpleNamespace as _SN
from app.engines.source_routing import route_use_to_sources as _route_use_to_sources
from app.engines.affordable import (
    DealFacts as _AffDealFacts,
    UnitType as _AffUnitType,
    analyse as _aff_analyse,
    beds_for as _aff_beds_for,
    application_deadline as _aff_application_deadline,
    covers as _aff_covers,
    exemption_start as _aff_exemption_start,
    is_property_tax_label,
    outside_program as _aff_outside_program,
    pick_rule as _aff_pick_rule,
    place_of as _aff_place_of,
    period_date as _aff_period_date,
    periods_between as _aff_periods_between,
    plan_from_analysis as _aff_plan_from_analysis,
    stream_matches_row as _aff_stream_matches_row,
)

# Phase-plan + per-loan windowing + per-period structural helpers extracted
# to cashflow_compile.py (PR1 slices 1, 2, 3 of compile/evaluate split).
# Imports below are re-exported for backward compat — existing callers (tests,
# app/api/routers/ui.py:5288 importing _EXIT_VEHICLE_APPLIES, etc.) keep
# importing from app.engines.cashflow.
from app.engines.cashflow_compile import (
    PhaseSpec,
    lease_up_ramp_occupancy,
    _APS_TO_RANK,
    _CONSTRUCTION_PERIOD_TYPES,
    _EXIT_VEHICLE_APPLIES,
    _MILESTONE_TYPE_TO_PHASE_KEY,
    _PERIOD_TYPE_RANK,
    _apply_milestone_phase_overrides,
    _build_phase_plan,
    _calendar_month_count,
    _coerce_milestone_date,
    _eligible_retirers,
    _growth_factor,
    _growth_months,
    _is_expense_line_active,
    _is_stream_active,
    _loan_pre_op_months,
    _loan_fund_abs_month,
    _closing_months,
    _loan_start_abs_month,
    _manifest_unit_count,
    _milestone_dates_from_orm,
    _module_rank,
    _operating_unit_count,
    _phase_is_operational,
    _phase_milestone_key,
    _resolve_active_end_rank,
    _resolve_horizon_months,
    _resolve_vehicle,
    _stream_occupancy_pct,
)

try:
    import pyxirr
except ImportError:  # pragma: no cover - dependency is expected but keep runtime safe
    pyxirr = None


MONEY_PLACES = Decimal("0.000001")
ZERO = Decimal("0")
ONE = Decimal("1")
HUNDRED = Decimal("100")
#: The month's scheduled loan payments, every loan together (each yearly fee
#: is a line of its own). Was "Debt Service (Stage 1A placeholder)" until
#: FOLLOWUPS 324 (S8): the figure is real, the name was left from the
#: engine's first stage.
DEBT_SERVICE_LINE_LABEL = "Debt Service"
_XIRR_MAX_PCT = Decimal("1000000")  # 1,000,000% a year; beyond is noise
PLACEHOLDER_DSCR = Decimal("1.250000")
# Max annual rent increase for LTL catchup — prevents unrealistic 20%+ jumps
LTL_CATCHUP_CAP_PCT = Decimal("10")

# Use line labels excluded from capital_outflow in NCF.
# These are pre-funded reserves that remain in the capital balance until consumed;
# they are NOT cash payments in the period they appear as use lines.
# Phase E: these ARE included as draw inflows at phase activation (reserve pre-fund).
_BALANCE_ONLY_LABELS: frozenset[str] = frozenset({
    "Operating Reserve",
    "Operating Deficit Reserve",
    "Cash Flow Support Reserve",
    "Capitalized Construction Interest",
    "Construction Interest Reserve",
    "Capitalized Pre-Development Interest",
    "Capitalized Acquisition Interest",
    "Interest Reserve",
    "Pre-Development Interest Reserve",
    "Acquisition Interest Reserve",
    "Construction DS Reserve",
})


def _run_bank_account_proof(
    *,
    cash_flow_rows: list,
    use_lines: list,
    phases: list,
    milestone_dates: dict | None,
    construction_monthly: list | None = None,
    dev_fee_paydowns_by_period: dict[int, Decimal] | None = None,
    payment_interval_months: int = 1,
) -> dict | None:
    """Run the bank-account solvency proof.

    With ``construction_monthly`` supplied (draw_schedule.MonthlyCashFlow
    rows), the proof window covers Day 0 → Stabilization Start — every
    month between deal start and stabilization is simulated against the
    Operating Reserve floor. Without it, the window collapses to the
    legacy CO → Stabilization Start range (lease-up only).

    Returns a small summary dict with min balance, max shortfall, solvency
    flag, and `proof_start` ("day_0" or "co") — or None if the proof
    window can't be derived (no operating phases).
    """
    if not cash_flow_rows or not phases:
        return None

    # Walk phases to find the first lease-up period (= CO). If no lease-up
    # phase exists, fall back to the first stabilized period.
    co_period: int | None = None
    stab_period: int | None = None
    cursor = 0
    for ps in phases:
        if ps.period_type == PeriodType.lease_up and co_period is None:
            co_period = cursor
        if ps.period_type == PeriodType.stabilized and stab_period is None:
            stab_period = cursor
            if co_period is None:
                co_period = cursor
        cursor += ps.months
    if co_period is None:
        return None  # no operating window to prove

    # Acquisition pattern: no lease_up phase → co_period fell back to stab_period.
    # Extend the window N stabilized months so the extractor sees real rows;
    # otherwise [co, stab) is empty and the proof aborts.
    _acquisition_only = (stab_period is not None and co_period == stab_period)
    if _acquisition_only:
        proof_window_end = stab_period + _ACQUISITION_PROOF_MONTHS
    else:
        proof_window_end = stab_period

    # First period date — anchor from earliest milestone date the phase plan
    # uses. Phase 0 is acquisition; its start = "acquisition_start" or
    # "pre_construction_start" depending on whether pre-dev exists.
    anchor_date: date | None = None
    for key in ("pre_construction_start", "acquisition_start",
                "construction_start", "lease_up_start"):
        anchor_date = _first_milestone_date(milestone_dates or {}, (key,))
        if anchor_date is not None:
            break
    if anchor_date is None:
        return None  # can't anchor period 0 to a date

    first_period_dt = datetime(anchor_date.year, anchor_date.month, 1)

    if construction_monthly:
        bank_inputs = extract_full_window_proof(
            construction_monthly=construction_monthly,
            cash_flow_rows=cash_flow_rows,
            use_lines=use_lines,
            first_period_date=first_period_dt,
            co_period=co_period,
            stabilized_period=proof_window_end,
            dev_fee_paydowns_by_period=dev_fee_paydowns_by_period,
        )
        proof_start = "day_0"
    else:
        bank_inputs = extract_operating_proof_window(
            cash_flow_rows=cash_flow_rows,
            use_lines=use_lines,
            first_period_date=first_period_dt,
            co_period=co_period,
            stabilized_period=proof_window_end,
            dev_fee_paydowns_by_period=dev_fee_paydowns_by_period,
        )
        proof_start = "stabilized" if _acquisition_only else "co"
    if not bank_inputs.months:
        return None

    report = _bank_account_simulate(
        months=bank_inputs.months,
        opening_cash=bank_inputs.opening_cash,
        monthly_inflows=bank_inputs.monthly_inflows,
        monthly_outflows=bank_inputs.monthly_outflows,
        monthly_floor=bank_inputs.monthly_floor,
    )

    _diag(
        f"bank-account proof: opening={report.opening_cash} "
        f"min_balance={report.min_balance} "
        f"max_shortfall={report.max_shortfall} "
        f"is_solvent={report.is_solvent} "
        f"window=[period {co_period}, {stab_period}) "
        f"months={len(report.monthly)}"
    )

    # ── Stabilization-anchor validation (reserves-spec-align Slice 5d) ────
    # Per spec critique #4: the user anchors the Stabilization milestone
    # by hand. Reserve windows reference that anchor (IR up to it, OR
    # from it). If the user puts Stabilization BEFORE the operating
    # curves can actually carry DS (NOI < DS at the anchor), the IR
    # window ends prematurely and OR silently absorbs what should still
    # be IR coverage — the "no gap by construction" promise is defeated.
    # The validator computes the first operating-window period where
    # NOI >= DS (the curve-derived natural Stabilization point) and
    # compares it to the user-anchored stab_period.
    #   anchor earlier than curve  → "error"  (hard config issue)
    #   anchor later than curve    → "warning" (conservative; OR carries
    #                                more, deal still pencils)
    #   anchor matches curve       → None
    # The validator is purely informational on the proof row; it does
    # NOT block compute. The Underwriting render layer surfaces it as a
    # banner.
    stabilization_anchor = _validate_stabilization_anchor(
        cash_flow_rows=cash_flow_rows,
        co_period=co_period,
        stabilized_period=stab_period,
        payment_interval_months=payment_interval_months,
    )

    return {
        "opening_cash": str(report.opening_cash),
        "min_balance": str(report.min_balance),
        "min_balance_date": (
            report.min_balance_date.isoformat() if report.min_balance_date else None
        ),
        "max_shortfall": str(report.max_shortfall),
        "max_shortfall_date": (
            report.max_shortfall_date.isoformat() if report.max_shortfall_date else None
        ),
        "is_solvent": report.is_solvent,
        "co_period": co_period,
        "stabilized_period": stab_period,
        "months_simulated": len(report.monthly),
        "proof_start": proof_start,
        "stabilization_anchor": stabilization_anchor,
    }


def _validate_stabilization_anchor(
    *,
    cash_flow_rows: list,
    co_period: int,
    stabilized_period: int | None,
    payment_interval_months: int = 1,
) -> dict | None:
    """Compare the user-anchored Stabilization to the curve-derived one.

    Walks the cash-flow rows from ``co_period`` forward and finds the
    first month where ``NOI >= debt_service`` — the natural point at
    which the operating curves can carry the lender's debt service on
    their own (no reserve draw needed). The reserves-spec-align spec
    (§4 / critique #4) treats that month as the curve-derived
    Stabilization point.

    Outcomes:
      * ``status="error"``   user's Stabilization < curve-derived month
        (IR window ends too early; OR is being asked to carry what
        should still be IR coverage; the "no gap by construction"
        promise breaks).
      * ``status="warning"`` user's Stabilization > curve-derived month
        (conservative — OR carries more than necessary; deal still
        pencils but more equity is parked in reserves than required).
      * ``None``             anchors match (or the validator can't
        derive a curve-derived month — e.g. NOI never catches DS in
        the modeled window).
    """
    if not cash_flow_rows or stabilized_period is None:
        return None

    rows_by_period = {
        getattr(r, "period", None): r for r in cash_flow_rows
        if getattr(r, "period", None) is not None
    }
    if not rows_by_period:
        return None

    # First operating-window month where NOI >= DS. Loans paid less often
    # than monthly (``payment_interval_months`` > 1: quarterly / semi-annual
    # / annual) are compared on the NOI of the months the payment covers, so
    # a coupon month is not judged against one month of rent. Default
    # interval 1 → one month of NOI, exactly as before.
    curve_period: int | None = None
    _interval = max(1, int(payment_interval_months or 1))
    _sorted_periods = sorted(rows_by_period)
    _last_payment_idx: int | None = None
    for _idx, p in enumerate(_sorted_periods):
        row = rows_by_period[p]
        ds = Decimal(str(getattr(row, "debt_service", 0) or 0))
        if p < co_period or ds <= ZERO:
            # Before CO, or no DS this month (between payments, post-payoff,
            # or fully IR-funded) — not a comparison month.
            if ds > ZERO:
                _last_payment_idx = _idx
            continue
        _span = _interval
        if _last_payment_idx is not None:
            _span = min(_span, _idx - _last_payment_idx)
        _last_payment_idx = _idx
        _window_noi = sum(
            (Decimal(str(getattr(rows_by_period[_sorted_periods[j]], "noi", 0) or 0))
             for j in range(max(0, _idx - _span + 1), _idx + 1)),
            ZERO,
        )
        if _window_noi >= ds:
            curve_period = p
            break

    if curve_period is None:
        # NOI never catches DS in the modeled window — the deal itself
        # under-performs the debt; surface that as the proof's
        # is_solvent flag, not here.
        return None

    if curve_period == stabilized_period:
        return None

    if stabilized_period < curve_period:
        status = "error"
        message = (
            f"Stabilization anchored at period {stabilized_period} but "
            f"NOI does not cover DS until period {curve_period}. "
            f"Interest Reserve ends before lease-up can carry the debt; "
            f"Operating Reserve will absorb the gap. Move the "
            f"Stabilization milestone to period {curve_period} or later."
        )
    else:
        status = "warning"
        message = (
            f"Stabilization anchored at period {stabilized_period} but "
            f"NOI covered DS as early as period {curve_period}. "
            f"Operating Reserve will be sized for a longer pre-stab "
            f"runway than the operating curves require."
        )

    return {
        "status": status,
        "curve_derived_period": curve_period,
        "anchored_period": stabilized_period,
        "gap_months": stabilized_period - curve_period,
        "message": message,
    }


async def compute_cash_flows(
    deal_model_id: UUID | str,
    session: AsyncSession,
    *,
    construction_monthly: list | None = None,
) -> dict[str, Any]:
    """Compute and persist operational cash flows for every Project in a Scenario.

    Phase 2 refactor: loads the Scenario once, purges prior output rows once,
    then iterates ``sorted(scenario.projects, key=created_at)`` and delegates
    each project to ``_compute_project_cashflow``. For single-project scenarios
    (every production deal today) the loop runs exactly once and output is
    byte-identical to the pre-refactor engine.

    The function is idempotent for a given ``deal_model_id``: it deletes prior
    ``CashFlow`` / ``CashFlowLineItem`` / ``OperationalOutputs`` rows before
    re-running.

    Returns the last project's summary dict for backward-compat with single-
    project callers. The Underwriting rollup (``app/engines/underwriting.py``)
    aggregates across projects directly from the persisted per-project rows.
    """

    deal_uuid = UUID(str(deal_model_id))
    # Expire all cached ORM objects so _load_deal_model always reads fresh data.
    # The compute endpoint pre-loads Project in the same session; without
    # expire_all() the selectinload in _load_deal_model returns the cached
    # collection and misses any use_lines / expense_lines written earlier in
    # the same request cycle.
    session.expire_all()
    # A variable-rate loan pays its index (no higher than its cap) plus its
    # spread: written over the loan's own rate fields before anything reads them.
    await _apply_variable_rates(session, deal_uuid)
    deal_model = await _load_deal_model(session, deal_uuid)
    if deal_model is None:
        raise ValueError(f"Deal {deal_uuid} was not found")

    # Anchor-topological compute order: anchored projects run after the
    # project they reference. With zero ProjectAnchor rows (current prod)
    # this returns the same order as sorted-by-created_at. Cycles raise
    # AnchorCycleError.
    from app.engines.anchor_resolver import (
        ordered_projects as _ordered_projects,
        resolve_project_start_dates as _resolve_start_dates,
    )
    projects = await _ordered_projects(deal_model, session)
    if not projects:
        raise ValueError(f"Deal {deal_uuid} has no Project")

    # Phase 2d1: resolve per-project start-date overrides from the
    # ProjectAnchor chain. Empty dict for zero-anchor scenarios.
    start_overrides = await _resolve_start_dates(deal_model, session)

    # Per-project purge happens INSIDE _compute_project_cashflow, right after
    # prev_outputs is captured for DSCR convergence, so each iteration sees its
    # own prior NOI and wipes only its own rows (not a sibling's).
    # Skip projects with no OperationalInputs (e.g. orphan rows created when
    # a user clicks "Add Building" but the wizard doesn't seed inputs on the
    # new project). Without this guard the whole compute aborts and outputs
    # never write for the valid sibling project.
    projects = [p for p in projects if p.operational_inputs is not None]
    if not projects:
        raise ValueError(f"Deal {deal_uuid} has no Project with OperationalInputs")

    last_summary: dict[str, Any] = {}
    # Each property's results on every loan, kept as the loop goes: the next
    # property's pass writes over the same keys (app/engines/issue_summary.py).
    issue_results: dict[UUID, dict[str, dict]] = {}
    reserve_fund_moved = False
    try:
        for project in projects:
            last_summary = await _compute_project_cashflow(
                deal_model=deal_model,
                deal_uuid=deal_uuid,
                project=project,
                session=session,
                project_start_override=start_overrides.get(project.id),
                construction_monthly=construction_monthly,
            )
            reserve_fund_moved = bool(session.info.pop(_RESERVE_FUND_MOVED_KEY, None)) or reserve_fund_moved
            if len(projects) > 1:
                await _capture_issue_results(session, deal_uuid, project, issue_results)
    finally:
        _restore_leftover_cash_carry(session)
    if reserve_fund_moved:
        # A loan's reserve fund changed once the loan was sized: the loans
        # sized before it saw the old figure. Calculate runs another pass.
        last_summary["needs_recompute"] = True

    # Phase D: reconcile module.source["amount"] = Σ(junction.amount) across all projects.
    # For single-project scenarios this is a no-op. For shared sources spanning multiple
    # projects, each project auto-sizes its own junction amount independently; the module-
    # level record should reflect the total rather than the last project's amount.
    if len(projects) > 1:
        # A set-amount loan marked to pass on what its own property does not
        # need: its split between the properties is set here, for the next pass.
        if await _pass_extra_between_properties(session, deal_uuid, projects, issue_results):
            last_summary["needs_recompute"] = True
        await _reconcile_module_amounts_from_junctions(session, deal_uuid)
    await _write_issue_results(session, deal_uuid, issue_results)
    # The session does not flush on its own (autoflush is off) and the
    # waterfall, which Calculate runs next in the same transaction, reloads
    # every loan from the database: without this flush the two writes above
    # were thrown away there, and a shared loan kept the last property's
    # share as its amount instead of the sum (true of every live
    # several-property deal until Dec 2026).
    await session.flush()
    # Warnings for the tax rules on tax-exempt bonds, on the whole deal
    # (FOLLOWUPS 285 slice 10). An output only.
    await _write_tax_checks(session, deal_uuid, deal_model, projects)
    # What a variable-rate loan's cap protects against. An output only.
    await _write_variable_rate_results(session, deal_uuid)
    await session.flush()

    return last_summary


async def _compute_project_cashflow(
    *,
    deal_model: Scenario,
    deal_uuid: UUID,
    project: Project,
    session: AsyncSession,
    project_start_override: Any = None,
    construction_monthly: list | None = None,
) -> dict[str, Any]:
    """Compute and persist cash flows for a single Project within a Scenario.

    Writes fresh ``CashFlow`` / ``CashFlowLineItem`` / ``OperationalOutputs``
    rows scoped to ``project.id``. Caller (``compute_cash_flows``) is
    responsible for purging prior scenario-wide output rows once, before the
    per-project loop.
    """

    if project.operational_inputs is None:
        raise ValueError(
            f"Project {project.id} (scenario {deal_uuid}) is missing OperationalInputs"
        )

    inputs = project.operational_inputs
    streams = sorted(project.income_streams, key=lambda stream: stream.label.lower())
    expense_lines = sorted(project.expense_lines, key=lambda line: line.label.lower())
    refresh_percent_lines(streams, expense_lines)
    use_lines = list(project.use_lines)

    capital_modules = await _per_project_capital_modules(
        session, deal_uuid, project.id
    )
    _leftover_cash_carry_overlay(session, capital_modules)
    # The property's property tax lines: what it would pay, which sizes a
    # loan's tax escrow. When that escrow says the exemption reaches back to
    # closing (FOLLOWUPS 304) they are charged nowhere: not in the cash flow,
    # not in any NOI a loan is sized on.
    _tax_lines = [ln for ln in expense_lines if is_property_tax_label(ln.label)]
    # The exemption analysis values the tax the property would pay, so it
    # reads the lines before a no-tax loan takes them out.
    _expense_lines_with_tax = list(expense_lines)
    _own_tax = sum((_to_decimal(ln.annual_amount) for ln in _tax_lines
                    if _is_expense_line_active(ln, PeriodType.stabilized)), ZERO)
    # Only where a known exemption program runs in the property's city
    # (Steph 12-20, FOLLOWUPS 307): elsewhere the deal pays its tax.
    _no_tax_warning: str | None = None
    _tax_left_out = ZERO   # the share of the tax a no-tax loan took out (0 = none)
    if _tax_lines and _pays_no_property_tax(capital_modules):
        _covered, _place, _known = await _known_program_covers(session, deal_model, project)
        if _covered:
            _left_out = {id(ln) for ln in _tax_lines}
            _share = _no_tax_exempt_share(capital_modules)
            _tax_left_out = min(_share, Decimal("1"))
            if _share >= Decimal("1"):
                expense_lines = [ln for ln in expense_lines if id(ln) not in _left_out]
            else:
                # Only part of the tax is exempt (Steph 12-20): the rest is charged.
                expense_lines = [_ScaledTaxLine(ln, Decimal("1") - _share) if id(ln) in _left_out else ln
                                 for ln in expense_lines]
        else:
            _no_tax_warning = (
                f"No property tax exemption program is known in {_place}, so the deal pays its "
                "property tax and holds no tax escrow, even though a loan says the exemption reaches "
                "back to closing"
                + (f" (programs known: {', '.join(_known)})." if _known else ".")
            )

    # Build milestone_dates from ORM Milestone records, overlaying any stored in inputs
    orm_milestones = list((await session.execute(
        select(Milestone).where(Milestone.project_id == project.id)
    )).scalars())
    milestone_map = {m.id: m for m in orm_milestones}
    milestone_dates = _milestone_dates_from_orm(orm_milestones, milestone_map)
    # Stored inputs.milestone_dates overrides ORM-derived dates (manual overrides)
    if isinstance(inputs.milestone_dates, dict):
        milestone_dates.update(inputs.milestone_dates)
    # Phase 2d1: apply anchor-resolved start date if the scenario has one
    # for this project. Shift every phase-key date by (override - earliest
    # current date) so the internal chain timing is preserved but the whole
    # project starts at the resolved date. No-op when override is None.
    if project_start_override is not None and milestone_dates:
        from datetime import date as _date_cls
        def _parse(v):
            if isinstance(v, _date_cls):
                return v
            if isinstance(v, str):
                try:
                    return _date_cls.fromisoformat(v)
                except ValueError:
                    return None
            return None
        parsed: dict[str, _date_cls] = {}
        for k, v in milestone_dates.items():
            d = _parse(v)
            if d is not None:
                parsed[k] = d
        if parsed:
            earliest = min(parsed.values())
            delta = project_start_override - earliest
            if delta.days != 0:
                for k, d in parsed.items():
                    milestone_dates[k] = (d + delta).isoformat()
    has_lease_up_milestone = any(
        str(m.milestone_type) in ("operation_lease_up", MilestoneType.operation_lease_up)
        for m in orm_milestones
    )
    has_pre_development_milestone = any(
        str(m.milestone_type) in ("pre_development", MilestoneType.pre_development)
        for m in orm_milestones
    )
    has_construction_milestone = any(
        str(m.milestone_type) in ("construction", MilestoneType.construction)
        for m in orm_milestones
    )

    # Build phase plan first so auto-sizing knows construction duration for IO budgeting
    phases = _build_phase_plan(
        _project_type_name(deal_model.project_type),
        inputs,
        milestone_dates=milestone_dates,
        has_lease_up_milestone=has_lease_up_milestone,
        has_pre_development_milestone=has_pre_development_milestone,
        has_construction_milestone=has_construction_milestone,
        capital_modules=capital_modules,
        orm_milestones=orm_milestones,
    )
    # Linked loans (FOLLOWUPS 250 E): plan the issue before sizing.
    _linked_loans_overlay(session, capital_modules, phases)
    # A junior's fee that steps on calendar years needs the loan's first
    # month on the calendar (FOLLOWUPS 405b).
    _write_leftover_first_months(capital_modules, phases, milestone_dates)

    # Affordable units for a property tax exemption (FOLLOWUPS 273): the
    # best mix is always computed (reported on the Property tab); it changes
    # the cash flow only when the project's toggle is on.
    _aff_analysis, _aff_plan = await _affordable_overlay(
        session=session, deal_model=deal_model, inputs=inputs, project=project,
        streams=streams, expense_lines=_expense_lines_with_tax, phases=phases,
        milestone_dates=milestone_dates, tax_left_out=_tax_left_out,
    )
    if _no_tax_warning and _aff_analysis is not None:
        _aff_analysis.setdefault("warnings", []).insert(0, _no_tax_warning)

    # Look up previously computed NOI so auto-sizing uses the accurate value.
    # The estimate from _estimate_stabilized_noi_monthly misses escalation
    # carry-in and capex reserve, causing the DSCR cap to fire at the wrong
    # level. Scope by project_id now that a scenario can carry N output rows
    # (one per project) — each project's DSCR convergence reads only its own
    # prior NOI.
    #
    # Note: the outer compute_cash_flows wrapper purges ALL scenario outputs
    # once before the per-project loop, so within a single compute invocation
    # prev_outputs is None on every iteration. The prev row only survives
    # across separate compute calls, which is when convergence matters.
    prev_outputs = (await session.execute(
        select(OperationalOutputs).where(
            OperationalOutputs.scenario_id == deal_uuid,
            OperationalOutputs.project_id == project.id,
        )
    )).scalar_one_or_none()
    prev_noi_stabilized = _to_decimal(prev_outputs.noi_stabilized) if prev_outputs else None

    # Capture prior iteration's waterfall-driven deferred Dev Fee paydowns so
    # the bank-account proof sees them as outflows from the operating account.
    # Pre-reserves-spec-align, the proof's max_shortfall fed into a Cash Flow
    # Support Reserve UseLine; that helper was removed in Slice 5b — ODR
    # (Slice 4) is the engine's first-class home for the operating shortfall,
    # and the proof is now validation-only.
    prev_dev_fee_paydowns: dict[int, Decimal] = {}
    if prev_outputs is not None:
        _series = prev_outputs.dev_fee_balance_series or {}
        for _row in _series.get("periods", []) or []:
            try:
                _amt = Decimal(str(_row.get("paydown_from_waterfall", "0")))
            except (InvalidOperation, ValueError, TypeError):
                continue
            if _amt > ZERO:
                prev_dev_fee_paydowns[int(_row["period"])] = _amt

    # Flush any pending (unflushed) ORM objects from a prior compute pass
    # before the bulk DELETE runs.  With autoflush=False, session.add_all()
    # rows from a previous pass remain PENDING and are NOT evicted by
    # synchronize_session="evaluate" — they would survive the DELETE and be
    # committed alongside the new pass, producing mixed-pass data in the DB.
    # Flushing here ensures all prior-pass rows are written then immediately
    # deleted, so only the current pass commits.
    await session.flush()

    # Now safe to wipe this project's prior rows — prev_outputs is captured.
    await _purge_project_outputs(session, deal_uuid, project.id)

    income_mode: str = (deal_model.income_mode or "revenue_opex")

    # Recompute auto Developer Fee Use Line BEFORE debt sizing so total Uses
    # reflect the current % × basis. Mutates use_lines in place and flushes.
    # Pass capital_modules + org + milestone_dates so the multi-source binding
    # context (per-Source allowances, funded/deferred split, release schedule,
    # structural diff) is populated for the explainer modal. Legacy behavior
    # is preserved when no Vehicle has fee_terms set.
    from app.engines.dev_fee import recompute_auto_dev_fee
    await recompute_auto_dev_fee(
        use_lines,
        inputs,
        session,
        modules=capital_modules,
        milestone_dates=milestone_dates,
        org_id=getattr(deal_model, "org_id", None),
    )

    # Resolve grant caps (source.maximum) into actual source.amount based on
    # per-Use eligibility. Must run BEFORE _auto_size_debt_modules so the
    # gap-fill solver reads the capped grant contribution.
    from app.engines.grant_caps import resolve_grant_caps
    await resolve_grant_caps(capital_modules, use_lines, session)

    # Coverage tested over the projection (FOLLOWUPS 250 C): when any loan
    # tests every loan year, project NOI month by month first. NOI does not
    # depend on debt, so a debt-free pass of the same period function gives
    # the exact NOI the cash flow will show.
    _noi_by_period: list[Decimal] | None = None
    if any(
        _dscr_test_every_year(m) or _refi_test_for(m) is not None
        or _stack_tests_for(m) is not None or _conversion_for(m) is not None
        for m in capital_modules if _is_debt_cm(m)
    ):
        _noi_by_period = _project_noi_by_period(
            deal_uuid=deal_uuid, project_id=project.id, phases=phases, inputs=inputs,
            streams=streams, expense_lines=expense_lines, income_mode=income_mode,
            affordable=_aff_plan,
        )

    # Fixed loans stated as a percent of the purchase price (FOLLOWUPS 285).
    _resolve_price_pct_amounts(capital_modules, use_lines)
    # Each loan's own reserve fund, as a cost the sources must raise
    # (FOLLOWUPS 290). Written again inside the sizer once the loans are sized.
    session.info.pop(_RESERVE_FUND_MOVED_KEY, None)
    await _write_reserve_fund_lines(session, capital_modules, use_lines, project.id, phases)
    # A tax escrow raised with a loan until the tax exemption is granted
    # (FOLLOWUPS 285). Its size does not follow the loan's, so once is enough.
    # Where no known program covers the city the deal is charged its tax
    # and raises no tax escrow at all (FOLLOWUPS 324 ruling 6, Steph 12-22).
    await _write_tax_escrow_lines(session, capital_modules, use_lines, project.id, own_tax=_own_tax,
                                  charged=_no_tax_warning is not None)
    # A converting loan's fees for its pre-funded months, a cost at closing
    # (FOLLOWUPS 285 area 10). Written again once the loans are sized.
    await _write_prefunded_fee_lines(session, capital_modules, use_lines, project.id, phases)
    # The rate cap a variable-rate loan buys at closing (slice 10). Written
    # again once the loans are sized.
    await _write_rate_cap_lines(session, capital_modules, use_lines, project.id)
    session.info.pop(_RESERVE_FUND_MOVED_KEY, None)
    # The replacement reserve's opening deposit, a cost at closing.
    await _write_reserve_opening_line(session, inputs, use_lines, project.id)

    # Reserves held with a junior loan whose earnings the scheduled loans'
    # coverage counts (FOLLOWUPS 405b): added to the NOI every coverage
    # figure and the coverage sizing use. None of them: nothing changes.
    _cov_earnings = _coverage_earnings_by_period(
        capital_modules, phases,
        await _loan_shares(session, {
            m.id: m for m in capital_modules
            if _is_debt_cm(m) and (_held_reserves(m.source) or _NO_HELD).counts_in_coverage
        }, project.id),
    )
    _cov_earnings_annual = ZERO
    _noi_plain = _noi_by_period
    if _cov_earnings is not None:
        _cov_earnings_annual = _coverage_earnings_annual(_cov_earnings, phases)
        if _noi_by_period is not None:
            _noi_by_period = [n + _cov_earnings[i] if i < len(_cov_earnings) else n
                              for i, n in enumerate(_noi_by_period)]

    # Pre-size any auto_size=True debt modules before computing debt service
    await _auto_size_debt_modules(
        capital_modules, inputs, streams, expense_lines, use_lines, phases, session,
        prev_noi_stabilized=prev_noi_stabilized,
        income_mode=income_mode,
        noi_by_period=_noi_by_period,
        coverage_earnings_annual=_cov_earnings_annual,
    )
    # Linked loans: re-plan the issue on the sized amounts. The plan's shape
    # (the largest year, which sizes the reserve and the loan) moves with the
    # members' amounts, so size again on the new plan until it settles.
    for _pass in range(3):
        _before = _linked_factors(capital_modules)
        _linked_loans_overlay(session, capital_modules, phases)
        if not _before or _linked_factors(capital_modules) == _before or _pass == 2:
            break
        await _auto_size_debt_modules(
            capital_modules, inputs, streams, expense_lines, use_lines, phases, session,
            prev_noi_stabilized=prev_noi_stabilized,
            income_mode=income_mode,
            noi_by_period=_noi_by_period,
            coverage_earnings_annual=_cov_earnings_annual,
        )
    if _noi_by_period is not None:
        _write_coverage_by_year(capital_modules, _noi_by_period, phases, inputs)
    # Can each loan be refinanced when its lender's commitment ends (FOLLOWUPS 285)?
    # (A future lender's test: on NOI alone, the reserves' earnings left out.)
    _write_refi_tests(capital_modules, _noi_plain, phases, inputs)
    # Does each converting loan pass its permanent lender's test (area 10)?
    _write_conversion_tests(capital_modules, _noi_plain, phases, inputs)
    # Checks across all the loans together (FOLLOWUPS 285 slice 6); the
    # value is taken from NOI alone.
    _write_stack_tests(capital_modules, _noi_by_period, phases, inputs, use_lines,
                       value_noi_by_period=_noi_plain)

    # After debt sizing, auto-size any DDF module with auto_size=True.
    # DDF is always last-resort: fills residual gap after all other sources.
    _auto_size_ddf_module(capital_modules, use_lines)
    # What each loan costs over its full term (FOLLOWUPS 250 G).
    _write_loan_costs(capital_modules, use_lines, phases)

    # Flush auto-sized module.source changes (held as ORM-dirty in memory) so
    # downstream raw-SQL reads see the auto-sized amounts. The earlier bulk
    # sa_update path was replaced by ORM dirty tracking to avoid MissingGreenlet
    # from expired JSONB attrs on in-session CapitalModule rows.
    await session.flush()

    # Phase 2c1: sync the auto-sized amount back onto the per-project junction
    # row so the Coverage modal reflects the current computed amount and so
    # subsequent per-project compute iterations on a shared Source read an
    # up-to-date junction. No-op for single-project scenarios where
    # junction.amount == source.amount pre- and post-compute.
    await _sync_junction_amounts_after_compute(
        session, deal_uuid, project.id, capital_modules
    )

    # Build milestone month map once for carry schedule resolution.
    _milestone_month_map = _build_milestone_month_map(phases)

    # Identify modules with a carry schedule so they can be excluded from the
    # two-phase DS constants and handled per-period instead.
    _schedule_module_ids = _schedule_loan_ids(capital_modules, phases)

    construction_debt_monthly = _sum_debt_service(
        capital_modules, is_construction=True, exclude_ids=_schedule_module_ids
    )
    operation_debt_monthly = _sum_debt_service(
        capital_modules, is_construction=False, exclude_ids=_schedule_module_ids
    )

    # Pre-compute per-absolute-month DS for schedule-based modules.
    _schedule_period_ds = _schedule_ds_by_month(
        capital_modules, _schedule_module_ids, phases, _milestone_month_map
    )

    # Annual fees charged on loan balances (FOLLOWUPS 285): paid with debt
    # service in the months each loan makes payments. Empty for a deal whose
    # loans carry no fees.
    _loan_fee_items = _loan_fee_items_by_month(capital_modules, phases, _milestone_month_map)

    # ── Refi net proceeds computation ────────────────────────────────────────
    # When a perm module takes out a bridge (construction_retirement tagged),
    # compute net refi proceeds: perm_amount − bridge_balloon − prepay − financing_costs.
    # Positive surplus = cash to equity; negative = equity call needed.
    # Injected as a capital event line item at the first period of the perm's active phase.
    _refi_event: dict[str, Any] | None = None
    for cm in capital_modules:
        src = cm.source or {}
        if not src.get("construction_retirement"):
            continue
        perm_amount = _to_decimal(src.get("amount"))
        retirement_amount = _to_decimal(src.get("construction_retirement"))
        # Find the bridge module to compute balloon balance
        bridge = next(
            (m for m in capital_modules if (m.source or {}).get("is_bridge")),
            None,
        )
        bridge_balloon = retirement_amount  # default: full payoff
        prepay_penalty = ZERO
        if bridge is not None:
            b_src = bridge.source or {}
            b_carry = bridge.carry or {}
            b_rate = b_src.get("interest_rate_pct") or b_carry.get("io_rate_pct")
            b_amort = int(b_src.get("amort_term_years") or 30)
            # Count months the bridge was active (pre-op phases)
            b_months = sum(
                p.months for p in phases
                if p.period_type in _CONSTRUCTION_PERIOD_TYPES
            )
            b_io_months = int((b_carry.get("io_period_months") or 0))
            bridge_balloon = _balloon_balance(
                retirement_amount, b_rate, b_amort, b_months, io_months=b_io_months,
            )
            # Prepay penalty on bridge
            ppct = _to_decimal(b_src.get("prepay_penalty_pct"))
            if ppct > ZERO:
                prepay_penalty = _q(bridge_balloon * ppct / HUNDRED)
        # Total Finance Costs for the perm loan — per-module rate (source.finance_cost_pct)
        # with fallback to DEFAULT_FINANCE_COST_PCT. ``cm`` here is the perm module.
        perm_financing_costs = _q(perm_amount * (_resolve_fc_rate(cm) + _resolve_oid_rate(cm)))
        net_refi = _q(perm_amount - bridge_balloon - prepay_penalty - perm_financing_costs)
        _refi_event = {
            "perm_amount": perm_amount,
            "bridge_balloon": bridge_balloon,
            "prepay_penalty": prepay_penalty,
            "financing_costs": perm_financing_costs,
            "net_proceeds": net_refi,
            "perm_active_phase_start": str(getattr(cm, "active_phase_start", "") or ""),
        }
        break  # only one perm takeout per deal

    # ── Float-earnings on Day-1 draws ────────────────────────────────────
    # Treasury yield income on parent sources that draw 100% at start
    # (typically tax-exempt construction bonds). Computed AFTER auto-sizing
    # so reserves (IR / OR / LUR / CFSR) stay sized as if this float income
    # doesn't exist — see docs/feature-plans/interest-earned-on-day-1-draws.md
    # for the conservative reserve invariant.
    from app.engines.float_earnings import compute_scenario_float_earnings
    from app.engines.debt_paydown import resolve_milestone_period

    _float_constr_months = sum(
        p.months for p in phases if p.period_type in _CONSTRUCTION_PERIOD_TYPES
    )
    _float_results = compute_scenario_float_earnings(
        capital_modules=capital_modules,
        milestones=orm_milestones,
        construction_months=_float_constr_months,
    )
    _float_warnings: list[str] = [w for r in _float_results for w in r.warnings]

    # Pre-resolve found-money firing periods once so the per-month loop only
    # does dict lookups. All float earnings route to the GP/LP waterfall as
    # a lump sum at the waterfall_milestone_id period.
    _found_money_period_to_source_idx: dict[int, list[int]] = {}
    for _fr_idx, _fr in enumerate(_float_results):
        if _fr.total_earnings <= ZERO or _fr.waterfall_milestone_id is None:
            continue
        _fm_period = resolve_milestone_period(
            milestone_id=_fr.waterfall_milestone_id,
            milestone_map=milestone_map,
            milestone_month_map=_milestone_month_map,
        )
        if _fm_period is None:
            continue
        _found_money_period_to_source_idx.setdefault(_fm_period, []).append(_fr_idx)


    # Output purge happens once at the outer compute_cash_flows wrapper
    # before the per-project loop — not per-project here.
    cash_flow_rows: list[CashFlow] = []
    line_item_rows: list[CashFlowLineItem] = []
    net_cash_flow_series: list[Decimal] = []
    # Loan-driven cash already inside NCF (refi net proceeds +, exit prepay
    # penalties −), per period — taken back out of the unlevered series.
    _financing_series: list[Decimal] = []
    _period_financing = ZERO
    _exit_series_idx: int | None = None
    _payoff_fractions: dict = {}
    draw_event_rows: list[CapitalDrawEvent] = []

    # Phase E: start at zero. Capital draws flow in period-by-period as uses fire.
    # Per-period draw inflows replace the old total_sources lump pre-seed.
    cumulative_cash_flow = ZERO
    stabilized_noi_monthly: Decimal | None = None
    period = 0
    _operating_reserve_seeded = False
    _refi_injected = False

    # Resolve operating reserve amount once — used to reset capital balance at
    # start of first operational phase so the invariant holds:
    #   Capital Balance[first stab month] = reserve + min(0, NCF)
    _or_earn_rate = _to_decimal(getattr(inputs, "operation_reserve_earnings_rate_pct", None) or 0)
    # At most the bonds' arbitrage yield when ticked (FOLLOWUPS 250 leftover
    # 3). source.loan_cost was written above (_write_loan_costs) this pass.
    _or_yield_cap = (
        _reserve_earnings_yield_cap(capital_modules)
        if _or_earn_rate > ZERO and getattr(inputs, "operation_reserve_earnings_yield_capped", False)
        else None
    )
    if _or_yield_cap is not None:
        _or_earn_rate = max(ZERO, min(_or_earn_rate, _or_yield_cap))
    _op_reserve_amount = next(
        (_to_decimal(ul.amount) for ul in use_lines
         if getattr(ul, "label", "") == "Operating Reserve"),
        ZERO,
    )

    # Compute the period index of the first stabilized month.  NOI-mode
    # escalation anchors here so "Stabilized NOI" input means "NOI at year 1
    # of stabilization" (the underwriting convention) — not "NOI at deal
    # close".  Without this anchor, escalation from deal month 0 lifts the
    # display NOI above the sizing NOI, preventing DSCR convergence to the
    # minimum in dscr_capped / dual_constraint modes.
    _first_stab_period = 0
    _accum = 0
    for _p in phases:
        if _p.period_type == PeriodType.stabilized:
            _first_stab_period = _accum
            break
        _accum += _p.months

    # Phase B: pre-compute milestone FK overrides for UseLines that have
    # active_from_milestone_id set. Built once before the phase loop so
    # milestone resolution doesn't repeat per-period.
    _ul_phase_overrides = _build_use_line_phase_overrides(
        use_lines, milestone_map, phases
    )
    _ul_spread_months, _ul_spread_last_phase = _build_use_line_spread_months(
        use_lines, _ul_phase_overrides, phases
    )

    # Pre-compute monthly interest for IR-carry loans that extend through lease-up.
    # Passed to _compute_period so income covers interest in those months rather
    # than sending it to equity while the IR pool draws separately.
    # Bonds issued in full at closing (a loan marked reserve_returned_at_payoff)
    # cannot take a paydown, and their pre-funded interest is set aside in
    # cash at closing: lease-up income stays in the cash flow, no sweep.
    _ir_lease_up_monthly = (
        ZERO if _reserve_holding_loan(capital_modules) is not None
        else _sum_ir_lease_up_interest(capital_modules, phases)
    )

    # Reserve labels already drawn — prevents re-firing when a use_line's phase
    # maps to multiple period_types (e.g. "operation" → lease_up + stabilized).
    _drawn_reserve_labels: set[str] = set()

    for phase in phases:
        for month_index in range(phase.months):
            period_result = _compute_period(
                deal_model_id=deal_uuid,
                project_id=project.id,
                period=period,
                phase=phase,
                month_index=month_index,
                inputs=inputs,
                streams=streams,
                expense_lines=expense_lines,
                use_lines=use_lines,
                stabilized_noi_monthly=stabilized_noi_monthly,
                construction_debt_monthly=construction_debt_monthly,
                operation_debt_monthly=operation_debt_monthly,
                schedule_debt_monthly=_schedule_period_ds.get(period, ZERO),
                loan_fees=_loan_fee_items.get(period, ()),
                income_mode=income_mode,
                first_stab_period=_first_stab_period,
                use_line_phase_overrides=_ul_phase_overrides,
                use_line_spread_months=_ul_spread_months,
                use_line_spread_last_phase=_ul_spread_last_phase,
                ir_lease_up_interest=_ir_lease_up_monthly,
                affordable=_aff_plan,
            )

            if phase.period_type == PeriodType.stabilized and stabilized_noi_monthly is None:
                stabilized_noi_monthly = period_result["noi"]

            # ── Inject refi net proceeds at the first month of perm's active phase ─
            if _refi_event and not _refi_injected and month_index == 0:
                _refi_phase_key = _refi_event["perm_active_phase_start"]
                # "construction" as an active-phase key matches any of the
                # construction-type period types (real construction, renovation,
                # or conversion) — which one fires depends on the deal type.
                _construction_periods = {
                    PeriodType.construction, PeriodType.minor_renovation,
                    PeriodType.major_renovation, PeriodType.conversion,
                }
                if phase.period_type.value == _refi_phase_key or (
                    _refi_phase_key in ("operation_stabilized", "stabilized")
                    and phase.period_type == PeriodType.stabilized
                ) or (
                    _refi_phase_key in ("operation_lease_up", "lease_up")
                    and phase.period_type == PeriodType.lease_up
                ) or (
                    _refi_phase_key == "construction"
                    and phase.period_type in _construction_periods
                ):
                    _net = _refi_event["net_proceeds"]
                    _refi_items = [
                        _expense_line_item(
                            deal_uuid, period,
                            LineItemCategory.capital_event,
                            "Refi — Bridge Payoff",
                            _refi_event["bridge_balloon"],
                            {"phase": phase.period_type.value, "direction": "outflow",
                             "detail": "balloon_balance"},
                        ),
                    ]
                    if _refi_event["prepay_penalty"] > ZERO:
                        _refi_items.append(_expense_line_item(
                            deal_uuid, period,
                            LineItemCategory.capital_event,
                            "Refi — Prepay Penalty",
                            _refi_event["prepay_penalty"],
                            {"phase": phase.period_type.value, "direction": "outflow"},
                        ))
                    if _refi_event["financing_costs"] > ZERO:
                        _refi_items.append(_expense_line_item(
                            deal_uuid, period,
                            LineItemCategory.capital_event,
                            "Refi — Financing Costs",
                            _refi_event["financing_costs"],
                            {"phase": phase.period_type.value, "direction": "outflow"},
                        ))
                    if _net > ZERO:
                        _refi_items.append(_expense_line_item(
                            deal_uuid, period,
                            LineItemCategory.capital_event,
                            "Refi — Net Proceeds to Equity",
                            _net,
                            {"phase": phase.period_type.value, "direction": "inflow",
                             "detail": "net_refi_proceeds"},
                        ))
                    elif _net < ZERO:
                        _refi_items.append(_expense_line_item(
                            deal_uuid, period,
                            LineItemCategory.capital_event,
                            "Refi — Equity Call (Shortfall)",
                            abs(_net),
                            {"phase": phase.period_type.value, "direction": "outflow",
                             "detail": "refi_shortfall"},
                        ))
                    period_result["line_items"].extend(_refi_items)
                    # Adjust net cash flow for the refi event
                    period_result["net_cash_flow"] = _q(
                        period_result["net_cash_flow"] + _net
                    )
                    _period_financing += _net
                    _refi_injected = True


            # ── Inject found-money events into the waterfall ─────────────
            # Float earnings hit the GP/LP waterfall as a lump sum at the
            # waterfall_milestone_id period. The waterfall adds them to
            # distributable cash and distributes through normal tier order.
            if period in _found_money_period_to_source_idx:
                for _fr_idx in _found_money_period_to_source_idx[period]:
                    _fr_fm = _float_results[_fr_idx]
                    _fm_amt = _fr_fm.total_earnings
                    if _fm_amt <= ZERO:
                        continue
                    period_result["line_items"].append(_expense_line_item(
                        deal_uuid, period,
                        LineItemCategory.capital_event,
                        f"Found Money → Waterfall ({_fr_fm.float_source_id!s:.8}…)",
                        _fm_amt,
                        {"phase": phase.period_type.value,
                         "direction": "informational",
                         "detail": "found_money",
                         "float_source_id": str(_fr_fm.float_source_id),
                         "parent_module_id":
                             str(_fr_fm.parent_module_id)
                             if _fr_fm.parent_module_id else None},
                    ))

            # ── Inject prepay penalties at exit ───────────��────────────────
            if phase.period_type == PeriodType.exit and month_index == 0:
                for _pp_cm in capital_modules:
                    _pp_src = _pp_cm.source or {}
                    _pp_pct = _to_decimal(_pp_src.get("prepay_penalty_pct"))
                    if _pp_pct <= ZERO or _pp_src.get("is_bridge"):
                        continue
                    if _replacement_for(_pp_cm) is not None:
                        continue  # the loan this penalty belonged to is gone by the sale
                    _pp_amt = _to_decimal(_pp_src.get("amount"))
                    # Voluntary float-earnings paydowns reduce the effective
                    # principal driving the balloon and prepay calc. The cash
                    if _pp_amt <= ZERO:
                        continue
                    _pp_carry = _pp_cm.carry or {}
                    _pp_rate = _pp_src.get("interest_rate_pct") or _pp_carry.get("io_rate_pct")
                    _pp_amort = int(_pp_src.get("amort_term_years") or 30)
                    _pp_io = int((_pp_carry.get("io_period_months") or 0))
                    # Months paid by the sale: every month, the sale month
                    # included (it operates and pays; FOLLOWUPS 324 ruling 2).
                    _pp_months = sum(p.months for p in phases)
                    _pp_bal = _custom_payment_balance(
                        _pp_cm, phases, _pp_months - _loan_start_abs_month(_pp_cm, phases)
                    )
                    if _pp_bal is None:
                        _pp_bal = _balloon_balance(_pp_amt, _pp_rate, _pp_amort, _pp_months, io_months=_pp_io)
                    _pp_cost = _q(_pp_bal * _pp_pct / HUNDRED)
                    if _pp_cost > ZERO:
                        period_result["line_items"].append(_expense_line_item(
                            deal_uuid, period,
                            LineItemCategory.capital_event,
                            f"Prepay Penalty — {getattr(_pp_cm, 'label', 'Debt')}",
                            _pp_cost,
                            {"phase": "exit", "direction": "outflow",
                             "prepay_penalty_pct": float(_pp_pct),
                             "balloon_balance": float(_pp_bal)},
                        ))
                        period_result["net_cash_flow"] = _q(
                            period_result["net_cash_flow"] - _pp_cost
                        )
                        _period_financing -= _pp_cost
                # Loan payoff balances at sale (informational: NCF keeps the
                # gross sale; the levered series and the waterfall's debt
                # tiers repay these).
                _exit_series_idx = len(net_cash_flow_series)
                for _po_cm in capital_modules:
                    _po_fracs = _loan_payoff_fractions(_po_cm, phases)
                    if _po_fracs is None:
                        continue
                    _po_frac, _po_by_period = _po_fracs
                    _payoff_fractions[_po_cm.id] = _po_frac
                    _po_amt = _to_decimal((_po_cm.source or {}).get("amount"))
                    period_result["line_items"].append(_expense_line_item(
                        deal_uuid, period,
                        LineItemCategory.capital_event,
                        f"{PAYOFF_LABEL_PREFIX}{getattr(_po_cm, 'label', 'Debt')}",
                        _q(_po_amt * _po_frac),
                        {"phase": "exit", "direction": "informational",
                         "detail": "loan_payoff_balance",
                         "capital_module_id": str(_po_cm.id),
                         "principal": str(_po_amt),
                         "payoff_fraction": float(_po_frac),
                         "payoff_fraction_by_period": _po_by_period},
                    ))

            # Phase E: per-period draw inflow — capital arrives as uses fire.
            # BALANCE_ONLY reserves injected as lump at phase start (month_index==0).
            # Non-BALANCE_ONLY uses draw matching inflow same period (net zero to balance).
            _draw = compute_period_draw_inflow(
                phase=phase,
                month_index=month_index,
                use_lines=use_lines,
                use_line_phase_overrides=_ul_phase_overrides,
                balance_only_labels=_BALANCE_ONLY_LABELS,
                use_line_phase_map=_USE_LINE_PHASE_MAP,
                already_drawn_reserves=_drawn_reserve_labels,
                use_line_spread_months=_ul_spread_months,
                use_line_spread_last_phase=_ul_spread_last_phase,
            )
            if month_index == 0:
                for _rul in use_lines:
                    _rlbl = getattr(_rul, "label", "")
                    if _rlbl not in _BALANCE_ONLY_LABELS or _rlbl in _drawn_reserve_labels:
                        continue
                    _rpt = (
                        (_ul_phase_overrides or {}).get(_rul.id)
                        or _USE_LINE_PHASE_MAP.get(
                            str(getattr(_rul, "phase", "") or "").replace("UseLinePhase.", ""),
                            set(),
                        )
                    )
                    if phase.period_type in _rpt:
                        _drawn_reserve_labels.add(_rlbl)
            if _draw > ZERO:
                _reason = (
                    DrawAllocationReason.acquisition
                    if phase.period_type == PeriodType.acquisition
                    else DrawAllocationReason.reserve_prefund
                    if month_index == 0
                    else DrawAllocationReason.period_funding
                )
                # Primary funding module: highest-priority eligible module for this
                # period (permissive — all modules eligible until eligibility configured).
                _routed = _route_use_to_sources(
                    _SN(eligible_module_ids=[], cost_category=""),
                    capital_modules,
                )
                _primary_mod_id = _routed[0].id if _routed else None
                draw_event_rows.append(CapitalDrawEvent(
                    scenario_id=deal_uuid,
                    project_id=project.id,
                    period=period,
                    period_type=phase.period_type.value,
                    amount=_q(_draw),
                    allocation_reason=_reason,
                    module_id=_primary_mod_id,
                ))

            # Cumulative cash balance:
            #   Phase E: add draw inflow first (reserves pre-fund at phase start,
            #     non-BALANCE_ONLY uses cancel with capital_outflow in NCF).
            #   First stabilized period: reset to the operating reserve.  The debt is
            #     sized so that cash flows through lease-up land exactly at the reserve
            #     amount when stabilization begins.
            #   Post-seed (stabilized): positive NCF is distributable profit — do NOT
            #     add to balance.  Negative NCF drains the reserve — DO subtract.
            _is_stabilized = phase.period_type == PeriodType.stabilized
            # Reserve earnings (FOLLOWUPS 250 B): once the Operating Reserve
            # is seeded, its balance earns the input rate, paid into the
            # month's cash flow (a bond DSRF's earnings credited against debt
            # service). Not NOI and not debt service, so DSCR is untouched.
            # The sale month is the hold's last month and earns too
            # (FOLLOWUPS 324 ruling 2).
            if _or_earn_rate > ZERO and _operating_reserve_seeded:
                _res_bal = min(max(cumulative_cash_flow, ZERO), _op_reserve_amount)
                _res_earn = _q(_res_bal * _or_earn_rate / HUNDRED / Decimal("12"))
                if _res_earn > ZERO:
                    period_result["line_items"].append(_expense_line_item(
                        deal_uuid, period, LineItemCategory.capital_event,
                        "Reserve Interest Earnings", _res_earn,
                        {"phase": phase.period_type.value, "direction": "inflow",
                         "detail": "reserve_earnings",
                         "earnings_rate_pct": float(_or_earn_rate),
                         **({"yield_cap_pct": float(_or_yield_cap)}
                            if _or_yield_cap is not None else {})},
                    ))
                    period_result["net_cash_flow"] = _q(period_result["net_cash_flow"] + _res_earn)
            _ncf = period_result["net_cash_flow"]
            cumulative_cash_flow += _draw
            if _is_stabilized and not _operating_reserve_seeded:
                cumulative_cash_flow = _op_reserve_amount
                _operating_reserve_seeded = True
            elif _operating_reserve_seeded:
                # Post-seed: only drain on negative NCF
                if _ncf < 0:
                    cumulative_cash_flow += _ncf
            else:
                # Pre-stabilized (acquisition, construction, lease-up): accumulate all NCF
                cumulative_cash_flow += _ncf
            cash_flow_rows.append(
                CashFlow(
                    scenario_id=deal_uuid,
                    project_id=project.id,
                    period=period,
                    period_type=phase.period_type,
                    gross_revenue=_q(period_result["gross_revenue"]),
                    vacancy_loss=_q(period_result["vacancy_loss"]),
                    effective_gross_income=_q(period_result["effective_gross_income"]),
                    operating_expenses=_q(period_result["operating_expenses"]),
                    capex_reserve=_q(period_result["capex_reserve"]),
                    noi=_q(period_result["noi"]),
                    debt_service=_q(period_result["debt_service"]),
                    net_cash_flow=_q(period_result["net_cash_flow"]),
                    cumulative_cash_flow=_q(cumulative_cash_flow),
                )
            )
            line_item_rows.extend(period_result["line_items"])
            net_cash_flow_series.append(_q(period_result["net_cash_flow"]))
            _financing_series.append(_period_financing)
            _period_financing = ZERO
            period += 1

    # Phase E: bulk-insert draw events for this project (prior rows purged above
    # at the compute_cash_flows level alongside CashFlow / CashFlowLineItem).
    if draw_event_rows:
        session.add_all(draw_event_rows)

    total_project_cost = _calculate_total_project_cost(line_item_rows)
    # A reserve held with a loan and handed back when it is paid off
    # (FOLLOWUPS 285). After the cost total above, so the deposit is not
    # counted as spending.
    _hold_reserve_until_payoff(
        deal_uuid, capital_modules, use_lines, cash_flow_rows,
        net_cash_flow_series, line_item_rows, phases,
    )
    # Each loan's own reserve fund comes back when that loan is paid off
    # (FOLLOWUPS 290). The deposit itself is the fund's cost line, above.
    _release_reserve_funds(
        deal_uuid, capital_modules, use_lines, cash_flow_rows,
        net_cash_flow_series, line_item_rows, phases,
    )
    # Reserves held with a junior loan earn interest until it is paid off
    # and may come back then (FOLLOWUPS 401).
    _book_held_reserves(
        deal_uuid, capital_modules, cash_flow_rows, net_cash_flow_series, line_item_rows, phases,
        await _loan_shares(session, {
            m.id: m for m in capital_modules if _is_debt_cm(m) and _held_reserves(m.source)
        }, project.id),
    )
    # A tax escrow comes back when the exemption is granted, at the latest
    # when its loan is paid off (FOLLOWUPS 285).
    _release_tax_escrows(
        deal_uuid, capital_modules, use_lines, cash_flow_rows,
        net_cash_flow_series, line_item_rows, phases,
    )
    # What a variable-rate loan's rate cap escrow still holds comes back
    # when the loan is paid off (FOLLOWUPS 285 slice 10).
    _release_cap_escrows(
        deal_uuid, capital_modules, cash_flow_rows, net_cash_flow_series, line_item_rows, phases,
    )
    # A loan replaced when its lender's commitment ends (FOLLOWUPS 285): what
    # is paid down and what the new loan costs go out in that month.
    _book_loan_replacements(
        deal_uuid, capital_modules, cash_flow_rows, net_cash_flow_series, line_item_rows, phases,
    )
    # A loan paid down when it converts (FOLLOWUPS 285 area 10): the cash
    # goes out in that month.
    _book_conversion_pay_downs(
        deal_uuid, capital_modules, cash_flow_rows, net_cash_flow_series, line_item_rows, phases,
    )
    # The replacement reserve as an account: planned capital items are paid
    # from its balance and what is left returns with the sale (FOLLOWUPS 290).
    _reserve_account_table = _run_replacement_reserve(
        deal_uuid, inputs, cash_flow_rows, net_cash_flow_series, line_item_rows,
    )
    # equity_required = the funding gap this project's equity must fill =
    # max(0, Σ UseLine.amount (excluding exit phase) − Σ debt module
    # principal via junction overlay). Uses Σ Uses, NOT TPC: the S&U panel
    # the user sees includes Operating Reserve, Lease-Up Reserve, and
    # capitalized-interest stub lines that are excluded from TPC for
    # auto-sizing purposes but are real cash-out items the equity stack
    # has to cover. Mirroring the panel's visible total keeps Equity
    # Required ↔ Sources Gap reconcilable from a single mental model.
    #
    # Single-project deals: the waterfall engine subsequently overwrites
    # equity_required with the richer LP+GP capital-call sum. Multi-
    # project deals: the waterfall's scenario-wide sum gets dumped onto
    # the default project only — nonsense — so the waterfall skips the
    # overwrite for multi-project and these per-project values stand.
    _project_debt_principal = ZERO
    for _cm_eq in capital_modules:
        if not _is_debt_cm(_cm_eq):
            continue
        _src_eq = _cm_eq.source or {}
        if _src_eq.get("is_bridge"):
            continue
        _amt_eq = _src_eq.get("amount")
        if _amt_eq:
            try:
                _project_debt_principal += Decimal(str(_amt_eq))
            except Exception:
                pass
    _project_total_uses = ZERO
    for _ul_eq in use_lines:
        _ph = str(getattr(_ul_eq.phase, "value", _ul_eq.phase) or "")
        if _ph == "exit":
            continue
        try:
            _project_total_uses += Decimal(str(_ul_eq.amount or 0))
        except Exception:
            pass
    equity_required = (
        _project_total_uses - _project_debt_principal
        if _project_total_uses > _project_debt_principal
        else ZERO
    )
    total_timeline_months = len(cash_flow_rows)

    if stabilized_noi_monthly is None and cash_flow_rows:
        stabilized_noi_monthly = _to_decimal(cash_flow_rows[-1].noi)
    noi_stabilized = _q((stabilized_noi_monthly or ZERO) * Decimal("12"))

    # Exit Year NOI = trailing-12-month NOI from the final operational periods.
    # This is distinct from Stabilized NOI (year-1 of stabilization) and does
    # respond to rent-growth + hold-period sensitivity axes.
    _op_rows = [
        r for r in cash_flow_rows
        if r.period_type in (PeriodType.lease_up, PeriodType.stabilized)
    ]
    if len(_op_rows) >= 12:
        noi_exit_year = _q(sum((_to_decimal(r.noi) for r in _op_rows[-12:]), ZERO))
    elif _op_rows:
        noi_exit_year = _q(_to_decimal(_op_rows[-1].noi) * Decimal("12"))
    else:
        noi_exit_year = noi_stabilized

    cap_rate_on_cost_pct = (
        _q((noi_stabilized / total_project_cost) * HUNDRED)
        if total_project_cost > ZERO
        else ZERO
    )

    # DSCR = Stabilized NOI / Annual Operation Debt Service.
    # _schedule_module_ids are excluded from operation_debt_monthly because
    # their per-period DS comes from _schedule_period_ds (not the two-phase
    # constant). For the DSCR aggregate denominator, add back the operation-
    # phase DS of each scheduled module — otherwise DSCR = NOI/0 and the
    # dual-constraint sizing loop has no cap signal.
    _dscr_op_debt_monthly = operation_debt_monthly + _scheduled_operation_ds(
        capital_modules, _schedule_module_ids
    ) + _counted_fees_operation_monthly(capital_modules)
    annual_operation_debt_service = _dscr_op_debt_monthly * Decimal("12")
    dscr = (
        _q(noi_stabilized / annual_operation_debt_service)
        if annual_operation_debt_service > ZERO
        else ZERO
    )

    # Debt Yield = Stabilized NOI / Total Outstanding Debt Balance
    total_debt_balance = ZERO
    for cm in capital_modules:
        if not _is_debt_cm(cm):
            continue
        src = cm.source or {}
        if src.get("is_bridge"):
            continue  # bridge is taken out by perm — don't double-count
        amt = src.get("amount")
        if amt:
            total_debt_balance += Decimal(str(amt))
    debt_yield_pct = (
        _q((noi_stabilized / total_debt_balance) * HUNDRED)
        if total_debt_balance > ZERO
        else ZERO
    )

    # Unlevered = the property's own cash; levered = equity's cash after
    # loans fund shortfalls and are repaid at sale (app/engines/equity_flows).
    _ds_series = [_to_decimal(r.debt_service) for r in cash_flow_rows]
    project_irr_unlevered = _compute_xirr(
        _unlevered_series(net_cash_flow_series, _ds_series, _financing_series)
    )
    # Found Money (interest earned on bond proceeds held during
    # construction) is outside NCF; the waterfall pays it to equity at its
    # milestone, so the levered series counts it there too.
    _found_money_by_idx: dict[int, Decimal] = {}
    for _idx, _row in enumerate(cash_flow_rows):
        for _fr_idx in _found_money_period_to_source_idx.get(_row.period, ()):
            _amt = _float_results[_fr_idx].total_earnings
            if _amt > ZERO:
                _found_money_by_idx[_idx] = _found_money_by_idx.get(_idx, ZERO) + _amt
    project_irr_levered = _compute_xirr(
        _equity_series(
            net_cash_flow_series,
            _funders_in_stack_order(capital_modules, _payoff_fractions),
            _exit_series_idx,
            equity_first=_q(equity_required),
            extra=_found_money_by_idx,
            revenue=[_to_decimal(r.effective_gross_income) for r in cash_flow_rows],
            # Taken off each positive month as the waterfall does (250 leftover 4).
            am_fee_pct=_to_decimal(getattr(inputs, "asset_mgmt_fee_pct", None) or 0),
            closing_index=(0 if cash_flow_rows and cash_flow_rows[0].period_type == PeriodType.acquisition
                           else None),
        )
    )

    outputs = OperationalOutputs(
        scenario_id=deal_uuid,
        project_id=project.id,
        total_project_cost=_q(total_project_cost),
        equity_required=_q(equity_required),
        total_timeline_months=total_timeline_months,
        noi_stabilized=noi_stabilized,
        cap_rate_on_cost_pct=cap_rate_on_cost_pct,
        dscr=dscr,
        debt_yield_pct=debt_yield_pct,
        project_irr_levered=project_irr_levered,
        project_irr_unlevered=project_irr_unlevered,
        computed_at=datetime.now(timezone.utc),
        affordable_analysis=_aff_analysis,
        replacement_reserve_account=_reserve_account_table,
    )

    summary = {
        "deal_model_id": str(deal_uuid),
        "cash_flow_count": total_timeline_months,
        "line_item_count": len(line_item_rows),
        "total_project_cost": _q(total_project_cost),
        "equity_required": _q(equity_required),
        "total_timeline_months": total_timeline_months,
        "noi_stabilized": noi_stabilized,
        "noi_exit_year": noi_exit_year,
        "cap_rate_on_cost_pct": cap_rate_on_cost_pct,
        "project_irr_unlevered": project_irr_unlevered,
        "project_irr_levered": project_irr_levered,
        "dscr": dscr,
        "debt_yield_pct": debt_yield_pct,
    }

    # ── Bank-account proof (validation only) ──────────────────────────────
    # Bank-account proof.  When insolvency is detected and no debt module is
    # bound by DSCR/LTV cap, the engine writes a Cash Flow Support Reserve
    # use line equal to max_shortfall.  On the next recompute, that CFSR
    # folds into total_uses so the bond grows to cover it.  For legitimately
    # capped deals the insolvency is left intact as a user-visible gap signal.
    bank_account_proof = _run_bank_account_proof(
        cash_flow_rows=cash_flow_rows,
        use_lines=use_lines,
        phases=phases,
        milestone_dates=milestone_dates,
        construction_monthly=construction_monthly,
        dev_fee_paydowns_by_period=prev_dev_fee_paydowns,
        payment_interval_months=max(
            [
                _payment_terms_from_carry(_m.carry or {}).interest_every_months
                for _m in capital_modules
                if _is_debt_cm(_m) and _has_custom_payments(_m.carry or {})
            ] or [1]
        ),
    )
    if bank_account_proof is not None:
        summary["bank_account_proof"] = bank_account_proof
    # Persist the proof on OperationalOutputs so the Underwriting view can
    # read it at render time without re-running the simulation. Always
    # write — None when no proof window exists — so the column clears
    # stale data on deals that no longer model an operating phase.
    outputs.bank_account_proof = bank_account_proof

    # CFSR auto-upsert: if the bank proof shows insolvency, grow a "Cash Flow
    # Support Reserve" use line by the residual max_shortfall. On the next pass
    # CFSR enters opening_cash (bank_account_extractor reads all _RESERVE_LABELS)
    # AND folds into total_uses (_auto_size_debt_modules), so the bond grows to
    # cover it and Sources=Uses holds. Each pass reports the *residual* shortfall
    # (prior CFSR already credited), so accumulating converges to a fixed point.
    #
    # Convergence is driven within a single compute click by the endpoint's
    # fix-point loop: we set summary["needs_recompute"] whenever we grow the
    # reserve, and stop once the residual falls below the tolerance. The endpoint
    # zeroes any persisted CFSR before the first pass, so this accumulation
    # always starts fresh → repeated clicks are idempotent (no runaway stacking,
    # which previously diverged for capitalized-interest deals).
    _CFSR_CONVERGENCE_TOL = Decimal("1.0")  # $1 — below this S&U is balanced
    if (
        bank_account_proof is not None
        and bank_account_proof.get("is_solvent") is False
        and _to_decimal(bank_account_proof.get("max_shortfall") or 0)
        > _CFSR_CONVERGENCE_TOL
    ):
        _cfsr_amt = _q(_to_decimal(bank_account_proof["max_shortfall"]))
        _cfsr_existing = [ul for ul in use_lines if getattr(ul, "label", "") == "Cash Flow Support Reserve"]
        if _cfsr_existing:
            # Accumulate the residual rather than replace so opening_cash gains
            # the full cumulative shortfall, not just the latest pass's slice.
            _cfsr_old = _q(_to_decimal(getattr(_cfsr_existing[0], "amount", 0) or 0))
            _cfsr_existing[0].amount = _cfsr_old + _cfsr_amt
            session.add(_cfsr_existing[0])
        else:
            session.add(UseLine(
                project_id=project.id,
                label="Cash Flow Support Reserve",
                phase="operation",
                amount=_cfsr_amt,
                cost_category="soft",
                timing_type="first_day",
            ))
        # Drive the endpoint's fix-point loop to re-size so the bond grows to
        # cover the freshly-grown reserve and Sources=Uses balances in a single
        # compute click. (Previously suppressed: forcing multi-debt construction
        # deals to iterate was thought to expose a non-idempotency in the
        # bridge/retirement writeback in _auto_size_debt_modules — the
        # construction loan principal drifting below its own base cost — and a
        # capitalized-interest runaway. PR #15's CFSR reset + overflow-safe
        # accumulation + the endpoint's divergence guard neutralised both: the
        # construction-loan principal is now pass-stable at base+carry, and a
        # structurally insolvent deal stops at the divergence break leaving its
        # residual gap as a user-visible signal instead of blowing up. Verified
        # by tests/api/test_c2p_oneclick_convergence.py across IR/CI/IO carry
        # types and the acquisition retire-and-replace structure.)
        summary["needs_recompute"] = True

    # Persist float-earnings results so the UI can render the period-level
    # balance schedule + warnings without re-running compute. Always write —
    # None when no float_earnings sources exist — so stale data clears.
    if _float_results or _float_warnings:
        # Pre-resolve found money periods so the waterfall can inject earnings
        # into net_cash at the right period without re-loading milestones.
        _found_money_by_period: dict[int, Decimal] = {}
        for _fr in _float_results:
            if _fr.total_earnings <= ZERO or _fr.waterfall_milestone_id is None:
                continue
            _p = resolve_milestone_period(
                milestone_id=_fr.waterfall_milestone_id,
                milestone_map=milestone_map,
                milestone_month_map=_milestone_month_map,
            )
            if _p is None:
                continue
            _found_money_by_period[_p] = _found_money_by_period.get(_p, ZERO) + _fr.total_earnings

        outputs.float_earnings_series = {
            "sources": [
                {
                    "float_source_id": str(r.float_source_id),
                    "parent_module_id": str(r.parent_module_id) if r.parent_module_id else None,
                    "total_earnings": float(r.total_earnings),
                    "waterfall_milestone_id": str(r.waterfall_milestone_id) if r.waterfall_milestone_id else None,
                    "schedule": [
                        {
                            "period": row.period,
                            "opening_balance": float(row.opening_balance),
                            "monthly_earnings": float(row.monthly_earnings),
                            "closing_balance": float(row.closing_balance),
                        }
                        for row in r.schedule
                    ],
                    "warnings": list(r.warnings),
                }
                for r in _float_results
            ],
            # Period number (str-keyed for JSONB) → total found money amount
            # injected into net_cash at that period in the waterfall.
            "found_money_periods": {
                str(p): float(a) for p, a in _found_money_by_period.items()
            },
            "warnings": list(_float_warnings),
        }
        if _float_warnings:
            summary.setdefault("warnings", []).extend(_float_warnings)
        summary["float_earnings_total"] = float(
            sum((r.total_earnings for r in _float_results), ZERO)
        )
    else:
        outputs.float_earnings_series = None

    # Write computed total_earnings back to each float_earnings module's
    # source["amount"] so the S&U panel can show the Found Money amount
    # without re-running the engine. Zero clears stale values when blocked.
    for _fr in _float_results:
        _fm = next((m for m in capital_modules if m.id == _fr.float_source_id), None)
        if _fm is not None:
            _new_src = dict(_fm.source or {})
            _new_src["amount"] = float(_fr.total_earnings)
            _fm.source = _new_src

    # Tag every line-item with its owning project before persist. The
    # CashFlowLineItem / _expense_line_item constructors inside _compute_period
    # default project_id=None; this sweep gives the Underwriting rollup a
    # per-project filter without threading the id through every call site.
    for _li in line_item_rows:
        if _li.project_id is None:
            _li.project_id = project.id

    session.add_all(cash_flow_rows)
    session.add_all(line_item_rows)
    session.add(outputs)
    await session.flush()

    session.add(
        WorkflowRunManifest(
            scenario_id=deal_uuid,
            engine="cashflow",
            inputs_json=_json_ready(
                {
                    "model_id": str(deal_uuid),
                    "project_type": _project_type_name(deal_model.project_type),
                    "unit_count": _manifest_unit_count(inputs),
                    "income_stream_count": len(streams),
                }
            ),
            outputs_json=_json_ready(summary),
        )
    )
    await session.flush()

    return summary


async def _load_deal_model(session: AsyncSession, deal_model_id: UUID) -> Scenario | None:
    result = await session.execute(
        select(Scenario)
        .options(
            selectinload(Scenario.projects).options(
                selectinload(Project.operational_inputs),
                selectinload(Project.income_streams),
                selectinload(Project.expense_lines),
                selectinload(Project.use_lines),
            ),
        )
        .where(Scenario.id == deal_model_id)
    )
    return result.scalar_one_or_none()


def _phase_string_from_milestone_id(
    milestone_id: "UUID | None",
    milestone_map: "dict | None",
) -> str | None:
    """Resolve a milestones.id FK to its canonical phase-string value.

    Returns the milestone's ``milestone_type`` (e.g. "close", "operation_stabilized")
    which is accepted by both ``_APS_TO_USE_PHASE`` and ``_APS_TO_RANK``. Returns
    ``None`` when the FK is unset or the milestone isn't in the map.
    """
    if not milestone_id or not milestone_map:
        return None
    m = milestone_map.get(milestone_id)
    if m is None:
        return None
    mt = str(getattr(m, "milestone_type", "") or "").replace("MilestoneType.", "")
    return mt or None


def _apply_milestone_fk_overlay_inplace(
    module: CapitalModule,
    junction: CapitalModuleProject,
    milestone_map: "dict",
) -> None:
    """Overlay milestone-FK-derived phase strings onto module.active_phase_start
    / active_phase_end (in-memory only — not persisted).

    Resolution order, highest priority first:
      1. Junction's per-project milestone FK (multi-project scenarios)
      2. Module's scenario-level milestone FK
      3. Whatever the module already has on ``active_phase_start`` /
         ``active_phase_end`` (legacy string field — unchanged)

    The in-memory mutation makes downstream helpers that read the string
    field (``_loan_pre_op_months``, ``_APS_TO_USE_PHASE`` lookups, refi-event
    activation, etc.) automatically benefit from rename-safe, trigger-chain
    aware milestone references without threading milestone_map through every
    call site.
    """
    from_id = (
        getattr(junction, "active_from_milestone_id", None)
        or getattr(module, "active_from_milestone_id", None)
    )
    from_phase = _phase_string_from_milestone_id(from_id, milestone_map)
    if from_phase:
        module.active_phase_start = from_phase

    to_id = (
        getattr(junction, "active_to_milestone_id", None)
        or getattr(module, "active_to_milestone_id", None)
    )
    to_phase = _phase_string_from_milestone_id(to_id, milestone_map)
    if to_phase:
        module.active_phase_end = to_phase


def _apply_junction_overlay_inplace(
    session: AsyncSession,
    module: CapitalModule,
    junction: CapitalModuleProject,
) -> None:
    """Phase 2c1: overlay junction.amount + junction.auto_size onto module.source.

    Called from ``_per_project_capital_modules`` at load time. Only writes
    when the values actually differ — single-project scenarios where
    junction.amount matches source.amount become no-ops. The write is
    an in-place mutation of ``module.source`` (a JSON dict) which
    SQLAlchemy tracks as dirty and flushes on the next session.flush().
    """
    junction_amount = junction.amount
    if junction_amount is None:
        return
    current_src = dict(module.source or {})
    try:
        j_amount_dec = Decimal(str(junction_amount))
    except Exception:
        return
    current_amount = current_src.get("amount")
    try:
        c_amount_dec = (
            Decimal(str(current_amount)) if current_amount is not None else None
        )
    except Exception:
        c_amount_dec = None
    current_auto = bool(current_src.get("auto_size"))
    j_auto = bool(junction.auto_size)
    if c_amount_dec == j_amount_dec and current_auto == j_auto:
        return  # no-op — junction matches source already
    new_src = dict(current_src)
    new_src["amount"] = float(j_amount_dec) if j_amount_dec else 0.0
    new_src["auto_size"] = j_auto
    module.source = new_src  # SQLAlchemy sees this as a change; flush writes it


async def _sync_junction_amounts_after_compute(
    session: AsyncSession,
    scenario_id: UUID,
    project_id: UUID,
    modules: list[CapitalModule],
) -> None:
    """Phase 2c1: write post-auto-size amounts back to the junction.

    After ``_auto_size_debt_modules`` finishes, ``module.source["amount"]``
    holds the final sized principal for the active project. Mirror that
    onto the project's junction row so the Coverage modal shows the
    computed amount next time the user opens it, and so subsequent
    per-project compute iterations on the same scenario read a junction
    that agrees with the latest engine output.
    """
    for module in modules:
        src_amount = (module.source or {}).get("amount")
        if src_amount is None:
            continue
        try:
            amt = _whole_dollar(Decimal(str(src_amount)))
        except Exception:
            continue
        # ORM dirty tracking only. Bulk sa_update(CapitalModuleProject)
        # expires junction-row attrs in the identity map and triggers a lazy
        # refresh on later access — MissingGreenlet in async context.
        junction = (await session.execute(
            select(CapitalModuleProject).where(
                CapitalModuleProject.capital_module_id == module.id,
                CapitalModuleProject.project_id == project_id,
            )
        )).scalar_one_or_none()
        if junction is not None:
            junction.amount = amt


async def _reconcile_module_amounts_from_junctions(
    session: AsyncSession,
    scenario_id: UUID,
) -> None:
    """Set module.source["amount"] = Σ(junction.amount) across all projects.

    Fixes the last-project-wins bug: when multiple projects share a Source,
    each project's auto-size writes its own computed amount to
    ``CapitalModule.source["amount"]``. After all per-project computations
    complete, the module-level total should equal the sum of all per-project
    junction amounts. For single-project scenarios, Σ(junction) == existing
    amount and this is a no-op.
    """
    rows = (await session.execute(
        select(CapitalModule, func.sum(CapitalModuleProject.amount).label("junction_total"))
        .join(CapitalModuleProject, CapitalModuleProject.capital_module_id == CapitalModule.id)
        .where(CapitalModule.scenario_id == scenario_id)
        .group_by(CapitalModule.id)
    )).all()

    for module, junction_total in rows:
        if junction_total is None:
            continue
        try:
            total_dec = _q(Decimal(str(junction_total)))
        except Exception:
            continue
        src = dict(module.source or {})
        current = src.get("amount")
        try:
            current_dec = Decimal(str(current)) if current is not None else None
        except Exception:
            current_dec = None
        if current_dec is not None and _q(current_dec) == total_dec:
            continue
        src["amount"] = str(total_dec)
        module.source = src


_PASS_EXTRA_KEY = "pass_extra"
#: Shares closer than this to what the last pass used are left alone, so a
#: deal that has settled stays exactly as it was computed.
_PASS_EXTRA_BAND = Decimal("10")


class _OnProperty:
    """A source as one property's pass sees it: the same source, with that
    property's share as its amount and that property's "sized by the app"."""

    def __init__(self, module, junction) -> None:
        self._module = module
        src = dict(getattr(module, "source", None) or {})
        src["amount"] = str(_to_decimal(junction.amount or 0))
        src["auto_size"] = bool(junction.auto_size)
        self.source = src

    def __getattr__(self, name: str):
        return getattr(self._module, name)


def _lender_limit(results: dict, module_id, project_id) -> Decimal | None:
    """What the lender's own tests allow a loan on one property when the
    loan came out smaller only because the property needed no more (the
    funding gap bound it). None when a test bound it or it has no test."""
    sizing = ((results.get(module_id) or {}).get(str(project_id)) or {}).get("sizing_summary")
    if not isinstance(sizing, dict) or sizing.get("binding") != "gap_fill":
        return None
    limits = [_to_decimal(sizing[k]) for k in ("dscr", "ltv") if sizing.get(k) is not None]
    return min(limits) if limits else None


async def _pass_extra_between_properties(
    session: AsyncSession, scenario_id: UUID, projects: list, results: dict[UUID, dict[str, dict]],
) -> bool:
    """Split a set-amount loan between the deal's properties by what each
    still needs (``source.pass_extra = {"from": <project id>}``, FOLLOWUPS 285).

    Without the setting a set amount stays where it was typed: a property
    with more typed money than it needs gets smaller engine-sized loans of
    its own, and nothing moves to the others. With it, the loan's home
    property keeps only what its costs still need after its other sources,
    its engine-sized loans counted at what their lender's tests allow (not
    at the smaller amount the gap left them), and the rest goes to the
    other properties in order, each up to what it still needs (what its
    gap-filling loan or engine-sized equity would otherwise raise). Anything
    no property needs stays at home.

    Runs after every property's pass, on that pass's figures, and writes the
    shares the next pass uses (the per-property rows of the loan; the loan's
    amount is their sum, unchanged). Returns True when a share moved by
    ``_PASS_EXTRA_BAND`` or more, so Calculate runs another pass."""
    modules = list((await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == scenario_id)
    )).scalars())
    flexible = sorted(
        (m for m in modules if _is_debt_cm(m) and isinstance((m.source or {}).get(_PASS_EXTRA_KEY), dict)),
        key=lambda m: (getattr(m, "stack_position", 0) or 0, str(getattr(m, "label", "") or "").lower()),
    )
    if not flexible:
        return False
    project_ids = [p.id for p in projects]
    rows = {
        (j.capital_module_id, j.project_id): j
        for j in (await session.execute(
            select(CapitalModuleProject).where(
                CapitalModuleProject.capital_module_id.in_([m.id for m in modules]),
                CapitalModuleProject.project_id.in_(project_ids),
            )
        )).scalars()
    }
    costs: dict = {pid: ZERO for pid in project_ids}
    for ul in (await session.execute(select(UseLine).where(UseLine.project_id.in_(project_ids)))).scalars():
        if str(getattr(ul.phase, "value", ul.phase) or "") != "exit":
            costs[ul.project_id] += _to_decimal(ul.amount)

    moved = False
    for loan in flexible:
        own = {pid: rows.get((loan.id, pid)) for pid in project_ids}
        held = {pid: _to_decimal(j.amount or 0) if j is not None else ZERO for pid, j in own.items()}
        total = sum(held.values(), ZERO)
        if (
            total <= ZERO
            or (loan.source or {}).get("amount_pct_of_price")
            or any(j is not None and j.auto_size for j in own.values())
        ):
            continue  # not a set amount
        named = str((loan.source or {})[_PASS_EXTRA_KEY].get("from") or "")
        home = next((pid for pid in project_ids if str(pid) == named), None)
        if home is None:
            home = max(project_ids, key=lambda pid: held[pid])  # first of the largest
        order = [home] + [pid for pid in project_ids if pid != home]

        left, shares = total, {}
        for pid in order:
            here = [
                _OnProperty(m, rows[(m.id, pid)]) for m in modules
                if m is not loan and (m.id, pid) in rows
            ]
            has = ZERO
            for view in here:
                if _is_gap_junior(view) or not _counts_ahead_of_gap(view, here):
                    continue
                amount = _to_decimal(view.source.get("amount") or 0)
                if _is_debt_cm(view) and view.source.get("auto_size"):
                    amount = max(amount, _lender_limit(results, view.id, pid) or ZERO)
                has += amount
            shares[pid] = min(left, _whole_dollar(max(ZERO, costs[pid] - has)))
            left -= shares[pid]
        shares[home] += left

        if max(abs(shares[pid] - held[pid]) for pid in project_ids) < _PASS_EXTRA_BAND:
            continue
        for pid in project_ids:
            row = own[pid]
            if row is None:
                if shares[pid] <= ZERO:
                    continue
                at_home = own[home]
                row = CapitalModuleProject(
                    capital_module_id=loan.id, project_id=pid, auto_size=False,
                    active_from=getattr(at_home, "active_from", None),
                    active_to=getattr(at_home, "active_to", None) or loan.active_phase_end,
                )
                session.add(row)
            row.amount = shares[pid]
        moved = True
    if moved:
        await session.flush()
    return moved


def _vt(module) -> str:
    return str(getattr(module, "vehicle_type", None) or "").replace("VehicleType.", "")


async def _write_tax_checks(session: AsyncSession, deal_uuid, deal_model, projects: list) -> None:
    """``source.tax_check_result`` on the deal's first tax-exempt loan
    (app/engines/tax_checks.py): costs of issuance against 2%, private use
    against 5%, each property against the residential rental rule, earnings
    on bond money against the bonds' yield. Removed everywhere when the deal
    has no tax-exempt loan. Changes nothing else."""
    modules = list((await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == deal_uuid)
    )).scalars())
    exempt = sorted(
        (m for m in modules if _is_debt_cm(m) and _tax_status(m.source) == "tax_exempt"),
        key=lambda m: (getattr(m, "stack_position", 0) or 0, str(getattr(m, "label", "") or "").lower()),
    )
    holder = exempt[0] if exempt else None
    for m in modules:
        if m is not holder and _TAX_RESULT_KEY in (m.source or {}):
            src = dict(m.source or {})
            src.pop(_TAX_RESULT_KEY, None)
            m.source = src
    if holder is None:
        return

    project_ids = [p.id for p in projects]
    lines = list((await session.execute(
        select(UseLine).where(UseLine.project_id.in_(project_ids))
    )).scalars())
    analyses = {
        o.project_id: o.affordable_analysis
        for o in (await session.execute(
            select(OperationalOutputs).where(OperationalOutputs.scenario_id == deal_uuid)
        )).scalars()
        if isinstance(o.affordable_analysis, dict)
    }

    par = costs = discount = ZERO
    yield_weighted = yield_par = ZERO
    for m in exempt:
        amount = _to_decimal((m.source or {}).get("amount") or 0)
        par += amount
        for ul in lines:
            if getattr(ul, "source_capital_module_id", None) != m.id:
                continue
            if _is_oid_row(ul, m.id):
                discount += _to_decimal(ul.amount)
            elif getattr(ul, "is_auto_finance_cost", False) or (
                getattr(ul, "label", "") or ""
            ).endswith(" — Total Finance Costs"):
                costs += _to_decimal(ul.amount)
        bond_yield = ((m.source or {}).get("loan_cost") or {}).get("arbitrage_yield_pct")
        if bond_yield is not None and amount > ZERO:
            yield_weighted += _to_decimal(bond_yield) * amount
            yield_par += amount
    # A deferred fee is a cost left unpaid, not money: it cannot pay a cost
    # the tax-exempt bonds may not.
    other = sum(
        (_to_decimal((m.source or {}).get("amount") or 0) for m in modules
         if m not in exempt and _vt(m) not in ("float_earnings", "deferred_developer_fee")),
        ZERO,
    )

    new_build = str(getattr(deal_model.project_type, "value", deal_model.project_type) or "") == "new_construction"
    properties: list = []
    earning: list[tuple[str, Decimal]] = []
    for p in projects:
        own = [ul for ul in lines if ul.project_id == p.id]
        analysis = analyses.get(p.id) or {}
        rule = _BUILTIN_AFFORDABLE_RULES.get(str(analysis.get("rule_set") or "")) or {}
        inputs = p.operational_inputs
        name = await _property_display_name(session, p)
        properties.append(_TaxPropertyFacts(
            name=name,
            new_construction=new_build,
            acquisition=sum((_to_decimal(ul.amount) for ul in own if ul.cost_category == "acquisition"), ZERO),
            construction=sum((_to_decimal(ul.amount) for ul in own if ul.cost_category == "hard"), ZERO),
            units=int(analysis.get("total_units") or getattr(inputs, "unit_count_new", None) or 0),
            restricted_units=int(analysis.get("exempt_units") or 0),
            restricted_ami_pct=_to_decimal(rule["ami_pct"]) if rule.get("ami_pct") is not None else None,
            # Homes the analysis counts only after a rent cut the cash flow
            # does not make, the plan being off (FOLLOWUPS 324, P1).
            uncut_units=0 if analysis.get("applied") else sum(
                int(t.get("exempt_units") or 0) for t in analysis.get("types") or []
                if isinstance(t, dict) and t.get("verdict") == "exempt_cut"),
            outside_program=analysis.get("outside_program") or None,
        ))
        rate = _to_decimal(getattr(inputs, "operation_reserve_earnings_rate_pct", None) or 0)
        if rate > ZERO and getattr(inputs, "operation_reserve_earnings_yield_capped", False):
            # Limited to the bonds' yield (250 leftover 3): the rate it earns.
            cap = _reserve_earnings_yield_cap(modules)
            if cap is not None:
                rate = max(ZERO, min(rate, cap))
        if rate > ZERO:
            earning.append((f"the operating reserve of {name}", rate))
    for m in modules:
        if _vt(m) == "float_earnings":
            rate = _to_decimal((m.source or {}).get("yield_pct") or 0)
            if rate > ZERO:
                earning.append((str(m.label or "Bond money held"), rate))

    facts = next(
        (f for f in (_read_tax_facts(m.source) for m in exempt) if f.as_dict()),
        _read_tax_facts(None),
    )
    result = _run_tax_checks(
        facts=facts, tax_exempt_proceeds=par - discount, issuance_costs=costs, other_money=other,
        properties=properties, earning_rates=earning,
        bond_yield_pct=(yield_weighted / yield_par) if yield_par > ZERO else None,
    )
    src = dict(holder.source or {})
    if result is None:
        src.pop(_TAX_RESULT_KEY, None)
    else:
        src[_TAX_RESULT_KEY] = result
    holder.source = src


async def _apply_variable_rates(session: AsyncSession, deal_uuid) -> None:
    """Write each variable-rate loan's paying rate (its index, no higher than
    its cap, plus its spread: app/engines/variable_rate.py) over the loan's
    own rate fields, so every path that reads a loan's rate sees it. Stored,
    not held in memory: the drawer then shows the rate the model used. A loan
    with no ``source.variable_rate`` is not touched."""
    changed = False
    for m in (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == deal_uuid)
    )).scalars():
        if not _is_debt_cm(m):
            continue
        new = _vr_apply_rate(m.source, m.carry)
        if new is None:
            continue
        m.source, m.carry = new
        session.add(m)
        changed = True
    if changed:
        await session.flush()


async def _write_variable_rate_results(session: AsyncSession, deal_uuid) -> None:
    """``source.variable_rate_result`` on each variable-rate loan: the rate
    it pays, the most it can pay under its cap, a year's extra interest at
    that rate, the cap's cost and yearly escrow on the loan as sized, and
    whether the rate the lender tested (``sizing_summary.test_rate_pct``,
    fees inside it) is at least the capped rate with the counted fees.
    Removed from a loan that is no longer variable. Changes nothing else."""
    for m in (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == deal_uuid)
    )).scalars():
        src = dict(m.source or {})
        terms = _read_variable_rate(src) if _is_debt_cm(m) else None
        if terms is None:
            if _VR_RESULT_KEY in src:
                src.pop(_VR_RESULT_KEY, None)
                m.source = src
            continue
        test_rate = (src.get("sizing_summary") or {}).get("test_rate_pct")
        counted = sum((f.rate_pct for f in _loan_fees(m, permanent=True) if f.counts_in_coverage), ZERO)
        src[_VR_RESULT_KEY] = _vr_build_result(
            terms, amount=_to_decimal(src.get("amount") or 0),
            test_rate_pct=_to_decimal(test_rate) if test_rate is not None else None,
            counted_fee_rate_pct=counted,
        )
        m.source = src


async def _capture_issue_results(
    session: AsyncSession, scenario_id: UUID, project: Project, results: dict[UUID, dict[str, dict]],
) -> None:
    """Keep what this property's pass just wrote on each of its loans."""
    rows = (await session.execute(
        select(CapitalModule, CapitalModuleProject)
        .join(CapitalModuleProject, CapitalModuleProject.capital_module_id == CapitalModule.id)
        .where(CapitalModule.scenario_id == scenario_id, CapitalModuleProject.project_id == project.id)
    )).all()
    for module, junction in rows:
        if not _is_debt_cm(module):
            continue
        kept = _issue_summary.capture(module.source, project.name or "Property")
        if junction.amount is not None:
            kept["amount"] = str(_whole_dollar(_to_decimal(junction.amount)))
        results.setdefault(module.id, {})[str(project.id)] = kept


async def _write_issue_results(
    session: AsyncSession, scenario_id: UUID, results: dict[UUID, dict[str, dict]],
) -> None:
    """On a loan over two or more properties: each property's results and
    the issue's own (app/engines/issue_summary.py). Any other loan loses a
    by-property view left from when it was shared."""
    modules = (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == scenario_id)
    )).scalars().all()
    for module in modules:
        by_project = results.get(module.id) or {}
        if len(by_project) >= 2:
            module.source = _issue_summary.pool(
                module.source, by_project, stack_tests=_stack_tests_for(module))
        else:
            cleared = _issue_summary.clear(module.source)
            if cleared is not None:
                module.source = cleared


_LC_RESTORE_KEY = "leftover_cash_carry_restore"


def _leftover_cash_carry_overlay(session: AsyncSession, capital_modules: list) -> None:
    """A loan paid from leftover cash (FOLLOWUPS 250 D) has no scheduled
    payments, no interest reserve and no capitalized interest: for this run
    its carry reads as "none" everywhere in the engine. Its interest and
    payments live in the levered series and the waterfall
    (``app/engines/equity_flows.py``). The stored carry is untouched (the
    in-memory value is set without marking the row dirty, and restored when
    the run ends), so switching the loan back to scheduled payments brings
    its old settings back."""
    restore = session.info.setdefault(_LC_RESTORE_KEY, {})
    for m in capital_modules:
        if not _is_debt_cm(m) or _leftover_cash_terms(getattr(m, "source", None)) is None:
            continue
        if m.id in restore:
            continue  # shared loan already overlaid by an earlier project
        restore[m.id] = (m, m.carry)
        _set_committed_value(m, "carry", {"carry_type": "none"})


def _linked_loans_overlay(session: AsyncSession, capital_modules: list, phases: list) -> None:
    """Loans that share a ``carry.payments.linked_issue`` name are paid as
    one issue (FOLLOWUPS 250 E): one level total payment per principal
    interval covers every member's interest, and the rest goes to principal
    in ``payoff_order`` (1 first). For this run each member's principal
    shape reads as the custom schedule the group plan gives it, so every
    downstream path (debt service, payoff balance, sizer factor, coverage)
    sees the linked plan with no other change. Same in-memory mechanism as
    the leftover-cash overlay: nothing is written, the stored carry comes
    back when the run ends. Called before sizing (plan from the entered
    amounts) and again after it (plan from the sized amounts)."""
    restore = session.info.setdefault(_LC_RESTORE_KEY, {})
    groups: dict[str, list] = {}
    for m in capital_modules:
        if not _is_debt_cm(m) or _leftover_cash_terms(getattr(m, "source", None)) is not None:
            continue
        orig = restore[m.id][1] if m.id in restore else m.carry
        name = _payment_terms_from_carry(orig or {}).linked_issue
        if name:
            groups.setdefault(name.casefold(), []).append((m, orig or {}))
    if not groups:
        return
    mm = _build_milestone_month_map(phases)
    for members in groups.values():
        if len(members) < 2:
            continue  # one loan alone keeps its own shape
        rows = []
        for m, orig in members:
            src = getattr(m, "source", None) or {}
            principal = _to_decimal(src.get("amount"))
            raw = list(orig.get("schedule") or _schedule_from_legacy_carry(orig, src))
            start_abs = _loan_start_abs_month(m, phases)
            resolved = _resolve_carry_schedule(raw, mm, start_abs)
            pi = next((p for p in reversed(resolved) if p.get("carry_type") == "pi"), None)
            if pi is None or principal <= ZERO:
                continue  # never amortizes / no principal: not part of the plan
            rows.append(_SN(
                module=m, orig=orig, principal=principal,
                rate=_to_decimal(pi.get("rate_pct") or src.get("interest_rate_pct")
                                 or orig.get("io_rate_pct")),
                amort=int(pi.get("amort_term_years") or src.get("amort_term_years") or 30),
                pi_abs=start_abs + int(pi.get("start_loan_month") or 0),
                terms=_payment_terms_from_carry(orig),
            ))
        if len(rows) < 2:
            continue
        lead = min(rows, key=lambda r: r.terms.payoff_order)
        every = lead.terms.principal_every_months
        g_start = min(r.pi_abs for r in rows)
        g_end = max(r.pi_abs + r.amort * 12 for r in rows)
        n = -(-(g_end - g_start) // every)
        linked_members = [
            _LinkedMember(key=r.module.id, principal=r.principal, rate_pct=r.rate,
                          start_offset=r.pi_abs - g_start, payoff_order=r.terms.payoff_order,
                          n_installments=(r.amort * 12) // every)
            for r in rows
        ]
        plans, _level = _linked_principal_plans(
            linked_members, every, n, lead.terms.principal_round_to,
        )
        total = sum((r.principal for r in rows), ZERO)
        # Monthly-equivalent debt service per $1 of the issue: the sizer
        # reads one factor for every member, so the members' debt service
        # adds up to the issue's largest payment (with rounded principal,
        # the level payment plus up to half a step -- a bond quote's MADS,
        # the reserve and coverage basis), like any custom-payment loan.
        largest = _linked_largest_payment(linked_members, plans, every)
        factor = largest / Decimal(every) / total
        for r in rows:
            pct = [str(x / r.principal * HUNDRED) for x in plans[r.module.id]]
            payments = {
                **(r.orig.get("payments") or {}),
                "amortization": "custom",
                "principal_schedule_pct": pct,
                "principal_every_months": every,
                "linked_factor": str(factor),
            }
            restore.setdefault(r.module.id, (r.module, r.module.carry))
            _set_committed_value(r.module, "carry", {**r.orig, "payments": payments})


def _linked_factors(capital_modules: list) -> dict:
    """Each linked-issue member's planned factor (250 E), to tell when a
    re-plan moved it."""
    out = {}
    for m in capital_modules:
        f = ((getattr(m, "carry", None) or {}).get("payments") or {}).get("linked_factor")
        if f is not None:
            out[getattr(m, "id", None)] = _to_decimal(f).quantize(Decimal("0.000000000001"))
    return out


_PREFUNDED_CARRY = ("interest_reserve", "capitalized_interest")


def _full_term_payments(module, phases: list, mm: dict) -> list[tuple[int, Decimal, Decimal]]:
    """``(loan month, interest, principal)`` for a loan's full contractual
    term: to the end of its amortization (or its hold term when it never
    amortizes), whatever is left repaid with the last payment. Interest a
    reserve or capitalized-interest phase pre-funds is still the loan's
    interest, so it counts here as paid on the loan's calendar."""
    carry = getattr(module, "carry", None) or {}
    src = getattr(module, "source", None) or {}
    principal = _to_decimal(src.get("amount"))
    if principal <= ZERO:
        return []
    schedule = _effective_carry_schedule(module) or _schedule_from_legacy_carry(carry, src)
    resolved = [
        {**p, "carry_type": "io_only" if p.get("carry_type") in _PREFUNDED_CARRY else p.get("carry_type")}
        for p in _resolve_carry_schedule(schedule, mm, _loan_start_abs_month(module, phases))
    ]
    pi = next((p for p in reversed(resolved) if p.get("carry_type") == "pi"), None)
    if pi is not None:
        amort = int(pi.get("amort_term_years") or src.get("amort_term_years") or 30)
        months = int(pi.get("start_loan_month") or 0) + amort * 12
    else:
        months = int(_to_decimal(src.get("hold_term_years")) * 12) or 120
    terms = _payment_terms_from_carry(carry) if _has_custom_payments(carry) else _PaymentTerms()
    sched = _build_loan_schedule(
        principal=principal, phases=resolved, n_months=months,
        base_rate_pct=src.get("interest_rate_pct") or carry.get("io_rate_pct"),
        base_amort_years=src.get("amort_term_years"), terms=terms,
        rate_shift=_rate_shift_for(module),
    )
    out = [(r.loan_month, r.interest_paid, r.principal_paid) for r in sched.rows
           if r.interest_paid or r.principal_paid]
    left = sched.rows[-1].balance_end if sched.rows else principal
    if left > ZERO:
        last = (sched.rows[-1].loan_month if sched.rows else 0)
        if out and out[-1][0] == last:
            m_, i_, p_ = out.pop()
            out.append((m_, i_, p_ + left))
        else:
            out.append((last, ZERO, left))
    return out


def _reserve_earnings_yield_cap(capital_modules: list) -> Decimal | None:
    """The bonds' yield that limits what the Operating Reserve may earn
    (FOLLOWUPS 250 leftover 3), in percent: the par-weighted arbitrage yield
    (``source.loan_cost.arbitrage_yield_pct``, app/engines/loan_cost.py) of
    the tax-exempt loans; when no loan is marked tax-exempt, of every loan
    with a yield. None when none of those loans has one (nothing to cap by):
    a tax-exempt loan without a yield is never capped by the taxable loans'."""
    debt = [m for m in capital_modules if _is_debt_cm(m)]
    exempt = [m for m in debt if _tax_status(getattr(m, "source", None)) == "tax_exempt"]
    weighted = par = ZERO
    for m in exempt or debt:
        if ((m.source or {}).get("loan_cost") or {}).get("arbitrage_yield_pct") is None:
            continue
        amount = _to_decimal((m.source or {}).get("amount") or 0)
        if amount > ZERO:
            weighted += _to_decimal(m.source["loan_cost"]["arbitrage_yield_pct"]) * amount
            par += amount
    return weighted / par if par > ZERO else None


def _write_loan_costs(capital_modules: list, use_lines: list, phases: list) -> None:
    """Loan cost summary (FOLLOWUPS 250 G) on every scheduled loan:
    ``source.loan_cost`` = all-in TIC, arbitrage yield, NIC, average coupon,
    average life, duration (app/engines/loan_cost.py), over the full term.
    Finance costs = the loan's "Total Finance Costs" Use; issue discount = its
    OID Use. A linked issue (250 E) is measured as a whole, on every member."""
    mm = _build_milestone_month_map(phases)
    loans = [m for m in capital_modules
             if _is_debt_cm(m) and _leftover_cash_terms(getattr(m, "source", None)) is None]

    def _costs(m) -> tuple[Decimal, Decimal]:
        mid = getattr(m, "id", None)
        fc = oid = ZERO
        for ul in use_lines:
            if getattr(ul, "source_capital_module_id", None) != mid:
                continue
            amt = _to_decimal(getattr(ul, "amount", 0))
            if _is_oid_row(ul, mid):
                oid += amt
            elif getattr(ul, "is_auto_finance_cost", False) or (
                getattr(ul, "label", "") or ""
            ).endswith(" — Total Finance Costs"):
                fc += amt
        return fc, oid

    groups: dict[str, list] = {}
    for m in loans:
        name = _payment_terms_from_carry(getattr(m, "carry", None) or {}).linked_issue
        groups.setdefault(name.casefold() if name else f"__{id(m)}", []).append(m)
    for key, members in groups.items():
        starts = {m.id: _loan_start_abs_month(m, phases) for m in members}
        first = min(starts.values())
        flows: dict[int, list[Decimal]] = {}
        fee_flows: dict[int, Decimal] = {}
        par = fc = oid = ZERO
        for m in members:
            m_par = _to_decimal((m.source or {}).get("amount"))
            par += m_par
            f, o = _costs(m)
            fc += f
            oid += o
            payments = _full_term_payments(m, phases, mm)
            for month, i, p in payments:
                slot = flows.setdefault(starts[m.id] - first + month, [ZERO, ZERO])
                slot[0] += i
                slot[1] += p
            fees = _loan_fees(m)
            if fees and payments:
                # Fees over the same full term, on the balance left after
                # each principal payment (FOLLOWUPS 285).
                repaid = {month: p for month, _i, p in payments}
                balance = m_par
                _conv_m = _conversion_month(m, phases, mm)
                for month in range(payments[-1][0] + 1):
                    charge = sum(
                        (fee.bounded((balance if fee.basis == "outstanding" else m_par)
                                     * fee.monthly_rate)
                         for fee in fees if fee.charged_in(month, _conv_m)), ZERO,
                    )
                    if charge > ZERO:
                        key = starts[m.id] - first + month
                        fee_flows[key] = fee_flows.get(key, ZERO) + charge
                    balance = max(ZERO, balance - repaid.get(month, ZERO))
        summary = _loan_cost_summary(
            [_LCPayment((mo + 1) / 12, i, p) for mo, (i, p) in sorted(flows.items())],
            par=par, issue_discount=oid, other_costs=fc,
            annual_fees=[((mo + 1) / 12, a) for mo, a in sorted(fee_flows.items())],
        )
        issue = _payment_terms_from_carry(members[0].carry or {}).linked_issue
        for m in members:
            src = dict(m.source or {})
            if summary is None:
                if "loan_cost" not in src:
                    continue
                src.pop("loan_cost", None)
            else:
                src["loan_cost"] = (
                    {**summary, "issue": issue, "issue_par": float(par)}
                    if len(members) > 1 else summary
                )
            m.source = src  # ORM dirty tracking — flushed with the sized amounts


def _restore_leftover_cash_carry(session: AsyncSession) -> None:
    for m, carry in (session.info.pop(_LC_RESTORE_KEY, None) or {}).values():
        _set_committed_value(m, "carry", carry)


async def _per_project_capital_modules(
    session: AsyncSession,
    scenario_id: UUID,
    project_id: UUID,
) -> list[CapitalModule]:
    """Load CapitalModules scoped to a single Project via the junction table.

    Only modules with a ``capital_module_projects`` row for ``project_id``
    are returned. For single-project scenarios (every production deal today)
    the backfill from migration 0048 created one junction row per module
    pointing at the default project — so this query returns the same module
    list as the old scenario-wide ``WHERE scenario_id=X`` lookup. Math is
    byte-identical.

    For multi-project scenarios, each project sees only the Sources attached
    to it. A **shared Source** (junction rows for both P1 and P2) appears
    in both projects' module lists — SQLAlchemy's session-scoped identity
    map hands each iteration its own ORM instance reference.

    **Per-project amount overlay (Phase 2c1, 2026-04-22):** when the junction
    row carries a non-null ``amount``, overlay it onto ``module.source["amount"]``
    and ``module.source["auto_size"]`` in memory. This makes divergent per-
    project amounts set via the Coverage modal actually take effect in the
    engine. The overlay is persisted via a direct SQL UPDATE before the
    engine runs so downstream ``session.refresh(cm, ["source"])`` calls
    reload the overlaid value rather than wiping it. Post-compute, the
    auto-sized amount is synced back to the junction by
    ``_sync_junction_amounts_after_compute`` so the Coverage modal shows
    the correct amount on the next render.

    Single-project scenarios: junction.amount == module.source.amount from
    Phase 1 backfill, so the overlay is a no-op and math is byte-identical.

    See ``is_shared_source`` and ``junction_amount_for`` for helpers that
    read the junction directly.
    """
    rows = (
        await session.execute(
            select(CapitalModule, CapitalModuleProject)
            .join(
                CapitalModuleProject,
                CapitalModuleProject.capital_module_id == CapitalModule.id,
            )
            .where(
                CapitalModule.scenario_id == scenario_id,
                CapitalModuleProject.project_id == project_id,
            )
            .order_by(CapitalModule.stack_position)
        )
    ).all()
    # Phase 2c2 (2026-05-21): build a milestone_map from every FK referenced
    # by the loaded modules and junctions, then overlay milestone-derived phase
    # strings onto module.active_phase_start / active_phase_end before the
    # junction-amount overlay. This makes downstream engine reads of the
    # legacy string field (loan pre-op months, _APS_TO_USE_PHASE lookups,
    # refi-event activation) rename-safe and trigger-chain aware without
    # threading a milestone_map through every call site.
    milestone_ids: set[UUID] = set()
    for module, junction in rows:
        for attr_obj, attr_name in (
            (module, "active_from_milestone_id"),
            (module, "active_to_milestone_id"),
            (junction, "active_from_milestone_id"),
            (junction, "active_to_milestone_id"),
        ):
            mid = getattr(attr_obj, attr_name, None)
            if mid:
                milestone_ids.add(mid)
    milestone_map: dict[UUID, Milestone] = {}
    if milestone_ids:
        ms_rows = (await session.execute(
            select(Milestone).where(Milestone.id.in_(milestone_ids))
        )).scalars().all()
        milestone_map = {m.id: m for m in ms_rows}

    modules: list[CapitalModule] = []
    for module, junction in rows:
        if milestone_map:
            _apply_milestone_fk_overlay_inplace(module, junction, milestone_map)
        _apply_junction_overlay_inplace(session, module, junction)
        modules.append(module)
    if modules:
        # Persist the overlays as a single batched operation so later
        # session.refresh(cm, ["source"]) calls re-read the overlaid amount
        # from the DB rather than wiping it.
        await session.flush()
        return modules

    # Self-heal: modules created after migration 0048 (deal creation path,
    # setup-complete handler, etc.) don't all insert junction rows. If this
    # scenario has modules but no junction rows pointing at this project,
    # and the scenario has exactly one project, auto-create the junction
    # (matching what the 0048 backfill would have produced) and return the
    # now-attached modules. No-op for genuinely multi-project scenarios
    # where divergent attachment is intentional.
    all_modules = list((await session.execute(
        select(CapitalModule)
        .where(CapitalModule.scenario_id == scenario_id)
        .order_by(CapitalModule.stack_position)
    )).scalars())
    if not all_modules:
        return []
    n_projects = int((await session.execute(
        select(func.count()).select_from(Project).where(Project.scenario_id == scenario_id)
    )).scalar_one())
    if n_projects != 1:
        return modules  # empty — don't guess attachment in multi-project scenarios
    already_attached = set((await session.execute(
        select(CapitalModuleProject.capital_module_id)
        .where(CapitalModuleProject.project_id == project_id)
    )).scalars())
    for cm in all_modules:
        if cm.id in already_attached:
            continue
        session.add(CapitalModuleProject(
            capital_module_id=cm.id,
            project_id=project_id,
            amount=Decimal(str((cm.source or {}).get("amount") or 0)),
            active_from=cm.active_phase_start,
            active_to=cm.active_phase_end,
            active_from_milestone_id=getattr(cm, "active_from_milestone_id", None),
            active_to_milestone_id=getattr(cm, "active_to_milestone_id", None),
            auto_size=bool((cm.source or {}).get("auto_size")),
        ))
    await session.flush()
    _diag(f"self-healed junction: scenario={scenario_id} project={project_id} attached={len(all_modules)}")

    # Overlay module-level milestone FK onto the freshly attached modules so
    # downstream engine reads of active_phase_start respect FK over legacy
    # string here too. (Self-healed junctions have no per-project override yet,
    # so only module-FKs matter on this branch.)
    self_heal_milestone_ids: set[UUID] = {
        mid for cm in all_modules
        for mid in (
            getattr(cm, "active_from_milestone_id", None),
            getattr(cm, "active_to_milestone_id", None),
        )
        if mid
    }
    if self_heal_milestone_ids:
        ms_rows = (await session.execute(
            select(Milestone).where(Milestone.id.in_(self_heal_milestone_ids))
        )).scalars().all()
        self_heal_map = {m.id: m for m in ms_rows}
        for cm in all_modules:
            from_phase = _phase_string_from_milestone_id(
                getattr(cm, "active_from_milestone_id", None), self_heal_map
            )
            if from_phase:
                cm.active_phase_start = from_phase
            to_phase = _phase_string_from_milestone_id(
                getattr(cm, "active_to_milestone_id", None), self_heal_map
            )
            if to_phase:
                cm.active_phase_end = to_phase
    return all_modules


async def is_shared_source(
    session: AsyncSession, capital_module_id: UUID
) -> bool:
    """Return True if the CapitalModule is attached to >1 Project via junction.

    Used by the Underwriting rollup to branch on shared-Source display and
    by future Phase 2f joint-draw logic. For every production deal today
    (1:1 backfill), always returns False.
    """
    count = (
        await session.execute(
            select(func.count())
            .select_from(CapitalModuleProject)
            .where(CapitalModuleProject.capital_module_id == capital_module_id)
        )
    ).scalar_one()
    return int(count) > 1


async def junction_amount_for(
    session: AsyncSession,
    capital_module_id: UUID,
    project_id: UUID,
) -> Decimal | None:
    """Return the per-project amount from the junction row, or None if the
    module isn't attached to that project. Decimal, not float, because this
    feeds financial math.
    """
    row = (
        await session.execute(
            select(CapitalModuleProject.amount).where(
                CapitalModuleProject.capital_module_id == capital_module_id,
                CapitalModuleProject.project_id == project_id,
            )
        )
    ).scalar_one_or_none()
    return Decimal(str(row)) if row is not None else None


async def is_shared_source(
    session: AsyncSession, capital_module_id: UUID
) -> bool:
    """Return True if the CapitalModule is attached to >1 Project via junction.

    Used by the Underwriting rollup to branch on shared-Source display and
    by future Phase 2f joint-draw logic. For every production deal today
    (1:1 backfill), always returns False.
    """
    count = (
        await session.execute(
            select(func.count())
            .select_from(CapitalModuleProject)
            .where(CapitalModuleProject.capital_module_id == capital_module_id)
        )
    ).scalar_one()
    return int(count) > 1


async def junction_amount_for(
    session: AsyncSession,
    capital_module_id: UUID,
    project_id: UUID,
) -> Decimal | None:
    """Return the per-project amount from the junction row, or None if the
    module isn't attached to that project. Decimal, not float, because this
    feeds financial math.
    """
    row = (
        await session.execute(
            select(CapitalModuleProject.amount).where(
                CapitalModuleProject.capital_module_id == capital_module_id,
                CapitalModuleProject.project_id == project_id,
            )
        )
    ).scalar_one_or_none()
    return Decimal(str(row)) if row is not None else None


async def _purge_existing_outputs(session: AsyncSession, deal_model_id: UUID) -> None:
    """Scenario-wide purge — deletes every output row for the scenario.

    Kept for anything that still wants to wipe the whole scenario at once;
    the per-project engine path now prefers :func:`_purge_project_outputs`
    so an iteration doesn't wipe its siblings' results mid-loop.
    """
    await session.execute(
        delete(CashFlowLineItem).where(CashFlowLineItem.scenario_id == deal_model_id)
    )
    await session.execute(delete(CashFlow).where(CashFlow.scenario_id == deal_model_id))
    await session.execute(
        delete(OperationalOutputs).where(OperationalOutputs.scenario_id == deal_model_id)
    )
    await session.execute(
        delete(CapitalDrawEvent).where(CapitalDrawEvent.scenario_id == deal_model_id)
    )


async def _purge_project_outputs(
    session: AsyncSession, deal_model_id: UUID, project_id: UUID
) -> None:
    """Purge a single project's output rows from the scenario.

    Also deletes legacy rows on this scenario where ``project_id IS NULL``
    — these exist only if migration 0050's backfill was skipped (never the
    case in practice, but the guard keeps the engine resilient).
    """
    for model in (CashFlowLineItem, CashFlow, OperationalOutputs, CapitalDrawEvent):
        await session.execute(
            delete(model).where(
                model.scenario_id == deal_model_id,
                (model.project_id == project_id) | (model.project_id.is_(None)),
            )
        )


# NOTE: _MILESTONE_TYPE_TO_PHASE_KEY and _milestone_dates_from_orm extracted
# to cashflow_compile.py (re-imported at top of this file).


# NOTE: _build_phase_plan, _apply_milestone_phase_overrides, _phase_milestone_key,
# _coerce_milestone_date, _calendar_month_count extracted to cashflow_compile.py
# (re-imported at top of this file).


# NOTE: _CONSTRUCTION_PERIOD_TYPES + _APS_TO_RANK + _resolve_horizon_months
# extracted to cashflow_compile.py (re-imported at top of this file).
# main's _resolve_horizon_months + signature change to _build_phase_plan
# (capital_modules, orm_milestones params) ported into cashflow_compile.py.


# NOTE: _module_rank, _eligible_retirers, _resolve_vehicle,
# _resolve_active_end_rank extracted to cashflow_compile.py.


# (_resolve_vehicle and _resolve_active_end_rank extracted to cashflow_compile.py)


# Maps UseLinePhase string values to the PeriodType(s) where the outflow fires.
# "construction" covers all building-work phases so it fires regardless of project type
# (acquisition uses minor_renovation; value_add uses major_renovation;
#  new_construction uses construction). "pre_construction" falls back to acquisition.
_USE_LINE_PHASE_MAP: dict[str, set[PeriodType]] = {
    "acquisition":     {PeriodType.acquisition},
    "pre_construction":{PeriodType.pre_construction},
    "construction":    {PeriodType.construction, PeriodType.major_renovation, PeriodType.minor_renovation, PeriodType.conversion},
    "renovation":      {PeriodType.minor_renovation, PeriodType.major_renovation},
    "conversion":      {PeriodType.conversion},
    "operation":            {PeriodType.lease_up, PeriodType.stabilized},
    "operation_lease_up":   {PeriodType.lease_up},
    "operation_stabilized": {PeriodType.stabilized},
    "exit":            {PeriodType.exit},
    "other":           {PeriodType.acquisition},
}

# Phase B: milestone_type → period_types mapping for FK-anchored UseLines.
# When a UseLine has active_from_milestone_id set, we resolve period_types from
# the milestone type rather than the legacy phase string.
_MILESTONE_TYPE_TO_PERIOD_TYPES: dict[str, set[PeriodType]] = {
    "close":                {PeriodType.acquisition},
    "under_contract":       {PeriodType.acquisition},
    "offer_made":           {PeriodType.acquisition},
    "pre_development":      {PeriodType.pre_construction},
    "construction":         {PeriodType.construction, PeriodType.major_renovation, PeriodType.minor_renovation, PeriodType.conversion},
    "operation_lease_up":   {PeriodType.lease_up},
    "operation_stabilized": {PeriodType.stabilized},
    "divestment":           {PeriodType.exit},
}


def _period_types_in_range(
    from_types: set[PeriodType],
    to_types: set[PeriodType],
    phases: list,
) -> set[PeriodType]:
    """Return all PeriodTypes that appear between from_types and to_types in the phase plan (inclusive)."""
    result: set[PeriodType] = set()
    in_range = False
    for p in phases:
        if p.period_type in from_types:
            in_range = True
        if in_range:
            result.add(p.period_type)
            if p.period_type in to_types:
                break
    return result or from_types


def _build_use_line_phase_overrides(
    use_lines: list,
    milestone_map: dict,
    phases: list,
) -> dict:
    """Pre-compute {use_line.id: set[PeriodType]} for UseLines with milestone FKs.

    UseLines without active_from_milestone_id are not included; the engine
    falls back to _USE_LINE_PHASE_MAP for those.
    """
    overrides: dict = {}
    for ul in use_lines:
        from_id = getattr(ul, "active_from_milestone_id", None)
        if not from_id:
            continue
        m_from = milestone_map.get(from_id)
        if m_from is None:
            continue
        mt_from = str(getattr(m_from, "milestone_type", "") or "").replace("MilestoneType.", "")
        from_types = _MILESTONE_TYPE_TO_PERIOD_TYPES.get(mt_from, set())
        if not from_types:
            continue
        to_id = getattr(ul, "spread_to_milestone_id", None)
        if to_id:
            m_to = milestone_map.get(to_id)
            if m_to is not None:
                mt_to = str(getattr(m_to, "milestone_type", "") or "").replace("MilestoneType.", "")
                to_types = _MILESTONE_TYPE_TO_PERIOD_TYPES.get(mt_to, set())
                if to_types:
                    overrides[ul.id] = _period_types_in_range(from_types, to_types, phases)
                    continue
        overrides[ul.id] = from_types

    # Second pass: for first_day non-reserve use lines that have no FK override
    # and whose phase string maps to multiple period_types, limit to the FIRST
    # matching period_type in the phase plan.  This prevents double-firing when
    # phase="operation" maps to {lease_up, stabilized} — the use should fire
    # once at the start of lease_up, not again at the start of stabilized.
    for ul in use_lines:
        if ul.id in overrides:
            continue
        timing = str(getattr(ul, "timing_type", "first_day")).replace("UseLineTiming.", "")
        if timing not in ("first_day", "lump_sum"):
            continue
        label = getattr(ul, "label", "")
        if label in _BALANCE_ONLY_LABELS:
            continue  # reserves intentionally re-draw at each phase activation
        phase_key = str(getattr(ul, "phase", "") or "").replace("UseLinePhase.", "")
        phase_types = _USE_LINE_PHASE_MAP.get(phase_key, set())
        if len(phase_types) <= 1:
            continue  # single period_type — no double-fire risk
        for p in phases:
            if p.period_type in phase_types:
                overrides[ul.id] = {p.period_type}
                break

    return overrides


def _build_use_line_spread_months(
    use_lines: list,
    ul_phase_overrides: dict,
    phases: list,
) -> tuple[dict, dict]:
    """Pre-compute total spread months for spread-timing UseLines that span multiple phases.

    Returns:
        spread_total_months: {ul_id: total_months_in_range}
        spread_last_phase:   {ul_id: (last_period_type, last_phase_months)}

    Only populated for use lines with milestone FK overrides that cover more than
    one phase. Single-phase lines fall back to the per-phase logic in the engine.
    """
    total_months: dict = {}
    last_phase: dict = {}
    for ul in use_lines:
        timing = str(getattr(ul, "timing_type", "first_day")).replace("UseLineTiming.", "")
        if timing not in ("spread", "spread_across_range"):
            continue
        active_types = ul_phase_overrides.get(ul.id)
        if not active_types:
            continue
        t = 0
        last_pt = None
        last_pm = 0
        for p in phases:
            if p.period_type in active_types:
                t += p.months
                last_pt = p.period_type
                last_pm = p.months
        if t > 0:
            total_months[ul.id] = t
            if last_pt is not None:
                last_phase[ul.id] = (last_pt, last_pm)
    return total_months, last_phase


def _is_debt_cm(m: object) -> bool:
    """Return True if the capital module is a debt instrument (vehicle_type == "debt")."""
    vt = str(getattr(m, "vehicle_type", None) or "").replace("VehicleType.", "")
    return vt == "debt"

def _reserve_holding_loan(capital_modules: list):
    """The loan the operating reserve is held with, or None (the default)."""
    for m in capital_modules:
        if _is_debt_cm(m) and (getattr(m, "source", None) or {}).get("reserve_returned_at_payoff"):
            return m
    return None


def _payoff_row(module, capital_modules: list, cash_flow_rows: list, phases: list | None):
    """The month a loan is paid off: the month it is replaced when its
    lender's commitment ends, else the first month of the loan that
    refinances it, else the sale month, else the last month."""
    sale = next((r for r in cash_flow_rows if r.period_type == PeriodType.exit), cash_flow_rows[-1])
    rep = _replacement_for(module)
    if rep is not None and phases is not None:
        at = _loan_start_abs_month(module, phases) + rep.loan_month
        return next((r for r in cash_flow_rows if r.period >= at), sale)
    vehicle, retirer = _resolve_vehicle(module, capital_modules)
    if vehicle == "source" and retirer is not None and phases is not None:
        at = _loan_start_abs_month(retirer, phases)
        return next((r for r in cash_flow_rows if r.period >= at), sale)
    return sale


def _hold_reserve_until_payoff(
    deal_uuid, capital_modules: list, use_lines: list, cash_flow_rows: list,
    net_cash_flow_series: list, line_item_rows: list, phases: list | None = None,
) -> Decimal:
    """Borrow the operating reserve in full and hand it back at the end.

    Today (no loan marked): the Operating Reserve is a cost the sources
    cover, but the cash flow only spends what the short months need, so the
    rest is never drawn (the waterfall leaves the last loan under-drawn).

    With a loan marked ``source.reserve_returned_at_payoff``: the part the
    cash flow never spends - the smaller of the Operating Reserve line and
    (all non-exit costs less every month's shortfall) - goes out in the
    first month as a deposit and comes back in the month that loan is paid
    off: when another loan refinances it, else the sale month (the last
    month when there is no sale). Every source is then drawn in full, as
    bonds issued at closing are. Mutates the rows; returns the amount.

    Interest paid from the budget is the other cost the cash flow never
    spends (the loan pays nothing in its pre-funded months). With a loan
    marked it is set aside in cash in the first month and not handed back:
    it is what those months' interest was paid from. Without this the last
    loan stayed under-drawn by it, and a junior loan paid from leftover
    cash earned interest on less than its amount."""
    holder = _reserve_holding_loan(capital_modules)
    if not cash_flow_rows or holder is None:
        return ZERO
    never = _never_spent(use_lines, cash_flow_rows)   # before either booking moves a month
    held = _hold_operating_reserve(
        deal_uuid, holder, capital_modules, use_lines, cash_flow_rows,
        net_cash_flow_series, line_item_rows, phases, never,
    )
    aside = _set_aside_prefunded_interest(
        deal_uuid, use_lines, cash_flow_rows, net_cash_flow_series, line_item_rows, never - held,
    )
    # The lease-up reserve is sized from the lease-up curve at today's rents;
    # the months themselves carry growth, so a little of it can go undrawn.
    # That part is held and handed back like the operating reserve.
    lease_up = sum(
        (_to_decimal(ul.amount) for ul in use_lines
         if getattr(ul, "label", "") == "Operating Deficit Reserve"),
        ZERO,
    )
    _book_held(
        deal_uuid, holder, capital_modules, cash_flow_rows, net_cash_flow_series, line_item_rows,
        phases, _q(min(lease_up, never - held - aside)),
        "Operating Deficit Reserve — unused part held", "Operating Deficit Reserve — unused part handed back",
    )
    return held


def _never_spent(use_lines: list, cash_flow_rows: list) -> Decimal:
    """Costs the sources raise that no month of the cash flow pays: all
    non-exit costs less every month's shortfall."""
    costs = sum(
        (_to_decimal(ul.amount) for ul in use_lines
         if str(getattr(ul.phase, "value", ul.phase) or "") != "exit"),
        ZERO,
    )
    shortfalls = sum(
        (-_to_decimal(r.net_cash_flow) for r in cash_flow_rows if _to_decimal(r.net_cash_flow) < ZERO),
        ZERO,
    )
    return costs - shortfalls


#: The cost line that holds interest paid from the budget.
_PREFUNDED_INTEREST_LABEL = "Interest Reserve"


def _set_aside_prefunded_interest(
    deal_uuid, use_lines: list, cash_flow_rows: list, net_cash_flow_series: list,
    line_item_rows: list, room: Decimal,
) -> Decimal:
    """Book the pre-funded interest the cash flow never pays as cash set
    aside in the first month. ``room`` is what is still never spent once
    the operating reserve's deposit is counted."""
    prefunded = sum(
        (_to_decimal(ul.amount) for ul in use_lines
         if getattr(ul, "label", "") == _PREFUNDED_INTEREST_LABEL),
        ZERO,
    )
    amount = _q(min(prefunded, room))
    if amount < ONE:
        return ZERO
    first = cash_flow_rows[0]
    first.net_cash_flow = _q(_to_decimal(first.net_cash_flow) - amount)
    net_cash_flow_series[0] = _q(_to_decimal(net_cash_flow_series[0]) - amount)
    line_item_rows.append(_expense_line_item(
        deal_uuid, first.period, LineItemCategory.capital_event,
        "Interest Reserve — set aside at closing", amount,
        {"phase": first.period_type.value, "direction": "outflow", "detail": "interest_set_aside"},
    ))
    return amount


def _hold_operating_reserve(
    deal_uuid, holder, capital_modules: list, use_lines: list, cash_flow_rows: list,
    net_cash_flow_series: list, line_item_rows: list, phases: list | None, never: Decimal,
) -> Decimal:
    """The operating reserve's deposit and its return (see
    ``_hold_reserve_until_payoff``). Returns the amount held, zero when
    nothing is."""
    reserve = sum(
        (_to_decimal(ul.amount) for ul in use_lines
         if getattr(ul, "label", "") == "Operating Reserve"),
        ZERO,
    )
    return _book_held(
        deal_uuid, holder, capital_modules, cash_flow_rows, net_cash_flow_series, line_item_rows,
        phases, _q(min(reserve, never)),
        "Operating Reserve — deposit held", "Operating Reserve — handed back",
    )


def _book_held(
    deal_uuid, holder, capital_modules: list, cash_flow_rows: list, net_cash_flow_series: list,
    line_item_rows: list, phases: list | None, held: Decimal, deposit_label: str, return_label: str,
) -> Decimal:
    """Book ``held`` going out in the first month and coming back in the
    month ``holder`` is paid off. Returns the amount, zero when under $1
    or when the two months are the same."""
    if held < ONE:
        return ZERO
    first = cash_flow_rows[0]
    last = _payoff_row(holder, capital_modules, cash_flow_rows, phases)
    if last is first:
        return ZERO
    for row, sign, label, direction in (
        (first, -1, deposit_label, "outflow"),
        (last, 1, return_label, "inflow"),
    ):
        row.net_cash_flow = _q(_to_decimal(row.net_cash_flow) + sign * held)
        idx = cash_flow_rows.index(row)
        net_cash_flow_series[idx] = _q(_to_decimal(net_cash_flow_series[idx]) + sign * held)
        line_item_rows.append(_expense_line_item(
            deal_uuid, row.period, LineItemCategory.capital_event, label, held,
            {"phase": row.period_type.value, "direction": direction, "detail": "reserve_held"},
        ))
    return held


#: How the engine's own opening-deposit line is told from a typed one.
_RESERVE_OPENING_NOTE = "Auto-computed: the replacement reserve's opening deposit"


async def _write_reserve_opening_line(session: AsyncSession, inputs, use_lines: list, project_id) -> None:
    """Keep the "Replacement Reserve — opening deposit" cost line in step
    with the property's plan (app/engines/reserve_account.py): a real cost
    at closing that the sources are sized to raise. No plan, or no opening
    deposit: the engine's own line goes; one someone typed stays."""
    if not project_id:
        return
    plan = _read_reserve_plan(getattr(inputs, "replacement_reserve_plan", None))
    amount = _whole_dollar(plan.opening_deposit) if plan is not None else ZERO
    existing = next((
        ul for ul in use_lines
        if (getattr(ul, "label", "") or "") == _RESERVE_OPENING_LABEL
        and (getattr(ul, "notes", "") or "").startswith(_RESERVE_OPENING_NOTE)
    ), None)
    if amount <= ZERO:
        if existing is not None:
            use_lines.remove(existing)
            await session.delete(existing)
        return
    if existing is not None:
        existing.amount = amount
        session.add(existing)
        return
    row = UseLine(
        project_id=project_id,
        label=_RESERVE_OPENING_LABEL,
        phase="acquisition",
        amount=amount,
        timing_type="first_day",
        cost_category="soft",
        dev_fee_basis_bucket="operating_reserve",
        notes=f"{_RESERVE_OPENING_NOTE}, paid in at closing. Change it under Operating Expenses.",
    )
    session.add(row)
    use_lines.append(row)


def _run_replacement_reserve(
    deal_uuid, inputs, cash_flow_rows: list, net_cash_flow_series: list, line_item_rows: list,
) -> dict | None:
    """Run the replacement reserve as an account when the property's plan
    has capital items (app/engines/reserve_account.py). Each item is paid
    from the balance; the part the balance cannot cover goes out of that
    month's cash; what is left comes back in the sale month (the last month
    when there is no sale). Mutates the rows; returns the account by year,
    or None when there is nothing to track (the reserve is treated as spent)."""
    plan = _read_reserve_plan(getattr(inputs, "replacement_reserve_plan", None))
    if plan is None or not plan.items or not cash_flow_rows:
        return None
    run = _run_reserve_account(plan, [_to_decimal(r.capex_reserve) for r in cash_flow_rows])

    def book(row, label: str, amount: Decimal, direction: str, detail: str) -> None:
        amount = _q(amount)
        sign = {"inflow": ONE, "outflow": -ONE}.get(direction, ZERO)
        if sign != ZERO:
            row.net_cash_flow = _q(_to_decimal(row.net_cash_flow) + sign * amount)
            idx = cash_flow_rows.index(row)
            net_cash_flow_series[idx] = _q(_to_decimal(net_cash_flow_series[idx]) + sign * amount)
        line_item_rows.append(_expense_line_item(
            deal_uuid, row.period, LineItemCategory.capital_event, label, amount,
            {"phase": row.period_type.value, "direction": direction, "detail": detail},
        ))

    for month, label, amount in run.from_reserve:
        book(cash_flow_rows[month], f"{label} — from the replacement reserve", amount,
             "informational", "reserve_account_item")
    for month, label, amount in run.beyond:
        book(cash_flow_rows[month], f"{label} — beyond the replacement reserve", amount,
             "outflow", "reserve_account_beyond")
    if run.returned >= ONE:
        sale = next((r for r in cash_flow_rows if r.period_type == PeriodType.exit), cash_flow_rows[-1])
        book(sale, _RESERVE_RETURNED_LABEL, run.returned, "inflow", "reserve_account_returned")
    return run.table


def _is_reserve_fund_row(ul, module_id) -> bool:
    return (
        getattr(ul, "source_capital_module_id", None) == module_id
        and (getattr(ul, "label", "") or "").endswith(_RESERVE_FUND_SUFFIX)
    )


def _reserve_fund_amount(module, phases: list, share: Decimal = ONE) -> Decimal:
    """What the loan's own reserve fund holds (app/engines/reserve_fund.py),
    on the loan's amount as it stands. Zero with no settings. ``share`` is
    this property's part of a set amount on a loan several properties share."""
    src = getattr(module, "source", None) or {}
    fund = _read_reserve_fund(src) if _is_debt_cm(module) else None
    if fund is None:
        return ZERO
    par = _to_decimal(src.get("amount") or 0)
    if fund.amount is not None:
        return _whole_dollar(fund.amount * share)
    if _leftover_cash_terms(src) is not None:
        # No scheduled payment to measure: its interest at the stated rate.
        yearly = par * _percent(_to_decimal(src.get("interest_rate_pct") or 0))
    else:
        years = _loan_year_ds_per_dollar(module, phases) if par > ZERO else []
        yearly = par * max(years) if years else ZERO
    return _whole_dollar(fund.size(yearly_payment=yearly))


async def _set_reserve_fund_shares(session: AsyncSession, capital_modules: list, project_id) -> dict:
    """This property's part of each *set* reserve fund amount. A loan shared
    by several properties holds one fund: the set amount is split by each
    property's share of the loan (evenly until the loan has an amount), so
    the properties add up to the figure entered. Months of payments need no
    split - they are measured on each property's own share of the loan."""
    by_id = {}
    for m in capital_modules:
        fund = _read_reserve_fund(getattr(m, "source", None)) if _is_debt_cm(m) else None
        if fund is not None and fund.amount is not None:
            by_id[m.id] = m
    return await _loan_shares(session, by_id, project_id)


async def _loan_shares(session: AsyncSession, by_id: dict, project_id) -> dict:
    """This property's share of each loan in ``by_id`` (id -> loan) that
    other properties share too: its part of the loan's amount, evenly until
    the loan has an amount. A loan only this property holds is left out."""
    if not by_id:
        return {}
    rows = (await session.execute(
        select(CapitalModuleProject).where(CapitalModuleProject.capital_module_id.in_(list(by_id)))
    )).scalars().all()
    shares: dict = {}
    for mid, m in by_id.items():
        mine = _to_decimal((m.source or {}).get("amount") or 0)
        others = [_to_decimal(r.amount or 0) for r in rows
                  if r.capital_module_id == mid and r.project_id != project_id]
        if not others:
            continue
        total = mine + sum(others, ZERO)
        shares[mid] = mine / total if total > ZERO else ONE / Decimal(len(others) + 1)
    return shares


async def _write_reserve_fund_lines(
    session: AsyncSession, capital_modules: list, use_lines: list, project_id, phases: list,
) -> None:
    """Create, update or remove each loan's "<loan> — Reserve Fund" cost
    line. Called before sizing (on the amounts as they stand, so an
    engine-sized loan is sized to raise it) and again when every scheduled
    loan is sized, just before the loans that fill the gap. A change of more
    than a dollar on that second call asks Calculate for another pass."""
    if not project_id:
        return
    # A line whose loan is gone (deleted, or no longer this property's) goes.
    live = {getattr(m, "id", None) for m in capital_modules if _is_debt_cm(m)}
    for ul in list(use_lines):
        if (
            (getattr(ul, "label", "") or "").endswith(_RESERVE_FUND_SUFFIX)
            and (getattr(ul, "notes", "") or "").startswith(_RESERVE_FUND_NOTE)
            and getattr(ul, "source_capital_module_id", None) not in live
        ):
            use_lines.remove(ul)
            await session.delete(ul)
    shares = await _set_reserve_fund_shares(session, capital_modules, project_id)
    for m in capital_modules:
        if not _is_debt_cm(m):
            continue
        mid = getattr(m, "id", None)
        amount = _reserve_fund_amount(m, phases, shares.get(mid, ONE))
        existing = next((ul for ul in use_lines if _is_reserve_fund_row(ul, mid)), None)
        if amount <= ZERO:
            if existing is not None:
                use_lines.remove(existing)
                await session.delete(existing)
            continue
        label = f"{getattr(m, 'label', '') or 'Loan'}{_RESERVE_FUND_SUFFIX}"
        phase = _APS_TO_USE_PHASE.get(str(getattr(m, "active_phase_start", None) or ""), "acquisition")
        from_ms = getattr(m, "active_from_milestone_id", None)
        notes = f"{_RESERVE_FUND_NOTE}, paid in at its start and released when it is paid off. Change it on the loan."
        if existing is not None:
            if abs(_to_decimal(existing.amount) - amount) > ONE:
                session.info[_RESERVE_FUND_MOVED_KEY] = True
            existing.label, existing.amount, existing.phase = label, amount, phase
            existing.active_from_milestone_id = from_ms
            existing.notes = notes
            session.add(existing)
            continue
        session.info[_RESERVE_FUND_MOVED_KEY] = True
        row = UseLine(
            project_id=project_id,
            source_capital_module_id=mid,
            label=label,
            phase=phase,
            active_from_milestone_id=from_ms,
            amount=amount,
            timing_type="first_day",
            cost_category="soft",
            dev_fee_basis_bucket="operating_reserve",
            notes=notes,
        )
        session.add(row)
        use_lines.append(row)


#: How the engine's own tax escrow lines are told from a typed cost line.
_TAX_ESCROW_NOTE = "Auto-computed: the property tax held with this loan until the exemption is granted"


def _is_tax_escrow_row(ul, module_id) -> bool:
    return (
        getattr(ul, "source_capital_module_id", None) == module_id
        and (getattr(ul, "label", "") or "").endswith(_TAX_ESCROW_SUFFIX)
    )


def _tax_escrow_amount(module, use_lines: list, share: Decimal = ONE, own_tax: Decimal = ZERO) -> Decimal:
    """What a loan's tax escrow holds on this property (app/engines/
    reserve_fund.TaxEscrow): a set amount, else months of the yearly tax the
    property would pay without its exemption - the lender's own tax figure,
    else ``own_tax`` (this property's own property tax lines, a year), else
    a percent of this property's purchase price. ``share`` is this
    property's part of a loan several properties share; it splits a set
    amount and the lender's figure (one figure for the loan), not the
    property's own tax or percent of price. Zero with no settings."""
    src = getattr(module, "source", None) or {}
    escrow = _read_tax_escrow(src) if _is_debt_cm(module) else None
    if escrow is None:
        return ZERO
    if escrow.amount is not None:
        return _whole_dollar(escrow.amount * share)
    uw = src.get("underwriting") if isinstance(src.get("underwriting"), dict) else {}
    lender_tax = _to_decimal(uw.get("property_tax_annual") or 0)
    if lender_tax > ZERO:
        yearly = lender_tax * share
    elif own_tax > ZERO:
        yearly = own_tax
    elif escrow.tax_rate_pct is not None:
        yearly = _purchase_price(use_lines) * _percent(escrow.tax_rate_pct)
    else:
        yearly = ZERO
    return _whole_dollar(escrow.size(yearly_tax=yearly))


async def _known_program_covers(session: AsyncSession, deal_model: Scenario,
                                project: Project) -> tuple[bool, str | None, list[str]]:
    """(covered, city, cities with a known program): whether one of the
    organization's exemption programs runs in the property's city. A
    property whose city is unknown is taken as covered (nothing to judge by)."""
    from app.models.deal import Deal
    from app.settings.affordable import load_affordable_config

    place = await _property_place(session, project)
    if not place:
        return True, None, []
    org_id = (await session.execute(
        select(Deal.org_id).where(Deal.id == deal_model.deal_id))).scalar_one_or_none()
    rule_sets, _bar = await load_affordable_config(session, org_id)
    known = [str(p) for rule in rule_sets.values() for p in (rule.get("places") or [])]
    return any(_aff_covers(rule, place) for rule in rule_sets.values()), place, known


class _ScaledTaxLine:
    """A property tax line charged at a share of itself, for an exemption that
    covers only part of the tax. Reads through to the line; never written."""

    def __init__(self, line, factor: Decimal) -> None:
        self._line = line
        self.annual_amount = _to_decimal(line.annual_amount) * factor
        per = getattr(line, "per_value", None)
        self.per_value = _to_decimal(per) * factor if per is not None else None

    def __getattr__(self, name: str):
        return getattr(self._line, name)


def _no_tax_exempt_share(capital_modules: list) -> Decimal:
    """The share of the property tax a no-tax escrow exempts (1 = all): the
    largest any loan on the property states."""
    best = ZERO
    for m in capital_modules:
        if not _is_debt_cm(m):
            continue
        escrow = _read_tax_escrow(getattr(m, "source", None) or {})
        if escrow is not None and escrow.no_tax:
            best = max(best, escrow.exempt_share)
    return best


def _pays_no_property_tax(capital_modules: list) -> bool:
    """True when a loan on this property holds a tax escrow saying the
    exemption reaches back to closing (``tax_escrow.no_tax``)."""
    for m in capital_modules:
        if not _is_debt_cm(m):
            continue
        escrow = _read_tax_escrow(getattr(m, "source", None) or {})
        if escrow is not None and escrow.no_tax:
            return True
    return False


async def _write_tax_escrow_lines(session: AsyncSession, capital_modules: list, use_lines: list, project_id,
                                  own_tax: Decimal = ZERO, charged: bool = False) -> None:
    """Create, update or remove each loan's "<loan> — Tax Escrow" cost line
    (paid in at the loan's start, so the financing is sized to raise it).
    ``charged``: the deal pays its property tax although a loan says the
    exemption reaches back to closing (no known program in its city): such
    a loan's escrow, held for an exemption that is not coming, is not raised
    (FOLLOWUPS 324 ruling 6, Steph 12-22)."""
    if not project_id:
        return
    live = {getattr(m, "id", None) for m in capital_modules if _is_debt_cm(m)}
    for ul in list(use_lines):
        if (
            (getattr(ul, "label", "") or "").endswith(_TAX_ESCROW_SUFFIX)
            and (getattr(ul, "notes", "") or "").startswith(_TAX_ESCROW_NOTE)
            and getattr(ul, "source_capital_module_id", None) not in live
        ):
            use_lines.remove(ul)
            await session.delete(ul)
    split = {}
    for m in capital_modules:
        src = getattr(m, "source", None) or {}
        escrow = _read_tax_escrow(src) if _is_debt_cm(m) else None
        uw = src.get("underwriting") if isinstance(src.get("underwriting"), dict) else {}
        if escrow is not None and (escrow.amount is not None or _to_decimal(uw.get("property_tax_annual") or 0) > ZERO):
            split[m.id] = m
    shares = await _loan_shares(session, split, project_id)
    for m in capital_modules:
        if not _is_debt_cm(m):
            continue
        mid = getattr(m, "id", None)
        amount = _tax_escrow_amount(m, use_lines, shares.get(mid, ONE), own_tax)
        _escrow = _read_tax_escrow(getattr(m, "source", None) or {})
        if charged and _escrow is not None and _escrow.no_tax:
            amount = ZERO
        existing = next((ul for ul in use_lines if _is_tax_escrow_row(ul, mid)), None)
        if amount <= ZERO:
            if existing is not None:
                use_lines.remove(existing)
                await session.delete(existing)
            continue
        label = f"{getattr(m, 'label', '') or 'Loan'}{_TAX_ESCROW_SUFFIX}"
        phase = _APS_TO_USE_PHASE.get(str(getattr(m, "active_phase_start", None) or ""), "acquisition")
        from_ms = getattr(m, "active_from_milestone_id", None)
        notes = (f"{_TAX_ESCROW_NOTE}: paid in at the loan's start and handed back when the exemption "
                 "is granted (at the latest when the loan is paid off). Change it on the loan.")
        if existing is not None:
            # A split that followed the loan's shares as they moved asks for
            # another pass (a new line is written before sizing: no need).
            if abs(_to_decimal(existing.amount) - amount) > ONE:
                session.info[_RESERVE_FUND_MOVED_KEY] = True
            existing.label, existing.amount, existing.phase = label, amount, phase
            existing.active_from_milestone_id = from_ms
            existing.notes = notes
            session.add(existing)
            continue
        row = UseLine(
            project_id=project_id,
            source_capital_module_id=mid,
            label=label,
            phase=phase,
            active_from_milestone_id=from_ms,
            amount=amount,
            timing_type="first_day",
            cost_category="soft",
            dev_fee_basis_bucket="operating_reserve",
            notes=notes,
        )
        session.add(row)
        use_lines.append(row)


def _release_tax_escrows(
    deal_uuid, capital_modules: list, use_lines: list, cash_flow_rows: list,
    net_cash_flow_series: list, line_item_rows: list, phases: list,
) -> Decimal:
    """Book each loan's tax escrow coming back: in the month its exemption
    is granted (``released_month`` months after the loan starts), but never
    later than the month the loan is paid off (``_payoff_row``), which is
    also when it comes back with no month typed. Mutates the rows; returns
    the total."""
    total = ZERO
    if not cash_flow_rows:
        return total
    for m in capital_modules:
        mid = getattr(m, "id", None)
        line = next((ul for ul in use_lines if _is_tax_escrow_row(ul, mid)), None)
        held = _q(_to_decimal(line.amount)) if line is not None else ZERO
        if held <= ZERO:
            continue
        escrow = _read_tax_escrow(getattr(m, "source", None))
        row = _payoff_row(m, capital_modules, cash_flow_rows, phases)
        if escrow is not None and escrow.released_month is not None:
            at = _loan_fund_abs_month(m, phases) + escrow.released_month
            granted = next((r for r in cash_flow_rows if r.period >= at), row)
            if granted.period < row.period:
                row = granted
        row.net_cash_flow = _q(_to_decimal(row.net_cash_flow) + held)
        idx = cash_flow_rows.index(row)
        net_cash_flow_series[idx] = _q(_to_decimal(net_cash_flow_series[idx]) + held)
        line_item_rows.append(_expense_line_item(
            deal_uuid, row.period, LineItemCategory.capital_event,
            f"{getattr(m, 'label', '') or 'Loan'}{_TAX_ESCROW_RELEASE_SUFFIX}", held,
            {"phase": row.period_type.value, "direction": "inflow", "detail": "tax_escrow_released",
             "capital_module_id": str(mid)},
        ))
        total += held
    return total


#: A converting loan's fees for its pre-funded months, as a cost line.
_PREFUNDED_FEES_SUFFIX = " — Fees During Construction"
_PREFUNDED_FEES_NOTE = "Auto-computed: this loan's yearly fees for the months its interest is pre-funded"


def _prefunded_fee_amount(module, phases: list, only_label: str | None = None) -> Decimal:
    """What a converting loan owes in yearly fees over the months its
    interest is pre-funded, on its amount as it stands (FOLLOWUPS 285 area
    10). Zero for a loan that does not convert, has no fees, or has no
    pre-funded months. ``only_label`` counts one fee alone."""
    fees = _loan_fees(module)
    if only_label is not None:
        fees = tuple(f for f in fees if f.label == only_label)
    if not fees:
        return ZERO
    mm = _build_milestone_month_map(phases)
    conv_month = _conversion_month(module, phases, mm)
    if conv_month is None:
        return ZERO
    src = getattr(module, "source", None) or {}
    carry = getattr(module, "carry", None) or {}
    principal = _to_decimal(src.get("amount") or 0)
    if principal <= ZERO:
        return ZERO
    start_abs = _loan_start_abs_month(module, phases)
    schedule = _effective_carry_schedule(module) or _schedule_from_legacy_carry(carry, src)
    resolved = _resolve_carry_schedule(schedule, mm, start_abs)
    sched = _build_loan_schedule(
        principal=principal, phases=resolved,
        n_months=max(0, mm.get("_total", 0) - start_abs),
        base_rate_pct=src.get("interest_rate_pct") or carry.get("io_rate_pct"),
        base_amort_years=src.get("amort_term_years"),
        terms=_payment_terms_from_carry(carry) if _has_custom_payments(carry) else _PaymentTerms(),
    )
    return _whole_dollar(_prefunded_fees(
        sched, lambda lm: str(_carry_for_loan_month(resolved, lm).get("carry_type") or "none"),
        principal, fees, conv_month,
    ))


async def _write_loan_cost_lines(
    session: AsyncSession, capital_modules: list, use_lines: list, project_id, *,
    suffix: str, note: str, tail: str, bucket: str, amount_of,
) -> None:
    """Create, update or remove one automatic cost line per loan, "<loan>
    <suffix>", paid at the loan's start so the sources raise it. It is told
    from a typed line by its note. ``amount_of(module)`` gives the amount
    (zero or less = no line). A change of more than a dollar asks Calculate
    for another pass (the reserve fund's own flag)."""
    if not project_id:
        return

    def is_mine(ul, module_id=None) -> bool:
        return (
            (getattr(ul, "label", "") or "").endswith(suffix)
            and (getattr(ul, "notes", "") or "").startswith(note)
            and (module_id is None or getattr(ul, "source_capital_module_id", None) == module_id)
        )

    live = {getattr(m, "id", None) for m in capital_modules if _is_debt_cm(m)}
    for ul in list(use_lines):
        if is_mine(ul) and getattr(ul, "source_capital_module_id", None) not in live:
            use_lines.remove(ul)
            await session.delete(ul)
    for m in capital_modules:
        if not _is_debt_cm(m):
            continue
        mid = getattr(m, "id", None)
        amount = amount_of(m)
        existing = next((ul for ul in use_lines if is_mine(ul, mid)), None)
        if amount <= ZERO:
            if existing is not None:
                use_lines.remove(existing)
                await session.delete(existing)
            continue
        label = f"{getattr(m, 'label', '') or 'Loan'}{suffix}"
        phase = _APS_TO_USE_PHASE.get(str(getattr(m, "active_phase_start", None) or ""), "acquisition")
        from_ms = getattr(m, "active_from_milestone_id", None)
        notes = f"{note}{tail}"
        if existing is not None:
            if abs(_to_decimal(existing.amount) - amount) > ONE:
                session.info[_RESERVE_FUND_MOVED_KEY] = True
            existing.label, existing.amount, existing.phase = label, amount, phase
            existing.active_from_milestone_id = from_ms
            existing.notes = notes
            session.add(existing)
            continue
        session.info[_RESERVE_FUND_MOVED_KEY] = True
        row = UseLine(
            project_id=project_id,
            source_capital_module_id=mid,
            label=label,
            phase=phase,
            active_from_milestone_id=from_ms,
            amount=amount,
            timing_type="first_day",
            cost_category="soft",
            dev_fee_basis_bucket=bucket,
            notes=notes,
        )
        session.add(row)
        use_lines.append(row)


async def _write_prefunded_fee_lines(
    session: AsyncSession, capital_modules: list, use_lines: list, project_id, phases: list,
) -> None:
    """Each converting loan's "<loan> — Fees During Construction" cost
    line: the yearly fees it owes in the months its interest is pre-funded,
    paid at closing so the sources raise them. Called before sizing (on the
    amounts as they stand) and again when every scheduled loan is sized."""
    await _write_loan_cost_lines(
        session, capital_modules, use_lines, project_id,
        suffix=_PREFUNDED_FEES_SUFFIX, note=_PREFUNDED_FEES_NOTE,
        tail=", paid at its start. Change the fees on the loan.", bucket="interest_reserve",
        amount_of=lambda m: _prefunded_fee_amount(m, phases),
    )


#: How the engine's own rate cap lines are told from a typed cost line.
_RATE_CAP_NOTE = "Auto-computed: the interest rate cap this variable-rate loan buys"


def _rate_cap_amount(module) -> Decimal:
    """What a variable-rate loan's rate cap costs at closing, on the loan's
    amount as it stands (``source.variable_rate.cap_cost_pct``). Zero for a
    fixed-rate loan or a cap with no cost set."""
    src = getattr(module, "source", None) or {}
    terms = _read_variable_rate(src)
    if terms is None:
        return ZERO
    return _whole_dollar(terms.cap_cost(_to_decimal(src.get("amount") or 0)))


async def _write_rate_cap_lines(
    session: AsyncSession, capital_modules: list, use_lines: list, project_id,
) -> None:
    """Each variable-rate loan's "<loan> — Interest Rate Cap" cost line
    (FOLLOWUPS 285 slice 10). Same calls as the pre-funded fee lines."""
    await _write_loan_cost_lines(
        session, capital_modules, use_lines, project_id,
        suffix=_RATE_CAP_SUFFIX, note=_RATE_CAP_NOTE,
        tail=", paid at its start. Change it on the loan.", bucket="total_finance_costs",
        amount_of=_rate_cap_amount,
    )


#: Set on the session when a reserve fund line changed during a pass.
_RESERVE_FUND_MOVED_KEY = "reserve_fund_moved"
#: How the engine's own reserve fund lines are told from a typed cost line.
_RESERVE_FUND_NOTE = "Auto-computed: this loan's own reserve fund"


def _release_reserve_funds(
    deal_uuid, capital_modules: list, use_lines: list, cash_flow_rows: list,
    net_cash_flow_series: list, line_item_rows: list, phases: list,
) -> Decimal:
    """Book each loan's reserve fund coming back in the month the loan is
    paid off: the first month of the loan that retires it, else the sale
    month, else the last month. Mutates the rows; returns the total."""
    total = ZERO
    if not cash_flow_rows:
        return total
    for m in capital_modules:
        mid = getattr(m, "id", None)
        line = next((ul for ul in use_lines if _is_reserve_fund_row(ul, mid)), None)
        held = _q(_to_decimal(line.amount)) if line is not None else ZERO
        if held <= ZERO:
            continue
        src = getattr(m, "source", None) or {}
        fund = _read_reserve_fund(src)
        if fund is not None and fund.pays_interest and _leftover_cash_terms(src) is not None:
            continue  # spent on the loan's interest (waterfall, equity series), not handed back
        row = _payoff_row(m, capital_modules, cash_flow_rows, phases)
        row.net_cash_flow = _q(_to_decimal(row.net_cash_flow) + held)
        idx = cash_flow_rows.index(row)
        net_cash_flow_series[idx] = _q(_to_decimal(net_cash_flow_series[idx]) + held)
        line_item_rows.append(_expense_line_item(
            deal_uuid, row.period, LineItemCategory.capital_event,
            f"{getattr(m, 'label', '') or 'Loan'}{_RESERVE_FUND_RELEASE_SUFFIX}", held,
            {"phase": row.period_type.value, "direction": "inflow", "detail": "reserve_fund_released",
             "capital_module_id": str(mid)},
        ))
        total += held
    return total


#: Reserves held with a junior loan (FOLLOWUPS 401): their earnings, and
#: their coming back when the loan is paid off.
HELD_RESERVES_EARNINGS_SUFFIX = " — Interest earned on reserves held"
HELD_RESERVES_RELEASE_SUFFIX = " — Reserves held released"


def _book_held_reserves(
    deal_uuid, capital_modules: list, cash_flow_rows: list, net_cash_flow_series: list,
    line_item_rows: list, phases: list, shares: dict | None = None,
) -> Decimal:
    """Reserves held with a loan paid from leftover cash
    (``leftover_cash.reserves``, FOLLOWUPS 401): the reserve funds a junior
    indenture holds (a debt service reserve, an operating reserve), raised
    at closing as ordinary cost lines. Each month from the loan's first
    month through the month it is paid off (``_payoff_row``) they earn a
    twelfth of their yearly rate, an inflow below NOI; when
    ``released_at_payoff`` the dollars come back in that month, an inflow
    the junior loans are repaid from. Both reach the leftover cash, so the
    juniors' share counts them, as the memoranda's projections do. A loan
    several properties share splits the amount by ``shares``. Mutates the
    rows; returns the total booked."""
    total = ZERO
    if not cash_flow_rows:
        return total
    for m in capital_modules:
        held = _held_reserves(getattr(m, "source", None)) if _is_debt_cm(m) else None
        if held is None:
            continue
        amount = _q(held.amount * (shares or {}).get(m.id, ONE))
        if amount <= ZERO:
            continue
        loan = getattr(m, "label", None) or "Loan"
        mid = str(getattr(m, "id", ""))
        payoff = _payoff_row(m, capital_modules, cash_flow_rows, phases)
        start = _loan_start_abs_month(m, phases)
        monthly = _q(amount * held.earnings_rate / Decimal("12"))
        bookings: list[tuple[object, Decimal, str, str]] = []
        if monthly > ZERO:
            bookings += [
                (row, monthly, HELD_RESERVES_EARNINGS_SUFFIX, "held_reserves_earnings")
                for row in cash_flow_rows if start <= row.period <= payoff.period
                and not (row.period == start and row.period_type == PeriodType.acquisition)
            ]
        if held.released_at_payoff:
            bookings.append((payoff, amount, HELD_RESERVES_RELEASE_SUFFIX, "held_reserves_released"))
        for row, value, suffix, detail in bookings:
            row.net_cash_flow = _q(_to_decimal(row.net_cash_flow) + value)
            idx = cash_flow_rows.index(row)
            net_cash_flow_series[idx] = _q(_to_decimal(net_cash_flow_series[idx]) + value)
            line_item_rows.append(_expense_line_item(
                deal_uuid, row.period, LineItemCategory.capital_event, f"{loan}{suffix}", value,
                {"phase": row.period_type.value, "direction": "inflow", "detail": detail,
                 "capital_module_id": mid},
            ))
            total += value
    return total


_NO_HELD = type("_NoHeld", (), {"counts_in_coverage": False})()


def _period_types(phases: list) -> list:
    """The period type of each month of the phase plan."""
    out: list = []
    for ph in phases:
        out.extend([ph.period_type] * int(ph.months))
    return out


def _coverage_earnings_by_period(
    capital_modules: list, phases: list, shares: dict | None = None,
) -> list[Decimal] | None:
    """Each month's interest earned on reserves held with a junior loan
    whose earnings the scheduled loans' coverage counts
    (``leftover_cash.reserves.counts_in_senior_coverage``, FOLLOWUPS 405b),
    as ``_book_held_reserves`` books it: a twelfth of the yearly rate from
    the loan's first month to the end of the projection. None when no
    reserves count."""
    types = _period_types(phases)
    out: list[Decimal] | None = None
    for m in capital_modules:
        held = _held_reserves(getattr(m, "source", None)) if _is_debt_cm(m) else None
        if held is None or not held.counts_in_coverage:
            continue
        amount = _q(held.amount * (shares or {}).get(m.id, ONE))
        monthly = _q(amount * held.earnings_rate / Decimal("12"))
        if monthly <= ZERO:
            continue
        if out is None:
            out = [ZERO] * len(types)
        start = _loan_start_abs_month(m, phases)
        for p in range(len(types)):
            if p >= start and not (p == start and types[p] == PeriodType.acquisition):
                out[p] += monthly
    return out


def _coverage_earnings_annual(earnings: list[Decimal], phases: list) -> Decimal:
    """A year of the counted reserve earnings for the stabilized-year
    coverage sizing: the first twelve stabilized months (the last twelve
    when there are fewer)."""
    types = _period_types(phases)
    first = next((i for i, t in enumerate(types) if t == PeriodType.stabilized), None)
    if first is None or first + 12 > len(earnings):
        first = max(0, len(earnings) - 12)
    return sum(earnings[first:first + 12], ZERO)


def _period_zero_date(milestone_dates: dict | None) -> date | None:
    """The calendar month the projection's first period falls in: the
    first of the phase plan's start milestones that has a date."""
    for key in ("pre_construction_start", "acquisition_start", "construction_start",
                "lease_up_start"):
        found = _first_milestone_date(milestone_dates or {}, (key,))
        if found is not None:
            return found
    return None


def _write_leftover_first_months(
    capital_modules: list, phases: list, milestone_dates: dict | None,
) -> None:
    """On each junior loan with a fee that steps on calendar years
    (FOLLOWUPS 405b), write its first month (``leftover_cash_first_month``
    = "YYYY-MM", ``_loan_start_abs_month`` from the deal's start date);
    removed when no fee needs it or the deal has no date (the fee then
    steps on the loan's anniversaries)."""
    anchor = _period_zero_date(milestone_dates)
    for m in capital_modules:
        if not _is_debt_cm(m):
            continue
        src = dict(getattr(m, "source", None) or {})
        value = None
        if anchor is not None and _calendar_step_fees(src):
            k = anchor.month - 1 + _loan_start_abs_month(m, phases)
            value = f"{anchor.year + k // 12:04d}-{k % 12 + 1:02d}"
        if value is not None and src.get(_FIRST_MONTH_KEY) != value:
            src[_FIRST_MONTH_KEY] = value
            m.source = src
        elif value is None and _FIRST_MONTH_KEY in src:
            src.pop(_FIRST_MONTH_KEY)
            m.source = src


#: What a rate cap escrow still holds, coming back when its loan is paid off.
_CAP_ESCROW_RELEASE_SUFFIX = " — Rate cap escrow handed back"


def _release_cap_escrows(
    deal_uuid, capital_modules: list, cash_flow_rows: list, net_cash_flow_series: list,
    line_item_rows: list, phases: list,
) -> Decimal:
    """Hand back what each variable-rate loan's rate cap escrow still holds
    in the month the loan is paid off (``_payoff_row``): what was paid in
    (the escrow's yearly fee up to that month, and its share of the fees
    raised at closing on a converting loan) less the caps it bought, one each
    time a cap ran out before then, a cap bought for less than a full term
    at its share of a full cap (``replacement_cost``,
    app/engines/variable_rate.py). Nothing when the escrow was spent.
    Mutates the rows; returns the total."""
    total = ZERO
    if not cash_flow_rows:
        return total
    for m in capital_modules:
        src = getattr(m, "source", None) or {}
        terms = _read_variable_rate(src) if _is_debt_cm(m) and src.get("variable_rate") else None
        if terms is None or terms.escrow_fee_rate_pct <= ZERO or not _loan_fees(m):
            continue
        principal = _to_decimal(src.get("amount") or 0)
        if principal <= ZERO:
            continue
        loan = getattr(m, "label", None) or "Loan"
        row = _payoff_row(m, capital_modules, cash_flow_rows, phases)
        label = f"{loan} — {_VR_ESCROW_LABEL}"
        paid_in = sum(
            (_to_decimal(li.net_amount) for li in line_item_rows
             if li.label == label and li.period <= row.period), ZERO,
        ) + _prefunded_fee_amount(m, phases, only_label=_VR_ESCROW_LABEL)
        # Paid off at the sale, the loan runs through the sale month, which
        # pays (FOLLOWUPS 324 ruling 2): ten years are 120 loan months.
        loan_months = (row.period - _loan_start_abs_month(m, phases)
                       + (1 if row.period_type == PeriodType.exit else 0))
        renewals = terms.renewals_before(loan_months)
        caps_cost = _q(terms.replacement_cost(principal, loan_months))
        left = _q(paid_in - caps_cost)
        if left < ONE:
            continue
        row.net_cash_flow = _q(_to_decimal(row.net_cash_flow) + left)
        idx = cash_flow_rows.index(row)
        net_cash_flow_series[idx] = _q(_to_decimal(net_cash_flow_series[idx]) + left)
        line_item_rows.append(_expense_line_item(
            deal_uuid, row.period, LineItemCategory.capital_event,
            f"{loan}{_CAP_ESCROW_RELEASE_SUFFIX}", left,
            {"phase": row.period_type.value, "direction": "inflow", "detail": "cap_escrow_released",
             "capital_module_id": str(getattr(m, "id", "")), "paid_in": str(_q(paid_in)),
             "caps_bought": renewals, "caps_cost": str(caps_cost)},
        ))
        total += left
    return total


def _is_gap_junior(module) -> bool:
    """An engine-sized loan paid from leftover cash: it has no payment to
    test, so it is not sized by the debt sizer. It takes what the costs
    still need after every other source (``_size_gap_juniors``)."""
    src = getattr(module, "source", None) or {}
    return (
        _is_debt_cm(module) and bool(src.get("auto_size")) and not src.get("is_bridge")
        and _leftover_cash_terms(src) is not None
    )


def _resolve_price_pct_amounts(capital_modules: list, use_lines: list) -> None:
    """A fixed loan may state its amount as a percent of the purchase price
    (``source.amount_pct_of_price``): the amount is set here, before sizing,
    from the acquisition-category use lines, rounded down to the loan's
    ``par_round_to``. No setting, an engine-sized loan, or anything that is
    not debt: untouched."""
    price = None
    for m in capital_modules:
        src = getattr(m, "source", None) or {}
        pct = _to_decimal(src.get("amount_pct_of_price") or 0)
        if not _is_debt_cm(m) or src.get("auto_size") or pct <= ZERO:
            continue
        if price is None:
            price = _purchase_price(use_lines)
        amount = _round_par(_q(price * pct / HUNDRED), src)
        if _to_decimal(src.get("amount") or 0) != amount:
            new_src = dict(src)
            new_src["amount"] = float(amount)
            m.source = new_src


def _counts_ahead_of_gap(m, capital_modules: list) -> bool:
    """Whether a source's amount is money the costs already have before the
    loans that fill the gap: every source except engine-sized equity and
    deferred fee (they come after debt), bridges and loans another loan
    retires (their takeout is already counted), and float earnings."""
    src = getattr(m, "source", None) or {}
    vt = str(getattr(m, "vehicle_type", None) or "").replace("VehicleType.", "")
    if vt == "float_earnings" or src.get("is_bridge"):
        return False
    if src.get("auto_size") and not _is_debt_cm(m):
        return False  # engine-sized equity / deferred fee fill what is left after debt
    if _is_debt_cm(m) and _resolve_vehicle(m, capital_modules)[0] == "source":
        return False
    return True


def _size_gap_juniors(capital_modules: list, use_lines: list) -> None:
    """Size the engine-sized loans paid from leftover cash (FOLLOWUPS 285).

    Runs at the end of ``_auto_size_debt_modules``, when every other debt
    principal and every engine-written Use is final, just before equity. The first such loan in lien order takes
    ``max(0, all costs - every other source)``, rounded down to its
    ``par_round_to``; any further one gets nothing. Other sources = every
    module with an amount except engine-sized equity and deferred fee (they
    come after), bridges and loans another loan retires (their takeout is
    already counted), and float earnings."""
    juniors = sorted(
        (m for m in capital_modules if _is_gap_junior(m)),
        key=lambda m: getattr(m, "stack_position", 0) or 0,
    )
    if not juniors:
        return
    uses = sum(
        (_to_decimal(ul.amount) for ul in use_lines
         if str(getattr(ul.phase, "value", ul.phase) or "") != "exit"),
        ZERO,
    )
    others = ZERO
    for m in capital_modules:
        if any(m is j for j in juniors) or not _counts_ahead_of_gap(m, capital_modules):
            continue
        others += _to_decimal((getattr(m, "source", None) or {}).get("amount") or 0)
    gap = max(ZERO, uses - others)
    if gap < ONE:
        gap = ZERO  # the cents a rounded senior loan leaves are not a loan
    for i, m in enumerate(juniors):
        src = dict(m.source or {})
        src["amount"] = float(_round_par(_q(gap), src)) if i == 0 else 0.0
        src["binding_constraint"] = "gap_fill"
        m.source = src


def _auto_size_ddf_module(
    capital_modules: list,
    use_lines: list,
) -> None:
    """Size any deferred_developer_fee module with auto_size=True.

    Runs after _auto_size_debt_modules so debt principals are final.
    DDF = max(0, uses_total - other_sources_total), capped at the total
    developer fee (sum of is_auto_dev_fee + is_auto_acquisition_fee lines).
    """
    _ZERO = Decimal("0")
    ddf_modules = [
        m for m in capital_modules
        if str(getattr(m, "vehicle_type", None) or "").replace("VehicleType.", "") == "deferred_developer_fee"
        and bool((m.source or {}).get("auto_size"))
    ]
    if not ddf_modules:
        return

    uses_total = sum(
        (_to_decimal(getattr(ul, "amount", _ZERO)) for ul in use_lines),
        _ZERO,
    )
    other_sources_total = sum(
        (
            _to_decimal((m.source or {}).get("amount", _ZERO))
            for m in capital_modules
            if str(getattr(m, "vehicle_type", None) or "").replace("VehicleType.", "")
            not in ("deferred_developer_fee", "float_earnings")
        ),
        _ZERO,
    )
    gap = max(_ZERO, uses_total - other_sources_total)

    dev_fee_total = sum(
        (
            _to_decimal(getattr(ul, "amount", _ZERO))
            for ul in use_lines
            if getattr(ul, "is_auto_dev_fee", False)
            or getattr(ul, "is_auto_acquisition_fee", False)
        ),
        _ZERO,
    )
    ddf_amount = min(gap, dev_fee_total) if dev_fee_total > _ZERO else gap

    for m in ddf_modules:
        src = dict(m.source or {})
        src["amount"] = float(ddf_amount)
        m.source = src


# ── Loan sub-type detection ───────────────────────────────────────────────────
# Maps label keywords → legacy loan subtype keys used by bridge sizing and
# cost-category assignment (acquisition_loan → "acquisition" cost cat).  Labels
# are set by Deal Setup wizard to standardised patterns (e.g. "Construction
# Loan (auto)", "Pre-Development Loan (auto)").
# This replaces funder_type comparisons inside the Phase B engine paths.
_LOAN_SUBTYPE_PATTERNS: list[tuple[str, str]] = [
    ("pre-development", "pre_development_loan"),
    ("pre_development",  "pre_development_loan"),
    ("acquisition loan", "acquisition_loan"),
    ("construction-to-perm", "bond"),
    ("construction to perm", "bond"),
    ("bond",            "bond"),
    ("construction",    "construction_loan"),
    ("bridge",          "bridge"),
    ("permanent",       "permanent_debt"),
    ("perm debt",       "permanent_debt"),
]


def _loan_subtype_from_module(m: object) -> str:
    """Derive a legacy loan-subtype key from a module's label.

    Used for bridge sizing and finance-cost category assignment.
    Returns an empty string when no known pattern matches.
    """
    label_lc = (getattr(m, "label", "") or "").lower()
    for kw, subtype in _LOAN_SUBTYPE_PATTERNS:
        if kw in label_lc:
            return subtype
    return ""

# Funder types for which Exit Vehicle applies — every funding line that has
# a real "ending" (matures, is refinanced, or is paid off at sale).  All
# other funder types (equity, grants, tax credits, owner_investment) are
# perpetuity-like from the engine's POV — single-draw, no vehicle UI.
# NOTE: _EXIT_VEHICLE_APPLIES extracted to cashflow_compile.py.

# ── Total Finance Costs default ────────────────────────────────────────────────
# Single global % applied to every CapitalModule's principal/commitment.
# Covers origination + lender legal + appraisal + title + environmental + similar.
# Engine writes one "{module.label} — Total Finance Costs" UseLine per module
# with is_auto_finance_cost=True.  User edit to any field flips the flag to
# False so engine stops recomputing; user delete then recompute regenerates.
# TODO: per-source-type rates (grants vs equity vs debt) via org setting.
DEFAULT_FINANCE_COST_PCT: Decimal = Decimal("2.0")


def _resolve_fc_rate(module) -> Decimal:
    """Resolve the Total Finance Costs rate for a CapitalModule.

    Per-Source override: ``module.source.finance_cost_pct`` (entered as a
    percent value like 1.5 meaning 1.5%). Falls back to the global
    ``DEFAULT_FINANCE_COST_PCT`` constant when null/missing.

    Returns the rate as a fraction (e.g. 0.02 for 2.0%).
    """
    src = getattr(module, "source", None) or {}
    raw = src.get("finance_cost_pct")
    if raw is None or raw == "":
        return DEFAULT_FINANCE_COST_PCT / HUNDRED
    try:
        return Decimal(str(raw)) / HUNDRED
    except (TypeError, ValueError, InvalidOperation):
        return DEFAULT_FINANCE_COST_PCT / HUNDRED

OID_LABEL_SUFFIX = " — Original Issue Discount"
# A price above par (FOLLOWUPS 250 leftover 1): the same row, negative.
OIP_LABEL_SUFFIX = " — Original Issue Premium"
_ISSUE_PRICE_SUFFIXES = (OID_LABEL_SUFFIX, OIP_LABEL_SUFFIX)
# Highest issue price read (per $100 of face); above it reads as par.
MAX_ISSUE_PRICE_PCT = Decimal("150")


def _resolve_oid_rate(module) -> Decimal:
    """Original issue discount as a fraction of face value (negative = premium).

    ``module.source.issue_price_pct`` is the price investors pay per $100 of
    face value (e.g. 94 for a bond sold at 94). The Source carries the face
    (par) amount — what is owed and what interest is charged on — and the
    shortfall ``par × (100 − price)/100`` is a Use funded out of par, so the
    cash the deal actually receives is ``par × price/100``. It behaves like
    the %-of-principal finance cost: folded into the gap-fill divisor so
    Sources = Uses in one pass. Blank / 100 / out-of-range → 0 (no discount).

    A price above par (a premium, e.g. 104) gives a negative rate: the same
    Use row, labelled "Original Issue Premium", carries ``−par × (price −
    100)/100`` — the extra cash investors pay reduces what the loan (and the
    rest of the stack) must raise, still Sources = Uses with the loan at par.
    Prices above ``MAX_ISSUE_PRICE_PCT`` read as par.
    """
    src = getattr(module, "source", None) or {}
    raw = src.get("issue_price_pct")
    if raw is None or raw == "":
        return ZERO
    try:
        price = Decimal(str(raw))
    except (TypeError, ValueError, InvalidOperation):
        return ZERO
    if price <= ZERO or price == HUNDRED or price > MAX_ISSUE_PRICE_PCT:
        return ZERO
    return (HUNDRED - price) / HUNDRED


def _oid_label(module, oid_rate: Decimal = ZERO) -> str:
    lbl = getattr(module, "label", "") or _loan_subtype_from_module(module).replace("_", " ").title()
    return f"{lbl}{OIP_LABEL_SUFFIX if oid_rate < ZERO else OID_LABEL_SUFFIX}"


def _is_issue_price_label(label) -> bool:
    return (label or "").endswith(_ISSUE_PRICE_SUFFIXES)


def _is_oid_row(ul, module_id) -> bool:
    """The issue-price row of ``module_id`` — discount (positive) or premium
    (negative amount)."""
    return (
        getattr(ul, "source_capital_module_id", None) == module_id
        and _is_issue_price_label(getattr(ul, "label", ""))
    )


def _fund_caps(module) -> list[tuple[frozenset, Decimal]]:
    """``source.fund_caps`` (FOLLOWUPS 250 F): ``[{"buckets": [...],
    "max_pct": 2}]`` — the loan may fund at most ``max_pct``% of its own
    principal of the Uses in those cost groups (the dev-fee basis buckets);
    the rest falls to the next source (equity, the residual). E.g. the 2%
    limit on costs of issuance a tax-exempt bond may pay."""
    from app.engines.dev_fee import BASIS_BUCKET_KEYS

    out: list[tuple[frozenset, Decimal]] = []
    raw = (getattr(module, "source", None) or {}).get("fund_caps") or []
    if not isinstance(raw, list):
        return out
    for cap in raw:
        if not isinstance(cap, dict):
            continue
        buckets = frozenset(
            str(b) for b in (cap.get("buckets") or []) if str(b) in BASIS_BUCKET_KEYS
        )
        pct = _to_decimal(cap.get("max_pct"), Decimal("-1"))
        if buckets and ZERO <= pct < HUNDRED:
            out.append((buckets, pct / HUNDRED))
    return out


def _fund_cap_principal(
    module, use_lines: list, cc_entry: dict | None,
    principal: Decimal, numerator: Decimal, divisor: Decimal,
) -> tuple[Decimal, Decimal] | None:
    """Gap-fill principal when ``source.fund_caps`` limits what the loan may
    fund, and the excess left to the next source. None = no caps.

    The gap-fill solve is ``P · divisor = numerator``. A capped group's Uses
    are ``G0`` (fixed rows) plus, for the finance-costs group, the loan's own
    %-of-principal finance costs ``g · P`` (folded into ``divisor``). The loan
    may fund ``c · P`` of them; the excess ``max(0, G0 + g·P − c·P)`` is
    left out: ``P · divisor = numerator − excess``, solved by iteration
    (a contraction: ``|g − c| < divisor``)."""
    from app.engines.dev_fee import classify_basis_bucket

    caps = _fund_caps(module)
    if not caps or divisor <= ZERO:
        return None
    mid = getattr(module, "id", None)
    cc = cc_entry or {}
    g_fc = ZERO if cc.get("fc_overridden") else _to_decimal(cc.get("pct")) - _to_decimal(cc.get("oid"))

    def _own_folded(ul) -> bool:  # this loan's own FC / OID rows ride the divisor
        return getattr(ul, "source_capital_module_id", None) == mid and (
            getattr(ul, "is_auto_finance_cost", False) or _is_oid_row(ul, mid)
        )

    groups = []
    for buckets, c in caps:
        g0 = sum(
            (_to_decimal(getattr(ul, "amount", 0)) for ul in use_lines
             if not _own_folded(ul) and classify_basis_bucket(ul) in buckets),
            ZERO,
        )
        groups.append((g0, g_fc if "total_finance_costs" in buckets else ZERO, c))

    p = principal
    excess = ZERO
    for _ in range(50):
        excess = sum((max(ZERO, g0 + g * p - c * p) for g0, g, c in groups), ZERO)
        new_p = _q((numerator - excess) / divisor)
        if abs(new_p - p) < Decimal("0.01"):
            p = new_p
            break
        p = new_p
    return max(ZERO, p), _q(excess)


# Maps CapitalModule.active_phase_start → UseLinePhase string for closing cost Use lines.
# Covers both short-form values ("lease_up") and milestone-key variants ("operation_lease_up")
# that the wizard stores verbatim from form data.  Unmapped values fall back to
# "pre_construction" (construction loan close is the most common default).
_APS_TO_USE_PHASE: dict[str, str] = {
    "acquisition":          "acquisition",
    "close":                "acquisition",      # milestone key for "loan closes at acq"
    "offer_made":           "acquisition",      # milestone key variant
    "under_contract":       "acquisition",      # milestone key variant
    "pre_construction":     "pre_construction",
    "pre_development":      "pre_construction", # milestone key variant
    "construction":         "construction",
    "lease_up":             "operation",
    "operation_lease_up":   "operation",        # milestone key variant
    "stabilized":           "operation",
    "operation_stabilized": "operation",        # milestone key variant
    "exit":                 "exit",
    "divestment":           "exit",             # milestone key variant
}


def _carry_type_for_phase(carry: dict, is_construction: bool) -> str:
    """Extract carry_type from either flat, phased, or schedule format.

    For schedule format: construction → first phase; operation → first IO/PI phase.
    Normalises "accruing" → "capitalized_interest" in the cashflow engine only.
    """
    def _norm(ct: str) -> str:
        return "capitalized_interest" if ct == "accruing" else ct

    if carry.get("schedule"):
        schedule = carry["schedule"]
        if is_construction:
            return _norm(schedule[0].get("carry_type", "none")) if schedule else "none"
        # operations: find first IO or PI phase (IR/CI are pre-funded pre-op)
        for p in schedule:
            ct = _norm(p.get("carry_type", "none"))
            if ct in ("io_only", "pi"):
                return ct
        return "none"
    if carry.get("phases"):
        target = "construction" if is_construction else "operation"
        for p in carry["phases"]:
            if p.get("name") == target:
                return _norm(p.get("carry_type", "none"))
        return "none"
    return _norm(carry.get("carry_type", "none"))


def _get_phase_carry(carry: dict, phase_name: str) -> dict | None:
    """Return the carry config dict for a named phase, or None if not phased / not found."""
    if not carry.get("phases"):
        return None
    for p in carry["phases"]:
        if p.get("name") == phase_name:
            return p
    return None


def _constr_phase_rate_pct(carry: dict, src: dict) -> float | Decimal | None:
    """Construction-phase interest rate, sourced with the same precedence as
    `_op_phase_rate_and_amort` uses for the operation phase.

    Precedence:
      1. carry.schedule first IR/CI phase rate_pct (what cashflow charges pre-op)
      2. legacy carry.phases[name='construction'] io_rate_pct / rate_pct
      3. source.interest_rate_pct (legacy headline rate)
    """
    for p in (carry or {}).get("schedule") or []:
        ct = p.get("carry_type")
        if ct in ("interest_reserve", "capitalized_interest", "accruing") and p.get("rate_pct") is not None:
            return p["rate_pct"]
    constr_phase = _get_phase_carry(carry, "construction") or {}
    return (
        constr_phase.get("io_rate_pct")
        or constr_phase.get("rate_pct")
        or (src or {}).get("interest_rate_pct")
    )


def _op_phase_rate_and_amort(
    carry: dict, src: dict
) -> tuple[float | None, int]:
    """Return (rate_pct, amort_years) for the operation-phase debt the
    auto-sizer should use.

    Must match the values _period_ds_from_schedule_phase will charge during
    operation, otherwise sized DSCR will diverge from realised DSCR.

    Precedence:
      1. carry.schedule first IO/PI phase (what cashflow pays during op)
      2. legacy carry.phases[name='operation']
      3. source.interest_rate_pct / src.amort_term_years
      4. flat carry.io_rate_pct / default 30y
    """
    sched_op_phase = next(
        (
            p for p in ((carry or {}).get("schedule") or [])
            if p.get("carry_type") in ("io_only", "pi") and p.get("rate_pct") is not None
        ),
        None,
    )
    op_carry_legacy = _get_phase_carry(carry, "operation")
    rate_pct = (
        (sched_op_phase or {}).get("rate_pct")
        or (op_carry_legacy or {}).get("io_rate_pct")
        or (op_carry_legacy or {}).get("rate_pct")
        or src.get("interest_rate_pct")
        or (carry or {}).get("io_rate_pct")
    )
    amort_years = int(
        (sched_op_phase or {}).get("amort_term_years")
        or (op_carry_legacy or {}).get("amort_term_years")
        or src.get("amort_term_years")
        or 30
    )
    return rate_pct, amort_years


# ---------------------------------------------------------------------------
# Flexible carry schedule helpers (N-phase, supersedes two-phase system)
# ---------------------------------------------------------------------------

#: Maps user-facing milestone keys to PeriodType so we can locate the phase's
#: starting month in a compiled PhaseSpec list.
_MILESTONE_KEY_TO_PERIOD: dict[str, "PeriodType"] = {
    "close":                  PeriodType.acquisition,
    "pre_development":        PeriodType.pre_construction,
    "construction":           PeriodType.construction,
    "operation_lease_up":     PeriodType.lease_up,
    "operation_stabilized":   PeriodType.stabilized,
}


def _build_milestone_month_map(phases: list) -> dict[str, int]:
    """Map milestone key → absolute cashflow month when that phase begins."""
    result: dict[str, int] = {}
    cursor = 0
    for phase in phases:
        for key, pt in _MILESTONE_KEY_TO_PERIOD.items():
            if phase.period_type == pt and key not in result:
                result[key] = cursor
        cursor += phase.months
    result["_total"] = cursor
    return result


def _resolve_carry_schedule(
    schedule: list[dict],
    milestone_month_map: dict[str, int],
    loan_start_abs: int,
) -> list[dict]:
    """Expand a carry schedule into resolved phases with absolute loan-month boundaries.

    Each returned dict has:
      start_loan_month  — inclusive loan-relative month when phase becomes active
      end_loan_month    — exclusive loan-relative month when phase ends (None = remainder)
      carry_type        — normalised carry type string
      rate_pct          — float or None (None = inherit from source)
      amort_term_years  — int or None
    """
    resolved: list[dict] = []
    cursor = 0
    total_abs = milestone_month_map.get("_total", 0)
    for phase in schedule:
        dur = phase.get("duration") or {}
        dur_type = dur.get("type", "remainder")

        if dur_type == "months":
            phase_end = cursor + int(dur.get("months") or 0)
        elif dur_type == "milestone":
            mk = dur.get("milestone_key", "")
            abs_mk = milestone_month_map.get(mk, total_abs)
            phase_end: int | None = max(0, abs_mk - loan_start_abs)
        else:
            phase_end = None  # remainder — extends to loan maturity

        ct = (phase.get("carry_type") or "none").replace("accruing", "capitalized_interest")
        resolved.append({
            "start_loan_month": cursor,
            "end_loan_month": phase_end,
            "carry_type": ct,
            "rate_pct": phase.get("rate_pct"),
            "amort_term_years": phase.get("amort_term_years"),
            "label": phase.get("label", ""),
        })
        if phase_end is None:
            break  # remainder is always last
        cursor = phase_end
    return resolved


def _carry_for_loan_month(resolved: list[dict], loan_month: int) -> dict:
    """Return the active carry phase dict for a loan-relative month index."""
    for phase in resolved:
        end = phase["end_loan_month"]
        if end is None or loan_month < end:
            return phase
    return resolved[-1] if resolved else {"carry_type": "none", "rate_pct": None}


def _schedule_preop_months(
    schedule: list[dict],
    milestone_month_map: dict[str, int],
    loan_start_abs: int,
) -> int:
    """Total months of IR + CI carry phases in a schedule.

    Driven by what the user entered for each carry phase (months, milestone,
    or remainder) — not the deal's construction timeline. Used to size both
    constr_io_factor and the matching pre-funded Interest Reserve /
    Capitalized Construction Interest Use line so they reference the same
    duration and Sources = Uses.
    """
    if not schedule:
        return 0
    total_abs = milestone_month_map.get("_total", 0)
    resolved = _resolve_carry_schedule(schedule, milestone_month_map, loan_start_abs)
    total = 0
    for phase in resolved:
        ct = phase.get("carry_type")
        if ct not in ("interest_reserve", "capitalized_interest"):
            continue
        start = int(phase.get("start_loan_month") or 0)
        end = phase.get("end_loan_month")
        if end is None:
            end = max(0, total_abs - loan_start_abs)
        total += max(0, int(end) - start)
    return total


def _draw_schedule_for(carry_type: str, draw_type: str | None) -> str:
    """Map draw_type field → period_interest_months draw_schedule argument.

    Spec convention (reserves-spec-align, §2): "Interest accrues on the full
    funded balance from Close." Both IR and CI carry now default to ``"lump"``
    (full-balance accrual) so the IR pool covers the conservative lender case
    where 100% of the loan is funded day one. The legacy ``"linear"`` default
    for IR (average-draw N+1/2 factor) understated the reserve relative to
    spec; callers that genuinely need linear draws must set
    ``draw_type="draw_down"`` explicitly on the source.
    """
    if draw_type == "fully_drawn":
        return "lump"
    if draw_type == "draw_down":
        return "linear"
    return "lump"


def _compute_preop_carry_cost(
    schedule: list[dict],
    funded: Decimal,
    preop_months: int,
    base_rate: Decimal,
    milestone_month_map: dict[str, int],
    loan_start_abs: int,
    draw_type: str | None = None,
) -> Decimal:
    """Total IR + CI reserve cost for schedule phases that fall in the pre-op window.

    Phases with carry_type io_only / pi within the pre-op window are NOT
    pre-funded — they result in periodic monthly DS (handled in the main loop).
    """
    total = ZERO
    total_abs = milestone_month_map.get("_total", 0)
    cursor = 0
    for phase in schedule:
        dur = phase.get("duration") or {}
        dur_type = dur.get("type", "remainder")
        if dur_type == "months":
            phase_end = cursor + int(dur.get("months") or 0)
        elif dur_type == "milestone":
            mk = dur.get("milestone_key", "")
            abs_mk = milestone_month_map.get(mk, total_abs)
            phase_end = max(0, abs_mk - loan_start_abs)
        else:
            phase_end = preop_months  # remainder — cap at pre-op boundary
        phase_dur = max(0, min(phase_end, preop_months) - cursor)
        if phase_dur > 0:
            p_rate = Decimal(str(phase.get("rate_pct") or 0)) or base_rate
            p_ct = (phase.get("carry_type") or "none").replace("accruing", "capitalized_interest")
            if p_ct == "interest_reserve" and p_rate > ZERO:
                total += period_interest_months(funded, phase_dur, float(p_rate), draw_schedule=_draw_schedule_for("interest_reserve", draw_type))
            elif p_ct == "capitalized_interest" and p_rate > ZERO:
                total += compound_accrual(funded, p_rate / Decimal("1200"), phase_dur)
        if phase_end >= preop_months or dur_type == "remainder":
            break
        cursor = phase_end
    return total


def _effective_carry_schedule(module) -> list[dict]:
    """The N-phase carry schedule the engine lays this loan out on.

    ``carry.schedule`` when present. A loan set up in the simple form that
    carries custom payment terms (``carry.payments``) gets a schedule
    translated from its flat / two-phase carry so it can be paid month by
    month. Everything else returns [] (paid by the two-phase constants).
    """
    carry = getattr(module, "carry", None) or {}
    if carry.get("schedule"):
        return list(carry["schedule"])
    if _has_custom_payments(carry):
        return _schedule_from_legacy_carry(carry, getattr(module, "source", None) or {})
    return []


def _custom_ds_factor(module) -> Decimal | None:
    """Monthly-equivalent debt service per $1 for a loan with custom payment
    terms, or None when the loan uses the default monthly P&I.

    Sizer and cashflow must agree on debt service (see §2.4 "Rate + amort
    precedence"); for custom terms both read this one factor. It is the
    largest 12-month debt service of the amortizing phase ÷ 12 — for level
    annual bond payments, the annual payment ÷ 12. A loan whose operating
    carry is interest-only pays ``rate / 12``.
    """
    carry = getattr(module, "carry", None) or {}
    if not _has_custom_payments(carry):
        return None
    _linked = (carry.get("payments") or {}).get("linked_factor")
    if _linked:
        return _to_decimal(_linked)  # one factor for the whole linked issue
    src = getattr(module, "source", None) or {}
    schedule = _effective_carry_schedule(module)
    pi_phase = next(
        (p for p in reversed(schedule)
         if str(p.get("carry_type") or "").replace("accruing", "capitalized_interest") == "pi"),
        None,
    )
    if pi_phase is not None:
        rate = pi_phase.get("rate_pct") or src.get("interest_rate_pct") or carry.get("io_rate_pct")
        amort = pi_phase.get("amort_term_years") or src.get("amort_term_years") or 30
        return _monthly_equivalent_ds_per_dollar(
            rate_pct=rate, amort_years=amort, terms=_payment_terms_from_carry(carry),
        )
    io_phase = next((p for p in schedule if p.get("carry_type") == "io_only"), None)
    if io_phase is not None:
        rate = io_phase.get("rate_pct") or src.get("interest_rate_pct") or carry.get("io_rate_pct")
        if rate:
            return Decimal(str(rate)) / HUNDRED / Decimal("12")
    return ZERO


def _current_payment_factor(module) -> Decimal | None:
    """Monthly-equivalent payment per $1 a loan with custom payment terms
    makes today: its first paying phase, interest-only (``rate / 12``) or
    amortizing (``_custom_ds_factor``). None for default monthly P&I. The
    operating reserve's months of payment use it (Steph 12-20: "today's
    payment"); the coverage tests keep the largest year."""
    carry = getattr(module, "carry", None) or {}
    if not _has_custom_payments(carry):
        return None
    if (carry.get("payments") or {}).get("linked_factor"):
        return _custom_ds_factor(module)
    src = getattr(module, "source", None) or {}
    first = next((p for p in _effective_carry_schedule(module)
                  if p.get("carry_type") in ("io_only", "pi")), None)
    if first is not None and first.get("carry_type") == "io_only":
        rate = first.get("rate_pct") or src.get("interest_rate_pct") or carry.get("io_rate_pct")
        if rate:
            return Decimal(str(rate)) / HUNDRED / Decimal("12")
    return _custom_ds_factor(module)


def _replacement_for(module):
    """The new loan that takes this loan's place when its lender's commitment
    ends (``source.refi_test_result.replaced``, written after sizing by
    ``_write_refi_tests``), or None: the default."""
    if not _is_debt_cm(module):
        return None
    return _read_replacement(getattr(module, "source", None))


def _with_replacement(resolved: list[dict], module) -> list[dict]:
    """A resolved carry schedule with the loan replaced from its month on:
    the phases before that month as they are, then one phase of plain level
    monthly payments at the new loan's rate and term (paid down first when
    the new loan is smaller). Unchanged for a loan that is not replaced."""
    rep = _replacement_for(module)
    if rep is None:
        return resolved
    kept: list[dict] = []
    for p in resolved:
        if int(p.get("start_loan_month") or 0) >= rep.loan_month:
            break
        kept.append(dict(p))
    if kept:
        kept[-1]["end_loan_month"] = rep.loan_month
    else:
        kept.append({"start_loan_month": 0, "end_loan_month": rep.loan_month,
                     "carry_type": "none", "rate_pct": None, "amort_term_years": None, "label": ""})
    kept.append({
        "start_loan_month": rep.loan_month, "end_loan_month": None, "carry_type": "pi",
        "rate_pct": float(rep.rate_pct), "amort_term_years": rep.amort_years,
        "label": "New loan", "plain_payments": True, "pay_down_to": rep.pay_down_to,
    })
    return kept


def _pay_down_for(module):
    """The cash pay-down planned for the month this loan converts
    (``source.conversion_result.paid_down``, written after sizing by
    ``_write_conversion_tests``), or None: the default."""
    if not _is_debt_cm(module):
        return None
    return _read_pay_down(getattr(module, "source", None))


def _rate_shift_for(module):
    """``rate_shift(loan month)`` for a scheduled variable-rate loan whose
    index moves after its first year (``source.variable_rate
    .index_later_years``, app/engines/variable_rate.py), else None: a fixed
    rate, a flat index, not debt, or a loan paid from leftover cash."""
    if not _is_debt_cm(module):
        return None
    src = getattr(module, "source", None) or {}
    if not src.get("variable_rate") or _leftover_cash_terms(src) is not None:
        return None
    terms = _read_variable_rate(src)
    return terms.rate_shift if terms is not None and terms.moves else None


def _changes_part_way(module) -> bool:
    """Is the loan replaced or paid down part-way through, or does its rate
    move from year to year? Such a loan is laid out month by month."""
    return (
        _replacement_for(module) is not None or _pay_down_for(module) is not None
        or _rate_shift_for(module) is not None
    )


def _with_pay_down(resolved: list[dict], module) -> list[dict]:
    """A resolved carry schedule with the loan paid down in the month it
    converts: the phase that month falls in is cut there, and its second
    part starts on the smaller balance (a paying-down phase plans its
    payments afresh on it). Unchanged for a loan that is not paid down."""
    pay = _pay_down_for(module)
    if pay is None:
        return resolved
    out: list[dict] = []
    done = False
    for p in resolved:
        start = int(p.get("start_loan_month") or 0)
        end = p.get("end_loan_month")
        if done or pay.loan_month < start or (end is not None and pay.loan_month >= end):
            out.append(dict(p))
            continue
        done = True
        if pay.loan_month > start:
            out.append({**p, "end_loan_month": pay.loan_month})
        out.append({**p, "start_loan_month": pay.loan_month, "pay_down_to": pay.pay_down_to})
    return out


def _book_conversion_pay_downs(
    deal_uuid, capital_modules: list, cash_flow_rows: list, net_cash_flow_series: list,
    line_item_rows: list, phases: list,
) -> None:
    """Book the cash each converting loan is paid down by, in the month it
    converts. The payments themselves already follow the smaller balance.
    Mutates the rows."""
    if not cash_flow_rows:
        return
    mm = _build_milestone_month_map(phases)
    for m in capital_modules:
        pay = _pay_down_for(m)
        if pay is None:
            continue
        at = _loan_start_abs_month(m, phases) + pay.loan_month
        row = next((r for r in cash_flow_rows if r.period == at), None)
        principal = _to_decimal((getattr(m, "source", None) or {}).get("amount") or 0)
        if row is None or principal <= ZERO:
            continue
        sched = _paid_schedule(m, phases, mm, pay.loan_month + 1, principal)
        if len(sched.rows) <= pay.loan_month:
            continue
        amount = _q(sched.rows[pay.loan_month].paid_down)
        if amount < ONE:
            continue
        row.net_cash_flow = _q(_to_decimal(row.net_cash_flow) - amount)
        idx = cash_flow_rows.index(row)
        net_cash_flow_series[idx] = _q(_to_decimal(net_cash_flow_series[idx]) - amount)
        line_item_rows.append(_expense_line_item(
            deal_uuid, row.period, LineItemCategory.capital_event,
            f"{getattr(m, 'label', '') or 'Loan'} — paid down when it converted", amount,
            {"phase": row.period_type.value, "capital_module_id": str(getattr(m, "id", "")),
             "direction": "outflow", "detail": "loan_converted_paid_down"},
        ))


def _paid_schedule(module, phases: list, mm: dict, n_months: int, principal: Decimal | None = None):
    """The loan laid out month by month as the cash flow pays it: on its own
    payment terms (the default monthly P&I when it has none), paid down when
    it converts, and replaced by the new loan when its lender's commitment
    ends."""
    carry = getattr(module, "carry", None) or {}
    src = getattr(module, "source", None) or {}
    if principal is None:
        principal = _to_decimal(src.get("amount") or 0)
    schedule = _effective_carry_schedule(module) or _schedule_from_legacy_carry(carry, src)
    resolved = _with_replacement(_with_pay_down(
        _resolve_carry_schedule(schedule, mm, _loan_start_abs_month(module, phases)), module,
    ), module)
    return _build_loan_schedule(
        principal=principal, phases=resolved, n_months=max(0, n_months),
        base_rate_pct=src.get("interest_rate_pct") or carry.get("io_rate_pct"),
        base_amort_years=src.get("amort_term_years"),
        terms=_payment_terms_from_carry(carry) if _has_custom_payments(carry) else _PaymentTerms(),
        rate_shift=_rate_shift_for(module),
    )


def _book_loan_replacements(
    deal_uuid, capital_modules: list, cash_flow_rows: list, net_cash_flow_series: list,
    line_item_rows: list, phases: list,
) -> None:
    """Book each replaced loan's refinance in its month: the new loan (for
    the record), and as cash out what was paid down because the new loan is
    smaller and what the new loan cost to arrange. The payments themselves
    already follow the new loan. Mutates the rows."""
    if not cash_flow_rows:
        return
    mm = _build_milestone_month_map(phases)
    for m in capital_modules:
        rep = _replacement_for(m)
        if rep is None:
            continue
        at = _loan_start_abs_month(m, phases) + rep.loan_month
        row = next((r for r in cash_flow_rows if r.period == at), None)
        principal = _to_decimal((getattr(m, "source", None) or {}).get("amount") or 0)
        if row is None or principal <= ZERO:
            continue
        sched = _paid_schedule(m, phases, mm, rep.loan_month + 1, principal)
        if len(sched.rows) <= rep.loan_month:
            continue
        owed = sched.balance_after(rep.loan_month - 1, principal)
        paid_down = sched.rows[rep.loan_month].paid_down
        loan = getattr(m, "label", "") or "Loan"
        base = {"phase": row.period_type.value, "capital_module_id": str(getattr(m, "id", ""))}
        line_item_rows.append(_expense_line_item(
            deal_uuid, row.period, LineItemCategory.capital_event,
            f"{loan} — replaced by a new loan", _q(owed - paid_down),
            {**base, "direction": "informational", "detail": "loan_replaced",
             "balance_repaid": float(owed), "rate_pct": float(rep.rate_pct),
             "amort_years": rep.amort_years},
        ))
        for label, amount, detail in (
            (f"{loan} — paid down when it was replaced", paid_down, "loan_replaced_paid_down"),
            (f"{loan} — cost of the new loan", rep.cost, "loan_replaced_cost"),
        ):
            amount = _q(amount)
            if amount < ONE:
                continue
            row.net_cash_flow = _q(_to_decimal(row.net_cash_flow) - amount)
            idx = cash_flow_rows.index(row)
            net_cash_flow_series[idx] = _q(_to_decimal(net_cash_flow_series[idx]) - amount)
            line_item_rows.append(_expense_line_item(
                deal_uuid, row.period, LineItemCategory.capital_event, label, amount,
                {**base, "direction": "outflow", "detail": detail},
            ))


def _custom_payment_schedule_ds(
    module, phases: list, milestone_month_map: dict[str, int], total_months: int,
) -> dict[int, Decimal]:
    """Absolute-month debt service for a loan laid out month by month:
    custom payment terms, or a loan replaced when its lender's commitment
    ends."""
    src = getattr(module, "source", None) or {}
    principal = Decimal(str(src.get("amount") or 0))
    if principal <= ZERO:
        return {}
    start_abs = _loan_start_abs_month(module, phases)
    sched = _paid_schedule(module, phases, milestone_month_map, total_months - start_abs, principal)
    # The cash flow books the monthly set-aside toward each payment (bond-fund
    # deposits), not the lumpy payment on its due date: the engine treats a
    # month's positive cash flow as distributable, so a coupon month must not
    # land as a one-month hole. Payment dates still drive interest, principal
    # and the payoff balance.
    return {start_abs + m: ds for m, ds in sched.set_aside_by_month().items()}


def _custom_payment_balance(
    module, phases: list, months_elapsed: int, principal: Decimal | None = None,
) -> Decimal | None:
    """Payoff balance after ``months_elapsed`` loan months, for a loan with
    custom payment terms (None for default loans → caller keeps
    ``_balloon_balance``)."""
    carry = getattr(module, "carry", None) or {}
    if not _has_custom_payments(carry):
        return None
    src = getattr(module, "source", None) or {}
    if principal is None:
        principal = Decimal(str(src.get("amount") or 0))
    if principal <= ZERO:
        return ZERO
    mm = _build_milestone_month_map(phases)
    resolved = _resolve_carry_schedule(
        _effective_carry_schedule(module), mm, _loan_start_abs_month(module, phases)
    )
    sched = _build_loan_schedule(
        principal=principal,
        phases=resolved,
        n_months=max(0, months_elapsed),
        base_rate_pct=src.get("interest_rate_pct") or carry.get("io_rate_pct"),
        base_amort_years=src.get("amort_term_years"),
        terms=_payment_terms_from_carry(carry),
    )
    return sched.balance_after(months_elapsed - 1, principal)


_PAYOFF_EXIT_TYPES = {"full_payoff", "tranche_payoff"}
def _loan_payoff_fractions(module, phases: list) -> tuple[Decimal, dict[str, float]] | None:
    """``(payoff fraction at sale, {period: fraction})`` for a loan repaid
    at sale: payoff balance ÷ principal at the sale, and for each year-end
    period before it (12, 24, …) the balance a sale at the end of that
    period would repay ÷ principal (the export's "IRR if exit at year Y").
    None when the module is not repaid at sale (not debt, bridge retired at
    refi, forgiven / converted, no principal)."""
    if not _is_debt_cm(module):
        return None
    src = getattr(module, "source", None) or {}
    if src.get("is_bridge") or _leftover_cash_terms(src) is not None:
        return None  # leftover-cash loans: owed amount comes from equity_flows
    exit_type = str(((getattr(module, "exit_terms", None) or {}).get("exit_type")) or "full_payoff")
    if exit_type not in _PAYOFF_EXIT_TYPES:
        return None
    principal = _to_decimal(src.get("amount"))
    if principal <= ZERO:
        return None
    # The sale month operates and pays (FOLLOWUPS 324 ruling 2): the sale
    # repays the balance after that month's payment.
    sale_at = sum(p.months for p in phases if p.period_type != PeriodType.exit)
    hold_months = sum(p.months for p in phases)
    start_abs = _loan_start_abs_month(module, phases)
    months = max(0, hold_months - start_abs)
    year_ends = range(12, sale_at, 12)
    if months == 0:
        return Decimal("1"), {str(p): 1.0 for p in year_ends}
    sched = _paid_schedule(module, phases, _build_milestone_month_map(phases), months, principal)
    bal = sched.balance_after(months - 1, principal)
    # Period p is absolute month p (0-based); a sale at its end repays the
    # balance after loan month p - start (the whole principal before the
    # loan starts: whatever of it has funded is still owed).
    by_period = {
        str(p): round(float(max(ZERO, sched.balance_after(p - start_abs, principal)) / principal), 8)
        for p in year_ends
    }
    return max(ZERO, bal / principal), by_period


def _scheduled_operation_ds(
    capital_modules: list, schedule_module_ids: set
) -> Decimal:
    """Sum monthly DS during the operation phase for scheduled-carry modules.

    Each scheduled module contributes the DS of its last PI/IO carry phase
    (typically the long-term P&I phase after IR/CI pre-funded phases). Used
    to keep the DSCR aggregate non-zero when debt is sized via carry.schedule.
    """
    total = ZERO
    for module in capital_modules:
        if module.id not in schedule_module_ids:
            continue
        carry = module.carry or {}
        principal = Decimal(str((module.source or {}).get("amount") or 0))
        if principal <= ZERO:
            continue
        _factor = _custom_ds_factor(module)
        if _factor is not None:
            # Custom payment terms: monthly equivalent of the largest year.
            total += _q(principal * _factor)
            continue
        base_rate = (module.source or {}).get("interest_rate_pct")
        base_amort = (module.source or {}).get("amort_term_years")
        operation_phase: dict | None = None
        for phase in (carry.get("schedule") or []):
            ct = (phase.get("carry_type") or "").replace(
                "accruing", "capitalized_interest"
            )
            if ct in ("pi", "io_only"):
                operation_phase = {**phase, "carry_type": ct}
        if operation_phase is not None:
            total += _period_ds_from_schedule_phase(
                operation_phase, principal, base_rate, base_amort
            )
        elif not carry.get("schedule"):
            # A loan set up in the simple form that is laid out month by
            # month only because it is replaced later: its own operating payment.
            total += _sum_debt_service([module], is_construction=False)
    return total


def _period_ds_from_schedule_phase(
    phase: dict,
    principal: Decimal,
    base_rate: float | None,
    base_amort_years: int | None = None,
) -> Decimal:
    """Monthly DS contribution for a single carry schedule phase.

    Amort term precedence mirrors _op_phase_rate_and_amort (the auto-sizer):
    phase override → module source.amort_term_years → 30y default. The
    builder stores the loan-level amort term on source, so a PI schedule
    phase without its own override must fall back to it or sized DSCR
    diverges from realised DSCR.
    """
    ct = phase.get("carry_type", "none")
    if ct in ("interest_reserve", "capitalized_interest", "none"):
        return ZERO  # pre-funded or no DS
    rate = phase.get("rate_pct") or base_rate
    if not rate:
        return ZERO
    if ct == "io_only":
        return _monthly_io(principal, rate)
    if ct == "pi":
        ay = int(phase.get("amort_term_years") or base_amort_years or 30)
        return _monthly_pmt(principal, rate, ay)
    return ZERO


def _pv_from_pmt(monthly_pmt: Decimal, rate_pct: float | None, amort_years: int) -> Decimal:
    """Compute PV (loan principal) given a target monthly P&I payment."""
    if not rate_pct or monthly_pmt <= ZERO:
        return ZERO
    monthly_rate = Decimal(str(rate_pct)) / HUNDRED / Decimal("12")
    n = amort_years * 12
    if monthly_rate == ZERO:
        return _q(monthly_pmt * Decimal(n))
    pv_factor = (ONE - (ONE + monthly_rate) ** -n) / monthly_rate
    return _q(monthly_pmt * pv_factor)


def _stabilized_income_monthly(streams: list) -> Decimal:
    """Income collected in a stabilized month, before growth."""
    stabilized = PeriodType.stabilized
    gross_revenue = ZERO
    for stream in streams:
        if not _is_stream_active(stream, stabilized):
            continue
        base = _stream_base_amount(stream)
        occupancy = _percent(stream.stabilized_occupancy_pct, default=Decimal("95"))
        bad_debt_pct = _percent(getattr(stream, "bad_debt_pct", None))
        concessions_pct = _percent(getattr(stream, "concessions_pct", None))
        gross_revenue += _q(base * occupancy * (ONE - bad_debt_pct - concessions_pct))
    return gross_revenue


def refresh_percent_lines(streams: list, expense_lines: list) -> None:
    """Set each percent-of-income line's ``annual_amount`` from today's income.

    The monthly run charges the percent on each month's own income; this yearly
    figure is what the builder shows and what loan and reserve sizing read.
    """
    percent_lines = [line for line in expense_lines if is_percent_of_income(line)]
    if not percent_lines:
        return
    income = _stabilized_income_monthly(streams) * Decimal("12")
    for line in percent_lines:
        amount = _q(max(income, ZERO) * _percent(line.per_value))
        if _to_decimal(line.annual_amount) != amount:
            line.annual_amount = amount


def _estimate_stabilized_noi_monthly(
    streams: list,
    expense_lines: list,
    inputs: "OperationalInputs",
) -> Decimal:
    """Estimate stabilized monthly NOI from line items — used for debt sizing pre-pass."""
    stabilized = PeriodType.stabilized
    gross_revenue = _stabilized_income_monthly(streams)

    operating_expenses = ZERO
    for line in expense_lines:
        if not _is_expense_line_active(line, stabilized):
            continue
        annual = _to_decimal(line.annual_amount)
        operating_expenses += _q(annual / Decimal("12"))

    return _q(gross_revenue - operating_expenses)


def _paid_off_before_the_end(module, phases: list) -> bool:
    """Does the loan finish paying down before the deal's last month (a
    15-year loan in a 20-year hold)? The level-payment constants know nothing
    of loan months and would go on charging the payment after the balance is
    zero (true until Dec 2026), so such a loan is laid out month by month,
    where the payments stop when it is repaid. False for a loan that never
    pays down, one paid from leftover cash, and anything that is not debt."""
    if not _is_debt_cm(module):
        return False
    src = getattr(module, "source", None) or {}
    carry = getattr(module, "carry", None) or {}
    if _leftover_cash_terms(src) is not None:
        return False
    schedule = _effective_carry_schedule(module) or _schedule_from_legacy_carry(carry, src)
    if not schedule:
        return False
    mm = _build_milestone_month_map(phases)
    start_abs = _loan_start_abs_month(module, phases)
    resolved = _resolve_carry_schedule(schedule, mm, start_abs)
    last = resolved[-1] if resolved else None
    if last is None or last.get("carry_type") != "pi":
        return False
    if not (last.get("rate_pct") or src.get("interest_rate_pct") or carry.get("io_rate_pct")):
        return False
    amort = int(last.get("amort_term_years") or src.get("amort_term_years") or 30)
    loan_months = mm.get("_total", 0) - start_abs
    return int(last.get("start_loan_month") or 0) + amort * 12 < loan_months


def _schedule_loan_ids(capital_modules: list, phases: list | None = None) -> set:
    """Loans laid out month by month (a typed payment schedule, one that
    changes part-way, or, given the deal's ``phases``, one repaid before the
    deal ends), not by the two-phase payment constants."""
    return {
        m.id for m in capital_modules
        if _is_debt_cm(m) and (
            _effective_carry_schedule(m) or _changes_part_way(m)
            or (phases is not None and _paid_off_before_the_end(m, phases))
        )
    }


def _schedule_ds_by_month(
    capital_modules: list, schedule_ids: set, phases: list, milestone_month_map: dict,
) -> dict[int, Decimal]:
    """``{absolute month: debt service}`` for the schedule-based loans, on
    their amounts as they stand."""
    total_months = sum(p.months for p in phases)
    out: dict[int, Decimal] = {}
    for m in capital_modules:
        if m.id not in schedule_ids:
            continue
        if (_has_custom_payments(m.carry or {}) or _changes_part_way(m)
                or _paid_off_before_the_end(m, phases)):
            # Custom payment calendar / amortization shape, a loan replaced
            # when its lender's commitment ends, one paid down when it
            # converts, or one repaid before the deal ends: lay the loan out
            # month by month (lumpy payments, rounded principal, the
            # pay-down, the new loan, payoff, no payment once it is repaid).
            for abs_m, ds in _custom_payment_schedule_ds(
                m, phases, milestone_month_map, total_months
            ).items():
                out[abs_m] = out.get(abs_m, ZERO) + ds
            continue
        src = m.source or {}
        principal = Decimal(str(src.get("amount") or 0))
        start_abs = _loan_start_abs_month(m, phases)
        resolved = _resolve_carry_schedule(
            (m.carry or {}).get("schedule", []), milestone_month_map, start_abs)
        for abs_m in range(total_months):
            loan_m = abs_m - start_abs
            if loan_m < 0:
                continue
            ds = _period_ds_from_schedule_phase(
                _carry_for_loan_month(resolved, loan_m), principal,
                src.get("interest_rate_pct"), src.get("amort_term_years"),
            )
            if ds:
                out[abs_m] = out.get(abs_m, ZERO) + ds
    return out


def _lease_up_loan_payments(capital_modules: list, phases: list, milestone_month_map: dict) -> list[Decimal]:
    """What the schedule-based loans are paid in each lease-up month
    (payments and yearly fees), on their amounts as they stand: the months
    their interest is not paid from the budget. One entry per lease-up month."""
    start = sum(
        p.months for p in phases
        if _PERIOD_TYPE_RANK.get(p.period_type, 99) < _PERIOD_TYPE_RANK.get(PeriodType.lease_up, 99)
    )
    months = sum(p.months for p in phases if p.period_type == PeriodType.lease_up)
    ds = _schedule_ds_by_month(
        capital_modules, _schedule_loan_ids(capital_modules, phases), phases, milestone_month_map)
    fees = _loan_fee_items_by_month(capital_modules, phases, milestone_month_map)
    return [
        _q(ds.get(start + k, ZERO) + sum((a for _l, a in fees.get(start + k, ())), ZERO))
        for k in range(months)
    ]


async def _write_odr_line(
    session: AsyncSession, use_lines: list, project_id, amount: Decimal, notes: str,
) -> None:
    """Keep the one "Operating Deficit Reserve" cost line at ``amount``
    (created when there is something to hold and no line yet)."""
    for ul in use_lines:
        if getattr(ul, "label", "") == "Operating Deficit Reserve":
            ul.amount = amount
            ul.notes = notes
            ul.cost_category = "soft"
            session.add(ul)
            return
    if project_id and amount > ZERO:
        new_odr = UseLine(
            project_id=project_id,
            label="Operating Deficit Reserve",
            phase="lease_up",
            amount=amount,
            timing_type="first_day",
            cost_category="soft",
            dev_fee_basis_bucket="operating_deficit_reserve",
            notes=notes,
        )
        session.add(new_odr)
        use_lines.append(new_odr)


def _odr_pool(
    streams: list,
    expense_lines: list,
    inputs: "OperationalInputs",
    lease_up_months: int,
    loan_payments: list[Decimal] | None = None,
) -> Decimal:
    """Operating Deficit Reserve — Σ max(OpEx_k − LUR_k, 0) across lease-up.

    ``loan_payments`` (one per lease-up month; bond deals only, see
    ``_lease_up_loan_payments``) adds the loan payment due that month to the
    month's costs: Σ max(OpEx_k + payment_k − LUR_k, 0).

    Spec §3.2: ODR funds the gap between operating cost and effective rent
    while the property absorbs from initial → stabilized occupancy. Sizes
    off the deal's curves (income ramp + opex ramp) so the pool reflects
    exactly the months the property cannot self-fund OpEx.

    Returns ``ZERO`` when ``lease_up_months <= 0`` — ODR is not auto-created
    on pure acquisition / stabilized deals (gating is enforced at the
    write-back site).

    The ramp model mirrors the period loop's contract: occupancy steps
    linearly from ``initial_occupancy_pct`` to ``stabilized_occupancy_pct``;
    per-stream effective revenue scales by ``(occ × (1 − bad_debt −
    concessions))``; expense lines flagged ``scale_with_lease_up`` follow
    the same ramp (floored at ``lease_up_floor_pct``); other lines stay
    at their stabilized monthly run-rate. Balance-independent — does not
    enter the principal divisor solve.
    """
    if lease_up_months <= 0:
        return ZERO

    # NULL initial_occupancy_pct → 0% (new construction, no pre-leasing).
    # Matches the wizard slider default and label text ("0% = new
    # construction (no pre-leasing). Higher = existing tenants staying
    # through lease-up."). The old 50% default produced a silent
    # mismatch where the UI showed 0 but the engine ran as if 50.
    initial_occ = _percent(inputs.initial_occupancy_pct, default=ZERO)
    stabilized_occ = Decimal("0.95")

    stream_inputs: list[tuple[Decimal, Decimal, Decimal]] = []
    for stream in streams:
        if not _is_stream_active(stream, PeriodType.lease_up):
            continue
        base = _stream_base_amount(stream)
        occ_target = _percent(stream.stabilized_occupancy_pct, default=Decimal("95"))
        bad_debt = _percent(getattr(stream, "bad_debt_pct", None))
        concessions = _percent(getattr(stream, "concessions_pct", None))
        net_factor = ONE - bad_debt - concessions
        stream_inputs.append((base, occ_target, net_factor))

    expense_inputs: list[tuple[Decimal, bool, Decimal]] = []
    income_share = ZERO
    for line in expense_lines:
        if not _is_expense_line_active(line, PeriodType.lease_up):
            continue
        if is_percent_of_income(line):
            income_share += _percent(line.per_value)
            continue
        monthly = _q(_to_decimal(line.annual_amount) / Decimal("12"))
        scale_with_ramp = bool(getattr(line, "scale_with_lease_up", False))
        floor_pct = _percent(getattr(line, "lease_up_floor_pct", None), default=ZERO)
        expense_inputs.append((monthly, scale_with_ramp, floor_pct))

    # Use the same curve as the period-loop and revenue side. Reading
    # `lease_up_curve` and `lease_up_curve_steepness` directly off
    # inputs keeps the three call sites byte-identical.
    _lu_curve = str(getattr(inputs, "lease_up_curve", None) or "linear")
    _lu_steep = getattr(inputs, "lease_up_curve_steepness", None)

    pool = ZERO
    for k in range(lease_up_months):
        ramp_occ = lease_up_ramp_occupancy(
            initial_occ=initial_occ,
            stabilized_occ=stabilized_occ,
            month_index=k,
            months=lease_up_months,
            curve=_lu_curve,
            steepness=_lu_steep,
        )

        income_k = ZERO
        for base, occ_target, net_factor in stream_inputs:
            stream_occ = (
                (ramp_occ / stabilized_occ) * occ_target
                if stabilized_occ > ZERO
                else ZERO
            )
            income_k += _q(base * stream_occ * net_factor)

        opex_k = _q(income_k * income_share)
        for monthly, scale_with_ramp, floor_pct in expense_inputs:
            scale = ONE
            if scale_with_ramp:
                scale = max(ramp_occ, floor_pct)
            opex_k += _q(monthly * scale)

        deficit = opex_k - income_k
        if loan_payments is not None and k < len(loan_payments):
            deficit += loan_payments[k]
        if deficit > ZERO:
            pool += deficit

    return _q(pool)


def _ir_lease_up_pool(
    funded: Decimal,
    rate_pct: float | Decimal,
    n_months: int,
    lease_up_phase: "PhaseSpec",
    streams: list,
    expense_lines: list,
    inputs: "OperationalInputs",
) -> Decimal:
    """IR pool required for lease-up months. Spec convention: **LUR-blind**.

    Per the reserves-spec-align design (§3.1), the Interest Reserve must
    cover 100% of calculated interest over its active window — the lender
    wants full interest funded at Close regardless of how lease-up rent
    actually materializes. Revenue is therefore NOT netted against sized
    interest; the ramping LUR becomes a principal-paydown sweep at runtime
    (Slice 5) rather than a sizing offset.

    Returns ``funded × monthly_rate × n_months`` (full-balance accrual to
    match the ``"lump"`` draw-schedule used in ``_draw_schedule_for``).
    Parameters ``lease_up_phase``, ``streams``, ``expense_lines``, ``inputs``
    are kept in the signature so callers (and future net-of-revenue modes)
    do not need to be touched — but they are unused in the spec-aligned
    path.
    """
    del lease_up_phase, streams, expense_lines, inputs  # LUR-blind by design.
    if n_months <= 0 or rate_pct <= ZERO:
        return ZERO
    rate = Decimal(str(rate_pct))
    monthly_interest = _q(funded * rate / HUNDRED / Decimal("12"))
    return _q(monthly_interest * Decimal(n_months))


def _sum_ir_lease_up_interest(modules: list, phases: list) -> Decimal:
    """Monthly interest for IR-carry loans that extend through lease-up.

    After auto-sizing, call this to get the total monthly interest amount
    that income should cover during lease-up (passed to _compute_period).
    Only counts loans whose active window extends past the lease-up phase
    (end_rank > 4, i.e. through stabilized or further).
    """
    lease_up_phase = next((p for p in phases if p.period_type == PeriodType.lease_up), None)
    if not lease_up_phase:
        return ZERO
    total = ZERO
    for m in modules:
        if not _is_debt_cm(m):
            continue
        carry = m.carry or {}
        ct = _carry_type_for_phase(carry, is_construction=True)
        if ct != "interest_reserve":
            continue
        end_rank = _resolve_active_end_rank(m, modules)
        if end_rank <= 4:
            continue
        src = m.source or {}
        amount = _to_decimal(src.get("amount") or 0)
        if amount <= ZERO:
            continue
        # Use the schedule's IR-phase rate, not the headline source rate.
        # The cashflow engine charges the schedule rate during the carry
        # phase — pulling source.interest_rate_pct here over-estimates IR
        # whenever the schedule rate differs from the headline rate
        # (e.g. tax-exempt bonds with reduced carry-phase rate).
        rate = Decimal(str(
            _constr_phase_rate_pct(carry, src)
            or src.get("interest_rate_pct")
            or 0
        ))
        if rate > ZERO:
            total += _q(amount * rate / HUNDRED / Decimal("12"))
    return total


_RENT_STREAM_TYPES = ("residential_rent", "commercial_rent")


def _underwriting_figures(
    streams: list, expense_lines: list, inputs, *, full_noi: bool,
) -> "_UWDealFigures":
    """The deal's own stabilized-year figures a lender's underwriting is
    measured against (annual, today's dollars; app/engines/underwriting_noi.py).

    ``full_noi`` says which NOI the adjustments will be applied to: the
    previous compute's (True: it already has the replacement reserve and the
    legacy scalar property tax taken out) or the line-item estimate (False:
    it has neither)."""
    stabilized = PeriodType.stabilized
    potential = collected = other = ZERO
    for stream in streams:
        if not _is_stream_active(stream, stabilized):
            continue
        base = _stream_base_amount(stream)
        got = base * _percent(stream.stabilized_occupancy_pct, default=Decimal("95")) * (
            ONE - _percent(getattr(stream, "bad_debt_pct", None))
            - _percent(getattr(stream, "concessions_pct", None))
        )
        kind = getattr(stream, "stream_type", None)
        if str(getattr(kind, "value", kind)) in _RENT_STREAM_TYPES:
            potential += base
            collected += got
        else:
            other += got
    management = tax = ZERO
    for line in expense_lines:
        if not _is_expense_line_active(line, stabilized):
            continue
        amount = _to_decimal(line.annual_amount)
        if normalize_opex_label((getattr(line, "label", "") or "").strip()) == "Property Management":
            management += amount
        elif is_property_tax_label(line.label):
            tax += amount
    units = _operating_unit_count(inputs, stabilized)
    reserve = ZERO
    if full_noi:
        tax += _to_decimal(getattr(inputs, "property_tax_annual", None) or 0)
        reserve = _to_decimal(getattr(inputs, "capex_reserve_per_unit_annual", None) or 0) * units
    twelve = Decimal("12")
    return _UWDealFigures(
        rent_potential=potential * twelve, rent_collected=collected * twelve,
        other_income=other * twelve, management=management, reserve_in_noi=reserve,
        property_tax=tax, units=units,
    )


def _underwrite_loan(
    module, noi_annual: Decimal, streams: list, expense_lines: list, inputs,
    *, full_noi: bool,
) -> dict | None:
    """The bridge from the deal's NOI to this loan's lender NOI
    (``source.underwriting``), or None when the loan has no such settings."""
    terms = _uw_terms_from_source(getattr(module, "source", None))
    if terms is None:
        return None
    return _uw_underwrite(
        noi_annual, terms,
        _underwriting_figures(streams, expense_lines, inputs, full_noi=full_noi),
    )


def _lender_noi_by_period(
    noi_by_period: list[Decimal] | None, adjustment_annual: object, inputs,
) -> list[Decimal] | None:
    """The projected NOI a lender tests: each month moved by its share of
    the yearly underwriting adjustment, grown like expenses."""
    adj = _to_decimal(adjustment_annual or 0)
    if noi_by_period is None or adj == ZERO:
        return noi_by_period
    monthly = adj / Decimal("12")
    rate = getattr(inputs, "expense_growth_rate_pct_annual", None)
    return [n + monthly * _growth_factor(rate, _growth_months(p)) for p, n in enumerate(noi_by_period)]


def _loan_fees(module, *, permanent: bool = False) -> tuple:
    """The annual fees charged on a scheduled loan's balance
    (``source.annual_fees``, app/engines/loan_fees.py). () for anything that
    is not a scheduled loan: not debt, or paid from leftover cash.
    ``permanent`` leaves out the fees a converting loan stops paying when it
    converts."""
    if not _is_debt_cm(module):
        return ()
    src = getattr(module, "source", None) or {}
    if not (src.get("annual_fees") or src.get("variable_rate")) or _leftover_cash_terms(src) is not None:
        return ()
    fees = _fees_from_source(src)
    if permanent and _conversion_for(module) is not None:
        return _permanent_fees(fees)
    return fees


def _conversion_for(module):
    """The loan's conversion settings (``source.conversion``,
    app/engines/conversion.py), or None: none set, not debt, a bridge, or a
    loan paid from leftover cash."""
    if not _is_debt_cm(module):
        return None
    src = getattr(module, "source", None) or {}
    if not src.get("conversion") or src.get("is_bridge") or _leftover_cash_terms(src) is not None:
        return None
    return _read_conversion(src)


def _conversion_month(module, phases: list, mm: dict | None = None) -> int | None:
    """The loan month a converting loan converts in, or None."""
    conv = _conversion_for(module)
    if conv is None:
        return None
    if mm is None:
        mm = _build_milestone_month_map(phases)
    return _conversion_loan_month(conv, mm, _loan_start_abs_month(module, phases))


def _fee_factor(module, *, counted_only: bool = True) -> Decimal:
    """Monthly fee per $1 of the loan before any principal is repaid: the
    add-on to the monthly payment factor wherever coverage is tested
    (``counted_only``) . ZERO for a loan with no fees. On a converting loan
    these are the fees it carries once converted: what it is sized on."""
    fees = _loan_fees(module, permanent=True)
    return _fee_rate_per_dollar(fees, counted_only=counted_only) if fees else ZERO


def _loan_fee_charges(
    module, phases: list, mm: dict, *, principal: Decimal | None = None,
    counted_only: bool = False, apply_rounding: bool = True, as_paid: bool = False,
    all_loans_face=None,
) -> tuple[int, dict[int, list]]:
    """``(loan start month, {loan month: [(fee, amount), ...]})`` for a loan's
    annual fees over the projection, on the same balance path the cash flow
    pays (its payment terms, or the default monthly P&I). ``as_paid`` follows
    a pay-down at conversion too, so a fee on the balance falls with it.
    ``all_loans_face(abs month)`` is every loan's original amount outstanding
    that month, for a fee on every loan (FOLLOWUPS 316)."""
    start_abs = _loan_start_abs_month(module, phases)
    fees = tuple(f for f in _loan_fees(module) if f.counts_in_coverage or not counted_only)
    if not fees:
        return start_abs, {}
    carry = getattr(module, "carry", None) or {}
    src = getattr(module, "source", None) or {}
    if principal is None:
        principal = _to_decimal(src.get("amount") or 0)
    if principal <= ZERO:
        return start_abs, {}
    schedule = _effective_carry_schedule(module) or _schedule_from_legacy_carry(carry, src)
    resolved = _resolve_carry_schedule(schedule, mm, start_abs)
    if as_paid:
        resolved = _with_pay_down(resolved, module)
    sched = _build_loan_schedule(
        principal=principal, phases=resolved,
        n_months=max(0, mm.get("_total", 0) - start_abs),
        base_rate_pct=src.get("interest_rate_pct") or carry.get("io_rate_pct"),
        base_amort_years=src.get("amort_term_years"),
        terms=_payment_terms_from_carry(carry) if _has_custom_payments(carry) else _PaymentTerms(),
        apply_rounding=apply_rounding,
    )

    def _carry_type(loan_month: int) -> str:
        return str(_carry_for_loan_month(resolved, loan_month).get("carry_type") or "none")

    return start_abs, _fees_by_loan_month(
        sched, _carry_type, principal, fees,
        conversion_month=_conversion_month(module, phases, mm),
        all_loans_face=(
            (lambda loan_month: all_loans_face(start_abs + loan_month))
            if all_loans_face is not None else None
        ),
    )


def _all_loans_face(capital_modules: list, phases: list):
    """``face(abs month)``: the original amount of every loan in the deal
    outstanding that month and not marked taxable, from its start to its
    payoff (the sale, its maturity, or the loan that takes it out). What an
    issuer fee on all the bonds is charged on (FOLLOWUPS 316)."""
    windows: list[tuple[int, int, Decimal]] = []
    for m in capital_modules:
        if not _is_debt_cm(m) or _tax_status(getattr(m, "source", None)) == "taxable":
            continue
        amount = _to_decimal((getattr(m, "source", None) or {}).get("amount") or 0)
        if amount <= ZERO:
            continue
        end_rank = _resolve_active_end_rank(m, capital_modules)
        # A loan repaid at the sale is outstanding through the sale month,
        # which pays (FOLLOWUPS 324 ruling 2).
        end_abs = sum(
            p.months for p in phases
            if _PERIOD_TYPE_RANK.get(p.period_type, 99) < end_rank
            or (end_rank >= _PERIOD_TYPE_RANK[PeriodType.exit] and p.period_type == PeriodType.exit)
        )
        windows.append((_loan_start_abs_month(m, phases), end_abs, amount))

    def face(abs_month: int) -> Decimal:
        return sum((a for s, e, a in windows if s <= abs_month < e), ZERO)

    return face


def _loan_fee_items_by_month(capital_modules: list, phases: list, mm: dict) -> dict[int, list[tuple[str, Decimal]]]:
    """``{absolute month: [(line label, amount), ...]}``: every loan's fee
    charges, the cash the property pays alongside debt service."""
    out: dict[int, list[tuple[str, Decimal]]] = {}
    for m in capital_modules:
        if not _loan_fees(m):
            continue
        face = (
            _all_loans_face(capital_modules, phases)
            if any(f.basis == "all_bonds" for f in _loan_fees(m)) else None
        )
        start_abs, charges = _loan_fee_charges(m, phases, mm, as_paid=True, all_loans_face=face)
        loan = getattr(m, "label", None) or "Loan"
        rep = _replacement_for(m)
        for loan_month, items in charges.items():
            if rep is not None and loan_month >= rep.loan_month:
                continue  # the yearly fees end with the loan they were charged on
            for fee, amount in items:
                amount = _q(amount)
                if amount > ZERO:
                    out.setdefault(start_abs + loan_month, []).append((f"{loan} — {fee.label}", amount))
    return out


def _counted_fees_operation_monthly(capital_modules: list) -> Decimal:
    """Monthly fees that count in coverage, on each loan's full balance, for
    loans that make payments in operation. Added to the operating debt
    service the DSCR output divides by, so reported coverage is the coverage
    the loan was sized to."""
    total = ZERO
    for m in capital_modules:
        factor = _fee_factor(m)
        if factor <= ZERO:
            continue
        src = m.source or {}
        principal = _to_decimal(src.get("amount") or 0)
        schedule = _effective_carry_schedule(m) or _schedule_from_legacy_carry(m.carry or {}, src)
        last = str((schedule[-1] if schedule else {}).get("carry_type") or "none")
        if principal > ZERO and last in ("io_only", "pi"):
            total += _q(principal * factor)
    return total


def _sizing_tests_for(module):
    """The lender's own sizing tests on a scheduled loan
    (``source.sizing_tests``, app/engines/sizing_tests.py), or None: no
    settings, not debt, or a loan paid from leftover cash."""
    if not _is_debt_cm(module):
        return None
    src = getattr(module, "source", None) or {}
    if not src.get("sizing_tests") or _leftover_cash_terms(src) is not None:
        return None
    return _st_from_source(src)


def _sizing_test_payment(module, tests, rate_pct, amort_years) -> tuple[Decimal, Decimal, int] | None:
    """``(monthly test payment per $1, test rate %, paydown years)`` when the
    lender tests coverage on a level paying-down payment, else None (the
    test uses the payment the loan really makes).

    The fees the lender counts are inside the test rate, so the caller must
    not add them to the payment again."""
    if tests is None or not tests.amortizing:
        return None
    fee_rate = sum(
        (f.rate_pct for f in _loan_fees(module, permanent=True) if f.counts_in_coverage), ZERO,
    )
    rate = _st_sizing_rate_pct(tests, rate_pct, fee_rate)
    years = int(tests.amort_years or amort_years or 30)
    return _level_payment_factor(rate, years), rate, years


def _purchase_price(use_lines: list) -> Decimal:
    """What was paid for the property: the acquisition-category use lines."""
    return sum(
        (_to_decimal(ul.amount) for ul in use_lines
         if str(getattr(ul, "cost_category", "") or "") == "acquisition"
         and str(getattr(ul.phase, "value", ul.phase)) != "exit"),
        ZERO,
    )


def _sizing_value(tests, noi: Decimal, cap_rate: Decimal, use_lines: list, all_costs: Decimal):
    """``(value, basis)`` for a loan-to-value test whose value the lender
    sets (a typed appraisal, or a cap at cost), or None: the caller keeps the
    lender's NOI at the cap rate, exactly as before."""
    if tests is None or not tests.sets_value:
        return None
    by_cap_rate = _q(noi / cap_rate) if noi > ZERO and cap_rate > ZERO else None
    return _st_property_value(
        tests, cap_rate_value=by_cap_rate, purchase_price=_purchase_price(use_lines),
        all_costs=all_costs,
    )


def _sizing_summary(
    *, gap_fill: Decimal, dscr: Decimal | None, ltv: Decimal | None, principal: Decimal,
    noi: Decimal, value: Decimal | None, value_basis: str, ltv_pct: object,
    dscr_min: Decimal, test_payment, value_addon_pct: Decimal | None = None,
) -> dict:
    """What each sizing test allowed and which one set the loan
    (``source.sizing_summary``), written for a loan with sizing tests."""
    def money(v: Decimal | None) -> str | None:
        return None if v is None or v >= _NO_CAP else str(_whole_dollar(v))

    binding = "gap_fill"
    if ltv is not None and principal == ltv and ltv < gap_fill:
        binding = "ltv"
    elif dscr is not None and principal == dscr and dscr < gap_fill:
        binding = "dscr"
    out = {
        "gap_fill": money(gap_fill), "dscr": money(dscr), "ltv": money(ltv),
        "binding": binding, "noi": str(_whole_dollar(noi)), "dscr_min": float(dscr_min),
        "value": money(value), "value_basis": value_basis,
        "ltv_pct": float(ltv_pct) if ltv_pct is not None else None,
        "test_payment": "amortizing" if test_payment is not None else "as_paid",
    }
    if value_addon_pct is not None and value_basis == "purchase_price":
        out["value_addon_pct"] = float(value_addon_pct)
    if test_payment is not None:
        out["test_rate_pct"] = float(test_payment[1].quantize(Decimal("0.0001")))
        out["test_amort_years"] = test_payment[2]
    return out


#: "No limit from this test" inside the sizer.
_NO_CAP = Decimal("999999999999")


def _round_par(principal: Decimal, src: dict) -> Decimal:
    """Round a sized loan DOWN to ``source.par_round_to`` (e.g. $5,000 bond
    denominations). Down, so a DSCR / LTV cap is never exceeded; the few
    dollars short surface as Sources gap / equity like any other shortfall."""
    step = _to_decimal(src.get("par_round_to") or 0)
    if step <= ZERO or principal <= ZERO:
        return principal
    return (principal / step).to_integral_value(rounding="ROUND_FLOOR") * step


def _dscr_test_every_year(module) -> bool:
    return str((getattr(module, "source", None) or {}).get("dscr_test") or "") == "every_year"


def _loan_year_ds_per_dollar(module, phases: list) -> list[Decimal]:
    """Debt service per $1 in each loan year (year 1 = the loan's first 12
    months), on the loan's own payment terms — the same schedule the cash
    flow pays (custom terms) or its default monthly P&I."""
    by_month, n_months, unit = _loan_ds_by_month(module, phases)
    years = []
    for y in range(n_months // 12):
        years.append(sum((by_month.get(m, ZERO) for m in range(y * 12, y * 12 + 12)), ZERO) / unit)
    return years


def _loan_ds_by_month(module, phases: list) -> tuple[dict[int, Decimal], int, Decimal]:
    """``({loan month: debt service}, months laid out, the principal it was
    laid out on)``: the loan's payments and the fees its lender counts, month
    by month, on its own payment terms."""
    from app.engines.loan_schedule import PaymentTerms as _PT, build_loan_schedule as _bls

    carry = getattr(module, "carry", None) or {}
    src = getattr(module, "source", None) or {}
    schedule = _effective_carry_schedule(module) or _schedule_from_legacy_carry(carry, src)
    mm = _build_milestone_month_map(phases)
    start_abs = _loan_start_abs_month(module, phases)
    resolved = _resolve_carry_schedule(schedule, mm, start_abs)
    n_months = max(0, mm.get("_total", 0) - start_abs)
    unit = Decimal("1000000")
    sched = _bls(
        principal=unit, phases=resolved, n_months=n_months,
        base_rate_pct=src.get("interest_rate_pct") or carry.get("io_rate_pct"),
        base_amort_years=src.get("amort_term_years"),
        terms=_payment_terms_from_carry(carry) if _has_custom_payments(carry) else _PT(),
        apply_rounding=False,
    )
    by_month = sched.set_aside_by_month()
    # Laid out on a stand-in $1M, so the fees' dollar floors and caps cannot
    # apply: their percent alone (FOLLOWUPS 316).
    counted = _fees_percent_only(tuple(f for f in _loan_fees(module) if f.counts_in_coverage))
    if counted:
        # Fees the lender counts are debt service for the test (FOLLOWUPS 285).
        charges = _fees_by_loan_month(
            sched, lambda lm: _carry_for_loan_month(resolved, lm).get("carry_type"), unit, counted,
            conversion_month=_conversion_month(module, phases, mm),
        )
        for lm, items in charges.items():
            by_month[lm] = by_month.get(lm, ZERO) + sum((a for _f, a in items), ZERO)
    return by_month, n_months, unit


def _loan_year_noi(module, noi_by_period: list[Decimal], phases: list) -> list[Decimal]:
    """NOI in each full loan year inside the projection."""
    start_abs = _loan_start_abs_month(module, phases)
    out = []
    y = 0
    while start_abs + (y + 1) * 12 <= len(noi_by_period):
        out.append(sum(noi_by_period[start_abs + y * 12:start_abs + (y + 1) * 12], ZERO))
        y += 1
    return out


def _tested_years(module, n_years: int) -> range:
    src = getattr(module, "source", None) or {}
    first = max(1, int(src.get("dscr_test_from_year") or 1))
    last = int(src.get("dscr_test_to_year") or n_years)
    return range(first, min(last, n_years) + 1)


def _principal_for_every_year_dscr(
    module, noi_by_period: list[Decimal], phases: list, dscr_min: Decimal,
    fixed_ds_annual: Decimal, test_factor: Decimal | None = None,
) -> tuple[Decimal | None, int | None]:
    """Largest principal whose debt service clears ``dscr_min`` in every
    tested loan year (FOLLOWUPS 250 C).

    DS is linear in principal, so year y allows
    ``P ≤ (NOI_y / DSCR − fixed DS) / ds_per_dollar_y``; the answer is the
    smallest over the tested years, and that year is the binding one. Years
    with no debt service (pre-funded interest) do not constrain. None when no
    full tested year falls inside the projection — the caller keeps the
    stabilized-year cap.

    ``test_factor`` (the lender's monthly test payment per $1, FOLLOWUPS 285
    slice 3) replaces each paying year's own debt service with twelve of
    those payments, so an interest-only year is tested as if it paid down.
    """
    per_dollar = _loan_year_ds_per_dollar(module, phases)
    noi_years = _loan_year_noi(module, noi_by_period, phases)
    n = min(len(per_dollar), len(noi_years))
    best: Decimal | None = None
    best_year: int | None = None
    for y in _tested_years(module, n):
        d = per_dollar[y - 1]
        if d <= ZERO:
            continue
        if test_factor is not None:
            d = test_factor * Decimal("12")
        room = noi_years[y - 1] / dscr_min - fixed_ds_annual
        cap = max(ZERO, room) / d
        if best is None or cap < best:
            best, best_year = _q(cap), y
    return best, best_year


def _write_coverage_by_year(
    capital_modules: list, noi_by_period: list[Decimal], phases: list, inputs=None,
) -> None:
    """Persist the year-by-year coverage table on each every-year-tested loan
    (``source.coverage_by_year``): loan year, NOI, the loan's debt service,
    coverage, and whether the year was tested."""
    for m in capital_modules:
        if not (_is_debt_cm(m) and _dscr_test_every_year(m)):
            continue
        src = dict(m.source or {})
        par = _to_decimal(src.get("amount") or 0)
        per_dollar = _loan_year_ds_per_dollar(m, phases)
        # A loan with underwriting settings is tested on the lender's NOI.
        _uw_adj = (src.get("underwriting_noi") or {}).get("adjustment_annual")
        noi_years = _loan_year_noi(
            m, _lender_noi_by_period(noi_by_period, _uw_adj, inputs) or noi_by_period, phases,
        )
        n = min(len(per_dollar), len(noi_years))
        tested = set(_tested_years(m, n))
        rows = []
        for y in range(1, n + 1):
            ds = _q(par * per_dollar[y - 1])
            noi = _q(noi_years[y - 1])
            rows.append({
                "year": y, "noi": str(_whole_dollar(noi)), "debt_service": str(_whole_dollar(ds)),
                "dscr": str((noi / ds).quantize(Decimal("0.0001"))) if ds > ZERO else None,
                "tested": y in tested,
            })
        src["coverage_by_year"] = rows
        m.source = src


def _refi_test_for(module):
    """The refinance test on a scheduled loan (``source.refi_test``,
    app/engines/refi_test.py), or None: no settings, not debt, or a loan
    paid from leftover cash."""
    if not _is_debt_cm(module):
        return None
    src = getattr(module, "source", None) or {}
    if not src.get("refi_test") or _leftover_cash_terms(src) is not None:
        return None
    return _read_refi_test(src)


def _balance_after_loan_months(module, phases: list, months: int, principal: Decimal) -> Decimal:
    """What is still owed after ``months`` loan months, on the loan's own
    payment terms (custom terms, or its default monthly P&I)."""
    from app.engines.loan_schedule import PaymentTerms as _PT, build_loan_schedule as _bls

    if months <= 0 or principal <= ZERO:
        return max(ZERO, principal)
    carry = getattr(module, "carry", None) or {}
    src = getattr(module, "source", None) or {}
    schedule = _effective_carry_schedule(module) or _schedule_from_legacy_carry(carry, src)
    mm = _build_milestone_month_map(phases)
    resolved = _resolve_carry_schedule(schedule, mm, _loan_start_abs_month(module, phases))
    sched = _bls(
        principal=principal, phases=resolved, n_months=months,
        base_rate_pct=src.get("interest_rate_pct") or carry.get("io_rate_pct"),
        base_amort_years=src.get("amort_term_years"),
        terms=_payment_terms_from_carry(carry) if _has_custom_payments(carry) else _PT(),
    )
    return sched.balance_after(months - 1, principal)


def _write_refi_tests(
    capital_modules: list, noi_by_period: list[Decimal] | None, phases: list, inputs,
) -> None:
    """Persist each loan's refinance test (``source.refi_test_result``): the
    balance owed on the test date against the loan a new lender would make on
    that year's NOI. An output only: no cash and no loan size moves.

    NOI is the twelve months after the test date (the last twelve projected
    months when the projection ends first), the lender's NOI when the loan
    has underwriting settings. The added tax grows like expenses to that
    year."""
    for m in capital_modules:
        if not _is_debt_cm(m):
            continue
        src = dict(m.source or {})
        test = _refi_test_for(m)
        par = _to_decimal(src.get("amount") or 0)
        if test is None or noi_by_period is None or par <= ZERO or len(noi_by_period) < 12:
            if "refi_test_result" in src:
                src.pop("refi_test_result")
                m.source = src
            continue
        months = test.at_year * 12
        start_abs = _loan_start_abs_month(m, phases)
        _uw_adj = (src.get("underwriting_noi") or {}).get("adjustment_annual")
        noi_months = _lender_noi_by_period(noi_by_period, _uw_adj, inputs) or noi_by_period
        first = start_abs + months
        beyond = first + 12 > len(noi_months)
        if beyond:
            first = len(noi_months) - 12
        noi = sum(noi_months[first:first + 12], ZERO)
        added_tax = (test.added_tax_annual or ZERO) * _growth_factor(
            getattr(inputs, "expense_growth_rate_pct_annual", None), _growth_months(first),
        )
        cap_default = _to_decimal(src.get("refi_cap_rate_pct") or inputs.exit_cap_rate_pct or 0)
        result = _run_refi_test(
            test, balance=_balance_after_loan_months(m, phases, months, par),
            noi=_q(noi), added_tax=_q(added_tax),
            dscr_default=_to_decimal(src.get("dscr_min") or PLACEHOLDER_DSCR),
            cap_rate_default=cap_default if cap_default > ZERO else None,
        )
        result["noi_from"] = "last_projected_year" if beyond else "year_after"
        # The loan replaced in the cash flow on that date, when asked for and
        # the date falls before the sale (the sale repays the loan otherwise).
        replaced = _plan_replacement(test, result)
        _payments = (getattr(m, "carry", None) or {}).get("payments") or {}
        if (
            replaced is not None
            and start_abs + months < sum(p.months for p in phases if p.period_type != PeriodType.exit)
            and not src.get("is_bridge")
            and not (_payments.get("linked_issue") or _payments.get("linked_factor"))
        ):
            result["replaced"] = replaced
        src["refi_test_result"] = result
        m.source = src


def _conversion_payment_annual(
    module, phases: list, conv_month: int, balance: Decimal, principal: Decimal,
) -> Decimal:
    """A year of the payment the permanent lender counts on what is owed at
    conversion: its own paying-down test payment when the loan has one
    (§2.19, fees inside the rate), otherwise the highest full twelve months
    the loan really pays from that month on (the fees it counts included)."""
    src = getattr(module, "source", None) or {}
    rate_pct, amort_years = _op_phase_rate_and_amort(getattr(module, "carry", None) or {}, src)
    test = _sizing_test_payment(module, _sizing_tests_for(module), _to_decimal(rate_pct), amort_years)
    if test is not None:
        return _q(balance * test[0] * Decimal("12"))
    by_month, n_months, unit = _loan_ds_by_month(module, phases)
    windows = [
        sum((by_month.get(m, ZERO) for m in range(first, first + 12)), ZERO)
        for first in range(conv_month, n_months - 11, 12)
    ]
    if not windows:
        # The projection ends inside the first year after conversion: the
        # loan's highest full year stands in.
        windows = [y * unit for y in _loan_year_ds_per_dollar(module, phases)]
    return _q(principal * max(windows) / unit) if windows else ZERO


def _write_conversion_tests(
    capital_modules: list, noi_by_period: list[Decimal] | None, phases: list, inputs,
) -> None:
    """Persist each converting loan's test (``source.conversion_result``):
    what is owed in the month it converts against the loan its permanent
    lender allows on the NOI of the twelve months after (the last twelve
    projected months when the projection ends first; the lender's NOI when
    the loan has underwriting settings). An output, except that with
    ``pay_down`` set, and the month before the sale, the shortfall is
    recorded as ``paid_down`` and the cash flow pays it that month."""
    mm = _build_milestone_month_map(phases)
    hold_months = sum(p.months for p in phases if p.period_type != PeriodType.exit)
    for m in capital_modules:
        if not _is_debt_cm(m):
            continue
        src = dict(m.source or {})
        conv = _conversion_for(m)
        par = _to_decimal(src.get("amount") or 0)
        month = _conversion_month(m, phases, mm)
        if conv is None or month is None or noi_by_period is None or par <= ZERO or len(noi_by_period) < 12:
            if "conversion_result" in src:
                src.pop("conversion_result")
                m.source = src
            continue
        start_abs = _loan_start_abs_month(m, phases)
        _uw_adj = (src.get("underwriting_noi") or {}).get("adjustment_annual")
        noi_months = _lender_noi_by_period(noi_by_period, _uw_adj, inputs) or noi_by_period
        first = start_abs + month
        beyond = first + 12 > len(noi_months)
        if beyond:
            first = len(noi_months) - 12
        balance = _balance_after_loan_months(m, phases, month, par)
        cap_default = _to_decimal(src.get("refi_cap_rate_pct") or inputs.exit_cap_rate_pct or 0)
        result = _run_conversion_test(
            conv, loan_month=month, balance=balance,
            noi=_q(sum(noi_months[first:first + 12], ZERO)),
            payment_annual=_conversion_payment_annual(m, phases, month, balance, par),
            dscr_default=_to_decimal(src.get("dscr_min") or PLACEHOLDER_DSCR),
            cap_rate_default=cap_default if cap_default > ZERO else None,
        )
        result["noi_from"] = "last_projected_year" if beyond else "year_after"
        paid = _plan_pay_down(conv, result)
        _payments = (getattr(m, "carry", None) or {}).get("payments") or {}
        if (
            paid is not None
            and start_abs + month < hold_months
            and not (_payments.get("linked_issue") or _payments.get("linked_factor"))
        ):
            result["paid_down"] = paid
        src["conversion_result"] = result
        m.source = src


def _stack_tests_for(module):
    """The whole-stack checks a scheduled loan's lender sets
    (``source.stack_tests``, app/engines/stack_tests.py), or None: no
    settings, not debt, a bridge, or a loan paid from leftover cash."""
    if not _is_debt_cm(module):
        return None
    src = getattr(module, "source", None) or {}
    if (not src.get("stack_tests") or src.get("is_bridge")
            or _leftover_cash_terms(src) is not None):
        return None
    return _read_stack_tests(src)


def _stack_annual_payment(module, phases: list, principal: Decimal) -> Decimal:
    """The yearly payment a scheduled loan is counted at in a combined
    coverage check: the lender's paying-down test payment when the loan has
    one (§2.19, fees inside the rate), otherwise the highest full loan year
    of what it really pays (counted fees included)."""
    if principal <= ZERO:
        return ZERO
    src = getattr(module, "source", None) or {}
    rate_pct, amort_years = _op_phase_rate_and_amort(getattr(module, "carry", None) or {}, src)
    test = _sizing_test_payment(module, _sizing_tests_for(module), _to_decimal(rate_pct), amort_years)
    if test is not None:
        return _q(principal * test[0] * Decimal("12"))
    years = _loan_year_ds_per_dollar(module, phases)
    return _q(principal * max(years)) if years else ZERO


def _write_stack_tests(
    capital_modules: list, noi_by_period: list[Decimal] | None, phases: list, inputs,
    use_lines: list, value_noi_by_period: list[Decimal] | None = None,
) -> None:
    """Persist the whole-stack checks on each loan that sets them
    (``source.stack_test_result``). An output only: no cash and no loan size
    moves.

    NOI is the first twelve stabilized months of the debt-free projection
    (the last twelve projected months when there are fewer), the lender's
    NOI when the tested loan has underwriting settings. The value is the
    tested loan's own (a typed appraisal or a cap at cost, §2.19), else that
    NOI at the loan's or the deal's cap rate. ``value_noi_by_period``, when
    given, is the NOI the value is taken from, when the coverage NOI counts
    the reserves' earnings (FOLLOWUPS 405b)."""
    debts = [
        m for m in capital_modules
        if _is_debt_cm(m) and not (getattr(m, "source", None) or {}).get("is_bridge")
    ]
    first_stab = 0
    for ph in phases:
        if ph.period_type == PeriodType.stabilized:
            break
        first_stab += ph.months
    for m in capital_modules:
        if not _is_debt_cm(m):
            continue
        src = dict(m.source or {})
        tests = _stack_tests_for(m)
        if tests is None or noi_by_period is None or len(noi_by_period) < 12:
            if "stack_test_result" in src:
                src.pop("stack_test_result")
                m.source = src
            continue
        _uw_adj = (src.get("underwriting_noi") or {}).get("adjustment_annual")
        noi_months = _lender_noi_by_period(noi_by_period, _uw_adj, inputs) or noi_by_period
        first = min(first_stab, len(noi_months) - 12)
        noi = _q(sum(noi_months[first:first + 12], ZERO))
        # The value is taken from NOI alone (FOLLOWUPS 405b).
        value_months = (_lender_noi_by_period(value_noi_by_period, _uw_adj, inputs)
                        or value_noi_by_period or noi_months)
        noi_for_value = _q(sum(value_months[first:first + 12], ZERO))

        group = (_financing_group(src) or "").casefold()
        loans = []
        for d in sorted(debts, key=lambda x: (x is not m, getattr(x, "stack_position", 0) or 0)):
            d_src = getattr(d, "source", None) or {}
            par = _to_decimal(d_src.get("amount") or 0)
            if d is m:
                role = _STACK_TESTED
            elif _leftover_cash_terms(d_src) is not None:
                role = _STACK_LEFTOVER
            elif group and (_financing_group(d_src) or "").casefold() == group:
                role = _STACK_GROUP
            else:
                role = _STACK_SCHEDULED
            loans.append(_StackLoan(
                label=str(getattr(d, "label", "") or "Loan"), amount=par, role=role,
                annual_payment=(ZERO if role == _STACK_LEFTOVER
                                else _stack_annual_payment(d, phases, par)),
                rate_pct=_to_decimal(d_src.get("interest_rate_pct")) or None,
                tax_status=_tax_status(d_src),
            ))

        cap_rate = _percent(_to_decimal(src.get("refi_cap_rate_pct") or inputs.exit_cap_rate_pct or 0))
        all_costs = sum(
            (_to_decimal(ul.amount) for ul in use_lines
             if str(getattr(ul.phase, "value", ul.phase)) != "exit"), ZERO,
        )
        lender_value = _sizing_value(_sizing_tests_for(m), noi_for_value, cap_rate, use_lines, all_costs)
        if lender_value is not None:
            value, basis = lender_value
        else:
            value = _q(noi_for_value / cap_rate) if noi_for_value > ZERO and cap_rate > ZERO else None
            basis = "cap_rate"
        src["stack_test_result"] = _run_stack_tests(
            tests, loans=loans, noi=noi, value=value, value_basis=basis,
        )
        if noi != noi_for_value:
            # The coverage NOI counts the reserves' earnings: by this much.
            src["stack_test_result"]["reserve_earnings"] = str(_whole_dollar(noi - noi_for_value))
        m.source = src


def _project_noi_by_period(
    *, deal_uuid, project_id, phases: list, inputs, streams: list, expense_lines: list,
    income_mode: str, affordable: Any = None,
) -> list[Decimal]:
    """NOI for every period of the projection, from a debt-free pass of
    ``_compute_period`` (NOI does not depend on debt)."""
    first_stab = 0
    acc = 0
    for p in phases:
        if p.period_type == PeriodType.stabilized:
            first_stab = acc
            break
        acc += p.months
    out: list[Decimal] = []
    period = 0
    stab_noi: Decimal | None = None
    for phase in phases:
        for month_index in range(phase.months):
            res = _compute_period(
                deal_model_id=deal_uuid, project_id=project_id, period=period, phase=phase,
                month_index=month_index, inputs=inputs, streams=streams,
                expense_lines=expense_lines, use_lines=[], stabilized_noi_monthly=stab_noi,
                income_mode=income_mode, first_stab_period=first_stab,
                affordable=affordable,
            )
            if phase.period_type == PeriodType.stabilized and stab_noi is None:
                stab_noi = res["noi"]
            out.append(_to_decimal(res["noi"]))
            period += 1
    return out


_OR_SIZING_RULES = ("months", "max_annual_ds", "tax_exempt_lesser_of", "fixed")
#: Federal DSRF limit (tax-exempt bonds): the least of 10% of the issue, the
#: largest year's debt service, and 125% of the average year's debt service.
_TE_DSRF_PCT_OF_LOAN = Decimal("0.10")
_TE_DSRF_AVG_MULT = Decimal("1.25")


def _avg_annual_ds_per_dollar(module, milestone_month_map: dict[str, int], phases: list) -> Decimal:
    """Average year's debt service per $1 over the loan's paying life.

    Lays the loan out on its own payment terms (default monthly P&I when it
    has none) across its interest-only phases plus the amortization term, and
    divides total debt service by the years it is paid over. Pre-funded
    (IR / CI) months are not paying years and are left out.
    """
    from app.engines.loan_schedule import (
        PaymentTerms as _PT,
        build_loan_schedule as _bls,
    )
    carry = getattr(module, "carry", None) or {}
    src = getattr(module, "source", None) or {}
    schedule = _effective_carry_schedule(module) or _schedule_from_legacy_carry(carry, src)
    start_abs = _loan_start_abs_month(module, phases)
    resolved = _resolve_carry_schedule(schedule, milestone_month_map, start_abs)
    amort = int(next(
        (p.get("amort_term_years") for p in reversed(resolved) if p.get("carry_type") == "pi"
         and p.get("amort_term_years")), None) or src.get("amort_term_years") or 30)
    pi_start = next((p["start_loan_month"] for p in resolved if p.get("carry_type") == "pi"), None)
    n_months = (pi_start or 0) + amort * 12 if pi_start is not None else amort * 12
    unit = Decimal("1000000")
    terms = _payment_terms_from_carry(carry) if _has_custom_payments(carry) else _PT()
    sched = _bls(
        principal=unit, phases=resolved, n_months=n_months,
        base_rate_pct=src.get("interest_rate_pct") or carry.get("io_rate_pct"),
        base_amort_years=amort, terms=terms, apply_rounding=False,
    )
    paying = [
        r for r, ph_m in zip(sched.rows, range(n_months))
        if str(_carry_for_loan_month(resolved, ph_m).get("carry_type")) in ("io_only", "pi")
    ]
    if not paying:
        return ZERO
    total = sum((r.debt_service for r in sched.rows), ZERO)
    return total / unit / (Decimal(len(paying)) / Decimal("12"))


# Reserve rules that size a debt service reserve fund over every scheduled
# loan of the deal (a bond reserve covers the whole issue).
_OR_ALL_LOANS_RULES = frozenset({"max_annual_ds", "tax_exempt_lesser_of"})


def _reserve_ds_factor(m, *, current: bool = False) -> Decimal:
    """Monthly-equivalent operating debt service of ``m`` per $1, the
    reserve basis (custom payment terms: the largest year / 12, or with
    ``current`` today's payment, as the months-of-payment reserve uses).
    Unrounded: the sizer solves on it, the write-back books
    ``_reserve_ds_monthly``, so the two agree (Sources = Uses)."""
    src = m.source or {}
    carry = m.carry or {}
    ct = _carry_type_for_phase(carry, is_construction=False)
    rate, ay = _op_phase_rate_and_amort(carry, src)
    cf = _current_payment_factor(m) if current else _custom_ds_factor(m)
    if ct in ("interest_reserve", "capitalized_interest"):
        return ZERO  # no periodic DS; reserve sized on zero DS for this module
    if cf is not None:
        return cf
    if not rate:
        return ZERO
    monthly_rate = Decimal(str(rate)) / HUNDRED / Decimal("12")
    if ct == "io_only":
        return monthly_rate
    if ct == "pi":
        if monthly_rate == ZERO:
            return ONE / Decimal(ay * 12)
        factor = (ONE + monthly_rate) ** (ay * 12)
        return monthly_rate * factor / (factor - ONE)
    return ZERO


def _reserve_ds_monthly(m, principal: Decimal, *, current: bool = False) -> Decimal:
    """Monthly-equivalent operating debt service of ``m`` at ``principal``
    (``_reserve_ds_factor``)."""
    return _q(principal * _reserve_ds_factor(m, current=current))


def _or_fee_per_dollar(m) -> Decimal:
    """A loan's yearly fees, a month's worth per $1 of its balance, as the
    months-of-payment reserve counts them: every fee it pays now (counted in
    coverage or not), on the loan's own amount; a flat dollar floor or cap
    has no per-dollar meaning and is left out."""
    fees = _loan_fees(m)
    return _fee_rate_per_dollar(_fees_percent_only(fees), counted_only=False) if fees else ZERO


def _or_months_monthly(m, principal: Decimal) -> Decimal:
    """What a loan is paid each month today, the basis of the "months of
    payment" operating reserve (FOLLOWUPS 324 ruling 5, Steph 12-22: it
    covers everything paid to lenders each month): its current scheduled
    payment (interest only while it is) plus its yearly fees. Zero for a
    loan paid from leftover cash, which has no scheduled payment."""
    if _leftover_cash_terms(getattr(m, "source", None) or {}) is not None or principal <= ZERO:
        return ZERO
    return _reserve_ds_monthly(m, principal, current=True) + _q(principal * _or_fee_per_dollar(m))


def _fixed_debts_beside(capital_modules: list, auto_modules: list) -> list:
    """Fixed-amount scheduled loans in a deal that also has engine-sized
    loans: not auto-sized, not a bridge, not retired by another source, not
    paid from leftover cash, with a principal."""
    auto_ids = {id(m) for m in auto_modules}
    out = []
    for m in capital_modules:
        src = m.source or {}
        if (id(m) in auto_ids or not _is_debt_cm(m) or src.get("auto_size")
                or src.get("is_bridge") or _leftover_cash_terms(src) is not None
                or _to_decimal(src.get("amount")) <= ZERO):
            continue
        if _resolve_vehicle(m, capital_modules)[0] == "source":
            continue
        out.append(m)
    return out


def _or_coef_per_dollar(rule: str, pmt_factor: Decimal, avg_annual_per_dollar: Decimal) -> Decimal:
    """Operating Reserve per $1 of principal for a debt-service sizing rule.

    ``pmt_factor`` is the sizer's monthly-equivalent DS per $ (for custom
    payment terms, the largest year ÷ 12), so ``pmt_factor × 12`` is the
    largest year's debt service per $.
    """
    max_annual = pmt_factor * Decimal("12")
    if rule == "max_annual_ds":
        return max_annual
    if rule == "tax_exempt_lesser_of":
        cands = [_TE_DSRF_PCT_OF_LOAN, max_annual]
        if avg_annual_per_dollar > ZERO:
            cands.append(_TE_DSRF_AVG_MULT * avg_annual_per_dollar)
        return min(cands)
    return ZERO  # "fixed": not principal-dependent


def _held_below_gap_fill(module, gap_fill_before_caps: dict) -> bool:
    """True when an engine-sized loan ended below its own gap-fill amount —
    a coverage or loan-to-value test held it back (par rounding aside)."""
    gf = gap_fill_before_caps.get(id(module))
    if gf is None:
        return False
    src = getattr(module, "source", None) or {}
    step = max(_to_decimal(src.get("par_round_to") or 0), ONE)
    return _to_decimal(src.get("amount") or 0) + step < gf


def _issue_reserve_terms(
    rule: str, pmt_factor: Decimal, own_avg_per_dollar: Decimal,
    fixed_terms: dict, held_back: list, cc_data: dict,
    milestone_month_map: dict, phases: list,
    effective_uses: Decimal, base_divisor: Decimal,
) -> tuple[Decimal, Decimal] | None:
    """A gap-fill loan's share of a bond-style reserve over the whole issue
    (FOLLOWUPS 250 leftover 5): ``(coefficient per $ of this loan, dollars
    already fixed)`` for the solve ``P·(base_divisor − coef) = uses + fixed``.

    The write-back books the least of the issue's totals
    (``_or_amount_for_rule``): 10% of every loan, their largest year's debt
    service, 125% of their average year's. Each term is linear in this
    loan's principal (``a + b·P``), so the solve that funds the least of
    them is the least of the per-term solves. ``fixed_terms`` = the terms'
    dollars for the fixed-amount loans beside. ``held_back`` = engine-sized
    loans sized ahead of this one and held below their own gap-fill amount
    by a cap: their part of the reserve and their own %-of-principal
    finance costs (and issue discount) — which they could not fund — are
    funded here, the next gap-fill loan. None = nothing solvable (the caller
    keeps the per-loan rule)."""
    ahead = dict(fixed_terms)
    carried = ZERO
    for m in held_back:
        amt = _to_decimal((getattr(m, "source", None) or {}).get("amount") or 0)
        if amt <= ZERO:
            continue
        carried += _q(amt * _to_decimal((cc_data.get(id(m)) or {}).get("pct")))
        ahead["ten"] += amt * _TE_DSRF_PCT_OF_LOAN
        ahead["max"] += _reserve_ds_monthly(m, amt) * Decimal("12")
        if rule == "tax_exempt_lesser_of":
            ahead["avg"] += amt * _avg_annual_ds_per_dollar(m, milestone_month_map, phases) * _TE_DSRF_AVG_MULT
    own = {
        "ten": _TE_DSRF_PCT_OF_LOAN,
        "max": pmt_factor * Decimal("12"),
        "avg": own_avg_per_dollar * _TE_DSRF_AVG_MULT,
    }
    if rule == "max_annual_ds":
        keys = ["max"]
    else:
        keys = ["ten", "max"] + (["avg"] if own["avg"] > ZERO or ahead["avg"] > ZERO else [])
    best: tuple[Decimal, str] | None = None
    for k in keys:
        d = base_divisor - own[k]
        if d <= ZERO:
            continue
        p = (effective_uses + carried + ahead[k]) / d
        if best is None or p < best[0]:
            best = (p, k)
    if best is None:
        return None
    return own[best[1]], carried + ahead[best[1]]


def _or_amount_for_rule(
    rule: str, modules: list, ds_monthly: Decimal, fixed_amount: Decimal,
    milestone_month_map: dict[str, int], phases: list,
) -> tuple[Decimal, str]:
    """Operating Reserve amount + Use-line note for a non-"months" rule.

    Mirrors ``_or_coef_per_dollar`` on the final principals so the booked
    reserve equals what the gap-fill funded (Sources = Uses).
    """
    if rule == "fixed":
        return _q(fixed_amount), f"Fixed amount: ${fixed_amount:,.0f}"
    max_annual = _q(ds_monthly * Decimal("12"))
    if rule == "max_annual_ds":
        return max_annual, (
            f"Debt service reserve: largest year's debt service ${max_annual:,.0f}"
        )
    principal_total = ZERO
    avg_total = ZERO
    for m in modules:
        amt = _to_decimal((m.source or {}).get("amount") or 0)
        if amt <= ZERO:
            continue
        principal_total += amt
        avg_total += amt * _avg_annual_ds_per_dollar(m, milestone_month_map, phases)
    cands = {
        "10% of the loan": _q(principal_total * _TE_DSRF_PCT_OF_LOAN),
        "largest year's debt service": max_annual,
    }
    if avg_total > ZERO:
        cands["125% of the average year's debt service"] = _q(avg_total * _TE_DSRF_AVG_MULT)
    which = min(cands, key=lambda k: cands[k])
    return cands[which], (
        "Debt service reserve (tax-exempt limit, least of three): "
        + "; ".join(f"{k} ${v:,.0f}" for k, v in cands.items())
        + f" -> {which}"
    )


async def _write_oid_use_line(
    session: AsyncSession,
    use_lines: list,
    project_id,
    module,
    par: Decimal,
    oid_rate: Decimal,
    phase: str,
    from_milestone_id,
) -> None:
    """Create / update the "{label} — Original Issue Discount" Use line
    (a premium: "{label} — Original Issue Premium", negative amount)."""
    if oid_rate == ZERO or par <= ZERO or not project_id:
        return
    module_id = getattr(module, "id", None)
    amount = _q(par * oid_rate)
    price = (HUNDRED - oid_rate * HUNDRED).normalize()
    notes = (
        f"Auto-computed: issue price {price} per 100 of face value — "
        "change the Source's issue price to change it."
    )
    if oid_rate < ZERO:
        notes += (
            " Sold above face value: the premium investors pay is extra cash,"
            " so this row is negative and reduces what must be raised."
        )
    existing = next((ul for ul in use_lines if _is_oid_row(ul, module_id)), None)
    if existing is not None:
        existing.label = _oid_label(module, oid_rate)
        existing.amount = amount
        existing.phase = phase
        existing.active_from_milestone_id = from_milestone_id
        existing.cost_category = "soft"
        existing.dev_fee_basis_bucket = "total_finance_costs"
        existing.notes = notes
        session.add(existing)
        return
    row = UseLine(
        project_id=project_id,
        source_capital_module_id=module_id,
        label=_oid_label(module, oid_rate),
        phase=phase,
        active_from_milestone_id=from_milestone_id,
        amount=amount,
        timing_type="first_day",
        cost_category="soft",
        is_auto_finance_cost=False,
        dev_fee_basis_bucket="total_finance_costs",
        notes=notes,
    )
    session.add(row)
    use_lines.append(row)


async def _auto_size_debt_modules(
    capital_modules: list,
    inputs: "OperationalInputs",
    streams: list,
    expense_lines: list,
    use_lines: list,
    phases: list,
    session: "AsyncSession",
    prev_noi_stabilized: Decimal | None = None,
    income_mode: str = "revenue_opex",
    noi_by_period: list[Decimal] | None = None,
    coverage_earnings_annual: Decimal = ZERO,
) -> None:
    """Pre-size CapitalModules that have source.auto_size=True.

    ``coverage_earnings_annual`` = a year of the reserve earnings the
    coverage counts (FOLLOWUPS 405b): added to the NOI of every coverage
    test here, not to the NOI a value is taken from.

    Writes source["amount"] in-memory and flushes to DB so that
    _sum_debt_service sees real numbers on the next call.

    Principal is sized to cover the base amount (DSCR-capped or gap-fill),
    PLUS the operating reserve, PLUS construction IO — solved algebraically so
    the cash balance at operations start equals the full reserve target.
    """
    _diag(f"=== _auto_size_debt_modules CALLED n_cap_mod={len(capital_modules)} n_ul={len(use_lines)}")
    for _dbg_cm in capital_modules:
        _diag(f"  [pre-filter] cm={_dbg_cm.id} vt={getattr(_dbg_cm,'vehicle_type',None)} source={_dbg_cm.source}")
    # Non-debt auto-sized sources (equity, grants) must NOT enter this loop.
    # Grants are pre-resolved by resolve_grant_caps; equity gets a separate pass below.
    auto_modules = [m for m in capital_modules if (m.source or {}).get("auto_size") and _is_debt_cm(m)]
    if not auto_modules:
        _diag("EARLY RETURN: no auto_modules")
        return

    # Milestone map for schedule resolution (months / milestone / remainder).
    # Needed by schedule-aware helpers when modules carry their own carry.schedule.
    _milestone_month_map = _build_milestone_month_map(phases)

    _diag(f"=== _auto_size_debt_modules CONTINUE n_auto={len(auto_modules)}")
    for _dm in capital_modules:
        _diag(f"  [in] cm={_dm.id} vt={getattr(_dm,'vehicle_type',None)} auto_size={(_dm.source or {}).get('auto_size')} amt_src={(_dm.source or {}).get('amount')}")
    for _dul in use_lines:
        _diag(f"  [in] ul label={getattr(_dul,'label','')!r} phase={getattr(_dul,'phase',None)} amt={getattr(_dul,'amount',None)} pid={getattr(_dul,'project_id',None)}")

    debt_sizing_mode = inputs.debt_sizing_mode or "gap_fill"
    reserve_months = int(inputs.operation_reserve_months or 6)
    # Operating Reserve basis: spec §3.3 parametrize sizing on {ds | opex |
    # opex_plus_ds}. Default "ds" matches the current behavior. Slice 5 adds
    # the DB column + UI; for now the attribute is read defensively so an
    # un-migrated scenario falls back to the default cleanly.
    operating_reserve_basis = (
        getattr(inputs, "operation_reserve_basis", None) or "ds"
    )
    # Operating Reserve sizing rule (FOLLOWUPS 250 B). "months" is today's
    # behaviour; the others size a debt service reserve fund the bond way.
    or_sizing = str(getattr(inputs, "operation_reserve_sizing", None) or "months")
    if or_sizing not in _OR_SIZING_RULES:
        or_sizing = "months"
    or_fixed_amount = _to_decimal(getattr(inputs, "operation_reserve_fixed_amount", None) or 0)

    # ── Per-loan active-window phase months ─────────────────────────────────
    # Each loan's IR/CI interest accrues only during the phases within its
    # [active_phase_start, active_phase_end) window — not every construction-
    # type phase in the deal.  This rank mapping converts active_phase_start /
    # active_phase_end strings into ordinal ranks so we can window-filter the
    # phase list per loan.
    #
    # Rank semantics: a loan with [start_rank, end_rank) includes all phases
    # whose rank is >= start_rank AND < end_rank.  End-exclusive because the
    # loan is taken out at the START of the end phase (e.g. active_to="lease_up"
    # means the perm takes over at lease_up start; the construction loan is not
    # active during lease_up itself).
    # _PERIOD_TYPE_RANK and _loan_pre_op_months extracted to cashflow_compile.py.

    # Legacy global sum — kept for the legacy path (non-Phase-B deals) where
    # there's a single construction+perm pair and no per-loan active windows.
    constr_months_total = sum(
        p.months for p in phases if p.period_type in _CONSTRUCTION_PERIOD_TYPES
    )
    # Narrower count for Construction DS Reserve — excludes acquisition/hold since
    # those phases don't incur building-related debt service; pure acquisition deals
    # always have a 1-month acquisition phase which would otherwise trigger the reserve.
    _actual_build_months = sum(
        p.months for p in phases
        if p.period_type in _CONSTRUCTION_PERIOD_TYPES
        and p.period_type not in {PeriodType.acquisition, PeriodType.hold}
    )

    # Count lease-up months — the perm debt must also cover these shortfalls so that
    # the cash balance at the first Stabilized period equals the Operating Reserve.
    # Income during lease-up is modelled as a linear ramp: 0 → full NOI, so the
    # average is 50 % of stabilized NOI.  This is used to reduce the gross shortfall.
    lease_up_months = sum(
        p.months for p in phases if p.period_type == PeriodType.lease_up
    )

    # Sum all non-exit use_lines as total project cost proxy.
    # Balance-only labels (reserves + capitalized interest) are excluded from
    # the input total via the module-level _BALANCE_ONLY_LABELS — they're
    # handled directly in sizing and would double-count otherwise.
    total_uses = ZERO
    for ul in use_lines:
        phase_str = str(getattr(ul.phase, "value", ul.phase))
        if phase_str == "exit":
            continue
        if getattr(ul, "label", "") in _BALANCE_ONLY_LABELS:
            continue
        total_uses += _to_decimal(ul.amount)

    # If no use lines are defined yet, skip auto-sizing entirely so we don't zero
    # out a previously computed principal when the user hasn't filled in the Sources
    # & Uses tab yet.
    if total_uses <= ZERO:
        return

    # Gap-fill loans already sized earlier in this pass (FOLLOWUPS 315): a
    # second "size it for me" loan fills only what the first one left, so two
    # of them never each fill the whole gap.
    _earlier_gap_fillers: set[int] = set()

    # Sum fixed (non-auto) sources
    def _fixed_sources(exclude_module: object) -> Decimal:
        total = ZERO
        for cm in capital_modules:
            if cm is exclude_module:
                continue
            src = cm.source or {}
            if src.get("auto_size") and id(cm) not in _earlier_gap_fillers:
                continue
            amt = src.get("amount")
            if amt:
                total += Decimal(str(amt))
        return total

    if income_mode == "noi":
        # NOI mode: use the user-entered stabilized NOI + any gap adjustment phantom.
        _noi_input = _to_decimal(inputs.noi_stabilized_input) if inputs.noi_stabilized_input else ZERO
        _noi_adj = ZERO
        for _el_noi in expense_lines:
            if getattr(_el_noi, "label", "") == "Gap Adjustment — NOI":
                _noi_adj = _to_decimal(getattr(_el_noi, "annual_amount", 0) or 0)
                break
        noi_annual = _noi_input + _noi_adj
    elif prev_noi_stabilized is not None and prev_noi_stabilized > ZERO:
        # Use the previously computed NOI — more accurate than the estimator because
        # it includes escalation carry-in and capex reserve deductions.
        noi_annual = prev_noi_stabilized
    else:
        noi_monthly = _estimate_stabilized_noi_monthly(streams, expense_lines, inputs)
        noi_annual = noi_monthly * Decimal("12")
    # Only the previous compute's NOI has the replacement reserve (and any
    # legacy scalar expenses) taken out; the estimate is line items only.
    _noi_is_full = (
        income_mode != "noi" and prev_noi_stabilized is not None and prev_noi_stabilized > ZERO
    )

    # Pre-compute opex_monthly — independent of principal, needed for reserve sizing
    opex_monthly_pre = ZERO
    for line in expense_lines:
        active = {str(phase) for phase in (line.active_in_phases or [])}
        if "stabilized" in active or "operation_stabilized" in active:
            opex_monthly_pre += _q(_to_decimal(line.annual_amount) / Decimal("12"))

    # Operating Deficit Reserve — spec §3.2. Curve-driven, balance-independent,
    # gated on the presence of a lease-up phase. Computed up front so it can
    # enter ``total_uses`` for the principal solve; written back as a UseLine
    # after sizing completes. ``"Operating Deficit Reserve"`` lives in
    # ``_BALANCE_ONLY_LABELS`` so the prior amount on the row does not
    # double-count when the deal recomputes.
    _odr_amount = _odr_pool(streams, expense_lines, inputs, lease_up_months)
    if _odr_amount > ZERO:
        total_uses += _odr_amount

    # CFSR from the prior pass: include in total_uses so the bond covers it.
    # The accumulation write-back (amount += shortfall) ensures convergence:
    # compute 1 writes CFSR=S, compute 2 grows bond by S, new shortfall ≈ marginal
    # DS on S (<<S), CFSR converges within 2-3 passes. S&U balances.
    for _ul_cfsr in use_lines:
        if getattr(_ul_cfsr, "label", "") == "Cash Flow Support Reserve":
            _cfsr_prior = _to_decimal(getattr(_ul_cfsr, "amount", 0) or 0)
            if _cfsr_prior > ZERO:
                total_uses += _cfsr_prior
            break

    # Phase B: new multi-debt path when debt_types is explicitly set on inputs.
    # Bridge loans (pre_development_loan, acquisition_loan, construction_loan, bridge)
    # are sized to their phase costs and marked is_bridge=True so they're excluded from
    # the Sources display total.  Permanent debt still gap-fills to TPC.
    # Legacy 3-path is preserved when debt_types is None (backward compat).
    # Pairs of (retired_module, retiring_module) resolved via exit_terms.vehicle.
    # Populated by the generic pairing pass below; consumed by the refi
    # writeback at the end of this sizing block.
    _retirement_pairs: list[tuple[object, object]] = []
    _bridge_io: dict = {}            # {funder_type: interest_amount} for new-path use lines
    _bridge_io_carry_type: dict = {} # {funder_type: "interest_reserve"|"capitalized_interest"}
    _bridge_io_module: dict = {}     # {funder_type: capital_module.id} for reserve → source attribution
    _cc_data:  dict = {}             # {id(module): {"flat": Decimal, "pct": Decimal, "module": m}}

    debt_types_list: list = getattr(inputs, "debt_types", None) or []
    _diag(f"debt_types_list={debt_types_list} debt_sizing_mode={debt_sizing_mode}")

    if debt_types_list:
        # ── New multi-debt path ─────────────────────────────────────────────
        _PRE_DEV_USE_PHASES  = {"pre_construction"}
        _ACQ_USE_PHASES      = {"acquisition", "other"}
        _CONSTR_USE_PHASES   = {"construction", "renovation", "conversion"}

        # Pre-compute the full set of Total Finance Costs Use line labels for ALL
        # CapitalModules.  Excluded from _phase_cost_sum so finance costs do not
        # inflate bridge loan sizing (they're folded into the perm gap-fill divisor
        # for auto-sized modules; added directly for fixed-amount modules).
        _cc_labels: set[str] = set()
        for _pre_cm in capital_modules:
            _pre_cm_lbl = (
                getattr(_pre_cm, "label", "")
                or _loan_subtype_from_module(_pre_cm).replace("_", " ").title()
            )
            _cc_labels.add(f"{_pre_cm_lbl} — Total Finance Costs")
            _cc_labels.add(f"{_pre_cm_lbl}{OID_LABEL_SUFFIX}")
            _cc_labels.add(f"{_pre_cm_lbl}{OIP_LABEL_SUFFIX}")

        def _phase_cost_sum(phase_set: set) -> Decimal:
            return sum(
                (_to_decimal(ul.amount)
                 for ul in use_lines
                 if str(getattr(ul.phase, "value", ul.phase) or "") in phase_set
                 and getattr(ul, "label", "") not in _BALANCE_ONLY_LABELS
                 and getattr(ul, "label", "") not in _cc_labels),
                ZERO,
            )

        pre_dev_costs  = _phase_cost_sum(_PRE_DEV_USE_PHASES)
        acq_costs      = _phase_cost_sum(_ACQ_USE_PHASES)
        constr_costs   = _phase_cost_sum(_CONSTR_USE_PHASES)

        _pre_dev_months = sum(p.months for p in phases if p.period_type == PeriodType.pre_construction)
        _acq_months     = sum(p.months for p in phases if p.period_type == PeriodType.acquisition)

        for _m in list(auto_modules):
            _ft = _loan_subtype_from_module(_m)
            if _ft not in {"pre_development_loan", "acquisition_loan", "construction_loan", "bridge"}:
                continue
            _src    = dict(_m.source or {})
            _carry  = _m.carry or {}
            _rate   = _src.get("interest_rate_pct") or _carry.get("io_rate_pct")
            _cr     = _constr_phase_rate_pct(_carry, _src) or _rate

            if _ft == "pre_development_loan":
                _ltc = Decimal(str(_src.get("ltv_pct") or 100))
                _funded = _q(pre_dev_costs * _ltc / HUNDRED)
                _r = Decimal(str(_rate or 0))
                _pre_ct = _carry_type_for_phase(_carry, is_construction=True)
                _draw_type = _src.get("draw_type")
                _n = _loan_pre_op_months(_m, capital_modules, phases)
                _pre_schedule = _carry.get("schedule")
                if _pre_schedule and _n > 0 and _funded > ZERO:
                    _interest_carry = _compute_preop_carry_cost(
                        _pre_schedule, _funded, _n, _r, _milestone_month_map,
                        _loan_start_abs_month(_m, phases), draw_type=_draw_type,
                    )
                    _io_f = (_interest_carry / _funded) if _funded > ZERO else ZERO
                elif _pre_ct == "interest_reserve" and _r > ZERO and _n > 0:
                    _interest_carry = period_interest_months(_funded, _n, _r, draw_schedule=_draw_schedule_for(_pre_ct, _draw_type))
                    # Add lease-up IR shortfall if this loan extends past construction.
                    _lu_phase = next((p for p in phases if p.period_type == PeriodType.lease_up), None)
                    if _resolve_active_end_rank(_m, capital_modules) > 4 and _lu_phase:
                        _interest_carry += _ir_lease_up_pool(
                            _funded, _r, _lu_phase.months, _lu_phase, streams, expense_lines, inputs
                        )
                    _io_f = (_interest_carry / _funded) if _funded > ZERO else ZERO
                elif _pre_ct == "capitalized_interest" and _r > ZERO and _n > 0:
                    # Compound CI: _io_f = factor-1 makes _div = 2-factor → principal = funded/(2-factor)
                    _io_f = (ONE + _r / Decimal("1200")) ** _n - ONE
                else:
                    _io_f = ZERO
                _div = ONE - _io_f
                _principal = _q(_funded / _div) if (_div > ZERO and _funded > ZERO) else _funded
                if _principal > ZERO and _r > ZERO and _n > 0 and _io_f > ZERO:
                    _bridge_io["pre_development_loan"] = _q(_principal - _funded)
                    _bridge_io_carry_type["pre_development_loan"] = _pre_ct
                    _bridge_io_module["pre_development_loan"] = _m.id

            elif _ft == "acquisition_loan":
                _ltv = Decimal(str(_src.get("ltv_pct") or 70))
                _principal = _q(acq_costs * _ltv / HUNDRED)
                _r = Decimal(str(_rate or 0))
                _acq_ct = _carry_type_for_phase(_carry, is_construction=True)
                _draw_type = _src.get("draw_type")
                _n = _loan_pre_op_months(_m, capital_modules, phases)
                _acq_schedule = _carry.get("schedule")
                if _acq_schedule and _n > 0 and _principal > ZERO:
                    _acq_interest = _compute_preop_carry_cost(
                        _acq_schedule, _principal, _n, _r, _milestone_month_map,
                        _loan_start_abs_month(_m, phases), draw_type=_draw_type,
                    )
                elif _principal > ZERO and _r > ZERO and _n > 0:
                    if _acq_ct == "interest_reserve":
                        _acq_interest = period_interest_months(_principal, _n, _r, draw_schedule=_draw_schedule_for(_acq_ct, _draw_type))
                        _lu_phase = next((p for p in phases if p.period_type == PeriodType.lease_up), None)
                        if _resolve_active_end_rank(_m, capital_modules) > 4 and _lu_phase:
                            _acq_interest += _ir_lease_up_pool(
                                _principal, _r, _lu_phase.months, _lu_phase, streams, expense_lines, inputs
                            )
                    elif _acq_ct == "capitalized_interest":
                        _acq_interest = compound_accrual(_principal, _r / Decimal("1200"), _n)
                    else:
                        _acq_interest = ZERO
                else:
                    _acq_interest = ZERO
                if _acq_interest > ZERO:
                    _bridge_io["acquisition_loan"] = _acq_interest
                    _bridge_io_carry_type["acquisition_loan"] = _acq_ct
                    _bridge_io_module["acquisition_loan"] = _m.id

            elif _ft == "construction_loan":
                _ltc = Decimal(str(_src.get("ltv_pct") or 75))
                _funded = _q(constr_costs * _ltc / HUNDRED)
                _r = Decimal(str(_cr or 0))
                _cl_ct = _carry_type_for_phase(_carry, is_construction=True)
                _draw_type = _src.get("draw_type")
                _n = _loan_pre_op_months(_m, capital_modules, phases)
                _cl_schedule = _carry.get("schedule")
                if _cl_schedule and _n > 0 and _funded > ZERO:
                    _interest_carry = _compute_preop_carry_cost(
                        _cl_schedule, _funded, _n, _r, _milestone_month_map,
                        _loan_start_abs_month(_m, phases), draw_type=_draw_type,
                    )
                    _io_f = (_interest_carry / _funded) if _funded > ZERO else ZERO
                elif _cl_ct == "interest_reserve" and _r > ZERO and _n > 0:
                    _interest_carry = period_interest_months(_funded, _n, _r, draw_schedule=_draw_schedule_for(_cl_ct, _draw_type))
                    _lu_phase = next((p for p in phases if p.period_type == PeriodType.lease_up), None)
                    if _resolve_active_end_rank(_m, capital_modules) > 4 and _lu_phase:
                        _interest_carry += _ir_lease_up_pool(
                            _funded, _r, _lu_phase.months, _lu_phase, streams, expense_lines, inputs
                        )
                    _io_f = (_interest_carry / _funded) if _funded > ZERO else ZERO
                elif _cl_ct == "capitalized_interest" and _r > ZERO and _n > 0:
                    # Compound CI: _io_f = factor-1 makes _div = 2-factor → principal = funded/(2-factor)
                    _io_f = (ONE + _r / Decimal("1200")) ** _n - ONE
                else:
                    _io_f = ZERO
                _div = ONE - _io_f
                _principal = _q(_funded / _div) if (_div > ZERO and _funded > ZERO) else _funded
                if _principal > ZERO and _r > ZERO and _n > 0 and _io_f > ZERO:
                    _bridge_io["construction_loan"] = _q(_principal - _funded)
                    _bridge_io_carry_type["construction_loan"] = _cl_ct
                    _bridge_io_module["construction_loan"] = _m.id

            elif _ft == "bridge":
                _existing_amt = _src.get("amount")
                _principal = Decimal(str(_existing_amt)) if _existing_amt else ZERO
            else:
                continue

            if _principal < ZERO:
                _principal = ZERO
            _src["amount"] = str(_whole_dollar(_principal))
            _src["is_bridge"] = True
            _diag(f"bridge sized cm={_m.id} subtype={_ft} -> amount={_src['amount']}")
            _m.source = _src
            auto_modules = [x for x in auto_modules if x is not _m]  # remove from gap-fill loop

    # ── Generic Exit Vehicle pairing (supersedes legacy construction_and_perm) ─
    # For every capital module, resolve its Exit Vehicle via _resolve_vehicle
    # (reads exit_terms.vehicle with default-selection fallback).  When the
    # vehicle is another source, record the (retired, retirer) pair so:
    #   - the retired module is excluded from the gap-fill pool
    #   - the retirer's source gets construction_retirement = retired balloon
    # This generalises the old `debt_structure == "construction_and_perm"`
    # specialisation to any debt-with-finite-Active-To configuration.
    for _candidate in list(capital_modules):
        # Only full_payoff loans route through the auto-pair logic. Equity
        # modules (profit_share, equity_conversion) and grants (forgiven)
        # shouldn't be retired by another source even when overlap exists.
        _cand_exit = _candidate.exit_terms or {}
        _cand_exit_type = str(_cand_exit.get("exit_type") or "full_payoff")
        if _cand_exit_type != "full_payoff":
            continue
        _vehicle, _retirer = _resolve_vehicle(_candidate, capital_modules)
        if _vehicle != "source" or _retirer is None:
            continue
        # Equity modules cannot retire debt — skip spurious pairs where a user
        # accidentally set exit_terms.vehicle to an equity source.
        _retirer_vt = str(getattr(_retirer, "vehicle_type", "") or "").replace("VehicleType.", "")
        if _retirer_vt == "equity":
            continue
        # Already handled by the multi-debt path above (is_bridge already set)?
        _c_src = _candidate.source or {}
        if _c_src.get("is_bridge"):
            # Still record the pair so the writeback can tag the retirer,
            # but don't try to re-exclude from auto_modules (already done).
            _retirement_pairs.append((_candidate, _retirer))
            continue
        _retirement_pairs.append((_candidate, _retirer))
        # Remove retired from gap-fill pool so only the retirer sizes to TPC.
        auto_modules = [m for m in auto_modules if m is not _candidate]

    # When bridge loans carry their own IR/CI (new multi-debt path), the gap-fill module
    # (e.g. permanent debt) must cover those interest costs in the permanent capital stack.
    # Both interest_reserve and capitalized_interest add to total_uses:
    #   - interest_reserve: IR pool was a real funded cost; perm replaces the full loan commitment
    #   - capitalized_interest: balance grew; perm must retire the grown balance
    # True IO (io_only) is NOT captured in _bridge_io — periodic payments appear in DS only.
    # Guard: only adjust when there is a downstream gap-fill module to absorb it.
    if debt_types_list and _bridge_io and auto_modules:
        for _bio_ft, _bio_amt in _bridge_io.items():
            if _bio_amt > ZERO:
                total_uses += _bio_amt

    # ── Total Finance Costs (one row per DEBT CapitalModule) ────────────────────
    # Apply DEFAULT_FINANCE_COST_PCT × principal to debt modules only.
    # Equity / grants do not get finance cost rows yet — extending to non-debt
    # sources requires Sources-side handling so they cover their own cost.
    # Engine-managed rows carry is_auto_finance_cost=True.  A row where the
    # flag is False is a user override → leave alone (already in total_uses).
    # Auto-sized modules: pct folded into gap-fill divisor.
    # Fixed-amount debt modules (pre-sized bridge): pct × known amount added
    # directly to total_uses.
    _cc_data: dict = {}   # id(module) → {"flat": Decimal, "pct": Decimal, "module": m}
    _diag(f"CC-INIT entering block debt_types_list={bool(debt_types_list)} auto_modules={[m.id for m in auto_modules]}")
    if debt_types_list and auto_modules:
        # Per-module rate resolved below from source.finance_cost_pct → global default.
        _auto_mod_ids = {id(m) for m in auto_modules}
        for _ccm in capital_modules:
            if not _is_debt_cm(_ccm):
                continue
            # A loan that fills the gap from leftover cash is sized after
            # everything else and carries no finance-cost or discount Use.
            if _is_gap_junior(_ccm):
                continue
            # Skip user-entered fixed debt with no auto_size and no pre-sizing.
            _is_auto = id(_ccm) in _auto_mod_ids
            _pre_sized = Decimal(str((_ccm.source or {}).get("amount") or 0)) > ZERO
            if not _is_auto and not _pre_sized:
                continue
            _ccm_lbl = (
                getattr(_ccm, "label", "")
                or _loan_subtype_from_module(_ccm).replace("_", " ").title()
            )
            _cc_full_lbl = f"{_ccm_lbl} — Total Finance Costs"
            # Match the existing FC row by module link + (auto-flag OR label
            # suffix).  Matching by exact label alone breaks when the user
            # edits the label on the override — engine then creates a duplicate.
            _ccm_id = getattr(_ccm, "id", None)
            _cc_exist = next(
                (
                    ul for ul in use_lines
                    if getattr(ul, "source_capital_module_id", None) == _ccm_id
                    and (
                        getattr(ul, "is_auto_finance_cost", False)
                        or (getattr(ul, "label", "") or "").endswith(" — Total Finance Costs")
                    )
                ),
                None,
            )
            # Original issue discount (issue price below par) rides the same
            # %-of-principal machinery as finance costs, but on its own Use
            # line. A prior pass's OID row is already in total_uses — take it
            # back out (auto and fixed alike) and re-derive it below.
            _ccm_oid = _resolve_oid_rate(_ccm)
            for _oid_ul in use_lines:
                if _is_oid_row(_oid_ul, _ccm_id):
                    total_uses -= _q(Decimal(str(getattr(_oid_ul, "amount", 0) or 0)))
            _fc_overridden = (
                _cc_exist is not None and not getattr(_cc_exist, "is_auto_finance_cost", False)
            )
            if _fc_overridden:
                if _ccm_oid != ZERO:
                    _cc_data[id(_ccm)] = {
                        "flat": ZERO, "pct": _ccm_oid, "oid": _ccm_oid,
                        "fc_overridden": True, "module": _ccm,
                    }
                continue
            # On 2nd+ compute, the engine-managed FC row from the prior pass
            # is already in total_uses via the initial use_lines sum.  Subtract
            # it back out for EVERY module (auto and pre-sized): auto modules
            # re-derive FC via the divisor fold-in from the freshly-solved
            # principal; pre-sized modules re-add P × pct below from their known
            # principal. Either way it counts once (guarded by
            # tests/engines/test_fixed_debt_finance_cost_recompute.py).
            if _cc_exist is not None and getattr(_cc_exist, "is_auto_finance_cost", False):
                total_uses -= _q(Decimal(str(getattr(_cc_exist, "amount", 0) or 0)))
            _cc_data[id(_ccm)] = {
                "flat": ZERO, "pct": _resolve_fc_rate(_ccm) + _ccm_oid,
                "oid": _ccm_oid, "module": _ccm,
            }

        for _cc_obj in _cc_data.values():
            _cc_ref = _cc_obj["module"]
            if id(_cc_ref) in _auto_mod_ids:
                pass  # divisor fold-in below
            else:
                _cc_br_p = Decimal(str((_cc_ref.source or {}).get("amount") or 0))
                total_uses += _q(_cc_br_p * _cc_obj["pct"])

    # Fixed-amount scheduled loans beside the engine-sized ones (FOLLOWUPS 250
    # rebuild, e.g. a bond issue's other series): their pre-funded interest
    # (an interest-reserve / capitalized-interest phase of their schedule) and
    # their share of a bond-style reserve are costs the gap-fill must fund.
    _fixed_debts = _fixed_debts_beside(capital_modules, auto_modules)
    _fixed_debts_prefunded: dict = {}
    _fixed_debts_reserve = ZERO
    # The bond-style reserve covers the whole issue (250 leftover 5): each
    # of its terms in dollars for the fixed loans — 10% of the loans, the
    # largest year's debt service, 125% of the average year's — so a sized
    # loan funds the least of the issue's totals, as the write-back books it
    # (_or_amount_for_rule), not the sum of each loan's own least.
    _fixed_debts_terms = {"ten": ZERO, "max": ZERO, "avg": ZERO}
    for _fd in _fixed_debts:
        _fd_src = _fd.source or {}
        _fd_par = _to_decimal(_fd_src.get("amount"))
        _fd_sched = (_fd.carry or {}).get("schedule") or []
        if _fd_sched:
            _fd_start = _loan_start_abs_month(_fd, phases)
            _fd_n = _schedule_preop_months(_fd_sched, _milestone_month_map, _fd_start)
            if _fd_n > 0:
                _fd_cost = _q(_compute_preop_carry_cost(
                    _fd_sched, _fd_par, _fd_n,
                    _to_decimal(_constr_phase_rate_pct(_fd.carry or {}, _fd_src)
                                or _fd_src.get("interest_rate_pct")),
                    _milestone_month_map, _fd_start,
                    draw_type=_fd_src.get("draw_type") or "fully_drawn",
                ))
                if _fd_cost > ZERO:
                    _fixed_debts_prefunded[id(_fd)] = (_fd, _fd_cost)
                    total_uses += _fd_cost
        if or_sizing in _OR_ALL_LOANS_RULES:
            _fd_f = _reserve_ds_monthly(_fd, ONE)
            _fd_g = (_avg_annual_ds_per_dollar(_fd, _milestone_month_map, phases)
                     if or_sizing == "tax_exempt_lesser_of" else ZERO)
            _fixed_debts_reserve += _q(_fd_par * _or_coef_per_dollar(or_sizing, _fd_f, _fd_g))
            _fixed_debts_terms["ten"] += _fd_par * _TE_DSRF_PCT_OF_LOAN
            _fixed_debts_terms["max"] += _reserve_ds_monthly(_fd, _fd_par) * Decimal("12")
            _fixed_debts_terms["avg"] += _fd_par * _fd_g * _TE_DSRF_AVG_MULT
    # The months-of-payment reserve covers every loan's payment and yearly
    # fees (FOLLOWUPS 324 ruling 5): the fixed-amount loans' part, a month.
    _fixed_debts_or_monthly = sum(
        (_or_months_monthly(_fd, _to_decimal((_fd.source or {}).get("amount"))) for _fd in _fixed_debts),
        ZERO,
    )
    # Each engine-sized loan's gap-fill amount before any cap, so a later one
    # can tell whether an earlier one was held below it (250 leftover 5).
    _gap_fill_before_caps: dict[int, Decimal] = {}

    # Lease-Up Reserve = perm debt service during lease-up minus ~1/3 stabilized NOI (phantom CF avg).
    # Computed inside the loop when the gap-fill DS path is active; written as a use
    # line after the loop so S&U always balances.
    _lease_up_carry: Decimal = ZERO
    # Phase 2e1: track which module's DS drove the reserve computation so the
    # resulting Lease-Up Reserve + Operating Reserve UseLines can carry a
    # source_capital_module_id back to that module (the "primary perm").
    _reserve_source_module: CapitalModule | None = None
    _constr_ds_reserve: Decimal = ZERO
    _constr_ds_source_module: CapitalModule | None = None

    # Combined-stack DSCR support: when FIXED (non-auto-sized) debts are in
    # the stack, DSCR cap on each auto debt must enforce the combined ratio
    # NOI / (fixed_DS + auto_DS) ≥ dscr_min. Solving for auto_DS gives
    # auto_DS ≤ NOI/dscr_min − fixed_DS, which is equivalent to passing
    # (NOI − dscr_min × fixed_DS) into solve_principal_for_dscr(target=dscr_min).
    # Computed per-module below because dscr_min is per-loan.
    _fixed_debt_ds_annual = _sum_fixed_debt_ds_annual(capital_modules)

    for module in auto_modules:
        if _is_gap_junior(module):
            continue  # no payment to test: sized by _size_gap_juniors, last
        src = dict(module.source or {})
        carry = module.carry or {}
        # Sizer rate MUST match what cashflow pays — see _op_phase_rate_and_amort.
        rate_pct, amort_years = _op_phase_rate_and_amort(carry, src)
        # Per-loan DSCR floor: source.dscr_min → debt_terms staging → PLACEHOLDER_DSCR (1.25).
        _dt_perm = dict((inputs.debt_terms or {}).get("permanent_debt") or {})
        dscr_min = _to_decimal(src.get("dscr_min") or _dt_perm.get("dscr_min") or PLACEHOLDER_DSCR)
        op_carry = _get_phase_carry(carry, "operation")

        # Construction IO rate: schedule first (IR/CI phase), then legacy phased
        # carry, then source headline rate. Falls back to op-phase rate if no
        # construction rate found anywhere.
        constr_rate_pct = _constr_phase_rate_pct(carry, src) or rate_pct
        # IO factor: fraction of principal consumed by construction IO over all constr phases
        # Solved algebraically: P = base / (1 - constr_io_factor) so that
        # cash at ops start = P - base = reserve (net of construction IO charges)
        # In new multi-debt deals the construction loan handles its own IO, so perm's
        # constr_io_factor is forced to zero to avoid double-counting.
        constr_io_factor = ZERO
        _constr_ct = _carry_type_for_phase(carry, is_construction=True)
        # Apply factor when there is no dedicated construction_loan handling its own DS.
        # Covers both legacy (no debt_types_list) and multi-debt deals using perm-only structure.
        _has_constr_loan = "construction_loan" in (debt_types_list or [])
        # Phase-aware preop months: when the module has carry.schedule, size the
        # factor off the schedule's IR/CI phase durations (months / milestone /
        # remainder) rather than the deal's construction phase total. The IR Use
        # line written downstream will use the same number, so Sources = Uses.
        _module_schedule = (carry or {}).get("schedule") or []
        _preop_months = (
            _schedule_preop_months(
                _module_schedule,
                _milestone_month_map,
                _loan_start_abs_month(module, phases),
            )
            if _module_schedule
            # IR/CI carry: use the same month count the IR writeback uses
            # (_loan_pre_op_months: from the loan's first payment month).  IO/PI carry
            # keeps _actual_build_months to avoid sizing a reserve for a loan
            # that pays cash DS from day 1.
            else (
                _loan_pre_op_months(module, capital_modules, phases)
                if _constr_ct in ("interest_reserve", "capitalized_interest")
                else _actual_build_months
            )
        )
        if constr_rate_pct and _preop_months > 0 and not _has_constr_loan:
            _c_monthly_rate = Decimal(str(constr_rate_pct)) / HUNDRED / Decimal("12")
            if _constr_ct == "pi" and amort_years > 0 and _c_monthly_rate > ZERO:
                _cn = amort_years * 12
                _cf = (ONE + _c_monthly_rate) ** _cn
                _pmt_f_c = _c_monthly_rate * _cf / (_cf - ONE)
                constr_io_factor = _pmt_f_c * Decimal(str(_preop_months))
            else:
                # Perm loans default to fully_drawn (full balance at close).
                # draw_type="draw_down" overrides to (N+1)/2 average-balance factor.
                _perm_draw_type = src.get("draw_type")
                _n_factor = (
                    (Decimal(_preop_months + 1) / 2)
                    if _perm_draw_type == "draw_down"
                    else Decimal(str(_preop_months))
                )
                constr_io_factor = _c_monthly_rate * _n_factor

        fixed = _fixed_sources(module)
        _sized_ahead = [m for m in auto_modules if id(m) in _earlier_gap_fillers]
        _earlier_gap_fillers.add(id(module))
        divisor = ONE - constr_io_factor

        # Fold perm closing-cost % into divisor so the gap-fill principal covers its own
        # origination fee algebraically (Sources = Uses on the first compute run).
        # Only applies when this module has auto-computed % closing costs (not user-overrides).
        _m_cc = _cc_data.get(id(module))
        if _m_cc and _m_cc["pct"] != ZERO:  # negative: an issue premium (250)
            divisor -= _m_cc["pct"]

        # Closed-form solve targeting Operating Reserve at first Stabilized period.
        #
        # The debt must cover: TPC + construction IO + lease-up debt service
        #                      - lease-up income + reserve at stabilization
        #
        # Let P = principal, f_c = constr_io_factor, f_m = pmt_factor, L = lease_up_months,
        #     R = reserve_months, I_lu = avg lease-up income (≈ 1/3 of stabilized NOI/mo).
        #
        #   P = TPC + P·f_c + P·f_m·L − I_lu·L + P·f_m·R
        #   P·(1 − f_c − f_m·(L + R)) = TPC − I_lu·L
        #   P = (TPC − I_lu·L) / (1 − f_c − f_m·(L + R))
        #
        # When L = 0 this collapses to the original formula.
        #
        # LEASE-UP INCOME FACTOR = 1/3  (derived from phantom cash flow analysis)
        # ─────────────────────────────────────────────────────────────────────────
        # Assumptions: 60/40 revenue/opex split at stabilization; revenue ramps
        # linearly 0 → 100% over L months; opex ramps linearly 50 → 100% (fixed
        # costs persist at low occupancy).
        #
        #   Avg revenue  = 50% of stabilized revenue  (linear 0 → 100%)
        #   Avg opex     = 75% of stabilized opex     (linear 50% → 100%)
        #
        # For a $500k NOI example (revenue $833k, opex $333k, L = 9 months):
        #   Month | Rev%  | OpEx%  |  Revenue  |   OpEx   |    NOI
        #     1   |   0%  |  50%   |        $0 |  $13,889 | −$13,889
        #     2   |  13%  |  56%   |    $8,681 |  $15,625 |  −$6,944
        #     3   |  25%  |  63%   |   $17,361 |  $17,361 |       $0
        #     4   |  38%  |  69%   |   $26,042 |  $19,097 |   $6,944
        #     5   |  50%  |  75%   |   $34,722 |  $20,833 |  $13,889
        #     6   |  63%  |  81%   |   $43,403 |  $22,569 |  $20,833
        #     7   |  75%  |  88%   |   $52,083 |  $24,306 |  $27,778
        #     8   |  88%  |  94%   |   $60,764 |  $26,042 |  $34,722
        #     9   | 100%  | 100%   |   $69,444 |  $27,778 |  $41,667
        #                                          Total NOI: $125,000
        #
        #   Avg monthly NOI = $125,000 / 9 = $13,889 = 33.3% of stabilized $41,667
        #
        # Algebraically: (0.5·R − 0.75·E) / (R − E)
        #              = (0.5·833k − 0.75·333k) / 500k = 167k / 500k = 1/3
        #
        # Using 50% (naive linear revenue average) overstates income by ~$62k over
        # 9 months because it ignores sticky fixed costs at low occupancy.
        _LEASE_UP_INCOME_FACTOR = Decimal("1") / Decimal("3")
        noi_monthly_est = noi_annual / Decimal("12") if noi_annual > ZERO else ZERO
        # The 1/3 NOI offset assumes income ramps during lease-up. If every
        # income stream is gated to `stabilized` (or later), no revenue
        # actually collects during lease-up — but OpEx still drains cash.
        # Replace the positive NOI credit with a NEGATIVE offset equal to
        # the projected OpEx burden so LUR covers (DS + OpEx) × L months.
        # Apply the expense growth factor at lease-up midpoint so the sizer
        # tracks the per-period opex the cashflow simulation actually charges
        # (3 %/yr default growth × elapsed months produces a few-percent bump
        # by the time the deal reaches lease-up).
        _streams_ramp_lease_up = any(
            _is_stream_active(s, PeriodType.lease_up) for s in streams
        )
        if not _streams_ramp_lease_up:
            _lu_start_period = sum(
                p.months for p in phases
                if p.period_type != PeriodType.lease_up
                and _PERIOD_TYPE_RANK.get(p.period_type, 99)
                    < _PERIOD_TYPE_RANK.get(PeriodType.lease_up, 99)
            )
            _lu_midpoint = _lu_start_period + Decimal(lease_up_months) / Decimal("2")
            _opex_growth = _growth_factor(
                inputs.expense_growth_rate_pct_annual, _growth_months(int(_lu_midpoint))
            )
            lease_up_income_offset = -_q(opex_monthly_pre * _opex_growth * Decimal(lease_up_months))
        else:
            lease_up_income_offset = _q(noi_monthly_est * _LEASE_UP_INCOME_FACTOR * Decimal(lease_up_months))
        effective_uses = total_uses - fixed - lease_up_income_offset

        # Custom payment terms (carry.payments): one factor shared with
        # cashflow so sized DS == paid DS. None → default monthly P&I.
        _cust_factor = _custom_ds_factor(module)
        # The lender's own sizing tests (FOLLOWUPS 285 slice 3). None = the
        # tests below run as they always have. They change the TESTS only:
        # the cash needs above and the payments the loan makes do not move.
        _size_tests = _sizing_tests_for(module)
        _test_pay = _sizing_test_payment(module, _size_tests, rate_pct, amort_years) if rate_pct else None
        _size_factor = _test_pay[0] if _test_pay is not None else None
        if rate_pct:
            monthly_rate = Decimal(str(rate_pct)) / HUNDRED / Decimal("12")
            n = amort_years * 12
            if _cust_factor is not None:
                pmt_factor = _cust_factor
            elif monthly_rate > ZERO:
                factor = (ONE + monthly_rate) ** n
                pmt_factor = monthly_rate * factor / (factor - ONE)
            else:
                pmt_factor = ONE / Decimal(n) if n > 0 else ZERO
            # Annual fees the lender counts in coverage (FOLLOWUPS 285):
            # debt service for the coverage tests below is
            # P x (_ds_factor_base + _fee_cov). ZERO = no fees = today.
            _ds_factor_base = pmt_factor
            _fee_cov = _fee_factor(module)

            # OR basis routing (spec §3.3 / critique #1):
            #   - "ds"          → OR = DS × R; balance-dependent → folded into divisor.
            #   - "opex"        → OR = OpEx × R; balance-independent → added to effective_uses.
            #   - "opex_plus_ds"→ both: DS portion in divisor, OpEx portion in effective_uses.
            # When OR_basis includes DS the divisor still closes the {IR, OR}
            # simultaneous system in one pass — IR contributes `f_c`, OR-on-DS
            # contributes `pmt_factor·R`, both per principal.
            _or_uses_ds = operating_reserve_basis in ("ds", "opex_plus_ds")
            _or_uses_opex = operating_reserve_basis in ("opex", "opex_plus_ds")
            _r_in_divisor = Decimal(reserve_months) if _or_uses_ds else ZERO
            _or_opex_fixed = (
                _q(opex_monthly_pre * Decimal(reserve_months))
                if _or_uses_opex
                else ZERO
            )
            # Non-"months" sizing rules: the reserve is a debt-service fund
            # sized per $ of principal (or a fixed amount), not OpEx months.
            # Months of payment: today's payment (custom terms; Steph 12-20).
            _or_factor = (_current_payment_factor(module) if _cust_factor is not None else None) or pmt_factor
            # FOLLOWUPS 324 ruling 5: the months cover everything paid to the
            # lenders each month, this loan's yearly fees and the other
            # loans' payments and fees too. Ruling 7 (as 250 leftover 5 did
            # for the bond-style rules): an engine-sized loan sized ahead of
            # this one and held back by a lender limit could not fund its
            # part of the reserve or its own percent finance costs; this one
            # funds them.
            _or_ds_fixed = ZERO
            _or_carried = ZERO
            if or_sizing == "months":
                # Today's payment as the write-back books it (interest only
                # while it is, on a scheduled loan too), plus the yearly fees.
                _or_factor = _reserve_ds_factor(module, current=True) + _or_fee_per_dollar(module)
                _or_ds_fixed = _fixed_debts_or_monthly
                for _hb in _sized_ahead:
                    if not _held_below_gap_fill(_hb, _gap_fill_before_caps):
                        continue
                    _hb_amt = _to_decimal((_hb.source or {}).get("amount") or 0)
                    _or_ds_fixed += _or_months_monthly(_hb, _hb_amt)
                    _or_carried += _q(_hb_amt * _to_decimal((_cc_data.get(id(_hb)) or {}).get("pct")))
                _or_opex_fixed += _or_ds_fixed * _r_in_divisor + _or_carried
            _or_coef = _or_factor * _r_in_divisor
            if or_sizing != "months":
                _or_opex_fixed = or_fixed_amount if or_sizing == "fixed" else ZERO
                _own_g = (_avg_annual_ds_per_dollar(module, _milestone_month_map, phases)
                          if or_sizing == "tax_exempt_lesser_of" else ZERO)
                _or_coef = _or_coef_per_dollar(or_sizing, pmt_factor, _own_g)
                if or_sizing in _OR_ALL_LOANS_RULES:
                    _issue = _issue_reserve_terms(
                        or_sizing, pmt_factor, _own_g, _fixed_debts_terms,
                        [m for m in _sized_ahead
                         if _held_below_gap_fill(m, _gap_fill_before_caps)],
                        _cc_data, _milestone_month_map, phases,
                        effective_uses, divisor - pmt_factor * Decimal(lease_up_months),
                    )
                    if _issue is None:
                        _or_opex_fixed += _fixed_debts_reserve
                    else:
                        _or_coef, _issue_fixed = _issue
                        _or_opex_fixed += _issue_fixed

            # Try closed-form simultaneous solve. `pmt_factor · lease_up_months`
            # still represents PI-loan DS during lease-up (Slice 5 cleans this
            # up when _lease_up_carry is deleted under the IO-only assumption).
            ds_divisor = divisor - _or_coef - pmt_factor * Decimal(lease_up_months)
            if ds_divisor > ZERO:
                principal = _q((effective_uses + _or_opex_fixed) / ds_divisor)
                # Percent caps on what this loan may fund (FOLLOWUPS 250 F).
                _capped = _fund_cap_principal(
                    module, use_lines, _cc_data.get(id(module)), principal,
                    effective_uses + _or_opex_fixed, ds_divisor,
                )
                src.pop("fund_cap_excess", None)
                if _capped is not None:
                    principal, _cap_excess = _capped
                    if _cap_excess > ZERO:
                        src["fund_cap_excess"] = str(_cap_excess)
                # Capture lease-up carry = net debt service shortfall during lease-up.
                # This becomes a Use line so Sources = Uses after compute.
                if lease_up_months > 0:
                    # IR-carry loans extending through lease-up (end_rank > 4) are still
                    # interest-only during lease-up; their lease-up costs are captured by
                    # _ir_lease_up_pool in total_constr_io.  Adding PI DS here would
                    # double-count the same period.  Only compute LUR for loans that pay
                    # cash DS (PI/IO carry) starting at CO.
                    _constr_ct_lu = _carry_type_for_phase(carry, is_construction=True)
                    _end_rank_lu = _resolve_active_end_rank(module, capital_modules)
                    _ir_covers_lease_up = (
                        _constr_ct_lu == "interest_reserve" and _end_rank_lu > 4
                    )
                    if not _ir_covers_lease_up:
                        _lu = _q(principal * pmt_factor * Decimal(lease_up_months) - lease_up_income_offset)
                        _lease_up_carry = _lu if _lu > ZERO else ZERO
                        if _lu > ZERO:
                            _reserve_source_module = module
                # If no lease-up carry was captured, still tag the reserve
                # source to the first auto-sized perm-like module so the
                # Operating Reserve has a Source attribution.
                if _reserve_source_module is None:
                    _reserve_source_module = module
                ds_check = _q(principal * _or_factor) + _or_ds_fixed
                if ds_check < opex_monthly_pre and or_sizing == "months":
                    # OpEx is actually larger — fall back to opex-based reserve
                    reserve = _q(opex_monthly_pre * Decimal(reserve_months))
                    principal = (_q((total_uses - fixed + reserve + _or_carried) / divisor) if divisor > ZERO
                                 else total_uses - fixed + reserve + _or_carried)
            else:
                # Degenerate: divisor ≤ 0; use opex reserve without lease-up adjustment
                reserve = _q(opex_monthly_pre * Decimal(reserve_months))
                principal = _q((total_uses - fixed + reserve) / divisor) if divisor > ZERO else total_uses - fixed + reserve
        else:
            # No-interest debt (soft loan, grant): no DS, use opex-based reserve
            reserve = _q(opex_monthly_pre * Decimal(reserve_months))
            principal = _q((total_uses - fixed + reserve) / divisor) if divisor > ZERO else total_uses - fixed + reserve

        _gap_fill_before_caps[id(module)] = principal

        # The lender's own NOI (FOLLOWUPS 285 slice 2): with underwriting
        # settings on the loan, the coverage and loan-to-value tests below
        # run on the lender's NOI, not the deal's. No settings = the deal's
        # NOI, exactly as before. Cash needs above keep the deal's NOI.
        noi_sizing = noi_annual
        _noi_years = noi_by_period
        _uw = _underwrite_loan(
            module, noi_annual, streams, expense_lines, inputs, full_noi=_noi_is_full,
        )
        if _uw is not None:
            noi_sizing = _to_decimal(_uw["underwritten_noi"])
            _noi_years = _lender_noi_by_period(noi_by_period, _uw["adjustment_annual"], inputs)
            src["underwriting_noi"] = _uw
        else:
            src.pop("underwriting_noi", None)
        # Coverage counts the reserves' earnings when they are marked to
        # (FOLLOWUPS 405b); a value is still taken from NOI alone.
        noi_cover = noi_sizing + coverage_earnings_annual

        if debt_sizing_mode == "dscr_capped":
            # ── DSCR-capped sizing with closing-cost parity ─────────────────
            # Invariant: whether the cap binds or not, P always satisfies two
            # parallel constraints (both or either):
            #   (a) DSCR:            P × f_m × 12 ≤ NOI / DSCR_min
            #   (b) Gap-fill solve:  P × (1 − f_c − f_m·(R+L) − perm_pct) = effective_uses
            #
            # When both are feasible, pick the smaller: the hard lender cap binds.
            # When (b) ≤ (a), pick (b): DSCR is slack, sizing fits.
            #
            # Closing-cost parity: both P_gapfill and P_capped are full loan
            # amounts the lender actually funds (including the financed
            # origination fee).  The DSCR check uses DS on the full P, matching
            # the lender's view.  No hidden re-inflation.
            #
            # When the cap binds, the orig fee written to the Use line is
            # P_capped × perm_pct — honest cost based on what the lender funded.
            # The resulting Sources gap = (TPC + flat_costs + P_capped·perm_pct
            # + reserve) − P_capped − fixed is a real funding gap the user
            # must resolve via equity/scope.
            p_gapfill_dc = principal
            _p_dscr_dc: Decimal | None = None
            _p_ltv_dc: Decimal | None = None
            if rate_pct and principal > ZERO and dscr_min > ZERO:
                if _size_factor is not None:
                    # The lender's test payment; counted fees are in its rate.
                    gf_ds_monthly = _q(principal * _size_factor)
                else:
                    gf_ds_monthly = (
                        _q(principal * _cust_factor) if _cust_factor is not None
                        else _monthly_pmt(principal, rate_pct, amort_years)
                    )
                    if _fee_cov > ZERO:
                        gf_ds_monthly += _q(principal * _fee_cov)
                # Combined-stack DSCR: NOI / (fixed_DS + auto_DS) ≥ dscr_min
                _combined_ds_annual = _fixed_debt_ds_annual + gf_ds_monthly * Decimal("12")
                gf_dscr = (
                    noi_cover / _combined_ds_annual
                    if _combined_ds_annual > ZERO
                    else Decimal("999")
                )
                if gf_dscr < dscr_min:
                    # Hard cap binds: compute P at exactly combined DSCR_min
                    _noi_for_auto = noi_cover - dscr_min * _fixed_debt_ds_annual
                    if _noi_for_auto <= ZERO:
                        principal = ZERO
                    else:
                        principal = (
                            _q(_noi_for_auto / dscr_min / Decimal("12") / _size_factor)
                            if _size_factor is not None
                            # Fees count: DS is linear in P, closed form.
                            else _q(_noi_for_auto / dscr_min / Decimal("12") / (_ds_factor_base + _fee_cov))
                            if _fee_cov > ZERO
                            else _q(_noi_for_auto / dscr_min / Decimal("12") / _cust_factor)
                            if _cust_factor
                            else solve_principal_for_dscr(
                                noi_annual=_noi_for_auto,
                                target_dscr=dscr_min,
                                rate_pct=Decimal(str(rate_pct)),
                                amort_years=amort_years,
                            )
                        )
                    # Note: no closing-cost re-inflation here. The lender's cap
                    # is on DS(P), not on P·(1−perm_pct).  Any closing cost
                    # shortfall surfaces as a real Sources gap downstream.
                    _p_dscr_dc = principal

            # Every-loan-year coverage test (250 C) replaces the
            # stabilized-year cap: the gap-fill amount, capped by the worst
            # tested year.
            if _dscr_test_every_year(module) and _noi_years is not None and dscr_min > ZERO:
                _p_years, _bind_year = _principal_for_every_year_dscr(
                    module, _noi_years, phases, dscr_min, _fixed_debt_ds_annual,
                    test_factor=_size_factor,
                )
                if _p_years is not None:
                    src["dscr_binding_year"] = _bind_year
                    _p_dscr_dc = _p_years
                    if _p_years < p_gapfill_dc:
                        principal = _p_years
                        src["binding_constraint"] = "dscr"
                    else:
                        principal = p_gapfill_dc

            _ltv_raw = src.get("ltv_pct")
            _value_dc: tuple[Decimal | None, str] | None = None
            if _ltv_raw is not None:
                _ltv = _percent(Decimal(str(_ltv_raw)))
                _cap_rate = _percent(
                    Decimal(str(src.get("refi_cap_rate_pct") or inputs.exit_cap_rate_pct or 0))
                )
                _value_dc = _sizing_value(_size_tests, noi_sizing, _cap_rate, use_lines, total_uses)
                if _value_dc is not None:
                    # The lender's value: a typed appraisal, or capped at cost.
                    if _value_dc[0] is not None and _ltv > ZERO:
                        _p_ltv_dc = _q(_value_dc[0] * _ltv)
                elif noi_sizing > ZERO and _cap_rate > ZERO and _ltv > ZERO:
                    _p_ltv_dc = _q((noi_sizing / _cap_rate) * _ltv)
                    _value_dc = (_q(noi_sizing / _cap_rate), "cap_rate")
                if _p_ltv_dc is not None and principal > _p_ltv_dc:
                    principal = _p_ltv_dc
                    src["binding_constraint"] = "ltv"

            if principal < ZERO:
                principal = ZERO
            src.pop("sizing_summary", None)
            if _size_tests is not None:
                if _p_dscr_dc is None and _size_factor is not None and dscr_min > ZERO:
                    # Coverage did not bind: still report what it would allow.
                    _p_dscr_dc = _q(
                        max(ZERO, noi_cover - dscr_min * _fixed_debt_ds_annual)
                        / dscr_min / Decimal("12") / _size_factor
                    )
                src["sizing_summary"] = _sizing_summary(
                    gap_fill=p_gapfill_dc, dscr=_p_dscr_dc, ltv=_p_ltv_dc, principal=principal,
                    noi=noi_sizing, value=(_value_dc or (None, ""))[0],
                    value_basis=(_value_dc or (None, ""))[1], ltv_pct=_ltv_raw,
                    dscr_min=dscr_min, test_payment=_test_pay,
                    value_addon_pct=_size_tests.value_cap_addon_pct,
                )
            src["amount"] = str(_whole_dollar(_round_par(principal, src)))
            if constr_io_factor > ZERO and _constr_ct in ("io_only", "pi"):
                _constr_ds_reserve += _q(principal * constr_io_factor)
                if _constr_ds_source_module is None:
                    _constr_ds_source_module = module
            module.source = src  # ORM dirty tracking — flushed at end of compute
            continue

        if debt_sizing_mode == "dual_constraint":
            # ── MIN(LTV, DSCR) dual-constraint sizing ─────────────────────
            # Industry-standard: lender computes both LTV-based and DSCR-based
            # maximums and funds the smaller.  Property value for LTV uses the
            # engine's projected stabilized NOI / going-in cap rate (or an
            # optional refi_cap_rate_pct override on the source).
            #
            #   P_ltv  = (NOI_annual / cap_rate) × LTV%
            #   P_dscr = PV(rate/12, amort_months, -NOI_annual / 12 / DSCR_min)
            #   P      = MIN(P_ltv, P_dscr, P_gapfill)
            #
            # P_gapfill (already computed above) acts as a third ceiling: no
            # point funding more than the project actually needs.
            p_gapfill = principal  # from gap-fill solve above
            ltv_pct_used = Decimal(str(src.get("ltv_pct") or 65))
            ltv = _percent(ltv_pct_used)
            # Persist the effective LTV% so the Calculation Status modal and
            # downstream UI can report which cap was actually applied.
            src["ltv_pct"] = float(ltv_pct_used)
            cap_for_ltv = _percent(
                Decimal(str(src.get("refi_cap_rate_pct") or inputs.exit_cap_rate_pct or 0))
            )
            p_ltv = Decimal("999999999999")
            _value_dual = _sizing_value(_size_tests, noi_sizing, cap_for_ltv, use_lines, total_uses)
            if _value_dual is not None:
                # The lender's value: a typed appraisal, or capped at cost.
                if _value_dual[0] is not None and ltv > ZERO:
                    p_ltv = _q(_value_dual[0] * ltv)
            elif noi_sizing > ZERO and cap_for_ltv > ZERO and ltv > ZERO:
                property_value = _q(noi_sizing / cap_for_ltv)
                p_ltv = _q(property_value * ltv)
                _value_dual = (property_value, "cap_rate")

            p_dscr = Decimal("999999999999")
            if rate_pct and dscr_min > ZERO:
                # Combined-stack DSCR: solve so NOI/(fixed_DS+auto_DS)=dscr_min.
                _noi_for_auto = noi_cover - dscr_min * _fixed_debt_ds_annual
                if _noi_for_auto <= ZERO:
                    p_dscr = ZERO
                else:
                    p_dscr = (
                        # The lender's test payment; counted fees are in its rate.
                        _q(_noi_for_auto / dscr_min / Decimal("12") / _size_factor)
                        if _size_factor is not None
                        # Fees count: DS is linear in P, closed form.
                        else _q(_noi_for_auto / dscr_min / Decimal("12") / (_ds_factor_base + _fee_cov))
                        if _fee_cov > ZERO
                        else _q(_noi_for_auto / dscr_min / Decimal("12") / _cust_factor)
                        if _cust_factor
                        else solve_principal_for_dscr(
                            noi_annual=_noi_for_auto,
                            target_dscr=dscr_min,
                            rate_pct=Decimal(str(rate_pct)),
                            amort_years=amort_years,
                        )
                    )

            if _dscr_test_every_year(module) and _noi_years is not None and dscr_min > ZERO:
                _p_years, _bind_year = _principal_for_every_year_dscr(
                    module, _noi_years, phases, dscr_min, _fixed_debt_ds_annual,
                    test_factor=_size_factor,
                )
                if _p_years is not None:
                    p_dscr = _p_years
                    src["dscr_binding_year"] = _bind_year

            principal = min(p_gapfill, p_ltv, p_dscr)
            if principal < ZERO:
                principal = ZERO
            # Tag which constraint bound for transparency
            if principal == p_ltv:
                src["binding_constraint"] = "ltv"
            elif principal == p_dscr:
                src["binding_constraint"] = "dscr"
            else:
                src["binding_constraint"] = "gap_fill"
            src.pop("sizing_summary", None)
            if _size_tests is not None:
                src["sizing_summary"] = _sizing_summary(
                    gap_fill=p_gapfill, dscr=p_dscr, ltv=p_ltv, principal=principal,
                    noi=noi_sizing, value=(_value_dual or (None, ""))[0],
                    value_basis=(_value_dual or (None, ""))[1], ltv_pct=ltv_pct_used,
                    dscr_min=dscr_min, test_payment=_test_pay,
                    value_addon_pct=_size_tests.value_cap_addon_pct,
                )
            src["amount"] = str(_whole_dollar(_round_par(principal, src)))
            if constr_io_factor > ZERO and _constr_ct in ("io_only", "pi"):
                _constr_ds_reserve += _q(principal * constr_io_factor)
                if _constr_ds_source_module is None:
                    _constr_ds_source_module = module
            module.source = src  # ORM dirty tracking — flushed at end of compute
            continue

        # gap_fill — principal already computed by _solve_principal_with_reserve above.
        # Apply LTV cap against stabilized value if source.ltv_pct is set.
        _ltv_raw = src.get("ltv_pct")
        _p_gapfill_gf = principal
        _p_ltv_gf: Decimal | None = None
        _value_gf: tuple[Decimal | None, str] | None = None
        if _ltv_raw is not None:
            _ltv = _percent(Decimal(str(_ltv_raw)))
            _cap_rate = _percent(
                Decimal(str(src.get("refi_cap_rate_pct") or inputs.exit_cap_rate_pct or 0))
            )
            _value_gf = _sizing_value(_size_tests, noi_sizing, _cap_rate, use_lines, total_uses)
            if _value_gf is not None:
                # The lender's value: a typed appraisal, or capped at cost.
                if _value_gf[0] is not None and _ltv > ZERO:
                    _p_ltv_gf = _q(_value_gf[0] * _ltv)
            elif noi_sizing > ZERO and _cap_rate > ZERO and _ltv > ZERO:
                _p_ltv_gf = _q((noi_sizing / _cap_rate) * _ltv)
                _value_gf = (_q(noi_sizing / _cap_rate), "cap_rate")
            if _p_ltv_gf is not None and principal > _p_ltv_gf:
                principal = _p_ltv_gf
                src["binding_constraint"] = "ltv"
        if principal < ZERO:
            principal = ZERO
        src.pop("sizing_summary", None)
        if _size_tests is not None:
            src["sizing_summary"] = _sizing_summary(
                gap_fill=_p_gapfill_gf, dscr=None, ltv=_p_ltv_gf, principal=principal,
                noi=noi_sizing, value=(_value_gf or (None, ""))[0],
                value_basis=(_value_gf or (None, ""))[1], ltv_pct=_ltv_raw,
                dscr_min=dscr_min, test_payment=None,
                value_addon_pct=_size_tests.value_cap_addon_pct,
            )
        src["amount"] = str(_whole_dollar(_round_par(principal, src)))
        if constr_io_factor > ZERO and _constr_ct in ("io_only", "pi"):
            _constr_ds_reserve += _q(principal * constr_io_factor)
            if _constr_ds_source_module is None:
                _constr_ds_source_module = module
        module.source = src  # ORM dirty tracking — flushed at end of compute

    # Generic Exit Vehicle writeback: for every (retired, retirer) pair, tag
    # the retired loan is_bridge and write construction_retirement onto the
    # retirer so the §2.10 refi-event emission picks it up.
    #
    # In the legacy construction_and_perm flow the bridge's amount was mirrored
    # to the perm's amount (since conceptually they were one loan). Here the
    # bridge has been sized independently (via LTV * acq_costs etc.), so we
    # preserve its own amount — the retirer's gap-fill sizing already targets
    # TPC so it has enough to retire the bridge at handoff.
    for _retired, _retirer in _retirement_pairs:
        retirer_src = dict(_retirer.source or {})
        retired_src = dict(_retired.source or {})
        retired_amount = retired_src.get("amount", "0")

        if not retired_src.get("is_bridge"):
            retired_src["is_bridge"] = True
            _retired.source = retired_src

        retirer_src["construction_retirement"] = retired_amount
        _retirer.source = retirer_src

        # Persist the resolved vehicle on the retired module's exit_terms so
        # the UI can look up "retires <label>" without re-running the resolver.
        retired_exit = dict(_retired.exit_terms or {})
        if retired_exit.get("vehicle") != str(_retirer.id):
            retired_exit["vehicle"] = str(_retirer.id)
            _retired.exit_terms = retired_exit

    # Cleanup: strip stale construction_retirement / is_bridge from modules
    # that are no longer part of any pair this run (e.g. the user deleted a
    # bridge that was previously retired by this perm).
    _retirers_now = {id(r) for _, r in _retirement_pairs}
    _retireds_now = {id(b) for b, _ in _retirement_pairs}
    for _cm in capital_modules:
        src = dict(_cm.source or {})
        changed = False
        if id(_cm) not in _retirers_now and src.get("construction_retirement"):
            src.pop("construction_retirement", None)
            changed = True
        if id(_cm) not in _retireds_now and src.get("is_bridge"):
            # Only auto-clear is_bridge when the module label does NOT indicate a
            # bridge-typed loan — those were sized as bridges via the label-based
            # detection path and should stay flagged.
            _ft = _loan_subtype_from_module(_cm)
            if _ft not in {"pre_development_loan", "acquisition_loan",
                           "construction_loan", "bridge"}:
                src.pop("is_bridge", None)
                changed = True
        if changed:
            _cm.source = src

    # Compute actual reserve (max of OpEx vs actual debt service, × reserve months)
    # opex_monthly_pre already computed above; re-use it here.
    opex_monthly = opex_monthly_pre
    # Re-sum debt service now that amounts are set. Rate + amort MUST come
    # from the same source as _period_ds_from_schedule_phase (operating-phase
    # schedule entry) so actual_reserve matches what cashflow actually pays —
    # otherwise opex-fallback uses the wrong DS comparison and the Operating
    # Reserve UseLine diverges from what the sizer assumed, producing a
    # residual Sources gap.
    ds_monthly = ZERO
    # A bond-style reserve rule covers every scheduled loan of the deal, the
    # fixed-amount ones beside the engine-sized loan included (250 rebuild).
    # The months-of-payment rule covers every loan's payment and yearly fees
    # (FOLLOWUPS 324 ruling 5), the fixed-amount loans' too.
    _reserve_loans = list(auto_modules) + (
        _fixed_debts if or_sizing in _OR_ALL_LOANS_RULES or or_sizing == "months" else []
    )
    for m in _reserve_loans:
        src2 = m.source or {}
        amt2 = src2.get("amount")
        if amt2:
            if or_sizing == "months":
                ds_monthly += _or_months_monthly(m, Decimal(str(amt2)))
            else:
                ds_monthly += _reserve_ds_monthly(m, Decimal(str(amt2)))
    # In NOI mode there is no separate OpEx figure — size reserve on DS only,
    # regardless of operating_reserve_basis.
    if income_mode == "noi":
        actual_reserve = _q(ds_monthly * Decimal(reserve_months))
        _or_basis_label = "Debt Service"
        _or_basis_monthly = ds_monthly
    else:
        if operating_reserve_basis == "ds":
            # Mirror the loan-sizer's opex fallback (the gap-fill solve sizes the
            # reserve on the LARGER of monthly debt service or monthly opex — see
            # the `ds_check < opex_monthly_pre` branch above). Booking pure DS
            # here understates Uses whenever opex exceeds DS (low-leverage /
            # high-opex deals), so the loan funds a bigger reserve than the model
            # books → phantom Sources/Uses surplus. Take the max so the booked
            # reserve equals what the sizer actually funded.
            if opex_monthly > ds_monthly:
                _or_basis_monthly = opex_monthly
                _or_basis_label = "OpEx (exceeds Debt Service)"
            else:
                _or_basis_monthly = ds_monthly
                _or_basis_label = "Debt Service"
        elif operating_reserve_basis == "opex":
            _or_basis_monthly = opex_monthly
            _or_basis_label = "OpEx"
        else:  # opex_plus_ds
            _or_basis_monthly = opex_monthly + ds_monthly
            _or_basis_label = "OpEx + Debt Service"
        actual_reserve = _q(_or_basis_monthly * Decimal(reserve_months))
    _reserve_notes_override: str | None = None
    if or_sizing != "months":
        actual_reserve, _reserve_notes_override = _or_amount_for_rule(
            or_sizing, _reserve_loans, ds_monthly, or_fixed_amount,
            _milestone_month_map, phases,
        )
        _or_basis_label = "Debt Service"
        _or_basis_monthly = ds_monthly

    # Compute actual construction IO across auto-sized modules.
    # Multi-debt path: dedicated construction_loan IO is in _bridge_io.
    # Perm-only path (or any deal whose construction-period carry sits on the
    # gap-fill module itself): the perm's principal was inflated by
    # constr_io_factor — we need a matching Use line for that pre-funded
    # interest reserve / capitalised interest, otherwise Sources > Uses by
    # exactly P · monthly_rate · build_months.
    total_constr_io = ZERO
    _constr_int_perm_module: CapitalModule | None = None
    _constr_int_perm_ct: str | None = None
    _has_constr_loan_module = bool(
        debt_types_list and "construction_loan" in debt_types_list
    )
    if _has_constr_loan_module:
        total_constr_io = _bridge_io.get("construction_loan", ZERO)
    else:
        for m in auto_modules:
            src3 = m.source or {}
            carry3 = m.carry or {}
            amt3 = src3.get("amount")
            if not amt3:
                continue
            p3 = Decimal(str(amt3))
            # A loan paid from leftover cash has no pre-funded interest: what
            # it is owed before there is cash builds up and is paid later
            # (equity_flows / waterfall). Booking a month of capitalized
            # interest here too would count it twice and leave it unfunded.
            if _leftover_cash_terms(src3) is not None:
                continue
            cr3 = _constr_phase_rate_pct(carry3, src3)
            if not cr3:
                continue
            # IO/PI carry pays debt service in cash during construction — that
            # cash carry is funded by the Construction DS Reserve line, not by
            # a Capitalized Construction Interest / IR pool.  Writing both
            # double-counts P × constr_io_factor in Uses (Sources < Uses by
            # exactly one carry amount).  Skip IR writeback for IO/PI here.
            _carry3_ct = _carry_type_for_phase(carry3, is_construction=True)
            if _carry3_ct in ("io_only", "pi"):
                continue
            # Use the module's own schedule duration when present (months /
            # milestone / remainder, as the user entered), else fall back to
            # the deal's construction-phase total.
            _m_schedule = (carry3 or {}).get("schedule") or []
            _m_preop_months = (
                _schedule_preop_months(
                    _m_schedule,
                    _milestone_month_map,
                    _loan_start_abs_month(m, phases),
                )
                if _m_schedule
                # The closing month pre-funds no interest (FOLLOWUPS 324
                # ruling 1), as _loan_pre_op_months counts it for the sizer.
                else max(0, constr_months_total - _closing_months(m, phases))
            )
            if _m_preop_months <= 0:
                continue
            # Split construction vs lease-up months so income ramp can offset
            # the lease-up portion (construction months use gross interest).
            _n_constr3 = _loan_pre_op_months(m, capital_modules, phases)
            _n_lu3 = max(0, _m_preop_months - _n_constr3)
            # Perm path: principal solve at line ~2710 defaults to fully_drawn
            # when draw_type is unset. Match that default here so Sources = Uses.
            _perm_draw_type3 = src3.get("draw_type") or "fully_drawn"
            _ds_carry = _q(
                period_interest_months(
                    p3,
                    _n_constr3,
                    float(cr3),
                    draw_schedule=_draw_schedule_for(_carry3_ct, _perm_draw_type3),
                )
            )
            _lu_phase3 = next((p for p in phases if p.period_type == PeriodType.lease_up), None)
            if _n_lu3 > 0 and _lu_phase3 and _carry3_ct == "interest_reserve":
                _ds_carry += _ir_lease_up_pool(
                    p3, cr3, _n_lu3, _lu_phase3, streams, expense_lines, inputs
                )
            elif _n_lu3 > 0 and _m_schedule:
                # The schedule's pre-funded months run past construction with
                # no lease-up to net income against (a bond's capitalized
                # interest fund into operations): the sizer funded them at the
                # full balance, so book them the same way (Sources = Uses).
                _ds_carry += _q(p3 * _to_decimal(cr3) / HUNDRED / Decimal("12")
                                * Decimal(_n_lu3))
            if _ds_carry <= ZERO:
                continue
            total_constr_io += _ds_carry
            if _constr_int_perm_module is None:
                _constr_int_perm_module = m
                _constr_int_perm_ct = _carry_type_for_phase(
                    carry3, is_construction=True
                )

    for _fd, _fd_cost in _fixed_debts_prefunded.values():
        total_constr_io += _fd_cost
        if _constr_int_perm_module is None:
            _constr_int_perm_module = _fd
            _constr_int_perm_ct = _carry_type_for_phase(_fd.carry or {}, is_construction=True)

    # Get project_id from the first use_line (all belong to the same project)
    project_id = getattr(use_lines[0], "project_id", None) if use_lines else None
    _diag(f"WRITE-BACK project_id={project_id} _cc_data_n={len(_cc_data)} cc_module_ids={[_cc_data[k]['module'].id for k in _cc_data]}")
    for _dk, _dv in _cc_data.items():
        _dm2 = _dv['module']
        _diag(f"  cc module id={_dm2.id} vt={getattr(_dm2,'vehicle_type',None)} source.amount={(_dm2.source or {}).get('amount')} flat={_dv['flat']} pct={_dv['pct']}")

    # Update or create Operating Reserve use line
    _reserve_basis = _or_basis_label
    _reserve_amount_basis = _or_basis_monthly
    _reserve_notes = _reserve_notes_override or (
        f"Auto-computed ({_reserve_basis} basis): "
        f"${_reserve_amount_basis:,.0f}/mo × {reserve_months} months"
    )
    op_reserve_found = False
    _op_reserve_source_id = _reserve_source_module.id if _reserve_source_module else None
    for ul in use_lines:
        if getattr(ul, "label", "") == "Operating Reserve":
            ul.amount = actual_reserve
            ul.notes = _reserve_notes
            ul.source_capital_module_id = _op_reserve_source_id
            ul.cost_category = "soft"
            session.add(ul)
            op_reserve_found = True
            break
    if not op_reserve_found and project_id and actual_reserve > ZERO:
        new_op = UseLine(
            project_id=project_id,
            source_capital_module_id=_op_reserve_source_id,
            label="Operating Reserve",
            phase="operation",
            amount=actual_reserve,
            timing_type="first_day",
            cost_category="soft",
            dev_fee_basis_bucket="operating_reserve",
            notes=_reserve_notes,
        )
        session.add(new_op)
        use_lines.append(new_op)

    # Operating Deficit Reserve writeback. Spec §3.2: gated on the presence of
    # a lease-up phase. ``_odr_amount`` was computed up front and folded into
    # ``total_uses`` for the principal solve; here we surface it as a UseLine
    # so it appears in the Sources & Uses and the cash-flow line items can key
    # off ``label == "Operating Deficit Reserve"`` in Slice 5's waterfall.
    _odr_notes = (
        f"Auto-computed: Σ max(OpEx − LUR, 0) over {lease_up_months} lease-up months"
        if lease_up_months > 0
        else "Auto-cleared: no lease-up phase in timeline"
    )
    await _write_odr_line(session, use_lines, project_id, _odr_amount, _odr_notes)

    # Merge Lease-Up Reserve into Interest Reserve: perm DS shortfall during lease-up
    # is pre-stabilization carry, same as construction IR.  Add to total_constr_io so
    # the single IR use line covers the full pre-stabilization reserve pool.
    total_constr_io += _lease_up_carry

    # Update or create construction interest use line (balance-only: not a cash outflow).
    # Label depends on carry type: IR → "Interest Reserve", CI → "Capitalized Construction Interest".
    # Collect ALL rows matching any known construction interest label, keep exactly one.
    _CONSTR_INT_LABELS = {
        "Capitalized Construction Interest",
        "Construction Interest Reserve",   # legacy
        "Interest Reserve",                # IR carry type
    }
    _constr_int_ct = (
        _bridge_io_carry_type.get("construction_loan")
        or _constr_int_perm_ct
        or "capitalized_interest"
    )
    _constr_int_label = (
        "Interest Reserve"
        if _constr_int_ct == "interest_reserve"
        else "Capitalized Construction Interest"
    )
    _constr_int_notes = (
        "Auto-computed: interest reserve pre-funded from loan proceeds (includes lease-up DS shortfall)."
        if _constr_int_ct == "interest_reserve"
        else "Auto-computed: IO capitalized into loan principal."
    )
    _constr_int_bucket = (
        "interest_reserve" if _constr_int_ct == "interest_reserve"
        else "capitalized_interest"
    )
    # Phase 2e1: tag the Construction IO reserve with the construction loan
    # module id when present; otherwise the perm module that carries the
    # construction-period interest (perm-only structures with IR/CI carry).
    _ci_source_id = _bridge_io_module.get("construction_loan") or (
        _constr_int_perm_module.id if _constr_int_perm_module else None
    )
    _ci_rows = [ul for ul in use_lines if getattr(ul, "label", "") in _CONSTR_INT_LABELS]
    if _ci_rows:
        _ci_keep = _ci_rows[0]
        _ci_keep.label = _constr_int_label
        _ci_keep.amount = total_constr_io
        _ci_keep.notes = _constr_int_notes
        _ci_keep.source_capital_module_id = _ci_source_id
        _ci_keep.cost_category = "soft"
        _ci_keep.dev_fee_basis_bucket = _constr_int_bucket
        session.add(_ci_keep)
        for _ci_dup in _ci_rows[1:]:
            await session.delete(_ci_dup)
            use_lines.remove(_ci_dup)
    elif project_id and total_constr_io > ZERO:
        new_ul = UseLine(
            project_id=project_id,
            source_capital_module_id=_ci_source_id,
            label=_constr_int_label,
            phase="construction",
            amount=total_constr_io,
            timing_type="first_day",
            cost_category="soft",
            dev_fee_basis_bucket=_constr_int_bucket,
            notes=_constr_int_notes,
        )
        session.add(new_ul)
        use_lines.append(new_ul)

    # Lease-Up Reserve is merged into Interest Reserve (total_constr_io += _lease_up_carry above).
    # Delete any stale LUR rows left from before this change.
    for ul in list(use_lines):
        if getattr(ul, "label", "") == "Lease-Up Reserve":
            await session.delete(ul)
            use_lines.remove(ul)

    # Construction DS Reserve: pre-fund debt service payments during construction/renovation.
    # Applies only to cash-paying carry types (io_only, pi); CI/IR have their own use line mechanisms.
    _cds_source_id = _constr_ds_source_module.id if _constr_ds_source_module else None
    cds_reserve_found = False
    for ul in use_lines:
        if getattr(ul, "label", "") == "Construction DS Reserve":
            if _constr_ds_reserve > ZERO:
                ul.amount = _constr_ds_reserve
                ul.notes = f"Auto-computed: debt service during {constr_months_total}-month construction funded from bond proceeds"
                ul.source_capital_module_id = _cds_source_id
                ul.cost_category = "soft"
                session.add(ul)
            else:
                await session.delete(ul)
                use_lines.remove(ul)
            cds_reserve_found = True
            break
    if not cds_reserve_found and project_id and _constr_ds_reserve > ZERO:
        new_cds = UseLine(
            project_id=project_id,
            source_capital_module_id=_cds_source_id,
            label="Construction DS Reserve",
            phase="construction",
            amount=_constr_ds_reserve,
            timing_type="first_day",
            cost_category="soft",
            dev_fee_basis_bucket="construction_ds_reserve",
            notes=f"Auto-computed: debt service during {constr_months_total}-month construction funded from bond proceeds",
        )
        session.add(new_cds)
        use_lines.append(new_cds)

    # Phase B: write interest use lines for pre_development_loan and acquisition_loan.
    # Label is carry-type-aware: IR → "…Interest Reserve", CI → "Capitalized … Interest".
    # construction_loan interest uses the existing block above.
    if debt_types_list and project_id:
        _BRIDGE_INT_LABEL_MAP = {
            # (funder_type, carry_type) → label
            ("pre_development_loan", "interest_reserve"):      "Pre-Development Interest Reserve",
            ("pre_development_loan", "capitalized_interest"):  "Capitalized Pre-Development Interest",
            ("acquisition_loan",     "interest_reserve"):      "Acquisition Interest Reserve",
            ("acquisition_loan",     "capitalized_interest"):  "Capitalized Acquisition Interest",
        }
        _BRIDGE_ALL_LABELS = {
            "Pre-Development Interest Reserve",
            "Capitalized Pre-Development Interest",
            "Acquisition Interest Reserve",
            "Capitalized Acquisition Interest",
        }
        for _bft in ("pre_development_loan", "acquisition_loan"):
            _bio_amt = _bridge_io.get(_bft, ZERO)
            _bft_ct  = _bridge_io_carry_type.get(_bft, "capitalized_interest")
            _blabel  = _BRIDGE_INT_LABEL_MAP.get((_bft, _bft_ct),
                           f"Capitalized {_bft.replace('_', ' ').title()} Interest")
            _bnotes  = (
                f"Auto-computed: interest reserve pre-funded from {_bft.replace('_', ' ')} proceeds."
                if _bft_ct == "interest_reserve"
                else f"Auto-computed: IO capitalized into {_bft.replace('_', ' ')} principal."
            )
            _bbucket = (
                "interest_reserve" if _bft_ct == "interest_reserve"
                else "capitalized_interest"
            )
            # Find any existing row with any known label for this loan type
            _bft_prefix = "Pre-Development" if "pre_dev" in _bft else "Acquisition"
            _existing_bio = next(
                (ul for ul in use_lines
                 if getattr(ul, "label", "") in _BRIDGE_ALL_LABELS
                 and _bft_prefix in getattr(ul, "label", "")),
                None,
            )
            if _existing_bio:
                if _bio_amt > ZERO:
                    _existing_bio.label  = _blabel
                    _existing_bio.amount = _bio_amt
                    _existing_bio.notes  = _bnotes
                    _existing_bio.source_capital_module_id = _bridge_io_module.get(_bft)
                    _existing_bio.cost_category = "soft"
                    _existing_bio.dev_fee_basis_bucket = _bbucket
                    session.add(_existing_bio)
                else:
                    await session.delete(_existing_bio)
                    use_lines.remove(_existing_bio)
            elif _bio_amt > ZERO:
                _new_io_ul = UseLine(
                    project_id=project_id,
                    source_capital_module_id=_bridge_io_module.get(_bft),
                    label=_blabel,
                    phase="construction",
                    amount=_bio_amt,
                    timing_type="first_day",
                    cost_category="soft",
                    dev_fee_basis_bucket=_bbucket,
                    notes=_bnotes,
                )
                session.add(_new_io_ul)
                use_lines.append(_new_io_ul)

    # ── Write Total Finance Costs Use lines (one per CapitalModule) ─────────────
    # All auto-sized modules now have final principals.  Write/update one row per
    # module labeled "{module.label} — Total Finance Costs", carrying
    # is_auto_finance_cost=True so a later user edit (which flips the flag to
    # False via the form handler) is respected on the next compute.
    # A prior compute's auto-FC row becomes orphaned when its parent CapitalModule
    # is deleted/replaced (e.g. a bond-consolidation one-shot) without updating
    # source_capital_module_id. The match-by-module-id lookup below can never
    # find these, so the engine writes a fresh row for the surviving module and
    # the orphan lingers forever as a duplicate Uses line. Purge them here so
    # every compute self-heals regardless of what mutated the capital stack.
    if project_id:
        _live_cm_ids = [getattr(m, "id", None) for m in capital_modules if getattr(m, "id", None) is not None]
        _orphan_fc_filter = UseLine.source_capital_module_id.is_(None)
        if _live_cm_ids:
            _orphan_fc_filter = or_(_orphan_fc_filter, UseLine.source_capital_module_id.notin_(_live_cm_ids))
        await session.execute(
            delete(UseLine).where(
                UseLine.project_id == project_id,
                UseLine.is_auto_finance_cost == True,  # noqa: E712
                _orphan_fc_filter,
            )
        )

    # Stale OID rows: parent Source deleted, or its issue price is back at par.
    if project_id:
        _oid_keep = {
            getattr(_v["module"], "id", None)
            for _v in _cc_data.values() if _v.get("oid", ZERO) != ZERO
        }
        for _ul_oid in list(use_lines):
            if not _is_issue_price_label(getattr(_ul_oid, "label", "")):
                continue
            if getattr(_ul_oid, "source_capital_module_id", None) in _oid_keep:
                continue
            use_lines.remove(_ul_oid)
            if getattr(_ul_oid, "id", None) is not None:
                await session.execute(delete(UseLine).where(UseLine.id == _ul_oid.id))

    _diag(f"CC-WRITEBACK guard: _cc_data={bool(_cc_data)} project_id={project_id} -> enter={bool(_cc_data and project_id)}")
    if _cc_data and project_id:
        for _cc_obj in _cc_data.values():
            _ccm_ref  = _cc_obj["module"]
            _fc_rate = _cc_obj["pct"]  # per-module rate (already resolved at sizing pass)
            _ccm_ft   = _loan_subtype_from_module(_ccm_ref)
            _ccm_lbl  = getattr(_ccm_ref, "label", "") or _ccm_ft.replace("_", " ").title()
            _ccm_p    = Decimal(str((_ccm_ref.source or {}).get("amount") or 0))
            _ccm_aps  = getattr(_ccm_ref, "active_phase_start", None) or ""
            # Auto-FC UseLine timing inherits from the parent Source: copy the
            # active_from_milestone_id FK + phase string straight off the
            # CapitalModule.  UI locks Active From for auto-FC rows so the two
            # stay in sync (see model_builder_line_form.html + ui.py handler).
            # Refi-specific finance costs are still handled by the refi event
            # below (this block runs at origination only).
            _ccm_phase = _APS_TO_USE_PHASE.get(_ccm_aps, "acquisition")
            _ccm_from_ms_id = getattr(_ccm_ref, "active_from_milestone_id", None)

            _cc_full_lbl = f"{_ccm_lbl} — Total Finance Costs"
            # Match the existing FC row by module link + (auto-flag OR label
            # suffix).  Matching by exact label alone breaks when the user
            # edits the label on the override — engine then creates a duplicate.
            _ccm_id = getattr(_ccm_ref, "id", None)
            _cc_exist = next(
                (
                    ul for ul in use_lines
                    if getattr(ul, "source_capital_module_id", None) == _ccm_id
                    and (
                        getattr(ul, "is_auto_finance_cost", False)
                        or (getattr(ul, "label", "") or "").endswith(" — Total Finance Costs")
                    )
                ),
                None,
            )
            await _write_oid_use_line(
                session, use_lines, project_id, _ccm_ref, _ccm_p,
                _cc_obj.get("oid", ZERO), _ccm_phase, _ccm_from_ms_id,
            )
            # User override — flag turned off → leave untouched.
            if _cc_obj.get("fc_overridden") or (
                _cc_exist is not None and not getattr(_cc_exist, "is_auto_finance_cost", False)
            ):
                continue

            _cc_amt = _q(_ccm_p * (_fc_rate - _cc_obj.get("oid", ZERO)))
            _diag(f"  CC write label={_cc_full_lbl!r} _ccm_p={_ccm_p} pct={_fc_rate} -> amt={_cc_amt} exist_id={getattr(_cc_exist,'id',None) if _cc_exist else None}")

            _cc_cat = "acquisition" if _ccm_ft == "acquisition_loan" else "soft"
            # Auto-FC UseLine inherits active_from_milestone_id from the parent
            # module so the row's Active From milestone mirrors the Source.
            # Locked on the UI (see model_builder_line_form.html + ui.py
            # form handler) so the user cannot drift the two apart.
            if _cc_exist is not None:
                _cc_exist.amount = _cc_amt
                _cc_exist.phase  = _ccm_phase
                _cc_exist.active_from_milestone_id = _ccm_from_ms_id
                _cc_exist.source_capital_module_id = getattr(_ccm_ref, "id", None)
                _cc_exist.cost_category = _cc_cat
                _cc_exist.is_auto_finance_cost = True
                _cc_exist.dev_fee_basis_bucket = "total_finance_costs"
                session.add(_cc_exist)
                # Remove wizard-generated $0 itemized stubs now superseded by the TFC row.
                await session.execute(
                    delete(UseLine).where(
                        UseLine.project_id == project_id,
                        UseLine.is_auto_finance_cost == False,  # noqa: E712
                        UseLine.amount == ZERO,
                        UseLine.label.startswith(f"{_ccm_lbl} — "),
                        UseLine.label != _cc_full_lbl,
                    )
                )
            elif _cc_amt > ZERO:
                _new_cc_ul = UseLine(
                    project_id=project_id,
                    source_capital_module_id=getattr(_ccm_ref, "id", None),
                    label=_cc_full_lbl,
                    phase=_ccm_phase,
                    active_from_milestone_id=_ccm_from_ms_id,
                    amount=_cc_amt,
                    timing_type="first_day",
                    cost_category=_cc_cat,
                    is_auto_finance_cost=True,
                    dev_fee_basis_bucket="total_finance_costs",
                    notes="Auto-computed — edit any field to disable; delete to reset.",
                )
                session.add(_new_cc_ul)
                use_lines.append(_new_cc_ul)
                # Remove wizard-generated $0 itemized stubs now superseded by the TFC row.
                await session.execute(
                    delete(UseLine).where(
                        UseLine.project_id == project_id,
                        UseLine.is_auto_finance_cost == False,  # noqa: E712
                        UseLine.amount == ZERO,
                        UseLine.label.startswith(f"{_ccm_lbl} — "),
                        UseLine.label != _cc_full_lbl,
                    )
                )

    # Each loan's own reserve fund on its freshly sized amount (FOLLOWUPS
    # 290), so the loans that fill the gap below and equity see it.
    await _write_reserve_fund_lines(session, capital_modules, use_lines, project_id, phases)
    # And a converting loan's fees for its pre-funded months (area 10).
    await _write_prefunded_fee_lines(session, capital_modules, use_lines, project_id, phases)
    # And the rate cap a variable-rate loan buys (slice 10).
    await _write_rate_cap_lines(session, capital_modules, use_lines, project_id)

    # Bonds issued in full at closing (a loan marked reserve_returned_at_payoff):
    # the lease-up reserve also holds the loan payments rent cannot cover in
    # the months interest is no longer paid from the budget. The loans with
    # payments are sized by now; the loans that fill the gap come next.
    if lease_up_months > 0 and _reserve_holding_loan(capital_modules) is not None:
        _odr_with_loans = _odr_pool(
            streams, expense_lines, inputs, lease_up_months,
            _lease_up_loan_payments(capital_modules, phases, _milestone_month_map),
        )
        if _odr_with_loans > _odr_amount:
            await _write_odr_line(
                session, use_lines, project_id, _odr_with_loans,
                f"Auto-computed: Σ max(OpEx + loan payments − LUR, 0) over {lease_up_months} "
                "lease-up months (bonds issued at closing)",
            )

    # A junior loan paid from leftover cash that the engine sizes takes what
    # the costs still need after every other source, ahead of equity
    # (FOLLOWUPS 285). Every Use above is final by now.
    _size_gap_juniors(capital_modules, use_lines)
    # A reserve fund on a gap-filling junior is measured on its own amount,
    # which in turn has to raise the fund: settle the pair here (each round
    # closes the difference by the fund's fraction of the loan).
    if any(_is_gap_junior(m) and _read_reserve_fund(m.source) is not None for m in capital_modules):
        for _round in range(8):
            before = [_to_decimal((m.source or {}).get("amount") or 0)
                      for m in capital_modules if _is_gap_junior(m)]
            await _write_reserve_fund_lines(session, capital_modules, use_lines, project_id, phases)
            _size_gap_juniors(capital_modules, use_lines)
            after = [_to_decimal((m.source or {}).get("amount") or 0)
                     for m in capital_modules if _is_gap_junior(m)]
            if all(abs(a - b) <= ONE for a, b in zip(after, before)):
                break
        await _write_reserve_fund_lines(session, capital_modules, use_lines, project_id, phases)

    # ── Equity auto-size pass ─────────────────────────────────────────────────
    # After all debt is sized, set equity auto-sized modules to fill any remaining
    # gap. In stack_position order: first equity gets the remainder, rest get $0.
    # Grants are excluded — resolve_grant_caps already set their amounts.
    _equity_auto = [
        m for m in capital_modules
        if (m.source or {}).get("auto_size")
        and str(getattr(m, "vehicle_type", None) or "").replace("VehicleType.", "") == "equity"
    ]
    if _equity_auto:
        # Equity gap-fill needs the FULL use-line total (including Operating
        # Reserve and other balance-only labels excluded from the debt sizer's
        # `total_uses`). Those rows appear in the Sources=Uses display; equity
        # must cover whatever debt did not. The debt sizer excludes them because
        # they're algebraically folded into the debt principal — so `_eq_covered`
        # already includes the reserve inside the debt amount, and using the
        # reserve-inclusive total here produces the correct zero remainder when
        # debt covers everything, and the correct positive remainder otherwise.
        _eq_total_uses = sum(
            (_to_decimal(ul.amount) for ul in use_lines
             if str(getattr(ul.phase, "value", ul.phase)) != "exit"),
            ZERO,
        )
        # A bridge loan the permanent loan pays off is not a source of its
        # own: the permanent loan already sized to cover the costs it
        # funded. Counted here, equity came up short by the bridge's amount
        # against the Sources total (which leaves bridges out, as does
        # equity_required above).
        _eq_covered = sum(
            _to_decimal((_cm.source or {}).get("amount") or 0)
            for _cm in capital_modules
            if _cm not in _equity_auto and (_cm.source or {}).get("amount")
            and not (_cm.source or {}).get("is_bridge")
        )
        _eq_remaining = max(ZERO, _eq_total_uses - _eq_covered)
        _eq_sorted = sorted(_equity_auto, key=lambda m: (m.stack_position or 999, m.id or 0))
        for _i, _eq_m in enumerate(_eq_sorted):
            _eq_src = dict(_eq_m.source or {})
            _eq_src["amount"] = str(_whole_dollar(_eq_remaining if _i == 0 else ZERO))
            _eq_m.source = _eq_src
        _diag(f"equity auto-size pass: remaining={_eq_remaining} modules={[m.id for m in _eq_sorted]}")

    await session.flush()


def _monthly_pmt(principal: Decimal, rate_pct: float | None, amort_years: int = 30) -> Decimal:
    """P&I monthly payment via standard amortization formula."""
    if not rate_pct:
        return ZERO
    monthly_rate = Decimal(str(rate_pct)) / HUNDRED / Decimal("12")
    if monthly_rate == ZERO:
        return _q(principal / Decimal(amort_years * 12))
    n = amort_years * 12
    factor = (ONE + monthly_rate) ** n
    return _q(principal * monthly_rate * factor / (factor - ONE))


def _sum_fixed_debt_ds_annual(capital_modules: list) -> Decimal:
    """Annual P&I on every fixed (non-auto-sized) debt module in the stack.

    Auto-debt DSCR cap must apply to NOI net of this total — otherwise the
    engine sizes each auto loan as if it were the only debt, and combined-
    stack DSCR silently breaches the floor.
    """
    total = ZERO
    for m in capital_modules:
        if not _is_debt_cm(m):
            continue
        src = m.source or {}
        if src.get("auto_size"):
            continue
        if src.get("counts_in_coverage") is False:
            continue  # e.g. a junior seller note left out of the senior test
        if _leftover_cash_terms(src) is not None:
            continue  # no scheduled payments to cover
        amt = _to_decimal(src.get("amount") or 0)
        if amt <= ZERO:
            continue
        rate, amort = _op_phase_rate_and_amort(m.carry or {}, src)
        if not rate:
            continue
        total += _q(amt * _fee_factor(m)) * Decimal("12")  # fees that count
        _cf = _custom_ds_factor(m)
        if _cf is not None:
            total += _q(amt * _cf) * Decimal("12")
            continue
        total += _monthly_pmt(amt, rate, amort) * Decimal("12")
    return total


def _monthly_io(principal: Decimal, rate_pct: float | None) -> Decimal:
    """Interest-only monthly payment."""
    if not rate_pct:
        return ZERO
    return _q(principal * Decimal(str(rate_pct)) / HUNDRED / Decimal("12"))


def _balloon_balance(
    principal: Decimal,
    rate_pct: float | None,
    amort_years: int,
    months_elapsed: int,
    io_months: int = 0,
) -> Decimal:
    """Remaining loan balance after *months_elapsed* of payments.

    Handles IO-then-amortizing: the first *io_months* are interest-only
    (balance stays at principal), then amortization begins.  Uses the
    standard FV-of-annuity formula:

        balance = principal × (1+r)^n_amort − pmt × [(1+r)^n_amort − 1] / r

    where n_amort = months_elapsed − io_months (clamped ≥ 0).
    Returns the original principal if no rate or no amortization.
    """
    if principal <= ZERO:
        return ZERO
    if not rate_pct or amort_years <= 0:
        return principal  # no amortization → full balance outstanding
    monthly_rate = Decimal(str(rate_pct)) / HUNDRED / Decimal("12")
    if monthly_rate == ZERO:
        # Zero-rate amortization: straight-line paydown
        total_months = amort_years * 12
        amort_months_paid = max(0, months_elapsed - io_months)
        remaining = principal - _q(principal * Decimal(amort_months_paid) / Decimal(total_months))
        return _q(max(remaining, ZERO))
    n_amort = max(0, months_elapsed - io_months)
    if n_amort == 0:
        return principal  # still in IO period
    if n_amort >= amort_years * 12:
        return ZERO  # fully amortized — sweep residual to exact $0
    pmt = _monthly_pmt(principal, rate_pct, amort_years)
    factor = (ONE + monthly_rate) ** n_amort
    balance = _q(principal * factor - pmt * (factor - ONE) / monthly_rate)
    return _q(max(balance, ZERO))


def _sum_debt_service(
    modules: list,
    is_construction: bool,
    exclude_ids: set | None = None,
) -> Decimal:
    """Compute total monthly debt service for construction or operation phase."""
    total = ZERO
    for m in modules:
        if exclude_ids and getattr(m, "id", None) in exclude_ids:
            continue
        if not _is_debt_cm(m):
            continue
        carry = m.carry or {}
        ct = _carry_type_for_phase(carry, is_construction)
        source = m.source or {}
        if _leftover_cash_terms(source) is not None:
            continue  # paid from leftover cash, not on a schedule
        amount = source.get("amount")
        if not amount:
            continue
        principal = Decimal(str(amount))
        # Rate may be in source["interest_rate_pct"] or flat carry["io_rate_pct"]
        rate_pct = source.get("interest_rate_pct") or carry.get("io_rate_pct")
        if ct in ("interest_reserve", "capitalized_interest"):
            continue  # no periodic DS — IR pre-funded; CI accrues to balance
        elif ct == "io_only":
            # True IO — periodic cash payments, balance stays flat
            carry_phase = _get_phase_carry(carry, "construction" if is_construction else "operation")
            phase_rate = carry_phase.get("io_rate_pct") if carry_phase else None
            total += _monthly_io(principal, phase_rate or rate_pct)
        elif ct == "pi":
            carry_phase = _get_phase_carry(carry, "operation")
            amort_years = int(
                (carry_phase or {}).get("amort_term_years")
                or source.get("amort_term_years")
                or 30
            )
            phase_rate = (carry_phase or {}).get("io_rate_pct") if carry_phase else None
            total += _monthly_pmt(principal, phase_rate or rate_pct, amort_years)
        # ct == "none" → zero contribution (falls through)
    return total


def _compute_period(
    *,
    deal_model_id: UUID,
    period: int,
    phase: PhaseSpec,
    month_index: int,
    inputs: OperationalInputs,
    streams: list[IncomeStream],
    expense_lines: list[OperatingExpenseLine],
    use_lines: list[UseLine] | None = None,
    stabilized_noi_monthly: Decimal | None,
    construction_debt_monthly: Decimal = ZERO,
    operation_debt_monthly: Decimal = ZERO,
    schedule_debt_monthly: Decimal = ZERO,
    loan_fees: Any = (),
    income_mode: str = "revenue_opex",
    first_stab_period: int = 0,
    project_id: UUID | None = None,
    use_line_phase_overrides: dict | None = None,
    use_line_spread_months: dict | None = None,
    use_line_spread_last_phase: dict | None = None,
    ir_lease_up_interest: Decimal = ZERO,
    affordable: Any = None,
) -> dict[str, Any]:
    gross_revenue = ZERO
    vacancy_loss = ZERO
    effective_gross_income = ZERO
    operating_expenses = ZERO
    capex_reserve = ZERO
    debt_service = (
        ZERO
        # The closing month pays no loan: the first payment is a month after
        # closing (FOLLOWUPS 324 ruling 1). Scheduled loans start their
        # calendar the month after (_loan_start_abs_month).
        if phase.period_type == PeriodType.acquisition
        else construction_debt_monthly
        if phase.period_type in _CONSTRUCTION_PERIOD_TYPES
        else operation_debt_monthly
    ) + schedule_debt_monthly
    capital_inflow = ZERO
    capital_outflow = ZERO
    line_items: list[CashFlowLineItem] = []

    _is_operational_phase = phase.period_type in {PeriodType.lease_up, PeriodType.stabilized}

    if income_mode == "noi" and _is_operational_phase:
        # NOI mode: the `noi_stabilized_input` is "NOI at first stabilized
        # month" (the underwriting convention). Escalation anchors at
        # first_stab_period so:
        #   - First stab month (period == first_stab_period): esc_factor = 1.0
        #   - Year 2 of stab (period = first_stab + 12): esc_factor = (1+r)
        #   - Lease-up phase: escalation is clamped at 1.0 so it doesn't
        #     exceed the stabilized value (simplification — lease-up NOI
        #     isn't modeled separately in NOI mode)
        # This prevents DSCR drift in dscr_capped / dual_constraint sizing
        # because the NOI used for sizing (raw input) == NOI shown at first
        # stabilized month.
        _noi_annual = _to_decimal(inputs.noi_stabilized_input) if inputs.noi_stabilized_input else ZERO
        for _el_noi in (expense_lines or []):
            if getattr(_el_noi, "label", "") == "Gap Adjustment — NOI":
                _noi_annual += _to_decimal(getattr(_el_noi, "annual_amount", 0) or 0)
                break
        _esc_rate = _to_decimal(inputs.noi_escalation_rate_pct) if inputs.noi_escalation_rate_pct else Decimal("3")
        _esc_period = max(0, period - first_stab_period)
        _esc_factor = _growth_factor(_esc_rate, _esc_period)
        _noi_monthly = _q(_noi_annual / Decimal("12") * _esc_factor)
        gross_revenue = _noi_monthly
        vacancy_loss = ZERO
        effective_gross_income = _noi_monthly
        operating_expenses = ZERO
        # Zero-initialize variables only assigned in the else branch so unconditional
        # code below (legacy scalar loop, capex reserve) doesn't raise UnboundLocalError.
        units_operating = ZERO
        expense_growth = ONE
        property_tax = insurance = operating_expense = management_fee = carrying_cost = ZERO
        line_items.append(
            CashFlowLineItem(
                scenario_id=deal_model_id,
                period=period,
                category=LineItemCategory.income,
                label="NOI (Stabilized)",
                base_amount=_q(_noi_annual / Decimal("12")),
                adjustments=_json_ready({
                    "phase": phase.period_type.value,
                    "escalation_factor": _esc_factor,
                    "income_mode": "noi",
                }),
                net_amount=_noi_monthly,
            )
        )
    else:
        for stream in streams:
            base_amount = _stream_base_amount(stream)
            escalation_factor = _growth_factor(stream.escalation_rate_pct_annual, _growth_months(period))

            active = _is_stream_active(stream, phase.period_type)
            if active:
                # LTL catchup: accelerated escalation up to cap, then normal
                _catchup_target = _to_decimal(getattr(stream, "catchup_target_rent", None))
                if _catchup_target > ZERO and base_amount > ZERO:
                    # Simulate year-by-year catchup from base to target
                    _cap = LTL_CATCHUP_CAP_PCT / HUNDRED
                    _normal_rate = _percent(stream.escalation_rate_pct_annual)
                    _current = base_amount
                    _years = _growth_months(period) // 12
                    _month_in_year = _growth_months(period) % 12
                    for _yr in range(_years):
                        if _current < _catchup_target:
                            _increase = min(
                                _catchup_target - _current,
                                _current * _cap,
                            )
                            _current = _q(_current + _increase)
                        else:
                            _current = _q(_current * (ONE + _normal_rate))
                    # Partial year: interpolate
                    if _month_in_year > 0:
                        if _current < _catchup_target:
                            _yr_increase = min(
                                _catchup_target - _current,
                                _current * _cap,
                            )
                            _current = _q(_current + _yr_increase * Decimal(_month_in_year) / Decimal("12"))
                        else:
                            _current = _q(_current * (ONE + _normal_rate) ** (Decimal(_month_in_year) / Decimal("12")))
                    escalated_amount = _current
                else:
                    escalated_amount = _q(base_amount * escalation_factor)
                # Renovation absorption: two modes
                # 1. Discrete capture schedule (PropRise-style): [{year: 1, capture_pct: 0}, ...]
                # 2. Continuous linear ramp: renovation_absorption_rate scales 0→100%
                _capture_sched = getattr(stream, "renovation_capture_schedule", None)
                _reno_abs = _to_decimal(getattr(stream, "renovation_absorption_rate", None))
                if _capture_sched and phase.period_type in {
                    PeriodType.minor_renovation, PeriodType.major_renovation,
                    PeriodType.construction, PeriodType.conversion,
                    PeriodType.lease_up, PeriodType.stabilized,
                }:
                    # Discrete: look up capture_pct for the current year (1-indexed)
                    _current_year = _growth_months(period) // 12 + 1  # yearly_cash.year_index
                    _cap_pct = Decimal("100")  # default to full capture
                    for entry in _capture_sched:
                        if int(entry.get("year", 0)) == _current_year:
                            _cap_pct = Decimal(str(entry.get("capture_pct", 100)))
                            break
                    escalated_amount = _q(escalated_amount * _cap_pct / HUNDRED)
                elif _reno_abs > ZERO and phase.period_type in {
                    PeriodType.minor_renovation, PeriodType.major_renovation,
                    PeriodType.construction, PeriodType.conversion,
                    PeriodType.lease_up,
                }:
                    _reno_months = int(inputs.renovation_months or inputs.construction_months or 0)
                    _lu_months = int(inputs.lease_up_months or 0)
                    _total_abs = _reno_months + _lu_months
                    if _total_abs > 0:
                        _abs_frac = _q(Decimal(min(period + 1, _total_abs)) / Decimal(_total_abs))
                        _abs_frac = _clamp(_abs_frac, ZERO, ONE)
                        escalated_amount = _q(escalated_amount * _abs_frac)
                _aff_cap = None
                if affordable is not None:
                    escalated_amount, _aff_cap = _affordable_rent(
                        affordable, stream, period, escalated_amount)
                occupancy_pct = _stream_occupancy_pct(stream, phase, month_index, inputs)
                after_vacancy = _q(escalated_amount * occupancy_pct)
                vacancy = _q(escalated_amount - after_vacancy)
                # Bad debt and concessions: % of GPR, but capped so EGI stays >= 0.
                # When combined deductions exceed collected rent (e.g. full vacancy),
                # scale both down proportionally so net_income floors at zero and the
                # accounting identity (net + vacancy + bad_debt + concessions == GPR) holds.
                bad_debt_pct = _percent(getattr(stream, "bad_debt_pct", None))
                concessions_pct = _percent(getattr(stream, "concessions_pct", None))
                bad_debt = _q(escalated_amount * bad_debt_pct)
                concessions = _q(escalated_amount * concessions_pct)
                _total_deductions = bad_debt + concessions
                if _total_deductions > after_vacancy and _total_deductions > ZERO:
                    _scale = after_vacancy / _total_deductions
                    bad_debt = _q(bad_debt * _scale)
                    concessions = after_vacancy - bad_debt
                net_income = _q(after_vacancy - bad_debt - concessions)
                if _aff_cap and _aff_cap.get("capped") and escalated_amount > ZERO:
                    # What the cap cost in collected rent (the same vacancy,
                    # bad debt and concessions apply to the rent given up).
                    _aff_cap["net_rent_given_up"] = float(_q(
                        Decimal(str(_aff_cap["rent_given_up"])) * net_income / escalated_amount))
            else:
                _aff_cap = None
                escalated_amount = ZERO
                occupancy_pct = ZERO
                net_income = ZERO
                vacancy = ZERO
                bad_debt = ZERO
                concessions = ZERO
                bad_debt_pct = ZERO
                concessions_pct = ZERO

            gross_revenue += escalated_amount
            vacancy_loss += vacancy
            effective_gross_income += net_income

            line_items.append(
                CashFlowLineItem(
                    scenario_id=deal_model_id,
                    period=period,
                    income_stream_id=stream.id,
                    category=LineItemCategory.income,
                    label=stream.label,
                    base_amount=_q(base_amount),
                    adjustments=_json_ready(
                        {
                            "phase": phase.period_type.value,
                            "active": active,
                            "units": stream.unit_count or 0,
                            "occupancy_pct": occupancy_pct * HUNDRED,
                            "escalation_factor": escalation_factor,
                            "vacancy_loss": vacancy,
                            "bad_debt": bad_debt,
                            "concessions": concessions,
                            "bad_debt_pct": bad_debt_pct * HUNDRED,
                            "concessions_pct": concessions_pct * HUNDRED,
                            **({"affordable": _aff_cap} if _aff_cap else {}),
                        }
                    ),
                    net_amount=net_income,
                )
            )

        expense_growth = _growth_factor(inputs.expense_growth_rate_pct_annual, _growth_months(period))
        units_operating = _operating_unit_count(inputs, phase.period_type)

        property_tax = _monthly_expense(inputs.property_tax_annual, expense_growth)
        _tax_exempt = affordable is not None and affordable.exempt_at(period)
        if _tax_exempt:
            property_tax = _q(property_tax * affordable.taxable_share)
        insurance = _monthly_expense(inputs.insurance_annual, expense_growth)
        operating_expense = (
            _q((_to_decimal(inputs.opex_per_unit_annual) * units_operating / Decimal("12")) * expense_growth)
            if _phase_is_operational(phase.period_type)
            else ZERO
        )
        itemized_operating_expense = ZERO
        for expense_line in expense_lines:
            line_growth = _growth_factor(expense_line.escalation_rate_pct_annual, _growth_months(period))
            line_active = _is_expense_line_active(expense_line, phase.period_type)
            if line_active and is_percent_of_income(expense_line):
                # A share of this month's income: it already carries the
                # rent's own growth and lease-up.
                line_growth = lease_up_scale = ONE
                line_base = line_amount = _q(
                    max(effective_gross_income, ZERO) * _percent(expense_line.per_value))
            elif line_active:
                line_base = _monthly_expense(expense_line.annual_amount, line_growth)
                # During lease-up, scale occupancy-sensitive lines by the same ramp used for revenue
                lease_up_scale = ONE
                if phase.period_type == PeriodType.lease_up and expense_line.scale_with_lease_up:
                    floor_pct = _percent(expense_line.lease_up_floor_pct, default=ZERO)
                    # NULL → 0% to match the wizard slider default; see
                    # comment on _odr_pool's initial_occ for the rationale.
                    initial_occ = _percent(inputs.initial_occupancy_pct, default=ZERO)
                    stabilized_occ = Decimal("0.95")  # default stabilized occupancy
                    # Use the shared lease-up ramp helper so OpEx tracks
                    # whichever curve (linear / s_curve) the wizard slider
                    # picked. Same helper is used by _stream_occupancy_pct
                    # on the revenue side and by _odr_pool when sizing the
                    # Operating Deficit Reserve.
                    ramp_occ = lease_up_ramp_occupancy(
                        initial_occ=initial_occ,
                        stabilized_occ=stabilized_occ,
                        month_index=month_index,
                        months=phase.months,
                        curve=str(getattr(inputs, "lease_up_curve", None) or "linear"),
                        steepness=getattr(inputs, "lease_up_curve_steepness", None),
                    )
                    lease_up_scale = _clamp(ramp_occ, floor_pct, ONE)
                line_amount = _q(line_base * lease_up_scale)
            else:
                line_base = ZERO
                line_amount = ZERO
                lease_up_scale = ZERO
            _line_tax_share = None
            _line_tax_saved = ZERO
            if _tax_exempt and line_amount and is_property_tax_label(expense_line.label):
                _line_tax_share = affordable.taxable_share
                _before = line_amount
                line_amount = _q(line_amount * _line_tax_share)
                _line_tax_saved = _before - line_amount
            itemized_operating_expense += line_amount
            line_items.append(
                _expense_line_item(
                    deal_model_id,
                    period,
                    LineItemCategory.expense,
                    expense_line.label,
                    line_amount,
                    {
                        "phase": phase.period_type.value,
                        "active": line_active,
                        "annual_amount": expense_line.annual_amount,
                        "escalation_factor": line_growth,
                        "lease_up_scale": float(lease_up_scale) if phase.period_type == PeriodType.lease_up else None,
                        "expense_line_id": str(expense_line.id),
                        **({"pct_of_income": expense_line.per_value}
                           if is_percent_of_income(expense_line) else {}),
                        **({"taxable_share": float(_line_tax_share),
                            "tax_exempt_amount": float(_line_tax_saved)}
                           if _line_tax_share is not None else {}),
                    },
                )
            )
        # RAMP water/sewer credit on the affordable floor area (FOLLOWUPS 273).
        if _tax_exempt and _phase_is_operational(phase.period_type):
            _ramp = _q(affordable.ramp_annual() / Decimal("12") * expense_growth)
            if _ramp > ZERO:
                itemized_operating_expense -= _ramp
                line_items.append(_expense_line_item(
                    deal_model_id, period, LineItemCategory.expense,
                    "RAMP Water/Sewer Credit", -_ramp,
                    {"phase": phase.period_type.value, "detail": "ramp_credit",
                     "low_income_share_pct": float(affordable.low_income_share * HUNDRED),
                     "water_pct": float(affordable.ramp_water_pct),
                     "sewer_pct": float(affordable.ramp_sewer_pct)},
                ))
        management_fee = _q(effective_gross_income * _percent(inputs.mgmt_fee_pct))
        carrying_cost = (
            _q(_to_decimal(inputs.purchase_price) * _percent(inputs.carrying_cost_pct_annual) / Decimal("12"))
            if phase.period_type
            in {
                PeriodType.hold,
                PeriodType.pre_construction,
                PeriodType.minor_renovation,
                PeriodType.major_renovation,
                PeriodType.conversion,
                PeriodType.construction,
                PeriodType.lease_up,
            }
            else ZERO
        )

        operating_expenses += (
            property_tax
            + insurance
            + operating_expense
            + itemized_operating_expense
            + management_fee
            + carrying_cost
        )

        # Legacy scalar fields (property_tax_annual, insurance_annual, opex_per_unit_annual,
        # mgmt_fee_pct, carrying_cost_pct_annual on OperationalInputs) are superseded by
        # OperatingExpenseLine rows. Only write line items when non-zero to avoid duplicates
        # and noise on deals that have migrated to line-item OpEx.
        for _lbl, _amt, _meta in [
            ("Property Tax",       property_tax,     {"phase": phase.period_type.value, "annual_amount": inputs.property_tax_annual or ZERO}),
            ("Insurance",          insurance,         {"phase": phase.period_type.value, "annual_amount": inputs.insurance_annual or ZERO}),
            ("Operating Expenses", operating_expense, {"phase": phase.period_type.value, "units": units_operating}),
            ("Management Fee",     management_fee,    {"phase": phase.period_type.value, "mgmt_fee_pct": inputs.mgmt_fee_pct or ZERO}),
            ("Carrying Cost",      carrying_cost,     {"phase": phase.period_type.value, "carrying_cost_pct_annual": inputs.carrying_cost_pct_annual or ZERO}),
        ]:
            if _amt > ZERO:
                line_items.append(_expense_line_item(deal_model_id, period, LineItemCategory.expense, _lbl, _amt, _meta))

    if phase.period_type in {PeriodType.lease_up, PeriodType.stabilized, PeriodType.exit}:
        capex_reserve = _q(
            (_to_decimal(inputs.capex_reserve_per_unit_annual) * units_operating / Decimal("12"))
            * expense_growth
        )
        line_items.append(
            _expense_line_item(
                deal_model_id,
                period,
                LineItemCategory.capex_reserve,
                "Capex Reserve",
                capex_reserve,
                {"phase": phase.period_type.value, "units": units_operating},
            )
        )

    capital_events = _phase_capital_events(
        phase=phase,
        inputs=inputs,
        month_index=month_index,
        deal_model_id=deal_model_id,
        period=period,
        stabilized_noi_monthly=stabilized_noi_monthly,
        has_use_lines=bool(use_lines),
        income_mode=income_mode,
        first_stab_period=first_stab_period,
    )
    for item in capital_events:
        line_items.append(item)
        direction = (item.adjustments or {}).get("direction")
        if direction == "inflow":
            capital_inflow += _to_decimal(item.net_amount)
        else:
            capital_outflow += _to_decimal(item.net_amount)

    # UseLine outflows: first_day fires at month_index==0; spread fires every month.
    # Balance-only lines (Operating Reserve, Capitalized Construction Interest) are excluded —
    # their costs are already captured via cash balance residual and debt_service respectively.
    if use_lines:
        for ul in use_lines:
            if getattr(ul, "label", "") in _BALANCE_ONLY_LABELS:
                continue
            # Phase B: prefer milestone FK override; fall back to phase string
            period_types = (
                (use_line_phase_overrides or {}).get(ul.id)
                or _USE_LINE_PHASE_MAP.get(
                    str(getattr(ul, "phase", "") or "").replace("UseLinePhase.", ""),
                    set(),
                )
            )
            if phase.period_type not in period_types:
                continue
            total_amount = _to_decimal(ul.amount)
            if total_amount == ZERO:
                continue
            ul_timing = str(getattr(ul, "timing_type", "first_day")).replace("UseLineTiming.", "")
            if ul_timing in ("spread", "spread_across_range"):
                total_n_override = (use_line_spread_months or {}).get(ul.id)
                if total_n_override:
                    # Multi-phase spread: divide by total months across all active phases
                    monthly_amount = _q(total_amount / Decimal(str(total_n_override)))
                    last_info = (use_line_spread_last_phase or {}).get(ul.id)
                    if (last_info and phase.period_type == last_info[0]
                            and month_index == last_info[1] - 1):
                        monthly_amount = total_amount - _q(monthly_amount * Decimal(str(total_n_override - 1)))
                else:
                    # Single-phase: divide by current phase months (legacy behaviour)
                    monthly_amount = _q(total_amount / Decimal(str(max(phase.months, 1))))
                    if month_index == phase.months - 1:
                        monthly_amount = total_amount - _q(monthly_amount * Decimal(str(phase.months - 1)))
                amount = monthly_amount
            else:
                # first_day / lump_sum: lump on month 0 only
                if month_index != 0:
                    continue
                amount = total_amount
            line_items.append(
                _expense_line_item(
                    deal_model_id, period,
                    LineItemCategory.capital_event,
                    ul.label,
                    amount,
                    {"phase": phase.period_type.value, "direction": "outflow",
                     "timing": ul_timing, "use_line_id": str(ul.id)},
                )
            )
            capital_outflow += amount

    line_items.append(
        _expense_line_item(
            deal_model_id,
            period,
            LineItemCategory.debt_service,
            DEBT_SERVICE_LINE_LABEL,
            debt_service,
            {"phase": phase.period_type.value},
        )
    )
    # Annual fees on loan balances (FOLLOWUPS 285): cash paid with debt
    # service, each fee its own line. The row's debt service includes them.
    for _fee_label, _fee_amount in loan_fees:
        line_items.append(
            _expense_line_item(
                deal_model_id,
                period,
                LineItemCategory.debt_service,
                _fee_label,
                _fee_amount,
                {"phase": phase.period_type.value, "loan_fee": True},
            )
        )
        debt_service += _fee_amount

    noi = _q(effective_gross_income - operating_expenses - capex_reserve)

    # Spec §3 / §7 — LUR sweep to principal during the IR window.
    # Pre-spec, this block netted NOI against sized interest by inflating
    # ``debt_service``. That made the IR pool look smaller than the lender
    # actually funded and let lease-up rent shrink the sized reserve. Under
    # the spec, IR pays 100% of interest during its window (sized LUR-blind
    # in ``_ir_lease_up_pool``); excess NOI sweeps to principal — reducing
    # the lender's payoff balance, not the interest-bearing balance, not the
    # sized DS amount. The sweep shows up here as a real cash outflow so the
    # period's distributable cash equals the post-sweep residual.
    lur_sweep = ZERO
    if phase.period_type == PeriodType.lease_up and ir_lease_up_interest > ZERO:
        lur_sweep = max(ZERO, noi)
        if lur_sweep > ZERO:
            line_items.append(
                CashFlowLineItem(
                    scenario_id=deal_model_id,
                    period=period,
                    category=LineItemCategory.debt_service,
                    label="LUR Sweep to Principal",
                    base_amount=lur_sweep,
                    adjustments=_json_ready({
                        "phase": phase.period_type.value,
                        "applies_to": "payoff_balance_only",
                    }),
                    net_amount=lur_sweep,
                )
            )

    net_cash_flow = _q(noi - debt_service - capital_outflow + capital_inflow - lur_sweep)

    return {
        "gross_revenue": _q(gross_revenue),
        "vacancy_loss": _q(vacancy_loss),
        "effective_gross_income": _q(effective_gross_income),
        "operating_expenses": _q(operating_expenses),
        "capex_reserve": _q(capex_reserve),
        "noi": noi,
        "debt_service": debt_service,
        "lur_sweep": lur_sweep,
        "net_cash_flow": net_cash_flow,
        "line_items": line_items,
    }


def _phase_months_from_milestones(
    milestone_dates: dict[str, Any] | None,
    *,
    start_keys: tuple[str, ...],
    end_keys: tuple[str, ...],
    fallback: int,
) -> int:
    if not milestone_dates:
        return fallback

    start_date = _first_milestone_date(milestone_dates, start_keys)
    end_date = _first_milestone_date(milestone_dates, end_keys)
    if start_date is None or end_date is None or end_date <= start_date:
        return fallback

    months = ((end_date.year - start_date.year) * 12) + (end_date.month - start_date.month)
    return max(1, months or 1)


def _first_milestone_date(milestone_dates: dict[str, Any], keys: tuple[str, ...]) -> date | None:
    for key in keys:
        parsed = _parse_milestone_date(milestone_dates.get(key))
        if parsed is not None:
            return parsed
    return None


def _parse_milestone_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _phase_capital_events(
    *,
    phase: PhaseSpec,
    inputs: OperationalInputs,
    month_index: int,
    deal_model_id: UUID,
    period: int,
    stabilized_noi_monthly: Decimal | None,
    has_use_lines: bool = False,
    income_mode: str = "revenue_opex",
    first_stab_period: int = 0,
) -> list[CashFlowLineItem]:
    """Generate capital event line items for a phase.

    Legacy scalar cost items (purchase_price, renovation_cost_total, etc.) are
    suppressed when use_lines exist — the UseLine table is the authoritative source
    for capital costs.  Exit sale proceeds are always computed regardless.
    """
    items: list[CashFlowLineItem] = []

    if has_use_lines:
        # Skip all legacy scalar COST items; fall through to exit proceeds only.
        pass
    elif phase.period_type == PeriodType.acquisition and month_index == 0:
        purchase_price = _to_decimal(inputs.purchase_price)
        closing_costs = _q(purchase_price * _percent(inputs.closing_costs_pct))
        items.extend(
            [
                _expense_line_item(
                    deal_model_id,
                    period,
                    LineItemCategory.capital_event,
                    "Purchase Price",
                    purchase_price,
                    {"phase": phase.period_type.value, "direction": "outflow"},
                ),
                _expense_line_item(
                    deal_model_id,
                    period,
                    LineItemCategory.capital_event,
                    "Closing Costs",
                    closing_costs,
                    {
                        "phase": phase.period_type.value,
                        "direction": "outflow",
                        "closing_costs_pct": inputs.closing_costs_pct or ZERO,
                    },
                ),
            ]
        )

    elif phase.period_type == PeriodType.pre_construction:
        entitlement_cost = _allocate_evenly(inputs.entitlement_cost, phase.months)
        items.append(
            _expense_line_item(
                deal_model_id,
                period,
                LineItemCategory.capital_event,
                "Entitlement / Pre-Construction Cost",
                entitlement_cost,
                {"phase": phase.period_type.value, "direction": "outflow"},
            )
        )

    elif phase.period_type in {PeriodType.minor_renovation, PeriodType.major_renovation}:
        renovation_cost = _allocate_evenly(inputs.renovation_cost_total, phase.months)
        items.append(
            _expense_line_item(
                deal_model_id,
                period,
                LineItemCategory.capital_event,
                "Renovation Cost",
                renovation_cost,
                {"phase": phase.period_type.value, "direction": "outflow"},
            )
        )

    elif phase.period_type == PeriodType.conversion:
        units = _to_decimal(inputs.unit_count_after_conversion or inputs.unit_count_new)
        conversion_cost = _q(_to_decimal(inputs.conversion_cost_per_unit) * units)
        permit_cost = _to_decimal(inputs.change_of_use_permit_cost)
        total_conversion = _q(conversion_cost + permit_cost)
        items.append(
            _expense_line_item(
                deal_model_id,
                period,
                LineItemCategory.capital_event,
                "Conversion Cost",
                _allocate_evenly(total_conversion, phase.months),
                {"phase": phase.period_type.value, "direction": "outflow"},
            )
        )

    elif phase.period_type == PeriodType.construction:
        unit_count = _to_decimal(inputs.unit_count_new)
        hard_cost_total = _q(_to_decimal(inputs.hard_cost_per_unit) * unit_count)
        soft_cost_total = _q(hard_cost_total * _percent(inputs.soft_cost_pct_of_hard))
        contingency_total = _q((hard_cost_total + soft_cost_total) * _percent(inputs.contingency_pct))
        items.extend(
            [
                _expense_line_item(
                    deal_model_id,
                    period,
                    LineItemCategory.capital_event,
                    "Hard Costs",
                    _allocate_evenly(hard_cost_total, phase.months),
                    {"phase": phase.period_type.value, "direction": "outflow"},
                ),
                _expense_line_item(
                    deal_model_id,
                    period,
                    LineItemCategory.capital_event,
                    "Soft Costs",
                    _allocate_evenly(soft_cost_total, phase.months),
                    {"phase": phase.period_type.value, "direction": "outflow"},
                ),
                _expense_line_item(
                    deal_model_id,
                    period,
                    LineItemCategory.capital_event,
                    "Construction Contingency",
                    _allocate_evenly(contingency_total, phase.months),
                    {"phase": phase.period_type.value, "direction": "outflow"},
                ),
            ]
        )

    if phase.period_type == PeriodType.exit:
        sale_proceeds = ZERO
        _override = (
            _to_decimal(inputs.sale_price_override)
            if getattr(inputs, "sale_price_override", None) is not None
            else None
        )
        if _override is not None and _override > ZERO:
            # Manual sale-price override wins over cap-rate valuation. Needed when
            # stabilized NOI is negative (lease-up drag), where NOI / exit_cap
            # produces a meaningless or negative sale price.
            sale_proceeds = _q(_override)
        elif stabilized_noi_monthly is not None and _percent(inputs.exit_cap_rate_pct) > ZERO:
            _esc_rate = _to_decimal(inputs.noi_escalation_rate_pct) if inputs.noi_escalation_rate_pct else Decimal("3")
            _esc_period = max(0, period - first_stab_period)
            _exit_noi = _q(stabilized_noi_monthly * _growth_factor(_esc_rate, _esc_period))
            sale_proceeds = _q(
                (_exit_noi * Decimal("12")) / _percent(inputs.exit_cap_rate_pct)
            )
        selling_costs = _q(sale_proceeds * _percent(inputs.selling_costs_pct))
        items.extend(
            [
                _expense_line_item(
                    deal_model_id,
                    period,
                    LineItemCategory.capital_event,
                    "Sale Proceeds",
                    sale_proceeds,
                    {"phase": phase.period_type.value, "direction": "inflow"},
                ),
                _expense_line_item(
                    deal_model_id,
                    period,
                    LineItemCategory.capital_event,
                    "Selling Costs",
                    selling_costs,
                    {
                        "phase": phase.period_type.value,
                        "direction": "outflow",
                        "selling_costs_pct": inputs.selling_costs_pct or ZERO,
                    },
                ),
            ]
        )
        # Note: prepay penalties at exit are injected in the main compute_cash_flows
        # loop which has access to capital modules — not here.

    return items


def _stream_base_amount(stream: IncomeStream) -> Decimal:
    if stream.amount_fixed_monthly is not None:
        return _to_decimal(stream.amount_fixed_monthly)
    # When unit_count is explicitly NULL (not set), treat as 1 unit so per-unit amounts
    # aren't silently zeroed out.  Explicit 0 is respected (disables the stream).
    units = _to_decimal(stream.unit_count) if stream.unit_count is not None else ONE
    return _q(_to_decimal(stream.amount_per_unit_monthly) * units)


def _monthly_expense(annual_amount: Any, growth_factor: Decimal) -> Decimal:
    return _q((_to_decimal(annual_amount) / Decimal("12")) * growth_factor)


def _allocate_evenly(amount: Any, months: int) -> Decimal:
    month_count = max(1, months)
    return _q(_to_decimal(amount) / Decimal(month_count))


def _calculate_total_project_cost(line_items: list[CashFlowLineItem]) -> Decimal:
    total = ZERO
    for item in line_items:
        if item.category != LineItemCategory.capital_event:
            continue
        # Only true outflows count toward TPC. "inflow" lines are Sources
        # (loan proceeds, equity injections). "informational" lines are
        # internal money-routing — e.g. Float Earnings recycled into the
        # waterfall as Found Money — that are reported as capital_events
        # so the cashflow series ties out, but never represent net new
        # spend. Including them double-counts the Float Earnings amount
        # against TPC.
        # What the sale costs (selling costs, a prepayment penalty paid at
        # the sale) is not a cost of the project: it comes out of the sale
        # proceeds ten years on (FOLLOWUPS 324 ruling 3, Steph 12-22; section
        # 1 of FINANCIAL_MODEL defines TPC without the exit phase).
        adjustments = item.adjustments or {}
        if adjustments.get("phase") == PeriodType.exit.value:
            continue
        direction = adjustments.get("direction")
        if direction == "outflow":
            total += _to_decimal(item.net_amount)
    return _q(total)


def _calculate_equity_required(net_cash_flow_series: list[Decimal]) -> Decimal:
    running = ZERO
    minimum = ZERO
    for amount in net_cash_flow_series:
        running += _to_decimal(amount)
        if running < minimum:
            minimum = running
    return _q(abs(minimum))


def _compute_xirr(cash_flows: list[Decimal]) -> Decimal:
    if pyxirr is None or not cash_flows:
        return ZERO

    has_positive = any(amount > ZERO for amount in cash_flows)
    money_in = -sum((amount for amount in cash_flows if amount < ZERO), ZERO)
    # Under $1 in is "no equity in" (the UI says so): a return on cents is
    # meaningless and can run past what the IRR column can hold.
    if not has_positive or money_in < ONE:
        return ZERO

    dates = [_add_months(date(2026, 1, 1), idx) for idx in range(len(cash_flows))]
    try:
        result = pyxirr.xirr(dates, [float(amount) for amount in cash_flows])
        if result is None or not (result == result):  # None or NaN
            return ZERO
        pct = _q(Decimal(str(result)) * HUNDRED)
    except Exception:
        return ZERO
    # A rate this size only comes from a near-zero investment; storing it
    # would overflow NUMERIC(18, 6) and fail the whole compute.
    return pct if abs(pct) < _XIRR_MAX_PCT else ZERO


def _expense_line_item(
    deal_model_id: UUID,
    period: int,
    category: LineItemCategory,
    label: str,
    amount: Decimal,
    adjustments: dict[str, Any],
    *,
    project_id: UUID | None = None,
) -> CashFlowLineItem:
    return CashFlowLineItem(
        scenario_id=deal_model_id,
        project_id=project_id,
        period=period,
        income_stream_id=None,
        category=category,
        label=label,
        base_amount=_q(amount),
        adjustments=_json_ready(adjustments),
        net_amount=_q(amount),
    )


def _project_type_name(value: Any) -> str:
    return str(getattr(value, "value", value))


def _positive_int(value: Any, fallback: int = 1) -> int:
    decimal_value = _to_decimal(value, Decimal(fallback))
    integer_value = int(decimal_value.to_integral_value(rounding=ROUND_HALF_UP))
    return max(fallback if fallback > 0 else 0, integer_value)


def _percent(value: Any, default: Decimal = ZERO) -> Decimal:
    return _q(_to_decimal(value, default) / HUNDRED)


def _to_decimal(value: Any, default: Decimal = ZERO) -> Decimal:
    if value is None:
        return default
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _q(value: Any) -> Decimal:
    return _to_decimal(value).quantize(MONEY_PLACES, rounding=ROUND_HALF_UP)


def _whole_dollar(value: Any) -> Decimal:
    return _to_decimal(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def _clamp(value: Decimal, lower: Decimal, upper: Decimal) -> Decimal:
    return max(lower, min(upper, value))


def _json_ready(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _json_ready(val) for key, val in value.items()}
    if isinstance(value, list):
        return [_json_ready(item) for item in value]
    if isinstance(value, Decimal):
        return format(_q(value), "f")
    if isinstance(value, UUID):
        return str(value)
    return value


def _add_months(base_date: date, months: int) -> date:
    month_number = base_date.month - 1 + months
    year = base_date.year + (month_number // 12)
    month = (month_number % 12) + 1
    day = min(base_date.day, 28)
    return date(year, month, day)


__all__ = ["compute_cash_flows"]


# ── Affordable units for a property tax exemption (FOLLOWUPS 273) ───────────

_AFF_ANCHOR_KEYS = ("pre_construction_start", "acquisition_start",
                    "construction_start", "lease_up_start")


def _affordable_rent(plan: Any, stream: IncomeStream, period: int,
                     escalated_amount: Decimal) -> tuple[Decimal, dict | None]:
    """The stream's rent with its affordable units capped at the program's
    max rent (from the cap start until the program ends)."""
    cap = plan.caps.get(str(stream.id))
    if not cap or period < plan.cap_start_period or (
            plan.end_period is not None and period >= plan.end_period):
        return escalated_amount, None
    n, total, beds = cap
    m = plan.max_rent_at(period, beds)
    if m is None or total <= 0 or escalated_amount <= ZERO:
        return escalated_amount, None
    per_unit = escalated_amount / Decimal(total)
    if per_unit <= m:
        return escalated_amount, {"units": n, "max_rent": float(m), "capped": False}
    n = min(n, total)
    capped = _q(per_unit * Decimal(total - n) + m * Decimal(n))
    return capped, {"units": n, "max_rent": float(m), "capped": True,
                    "rent_given_up": float(_q(escalated_amount - capped))}


async def _property_display_name(session: AsyncSession, project: Project) -> str:
    """The property's name for messages: the project's own name, unless it
    is still the name every new deal's property starts with, then the
    property's own name (its opportunity), else "the property"."""
    from app.models.opportunity import Opportunity

    own = str(getattr(project, "name", "") or "").strip()
    if own and own != "Default Project":
        return own
    opp_id = getattr(project, "opportunity_id", None)
    opp = await session.get(Opportunity, opp_id) if opp_id else None
    for attr in ("name", "listing_name"):
        named = str(getattr(opp, attr, "") or "").strip() if opp is not None else ""
        if named:
            return named
    return own or "the property"


async def _property_place(session: AsyncSession, project: Project) -> str | None:
    """The property's city, from its opportunity: the city recorded, else
    the one its address names. None when unknown."""
    from app.models.opportunity import Opportunity

    opp_id = getattr(project, "opportunity_id", None)
    if not opp_id:
        return None
    opp = await session.get(Opportunity, opp_id)
    if opp is None:
        return None
    return _aff_place_of(getattr(opp, "city", None),
                         getattr(opp, "address_normalized", None) or getattr(opp, "address_raw", None))


async def _affordable_overlay(
    *, session: AsyncSession, deal_model: Scenario, inputs: OperationalInputs,
    project: Project, streams: list, expense_lines: list, phases: list,
    milestone_dates: dict, tax_left_out: Decimal = ZERO,
) -> tuple[dict | None, Any]:
    """(analysis for OperationalOutputs.affordable_analysis, plan to apply
    or None). The analysis is None when there is nothing to decide (no unit
    mix, no rent lines, or the deal runs in NOI mode). ``tax_left_out``: the
    share of the property tax a loan's no-tax escrow took out of the cash
    flow (1 = all, 0 = none): the program's end brings none of it back, and
    its warning says so."""
    from app.models.deal import Deal
    from app.settings.affordable import load_affordable_config

    def _num(v: Any) -> Decimal:
        try:
            return Decimal(str(v)) if v not in (None, "", "None") else ZERO
        except (InvalidOperation, ValueError):
            return ZERO

    rows = [r for r in (project.unit_mix or []) if isinstance(r, dict)
            and _num(r.get("unit_count")) > 0]
    rent_streams = [s for s in streams if str(getattr(s.stream_type, "value", s.stream_type))
                    == "residential_rent" and "(renovated)" not in (s.label or "").lower()]
    if (deal_model.income_mode or "revenue_opex") == "noi" or not rows or not rent_streams:
        return None, None

    org_id = (await session.execute(
        select(Deal.org_id).where(Deal.id == deal_model.deal_id))).scalar_one_or_none()
    rule_sets, bar = await load_affordable_config(session, org_id)
    # The program of the property's own city when the deal's choice runs
    # elsewhere (FOLLOWUPS 304).
    place = await _property_place(session, project)
    rule = _aff_pick_rule(rule_sets, inputs.npl_rule_set, place)

    warnings: list[str] = []
    anchor = _first_milestone_date(milestone_dates or {}, _AFF_ANCHOR_KEYS)
    if anchor is None:
        today = date.today()
        anchor = date(today.year, today.month, 1)
        warnings.append("No start date on the deal's milestones: period 0 is taken "
                        "as this month.")
    anchor = date(anchor.year, anchor.month, 1)
    total_months = sum(p.months for p in phases)
    first_op = first_stab = None
    acc = 0
    for p in phases:
        if first_op is None and p.period_type in (PeriodType.lease_up, PeriodType.stabilized):
            first_op = acc
        if first_stab is None and p.period_type == PeriodType.stabilized:
            first_stab = acc
        acc += p.months
    if first_stab is None:
        return None, None
    test_year = int(rule.get("test_operating_year") or 3)
    test_period = min(first_stab + 12 * (test_year - 1), max(0, total_months - 2))
    test_date = _aff_period_date(anchor, test_period)

    types: list = []
    stream_units: dict[str, int] = {}
    # Each unit-mix row takes its own rent line. Rows can share a name (an
    # OM's two "Studio 1 Bath" lines at different rents), and each has its
    # own "{label} Rent" stream: a row takes a same-named stream no other row
    # has taken, the one with its own home count first. Only when every
    # same-named stream is taken do rows share one (a single rent line
    # written for several rows). Matching by name alone gave both rows the
    # first stream and capped each at its count: 35 homes read as 24.
    claimed: set = set()
    for idx, row in enumerate(rows):
        beds, source = _aff_beds_for(row)
        count = int(_num(row.get("unit_count")))
        named = [s for s in rent_streams
                 if _aff_stream_matches_row(s.label, str(row.get("label") or ""))]
        free = [s for s in named if id(s) not in claimed]
        stream = (next((s for s in free if int(s.unit_count or 0) == count), None)
                  or next(iter(free), None)
                  or next(iter(named), None))
        if stream is not None:
            claimed.add(id(stream))
        rent = vacancy = ZERO
        s_units = 0
        if stream is not None:
            s_units = int(stream.unit_count or 0) or count
            stream_units[str(stream.id)] = s_units
            per_unit = (_to_decimal(stream.amount_per_unit_monthly)
                        if _to_decimal(stream.amount_per_unit_monthly) > ZERO
                        else _stream_base_amount(stream) / Decimal(s_units))
            rent = _q(per_unit * _growth_factor(stream.escalation_rate_pct_annual, _growth_months(test_period)))
            occ = _percent(getattr(stream, "stabilized_occupancy_pct", None), default=Decimal("95"))
            vacancy = _clamp(ONE - occ + _percent(getattr(stream, "bad_debt_pct", None))
                             + _percent(getattr(stream, "concessions_pct", None)), ZERO, ONE)
            count = min(count, s_units)
        types.append(_AffUnitType(
            key=str(row.get("id") or f"row{idx}"), label=str(row.get("label") or f"Type {idx + 1}"),
            beds=beds, beds_source=source,
            sqft=_num(row.get("avg_sqft")) or _num(row.get("sqft")),
            count=count, stream_id=stream.id if stream is not None else None,
            stream_units=s_units, rent=rent, vacancy=vacancy,
        ))

    tax_annual = _monthly_expense(
        inputs.property_tax_annual,
        _growth_factor(inputs.expense_growth_rate_pct_annual, _growth_months(test_period))) * Decimal("12")
    for line in expense_lines:
        if is_property_tax_label(line.label) and _is_expense_line_active(line, PeriodType.stabilized):
            tax_annual += _monthly_expense(
                line.annual_amount, _growth_factor(line.escalation_rate_pct_annual, _growth_months(test_period))
            ) * Decimal("12")
    exp_growth = _growth_factor(inputs.expense_growth_rate_pct_annual, _growth_months(test_period))

    def _opt(v: Any) -> Decimal | None:
        return None if v in (None, "") else _to_decimal(v)

    water = _opt(inputs.npl_water_annual)
    sewer = _opt(inputs.npl_sewer_annual)
    tenant_utils = inputs.npl_tenant_utilities
    facts = _AffDealFacts(
        tax_annual=tax_annual,
        water_annual=water * exp_growth if water is not None else None,
        sewer_annual=sewer * exp_growth if sewer is not None else None,
        test_date=test_date, anchor=anchor,
        fees_monthly=_to_decimal(inputs.npl_required_fees_monthly),
        tenant_utilities=list(tenant_utils) if isinstance(tenant_utils, list) else None,
        ua_override=inputs.npl_ua_override if isinstance(inputs.npl_ua_override, dict) else None,
    )
    analysis = _aff_analyse(types, facts, rule, bar)
    analysis["warnings"] = warnings + analysis["warnings"]

    start = _aff_exemption_start(anchor, rule)
    exempt_start_period = max(0, _aff_periods_between(anchor, start))
    is_new_con = "new_construction" in _project_type_name(deal_model.project_type)
    cap_start = exempt_start_period
    if is_new_con and first_op is not None:
        cap_start = min(cap_start, first_op)
    end_year = rule.get("program_end_year")
    if end_year:
        end = date(int(end_year), int(rule.get("year_start_month") or 7), 1)
        if _aff_periods_between(anchor, end) < total_months and tax_left_out > ZERO:
            # A no-tax loan (FOLLOWUPS 304) took the tax out of every month:
            # the program's end brings none back (FOLLOWUPS 324, P2).
            charged = ("none in any year" if tax_left_out >= ONE else
                       f"only the {_q(HUNDRED - tax_left_out * HUNDRED).normalize():f}% the exemption "
                       "does not cover, in every year")
            analysis["warnings"].append(
                f"The program runs to June {int(end_year)}, but a loan says this deal pays no "
                f"property tax, so the model charges {charged}, after the program "
                "ends too. If the exemption ends with the program, the tax would come back after "
                f"June {int(end_year)}; a renewal would extend it."
                + (" The rent caps the model applies lift when the program ends."
                   if inputs.npl_enabled else ""))
        elif _aff_periods_between(anchor, end) < total_months:
            analysis["warnings"].append(
                f"The program runs to June {int(end_year)}: after that the model charges "
                "full property tax and lifts the rent caps. A renewal would extend it.")
    until = rule.get("applications_until")
    if until:
        try:
            closes = date.fromisoformat(str(until))
        except ValueError:
            closes = None
        if closes is not None and _aff_application_deadline(anchor, rule) > closes:
            analysis["warnings"].append(
                f"The program takes applications only until {closes.strftime('%B')} {closes.day}, "
                f"{closes.year}: this deal's first deadline is later, so the exemption may not "
                "be available unless the program is extended. The model still applies it.")
    analysis.update({
        "applied": bool(inputs.npl_enabled), "test_period": test_period,
        "exempt_start": start.isoformat(), "exempt_start_period": exempt_start_period,
        "cap_start_period": cap_start,
        "cap_start": _aff_period_date(anchor, cap_start).isoformat(),
        "tenant_utilities": facts.tenant_utilities,
        "fees_monthly": float(facts.fees_monthly),
    })
    # Another place's program (FOLLOWUPS 304): its limits are not this
    # property's, so nothing is applied and no home counts as set aside.
    if not _aff_covers(rule, place):
        analysis = _aff_outside_program(analysis, rule, place, keep=warnings)
        analysis["applied"] = False
        return analysis, None
    if not inputs.npl_enabled or not analysis.get("exempt_units"):
        return analysis, None
    plan = _aff_plan_from_analysis(
        analysis, rule, anchor=anchor, cap_start_period=cap_start, facts=facts,
        stream_units=stream_units)
    # The plan's water/sewer grow with expense growth from period 0, so it
    # holds today's dollars.
    plan.water_annual = water or ZERO
    plan.sewer_annual = sewer or ZERO
    return analysis, plan
