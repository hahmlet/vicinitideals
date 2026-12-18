"""The replacement reserve plan on the Operating Expenses panel (FOLLOWUPS
290 step 3): an opening deposit and planned capital items, saved per
property, and the account by year shown after a Calculate."""
from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import compute_cash_flows
from app.models.cashflow import OperationalOutputs
from app.models.deal import OperationalInputs
from tests.api.test_ui_eligibility_editors import _auth, _seed_scenario
from tests.conftest import seed_org

pytestmark = [pytest.mark.asyncio, pytest.mark.integration]


async def test_the_reserve_plan_is_saved_shown_and_cleared(client: AsyncClient, session: AsyncSession) -> None:
    user, deal_model, project, inputs = await _seed_scenario(session)
    inputs.capex_reserve_per_unit_annual = 300
    await session.commit()
    model_id, project_id = deal_model.id, project.id
    await _auth(client, user.id)

    async def panel() -> str:
        resp = await client.get(f"/ui/panel/{model_id}", params={"module": "opex"})
        assert resp.status_code == 200, resp.text
        return resp.text

    async def stored() -> dict | None:
        session.expire_all()
        return (await session.execute(select(OperationalInputs).where(
            OperationalInputs.project_id == project_id))).scalar_one().replacement_reserve_plan

    html = await panel()
    assert 'data-testid="reserve-account"' in html and "Replacement reserve account (on)" not in html
    assert html.count('data-testid="rr-item-row"') == 4
    assert 'data-testid="reserve-account-table"' not in html

    # Typed as people type: commas, a blank row in the middle, a row with no cost.
    resp = await client.post(f"/ui/models/{model_id}/replacement-reserve", data={
        "rr_opening_deposit": "20,000",
        "rr_label": ["Roofs", "", "Paving", "No cost"],
        "rr_year": ["4", "", "2", "3"],
        "rr_amount": ["90000", "", "3,000", ""],
    })
    assert resp.status_code == 200, resp.text
    assert await stored() == {"opening_deposit": 20000.0, "items": [
        {"label": "Paving", "year": 2, "amount": 3000.0},
        {"label": "Roofs", "year": 4, "amount": 90000.0}]}
    html = resp.text
    assert "Replacement reserve account (on)" in html
    assert 'data-testid="rr-opening"\n               value="20000"' in html
    assert 'value="Paving"' in html and 'value="Roofs"' in html and "No cost" not in html
    assert html.count('data-testid="rr-item-row"') == 4          # two kept, two blank to add to
    assert 'data-testid="reserve-account-pending"' in html

    # After a Calculate the account shows year by year.
    await compute_cash_flows(model_id, session)
    await session.commit()
    table = (await session.execute(select(OperationalOutputs).where(
        OperationalOutputs.project_id == project_id))).scalar_one().replacement_reserve_account
    assert table and table["rows"] and table["opening_deposit"] == "20000"
    html = await panel()
    assert 'data-testid="reserve-account-table"' in html
    assert html.count('data-testid="reserve-account-year"') == len(table["rows"])
    assert 'data-testid="reserve-account-returned"' in html
    assert 'data-testid="reserve-account-pending"' not in html

    # Money in with no capital items is not an account.
    resp = await client.post(f"/ui/models/{model_id}/replacement-reserve",
                             data={"rr_opening_deposit": "5000", "rr_transferred": "30,000"})
    assert await stored() == {"opening_deposit": 5000.0, "transferred": 30000.0}
    assert "Replacement reserve account (no capital items yet)" in resp.text
    assert 'data-testid="rr-transferred"\n               value="30000"' in resp.text

    # Everything blank: no plan at all.
    resp = await client.post(f"/ui/models/{model_id}/replacement-reserve",
                             data={"rr_opening_deposit": "", "rr_label": [""], "rr_year": [""], "rr_amount": [""]})
    assert resp.status_code == 200 and await stored() is None


async def test_another_organization_cannot_set_the_plan(client: AsyncClient, session: AsyncSession) -> None:
    _user, deal_model, project, _inputs = await _seed_scenario(session)
    _org, outsider = await seed_org(session)
    await session.commit()
    model_id, project_id = deal_model.id, project.id
    await _auth(client, outsider.id)
    resp = await client.post(f"/ui/models/{model_id}/replacement-reserve",
                             data={"rr_opening_deposit": "5000"})
    assert resp.status_code == 404
    session.expire_all()
    assert (await session.execute(select(OperationalInputs).where(
        OperationalInputs.project_id == project_id))).scalar_one().replacement_reserve_plan is None
