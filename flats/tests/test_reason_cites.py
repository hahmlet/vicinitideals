"""Every reason a lot can show carries what it rests on, and the colour does
not move (Steph 2026-12-05: "traceability to its reasoning").

The register is ``flats/config/reason_cites.yaml``; the resolver
``flats.score.cites``. These tests fail when:

* a flag type in ``flags.yaml`` has no citation path, or names a ruling id
  that is not in ``rulings.yaml`` or a passage the store does not hold;
* the screen can raise a bind check that neither reads a zone field
  (``CHECK_FIELD``) nor has an entry in the register -- found by reading the
  screen's source, so a new check fails here the day it is written;
* a mapped resource area a RESOURCE-PERMIT flag can name has no passage
  (or, where its text is not held, no ruling and no reason why);
* a corpus value of a field a bind or flag quotes has no quote;
* attaching the citations changes any colour, triage, reason or column of a
  screened row -- old and new code run side by side on the same fixture lots.
"""

from __future__ import annotations

import ast
import dataclasses
import json
from functools import lru_cache
from pathlib import Path

import pytest

from flats.encode.load import load_trusted
from flats.ingest import assign
from flats.ingest.quadfit import lot_from_row, row_for, screen_lot
from flats.provenance.store import ProvenanceError, ProvenanceStore, parse_quote
from flats.rules.resource_overlays import AREAS
from flats.score import cites
from flats.score import flags as flag_plan
from flats.score import relief, slack
from flats.score.screen import CHECK_FIELD
from flats.tests.test_quadfit_bridge import pod, row

pytestmark = pytest.mark.unit

FLATS = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=1)
def _store() -> ProvenanceStore:
    return ProvenanceStore()


def _resolves(quote: str) -> str | None:
    """None where the passage is stored and its lines exist, else why not.
    A proof copy cut into section files is still stored and still loads."""
    store = _store()
    try:
        path = parse_quote(quote).path
    except ProvenanceError as exc:
        return str(exc)
    if not store.exists(path):
        return f"{path} is not held"
    try:
        if not store.quote(quote).strip():
            return "resolves to blank"
    except ProvenanceError as exc:
        return str(exc)
    return None


# --- the register --------------------------------------------------------------


def test_every_flag_type_has_a_citation_path() -> None:
    reg = flag_plan.registry()
    missing = [code for code in reg.types if cites.flag_spec(code) is None]
    assert not missing, f"flag types with no entry in reason_cites.yaml: {missing}"
    bare = [code for code in reg.types if not cites.flag_spec(code).anchored()]
    assert not bare, f"flag types whose entry names no ruling, passage or measurement: {bare}"
    # Every non-site-fact type has its own entry; a family only covers FACT-*.
    own = [c for c in reg.types if not c.startswith("FACT-") and c not in cites.register().flags]
    assert not own, own


def test_the_register_names_only_types_that_exist() -> None:
    stale = sorted(set(cites.register().flags) - set(flag_plan.registry().types))
    assert not stale, f"reason_cites.yaml names flag types the registry no longer has: {stale}"


def _specs() -> list[tuple[str, cites.Spec]]:
    reg = cites.register()
    return [
        *(("family " + k, v) for k, v in reg.families.items()),
        *(("flag " + k, v) for k, v in reg.flags.items()),
        *(("bind " + k, v) for k, v in reg.binds.items()),
    ]


def test_every_ruling_id_named_is_in_the_register() -> None:
    known = cites.ruling_ids()
    reg = cites.register()
    named = [(w, r) for w, s in _specs() for r in s.ruling] + [
        ("area " + k, r) for k, a in reg.areas.items() for r in a.ruling
    ]
    unknown = [f"{w}: {r}" for w, r in named if r not in known]
    assert not unknown, "ruling ids not in rulings.yaml:\n" + "\n".join(unknown)


def test_every_passage_named_is_held_and_resolves() -> None:
    reg = cites.register()
    named = [(w, q) for w, s in _specs() for q in s.doc] + [
        ("area " + k, q) for k, a in reg.areas.items() for q in a.quote
    ]
    assert len(named) > 150
    broken = [f"{w}: {q}: {why}" for w, q in named if (why := _resolves(q))]
    assert not broken, "passages that do not resolve:\n" + "\n".join(broken)


def test_every_per_place_config_named_exists_and_carries_quotes() -> None:
    for where, spec in _specs():
        if spec.config:
            path = FLATS / "config" / f"{spec.config}.yaml"
            assert path.exists(), f"{where}: {path}"
            assert "quote" in path.read_text(encoding="utf-8"), where


def test_every_pdx_overlay_section_resolves() -> None:
    """The Portland Main Street and overlay lines moved out of
    pdx_overlays.py into config (2026-12-05); each must still resolve."""
    sections = cites.sections()
    assert len(sections) >= 40
    broken = [f"{q}: {why}" for _p, q in sections if (why := _resolves(q))]
    assert not broken, broken


# --- the mapped resource areas -------------------------------------------------


def test_every_resource_area_has_a_passage_or_a_ruling_and_why() -> None:
    reg = cites.register().areas
    assert set(reg) == set(AREAS), (sorted(set(AREAS) - set(reg)), sorted(set(reg) - set(AREAS)))
    bad = []
    for key, area in reg.items():
        if area.status not in ("verified", "partial", "not_held"):
            bad.append(f"{key}: status {area.status!r}")
        elif area.status in ("verified", "partial") and not area.quote:
            bad.append(f"{key}: {area.status} with no passage")
        elif area.status == "partial" and not area.why:
            bad.append(f"{key}: partial without why")
        elif area.status == "not_held" and not (area.ruling and area.why):
            bad.append(f"{key}: not held needs a ruling and why")
    assert not bad, bad


def test_a_resource_permit_flag_cites_its_area() -> None:
    f = flag_plan.Flag("RESOURCE-PERMIT", "or/clackamas/_unincorporated|clackamas_wqra", "CLOSER_LOOK_RESOURCE", source="mapped")
    got = cites.for_flag(f)
    assert got.code == cites.register().areas["clackamas_wqra"].quote
    landslide = cites.for_flag(dataclasses.replace(f, key="or/clackamas/gladstone|gladstone_landslide"))
    assert landslide.ruling == ("2026-11-18-gladstone-landslide-yellow-note",)


# --- the bind checks the screen can raise ---------------------------------------

#: Callees whose argument is a bind check's name.
_SEEDS = {"Bind": 0, "check": 0, "evaluate": 0, "CheckResult": 0}
#: Files where a bind check is born.
_SCANNED = ("score", "ingest", "geom", "fit")


def _constants(trees: dict[Path, ast.Module]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for tree in trees.values():
        for node in tree.body:
            value = getattr(node, "value", None)
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(value, ast.Constant) and isinstance(value.value, str):
                for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                    if isinstance(target, ast.Name) and target.id.isupper():
                        out.setdefault(target.id, set()).add(value.value)
    return out


def _name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _looped(name: str, node: ast.AST, parents: dict[ast.AST, ast.AST], literal) -> set[str] | None:
    """The literals a name takes in an enclosing ``for name, ... in ((...),)``
    loop -- or, through a closure, in the loop round the call of the closure."""
    scope = node
    while scope in parents:
        scope = parents[scope]
        loops = [n for n in ast.walk(scope) if isinstance(n, ast.For)] if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Module)) else []
        for loop in loops:
            target = loop.target
            elts = target.elts if isinstance(target, ast.Tuple) else [target]
            idx = next((i for i, e in enumerate(elts) if isinstance(e, ast.Name) and e.id == name), None)
            if idx is None or not isinstance(loop.iter, (ast.Tuple, ast.List)):
                continue
            out: set[str] = set()
            for row in loop.iter.elts:
                cell = row.elts[idx] if isinstance(row, (ast.Tuple, ast.List)) and isinstance(target, ast.Tuple) else row
                got = literal(cell)
                if got is None:
                    return None
                out |= got
            if out and _inside(node, loop, parents):
                return out
        if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return None
    return None


def _inside(node: ast.AST, outer: ast.AST, parents: dict[ast.AST, ast.AST]) -> bool:
    while node in parents:
        node = parents[node]
        if node is outer:
            return True
    return False


def _bind_checks() -> tuple[set[str], list[str]]:
    """Every literal check name the screen can raise, by reading its source.

    A check named through a parameter (``check(name, ...)``) is followed to
    every call of the function that parameter belongs to -- the function in
    scope at the call, nested or module-level -- until each name is a
    literal, a module constant or a parameter's default. What cannot be
    followed is returned as ``file:function(arg)``."""
    trees = {
        p: ast.parse(p.read_text(encoding="utf-8"))
        for p in FLATS.rglob("*.py")
        if "tests" not in p.parts and set(_SCANNED) & set(p.relative_to(FLATS).parts[:1])
    }
    consts = _constants(trees)
    names: set[str] = set()
    loose: list[str] = []
    funcs = (ast.FunctionDef, ast.AsyncFunctionDef)

    def literal(node: ast.AST | None) -> set[str] | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return {node.value}
        n = _name(node) if node is not None else None
        if n and n.isupper() and n in consts:
            return consts[n]
        return None

    for path, tree in trees.items():
        parents: dict[ast.AST, ast.AST] = {}
        for node in ast.walk(tree):
            for child in ast.iter_child_nodes(node):
                parents[child] = node

        def chain(node: ast.AST) -> list[ast.AST]:
            out = []
            while node in parents:
                node = parents[node]
                if isinstance(node, funcs):
                    out.append(node)
            return out

        def own_defs(scope: ast.AST) -> dict[str, ast.AST]:
            out: dict[str, ast.AST] = {}
            stack = list(ast.iter_child_nodes(scope))
            while stack:
                n = stack.pop()
                if isinstance(n, funcs):
                    out.setdefault(n.name, n)
                    continue
                stack.extend(ast.iter_child_nodes(n))
            return out

        defs_of = {id(scope): own_defs(scope) for scope in [tree, *(n for n in ast.walk(tree) if isinstance(n, funcs))]}

        def resolve(call: ast.Call) -> ast.AST | None:
            fn = call.func.id if isinstance(call.func, ast.Name) else None
            if fn is None:
                return None
            for scope in [*chain(call), tree]:
                hit = defs_of[id(scope)].get(fn)
                if hit is not None:
                    return hit
            return None

        #: def node id -> parameter index carrying the check name.
        followed: dict[int, int] = {}
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
        done: set[tuple[int, int]] = set()
        changed = True
        while changed:
            changed = False
            for call in calls:
                target = resolve(call)
                fn = _name(call.func)
                if target is not None and id(target) in followed:
                    pos = followed[id(target)]
                    param = target.args.args[pos].arg
                elif fn in _SEEDS and (target is None or fn in ("check",) and id(target) not in followed):
                    if target is not None and fn == "check":
                        continue  # a local helper named check: followed through its own parameter
                    pos, param = _SEEDS[fn], "check"
                else:
                    continue
                if (id(call), pos) in done:
                    continue
                done.add((id(call), pos))
                if len(call.args) > pos:
                    arg = call.args[pos]
                else:
                    arg = next((k.value for k in call.keywords if k.arg in (param, "check", "name")), None)
                    if arg is None:
                        continue  # the parameter's default, read where the def is followed
                got = literal(arg)
                if got is not None:
                    names.update(got)
                    continue
                if isinstance(arg, ast.Name) and (looped := _looped(arg.id, call, parents, literal)) is not None:
                    names.update(looped)
                    continue
                if isinstance(arg, ast.Name):
                    owner = next((f for f in chain(call) if arg.id in [a.arg for a in f.args.args]), None)
                    if owner is not None:
                        params = [a.arg for a in owner.args.args]
                        i = params.index(arg.id)
                        if id(owner) not in followed:
                            followed[id(owner)] = i
                            changed = True
                            defaults = owner.args.defaults
                            k = i - (len(params) - len(defaults))
                            if 0 <= k < len(defaults) and (d := literal(defaults[k])):
                                names.update(d)
                        continue
                where = next((f.name for f in chain(call)), "<module>")
                loose.append(f"{path.relative_to(FLATS).as_posix()}:{where}({ast.unparse(arg)})")
    # The unscreened gates' binds are named in config, not in code (rel17 coverage pack, 2026-12-05).
    from flats.ingest.unscreened import load as load_unscreened

    names |= {p.bind for _k, p in load_unscreened().plans() if p.bind}
    return names, sorted(set(loose))


#: Sites whose check name is not a literal, each with why its names are
#: covered anyway. A new one fails the test below until it is listed here.
_LOOSE = {
    # A local name that is not a bind check (an Overpass answer).
    "ingest/acquire.py:_fetch_overpass(doc)",
    "ingest/cemetery.py:fetch(doc)",
    "ingest/retail_land.py:fetch(answer)",
    # slack.evaluate builds the CheckResult from its own argument, whose
    # callers are followed above.
    "score/slack.py:evaluate(check)",
    # The flag plan turns every failed CheckResult into a bind under the
    # check's own name: the names are the ones found above.
    "score/screen.py:_account(c.check)",
    # An unscreened gate's red answer binds under the name flats/config/unscreened.yaml
    # gives it (unscreened-colours, Steph 2026-12-05); _bind_checks adds those names.
    "ingest/assign.py:_gate_plan(str(plan.bind))",
    # The second building's own window reading (item 561): a local name for the plan it
    # reads, not a bind; that pass colours no lot and binds nothing.
    "ingest/second_building.py:windows(asked)",
    "ingest/second_building.py:windows({**asked, 'foundation_cap': json.dumps(facts, default=float)})",
}


def test_every_bind_check_the_screen_can_raise_has_a_citation_path() -> None:
    names, loose = _bind_checks()
    assert {"fit_ft", "steep_ground", "use", "roll_red", "pod_width", "home_lot_area_sqft"} & names
    unlisted = [x for x in loose if x not in _LOOSE]
    assert not unlisted, f"check names the scan cannot follow -- list them in _LOOSE with why: {unlisted}"
    covered = set(CHECK_FIELD) | set(cites.register().binds)
    missing = sorted(names - covered)
    assert not missing, f"bind checks with no CHECK_FIELD field and no reason_cites.yaml entry: {missing}"


def test_every_bind_entry_is_a_check_that_exists() -> None:
    names, _ = _bind_checks()
    stale = sorted(set(cites.register().binds) - names - {"steep_ground"})
    assert not stale, stale


def test_every_corpus_value_a_reason_quotes_has_a_quote() -> None:
    """A bind on a CHECK_FIELD check, or a flag naming a field, cites that
    field's quote on the lot's own zone; none may be unquoted."""
    fields = set(CHECK_FIELD.values())
    for _w, spec in _specs():
        fields |= set(spec.fields)
    unquoted = []
    for layer_id, layer in load_trusted(strict=False).rules.layers.items():
        for zone_code, zone in layer.zones.items():
            for f in fields & set(zone.values):
                v = zone.values[f]
                if not v.prov.quote and not v.prov.drawn:
                    unquoted.append(f"{layer_id} {zone_code}.{f}")
    assert not unquoted, unquoted[:50]


# --- the colour does not move ----------------------------------------------------

#: Fixture lots across places, zones and failure kinds.
_LOTS = [
    {},
    {"zone": "CM2"},
    {"area_sqft": 1800.0, "lot_width_ft": 18.0, "frontage_ft": 18.0},
    {"jurisdiction": "gresham", "zone": "LDR-7", "front_bearings_json": "[0.0, 90.0]"},
    {"jurisdiction": "fairview", "zone": "VC"},
    {"jurisdiction": "milwaukie", "zone": "R-5", "sewer_main_dist_ft": 400.0, "in_sewer_district": False},
    {"jurisdiction": "oregon_city", "zone": "R-6"},
    {"jurisdiction": "multnomah_unincorporated", "zone": "R-7", "sewer_main_dist_ft": 400.0, "in_sewer_district": None},
    {"ovl_fema_sfha": True, "split_zone": True},
    {"tier": "C", "fronts_cul_de_sac": True},
]


@pytest.fixture(scope="module")
def screened():
    corpus = load_trusted(strict=False).rules
    policy, rel = slack.load_policy(), relief.load_policy()
    out = []
    for over in _LOTS:
        lot = lot_from_row(row(**over), corpus.layers)
        out.extend(screen_lot(lot, [pod()], rules=corpus, policy=policy, relief=rel, step_deg=30.0))
    return out


def _strip(text: str | None) -> list[dict]:
    rows = json.loads(text) if text else []
    for r in rows:
        r.pop("cite", None)
    return rows


def _strip_forms(text: str | None) -> dict:
    """The forms record, written with the row (FOLLOWUPS 364), repeats its reasons."""
    forms = json.loads(text) if text else {}
    for form in forms.values():
        for r in [*form.get("binds", ()), *form.get("flags", ())] if isinstance(form, dict) else ():
            r.pop("cite", None)
    return forms


def test_old_and_new_rows_differ_only_by_the_cites(screened, monkeypatch) -> None:
    new = [row_for(s) for s in screened]
    with monkeypatch.context() as m:
        m.setattr(cites, "cited", lambda items, *a, **k: tuple(items))
        old = [row_for(s) for s in screened]
    colours = set()
    for o, n in zip(old, new, strict=True):
        assert {k: v for k, v in o.items() if k not in ("flags", "binds", "forms")} == {
            k: v for k, v in n.items() if k not in ("flags", "binds", "forms")
        }
        assert _strip_forms(o["forms"]) == _strip_forms(n["forms"])
        assert _strip(o["flags"]) == _strip(n["flags"])
        assert _strip(o["binds"]) == _strip(n["binds"])
        colours.add(n["colour"])
    # Meaningful only if the fixtures reach more than one colour and carry reasons.
    assert len(colours) >= 2, colours
    reasons = [r for n in new for col in ("flags", "binds") for r in (json.loads(n[col]) if n[col] else [])]
    assert len(reasons) >= 5


def test_every_reason_on_a_screened_row_carries_a_cite(screened) -> None:
    bare = []
    for s in screened:
        r = row_for(s)
        for col in ("flags", "binds"):
            for item in json.loads(r[col]) if r[col] else []:
                # The row holds the key; the text is re-read from config and
                # must come back as exactly the citation the run stored.
                stored = item.get("cite")
                assert isinstance(stored, str) and len(stored) == cites.KEY_LEN, item
                c = cites.resolve(item, s.rules, jurisdiction=s.lot.jurisdiction)
                assert c.key == stored, (s.lot.zone, item)
                if not c:
                    bare.append(f"{s.lot.jurisdiction} {s.lot.zone} {item.get('code') or item.get('check')}")
                # A miss against a zone figure cites the line that prints it.
                if item.get("check") in CHECK_FIELD and not c.code:
                    bare.append(f"{s.lot.jurisdiction} {s.lot.zone} {item['check']}: no code line")
    assert not bare, bare


def test_a_stored_row_stays_small(screened, monkeypatch) -> None:
    """VM 114's pool is tight (FOLLOWUPS 241): the cites add only their keys,
    well under 300 bytes a lot-design row on average (~3.3 KB in full)."""
    new = [row_for(s) for s in screened]
    with monkeypatch.context() as m:
        m.setattr(cites, "cited", lambda items, *a, **k: tuple(items))
        old = [row_for(s) for s in screened]

    def size(rows: list[dict]) -> int:
        return sum(len(r["flags"] or "") + len(r["binds"] or "") for r in rows)

    assert (size(new) - size(old)) / len(new) < 250


def test_the_colour_reads_the_same_with_and_without_cites() -> None:
    """Every flag type and every bind check, alone and together, colours the
    same once cited and once read back from the stored JSON."""
    flags = [flag_plan.Flag(c, "|".join(["x"] * len(t.key)), "TEST") for c, t in flag_plan.registry().types.items()]
    binds = [flag_plan.Bind(c, 1.0, 2.0, -1.0) for c in sorted(set(CHECK_FIELD) | set(cites.register().binds))]
    groups = [[f] for f in flags] + [[b] for b in binds] + [flags, binds, flags + binds]
    for g in groups:
        fl = [x for x in g if isinstance(x, flag_plan.Flag)]
        bi = [x for x in g if isinstance(x, flag_plan.Bind)]
        cf, cb = cites.cited(fl), cites.cited(bi)
        assert all(x.cite for x in (*cf, *cb))
        back_f = [flag_plan.Flag.from_json(d) for d in json.loads(flag_plan.dumps(cf) or "[]")]
        back_b = [flag_plan.Bind.from_json(d) for d in json.loads(flag_plan.dumps(cb) or "[]")]
        want = flag_plan.colour(bi, fl)
        assert flag_plan.colour(cb, cf) == want == flag_plan.colour(back_b, back_f)
        assert back_f == fl and back_b == bi  # the cite is never compared
        # The row keeps each cite's key; the text is re-read from config.
        assert [x.cite for x in back_f] == [x.cite.key for x in cf]
        assert [x.cite for x in back_b] == [x.cite.key for x in cb]


def test_the_assign_rows_cite_their_reasons_and_keep_their_colour(monkeypatch) -> None:
    lot = {"tlid": "1S1E01AA  -00100", "jurisdiction": "portland", "rules_layer": "or/multnomah/portland", "zone": "R5"}
    use = assign._Answered(("red", "USE_PROHIBITED", "red", "USE_PROHIBITED"), None, "or/multnomah/portland/33.110.txt#L1")
    rows = [assign.prohibited_row(lot, "pod@1", use)]
    for reason in sorted(assign.GATE_FLAG):
        rows.append(assign.synthetic_row(lot, "pod@1", reason))
    with monkeypatch.context() as m:
        m.setattr(cites, "cited", lambda items, *a, **k: tuple(items))
        old = [assign.prohibited_row(lot, "pod@1", use)] + [
            assign.synthetic_row(lot, "pod@1", r) for r in sorted(assign.GATE_FLAG)
        ]
    for o, n in zip(old, rows, strict=True):
        assert o["colour"] == n["colour"]
        assert _strip(o.get("flags")) == _strip(n.get("flags"))
        assert _strip(o.get("binds")) == _strip(n.get("binds"))
        for col in ("flags", "binds"):
            for item in json.loads(n[col]) if n.get(col) else []:
                assert item.get("cite"), (col, item)
    (use_bind,) = json.loads(rows[0]["binds"])
    want = cites.for_bind(flag_plan.Bind.from_json(use_bind), quotes={"quadplex_allowed": "or/multnomah/portland/33.110.txt#L1"})
    assert want.code == ("or/multnomah/portland/33.110.txt#L1",) and use_bind["cite"] == want.key
