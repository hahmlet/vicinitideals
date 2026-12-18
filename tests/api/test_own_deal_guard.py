"""A signed-in user reaches only their own org's deals.

``app.api.deps.require_own_deal`` sits on every router that takes a deal id in
its path, so one org's deal id is worth nothing to another org. The builder's
edit and delete forms also take a row id; a row from another scenario must not
be changed through a scenario the caller does own.
"""

from __future__ import annotations

import importlib
import pkgutil
from decimal import Decimal

import pytest
from fastapi import APIRouter
from fastapi.routing import APIRoute
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import routers as routers_package
from app.api.deps import _OWNED_PATH_PARAMS, require_own_deal
from app.models.deal import Deal, OperatingExpenseLine, UseLine, UseLinePhase
from app.models.opportunity import Opportunity
from app.models.org import User
from app.models.portfolio import Portfolio
from app.models.project import Project
from app.models.scenario import Sensitivity, SensitivityStatus
from tests.conftest import (
    seed_deal_model_with_financials,
    seed_opportunity,
    seed_org,
    set_client_auth,
)

_HX = {"hx-request": "true"}


async def _two_deals(session: AsyncSession) -> dict:
    """Org A and org B, each with one scenario that has a financial model."""
    out = {}
    for key in ("a", "b"):
        org, user = await seed_org(session)
        opp = await seed_opportunity(session, org, user)
        scen, _i, _s, opex = await seed_deal_model_with_financials(session, opp, user)
        project = (
            await session.execute(select(Project).where(Project.scenario_id == scen.id))
        ).scalar_one()
        use = UseLine(project_id=project.id, label=f"Use {key}", amount=Decimal("1000"),
                      phase=UseLinePhase.acquisition, timing_type="first_day")
        sweep = Sensitivity(opportunity_id=opp.id, scenario_id=scen.id, created_by_user_id=user.id,
                            variable="operational_inputs.hard_cost_per_unit", range_min=1,
                            range_max=2, range_steps=2, status=SensitivityStatus.pending)
        session.add_all([use, sweep])
        await session.flush()
        out[key] = {"model": scen.id, "user": user.id, "opp": opp.id,
                    "project": project.id, "opex": opex.id, "use": use.id,
                    "sweep": sweep.id}
    await session.commit()
    return out


def test_every_route_with_a_deal_id_carries_the_guard() -> None:
    """A new route is covered by its router; one on an unguarded router fails here."""
    checked, bare = 0, []
    for module in pkgutil.iter_modules(routers_package.__path__):
        members = vars(importlib.import_module(f"{routers_package.__name__}.{module.name}"))
        for router in (v for v in members.values() if isinstance(v, APIRouter)):
            for route in router.routes:
                if not isinstance(route, APIRoute):
                    continue
                if not any(f"{{{name}" in route.path for name in _OWNED_PATH_PARAMS):
                    continue
                checked += 1
                if not any(d.call is require_own_deal for d in route.dependant.dependencies):
                    bare.append(f"{module.name}: {route.path}")
    assert bare == []
    assert checked > 100  # the walk above really found the routes


@pytest.mark.parametrize("path", [
    "/ui/models/{model}/investor-export/preflight",
    "/ui/models/{model}/line-form?type=expense-lines",
    "/api/models/{model}/expense-lines",
    "/api/models/{model}/export/json",
    "/api/models/{model}/milestones",
    "/api/models/{model}/capital-modules",
    "/api/opportunities/{opp}/models",
    "/api/projects/{opp}/models",
    "/api/projects/{opp}/summary",
    "/ui/listings/{opp}/raw",
    "/ui/listings/{opp}/detail",
    "/api/scenarios/{sweep}/compare",
    "/api/scenarios/{sweep}/status",
])
async def test_reading_another_orgs_deal_is_404(
    client: AsyncClient, session: AsyncSession, path: str
) -> None:
    deals = await _two_deals(session)
    url = path.format(**deals["a"])
    set_client_auth(client, deals["a"]["user"])
    assert (await client.get(url, headers=_HX)).status_code != 404
    set_client_auth(client, deals["b"]["user"])
    assert (await client.get(url, headers=_HX)).status_code == 404


async def test_a_shared_listing_shows_each_org_only_its_own_deals(
    client: AsyncClient, session: AsyncSession
) -> None:
    """A market listing nobody owns is open to every org; the deals on it are not."""
    deals = await _two_deals(session)
    shared = await session.get(Opportunity, deals["a"]["opp"])
    shared.org_id = None
    (await session.get(Project, deals["b"]["project"])).opportunity_id = shared.id
    await session.commit()
    for key in ("a", "b"):
        set_client_auth(client, deals[key]["user"])
        for path in ("opportunities", "projects"):
            rows = (await client.get(f"/api/{path}/{shared.id}/models")).json()
            assert [r["id"] for r in rows] == [str(deals[key]["model"])]
        summary = (await client.get(f"/api/projects/{shared.id}/summary")).json()
        assert summary["active_deal_model_id"] == str(deals[key]["model"])
        other = "b" if key == "a" else "a"
        page = await client.get(f"/models/{deals[key]['model']}/builder", follow_redirects=True)
        assert page.status_code == 200
        assert str(deals[other]["model"]) not in page.text


async def test_lists_stop_at_the_callers_org(client: AsyncClient, session: AsyncSession) -> None:
    deals = await _two_deals(session)
    a_user = await session.get(User, deals["a"]["user"])
    theirs = Portfolio(org_id=a_user.org_id, name="A's portfolio")
    session.add(theirs)
    await session.commit()
    a_org = a_user.org_id
    set_client_auth(client, deals["b"]["user"])
    assert (await client.get("/api/portfolios", params={"org_id": str(a_org)})).json() == []
    assert (await client.get(f"/api/portfolios/{theirs.id}/summary")).status_code == 404
    assert (await client.get("/api/projects", params={"org_id": str(a_org)})).json() == []
    listed = {r["id"] for r in (await client.get("/api/listings")).json()}
    assert str(deals["a"]["opp"]) not in listed and str(deals["b"]["opp"]) in listed
    assert (await client.get(f"/api/orgs/{a_org}/users")).status_code == 404
    assert [u["id"] for u in (await client.get("/api/users")).json()] == [str(deals["b"]["user"])]


async def test_listing_pages_and_the_new_deal_form_stop_at_the_callers_org(
    client: AsyncClient, session: AsyncSession
) -> None:
    deals = await _two_deals(session)
    theirs = await session.get(Opportunity, deals["a"]["opp"])
    theirs.address_raw = theirs.address_normalized = "77 Secret Harbor Way"
    theirs.asking_price = Decimal("500000")
    await session.commit()
    for key, sees in (("a", True), ("b", False)):
        set_client_auth(client, deals[key]["user"])
        for path in ("rows", "export.csv", "promoted/rows"):
            page = await client.get(f"/ui/listings/{path}", headers=_HX)
            assert page.status_code == 200
            assert ("77 Secret Harbor Way" in page.text) is sees, path
    before = (await session.execute(select(func.count()).select_from(Deal))).scalar_one()
    for field in ("listing_id", "opportunity_id"):
        resp = await client.post("/ui/deals/create", headers=_HX, data={
            "name": "Mine", "acquisition_cost": "100", field: str(deals["a"]["opp"]),
        })
        assert resp.status_code == 404, resp.text[:200]
    assert (await session.execute(select(func.count()).select_from(Deal))).scalar_one() == before


async def test_the_operators_key_still_reaches_every_org(
    client: AsyncClient, session: AsyncSession, auth_headers: dict
) -> None:
    deals = await _two_deals(session)
    resp = await client.get(f"/api/models/{deals['a']['model']}/expense-lines", headers=auth_headers)
    assert resp.status_code == 200


async def test_a_line_from_another_scenario_is_not_edited_or_deleted(
    client: AsyncClient, session: AsyncSession
) -> None:
    """B goes through B's own model, but names A's rows."""
    deals = await _two_deals(session)
    own, theirs = deals["b"], deals["a"]
    set_client_auth(client, own["user"])
    for kind, row in (("expense-lines", theirs["opex"]), ("use-lines", theirs["use"])):
        url = f"/ui/forms/{own['model']}/{kind}/{row}"
        data = {"label": "Taken", "per_type": "pct_egi", "per_value": "50", "amount": "1"}
        assert (await client.put(url, data=data, headers=_HX)).status_code == 404
        assert (await client.delete(url, headers=_HX)).status_code == 404
    # The other org's model in the URL is refused as well, for delete too.
    url = f"/ui/forms/{theirs['model']}/expense-lines/{theirs['opex']}"
    assert (await client.delete(url, headers=_HX)).status_code == 404

    session.expire_all()
    line = await session.get(OperatingExpenseLine, theirs["opex"])
    assert line is not None and line.label != "Taken"
    use = await session.get(UseLine, theirs["use"])
    assert use is not None and use.label == "Use a"

    # A user's own line still edits and deletes.
    url = f"/ui/forms/{own['model']}/expense-lines/{own['opex']}"
    data = {"label": "Mine", "per_type": "flat", "per_value": "500"}
    assert (await client.put(url, data=data, headers=_HX)).status_code == 200
    assert (await client.delete(url, headers=_HX)).status_code == 200


async def test_adding_a_project_needs_ones_own_deal_and_opportunity(
    client: AsyncClient, session: AsyncSession
) -> None:
    deals = await _two_deals(session)
    set_client_auth(client, deals["b"]["user"])
    for model, opp in ((deals["a"]["model"], deals["b"]["opp"]),
                       (deals["b"]["model"], deals["a"]["opp"])):
        resp = await client.post(
            f"/ui/deals/{model}/new-project",
            data={"opportunity_id": str(opp), "acquisition_cost": "100000"}, headers=_HX,
        )
        assert resp.status_code == 404
    count = (await session.execute(select(func.count()).select_from(Project))).scalar_one()
    assert count == 2
