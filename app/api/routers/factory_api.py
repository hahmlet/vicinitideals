"""Factory pages API: Factory-Sim publishes a plan's buying list; agents read the plan's materials.

Behind ``/api/``, so a caller needs the X-API-Key (scripts, Factory-Sim) or a
signed-in session. Publishing the list takes the key: it is the factory model's
output, not something a browser account sets. Steph's own documents (options,
suppliers, settings, per-item edits, added items) are changed only on the
Materials page, by the editor account; here they are read, as the dated copy an
agent takes when asked to re-run (DECISIONS O-pages: never a live stream).

Kept out of the OpenAPI schema, so the site's MCP server does not turn the
publish route into a tool.

Routes:
  PUT /api/factory/plans/{design_key}/materials/list   publish the list (key only)
  GET /api/factory/plans/{design_key}/materials/list   the published list
  GET /api/factory/plans/{design_key}/materials/db     Steph's documents, by collection and id
  GET /api/factory/plans/{design_key}/materials/order  the order the page shows (mode, homes, tol)
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Body, HTTPException, Query, Request

from app.api.deps import DBSession
from app.api.routers.ui_factory import _plan
from app.factory import store
from app.factory.materials import MODES, Book, js_number

router = APIRouter(prefix="/api/factory", tags=["factory"], include_in_schema=False)


def _key(design_key: str) -> str:
    if not store.DESIGN_KEY.match(design_key):
        raise HTTPException(status_code=400, detail="design_key must be id@version, e.g. pod80x25@3")
    return design_key


@router.put("/plans/{design_key}/materials/list")
async def publish_list(
    request: Request, session: DBSession, design_key: str, payload: dict[str, Any] = Body(...)
) -> dict[str, Any]:
    if getattr(request.state, "auth_via", None) != "api_key":
        raise HTTPException(status_code=403, detail="publishing a list takes the API key")
    _key(design_key)
    if _plan(design_key) is None:
        raise HTTPException(status_code=404, detail=f"no plan called {design_key} in the catalog")
    errors = store.check_list(payload)
    if errors:
        raise HTTPException(status_code=422, detail=errors)
    row = await store.publish_list(session, design_key, payload, str(payload.get("source") or ""))
    await session.commit()
    return {
        "design_key": design_key,
        "items": len(row.items),
        "dormant": len(row.dormant),
        "units": row.units,
        "site_lines": len((row.site or {}).get("lines") or {}),
        "published_at": row.published_at.isoformat(),
    }


@router.get("/plans/{design_key}/materials/list")
async def read_list(session: DBSession, design_key: str) -> dict[str, Any]:
    lst = await store.get_list(session, _key(design_key))
    if lst is None:
        raise HTTPException(status_code=404, detail=f"nothing published for {design_key}")
    return {
        "design_key": design_key,
        "source": lst.source,
        "published_at": lst.published_at.isoformat(),
        **store.list_payload(lst),
    }


@router.get("/plans/{design_key}/materials/db")
async def read_db(session: DBSession, design_key: str) -> dict[str, Any]:
    """Every document, ``{collection: {id: doc}}`` -- the old page database's own shape."""
    docs = await store.get_docs(session, _key(design_key))
    return {"design_key": design_key, "read_at": datetime.now(timezone.utc).isoformat(), **docs}


@router.get("/plans/{design_key}/materials/order")
async def read_order(
    session: DBSession,
    design_key: str,
    mode: str | None = Query(None),
    homes: int | None = Query(None, ge=1),
    tol: float | None = Query(None, ge=0),
) -> dict[str, Any]:
    """The order at the saved settings, or at the ones given: each item's pick and the totals."""
    book = await store.load_book(session, _key(design_key))
    if book is None:
        raise HTTPException(status_code=404, detail=f"nothing published for {design_key}")
    if mode is not None:
        if mode not in MODES:
            raise HTTPException(status_code=400, detail=f"mode must be one of {MODES}")
        book.settings["mode"] = mode
    if homes is not None:
        book.settings["homes"] = homes
    if tol is not None:
        book.settings["tol"] = tol
    return order_report(book)


def order_report(book: Book) -> dict[str, Any]:
    items = book.all_items()
    pick = book.choose(items)
    total, by_sup = book.totals(pick)
    box = book.box_totals(items, pick)
    homes = book.homes
    rows = []
    for it in items:
        x = pick.get(it.get("code"))
        rows.append({
            "code": it.get("code"),
            "n": it.get("n"),
            "need_exact": book.need_exact(it),
            "need": book.need(it),
            "option_id": x.option.get("id") if x else None,
            "supplier": (x.option.get("supplier") or "") if x else None,
            "supplier_name": book.sup_name(x.option.get("supplier")) if x else None,
            "count": x.cost.count if x else None,
            "cost": x.cost.cost if x else None,
            "per_unit": x.cost.per_unit if x else None,
            "bulk_id": x.cost.bulk.get("id") if x and x.cost.bulk else None,
            "site_stock": book.site_level(it),
        })
    return {
        "settings": {k: book.settings.get(k) for k in ("mode", "homes", "tol")},
        "total": total,
        "per_home": total / homes if js_number(homes) else None,
        "by_supplier": by_sup,
        "priced": len(pick),
        "items": rows,
        "box": None if box is None else box.__dict__,
    }
