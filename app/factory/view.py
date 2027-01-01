"""What the Materials view shows: the old page's render functions, as data for its template.

``workspace()`` builds everything ``app/templates/factory/_materials_ws.html``
draws: the settings bar, the totals, the site container, the Items or
Suppliers view (filtered and searched), open items with their options in the
order fixed when they were opened, and the add forms. The words, the chips and
the number formats are the old page's (render, renderBox, renderItems,
itemRow, siteCell, bulkRow, detail, renderSuppliers, renderDormant).
"""

from __future__ import annotations

import json
from functools import cmp_to_key
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.factory.domains import domains_of
from app.factory.materials import (
    DAYS,
    EXTRAS,
    FILTERS,
    HELP,
    RIDES_WORDS,
    ROUTES,
    SOLD,
    WHERE,
    Book,
    Choice,
    _cmp_text,
    js_number,
    js_round,
    js_str,
    link_of,
    money,
    num_ok,
    plural,
    qfmt,
    truthy,
    whole,
)
from app.factory.store import new_doc_id

_FILTER_KEYS = {k for k, _ in FILTERS}


@dataclass
class State:
    """The view state the browser carries between swaps (the old page's globals)."""

    view: str = "items"
    filter: str = "all"
    q: str = ""
    open: list[str] = field(default_factory=list)
    order: dict[str, list[str]] = field(default_factory=dict)
    #: Items edited under this view, filter and search: they stay listed until one of the three changes.
    held: list[str] = field(default_factory=list)
    #: Items whose feedback box is open.
    notes: list[str] = field(default_factory=list)

    @classmethod
    def read(cls, params: Any) -> State:
        def loads(raw: Any, kind: type) -> Any:
            try:
                v = json.loads(raw or "")
            except (TypeError, ValueError):
                return kind()
            return v if isinstance(v, kind) else kind()

        view = params.get("view") or "items"
        flt = params.get("filter") or "all"
        opened = [str(c) for c in loads(params.get("open"), list)]
        order = {str(k): [str(i) for i in v] for k, v in loads(params.get("order"), dict).items() if isinstance(v, list)}
        state = cls(
            view=view if view in ("items", "sup") else "items",
            filter=flt if flt in _FILTER_KEYS else "all",
            q=str(params.get("q") or "")[:200],
            open=list(dict.fromkeys(opened)),
            order=order,
            notes=list(dict.fromkeys(str(c) for c in loads(params.get("notes"), list))),
        )
        held = loads(params.get("held"), dict)
        if held.get("for") == state._shows() and isinstance(held.get("codes"), list):
            state.held = list(dict.fromkeys(str(c) for c in held["codes"]))
        return state

    def _shows(self) -> list[str]:
        """What the held items were held under; the browser sends the new filter with the old hold."""
        return [self.view, self.filter, self.q]

    def hold(self, code: str) -> None:
        """Keep an edited item listed, so its row cannot vanish under the person typing in it."""
        if code not in self.held:
            self.held.append(code)

    def open_item(self, book: Book, code: str) -> None:
        """openItem: open it and fix its options' order for as long as it stays open."""
        if code not in self.open:
            self.open.append(code)
        self.order[code] = [o.get("id") for o in book.sort_opts(book.opts_for(code))]

    def added(self, code: str, oid: str) -> None:
        """A new option or bulk price goes last and stays there while its item is open."""
        if code in self.order:
            self.order[code].append(oid)

    def toggle(self, book: Book, code: str) -> None:
        if code in self.open:
            self.open.remove(code)
            self.order.pop(code, None)
        else:
            self.open_item(book, code)

    def dumps(self) -> dict[str, str]:
        return {
            "open": json.dumps(self.open),
            "order": json.dumps(self.order),
            "notes": json.dumps(self.notes),
            "held": json.dumps({"for": self._shows(), "codes": self.held}),
        }


def _day(at: Any) -> str:
    """A kept UTC time as the day it was where Steph is."""
    try:
        t = datetime.fromisoformat(str(at).replace("Z", "+00:00")).astimezone(ZoneInfo("America/Los_Angeles"))
    except ValueError:
        return ""
    return f"{t.day} {t:%b %Y}"


def _notes(book: Book, code: Any, state: State) -> dict:
    """An item's feedback: whether any is unread, and its notes, newest first, when the box is open."""
    mine = [d for d in book.notes if d.get("code") == code]
    out: dict[str, Any] = {"unread": any(not d.get("readAt") for d in mine), "open": code in state.notes, "list": []}
    if out["open"]:
        out["id"] = new_doc_id()
        for d in sorted(mine, key=lambda d: str(d.get("createdAt") or ""), reverse=True):
            text = str(d.get("text") or "")
            short = " ".join(text.split())
            out["list"].append({
                "day": _day(d.get("createdAt")),
                "text": text,
                "short": short[:140].rstrip() + "…" if len(short) > 140 else "",
                "reply": str(d.get("reply") or ""),
            })
    return out


def shown_now(book: Book, code: str, state: State) -> dict[str, Any] | None:
    """What an item's row says at this moment, for a note about it; None when there is no such item."""
    items = book.all_items()
    it = next((i for i in items if i.get("code") == code), None)
    if it is None:
        it = next((i for i in book.dormant if i.get("code") == code), None)
        if it is None:
            return None
        return {"n": it.get("n"), "item": js_str(it.get("item") or code), "shown": {"dormant": True, "left": js_str(it.get("left") or "")}}
    row = _item_row(book, it, book.choose(items).get(code), state)
    shown: dict[str, Any] = {
        "need": row["need"],
        "buy": f"{row['buy']['sup']}, {row['buy']['how']}" if row["buy"] else "",
        "cost": row["cost"],
    }
    if row["detail"]:
        shown["options"] = [
            {"id": r["id"], "bulk": True, "qty": r["qty"], "price": r["price"], "status": r["status"][1], "notes": r["notes"]}
            if r["bulk"] else
            {"id": r["id"], "supplier": book.sup_name(r["supplier"]), "kind": js_str(r["kind"]), "chosen": r["best"]}
            | {k: r[k] for k in ("pack", "price", "per", "cost", "sku", "notes")}
            for r in row["detail"]["rows"]
        ]
    return {"n": it.get("n"), "item": row["item"], "shown": shown}


def _chip_stage(stage: Any) -> str | None:
    if not truthy(stage) or stage == "-":
        return None
    return js_str(stage).split(",")[0]


def _units_of(o: dict, base: Any) -> str:
    if o.get("kind") == "pack" and js_number(o.get("pack")) != 1:
        return "packs of " + js_str(o.get("pack"))
    return js_str(base) if base is not None else "undefined"


def _site_cell(book: Book, it: dict) -> dict | None:
    line = book.site_line(it.get("code"))
    if not line:
        return None
    m = book.site_mine(it)
    sug = qfmt(line.get("suggest"))
    return {
        "mine": m,
        "value": "" if m is None else js_str(m),
        "suggest": sug,
        "why": line.get("why") or "",
        "where": RIDES_WORDS.get(line.get("rides"), line.get("rides")),
    }


def _bulk_row(book: Book, o: dict, it: dict, q: Any, x: Choice | None) -> dict:
    base = book.base_of(o)
    unit = plural(_units_of(base, it.get("base")) if base else js_str(it.get("base")))
    one = "pack" if base and base.get("kind") == "pack" and js_number(base.get("pack")) != 1 else js_str(it.get("base"))
    bc = book.opt_cost(base, q) if base else None
    on = bool(bc and bc.bulk and bc.bulk.get("id") == o.get("id"))
    size = max(1e-9, js_number(base.get("pack")) or 1) if base and base.get("kind") == "pack" else 1
    no_qty = not js_number(o.get("bulkQty")) > 0
    no_price = not num_ok(o.get("price"))
    if not base:
        status = ("warn", "its line was removed")
    elif no_qty:
        status = ("warn", "fill in how many")
    elif no_price:
        status = ("warn", "fill in the price")
    elif on:
        status = ("on", money(bc.cost))
    elif bc and bc.count + 1e-9 >= js_number(o.get("bulkQty")):
        status = ("soft", "reached; a lower bulk price applies")
    elif bc:
        status = ("soft", "not reached: this order buys " + js_str(bc.count))
    else:
        status = ("none", "—")
    return {
        "bulk": True,
        "o": o,
        "id": o.get("id"),
        "best": bool(x and on and base and x.option.get("id") == base.get("id")),
        "unit": unit,
        "one": one,
        "no_qty": no_qty,
        "no_price": no_price,
        "qty": js_str(o.get("bulkQty")),
        "price": js_str(o.get("price")),
        "notes": js_str(o.get("notes")),
        "each": money(js_number(o.get("price")) / size) if num_ok(o.get("price")) else "—",
        "status": status,
    }


def _detail(book: Book, it: dict, x: Choice | None, state: State) -> dict:
    q = book.need(it)
    ordr = state.order.get(it.get("code")) or []

    def pos(o: dict) -> int:
        return ordr.index(o.get("id")) if o.get("id") in ordr else 10**9

    os_ = sorted(book.opts_for(it.get("code")), key=lambda o: (pos(o), js_str(o.get("createdAt") or "")))

    def bulk_of(oid: Any) -> list[dict]:
        kids = [b for b in os_ if b.get("kind") == "bulk" and book.base_of(b) and book.base_of(b).get("id") == oid]

        def qty(b: dict) -> float:
            v = js_number(b.get("bulkQty"))
            return v if truthy(v) else float("inf")

        return sorted(kids, key=lambda b: (pos(b), qty(b), js_str(b.get("createdAt") or "")))

    rows: list[dict] = []
    for o in os_:
        if o.get("kind") == "bulk":
            continue
        c = book.opt_cost(o, q)
        link = link_of(o.get("sku"))
        rows.append({
            "bulk": False,
            "o": o,
            "id": o.get("id"),
            "best": bool(x and x.option.get("id") == o.get("id")),
            "supplier": o.get("supplier"),
            "kind": o.get("kind"),
            "pack": js_str(o.get("pack")) if o.get("kind") == "pack" else "",
            "price": js_str(o.get("price")),
            "per": (money(c.per_unit) if c else "—"),
            "per_bulk": bool(c and c.bulk),
            "cost": money(c.cost) if c else "—",
            "sku": js_str(o.get("sku")),
            "link": link,
            "notes": js_str(o.get("notes")),
        })
        rows.extend(_bulk_row(book, b, it, q, x) for b in bulk_of(o.get("id")))
    rows.extend(_bulk_row(book, b, it, q, x) for b in os_ if b.get("kind") == "bulk" and not book.base_of(b))

    def sel(vals: tuple[str, ...], cur: Any) -> list[tuple[str, bool]]:
        out = [(v, v == cur) for v in vals]
        if cur not in vals:
            out.append((js_str(cur) if cur is not None else "", True))
        return out

    pack = it.get("pack")
    return {
        "rows": rows,
        "where": sel(WHERE, it.get("where")),
        "extras": sel(EXTRAS, it.get("extras")),
        "route": sel(ROUTES, it.get("route")),
        "stage": js_str(it.get("stage")) if it.get("stage") is not None else "",
        "stops": js_str(it.get("stops")) if it.get("stops") is not None else "",
        "unit_note": js_str(it.get("unit")) + (f" ({js_str(pack)} {js_str(it.get('base'))})" if js_number(pack) > 1 else ""),
        "how": js_str(it.get("how")) if it.get("how") is not None else "",
        "src": js_str(it.get("src")) if it.get("src") is not None else "",
        "exact_pod": qfmt(it.get("qtyPod")),
        "exact_order": qfmt(book.need_exact(it)),
        "ordered": qfmt(q),
        "per_pod": truthy(it.get("per_pod")),
    }


def _item_row(book: Book, it: dict, x: Choice | None, state: State) -> dict:
    code = it.get("code")
    o = x.option if x else None
    if x:
        if o.get("kind") == "measure":
            buy_how = qfmt(x.cost.count) + " " + js_str(it.get("base"))
        else:
            per = it.get("base") if o.get("kind") == "single" or js_number(o.get("pack")) == 1 else "pack of " + js_str(o.get("pack"))
            buy_how = js_str(x.cost.count) + " × " + js_str(per)
    n = len(book.opts_for(code))
    is_open = code in state.open
    return {
        "it": it,
        "code": code,
        "n": js_str(it.get("n")),
        "item": js_str(it.get("item")),
        "spec": js_str(it.get("spec")),
        "where": js_str(it.get("where")) if truthy(it.get("where")) else "?",
        "stage": _chip_stage(it.get("stage")),
        "need": qfmt(book.need(it)) + " " + js_str(it.get("base")),
        "buy": ({"sup": book.sup_name(o.get("supplier")), "how": buy_how} if x else None),
        "cost": money(x.cost.cost) if x else "—",
        "site": _site_cell(book, it),
        "n_opts": n,
        "open": is_open,
        "detail": _detail(book, it, x, state) if is_open else None,
        "fb": _notes(book, code, state),
    }


def _box(book: Book, items: list[dict], pick: dict[str, Choice]) -> dict | None:
    t = book.box_totals(items, pick)
    if t is None:
        return None

    def pct(v: float) -> str:
        return js_str(int(js_round(100 * v / t.inside))) + "%"

    swap = truthy(t.swap_tubs)
    help_ = (
        f"The box also holds the planned work for the four homes ({js_str(t.tubs)} tubs, the loose "
        "items and the shelf); that part is fixed here."
        + (
            f" The rough-in and later phases' {js_str(t.swap_tubs)} tubs come by van just before rough-in, "
            f"and the van takes the first {js_str(t.tubs)} back."
            if swap else ""
        )
        + " Change an item's site stock in its row to see the box shrink or grow. Your number wins over "
        "Claude's suggestion; clear it to go back to the suggestion. Sizes and weights are estimates."
    )
    return {
        "stats": [
            {
                "over": t.leave_v > t.inside,
                "value": f"{whole(t.leave_v)} cu ft",
                "label": f"Leaves the factory in the box, of {whole(t.inside)} cu ft ({pct(t.leave_v)})",
            },
            {
                "over": t.leave_w > t.check,
                "value": f"{whole(t.leave_w)} lb",
                "label": f"Contents when it leaves; the trailer and crane checks used {whole(t.check)} lb",
            },
            {
                "over": t.most_v > t.inside,
                "value": f"{whole(t.most_v)} cu ft",
                "label": (
                    "Most it holds, once "
                    + ("the van has swapped in the later phases and " if swap else "")
                    + f"the spares that come later are in ({pct(t.most_v)}), {whole(t.most_w)} lb"
                ),
            },
            {
                "over": False,
                "value": js_str(t.lines),
                "label": f"Items with site stock; about {money(t.value)} a site"
                + (f", {t.unpriced} not priced yet" if t.unpriced else ""),
            },
        ],
        "help": help_,
    }


def _suppliers(book: Book, by_sup: dict[str, float]) -> dict:
    def offered(sid: str) -> int:
        return len({o.get("code") for o in book.options if (o.get("supplier") or "") == sid})

    def rank_or(s: dict) -> float:
        v = js_number(s.get("rank"))
        return v if truthy(v) else 999

    def cmp(a: dict, b: dict) -> int:
        d = rank_or(a) - rank_or(b)
        if d:
            return (d > 0) - (d < 0)
        return _cmp_text(js_str(a.get("name")), js_str(b.get("name")))

    rows = [
        {
            "id": s.get("id"),
            "name": js_str(s.get("name")),
            "website": ", ".join(domains_of(s)),
            "rank": js_str(s.get("rank")),
            "day": s.get("day"),
            "win": js_str(s.get("win")),
            "notes": js_str(s.get("notes")),
            "offered": offered(s.get("id")),
            "in_order": money(by_sup.get(s.get("id"), 0)),
        }
        for s in sorted(book.suppliers, key=cmp_to_key(cmp))
    ]
    none = None
    if any(not truthy(o.get("supplier")) for o in book.options):
        none = {"offered": offered(""), "in_order": money(by_sup.get("", 0))}
    return {"rows": rows, "none": none}


def workspace(book: Book, state: State, *, can_write: bool) -> dict[str, Any]:
    """Everything the workspace partial draws for one state."""
    s = book.settings
    items = book.all_items()
    pick = book.choose(items)
    total, by_sup = book.totals(pick)
    homes = book.homes
    ctx: dict[str, Any] = {
        "state": state,
        "state_json": state.dumps(),
        "can_write": can_write,
        "mode": s.get("mode"),
        "help": HELP.get(s.get("mode"), ""),
        "tol": js_str(s.get("tol")),
        "homes": js_str(s.get("homes")),
        "total": money(total),
        "total_label": f"Order total, {js_str(s.get('homes'))} home{'' if homes == 1 else 's'}",
        "per_home": money(total / homes) if homes else money(float("nan")),
        "priced": f"{len(pick)} / {len(items)}",
        "n_sup": len(by_sup),
        "box": _box(book, items, pick),
        "filters": FILTERS,
        "days": DAYS,
        "sold": SOLD,
        "suppliers": [(sp.get("id"), js_str(sp.get("name"))) for sp in book.suppliers],
    }
    if state.view == "sup":
        ctx["sup"] = _suppliers(book, by_sup)
        return ctx
    q = state.q.strip().lower()
    if state.filter == "dormant":
        ctx["dormant"] = [
            {
                "n": js_str(it.get("n")),
                "item": js_str(it.get("item") or it.get("code")),
                "spec": js_str(it.get("spec")),
                "code": js_str(it.get("code")),
                "cat": js_str(it.get("cat") or ""),
                "left": js_str(it.get("left") or ""),
                "saved": len(book.opts_for(it.get("code"))),
                "fb": _notes(book, it.get("code"), state),
            }
            for it in book.shown_dormant(q)
        ]
        return ctx
    groups = []
    for cat, its in book.shown(items, state.filter, q, keep=state.held).items():
        sub = 0.0
        for it in its:
            sub = sub + (pick[it.get("code")].cost.cost if it.get("code") in pick else 0)
        groups.append({
            "cat": cat,
            "sub": money(sub),
            "rows": [_item_row(book, it, pick.get(it.get("code")), state) for it in its],
        })
    ctx["groups"] = groups
    return ctx
