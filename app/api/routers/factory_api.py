"""Factory pages API: Factory-Sim publishes a plan's buying list; agents read the plan's materials.

Behind ``/api/``, so a caller needs the X-API-Key (scripts, Factory-Sim) or a
signed-in session. Publishing the list takes the key: it is the factory model's
output, not something a browser account sets. Steph's own documents (options,
suppliers, settings, per-item edits, added items) are changed only on the
Materials page, by the editor account; here they are read, as the dated copy an
agent takes when asked to re-run (DECISIONS O-pages: never a live stream).

The Factory key (``FACTORY_API_KEY``) opens the materials calls below and the Materials page itself
(app.api.routers.ui_factory), to read and to change, and nothing else.

Kept out of the OpenAPI schema, so the site's MCP server does not turn the
publish route into a tool.

Routes:
  PUT /api/factory/plans/{design_key}/materials/list   publish the list (key only)
  GET /api/factory/plans/{design_key}/materials/list   the published list
  GET /api/factory/plans/{design_key}/materials/db     Steph's documents, by collection and id
  GET /api/factory/plans/{design_key}/materials/order  the order the page shows (mode, homes, tol)
  PUT /api/factory/plans/{design_key}/materials/notes       mark notes read, ``{"read": [ids]}`` (key only)
  PUT /api/factory/plans/{design_key}/materials/notes/{id}  one note: ``read`` true or false, ``reply`` (key only)

The feedback notes sent from the page come with the other documents, under ``notes``, to the key
and the editor account only, as on the page.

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

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Body, HTTPException, Query, Request

from app.api.deps import DBSession
from app.api.routers.ui_factory import _plan
from app.api.routers.ui_helpers import _get_user
from app.factory import costs as rc
from app.factory import costs_store, store
from app.factory.access import is_editor
from app.factory.materials import MODES, Book, js_number

router = APIRouter(prefix="/api/factory", tags=["factory"], include_in_schema=False)


#: A reply is a line or two under the note, not a report.
REPLY_MAX = 1000

#: Who publishes a list and reads and answers the notes: the full key, or the Factory key (app.api.main).
_KEYS = ("api_key", "factory_key")


def _key(design_key: str) -> str:
    if not store.DESIGN_KEY.match(design_key):
        raise HTTPException(status_code=400, detail="design_key must be id@version, e.g. pod80x25@3")
    return design_key


@router.put("/plans/{design_key}/materials/list")
async def publish_list(
    request: Request, session: DBSession, design_key: str, payload: dict[str, Any] = Body(...)
) -> dict[str, Any]:
    if getattr(request.state, "auth_via", None) not in _KEYS:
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
async def read_db(request: Request, session: DBSession, design_key: str) -> dict[str, Any]:
    """Every document, ``{collection: {id: doc}}`` -- the old page database's own shape.

    The notes, which name their sender, are left out for a signed-in account that is not the editor.
    """
    docs = await store.get_docs(session, _key(design_key))
    if getattr(request.state, "auth_via", None) not in _KEYS and not is_editor(await _get_user(session, request)):
        docs.pop("notes", None)
    return {"design_key": design_key, "read_at": datetime.now(timezone.utc).isoformat(), **docs}


def _key_only(request: Request) -> None:
    if getattr(request.state, "auth_via", None) not in _KEYS:
        raise HTTPException(status_code=403, detail="answering notes takes the API key")


@router.put("/plans/{design_key}/materials/notes")
async def read_notes(
    request: Request, session: DBSession, design_key: str, payload: dict[str, Any] = Body(...)
) -> dict[str, Any]:
    """Mark several notes read at once; one id that is not there and none is marked."""
    _key_only(request)
    ids = payload.get("read")
    if set(payload) != {"read"} or not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        raise HTTPException(status_code=422, detail='the body is {"read": [note ids]}')
    notes = (await store.get_docs(session, _key(design_key)))["notes"]
    missing = [i for i in ids if i not in notes]
    if missing:
        raise HTTPException(status_code=404, detail=f"no note {missing[0][:80]} for {design_key}")
    now = store.now_iso()
    for i in dict.fromkeys(ids):
        if not notes[i].get("readAt"):
            await store.put_doc(session, design_key, "notes", i, {**notes[i], "readAt": now, "updatedAt": now})
    await session.commit()
    return {"design_key": design_key, "read": list(dict.fromkeys(ids))}


@router.put("/plans/{design_key}/materials/notes/{note_id}")
async def answer_note(
    request: Request, session: DBSession, design_key: str, note_id: str, payload: dict[str, Any] = Body(...)
) -> dict[str, Any]:
    """Mark one note read or unread, or answer it: the reply is shown under the note."""
    _key_only(request)
    read, reply = payload.get("read"), payload.get("reply")
    if not payload or set(payload) - {"read", "reply"}:
        raise HTTPException(status_code=422, detail="give read, reply or both, and nothing else")
    if "read" in payload and not isinstance(read, bool):
        raise HTTPException(status_code=422, detail="read must be true or false")
    if "reply" in payload and (not isinstance(reply, str) or len(reply) > REPLY_MAX or "\x00" in reply):
        raise HTTPException(status_code=422, detail=f"reply must be text of at most {REPLY_MAX} characters")
    note = (await store.get_docs(session, _key(design_key)))["notes"].get(note_id)
    if note is None:
        raise HTTPException(status_code=404, detail=f"no note {note_id[:80]} for {design_key}")
    now = store.now_iso()
    if "read" in payload:
        note["readAt"] = (note.get("readAt") or now) if read else None
    if "reply" in payload:
        note["reply"] = reply.strip()
        note["repliedAt"] = now if note["reply"] else None
    note["updatedAt"] = now
    await store.put_doc(session, design_key, "notes", note_id, note)
    await session.commit()
    return {"id": note_id, **note}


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
