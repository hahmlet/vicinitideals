"""A deal's headline figures (NOI, levered IRR, equity, profit, cost), whole.

A scenario (deal) stores one ``OperationalOutputs`` row per property (Project,
migration 0051), and ``Scenario.operational_outputs`` is a single-row
relationship: on a deal with several properties it hands back whichever
property's row comes first (FOLLOWUPS 400, 403). The pages that show a deal's
figures — the deals list, the deal page's models table, the portfolio pages
and the portfolio summary API — take them from here instead.

A one-property deal keeps its own row's figures. A deal with several gets the
deal-level figures its Underwriting tab shows
(``app/engines/underwriting_rollup.py``):

- levered IRR: ``rollup_irr``, the "Combined Levered IRR" there;
- equity: Σ ``equity_required``, its "Equity Required";
- total project cost: Σ ``total_project_cost`` (``rollup_summary``'s total);
- NOI: Σ stabilized NOI; profit: Σ each property's NOI − its debt service,
  undefined if any property's is.

Nothing here calculates a new figure; it only adds up the properties' rows
and asks the rollup for the combined return.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


def levered_irr(outputs: object) -> tuple[float | None, bool]:
    """(levered IRR in percent or None, whether no equity goes in).

    A deal the loans and grants fund in full (a bond deal) has no equity
    return to measure; the engine stores 0 for it. The model builder shows
    "No equity in" there; the deals list, deal page and portfolio pages
    showed "0.00%" and counted the 0 in their averages (memo round 3).
    Same test as the builder's stat card.
    """
    if outputs is None:
        return None, False
    irr = getattr(outputs, "project_irr_levered", None)
    unlevered = getattr(outputs, "project_irr_unlevered", None)
    equity = getattr(outputs, "equity_required", None)
    if not irr and unlevered and float(equity or 0) < 1:
        return None, True
    return (float(irr) if irr is not None else None), False


def levered_profit(noi: float | None, dscr: float | None) -> float | None:
    """Annual stabilized profit = NOI − annual operation debt service.

    The engine defines ``DSCR = stabilized NOI / annual operation debt
    service`` (cashflow.py), so debt carry = NOI / DSCR. DSCR is None when a
    scenario carries no operating debt (carry = 0 → profit = NOI); a
    non-positive DSCR leaves profit undefined.
    """
    if noi is None:
        return None
    if dscr is None:
        return noi
    if dscr > 0:
        return noi - noi / dscr
    return None


def _row_profit(row: object) -> float | None:
    noi = getattr(row, "noi_stabilized", None)
    dscr = getattr(row, "dscr", None)
    return levered_profit(
        float(noi) if noi is not None else None,
        float(dscr) if dscr is not None else None,
    )


def _sum(values: list) -> Decimal | None:
    present = [Decimal(str(v)) for v in values if v is not None]
    return sum(present, Decimal("0")) if present else None


@dataclass
class DealOutputs:
    """A deal's results: its one property's row, or the properties added up.

    Reads like an ``OperationalOutputs`` row for the fields here (so
    ``levered_irr`` takes it); ``rows`` holds every property's row.
    """

    rows: list = field(default_factory=list)
    noi_stabilized: Decimal | None = None
    equity_required: Decimal | None = None
    total_project_cost: Decimal | None = None
    project_irr_levered: Decimal | None = None
    project_irr_unlevered: Decimal | None = None
    profit: float | None = None

    @property
    def irr(self) -> tuple[float | None, bool]:
        """``levered_irr`` of the deal: (IRR or None, no equity in)."""
        if len(self.rows) > 1 and self.project_irr_levered is None:
            return None, False  # not computed yet
        return levered_irr(self if self.rows else None)


async def deal_outputs_by_scenario(
    session: AsyncSession, scenario_ids: list[UUID]
) -> dict[UUID, DealOutputs]:
    """Each scenario's whole-deal results; one query for the rows, and
    ``rollup_irr`` only for computed deals with several properties."""
    from app.engines.underwriting_rollup import rollup_irr
    from app.models.cashflow import OperationalOutputs

    out: dict[UUID, DealOutputs] = {}
    if not scenario_ids:
        return out
    by_scn: dict[UUID, list] = {}
    for row in (
        await session.execute(
            select(OperationalOutputs).where(OperationalOutputs.scenario_id.in_(scenario_ids))
        )
    ).scalars():
        by_scn.setdefault(row.scenario_id, []).append(row)

    for scn_id in scenario_ids:
        rows = by_scn.get(scn_id, [])
        if not rows:
            out[scn_id] = DealOutputs()
            continue
        if len(rows) == 1:
            r = rows[0]
            out[scn_id] = DealOutputs(
                rows=rows,
                noi_stabilized=r.noi_stabilized,
                equity_required=r.equity_required,
                total_project_cost=r.total_project_cost,
                project_irr_levered=r.project_irr_levered,
                project_irr_unlevered=r.project_irr_unlevered,
                profit=_row_profit(r),
            )
            continue
        profits = [_row_profit(r) for r in rows if r.noi_stabilized is not None]
        combined_irr = None
        if any(r.project_irr_levered is not None for r in rows):
            combined_irr = await rollup_irr(scn_id, session)
        out[scn_id] = DealOutputs(
            rows=rows,
            noi_stabilized=_sum([r.noi_stabilized for r in rows]),
            equity_required=_sum([r.equity_required for r in rows]),
            total_project_cost=_sum([r.total_project_cost for r in rows]),
            project_irr_levered=combined_irr,
            project_irr_unlevered=next(
                (r.project_irr_unlevered for r in rows if r.project_irr_unlevered), None
            ),
            profit=(
                sum(profits) if profits and all(p is not None for p in profits) else None
            ),
        )
    return out


def figures(deal: DealOutputs | None) -> dict:
    """The pages' figures (floats for display) from a deal's results."""
    deal = deal or DealOutputs()
    irr, no_equity = deal.irr
    noi, equity = deal.noi_stabilized, deal.equity_required
    return {
        "noi": float(noi) if noi is not None else None,
        "profit": deal.profit,
        "irr": irr,
        "no_equity": no_equity,
        "equity_required": float(equity) if equity is not None else None,
    }


async def deal_figures_by_scenario(
    session: AsyncSession, scenario_ids: list[UUID]
) -> dict[UUID, dict]:
    """``figures`` of each scenario's whole deal: noi, profit, irr,
    no_equity, equity_required."""
    return {
        scn_id: figures(d)
        for scn_id, d in (await deal_outputs_by_scenario(session, scenario_ids)).items()
    }
