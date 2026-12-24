"""A deal with no equity in shows "No equity in", not a 0.00% return.

Memo round 3 (FOLLOWUPS): every real OM built through the agency bond
templates is fully funded by its loans, so the engine stores a levered IRR of
0. The model builder already says "No equity in"; the deals list, the deal
page and the portfolio pages printed "0.00%" and counted the 0 in their
averages. Returns are also stored in percent, but the shared ``pct`` filter
multiplied anything at or under 1 by 100, so a -5% return read -500%.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from types import SimpleNamespace

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routers.ui_helpers import _fmt_irr, levered_irr
from app.models.cashflow import OperationalOutputs
from tests.conftest import seed_deal_model, seed_opportunity, seed_org, set_client_auth


def _out(levered, unlevered, equity):
    return SimpleNamespace(project_irr_levered=levered, project_irr_unlevered=unlevered,
                           equity_required=equity)


def test_levered_irr_no_equity() -> None:
    assert levered_irr(_out(Decimal("0"), Decimal("12.14"), Decimal("0"))) == (None, True)


def test_levered_irr_with_equity_keeps_its_figure() -> None:
    assert levered_irr(_out(Decimal("14.5"), Decimal("9.1"), Decimal("900000"))) == (14.5, False)
    # A real 0% return with equity in stays 0%, not "No equity in".
    assert levered_irr(_out(Decimal("0"), Decimal("3"), Decimal("900000"))) == (0.0, False)
    assert levered_irr(None) == (None, False)


def test_irr_filter_takes_percent_as_stored() -> None:
    assert _fmt_irr(Decimal("-5")) == "-5.00%"
    assert _fmt_irr(Decimal("0.8")) == "0.80%"
    assert _fmt_irr(Decimal("12.142")) == "12.14%"
    assert _fmt_irr(None) == "—"


@pytest.mark.asyncio
async def test_deal_pages_say_no_equity_in(client: AsyncClient, session: AsyncSession) -> None:
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user)
    scenario = await seed_deal_model(session, opp, user, name="Bond Deal")
    session.add(OperationalOutputs(
        id=uuid.uuid4(), scenario_id=scenario.id, equity_required=Decimal("0"),
        project_irr_levered=Decimal("0"), project_irr_unlevered=Decimal("12.14"),
        noi_stabilized=Decimal("410179"),
    ))
    await session.commit()
    set_client_auth(client, user.id)

    rows = await client.get("/ui/deals/rows", headers={"hx-request": "true"})
    assert rows.status_code == 200
    assert "Bond Deal" in rows.text
    assert "No equity in" in rows.text
    assert "0.00%" not in rows.text

    page = await client.get(f"/deals/{scenario.deal_id}")
    assert page.status_code == 200
    assert "No equity in" in page.text
    assert "0.00%" not in page.text
