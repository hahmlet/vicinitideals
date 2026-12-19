"""A set-amount loan that passes on what one property does not need
(`source.pass_extra`, `app/engines/cashflow._pass_extra_between_properties`,
FOLLOWUPS 285), on a small deal: two bought buildings, one loan of a set
amount entered on the first, the owner putting in the rest (the owner's
cash is whatever a building's costs still need: it is not stored as an
amount, so the tests read it as costs less the loan's part).

The four-building case with engine-sized senior bonds and a gap-filling
junior is in `test_cdco_rebuild.py`.
"""
from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import compute_cash_flows
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.deal import OperationalInputs, ProjectType, UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org
from tests.engines.test_cdco_rebuild import PROPERTIES, _operations, _plain

D = Decimal
FIRST, SECOND = "First", "Second"
PRICE = {FIRST: "1000000", SECOND: "2000000"}
LOAN, OWNER = "Seller note", "Owner"


async def _deal(session: AsyncSession, *, amount: str, passing: object, on_both: bool = True) -> dict:
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Two buildings")
    dm, inputs, income, opex = await seed_deal_model_with_financials(session, opp, user)
    dm.project_type = ProjectType.acquisition
    first = (await session.execute(select(Project).where(Project.scenario_id == dm.id))).scalar_one()
    first.name = FIRST
    await session.delete(income)
    await session.delete(opex)
    _plain(inputs, "0")
    inputs.unit_count_new = 54
    second = Project(id=uuid.uuid4(), scenario_id=dm.id, opportunity_id=opp.id, name=SECOND)
    session.add(second)
    await session.flush()
    more = OperationalInputs(id=uuid.uuid4(), project_id=second.id, unit_count_new=54)
    _plain(more, "0")
    session.add(more)
    projects = {FIRST: first, SECOND: second}
    for name, project in projects.items():
        session.add_all(_operations(project.id, PROPERTIES["Alcove Hollywood"]))
        session.add(UseLine(project_id=project.id, label="Acquisition", amount=D(PRICE[name]),
                            phase="acquisition", cost_category="acquisition"))
    source = {"auto_size": False, "amount": amount, "interest_rate_pct": 6.0, "finance_cost_pct": 0,
              "hold_term_years": 10, "leftover_cash": {"share_pct": 100, "pays": "interest"}}
    if passing is not None:
        source["pass_extra"] = {"from": str(first.id) if passing is True else passing}
    loan = CapitalModule(
        scenario_id=dm.id, label=LOAN, vehicle_type=VehicleType.debt.value, stack_position=1,
        source=source, carry={"carry_type": "io_only"},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale", "vehicle": "sale"},
        active_phase_start="acquisition", active_phase_end="exit")
    owner = CapitalModule(
        scenario_id=dm.id, label=OWNER, vehicle_type=VehicleType.equity.value, stack_position=90,
        source={"auto_size": True, "is_residual": True},
        active_phase_start="acquisition", active_phase_end="exit")
    session.add_all([loan, owner])
    await session.flush()
    session.add(CapitalModuleProject(capital_module_id=loan.id, project_id=first.id, amount=D(amount),
                                     auto_size=False))
    if on_both:
        session.add(CapitalModuleProject(capital_module_id=loan.id, project_id=second.id, amount=D(0),
                                         auto_size=False))
    for project in projects.values():
        session.add(CapitalModuleProject(capital_module_id=owner.id, project_id=project.id, amount=D(0),
                                         auto_size=True))
    await session.flush()
    dm_id, ids, names = dm.id, {LOAN: loan.id, OWNER: owner.id}, {p.id: n for n, p in projects.items()}
    again = []
    for _ in range(5):
        again.append(bool((await compute_cash_flows(dm_id, session)).get("needs_recompute")))
        await session.commit()
    session.expire_all()
    share = {}
    for j in (await session.execute(select(CapitalModuleProject).where(
            CapitalModuleProject.capital_module_id.in_(list(ids.values()))))).scalars():
        label = next(k for k, v in ids.items() if v == j.capital_module_id)
        share[(label, names[j.project_id])] = D(str(j.amount))
    costs = {}
    for pid, name in names.items():
        costs[name] = sum((D(str(u.amount or 0)) for u in (await session.execute(
            select(UseLine).where(UseLine.project_id == pid))).scalars()), D(0))
    total = D(str((await session.get(CapitalModule, ids[LOAN])).source.get("amount") or 0))
    return {"share": share, "costs": costs, "again": again, "total": total}


@pytest.mark.asyncio
@pytest.mark.integration
async def test_left_as_it_is_the_whole_amount_stays_where_it_was_entered(session: AsyncSession) -> None:
    """The default: $1.5M entered on a building that costs $1.0M stays
    there, and the owner pays for the whole of the other building."""
    b = await _deal(session, amount="1500000", passing=None)
    assert b["share"][(LOAN, FIRST)] == 1_500_000 and b["share"][(LOAN, SECOND)] == 0
    assert b["costs"] == {FIRST: 1_000_000, SECOND: 2_000_000}      # the owner pays all $2.0M of the second
    assert b["again"] == [False] * 5 and b["total"] == 1_500_000


@pytest.mark.asyncio
@pytest.mark.integration
async def test_what_the_first_building_does_not_need_cuts_the_owners_cash_on_the_second(
    session: AsyncSession,
) -> None:
    """Passing on: the first building keeps what its costs need, the rest
    goes to the second, and the owner puts in that much less there."""
    b = await _deal(session, amount="1500000", passing=True)
    share, costs = b["share"], b["costs"]
    assert share[(LOAN, FIRST)] == costs[FIRST] == 1_000_000
    assert share[(LOAN, SECOND)] == 500_000 and b["total"] == 1_500_000
    assert costs[SECOND] - share[(LOAN, SECOND)] == 1_500_000       # the owner's cash, down from $2.0M
    # One pass moves it, the next confirms it: then nothing asks for another.
    assert b["again"][0] is True and b["again"][2:] == [False] * 3


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_loan_smaller_than_its_own_building_needs_passes_nothing(session: AsyncSession) -> None:
    b = await _deal(session, amount="600000", passing=True)
    assert b["share"][(LOAN, FIRST)] == 600_000 and b["share"][(LOAN, SECOND)] == 0
    assert b["costs"][FIRST] - b["share"][(LOAN, FIRST)] == 400_000 and b["again"] == [False] * 5


@pytest.mark.asyncio
@pytest.mark.integration
async def test_more_than_both_buildings_need_stays_on_the_first(session: AsyncSession) -> None:
    b = await _deal(session, amount="3500000", passing=True)
    assert b["share"][(LOAN, SECOND)] == 2_000_000 and b["share"][(LOAN, FIRST)] == 1_500_000
    assert b["costs"][SECOND] - b["share"][(LOAN, SECOND)] == 0 and b["total"] == 3_500_000


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_building_the_loan_was_never_attached_to_is_attached_when_it_receives(
    session: AsyncSession,
) -> None:
    """The loan has a row for the first building only and names no
    property of the deal: it starts from the building holding it, and the
    second building gets its own row when money is passed to it."""
    b = await _deal(session, amount="1500000", passing="not-a-property", on_both=False)
    assert b["share"][(LOAN, FIRST)] == 1_000_000 and b["share"][(LOAN, SECOND)] == 500_000
