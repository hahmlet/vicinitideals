"""The draw schedule on a stack of bonds closing together (the Topanga shape).

A stabilized acquisition financed by five loans that all close together:
senior tax-exempt bonds (auto-sized), a taxable loan and two mezzanine bonds
(fixed shares of the price, paid from leftover cash) and sponsor subordinate
bonds (gap fill). Sources & Uses: $3,994,082 of debt, no equity.

The draw schedule used to read every later loan as paying off the one before
it, so the Cash Flow page's draw panel showed $63,944,844 of debt, and
Calculate wrote those running sums over the fixed loan amounts. The fixture
is a trimmed export of the production deal (cash flows and results dropped,
name and address removed).
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routers.ui_model_outputs import _run_draw_schedule
from app.exporters.json_import import import_deal_from_json
from app.models.capital import CapitalModule
from app.models.project import Project
from tests.conftest import seed_org, set_client_auth

pytestmark = pytest.mark.asyncio

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "bond_acquisition_topanga.json"
STACK_DEBT = Decimal("3994082")
FIXED_AMOUNTS = {
    "Taxable loan (senior lender)": Decimal("110000"),
    "Mezzanine bonds A": Decimal("605000"),
    "Mezzanine bonds B": Decimal("220000"),
}


async def _import(session: AsyncSession, *, strip_price_shares: bool = False):
    org, user = await seed_org(session)
    org_id, user_id = org.id, user.id
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    if strip_price_shares:
        # Plain fixed amounts: nothing re-derives them from the price, so a
        # write-back over them would stick.
        for cm in payload["capital_modules"]:
            cm["source"].pop("amount_pct_of_price", None)
    result = await import_deal_from_json(
        session, org_id=org_id, payload=payload, created_by_user_id=user_id
    )
    await session.commit()
    model_id = result.model.id
    project_id = (
        await session.execute(select(Project.id).where(Project.scenario_id == model_id))
    ).scalars().first()
    return model_id, project_id, user_id


async def _debt_amounts(session: AsyncSession, model_id) -> dict[str, Decimal]:
    session.expire_all()
    rows = (
        await session.execute(
            select(CapitalModule).where(
                CapitalModule.scenario_id == model_id,
                CapitalModule.vehicle_type == "debt",
            )
        )
    ).scalars()
    return {cm.label: Decimal(str((cm.source or {}).get("amount") or 0)) for cm in rows}


async def test_draw_schedule_funds_the_stack_side_by_side(session: AsyncSession) -> None:
    model_id, _project_id, _user_id = await _import(session)

    schedule = await _run_draw_schedule(session, model_id, writeback=False)

    assert schedule is not None
    assert schedule.total_debt == STACK_DEBT == sum((await _debt_amounts(session, model_id)).values())
    assert schedule.total_carry_cost == 0
    drawn = {ss.source_label: ss.total_drawn for ss in schedule.source_summaries}
    for label, amount in FIXED_AMOUNTS.items():
        assert drawn[label] == amount


async def test_cash_flow_page_debt_matches_sources_and_uses(
    client: AsyncClient, session: AsyncSession
) -> None:
    model_id, project_id, user_id = await _import(session)
    set_client_auth(client, user_id)

    resp = await client.post(f"/api/models/{model_id}/compute")
    assert resp.status_code == 200, resp.text

    amounts = await _debt_amounts(session, model_id)
    assert sum(amounts.values()) == STACK_DEBT

    # The bond tax check counts all 35 homes of the rent roll, two of whose
    # unit types appear twice under one name (it read 24).
    senior = (await session.execute(select(CapitalModule).where(
        CapitalModule.scenario_id == model_id,
        CapitalModule.label == "Senior bonds (credit enhanced)"))).scalar_one()
    props = senior.source["tax_check_result"]["properties"]
    assert [p["units"] for p in props] == [35]

    page = await client.get(f"/models/{model_id}/builder?module=cashflow&project={project_id}")
    assert page.status_code == 200
    assert "$63,944,844" not in page.text
    debt_tile = page.text.split('stat-label">Debt</div>', 1)[1][:200]
    assert "$3,994,082" in debt_tile


async def test_calculate_keeps_fixed_loan_amounts(
    client: AsyncClient, session: AsyncSession
) -> None:
    model_id, _project_id, user_id = await _import(session, strip_price_shares=True)
    set_client_auth(client, user_id)

    resp = await client.post(f"/api/models/{model_id}/compute")
    assert resp.status_code == 200, resp.text

    amounts = await _debt_amounts(session, model_id)
    for label, amount in FIXED_AMOUNTS.items():
        assert amounts[label] == amount, (label, amounts[label])
    assert sum(amounts.values()) == STACK_DEBT


async def test_new_construction_bond_stack_panel_matches_sources_and_uses(
    client: AsyncClient, session: AsyncSession
) -> None:
    """The same on the new-construction bond template (senior forward bonds
    plus a junior gap filler, both closing together): the draw panel showed
    about $63.6M of debt against $10.6M in Sources & Uses. The junior piece
    is the gap filler; the deal's sizing must not move (no Cash Flow Support
    Reserve appears because the proof saw the stack short of the costs)."""
    from tests.api.test_bond_construction_template import _build

    b = await _build(client, session)
    debt = sum(
        Decimal(str((m.source or {}).get("amount") or 0))
        for m in b["mods"].values() if m.vehicle_type == "debt"
    )
    assert "Cash Flow Support Reserve" not in b["uses"]
    assert abs(debt - sum(b["uses"].values())) < 1

    schedule = await _run_draw_schedule(session, b["model_id"], writeback=False)
    assert schedule is not None
    assert abs(schedule.total_debt - debt) < 1
    assert schedule.total_carry_cost == 0


async def test_new_construction_bond_stack_holds_its_operating_reserve(
    client: AsyncClient, session: AsyncSession
) -> None:
    """FOLLOWUPS 341 item 3: the draw panel counted the Operating Reserve as
    money spent, so in lease-up the bank read $0 against a floor of the
    reserve itself and showed a red warning. The reserve is held cash: it
    stays in the bank, and the panel shows no reserve warning. What is
    drawn (and what Calculate's bank-account proof reads) does not move."""
    from tests.api.test_bond_construction_template import _build

    b = await _build(client, session)
    reserve = b["uses"].get("Operating Reserve")
    assert reserve and reserve > 0

    schedule = await _run_draw_schedule(session, b["model_id"], writeback=False)
    assert schedule is not None
    assert not schedule.violations, [(v.date, v.cash_balance) for v in schedule.violations]
    floored = [f for f in schedule.monthly_cash_flows if f.required_reserve > 0]
    assert floored, "the operating floor applies from lease-up"
    for flow in floored:
        assert flow.required_reserve == reserve
        assert abs(flow.cash_balance - reserve) < 1, (flow.date, flow.cash_balance)
    # Holding it changes what is drawn by nothing.
    debt = sum(
        Decimal(str((m.source or {}).get("amount") or 0))
        for m in b["mods"].values() if m.vehicle_type == "debt"
    )
    assert abs(schedule.total_debt - debt) < 1

    panel = await client.post(f"/ui/models/{b['model_id']}/draw-schedule/calculate")
    assert panel.status_code == 200
    assert "Cash Balance Violations" not in panel.text
    assert "no reserve violations" in panel.text
