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

The 3D home viewer's data, one file per home size (app/factory/viewer_data.py is the format):
  PUT /api/factory/plans/{design_key}/viewer         publish one size (key only, 2 MB at most)
  GET /api/factory/plans/{design_key}/viewer?size=   that size, or the first one listed

Notes the editor account sent from that page (stored by ui_factory_viewer.py):
  GET  /api/factory/feedback?unread=true&design_key=   the notes, oldest first (key only)
  POST /api/factory/feedback/{id}/read                 mark one read (key only)
  GET  /api/factory/feedback/{id}/pictures/{number}    a note's picture, from 1 (the editor account or
                                                      the key: nobody else)

The Factory tab's running costs (pages-2), keyed by the Factory-Sim run config the inputs were
built for (``default`` for the one in force) and dated on each publish:
  PUT /api/factory/costs/{key}          publish the running-cost inputs (key only; refused when
                                        the site's sums disagree with the calculator's totals)
  GET /api/factory/costs                the keys published, with their dates
  GET /api/factory/costs/{key}          the inputs as published
  GET /api/factory/costs/{key}/totals   the plan in force worked out: every case's lines and
                                        totals, and the fair range
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Body, HTTPException, Query, Request, Response
from starlette.concurrency import run_in_threadpool

from app.api.deps import DBSession
from app.api.routers.ui_factory import _plan
from app.api.routers.ui_factory_viewer import capped_body
from app.api.routers.ui_helpers import _get_user
from app.factory import costs as rc
from app.factory import costs_store, store, viewer_data, viewer_feedback, viewer_store
from app.factory.access import is_editor
from app.factory.materials import MODES, Book, js_number
from app.models.factory import FactoryPlanFeedback
from app.models.org import MembershipStatus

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


# --- the 3D home viewer ----------------------------------------------------------------------


async def _let_in(request: Request, session: DBSession) -> None:
    """The key, or an account that has been let in to its organisation: ``/api/`` skips the site's
    own check of that (main.py, the onboarding guard)."""
    if getattr(request.state, "auth_via", None) == "api_key":
        return
    user = await _get_user(session, request)
    if (
        user is None or not user.is_active or user.org_id is None
        or user.membership_status == MembershipStatus.PENDING
    ):
        raise HTTPException(status_code=403, detail="this account cannot see the plan's 3D home")


@router.put("/plans/{design_key}/viewer")
async def publish_viewer(request: Request, session: DBSession, design_key: str) -> dict[str, Any]:
    if getattr(request.state, "auth_via", None) != "api_key":
        raise HTTPException(status_code=403, detail="publishing a 3D home takes the API key")
    _key(design_key)
    if _plan(design_key) is None:
        raise HTTPException(status_code=404, detail=f"no plan called {design_key} in the catalog")
    raw = await capped_body(request, viewer_data.MAX_BYTES)
    if raw is None:
        raise HTTPException(status_code=422, detail=f"the file is over {viewer_data.MAX_BYTES} bytes")
    try:
        body = json.loads(raw)
    except (ValueError, RecursionError):
        raise HTTPException(status_code=422, detail="the file is not JSON") from None
    errors = viewer_data.check(body)
    if not errors and body["design_key"] != design_key:
        errors = [f"design_key: the file is for {body['design_key']}, not {design_key}"]
    if errors:
        raise HTTPException(status_code=422, detail=errors)
    row = await viewer_store.publish(session, design_key, body)
    await session.commit()
    return {
        "design_key": design_key,
        "size": row.size,
        "stored_sizes": await viewer_store.stored_sizes(session, design_key),
        "bytes": len(row.body.encode()),
        "sha256": row.sha256,
        "published_at": row.published_at.isoformat(),
    }


@router.get("/plans/{design_key}/viewer")
async def read_viewer(
    request: Request, session: DBSession, design_key: str, size: str | None = Query(None, max_length=24)
) -> Response:
    """The file as published."""
    await _let_in(request, session)
    home = await viewer_store.get_home(session, _key(design_key), size)
    if home is None:
        raise HTTPException(status_code=404, detail=f"no 3D home published for {design_key}")
    headers = {"ETag": f'"{home.sha256}"', "Cache-Control": "private, no-cache", "X-Content-Type-Options": "nosniff"}
    if request.headers.get("If-None-Match", "").removeprefix("W/") == headers["ETag"]:
        return Response(status_code=304, headers=headers)
    return Response(home.body, media_type="application/json", headers=headers)


# --- notes sent from the 3D home viewer ----------------------------------------------------------


@router.get("/feedback")
async def read_feedback(
    request: Request,
    session: DBSession,
    design_key: str | None = Query(None),
    unread: bool = Query(False),
    limit: int = Query(50, ge=1, le=200),
) -> dict[str, Any]:
    """Notes, oldest first. Reading them here does not mark them read."""
    if getattr(request.state, "auth_via", None) != "api_key":
        raise HTTPException(status_code=403, detail="reading the notes takes the API key")
    rows, more = await viewer_feedback.notes(
        session, design_key=None if design_key is None else _key(design_key), unread=unread, limit=limit
    )
    return {
        "more": more,
        "notes": [
            {
                "id": str(r.id),
                "design_key": r.design_key,
                "account": r.account,
                "read_at": r.read_at.isoformat() if r.read_at else None,
                "pictures": [f"/api/factory/feedback/{r.id}/pictures/{i}" for i in range(1, len(r.pictures) + 1)],
                "note": viewer_feedback.as_sent(r),
            }
            for r in rows
        ],
    }


@router.post("/feedback/{feedback_id}/read")
async def mark_feedback_read(request: Request, session: DBSession, feedback_id: UUID) -> dict[str, Any]:
    if getattr(request.state, "auth_via", None) != "api_key":
        raise HTTPException(status_code=403, detail="marking a note read takes the API key")
    row = await session.get(FactoryPlanFeedback, feedback_id)
    if row is None:
        raise HTTPException(status_code=404, detail="no such note")
    if row.read_at is None:
        row.read_at = datetime.now(timezone.utc)
        await session.commit()
    return {"id": str(row.id), "read_at": row.read_at.isoformat()}


@router.get("/feedback/{feedback_id}/pictures/{number}")
async def read_feedback_picture(
    request: Request, session: DBSession, feedback_id: UUID, number: int
) -> Response:
    if getattr(request.state, "auth_via", None) != "api_key" and not is_editor(await _get_user(session, request)):
        raise HTTPException(status_code=403, detail="only the editor account or the key can open a note's picture")
    row = await session.get(FactoryPlanFeedback, feedback_id)
    raw = await run_in_threadpool(viewer_feedback.picture, row, number) if row is not None else None
    if raw is None:
        raise HTTPException(status_code=404, detail="no such picture")
    return Response(raw, media_type="image/jpeg", headers={
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
        "Content-Disposition": f'inline; filename="picture-{number}.jpg"',
        "Cache-Control": "private, no-store",
    })


# --- the Factory tab's running costs --------------------------------------------------------


def _cost_key(key: str) -> str:
    if not costs_store.COST_KEY.match(key):
        raise HTTPException(status_code=400, detail="key must be lower-case letters, digits, '_', '-' or '.'")
    return key


@router.put("/costs/{key}")
async def publish_costs(
    request: Request, session: DBSession, key: str, payload: dict[str, Any] = Body(...)
) -> dict[str, Any]:
    """Publish the inputs ``factory_sim.costs.page.page_data`` builds; ``source`` may ride along."""
    if getattr(request.state, "auth_via", None) != "api_key":
        raise HTTPException(status_code=403, detail="publishing running-cost inputs takes the API key")
    _cost_key(key)
    data = dict(payload)
    source = str(data.pop("source", "") or "")
    errors = costs_store.check_inputs(data)
    if errors:
        raise HTTPException(status_code=422, detail=errors)
    row = await costs_store.publish_inputs(session, key, data, source)
    await session.commit()
    plan = rc.all_cases(data, rc.plan_state(data))
    return {
        "key": key,
        "published_at": row.published_at.isoformat(),
        "people": len(data["plan"]["people"]),
        "machines": len(data["machines"]),
        "year": {c: plan["cases"][c]["totals"]["year"] for c in rc.CASES},
    }


@router.get("/costs")
async def list_costs(session: DBSession) -> dict[str, Any]:
    return {"keys": [{"key": k, "published_at": at.isoformat()} for k, at in await costs_store.list_keys(session)]}


@router.get("/costs/{key}")
async def read_costs(session: DBSession, key: str) -> dict[str, Any]:
    row = await costs_store.get_inputs(session, _cost_key(key))
    if row is None:
        raise HTTPException(status_code=404, detail=f"no running-cost inputs published under {key}")
    return {"key": key, "source": row.source, "published_at": row.published_at.isoformat(), "data": row.data}


@router.get("/costs/{key}/totals")
async def read_cost_totals(session: DBSession, key: str) -> dict[str, Any]:
    row = await costs_store.get_inputs(session, _cost_key(key))
    if row is None:
        raise HTTPException(status_code=404, detail=f"no running-cost inputs published under {key}")
    data = row.data
    plan = rc.all_cases(data, rc.plan_state(data))
    return {
        "key": key,
        "published_at": row.published_at.isoformat(),
        "agrees_with_calculator": rc.check_failures(data, plan) == [],
        "range": plan["range"],
        "cases": {
            c: {"headcount": r["headcount"], "totals": r["totals"], "lines": r["lines"]}
            for c, r in plan["cases"].items()
        },
    }
