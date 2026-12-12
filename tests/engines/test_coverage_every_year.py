"""Coverage tested over the projection (FOLLOWUPS 250 slice C).

A loan can be sized so every loan year in a window clears its DSCR floor
against the projected NOI, not just the stabilized year — the way DBC's
CDCO bond sizing tests 2029-2047 against the revenue projection, with year 1
(64% coverage) carried by the capitalized interest fund. Plus the par
rounding to $5,000 bond pieces and the "counts in coverage" switch.
"""
from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import (
    _principal_for_every_year_dscr,
    _round_par,
    _sum_fixed_debt_ds_annual,
    compute_cash_flows,
)
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal


# ── Pure helpers ─────────────────────────────────────────────────────────────

@pytest.mark.unit
@pytest.mark.parametrize("amount,step,expected", [
    (D("15163210.40"), 5000, D("15160000")),
    (D("15160000"), 5000, D("15160000")),
    (D("1234.56"), None, D("1234.56")),
    (D("0"), 5000, D("0")),
])
def test_round_par_down(amount, step, expected) -> None:
    assert _round_par(amount, {"par_round_to": step}) == expected


@pytest.mark.unit
def test_counts_in_coverage_false_leaves_loan_out_of_fixed_ds() -> None:
    class _M:
        vehicle_type = "debt"
        carry: dict = {}
        def __init__(self, src): self.source = src
    senior = _M({"amount": "1000000", "interest_rate_pct": 6.0, "amort_term_years": 30})
    note = _M({"amount": "500000", "interest_rate_pct": 5.0, "amort_term_years": 30,
               "counts_in_coverage": False})
    assert _sum_fixed_debt_ds_annual([senior, note]) == _sum_fixed_debt_ds_annual([senior])


class _Phase:
    def __init__(self, period_type, months):
        self.period_type = period_type
        self.months = months


@pytest.mark.unit
def test_every_year_cap_binds_on_the_weakest_tested_year() -> None:
    """Flat level loan, NOI that dips in year 3: year 3 binds; skipping
    year 3 from the window moves the binding year."""
    from app.models.cashflow import PeriodType

    class _M:
        id = uuid.uuid4()
        vehicle_type = "debt"
        active_phase_start = "acquisition"
        carry = {"schedule": [{"label": "PI", "carry_type": "pi",
                               "duration": {"type": "remainder"}, "rate_pct": 6.0,
                               "amort_term_years": 30}],
                 "payments": {"principal_every_months": 12, "interest_every_months": 12}}
        source = {"amount": "1", "interest_rate_pct": 6.0, "amort_term_years": 30,
                  "dscr_test": "every_year"}

    phases = [_Phase(PeriodType.stabilized, 60)]
    noi = [D("10000")] * 24 + [D("8000")] * 12 + [D("10000")] * 24
    p, year = _principal_for_every_year_dscr(_M(), noi, phases, D("1.20"), D("0"))
    annual_factor = D("0.06") / (1 - D("1.06") ** -30)
    assert year == 3
    assert abs(p - D("96000") / D("1.20") / annual_factor) < D("1")

    _M.source = dict(_M.source, dscr_test_from_year=4)
    p2, year2 = _principal_for_every_year_dscr(_M(), noi, phases, D("1.20"), D("0"))
    assert year2 in (4, 5) and p2 > p


# ── Full compute ─────────────────────────────────────────────────────────────

async def _seed(session: AsyncSession, source_extra: dict, mode: str = "dscr_capped"):
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Every year DSCR")
    deal_model, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == deal_model.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    inputs.debt_sizing_mode = mode
    bond = CapitalModule(
        scenario_id=deal_model.id, label="Bond", vehicle_type=VehicleType.debt.value,
        stack_position=1,
        source={"amount": "3000000", "interest_rate_pct": 6.0, "amort_term_years": 30,
                "hold_term_years": 30, "auto_size": True, "binding_constraint": "gap_fill",
                "dscr_min": 1.20, **source_extra},
        carry={"schedule": [
            {"label": "IO", "carry_type": "io_only",
             "duration": {"type": "months", "months": 24}, "rate_pct": 6.0},
            {"label": "PI", "carry_type": "pi", "duration": {"type": "remainder"},
             "rate_pct": 6.0, "amort_term_years": 30}],
            "payments": {"interest_every_months": 6, "principal_every_months": 12}},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    session.add(bond)
    # Big enough that the DSCR cap, not the gap-fill, decides the loan.
    session.add(UseLine(project_id=project.id, label="Land Acquisition",
                        amount=D("3000000"), phase="acquisition", cost_category="hard"))
    await session.flush()
    session.add(CapitalModuleProject(capital_module_id=bond.id, project_id=project.id,
                                     amount=D("3000000")))
    await session.flush()
    deal_id, bond_id = deal_model.id, bond.id
    await compute_cash_flows(deal_id, session)
    await session.commit()
    session.expire_all()
    return await session.get(CapitalModule, bond_id)


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.parametrize("mode", ["dscr_capped", "dual_constraint"])
async def test_every_tested_year_clears_the_floor(session: AsyncSession, mode: str) -> None:
    bond = await _seed(session, {"dscr_test": "every_year", "par_round_to": 5000}, mode)
    src = bond.source
    par = D(str(src["amount"]))
    assert par > 0 and par % 5000 == 0, par
    table = src.get("coverage_by_year")
    assert table, "coverage table must be written"
    tested = [r for r in table if r["tested"] and r["dscr"] is not None]
    assert tested
    assert min(D(r["dscr"]) for r in tested) >= D("1.19"), tested
    # The binding year sits right at the floor (par rounding shaves a little).
    assert src.get("dscr_binding_year") is not None
    bind = next(r for r in table if r["year"] == src["dscr_binding_year"])
    assert D("1.199") <= D(bind["dscr"]) < D("1.25"), bind


@pytest.mark.asyncio
@pytest.mark.integration
async def test_stabilized_test_unchanged_without_setting(session: AsyncSession) -> None:
    bond = await _seed(session, {})
    assert "coverage_by_year" not in bond.source
    assert "dscr_binding_year" not in bond.source
