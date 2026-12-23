"""Validation rebuild of a fifth real Freddie Mac-enhanced closing, the first
with a big taxable series: NYC HDC Housing Impact Bonds 2025 Series C
($41,275,000 tax-exempt) and D ($198,760,000 taxable), PACT Metro North
White Houses (516 units, Manhattan) and PACT Ocean Hill/Stuyvesant Gardens
(927 units, Brooklyn). Steph 12-20: validate more Freddie deals.

Answer key: the official statement dated 9/2025 (nychdc.com; saved in
``C:/Users/Steph/Downloads/Credit Enhanced/nyc-pact/``), pages 6 to 8:

- each property borrows twice from the bonds: a Freddie Mac-enhanced loan
  and a smaller HDC-enhanced loan (Metro North $80,160,000 + $8,910,000;
  Ocean Hill $135,865,000 + $15,100,000; $240,035,000 in all, the bonds);
- each loan's rate is 6.25% to the bondholders plus its enhancement and
  servicing fees, printed as one rate (7.19% / 6.63% / 7.20% / 6.60%), and
  on top a servicing fee of 0.20% a year of the ORIGINAL principal;
- five years interest only, then monthly payments that would repay the loan
  over forty years, the rest due January 1, 2055;
- at funding $2,943,589.00 goes to the Revenue Account: "the first full
  month's interest payment ... plus one month's principal and interest
  payment thereon upon commencement of amortization".

Entered as two ordinary deals (one a property, the document splits nothing
else between them), each loan at its printed rate with the 0.20% as a yearly
fee on the original amount. ASSUMED (not disclosed, checked against nothing):
rents and running costs, the purchase price (the loans and nothing else),
the senior HDC loans ahead of these (not part of this bond issue), the
rehabilitation, the tax credit equity and the bridge loans.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import DEBT_SERVICE_LINE_LABEL
from app.engines.cashflow import compute_cash_flows
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.cashflow import CashFlowLineItem
from app.models.deal import ProjectType, UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org
from tests.engines.test_crenshaw_rebuild import _loan

D = Decimal
CENT = D("0.01")
IO_MONTHS, AMORT_YEARS = 60, 40
SERVICING_PCT = 0.20                     # of original principal, a year

# (property, units, [(loan, amount, printed rate %)])
PROPERTIES = [
    ("PACT Metro North White Houses", 516,
     [("Freddie Mac enhanced loan", "80160000", "7.19"), ("HDC enhanced loan", "8910000", "6.63")]),
    ("PACT Ocean Hill/Stuyvesant Gardens", 927,
     [("Freddie Mac enhanced loan", "135865000", "7.20"), ("HDC enhanced loan", "15100000", "6.60")]),
]
DEPOSIT = D("2943589.00")                # p.6, printed to the dollar


def _level_payment(amount: Decimal, rate: Decimal) -> Decimal:
    i = rate / 100 / 12
    return amount * i / (1 - (1 + i) ** (-AMORT_YEARS * 12))


async def _seed(session: AsyncSession, name: str, units: int, loans: list,
                auto: bool = False) -> dict:
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name=f"{name} rebuild")
    dm, inputs, income, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (await session.execute(
        select(Project).where(Project.scenario_id == dm.id))).scalar_one()
    dm.project_type = ProjectType.acquisition
    inputs.debt_types = ["permanent_debt"]
    inputs.operation_reserve_sizing = "fixed"
    inputs.operation_reserve_fixed_amount = D("0")
    inputs.unit_count_new = units
    inputs.property_tax_annual = D("0")          # payment in lieu of taxes (p.10)
    income.unit_count = units
    income.amount_per_unit_monthly = D("2600")   # ASSUMED (Section 8 contract rents)

    modules = []
    for pos, (label, amount, rate) in enumerate(loans, 1):
        modules.append(_loan(
            dm.id, label, pos, D(amount), D(rate), amort_term_years=AMORT_YEARS,
            hold_term_years=10, tax_status="taxable",
            annual_fees=[{"label": "Servicing fee", "rate_pct": SERVICING_PCT,
                          "basis": "original", "counts_in_coverage": True}],
            carry={"schedule": [
                {"label": "Interest only", "carry_type": "io_only",
                 "duration": {"type": "months", "months": IO_MONTHS}, "rate_pct": float(rate)},
                {"label": "Amortizing", "carry_type": "pi", "duration": {"type": "remainder"},
                 "rate_pct": float(rate), "amort_term_years": AMORT_YEARS},
            ]},
        ))
    equity = CapitalModule(
        scenario_id=dm.id, label="Owner", vehicle_type=VehicleType.equity.value,
        stack_position=90, source={"auto_size": True, "is_residual": True},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    session.add_all([*modules, equity])
    session.add(UseLine(
        project_id=project.id, label="Acquisition and rehabilitation (ASSUMED: the loans)",
        amount=sum((D(a) for _, a, _ in loans), D("0")), phase="acquisition",
        cost_category="acquisition"))
    await session.flush()
    for m in modules:
        session.add(CapitalModuleProject(capital_module_id=m.id, project_id=project.id,
                                         amount=D(str(m.source["amount"])), auto_size=auto))
    session.add(CapitalModuleProject(capital_module_id=equity.id, project_id=project.id,
                                     amount=D("0"), auto_size=True))
    await session.flush()
    dm_id, project_id, loan_ids = dm.id, project.id, [m.id for m in modules]
    await compute_cash_flows(dm_id, session)
    await session.commit()
    session.expire_all()
    items = (await session.execute(
        select(CashFlowLineItem).where(CashFlowLineItem.scenario_id == dm_id))).scalars().all()
    by_label: dict[str, dict[int, Decimal]] = {}
    for it in items:
        by_label.setdefault(it.label, {})[it.period] = D(str(it.net_amount))
    if auto:
        loans_now = (await session.execute(select(CapitalModuleProject.amount).where(
            CapitalModuleProject.project_id == project_id,
            CapitalModuleProject.capital_module_id.in_(loan_ids)))).scalars().all()
        uses_now = (await session.execute(select(UseLine).where(
            UseLine.project_id == project_id))).scalars().all()
        return {"loans": [D(str(a)) for a in loans_now],
                "uses": {u.label: D(str(u.amount)) for u in uses_now}}
    return by_label


@pytest.mark.asyncio
@pytest.mark.integration
async def test_nyc_pact_metro_north_and_ocean_hill_rebuilt_in_the_app(session: AsyncSession) -> None:
    first_interest = D("0")
    first_payment = D("0")
    for name, units, loans in PROPERTIES:
        series = await _seed(session, name, units, loans)
        ds = series[DEBT_SERVICE_LINE_LABEL]
        interest = sum((D(a) * D(r) / 100 / 12 for _, a, r in loans), D("0"))
        payment = sum((_level_payment(D(a), D(r)) for _, a, r in loans), D("0"))
        # Nothing in the closing month: the first payment is a month after
        # closing (FOLLOWUPS 324 ruling 1), so payments 1-60 are the five
        # years of interest only at the printed rates...
        assert ds.get(0, D("0")) == 0
        for p in (1, 2, IO_MONTHS):
            assert abs(abs(ds[p]) - interest) < CENT, (name, p, ds[p], interest)
        # ...then the level payment that repays the loans over forty years,
        # through the sale month (month 120, FOLLOWUPS 324 ruling 2).
        for p in (IO_MONTHS + 1, IO_MONTHS + 2, 120):
            assert abs(abs(ds[p]) - payment) < CENT, (name, p, ds[p], payment)
        first_interest += interest
        first_payment += payment
        for label, amount, rate in loans:
            # The 0.20% servicing fee is on the original loan: the same every
            # month, while the loan is repaid.
            fee = series[f"{label} — Servicing fee"]
            want = D(amount) * D(SERVICING_PCT) / 100 / 12
            assert 0 not in fee
            for p in (1, IO_MONTHS + 1, 120):
                assert abs(abs(fee[p]) - want) < CENT, (name, label, p)
            # What is still owed at the sale after the ten years: the balance
            # once every level payment up to that month is made.
            payoff = series[f"Loan Payoff Balance — {label}"]
            sale = max(payoff, key=lambda p: payoff[p])
            i = D(rate) / 100 / 12
            n, k = AMORT_YEARS * 12, sale - IO_MONTHS
            owed = D(amount) * ((1 + i) ** n - (1 + i) ** k) / ((1 + i) ** n - 1)
            assert abs(payoff[sale] - owed) < 1, (name, label, sale, payoff[sale], owed)

    # The Revenue Account deposit is exactly one month of each: the document
    # prints it to the dollar ($2,943,589.40 cut to $2,943,589.00).
    total = first_interest + first_payment
    assert total.quantize(D("1"), rounding=ROUND_HALF_UP) == DEPOSIT
    assert abs(total - DEPOSIT) < D("0.50")


@pytest.mark.asyncio
@pytest.mark.integration
async def test_two_size_it_for_me_loans_share_the_gap(session: AsyncSession) -> None:
    """FOLLOWUPS 315: with both loans set to size themselves, the second fills
    only what the first left. Before, each filled the whole gap: $89.07M of
    costs got $178.14M of loans."""
    name, units, loans = PROPERTIES[0]
    got = await _seed(session, name, units, loans, auto=True)
    cost = sum((D(a) for _, a, _ in loans), D("0"))
    total_loans = sum(got["loans"], D("0"))
    total_uses = sum(got["uses"].values(), D("0"))
    assert len(got["loans"]) == 2
    assert total_loans < cost * D("1.1"), (total_loans, cost)
    assert abs(total_loans - total_uses) < D("10"), (total_loans, total_uses)

