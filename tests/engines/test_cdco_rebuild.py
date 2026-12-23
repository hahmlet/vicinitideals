"""Rebuild of the CDC of Oregon working structure (FOLLOWUPS 285, the
outline's second proof): three properties under one deal, financed the way
`freddie-ce-bible/11-cdco-v6-financing-sketch.md` describes, computed by the
real engine with generic settings only, and read back against the sketch.

The deal: the two Alcoves (bought, leased today) and the Tower (bought,
converted in six months, leased up in six more). Operating numbers are the
"CDC of Oregon Bond 1 - Investor Pro Forma v6" workbook's, each property's
own page. The financing is the sketch's:

- Senior credit-enhanced bonds on the Alcoves, one loan the two share:
  4.5% plus 0.75% of yearly fees (5.25% all-in), tested at 1.25x on a
  30-year paying-down payment, no more than 90% of the price.
- Senior bonds on the Tower on a forward commitment: 85% of its cost,
  interest and fees from the budget while it is converted, a letter of
  credit fee until it converts at the end of lease-up.
- Junior bonds at 7% for the rest, shared by all three, paid interest
  only from 75% of the leftover cash, with a year of interest raised
  with them and spent on their first year of interest. One loan here: the sketch splits it by who holds it (up to
  $1.5M from other parties, the sellers the rest), on the same terms.
- The $72,000 Energy Trust grant; $150,000 of operating reserve; closing
  costs at 4.5% of the senior bonds; property tax at $0 (Steph's rule).

ENTERED AS THE SKETCH ASSUMES IT (its own inferences, not the site's
defaults): the lender's NOI is 93% of v6's Year 2 NOI (a typed lender NOI
on each senior loan), and the Tower is lent against v6's project cost of
$5,115,367 (a typed lender value).

WHAT COMES OUT, against the sketch's "about" figures:

| | sketch | here |
|---|---|---|
| Senior, the Alcoves (coverage binds) | $9.48M | $9,484,836 |
| 90% of the Alcoves' price | $9.9M | $9,900,000 |
| Senior, the Tower | $4.35M | $4,348,062 |
| What coverage would allow on the Tower | $6.2M | $6,186,387 |
| Junior | $4.0M | $4,054,179 |
| All sources | $17.9M | $17,959,077 |
| Closing costs | $620,000 | $622,480 |
| The Tower's interest, fees and lease-up reserve in the budget | $250,000 | $237,436 |
| Senior interest and fees a year, interest only | $726,000 | $726,227 |
| Coverage on all the debt, year 2 | 1.32x to 1.43x | 1.38x |
| Leftover cash to the owner, year 2 | $379K | $382,393 |
| Leftover cash to the owner, year 3 / 5 / 10 | $421K / $507K / $748K | $424K / $511K / $750K |

(Since FOLLOWUPS 324, Steph 12-22: nothing is paid in the closing month,
so year 1 is months 1 to 12 and the Tower's interest is pre-funded from
the month after closing; growth starts after month 1; the sale ends month
120, so year 10 holds it. Year 10's leftover cash above is its first
eleven months, scaled to a year.)

KNOWN DIFFERENCES (each one a choice the sketch made, not a fault):
- Year 1 leftover cash is higher here ($352K against $233K): v6 charges
  the Alcoves nine months of property tax in year 1, carried at $0 here
  (about $150,000 more NOI). Ten-year total: $5.40M against $5.2M.
- The Tower's first year in the budget: $97,831 of interest and $38,046
  of yearly fees until lease-up starts (six months), then a $101,559
  lease-up reserve for the months its rent cannot cover its costs and
  its loan payment ($237,436 in all, against the sketch's "about
  $250,000" for a year of interest). The third test pays the Tower's
  interest from the budget through lease-up instead, as the sketch
  words it: a year of it, $195,663 of interest, $76,091 of fees and a
  $32,185 lease-up reserve for operating costs alone; the junior grows
  to $4.13M to raise them, and the Tower's lease-up rent stays with the
  deal (bonds take no paydown from it).
- The asset management fee is 0.5% of the cash handed out here; v6
  takes 0.5% of collected income (about $7,000 a year more).
- On the site's own rules (income at closing, not next year's) the
  Alcoves' senior comes out about 4% smaller: the sketch sized on Year 2.

THE FOURTH BUILDING (`12-cdco-v6-plus-p4.md`, the last test): P4, 68 new
units from the rev24 workbook's "P4 68 Unit New Con" page ($12,709,200 of
costs, a $250,000 grant, twelve months of construction and six of
lease-up), on a second forward: 1.25x on 93% of its Year 3 NOI, no more
than 80% of its finished value (Year 3 NOI at a 7.25% cap rate, typed).

| | sketch | here |
|---|---|---|
| Senior, P4 (80% of value binds) | $9.9M | $9,874,821 |
| What coverage would allow on P4 | $10.05M | $10,047,769 |
| Junior, all four | $8.05M | $8,257,295 |
| of it for P4 alone | $4.0M | within 7% |
| All sources | $32.1M | $32,287,014 |
| Closing costs | $1,070,000 | $1,066,847 |
| P4's interest and fees while it is built (12 months) | $600,000 | $617,176 |
| P4's lease-up reserve | none | $162,976 |
| A year of junior interest | $565,000 | $578,011 |
| Coverage on all the debt, year 3 | 1.28x | 1.28x |
| Leftover cash to the owner, year 3 | $506K | $504,432 |
| Leftover cash to the owner, ten years | $6.5M | $6.71M |
| Leftover cash to the owner, year 2 | $133K | $289,727 |

(Ten years: since FOLLOWUPS 324 year 1 has twelve months of rent, each
year is a month later, and the junior is smaller by the month of
construction interest no longer raised for the closing month.)

Year 2 differs by a choice. In the months a property in lease-up cannot
cover its costs and its senior payment (P4: $161,317 in year 2; the
Tower: $101,596 in year 1), the sketch takes the shortfall out of the
other properties' cash and budgets nothing for it. On a bond deal the
site reserves it: the lease-up reserve (the "Operating Deficit Reserve"
line) counts the loan payments rent cannot cover as well as the operating
costs, the junior bonds raise it, and those months draw on it. That is
about $235,000 more junior (the reserve and the year of interest on it)
and $161,317 more cash to the owner in year 2. P4 is sold six months
after the others (a loan's term is in whole years).

THE CONTRACTOR VARIANT (the same file, "Variant Stephen described
(2026-12-16)"; `test_the_contractor_variant`): the seller of the P4 sites
takes $3.4M of junior bonds for them in place of cash (a second junior,
a typed amount, on P4, on the other junior's terms), and CDC of Oregon
takes $1.0M of its $2,124,200 of fees at closing and the other $1,124,200
later (a deferred fee source on each property, its fee's share of the
whole). Read against the four buildings with every fee paid at closing:

| | sketch | here |
|---|---|---|
| Senior, all three loans | $23.7M | $23,707,719 (unchanged) |
| Junior, both | $6.85M | $7,048,477 |
| of it the contractor's (no cash) | $3.4M | $3,400,000 |
| of it still to be found | $3.45M | $3,648,477 |
| Deferred fee owed to CDC of Oregon | $1.12M | $1,124,200 |
| Fees in cash at closing | $1.0M | $1,000,000 |
| A year of junior interest | $479,000 | $493,393 |
| of it the contractor's | $238,000 | $238,000 |
| Leftover cash, year 3 (fee coming back and owner) | $591K | $589,049 |
| Leftover cash, year 2 | $218K | $374,344 |
| Leftover cash, ten years | $7.2M | $7.46M |
| Coverage on all the debt, year 3 | 1.34x | 1.34x |

The junior is smaller than with every fee paid by the deferred fee and
the year of interest no longer raised on it ($1,208,818, the sketch's
$1.2M), and every year from year 2 has that much less interest to pay
($84,617, the sketch's $85,000). The differences from the sketch are the
four-building ones carried over (the lease-up reserve the sketch does not
budget: about $0.28M more junior, and year 2). The deferred fee comes
back out of what is left after the juniors' interest, ahead of the owner:
$351,726, $374,344 and $398,129 in years 1 to 3.

FOUND AND FIXED WITH IT: with a deferred fee on more than one property
the waterfall repaid only the first one it found ($145,540 of the
$1,124,200 here); and the tax warnings counted a deferred fee as other
money that could pay closing costs over the 2% limit.

FIXED MONEY ABOVE A PROPERTY'S NEED: with the whole $1,124,200 deferred
on P4 alone, P4 has more typed money than it needs (the contractor's
$3.4M, the deferred fee, the grant). Left as it is, the site trims P4's
own senior bonds (to $9.50M) and leaves the other buildings' junior as it
was: each property stands on its own. The sketch instead passes the
excess to the rest of the deal ("about $0.65M of the contractor's money
would spill over"). Steph's pick 12-19: a set-amount loan can be marked
to do that (`source.pass_extra`, FINANCIAL_MODEL 2.32).
`test_what_p4_does_not_need_is_passed_to_the_other_buildings`: P4's
senior stays at 80% of its value ($9,874,821), P4 keeps $2,994,299 of the
contractor's bonds, $405,701 goes to Alcove Hollywood (P4 needs less
since FOLLOWUPS 324: no month of interest for the closing month), and
the junior still to be found falls by as much: the same deal as the
variant above. `test_a_loan_larger_than_every_building_needs_leaves_the_
rest_at_home`: $8M carried, every other building takes what it needs and
the rest stays on P4.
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
from app.models.cashflow import CashFlow, CashFlowLineItem, OperationalOutputs
from app.models.deal import (
    IncomeStream, IncomeStreamType, OperatingExpenseLine, OperationalInputs, ProjectType, UseLine,
)
from app.models.project import Project
from tests.conftest import (
    PRODUCTION_ACTIVE_PHASES, seed_deal_model_with_financials, seed_opportunity, seed_org,
)

D = Decimal
P4_SENIOR, P4_GRANT = "Senior bonds, P4 (forward)", "OR-MEP / Energy Trust grant, P4"
CONTRACTOR, DEFERRED = "Junior bonds, the contractor (for the P4 sites)", "Deferred fee, "
GROWTH = D("1.03")
# The app raises rents and costs a little every month after the first
# (month 1 is today's level), so a year averages this much above its
# starting level.
IN_YEAR = sum(GROWTH ** (D(m) / 12) for m in range(0, 12)) / 12
HAIRCUT = D("0.93")

# "CDC of Oregon Bond 1 - Investor Pro Forma v6", each property's own page,
# Year 2 (the first year all three are leased): gross revenue, effective
# gross income, and everything taken off before NOI (operating expenses,
# less the water/sewer credit, plus the replacement reserve).
PROPERTIES = {
    "Alcove Hollywood": {"units": 54, "gross": "684312.5536", "egi": "644928.0566",
                         "costs": "209166.8992", "noi": "435761.1574"},
    "Alcove Northwest": {"units": 54, "gross": "678510.2649", "egi": "624216.5426",
                         "costs": "215209.7716", "noi": "409006.7710"},
    "Tower": {"units": 65, "gross": "895675.4816", "egi": "836235.4026",
              "costs": "285244.1325", "noi": "550991.2701", "build": (6, 6)},
}
# The fourth building (`12-cdco-v6-plus-p4.md`): the "P4 68 Unit New Con"
# page of the rev24 workbook, Year 3 (its first full leased year). Twelve
# months of construction, six of lease-up.
P4 = "P4"
P4_PROPERTY = {"units": 68, "gross": "1134856.2302", "egi": "1081410.6958",
               "costs": "186505.0440", "noi": "894905.6519", "year": 3, "build": (12, 6),
               "reserve": "100000"}
P4_CAP_RATE = D("0.0725")   # the sketch values the finished building at this
# The contractor variant: $1,124,200 of the $2,124,200 of fees is deferred,
# each property deferring its own share (its fee over all the fees).
DEFERRED_FEES = {"Alcove Hollywood": "145540", "Alcove Northwest": "145540", "Tower": "224925", P4: "608195"}
# v6 Sources & Uses.
USES = {
    "Alcove Hollywood": [("Acquisition", "5500000", "acquisition", "acquisition"),
                         ("Developer fee (5% of price)", "275000", "acquisition", "soft")],
    "Alcove Northwest": [("Acquisition", "5500000", "acquisition", "acquisition"),
                         ("Developer fee (5% of price)", "275000", "acquisition", "soft")],
    "Tower": [("Acquisition", "1000000", "acquisition", "acquisition"),
              ("Developer fee (12% of hard cost + 5% of price)", "425000", "construction", "soft"),
              ("Approvals, permitting, inspection", "67537.46", "construction", "soft"),
              ("Architectural and design", "127225", "construction", "soft"),
              ("Legal, appraisal, inspections", "25000", "construction", "soft"),
              ("System development charges", "345605", "construction", "soft"),
              ("All hard costs", "3125000", "construction", "hard")],
    P4: [("Acquisition", "3400000", "acquisition", "acquisition"),
         ("Developer fee (12% of hard cost + 5% of price)", "1149200", "construction", "soft"),
         ("All hard costs", "8160000", "construction", "hard")],
}
FEES = [
    {"label": "Credit enhancement and servicing", "rate_pct": 0.67, "basis": "outstanding",
     "counts_in_coverage": True},
    {"label": "Issuer and trustee", "rate_pct": 0.08, "basis": "outstanding",
     "counts_in_coverage": True},
]
POOL = {"share_pct": 75, "share_of": "pool", "pays": "interest"}


def _plain(inputs: OperationalInputs, reserve: str) -> None:
    inputs.debt_types = ["permanent_debt"]
    inputs.debt_sizing_mode = "dual_constraint"
    inputs.opex_per_unit_annual = D("0")
    inputs.mgmt_fee_pct = D("0")
    inputs.property_tax_annual = D("0")
    inputs.insurance_annual = D("0")
    inputs.capex_reserve_per_unit_annual = D("0")
    inputs.asset_mgmt_fee_pct = D("0.5")
    inputs.exit_cap_rate_pct = D("6.0")
    inputs.expense_growth_rate_pct_annual = D("3.0")
    inputs.operation_reserve_sizing = "fixed"
    inputs.operation_reserve_fixed_amount = D(reserve)


def _operations(project_id, p: dict) -> list:
    # Entered at today's level so the property's own year comes out as the workbook has it.
    back = GROWTH ** (p.get("year", 2) - 1) * IN_YEAR
    gross, egi, costs = (D(p[k]) / back for k in ("gross", "egi", "costs"))
    return [
        IncomeStream(
            id=uuid.uuid4(), project_id=project_id, stream_type=IncomeStreamType.residential_rent,
            label="Studios and other income", unit_count=p["units"],
            amount_per_unit_monthly=gross / p["units"] / 12,
            stabilized_occupancy_pct=egi / gross * 100, escalation_rate_pct_annual=D("3.0"),
            active_in_phases=list(PRODUCTION_ACTIVE_PHASES)),
        OperatingExpenseLine(
            id=uuid.uuid4(), project_id=project_id, label="Operating costs and reserve",
            annual_amount=costs, escalation_rate_pct_annual=D("3.0"),
            active_in_phases=list(PRODUCTION_ACTIVE_PHASES)),
    ]


async def _seed(
    session: AsyncSession, budget_interest_until: str = "operation_lease_up", with_p4: bool = False,
    issued_at_closing: bool = True, contractor: bool = False, deferred: dict | None = None,
    pass_extra: bool | str = False, carried: str = "3400000",
) -> dict:
    properties = {**PROPERTIES, **({P4: P4_PROPERTY} if with_p4 else {})}
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="CDC of Oregon rebuild")
    dm, inputs, income, opex = await seed_deal_model_with_financials(session, opp, user)
    dm.project_type = ProjectType.acquisition
    first = (await session.execute(select(Project).where(Project.scenario_id == dm.id))).scalar_one()
    first.name = "Alcove Hollywood"
    await session.delete(income)
    await session.delete(opex)
    _plain(inputs, "50000")
    inputs.unit_count_new = 54
    projects = {"Alcove Hollywood": first}
    for name in list(properties)[1:]:
        project = Project(id=uuid.uuid4(), scenario_id=dm.id, opportunity_id=opp.id, name=name)
        session.add(project)
        await session.flush()
        more = OperationalInputs(id=uuid.uuid4(), project_id=project.id,
                                 unit_count_new=properties[name]["units"])
        _plain(more, properties[name].get("reserve", "50000"))
        if "build" in properties[name]:
            more.renovation_months, more.lease_up_months = properties[name]["build"]
        session.add(more)
        projects[name] = project
    await session.flush()
    for name, project in projects.items():
        session.add_all(_operations(project.id, properties[name]))
        for label, amount, phase, category in USES[name]:
            session.add(UseLine(project_id=project.id, label=label, amount=D(amount),
                                phase=phase, cost_category=category))

    def loan(label, pos, carry, **source):
        return CapitalModule(
            scenario_id=dm.id, label=label, vehicle_type=VehicleType.debt.value, stack_position=pos,
            source=source, carry=carry,
            exit_terms={"exit_type": "full_payoff", "trigger": "sale", "vehicle": "sale"},
            active_phase_start="acquisition", active_phase_end="exit")

    senior = dict(auto_size=True, interest_rate_pct=4.5, amort_term_years=30, dscr_min=1.25,
                  finance_cost_pct=4.5, tax_status="tax_exempt", financing_group="Freddie Mac",
                  reserve_returned_at_payoff=issued_at_closing)
    alcoves = loan(
        "Senior bonds, the Alcoves", 1, {"carry_type": "io_only"}, **senior, hold_term_years=10,
        ltv_pct=90, annual_fees=FEES,
        underwriting={"noi_override_annual": float(HAIRCUT * (
            D(PROPERTIES["Alcove Hollywood"]["noi"]) + D(PROPERTIES["Alcove Northwest"]["noi"])) / 2)},
        stack_tests={"taxable_share_max_pct": 25, "combined_dscr_min": 1.10, "combined_ltv_max_pct": 100},
        sizing_tests={"payment": "amortizing", "amort_years": 30, "value_cap": "purchase_price"})
    tower = loan(
        "Senior bonds, the Tower (forward)", 2,
        {"schedule": [
            {"label": "Interest from the budget", "carry_type": "interest_reserve",
             "duration": {"type": "milestone", "milestone_key": budget_interest_until}, "rate_pct": 4.5},
            {"label": "Interest only", "carry_type": "io_only", "duration": {"type": "remainder"},
             "rate_pct": 4.5}]},
        **senior, hold_term_years=9, ltv_pct=85,
        annual_fees=[{"label": "Construction letter of credit", "rate_pct": 1.0, "basis": "outstanding",
                      "counts_in_coverage": True, "applies": "until_conversion"}, *FEES],
        underwriting={"noi_override_annual": float(HAIRCUT * D(PROPERTIES["Tower"]["noi"]))},
        sizing_tests={"payment": "amortizing", "amort_years": 30, "appraised_value": 5115367.46},
        conversion={"at": "operation_stabilized", "dscr_min": 1.25, "pay_down": True})
    forward = {"schedule": [
        {"label": "Interest from the budget", "carry_type": "interest_reserve",
         "duration": {"type": "milestone", "milestone_key": "operation_lease_up"}, "rate_pct": 4.5},
        {"label": "Interest only", "carry_type": "io_only", "duration": {"type": "remainder"},
         "rate_pct": 4.5}]}
    # The fourth building's senior bonds, on a forward like the Tower's:
    # 1.25x on 93% of its Year 3 NOI, no more than 80% of its finished value.
    p4_noi = D(P4_PROPERTY["noi"])
    p4_senior = loan(
        P4_SENIOR, 3, forward, **senior, hold_term_years=9, ltv_pct=80,
        annual_fees=[{"label": "Construction letter of credit", "rate_pct": 1.0, "basis": "outstanding",
                      "counts_in_coverage": True, "applies": "until_conversion"}, *FEES],
        underwriting={"noi_override_annual": float(HAIRCUT * p4_noi)},
        sizing_tests={"payment": "amortizing", "amort_years": 30,
                      "appraised_value": float(p4_noi / P4_CAP_RATE)},
        conversion={"at": "operation_stabilized", "dscr_min": 1.25, "pay_down": True}) if with_p4 else None
    junior = loan("Junior bonds", 4, {"carry_type": "io_only"}, auto_size=True, interest_rate_pct=7.0,
                  finance_cost_pct=0, tax_status="tax_exempt", leftover_cash=dict(POOL),
                  reserve_fund={"months": 12, "pays_interest": True},
                  reserve_returned_at_payoff=issued_at_closing)
    # The contractor variant: the seller of the P4 sites takes junior bonds
    # for his $3.4M price in place of cash, on the same terms as the others.
    carry_back = loan(CONTRACTOR, 5, {"carry_type": "io_only"}, auto_size=False, amount=carried,
                      interest_rate_pct=7.0, finance_cost_pct=0, tax_status="tax_exempt",
                      leftover_cash=dict(POOL), reserve_fund={"months": 12, "pays_interest": True},
                      reserve_returned_at_payoff=issued_at_closing,
                      **({"pass_extra": {"from": str(projects[P4].id) if pass_extra is True else pass_extra}}
                         if pass_extra else {}),
                      ) if contractor else None
    # A deferred fee source belongs to one property (as the site saves it).
    later = {name: CapitalModule(
        scenario_id=dm.id, label=DEFERRED + name, vehicle_type=VehicleType.deferred_developer_fee.value,
        stack_position=7, source={"amount": amount, "auto_size": False},
        active_phase_start="acquisition", active_phase_end="exit") for name, amount in (deferred or {}).items()}
    grant = CapitalModule(
        scenario_id=dm.id, label="Energy Trust grant", vehicle_type=VehicleType.grant.value,
        stack_position=5, source={"amount": "72000", "auto_size": False},
        active_phase_start="acquisition", active_phase_end="exit")
    p4_grant = CapitalModule(
        scenario_id=dm.id, label=P4_GRANT, vehicle_type=VehicleType.grant.value,
        stack_position=6, source={"amount": "250000", "auto_size": False},
        active_phase_start="acquisition", active_phase_end="exit") if with_p4 else None
    owner = CapitalModule(
        scenario_id=dm.id, label="Owner", vehicle_type=VehicleType.equity.value, stack_position=90,
        source={"auto_size": True, "is_residual": True},
        active_phase_start="acquisition", active_phase_end="exit")
    every = [m for m in (alcoves, tower, p4_senior, carry_back, junior, grant, p4_grant, *later.values(),
                         owner) if m is not None]
    session.add_all(every)
    await session.flush()
    on = {alcoves.id: ("Alcove Hollywood", "Alcove Northwest"), tower.id: ("Tower",),
          junior.id: tuple(projects), grant.id: ("Tower",), owner.id: tuple(projects)}
    if with_p4:
        on.update({p4_senior.id: (P4,), p4_grant.id: (P4,)})
    if contractor:
        # Passing on what P4 does not need: the loan is on every property,
        # all of it on P4 until the engine splits it.
        on[carry_back.id] = (P4, *(n for n in projects if n != P4)) if pass_extra else (P4,)
    on.update({m.id: (name,) for name, m in later.items()})
    for m in every:
        for name in on[m.id]:
            session.add(CapitalModuleProject(
                capital_module_id=m.id, project_id=projects[name].id,
                amount=D(0) if m is carry_back and name != P4 else D(str(m.source.get("amount") or 0)),
                auto_size=bool(m.source.get("auto_size"))))
    await session.flush()
    dm_id = dm.id
    ids = {m.label: m.id for m in every}
    project_ids = {name: p.id for name, p in projects.items()}
    # As Calculate does it: up to five passes, then the waterfall.
    for _ in range(4):
        await compute_cash_flows(dm_id, session)
        await session.commit()
    again = (await compute_cash_flows(dm_id, session)).get("needs_recompute")
    await compute_waterfall(session=session, deal_model_id=dm_id)
    await session.commit()
    session.expire_all()

    names = {v: k for k, v in project_ids.items()}
    labels = {v: k for k, v in ids.items()}
    mods = {label: await session.get(CapitalModule, mid) for label, mid in ids.items()}
    share = {}
    for j in (await session.execute(select(CapitalModuleProject).where(
            CapitalModuleProject.capital_module_id.in_(list(ids.values()))))).scalars():
        share[(labels[j.capital_module_id], names[j.project_id])] = D(str(j.amount))
    uses, rows, items = {}, {}, {}
    for name, pid in project_ids.items():
        uses[name] = {u.label: D(str(u.amount or 0)) for u in (await session.execute(
            select(UseLine).where(UseLine.project_id == pid))).scalars()}
        rows[name] = list((await session.execute(select(CashFlow).where(
            CashFlow.scenario_id == dm_id, CashFlow.project_id == pid).order_by(CashFlow.period))).scalars())
        for i in (await session.execute(select(CashFlowLineItem).where(
                CashFlowLineItem.scenario_id == dm_id, CashFlowLineItem.project_id == pid))).scalars():
            items.setdefault((name, i.label), []).append((i.period, D(str(i.net_amount))))
    yearly = next(o.yearly_cash for o in (await session.execute(select(OperationalOutputs).where(
        OperationalOutputs.scenario_id == dm_id))).scalars() if o.yearly_cash)
    owner_by_period: dict[int, Decimal] = {}
    for w in (await session.execute(select(WaterfallResult).where(
            WaterfallResult.capital_module_id == ids["Owner"]))).scalars():
        owner_by_period[w.period] = owner_by_period.get(w.period, D(0)) + D(str(w.cash_distributed))
    return {"mods": mods, "share": share, "uses": uses, "rows": rows, "items": items, "yearly": yearly,
            "again": again, "owner_by_period": owner_by_period,
            "amount": {label: D(str(m.source.get("amount") or 0)) for label, m in mods.items()}}


ALCOVES, TOWER, JUNIOR = "Senior bonds, the Alcoves", "Senior bonds, the Tower (forward)", "Junior bonds"


def _near(value, target, pct) -> bool:
    return abs(D(str(value)) - D(str(target))) <= D(str(target)) * D(str(pct)) / 100


def _paid(yearly: dict, label: str) -> list[Decimal]:
    return [D(x) for x in next(r for r in yearly["paid"] if r["label"] == label)["by_year"]]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_the_sketchs_sources_and_uses_come_out_of_the_engine(session: AsyncSession) -> None:
    b = await _seed(session)
    amount, uses = b["amount"], b["uses"]

    # Each property earns v6's Year 2 NOI in its own second year, to the dollar.
    for name, p in PROPERTIES.items():
        year_two = sum(D(str(r.noi)) for r in b["rows"][name] if 13 <= r.period <= 24)
        assert abs(year_two - D(p["noi"])) < 3, (name, year_two)

    # The Alcoves' senior bonds: coverage binds at $9.48M; 90% of the price is $9.9M.
    alcoves = b["mods"][ALCOVES].source["sizing_summary"]
    assert alcoves["binding"] == "dscr" and alcoves["test_rate_pct"] == 5.25
    assert _near(amount[ALCOVES], 9_485_000, "0.05") and D(alcoves["ltv"]) == 9_900_000
    assert b["share"][(ALCOVES, "Alcove Hollywood")] + b["share"][(ALCOVES, "Alcove Northwest")] == amount[ALCOVES]

    # The Tower's: 85% of its $5,115,367 cost; coverage would allow about $6.2M.
    tower = b["mods"][TOWER].source["sizing_summary"]
    assert tower["binding"] == "ltv" and abs(amount[TOWER] - D("5115367.46") * D("0.85")) < 1
    assert _near(tower["dscr"], 6_200_000, 1)

    # The junior fills the rest: about $4.0M, about $1.2M of it on the Tower
    # and $2.8M on the Alcoves; the owner puts in nothing; sources meet uses.
    assert _near(amount[JUNIOR], 4_000_000, "2.5") and amount["Owner"] == 0
    assert _near(b["share"][(JUNIOR, "Tower")], 1_250_000, 5)
    alcove_junior = b["share"][(JUNIOR, "Alcove Hollywood")] + b["share"][(JUNIOR, "Alcove Northwest")]
    assert _near(alcove_junior, 2_750_000, 3)
    all_uses = sum(sum(u.values()) for u in uses.values())
    assert abs(sum(amount.values()) - all_uses) < 2
    assert _near(all_uses, 17_900_000, 1)

    # The sketch's cost lines: closing costs, about $250,000 to carry the
    # Tower through its first year, the operating reserve, a year of junior
    # interest raised with the junior bonds.
    closing = sum(v for u in uses.values() for k, v in u.items() if k.endswith("Total Finance Costs"))
    assert _near(closing, 620_000, 1)
    tower = uses["Tower"]
    carried = (tower["Interest Reserve"] + tower[f"{TOWER} \u2014 Fees During Construction"]
               + tower["Operating Deficit Reserve"])
    # (Six months of interest and fees, from the month after closing:
    # FOLLOWUPS 324 ruling 1 took the closing month's $22,646 out.)
    assert _near(carried, 250_000, 6)
    # The lease-up reserve holds what the Tower's lease-up months run short
    # by, loan payments included (bonds issued at closing), to the dollar
    # of what those months then draw.
    short = sum(-D(str(r.net_cash_flow)) for r in b["rows"]["Tower"]
                if str(getattr(r.period_type, "value", r.period_type)) == "lease_up"
                and D(str(r.net_cash_flow)) < 0)
    assert short > 100_000 and _near(tower["Operating Deficit Reserve"], short, "0.5")
    assert sum(u["Operating Reserve"] for u in uses.values()) == 150_000
    fund = sum(u[f"{JUNIOR} \u2014 Reserve Fund"] for u in uses.values())
    assert abs(fund - amount[JUNIOR] * D("0.07")) < 3

    # Bonds are issued in full at closing: every dollar of the costs is put in.
    put_in = D(next(r for r in b["yearly"]["available"] if r["kind"] == "put_in")["total"])
    assert abs(put_in - all_uses) < 3


@pytest.mark.asyncio
@pytest.mark.integration
async def test_the_sketchs_yearly_cash_comes_out_of_the_engine(session: AsyncSession) -> None:
    b = await _seed(session)
    amount, yearly = b["amount"], b["yearly"]

    # Senior interest and fees, interest only: about $726,000 a year.
    scheduled = [-D(x) for x in next(
        r for r in yearly["available"] if r["kind"] == "scheduled_loans")["by_year"]]
    assert _near(scheduled[3], 726_000, "0.1")

    # The junior's first year of interest comes out of the year of interest
    # raised with it (nothing from cash); from year 2 it is paid its full
    # 7% from the leftover cash, on every dollar of it, and nothing of the
    # fund comes back at the sale.
    junior = _paid(yearly, JUNIOR)
    a_year = amount[JUNIOR] * D("0.07")
    assert junior[0] == 0 and abs(junior[1] - a_year) < 3 and abs(junior[3] - a_year) < 3
    assert not [k for k in b["items"] if k[1].endswith("Reserve Fund released")]
    # The sale ends year 10 (FOLLOWUPS 324 ruling 2): its year of interest and par.
    assert len(junior) == 10 and abs(junior[-1] - amount[JUNIOR] - a_year) < 3

    # Leftover cash to the owner: the sketch's $379K, $421K, $507K and
    # $748K in years 2, 3, 5 and 10. (Year 1 differs: see the module note.)
    # Year 10 ends with the sale (FOLLOWUPS 324 ruling 2): its leftover
    # cash is read off its first eleven months, scaled to a year.
    owner = _paid(yearly, "Owner")
    year_ten = sum(b["owner_by_period"].get(p, D(0)) for p in range(109, 120)) * 12 / 11
    assert _near(owner[1], 379_000, 2)
    assert _near(owner[2], 421_000, 1) and _near(owner[4], 507_000, 1) and _near(year_ten, 748_000, 1)
    # (Ten years: 5% over, year 1 now having twelve months of rent.)
    assert _near(sum(owner[:9]) + year_ten, 5_200_000, 5)

    # Coverage on all the debt in year 2: between the sketch's 1.32x and
    # 1.43x. In year 1 the junior's interest is paid by its fund, so only
    # the senior loans' payments are due from the properties.
    rows = {r["kind"]: r for r in yearly["coverage"]["rows"]}
    through = next(r for r in yearly["coverage"]["rows"] if r["label"] == f"Through {JUNIOR}")
    assert D("1.32") <= D(through["by_year"][1]) <= D("1.43")
    assert through["due_by_year"][0] == rows["scheduled"]["due_by_year"][0]

    # The Tower converts when lease-up ends and passes the permanent
    # lender's test; the letter of credit fee is charged only until then.
    stabilized = next(r.period for r in b["rows"]["Tower"]
                      if str(getattr(r.period_type, "value", r.period_type)) == "stabilized")
    result = b["mods"][TOWER].source["conversion_result"]
    # (Loan month 0 is the month after closing, FOLLOWUPS 324 ruling 1.)
    assert result["loan_month"] + 1 == stabilized == 13 and result["passes"] is True
    lc = sorted(p for p, _a in b["items"][("Tower", f"{TOWER} \u2014 Construction letter of credit")])
    assert lc == list(range(7, 13))

    # The lender's limits across the Alcoves' loans hold.
    stack = b["mods"][ALCOVES].source["stack_test_result"]
    assert stack["taxable_ok"] and stack["dscr_ok"] and stack["passes"]

    # Every loan is repaid in full at the sale.
    for label in (ALCOVES, TOWER):
        assert abs(_paid(yearly, label)[-1] - amount[label]) < 2


@pytest.mark.asyncio
@pytest.mark.integration
async def test_the_towers_lease_up_rent_stays_with_the_deal(session: AsyncSession) -> None:
    """The sketch's wording: the Tower's whole first year of interest paid
    from the budget, lease-up included. Bonds take no paydown from lease-up
    rent, so that rent stays in the cash flow (an ordinary construction
    loan's is swept to principal)."""
    b = await _seed(session, budget_interest_until="operation_stabilized")
    uses, yearly = b["uses"], b["yearly"]

    # A year of the Tower's interest and fees is in its budget: twelve
    # months from the month after closing (FOLLOWUPS 324 ruling 1).
    in_budget = uses["Tower"]["Interest Reserve"] + uses["Tower"][f"{TOWER} \u2014 Fees During Construction"]
    a_year = b["amount"][TOWER] * (D("0.045") + D("0.0175"))
    assert abs(in_budget - a_year) < 2 and _near(in_budget, 272_000, 1)
    assert _near(b["amount"][JUNIOR], 4_130_000, 1)

    # No rent is swept away, and the Tower pays nothing on its loan in year 1.
    assert not [k for k in b["items"] if "Sweep" in k[1]]
    lease_up = [r for r in b["rows"]["Tower"]
                if str(getattr(r.period_type, "value", r.period_type)) == "lease_up"]
    assert lease_up and all(D(str(r.net_cash_flow)) == D(str(r.noi)) for r in lease_up[1:])
    assert sum(max(D(str(r.noi)), D(0)) for r in lease_up) > 90_000   # what a sweep would have taken

    # Every dollar of the costs is put in; nothing is left undrawn.
    all_uses = sum(sum(u.values()) for u in uses.values())
    put_in = D(next(r for r in yearly["available"] if r["kind"] == "put_in")["total"])
    assert abs(put_in - all_uses) < 3




@pytest.mark.asyncio
@pytest.mark.integration
async def test_the_fourth_building_joins_the_same_issue(session: AsyncSession) -> None:
    """`12-cdco-v6-plus-p4.md`: the 68-unit new building added to the three,
    on a second forward commitment, under the same junior bonds."""
    b = await _seed(session, with_p4=True)
    amount, uses, yearly = b["amount"], b["uses"], b["yearly"]

    # P4 earns the rev24 page's NOI: Year 3 to the dollar, Year 2 (six months
    # of lease-up) within half a percent of its $610,747.
    by_year = [sum(D(str(r.noi)) for r in b["rows"][P4] if y * 12 < r.period <= y * 12 + 12) for y in range(3)]
    assert by_year[0] == 0 and _near(by_year[1], 610_747, "0.5")
    assert abs(by_year[2] - D(P4_PROPERTY["noi"])) < 3

    # Its senior bonds: 80% of the finished value binds at about $9.9M;
    # coverage would allow about $10.05M. The other two are as before.
    sizing = b["mods"][P4_SENIOR].source["sizing_summary"]
    assert sizing["binding"] == "ltv" and sizing["value_basis"] == "appraised"
    assert _near(amount[P4_SENIOR], 9_900_000, "0.5") and _near(sizing["dscr"], 10_050_000, "0.5")
    assert _near(amount[ALCOVES], 9_485_000, "0.05")
    assert abs(amount[TOWER] - D("5115367.46") * D("0.85")) < 1
    assert _near(amount[ALCOVES] + amount[TOWER] + amount[P4_SENIOR], 23_700_000, "0.5")

    # The junior doubles to a little over the sketch's $8.05M, a little
    # over $4.0M of it for P4 alone (the lease-up reserve the sketch does
    # not budget); the owner puts in nothing; all sources about $32.1M.
    assert _near(amount[JUNIOR], 8_050_000, 4) and amount["Owner"] == 0
    assert _near(b["share"][(JUNIOR, P4)], 4_000_000, 7)
    all_uses = sum(sum(u.values()) for u in uses.values())
    assert abs(sum(amount.values()) - all_uses) < 2
    assert _near(all_uses, 32_100_000, 1)

    # The sketch's cost lines: closing costs, P4's interest and fees while
    # it is built, the operating reserve, a year of junior interest.
    closing = sum(v for u in uses.values() for k, v in u.items() if k.endswith("Total Finance Costs"))
    assert _near(closing, 1_070_000, 1)
    p4 = uses[P4]
    assert _near(p4["Interest Reserve"] + p4[f"{P4_SENIOR} \u2014 Fees During Construction"], 600_000, 12)
    assert sum(u["Operating Reserve"] for u in uses.values()) == 250_000
    fund = sum(u[f"{JUNIOR} \u2014 Reserve Fund"] for u in uses.values())
    assert _near(fund, 565_000, 4) and abs(fund - amount[JUNIOR] * D("0.07")) < 4

    # Leftover cash to the owner: the sketch's $506K in year 3 and about
    # $6.5M over ten years; coverage on all the debt in year 3 is its 1.28x.
    # (Ten years 4% over since FOLLOWUPS 324: see the module note.)
    owner = _paid(yearly, "Owner")
    assert _near(owner[2], 506_000, 3) and _near(sum(owner[:10]), 6_500_000, 4)
    through = next(r for r in yearly["coverage"]["rows"] if r["label"] == f"Through {JUNIOR}")
    assert D("1.26") <= D(through["by_year"][2]) <= D("1.29")

    # Year 2 is the thin year, as the sketch says (P4 is leasing up while
    # its senior interest and the whole junior interest are being paid):
    # coverage on all the debt is about 1.05x. The months P4 runs short are
    # drawn from its lease-up reserve, which is in the budget for exactly
    # that (the sketch takes them out of the other properties' cash): what
    # those months do not use is held and handed back at the end.
    assert D(through["by_year"][1]) < D("1.10") and through["lowest_year"] == 2
    put_in = [D(x) for x in next(r for r in yearly["available"] if r["kind"] == "put_in")["by_year"]]
    unused = sum(a for k, v in b["items"].items()
                 if k == (P4, "Operating Deficit Reserve \u2014 unused part held") for _p, a in v)
    assert D("150000") < put_in[1] < D("175000")
    assert abs(put_in[1] - (p4["Operating Deficit Reserve"] - unused)) < 3
    assert unused < p4["Operating Deficit Reserve"] * D("0.02")
    assert abs(sum(put_in) - all_uses) < 3

    # P4 converts when its lease-up ends and passes the permanent lender's test.
    result = b["mods"][P4_SENIOR].source["conversion_result"]
    assert result["loan_month"] + 1 == 19 and result["passes"] is True


@pytest.mark.asyncio
@pytest.mark.integration
async def test_the_contractor_variant(session: AsyncSession) -> None:
    """`12-cdco-v6-plus-p4.md`, "Variant Stephen described (2026-12-16)": the
    seller of the P4 sites takes $3.4M of junior bonds for them in place of
    cash, and CDC of Oregon takes $1.0M of its fees at closing and the other
    $1,124,200 later, out of leftover cash. Read against the same four
    buildings with every fee paid at closing."""
    base = await _seed(session, with_p4=True)
    b = await _seed(session, with_p4=True, contractor=True, deferred=DEFERRED_FEES)
    amount, uses, yearly = b["amount"], b["uses"], b["yearly"]
    deferred = sum(D(v) for v in DEFERRED_FEES.values())
    seven = D("0.07")

    # The fees: $2,124,200 in the costs, $1,124,200 of it deferred, $1.0M in cash.
    fees = sum(v for u in uses.values() for k, v in u.items() if k.startswith("Developer fee"))
    later = sum(v for k, v in amount.items() if k.startswith(DEFERRED))
    assert fees == 2_124_200 and later == deferred == 1_124_200 and fees - later == 1_000_000

    # The senior bonds are the ones the four buildings had: about $23.7M.
    for label in (ALCOVES, TOWER, P4_SENIOR):
        assert amount[label] == base["amount"][label]
    assert b["mods"][P4_SENIOR].source["sizing_summary"]["binding"] == "ltv"
    assert _near(amount[ALCOVES] + amount[TOWER] + amount[P4_SENIOR], 23_700_000, "0.5")

    # The junior: the contractor's $3.4M, all of it on P4, and the rest
    # still to be found. Together they are smaller than before by the
    # deferred fee and the year of interest that no longer has to be raised
    # on it (the sketch: $8.05M down to $6.85M, $3.45M of it to be found).
    assert amount[CONTRACTOR] == 3_400_000 == b["share"][(CONTRACTOR, P4)]
    junior = amount[CONTRACTOR] + amount[JUNIOR]
    assert abs((base["amount"][JUNIOR] - junior) - deferred / (1 - seven)) < 25
    assert _near(junior, 6_850_000, 5) and _near(amount[JUNIOR], 3_450_000, 9)
    assert amount["Owner"] == 0
    all_uses = sum(sum(u.values()) for u in uses.values())
    assert abs(sum(amount.values()) - all_uses) < 2

    # A year of interest is raised with both juniors and pays their first
    # year; from year 2 they are paid from leftover cash: about $479,000 a
    # year in the sketch, $238,000 of it the contractor's.
    funds = {k: v for u in uses.values() for k, v in u.items() if k.endswith("Reserve Fund")}
    assert funds[f"{CONTRACTOR} \u2014 Reserve Fund"] == 238_000
    fund = sum(v for u in uses.values() for k, v in u.items() if k.endswith("Reserve Fund"))
    assert abs(fund - junior * seven) < 4 and _near(fund, 479_000, 5)
    his, others = _paid(yearly, CONTRACTOR), _paid(yearly, JUNIOR)
    assert his[0] == others[0] == 0
    for year in range(1, 9):   # year 10 ends with the first sale (FOLLOWUPS 324 ruling 2)
        assert abs(his[year] - 238_000) < 1 and abs(his[year] + others[year] - fund) < 4

    # The deferred fee comes back out of what is left after the juniors'
    # interest, ahead of the owner: all of it inside the first three years.
    fee_back, owner = _paid(yearly, "Deferred developer fee"), _paid(yearly, "Owner")
    assert abs(sum(fee_back) - deferred) <= 1 and sum(fee_back[3:]) == 0   # three whole-dollar years
    assert owner[0] == owner[1] == 0 and owner[2] > 0

    # Leftover cash to CDC of Oregon (the fee coming back and the owner's
    # cash: one pocket). Each year from year 2 it is higher than with every
    # fee paid at closing by the interest saved on the smaller junior; the
    # sketch has $591K in year 3 and about $7.2M over ten years.
    ours = [f + o for f, o in zip(fee_back, owner)]
    before = _paid(base["yearly"], "Owner")
    saved = (base["amount"][JUNIOR] - junior) * seven
    assert _near(saved, 85_000, 1)
    for year in range(1, 9):
        assert _near(ours[year] - before[year], saved, 1)
    # (Ten years 4% over since FOLLOWUPS 324: see the module note.)
    assert _near(ours[2], 591_000, 3) and _near(sum(ours[:10]), 7_200_000, 4)

    # Coverage on all the debt in year 3: the sketch's 1.34x (1.28x before).
    through = D(next(r for r in yearly["coverage"]["rows"]
                     if r["label"] == f"Through {CONTRACTOR}")["by_year"][2])
    assert D("1.32") <= through <= D("1.35")

    # The tax warnings: a deferred fee is a cost left unpaid, not money, so
    # the only other money to pay closing costs over the 2% is the grants.
    result = b["mods"][ALCOVES].source["tax_check_result"]
    assert D(result["other_money"]) == 322_000
    costs = next(c for c in result["checks"] if c["key"] == "issuance_costs")
    assert costs["ok"] is False and D(costs["over"]) > 322_000


@pytest.mark.asyncio
@pytest.mark.integration
async def test_what_p4_does_not_need_is_passed_to_the_other_buildings(session: AsyncSession) -> None:
    """The contractor variant with the whole $1,124,200 deferred on P4: P4
    then has more typed money than it needs. Left as it is (the default)
    the site trims P4's own senior bonds. Marked to pass on what P4 does
    not need (`source.pass_extra`), P4's senior stays at what its lender
    allows and the rest of the contractor's $3.4M goes to the other
    buildings, where it cuts the junior still to be found: the sketch's
    "the contractor's money would spill over to the rest of the deal"."""
    kept = await _seed(session, with_p4=True, contractor=True, deferred={P4: "1124200"})
    was = dict(kept["mods"][P4_SENIOR].source["sizing_summary"])
    b = await _seed(session, with_p4=True, contractor=True, deferred={P4: "1124200"}, pass_extra=True)
    now = dict(b["mods"][P4_SENIOR].source["sizing_summary"])
    parts = {p["name"]: D(p["amount"]) for p in b["mods"][CONTRACTOR].source["issue_summary"]["properties"]}
    limit = D(now["ltv"])

    # The default: all $3.4M stays on P4, whose senior comes out smaller
    # than its lender allows; the other buildings' junior is untouched.
    assert was["binding"] == "gap_fill" and kept["amount"][P4_SENIOR] < limit - 300_000
    assert kept["share"][(CONTRACTOR, P4)] == 3_400_000
    assert not [k for k in kept["share"] if k[0] == CONTRACTOR and k[1] != P4]

    # Passing on: P4's senior is back at 80% of its value, and P4 keeps
    # only what it still needs of the contractor's bonds.
    amount, share = b["amount"], b["share"]
    assert now["binding"] == "ltv"
    assert amount[P4_SENIOR] == limit and amount[CONTRACTOR] == 3_400_000
    at_home = share[(CONTRACTOR, P4)]
    passed = share[(CONTRACTOR, "Alcove Hollywood")]
    assert at_home + passed == 3_400_000 and D("300000") < passed < D("450000")
    assert share[(CONTRACTOR, "Alcove Northwest")] == 0 == share[(CONTRACTOR, "Tower")]
    assert share[(JUNIOR, P4)] == 0

    # What was passed comes off the junior still to be found, dollar for
    # dollar, on the building that received it.
    assert abs((kept["amount"][JUNIOR] - amount[JUNIOR]) - passed) < 2
    assert abs((kept["share"][(JUNIOR, "Alcove Hollywood")] - share[(JUNIOR, "Alcove Hollywood")]) - passed) < 2
    for name in ("Alcove Northwest", "Tower"):
        assert share[(JUNIOR, name)] == kept["share"][(JUNIOR, name)]

    # Every building's money still equals its costs, the loan's own
    # interest fund follows each part, and five passes settle it.
    for name, u in b["uses"].items():
        assert abs(sum(v for k, v in share.items() if k[1] == name) - sum(u.values())) < 2, name
    fund = f"{CONTRACTOR} \u2014 Reserve Fund"
    assert abs(b["uses"]["Alcove Hollywood"][fund] - passed * D("0.07")) < 1
    assert abs(b["uses"][P4][fund] - at_home * D("0.07")) < 1
    assert not b["again"]

    # The drawer and the export read each property's part off the loan.
    assert parts[P4] == at_home and parts["Alcove Hollywood"] == passed

    # The deal comes out as it does with the deferred fee spread over the
    # four buildings (the variant above): the same junior in all.
    spread = await _seed(session, with_p4=True, contractor=True, deferred=DEFERRED_FEES)
    assert abs(amount[JUNIOR] - spread["amount"][JUNIOR]) < 3
    for ours, theirs in zip(_paid(b["yearly"], "Owner"), _paid(spread["yearly"], "Owner")):
        assert abs(ours - theirs) < 3


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_loan_larger_than_every_building_needs_leaves_the_rest_at_home(session: AsyncSession) -> None:
    """$8M carried where the four buildings need about $7.1M of junior
    money between them: each of the others takes what it needs, next to
    nothing is left for the gap-filling junior to raise, and the rest stays
    on P4 (whose own senior comes out smaller, as it would without the
    setting). The property named is not one of the deal's: the loan starts
    from the property holding the most of it.

    "Next to nothing": a building given exactly what it needs has a senior
    loan sitting right at its lender's limit, and where the site's sizing
    of a loan against the gap is approximate (a building with
    construction-period costs: the Tower, P4) that loan can come out a
    little under the limit, with the gap-filling junior making it up
    (about $30,000 here, under 1% of what it raised before)."""
    kept = await _seed(session, with_p4=True, contractor=True, deferred={P4: "1124200"})
    b = await _seed(session, with_p4=True, contractor=True, deferred={P4: "1124200"},
                    pass_extra="not-a-property", carried="8000000")
    binding = b["mods"][P4_SENIOR].source["sizing_summary"]["binding"]
    amount, share = b["amount"], b["share"]
    for name in ("Alcove Hollywood", "Alcove Northwest"):
        assert abs(share[(CONTRACTOR, name)] - kept["share"][(JUNIOR, name)]) < 2
        assert share[(JUNIOR, name)] == 0
    tower = kept["share"][(JUNIOR, "Tower")]
    assert _near(share[(CONTRACTOR, "Tower")], tower, "0.5") and share[(JUNIOR, "Tower")] < tower * D("0.03")
    assert amount[JUNIOR] < kept["amount"][JUNIOR] * D("0.01") and amount[CONTRACTOR] == 8_000_000
    assert sum(v for k, v in share.items() if k[0] == CONTRACTOR) == 8_000_000
    assert share[(CONTRACTOR, P4)] > 3_900_000
    assert binding == "gap_fill" and amount[P4_SENIOR] < kept["amount"][P4_SENIOR]
    for name, u in b["uses"].items():
        assert abs(sum(v for k, v in share.items() if k[1] == name) - sum(u.values())) < 2, name


@pytest.mark.asyncio
@pytest.mark.integration
async def test_without_the_bond_mark_the_lease_up_reserve_is_as_it_always_was(session: AsyncSession) -> None:
    """The same deal with no loan marked as issued in full at closing: the
    lease-up reserve holds operating costs only, nothing is set aside or
    held, and the months the Tower runs short draw on money not yet drawn."""
    b = await _seed(session, issued_at_closing=False)
    tower = b["uses"]["Tower"]
    # (Its costs are entered 0.25% higher since FOLLOWUPS 324 ruling 4, so
    # that v6's year 2 still comes out: month 1 is today's level.)
    assert _near(tower["Operating Deficit Reserve"], 32_185, "0.1")
    assert not [k for k in b["items"] if "set aside" in k[1] or "held" in k[1] or "handed back" in k[1]]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_the_tax_warnings_on_the_four_building_deal(session: AsyncSession) -> None:
    """The tax rules bond counsel will test, as warnings on the deal's first
    tax-exempt loan (app/engines/tax_checks.py). The sketch makes every bond
    tax exempt, with 4.5% of the senior bonds in closing costs: more than the
    2% tax-exempt bonds may pay, with only the two grants to pay the rest."""
    b = await _seed(session, with_p4=True)
    amount, uses = b["amount"], b["uses"]
    result = b["mods"][ALCOVES].source["tax_check_result"]
    assert all("tax_check_result" not in b["mods"][label].source for label in (TOWER, P4_SENIOR, JUNIOR))

    bonds = amount[ALCOVES] + amount[TOWER] + amount[P4_SENIOR] + amount[JUNIOR]
    closing = sum(v for u in uses.values() for k, v in u.items() if k.endswith("Total Finance Costs"))
    assert D(result["tax_exempt_proceeds"]) == bonds and D(result["other_money"]) == 322_000
    checks = {c["key"]: c for c in result["checks"]}

    costs = checks["issuance_costs"]
    assert abs(D(costs["amount"]) - closing) < 2 and costs["ok"] is False
    assert abs(D(costs["over"]) - (closing - bonds * D("0.02"))) < 2 and D(costs["over"]) > 322_000
    assert checks["good_use"]["ok"] is True                      # 3.3% of the bonds, inside 5%

    # The Tower and P4 are rebuilt or new; the two Alcoves are bought as
    # they stand, and the deal does not show homes set aside in them.
    by = {p["property"]: p for p in result["properties"]}
    assert by["Tower"]["basis"] == "substantial_rehabilitation" and by[P4]["ok"] is True
    assert by["Alcove Hollywood"]["ok"] is False and by["Alcove Northwest"]["ok"] is False
    assert checks["residential_rental"]["ok"] is False
    assert "earnings" not in checks and result["warnings"] == 2 and result["passes"] is False
