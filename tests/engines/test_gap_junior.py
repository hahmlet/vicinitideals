"""A junior loan that fills the gap, and loans sized as a percent of the
purchase price (FOLLOWUPS 285).

The shape of a bond deal built with no typing: the senior loan is sized by
its lender's tests, the middle pieces are a set percent of the price, and one
junior loan paid from leftover cash takes what the costs still need. Sources
equal uses and the owner puts in nothing.
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import compute_cash_flows
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal
PRICE = D("2500000")
POOL = {"share_pct": 75, "share_of": "pool"}


def _debt(dm_id, label, pos, **source):
    return CapitalModule(
        scenario_id=dm_id, label=label, vehicle_type=VehicleType.debt.value,
        stack_position=pos,
        source={"interest_rate_pct": 6.0, "amort_term_years": 30, "hold_term_years": 10, **source},
        carry={"carry_type": "pi", "amort_term_years": 30},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale", "vehicle": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )


async def _seed(session: AsyncSession, *, senior: dict, others: list[CapitalModule] | None = None,
                make_others=None, price: Decimal = PRICE) -> dict:
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Gap junior")
    dm, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == dm.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    inputs.debt_sizing_mode = "dual_constraint"
    # Costs as lines only (as a deal built in the app has them), so the first
    # compute's NOI is the NOI every later one sees.
    inputs.opex_per_unit_annual = D("0")
    inputs.mgmt_fee_pct = D("0")
    inputs.property_tax_annual = D("0")
    inputs.insurance_annual = D("0")
    inputs.capex_reserve_per_unit_annual = D("0")
    loans = [_debt(dm.id, "Senior", 1, **senior), *(make_others(dm.id) if make_others else [])]
    equity = CapitalModule(
        scenario_id=dm.id, label="Owner", vehicle_type=VehicleType.equity.value,
        stack_position=90, source={"auto_size": True, "is_residual": True},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    session.add_all([*loans, equity])
    session.add(UseLine(project_id=project.id, label="Purchase", amount=price,
                        phase="acquisition", cost_category="acquisition"))
    await session.flush()
    for m in [*loans, equity]:
        auto = bool(m.source.get("auto_size"))
        session.add(CapitalModuleProject(
            capital_module_id=m.id, project_id=project.id,
            amount=D(str(m.source.get("amount") or 0)), auto_size=auto))
    await session.flush()
    dm_id, project_id = dm.id, project.id
    ids = {m.label: m.id for m in [*loans, equity]}

    async def read() -> dict:
        session.expire_all()
        mods = {label: await session.get(CapitalModule, i) for label, i in ids.items()}
        uses = (await session.execute(
            select(UseLine).where(UseLine.project_id == project_id)
        )).scalars().all()
        return {
            "amount": {k: D(str(m.source.get("amount") or 0)) for k, m in mods.items()},
            "source": {k: dict(m.source) for k, m in mods.items()},
            "uses": {u.label: D(str(u.amount)) for u in uses},
        }

    await compute_cash_flows(dm_id, session)
    await session.commit()
    first = await read()
    await compute_cash_flows(dm_id, session)
    await session.commit()
    return {"first": first, "second": await read()}


def _bond_stack(dm_id):
    return [
        # A middle piece set as a percent of the price, in $5,000 pieces.
        _debt(dm_id, "Mezzanine", 2, auto_size=False, amount_pct_of_price=15.25,
              par_round_to=5000, finance_cost_pct=0,
              leftover_cash={**POOL, "pays": "interest"}),
        # The piece that fills the gap.
        _debt(dm_id, "Sponsor piece", 3, auto_size=True, leftover_cash=dict(POOL)),
    ]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_senior_by_its_tests_middle_by_percent_junior_fills_the_gap(
    session: AsyncSession,
) -> None:
    got = await _seed(
        session, senior={"auto_size": True, "dscr_min": 1.25, "ltv_pct": 65},
        make_others=_bond_stack,
    )
    for run in (got["first"], got["second"]):       # stable from one compute to the next
        amount, uses = run["amount"], run["uses"]
        # The senior loan is held down by its lender's tests, not by the gap.
        assert run["source"]["Senior"]["binding_constraint"] in ("dscr", "ltv")
        assert D("0") < amount["Senior"] < PRICE * D("0.7")
        # 15.25% of $2,500,000 = $381,250, rounded down to a $5,000 piece.
        assert amount["Mezzanine"] == D("380000")
        # The sponsor piece takes exactly what is left; the owner puts in nothing.
        total_uses = sum(uses.values(), D("0"))
        assert amount["Sponsor piece"] > 0
        assert abs(amount["Senior"] + amount["Mezzanine"] + amount["Sponsor piece"]
                   - total_uses) < D("1")
        assert amount["Owner"] == 0
        assert run["source"]["Sponsor piece"]["binding_constraint"] == "gap_fill"
        # The gap piece carries no finance-cost, discount or interest Use of its own.
        assert not [label for label in uses if label.startswith("Sponsor piece")]
        assert "Capitalized Construction Interest" not in uses
    for label in ("Mezzanine", "Owner"):
        assert got["second"]["amount"][label] == got["first"]["amount"][label]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_the_gap_piece_is_zero_when_the_costs_are_already_covered(
    session: AsyncSession,
) -> None:
    def stack(dm_id):
        return [
            _debt(dm_id, "Sponsor piece", 3, auto_size=True, leftover_cash=dict(POOL)),
            _debt(dm_id, "Second gap piece", 4, auto_size=True, leftover_cash=dict(POOL)),
        ]

    # A senior loan with no test to hold it down fills the whole gap itself.
    got = await _seed(session, senior={"auto_size": True, "dscr_min": 0.01, "ltv_pct": 500},
                      make_others=stack)
    amount = got["second"]["amount"]
    assert amount["Sponsor piece"] == 0 and amount["Second gap piece"] == 0
    assert amount["Owner"] == 0
    assert abs(amount["Senior"] - sum(got["second"]["uses"].values(), D("0"))) < D("1")
    assert got["second"]["source"]["Senior"]["binding_constraint"] == "gap_fill"

    # Held down, the first gap piece in lien order takes it all; the second none.
    got = await _seed(session, senior={"auto_size": True, "dscr_min": 1.25, "ltv_pct": 65},
                      make_others=stack)
    amount = got["second"]["amount"]
    assert amount["Sponsor piece"] > 0 and amount["Second gap piece"] == 0
    assert amount["Owner"] == 0


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_percent_of_price_follows_the_price_and_only_fixed_loans(
    session: AsyncSession,
) -> None:
    def stack(dm_id):
        return [
            _debt(dm_id, "Ten percent", 2, auto_size=False, amount="1", amount_pct_of_price=10,
                  finance_cost_pct=0),
            _debt(dm_id, "Plain fixed", 3, auto_size=False, amount="50000", finance_cost_pct=0),
        ]

    got = await _seed(session, senior={"auto_size": True, "amount_pct_of_price": 10},
                      make_others=stack, price=D("1234567"))
    amount = got["second"]["amount"]
    assert amount["Ten percent"] == D("123456.70")      # replaces the typed $1
    assert amount["Plain fixed"] == D("50000")          # no setting: untouched
    # On an engine-sized loan the setting is ignored: the sizer decides.
    assert amount["Senior"] != D("123456.70")
