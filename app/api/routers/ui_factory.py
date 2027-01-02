"""Factory pages: the Materials view under each plan (Factory-Sim, DECISIONS O-pages).

The pod's buying list -- every item, how much a pod needs, the ways it can be
bought -- used to be a page of its own (the Materials & Suppliers page). It now
sits under the plan it belongs to, ``/flats/plans/{design_key}/materials``,
with all of that page's behaviour: the Items and Suppliers views, the filters
and search, how suppliers are chosen (cheapest, preferred within a tolerance,
fewest suppliers), the number of homes ordered for, each item's buying options
and bulk prices, items added by hand, per-item edits, site stock and the site
container's totals, and the CSV.

The plan's list is published by Factory-Sim through ``/api/factory`` and is
keyed by the full design key, version included: a plan with nothing published
shows nothing to adjust, and a new version starts empty. Only the editor
account (``settings.factory_editor_email``) and the Factory agent's key
(``settings.factory_api_key``) may change anything; every other signed-in
account sees the page read-only.

HTMX: the workspace (``#mat-ws``) is one server-rendered partial. Viewing
changes (tab, filter, search, opening an item) are GETs; edits are POSTs. They
go one at a time, in order, and the page's script (``_materials_js.html``)
puts only what changed in place, so nothing moves and no typing is lost. The
view state the old page held in memory (which items are open and their
options' order) rides in a small hidden form and comes back with every swap. So
do the items edited under the current filter and search, which stay listed until
the filter, the search or the tab changes.

Routes: /flats/plans/{design_key}/materials, /flats/plans/{design_key}/materials/ws
(GET view, POST edit), /flats/plans/{design_key}/materials.csv
"""

from __future__ import annotations

import hashlib
import math
import re
from functools import lru_cache
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import DBSession
from app.api.routers.ui_helpers import _base_ctx, _get_counts, _get_user, templates
from app.factory import store
from app.factory.access import is_editor
from app.factory.domains import read_website, supplier_for, taken_by
from app.factory.materials import (
    DAYS,
    MODES,
    Book,
    csv_text,
    js_number,
    js_round,
    new_bulk,
    new_option,
    number_or_none,
)
from app.factory.view import State, shown_now, workspace

router = APIRouter(include_in_schema=False)

READ_ONLY = "You can view this page but not change it."
SAVES = "Changes save when you leave a field."
_OPT_FIELDS = {"supplier", "kind", "pack", "price", "sku", "notes", "bulkQty"}
_OPT_NUMBERS = {"pack", "price", "bulkQty"}
_SUP_FIELDS = {"name", "website", "rank", "day", "win", "notes"}
#: A note's length, and the id its form came with.
NOTE_MAX = 4000
_NOTE_FORM = re.compile(r"[a-z0-9]{20}")
_ITEM_FIELDS = {"where", "stage", "stops", "extras", "route"}


@lru_cache(maxsize=1)
def _catalog() -> Any:
    from flats.designs.model import load_catalog

    return load_catalog()


def _plan(design_key: str) -> dict[str, Any] | None:
    try:
        catalog = _catalog()
    except Exception:  # noqa: BLE001 -- a broken catalog must not take the materials page down
        return {"key": design_key, "label": design_key, "status": "unknown"}
    if design_key not in catalog:
        return None
    d = catalog.get(design_key)
    return {"key": d.key, "label": d.label, "status": d.status.value}


def _may_edit(request: Request, user: Any) -> bool:
    """The editor's own account, or the Factory agent's key (app.api.main)."""
    return getattr(request.state, "auth_via", None) == "factory_key" or is_editor(user)


def _urls(design_key: str) -> dict[str, str]:
    base = f"/flats/plans/{design_key}/materials"
    return {"page": base, "ws": base + "/ws", "csv": base + ".csv", "plan": f"/flats/plans/{design_key}"}


def _ws_response(
    request: Request, design_key: str, book: Book, state: State, *, can_write: bool,
    status: str = "", err: bool = False, focus: str = "",
) -> HTMLResponse:
    ctx = workspace(book, state, can_write=can_write)
    ctx.update(
        urls=_urls(design_key), status=status or (SAVES if can_write else READ_ONLY),
        status_err=err, status_say=bool(status), focus=focus,
    )
    return templates.TemplateResponse(request, "factory/_materials_ws.html", ctx)


@router.get("/flats/plans/{design_key}/materials", response_class=HTMLResponse)
async def materials_page(request: Request, session: DBSession, design_key: str) -> HTMLResponse:
    user = await _get_user(session, request)
    dedup_count, conflicts_count = await _get_counts(session)
    plan = _plan(design_key)
    lst = await store.get_list(session, design_key) if plan else None
    can_write = _may_edit(request, user)
    ctx: dict[str, Any] = {
        **_base_ctx(user, dedup_count, "flats_plans", conflicts_count=conflicts_count),
        "plan": plan,
        "design_key": design_key,
        "urls": _urls(design_key),
        "can_write": can_write,
        "published": lst,
    }
    if lst is not None:
        book = store.book_from(lst, await store.get_docs(session, design_key))
        ws = workspace(book, State(), can_write=can_write)
        ws.update(urls=_urls(design_key), status=SAVES if can_write else READ_ONLY, status_err=False, focus="")
        ctx.update(ws)
        ctx["ws"] = True
    return templates.TemplateResponse(
        request, "factory/materials.html", ctx, status_code=200 if plan else 404
    )


@router.get("/flats/plans/{design_key}/materials/ws", response_class=HTMLResponse)
async def materials_view(request: Request, session: DBSession, design_key: str) -> Response:
    """A viewing change: tab, filter, search, or opening and closing an item."""
    user = await _get_user(session, request)
    book = await store.load_book(session, design_key)
    if book is None:
        return HTMLResponse("", status_code=404)
    params = request.query_params
    state = State.read(params)
    toggle = params.get("toggle")
    if toggle and any(it.get("code") == toggle for it in book.all_items()):
        state.toggle(book, toggle)
    can_write, note, focus = _may_edit(request, user), params.get("note"), ""
    if note in state.notes:
        state.notes.remove(note)
    elif note and can_write and any(it.get("code") == note for it in [*book.all_items(), *book.dormant]):
        state.notes.append(note)
        state.hold(note)
        focus = f"fb-{note}-text"
    return _ws_response(request, design_key, book, state, can_write=can_write, focus=focus)


@router.post("/flats/plans/{design_key}/materials/ws", response_class=HTMLResponse)
async def materials_edit(request: Request, session: DBSession, design_key: str) -> Response:
    """An edit. Saved only for the editor; everyone else is told the page is read-only."""
    user = await _get_user(session, request)
    book = await store.load_book(session, design_key)
    if book is None:
        return HTMLResponse("", status_code=404)
    form = await request.form()
    state = State.read(form)
    can_write = _may_edit(request, user)
    code = _edited_item(book, form) if can_write else None
    if code is not None:
        state.hold(code)
    try:
        status, err, focus = await _apply(session, design_key, book, state, form, can_write, user)
        await session.commit()
    except Exception:  # noqa: BLE001 -- the page says it did not save; the log has the cause
        await session.rollback()
        import logging

        logging.getLogger(__name__).exception("factory materials edit failed (%s)", design_key)
        status, err, focus = "A change did not save. Check your connection and try again.", True, ""
    book = await store.load_book(session, design_key)
    return _ws_response(
        request, design_key, book, state, can_write=can_write, status=status, err=err, focus=focus
    )


def _edited_item(book: Book, form: Any) -> str | None:
    """The item an edit belongs to: named outright, or the one its buying option is for."""
    act, code = form.get("act"), None
    if act in ("item", "site", "addopt"):
        code = form.get("code")
    elif act in ("opt", "addbulk", "delopt"):
        code = next((o.get("code") for o in book.options if o.get("id") == form.get("id")), None)
    return code if any(it.get("code") == code for it in book.all_items()) else None


def _plain(text: str) -> str:
    """Typed text as kept: one kind of line end, no characters a database refuses."""
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "").strip()


def _website(text: str, suppliers: list[dict], but: str | None = None) -> tuple[str, str]:
    """A Website field as it is kept (domains only), and why it is refused ("" when it is not)."""
    domains, bad = read_website(text)
    if bad is not None:
        return "", f"{bad[:80]} is not a website."
    taken = taken_by(domains, suppliers, but)
    if taken:
        return "", f"{taken[1].get('name') or 'Another supplier'} already has {taken[0]}."
    return ", ".join(domains), ""


def _stamp(body: dict) -> dict:
    body["updatedAt"] = store.now_iso()
    return body


def _body(doc: dict) -> dict:
    return {k: v for k, v in doc.items() if k != "id"}


async def _save_settings(session: AsyncSession, key: str, book: Book) -> None:
    await store.put_doc(session, key, "settings", "main", _stamp(dict(book.settings)))


async def _apply(
    session: AsyncSession, key: str, book: Book, state: State, form: Any, can_write: bool, user: Any
) -> tuple[str, bool, str]:
    """Carry out one edit, as the old page's handlers did. Returns (status, is_error, focus id)."""
    act = form.get("act") or ""
    value = form.get("value")
    value = "" if value is None else str(value)

    if act == "mode":
        if not can_write:
            return "You can view this page but not change the mode.", True, ""
        mode = form.get("mode")
        if mode in MODES:
            book.settings["mode"] = mode
            await _save_settings(session, key, book)
        return "", False, ""
    if act == "addsup" and not can_write:
        return "Adding suppliers needs edit access to this page.", True, ""
    if act == "additem" and not can_write:
        return "Adding items needs edit access to this page.", True, ""
    if not can_write:
        return READ_ONLY, True, ""

    if act == "note":
        code, text = str(form.get("code") or ""), _plain(str(form.get("text") or ""))
        now = shown_now(book, code, state)
        if now is None:
            return "", False, ""
        if not text:
            return "Write the note first.", True, f"fb-{code}-text"
        if len(text) > NOTE_MAX:
            return f"A note can be {NOTE_MAX:,} characters; this one is {len(text):,}.", True, f"fb-{code}-text"
        sent = str(form.get("nid") or "")
        if not _NOTE_FORM.fullmatch(sent):
            sent = store.new_doc_id()
        at = store.now_iso()
        # the same words from the same box are the same note, however often they arrive
        nid = hashlib.sha256(f"{sent}\n{code}\n{text}".encode()).hexdigest()[:20]
        await store.add_doc(session, key, "notes", nid, {
            "code": code, "design_key": key, **now, "text": text, "filter": state.filter, "q": state.q,
            "by": user.email if user else "Factory agent", "createdAt": at, "updatedAt": at, "readAt": None, "reply": "", "repliedAt": None,
        })
        if code in state.notes:
            state.notes.remove(code)
        return "Sent.", False, ""
    if act == "tol":
        v = js_number(value)
        if math.isnan(v) or v < 0:
            return "", False, ""
        book.settings["tol"] = number_or_none(value)
        await _save_settings(session, key, book)
        return "", False, ""
    if act == "homes":
        v = js_round(js_number(value)) if value.strip() else math.nan
        if not v >= 1:
            return "", False, ""
        book.settings["homes"] = int(v)
        await _save_settings(session, key, book)
        return "", False, ""

    if act == "opt":
        oid, f = form.get("id"), form.get("f")
        o = next((x for x in book.options if x.get("id") == oid), None)
        if o is None or f not in _OPT_FIELDS:
            return "", False, ""
        v: Any = value
        if f in _OPT_NUMBERS:
            v = number_or_none(value)
            if v is not None and (math.isnan(v) or v < 0):
                return "", False, ""
        o[f] = v
        if f == "kind" and v != "pack":
            o["pack"] = 1
        if f == "sku" and o.get("kind") != "bulk" and not o.get("supplier"):
            o["supplier"] = supplier_for(value, book.suppliers) or ""
        await store.put_doc(session, key, "options", oid, _stamp(_body(o)))
        return "", False, ""
    if act == "sup":
        sid, f = form.get("id"), form.get("f")
        s = next((x for x in book.suppliers if x.get("id") == sid), None)
        if s is None or f not in _SUP_FIELDS:
            return "", False, ""
        if f == "rank":
            r = number_or_none(value)
            s[f] = None if r is None or not math.isfinite(r) else r
        elif f == "website":
            s[f], why = _website(value, book.suppliers, but=sid)
            if why:
                return why, True, ""
        elif f == "day":
            s[f] = value if value in DAYS else ""
        else:
            s[f] = value
        await store.put_doc(session, key, "suppliers", sid, _stamp(_body(s)))
        return "", False, ""
    if act in ("item", "site"):
        code = form.get("code")
        if not any(it.get("code") == code for it in book.all_items()):
            return "", False, ""
        if act == "site":
            raw = value.strip()
            v = None if raw == "" else number_or_none(raw)
            if v is not None and (not math.isfinite(v) or v < 0):
                return "Site stock must be a number of 0 or more, or blank for the suggestion.", True, ""
            f = "siteStock"
        else:
            f = form.get("f")
            if f not in _ITEM_FIELDS:
                return "", False, ""
            v = value
        cur = dict(book.over.get(code) or {})
        cur[f] = v
        await store.put_doc(session, key, "items", code, _stamp(cur))
        return "", False, ""
    if act == "addopt":
        code = form.get("code")
        it = next((i for i in book.all_items() if i.get("code") == code), None)
        if it is None:
            return "", False, ""
        if code not in state.open:
            state.open_item(book, code)
        oid = store.new_doc_id()
        await store.put_doc(session, key, "options", oid, new_option(it, store.now_iso()))
        state.added(code, oid)
        return "Option added. Fill in the supplier and price.", False, f"o-{oid}-supplier"
    if act == "addbulk":
        line = next((o for o in book.options if o.get("id") == form.get("id")), None)
        if line is None:
            return "", False, ""
        oid = store.new_doc_id()
        await store.put_doc(session, key, "options", oid, new_bulk(line, store.now_iso()))
        state.added(line.get("code"), oid)
        return "Bulk price added. Fill in how many and the price.", False, f"o-{oid}-bulkQty"
    if act == "delopt":
        oid = form.get("id")
        if not any(o.get("id") == oid for o in book.options):
            return "", False, ""
        kids = [b.get("id") for b in book.options if b.get("kind") == "bulk" and b.get("of") == oid]
        await store.delete_docs(session, key, "options", [oid, *kids])
        return ("Option and its bulk prices removed." if kids else "Option removed."), False, ""
    if act == "delsup":
        sid = form.get("id")
        if any(o.get("supplier") == sid for o in book.options):
            return "That supplier still has buying options. Move or remove them first.", True, ""
        await store.delete_docs(session, key, "suppliers", [sid])
        return "", False, ""
    if act == "addsup":
        name = str(form.get("ns_name") or "").strip()
        if not name:
            return "Fill in the supplier's name.", True, ""
        website, why = _website(str(form.get("ns_website") or ""), book.suppliers)
        if why:
            return why, True, ""
        rank = number_or_none(str(form.get("ns_rank") or "").strip())
        day = str(form.get("ns_day") or "").strip()
        body = {
            "name": name,
            "rank": None if rank is None or not math.isfinite(rank) else rank,
            "day": day if day in DAYS else "",
            "win": str(form.get("ns_win") or "").strip(),
            "notes": "",
        }
        if website:  # left blank, a known supplier starts with its own
            body["website"] = website
        await store.put_doc(session, key, "suppliers", store.new_doc_id(), _stamp(body))
        return "Supplier added.", False, ""
    if act == "additem":
        g = {k: str(form.get(k) or "").strip() for k in ("ni_cat", "ni_item", "ni_spec", "ni_base", "ni_qty")}
        if not g["ni_cat"] or not g["ni_item"]:
            return "An added item needs a category and a name.", True, ""
        qty = number_or_none(g["ni_qty"])
        n = book.next_number()
        body = {
            "n": n, "cat": g["ni_cat"].lower(), "item": g["ni_item"], "spec": g["ni_spec"],
            "base": g["ni_base"] or "each",
            "qtyHome": None if qty is None or not math.isfinite(qty) else qty,
            "where": "site", "stage": "", "stops": "", "extras": "", "route": "",
        }
        await store.put_doc(session, key, "custom", store.new_doc_id(), _stamp(body))
        return f"Item {n} added.", False, ""
    return "", False, ""


@router.get("/flats/plans/{design_key}/materials.csv")
async def materials_csv(session: DBSession, design_key: str) -> Response:
    book = await store.load_book(session, design_key)
    if book is None:
        return Response("Nothing is published for this plan.", status_code=404, media_type="text/plain")
    mode = book.settings.get("mode") if book.settings.get("mode") in MODES else "cheapest"
    return Response(
        csv_text(book),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="pod-materials-{mode}.csv"'},
    )

