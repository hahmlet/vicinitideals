"""Several properties financed by one bond issue (FOLLOWUPS 285, outline
area 11).

One deal, two properties, one shared set of loans: the senior loan is the
sum of what each property's own lender tests allow, the middle piece is a
percent of each property's price, one junior loan fills what the costs still
need, and the junior loans are paid from the leftover cash of both
properties as one pool. The check throughout: the pooled deal equals the
two properties financed apart, added up - except what an issue has only one
of (the yearly fee behind the junior loan).
"""
from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import compute_cash_flows
from app.engines.waterfall import compute_waterfall
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType, WaterfallResult
from app.models.cashflow import OperationalOutputs
from app.models.deal import IncomeStream, IncomeStreamType, OperatingExpenseLine, OperationalInputs, UseLine
from app.models.project import Project
from tests.conftest import (
    PRODUCTION_ACTIVE_PHASES, seed_deal_model_with_financials, seed_opportunity, seed_org,
)

D = Decimal
POOL = {"share_pct": 75, "share_of": "pool"}
FEE = {"label": "Administrator fee", "annual_amount": 12000, "growth_pct": 3}
# (units, purchase price): the second property is twice the first.
FIRST, SECOND = (8, D("2500000")), (16, D("5000000"))


def _loans(dm_id, reserve_back: bool = False, senior: dict | None = None) -> list[CapitalModule]:
    def debt(label, pos, **source):
        return CapitalModule(
            scenario_id=dm_id, label=label, vehicle_type=VehicleType.debt.value, stack_position=pos,
            source={"interest_rate_pct": 6.0, "amort_term_years": 30, "hold_term_years": 10, **source},
            carry={"carry_type": "pi", "amort_term_years": 30},
            exit_terms={"exit_type": "full_payoff", "trigger": "sale", "vehicle": "sale"},
            active_phase_start="acquisition", active_phase_end="exit",
        )
    return [
        debt("Senior", 1, auto_size=True, dscr_min=1.25, ltv_pct=65,
             **({"reserve_returned_at_payoff": True} if reserve_back else {}), **(senior or {})),
        debt("Mezzanine", 2, auto_size=False, amount_pct_of_price=15.25, par_round_to=5000,
             finance_cost_pct=0, interest_rate_pct=7.5,
             leftover_cash={**POOL, "pays": "interest", "fee_after": dict(FEE)}),
        debt("Sponsor piece", 3, auto_size=True, interest_rate_pct=8.0, leftover_cash=dict(POOL)),
        CapitalModule(
            scenario_id=dm_id, label="Owner", vehicle_type=VehicleType.equity.value,
            stack_position=90, source={"auto_size": True, "is_residual": True},
            active_phase_start="acquisition", active_phase_end="exit",
        ),
    ]


def _plain_costs(inputs: OperationalInputs) -> None:
    """Costs as lines only, so the first compute's NOI is every compute's."""
    inputs.debt_types = ["permanent_debt"]
    inputs.debt_sizing_mode = "dual_constraint"
    inputs.opex_per_unit_annual = D("0")
    inputs.mgmt_fee_pct = D("0")
    inputs.property_tax_annual = D("0")
    inputs.insurance_annual = D("0")
    inputs.capex_reserve_per_unit_annual = D("0")


async def _second_property(session, dm, opp, units: int) -> Project:
    project = Project(id=uuid.uuid4(), scenario_id=dm.id, opportunity_id=opp.id, name="Second Property")
    session.add(project)
    await session.flush()
    inputs = OperationalInputs(
        id=uuid.uuid4(), project_id=project.id, unit_count_new=units,
        exit_cap_rate_pct=D("5.5"), expense_growth_rate_pct_annual=D("3.0"))
    _plain_costs(inputs)
    session.add_all([
        inputs,
        IncomeStream(
            id=uuid.uuid4(), project_id=project.id, stream_type=IncomeStreamType.residential_rent,
            label="1BR Units", unit_count=units, amount_per_unit_monthly=D("1450"),
            stabilized_occupancy_pct=D("95"), escalation_rate_pct_annual=D("3.0"),
            active_in_phases=list(PRODUCTION_ACTIVE_PHASES)),
        OperatingExpenseLine(
            id=uuid.uuid4(), project_id=project.id, label="Property Management",
            annual_amount=D("8640") * units / 8, escalation_rate_pct_annual=D("3.0"),
            active_in_phases=list(PRODUCTION_ACTIVE_PHASES)),
    ])
    await session.flush()
    return project


async def _deal(session: AsyncSession, properties: list[tuple[int, Decimal]],
                found_money: dict[int, str] | None = None, reserve_back: bool = False,
                senior: dict | None = None) -> dict:
    """A deal with the given properties under one set of loans, computed
    twice and run through the waterfall. Returns what the loans came to."""
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name=f"Issue {uuid.uuid4().hex[:6]}")
    dm, inputs, income, opex = await seed_deal_model_with_financials(session, opp, user)
    first = (await session.execute(select(Project).where(Project.scenario_id == dm.id))).scalar_one()
    _plain_costs(inputs)
    units, _price = properties[0]
    inputs.unit_count_new = units
    income.unit_count = units
    opex.annual_amount = D("8640") * units / 8
    projects = [first]
    for more_units, _p in properties[1:]:
        projects.append(await _second_property(session, dm, opp, more_units))
    modules = _loans(dm.id, reserve_back, senior)
    session.add_all(modules)
    for project, (_u, price) in zip(projects, properties):
        session.add(UseLine(project_id=project.id, label="Purchase", amount=price,
                            phase="acquisition", cost_category="acquisition"))
    await session.flush()
    for m in modules:
        for project in projects:
            session.add(CapitalModuleProject(
                capital_module_id=m.id, project_id=project.id, amount=D("0"),
                auto_size=bool(m.source.get("auto_size"))))
    await session.flush()
    dm_id = dm.id
    ids = {m.label: m.id for m in modules}
    project_ids = [p.id for p in projects]

    # As Calculate does it: the second pass is not committed before the
    # waterfall runs, which reloads every loan from the database.
    await compute_cash_flows(dm_id, session)
    await session.commit()
    await compute_cash_flows(dm_id, session)
    if found_money:
        # Released float earnings, as the cash flow engine leaves them: on
        # each property's own outputs row, keyed by month.
        for row in (await session.execute(select(OperationalOutputs).where(
                OperationalOutputs.scenario_id == dm_id))).scalars():
            row.float_earnings_series = {
                "found_money_periods": {str(k): v for k, v in found_money.items()}}
        await session.flush()
    await compute_waterfall(session=session, deal_model_id=dm_id)
    await session.commit()
    session.expire_all()
    yearly = next((row.yearly_cash for row in (await session.execute(select(OperationalOutputs).where(
        OperationalOutputs.scenario_id == dm_id))).scalars() if row.yearly_cash), None)

    mods = {label: await session.get(CapitalModule, i) for label, i in ids.items()}
    junctions = {}
    for j in (await session.execute(select(CapitalModuleProject).where(
            CapitalModuleProject.capital_module_id.in_(list(ids.values()))))).scalars():
        label = next(k for k, v in ids.items() if v == j.capital_module_id)
        junctions[(label, project_ids.index(j.project_id))] = D(str(j.amount))
    paid: dict[str, Decimal] = {}
    paid_by_period: dict[str, dict[int, Decimal]] = {}
    for r in (await session.execute(
            select(WaterfallResult).where(WaterfallResult.scenario_id == dm_id))).scalars():
        label = next(k for k, v in ids.items() if v == r.capital_module_id)
        paid[label] = paid.get(label, D("0")) + D(str(r.cash_distributed))
        per = paid_by_period.setdefault(label, {})
        per[r.period] = per.get(r.period, D("0")) + D(str(r.cash_distributed))
    uses = D("0")
    for pid in project_ids:
        for u in (await session.execute(select(UseLine).where(UseLine.project_id == pid))).scalars():
            uses += D(str(u.amount))
    return {
        "amount": {k: D(str(m.source.get("amount") or 0)) for k, m in mods.items()},
        "source": {k: dict(m.source) for k, m in mods.items()},
        "junction": junctions, "paid": paid, "paid_by_period": paid_by_period, "uses": uses,
        "yearly": yearly, "projects": [str(p) for p in project_ids],
    }


def _close(a: Decimal, b: Decimal, tolerance: str = "2") -> bool:
    return abs(a - b) <= D(tolerance)


@pytest.mark.asyncio
@pytest.mark.integration
async def test_one_issue_over_two_properties_is_the_two_financed_apart_added_up(
    session: AsyncSession,
) -> None:
    alone_a = await _deal(session, [FIRST])
    alone_b = await _deal(session, [SECOND])
    pooled = await _deal(session, [FIRST, SECOND])

    # Sizing: each property's share of every loan is what it would get alone
    # (the senior by its own lender tests, the middle piece by its own price,
    # the gap piece by its own costs), and the loan is their sum.
    for label in ("Senior", "Mezzanine", "Sponsor piece", "Owner"):
        a, b = alone_a["amount"][label], alone_b["amount"][label]
        assert _close(pooled["junction"][(label, 0)], a), label
        assert _close(pooled["junction"][(label, 1)], b), label
        assert _close(pooled["amount"][label], a + b), label
    assert pooled["amount"]["Owner"] == 0
    assert pooled["amount"]["Mezzanine"] == D("1140000")        # 15.25% of each price, in $5,000s
    assert _close(sum(pooled["amount"].values(), D("0")), pooled["uses"])
    assert _close(pooled["uses"], alone_a["uses"] + alone_b["uses"])

    # Paying: interest builds up once a month on the whole loan (not once per
    # property), and the payoff at sale is worked out once.
    for label in ("Senior", "Mezzanine", "Sponsor piece"):
        assert _close(pooled["paid"][label], alone_a["paid"][label] + alone_b["paid"][label], "5"), label
    month = pooled["paid_by_period"]["Mezzanine"]
    assert _close(month[12], alone_a["paid_by_period"]["Mezzanine"][12]
                  + alone_b["paid_by_period"]["Mezzanine"][12], "0.05")

    # One issue has one administrator fee, where two deals would have two.
    def fee(deal) -> Decimal:
        return D(deal["source"]["Mezzanine"]["leftover_cash_fee_paid"]["total"])

    assert D("0") < fee(pooled) < fee(alone_a) + fee(alone_b)
    yearly_due = [D("12000") * D("1.03") ** y for y in range(12)]
    for year, paid in enumerate(pooled["source"]["Mezzanine"]["leftover_cash_fee_paid"]["by_year"]):
        assert D(paid) <= yearly_due[year] + 1, year
    # What the second fee would have cost stays with the owner.
    saved = fee(alone_a) + fee(alone_b) - fee(pooled)
    assert _close(pooled["paid"]["Owner"],
                  alone_a["paid"]["Owner"] + alone_b["paid"]["Owner"] + saved, "10")


@pytest.mark.asyncio
@pytest.mark.integration
async def test_found_money_is_counted_once_for_each_property_that_has_it(
    session: AsyncSession,
) -> None:
    """Released float earnings sit on each property's own results. The
    waterfall adds every property's, once in its month - not one property's
    once per cash flow row."""
    plain = await _deal(session, [FIRST, SECOND])
    with_money = await _deal(session, [FIRST, SECOND], found_money={24: "1000"})
    found = next(r for r in with_money["yearly"]["available"] if r["kind"] == "found_money")
    assert found["total"] == "2000" and found["by_year"][2] == "2000"   # $1,000 from each property
    assert not [r for r in plain["yearly"]["available"] if r["kind"] == "found_money"]
    # Every dollar of it is handed out, and nothing else moved.
    paid = sum((D(r["total"]) for r in with_money["yearly"]["paid"]), D("0"))
    paid_plain = sum((D(r["total"]) for r in plain["yearly"]["paid"]), D("0"))
    assert _close(paid - paid_plain, D("2000"), "12")
    assert abs(D(with_money["yearly"]["left_total"])) <= 12


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_reserve_held_with_a_loan_is_borrowed_in_full_and_handed_back(
    session: AsyncSession,
) -> None:
    """Steph 12-17: the unspent reserve comes back when the bond is paid
    off. Unmarked (the default) nothing changes; marked, every loan is drawn
    in full at closing and the reserve returns in the sale month - for one
    property and for two under one issue."""
    plain = await _deal(session, [FIRST])
    held = await _deal(session, [FIRST], reserve_back=True)
    assert held["amount"] == plain["amount"] and held["uses"] == plain["uses"]   # sizes nothing

    def row(deal, kind):
        return next(r for r in deal["yearly"]["available"] if r["kind"] == kind)

    # Unmarked: less is put in than the costs (the unspent reserve is never
    # drawn). Marked: every dollar of the costs is put in.
    assert D(row(plain, "put_in")["total"]) < plain["uses"] - 1000
    assert _close(D(row(held, "put_in")["total"]), held["uses"], "2")
    unspent = held["uses"] - D(row(plain, "put_in")["total"])
    # It goes out in year 1 and comes back in the sale year: nothing net.
    assert _close(D(row(held, "one_time")["total"]), D(row(plain, "one_time")["total"]), "2")
    assert _close(D(row(held, "one_time")["by_year"][0]),
                  D(row(plain, "one_time")["by_year"][0]) - unspent, "2")
    # The last loan in the stack is now lent in full, so it is repaid more.
    assert held["paid"]["Sponsor piece"] > plain["paid"]["Sponsor piece"] + 1000
    assert _close(held["paid"]["Senior"], plain["paid"]["Senior"])
    assert _close(held["paid"]["Mezzanine"], plain["paid"]["Mezzanine"], "5")

    # Two properties under one issue: each holds and returns its own.
    held_b = await _deal(session, [SECOND], reserve_back=True)
    pooled = await _deal(session, [FIRST, SECOND], reserve_back=True)
    assert _close(D(row(pooled, "put_in")["total"]), pooled["uses"], "3")
    for label in ("Senior", "Mezzanine", "Sponsor piece"):
        assert _close(pooled["paid"][label], held["paid"][label] + held_b["paid"][label], "5"), label


#: A senior lender with its own tests, so every result table is written.
TESTED_SENIOR = {
    "sizing_tests": {"payment": "amortizing"},
    "dscr_test": "every_year",
    "underwriting": {"vacancy_floor_pct": 7},
    "stack_tests": {"combined_dscr_min": 1.0, "combined_ltv_max_pct": 100},
    "refi_test": {"at_year": 5, "rate_pct": 7},
}


def _money_close(a, b, tolerance: str = "3") -> bool:
    if a is None or b is None:
        return a is b
    return abs(D(str(a)) - D(str(b))) <= D(tolerance)


@pytest.mark.asyncio
@pytest.mark.integration
async def test_each_propertys_results_are_kept_and_the_issue_adds_up(session: AsyncSession) -> None:
    """Each property's pass writes the same result keys on a shared loan.
    All of them are kept (not only the last property's), and the loan's own
    result tables are the issue's: the properties added up."""
    alone = [await _deal(session, [FIRST], senior=TESTED_SENIOR),
             await _deal(session, [SECOND], senior=TESTED_SENIOR)]
    pooled = await _deal(session, [FIRST, SECOND], senior=TESTED_SENIOR)
    src = pooled["source"]["Senior"]

    # One property: no by-property view at all.
    for deal in alone:
        assert "results_by_project" not in deal["source"]["Senior"]
        assert "issue_summary" not in deal["source"]["Senior"]
        assert deal["source"]["Senior"]["sizing_summary"]["binding"] in ("dscr", "ltv", "gap_fill")

    # Each property's results are what it gets financed alone.
    by = src["results_by_project"]
    assert list(by) == pooled["projects"]
    for mine, deal in zip(by.values(), alone):
        own = deal["source"]["Senior"]
        assert _money_close(mine["amount"], deal["amount"]["Senior"])
        for key in ("gap_fill", "dscr", "ltv", "noi", "value"):
            assert _money_close(mine["sizing_summary"][key], own["sizing_summary"][key]), key
        assert mine["sizing_summary"]["binding"] == own["sizing_summary"]["binding"]
        assert len(mine["coverage_by_year"]) == len(own["coverage_by_year"])
        assert _money_close(mine["coverage_by_year"][0]["noi"], own["coverage_by_year"][0]["noi"])
        assert _money_close(mine["refi_test_result"]["balance"], own["refi_test_result"]["balance"])
        assert _money_close(mine["underwriting_noi"]["underwritten_noi"],
                            own["underwriting_noi"]["underwritten_noi"])

    # The issue: the by-property list and its totals.
    issue = src["issue_summary"]
    rows = issue["properties"]
    assert [r["project_id"] for r in rows] == pooled["projects"]
    assert rows[1]["name"] == "Second Property"
    assert D(issue["amount"]) == sum((D(r["amount"]) for r in rows), D("0"))
    assert _money_close(issue["amount"], pooled["amount"]["Senior"])
    assert abs(sum(r["share_pct"] for r in rows) - 100) < 0.02
    assert D(issue["noi"]) == sum((D(r["noi"]) for r in rows), D("0"))
    assert _money_close(issue["underwriting_noi"]["underwritten_noi"],
                        sum(d["source"]["Senior"]["underwriting_noi"]["underwritten_noi"] for d in alone))

    # The loan's own tables are the issue's.
    sizing = src["sizing_summary"]
    for key in ("gap_fill", "dscr", "ltv", "noi", "value"):
        parts = [d["source"]["Senior"]["sizing_summary"][key] for d in alone]
        if any(p is None for p in parts):
            assert sizing[key] is None, key
        else:
            assert _money_close(sizing[key], sum((D(p) for p in parts), D("0")), "6"), key
    coverage = src["coverage_by_year"]
    for year, row in enumerate(coverage[:3]):
        parts = [d["source"]["Senior"]["coverage_by_year"][year] for d in alone]
        assert _money_close(row["noi"], sum((D(p["noi"]) for p in parts), D("0")), "6")
        assert _money_close(row["debt_service"], sum((D(p["debt_service"]) for p in parts), D("0")), "6")
        ratios = sorted(D(p["dscr"]) for p in parts)
        assert ratios[0] - D("0.01") <= D(row["dscr"]) <= ratios[1] + D("0.01")
    refi = src["refi_test_result"]
    assert _money_close(refi["balance"],
                        sum((D(d["source"]["Senior"]["refi_test_result"]["balance"]) for d in alone), D("0")), "6")
    assert refi["passes"] == (D(refi["balance"]) <= D(refi["allowed"]))
    # Whole-stack checks, run again on the added-up loans, NOI and value.
    stack = src["stack_test_result"]
    parts = [d["source"]["Senior"]["stack_test_result"] for d in alone]
    for key in ("noi", "all_debt_amount", "scheduled_payment"):
        assert _money_close(stack[key], sum((D(p[key]) for p in parts), D("0")), "8"), key
    ratios = sorted(D(p["combined_dscr"]) for p in parts)
    assert ratios[0] - D("0.01") <= D(stack["combined_dscr"]) <= ratios[1] + D("0.01")
    assert [r["label"] for r in stack["rows"]] == [r["label"] for r in parts[0]["rows"]]

    # The other shared loans carry the by-property view too; equity does not.
    assert len(pooled["source"]["Mezzanine"]["issue_summary"]["properties"]) == 2
    assert "issue_summary" not in pooled["source"]["Owner"]
