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

What the official statement does NOT disclose, entered here as labelled
ASSUMPTIONS (nothing below tests them against the document): the rents and
running costs, Freddie's credit enhancement and servicing fee rates, the
junior coupons (7.5% and 9% are inferred: each junior reserve is exactly one
year of interest at that rate), the Series C coupon, whether unpaid junior
interest builds up, and the Conventional Loan's rate and term.

Known differences: the document's first coupon covers a short period (Dec 5
to June 1); the app pays a full six months. The closing month earns no rent
and pays no loan (FOLLOWUPS 324 ruling 1): the bonds' first month is the
month after closing, so bond year 1 is months 1-12, the sinking fund starts
in month 90 (June 2033, as the document has it) and the sale at the end of
month 120 (ruling 2) falls on the final maturity, December 2035. The
$21,055,000 due at maturity is the payoff at sale in the app.
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import DEBT_SERVICE_LINE_LABEL
from app.engines.cashflow import OID_LABEL_SUFFIX, compute_cash_flows
from app.engines.waterfall import compute_waterfall
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType, WaterfallResult
from app.models.cashflow import CashFlow, CashFlowLineItem, PeriodType
from app.models.deal import ProjectType, UseLine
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
B1_RATE, B2_RATE = D("7.5"), D("9")          # inferred from the reserves
POOL = {"share_pct": 75, "share_of": "pool"}  # "Available Cash Flow"
ADMIN_FEE, ADMIN_GROWTH = D("55000"), D("1.03")
OID_LABEL = f"Mezzanine Series B-1{OID_LABEL_SUFFIX}"
CONV_RATE, CONV_YEARS = D("6.5"), 30          # ASSUMED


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


async def _seed(session: AsyncSession) -> dict:
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="4252 Crenshaw rebuild")
    dm, inputs, income, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == dm.id))
    ).scalar_one()
    dm.project_type = ProjectType.acquisition   # bought and held; no works
    inputs.debt_types = ["permanent_debt"]
    # The deal's reserves are the accounts in USES, entered as the dollar
    # amounts the document shows; the app adds none of its own.
    inputs.operation_reserve_sizing = "fixed"
    inputs.operation_reserve_fixed_amount = D("0")
    # ASSUMED operations (not disclosed): 111 units at $2,000, 95% occupied;
    # no property tax (the nonprofit exemption); manager at 3.5% of collections.
    inputs.unit_count_new = 111
    inputs.property_tax_annual = D("0")
    inputs.mgmt_fee_pct = D("3.5")
    income.unit_count = 111
    income.amount_per_unit_monthly = D("2000")

    senior = _loan(
        dm.id, "Senior Credit Enhanced Bonds", 1, SENIOR, D("3.75"), amort_term_years=4,
        # Freddie's limits on the whole stack (Guide 28.1(e), 28.2(e)).
        tax_status="tax_exempt", financing_group="Freddie Mac",
        stack_tests={"taxable_share_max_pct": 25, "combined_dscr_min": 1.10,
                     "combined_ltv_max_pct": 100},
        # ASSUMED: Freddie's credit enhancement + servicing 0.67%. The issuer
        # fee is the document's (p.179, p.210): the greater of 5 bp of the
        # par of all the bonds, or $5,000 a year.
        annual_fees=[
            {"label": "Credit enhancement and servicing", "rate_pct": 0.67,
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
        carry={"schedule": [{"label": "PI", "carry_type": "pi", "duration": {"type": "remainder"},
                             "rate_pct": float(CONV_RATE), "amort_term_years": CONV_YEARS}]},
    )
    b1 = _loan(
        dm.id, "Mezzanine Series B-1", 3, B1, B1_RATE, carry={"carry_type": "pi"},
        issue_price_pct=98.225,
        leftover_cash={**POOL, "pays": "interest", "fee_after": {
            "label": "Project Administrator fee", "annual_amount": 55000, "growth_pct": 3}},
    )
    b2 = _loan(dm.id, "Mezzanine Series B-2", 4, B2, B2_RATE, carry={"carry_type": "pi"},
               leftover_cash={**POOL, "pays": "interest"})
    # The last piece is left for the app to size: whatever the costs still
    # need once the four entered pieces are in. ASSUMED coupon 8%.
    c = _loan(dm.id, "Subordinate Series C", 5, 0, D("8"), carry={"carry_type": "pi"},
              leftover_cash=dict(POOL))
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
    # Each junior reserve is one year of interest (what the coupons are inferred from).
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

    # Scheduled payments on both loans, less the Conventional Loan's level payment.
    i = CONV_RATE / 100 / 12
    conv_pmt = CONVENTIONAL * i / (1 - (1 + i) ** (-CONV_YEARS * 12))
    both = _series(DEBT_SERVICE_LINE_LABEL)
    # The line is named for what it is (FOLLOWUPS 324, S8: "Debt Service (Stage 1A placeholder)").
    assert DEBT_SERVICE_LINE_LABEL == "Debt Service"
    assert not any("placeholder" in (i.label or "").lower() for i in items)
    senior_year = [
        sum((both[p] - conv_pmt for p in range(12 * k + 1, 12 * k + 13)), D("0")).quantize(CENT)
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

    # The lender's yearly fees ride beside the payments (assumed rates).
    fee = _series("Senior Credit Enhanced Bonds — Credit enhancement and servicing")
    assert 0 not in fee   # nothing is paid in the closing month
    assert abs(sum(fee[p] for p in range(1, 13)) - SENIOR * D("0.0067")) < D("0.05")
    # The issuer's fee is on all the bonds, not the senior alone, and not on
    # Freddie's taxable loan: 5 bp of $36,025,000 = $18,012.50 a year (p.179).
    issuer = _series("Senior Credit Enhanced Bonds — Issuer fee")
    assert bonds == D("36025000")
    for year in range(10):
        assert abs(sum(issuer[p] for p in range(12 * year + 1, 12 * year + 13)) - D("18012.50")) < D("0.05")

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
    assert c_paid_before_sale > 0   # the assumed rents do reach the last piece

    # At the sale each mezzanine piece gets its par back with that month's interest.
    assert paid["b1"][120] == B1 + b1_month
    assert paid["b2"][120] == B2 + b2_month
    assert paid["c"][120] > SERIES_C     # par plus the interest that built up
