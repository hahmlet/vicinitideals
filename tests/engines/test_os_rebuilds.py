"""Validation rebuilds of three more real Freddie Mac-enhanced 501(c)(3) bond
closings (FOLLOWUPS 308, Steph 12-20: "All three"), done the way
``test_crenshaw_rebuild.py`` rebuilt 4252 Crenshaw.

Each closing is entered as an ordinary deal with generic settings only, then
computed by the real engine and read back against its official statement
(the answer key, ``C:/Users/Steph/Downloads/Credit Enhanced/<CUSIP>.pdf``):

- Elliot Baymeadows, Jacksonville FL, 352 units, Public Finance Authority,
  delivered 7/9/2025 (74441XJG5). Sources and uses page 23.
- Evergreen Heights (fka Avana San Jose), 220 units, CSCDA, delivered
  9/11/2026 (13079PC68). Sources and uses page 20.
- Paddock Club & Fairways, Columbia SC, 336 + 240 units, SC JEDA, delivered
  3/12/2025 (837031H63). Sources and uses page 22.
- Clipper Cove, Boynton Beach FL, 384 units, Public Finance Authority,
  delivered 5/15/2026 (74441XJR1; Steph's EMMA download 12-20). Sources and
  uses pdf p.26. Its Available Cash Flow share is not printed (75% ASSUMED).

What every statement shows, and is checked here: each use to the cent; the
senior bonds' par, coupon, semiannual dates and sinking fund (pages 11 / 11 /
10); the Class A discount; the sponsor's Class B, left for the app to size,
coming out at its par (part of it issued in kind for the purchase rights, a
use of the same amount); "Available Cash Flow" as a share of what is left
after the senior obligations (75% / 85% / 75%) and who is paid from it.

What no statement discloses, entered as labelled ASSUMPTIONS and tested
against nothing: rents and running costs; Freddie's credit enhancement and
servicing fee (0.67%, as in the Crenshaw rebuild); the Conventional Loan's
rate and term; the Class B coupon. Each Class A coupon is inferred from its
debt service reserve, exactly one year of interest.

Entered since FOLLOWUPS 309 (Steph 12-20: "Add both"): the property
manager's 1% incentive fee paid from Available Cash Flow (Elliot, behind
Class A; Paddock, with the asset manager fee behind the Subordinate Bonds),
and the Paddock issuer fee's $500 floor and $10,000 yearly cap. Not entered:
the incentive fee's $2,500 a month floor with the management fee, which
never binds at these rents. Paddock's two properties are one property here: the statement splits no source or use by property except the
capital work, and pools the cash under one definition.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import DEBT_SERVICE_LINE_LABEL
from app.engines.cashflow import OID_LABEL_SUFFIX, compute_cash_flows
from app.engines.waterfall import compute_waterfall
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.cashflow import CashFlow, CashFlowLineItem, PeriodType
from app.models.deal import ProjectType, UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org
from tests.engines.test_crenshaw_rebuild import _loan, _paid

D = Decimal
CENT = D("0.01")
CONV_RATE, CONV_YEARS = D("6.5"), 30      # ASSUMED (all three)
CLASS_B_RATE = D("8")                      # ASSUMED (all three)
CE_FEE_PCT = 0.67                          # ASSUMED Freddie fee + servicing


@dataclass
class Closing:
    name: str
    units: int
    rent: str                    # ASSUMED, a month
    opex_per_unit: int           # ASSUMED, a year
    mgmt_pct: str                # from the statement
    uses: dict[str, str]         # as printed, to the cent
    os_total: str                # total sources as printed (net of the discount)
    senior: str
    senior_rate: str
    sinking: list[int]           # semiannual payments before the end of the 10 years
    end_payoff: str              # what the 10th year leaves owed (tender or bullet)
    conventional: str
    class_a: str
    class_a_rate: str            # inferred from its reserve
    class_a_discount: str
    class_a_reserve: str         # use label of the Class A debt service reserve
    class_b: str
    share_pct: int               # "Available Cash Flow"
    issuer_fee_pct: float
    fee_label: str
    fee_annual: int
    fee_growth: int
    fee_after: str               # "a" (behind Class A interest) or "b" (behind Class B)
    in_kind: str = field(default="")   # use label of the Class B issued in kind
    incentive_after: str = ""    # where the manager's incentive fee sits, if apart
    incentive_pct: str = "1"     # its percent of income
    fee_revenue_pct: int = 0     # the incentive fee folded into the fee above
    issuer_fee_bounds: tuple[int, int] | None = None   # ($ floor, $ cap) a year


ELLIOT = Closing(
    name="Elliot Baymeadows", units=352, rent="1500", opex_per_unit=6000, mgmt_pct="2.5",
    uses={
        # Project Account $36,380,629.91 + 2025 Project Account $14,869,370.09
        "Acquisition (Senior + Subordinate Project Accounts)": "51250000.00",
        "Capital Expenditures": "3976240.00",
        "Working Capital Expense Account": "725043.84",
        "Tax Escrow Account": "820000.00",
        "Class A Debt Service Reserve Fund": "754537.50",
        "Operating Reserve Fund": "480965.77",
        "Project Administrator Fee": "1250000.00",
        "Project Administrator Fee (Class B Bonds)": "5000000.00",
        "Financing Costs": "2473130.09",
    },
    os_total="66729917.20", senior="42600000", senior_rate="4.50",
    # Page 11: 1/1/2033 to 7/1/2035; the last $240,000 rides with the tender.
    sinking=[205000, 215000, 220000, 230000, 230000, 240000], end_payoff="41260000",
    conventional="1300000", class_a="10590000", class_a_rate="7.125",
    class_a_discount="285082.80", class_a_reserve="Class A Debt Service Reserve Fund",
    class_b="12525000", share_pct=75, issuer_fee_pct=0.03,
    # Page 25: $75,000 growing 3%, after the Bonds and BOTH subordinate classes.
    fee_label="Project Administrator fee", fee_annual=75000, fee_growth=3, fee_after="b",
    in_kind="Project Administrator Fee (Class B Bonds)",
    # Page 25: 1% of Project Revenues, after the Bonds and Class A.
    incentive_after="a",
)

EVERGREEN = Closing(
    name="Evergreen Heights", units=220, rent="3300", opex_per_unit=8000, mgmt_pct="2.5",
    uses={
        # Bond Mortgage Loan Fund $59,767,188.04 + 2026 H-S Project Account $25,732,811.96
        "Acquisition (Senior + Subordinate Project Accounts)": "85500000.00",
        "Capital Expenditures": "1472802.00",
        "Property Tax Escrow": "694989.71",
        "2026 Series H-S-A Debt Service Reserve Fund": "1534000.00",
        "Working Capital Account": "1405139.55",
        "Operating Reserve Fund": "490016.24",
        "Project Administrator Fee": "1700000.00",
        "Project Administrator Fee (2026 Series H-S-B Bonds)": "9700000.00",
        "Costs of Issuance": "3425366.25",
    },
    os_total="105922313.75", senior="63875000", senior_rate="4.25",
    sinking=[], end_payoff="63875000",       # interest only to 9/1/2036, one maturity
    conventional="1780000", class_a="19175000", class_a_rate="8",
    class_a_discount="332686.25", class_a_reserve="2026 Series H-S-A Debt Service Reserve Fund",
    class_b="21425000", share_pct=85, issuer_fee_pct=0.05,
    # Page 28: $275,000 growing 3% for ten years, after Bonds, Conventional
    # Loan and Class A interest.
    fee_label="Project Administrator fee", fee_annual=275000, fee_growth=3, fee_after="a",
    in_kind="Project Administrator Fee (2026 Series H-S-B Bonds)",
)

PADDOCK = Closing(
    name="Paddock Club & Fairways", units=576, rent="1400", opex_per_unit=6000, mgmt_pct="2.5",
    uses={
        # Project Account $59,834,006 + 2025 Project Account $22,915,994
        "Acquisition (Senior + Subordinate Project Accounts)": "82750000",
        "Capital Expenditures": "3002117",
        "Replacement Reserves": "514800",
        "Working Capital Expense Account": "750000",
        "Tax Escrow Account": "1009137",
        "Series 2025 Class A Debt Service Reserve Fund": "1221688",
        "Operating Reserve Fund": "920000",
        "Asset Manager Fee": "2000000",
        "Asset Manager Fee (Subordinate Bonds)": "4000000",
        "Financing Costs": "3662601",
    },
    os_total="99830342", senior="67000000", senior_rate="4.00",
    # Page 10: 9/1/2032 to 3/1/2035; the last $560,000 rides with the tender.
    sinking=[490000, 505000, 520000, 530000, 545000, 560000], end_payoff="63850000",
    conventional="1800000", class_a="17770000", class_a_rate="6.875",
    class_a_discount="324658", class_a_reserve="Series 2025 Class A Debt Service Reserve Fund",
    class_b="13585000", share_pct=75, issuer_fee_pct=0.015,
    # Page 24: $75,000 a project, fixed, and the manager's 1% of Project
    # Revenues, both after the Bonds and the Subordinate Bonds.
    fee_label="Asset manager and incentive fees", fee_annual=150000, fee_growth=0,
    fee_after="b", fee_revenue_pct=1,
    in_kind="Asset Manager Fee (Subordinate Bonds)",
    # Indenture definitions: the greater of $500 and 1.5 bp, never over $10,000.
    issuer_fee_bounds=(500, 10000),
)

CLIPPER = Closing(
    # EMMA download 12-20 (Steph): Clipper Cove, Boynton Beach FL, 384 units,
    # Public Finance Authority, delivered 5/15/2026 (senior 74441XJR1).
    # Sources and uses pdf p.26; sinking fund p.17.
    name="Clipper Cove", units=384, rent="1900", opex_per_unit=7000, mgmt_pct="2.5",
    uses={
        # Project Account $46,346,297.50 + 2026 Project Account $18,653,702.50
        "Acquisition (Senior + Subordinate Project Accounts)": "65000000.00",
        "Capital Expenditures": "5241600.00",
        "Working Capital Account": "1224651.75",
        "PILOT Escrow": "53599.78",
        "Class A Debt Service Reserve Fund": "1143750.00",
        "Operating Reserve Fund": "627208.25",
        "Project Administrator Fee": "1500000.00",
        "Project Administrator Fee Subordinate Series 2026 Class B Bonds": "7000000.00",
        "Financing Costs": "3221502.72",
    },
    os_total="85012312.50", senior="53250000", senior_rate="4.00",
    # 11/1/2034 to 11/1/2035; the rest is the balloon at maturity 5/1/2036.
    sinking=[395000, 405000, 415000], end_payoff="52035000",
    conventional="1813000", class_a="15250000", class_a_rate="7.5",
    class_a_discount="270687.50", class_a_reserve="Class A Debt Service Reserve Fund",
    # The Available Cash Flow share is not printed (the subordinate indenture
    # is not attached): ASSUMED 75%, as Elliot's from the same issuer.
    class_b="14970000", share_pct=75, issuer_fee_pct=0.03,
    # Page 28: $200,000 growing 3%, after both junior classes.
    fee_label="Project Administrator fee", fee_annual=200000, fee_growth=3, fee_after="b",
    in_kind="Project Administrator Fee Subordinate Series 2026 Class B Bonds",
    # Page 28: 0.5% of gross receipts, after the Bonds and Class A.
    incentive_after="a", incentive_pct="0.5",
)


def _senior_carry(c: Closing) -> dict:
    rate = float(c.senior_rate)
    if not c.sinking:
        return {"schedule": [{"label": "Interest only", "carry_type": "io_only",
                              "duration": {"type": "remainder"}, "rate_pct": rate}],
                "payments": {"interest_every_months": 6}}
    par = D(c.senior)
    return {
        "schedule": [
            {"label": "Interest only", "carry_type": "io_only",
             # Until the first sinking fund date: the last payments are half a
             # year apart and end with the ten years.
             "duration": {"type": "months", "months": 120 - 6 * len(c.sinking)},
             "rate_pct": rate},
            {"label": "Sinking fund", "carry_type": "pi", "duration": {"type": "remainder"},
             # The bonds run to 2067 / 2062: the schedule ends long after the
             # ten years, so what is left is paid off when they end.
             "rate_pct": rate, "amort_term_years": 30},
        ],
        "payments": {
            "interest_every_months": 6, "principal_every_months": 6,
            "amortization": "custom",
            "principal_schedule_pct": [float(D(x) / par * 100) for x in c.sinking],
            "principal_round_to": "5000",
        },
    }


async def _seed(session: AsyncSession, c: Closing) -> dict:
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name=f"{c.name} rebuild")
    dm, inputs, income, opex = await seed_deal_model_with_financials(session, opp, user)
    project = (await session.execute(
        select(Project).where(Project.scenario_id == dm.id))).scalar_one()
    dm.project_type = ProjectType.acquisition
    inputs.debt_types = ["permanent_debt"]
    inputs.operation_reserve_sizing = "fixed"     # the reserves are the statement's
    inputs.operation_reserve_fixed_amount = D("0")
    inputs.unit_count_new = c.units
    inputs.property_tax_annual = D("0")           # the nonprofit exemption
    inputs.mgmt_fee_pct = D(c.mgmt_pct)
    income.unit_count = c.units
    income.amount_per_unit_monthly = D(c.rent)
    inputs.opex_per_unit_annual = D(c.opex_per_unit)   # running costs, a unit a year
    opex.annual_amount = D("0")                          # (the seed's sample line)

    senior = _loan(
        dm.id, "Senior Credit Enhanced Bonds", 1, D(c.senior), D(c.senior_rate),
        amort_term_years=30,
        tax_status="tax_exempt", financing_group="Freddie Mac",
        stack_tests={"taxable_share_max_pct": 25, "combined_dscr_min": 1.10,
                     "combined_ltv_max_pct": 100},
        annual_fees=[
            {"label": "Credit enhancement and servicing", "rate_pct": CE_FEE_PCT,
             "basis": "outstanding", "counts_in_coverage": True},
            {"label": "Issuer fee", "rate_pct": c.issuer_fee_pct, "basis": "outstanding",
             "counts_in_coverage": True,
             **({"min_annual": c.issuer_fee_bounds[0], "max_annual": c.issuer_fee_bounds[1]}
                if c.issuer_fee_bounds else {})},
        ],
        carry=_senior_carry(c),
    )
    conventional = _loan(
        dm.id, "Conventional Loan (taxable)", 2, D(c.conventional), CONV_RATE,
        amort_term_years=CONV_YEARS, tax_status="taxable", financing_group="Freddie Mac",
        carry={"schedule": [{"label": "PI", "carry_type": "pi", "duration": {"type": "remainder"},
                             "rate_pct": float(CONV_RATE), "amort_term_years": CONV_YEARS}]},
    )
    pool = {"share_pct": c.share_pct, "share_of": "pool"}
    fee = {"label": c.fee_label, "annual_amount": c.fee_annual, "growth_pct": c.fee_growth}
    if c.fee_growth:
        fee["growth_years"] = 10
    if c.fee_revenue_pct:
        fee["revenue_pct"] = c.fee_revenue_pct
    incentive = {"label": "Incentive management fee", "revenue_pct": float(c.incentive_pct)}
    behind = {k: ({"fee_after": fee} if c.fee_after == k
                  else {"fee_after": incentive} if c.incentive_after == k else {})
              for k in ("a", "b")}
    par_a = D(c.class_a)
    class_a = _loan(
        dm.id, "Subordinate Class A", 3, par_a, D(c.class_a_rate), carry={"carry_type": "pi"},
        issue_price_pct=float(100 - D(c.class_a_discount) / par_a * 100),
        leftover_cash={**pool, "pays": "interest", **behind["a"]},
    )
    # The sponsor's class is left for the app to size: whatever the costs
    # still need once the other pieces are in.
    class_b = _loan(dm.id, "Subordinate Class B", 4, 0, CLASS_B_RATE, carry={"carry_type": "pi"},
                    leftover_cash={**pool, **behind["b"]})
    class_b.source.pop("amount")
    class_b.source.update({"auto_size": True, "binding_constraint": "gap_fill"})
    equity = CapitalModule(
        scenario_id=dm.id, label="Owner", vehicle_type=VehicleType.equity.value,
        stack_position=90, source={"auto_size": True, "is_residual": True},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    loans = [senior, conventional, class_a, class_b]
    session.add_all([*loans, equity])
    for label, amount in c.uses.items():
        session.add(UseLine(
            project_id=project.id, label=label, amount=D(amount), phase="acquisition",
            cost_category="acquisition" if label.startswith("Acquisition") else "soft",
        ))
    await session.flush()
    for m in loans:
        session.add(CapitalModuleProject(
            capital_module_id=m.id, project_id=project.id,
            amount=D(str(m.source.get("amount") or 0)), auto_size=m is class_b))
    session.add(CapitalModuleProject(capital_module_id=equity.id, project_id=project.id,
                                     amount=D("0"), auto_size=True))
    await session.flush()
    ids = {"dm": dm.id, "project": project.id, "equity": equity.id,
           **{k: m.id for k, m in zip(("senior", "conv", "a", "b"), loans, strict=True)}}
    await compute_cash_flows(dm.id, session)
    await compute_waterfall(dm.id, session)
    await session.commit()
    session.expire_all()
    return ids


def _senior_years(c: Closing) -> list[Decimal]:
    """The senior bonds' payments by bond year, from the statement's terms:
    interest each half year on what is outstanding, the sinking fund
    payments in the last three years, the rest owed when the ten years end."""
    half = D(c.senior_rate) / 100 / 2
    owed = D(c.senior)
    years = []
    principal = [D(0)] * (20 - len(c.sinking)) + [D(x) for x in c.sinking]
    for y in range(10):
        total = D(0)
        for k in (2 * y, 2 * y + 1):
            total += owed * half + principal[k]
            owed -= principal[k]
        years.append(total.quantize(CENT))
    assert owed == D(c.end_payoff)
    return years


async def _check(session: AsyncSession, c: Closing) -> None:
    ids = await _seed(session, c)
    dm_id = ids["dm"]
    oid_label = f"Subordinate Class A{OID_LABEL_SUFFIX}"

    # ── Sources and uses, to the cent ───────────────────────────────────────
    by_label = {u.label: D(str(u.amount)) for u in (await session.execute(
        select(UseLine).where(UseLine.project_id == ids["project"]))).scalars()}
    # The app added one use of its own: the Class A discount.
    assert set(by_label) == {*c.uses, oid_label}
    for label, amount in c.uses.items():
        assert by_label[label] == D(amount), label
    assert abs(by_label[oid_label] - D(c.class_a_discount)) < CENT
    par_total = D(c.senior) + D(c.conventional) + D(c.class_a) + D(c.class_b)
    total_uses = sum(by_label.values(), D("0"))
    printed_uses = sum((D(x) for x in c.uses.values()), D("0"))
    # (Paddock's printed uses foot one dollar over its printed sources.)
    assert abs(printed_uses - D(c.os_total)) <= 1
    assert abs(total_uses - by_label[oid_label] - printed_uses) < CENT

    # Class B comes out at the statement's par (Paddock: one dollar over, its
    # uses' footing), and the owner puts in nothing.
    b = await session.get(CapitalModule, ids["b"])
    assert abs(D(str(b.source["amount"])) - D(c.class_b) - (printed_uses - D(c.os_total))) < CENT
    owner = await session.get(CapitalModule, ids["equity"])
    assert D(str(owner.source.get("amount") or 0)) == D("0")
    srcs = (await session.execute(select(CapitalModuleProject).where(
        CapitalModuleProject.project_id == ids["project"]))).scalars().all()
    assert abs(sum((D(str(x.amount)) for x in srcs), D("0")) - total_uses) < CENT
    assert abs(total_uses - par_total - (printed_uses - D(c.os_total))) < CENT
    # Part of Class B is paper issued for the purchase rights: a use of the
    # same dollars, so the cash it brings is the rest.
    assert D(c.uses[c.in_kind]) < D(c.class_b)

    # ── Structure ───────────────────────────────────────────────────────────
    senior_mod = await session.get(CapitalModule, ids["senior"])
    stack = senior_mod.source["stack_test_result"]
    group = D(c.senior) + D(c.conventional)
    assert D(stack["group_amount"]) == group and D(stack["taxable_amount"]) == D(c.conventional)
    assert stack["taxable_ok"] is True                       # far under Freddie's 25%
    assert [(r["label"], r["role"]) for r in stack["rows"]] == [
        ("Senior Credit Enhanced Bonds", "tested"),
        ("Conventional Loan (taxable)", "group"),
        ("Subordinate Class A", "leftover_cash"),
        ("Subordinate Class B", "leftover_cash"),
    ]
    bonds = D(c.senior) + D(c.class_a) + D(c.class_b)
    assert D("0.59") < D(c.senior) / bonds < D("0.69")       # the precedents' range
    # The Class A reserve is exactly one year of interest (its inferred coupon).
    # (Paddock prints it to the dollar: $1,221,687.50 as $1,221,688.)
    assert abs(D(c.class_a) * D(c.class_a_rate) / 100 - D(c.uses[c.class_a_reserve])) <= D("0.50")

    # ── The senior bonds' payments, by bond year ────────────────────────────
    rows = (await session.execute(
        select(CashFlow).where(CashFlow.scenario_id == dm_id).order_by(CashFlow.period)
    )).scalars().all()
    # Bond years run from the month after closing (FOLLOWUPS 324 ruling 1);
    # the sale ends month 120 (ruling 2).
    assert [r.period for r in rows if r.period_type == PeriodType.exit] == [120]
    items = (await session.execute(
        select(CashFlowLineItem).where(CashFlowLineItem.scenario_id == dm_id))).scalars().all()

    def _series(label: str) -> dict[int, Decimal]:
        return {i.period: D(str(i.net_amount)) for i in items if i.label == label}

    i = CONV_RATE / 100 / 12
    conv_pmt = D(c.conventional) * i / (1 - (1 + i) ** (-CONV_YEARS * 12))
    both = _series(DEBT_SERVICE_LINE_LABEL)
    got = [sum((both.get(p, D(0)) - conv_pmt for p in range(12 * k + 1, 12 * k + 13)), D("0")).quantize(CENT)
           for k in range(10)]
    want = _senior_years(c)
    assert [abs(g - w) < D("0.05") for g, w in zip(got, want, strict=True)] == [True] * 10, (got[7:], want[7:], _series("Loan Payoff Balance — Senior Credit Enhanced Bonds"))
    assert _series("Loan Payoff Balance — Senior Credit Enhanced Bonds")[120] == D(c.end_payoff)

    # ── "Available Cash Flow": the share, and who is paid from it ───────────
    paid = {k: await _paid(session, dm_id, ids[k]) for k in ("a", "b", "equity")}

    async def _fees_by_year(key: str) -> list[Decimal]:
        holder = await session.get(CapitalModule, ids[key])
        return [D(x) for x in (holder.source.get("leftover_cash_fee_paid") or {}).get("by_year", [])]

    fee_years = await _fees_by_year(c.fee_after)
    other = await _fees_by_year(c.incentive_after) if c.incentive_after else []
    income = {y: sum((D(str(by_p.effective_gross_income)) for by_p in rows
                      if 12 * (y - 1) < by_p.period <= 12 * y), D("0")) for y in range(1, 11)}
    a_month = (D(c.class_a) * D(c.class_a_rate) / 100 / 12).quantize(CENT, rounding=ROUND_HALF_UP)
    by_period = {r.period: r for r in rows}
    share = D(c.share_pct) / 100
    # Year 10 ends with the sale month (FOLLOWUPS 324 ruling 2), where the
    # payoffs and what built up are paid from the sale: years 2 to 9 here.
    for year in range(2, 10):
        months = range(12 * (year - 1) + 1, 12 * year + 1)
        left = sum((D(str(by_period[p].net_cash_flow)) for p in months), D("0"))
        juniors = sum((paid["a"].get(p, 0) + paid["b"].get(p, 0) for p in months), D("0"))
        fee = fee_years[year - 1] if year - 1 < len(fee_years) else D("0")
        fee += other[year - 1] if year - 1 < len(other) else D("0")
        # Never more than the share of what is left; the owner keeps the rest.
        assert abs(juniors + fee - left * share) < 1, (c.name, year)
        assert abs(sum((paid["equity"].get(p, 0) for p in months), D("0")) - left * (1 - share)) < 1
    for p in range(13, 120):
        # Class A is paid its interest, and only its interest, every month.
        assert paid["a"].get(p, 0) == a_month, (c.name, p)
    if c.fee_after == "a":
        # The fee is paid in full behind Class A in years 2 to 10.
        for year in range(2, 11):
            want_fee = (D(c.fee_annual) * (1 + D(c.fee_growth) / 100) ** (year - 1)).quantize(D("1"))
            assert abs(fee_years[year - 1] - want_fee) <= 1, (c.name, year)
    if c.incentive_after:
        # The manager's 1% of each month's income, right behind Class A, is
        # paid in full (the record is in whole dollars) in years 2 to 10.
        for year in range(2, 11):
            assert abs(other[year - 1] - income[year] * D(c.incentive_pct) / 100) <= 1, (c.name, year)
    if c.fee_revenue_pct:
        # Behind the Subordinate Bonds the two fees get what the share has
        # left, never more than $150,000 plus 1% of the year's income.
        # (At the ASSUMED rents Class B takes the whole share: the fees get
        # nothing until the sale, as the statement's order allows.)
        for year in range(1, 11):
            assert D(0) <= fee_years[year - 1] <= D(c.fee_annual) + income[year] / 100 + 1
    if c.issuer_fee_bounds:
        # 1.5 bp of $67,000,000 is $10,050 a year: the cap holds it to $10,000.
        issuer = _series("Senior Credit Enhanced Bonds — Issuer fee")
        assert abs(abs(sum((issuer.get(p, D(0)) for p in range(1, 13)), D("0"))) - 10000) < CENT
    # At the sale Class A gets its par back with that month's interest.
    assert paid["a"][120] == D(c.class_a) + a_month


@pytest.mark.asyncio
@pytest.mark.integration
async def test_elliot_baymeadows_rebuilt_in_the_app(session: AsyncSession) -> None:
    await _check(session, ELLIOT)


@pytest.mark.asyncio
@pytest.mark.integration
async def test_evergreen_heights_rebuilt_in_the_app(session: AsyncSession) -> None:
    await _check(session, EVERGREEN)


@pytest.mark.asyncio
@pytest.mark.integration
async def test_paddock_club_and_fairways_rebuilt_in_the_app(session: AsyncSession) -> None:
    await _check(session, PADDOCK)


@pytest.mark.asyncio
@pytest.mark.integration
async def test_clipper_cove_rebuilt_in_the_app(session: AsyncSession) -> None:
    await _check(session, CLIPPER)
