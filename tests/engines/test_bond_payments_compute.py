"""Full compute with custom payment terms + issue price (FOLLOWUPS 250 slice A).

A bond-style permanent loan — semi-annual interest, annual principal rounded
to $5,000, two interest-only years, sold at 94 — run through
``compute_cash_flows``. Checks the engine end to end: monthly set-asides that
add up to the bond year's payments, an Original Issue Discount Use, Sources =
Uses, DSCR on annual debt service, and a second compute that changes nothing.
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import (
    OID_LABEL_SUFFIX,
    OIP_LABEL_SUFFIX,
    _custom_ds_factor,
    _loan_start_abs_month,
    compute_cash_flows,
)
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.cashflow import CashFlow, OperationalOutputs
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

pytestmark = [pytest.mark.asyncio, pytest.mark.integration]

D = Decimal


async def _seed(session: AsyncSession, *, payments: dict | None, price: float | None):
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Bond payments")
    deal_model, inputs, _stream, _opex = await seed_deal_model_with_financials(
        session, opp, user
    )
    project = (
        await session.execute(select(Project).where(Project.scenario_id == deal_model.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]

    carry: dict = {
        "schedule": [
            {"label": "IO", "carry_type": "io_only",
             "duration": {"type": "months", "months": 24}, "rate_pct": 6.0},
            {"label": "PI", "carry_type": "pi", "duration": {"type": "remainder"},
             "rate_pct": 6.0, "amort_term_years": 30},
        ]
    }
    if payments is not None:
        carry["payments"] = payments
    source = {
        "amount": "1500000", "interest_rate_pct": 6.0, "amort_term_years": 30,
        "hold_term_years": 30, "auto_size": True, "binding_constraint": "gap_fill",
    }
    if price is not None:
        source["issue_price_pct"] = price
    bond = CapitalModule(
        scenario_id=deal_model.id, label="Bond", vehicle_type=VehicleType.debt.value,
        stack_position=1, source=source, carry=carry,
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    session.add(bond)
    session.add(UseLine(project_id=project.id, label="Land Acquisition",
                        amount=D("1500000"), phase="acquisition", cost_category="hard"))
    await session.flush()
    session.add(CapitalModuleProject(capital_module_id=bond.id, project_id=project.id,
                                     amount=D("1500000")))
    await session.flush()
    return deal_model, project, bond


async def _uses(session, project_id) -> list[UseLine]:
    return list((await session.execute(
        select(UseLine).where(UseLine.project_id == project_id)
    )).scalars().all())


async def _rows(session, deal_id) -> list[CashFlow]:
    return list((await session.execute(
        select(CashFlow).where(CashFlow.scenario_id == deal_id).order_by(CashFlow.period)
    )).scalars().all())


_BOND_PAYMENTS = {"interest_every_months": 6, "principal_every_months": 12,
                  "principal_round_to": 5000}


async def test_bond_calendar_oid_and_sources_equal_uses(session: AsyncSession) -> None:
    deal_model, project, bond = await _seed(session, payments=_BOND_PAYMENTS, price=94)
    deal_id, project_id, bond_id = deal_model.id, project.id, bond.id

    await compute_cash_flows(deal_id, session)
    await session.commit()
    session.expire_all()

    bond = await session.get(CapitalModule, bond_id)
    par = D(str(bond.source["amount"]))
    assert par > 0

    # Original Issue Discount Use = par × 6%, one row, funded by the bond.
    uses = await _uses(session, project_id)
    oid_rows = [u for u in uses if (u.label or "").endswith(OID_LABEL_SUFFIX)]
    assert len(oid_rows) == 1
    assert oid_rows[0].source_capital_module_id == bond_id
    assert abs(D(str(oid_rows[0].amount)) - par * D("0.06")) < D("1")

    # Sources = Uses (gap-fill folds the discount into the divisor).
    uses_total = sum((D(str(u.amount)) for u in uses if (u.phase or "") != "exit"), D("0"))
    src_total = sum(
        (D(str(s.amount)) for s in (await session.execute(
            select(CapitalModuleProject).where(CapitalModuleProject.project_id == project_id)
        )).scalars().all()),
        D("0"),
    )
    assert abs(uses_total - src_total) <= D("2"), (uses_total, src_total)

    # The cash flow books the monthly set-aside toward each bond payment
    # (bond-fund deposits): DS in every month after the loan starts, and a
    # bond year's set-asides add up to that year's payments.
    rows = await _rows(session, deal_id)
    paying = [r.period for r in rows if D(str(r.debt_service or 0)) > 0]
    assert paying, "bond must pay debt service"
    gaps = {b - a for a, b in zip(paying, paying[1:])}
    assert gaps == {1}, gaps
    io_year = sum((D(str(r.debt_service)) for r in rows[paying[0]:paying[0] + 12]), D("0"))
    assert abs(io_year - par * D("0.06")) < D("1"), (io_year, par * D("0.06"))

    # DSCR is on annual debt service (largest year), not one coupon × 12.
    outputs = (await session.execute(
        select(OperationalOutputs).where(OperationalOutputs.scenario_id == deal_id)
    )).scalars().first()
    factor = _custom_ds_factor(bond)
    assert outputs is not None and outputs.dscr and outputs.noi_stabilized
    annual_ds = par * factor * 12
    implied = D(str(outputs.noi_stabilized)) / D(str(outputs.dscr))
    assert abs(implied - annual_ds) / annual_ds < D("0.02"), (implied, annual_ds)

    # Second compute: nothing moves, no duplicate OID row.
    await compute_cash_flows(deal_id, session)
    await session.commit()
    session.expire_all()
    bond2 = await session.get(CapitalModule, bond_id)
    assert D(str(bond2.source["amount"])) == par
    uses2 = await _uses(session, project_id)
    assert len([u for u in uses2 if (u.label or "").endswith(OID_LABEL_SUFFIX)]) == 1


async def test_price_back_to_par_removes_oid_row(session: AsyncSession) -> None:
    deal_model, project, bond = await _seed(session, payments=_BOND_PAYMENTS, price=94)
    deal_id, project_id, bond_id = deal_model.id, project.id, bond.id
    await compute_cash_flows(deal_id, session)
    await session.commit()
    session.expire_all()

    bond = await session.get(CapitalModule, bond_id)
    src = dict(bond.source)
    src["issue_price_pct"] = None
    bond.source = src
    await session.commit()
    await compute_cash_flows(deal_id, session)
    await session.commit()
    session.expire_all()
    uses = await _uses(session, project_id)
    assert not [u for u in uses if (u.label or "").endswith(OID_LABEL_SUFFIX)]


async def _sources_total(session, project_id) -> D:
    return sum(
        (D(str(s.amount)) for s in (await session.execute(
            select(CapitalModuleProject).where(CapitalModuleProject.project_id == project_id)
        )).scalars().all()),
        D("0"),
    )


async def test_premium_reduces_what_must_be_raised(session: AsyncSession) -> None:
    """Sold above face value (FOLLOWUPS 250 leftover 1): the premium is a
    negative "Original Issue Premium" Use, the bond is sized smaller than at
    par, and Sources = Uses with the bond at par."""
    dm_par, _proj_par, bond_par = await _seed(session, payments=_BOND_PAYMENTS, price=None)
    dm_par_id, bond_par_id = dm_par.id, bond_par.id
    await compute_cash_flows(dm_par_id, session)
    await session.commit()
    session.expire_all()
    par_at_100 = D(str((await session.get(CapitalModule, bond_par_id)).source["amount"]))

    deal_model, project, bond = await _seed(session, payments=_BOND_PAYMENTS, price=104)
    deal_id, project_id, bond_id = deal_model.id, project.id, bond.id
    await compute_cash_flows(deal_id, session)
    await session.commit()
    session.expire_all()

    bond = await session.get(CapitalModule, bond_id)
    par = D(str(bond.source["amount"]))
    assert D("0") < par < par_at_100, (par, par_at_100)

    uses = await _uses(session, project_id)
    assert not [u for u in uses if (u.label or "").endswith(OID_LABEL_SUFFIX)]
    prem = [u for u in uses if (u.label or "").endswith(OIP_LABEL_SUFFIX)]
    assert len(prem) == 1
    assert prem[0].source_capital_module_id == bond_id
    assert abs(D(str(prem[0].amount)) + par * D("0.04")) < D("1"), prem[0].amount

    uses_total = sum((D(str(u.amount)) for u in uses if (u.phase or "") != "exit"), D("0"))
    src_total = await _sources_total(session, project_id)
    assert abs(uses_total - src_total) <= D("2"), (uses_total, src_total)
    # Cash raised: par x 1.04 covers the same costs the at-par bond covered,
    # less its own finance costs, which scale with par.
    assert par * D("1.04") < par_at_100

    # Second compute: nothing moves, still one row; back to a discount flips it.
    await compute_cash_flows(deal_id, session)
    await session.commit()
    session.expire_all()
    bond = await session.get(CapitalModule, bond_id)
    assert D(str(bond.source["amount"])) == par
    src = dict(bond.source)
    src["issue_price_pct"] = 94
    bond.source = src
    await session.commit()
    await compute_cash_flows(deal_id, session)
    await session.commit()
    session.expire_all()
    uses = await _uses(session, project_id)
    assert not [u for u in uses if (u.label or "").endswith(OIP_LABEL_SUFFIX)]
    assert len([u for u in uses if (u.label or "").endswith(OID_LABEL_SUFFIX)]) == 1


async def test_issue_price_reads_premium_and_caps() -> None:
    from types import SimpleNamespace

    from app.engines.cashflow import _resolve_oid_rate

    def rate(v):
        return _resolve_oid_rate(SimpleNamespace(source={"issue_price_pct": v}))

    assert rate(94) == D("0.06")
    assert rate(104) == D("-0.04")
    assert rate(100) == D("0")
    assert rate(None) == D("0")
    assert rate(151) == D("0")  # past the highest price read: par


async def test_default_loan_still_pays_monthly(session: AsyncSession) -> None:
    deal_model, project, bond = await _seed(session, payments=None, price=None)
    deal_id, bond_id = deal_model.id, bond.id
    await compute_cash_flows(deal_id, session)
    await session.commit()
    session.expire_all()
    rows = await _rows(session, deal_id)
    bond = await session.get(CapitalModule, bond_id)
    start = _loan_start_abs_month(bond, [])
    paying = [r.period for r in rows if D(str(r.debt_service or 0)) > 0 and r.period >= start]
    assert paying
    gaps = {b - a for a, b in zip(paying, paying[1:])}
    assert gaps == {1}
