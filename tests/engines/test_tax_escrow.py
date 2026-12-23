"""Property tax held with a loan until the tax exemption is granted
(FOLLOWUPS 285, Steph's pick 2026-12-19: the tax escrow).

In all four Freddie precedents the nonprofit property tax exemption was
still pending at closing, and the bonds raised a Tax Escrow covering a few
months of full taxes until it was granted (4252 Crenshaw: three months). The
setting sits on the loan whose proceeds raise it (``source.tax_escrow``):
a cost line named after the loan, paid in at closing, handed back whole in
the month the exemption is expected, never later than the loan's payoff.
The deal's own property tax is left as it is, unless the escrow says the
exemption reaches back to closing (FOLLOWUPS 304): then it is charged nowhere.
"""
from __future__ import annotations

import uuid
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import _release_tax_escrows
from app.engines.reserve_fund import (
    TAX_ESCROW_RELEASE_SUFFIX, TAX_ESCROW_SUFFIX, TaxEscrow, read_tax_escrow,
)
from app.models.cashflow import CashFlow, CashFlowLineItem, PeriodType
from app.models.project import Project
from tests.engines.test_pooled_issue import FIRST, SECOND, _close, _deal

D = Decimal


# ── The settings ─────────────────────────────────────────────────────────────

@pytest.mark.unit
@pytest.mark.parametrize("source", [
    None, {}, {"tax_escrow": None}, {"tax_escrow": "6"}, {"tax_escrow": {}},
    {"tax_escrow": {"months": 0}}, {"tax_escrow": {"months": 61}}, {"tax_escrow": {"months": "soon"}},
    {"tax_escrow": {"amount": 0}}, {"tax_escrow": {"amount": "nan"}},
    # A rate or a month alone holds nothing.
    {"tax_escrow": {"tax_rate_pct": 1.0}}, {"tax_escrow": {"released_month": 12}},
])
def test_no_usable_setting_is_no_escrow(source) -> None:
    assert read_tax_escrow(source) is None


@pytest.mark.unit
def test_months_of_the_yearly_tax_and_a_set_amount() -> None:
    escrow = read_tax_escrow({"tax_escrow": {"months": "6", "tax_rate_pct": "1.1", "released_month": "12"}})
    assert escrow == TaxEscrow(months=D("6"), tax_rate_pct=D("1.1"), released_month=12)
    assert escrow.as_dict() == {"months": 6.0, "tax_rate_pct": 1.1, "released_month": 12}
    assert escrow.size(yearly_tax=D("60000")) == D("30000")
    assert escrow.size(yearly_tax=D("0")) == D("0")
    # A set amount wins over months.
    fixed = read_tax_escrow({"tax_escrow": {"months": 3, "amount": 49517}})
    assert fixed.size(yearly_tax=D("60000")) == D("49517")
    # Bad parts next to good ones are dropped, not fatal: a month must be a
    # whole number from 1 to 600, a rate above 0 and at most 10%.
    odd = read_tax_escrow({"tax_escrow": {"months": 3, "tax_rate_pct": 25, "released_month": 6.5}})
    assert odd == TaxEscrow(months=D("3"))


# ── The month it comes back ──────────────────────────────────────────────────

TYPES = [PeriodType.acquisition] * 2 + [PeriodType.lease_up] * 3 + [PeriodType.stabilized] * 4 + [PeriodType.exit]
PHASES = [SimpleNamespace(period_type=PeriodType.acquisition, months=2),
          SimpleNamespace(period_type=PeriodType.lease_up, months=3),
          SimpleNamespace(period_type=PeriodType.stabilized, months=4),
          SimpleNamespace(period_type=PeriodType.exit, months=1)]


def _rows() -> list[SimpleNamespace]:
    return [SimpleNamespace(period=i, period_type=t, net_cash_flow=D("100")) for i, t in enumerate(TYPES)]


def _loan(label: str, start: str, vehicle: str, escrow: dict | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(), label=label, vehicle_type="debt", stack_position=1,
        source={"tax_escrow": escrow} if escrow else {},
        exit_terms={"vehicle": vehicle}, active_phase_start=start, active_phase_end="exit")


def _released(loans: list, held: dict[str, str]) -> dict[str, tuple[int, Decimal]]:
    lines = [SimpleNamespace(source_capital_module_id=m.id, label=f"{m.label}{TAX_ESCROW_SUFFIX}", amount=D(a))
             for m in loans for label, a in held.items() if m.label == label]
    rows, items = _rows(), []
    series = [r.net_cash_flow for r in rows]
    total = _release_tax_escrows(uuid.uuid4(), loans, lines, rows, series, items, PHASES)
    assert total == sum((D(a) for a in held.values()), D("0"))
    assert [r.net_cash_flow for r in rows] == series and sum(series) == D("1000") + total
    assert all(i.adjustments["direction"] == "inflow" for i in items)
    return {i.label: (i.period, D(str(i.net_amount))) for i in items}


@pytest.mark.unit
def test_it_comes_back_when_the_exemption_is_granted() -> None:
    """Three months after the loan starts; with no month typed, when the loan
    is paid off (the sale)."""
    granted = _loan("Senior", "acquisition", "sale", {"amount": 30000, "released_month": 3})
    unset = _loan("Junior", "acquisition", "sale", {"amount": 12000})
    out = _released([granted, unset], {"Senior": "30000", "Junior": "12000"})
    assert out == {f"Senior{TAX_ESCROW_RELEASE_SUFFIX}": (3, D("30000")),
                   f"Junior{TAX_ESCROW_RELEASE_SUFFIX}": (9, D("12000"))}


@pytest.mark.unit
def test_never_later_than_the_loan_is_paid_off() -> None:
    """A bridge refinanced at the start of stabilization (month 5) hands its
    escrow back then, even with the exemption expected later."""
    takeout = _loan("Takeout", "stabilized", "sale")
    bridge = _loan("Bridge", "acquisition", str(takeout.id), {"amount": 20000, "released_month": 8})
    assert _released([bridge, takeout], {"Bridge": "20000"}) == {
        f"Bridge{TAX_ESCROW_RELEASE_SUFFIX}": (5, D("20000"))}


@pytest.mark.unit
def test_no_escrow_lines_no_release() -> None:
    assert _released([_loan("Senior", "acquisition", "sale")], {}) == {}


# ── End to end: the cost line, the sizing, the release ───────────────────────

def _escrow_lines(deal) -> list[dict[str, Decimal]]:
    """Each property's "<loan> — Tax Escrow" cost lines."""
    return [{k: v for k, v in lines.items() if k.endswith(TAX_ESCROW_SUFFIX)} for lines in deal["lines"]]


async def _releases(session: AsyncSession, deal, at_sale: bool = False) -> list[tuple]:
    """(label, months after the first month, amount) of each escrow coming
    back; with ``at_sale``, also whether it is the sale month."""
    project = await session.get(Project, uuid.UUID(deal["projects"][0]))
    dm_id = project.scenario_id
    rows = list((await session.execute(select(CashFlow).where(CashFlow.scenario_id == dm_id))).scalars())
    first = min(r.period for r in rows)
    sale = {r.period for r in rows if r.period_type == PeriodType.exit}
    items = (await session.execute(select(CashFlowLineItem).where(
        CashFlowLineItem.scenario_id == dm_id).order_by(CashFlowLineItem.period))).scalars()
    return [(i.label, i.period - first, D(str(i.net_amount))) + ((i.period in sale,) if at_sale else ())
            for i in items if (i.adjustments or {}).get("detail") == "tax_escrow_released"]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_the_escrow_is_raised_at_closing_and_handed_back_when_the_exemption_arrives(
    session: AsyncSession,
) -> None:
    """Six months of a yearly tax of 1% of the $2.5M price: $12,500. A real
    cost the gap-filling loan raises; the senior loan, sized by its own
    tests, does not move; all of it comes back twelve months in."""
    plain = await _deal(session, [FIRST])
    assert _escrow_lines(plain) == [{}] and await _releases(session, plain) == []

    held = await _deal(session, [FIRST], senior={
        "tax_escrow": {"months": 6, "tax_rate_pct": 1.0, "released_month": 12}})
    assert _escrow_lines(held) == [{"Senior — Tax Escrow": D("12500")}]
    assert held["amount"]["Senior"] == plain["amount"]["Senior"]
    assert _close(held["uses"], plain["uses"] + D("12500"), "1")
    assert _close(held["amount"]["Sponsor piece"], plain["amount"]["Sponsor piece"] + D("12500"), "2")
    assert await _releases(session, held) == [("Senior — Tax Escrow handed back", 12, D("12500"))]

    # No month typed: it comes back at the sale.
    late = await _deal(session, [FIRST], senior={"tax_escrow": {"months": 6, "tax_rate_pct": 1.0}})
    (label, month, amount, at_sale), = await _releases(session, late, at_sale=True)
    assert (label, amount, at_sale) == ("Senior — Tax Escrow handed back", D("12500"), True) and month > 12


@pytest.mark.asyncio
@pytest.mark.integration
async def test_the_lenders_tax_figure_wins_and_a_set_amount_wins_over_both(session: AsyncSession) -> None:
    """The yearly tax is the lender's own property tax figure when its
    settings carry one (Freddie sizes on full taxes), else the percent of
    the price. A set amount replaces the months."""
    lender = await _deal(session, [FIRST], senior={
        "underwriting": {"property_tax_annual": 48000},
        "tax_escrow": {"months": 3, "tax_rate_pct": 1.0}})
    assert _escrow_lines(lender) == [{"Senior — Tax Escrow": D("12000")}]   # 3 months of $48,000

    fixed = await _deal(session, [FIRST], senior={"tax_escrow": {"months": 3, "tax_rate_pct": 1.0, "amount": 49517}})
    assert _escrow_lines(fixed) == [{"Senior — Tax Escrow": D("49517")}]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_two_properties_on_one_loan(session: AsyncSession) -> None:
    """A percent of the price is each property's own; a set amount is one
    escrow for the loan, split by each property's share, adding up to it."""
    rate = {"tax_escrow": {"months": 6, "tax_rate_pct": 1.0, "released_month": 12}}
    pooled = await _deal(session, [FIRST, SECOND], senior=rate)
    assert _escrow_lines(pooled) == [{"Senior — Tax Escrow": D("12500")}, {"Senior — Tax Escrow": D("25000")}]
    assert sorted(a for _l, _m, a in await _releases(session, pooled)) == [D("12500"), D("25000")]

    fixed = await _deal(session, [FIRST, SECOND], senior={"tax_escrow": {"amount": 90000}}, computes=3)
    assert fixed["more_passes"][-1] is False
    first, second = (lines["Senior — Tax Escrow"] for lines in _escrow_lines(fixed))
    assert _close(first + second, D("90000"), "2") and first < second


# ── No property tax while it is held (FOLLOWUPS 304) ─────────────────────────

@pytest.mark.unit
def test_the_exemption_reaching_back_to_closing_is_a_setting_of_its_own() -> None:
    alone = read_tax_escrow({"tax_escrow": {"no_tax": True}})
    assert alone == TaxEscrow(no_tax=True) and not alone.sized
    assert alone.as_dict() == {"no_tax": True}
    both = read_tax_escrow({"tax_escrow": {"months": 6, "released_month": 12, "no_tax": "1"}})
    assert both.as_dict() == {"months": 6.0, "released_month": 12, "no_tax": True}
    assert read_tax_escrow({"tax_escrow": {"months": 6, "no_tax": False}}).no_tax is False


async def _tax_paid(session: AsyncSession, deal) -> Decimal:
    """Property tax charged over the hold."""
    project = await session.get(Project, uuid.UUID(deal["projects"][0]))
    return sum((D(str(i.net_amount)) for i in (await session.execute(select(CashFlowLineItem).where(
        CashFlowLineItem.scenario_id == project.scenario_id,
        CashFlowLineItem.label == "Real Estate Taxes"))).scalars()), D("0"))


@pytest.mark.asyncio
@pytest.mark.integration
async def test_no_property_tax_while_held_and_the_escrow_sized_on_the_propertys_own_tax(
    session: AsyncSession,
) -> None:
    """Churchill Village (FOLLOWUPS 304): the OM's tax line sizes the escrow
    (six months of $25,000), and with the exemption reaching back to closing
    the deal pays none of it: a larger NOI, so a larger senior loan."""
    escrow = {"months": 6, "tax_rate_pct": 1.0, "released_month": 12}
    taxed = await _deal(session, [FIRST], tax=D("25000"), senior={"tax_escrow": dict(escrow)})
    free = await _deal(session, [FIRST], tax=D("25000"), senior={"tax_escrow": {**escrow, "no_tax": True}})

    # The property's own tax wins over the percent of price (1% would be $12,500).
    assert _escrow_lines(taxed) == [{"Senior — Tax Escrow": D("12500")}]
    assert await _tax_paid(session, taxed) > D("25000")
    assert _escrow_lines(free) == [{"Senior — Tax Escrow": D("12500")}]
    assert await _tax_paid(session, free) == 0
    assert free["amount"]["Senior"] > taxed["amount"]["Senior"]
    assert await _releases(session, free) == [("Senior — Tax Escrow handed back", 12, D("12500"))]

    # Without a tax line, the percent of price still sizes it.
    priced = await _deal(session, [FIRST], senior={"tax_escrow": {"months": 6, "tax_rate_pct": 2.0}})
    assert _escrow_lines(priced) == [{"Senior — Tax Escrow": D("25000")}]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_no_tax_only_where_a_known_program_runs(session: AsyncSession) -> None:
    """Steph 12-20 (FOLLOWUPS 307, Willamette Pointe in Woodburn): in a city
    where no exemption program is known the deal pays its property tax, the
    loan's "no tax" box notwithstanding, and says why. Portland's program
    runs in Portland, so there it pays none."""
    from app.models.deal import UseLine

    escrow = {"months": 6, "tax_rate_pct": 1.0, "released_month": 12, "no_tax": True}
    portland = await _deal(session, [FIRST], tax=D("25000"), senior={"tax_escrow": dict(escrow)},
                           city="Portland")
    assert await _tax_paid(session, portland) == 0
    woodburn = await _deal(session, [FIRST], tax=D("25000"), senior={"tax_escrow": dict(escrow)},
                           city="Woodburn")
    assert await _tax_paid(session, woodburn) > D("25000")
    assert woodburn["amount"]["Senior"] < portland["amount"]["Senior"]
    # FOLLOWUPS 324 ruling 6 (Steph 12-22): a deal charged its tax raises no
    # tax escrow at all -- nothing held for an exemption that is not coming,
    # and no made-up refund a year in. Portland's escrow stays.
    assert _escrow_lines(portland) == [{"Senior \u2014 Tax Escrow": D("12500")}]
    assert _escrow_lines(woodburn) == [{}]
    assert await _releases(session, woodburn) == []
    assert not [u for u in (await session.execute(select(UseLine).where(
        UseLine.project_id == uuid.UUID(woodburn["projects"][0])))).scalars()
        if u.label.endswith(TAX_ESCROW_SUFFIX)]


@pytest.mark.asyncio
async def test_the_bond_rule_names_the_property_not_its_starting_name():
    """FOLLOWUPS 306: every new deal's property starts as "Default Project";
    messages use the property's own name instead."""
    from types import SimpleNamespace

    from app.engines.cashflow import _property_display_name

    class _Session:
        def __init__(self, opp):
            self.opp = opp

        async def get(self, _model, _id):
            return self.opp

    opp = SimpleNamespace(name=None, listing_name="Powell Heights")
    assert await _property_display_name(
        _Session(opp), SimpleNamespace(name="Default Project", opportunity_id=1)) == "Powell Heights"
    assert await _property_display_name(
        _Session(opp), SimpleNamespace(name="Building B", opportunity_id=1)) == "Building B"
    assert await _property_display_name(
        _Session(None), SimpleNamespace(name="Default Project", opportunity_id=None)) == "Default Project"


@pytest.mark.unit
def test_the_exempt_share_is_read_only_with_no_tax() -> None:
    """Steph 12-20: Crenshaw's exemption is pro rata to tenants at or below
    80% of area median income (OS p.32); 71.2% of its homes at closing."""
    part = read_tax_escrow({"tax_escrow": {"no_tax": True, "exempt_share_pct": "71.2"}})
    assert part.exempt_share == D("0.712")
    assert part.as_dict() == {"no_tax": True, "exempt_share_pct": 71.2}
    assert read_tax_escrow({"tax_escrow": {"no_tax": True}}).exempt_share == 1
    assert read_tax_escrow({"tax_escrow": {"no_tax": True, "exempt_share_pct": 100}}).exempt_share_pct is None
    assert read_tax_escrow({"tax_escrow": {"no_tax": True, "exempt_share_pct": -5}}).exempt_share == 1
    # Without "no tax" the share means nothing.
    assert read_tax_escrow({"tax_escrow": {"months": 6, "exempt_share_pct": 50}}).exempt_share == 0


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_partial_exemption_charges_the_rest_of_the_tax(session: AsyncSession) -> None:
    """With the share set the property pays the part the exemption does not
    cover; the tax lines themselves are not changed."""
    from app.models.deal import OperatingExpenseLine

    escrow = {"months": 6, "tax_rate_pct": 1.0, "released_month": 12, "no_tax": True}
    full = await _deal(session, [FIRST], tax=D("25000"), senior={"tax_escrow": dict(escrow)},
                       city="Portland")
    part = await _deal(session, [FIRST], tax=D("25000"),
                       senior={"tax_escrow": {**escrow, "exempt_share_pct": 71.2}}, city="Portland")
    plain = await _deal(session, [FIRST], tax=D("25000"), senior={}, city="Portland")
    assert await _tax_paid(session, full) == 0
    paid, whole = await _tax_paid(session, part), await _tax_paid(session, plain)
    assert whole > 0 and abs(paid - whole * D("0.288")) < 1
    assert part["amount"]["Senior"] < full["amount"]["Senior"]
    stored = (await session.execute(select(OperatingExpenseLine.annual_amount).where(
        OperatingExpenseLine.project_id == uuid.UUID(part["projects"][0]),
        OperatingExpenseLine.label == "Real Estate Taxes"))).scalars().all()
    assert stored and all(D(str(a)) == D("25000") for a in stored)
