"""The Materials view's calculation: what each item needs, how it is bought, and the order totals.

A port of the old Materials & Suppliers page's script (Factory-Sim
``docs/ops/pages/gen_materials.py``, functions allItems, nextNumber, needExact,
podPacks, need, perPodOf, baseOf, optCost, choose, sortOpts, siteLevel and
boxTotals). One implementation feeds both the page and the read API, and
``tests/factory/test_materials_parity.py`` runs the old script under node on the
same documents to show the two agree item by item.

Inputs are the documents the old page kept (and the site now keeps per plan in
``factory.material_docs``):

* the published list -- ``items`` (the buying items: code, n, qtyPod, per_pod,
  base, ...), ``dormant`` (items no layout needs now), ``units`` (homes in a pod)
  and ``site`` (site-container data: per-line suggested site stock and the box);
* ``options`` (ways to buy an item: single, pack of N, measure, or bulk, a price
  break on another option), ``suppliers``, ``custom`` (items added on the page),
  ``items`` overrides keyed by item code (Steph's edits, siteStock among them)
  and ``settings`` (mode, tol, homes).

Rules (Steph 2026-11-10, B-bomid; carried over unchanged): the exact need is
qtyPod / units x homes, bought rounded up to a whole unit; a per_pod item is
bought in whole packs for each pod (a part pod gets whole packs for its share);
a bulk option lowers its line's cost from bulkQty buying units; modes cheapest,
preferred (highest-ranked preferred supplier within tol % of the cheapest) and
simple (fewest suppliers).

The arithmetic is float on purpose, step for step as the page did it in
JavaScript, so the totals agree to the cent with the page Steph used; money is
formatted, never stored, from these floats. Page details mirrored: JS
Math.round (halves up) in the rounding guard, the 1e-9 slack in pack counts,
bulk thresholds and the tolerance cap, first-wins ties, insertion-ordered
totals. JS localeCompare is approximated by a case-folded comparison.
"""

from __future__ import annotations

import math
import re
from collections.abc import Collection
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

MODES = ("cheapest", "preferred", "simple")
DEFAULT_SETTINGS: dict[str, Any] = {"mode": "cheapest", "tol": 5, "homes": 4}
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat")
KINDS = {
    "single": "Single",
    "pack": "Pack, roll or sheet",
    "bulk": "Bulk",
    "measure": "Any amount (cut to order)",
}
SOLD = [(k, v) for k, v in KINDS.items() if k != "bulk"]
MEASURE_UNITS = ("ft", "lf", "sq ft", "sq yd")
WHERE = ("factory", "site", "both")
EXTRAS = (
    "factory scrap rules",
    "no extra per run; roll in the site store",
    "a few spares in the site store",
    "% extra shipped with each home",
    "none held; van or supplier replaces",
)
ROUTES = (
    "factory input",
    "factory input; the site's share in the container",
    "hub, site container (lockable)",
    "hub, per-home trade tub (in the container)",
    "hub, pallet on a load",
    "hub, van in a later wave",
    "supplier direct to site",
    "factory share in the cassettes; site share direct",
)
RIDES_WORDS = {
    "container": "in the box",
    "van wave": "comes with the van",
    "supplier delivery": "comes with the supplier",
}
HELP = {
    "cheapest": "Each item goes to its cheapest option for this order, whatever the supplier.",
    "preferred": (
        "Each item goes to the highest-ranked preferred supplier whose cost is within the set "
        "percentage of the cheapest; otherwise the cheapest."
    ),
    "simple": (
        "The supplier who can supply the most items takes all of them, then the next supplier "
        "takes what is left, and so on. Price only decides between one supplier's own options."
    ),
}
FILTERS = (
    ("all", "All items"),
    ("none", "No buying option yet"),
    ("nosup", "No supplier yet"),
    ("factory", "Used in the factory"),
    ("site", "Used on site"),
    ("both", "Used in both"),
    ("sitestock", "Goes to a site (has site stock)"),
    ("dormant", "Not needed now"),
)
_INF = math.inf
_JS_NUM = re.compile(r"[+-]?(\d+\.?\d*([eE][+-]?\d+)?|\.\d+([eE][+-]?\d+)?|Infinity)")


# --- JavaScript value semantics -------------------------------------------------------------


def js_number(v: Any) -> float:
    """JavaScript ``Number(v)`` for the values the documents hold."""
    if v is None:
        return 0.0
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if s == "":
        return 0.0
    if not _JS_NUM.fullmatch(s):
        return math.nan
    return float(s.replace("Infinity", "inf"))


def truthy(v: Any) -> bool:
    if isinstance(v, float) and math.isnan(v):
        return False
    return bool(v)


def num_ok(v: Any) -> bool:
    """numOk: ``v != null && v !== "" && !isNaN(v)``."""
    return v is not None and v != "" and not math.isnan(js_number(v))


def js_round(x: float) -> float:
    """Math.round: nearest integer, halves toward +infinity."""
    r = math.floor(x)
    return r + 1 if x - r >= 0.5 else r


def up(v: float) -> int:
    """up: round to 1e-6 first so float noise does not buy one more, then round up."""
    return math.ceil(js_round(v * 1e6) / 1e6)


def js_str(v: Any) -> str:
    """JavaScript ``String(v)`` (``esc`` of a value) for numbers, strings, null and booleans."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if math.isnan(v):
            return "NaN"
        if math.isinf(v):
            return "Infinity" if v > 0 else "-Infinity"
        if v == 0:
            return "0"
        d = Decimal(repr(v)).normalize()
        sign, digits, exp = d.as_tuple()
        ds = "".join(map(str, digits))
        k, n = len(ds), exp + len(ds)
        neg = "-" if sign else ""
        if k <= n <= 21:
            return neg + ds + "0" * (n - k)
        if 0 < n <= 21:
            return neg + ds[:n] + "." + ds[n:]
        if -6 < n <= 0:
            return neg + "0." + "0" * (-n) + ds
        e = n - 1
        es = ("+" if e >= 0 else "-") + str(abs(e))
        return neg + (ds if k == 1 else ds[0] + "." + ds[1:]) + "e" + es
    return str(v)


def _concat(d: dict, key: str) -> str:
    """A field as JS string concatenation shows it ("undefined" when absent, "null" for null)."""
    if key not in d:
        return "undefined"
    v = d[key]
    return "null" if v is None else js_str(v)


def _locale(v: float, digits: int, keep: bool) -> str:
    """``toLocaleString`` in en-US: grouping, half away from zero on the exact value."""
    q = Decimal(v).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    s = f"{q:,.{digits}f}"
    if not keep and "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s == "-0" else s


def money(v: Any) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "—"
    if math.isinf(v):
        return "$∞" if v > 0 else "$-∞"
    return "$" + _locale(float(v), 2, True)


def qfmt(v: Any) -> str:
    if v is None:
        return "not counted"
    x = js_number(v)
    if math.isnan(x):
        return "NaN"
    return _locale(x, 2, False)


def whole(v: float) -> str:
    """``Math.round(v).toLocaleString()``."""
    return f"{int(js_round(v)):,}"


def plural(u: str) -> str:
    if re.match(r"^(ft|lf|sq ft|sq yd)$", u) or u.endswith("s") or u.startswith("packs of"):
        return u
    return u + "s"


def link_of(v: Any) -> str | None:
    """linkOf: an http(s) link in the supplier's item-number field, else None."""
    from urllib.parse import urlsplit

    s = js_str(v).strip() if not isinstance(v, str) else v.strip()
    if not re.match(r"^https?://", s, re.I):
        return None
    try:
        parts = urlsplit(s)
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        return None
    return s


def _cmp_text(a: str, b: str) -> int:
    """localeCompare, approximated: case-folded, then exact."""
    ka, kb = (a.casefold(), a), (b.casefold(), b)
    return (ka > kb) - (ka < kb)


# --- the calculation ------------------------------------------------------------------------


@dataclass(frozen=True)
class Cost:
    """optCost: what one option costs for a need."""

    count: float  # buying units bought (packs, singles or ft)
    cost: float
    per_unit: float  # price per counted (base) unit
    bulk: dict | None  # the bulk option applied, if any


@dataclass(frozen=True)
class Choice:
    """One item's pick: the option and what it costs (the page's ``{o, c}``)."""

    option: dict
    cost: Cost


@dataclass
class Box:
    leave_v: float
    leave_w: float
    most_v: float
    most_w: float
    lines: int
    value: float
    unpriced: int
    inside: float
    check: float
    tubs: Any
    swap_tubs: Any


def _sort(xs: list, cmp) -> list:
    from functools import cmp_to_key

    return sorted(xs, key=cmp_to_key(cmp))


class Book:
    """One plan's materials: the published list and Steph's documents, at one set of settings.

    ``options``, ``suppliers`` and ``custom`` are lists of documents, each with its id as
    ``"id"``, in the order the page held them (by id). ``over`` maps an item code to its
    override document. ``settings`` is merged over the defaults.
    """

    def __init__(
        self,
        data: dict,
        *,
        options: list[dict] | None = None,
        suppliers: list[dict] | None = None,
        custom: list[dict] | None = None,
        over: dict[str, dict] | None = None,
        notes: list[dict] | None = None,
        settings: dict | None = None,
    ) -> None:
        self.data = data
        self.items_data: list[dict] = list(data.get("items") or [])
        self.dormant: list[dict] = list(data.get("dormant") or [])
        self.units = data.get("units")
        self.site = data.get("site") or {"lines": {}, "box": None}
        self.options = list(options or [])
        self.suppliers = list(suppliers or [])
        self.custom = list(custom or [])
        self.over = dict(over or {})
        self.notes = list(notes or [])  # feedback; no sum reads it
        self.settings = dict(DEFAULT_SETTINGS)
        self.settings.update(settings or {})
        self._data_by_code: dict[str, dict] = {}
        for it in self.items_data:
            self._data_by_code.setdefault(it.get("code"), it)

    # allItems / nextNumber / supName
    def all_items(self) -> list[dict]:
        base = [{**i, **(self.over.get(i.get("code")) or {})} for i in self.items_data]
        for c0 in self.custom:
            q = c0.get("qtyHome")
            qn = None if q is None or not math.isfinite(js_number(q)) else js_number(q)
            n = js_number(c0.get("n"))
            c = {**c0, "n": n if truthy(n) else 0, "qtyHome": qn}
            code = "custom/" + js_str(c.get("id"))
            head = {
                "code": code,
                "custom": True,
                "pack": 1,
                "unit": c.get("base") if truthy(c.get("base")) else "each",
                "qtyPod": None if qn is None else qn * js_number(self.units),
                "how": "added on this page",
                "src": "[Steph]",
            }
            base.append({**head, **c, **(self.over.get(code) or {})})
        return sorted(base, key=lambda i: js_number(i.get("n")))

    def next_number(self) -> int:
        ns = [js_number(i.get("n")) for i in self.items_data]
        ns += [js_number(i.get("n")) for i in self.dormant]
        ns += [js_number(c.get("n")) if truthy(js_number(c.get("n"))) else 0 for c in self.custom]
        top = max([0.0, *ns])
        return int(top) + 1 if float(top).is_integer() else top + 1

    def sup_name(self, sid: Any) -> str:
        for s in self.suppliers:
            if s.get("id") == sid:
                return s.get("name") if truthy(s.get("name")) else "No supplier"
        return "No supplier"

    @property
    def homes(self) -> float:
        return js_number(self.settings.get("homes"))

    # needExact / podPacks / need / perPodOf
    def need_exact(self, it: dict) -> float | None:
        q = it.get("qtyPod")
        if q is None:
            return None
        return js_number(q) / js_number(self.units) * self.homes

    def pod_packs(self, qty_pod: float, size: float) -> int:
        units = js_number(self.units)
        full = math.floor(self.homes / units)
        rest = self.homes - full * units
        out = up(qty_pod / size) * full
        return out + (up(qty_pod * rest / units / size) if rest else 0)

    def need(self, it: dict) -> int | None:
        e = self.need_exact(it)
        if e is None:
            return None
        return self.pod_packs(js_number(it.get("qtyPod")), 1) if truthy(it.get("per_pod")) else up(e)

    def per_pod_of(self, code: str) -> float | None:
        it = self._data_by_code.get(code)
        return js_number(it.get("qtyPod")) if it and truthy(it.get("per_pod")) else None

    # baseOf / optCost / optsFor
    def opts_for(self, code: str) -> list[dict]:
        return [o for o in self.options if o.get("code") == code]

    def base_of(self, b: dict) -> dict | None:
        lines = [o for o in self.options if o.get("code") == b.get("code") and o.get("kind") != "bulk"]
        if truthy(b.get("of")):
            return next((o for o in lines if o.get("id") == b.get("of")), None)
        same = next((o for o in lines if (o.get("supplier") or "") == (b.get("supplier") or "")), None)
        return same or (lines[0] if lines else None)

    def opt_cost(self, o: dict, q: float | None) -> Cost | None:
        kind = o.get("kind")
        if kind == "bulk":
            return None
        if q is None or not num_ok(o.get("price")):
            return None
        if kind == "pack" and not js_number(o.get("pack")) > 0:
            return None
        p = js_number(o.get("price"))
        if kind in ("measure", "single"):
            size = 1.0
        else:
            pk = js_number(o.get("pack"))
            size = max(1e-9, pk if truthy(pk) else 1.0)
        pp = self.per_pod_of(o.get("code"))
        if kind == "measure":
            count: float = q
        elif pp is not None:
            count = self.pod_packs(pp, size)
        else:
            count = math.ceil(q / size - 1e-9)
        best = Cost(count, count * p, p / size, None)
        for b in self.options:
            if (
                b.get("kind") != "bulk"
                or b.get("code") != o.get("code")
                or not num_ok(b.get("price"))
                or not js_number(b.get("bulkQty")) > 0
            ):
                continue
            base = self.base_of(b)
            if base is None or base.get("id") != o.get("id") or count + 1e-9 < js_number(b.get("bulkQty")):
                continue
            cost = count * js_number(b.get("price"))
            if cost < best.cost:
                best = Cost(count, cost, js_number(b.get("price")) / size, b)
        return best

    # choose
    def choose(self, items: list[dict] | None = None) -> dict[str, Choice]:
        """An option per item for the current mode, in the page's insertion order."""
        items = self.all_items() if items is None else items
        out: dict[str, Choice] = {}
        priced = []
        for it in items:
            q = self.need(it)
            os_ = [Choice(o, c) for o in self.opts_for(it.get("code")) for c in [self.opt_cost(o, q)] if c]
            priced.append((it, os_))

        def first_min(xs: list[Choice]) -> Choice:
            best = xs[0]
            for x in xs[1:]:
                if x.cost.cost < best.cost.cost:
                    best = x
            return best

        mode = self.settings.get("mode")
        if mode != "simple":
            ranked = [s for s in self.suppliers if js_number(s.get("rank")) > 0]
            ranked = sorted(ranked, key=lambda s: js_number(s.get("rank")))
            pref = [s.get("id") for s in ranked]
            for it, os_ in priced:
                if not os_:
                    continue
                best = first_min(os_)
                if mode == "preferred" and pref:
                    t = js_number(self.settings.get("tol"))
                    cap = best.cost.cost * (1 + (t if truthy(t) else 0) / 100) + 1e-9
                    for sid in pref:
                        ok = [x for x in os_ if x.option.get("supplier") == sid and x.cost.cost <= cap]
                        if ok:
                            best = first_min(ok)
                            break
                out[it.get("code")] = best
            return out

        left = [p for p in priced if p[1]]
        while left:
            count: dict[str, int] = {}
            for _it, os_ in left:
                for s in dict.fromkeys((x.option.get("supplier") or "") for x in os_):
                    count[s] = count.get(s, 0) + 1
            entries = _sort(
                list(count.items()),
                lambda a, b: (b[1] - a[1]) or _cmp_text(self.sup_name(a[0]), self.sup_name(b[0])),
            )
            top = entries[0][0]
            rest = []
            for it, os_ in left:
                mine = [x for x in os_ if (x.option.get("supplier") or "") == top]
                if mine:
                    out[it.get("code")] = first_min(mine)
                else:
                    rest.append((it, os_))
            left = rest
        return out

    @staticmethod
    def totals(pick: dict[str, Choice]) -> tuple[float, dict[str, float]]:
        total = 0.0
        by_sup: dict[str, float] = {}
        for x in pick.values():
            total += x.cost.cost
            s = x.option.get("supplier") or ""
            by_sup[s] = by_sup.get(s, 0) + x.cost.cost
        return total, by_sup

    # sortOpts: the order an item's options take when it is opened
    def sort_opts(self, lst: list[dict]) -> list[dict]:
        def or0(v: float) -> float:
            return v if truthy(v) else 0.0

        def size(o: dict) -> float:
            return or0(js_number(o.get("pack"))) if o.get("kind") == "pack" else 1.0

        def key(o: dict) -> dict:
            return (o.get("kind") == "bulk" and self.base_of(o)) or o

        def price(o: dict) -> float:
            v = o.get("price")
            return _INF if v is None or v == "" else js_number(v)

        def sub(x: float, y: float) -> float:
            d = x - y
            return 0.0 if math.isnan(d) else d

        def cmp(a: dict, b: dict) -> float:
            ka, kb = key(a), key(b)
            return (
                sub(size(ka), size(kb))
                or sub(price(ka), price(kb))
                or _cmp_text(self.sup_name(ka.get("supplier")), self.sup_name(kb.get("supplier")))
                or _cmp_text(js_str(ka.get("createdAt") or ""), js_str(kb.get("createdAt") or ""))
                or ((a.get("kind") == "bulk") - (b.get("kind") == "bulk"))
                or sub(or0(js_number(a.get("bulkQty"))), or0(js_number(b.get("bulkQty"))))
                or _cmp_text(js_str(a.get("createdAt") or ""), js_str(b.get("createdAt") or ""))
            )

        def sign(v: float) -> int:
            return (v > 0) - (v < 0)

        return _sort(list(lst), lambda a, b: sign(cmp(a, b)))

    # site stock (d3) and the box
    def site_line(self, code: str) -> dict | None:
        return (self.site.get("lines") or {}).get(code)

    @staticmethod
    def site_mine(it: dict) -> float | None:
        v = it.get("siteStock")
        if v is None or v == "" or not math.isfinite(js_number(v)):
            return None
        return js_number(v)

    def site_level(self, it: dict) -> float | None:
        line = self.site_line(it.get("code"))
        if not line:
            return None
        m = self.site_mine(it)
        return line.get("suggest") if m is None else m

    def box_totals(self, items: list[dict], pick: dict[str, Choice]) -> Box | None:
        b = self.site.get("box")
        if not b:
            return None
        leave_v, leave_w = b["fixed_cu_ft"], b["fixed_lb"]
        most_v, most_w = b["fixed_cu_ft"], b["fixed_lb"]
        lines, value, unpriced = 0, 0.0, 0
        for it in items:
            line = self.site_line(it.get("code"))
            if not line:
                continue
            n = self.site_level(it)
            if n is None or not js_number(n) > 0:
                continue
            n = js_number(n)
            lines += 1
            v, w = n * line["cu_ft"] * b["stow"], n * line["lb"]
            most_v += v
            most_w += w
            if line.get("rides") == "container":
                leave_v += v
                leave_w += w
            x = pick.get(it.get("code"))
            if x and math.isfinite(x.cost.per_unit):
                value += n * x.cost.per_unit
            else:
                unpriced += 1
        if truthy(b.get("swap_tubs")):
            most_v = max(leave_v, most_v + b["swap_cu_ft"])
            most_w = max(leave_w, most_w + b["swap_lb"])
        return Box(
            leave_v, leave_w, most_v, most_w, lines, value, unpriced,
            b["inside_cu_ft"], b["check_lb"], b.get("tubs"), b.get("swap_tubs") or 0,
        )

    # filters (renderItems / renderDormant)
    def shown(self, items: list[dict], flt: str, q: str, keep: Collection[str] = ()) -> dict[str, list[dict]]:
        """The items a filter and search show, grouped by category in first-seen order.

        Items whose code is in ``keep`` are shown whatever the filter and search say.
        """
        def fits(it: dict) -> bool:
            code = it.get("code")
            if flt == "none" and self.opts_for(code):
                return False
            if flt == "nosup" and any(o.get("kind") != "bulk" and truthy(o.get("supplier")) for o in self.opts_for(code)):
                return False
            if flt in ("factory", "site", "both") and it.get("where") != flt:
                return False
            if flt == "sitestock" and not self.site_line(code):
                return False
            if q and not (
                js_str(it.get("n")) == q
                or q in (_concat(it, "item") + " " + _concat(it, "code") + " " + _concat(it, "spec")).lower()
            ):
                return False
            return True

        groups: dict[str, list[dict]] = {}
        for it in items:
            if it.get("code") in keep or fits(it):
                groups.setdefault(js_str(it.get("cat")) if it.get("cat") is not None else "undefined", []).append(it)
        return groups

    def shown_dormant(self, q: str) -> list[dict]:
        def text(it: dict) -> str:
            return (
                (js_str(it.get("item")) if truthy(it.get("item")) else "")
                + " " + _concat(it, "code") + " "
                + (js_str(it.get("spec")) if truthy(it.get("spec")) else "")
            ).lower()

        return [it for it in self.dormant if not q or js_str(it.get("n")) == q or q in text(it)]


def new_option(it: dict, now: str) -> dict:
    """The document "+ Add option" creates for an item."""
    if js_number(it.get("pack")) > 1:
        kind = "pack"
    elif it.get("base") in MEASURE_UNITS:
        kind = "measure"
    else:
        kind = "single"
    return {
        "code": it.get("code"), "supplier": "", "kind": kind, "pack": None, "price": None,
        "sku": "", "notes": "", "createdAt": now, "updatedAt": now,
    }


def new_bulk(line: dict, now: str) -> dict:
    """The document "+ Bulk price" creates under a buying line."""
    return {
        "code": line.get("code"), "kind": "bulk", "of": line.get("id"),
        "supplier": line.get("supplier") or "", "pack": 1, "bulkQty": None, "price": None,
        "notes": "", "createdAt": now, "updatedAt": now,
    }


def number_or_none(raw: str) -> float | int | None:
    """A typed number as the page saved it: blank is null; anything else is Number(raw)."""
    s = raw.strip() if isinstance(raw, str) else raw
    if s == "" or s is None:
        return None
    v = js_number(s)
    return int(v) if math.isfinite(v) and v.is_integer() else v


CSV_HEAD = (
    "item_no", "code", "category", "item", "spec", "single_unit", "need_exact", "need_ordered",
    "where_used", "site_stage", "route", "extras", "chosen_supplier", "sold_as", "pack_size",
    "price", "buy_count", "cost", "options", "bulk_from", "bulk_price_each",
    "site_stock_suggested", "site_stock",
)


def _csv_cell(v: Any) -> str:
    s = js_str(v) if v is not None else ""
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        if re.match(r"^[=+\-@\t\r]", s):
            s = "'" + s
    return '"' + s.replace('"', '""') + '"'


def csv_text(book: Book) -> str:
    """The CSV button's file: one row per item, the chosen way to buy it and the site stock."""
    items = book.all_items()
    pick = book.choose(items)
    rows = [",".join(CSV_HEAD)]
    for it in items:
        x = pick.get(it.get("code"))
        o = x.option if x else None
        line = book.site_line(it.get("code"))
        bulk = x.cost.bulk if x else None
        cells = [
            it.get("n"), it.get("code"), it.get("cat"), it.get("item"), it.get("spec"), it.get("base"),
            book.need_exact(it), book.need(it), it.get("where"), it.get("stage"), it.get("route"),
            it.get("extras"),
            book.sup_name(o.get("supplier")) if o else "", o.get("kind") if o else "",
            o.get("pack") if o else "", o.get("price") if o else "", x.cost.count if x else "",
            f"{Decimal(x.cost.cost).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)}" if x else "",
            len(book.opts_for(it.get("code"))),
            (bulk.get("bulkQty") if bulk.get("bulkQty") is not None else "") if bulk else "",
            (bulk.get("price") if bulk.get("price") is not None else "") if bulk else "",
            line.get("suggest") if line else "",
            book.site_level(it) if book.site_level(it) is not None else "",
        ]
        rows.append(",".join(_csv_cell(c) for c in cells))
    return "\n".join(rows)
