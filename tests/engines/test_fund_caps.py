"""Percent caps on what a loan may fund (FOLLOWUPS 250 F).

``source.fund_caps = [{"buckets": [...], "max_pct": X}]``: an auto-sized
(gap-fill) loan may fund at most X% of its own principal of the Uses in those
cost groups (the dev-fee basis buckets); the excess falls to the next source
(equity, the residual), so Sources = Uses still holds. The case it was built
for: a tax-exempt bond may pay costs of issuance only up to 2% of its
proceeds (DBC CDCO quote: "COI over 2% funded by equity").
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import _fund_cap_principal, _fund_caps, compute_cash_flows
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal


class _Mod:
    def __init__(self, source, mid="m1"):
        self.source = source
        self.id = mid


class _Use:
    def __init__(self, label, amount, cost_category="soft", bucket=None, src=None, auto=False):
        self.label = label
        self.amount = D(amount)
        self.cost_category = cost_category
        self.dev_fee_basis_bucket = bucket
        self.source_capital_module_id = src
        self.is_auto_finance_cost = auto


# ── Pure solve ───────────────────────────────────────────────────────────────

@pytest.mark.unit
def test_fund_caps_parse_ignores_bad_rows() -> None:
    m = _Mod({"fund_caps": [
        {"buckets": ["soft_remaining", "nope"], "max_pct": 2},
        {"buckets": ["nope"], "max_pct": 2},          # no known group
        {"buckets": ["hard_remaining"], "max_pct": 100},  # 100% = no cap
        {"buckets": ["hard_remaining"]},                # no percent
        "junk",
    ]})
    assert _fund_caps(m) == [(frozenset({"soft_remaining"}), D("0.02"))]
    assert _fund_cap_principal(_Mod({}), [], None, D("1"), D("1"), D("1")) is None


@pytest.mark.unit
def test_cap_on_a_fixed_cost_group() -> None:
    # Gap-fill: P x 0.98 = 1,000,000 (the loan's own 2% finance cost rides the
    # divisor). Soft costs 100,000, of which the loan may fund 2% of P.
    m = _Mod({"fund_caps": [{"buckets": ["soft_remaining"], "max_pct": 2}]})
    uses = [_Use("Land", "900000", "hard"), _Use("Costs of Issuance", "100000")]
    p0 = D("1000000") / D("0.98")
    p, excess = _fund_cap_principal(m, uses, {"pct": D("0.02"), "oid": D("0")},
                                    p0, D("1000000"), D("0.98"))
    # P x 0.98 = 1,000,000 - (100,000 - 0.02 P)  ->  P = 900,000 / 0.96
    assert abs(p - D("900000") / D("0.96")) < D("0.05")
    assert abs(excess - (D("100000") - D("0.02") * p)) < D("0.05")


@pytest.mark.unit
def test_cap_on_the_loans_own_finance_costs() -> None:
    # Its own 3% finance cost (no OID) in a group capped at 2%: 1% of P falls out.
    m = _Mod({"fund_caps": [{"buckets": ["total_finance_costs"], "max_pct": 2}]})
    own_fc = _Use("Bond — Total Finance Costs", "30000", bucket="total_finance_costs",
                  src="m1", auto=True)  # rides the divisor, not counted again
    p, excess = _fund_cap_principal(m, [own_fc], {"pct": D("0.03"), "oid": D("0")},
                                    D("1"), D("970000"), D("0.97"))
    # P x 0.97 = 970,000 - 0.01 P  ->  P = 970,000 / 0.98
    assert abs(p - D("970000") / D("0.98")) < D("0.05")
    assert abs(excess - D("0.01") * p) < D("0.05")


@pytest.mark.unit
def test_cap_that_does_not_bind_changes_nothing() -> None:
    m = _Mod({"fund_caps": [{"buckets": ["soft_remaining"], "max_pct": 50}]})
    uses = [_Use("Costs of Issuance", "1000")]
    p, excess = _fund_cap_principal(m, uses, None, D("1000000"), D("1000000"), D("1"))
    assert (p, excess) == (D("1000000"), D("0"))


# ── Full compute ─────────────────────────────────────────────────────────────

async def _seed_and_compute(session: AsyncSession, fund_caps: list | None):
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Fund caps")
    dm, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == dm.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    src = {"amount": "1500000", "interest_rate_pct": 6.0, "amort_term_years": 30,
           "hold_term_years": 30, "auto_size": True, "binding_constraint": "gap_fill"}
    if fund_caps:
        src["fund_caps"] = fund_caps
    bond = CapitalModule(
        scenario_id=dm.id, label="Bond", vehicle_type=VehicleType.debt.value,
        stack_position=1, source=src,
        carry={"phases": [{"name": "construction", "carry_type": "pi"},
                          {"name": "operation", "carry_type": "pi"}]},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    equity = CapitalModule(
        scenario_id=dm.id, label="GP Equity", vehicle_type=VehicleType.equity.value,
        stack_position=90, source={"auto_size": True, "is_residual": True},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    session.add_all([bond, equity])
    session.add_all([
        UseLine(project_id=project.id, label="Land Acquisition", amount=D("2000000"),
                phase="acquisition", cost_category="hard"),
        UseLine(project_id=project.id, label="Costs of Issuance", amount=D("100000"),
                phase="acquisition", cost_category="soft"),
    ])
    await session.flush()
    session.add_all([
        CapitalModuleProject(capital_module_id=bond.id, project_id=project.id,
                             amount=D("1500000")),
        CapitalModuleProject(capital_module_id=equity.id, project_id=project.id,
                             amount=D("0")),
    ])
    await session.flush()
    dm_id, project_id, bond_id, eq_id = dm.id, project.id, bond.id, equity.id
    out = []
    for _ in range(2):
        await compute_cash_flows(dm_id, session)
        await session.commit()
        session.expire_all()
        b = await session.get(CapitalModule, bond_id)
        e = await session.get(CapitalModule, eq_id)
        uses = (await session.execute(
            select(UseLine).where(UseLine.project_id == project_id)
        )).scalars().all()
        uses_total = sum((D(str(u.amount)) for u in uses if (u.phase or "") != "exit"), D("0"))
        out.append((D(str(b.source["amount"])), D(str((e.source or {}).get("amount") or 0)),
                    uses_total, b.source.get("fund_cap_excess")))
    return out


@pytest.mark.asyncio
@pytest.mark.integration
async def test_capped_costs_fall_to_equity(session: AsyncSession) -> None:
    plain = await _seed_and_compute(session, None)
    capped = await _seed_and_compute(
        session, [{"buckets": ["soft_remaining"], "max_pct": 2}])
    # Stable across computes.
    assert plain[0][0] == plain[1][0] and capped[0][0] == capped[1][0]
    p_plain, eq_plain, uses_plain, ex_plain = plain[-1]
    p_cap, eq_cap, uses_cap, ex_cap = capped[-1]
    assert ex_plain is None
    excess = D(ex_cap)
    # The bond may pay 2% of itself toward the $100,000 soft costs.
    assert abs(excess - (D("100000") - D("0.02") * p_cap)) <= D("2")
    assert p_cap < p_plain
    # Equity picks up the excess (net of the bond's own finance cost on the
    # dollars it no longer borrows), and Sources = Uses either way.
    assert eq_cap > eq_plain
    assert abs((p_cap + eq_cap) - uses_cap) <= D("2")
    assert abs((p_plain + eq_plain) - uses_plain) <= D("2")
