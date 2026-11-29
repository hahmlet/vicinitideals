"""The Materials view's arithmetic is the old page's, item by item (DECISIONS O-pages parity proof).

The old Materials & Suppliers page's own script (``tests/fixtures/factory/
old_materials_page_calc.js``, byte-copied from Factory-Sim's gen_materials.py)
runs under node on the frozen page data (288 items, 544 options, 5 suppliers,
152 site lines), and ``app.factory.materials`` runs on the same documents. For
every mode, a range of homes and tolerances, and a second set of documents with
added items, per-item edits, site stock and odd options (an orphan bulk price, a
bulk price with no line named, a supplier with no rank), every item's need,
pick, count, cost and per-unit price, every option's cost, the opening order of
every item's options, the order total, the per-supplier totals, the site box and
the next item number must agree exactly, and the money strings must read the
same as the browser's en-US formatting.

Needs node on the PATH; skips without it.
"""

from __future__ import annotations

import copy
import json
import math
import shutil
import subprocess
from pathlib import Path

import pytest

from app.factory.materials import Book, money, qfmt, whole

pytestmark = pytest.mark.unit

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "factory"
BUNDLE = FIX / "materials-pod80x25@3.json"
OLD_JS = FIX / "old_materials_page_calc.js"
NODE = shutil.which("node")

HOMES = (1, 2, 3, 4, 5, 7, 8, 12)
TOLS = (0, 5, 25)

DRIVER = r"""
const INPUT = __INPUT__;
options = INPUT.options; suppliers = INPUT.suppliers; custom = INPUT.custom; over = INPUT.over;
const fmt = v => v == null || isNaN(v) ? "—" : "$" + v.toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2});
const out = [];
for (const cs of INPUT.cases) {
  settings = {mode: cs.mode, tol: cs.tol, homes: cs.homes};
  const list = allItems(), pick = choose(list);
  let total = 0; const bySup = {};
  for (const [code, x] of Object.entries(pick)) { total += x.c.cost; const s = x.o.supplier || ""; bySup[s] = (bySup[s] || 0) + x.c.cost; }
  const items = list.map(it => {
    const x = pick[it.code], q = need(it);
    return {code: it.code, n: it.n, needExact: needExact(it), need: q,
      option: x ? x.o.id : null, count: x ? x.c.count : null, cost: x ? x.c.cost : null,
      perUnit: x ? x.c.perUnit : null, bulk: x && x.c.bulk ? x.c.bulk.id : null,
      costText: x ? fmt(x.c.cost) : "—",
      needText: q == null ? "not counted" : (+q).toLocaleString("en-US", {maximumFractionDigits: 2}),
      opts: optsFor(it.code).map(o => { const c = optCost(o, q); return c ? [o.id, c.count, c.cost, c.perUnit, c.bulk ? c.bulk.id : null] : [o.id, null]; }),
      order: sortOpts(optsFor(it.code)).map(o => o.id),
      level: siteLevel(it)};
  });
  const box = boxTotals(list.map(it => Object.assign({}, it, {_pick: pick[it.code]})));
  const boxText = box ? [box.leaveV, box.leaveW, box.mostV, box.mostW].map(v => Math.round(v).toLocaleString("en-US")) : null;
  out.push({total, totalText: fmt(total), perHome: fmt(total / settings.homes), bySup, items, box, boxText,
            next: nextNumber(), picked: Object.keys(pick)});
}
process.stdout.write(JSON.stringify(out));
"""


def _bundle() -> dict:
    return json.loads(BUNDLE.read_text(encoding="utf-8"))


def _docs(bundle: dict) -> dict:
    db = bundle["db"]

    def with_ids(coll: str) -> list[dict]:
        return [{**d, "id": i} for i, d in sorted((db.get(coll) or {}).items())]

    return {
        "options": with_ids("options"),
        "suppliers": with_ids("suppliers"),
        "custom": with_ids("custom"),
        "over": dict(db.get("items") or {}),
    }


def _edited(docs: dict, bundle: dict) -> dict:
    """The frozen documents plus everything the frozen copy does not exercise."""
    d = copy.deepcopy(docs)
    items = bundle["list"]["items"]
    site = list(bundle["list"]["site"]["lines"])
    d["custom"] += [
        {"id": "zc1", "n": 400, "cat": "electrical", "item": "Extra box", "spec": "", "base": "each",
         "qtyHome": 3, "where": "site", "stage": "", "stops": "", "extras": "", "route": ""},
        {"id": "zc2", "n": 401, "cat": "misc", "item": "Thing by the foot", "spec": "x", "base": "ft",
         "qtyHome": None, "where": "site", "stage": "", "stops": "", "extras": "", "route": ""},
        {"id": "zc3", "n": 402, "cat": "misc", "item": "Film", "spec": "", "base": "sq ft",
         "qtyHome": 2.5, "where": "both", "stage": "", "stops": "", "extras": "", "route": ""},
    ]
    sid = d["suppliers"][0]["id"]
    other = d["suppliers"][1]["id"]
    d["options"] += [
        {"id": "zo1", "code": "custom/zc1", "kind": "single", "price": 4.5, "pack": 1, "supplier": sid,
         "createdAt": "2026-11-20T00:00:00.000Z"},
        {"id": "zo2", "code": "custom/zc1", "kind": "pack", "pack": 10, "price": 41, "supplier": other,
         "createdAt": "2026-11-20T00:00:01.000Z"},
        {"id": "zo3", "code": "custom/zc1", "kind": "bulk", "of": "zo1", "bulkQty": 10, "price": 3.9,
         "pack": 1, "supplier": sid, "createdAt": "2026-11-20T00:00:02.000Z"},
        {"id": "zo4", "code": "custom/zc3", "kind": "measure", "price": 0.37, "pack": 1, "supplier": "",
         "createdAt": "2026-11-20T00:00:03.000Z"},
        {"id": "zo5", "code": "custom/zc3", "kind": "bulk", "of": "gone", "bulkQty": 2, "price": 0.1,
         "pack": 1, "supplier": "", "createdAt": "2026-11-20T00:00:04.000Z"},
        {"id": "zo6", "code": items[0]["code"], "kind": "bulk", "bulkQty": 1, "price": 0.01,
         "pack": 1, "supplier": "", "createdAt": "2026-11-20T00:00:05.000Z"},
        {"id": "zo7", "code": items[1]["code"], "kind": "pack", "pack": None, "price": 5,
         "supplier": other, "createdAt": "2026-11-20T00:00:06.000Z"},
    ]
    d["options"].sort(key=lambda o: o["id"])
    d["suppliers"].append({"id": "zs1", "name": "Local yard", "rank": None, "day": "", "win": "", "notes": ""})
    for code, v in zip(site[:6], (0, 3.5, "", 10, "abc", 1e3)):
        d["over"][code] = {"siteStock": v}
    d["over"][items[2]["code"]] = {"where": "both", "stage": "rough-in"}
    d["over"]["custom/zc1"] = {"siteStock": 2}
    return d


def _cases() -> list[dict]:
    out = []
    for homes in HOMES:
        out.append({"mode": "cheapest", "tol": 5, "homes": homes})
        out.append({"mode": "simple", "tol": 5, "homes": homes})
        out += [{"mode": "preferred", "tol": t, "homes": homes} for t in TOLS]
    return out


def _run_js(bundle: dict, docs: dict, cases: list[dict], tmp: Path) -> list[dict]:
    data = json.dumps(bundle["list"], ensure_ascii=False)
    js = OLD_JS.read_text(encoding="utf-8").replace("__DATA__", data)
    js += DRIVER.replace("__INPUT__", json.dumps({**docs, "cases": cases}, ensure_ascii=False))
    f = tmp / "old_page.js"
    f.write_text(js, encoding="utf-8")
    got = subprocess.run([NODE, str(f)], capture_output=True, text=True, encoding="utf-8", timeout=300, check=True)
    return json.loads(got.stdout)


def _py(bundle: dict, docs: dict, cs: dict) -> dict:
    book = Book(bundle["list"], **docs, settings=cs)
    items = book.all_items()
    pick = book.choose(items)
    total, by_sup = book.totals(pick)
    rows = []
    for it in items:
        x, q = pick.get(it["code"]), book.need(it)
        opts = []
        for o in book.opts_for(it["code"]):
            c = book.opt_cost(o, q)
            opts.append([o["id"], c.count, c.cost, c.per_unit, c.bulk["id"] if c.bulk else None] if c else [o["id"], None])
        rows.append({
            "code": it["code"], "n": it["n"], "needExact": book.need_exact(it), "need": q,
            "option": x.option["id"] if x else None, "count": x.cost.count if x else None,
            "cost": x.cost.cost if x else None, "perUnit": x.cost.per_unit if x else None,
            "bulk": x.cost.bulk["id"] if x and x.cost.bulk else None,
            "costText": money(x.cost.cost) if x else "—", "needText": qfmt(q),
            "opts": opts, "order": [o["id"] for o in book.sort_opts(book.opts_for(it["code"]))],
            "level": book.site_level(it),
        })
    box = book.box_totals(items, pick)
    return {
        "total": total, "totalText": money(total), "perHome": money(total / cs["homes"]),
        "bySup": by_sup, "items": rows,
        "box": None if box is None else {
            "leaveV": box.leave_v, "leaveW": box.leave_w, "mostV": box.most_v, "mostW": box.most_w,
            "lines": box.lines, "value": box.value, "unpriced": box.unpriced,
        },
        "boxText": None if box is None else [whole(v) for v in (box.leave_v, box.leave_w, box.most_v, box.most_w)],
        "next": book.next_number(), "picked": list(pick),
    }


def _num(a, b) -> float:
    """Absolute difference of two numbers (JSON null and NaN read as equal to themselves)."""
    if a is None or b is None:
        return 0.0 if a is None and b is None else math.inf
    if isinstance(a, float) and math.isnan(a):
        return 0.0 if isinstance(b, float) and math.isnan(b) else math.inf
    return abs(float(a) - float(b))


def compare(js: dict, py: dict, label: str) -> dict:
    """Every difference between one case's two answers, and the largest numeric gap."""
    bad: list[str] = []
    worst = 0.0
    assert len(js["items"]) == len(py["items"]), label
    for a, b in zip(js["items"], py["items"]):
        tag = f"{label} {a['code']}"
        for k in ("code", "option", "bulk", "costText", "needText", "order", "n"):
            if a[k] != b[k]:
                bad.append(f"{tag} {k}: js {a[k]!r} py {b[k]!r}")
        for k in ("needExact", "need", "count", "cost", "perUnit", "level"):
            d = _num(a[k], b[k])
            worst = max(worst, d)
            if d:
                bad.append(f"{tag} {k}: js {a[k]!r} py {b[k]!r}")
        if len(a["opts"]) != len(b["opts"]):
            bad.append(f"{tag} options: {len(a['opts'])} vs {len(b['opts'])}")
        for oa, ob in zip(a["opts"], b["opts"]):
            if oa[0] != ob[0] or len(oa) != len(ob):
                bad.append(f"{tag} option {oa[0]}: js {oa} py {ob}")
                continue
            for i in range(1, len(oa)):
                if i == 4:
                    if oa[i] != ob[i]:
                        bad.append(f"{tag} option {oa[0]} bulk: js {oa[i]} py {ob[i]}")
                    continue
                d = _num(oa[i], ob[i])
                worst = max(worst, d)
                if d:
                    bad.append(f"{tag} option {oa[0]}[{i}]: js {oa[i]} py {ob[i]}")
    d = _num(js["total"], py["total"])
    worst = max(worst, d)
    if d:
        bad.append(f"{label} total: js {js['total']!r} py {py['total']!r}")
    for k in ("totalText", "perHome", "boxText", "next", "picked"):
        if js[k] != py[k]:
            bad.append(f"{label} {k}: js {js[k]!r} py {py[k]!r}")
    if sorted(js["bySup"]) != sorted(py["bySup"]):
        bad.append(f"{label} suppliers: js {sorted(js['bySup'])} py {sorted(py['bySup'])}")
    for s, v in js["bySup"].items():
        d = _num(v, py["bySup"].get(s))
        worst = max(worst, d)
        if d:
            bad.append(f"{label} supplier {s!r}: js {v!r} py {py['bySup'].get(s)!r}")
    for k, v in (js["box"] or {}).items():
        if k in ("inside", "check", "tubs", "swapTubs"):
            continue
        d = _num(v, (py["box"] or {}).get(k))
        worst = max(worst, d)
        if d:
            bad.append(f"{label} box {k}: js {v!r} py {(py['box'] or {}).get(k)!r}")
    return {"bad": bad, "worst": worst, "items": len(js["items"]), "picked": len(js["picked"]), "total": js["total"]}


def parity(tmp: Path) -> dict:
    """Both scenarios over every case: per-case results and the overall largest difference."""
    bundle = _bundle()
    frozen = _docs(bundle)
    cases = _cases()
    out = {"cases": [], "bad": [], "worst": 0.0}
    for name, docs in (("frozen", frozen), ("edited", _edited(frozen, bundle))):
        js_all = _run_js(bundle, docs, cases, tmp)
        for cs, js in zip(cases, js_all):
            label = f"{name} {cs['mode']} homes={cs['homes']} tol={cs['tol']}"
            r = compare(js, _py(bundle, docs, cs), label)
            out["cases"].append({"label": label, **{k: r[k] for k in ("items", "picked", "total", "worst")}})
            out["bad"] += r["bad"]
            out["worst"] = max(out["worst"], r["worst"])
    return out


@pytest.mark.skipif(NODE is None, reason="node is not on the PATH")
def test_python_matches_the_old_page_item_by_item_and_in_total(tmp_path: Path) -> None:
    got = parity(tmp_path)
    assert got["bad"] == [], "\n".join(got["bad"][:40])
    assert got["worst"] == 0.0
    # the frozen order at the saved settings (cheapest, 4 homes) is the one Steph saw
    base = next(c for c in got["cases"] if c["label"] == "frozen cheapest homes=4 tol=5")
    assert base["items"] == 288
    assert len(got["cases"]) == 2 * len(_cases())


def test_frozen_bundle_is_the_whole_frozen_page() -> None:
    b = _bundle()
    assert len(b["list"]["items"]) == 288 and len(b["list"]["dormant"]) == 41
    assert b["list"]["units"] == 4 and len(b["list"]["site"]["lines"]) == 152
    assert len(b["db"]["options"]) == 544 and len(b["db"]["suppliers"]) == 5
    assert b["db"]["settings"]["main"]["mode"] == "cheapest"
    assert b["db"]["settings"]["main"]["tol"] == 5 and b["db"]["settings"]["main"]["homes"] == 4
    assert not b["db"]["items"] and not b["db"]["custom"]


if __name__ == "__main__":  # the hand-off's evidence: uv run python -m tests.factory.test_materials_parity
    import tempfile

    with tempfile.TemporaryDirectory() as t:
        r = parity(Path(t))
    print(json.dumps({"cases": len(r["cases"]), "differences": len(r["bad"]), "largest": r["worst"]}))
    for c in r["cases"]:
        if c["label"].endswith("homes=4 tol=5") or c["label"].endswith("homes=4 tol=0"):
            print(c)
