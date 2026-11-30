"""The Factory tab under FLATS: the factory's running costs (Factory-Sim, DECISIONS O-pages).

This was the Running Costs page (Factory-Sim DECISIONS P-opex): what it costs to keep the
factory running, worked from the crew and the equipment in the plan, for a low, likely and
high case, with the fair range, where the money goes line by line, and electric against
propane for the forklift. Everything on it can be changed as a what-if -- people added,
removed and regraded, steps and extras, staff on or off, the forklift, the machines, the
optional lines and the pods a week -- and nothing is saved, as on the old page. Its inputs
are published by Factory-Sim through ``/api/factory/costs``, keyed and dated.

HTMX: the workspace (``#rc-ws``) is one server-rendered partial. Each change POSTs the
what-if state the page carries (``#rc-state``); the server applies it and draws the page
again. No database write happens on this route, so every signed-in account may try
what-ifs; there is nothing for the editor check to guard.

Routes: /flats/factory (``?key=`` picks another set of inputs), /flats/factory/ws (POST)
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from app.api.deps import DBSession
from app.api.routers.ui_helpers import _base_ctx, _get_counts, _get_user, templates
from app.factory import costs as rc
from app.factory import costs_store
from app.factory.costs_view import Whatif, apply, page

router = APIRouter(include_in_schema=False)

URLS = {"page": "/flats/factory", "ws": "/flats/factory/ws"}


def _key(raw: Any) -> str:
    key = str(raw or costs_store.DEFAULT_KEY)
    return key if costs_store.COST_KEY.match(key) else costs_store.DEFAULT_KEY


@router.get("/flats/factory", response_class=HTMLResponse)
async def factory_page(request: Request, session: DBSession) -> HTMLResponse:
    user = await _get_user(session, request)
    dedup_count, conflicts_count = await _get_counts(session)
    key = _key(request.query_params.get("key"))
    row = await costs_store.get_inputs(session, key)
    others = [k for k, _at in await costs_store.list_keys(session) if k != key]
    ctx: dict[str, Any] = {
        **_base_ctx(user, dedup_count, "flats_factory", conflicts_count=conflicts_count),
        "key": key, "urls": URLS, "published": row, "other_keys": others, "ws": False,
    }
    if row is not None:
        ctx.update(page(row.data, Whatif.plan(row.data)))
        ctx["ws"] = True
    return templates.TemplateResponse(request, "factory/costs.html", ctx)


@router.post("/flats/factory/ws", response_class=HTMLResponse)
async def factory_ws(request: Request, session: DBSession) -> Response:
    """One what-if change, drawn. Nothing is written."""
    form = await request.form()
    key = _key(form.get("inputs"))
    row = await costs_store.get_inputs(session, key)
    if row is None:
        return HTMLResponse("", status_code=404)
    data = row.data
    w = Whatif.read(data, form)
    apply(data, w, form)
    plan = rc.all_cases(data, rc.plan_state(data))
    ctx = {**page(data, w, plan), "key": key, "urls": URLS}
    return templates.TemplateResponse(request, "factory/_costs_ws.html", ctx)
