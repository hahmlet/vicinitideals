from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.capital import (
    CapitalModule,
    EquityRole,
    VehicleType,
    WaterfallResult,
    WaterfallTier,
    WaterfallTierType,
)
from app.engines.yearly_cash import year_index
from app.engines.equity_flows import (
    LEFTOVER_REPAID_EXIT_TYPES,
    JuniorBook,
    LeftoverCashTerms,
    fee_after_raw,
    fund_pays,
    interest_base,
    junior_accrue,
    junior_month_end,
    junior_owner_fees,
    junior_pay,
    leftover_cash_terms,
    surplus_redemption,
)
from app.engines.reserve_fund import fund_paying_interest
from app.engines.dev_fee_balance import (
    compute_deferred_balance_schedule,
    serialize_balance_result,
)
from app.models.cashflow import CashFlow, OperationalOutputs, PeriodType
from app.models.deal import Scenario, UseLine
from app.models.manifest import WorkflowRunManifest
from app.models.project import Project
from app.schemas.capital import CapitalCarrySchema, CapitalExitSchema, CapitalSourceSchema

try:
    import pyxirr
except ImportError:  # pragma: no cover - dependency is expected in runtime environments
    pyxirr = None


MONEY_PLACES = Decimal("0.000001")
ZERO = Decimal("0")
ONE = Decimal("1")
HUNDRED = Decimal("100")
DEFAULT_IRR_BASE_YEAR = 2020
PHASE_ORDER = {
    PeriodType.acquisition.value: 0,
    PeriodType.hold.value: 1,
    PeriodType.pre_construction.value: 2,
    PeriodType.minor_renovation.value: 3,
    PeriodType.major_renovation.value: 4,
    PeriodType.conversion.value: 5,
    PeriodType.construction.value: 6,
    PeriodType.lease_up.value: 7,
    PeriodType.stabilized.value: 8,
    PeriodType.exit.value: 9,
}
DEBT_FUNDER_TYPES: set[str] = set()  # Kept for backward compat; use vehicle_type == "debt" instead.
EXIT_VEHICLE_APPLIES: set[str] = set()  # Kept for backward compat; use vehicle_type == "debt" instead.
EQUITY_FUNDER_TYPES: set[str] = set()  # Kept for backward compat; use vehicle_type == "equity" instead.
NON_RETURN_OF_CAPITAL_EXIT_TYPES = {"forgiven"}


@dataclass
class ModuleState:
    module: CapitalModule
    source: CapitalSourceSchema
    carry: CapitalCarrySchema
    exit_terms: CapitalExitSchema
    commitment: Decimal
    cumulative_contributed: Decimal = ZERO
    cumulative_distributed: Decimal = ZERO
    outstanding_principal: Decimal = ZERO
    accrued_interest_due: Decimal = ZERO
    accrued_pref_due: Decimal = ZERO
    # Payoff balance at sale ÷ principal, from the cash flow engine's
    # "Loan Payoff Balance" exit items (None = not written: repay what
    # the waterfall funded).
    payoff_fraction: Decimal | None = None
    # Paid from leftover cash (FOLLOWUPS 250 D): interest accrues into
    # ``accrued_interest_due``; the debt tier pays the loan's share of the
    # cash reaching it each period and everything owed at sale.
    leftover: LeftoverCashTerms | None = None
    # The fees behind a leftover-cash loan (FOLLOWUPS 285), the deposit
    # ahead of it and its paydown schedule (FOLLOWUPS 401): what each owes.
    book: JuniorBook = field(default_factory=JuniorBook)
    # What each fee behind it and the deposit ahead of it were paid, by period.
    fee_paid_by_period: list[dict[int, Decimal]] = field(default_factory=list)
    deposit_paid_by_period: dict[int, Decimal] = field(default_factory=dict)
    # The loan's own fund that pays its interest (reserve_fund.pays_interest):
    # what is left in it. It pays ahead of leftover cash, outside the cash.
    fund_left: Decimal = ZERO
    # The interest a leftover-cash loan was charged each month, for the
    # all-debt coverage rows (app/engines/yearly_cash.py).
    interest_by_period: dict[int, Decimal] = field(default_factory=dict)
    # What a scheduled loan still owes at the sale, fixed the first time a
    # sale row reaches it (a deal with several properties has several sale
    # rows; the payoff share must not be re-applied to what an earlier row
    # left unpaid).
    exit_due: Decimal | None = None


@dataclass
class LeftoverPool:
    """One period's leftover cash as the junior loans see it (FOLLOWUPS 285):
    ``start`` = the cash before any of them is paid, ``taken`` = what loans
    and fees ahead have been paid from it, ``tier_fees`` = fees paid inside
    the tier being applied (cash that left without being a distribution).
    ``surplus`` = the loans the share's leftover pays down (FOLLOWUPS 401),
    in stack order, redeemed in the tier ``surplus_tier`` (the last tier
    paying a leftover-cash loan). ``owner_fees`` = the loans with a fee paid
    from the owner's part (FOLLOWUPS 405b), paid in that tier after the
    redemptions."""

    start: Decimal = ZERO
    taken: Decimal = ZERO
    tier_fees: Decimal = ZERO
    surplus: list = field(default_factory=list)
    surplus_tier: UUID | None = None
    owner_fees: list = field(default_factory=list)


async def compute_waterfall(
    deal_model_id: UUID | str, session: AsyncSession
) -> dict[str, Any]:
    """Compute and persist capital stack waterfall results for a deal.

    **American-style waterfall** — preferred return and promote distributions
    are computed on a period-by-period basis (cash is distributed as earned,
    not held until exit).  This is the industry standard for US multifamily
    syndications and JV structures.

    Requirements satisfied by this Stage 1B engine:
    - loads previously computed `CashFlow` rows from Stage 1A
    - deserializes `CapitalModule.source` / `.carry` / `.exit_terms`
    - allocates negative periods as capital calls by stack position
    - distributes positive periods across ordered `WaterfallTier` rows
    - persists one `WaterfallResult` per period × tier × capital module target
    - returns LP / GP IRR plus equity multiple and year-1 cash-on-cash
    - deducts asset management fee (% of distributable CF) pre-distribution

    Auto-fallback: if no equity CapitalModule exists, a synthetic common_equity
    module is created representing the org as 100% owner ($0 cash-in, residual
    interest only). If no WaterfallTier rows exist, debt_service tiers are
    auto-generated for each debt module plus a residual tier (100% GP/owner).
    """

    deal_uuid = UUID(str(deal_model_id))
    deal_model = await _load_deal_context(session, deal_uuid)
    if deal_model is None:
        raise ValueError(f"Scenario {deal_uuid} was not found")

    if not deal_model.capital_modules:
        raise ValueError(f"Scenario {deal_uuid} has no CapitalModule rows")

    # Auto-create equity module and/or tiers if missing
    await _ensure_equity_and_tiers(deal_uuid, deal_model, session)
    # Reload after potential inserts
    deal_model = await _load_deal_context(session, deal_uuid)

    capital_modules = sorted(
        deal_model.capital_modules,
        key=lambda module: (module.stack_position, module.label.lower(), str(module.id)),
    )

    waterfall_tiers = sorted(
        deal_model.waterfall_tiers,
        key=lambda tier: (tier.priority, str(tier.id)),
    )

    cash_flows = sorted(deal_model.cash_flows, key=lambda row: row.period)
    if not cash_flows:
        raise ValueError(
            "CashFlow rows are required before running the waterfall engine. "
            "Run the cashflow engine first."
        )

    await session.execute(
        delete(WaterfallResult).where(WaterfallResult.scenario_id == deal_uuid)
    )

    # Every property (Project) stores its own outputs row; the scenario's
    # one-row `operational_outputs` link would hand back only one of them.
    _outputs_rows = list(
        (
            await session.execute(
                select(OperationalOutputs).where(OperationalOutputs.scenario_id == deal_uuid)
            )
        ).scalars()
    )
    total_project_cost = _resolve_total_project_cost(_outputs_rows, cash_flows)
    module_states = _build_module_states(capital_modules, total_project_cost)
    _payoff_fractions = await _load_payoff_fractions(session, deal_uuid)
    for _st in module_states:
        _st.payoff_fraction = _payoff_fractions.get(_st.module.id)

    # Asset management fee % (pre-waterfall deduction), each property's own
    # from its OperationalInputs, as the levered series takes it
    # (underwriting_rollup.am_fee_pct, FOLLOWUPS 341). A row with no property
    # takes the first property's.
    _am_fee_by_project: dict[UUID, Decimal] = {}
    _am_fee_default: Decimal | None = None
    for _proj in (deal_model.projects or []):
        _oi = getattr(_proj, "operational_inputs", None)
        if _oi is not None:
            _pct = _to_decimal(getattr(_oi, "asset_mgmt_fee_pct", None))
            _am_fee_by_project[_proj.id] = _pct
            if _am_fee_default is None:
                _am_fee_default = _pct
    if _am_fee_default is None:
        _am_fee_default = ZERO
    state_by_id = {state.module.id: state for state in module_states}
    equity_states = [state for state in module_states if _is_equity_module(state.module)]
    gp_proxy_state = _resolve_gp_proxy_state(module_states, equity_states)
    # Loans the share's leftover pays down (FOLLOWUPS 401), in stack order,
    # and the last debt tier paying a leftover-cash loan, where that runs.
    _surplus_states = sorted(
        (st for st in module_states if st.leftover is not None and st.leftover.surplus),
        key=lambda st: (getattr(st.module, "stack_position", 0) or 0, st.module.label or ""),
    )
    # Loans with a fee paid from the owner's part (FOLLOWUPS 405b), paid
    # in that same last tier once every junior is paid.
    _owner_fee_states = sorted(
        (st for st in module_states if st.leftover is not None and st.leftover.owner_fees),
        key=lambda st: (getattr(st.module, "stack_position", 0) or 0, st.module.label or ""),
    )
    _surplus_tier_id = None
    if _surplus_states or _owner_fee_states:
        for _tier in waterfall_tiers:
            if _enum_value(_tier.tier_type) != WaterfallTierType.debt_service.value:
                continue
            if any(st.leftover is not None for st in _states_for_tier(
                    tier=_tier, all_states=module_states, equity_states=equity_states,
                    gp_proxy_state=gp_proxy_state)):
                _surplus_tier_id = _tier.id

    # Equity goes in first, up to the cash flow engine's Equity Required
    # (Uses − loans); loans fund the shortfalls after that — the same order
    # the levered IRR series uses (app/engines/equity_flows.py).
    from sqlalchemy import func as _qfunc
    _equity_quota = [
        _to_decimal(
            (
                await session.execute(
                    select(_qfunc.sum(OperationalOutputs.equity_required))
                    .where(OperationalOutputs.scenario_id == deal_uuid)
                )
            ).scalar_one_or_none()
        )
    ]

    lp_cashflows: dict[int, Decimal] = {}
    gp_cashflows: dict[int, Decimal] = {}
    running_totals: dict[tuple[UUID, UUID], Decimal] = {}
    result_rows: list[WaterfallResult] = []

    # Phase B (float earnings → deferred Dev Fee paydown).
    # Track the balance period-by-period so a `deferred_developer_fee` tier
    # can consume from `available_cash` here at run time; float-earnings
    # topups are applied first at their target period (priority rule
    # mirrors `compute_deferred_balance_schedule`).
    _deferred_at_close = _read_deferred_dev_fee_at_close(deal_model)
    # Every property's outputs row can carry found money: add them up.
    _found_money_by_period: dict[int, Decimal] = {}
    for _oo_row in _outputs_rows:
        for _fm_period, _fm_value in _read_found_money_periods(_oo_row).items():
            _found_money_by_period[_fm_period] = (
                _found_money_by_period.get(_fm_period, ZERO) + _fm_value
            )
    _found_money_added: set[int] = set()
    _deferred_balance = _deferred_at_close
    _waterfall_paydowns_by_period: dict[int, Decimal] = {}
    # Fees paid behind leftover-cash loans, {module id: {period: amount}}.
    _leftover_fees: dict[UUID, dict[int, Decimal]] = {}
    # Asset management fee taken each period (for the sponsor earnings table).
    _am_fee_by_period: dict[int, Decimal] = {}

    # A deal with several properties has one cash flow row per property per
    # month. The month's money is put in for every property first; then
    # interest, preferred return and fees build up once (not once a row);
    # then each row's cash is paid out; what lapses does so after the
    # month's last row. With one property this is the order it always was.
    _rows_left_in_period: dict[int, int] = {}
    _rows_by_period: dict[int, list[CashFlow]] = {}
    _exit_in_period: set[int] = set()
    for _cf in cash_flows:
        _rows_left_in_period[_cf.period] = _rows_left_in_period.get(_cf.period, 0) + 1
        _rows_by_period.setdefault(_cf.period, []).append(_cf)
        if _enum_value(_cf.period_type) == PeriodType.exit.value:
            _exit_in_period.add(_cf.period)
    _accrued_periods: set[int] = set()

    for cash_flow in cash_flows:
        phase_name = _enum_value(cash_flow.period_type)
        net_cash = _to_decimal(cash_flow.net_cash_flow)

        if cash_flow.period not in _accrued_periods:
            _accrued_periods.add(cash_flow.period)
            for _row in _rows_by_period[cash_flow.period]:
                _row_cash = _to_decimal(_row.net_cash_flow)
                if _row_cash >= ZERO:
                    continue
                capital_calls = _allocate_equity_first(
                    -_row_cash, _enum_value(_row.period_type), module_states,
                    equity_states, _equity_quota,
                )
                for module_id, amount in capital_calls.items():
                    if amount <= ZERO:
                        continue
                    state = state_by_id[module_id]
                    if _is_gp_equity_module(state.module):
                        _append_period_cashflow(gp_cashflows, cash_flow.period, -amount)
                    elif _is_equity_module(state.module):
                        _append_period_cashflow(lp_cashflows, cash_flow.period, -amount)
            _accrue_current_period_obligations(
                cash_flow.period, phase_name, module_states,
                revenue=sum((_to_decimal(getattr(_r, "effective_gross_income", None) or 0)
                             for _r in _rows_by_period[cash_flow.period]), ZERO),
            )

        if net_cash < ZERO:
            available_cash = ZERO
        else:
            available_cash = net_cash
            # Deduct asset management fee before waterfall distribution
            _am_fee_pct = _am_fee_by_project.get(
                getattr(cash_flow, "project_id", None), _am_fee_default)
            if _am_fee_pct > ZERO and available_cash > ZERO:
                _am_fee = _q(available_cash * _am_fee_pct / HUNDRED)
                available_cash = _q(available_cash - _am_fee)
                _am_fee_by_period[cash_flow.period] = (
                    _am_fee_by_period.get(cash_flow.period, ZERO) + _am_fee
                )

        # Found money landing in this period is added to available_cash
        # and flows through the normal waterfall tier order (debt service
        # → DDF → residual equity split).
        # Once a month, on the month's first row (not once per property).
        _fm_amt = (
            ZERO if cash_flow.period in _found_money_added
            else _found_money_by_period.get(cash_flow.period, ZERO)
        )
        _found_money_added.add(cash_flow.period)
        if _fm_amt > ZERO:
            available_cash = _q(available_cash + _fm_amt)

        # The period's leftover cash before any junior loan is paid from it.
        _pool = LeftoverPool(start=max(available_cash, ZERO), surplus=_surplus_states,
                             surplus_tier=_surplus_tier_id, owner_fees=_owner_fee_states)

        for tier in waterfall_tiers:
            if (
                _enum_value(tier.tier_type)
                == WaterfallTierType.deferred_developer_fee.value
            ):
                # Deferred Dev Fee paydown — no capital module target;
                # consumes available_cash up to remaining balance and
                # records the period→amount for the balance schedule
                # written post-loop to OperationalOutputs.
                if _deferred_balance > ZERO and available_cash > ZERO:
                    paydown = _q(min(available_cash, _deferred_balance))
                    available_cash = _q(available_cash - paydown)
                    _deferred_balance = _q(_deferred_balance - paydown)
                    _waterfall_paydowns_by_period[cash_flow.period] = _q(
                        _waterfall_paydowns_by_period.get(cash_flow.period, ZERO)
                        + paydown
                    )
                continue

            target_states = _states_for_tier(
                tier=tier,
                all_states=module_states,
                equity_states=equity_states,
                gp_proxy_state=gp_proxy_state,
            )
            allocations = _apply_tier_distribution(
                tier=tier,
                phase_name=phase_name,
                period=cash_flow.period,
                available_cash=available_cash,
                target_states=target_states,
                gp_proxy_state=gp_proxy_state,
                lp_cashflows=lp_cashflows,
                gp_cashflows=gp_cashflows,
                pool=_pool,
                fees_paid=_leftover_fees,
            )
            distributed = _q(sum(allocations.values(), ZERO))
            # Fees paid behind a junior loan left the deal inside this tier.
            available_cash = _q(available_cash - distributed - _pool.tier_fees)
            _pool.tier_fees = ZERO

            # A loan paid down from the share's leftover inside this tier
            # (FOLLOWUPS 401) gets its own row here.
            _outside = [state_by_id[mid] for mid, amt in allocations.items()
                        if amt > ZERO and mid not in {st.module.id for st in target_states}
                        and mid in state_by_id]
            for state in [*target_states, *_outside]:
                cash_distributed = _q(allocations.get(state.module.id, ZERO))
                running_key = (tier.id, state.module.id)
                running_totals[running_key] = _q(
                    running_totals.get(running_key, ZERO) + cash_distributed
                )
                result_rows.append(
                    WaterfallResult(
                        scenario_id=deal_uuid,
                        period=cash_flow.period,
                        tier_id=tier.id,
                        capital_module_id=state.module.id,
                        cash_distributed=cash_distributed,
                        cumulative_distributed=running_totals[running_key],
                        party_irr_pct=None,
                    )
                )

        _rows_left_in_period[cash_flow.period] -= 1
        if (
            _rows_left_in_period[cash_flow.period] == 0
            and cash_flow.period not in _exit_in_period
        ):
            _lapse_leftover_obligations(module_states)

    _write_leftover_fee_results(module_states, _leftover_fees)

    lp_irr_pct = _compute_xirr_pct(lp_cashflows)
    gp_irr_pct = _compute_xirr_pct(gp_cashflows)
    equity_multiple = _compute_equity_multiple(lp_cashflows, gp_cashflows)
    cash_on_cash_year_1_pct = _compute_cash_on_cash_year_1_pct(lp_cashflows, gp_cashflows)

    exit_periods = {row.period for row in cash_flows if _enum_value(row.period_type) == PeriodType.exit.value}
    for row in result_rows:
        if row.period not in exit_periods:
            continue
        state = state_by_id[row.capital_module_id]
        if state.module.id == gp_proxy_state.module.id and gp_irr_pct is not None:
            row.party_irr_pct = gp_irr_pct
        elif _is_equity_module(state.module) and lp_irr_pct is not None:
            row.party_irr_pct = lp_irr_pct

    session.add_all(result_rows)
    await session.flush()

    # Write equity_required to OperationalOutputs: sum of all equity contributions
    # (negative LP+GP cash flows = cash in from equity investors).
    #
    # Multi-project skip: lp_cashflows / gp_cashflows aggregate every
    # project's negative-NCF capital call across the scenario, then the sum
    # gets dumped onto the default project's outputs row only — producing
    # values like $7.7M of equity for a $2.7M project. The cashflow engine
    # already wrote per-project equity_required = max(0, TPC - junction debt),
    # which is the right per-project number. For multi-project we leave it
    # alone; for single-project we keep the richer waterfall-derived value.
    from sqlalchemy import func as _sa_func
    _scn_project_count = int(
        (
            await session.execute(
                select(_sa_func.count())
                .select_from(Project)
                .where(Project.scenario_id == deal_uuid)
            )
        ).scalar_one()
    )
    if _scn_project_count <= 1:
        equity_required = _q(
            _negative_total(lp_cashflows) + _negative_total(gp_cashflows)
        )
        outputs_row = (
            await session.execute(
                select(OperationalOutputs)
                .join(Project, Project.id == OperationalOutputs.project_id)
                .where(OperationalOutputs.scenario_id == deal_uuid)
                .order_by(Project.created_at.asc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if outputs_row is not None and equity_required > ZERO:
            outputs_row.equity_required = equity_required
            await session.flush()

    levered_metrics = await _apply_levered_metrics(deal_uuid, session)

    # Phase B: persist the deferred Dev Fee balance schedule (period-by-
    # period view the explainer modal renders). Runs after
    # `_apply_levered_metrics` so the OO row is guaranteed to exist; we
    # assemble the schedule from the run-time paydowns + topups so it
    # matches what the waterfall actually consumed.
    await _persist_deferred_dev_fee_balance(
        deal_uuid=deal_uuid,
        session=session,
        deferred_at_close=_deferred_at_close,
        period_count=max((row.period for row in cash_flows), default=0),
        waterfall_paydowns_by_period=_waterfall_paydowns_by_period,
        float_topups_by_period={},
    )
    # What the sponsor's side received and put in (FOLLOWUPS 285): a table
    # of what this run paid, stored beside the other deal-level results.
    await _persist_sponsor_earnings(
        deal_uuid=deal_uuid,
        session=session,
        table=_sponsor_earnings_table(
            deal_model=deal_model,
            module_states=module_states,
            result_rows=result_rows,
            last_period=max((row.period for row in cash_flows), default=0),
            deferred_at_close=_deferred_at_close,
            deferred_paydowns=_waterfall_paydowns_by_period,
            am_fees=_am_fee_by_period,
            leftover_fees=_leftover_fees,
            gp_cashflows=gp_cashflows,
        ),
        yearly_cash=_yearly_cash_table(
            cash_flows=cash_flows,
            capital_modules=capital_modules,
            waterfall_tiers=waterfall_tiers,
            result_rows=result_rows,
            deferred_paydowns=_waterfall_paydowns_by_period,
            am_fees=_am_fee_by_period,
            leftover_fees=_leftover_fees,
            found_money=_found_money_by_period,
            module_states=module_states,
        ),
    )
    distribution_report = _build_investor_distribution_report(
        deal_uuid=deal_uuid,
        capital_modules=capital_modules,
        result_rows=result_rows,
    )

    _deferred_dev_fee_paydown_total = sum(
        _waterfall_paydowns_by_period.values(), ZERO
    )

    summary = {
        "deal_model_id": str(deal_uuid),
        "deferred_dev_fee_paydown_total": _deferred_dev_fee_paydown_total,
        "capital_module_count": len(capital_modules),
        "waterfall_tier_count": len(waterfall_tiers),
        "cash_flow_count": len(cash_flows),
        "waterfall_result_count": len(result_rows),
        "lp_irr_pct": lp_irr_pct,
        "gp_irr_pct": gp_irr_pct,
        "equity_multiple": equity_multiple,
        "cash_on_cash_year_1_pct": cash_on_cash_year_1_pct,
        "dscr": levered_metrics["dscr"],
        "project_irr_levered": levered_metrics["project_irr_levered"],
        "distribution_report": distribution_report,
    }

    session.add(
        WorkflowRunManifest(
            scenario_id=deal_uuid,
            engine="waterfall",
            inputs_json=_json_ready(
                {
                    "model_id": str(deal_uuid),
                    "project_type": _enum_value(deal_model.project_type),
                    "capital_module_count": len(capital_modules),
                    "waterfall_tier_count": len(waterfall_tiers),
                    "cash_flow_count": len(cash_flows),
                }
            ),
            outputs_json=_json_ready(summary),
        )
    )
    await session.flush()

    return summary


async def _ensure_equity_and_tiers(
    deal_uuid: UUID,
    deal_model: Scenario,
    session: AsyncSession,
) -> None:
    """Auto-create a synthetic equity module and/or waterfall tiers when missing.

    If no equity CapitalModule exists: creates a common_equity module for the org
    at $0 commitment (residual interest only — org is 100% owner by default).

    If no WaterfallTier rows exist: auto-generates one debt_service tier per
    debt module (ordered by stack_position) plus a residual tier (100% GP/owner).

    Both synthetic objects are marked with notes so they're identifiable.
    """
    capital_modules = sorted(
        deal_model.capital_modules,
        key=lambda m: (m.stack_position, str(m.id)),
    )
    equity_modules = [m for m in capital_modules if _is_equity_module(m)]
    debt_modules = [m for m in capital_modules if _is_debt_module(m)]

    # Auto-create equity per project: every project on the scenario should
    # have at least one equity module attached via the junction. Multi-
    # project deals routinely end up with one project covered (e.g. P2 has
    # its own clone) while another (P1) is orphaned because the original
    # equity module's junction was never wired up. Walk the projects, check
    # junction coverage, and create a per-project synthetic only where
    # needed. Single-project scenarios behave identically to before.
    from app.models.capital import CapitalModuleProject as _CMP_eq
    _scn_projects = list((await session.execute(
        select(Project).where(Project.scenario_id == deal_uuid)
    )).scalars())
    _equity_ids = [m.id for m in equity_modules]
    _projects_with_equity: set = set()
    if _equity_ids and _scn_projects:
        _projects_with_equity = set((await session.execute(
            select(_CMP_eq.project_id).where(
                _CMP_eq.capital_module_id.in_(_equity_ids),
            )
        )).scalars())
    _projects_missing_equity = [
        p for p in _scn_projects if p.id not in _projects_with_equity
    ]

    synthetic_equity: CapitalModule | None = None
    if _projects_missing_equity:
        max_position = max((m.stack_position for m in capital_modules), default=0)
        synthetic_equity = CapitalModule(
            scenario_id=deal_uuid,
            label="Owner Equity",
            vehicle_type=VehicleType.equity.value,
            equity_role=EquityRole.gp.value,
            stack_position=max_position + 1,
            source={"amount": "0", "notes": "Auto-created: org is 100% owner (no cash-in equity source configured)"},
            carry={"carry_type": "none"},
            exit_terms={"exit_type": "profit_share", "trigger": "ongoing", "profit_share_pct": 100},
            active_phase_start="acquisition",
            active_phase_end="exit",
        )
        session.add(synthetic_equity)
        await session.flush()
        # Attach to every project that lacked equity coverage. The per-project
        # default keeps each project's equity siloed; users opt into sharing
        # via the Add Project drawer's share-source checkbox.
        for _ep in _projects_missing_equity:
            session.add(_CMP_eq(
                capital_module_id=synthetic_equity.id,
                project_id=_ep.id,
                amount=Decimal("0"),
                active_from="acquisition",
                active_to="exit",
                auto_size=False,
            ))
        await session.flush()
        capital_modules.append(synthetic_equity)
        equity_modules.append(synthetic_equity)

    # Phase B: read the deferred Dev Fee balance once so we can decide
    # whether to auto-seed a `deferred_developer_fee` tier between debt
    # service and residual.
    _deferred_at_close_for_tier = _read_deferred_dev_fee_at_close(deal_model)

    # Auto-create tiers if none exist
    if not deal_model.waterfall_tiers:
        priority = 1
        # One debt_service tier per debt module, linked by capital_module_id
        for debt_module in debt_modules:
            session.add(WaterfallTier(
                scenario_id=deal_uuid,
                capital_module_id=debt_module.id,
                priority=priority,
                tier_type=WaterfallTierType.debt_service,
                lp_split_pct=Decimal("0"),
                gp_split_pct=Decimal("0"),
                description=f"Auto: debt service for {debt_module.label}",
            ))
            priority += 1
        # Phase B: deferred Dev Fee paydown tier sits between debt service
        # and residual. Only seeded when the scenario actually has a
        # deferred Dev Fee balance > 0; capital_module_id stays NULL
        # because the balance isn't held on a module.
        if _deferred_at_close_for_tier > ZERO:
            session.add(WaterfallTier(
                scenario_id=deal_uuid,
                capital_module_id=None,
                priority=priority,
                tier_type=WaterfallTierType.deferred_developer_fee,
                lp_split_pct=Decimal("0"),
                gp_split_pct=Decimal("0"),
                description="Auto: deferred Developer Fee paydown",
            ))
            priority += 1
        # Residual: split based on actual equity role composition.
        # LP-only deal → 100% LP. GP-only or synthetic owner → 100% GP.
        # Mixed → proportional to committed amounts (80/20 LP/GP if both zero).
        _lp_only = bool(equity_modules) and all(
            str(getattr(m, "equity_role", "") or "").lower() == "lp"
            for m in equity_modules
        )
        _gp_only = not equity_modules or all(
            str(getattr(m, "equity_role", "") or "").lower() == "gp"
            for m in equity_modules
        )
        if _lp_only:
            _res_lp, _res_gp = Decimal("100"), Decimal("0")
            _res_desc = "Auto: residual cash flow to LP equity (100% LP)"
        elif _gp_only:
            _res_lp, _res_gp = Decimal("0"), Decimal("100")
            _res_desc = "Auto: residual cash flow to owner (100% GP)"
        else:
            # Mixed LP + GP: proportional to committed amounts; 80/20 if both zero
            _lp_amt = sum(
                Decimal(str((m.source or {}).get("amount") or 0))
                for m in equity_modules
                if str(getattr(m, "equity_role", "") or "").lower() == "lp"
            )
            _gp_amt = sum(
                Decimal(str((m.source or {}).get("amount") or 0))
                for m in equity_modules
                if str(getattr(m, "equity_role", "") or "").lower() == "gp"
            )
            _total = _lp_amt + _gp_amt
            if _total > Decimal("0"):
                _res_lp = (_lp_amt / _total * Decimal("100")).quantize(Decimal("0.01"))
            else:
                _res_lp = Decimal("80")
            _res_gp = (Decimal("100") - _res_lp).quantize(Decimal("0.01"))
            _res_desc = f"Auto: residual cash flow ({_res_lp}% LP / {_res_gp}% GP)"
        session.add(WaterfallTier(
            scenario_id=deal_uuid,
            capital_module_id=None,
            priority=priority,
            tier_type=WaterfallTierType.residual,
            lp_split_pct=_res_lp,
            gp_split_pct=_res_gp,
            description=_res_desc,
        ))
        await session.flush()
    else:
        # Existing custom waterfall: still inject a deferred Dev Fee tier
        # ahead of residual when the scenario has a deferred balance and
        # no such tier exists yet. Bumping residual's priority keeps the
        # ordering invariant (debt → deferred Dev Fee → residual).
        if _deferred_at_close_for_tier > ZERO:
            existing = list(deal_model.waterfall_tiers)
            has_deferred = any(
                _enum_value(t.tier_type)
                == WaterfallTierType.deferred_developer_fee.value
                for t in existing
            )
            if not has_deferred:
                residual_tiers = [
                    t for t in existing
                    if _enum_value(t.tier_type) == WaterfallTierType.residual.value
                ]
                if residual_tiers:
                    insert_priority = min(t.priority for t in residual_tiers)
                    for t in existing:
                        if t.priority >= insert_priority:
                            t.priority += 1
                else:
                    insert_priority = max(
                        (t.priority for t in existing), default=0
                    ) + 1
                session.add(WaterfallTier(
                    scenario_id=deal_uuid,
                    capital_module_id=None,
                    priority=insert_priority,
                    tier_type=WaterfallTierType.deferred_developer_fee,
                    lp_split_pct=Decimal("0"),
                    gp_split_pct=Decimal("0"),
                    description="Auto: deferred Developer Fee paydown",
                ))
                await session.flush()
        # A loan paid from leftover cash is only ever paid through its debt
        # tier, so one added after the waterfall was set up gets a tier
        # after the last debt tier (ahead of the equity tiers).
        existing = list((await session.execute(
            select(WaterfallTier).where(WaterfallTier.scenario_id == deal_uuid)
        )).scalars())
        targeted = {t.capital_module_id for t in existing if t.capital_module_id}
        missing = [
            m for m in debt_modules
            if m.id not in targeted and leftover_cash_terms(m.source) is not None
        ]
        if missing:
            debt_priorities = [
                t.priority for t in existing
                if _enum_value(t.tier_type) == WaterfallTierType.debt_service.value
            ]
            insert_priority = (max(debt_priorities) + 1) if debt_priorities else 1
            for t in existing:
                if t.priority >= insert_priority:
                    t.priority += len(missing)
            for offset, m in enumerate(missing):
                session.add(WaterfallTier(
                    scenario_id=deal_uuid,
                    capital_module_id=m.id,
                    priority=insert_priority + offset,
                    tier_type=WaterfallTierType.debt_service,
                    lp_split_pct=Decimal("0"),
                    gp_split_pct=Decimal("0"),
                    description=f"Auto: paid from leftover cash for {m.label}",
                ))
            await session.flush()


async def get_waterfall_distribution_report(
    deal_model_id: UUID | str, session: AsyncSession
) -> dict[str, Any]:
    deal_uuid = UUID(str(deal_model_id))
    deal_model = await _load_deal_context(session, deal_uuid)
    if deal_model is None:
        raise ValueError(f"Scenario {deal_uuid} was not found")

    capital_modules = sorted(
        deal_model.capital_modules,
        key=lambda module: (module.stack_position, module.label.lower(), str(module.id)),
    )
    result_rows = list(
        (
            await session.execute(
                select(WaterfallResult)
                .where(WaterfallResult.scenario_id == deal_uuid)
                .order_by(WaterfallResult.period.asc(), WaterfallResult.id.asc())
            )
        ).scalars()
    )
    return _build_investor_distribution_report(
        deal_uuid=deal_uuid,
        capital_modules=capital_modules,
        result_rows=result_rows,
    )


def _build_investor_distribution_report(
    *,
    deal_uuid: UUID,
    capital_modules: list[CapitalModule],
    result_rows: list[WaterfallResult],
) -> dict[str, Any]:
    rows_by_module: dict[UUID, list[WaterfallResult]] = {}
    total_cash_distributed = ZERO
    for row in sorted(result_rows, key=lambda item: (item.period, str(item.id))):
        rows_by_module.setdefault(row.capital_module_id, []).append(row)
        total_cash_distributed = _q(total_cash_distributed + _to_decimal(row.cash_distributed))

    investors: list[dict[str, Any]] = []
    for module in capital_modules:
        module_rows = rows_by_module.get(module.id, [])
        timeline: list[dict[str, Any]] = []
        total_distributed = ZERO
        year_one_distributions = ZERO
        running_cumulative = ZERO
        current_period: int | None = None
        current_period_distribution = ZERO
        latest_party_irr_pct: Decimal | None = None

        for row in module_rows:
            period = int(row.period)
            cash_distributed = _to_decimal(row.cash_distributed)
            total_distributed = _q(total_distributed + cash_distributed)
            if period in range(0, 12):
                year_one_distributions = _q(year_one_distributions + max(cash_distributed, ZERO))
            if row.party_irr_pct is not None:
                latest_party_irr_pct = _to_decimal(row.party_irr_pct)

            if current_period is None:
                current_period = period
            if period != current_period:
                running_cumulative = _q(running_cumulative + current_period_distribution)
                timeline.append(
                    {
                        "period": current_period,
                        "cash_distributed": current_period_distribution,
                        "cumulative_distributed": running_cumulative,
                    }
                )
                current_period = period
                current_period_distribution = ZERO
            current_period_distribution = _q(current_period_distribution + cash_distributed)

        if current_period is not None:
            running_cumulative = _q(running_cumulative + current_period_distribution)
            timeline.append(
                {
                    "period": current_period,
                    "cash_distributed": current_period_distribution,
                    "cumulative_distributed": running_cumulative,
                }
            )

        committed_capital = _resolve_committed_capital(module)
        equity_multiple = (
            _q(total_distributed / committed_capital)
            if committed_capital is not None and committed_capital > ZERO
            else None
        )
        cash_on_cash_year_1_pct = (
            _q((year_one_distributions / committed_capital) * HUNDRED)
            if committed_capital is not None and committed_capital > ZERO
            else None
        )
        share_of_total_distributions_pct = (
            _q((total_distributed / total_cash_distributed) * HUNDRED)
            if total_cash_distributed > ZERO
            else None
        )

        investors.append(
            {
                "capital_module_id": module.id,
                "investor_name": module.label,
                "vehicle_type": _enum_value(module.vehicle_type),
                "stack_position": module.stack_position,
                "committed_capital": committed_capital,
                "total_cash_distributed": total_distributed,
                "ending_cumulative_distributed": running_cumulative,
                "latest_party_irr_pct": latest_party_irr_pct,
                "equity_multiple": equity_multiple,
                "cash_on_cash_year_1_pct": cash_on_cash_year_1_pct,
                "share_of_total_distributions_pct": share_of_total_distributions_pct,
                "timeline": timeline,
            }
        )

    return {
        "scenario_id": str(deal_uuid),
        "investor_count": len(investors),
        "total_cash_distributed": total_cash_distributed,
        "investors": investors,
    }


def _resolve_committed_capital(module: CapitalModule) -> Decimal | None:
    if not isinstance(module.source, dict):
        return None
    amount = module.source.get("amount")
    if amount in (None, ""):
        return None
    return _q(_to_decimal(amount))


async def _apply_levered_metrics(
    deal_model_id: UUID, session: AsyncSession
) -> dict[str, Decimal | None]:
    cash_flows = list(
        (
            await session.execute(
                select(CashFlow)
                .where(CashFlow.scenario_id == deal_model_id)
                .order_by(CashFlow.period.asc())
            )
        ).scalars()
    )
    if not cash_flows:
        return {"dscr": None, "project_irr_levered": None}

    debt_service_rows = (
        await session.execute(
            select(WaterfallResult.period, WaterfallResult.cash_distributed)
            .join(WaterfallTier, WaterfallTier.id == WaterfallResult.tier_id)
            .where(
                WaterfallResult.scenario_id == deal_model_id,
                WaterfallTier.tier_type == WaterfallTierType.debt_service.value,
            )
        )
    ).all()
    debt_service_by_period: dict[int, Decimal] = {}
    for period, cash_distributed in debt_service_rows:
        debt_service_by_period[period] = _q(
            debt_service_by_period.get(period, ZERO) + _to_decimal(cash_distributed)
        )

    # Default-project scope: the waterfall engine's IRR write targets the
    # scenario's default project's output row. Multi-project waterfall IRR
    # is deferred (Phase 2f+).
    outputs = (
        await session.execute(
            select(OperationalOutputs)
            .join(Project, Project.id == OperationalOutputs.project_id)
            .where(OperationalOutputs.scenario_id == deal_model_id)
            .order_by(Project.created_at.asc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if outputs is None:
        _default_pid = (
            await session.execute(
                select(Project.id)
                .where(Project.scenario_id == deal_model_id)
                .order_by(Project.created_at.asc())
                .limit(1)
            )
        ).scalar_one_or_none()
        outputs = OperationalOutputs(
            scenario_id=deal_model_id, project_id=_default_pid
        )
        session.add(outputs)

    # unlevered_cashflows keyed by period — scope to default project so
    # multi-project rows with the same period don't collide on dict insert
    # (last-write-wins for shared period numbers between projects).
    _default_pid_for_unlevered = outputs.project_id
    unlevered_cashflows = {
        cash_flow.period: _to_decimal(cash_flow.net_cash_flow)
        for cash_flow in cash_flows
        if _default_pid_for_unlevered is None
        or cash_flow.project_id == _default_pid_for_unlevered
    }
    if outputs.project_irr_unlevered is None:
        outputs.project_irr_unlevered = _compute_xirr_pct(unlevered_cashflows) or ZERO

    # Phase E: cumulative_cash_flow in cashflow engine now starts at ZERO (per-period
    # draw events replace the old total_sources pre-seed). Waterfall reads the stored
    # cumulative_cash_flow values from CashFlow rows — no local re-seed needed.

    # Multi-project scope: WaterfallResult rows don't carry project_id today,
    # so debt_service_by_period[N] is the scenario-wide aggregate of DS for
    # period N (e.g. P1's $15.3K + P2's $27.9K = $43.2K). Applying that onto
    # any single project's row corrupts that project's per-project DS that
    # the cashflow engine wrote correctly via junction-overlaid sizing.
    #
    # The rewrite below only makes sense in single-project deals — there
    # waterfall_ds equals prior_debt_service in healthy cases, and may drop
    # below it when DSCR < 1 (waterfall caps actual cash distributed). For
    # multi-project deals we skip the in-place rewrite entirely; the
    # cashflow engine's per-project DS / NCF / cumulative are authoritative.
    # We still build levered_cashflows from the default project's rows so
    # IRR can be (re-)computed below.
    _default_pid = outputs.project_id
    _default_cashflows = [
        row for row in cash_flows
        if _default_pid is None or row.project_id == _default_pid
    ]
    _is_multi_project = (
        len({row.project_id for row in cash_flows if row.project_id is not None}) > 1
    )

    levered_cashflows: dict[int, Decimal] = {}
    # Trust the cashflow engine's authoritative values for debt_service,
    # net_cash_flow, and cumulative_cash_flow. The waterfall distributes
    # from post-DS net_cash_flow as available_cash, so WaterfallResult
    # cash_distributed for the debt_service tier is a residual NCF
    # allocation — NOT the PMT obligation. Overwriting debt_service here
    # corrupts DSCR and the cashflow display for both single- and
    # multi-project deals.
    for cash_flow in _default_cashflows:
        levered_cashflows[cash_flow.period] = _to_decimal(cash_flow.net_cash_flow)

    if outputs.noi_stabilized is None:
        stabilized_noi_annual = _annualized_median(
            [
                _to_decimal(row.noi)
                for row in _default_cashflows
                if _enum_value(row.period_type) == PeriodType.stabilized.value
                and _to_decimal(row.noi) > ZERO
            ]
        )
        if stabilized_noi_annual is not None:
            outputs.noi_stabilized = stabilized_noi_annual

    computed_dscr = _compute_dscr(_default_cashflows, outputs)
    if computed_dscr is not None:
        outputs.dscr = computed_dscr
    elif outputs.dscr is None:
        outputs.dscr = ZERO

    # The cash flow engine writes both IRRs from the levered / unlevered
    # series (app/engines/equity_flows.py); NCF alone is neither, so it is
    # only a fallback when nothing was written.
    levered_irr = _compute_xirr_pct(levered_cashflows)
    if outputs.project_irr_levered is not None:
        pass
    elif levered_irr is not None:
        outputs.project_irr_levered = levered_irr
    else:
        outputs.project_irr_levered = (
            _to_decimal(outputs.project_irr_unlevered)
            if outputs.project_irr_unlevered is not None
            else ZERO
        )

    outputs.computed_at = datetime.now(timezone.utc)
    await session.flush()

    return {
        "dscr": _to_decimal(outputs.dscr) if outputs.dscr is not None else None,
        "project_irr_levered": (
            _to_decimal(outputs.project_irr_levered)
            if outputs.project_irr_levered is not None
            else None
        ),
    }


async def _load_payoff_fractions(session: AsyncSession, deal_model_id: UUID) -> dict[UUID, Decimal]:
    """Module id → payoff balance at sale ÷ principal, from the cash flow
    engine's informational exit items.

    A loan several properties share has one item per property. Their shares
    can owe different fractions (one share paid down when the loan converted
    or was replaced, another not), so the loan's fraction is what all the
    shares owe over what all of them borrowed."""
    from app.models.cashflow import CashFlowLineItem

    rows = (
        await session.execute(
            select(CashFlowLineItem.adjustments, CashFlowLineItem.net_amount).where(
                CashFlowLineItem.scenario_id == deal_model_id,
                CashFlowLineItem.label.like("Loan Payoff Balance — %"),
            )
        )
    ).all()
    out: dict[UUID, Decimal] = {}
    owed: dict[UUID, Decimal] = {}
    borrowed: dict[UUID, Decimal] = {}
    shares: dict[UUID, int] = {}
    unknown: set[UUID] = set()      # a share with no principal on record
    for adj, net_amount in rows:
        adj = adj or {}
        if adj.get("detail") != "loan_payoff_balance":
            continue
        try:
            module_id = UUID(str(adj["capital_module_id"]))
            out[module_id] = Decimal(str(adj["payoff_fraction"]))
        except (KeyError, ValueError, ArithmeticError):
            continue
        shares[module_id] = shares.get(module_id, 0) + 1
        try:
            principal = Decimal(str(adj["principal"]))
        except (KeyError, ValueError, ArithmeticError):
            principal = ZERO
        if principal <= ZERO:
            unknown.add(module_id)
            continue
        owed[module_id] = owed.get(module_id, ZERO) + Decimal(str(net_amount or 0))
        borrowed[module_id] = borrowed.get(module_id, ZERO) + principal
    for module_id, count in shares.items():
        if count > 1 and module_id not in unknown:
            out[module_id] = owed[module_id] / borrowed[module_id]
    return out


async def _load_deal_context(session: AsyncSession, deal_model_id: UUID) -> Scenario | None:
    # `populate_existing=True` forces SQLAlchemy to refresh collections
    # on a Scenario already in the identity map — `_ensure_equity_and_tiers`
    # mutates the session between two consecutive _load calls, so without
    # this the second load returns the cached empty collections.
    result = await session.execute(
        select(Scenario)
        .options(
            selectinload(Scenario.capital_modules),
            selectinload(Scenario.waterfall_tiers),
            selectinload(Scenario.cash_flows),
            selectinload(Scenario.projects).selectinload(Project.operational_inputs),
            # Phase B: deferred Dev Fee balance is read from the auto Dev Fee
            # UseLine's dev_fee_binding_context["deferred"] field.
            selectinload(Scenario.projects).selectinload(Project.use_lines),
        )
        .where(Scenario.id == deal_model_id)
        .execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


def _read_deferred_dev_fee_at_close(deal_model: Scenario) -> Decimal:
    """Read the DDF opening balance from the deferred_developer_fee capital modules'
    source amounts — i.e. what was actually contributed as a source and needs to be
    repaid from operating cash flows.

    A deferred fee source belongs to one property, so a deal with several
    properties can hold several of them: the balance is all of them together.

    Returns ZERO when no DDF module exists or their amounts are zero (deal has no
    deferred-fee capital contribution).
    """
    total = ZERO
    for module in (deal_model.capital_modules or []):
        vt = (getattr(module, "vehicle_type", None) or "").replace("VehicleType.", "")
        if vt == "deferred_developer_fee":
            total += max(ZERO, _to_decimal((module.source or {}).get("amount", 0)))
    return total


def _read_found_money_periods(
    outputs: OperationalOutputs | None,
) -> dict[int, Decimal]:
    """Read pre-resolved `found_money_periods` from
    `OperationalOutputs.float_earnings_series` (written by cashflow.py).

    The cashflow engine resolves each float source's `waterfall_milestone_id`
    to a period number and persists the aggregate as
    `float_earnings_series["found_money_periods"] = {str(period): amount}`.

    One property's row; `compute_waterfall` adds up every property's.
    """
    series = (outputs.float_earnings_series or {}) if outputs else {}
    raw = series.get("found_money_periods") or {}
    out: dict[int, Decimal] = {}
    for k, v in raw.items():
        try:
            p = int(k)
        except (TypeError, ValueError):
            continue
        out[p] = out.get(p, ZERO) + _to_decimal(v)
    return out


async def _persist_deferred_dev_fee_balance(
    *,
    deal_uuid: UUID,
    session: AsyncSession,
    deferred_at_close: Decimal,
    period_count: int,
    waterfall_paydowns_by_period: dict[int, Decimal],
    float_topups_by_period: dict[int, Decimal],
) -> None:
    """Build the deferred Dev Fee balance schedule and persist it onto the
    scenario's default-project OperationalOutputs row.

    Writes `None` to clear stale state when there is no deferred balance to
    track (no auto Dev Fee row, or fully funded at close).
    """
    outputs_row = (
        await session.execute(
            select(OperationalOutputs)
            .join(Project, Project.id == OperationalOutputs.project_id)
            .where(OperationalOutputs.scenario_id == deal_uuid)
            .order_by(Project.created_at.asc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if outputs_row is None:
        # `_apply_levered_metrics` ran before us and would have created an
        # OO row — if there's still none here, the scenario has no
        # projects (e.g. legacy data); nothing to persist.
        return

    if deferred_at_close <= ZERO or period_count <= 0:
        outputs_row.dev_fee_balance_series = None
        await session.flush()
        return

    schedule = compute_deferred_balance_schedule(
        deferred_at_close=deferred_at_close,
        period_count=int(period_count) + 1,
        waterfall_paydowns_by_period=waterfall_paydowns_by_period,
        float_topups_by_period=float_topups_by_period,
    )
    outputs_row.dev_fee_balance_series = serialize_balance_result(schedule)
    await session.flush()


def _sponsor_earnings_table(
    *,
    deal_model: Scenario,
    module_states: list[ModuleState],
    result_rows: list[WaterfallResult],
    last_period: int,
    deferred_at_close: Decimal,
    deferred_paydowns: dict[int, Decimal],
    am_fees: dict[int, Decimal],
    leftover_fees: dict[UUID, dict[int, Decimal]],
    gp_cashflows: dict[int, Decimal],
) -> dict | None:
    """Gather this run's payments to the sponsor's side for
    ``app.engines.sponsor_earnings.build_sponsor_earnings``."""
    from app.engines.sponsor_earnings import HeldLoan, build_sponsor_earnings

    fee_lines = sum(
        (
            _to_decimal(ul.amount)
            for project in (deal_model.projects or [])
            for ul in (getattr(project, "use_lines", None) or [])
            if getattr(ul, "is_auto_dev_fee", False) or getattr(ul, "is_auto_acquisition_fee", False)
        ),
        ZERO,
    )
    fees_behind: list[tuple[str, dict[int, Decimal]]] = []
    held: dict[UUID, HeldLoan] = {}
    for state in module_states:
        module = state.module
        src = module.source or {}
        fees = state.leftover.fees if state.leftover is not None else ()
        raws = fee_after_raw(src.get("leftover_cash"))
        for k, fee in enumerate(fees):
            paid = state.fee_paid_by_period[k] if k < len(state.fee_paid_by_period) else {}
            if k < len(raws) and raws[k].get("to_sponsor") and paid:
                fees_behind.append((fee.label, dict(paid)))
        if _is_debt_module(module) and src.get("held_by_sponsor"):
            held[module.id] = HeldLoan(
                label=module.label,
                amount=_to_decimal(state.cumulative_contributed),
                leftover_cash=bool(src.get("leftover_cash")),
                stated=_to_decimal(src.get("amount") or 0),
            )
    for row in result_rows:
        loan = held.get(row.capital_module_id)
        if loan is not None:
            loan.received_by_period[row.period] = (
                loan.received_by_period.get(row.period, ZERO) + _to_decimal(row.cash_distributed)
            )
    return build_sponsor_earnings(
        last_period=last_period,
        fee_at_close=max(ZERO, fee_lines - deferred_at_close),
        deferred_fee_by_period=deferred_paydowns,
        asset_mgmt_fee_by_period=am_fees,
        fees_behind_loans=fees_behind,
        loans_held=list(held.values()),
        owner_by_period=gp_cashflows,
    )


def _yearly_cash_table(
    *,
    cash_flows: list[CashFlow],
    capital_modules: list[CapitalModule],
    waterfall_tiers: list[WaterfallTier],
    result_rows: list[WaterfallResult],
    deferred_paydowns: dict[int, Decimal],
    am_fees: dict[int, Decimal],
    leftover_fees: dict[UUID, dict[int, Decimal]],
    found_money: dict[int, Decimal],
    module_states: list[ModuleState] | None = None,
) -> dict | None:
    """Gather this run's cash by month and who the waterfall paid, in its
    own order, for ``app.engines.yearly_cash.build_yearly_cash``."""
    from app.engines.yearly_cash import MonthCash, Recipient, build_yearly_cash

    months = [
        MonthCash(
            period=cf.period, noi=_to_decimal(cf.noi), reserve=_to_decimal(cf.capex_reserve),
            debt_service=_to_decimal(cf.debt_service), net_cash_flow=_to_decimal(cf.net_cash_flow),
        )
        for cf in cash_flows
    ]
    module_by_id = {m.id: m for m in capital_modules}
    states_by_id = {st.module.id: st for st in module_states or []}
    by_module: dict[UUID, Recipient] = {}
    rows_by_tier: dict[UUID, list[WaterfallResult]] = {}
    for row in result_rows:
        rows_by_tier.setdefault(row.tier_id, []).append(row)
    recipients: list[Recipient] = []
    if am_fees:
        recipients.append(Recipient("Asset management fee", "asset_mgmt_fee", dict(am_fees)))
    deferred_added = False
    for tier in waterfall_tiers:
        if _enum_value(tier.tier_type) == WaterfallTierType.deferred_developer_fee.value:
            if not deferred_added and deferred_paydowns:
                recipients.append(Recipient("Deferred developer fee", "deferred_fee", dict(deferred_paydowns)))
                deferred_added = True
            continue
        for row in rows_by_tier.get(tier.id, []):
            module = module_by_id.get(row.capital_module_id)
            if module is None:
                continue
            rec = by_module.get(module.id)
            if rec is None:
                rec = Recipient(module.label, "loan" if _is_debt_module(module) else "owner")
                by_module[module.id] = rec
                recipients.append(rec)
                state = states_by_id.get(module.id)
                terms = state.leftover if state is not None else None
                if terms is not None and terms.deposit is not None and state.deposit_paid_by_period:
                    # Taken ahead of the loan: listed just before it.
                    recipients.insert(len(recipients) - 1, Recipient(
                        terms.deposit.label, "fee", dict(state.deposit_paid_by_period)))
                # Each fee behind the loan, in the order paid.
                for k, fee in enumerate(terms.fees if terms is not None else ()):
                    part = state.fee_paid_by_period[k] if k < len(state.fee_paid_by_period) else {}
                    if part:
                        recipients.append(Recipient(fee.label, "fee", dict(part)))
            rec.by_period[row.period] = rec.by_period.get(row.period, ZERO) + _to_decimal(row.cash_distributed)
    # The interest each leftover-cash loan was charged, in lien order.
    juniors = sorted(
        (s for s in module_states or [] if s.leftover is not None and s.interest_by_period),
        key=lambda s: (getattr(s.module, "stack_position", 0) or 0, s.module.label or ""),
    )
    return build_yearly_cash(
        months=months, recipients=recipients, found_money_by_period=found_money,
        junior_interest=[(s.module.label, dict(s.interest_by_period)) for s in juniors],
    )


async def _persist_sponsor_earnings(
    *, deal_uuid: UUID, session: AsyncSession, table: dict | None,
    yearly_cash: dict | None = None,
) -> None:
    """Store the sponsor earnings and yearly cash tables on the scenario's
    default-project OperationalOutputs row (None clears a stale one)."""
    outputs_row = (
        await session.execute(
            select(OperationalOutputs)
            .join(Project, Project.id == OperationalOutputs.project_id)
            .where(OperationalOutputs.scenario_id == deal_uuid)
            .order_by(Project.created_at.asc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if outputs_row is None:
        return
    outputs_row.sponsor_earnings = table
    outputs_row.yearly_cash = yearly_cash
    await session.flush()


def _resolve_total_project_cost(
    outputs_rows: list[OperationalOutputs], cash_flows: list[CashFlow]
) -> Decimal:
    """The deal's total project cost, which sizes a source given as a share
    of it (`pct_of_total_cost`).

    Each property's outputs row holds its own cost; the deal's is their sum,
    as `underwriting_rollup.rollup_summary` totals it (FOLLOWUPS 404: before,
    a deal with several properties took one property's). Until every row
    has a cost, it is what the cash flow rows run short, every property's
    rows together. One property: its own row's cost, as always.
    """
    if outputs_rows and all(row.total_project_cost is not None for row in outputs_rows):
        return sum((_to_decimal(row.total_project_cost) for row in outputs_rows), ZERO)

    negative_periods = [
        -_to_decimal(row.net_cash_flow)
        for row in cash_flows
        if _to_decimal(row.net_cash_flow) < ZERO
    ]
    return _q(sum(negative_periods, ZERO))


def _build_module_states(
    capital_modules: list[CapitalModule], total_project_cost: Decimal
) -> list[ModuleState]:
    states: list[ModuleState] = []
    for module in capital_modules:
        source = CapitalSourceSchema.model_validate(module.source or {})
        carry = CapitalCarrySchema.model_validate(module.carry or {"carry_type": "none"})
        exit_terms = CapitalExitSchema.model_validate(
            module.exit_terms or {"exit_type": "full_payoff", "trigger": "sale"}
        )
        commitment = _resolve_commitment(source, total_project_cost)
        leftover = leftover_cash_terms(module.source) if _is_debt_module(module) else None
        states.append(
            ModuleState(
                module=module,
                source=source,
                carry=carry,
                exit_terms=exit_terms,
                commitment=commitment,
                leftover=leftover,
                fund_left=(
                    fund_paying_interest(module.source, commitment) if leftover is not None else ZERO
                ),
            )
        )
    return states


def _resolve_commitment(source: CapitalSourceSchema, total_project_cost: Decimal) -> Decimal:
    if source.amount is not None:
        return _q(source.amount)
    if source.pct_of_total_cost is not None:
        return _q(total_project_cost * _percent(source.pct_of_total_cost))
    if source.draws:
        return _q(sum((_to_decimal(draw.amount) for draw in source.draws), ZERO))
    return ZERO


def _allocate_equity_first(
    required_amount: Decimal,
    phase_name: str,
    module_states: list[ModuleState],
    equity_states: list[ModuleState],
    quota: list[Decimal],
) -> dict[UUID, Decimal]:
    """Capital call: equity's remaining quota first (``quota[0]``, mutated),
    then the usual stack-order allocation for the rest."""
    required = _q(required_amount)
    own = _q(min(required, max(quota[0], ZERO))) if equity_states else ZERO
    allocations: dict[UUID, Decimal] = {state.module.id: ZERO for state in module_states}
    if own > ZERO:
        quota[0] = _q(quota[0] - own)
        for mid, amt in _allocate_capital_calls(own, phase_name, equity_states).items():
            allocations[mid] = _q(allocations[mid] + amt)
    rest = _q(required - own)
    if rest > ZERO:
        for mid, amt in _allocate_capital_calls(rest, phase_name, module_states).items():
            allocations[mid] = _q(allocations[mid] + amt)
    return allocations


def _allocate_capital_calls(
    required_amount: Decimal, phase_name: str, module_states: list[ModuleState]
) -> dict[UUID, Decimal]:
    remaining = _q(required_amount)
    allocations: dict[UUID, Decimal] = {state.module.id: ZERO for state in module_states}

    ordered_states = sorted(
        module_states,
        key=lambda state: (
            1 if not _module_active_for_phase(state.module, phase_name) else 0,
            # Equity is the residual funder: loans and grants fund ahead of
            # it whatever its stack position (an auto-created Owner Equity
            # at stack 1 used to absorb every call, so the loan was never
            # drawn and never repaid).
            1 if _is_equity_module(state.module) else 0,
            state.module.stack_position,
            state.module.label.lower(),
        ),
    )

    for idx, state in enumerate(ordered_states):
        if remaining <= ZERO:
            break
        if not _module_active_for_phase(state.module, phase_name):
            continue
        if state.source.construction_retirement:
            # A takeout loan funds through the refinance event already in
            # the cash flow, not through capital calls.
            continue

        remaining_commitment = _q(max(state.commitment - state.cumulative_contributed, ZERO))
        if remaining_commitment <= ZERO and _is_equity_module(state.module):
            # Pro-rata split across uncapped active equity modules from this position forward.
            # Without this, the first uncapped module absorbs all remaining, leaving sibling
            # equity modules with outstanding_principal=0 and zero distributions.
            uncapped_ahead = [
                s for s in ordered_states[idx:]
                if _is_equity_module(s.module)
                and _module_active_for_phase(s.module, phase_name)
                and _q(max(s.commitment - s.cumulative_contributed, ZERO)) <= ZERO
            ]
            n = Decimal(len(uncapped_ahead)) if uncapped_ahead else Decimal("1")
            remaining_commitment = _q(remaining / n)

        contribution = _q(min(remaining, remaining_commitment))
        if contribution <= ZERO:
            continue

        state.cumulative_contributed = _q(state.cumulative_contributed + contribution)
        state.outstanding_principal = _q(state.outstanding_principal + contribution)
        allocations[state.module.id] = _q(allocations[state.module.id] + contribution)
        remaining = _q(remaining - contribution)

    if remaining > ZERO and module_states:
        fallback = next(
            (state for state in reversed(module_states) if _is_equity_module(state.module)),
            module_states[-1],
        )
        fallback.cumulative_contributed = _q(fallback.cumulative_contributed + remaining)
        fallback.outstanding_principal = _q(fallback.outstanding_principal + remaining)
        allocations[fallback.module.id] = _q(allocations[fallback.module.id] + remaining)

    return allocations


def _accrue_current_period_obligations(
    period: int, phase_name: str, module_states: list[ModuleState],
    revenue: Decimal = ZERO,
) -> None:
    for state in module_states:
        if state.leftover is not None:
            # The closing month is no loan month: nothing builds up in it,
            # as no scheduled loan pays in it (FOLLOWUPS 324 ruling 1).
            if phase_name == "acquisition":
                continue
            # Builds up whether or not the loan is "active" this phase:
            # the debt is owed until it is paid.
            before = state.accrued_interest_due
            # A twelfth of each year's fee and deposit, and the paydown
            # schedule's set-aside, from the month the loan funds.
            state.accrued_interest_due = junior_accrue(
                state.book, state.leftover, par=state.commitment,
                base=interest_base(
                    bool((state.module.source or {}).get("reserve_returned_at_payoff")),
                    state.commitment, state.cumulative_contributed, state.outstanding_principal,
                ),
                interest=state.accrued_interest_due, revenue=revenue,
                funded=state.cumulative_contributed > ZERO,
            )
            charged = state.accrued_interest_due - before
            # Its own fund pays the interest first, without touching cash;
            # what it pays is not due from the property (as a senior loan's
            # interest paid from the budget is not).
            from_fund = fund_pays(state.fund_left, state.accrued_interest_due)
            if from_fund > ZERO:
                state.accrued_interest_due = _q(state.accrued_interest_due - from_fund)
                state.fund_left = _q(state.fund_left - from_fund)
            if charged - from_fund > ZERO:
                state.interest_by_period[period] = (
                    state.interest_by_period.get(period, ZERO) + charged - from_fund
                )
            continue
        if state.outstanding_principal <= ZERO:
            continue
        if not _module_active_for_phase(state.module, phase_name):
            continue

        annual_rate = _annual_rate_decimal(state.source)
        if annual_rate <= ZERO:
            continue

        period_rate = _q(annual_rate / Decimal("12"))
        accrual = _q(state.outstanding_principal * period_rate)
        if accrual <= ZERO:
            continue

        if _is_debt_module(state.module):
            # A loan's interest and principal are paid in the cash flow's
            # debt service (net_cash_flow is already after them) and its
            # balance is repaid at sale from the payoff schedule. Accruing
            # here too charged the interest a second time, out of equity's
            # cash (fixed 2026-12-10).
            continue
        if _is_equity_module(state.module):
            state.accrued_pref_due = _q(state.accrued_pref_due + accrual)


def _lapse_leftover_obligations(module_states: list[ModuleState]) -> None:
    """End of a period before the sale: interest and fees that do not build
    up are dropped if they were not paid (FOLLOWUPS 285)."""
    for state in module_states:
        if state.leftover is None:
            continue
        if not state.leftover.cumulative:
            state.accrued_interest_due = ZERO
        junior_month_end(state.book, state.leftover)


def _write_leftover_fee_results(
    module_states: list[ModuleState], fees: dict[UUID, dict[int, Decimal]],
) -> None:
    """Persist what the fees behind a leftover-cash loan were paid
    (``source.leftover_cash_fee_paid`` = label, total and per projection
    year, all the fees together, plus ``by_fee`` when there are several),
    and the deposit ahead of it (``source.leftover_cash_deposit_paid``);
    each removed from a loan without it."""
    for state in module_states:
        src = dict(state.module.source or {})
        terms = state.leftover
        fees_behind = terms.fees if terms is not None else ()
        changed = False
        if not fees_behind:
            changed = src.pop("leftover_cash_fee_paid", None) is not None
        else:
            record = _paid_record(fees.get(state.module.id, {}))
            record["label"] = _joined_labels([f.label for f in fees_behind])
            if len(fees_behind) > 1:
                record["by_fee"] = [
                    {"label": f.label, **_paid_record(
                        state.fee_paid_by_period[k] if k < len(state.fee_paid_by_period) else {})}
                    for k, f in enumerate(fees_behind)
                ]
            src["leftover_cash_fee_paid"] = {"label": record.pop("label"), **record}
            changed = True
        if terms is not None and terms.deposit is not None:
            src["leftover_cash_deposit_paid"] = {
                "label": terms.deposit.label, **_paid_record(state.deposit_paid_by_period)}
            changed = True
        elif src.pop("leftover_cash_deposit_paid", None) is not None:
            changed = True
        if changed:
            state.module.source = src


def _paid_record(paid: dict[int, Decimal]) -> dict:
    """``{total, by_year}`` in whole dollars, from {period: amount}."""
    years: dict[int, Decimal] = {}
    for period, amount in paid.items():
        years[year_index(period)] = years.get(year_index(period), ZERO) + amount
    return {
        "total": str(_q(sum(paid.values(), ZERO)).quantize(Decimal("1"))),
        "by_year": [
            str(years.get(y, ZERO).quantize(Decimal("1")))
            for y in range((max(years) + 1) if years else 0)
        ],
    }


def _joined_labels(labels: list[str]) -> str:
    """'A', 'A and B', 'A, B and C'."""
    if len(labels) <= 1:
        return labels[0] if labels else "Fee"
    return ", ".join(labels[:-1]) + " and " + labels[-1]


def _states_for_tier(
    *,
    tier: WaterfallTier,
    all_states: list[ModuleState],
    equity_states: list[ModuleState],
    gp_proxy_state: ModuleState,
) -> list[ModuleState]:
    if tier.capital_module_id is not None:
        matched = [state for state in all_states if state.module.id == tier.capital_module_id]
        return matched or [gp_proxy_state]

    tier_type = _enum_value(tier.tier_type)
    if tier_type in {
        WaterfallTierType.pref_return.value,
        WaterfallTierType.return_of_equity.value,
        WaterfallTierType.catch_up.value,
        WaterfallTierType.irr_hurdle_split.value,
        WaterfallTierType.residual.value,
    }:
        return equity_states or [gp_proxy_state]

    return all_states or [gp_proxy_state]


def _apply_tier_distribution(
    *,
    tier: WaterfallTier,
    phase_name: str,
    period: int,
    available_cash: Decimal,
    target_states: list[ModuleState],
    gp_proxy_state: ModuleState,
    lp_cashflows: dict[int, Decimal],
    gp_cashflows: dict[int, Decimal],
    pool: LeftoverPool | None = None,
    fees_paid: dict[UUID, dict[int, Decimal]] | None = None,
) -> dict[UUID, Decimal]:
    allocations: dict[UUID, Decimal] = {state.module.id: ZERO for state in target_states}
    if available_cash <= ZERO:
        return allocations

    tier_type = _enum_value(tier.tier_type)

    if tier_type == WaterfallTierType.debt_service.value:
        remaining = available_cash
        for state in target_states:
            if not _is_debt_module(state.module):
                continue
            if state.leftover is not None:
                if phase_name == PeriodType.exit.value:
                    amount = _pay_leftover_cash_loan(state, phase_name, remaining, pool)
                    fee_parts = _settle_leftover_fees(state, remaining - amount, pool)
                    deposit = ZERO
                else:
                    pay = junior_pay(
                        state.book, state.leftover, principal=state.outstanding_principal,
                        interest=state.accrued_interest_due, cash=remaining,
                        pool_start=pool.start if pool else None,
                        taken=pool.taken if pool else ZERO,
                    )
                    amount = _q(pay.to_loan)
                    state.accrued_interest_due = _q(state.accrued_interest_due - pay.interest)
                    state.outstanding_principal = _q(
                        max(state.outstanding_principal - pay.principal, ZERO))
                    state.cumulative_distributed = _q(state.cumulative_distributed + amount)
                    fee_parts = [_q(x) for x in pay.fees]
                    deposit = _q(pay.deposit)
                    if pool is not None:
                        pool.taken = _q(pool.taken + pay.total)
                if amount > ZERO:
                    allocations[state.module.id] = _q(allocations[state.module.id] + amount)
                    remaining = _q(remaining - amount)
                left_deal = deposit + sum(fee_parts, ZERO)
                if left_deal > ZERO:
                    # Cash that left without being a distribution.
                    remaining = _q(remaining - left_deal)
                    if pool is not None:
                        pool.tier_fees = _q(pool.tier_fees + left_deal)
                fee_paid = sum(fee_parts, ZERO)
                if fee_paid > ZERO and fees_paid is not None:
                    by_period = fees_paid.setdefault(state.module.id, {})
                    by_period[period] = by_period.get(period, ZERO) + fee_paid
                while len(state.fee_paid_by_period) < len(fee_parts):
                    state.fee_paid_by_period.append({})
                for k, part in enumerate(fee_parts):
                    if part > ZERO:
                        state.fee_paid_by_period[k][period] = (
                            state.fee_paid_by_period[k].get(period, ZERO) + part)
                if deposit > ZERO:
                    state.deposit_paid_by_period[period] = (
                        state.deposit_paid_by_period.get(period, ZERO) + deposit)
                continue
            if not _module_active_for_phase(state.module, phase_name):
                continue

            due = ZERO
            payment_due = _payment_due_this_period(period, state.carry.payment_frequency)
            if payment_due or phase_name == PeriodType.exit.value:
                due += state.accrued_interest_due

            if phase_name == PeriodType.exit.value and state.exit_terms.exit_type in {
                "full_payoff",
                "tranche_payoff",
            }:
                # Repay the amortized balance on what this loan funded:
                # worked out once, then paid down by each sale row.
                if state.exit_due is None:
                    frac = state.payoff_fraction
                    state.exit_due = (
                        state.outstanding_principal
                        if frac is None
                        else _q(state.outstanding_principal * frac)
                    )
                due += state.exit_due

            amount = _q(min(remaining, due))
            if amount <= ZERO:
                continue

            interest_paid = _q(min(amount, state.accrued_interest_due))
            principal_paid = _q(amount - interest_paid)
            if state.exit_due is not None:
                state.exit_due = _q(max(state.exit_due - principal_paid, ZERO))
            state.accrued_interest_due = _q(state.accrued_interest_due - interest_paid)
            state.outstanding_principal = _q(max(state.outstanding_principal - principal_paid, ZERO))
            state.cumulative_distributed = _q(state.cumulative_distributed + amount)
            allocations[state.module.id] = _q(allocations[state.module.id] + amount)
            remaining = _q(remaining - amount)
        if (pool is not None and pool.surplus and tier.id == pool.surplus_tier
                and phase_name != PeriodType.exit.value):
            # What the share has left once every leftover-cash loan and fee
            # is paid redeems the loans marked for it (FOLLOWUPS 401).
            for state in pool.surplus:
                extra = _q(surplus_redemption(
                    state.leftover, state.outstanding_principal, remaining, pool.start, pool.taken))
                if extra <= ZERO:
                    continue
                state.outstanding_principal = _q(state.outstanding_principal - extra)
                state.cumulative_distributed = _q(state.cumulative_distributed + extra)
                allocations[state.module.id] = _q(allocations.get(state.module.id, ZERO) + extra)
                pool.taken = _q(pool.taken + extra)
                remaining = _q(remaining - extra)
        if (pool is not None and pool.owner_fees and tier.id == pool.surplus_tier
                and phase_name != PeriodType.exit.value):
            # Then the fees paid from the owner's part (FOLLOWUPS 405b), out
            # of whatever is left, no share limit: cash that leaves the deal.
            for state in pool.owner_fees:
                parts = [_q(x) for x in junior_owner_fees(state.book, state.leftover, remaining)]
                paid = sum(parts, ZERO)
                if paid <= ZERO:
                    continue
                remaining = _q(remaining - paid)
                pool.tier_fees = _q(pool.tier_fees + paid)
                if fees_paid is not None:
                    by_period = fees_paid.setdefault(state.module.id, {})
                    by_period[period] = by_period.get(period, ZERO) + paid
                while len(state.fee_paid_by_period) < len(parts):
                    state.fee_paid_by_period.append({})
                for k, part in enumerate(parts):
                    if part > ZERO:
                        state.fee_paid_by_period[k][period] = (
                            state.fee_paid_by_period[k].get(period, ZERO) + part)
        return allocations

    if tier_type == WaterfallTierType.pref_return.value:
        remaining = available_cash
        for state in target_states:
            if not _is_equity_module(state.module):
                continue
            if not _module_active_for_phase(state.module, phase_name):
                continue

            amount = _q(min(remaining, state.accrued_pref_due))
            if amount <= ZERO:
                continue

            state.accrued_pref_due = _q(state.accrued_pref_due - amount)
            state.cumulative_distributed = _q(state.cumulative_distributed + amount)
            allocations[state.module.id] = _q(allocations[state.module.id] + amount)
            if _is_gp_equity_module(state.module):
                _append_period_cashflow(gp_cashflows, period, amount)
            else:
                _append_period_cashflow(lp_cashflows, period, amount)
            remaining = _q(remaining - amount)
        return allocations

    if tier_type == WaterfallTierType.return_of_equity.value:
        remaining = available_cash
        for state in target_states:
            if not _module_active_for_phase(state.module, phase_name):
                continue
            if _is_debt_module(state.module) and phase_name != PeriodType.exit.value:
                continue
            if state.exit_terms.exit_type in NON_RETURN_OF_CAPITAL_EXIT_TYPES:
                continue

            amount = _q(min(remaining, state.outstanding_principal))
            if amount <= ZERO:
                continue

            state.outstanding_principal = _q(max(state.outstanding_principal - amount, ZERO))
            state.cumulative_distributed = _q(state.cumulative_distributed + amount)
            allocations[state.module.id] = _q(allocations[state.module.id] + amount)
            if _is_gp_equity_module(state.module):
                _append_period_cashflow(gp_cashflows, period, amount)
            elif _is_equity_module(state.module):
                _append_period_cashflow(lp_cashflows, period, amount)
            remaining = _q(remaining - amount)
        return allocations

    lp_split, gp_split = _normalized_splits(tier)

    if tier_type == WaterfallTierType.catch_up.value:
        total_lp_distributions = _positive_total(lp_cashflows)
        total_gp_distributions = _positive_total(gp_cashflows)
        target_gp_share = gp_split if (lp_split + gp_split) > ZERO else ONE
        gp_target_total = _q(
            (target_gp_share / max(ONE - target_gp_share, MONEY_PLACES)) * total_lp_distributions
        )
        gp_shortfall = _q(max(gp_target_total - total_gp_distributions, ZERO))
        gp_amount = _q(min(available_cash, gp_shortfall if gp_shortfall > ZERO else available_cash * gp_split))
        lp_amount = _q(max(available_cash - gp_amount, ZERO))
        _allocate_split_amounts(
            allocations=allocations,
            lp_amount=lp_amount,
            gp_amount=gp_amount,
            target_states=target_states,
            gp_proxy_state=gp_proxy_state,
            period=period,
            lp_cashflows=lp_cashflows,
            gp_cashflows=gp_cashflows,
        )
        return allocations

    if tier_type == WaterfallTierType.irr_hurdle_split.value:
        hurdle = _percent(tier.irr_hurdle_pct)
        lp_irr_fraction = _compute_xirr_fraction(lp_cashflows)
        if lp_irr_fraction is None or lp_irr_fraction < hurdle:
            _allocate_split_amounts(
                allocations=allocations,
                lp_amount=available_cash,
                gp_amount=ZERO,
                target_states=target_states,
                gp_proxy_state=gp_proxy_state,
                period=period,
                lp_cashflows=lp_cashflows,
                gp_cashflows=gp_cashflows,
            )
            return allocations

        _allocate_split_amounts(
            allocations=allocations,
            lp_amount=_q(available_cash * lp_split),
            gp_amount=_q(available_cash * gp_split),
            target_states=target_states,
            gp_proxy_state=gp_proxy_state,
            period=period,
            lp_cashflows=lp_cashflows,
            gp_cashflows=gp_cashflows,
        )
        return allocations

    if tier_type == WaterfallTierType.residual.value:
        _allocate_split_amounts(
            allocations=allocations,
            lp_amount=_q(available_cash * lp_split),
            gp_amount=_q(available_cash * gp_split),
            target_states=target_states,
            gp_proxy_state=gp_proxy_state,
            period=period,
            lp_cashflows=lp_cashflows,
            gp_cashflows=gp_cashflows,
        )
        return allocations

    return allocations


def _settle_leftover_fees(
    state: ModuleState, cash: Decimal, pool: LeftoverPool | None,
) -> list[Decimal]:
    """At the sale, the fees behind a leftover-cash loan (FOLLOWUPS 285,
    401) are paid what they are still owed, in order, up to the cash there;
    a deposit still owed is dropped. Returns each fee's payment."""
    out: list[Decimal] = []
    cash = max(cash, ZERO)
    for k, owed in enumerate(state.book.fees_owed):
        amount = _q(min(cash, owed)) if owed > ZERO else ZERO
        state.book.fees_owed[k] = _q(owed - amount)
        cash -= amount
        out.append(amount)
    state.book.deposit_owed = ZERO
    if pool is not None:
        pool.taken = _q(pool.taken + sum(out, ZERO))
    return out


def _pay_leftover_cash_loan(
    state: ModuleState, phase_name: str, cash: Decimal, pool: LeftoverPool | None = None,
) -> Decimal:
    """One period's payment to a loan paid from leftover cash: its share of
    ``cash`` (interest first) before the sale; at the sale everything it is
    owed, up to the cash there (nothing when the loan is forgiven). With a
    ``pool`` the share is measured as the loan's terms say (of the cash
    reaching it, or of the period's whole leftover cash)."""
    if phase_name == PeriodType.exit.value:
        if state.exit_terms.exit_type not in LEFTOVER_REPAID_EXIT_TYPES:
            return ZERO
        # What is left in its own fund counts against the payoff.
        credit = fund_pays(state.fund_left, state.accrued_interest_due + state.outstanding_principal)
        if credit > ZERO:
            to_interest = min(credit, state.accrued_interest_due)
            state.accrued_interest_due = _q(state.accrued_interest_due - to_interest)
            state.outstanding_principal = _q(state.outstanding_principal - (credit - to_interest))
            state.fund_left = _q(state.fund_left - credit)
        owed = state.accrued_interest_due + state.outstanding_principal
        amount = _q(min(cash, owed))
        paid_i = min(amount, state.accrued_interest_due)
        paid_p = amount - paid_i
    else:
        # Before the sale the debt tier pays through ``junior_pay``.
        return ZERO
    state.accrued_interest_due = _q(state.accrued_interest_due - paid_i)
    state.outstanding_principal = _q(max(state.outstanding_principal - paid_p, ZERO))
    state.cumulative_distributed = _q(state.cumulative_distributed + amount)
    return amount


def _allocate_split_amounts(
    *,
    allocations: dict[UUID, Decimal],
    lp_amount: Decimal,
    gp_amount: Decimal,
    target_states: list[ModuleState],
    gp_proxy_state: ModuleState,
    period: int,
    lp_cashflows: dict[int, Decimal],
    gp_cashflows: dict[int, Decimal],
) -> None:
    lp_targets = [state for state in target_states if _is_lp_equity_module(state.module)] or [
        state for state in target_states if _is_equity_module(state.module)
    ] or target_states
    if lp_amount > ZERO:
        for state, amount in _pro_rata_allocate(lp_amount, lp_targets):
            state.cumulative_distributed = _q(state.cumulative_distributed + amount)
            allocations[state.module.id] = _q(allocations.get(state.module.id, ZERO) + amount)
        _append_period_cashflow(lp_cashflows, period, lp_amount)

    gp_targets = [state for state in target_states if _is_gp_equity_module(state.module)]
    if gp_amount > ZERO:
        if gp_targets:
            for state, amount in _pro_rata_allocate(gp_amount, gp_targets):
                state.cumulative_distributed = _q(state.cumulative_distributed + amount)
                allocations[state.module.id] = _q(allocations.get(state.module.id, ZERO) + amount)
        else:
            gp_proxy_state.cumulative_distributed = _q(gp_proxy_state.cumulative_distributed + gp_amount)
            allocations[gp_proxy_state.module.id] = _q(
                allocations.get(gp_proxy_state.module.id, ZERO) + gp_amount
            )
        _append_period_cashflow(gp_cashflows, period, gp_amount)



def _pro_rata_allocate(
    total_amount: Decimal, target_states: list[ModuleState]
) -> list[tuple[ModuleState, Decimal]]:
    if not target_states:
        return []

    weights = [
        state.outstanding_principal
        if state.outstanding_principal > ZERO
        else state.cumulative_contributed
        for state in target_states
    ]
    total_weight = sum(weights, ZERO)
    if total_weight <= ZERO:
        total_weight = Decimal(len(target_states))
        weights = [ONE for _ in target_states]

    remaining = _q(total_amount)
    allocations: list[tuple[ModuleState, Decimal]] = []
    for index, state in enumerate(target_states):
        if index == len(target_states) - 1:
            amount = remaining
        else:
            amount = _q(total_amount * (weights[index] / total_weight))
            remaining = _q(remaining - amount)
        allocations.append((state, amount))
    return allocations


def _resolve_gp_proxy_state(
    all_states: list[ModuleState], equity_states: list[ModuleState]
) -> ModuleState:
    common_equity = [
        state for state in equity_states if _is_gp_equity_module(state.module)
    ]
    if common_equity:
        return sorted(common_equity, key=lambda state: state.module.stack_position)[-1]
    if equity_states:
        return sorted(equity_states, key=lambda state: state.module.stack_position)[-1]
    return sorted(all_states, key=lambda state: state.module.stack_position)[-1]


def _module_active_for_phase(
    module: CapitalModule,
    phase_name: str,
    all_modules: list[CapitalModule] | None = None,
) -> bool:
    """True when `module` is active for `phase_name`.

    Start is `active_phase_start` (unchanged).  End is derived from the module's
    Exit Vehicle via `_resolve_waterfall_end_index` — `active_phase_end` is
    deprecated and ignored.  `all_modules` is required for UUID-vehicle lookups;
    if omitted we fall back to the legacy `active_phase_end` read.
    """
    start = module.active_phase_start
    current_index = PHASE_ORDER.get(phase_name, 0)
    start_index = PHASE_ORDER.get(start, 0) if start else 0
    end_index = _resolve_waterfall_end_index(module, all_modules or [])
    return start_index <= current_index <= end_index


# Rank mapping used by `_resolve_waterfall_end_index` — mirrors
# `_APS_TO_RANK` in cashflow.py but keyed by PHASE_ORDER values so waterfall
# stays self-contained.  See `_resolve_active_end_rank` there for the spec.
_WATERFALL_PHASE_RANK = {
    "acquisition":          PHASE_ORDER[PeriodType.acquisition.value],
    "close":                PHASE_ORDER[PeriodType.acquisition.value],
    "pre_construction":     PHASE_ORDER[PeriodType.pre_construction.value],
    "construction":         PHASE_ORDER[PeriodType.construction.value],
    "lease_up":             PHASE_ORDER[PeriodType.lease_up.value],
    "operation_lease_up":   PHASE_ORDER[PeriodType.lease_up.value],
    "stabilized":           PHASE_ORDER[PeriodType.stabilized.value],
    "operation_stabilized": PHASE_ORDER[PeriodType.stabilized.value],
    "exit":                 PHASE_ORDER[PeriodType.exit.value],
    "divestment":           PHASE_ORDER[PeriodType.exit.value],
}


def _resolve_waterfall_end_index(
    module: CapitalModule,
    all_modules: list[CapitalModule],
) -> int:
    """Derive waterfall end-phase index from Exit Vehicle.

    Mirrors `cashflow._resolve_active_end_rank` but returns indices in
    `PHASE_ORDER` units so it can be compared against the current phase
    directly.  Non-exit-vehicle funder types (equity, grants, etc.) return the
    max index (active through exit).
    """
    max_index = max(PHASE_ORDER.values())
    # Equity, grants, and forgivable loans are perpetuity-like — active through exit.
    if _is_equity_module(module) or not _is_debt_module(module):
        return max_index
    # EXIT_VEHICLE_APPLIES is now empty (funder_type dropped); all debt defaults to max_index.
    # Specific exit vehicle behavior is driven by exit_terms["vehicle"] below.
    if not EXIT_VEHICLE_APPLIES:
        return max_index

    exit_terms = module.exit_terms or {}
    saved = (exit_terms.get("vehicle") or "").strip() if isinstance(exit_terms, dict) else ""

    if saved == "sale":
        return PHASE_ORDER[PeriodType.exit.value]
    if saved == "maturity":
        return max_index
    if saved:
        for r in all_modules:
            if r is module:
                continue
            if str(getattr(r, "id", "")) == saved:
                r_start = r.active_phase_start
                return _WATERFALL_PHASE_RANK.get(r_start, PHASE_ORDER.get(r_start, max_index)) if r_start else max_index

    # Legacy fallback: stored `active_phase_end` (deprecated).
    end = module.active_phase_end
    if end:
        return _WATERFALL_PHASE_RANK.get(end, PHASE_ORDER.get(end, max_index))
    return max_index


def _annual_rate_decimal(source: CapitalSourceSchema) -> Decimal:
    if source.interest_rate_pct is not None:
        return _percent(source.interest_rate_pct)
    if source.draws:
        total = sum((_to_decimal(draw.amount) for draw in source.draws), ZERO)
        if total > ZERO:
            weighted = sum(
                (_to_decimal(draw.amount) * _percent(draw.io_rate_pct)) for draw in source.draws
            )
            return _q(weighted / total)
    return ZERO


def _payment_due_this_period(period: int, payment_frequency: str) -> bool:
    if payment_frequency == "annual":
        return (period + 1) % 12 == 0
    if payment_frequency == "quarterly":
        return (period + 1) % 3 == 0
    if payment_frequency == "at_exit":
        return False
    return True


def _annual_stabilized_debt_service(stabilized_rows: list[CashFlow]) -> Decimal | None:
    """Annual debt service over the stabilized window.

    Monthly-pay loans: median positive month × 12 (unchanged). Loans paid
    less often than monthly (semi-annual coupons, annual principal) leave
    zero-DS months between payments; there the median month would be a
    single coupon, so annualise from rolling 12-month sums instead.
    """
    series = [
        _to_decimal(row.debt_service)
        for row in sorted(stabilized_rows, key=lambda r: r.period)
    ]
    positive_idx = [i for i, v in enumerate(series) if v > ZERO]
    if not positive_idx:
        return None
    first, last = positive_idx[0], positive_idx[-1]
    has_gaps = any(v <= ZERO for v in series[first:last + 1])
    if not has_gaps or len(series) < 12:
        return _annualized_median([v for v in series if v > ZERO])
    window_sums = [
        sum(series[i:i + 12], ZERO)
        for i in range(first, max(first + 1, last - 10))
        if i + 12 <= len(series)
    ]
    window_sums = [w for w in window_sums if w > ZERO]
    if not window_sums:
        return _annualized_median([v for v in series if v > ZERO])
    window_sums.sort()
    mid = len(window_sums) // 2
    if len(window_sums) % 2:
        return _q(window_sums[mid])
    return _q((window_sums[mid - 1] + window_sums[mid]) / Decimal("2"))


def _compute_dscr(
    cash_flows: list[CashFlow], outputs: OperationalOutputs | None
) -> Decimal | None:
    stabilized_rows = [
        row for row in cash_flows if _enum_value(row.period_type) == PeriodType.stabilized.value
    ]
    if not stabilized_rows:
        return None

    stabilized_annual_debt_service = _annual_stabilized_debt_service(stabilized_rows)
    if stabilized_annual_debt_service is None or stabilized_annual_debt_service <= ZERO:
        return None

    stabilized_noi_annual = (
        _to_decimal(outputs.noi_stabilized)
        if outputs is not None and outputs.noi_stabilized is not None
        else _annualized_median(
            [
                _to_decimal(row.noi)
                for row in stabilized_rows
                if _to_decimal(row.noi) > ZERO
            ]
        )
    )
    if stabilized_noi_annual is None or stabilized_noi_annual <= ZERO:
        return None

    return _q(stabilized_noi_annual / stabilized_annual_debt_service)


def _annualized_median(values: list[Decimal]) -> Decimal | None:
    median_value = _median_decimal(values)
    if median_value is None:
        return None
    return _q(median_value * Decimal("12"))


def _median_decimal(values: list[Decimal]) -> Decimal | None:
    if not values:
        return None

    ordered = sorted(_q(value) for value in values)
    middle = len(ordered) // 2
    if len(ordered) % 2 == 1:
        return ordered[middle]
    return _q((ordered[middle - 1] + ordered[middle]) / Decimal("2"))


def _normalized_splits(tier: WaterfallTier) -> tuple[Decimal, Decimal]:
    lp_split = _percent(tier.lp_split_pct)
    gp_split = _percent(tier.gp_split_pct)
    total = lp_split + gp_split
    if total <= ZERO:
        if tier.capital_module_id is not None:
            return ONE, ZERO
        return Decimal("0.80"), Decimal("0.20")
    return _q(lp_split / total), _q(gp_split / total)


# party_irr_pct is NUMERIC(18, 6): values must round to abs < 10^12. A
# degenerate cash-flow series (near-zero equity vs positive distributions) can
# make pyxirr return an astronomically large IRR (1.3e12 % observed in prod),
# which overflows the column and 500s the entire compute batch insert. Drop such
# nonsensical results to None rather than crash — no real IRR approaches this.
_IRR_PCT_LIMIT = Decimal("1e11")  # 100 billion %


def _compute_xirr_pct(period_cashflows: dict[int, Decimal]) -> Decimal | None:
    irr_fraction = _compute_xirr_fraction(period_cashflows)
    if irr_fraction is None:
        return None
    # Guard non-finite results before quantizing: a degenerate series can make
    # pyxirr return inf/nan, and _q() raises InvalidOperation on those.
    if not irr_fraction.is_finite():
        return None
    # The size check comes before rounding: a figure past the decimal
    # context's 28 digits (1e35 seen in Dec 2026, a few dollars of equity
    # against a full sale) cannot be quantized at all.
    if abs(irr_fraction) * HUNDRED >= _IRR_PCT_LIMIT:
        return None
    pct = _q(irr_fraction * HUNDRED)
    if abs(pct) >= _IRR_PCT_LIMIT:
        return None
    return pct


def _compute_xirr_fraction(period_cashflows: dict[int, Decimal]) -> Decimal | None:
    if pyxirr is None or not period_cashflows:
        return None

    ordered_periods = sorted(period_cashflows.items())
    values = [float(_q(amount)) for _, amount in ordered_periods if _q(amount) != ZERO]
    if not values or not any(value < 0 for value in values) or not any(value > 0 for value in values):
        return None

    dates = [_period_to_date(period) for period, amount in ordered_periods if _q(amount) != ZERO]
    try:
        irr_value = pyxirr.xirr(dates, values)
    except Exception:  # pragma: no cover - pyxirr can reject degenerate series
        return None
    if irr_value is None:
        return None
    return Decimal(str(irr_value))


def _period_to_date(period: int) -> date:
    year = DEFAULT_IRR_BASE_YEAR + (period // 12)
    month = (period % 12) + 1
    return date(year, month, 1)


def _compute_equity_multiple(
    lp_cashflows: dict[int, Decimal], gp_cashflows: dict[int, Decimal]
) -> Decimal:
    total_positive = _positive_total(lp_cashflows) + _positive_total(gp_cashflows)
    total_contributed = _negative_total(lp_cashflows) + _negative_total(gp_cashflows)
    if total_contributed <= ZERO:
        return ZERO
    return _q(total_positive / total_contributed)


def _compute_cash_on_cash_year_1_pct(
    lp_cashflows: dict[int, Decimal], gp_cashflows: dict[int, Decimal]
) -> Decimal:
    year_one_periods = range(0, 12)
    year_one_distributions = sum(
        (max(lp_cashflows.get(period, ZERO), ZERO) + max(gp_cashflows.get(period, ZERO), ZERO))
        for period in year_one_periods
    )
    total_equity_contributed = _negative_total(lp_cashflows) + _negative_total(gp_cashflows)
    if total_equity_contributed <= ZERO:
        return ZERO
    return _q((year_one_distributions / total_equity_contributed) * HUNDRED)


def _append_period_cashflow(period_cashflows: dict[int, Decimal], period: int, amount: Decimal) -> None:
    period_cashflows[period] = _q(period_cashflows.get(period, ZERO) + amount)


def _positive_total(period_cashflows: dict[int, Decimal]) -> Decimal:
    return _q(sum((max(amount, ZERO) for amount in period_cashflows.values()), ZERO))


def _negative_total(period_cashflows: dict[int, Decimal]) -> Decimal:
    return _q(sum((-amount for amount in period_cashflows.values() if amount < ZERO), ZERO))


def _is_debt_module(module: CapitalModule) -> bool:
    vt = _enum_value(module.vehicle_type) if module.vehicle_type is not None else ""
    return vt == VehicleType.debt.value


def _is_equity_module(module: CapitalModule) -> bool:
    vt = _enum_value(module.vehicle_type) if module.vehicle_type is not None else ""
    return vt == VehicleType.equity.value


def _is_gp_equity_module(module: CapitalModule) -> bool:
    er = _enum_value(module.equity_role) if module.equity_role is not None else ""
    return er == EquityRole.gp.value


def _is_lp_equity_module(module: CapitalModule) -> bool:
    return _is_equity_module(module) and not _is_gp_equity_module(module)


def _enum_value(value: Any) -> str:
    return value.value if hasattr(value, "value") else str(value)


def _to_decimal(value: Any, default: Decimal = ZERO) -> Decimal:
    if value is None:
        return default
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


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


def _percent(value: Any, default: Decimal = ZERO) -> Decimal:
    amount = _to_decimal(value, default)
    return _q(amount / HUNDRED)


def _q(value: Decimal) -> Decimal:
    return _to_decimal(value).quantize(MONEY_PLACES, rounding=ROUND_HALF_UP)


__all__ = ["compute_waterfall"]
