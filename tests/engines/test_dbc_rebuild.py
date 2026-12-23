"""Validation rebuild of the DBC Finance CDCO quote (FOLLOWUPS 250).

The whole quote entered as an ordinary deal, using only the generic settings
slices A-G added, then computed by the real engine and read back against the
quote's own pages (the answer key):

- Series 2027A tax-exempt $14,730,000 at 7.5%, priced at 94 (OID $883,800);
  Series 2027B taxable $430,000 at 9%; both 2% underwriter's discount; one
  linked issue, taxable first, principal in $5,000 pieces each January from
  2032, interest every six months; a six-month capitalized interest fund.
- Debt service reserve = largest year's payment (page 1: $1,275,625).
- Interest-only years $1,143,450, then level ~$1.27M (page 4).
- Seller's note $4.8M paid from leftover cash, Energy Trust grant $72,000,
  costs of issuance $350,000, equity $17,676 (page 1).
- 2% earnings on the reserve: $25,512.50 a year (page 4).

Known differences (not built, documented in followups/250): DBC's
capitalized-interest fund earns interest, so it is funded at $549,508.91 for
the $571,725 coupon it pays (the app funds the coupon); DBC rounds par up and
shows the crumb as "additional proceeds" (the app rounds down, the crumb goes
to equity); DBC's principal rounding differs in some late years (one $5,000
piece). The final year is the payoff at sale in the app.
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import compute_cash_flows
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.cashflow import CashFlow, PeriodType
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal

# DBC page 4: total debt service, bond years ending 01/15/2032 .. 01/15/2061.
PAGE4_DS = [1273450, 1271750, 1274150, 1275200, 1272375, 1273875, 1274250, 1273500,
            1271625, 1273625, 1274125, 1273125, 1275625, 1271250, 1275375, 1272250,
            1272250, 1270000, 1270500, 1273375, 1273250, 1270125, 1274000, 1274125,
            1270500, 1273125, 1271250, 1274875, 1273250, 1271375]


def _bond(dm_id, label, pos, par, rate, amort, order, extra=None):
    schedule = [
        {"label": "Capitalized interest", "carry_type": "interest_reserve",
         "duration": {"type": "months", "months": 6}, "rate_pct": rate},
        {"label": "Interest only", "carry_type": "io_only",
         "duration": {"type": "months", "months": 42}, "rate_pct": rate},
        {"label": "Serial principal", "carry_type": "pi", "duration": {"type": "remainder"},
         "rate_pct": rate, "amort_term_years": amort},
    ]
    return CapitalModule(
        scenario_id=dm_id, label=label, vehicle_type=VehicleType.debt.value,
        stack_position=pos,
        source={"amount": str(par), "interest_rate_pct": rate, "amort_term_years": amort,
                "hold_term_years": 35, "auto_size": False, "finance_cost_pct": 2.0,
                **(extra or {})},
        carry={"schedule": schedule, "payments": {
            "interest_every_months": 6, "principal_every_months": 12,
            "principal_round_to": "5000", "linked_issue": "PFA 2027", "payoff_order": order}},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale", "vehicle": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )


async def _seed(session: AsyncSession):
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="DBC CDCO rebuild")
    dm, inputs, income, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == dm.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    inputs.hold_months = 420
    inputs.operation_reserve_sizing = "max_annual_ds"
    inputs.operation_reserve_earnings_rate_pct = D("2.0")
    inputs.unit_count_new = 120
    income.unit_count = 120

    # The tax-exempt series is sized by the engine to fund what is left (gap
    # fill, par rounded down to $5,000 pieces); the taxable series is entered
    # at its quoted $430,000. The entered 2027A amount is only a placeholder.
    a = _bond(dm.id, "Series 2027A (tax-exempt)", 1, 10000000, 7.5, 31, 2,
              {"issue_price_pct": 94, "auto_size": True, "binding_constraint": "gap_fill",
               "par_round_to": 5000})
    b = _bond(dm.id, "Series 2027B (taxable)", 2, 430000, 9.0, 15, 1)
    seller = CapitalModule(
        scenario_id=dm.id, label="Seller's Note", vehicle_type=VehicleType.debt.value,
        stack_position=3,
        source={"amount": "4800000", "interest_rate_pct": 3.0, "auto_size": False,
                "finance_cost_pct": 0, "leftover_cash": {"share_pct": 50, "compounds": False}},
        carry={"carry_type": "pi", "amort_term_years": 30},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale", "vehicle": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    grant = CapitalModule(
        scenario_id=dm.id, label="Energy Trust", vehicle_type=VehicleType.grant.value,
        stack_position=4, source={"amount": "72000", "auto_size": False},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    contribution = CapitalModule(
        scenario_id=dm.id, label="Equity Contribution", vehicle_type=VehicleType.equity.value,
        stack_position=80, source={"amount": "17676", "auto_size": False},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    equity = CapitalModule(
        scenario_id=dm.id, label="Sponsor Equity", vehicle_type=VehicleType.equity.value,
        stack_position=90, source={"auto_size": True, "is_residual": True},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    session.add_all([a, b, seller, grant, contribution, equity])
    session.add_all([
        UseLine(project_id=project.id, label="Acquisition", amount=D("16665367"),
                phase="acquisition", cost_category="hard"),
        UseLine(project_id=project.id, label="Cost of Issuance", amount=D("350000"),
                phase="acquisition", cost_category="soft"),
    ])
    await session.flush()
    for m, amt in ((a, 10000000), (b, 430000), (seller, 4800000), (grant, 72000),
                   (contribution, 17676), (equity, 0)):
        session.add(CapitalModuleProject(capital_module_id=m.id, project_id=project.id,
                                         amount=D(amt), auto_size=m in (a, equity)))
    await session.flush()
    ids = dm.id, project.id, a.id, b.id, equity.id
    await compute_cash_flows(dm.id, session)
    await session.commit()
    session.expire_all()
    return ids


@pytest.mark.asyncio
@pytest.mark.integration
async def test_dbc_quote_rebuilt_in_the_app(session: AsyncSession) -> None:
    dm_id, project_id, a_id, b_id, eq_id = await _seed(session)

    # ── Page 1: sources and uses ────────────────────────────────────────────
    a = await session.get(CapitalModule, a_id)
    assert D(str(a.source["amount"])) == D("14730000")  # sized by the engine
    uses = (await session.execute(
        select(UseLine).where(UseLine.project_id == project_id)
    )).scalars().all()
    by_label = {u.label: D(str(u.amount)) for u in uses}
    assert abs(by_label["Operating Reserve"] - D("1275625")) < D("0.01")  # DSRF
    assert by_label["Interest Reserve"] == D("571725")  # first coupon, both series
    assert by_label[f"{a.label} — Original Issue Discount"] == D("883800")
    ud = sum((v for k, v in by_label.items() if k.endswith("— Total Finance Costs")), D("0"))
    assert ud == D("303200")  # underwriter's discount, 2% of $15,160,000
    srcs = (await session.execute(
        select(CapitalModuleProject).where(CapitalModuleProject.project_id == project_id)
    )).scalars().all()
    src_total = sum((D(str(x.amount)) for x in srcs), D("0"))
    assert abs(src_total - sum(by_label.values(), D("0"))) < D("1")
    # Rounding the par down to $5,000 leaves a few dollars to equity.
    eq = await session.get(CapitalModule, eq_id)
    assert D("0") <= D(str(eq.source["amount"])) < D("100")

    # ── Page 4: net debt service by bond year ───────────────────────────────
    rows = (await session.execute(
        select(CashFlow).where(CashFlow.scenario_id == dm_id).order_by(CashFlow.period)
    )).scalars().all()
    ds = [D(str(r.debt_service or 0)) for r in rows if r.period_type != PeriodType.exit]
    # Bond years run from the month after closing (FOLLOWUPS 324 ruling 1):
    # the closing month pays nothing.
    assert ds[0] == 0
    years = [sum(ds[12 * k + 1:12 * k + 13], D("0")).quantize(D("1")) for k in range(34)]
    # Year 1: the capitalized interest fund pays the first coupon.
    assert years[0] == D("1143450") - D("571725")
    assert years[1:4] == [D("1143450")] * 3
    page4 = PAGE4_DS
    ours = years[4:34]
    same = sum(1 for o, d in zip(ours, page4) if o == d)
    assert same >= 17, (same, ours)  # 2032-2048 identical to the dollar
    assert all(abs(o - d) <= 5000 for o, d in zip(ours, page4))
    assert max(years) == D("1275625")  # maximum annual debt service

    # Page 4 "debt service reserve fund" column: 2% earnings on the reserve.
    from app.models.cashflow import CashFlowLineItem
    earn = (await session.execute(
        select(CashFlowLineItem.net_amount).where(
            CashFlowLineItem.scenario_id == dm_id,
            CashFlowLineItem.label == "Reserve Interest Earnings")
    )).scalars().all()
    assert abs(max(D(str(e)) for e in earn) * 12 - D("25512.50")) < D("0.01")

    # ── Page 2: bond summary statistics ─────────────────────────────────────
    cost = a.source["loan_cost"]
    b = await session.get(CapitalModule, b_id)
    assert b.source["loan_cost"] == cost and cost["issue_par"] == 15160000
    assert abs(cost["arbitrage_yield_pct"] - 8.085796) < 0.001
    # The app's finance costs here are the underwriter's discount only, which
    # is DBC's TIC (its all-in TIC adds costs of issuance, a separate Use).
    assert abs(cost["all_in_tic_pct"] - 8.293955) < 0.001
    assert abs(cost["average_coupon_pct"] - 7.510202) < 0.0001
    assert abs(cost["average_life_years"] - 25.361) < 0.02
