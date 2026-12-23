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
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import compute_cash_flows
from app.engines.waterfall import compute_waterfall
from app.models.capital import (
    CapitalModule, CapitalModuleProject, VehicleType, WaterfallResult, WaterfallTier,
)
from app.models.cashflow import CashFlow, CashFlowLineItem, OperationalOutputs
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


def _loans(dm_id, reserve_back: bool = False, senior: dict | None = None,
           funds: dict | None = None) -> list[CapitalModule]:
    def debt(label, pos, **source):
        if (funds or {}).get(label):
            source["reserve_fund"] = dict(funds[label])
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
                senior: dict | None = None, funds: dict | None = None, computes: int = 2,
                reserve_per_unit: int = 0, plan: dict | None = None,
                tax: Decimal | None = None, city: str | None = None) -> dict:
    """A deal with the given properties under one set of loans, computed
    twice and run through the waterfall. Returns what the loans came to."""
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name=f"Issue {uuid.uuid4().hex[:6]}")
    if city:
        opp.city = city  # the property's city (FOLLOWUPS 307)
    dm, inputs, income, opex = await seed_deal_model_with_financials(session, opp, user)
    first = (await session.execute(select(Project).where(Project.scenario_id == dm.id))).scalar_one()
    _plain_costs(inputs)
    # The first property's replacement reserve: per unit a year, and its plan.
    inputs.capex_reserve_per_unit_annual = D(reserve_per_unit)
    inputs.replacement_reserve_plan = plan
    units, _price = properties[0]
    inputs.unit_count_new = units
    income.unit_count = units
    opex.annual_amount = D("8640") * units / 8
    if tax is not None:
        # The first property's property tax, a year (FOLLOWUPS 304).
        session.add(OperatingExpenseLine(
            id=uuid.uuid4(), project_id=first.id, label="Real Estate Taxes", annual_amount=tax,
            escalation_rate_pct_annual=D("3.0"), active_in_phases=list(PRODUCTION_ACTIVE_PHASES)))
    projects = [first]
    for more_units, _p in properties[1:]:
        projects.append(await _second_property(session, dm, opp, more_units))
    modules = _loans(dm.id, reserve_back, senior, funds)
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
    passes = []
    for _ in range(computes - 1):
        passes.append(await compute_cash_flows(dm_id, session))
        await session.commit()
    passes.append(await compute_cash_flows(dm_id, session))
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
    outputs = list((await session.execute(select(OperationalOutputs).where(
        OperationalOutputs.scenario_id == dm_id))).scalars())
    yearly = next((row.yearly_cash for row in outputs if row.yearly_cash), None)
    account = next((row.replacement_reserve_account for row in outputs
                    if row.project_id == project_ids[0]), None)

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
    lines: list[dict[str, Decimal]] = []
    for pid in project_ids:
        lines.append({})
        for u in (await session.execute(select(UseLine).where(UseLine.project_id == pid))).scalars():
            uses += D(str(u.amount))
            lines[-1][u.label] = D(str(u.amount))
    exit_months = {r.period for r in (await session.execute(select(CashFlow).where(
        CashFlow.scenario_id == dm_id, CashFlow.period_type == "exit"))).scalars()}
    items = list((await session.execute(select(CashFlowLineItem).where(
        CashFlowLineItem.scenario_id == dm_id).order_by(CashFlowLineItem.period))).scalars())
    released = [
        {"label": i.label, "amount": D(str(i.net_amount)), "at_sale": i.period in exit_months}
        for i in items if (i.adjustments or {}).get("detail") == "reserve_fund_released"
    ]
    reserve_events = [
        {"label": i.label, "amount": D(str(i.net_amount)), "month": i.period,
         "direction": i.adjustments["direction"], "at_sale": i.period in exit_months}
        for i in items if str((i.adjustments or {}).get("detail") or "").startswith("reserve_account")
    ]
    return {
        "account": account, "reserve_events": reserve_events,
        "lines": lines, "released": released,
        "more_passes": [bool(p.get("needs_recompute")) for p in passes],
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
    # Month 25 is in year 3 (the closing and months 1-12 are year 1: FOLLOWUPS 324).
    with_money = await _deal(session, [FIRST, SECOND], found_money={25: "1000"})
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


# ── A reserve fund held for one loan (FOLLOWUPS 290 step 2) ─────────────────

def _fund_lines(deal) -> dict[str, Decimal]:
    """Every "<loan> — Reserve Fund" cost line, added up over the properties."""
    out: dict[str, Decimal] = {}
    for lines in deal["lines"]:
        for label, amount in lines.items():
            if label.endswith(" — Reserve Fund"):
                out[label] = out.get(label, D("0")) + amount
    return out


def _yearly_payment(amount: Decimal, rate_pct: str = "6", years: int = 30) -> Decimal:
    r = D(rate_pct) / 1200
    return amount * r / (1 - (1 + r) ** (-12 * years)) * 12


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_loans_own_reserve_fund_is_raised_at_closing_and_released_at_payoff(
    session: AsyncSession,
) -> None:
    """Steph 12-17: a bond's reserve fund is borrowed money, built out of the
    debt proceeds and released when the bonds are redeemed. Six months of the
    senior loan's payments: a cost line named after the loan, the loan that
    fills the gap grows to raise it, and it comes back in the sale month."""
    plain = await _deal(session, [FIRST])
    assert _fund_lines(plain) == {} and plain["released"] == []      # no settings: nothing

    held = await _deal(session, [FIRST], funds={"Senior": {"months": 6}}, computes=3)
    fund = _fund_lines(held)["Senior — Reserve Fund"]
    assert list(_fund_lines(held)) == ["Senior — Reserve Fund"]
    # Sized by its own tests, the senior loan does not move; the fund is six
    # months of its level payment, in whole dollars.
    assert held["amount"]["Senior"] == plain["amount"]["Senior"]
    assert _close(fund, _yearly_payment(held["amount"]["Senior"]) / 2, "2")
    assert fund == fund.to_integral_value()
    # A real cost: the costs rise by it and the gap-filling loan raises it.
    assert _close(held["uses"], plain["uses"] + fund, "1")
    assert _close(held["amount"]["Sponsor piece"], plain["amount"]["Sponsor piece"] + fund, "2")
    # Released once, in the sale month, for the same dollars.
    assert held["released"] == [
        {"label": "Senior — Reserve Fund released", "amount": fund, "at_sale": True}]
    # A pass that moved the fund asks Calculate for another (the second
    # moves it too: the senior loan itself settles on its second pass); a
    # settled deal does not, and neither does a deal with no fund.
    assert held["more_passes"] == [True, True, False]
    assert plain["more_passes"] == [False, False]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_reserve_fund_on_a_loan_paid_from_leftover_cash(session: AsyncSession) -> None:
    """Such a loan has no scheduled payment, so months are counted on its
    interest. On the loan that fills the gap, the loan and its fund settle
    together: the loan raises the costs and its own fund, to the dollar."""
    plain = await _deal(session, [FIRST])
    mezz = await _deal(session, [FIRST], funds={"Mezzanine": {"months": 12}})
    # A year of interest at 7.5% on the percent-of-price loan.
    assert _close(_fund_lines(mezz)["Mezzanine — Reserve Fund"],
                  mezz["amount"]["Mezzanine"] * D("0.075"), "1")

    gap = await _deal(session, [FIRST], funds={"Sponsor piece": {"months": 6}})
    fund = _fund_lines(gap)["Sponsor piece — Reserve Fund"]
    loan = gap["amount"]["Sponsor piece"]
    assert _close(fund, loan * D("0.08") / 2, "1")                    # six months at 8%
    assert _close(loan, plain["amount"]["Sponsor piece"] + fund, "2")  # and it raises itself

    # A set amount replaces the months.
    fixed = await _deal(session, [FIRST], funds={"Senior": {"months": 6, "amount": 150000}})
    assert _fund_lines(fixed) == {"Senior — Reserve Fund": D("150000")}


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_reserve_fund_line_goes_when_its_setting_or_its_loan_does(session: AsyncSession) -> None:
    """Switched off on the loan, or the loan deleted: the next compute takes
    the cost line out. A cost line someone typed with the same name stays."""
    held = await _deal(session, [FIRST], funds={"Senior": {"months": 6}, "Mezzanine": {"months": 12}})
    assert len(_fund_lines(held)) == 2
    project_id = uuid.UUID(held["projects"][0])
    mods = {m.label: m for m in (await session.execute(select(CapitalModule).where(
        CapitalModule.label.in_(["Senior", "Mezzanine"]),
        CapitalModule.id.in_(select(CapitalModuleProject.capital_module_id).where(
            CapitalModuleProject.project_id == project_id))))).scalars()}
    dm_id = mods["Senior"].scenario_id
    senior = dict(mods["Senior"].source)
    senior.pop("reserve_fund")
    mods["Senior"].source = senior
    gone = mods["Mezzanine"].id
    for table, column in ((WaterfallResult, WaterfallResult.capital_module_id),
                          (WaterfallTier, WaterfallTier.capital_module_id),
                          (CapitalModuleProject, CapitalModuleProject.capital_module_id),
                          (CapitalModule, CapitalModule.id)):
        await session.execute(delete(table).where(column == gone))
    # (The database clears the cost line's link to the deleted loan.)
    session.add(UseLine(project_id=project_id, label="Lender — Reserve Fund", amount=D("5000"),
                        phase="acquisition", cost_category="soft"))
    await session.commit()
    session.expire_all()

    await compute_cash_flows(dm_id, session)
    await session.commit()
    session.expire_all()
    left = {u.label for u in (await session.execute(
        select(UseLine).where(UseLine.project_id == project_id))).scalars()
        if u.label.endswith(" — Reserve Fund")}
    assert left == {"Lender — Reserve Fund"}


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_reserve_fund_on_a_loan_two_properties_share(session: AsyncSession) -> None:
    """Months of payments: each property holds its share, and together they
    hold what the two financed apart would. A set amount is one fund for the
    whole loan: split by each property's share of it, adding up to the figure."""
    months = {"Senior": {"months": 6}, "Mezzanine": {"months": 12}}
    a = await _deal(session, [FIRST], funds=months)
    b = await _deal(session, [SECOND], funds=months)
    pooled = await _deal(session, [FIRST, SECOND], funds=months)
    for label, amount in _fund_lines(pooled).items():
        assert _close(amount, _fund_lines(a)[label] + _fund_lines(b)[label], "3"), label
    assert len(pooled["released"]) == 4 and all(r["at_sale"] for r in pooled["released"])
    assert _close(sum(r["amount"] for r in pooled["released"]), sum(_fund_lines(pooled).values()), "1")

    # (The split follows the loan's shares, so it settles a pass after they do.)
    fixed = await _deal(session, [FIRST, SECOND], funds={"Senior": {"amount": 300000}}, computes=3)
    assert fixed["more_passes"][-1] is False
    first, second = (lines["Senior — Reserve Fund"] for lines in fixed["lines"])
    assert _close(first + second, D("300000"), "2")
    share = fixed["junction"][("Senior", 0)] / fixed["amount"]["Senior"]
    assert _close(first, D("300000") * share, "2")
    assert first < second                                            # the bigger property holds more


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_loan_two_properties_share_is_replaced_as_the_two_apart_added_up(session: AsyncSession) -> None:
    """FOLLOWUPS 285, the loan replaced when its lender's commitment ends:
    each property's share is replaced on its own answer, so the issue's new
    loan, its cost and what the sale repays are the two financed apart."""
    refi = {"refi_test": {"at_year": 2, "rate_pct": 4.0, "dscr_min": 0.5, "replace": True, "cost_pct": 1}}
    a = await _deal(session, [FIRST], senior=refi)
    b = await _deal(session, [SECOND], senior=refi)
    pooled = await _deal(session, [FIRST, SECOND], senior=refi)

    def replaced(deal) -> dict:
        return deal["source"]["Senior"]["refi_test_result"]["replaced"]

    for deal in (a, b, pooled):
        assert replaced(deal)["loan_month"] == 24 and replaced(deal)["paid_down"] == "0"
    for key in ("new_loan", "cost"):
        assert _close(D(replaced(pooled)[key]), D(replaced(a)[key]) + D(replaced(b)[key]), "3"), key
    assert D(replaced(pooled)["new_loan"]) < pooled["amount"]["Senior"]       # two years paid down
    # The sale repays what the new loans still owe.
    assert _close(pooled["paid"]["Senior"], a["paid"]["Senior"] + b["paid"]["Senior"], "5")
    assert pooled["paid"]["Senior"] < D(replaced(pooled)["new_loan"])
    # Each property keeps its own record.
    by_project = pooled["source"]["Senior"]["results_by_project"]
    own = sorted(D(r["refi_test_result"]["replaced"]["new_loan"]) for r in by_project.values())
    assert _close(sum(own), D(replaced(pooled)["new_loan"]), "2") and own[0] < own[1]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_loan_two_properties_share_is_paid_down_at_conversion_as_the_two_apart_added_up(
    session: AsyncSession,
) -> None:
    """FOLLOWUPS 285 area 10: each property's share is tested and paid down
    on its own answer, so the issue's pay-down and what the sale repays are
    the two financed apart."""
    conv = {"conversion": {"after_months": 24, "dscr_min": 2.0, "pay_down": True}}
    a = await _deal(session, [FIRST], senior=conv)
    b = await _deal(session, [SECOND], senior=conv)
    pooled = await _deal(session, [FIRST, SECOND], senior=conv)

    def result(deal) -> dict:
        return deal["source"]["Senior"]["conversion_result"]

    for deal in (a, b, pooled):
        assert result(deal)["loan_month"] == 24 and result(deal)["passes"] is False
        assert D(result(deal)["paid_down"]) > 0
    for key in ("balance", "paid_down", "allowed"):
        assert _close(D(result(pooled)[key]), D(result(a)[key]) + D(result(b)[key]), "3"), key
    # The sale repays what is still owed after the pay-down.
    assert _close(pooled["paid"]["Senior"], a["paid"]["Senior"] + b["paid"]["Senior"], "5")
    assert pooled["paid"]["Senior"] < D(result(pooled)["allowed"])
    by_project = pooled["source"]["Senior"]["results_by_project"]
    own = sorted(D(r["conversion_result"]["paid_down"]) for r in by_project.values())
    assert _close(sum(own), D(result(pooled)["paid_down"]), "2") and own[0] < own[1]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_the_sale_repays_a_shared_loan_on_all_its_shares(session: AsyncSession) -> None:
    """One share of a loan can owe a different fraction at the sale than
    another (paid down when the loan converted or was replaced, the other
    not). The waterfall repays what all the shares owe over what all of them
    borrowed, not one property's fraction on the whole loan."""
    from uuid import uuid4

    from app.engines.cashflow import _expense_line_item
    from app.engines.equity_flows import PAYOFF_LABEL_PREFIX
    from app.engines.waterfall import _load_payoff_fractions
    from app.models.cashflow import LineItemCategory

    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Shares at the sale")
    dm, _inputs, _income, _opex = await seed_deal_model_with_financials(session, opp, user)
    shared, alone, old = uuid4(), uuid4(), uuid4()

    def owed(module_id, amount: str, fraction: float, principal: str | None):
        adj = {"phase": "exit", "direction": "informational", "detail": "loan_payoff_balance",
               "capital_module_id": str(module_id), "payoff_fraction": fraction}
        if principal is not None:
            adj["principal"] = principal
        return _expense_line_item(dm.id, 120, LineItemCategory.capital_event,
                                  f"{PAYOFF_LABEL_PREFIX}Senior", D(amount), adj)

    session.add_all([
        owed(shared, "600000", 0.6, "1000000"),      # this share was paid down
        owed(shared, "2700000", 0.9, "3000000"),     # this one was not
        owed(alone, "450000", 0.9, "500000"),
        # Items written before the principal was recorded: read as before.
        owed(old, "600000", 0.6, None), owed(old, "2700000", 0.9, None),
    ])
    await session.flush()
    fractions = await _load_payoff_fractions(session, dm.id)
    assert fractions[shared] == D("3300000") / D("4000000")
    assert fractions[alone] == D("0.9")
    assert fractions[old] in (D("0.6"), D("0.9"))
