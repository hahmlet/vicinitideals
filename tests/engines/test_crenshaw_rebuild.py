"""Validation rebuild of a real Freddie Mac-enhanced 501(c)(3) bond deal
(FOLLOWUPS 285): 4252 Crenshaw Apartments, Los Angeles, 111 units, CMFA,
delivered 12/5/2025 (official statement CUSIP 130483KH2).

The closing entered as an ordinary deal, using only generic settings, then
computed by the real engine and read back against the official statement
(the answer key):

- Sources and uses, page 21, to the cent: $37,023,558.75 net of the B-1
  discount; $37,125,000 of par. Four of the five pieces are entered; the
  fifth (Subordinate Series C) is left for the app to size, and comes out
  at the document's $6,475,000.
- Senior Credit Enhanced Bonds $21,700,000 at 3.75%, interest each June 1
  and December 1, interest only until the sinking fund starts 6/1/2033
  ($120,000, $130,000, $130,000, $130,000, $135,000), final $21,055,000 on
  12/1/2035 (page 13).
- Mezzanine B-1 $5,715,000 priced at 98.225 (discount $101,441.25),
  Mezzanine B-2 $2,135,000, Subordinate C $6,475,000 (unsecured, to the
  sponsor's affiliate), and a $1,100,000 taxable Conventional Loan.
- "Available Cash Flow" = 75% of what is left after the senior obligations;
  from it, in order: B-1 interest, the Project Administrator's $55,000 a
  year growing 3%, then B-2 and C (page 23).
- The taxable loan is 4.8% of Freddie's financing (Guide limit 25%); the
  senior bonds are 60% of all the bonds (the precedents run 59% to 67%).

The mezzanine bonds' own Limited Offering Memorandum (B-1 130483KJ8 and B-2
130483KK5, one memorandum; FOLLOWUPS 314, Steph's EMMA download 12-26; Series
C has no papers, so its terms are this memorandum's) prints what the official
statement did not, and is the second answer key. Pages are cited "LOM pdf N"
(the printed page is N - 8):

- B-1 7.50% (price 98.225, yield 7.75%) and B-2 9.00% (price 100), both to
  12/1/2065, mandatory tender 6/1/2036, interest each Jun 1 and Dec 1 (pdf 2).
  Unpaid interest on either builds up (pdf 33-34).
- Series C 8.00% on its original principal, deferred interest also at 8% and
  payable only at the sale, maturity or tender (pdf 28-29, 113); unsecured,
  to an affiliate of the Project Administrator; none of it issued in kind.
- "Available Cash Flow" 75% (pdf 42); paid in order: B-1 interest, the
  Project Administrator's $55,000 growing 3% (pdf 15, 119), B-2 interest, the
  reserves, B-2's paydown schedule, Series C (pdf 33-34). Coverage Test 1.05
  on the Series B bonds together, from 12/31/2026 (pdf 41).
- The property manager's 3.5% of gross collections (pdf 16).
- Its Appendix B projection (pdf 99), entered as the property's running
  figures (``enter_projection``) and read back. The appendix prints no
  assumptions page: Freddie's credit enhancement and servicing (0.94%, the
  senior interest row's 4.69% less the 3.75% coupon) and the Conventional
  Loan (5.44%, interest only for 7 years, then 35-year amortization) are read
  from its dollar rows.

The memorandum's own rules, entered since FOLLOWUPS 401: the reserves'
investment earnings ($28,806 a year at 3.77%) are in Available Cash Flow, as
the projection counts them, so B-1's printed coverage matches; B-2's printed
paydown schedule (pdf 39) from cash flow ahead of Series C, B-2 redeemed
first from the Surplus Fund; overdue B-1 and B-2 interest at the Default
Rate, the coupon plus 2% (pdf 114, 144). Since FOLLOWUPS 405b the senior
loan's coverage counts the reserves' earnings too, as the projection's
"Senior DSCR" row does (1.77x in year 2; 1.74x without them).

The indenture and the projection pay the fees differently, and each is
entered in its own test. The indenture puts the Project Administrator fee
behind B-1 and ahead of B-2 (Revenue Fund (4)); entered that way B-2 is
short of its interest in years 1-3 and its paydown lags (2,135,000 still
owed in year 6, printed 1,655,000; 1,903,630 in year 9, printed 1,010,000),
and Series C is paid nothing before the sale. The projection pays its fees,
the Non Profit Member's $20,000 and the Asset Manager's rest of $75,000
growing 3%, from the borrower's 25% (FOLLOWUPS 405b: a fee paid from the
owner's part): the second test enters them so and follows the printed B-2
rows, and the borrower's remaining cash is the printed row to the dollar.
The projection releases no reserves at the end, and none is entered.

Known differences: the document's first coupon covers a short period (Dec 5
to June 1); the app pays a full six months. The closing month earns no rent
and pays no loan (FOLLOWUPS 324 ruling 1): the bonds' first month is the
month after closing, so bond year 1 is months 1-12, the sinking fund starts
in month 90 (June 2033, as the document has it) and the sale at the end of
month 120 (ruling 2) falls on the final maturity, December 2035. The
$21,055,000 due at maturity is the payoff at sale in the app.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import DEBT_SERVICE_LINE_LABEL
from app.engines.cashflow import OID_LABEL_SUFFIX, compute_cash_flows
from app.engines.waterfall import compute_waterfall
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType, WaterfallResult
from app.models.cashflow import CashFlow, CashFlowLineItem, PeriodType
from app.models.deal import (
    IncomeStream,
    IncomeStreamType,
    OperatingExpenseLine,
    ProjectType,
    UseLine,
)
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal
CENT = D("0.01")

# Official statement page 21, "Uses of Funds", transaction total column.
USES = {
    "Acquisition (Senior + Mezz/Sub Project Accounts)": "34300000.00",  # 21,072,520.60 + 13,227,479.40
    "Working Capital Expense Account": "206.05",
    "Tax Escrow Account": "49517.40",
    "B-1 Debt Service Reserve Account": "428625.00",
    "B-2 Debt Service Reserve Account": "192150.00",
    "B-2 Capitalized Interest Account": "25409.49",
    "Operating Reserve Fund": "143312.22",
    "Project Administrator Fee": "100000.00",
    "Financing Costs": "1784338.59",
}
OS_TOTAL = D("37023558.75")
PAR_TOTAL = D("37125000.00")
B1_DISCOUNT = D("101441.25")
SENIOR = D("21700000")
# Page 13: mandatory sinking fund redemption before the final maturity.
SINKING = [120000, 130000, 130000, 130000, 135000]
FINAL_MATURITY = D("21055000")
B1, B2, SERIES_C, CONVENTIONAL = D("5715000"), D("2135000"), D("6475000"), D("1100000")
B1_RATE, B2_RATE = D("7.5"), D("9")          # LOM pdf 2
SERIES_C_RATE = D("8")                         # LOM pdf 28
POOL = {"share_pct": 75, "share_of": "pool"}  # "Available Cash Flow"
ADMIN_FEE, ADMIN_GROWTH = D("55000"), D("1.03")
# LOM pdf 39 (definition pdf 110): B-2's Minimum Amortization, the balance
# after each Jun 1 and Dec 1 from 6/1/2026 (loan months 6, 12, ... 120);
# nothing until 6/1/2028.
B2_TARGETS = [2135000] * 4 + [2115000, 2095000, 2050000, 2005000, 1935000, 1860000, 1760000,
                              1655000, 1520000, 1380000, 1305000, 1230000, 1125000, 1010000,
                              870000, 725000]
# LOM pdf 41, 99: the two DSR accounts and the Operating Reserve Fund in a
# money market fund at 3.77% ($28,806 a year).
HELD_RESERVES = ("B-1 Debt Service Reserve Account", "B-2 Debt Service Reserve Account",
                 "Operating Reserve Fund")
OID_LABEL = f"Mezzanine Series B-1{OID_LABEL_SUFFIX}"
# The projection's Conventional Loan (LOM pdf 99): 5.44%, interest only for
# 84 months, then 35-year amortization (year 8 principal $10,795 as printed).
CONV_RATE, CONV_IO, CONV_YEARS = D("5.44"), 84, 35
CE_FEE_PCT = D("0.94")                         # 4.69% all-in less the 3.75% coupon



def _loan(dm_id, label, pos, par, rate, *, carry, **source):
    return CapitalModule(
        scenario_id=dm_id, label=label, vehicle_type=VehicleType.debt.value,
        stack_position=pos,
        source={"amount": str(par), "interest_rate_pct": float(rate), "hold_term_years": 10,
                "auto_size": False, "finance_cost_pct": 0, **source},
        carry=carry,
        exit_terms={"exit_type": "full_payoff", "trigger": "sale", "vehicle": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )


# ── Shared with the other rebuilds (FOLLOWUPS 314): a junior memorandum's ──
# projection entered as the property's running figures, and read back.

@dataclass
class Projection:
    """A junior memorandum's base-case projection (its Appendix B), as printed.

    The inputs are the printed dollars of one year, ``fit``: the first year
    from which every row grows at a steady rate (year 1 is a short period and
    the first years carry lease-up and rent catch-up). The engine grows
    prices every month from month 1 (FOLLOWUPS 324 ruling 4), so each yearly
    dollar figure is entered as the month-1 rate that grows to it over that
    year (``grown_base``); the engine's year ``fit`` then equals the print.
    Rows checked (years 1-10, as printed) are read back for ``years``."""

    page: str
    fit: int
    years: range
    # Inputs, the fit year's printed dollars.
    gpr: int                     # Gross Potential Rent
    vacancy: int                 # General Vacancy
    bad_debt: int                # Net Bad Debts
    other: list[tuple[str, int, str]]   # income beside the rent roll: (row, $, growth %)
    opex: int                    # Total Operating Expenses less the management fee
                                 # and the rows in ``lines``
    lines: list[tuple[str, int, str]]   # expense rows entered on their own: (row, $, growth %)
    reserves: int                # Recurring Replacement Reserves
    # Printed rows read back.
    revenue: list[int]           # total revenue (EGI)
    noi: list[int]               # Net Operating Income
    issuer: list[int]            # the issuer fee inside it (the engine's is a loan fee)
    investment: list[int]        # Investment Earnings on the reserve funds
    excess: list[int]            # Excess Cash Flow = NOI + earnings - senior debt service
    acf: list[int]               # the share of it that is "Available Cash Flow"
    junior_interest: list[int]   # the interest the printed coverage ratio divides by
    dscr: list[str]              # that coverage ratio, as printed


def grown_base(amount: int, year: int, growth: str = "3") -> Decimal:
    """The yearly rate in month 1 that the engine grows (``growth`` % a year,
    a little each month from month 2) to ``amount`` over projection year
    ``year`` (months 12 * (year - 1) + 1 to 12 * year)."""
    g = 1 + D(growth) / 100
    months = sum((g ** (D(j) / 12) for j in range(12)), D("0"))
    return D(amount) * 12 / (g ** (year - 1) * months)


def enter_projection(session: AsyncSession, project_id, inputs, income, admin_line,
                     units: int, p: Projection) -> None:
    """Replace the seed's running figures with the projection's fit year."""
    y = p.fit
    inputs.unit_count_new = units
    inputs.property_tax_annual = D("0")       # the taxes the print shows are in ``opex``
    inputs.insurance_annual = D("0")          # (and insurance)
    inputs.expense_growth_rate_pct_annual = D("3")
    inputs.opex_per_unit_annual = grown_base(p.opex, y) / units
    inputs.capex_reserve_per_unit_annual = grown_base(p.reserves, y) / units
    income.unit_count = units
    income.amount_per_unit_monthly = grown_base(p.gpr, y) / units / 12
    income.stabilized_occupancy_pct = 100 * (1 - D(p.vacancy) / D(p.gpr))
    income.bad_debt_pct = 100 * D(p.bad_debt) / D(p.gpr)
    income.escalation_rate_pct_annual = D("3")
    for label, amount, growth in p.other:
        session.add(IncomeStream(
            project_id=project_id, stream_type=IncomeStreamType.other, label=label,
            unit_count=units, amount_per_unit_monthly=grown_base(amount, y, growth) / units / 12,
            stabilized_occupancy_pct=D("100"), escalation_rate_pct_annual=D(growth),
            active_in_phases=list(income.active_in_phases)))
    (first, amount, growth), *rest = p.lines
    admin_line.label = first
    admin_line.annual_amount = grown_base(amount, y, growth)
    admin_line.escalation_rate_pct_annual = D(growth)
    for label, amount, growth in rest:
        session.add(OperatingExpenseLine(
            project_id=project_id, label=label, annual_amount=grown_base(amount, y, growth),
            escalation_rate_pct_annual=D(growth), active_in_phases=list(admin_line.active_in_phases)))


def by_year(rows: list, attr: str, year: int) -> Decimal:
    return sum((D(str(getattr(r, attr))) for r in rows if 12 * (year - 1) < r.period <= 12 * year),
               D("0"))


def check_projection(p: Projection, rows: list, share: Decimal, earnings_entered: bool = False) -> None:
    """The engine's years ``p.years`` read back against the printed rows.
    ``earnings_entered``: the reserves' investment earnings are in the
    engine's cash (FOLLOWUPS 401, ``leftover_cash.reserves``); otherwise
    they are added back here.

    Tolerances: every printed figure is rounded to the dollar and each row
    grows from a rounded figure, so revenue is held to $10 and NOI before
    the issuer fee (several rows) to $25. The cash left after the senior
    obligations differs a little more once the sinking fund starts: the
    print pays the senior principal and charges the issuer fee on the bonds
    outstanding twice a year, the engine pays monthly and charges the fee on
    the original amounts, so $500."""
    for y in p.years:
        k = y - 1
        assert abs(by_year(rows, "effective_gross_income", y) - p.revenue[k]) <= 10, (p.page, y)
        assert abs(by_year(rows, "noi", y) - p.issuer[k] - p.noi[k]) <= 25, (p.page, y)
        # The reserves' investment earnings are in the print's cash; in the
        # engine's when entered, else added back here.
        left = by_year(rows, "net_cash_flow", y) + (0 if earnings_entered else p.investment[k])
        assert abs(left - p.excess[k]) <= 500, (p.page, y)
        assert abs(share * left - p.acf[k]) <= 500, (p.page, y)
    for k in range(10):
        # The printed coverage ratio is the printed share over the printed interest.
        ratio = (D(p.acf[k]) / p.junior_interest[k]).quantize(D("0.01"), rounding=ROUND_HALF_UP)
        assert ratio == D(p.dscr[k]), (p.page, k + 1)


def junior_months(modules: list, ncf: list[Decimal], equity_first: Decimal, last: int) -> list[list]:
    """Replay the levered series (which pays the juniors as the waterfall
    does, ``tests/engines/test_junior_rules_401.py``) month by month to
    period ``last``: for each period, one ``(interest charged, principal
    owed after)`` per leftover-cash loan, in stack order."""
    from app.engines.equity_flows import equity_series, funders_in_stack_order

    funders = funders_in_stack_order(modules, {})
    juniors = [f for f in funders if f.leftover is not None]
    out = []
    for period in range(last + 1):
        before = [(f.interest_owed, f.principal_owed, f.paid_from_cash) for f in juniors]
        equity_series([ncf[period]], funders, None,
                      equity_first=equity_first if period == 0 else D("0"),
                      closing_index=0 if period == 0 else None)
        month = []
        for f, (owed, principal, paid) in zip(juniors, before, strict=True):
            principal_paid = principal - f.principal_owed if period else D("0")
            interest_paid = (f.paid_from_cash - paid) - principal_paid
            month.append((interest_paid + f.interest_owed - owed, f.principal_owed))
        out.append(month)
    return out


def loan_payment(par: Decimal, rate: Decimal, io_months: int, years: int, month: int) -> Decimal:
    """A plain loan's month ``month`` payment: interest only for ``io_months``,
    then level payments over ``years``."""
    i = rate / 100 / 12
    if month <= io_months:
        return par * i
    return par * i / (1 - (1 + i) ** (-years * 12))


def loan_carry(rate: Decimal, io_months: int, years: int) -> dict:
    """Interest only for ``io_months`` (all ten years if 120 or more), then
    level payments over ``years``."""
    io = {"label": "Interest only", "carry_type": "io_only", "rate_pct": float(rate)}
    pi = {"label": "PI", "carry_type": "pi", "duration": {"type": "remainder"},
          "rate_pct": float(rate), "amort_term_years": years}
    if io_months >= 120:
        return {"schedule": [{**io, "duration": {"type": "remainder"}}]}
    if io_months <= 0:
        return {"schedule": [pi]}
    return {"schedule": [{**io, "duration": {"type": "months", "months": io_months}}, pi]}


CRENSHAW_PROJECTION = Projection(
    page="Crenshaw LOM pdf 99", fit=2, years=range(2, 10),
    gpr=2751451, vacancy=275145, bad_debt=27515,
    other=[("Other Income", 72235, "3")],
    opex=590446 - 88236,                       # property tax and insurance included
    lines=[("Administrative Fees", 10300, "3")],
    reserves=23552,
    revenue=[2420403, 2521027, 2596657, 2674557, 2754794, 2837438, 2922561, 3010238,
             3100545, 3193561],
    noi=[1821023, 1878716, 1935618, 1994227, 2054594, 2116772, 2180815, 2246780,
         2314724, 2384706],
    issuer=[0] + [18013] * 9,
    investment=[29198] + [28806] * 9,
    excess=[784624, 829952, 886854, 945463, 1005830, 1068008, 1132052, 940302,
            1010206, 1077499],
    acf=[588468, 622464, 665140, 709097, 754372, 801006, 849039, 705227, 757654, 808124],
    junior_interest=[423863] + [428625] * 9,           # B-1
    dscr=["1.39", "1.45", "1.55", "1.65", "1.76", "1.87", "1.98", "1.65", "1.77", "1.89"],
)
# The projection's senior coverage: (NOI + investment earnings) over the
# senior bonds' interest with Freddie's fees, their sinking fund and the
# Conventional Loan (pdf 99).
SENIOR_DSCR_PRINTED = ["1.74", "1.77", "1.82", "1.88", "1.93", "1.99", "2.05", "1.70", "1.76",
                       "1.81"]
# The borrower's cash after the fees it pays from its 25% (pdf 99).
BORROWER_LEFT_PRINTED = [121156, 130238, 142146, 154411, 167044, 180056, 193459, 142835, 157544,
                         171517]
# The projection's coverage of B-1 and B-2 together (the Coverage Test's):
# B-2 interest falls from year 3 with its paydown schedule.
B2_PRINTED_INTEREST = [190015, 192150, 191250, 186525, 177300, 162900, 142875, 120825,
                       105975, 84600]
B_DSCR_PRINTED = ["0.96", "1.00", "1.07", "1.15", "1.24", "1.35", "1.49", "1.28", "1.42", "1.57"]


async def _seed(session: AsyncSession, admin_fee_in_share: bool = True) -> dict:
    """The closing as the indenture has it (``admin_fee_in_share``: the
    Project Administrator fee behind B-1, ahead of B-2), or as the
    projection has it (False: the fees from the borrower's 25%, FOLLOWUPS
    405b, and B-2's first interest from its Capitalized Interest Account)."""
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="4252 Crenshaw rebuild")
    dm, inputs, income, admin_line = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == dm.id))
    ).scalar_one()
    dm.project_type = ProjectType.acquisition   # bought and held; no works
    inputs.debt_types = ["permanent_debt"]
    # The deal's reserves are the accounts in USES, entered as the dollar
    # amounts the document shows; the app adds none of its own.
    inputs.operation_reserve_sizing = "fixed"
    inputs.operation_reserve_fixed_amount = D("0")
    # The memorandum's projection; the manager at 3.5% of collections.
    inputs.mgmt_fee_pct = D("3.5")
    enter_projection(session, project.id, inputs, income, admin_line, 111, CRENSHAW_PROJECTION)

    senior = _loan(
        dm.id, "Senior Credit Enhanced Bonds", 1, SENIOR, D("3.75"), amort_term_years=4,
        # Freddie's limits on the whole stack (Guide 28.1(e), 28.2(e)).
        tax_status="tax_exempt", financing_group="Freddie Mac",
        # Its coverage laid out by bond year (the projection's "Senior DSCR").
        dscr_test="every_year",
        stack_tests={"taxable_share_max_pct": 25, "combined_dscr_min": 1.10,
                     "combined_ltv_max_pct": 100},
        # Freddie's credit enhancement + servicing as the projection has it.
        # The issuer fee is the document's (p.179, p.210; LOM pdf 227): the
        # greater of 5 bp of the par of all the bonds, or $5,000 a year.
        annual_fees=[
            {"label": "Credit enhancement and servicing", "rate_pct": float(CE_FEE_PCT),
             "basis": "outstanding", "counts_in_coverage": True},
            {"label": "Issuer fee", "rate_pct": 0.05, "basis": "all_bonds",
             "min_annual": 5000, "counts_in_coverage": True},
        ],
        carry={
            "schedule": [
                {"label": "Interest only", "carry_type": "io_only",
                 "duration": {"type": "months", "months": 84}, "rate_pct": 3.75},
                # The five sinking fund payments; what is left is still owed
                # when the ten years end (the document's final maturity).
                {"label": "Sinking fund", "carry_type": "pi", "duration": {"type": "remainder"},
                 "rate_pct": 3.75, "amort_term_years": 4},
            ],
            "payments": {
                "interest_every_months": 6, "principal_every_months": 6,
                "amortization": "custom",
                "principal_schedule_pct": [float(D(x) / SENIOR * 100) for x in SINKING],
                "principal_round_to": "5000",
            },
        },
    )
    conventional = _loan(
        dm.id, "Conventional Loan (taxable)", 2, CONVENTIONAL, CONV_RATE,
        amort_term_years=CONV_YEARS, tax_status="taxable", financing_group="Freddie Mac",
        carry=loan_carry(CONV_RATE, CONV_IO, CONV_YEARS),
    )
    # Unpaid interest on every junior builds up and itself bears interest,
    # overdue interest on B-1 and B-2 at the Default Rate, the coupon plus 2%
    # (pdf 114, 144); an unpaid fee installment is carried forward (LOM pdf
    # 33-34). The reserves' earnings are in Available Cash Flow (pdf 42);
    # the projection releases none of them (pdf 99). B-2 is paid down on its
    # Minimum Amortization ahead of Series C and redeemed first from the
    # Surplus Fund (pdf 34, 39).
    b1 = _loan(
        dm.id, "Mezzanine Series B-1", 3, B1, B1_RATE, carry={"carry_type": "pi"},
        issue_price_pct=98.225,
        leftover_cash={**POOL, "pays": "interest", "compounds": True, "overdue_spread_pct": 2,
                       # The projection's Senior DSCR counts the earnings too
                       # (pdf 99; FOLLOWUPS 405b).
                       "reserves": {"amount": str(sum(D(USES[k]) for k in HELD_RESERVES)),
                                    "earnings_rate_pct": 3.77, "counts_in_senior_coverage": True},
                       "fee_after": ({
                           "label": "Project Administrator fee", "annual_amount": 55000,
                           "growth_pct": 3, "cumulative": True} if admin_fee_in_share else {
                           # The projection's fees from the borrower's 25% (pdf 99):
                           # the Non Profit Member's $20,000 and the Asset Manager's
                           # rest of $75,000 growing 3%, after every junior bond.
                           "label": "Non Profit Member and Asset Manager fees",
                           "annual_amount": 75000, "growth_pct": 3, "cumulative": True,
                           "from_owner_share": True})},
    )
    b2 = _loan(dm.id, "Mezzanine Series B-2", 4, B2, B2_RATE, carry={"carry_type": "pi"},
               leftover_cash={**POOL, "pays": "interest", "compounds": True,
                              "overdue_spread_pct": 2, "redeemed_from_surplus": True,
                              "target_balances": {"every_months": 6, "first_month": 6,
                                                  "balances": B2_TARGETS}})
    if not admin_fee_in_share:
        # The projection's reading: the B-2 Capitalized Interest Account pays
        # B-2's first interest (pdf 35; B-1 row "release (25,409)"), the
        # existing fund that pays a loan's interest (FINANCIAL_MODEL 2.28).
        b2.source["reserve_fund"] = {"amount": float(USES["B-2 Capitalized Interest Account"]),
                                     "pays_interest": True}
    # The last piece is left for the app to size: whatever the costs still
    # need once the four entered pieces are in.
    c = _loan(dm.id, "Subordinate Series C", 5, 0, SERIES_C_RATE, carry={"carry_type": "pi"},
              leftover_cash={**POOL, "compounds": True})
    c.source.pop("amount")
    c.source.update({"auto_size": True, "binding_constraint": "gap_fill"})
    equity = CapitalModule(
        scenario_id=dm.id, label="Owner", vehicle_type=VehicleType.equity.value,
        stack_position=90, source={"auto_size": True, "is_residual": True},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    loans = [senior, conventional, b1, b2, c]
    session.add_all([*loans, equity])
    for label, amount in USES.items():
        if label == "B-2 Capitalized Interest Account" and not admin_fee_in_share:
            continue   # the engine writes it as B-2's own fund line
        session.add(UseLine(
            project_id=project.id, label=label, amount=D(amount), phase="acquisition",
            cost_category="acquisition" if label.startswith("Acquisition") else "soft",
        ))
    await session.flush()
    for m in loans:
        session.add(CapitalModuleProject(
            capital_module_id=m.id, project_id=project.id,
            amount=D(str(m.source.get("amount") or 0)), auto_size=m is c))
    session.add(CapitalModuleProject(capital_module_id=equity.id, project_id=project.id,
                                     amount=D("0"), auto_size=True))
    await session.flush()
    ids = {"dm": dm.id, "project": project.id, "equity": equity.id,
           **{k: m.id for k, m in zip(("senior", "conv", "b1", "b2", "c"), loans, strict=True)}}
    await compute_cash_flows(dm.id, session)
    await compute_waterfall(dm.id, session)
    await session.commit()
    session.expire_all()
    return ids


async def _paid(session: AsyncSession, dm_id, module_id) -> dict[int, Decimal]:
    rows = (await session.execute(
        select(WaterfallResult.period, WaterfallResult.cash_distributed)
        .where(WaterfallResult.scenario_id == dm_id,
               WaterfallResult.capital_module_id == module_id)
    )).all()
    out: dict[int, Decimal] = {}
    for period, amt in rows:
        out[period] = out.get(period, D("0")) + D(str(amt))
    return out


@pytest.mark.asyncio
@pytest.mark.integration
async def test_4252_crenshaw_rebuilt_in_the_app(session: AsyncSession) -> None:
    ids = await _seed(session)
    dm_id = ids["dm"]

    # ── Page 21: sources and uses, to the cent ──────────────────────────────
    uses = (await session.execute(
        select(UseLine).where(UseLine.project_id == ids["project"])
    )).scalars().all()
    by_label = {u.label: D(str(u.amount)) for u in uses}
    # The app added one Use of its own: the B-1 discount, par at 98.225.
    assert set(by_label) == {*USES, OID_LABEL}
    for label, amount in USES.items():
        assert by_label[label] == D(amount), label
    assert by_label[OID_LABEL] == B1_DISCOUNT
    total_uses = sum(by_label.values(), D("0"))
    assert total_uses - B1_DISCOUNT == OS_TOTAL     # the statement's total
    assert total_uses == PAR_TOTAL                  # par of everything issued

    # The piece left to the app comes out at the document's amount, and the
    # owner puts in nothing: the deal is financed entirely with debt.
    c = await session.get(CapitalModule, ids["c"])
    assert D(str(c.source["amount"])) == SERIES_C
    owner = await session.get(CapitalModule, ids["equity"])
    assert D(str(owner.source.get("amount") or 0)) == D("0")
    srcs = (await session.execute(
        select(CapitalModuleProject).where(CapitalModuleProject.project_id == ids["project"])
    )).scalars().all()
    assert sum((D(str(x.amount)) for x in srcs), D("0")) == PAR_TOTAL

    # ── Structure checks ────────────────────────────────────────────────────
    # Freddie Guide 28.1(e): the taxable piece is at most 25% of Freddie's
    # financing (the senior bonds plus the taxable loan), as the app reports it.
    senior_mod = await session.get(CapitalModule, ids["senior"])
    stack = senior_mod.source["stack_test_result"]
    assert stack["group_amount"] == "22800000" and stack["taxable_amount"] == "1100000"
    assert stack["taxable_share_pct"] == 4.82 and stack["taxable_ok"] is True
    # The table of loans: every piece at the document's amount, the three
    # juniors listed but not tested (they are paid only from leftover cash).
    assert [(r["label"], r["amount"], r["role"]) for r in stack["rows"]] == [
        ("Senior Credit Enhanced Bonds", "21700000", "tested"),
        ("Conventional Loan (taxable)", "1100000", "group"),
        ("Mezzanine Series B-1", "5715000", "leftover_cash"),
        ("Mezzanine Series B-2", "2135000", "leftover_cash"),
        ("Subordinate Series C", "6475000", "leftover_cash"),
    ]
    assert stack["all_debt_amount"] == "37125000"
    # The senior bonds are 60% of all the bonds (precedents: 59% to 67%).
    bonds = SENIOR + B1 + B2 + SERIES_C
    assert D("0.59") < SENIOR / bonds < D("0.67")
    # Each junior reserve is one year of interest at the printed coupon.
    assert B1 * B1_RATE / 100 == D(USES["B-1 Debt Service Reserve Account"])
    assert B2 * B2_RATE / 100 == D(USES["B-2 Debt Service Reserve Account"])

    # ── Page 13: the senior bonds' payments, by bond year ───────────────────
    rows = (await session.execute(
        select(CashFlow).where(CashFlow.scenario_id == dm_id).order_by(CashFlow.period)
    )).scalars().all()
    assert [r.period for r in rows if r.period_type == PeriodType.exit] == [120]
    items = (await session.execute(
        select(CashFlowLineItem).where(CashFlowLineItem.scenario_id == dm_id)
    )).scalars().all()

    def _series(label: str) -> dict[int, Decimal]:
        return {i.period: D(str(i.net_amount)) for i in items if i.label == label}

    # Scheduled payments on both loans, less the Conventional Loan's.
    def conv(p: int) -> Decimal:
        return loan_payment(CONVENTIONAL, CONV_RATE, CONV_IO, CONV_YEARS, p)
    both = _series(DEBT_SERVICE_LINE_LABEL)
    # The line is named for what it is (FOLLOWUPS 324, S8: "Debt Service (Stage 1A placeholder)").
    assert DEBT_SERVICE_LINE_LABEL == "Debt Service"
    assert not any("placeholder" in (i.label or "").lower() for i in items)
    senior_year = [
        sum((both[p] - conv(p) for p in range(12 * k + 1, 12 * k + 13)), D("0")).quantize(CENT)
        for k in range(10)
    ]
    assert [abs(y - D("813750")) < D("0.05") for y in senior_year[:7]] == [True] * 7
    # Year 8: interest on $21.7M then on $21.58M, plus $120,000 + $130,000.
    assert abs(senior_year[7] - D("1061500")) < D("0.05")
    # Year 9: $130,000 + $130,000.   Year 10: $135,000, then the final maturity.
    assert abs(senior_year[8] - D("1061937.50")) < D("0.05")
    assert abs(senior_year[9] - D("927093.75")) < D("0.05")
    # $645,000 retired by the sinking fund; the document's final $21,055,000
    # is what the sale pays off.
    assert SENIOR - sum(SINKING) == FINAL_MATURITY
    assert _series("Loan Payoff Balance — Senior Credit Enhanced Bonds")[120] == FINAL_MATURITY

    # The lender's yearly fees ride beside the payments (the projection's rate).
    fee = _series("Senior Credit Enhanced Bonds — Credit enhancement and servicing")
    assert 0 not in fee   # nothing is paid in the closing month
    assert abs(sum(fee[p] for p in range(1, 13)) - SENIOR * CE_FEE_PCT / 100) < D("0.05")
    # The issuer's fee is on all the bonds, not the senior alone, and not on
    # Freddie's taxable loan: 5 bp of $36,025,000 = $18,012.50 a year (p.179).
    issuer = _series("Senior Credit Enhanced Bonds — Issuer fee")
    assert bonds == D("36025000")
    for year in range(10):
        assert abs(sum(issuer[p] for p in range(12 * year + 1, 12 * year + 13)) - D("18012.50")) < D("0.05")

    # ── FOLLOWUPS 405b: the senior coverage counts the reserves' earnings ──
    # The senior loan's coverage by bond year runs on NOI plus the reserves'
    # earnings ($2,400.51 a month: 3.77% of $764,087.22), as the
    # projection's Senior DSCR does; the stack check's coverage too.
    monthly = (sum(D(USES[k]) for k in HELD_RESERVES) * D("0.0377") / 12).quantize(CENT)
    cov = {r["year"]: r for r in senior_mod.source["coverage_by_year"]}
    assert sorted(cov) == list(range(1, 11))
    for y in range(1, 11):
        assert abs(D(cov[y]["noi"]) - by_year(rows, "noi", y) - 12 * monthly) <= 1, y
    assert stack["reserve_earnings"] == str((12 * monthly).quantize(D("1")))
    # Read against the print: its NOI has the issuer fee inside (the
    # engine charges it as the senior's fee), its senior debt service is
    # the bonds' payments with Freddie's fees plus the Conventional Loan's.
    for y in range(2, 10):
        months = range(12 * (y - 1) + 1, 12 * y + 1)
        senior_ds = senior_year[y - 1] + sum((fee[p] for p in months), D("0"))
        total_ds = senior_ds + sum((conv(p) for p in months), D("0"))
        noi_print = D(cov[y]["noi"]) - sum((issuer[p] for p in months), D("0"))
        assert abs(noi_print / total_ds - D(SENIOR_DSCR_PRINTED[y - 1])) <= D("0.006"), y
        # Without the earnings it reads 0.026x to 0.022x under the print.
        assert (noi_print - 12 * monthly) / total_ds < D(SENIOR_DSCR_PRINTED[y - 1]) - D("0.015"), y

    # ── LOM pdf 99: the memorandum's projection, read back ──────────────────
    check_projection(CRENSHAW_PROJECTION, rows, D("0.75"), earnings_entered=True)
    b_year = B1 * B1_RATE / 100 + B2 * B2_RATE / 100           # $620,775
    for k in range(10):
        ratio = D(CRENSHAW_PROJECTION.acf[k]) / (
            CRENSHAW_PROJECTION.junior_interest[k] + B2_PRINTED_INTEREST[k])
        assert ratio.quantize(D("0.01"), rounding=ROUND_HALF_UP) == D(B_DSCR_PRINTED[k]), k + 1
    # Year 2, B-2 still whole on both sides: the printed interest is the
    # engine's. The Coverage Test is 1.05 on B-1 and B-2 together (LOM pdf
    # 41); the projection itself misses it in years 1 and 2 (0.96, 1.00),
    # and so does the rebuild, even with the reserves' earnings added back.
    assert abs(b_year - CRENSHAW_PROJECTION.junior_interest[1] - B2_PRINTED_INTEREST[1]) < 1
    acf2 = D("0.75") * by_year(rows, "net_cash_flow", 2)
    assert abs(acf2 / b_year - D(CRENSHAW_PROJECTION.acf[1]) / b_year) < D("0.001")
    assert acf2 / b_year < D("1.05")

    # ── Page 23: who is paid from "Available Cash Flow", and in what order ──
    paid = {k: await _paid(session, dm_id, ids[k]) for k in ("b1", "b2", "c", "equity")}
    b1_mod = await session.get(CapitalModule, ids["b1"])
    admin = b1_mod.source["leftover_cash_fee_paid"]
    assert admin["label"] == "Project Administrator fee"
    # $55,000 in year one growing 3%: every year paid in full. (With nothing
    # owed for the closing month there is no junior interest to catch up
    # first, so year one is whole too: FOLLOWUPS 324 ruling 1.)
    for year in range(1, 11):
        want = (ADMIN_FEE * ADMIN_GROWTH ** (year - 1)).quantize(D("1"))
        assert D(admin["by_year"][year - 1]) == want, year
    assert len(admin["by_year"]) == 10

    b1_month = (B1 * B1_RATE / 100 / 12).quantize(CENT)   # $35,718.75
    b2_month = (B2 * B2_RATE / 100 / 12).quantize(CENT)   # $16,012.50
    by_period = {r.period: r for r in rows}
    c_paid_before_sale = D("0")
    for p in range(13, 120):
        left = D(str(by_period[p].net_cash_flow))          # after the senior obligations
        year = (p - 1) // 12 + 1                           # months 1-12 are year 1
        fee_month = (ADMIN_FEE * ADMIN_GROWTH ** (year - 1) / 12).quantize(CENT)
        juniors = paid["b1"].get(p, 0) + paid["b2"].get(p, 0) + paid["c"].get(p, 0)
        # Never more than 75% of what is left; the owner keeps the other 25%.
        assert abs(juniors + fee_month - left * D("0.75")) < D("0.05"), p
        assert abs(paid["equity"].get(p, 0) - left * D("0.25")) < D("0.05"), p
        # B-1 is paid its interest, and only its interest, every month.
        assert paid["b1"].get(p, 0) == b1_month, p
        # C is paid nothing until B-2 is whole.
        if paid["c"].get(p, 0) > 0:
            assert paid["b2"].get(p, 0) >= b2_month, p
        c_paid_before_sale += paid["c"].get(p, 0)
    # At the printed figures the indenture's administrator fee sits ahead of
    # B-2 (the projection pays its fees from the borrower's 25% instead): B-2
    # is paid less than its interest in years 1 to 3, then catches up and
    # pays down behind its Minimum Amortization, so C is paid nothing before
    # the sale. (The projection pays C a little every year from year 2:
    # $1,546, $5,090, ...; the variant below takes the fee out and matches.)
    assert c_paid_before_sale == 0
    modules = (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == dm_id))).scalars().all()
    replay = junior_months(modules, [D(str(r.net_cash_flow)) for r in rows], D("0"), 119)
    b2_owed = [replay[12 * y][1][1] for y in range(1, 10)]
    assert b2_owed[:6] == [B2] * 6                       # printed: down to 1,655,000 by year 6
    assert B2_PRINTED_BALANCE[8] < b2_owed[8] < B2       # behind its schedule, catching up


# Appendix B's B-2 balance at each year end (pdf 99), and what it pays.
B2_PRINTED_BALANCE = [2135000, 2135000, 2095000, 2005000, 1860000, 1655000, 1380000, 1230000,
                      1010000]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_crenshaw_b2_follows_its_printed_schedule_with_the_fee_where_the_projection_has_it(
    session: AsyncSession,
) -> None:
    """The projection pays its fees from the borrower's 25%, not ahead of
    B-2 as the indenture does, and pays B-2's first interest from its
    Capitalized Interest Account. Entered that way (the fees with FOLLOWUPS
    405b's "paid from the owner's part"), B-2's Minimum Amortization
    (FOLLOWUPS 401 rule 2) follows the printed B-2 rows: its balance falls
    on the schedule, its interest with it, and the combined Series B
    coverage is the printed one. The fees, $75,000 growing 3%, are paid in
    full each year after every junior bond, and what the borrower has left
    is the printed row to the dollar (years 2 to 9).

    Known difference: the engine's first year is twelve full months of
    interest (the print's first coupon runs Dec 5 to Jun 1, and its year 1
    pays B-1 $423,863 rather than $428,625), so B-2 starts about $16,000
    short. It makes that up from year 3 and is paid down behind the
    schedule: within $35,000 of the printed balance every year ($25,976 in
    year 9), the interest within $4,000 (the higher balance, and what was
    overdue at the Default Rate). Series C, paid only once B-2 is
    current, gets nothing in years 2 to 9 (the print: $1,546 to $9,671)."""
    ids = await _seed(session, admin_fee_in_share=False)
    dm_id = ids["dm"]
    rows = (await session.execute(
        select(CashFlow).where(CashFlow.scenario_id == dm_id).order_by(CashFlow.period)
    )).scalars().all()
    modules = (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == dm_id))).scalars().all()
    replay = junior_months(modules, [D(str(r.net_cash_flow)) for r in rows], D("0"), 119)
    for year in range(2, 10):
        months = range(12 * (year - 1) + 1, 12 * year + 1)
        b2_interest = sum((replay[p][1][0] for p in months), D("0"))
        owed = replay[12 * year][1][1]
        assert B2_PRINTED_BALANCE[year - 1] <= owed <= B2_PRINTED_BALANCE[year - 1] + 35000, year
        assert abs(b2_interest - B2_PRINTED_INTEREST[year - 1]) <= 4000, year
        acf = D("0.75") * by_year(rows, "net_cash_flow", year)
        b1_interest = sum((replay[p][0][0] for p in months), D("0"))
        assert abs(acf / (b1_interest + b2_interest) - D(B_DSCR_PRINTED[year - 1])) <= D("0.015"), year
    # From year 3 B-2 is paid more than its interest: the schedule's principal.
    paid_b2 = await _paid(session, dm_id, ids["b2"])
    for year in range(3, 10):
        months = range(12 * (year - 1) + 1, 12 * year + 1)
        assert sum((paid_b2.get(p, D("0")) for p in months), D("0")) > sum(
            (replay[p][1][0] for p in months), D("0")), year
    # Against the indenture's order (the test above, 1,903,630 owed after
    # year 9) the fees out of the share bring B-2 to within $26,000 of the
    # printed 1,010,000.
    assert replay[108][1][1] - B2_PRINTED_BALANCE[8] < 26000

    # The fees from the borrower's 25%, paid in full every year.
    b1_mod = await session.get(CapitalModule, ids["b1"])
    fees = b1_mod.source["leftover_cash_fee_paid"]
    assert fees["label"] == "Non Profit Member and Asset Manager fees"
    for year in range(1, 11):
        # (twelve monthly installments in cents: within a dollar)
        assert abs(D(fees["by_year"][year - 1]) - D("75000") * ADMIN_GROWTH ** (year - 1)) <= 1, year
    # The juniors take 75% at most; the fees and the borrower share the rest,
    # and the borrower keeps the printed amount.
    paid = {k: await _paid(session, dm_id, ids[k]) for k in ("b1", "b2", "c", "equity")}
    by_period = {r.period: r for r in rows}
    for year in range(2, 10):
        months = range(12 * (year - 1) + 1, 12 * year + 1)
        left = sum((D(str(by_period[p].net_cash_flow)) for p in months), D("0"))
        juniors = sum((paid[k].get(p, 0) for k in ("b1", "b2", "c") for p in months), D("0"))
        owner = sum((paid["equity"].get(p, 0) for p in months), D("0"))
        assert juniors <= left * D("0.75") + 1, year
        assert abs(owner + D(fees["by_year"][year - 1]) - left * D("0.25")) <= 1, year
        assert abs(owner - BORROWER_LEFT_PRINTED[year - 1]) <= 5, year
