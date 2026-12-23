"""Underwriting rollup — aggregates per-project engine output into a
Scenario-level view (combined timeline, combined cashflow, deduped Source
package, joined waterfall, combined IRR).

Not to be confused with the pre-existing ``app/engines/underwriting.py``,
which is the legacy deterministic multifamily calculator. This module is
new in Phase 2f and only does post-compute aggregation — no new math, no
new sizing, no new carry.

The cashflow engine has already run per-project (``compute_cash_flows``
in cashflow.py), populating CashFlow / CashFlowLineItem /
OperationalOutputs / DrawSource / WaterfallResult rows with ``project_id``
set. The rollup reads those rows and returns Scenario-level shapes the
UI can render.

Single-project Scenarios short-circuit to the sole project's rows — the
rollup is an identity view, identical to what the per-project output
already shows.

Designed for Phase 3 UI consumption:
  - ``rollup_cashflow(scenario_id, session)`` — summed CF by period
  - ``rollup_draws(scenario_id, session)`` — draw rows grouped by Source
  - ``rollup_sources(scenario_id, session)`` — one row per CapitalModule
    with total principal / covered projects
  - ``rollup_waterfall(scenario_id, session)`` — joined distribution rows
    with per-project scope
  - ``rollup_irr(scenario_id, session)`` — combined levered IRR on the
    summed equity series (``rollup_equity_series``)
  - ``rollup_summary(scenario_id, session)`` — per-project outputs +
    aggregate totals in one payload

All Decimal arithmetic; shares ``_compute_xirr`` with the core engine so
IRR convention matches per-project numbers.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import _compute_xirr as _engine_xirr
from app.models.capital import (
    CapitalModule,
    CapitalModuleProject,
    DrawSource,
    WaterfallResult,
    WaterfallTier,
)
from app.engines.equity_flows import (
    PAYOFF_LABEL_PREFIX,
    equity_series,
    funders_in_stack_order,
)
from app.models.cashflow import CashFlow, CashFlowLineItem, OperationalOutputs
from app.models.deal import OperationalInputs
from app.models.project import Project

_ZERO = Decimal("0")


async def rollup_cashflow(
    scenario_id: UUID, session: AsyncSession
) -> list[dict[str, Any]]:
    """Sum cashflow rows across projects by (period, period_type).

    For single-project scenarios the SUM is over one row per period — i.e.
    the per-project values surface unchanged.
    """
    result = await session.execute(
        select(
            CashFlow.period,
            CashFlow.period_type,
            func.sum(CashFlow.gross_revenue).label("gross_revenue"),
            func.sum(CashFlow.vacancy_loss).label("vacancy_loss"),
            func.sum(CashFlow.effective_gross_income).label("effective_gross_income"),
            func.sum(CashFlow.operating_expenses).label("operating_expenses"),
            func.sum(CashFlow.capex_reserve).label("capex_reserve"),
            func.sum(CashFlow.noi).label("noi"),
            func.sum(CashFlow.debt_service).label("debt_service"),
            func.sum(CashFlow.net_cash_flow).label("net_cash_flow"),
        )
        .where(CashFlow.scenario_id == scenario_id)
        .group_by(CashFlow.period, CashFlow.period_type)
        .order_by(CashFlow.period)
    )
    return [dict(row._mapping) for row in result]


async def rollup_draws(
    scenario_id: UUID, session: AsyncSession
) -> list[dict[str, Any]]:
    """Return DrawSource rows for the Scenario with project scope intact.

    Shared-Source deduplication is NOT applied yet — Phase 2c1's joint
    draw schedule will emit one row per Source per period with per-project
    balance attribution. For now (1:1 junction), each DrawSource maps 1:1
    to one project.
    """
    result = await session.execute(
        select(DrawSource)
        .where(DrawSource.scenario_id == scenario_id)
        .order_by(DrawSource.sort_order, DrawSource.label)
    )
    rows: list[dict[str, Any]] = []
    for ds in result.scalars():
        rows.append(
            {
                "id": str(ds.id),
                "project_id": str(ds.project_id) if ds.project_id else None,
                "capital_module_id": str(ds.capital_module_id)
                if ds.capital_module_id
                else None,
                "label": ds.label,
                "source_type": ds.source_type,
                "active_from_milestone": ds.active_from_milestone,
                "active_to_milestone": ds.active_to_milestone,
                "draw_every_n_months": ds.draw_every_n_months,
                "annual_interest_rate": ds.annual_interest_rate,
                "total_commitment": ds.total_commitment,
            }
        )
    return rows


async def rollup_sources(
    scenario_id: UUID, session: AsyncSession
) -> list[dict[str, Any]]:
    """One row per CapitalModule with aggregate principal + covered projects.

    Shared Sources (module attached to >1 projects via junction) collapse to
    one row — the row's ``total_principal`` is the SUM of per-project
    junction amounts; ``covered_project_ids`` lists every project covered.

    For single-project deals today (1:1 backfill) this returns the same
    modules the scenario already had, with ``covered_project_ids`` of
    length one.
    """
    module_rows = list(
        (
            await session.execute(
                select(CapitalModule)
                .where(CapitalModule.scenario_id == scenario_id)
                .order_by(CapitalModule.stack_position)
            )
        ).scalars()
    )

    junction_rows: list[CapitalModuleProject] = []
    if module_rows:
        junction_rows = list(
            (
                await session.execute(
                    select(CapitalModuleProject).where(
                        CapitalModuleProject.capital_module_id.in_(
                            [m.id for m in module_rows]
                        )
                    )
                )
            ).scalars()
        )
    by_module: dict[UUID, list[CapitalModuleProject]] = defaultdict(list)
    for j in junction_rows:
        by_module[j.capital_module_id].append(j)

    out: list[dict[str, Any]] = []
    for m in module_rows:
        terms = by_module.get(m.id, [])
        total = sum((Decimal(str(t.amount or 0)) for t in terms), _ZERO)
        covered = [str(t.project_id) for t in terms]
        src = m.source or {}
        carry = m.carry or {}
        out.append(
            {
                "id": str(m.id),
                "label": m.label,
                "vehicle_type": str(m.vehicle_type or ""),
                "stack_position": m.stack_position,
                "total_principal": total,
                "covered_project_ids": covered,
                "covered_project_count": len(covered),
                # True = multi-project / shared-Source. UI uses this to
                # render the "covers: P1, P2" chip and the drill-down that
                # shows per-project carry/IR contribution.
                "is_shared": len(covered) > 1,
                "interest_rate_pct": src.get("interest_rate_pct"),
                "amort_term_years": src.get("amort_term_years"),
                "carry_type": carry.get("carry_type"),
                "active_phase_start": m.active_phase_start,
                "active_phase_end": m.active_phase_end,
            }
        )
    return out


async def rollup_waterfall(
    scenario_id: UUID, session: AsyncSession
) -> list[dict[str, Any]]:
    """Joined waterfall table: every tier result, with its project_id and
    tier metadata. Order: (project_id, period, tier.priority)."""
    tier_rows = list(
        (
            await session.execute(
                select(WaterfallTier).where(WaterfallTier.scenario_id == scenario_id)
            )
        ).scalars()
    )
    tier_meta: dict[UUID, dict[str, Any]] = {
        t.id: {
            "priority": t.priority,
            "tier_type": str(t.tier_type).replace("WaterfallTierType.", ""),
            "description": t.description,
            "project_id": str(t.project_id) if t.project_id else None,
        }
        for t in tier_rows
    }

    wr_rows = list(
        (
            await session.execute(
                select(WaterfallResult)
                .where(WaterfallResult.scenario_id == scenario_id)
                .order_by(WaterfallResult.period)
            )
        ).scalars()
    )

    def _sort_key(r: WaterfallResult) -> tuple[str, int, int]:
        meta = tier_meta.get(r.tier_id, {})
        return (
            str(r.project_id) if r.project_id else "",
            r.period,
            int(meta.get("priority", 999)),
        )

    wr_rows.sort(key=_sort_key)
    out: list[dict[str, Any]] = []
    for r in wr_rows:
        meta = tier_meta.get(r.tier_id, {})
        out.append(
            {
                "project_id": str(r.project_id) if r.project_id else None,
                "period": r.period,
                "tier_id": str(r.tier_id),
                "tier_priority": meta.get("priority"),
                "tier_type": meta.get("tier_type"),
                "capital_module_id": str(r.capital_module_id)
                if r.capital_module_id
                else None,
                "cash_distributed": r.cash_distributed,
                "cumulative_distributed": r.cumulative_distributed,
                "party_irr_pct": r.party_irr_pct,
            }
        )
    return out


# Loan-driven cash the engine books inside NCF (its ``_period_financing``):
# refinance net proceeds in, a refinance shortfall and an exit prepay
# penalty out. The unlevered series takes them back out.
_FINANCING_IN = "Refi — Net Proceeds to Equity"
_FINANCING_OUT = "Refi — Equity Call (Shortfall)"
_PREPAY_PREFIX = "Prepay Penalty — "
_FOUND_MONEY_PREFIX = "Found Money → Waterfall"


@dataclass
class EquityInputs:
    """What the equity and unlevered series need, loaded once per scenario.

    Keyed by project id: ``ncf`` [(period, NCF)] in period order,
    ``debt_service`` / ``financing`` {period: amount}, ``exit_period``,
    ``caps`` {module id: the project's share}, ``fracs`` {module id: payoff
    fraction at sale}, ``fracs_by_period`` {module id: {year-end period:
    payoff fraction}}, ``equity_first`` (the project's Equity Required),
    ``found_money`` {period: interest earned on bond proceeds held during
    construction, paid to equity outside NCF}."""

    modules: list
    ncf: dict = field(default_factory=dict)
    debt_service: dict = field(default_factory=lambda: defaultdict(dict))
    financing: dict = field(default_factory=lambda: defaultdict(dict))
    exit_period: dict = field(default_factory=dict)
    caps: dict = field(default_factory=lambda: defaultdict(dict))
    fracs: dict = field(default_factory=lambda: defaultdict(dict))
    fracs_by_period: dict = field(default_factory=lambda: defaultdict(dict))
    equity_first: dict = field(default_factory=dict)
    found_money: dict = field(default_factory=lambda: defaultdict(dict))
    #: {project id: {period: effective gross income}}, for a fee behind a
    #: leftover-cash loan that is a percent of income.
    revenue: dict = field(default_factory=lambda: defaultdict(dict))
    #: {project id: asset management fee %}, taken off each positive
    #: month's NCF as the waterfall does (FOLLOWUPS 250 leftover 4).
    am_fee_pct: dict = field(default_factory=dict)


async def load_equity_inputs(scenario_id: UUID, session: AsyncSession) -> EquityInputs | None:
    """Read the stored compute output the equity series is built from;
    None when the scenario has no cash flow rows."""
    rows = (
        await session.execute(
            select(CashFlow.project_id, CashFlow.period, CashFlow.net_cash_flow,
                   CashFlow.period_type, CashFlow.debt_service,
                   CashFlow.effective_gross_income)
            .where(CashFlow.scenario_id == scenario_id)
            .order_by(CashFlow.project_id, CashFlow.period)
        )
    ).all()
    if not rows:
        return None
    modules = list(
        (
            await session.execute(
                select(CapitalModule).where(CapitalModule.scenario_id == scenario_id)
            )
        ).scalars()
    )
    inp = EquityInputs(modules=modules)
    for pid, period, ncf, ptype, ds, egi in rows:
        inp.ncf.setdefault(pid, []).append((period, Decimal(str(ncf or 0))))
        inp.revenue[pid][period] = Decimal(str(egi or 0))
        inp.debt_service[pid][period] = Decimal(str(ds or 0))
        if str(getattr(ptype, "value", ptype)) == "exit":
            inp.exit_period.setdefault(pid, period)

    junctions = (
        await session.execute(
            select(CapitalModuleProject.project_id, CapitalModuleProject.capital_module_id,
                   CapitalModuleProject.amount)
            .join(CapitalModule, CapitalModule.id == CapitalModuleProject.capital_module_id)
            .where(CapitalModule.scenario_id == scenario_id)
        )
    ).all()
    for pid, mid, amt in junctions:
        if amt is not None:
            inp.caps[pid][mid] = Decimal(str(amt))
    payoff_items = (
        await session.execute(
            select(CashFlowLineItem.project_id, CashFlowLineItem.adjustments)
            .where(CashFlowLineItem.scenario_id == scenario_id,
                   CashFlowLineItem.label.like(f"{PAYOFF_LABEL_PREFIX}%"))
        )
    ).all()
    for pid, adj in payoff_items:
        adj = adj or {}
        try:
            mid = UUID(str(adj["capital_module_id"]))
            inp.fracs[pid][mid] = Decimal(str(adj["payoff_fraction"]))
        except (KeyError, ValueError, ArithmeticError):
            continue
        by_period = adj.get("payoff_fraction_by_period") or {}
        try:
            inp.fracs_by_period[pid][mid] = {
                int(k): Decimal(str(v)) for k, v in by_period.items()
            }
        except (ValueError, ArithmeticError):
            continue
    financing_items = (
        await session.execute(
            select(CashFlowLineItem.project_id, CashFlowLineItem.period,
                   CashFlowLineItem.label, CashFlowLineItem.net_amount)
            .where(CashFlowLineItem.scenario_id == scenario_id,
                   (CashFlowLineItem.label == _FINANCING_IN)
                   | (CashFlowLineItem.label == _FINANCING_OUT)
                   | CashFlowLineItem.label.like(f"{_PREPAY_PREFIX}%"))
        )
    ).all()
    for pid, period, label, amount in financing_items:
        amt = abs(Decimal(str(amount or 0)))
        signed = amt if label == _FINANCING_IN else -amt
        inp.financing[pid][period] = inp.financing[pid].get(period, _ZERO) + signed

    found_items = (
        await session.execute(
            select(CashFlowLineItem.project_id, CashFlowLineItem.period,
                   CashFlowLineItem.net_amount)
            .where(CashFlowLineItem.scenario_id == scenario_id,
                   CashFlowLineItem.label.like(f"{_FOUND_MONEY_PREFIX}%"))
        )
    ).all()
    for pid, period, amount in found_items:
        amt = abs(Decimal(str(amount or 0)))
        inp.found_money[pid][period] = inp.found_money[pid].get(period, _ZERO) + amt

    inp.am_fee_pct = {
        pid: Decimal(str(pct))
        for pid, pct in (
            await session.execute(
                select(OperationalInputs.project_id, OperationalInputs.asset_mgmt_fee_pct)
                .join(Project, Project.id == OperationalInputs.project_id)
                .where(Project.scenario_id == scenario_id)
            )
        ).all()
        if pct is not None and Decimal(str(pct)) > _ZERO
    }
    inp.equity_first = {
        pid: Decimal(str(eq or 0))
        for pid, eq in (
            await session.execute(
                select(OperationalOutputs.project_id, OperationalOutputs.equity_required)
                .where(OperationalOutputs.scenario_id == scenario_id)
            )
        ).all()
    }
    return inp


def _clip(inp: EquityInputs, pid, exit_period: int | None) -> int | None:
    """The period a sale at ``exit_period`` is simulated in for ``pid``;
    None when the project's own sale comes first (its series runs whole)."""
    actual = inp.exit_period.get(pid)
    if exit_period is None or (actual is not None and exit_period >= actual):
        return None
    return exit_period


def project_equity(
    inp: EquityInputs, pid, *, exit_period: int | None = None, sale: Decimal = _ZERO,
    parts: list | None = None, am_fees: list | None = None,
) -> list[tuple[int, Decimal]]:
    """One project's equity series [(period, amount)]
    (``app/engines/equity_flows.py``). With ``exit_period`` before the
    project's own sale, the series stops there: ``sale`` (the simulated sale
    price) arrives in that period and each loan repays its balance then (its
    year-end payoff fraction; the whole principal when the compute that
    wrote the rows predates those fractions)."""
    series = inp.ncf.get(pid, [])
    clip = _clip(inp, pid, exit_period)
    fracs = inp.fracs.get(pid, {})
    if clip is None:
        exit_p = inp.exit_period.get(pid)
    else:
        series = [(p, v) for p, v in series if p <= clip]
        if series and series[-1][0] == clip:
            series[-1] = (clip, series[-1][1] + sale)
        exit_p = clip
        by_period = inp.fracs_by_period.get(pid, {})
        fracs = {mid: by_period.get(mid, {}).get(clip, Decimal("1")) for mid in fracs}
    periods = [p for p, _ in series]
    exit_idx = periods.index(exit_p) if exit_p in periods else None
    multi = len(inp.ncf) > 1
    # Shared loans split by the project's junction share; a module with no
    # junction row to a project does not fund it on a multi-project deal
    # (single-project deals fall back to source.amount).
    caps = inp.caps.get(pid, {})
    mods = [m for m in inp.modules if not multi or m.id in caps or str(
        getattr(m, "vehicle_type", "")).replace("VehicleType.", "") == "equity"]
    found = inp.found_money.get(pid, {})
    extra = {i: found[p] for i, p in enumerate(periods) if p in found}
    eq = equity_series(
        [v for _, v in series], funders_in_stack_order(mods, fracs, caps), exit_idx,
        equity_first=inp.equity_first.get(pid, _ZERO), parts=parts, extra=extra,
        revenue=[inp.revenue.get(pid, {}).get(p, _ZERO) for p in periods],
        am_fee_pct=inp.am_fee_pct.get(pid, _ZERO), am_fees=am_fees,
        # Period 0 is the closing month (FOLLOWUPS 324 ruling 1).
        closing_index=periods.index(0) if 0 in periods else None,
    )
    return list(zip(periods, eq, strict=True))


def equity_by_period(
    inp: EquityInputs, *, exit_period: int | None = None,
    sales: dict | None = None, parts: dict | None = None,
    am_fees: dict | None = None,
) -> dict[int, Decimal]:
    """Combined equity series {period: amount}: each project's series
    (``project_equity``) summed by period. ``sales`` {project id: simulated
    sale price} goes with ``exit_period``; ``parts``, when given, is filled
    {period: [drawn, repaid]} summed across projects; ``am_fees``, when
    given, {period: asset management fee} summed across projects."""
    totals: dict[int, Decimal] = defaultdict(lambda: _ZERO)
    for pid in inp.ncf:
        pparts: list | None = [] if parts is not None else None
        pfees: list | None = [] if am_fees is not None else None
        rows = project_equity(
            inp, pid, exit_period=exit_period,
            sale=(sales or {}).get(pid, _ZERO), parts=pparts, am_fees=pfees,
        )
        for i, (p, v) in enumerate(rows):
            totals[p] += v
            if pfees is not None and pfees[i]:
                am_fees[p] = am_fees.get(p, _ZERO) + pfees[i]
            if pparts is not None:
                slot = parts.setdefault(p, [_ZERO, _ZERO])
                slot[0] += pparts[i][0]
                slot[1] += pparts[i][1]
    return dict(totals)


def unlevered_by_period(
    inp: EquityInputs, *, exit_period: int | None = None, sales: dict | None = None,
) -> dict[int, Decimal]:
    """Combined unlevered series {period: amount}: NCF + debt service −
    loan-driven cash (``equity_flows.unlevered_series``), per project, then
    summed; ``exit_period`` / ``sales`` simulate a sale as in
    ``equity_by_period``."""
    totals: dict[int, Decimal] = defaultdict(lambda: _ZERO)
    for pid, series in inp.ncf.items():
        clip = _clip(inp, pid, exit_period)
        ds = inp.debt_service.get(pid, {})
        fin = inp.financing.get(pid, {})
        for p, v in series:
            if clip is not None and p > clip:
                break
            totals[p] += v + ds.get(p, _ZERO) - fin.get(p, _ZERO)
            if p == clip:
                totals[p] += (sales or {}).get(pid, _ZERO)
    return dict(totals)


async def rollup_equity_series(scenario_id: UUID, session: AsyncSession) -> list[Decimal]:
    """Combined equity (levered) cash flow by period across all projects.

    Per project, the same series the cash flow engine prices its Levered
    IRR on (``app/engines/equity_flows.py``): NCF, plus the shortfalls the
    project's loans and grants fund in stack order, minus the loan payoff
    balances at sale (the engine's "Loan Payoff Balance" exit items). The
    projects are then summed by period.
    """
    inp = await load_equity_inputs(scenario_id, session)
    if inp is None:
        return []
    totals = equity_by_period(inp)
    return [totals[p] for p in sorted(totals)]


async def rollup_irr(scenario_id: UUID, session: AsyncSession) -> Decimal:
    """Combined levered IRR on the summed equity series across all projects
    (``rollup_equity_series``).

    Uses the engine's monthly-periodic XIRR helper so the IRR convention
    matches what per-project ``OperationalOutputs.project_irr_levered``
    reports. Returns Decimal percent (e.g. ``Decimal('12.3456')`` = 12.35%).
    Zero if the series has no sign change.
    """
    outs = (
        await session.execute(
            select(OperationalOutputs.project_irr_levered)
            .where(OperationalOutputs.scenario_id == scenario_id)
        )
    ).all()
    if len(outs) == 1 and outs[0][0] is not None:
        # Single project: identity view of the engine's own number (the
        # waterfall later rewrites Equity Required, which would shift the
        # equity-first quota by the operating overflow).
        return Decimal(str(outs[0][0]))
    return _engine_xirr(await rollup_equity_series(scenario_id, session))


async def rollup_em(scenario_id: UUID, session: AsyncSession) -> Decimal:
    """Combined equity multiple on the summed equity series.

    EM = total equity returned / total equity invested. Positive periods
    are equity distributions, negative periods are equity calls.
    Returns Decimal ratio (e.g. ``Decimal('1.85')`` = 1.85×). Zero if no
    equity was invested.
    """
    series = await rollup_equity_series(scenario_id, session)
    total_in = sum((abs(v) for v in series if v < _ZERO), _ZERO)
    total_out = sum((v for v in series if v > _ZERO), _ZERO)
    return (total_out / total_in).quantize(Decimal("0.000001")) if total_in > _ZERO else _ZERO


async def rollup_summary(
    scenario_id: UUID, session: AsyncSession
) -> dict[str, Any]:
    """Bundle per-project OperationalOutputs rows with aggregate totals.

    Shape::

        {
            "per_project": [{"project_id": ..., "dscr": ..., ...}, ...],
            "totals": {
                "total_project_cost": Decimal,
                "equity_required": Decimal,
                "combined_irr_pct": Decimal,
            }
        }

    For single-project scenarios ``per_project`` has one element and
    ``totals`` mirror it.
    """
    outputs = list(
        (
            await session.execute(
                select(OperationalOutputs).where(
                    OperationalOutputs.scenario_id == scenario_id
                )
            )
        ).scalars()
    )
    per_project = [
        {
            "project_id": str(o.project_id) if o.project_id else None,
            "total_project_cost": o.total_project_cost,
            "equity_required": o.equity_required,
            "noi_stabilized": o.noi_stabilized,
            "dscr": o.dscr,
            "project_irr_levered": o.project_irr_levered,
            "project_irr_unlevered": o.project_irr_unlevered,
            "cap_rate_on_cost_pct": o.cap_rate_on_cost_pct,
            "debt_yield_pct": o.debt_yield_pct,
            "total_timeline_months": o.total_timeline_months,
            "bank_account_proof": o.bank_account_proof,
        }
        for o in outputs
    ]
    total_tpc = sum(
        (Decimal(str(o.total_project_cost or 0)) for o in outputs), _ZERO
    )
    total_eq = sum(
        (Decimal(str(o.equity_required or 0)) for o in outputs), _ZERO
    )
    # Total Uses across all projects, excluding exit-phase lines. Includes
    # Operating Reserve, Lease-Up Reserve, capitalized-interest stubs —
    # everything the user sees in their per-project S&U panel — so the
    # Sources Gap KPI on Underwriting reconciles cleanly with the per-
    # project gap math (Σ Uses − debt − committed equity).
    from app.models.deal import UseLine
    from app.models.project import Project
    _uses_rows = list(
        (
            await session.execute(
                select(UseLine.amount, UseLine.phase)
                .join(Project, Project.id == UseLine.project_id)
                .where(Project.scenario_id == scenario_id)
            )
        ).all()
    )
    total_uses = _ZERO
    for _amt, _ph in _uses_rows:
        _ph_val = str(getattr(_ph, "value", _ph) or "")
        if _ph_val == "exit":
            continue
        try:
            total_uses += Decimal(str(_amt or 0))
        except Exception:
            pass
    combined_irr = await rollup_irr(scenario_id, session)
    combined_em = await rollup_em(scenario_id, session)
    return {
        "per_project": per_project,
        "totals": {
            "total_project_cost": total_tpc,
            "total_uses": total_uses,
            "equity_required": total_eq,
            "combined_irr_pct": combined_irr,
            "combined_em_x": combined_em,
        },
    }
