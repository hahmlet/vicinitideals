"""Scope by reach (flats/ingest/reach.py, FOLLOWUPS 244 part b).

A scope must hold every lot a change can move, must say "everything" when it
cannot tell, must keep every GREEN lot in, and when it is wrong anyway the
control sample must catch it: the last tests plant a miss the recorder cannot
see and require ``check`` to fail on it.
"""

from __future__ import annotations

import ast
import json
import subprocess
import textwrap
import types
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from flats.ingest import reach, trace
from flats.ingest.reach import WHOLE, BuiltDiff, Reach, Store, built_diff, code_diff, unit_changes
from flats.ingest.trace import Recorder, SourceIndex

pytestmark = pytest.mark.unit

BASE = '''
import functools

LIMIT = 10
SPARE = 1


@functools.lru_cache(maxsize=None)
def table(kind):
    return weights()[kind]


def weights():
    return {"wide": 3, "narrow": 1}


def bonus(kind):
    return 0


def hidden(kind, _memo={}):
    if kind not in _memo:
        _memo[kind] = bonus(kind)
    return _memo[kind]


def wide(lot):
    if lot["w"] > LIMIT:
        return "green"
    return "yellow"


def narrow(lot):
    return "red"


def rows_of(table):
    return [dict(r) for r in table]


def screen(lot):
    if lot["kind"] == "wide":
        answer = wide(lot)
    else:
        answer = narrow(lot)
    return answer, table(lot["kind"]) + hidden(lot["kind"])
'''

LOTS = [
    {"TLID": "W1", "kind": "wide", "w": 20},
    {"TLID": "W2", "kind": "wide", "w": 5},
    {"TLID": "W3", "kind": "wide", "w": 30},
    {"TLID": "N1", "kind": "narrow", "w": 20},
    {"TLID": "N2", "kind": "narrow", "w": 5},
    {"TLID": "N3", "kind": "narrow", "w": 30},
]


def index_of(source: str) -> SourceIndex:
    return SourceIndex({"screen.py": textwrap.dedent(source)})


def changed(base: str, new: str, unit: str = "f") -> set[int]:
    return unit_changes(index_of(base).by_key[f"screen.py:{unit}"], index_of(new).by_key[f"screen.py:{unit}"])


# --- the code diff ----------------------------------------------------------------------

F = """
def f(a):
    x = 1
    if a:
        y = 2
        z = 3
    else:
        y = 4
    return x + y
"""
# Ordinals of f: 0 x=1, 1 the if, 2 y=2, 3 z=3, 4 y=4, 5 the return.


def test_a_changed_statement_reaches_the_lots_that_ran_it() -> None:
    assert changed(F, F.replace("y = 2", "y = 22")) == {2}
    assert changed(F, F.replace("if a:", "if a > 1:")) == {1}


def test_a_new_statement_reaches_the_lots_that_ran_the_one_before_it() -> None:
    assert changed(F, F.replace("        z = 3\n", "        z = 3\n        w = 5\n")) == {3}
    # After a compound statement: whoever ran it or anything in it.
    assert changed(F, F.replace("    return x + y", "    q = 9\n    return x + y")) == {1, 2, 3, 4}


def test_a_new_first_statement_of_a_block_reaches_whoever_reached_the_block() -> None:
    assert changed(F, F.replace("        y = 2\n", "        w = 0\n        y = 2\n")) == {1, 2, 3, 4}


def test_a_statement_moved_under_another_condition_is_the_whole_function() -> None:
    # Out of the if and into the open: it now runs for every lot.
    assert changed(F, "\ndef f(a):\n    x = 1\n    y = 2\n    z = 3\n    return x + y\n") == {WHOLE}
    # The two branches swapped: each statement is matched, under the other condition.
    swapped = F.replace("        y = 2\n        z = 3\n    else:\n        y = 4", "        y = 4\n    else:\n        y = 2\n        z = 3")
    assert changed(F, swapped) == {WHOLE}


def test_the_branches_of_one_statement_are_told_apart() -> None:
    # z = 3 moves from the if-branch to the else-branch: the same statement, under the other condition.
    assert changed(F, F.replace("        z = 3\n    else:", "    else:\n        z = 3")) == {WHOLE}
    # First in the else-branch, nothing in that block comes before it (the if-branch's last
    # statement is not "before" it): whoever reached the if.
    assert changed(F, F.replace("    else:\n", "    else:\n        w = 0\n")) == {1, 2, 3, 4}


def test_the_def_line_is_the_whole_function_unless_it_only_gains_arguments() -> None:
    assert changed(F, F.replace("def f(a):", "def f(a, b=None):")) == set()
    assert changed(F, F.replace("def f(a):", "def f(a, b):")) == {WHOLE}
    assert changed(F, F.replace("def f(a):", "@cached\ndef f(a):")) == {WHOLE}


def test_a_comment_or_a_docstring_changes_nothing() -> None:
    a, b = index_of(F), index_of(F.replace("    x = 1", '    """Why."""\n    # a note\n    x = 1'))
    assert a.by_key["screen.py:f"].digest == b.by_key["screen.py:f"].digest


def test_a_changed_constant_is_a_changed_name_and_a_new_one_is_not() -> None:
    a = {"screen.py": textwrap.dedent(BASE)}
    b = {"screen.py": textwrap.dedent(BASE.replace("LIMIT = 10", "LIMIT = 12\nFRESH = 3"))}
    diff = code_diff(SourceIndex(a), SourceIndex(b), a, b)
    assert set(diff.names) == {("screen.py", "LIMIT", False)}
    assert not diff.statements and not diff.everything


def test_top_level_code_that_binds_no_name_is_everything() -> None:
    a = {"screen.py": textwrap.dedent(BASE)}
    b = {"screen.py": textwrap.dedent(BASE + "\nregister(screen)\n")}
    assert code_diff(SourceIndex(a), SourceIndex(b), a, b).everything


def test_a_name_is_followed_through_imports_but_not_into_a_namesake() -> None:
    sources = {
        "a.py": "LIMIT = 1\n\ndef here():\n    return LIMIT\n",
        "b.py": "from flats.a import LIMIT as CAP\n\ndef there():\n    return CAP\n",
        "c.py": "from flats import a\n\ndef far():\n    return a.LIMIT\n",
        "d.py": "LIMIT = 5\n\ndef namesake():\n    return LIMIT\n",
    }
    index = SourceIndex(sources)
    named = reach.Naming(index, sources).statements("a.py", "LIMIT")
    assert {index.unit_of_gid(g)[0].key for g in named} == {"a.py:here", "b.py:there", "c.py:far"}


# --- what the commits build at set-up ----------------------------------------------------


def built(**layers: Any) -> dict[str, Any]:
    return {"built": {"designs": "d"}, "layers": layers}


def layer(zones: dict[str, str], *, defaults: str = "x", readings: str = "r", like: dict | None = None) -> dict[str, Any]:
    return {"layer": {"defaults": defaults, "readings": readings},
            "zones": {z: {"values": v} for z, v in zones.items()}, "like": like or {}, "names": []}


def test_a_changed_zone_is_its_lots_and_a_ledger_field_is_nobodys() -> None:
    a = built(**{"or/x/city": layer({"R5": "1", "R7": "1"})})
    b = built(**{"or/x/city": layer({"R5": "2", "R7": "1"}, readings="another reading ledger")})
    diff = built_diff(a, b)
    assert set(diff.zones) == {("or/x/city", "R5")} and not diff.places and not diff.everything


def test_a_place_wide_value_is_the_whole_place_and_a_new_place_is_itself() -> None:
    a = built(**{"or/x/city": layer({"R5": "1"})})
    b = built(**{"or/x/city": layer({"R5": "1"}, defaults="y"), "or/x/town": layer({"R1": "1"})})
    assert set(built_diff(a, b).places) == {"or/x/city", "or/x/town"}


def test_a_zone_that_incorporates_a_changed_zone_changes_with_it() -> None:
    like = {"MU": {"zone": "R5"}}
    a = built(**{"or/x/city": layer({"R5": "1", "MU": "1"}, like=like)})
    b = built(**{"or/x/city": layer({"R5": "2", "MU": "1"}, like=like)})
    assert set(built_diff(a, b).zones) == {("or/x/city", "R5"), ("or/x/city", "MU")}


def test_anything_else_built_at_set_up_that_differs_is_everything() -> None:
    a, b = built(), built()
    b["built"]["designs"] = "another catalog"
    assert built_diff(a, b).everything


def test_changed_zones_and_places_are_matched_to_lots() -> None:
    lots = pd.DataFrame({
        "TLID": ["a", "b", "c", "d"], "place": ["or/x/city", "or/x/city", "or/x/town", "or/y/other"],
        "zone": ["R-5", "R7", "R1", "R5"], "colour": ["red"] * 4, "screened": [True] * 4,
    })
    r = Reach()
    reach.built_reach(BuiltDiff(places={"or/x/town": "new"}, zones={("or/x/city", "R5"): "values"}), lots, r)
    assert set(r.lots) == {"a", "c"}  # "R-5" is R5; another place's R5 is not
    # A zone no lot carries under that name takes the place, not a guess.
    r = Reach()
    reach.built_reach(BuiltDiff(zones={("or/x/city", "R9"): "values"}), lots, r)
    assert set(r.lots) == {"a", "b"}


def test_no_screen_code_reads_a_ledger_field() -> None:
    """``LEDGER_FIELDS`` are left out of the comparison because the screen never reads them off a
    place. A new file that mentions one must be read: if it reads a place's ledger, take the field
    out of ``LEDGER_FIELDS``; if it means something else, add the file here."""
    root = Path(reach.__file__).resolve().parents[1]
    ledger_side = ("encode/", "provenance/", "tests/", "rules/loader.py", "rules/model.py", "watch/", "ingest/reach.py")
    seen: dict[str, set[str]] = {}
    for path in root.rglob("*.py"):
        rel = path.relative_to(root).as_posix()
        if rel.startswith(ledger_side):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Attribute) and node.attr in reach.LEDGER_FIELDS:
                if ast.unparse(node) == "end_doors.words":
                    continue  # a function of rules/end_door.py, not a place's ledger; the rest of screen.py stays watched
                seen.setdefault(node.attr, set()).add(rel)
    assert seen.get("crossrefs", set()) == set()
    assert seen.get("readings", set()) <= {
        "foundation/rows.py", "ingest/second_building.py",
    }  # a soil measure's readings; a lot's own lines read again by window_check.readings (FOLLOWUPS 610)
    assert seen.get("words", set()) <= {
        "foundation/cap.py", "foundation/report.py", "foundation/rows.py", "foundation/__main__.py",
        "geom/institutional.py", "geom/others_way.py", "geom/owner_record.py", "geom/pdx_overlays.py", "geom/pdx_transit.py", "geom/roll.py", "geom/utility_ground.py",
        "ingest/assign.py", "ingest/batch.py", "ingest/door_transit.py", "ingest/institutional.py",
        "ingest/owner_types.py",  # its own config: the words an owner type is told by, and the type in plain words (FOLLOWUPS 620)
        "ingest/quadfit.py", "ingest/retail_land.py",
        "ingest/state_highway.py", "ingest/unscreened.py", "rules/end_door.py",
    }  # each a finding's or a category's own words, none a place's ledger


# --- the sample, the outputs, the rule ----------------------------------------------------


def county(n: int = 400) -> pd.DataFrame:
    rows = []
    for i in range(n):
        colour = "green" if i % 40 == 0 else "yellow" if i % 8 == 0 else "red"
        rows.append({"TLID": f"L{i:04d}", "place": f"or/x/p{i % 4}", "zone": "R5", "colour": colour,
                     "screened": i % 10 != 9})
    return pd.DataFrame(rows)


def test_the_control_sample_is_outside_the_scope_screened_and_half_yellow() -> None:
    lots = county()
    scope = set(lots["TLID"][:50]) | set(lots.loc[lots["colour"] == "green", "TLID"])
    sample = reach.control_sample(lots, scope, size=60, seed=3)
    about = lots.set_index("TLID")
    assert not set(sample) & scope
    assert about.loc[sample, "screened"].all()
    assert (about.loc[sample, "colour"] == "yellow").sum() >= 30
    assert about.loc[sample, "place"].nunique() == 4
    assert sample == reach.control_sample(lots, scope, size=60, seed=3)
    assert sample != reach.control_sample(lots, scope, size=60, seed=4)


def test_the_summary_is_what_the_dashboard_reads(tmp_path: Path) -> None:
    lots = county()
    r = Reach()
    r.add(["L0001", "L0002"], "code:screen.py:wide")
    r.add(["L0002"], "zone:or/x/p2:R5")
    r.add(["L0009"], "code:screen.py:wide")  # never screened: assign answers it, so it is in no scan
    got = reach.write_scope(tmp_path, lots, r, ["L0003", "L0004"], base="aaa", new="bbb", declared=False)
    said = json.loads((tmp_path / "scope.json").read_text(encoding="utf-8"))
    assert said == got and said["kind"] == "scoped" and said["lots"] == 4
    assert said["reasons"] == {"code": 2, "control": 2, "zone": 1}
    assert (tmp_path / "scope.txt").read_text(encoding="utf-8").split() == ["L0001", "L0002"]
    assert (tmp_path / "scan.txt").read_text(encoding="utf-8").split() == ["L0001", "L0002", "L0003", "L0004"]
    assert "L0001,or/x/p1,R5,red,scope,code:screen.py:wide" in (tmp_path / "scope.csv").read_text(encoding="utf-8")


def test_a_change_that_cannot_be_mapped_is_a_full_scan_and_says_why(tmp_path: Path) -> None:
    lots = county()
    r = Reach(everything=["the input 'dem' changed and no --input-lots says which lots it touches"])
    said = reach.write_scope(tmp_path, lots, r, ["L0003"], base="aaa", new="bbb", declared=False)
    assert said["kind"] == "full" and said["lots"] == int(lots["screened"].sum()) and said["control_sample"] == 0
    assert said["reasons"] == {"everything": said["lots"]} and said["why_full"] == r.everything


def test_a_full_scan_is_owed_after_a_miss_a_declared_scope_or_too_long() -> None:
    now = datetime(2026, 12, 30, tzinfo=timezone.utc)
    scoped = {"kind": "scoped", "at": "2026-12-20T09:00:00+00:00"}
    assert reach.full_due([scoped], now=now) == []
    assert "control sample moved" in reach.full_due([{**scoped, "control_moves": 2}], now=now)[0]
    assert "declared by hand" in reach.full_due([{**scoped, "declared": True}], now=now)[0]
    assert "14 scoped scans" in reach.full_due([scoped] * 14, now=now)[0]
    assert "days old" in reach.full_due([{**scoped, "at": "2026-12-01T09:00:00+00:00"}], now=now)[0]
    # A full scan that was screened starts the count again.
    assert reach.full_due([{**scoped, "control_moves": 2}, {"kind": "full", "screened": True}, scoped], now=now) == []


def test_a_declared_reach_reads_the_assign_columns() -> None:
    lots = pd.DataFrame([
        {"TLID": "a", "place": "or/multnomah/portland", "zone": "RM2", "colour": "green", "screened": True,
         "binds": "[]", "reasons": "", "observed": json.dumps({"alley_at_rear": True})},
        {"TLID": "b", "place": "or/multnomah/portland", "zone": "R5", "colour": "red", "screened": True,
         "binds": json.dumps([{"check": "fit_ft"}]), "reasons": "FOUNDATION_STAIR_ROOM", "observed": "{}"},
        {"TLID": "c", "place": "or/multnomah/gresham", "zone": "RM2", "colour": "red", "screened": True,
         "binds": "[]", "reasons": "", "observed": json.dumps({"alley_at_rear": True})},
    ])
    r = Reach()
    reach.declared_reach([
        {"name": "rm_alley", "where": {"place": "portland$", "zone": r"^RM\s?[1-4]\b", "observed_true": ["alley_at_rear"]}},
        {"name": "steps", "where": {"reasons_any": ["FOUNDATION_STAIR_ROOM"], "colour": ["red"]}},
    ], lots, r)
    assert dict(r.lots) == {"a": ["declared:rm_alley"], "b": ["declared:steps"]}


# --- the rows and the run's side files ------------------------------------------------------


def test_a_changed_or_new_row_is_reached_and_a_new_empty_field_is_not(tmp_path: Path) -> None:
    from flats.ingest import batch

    before = [{"TLID": "a", "x": 1, "y": None}, {"TLID": "b", "x": 2, "y": [1, 2]}, {"TLID": "gone", "x": 0}]
    after = [
        {"TLID": "a", "x": 1, "y": None, "z": None},  # new code adds a field that holds nothing here
        {"TLID": "b", "x": 2, "y": [1, 3], "z": None},  # a measurement moved
        {"TLID": "c", "x": 1, "z": None},  # a lot the last run did not hold
        {"TLID": "d", "x": 5},
    ]
    before.append({"TLID": "d", "x": 5, "old": None})  # a field the new code dropped, which held nothing
    batch.write_row_marks(before, tmp_path / "a.parquet")
    batch.write_row_marks(after, tmp_path / "b.parquet")
    moved, gone = reach.rows_changed(pd.read_parquet(tmp_path / "a.parquet"), pd.read_parquet(tmp_path / "b.parquet"))
    assert moved == {"b", "c"} and gone == {"gone"}
    assert batch.row_marks({"v": None})["v"] == batch.NO_VALUE_MARK


def test_the_record_rides_beside_the_parts_and_the_answers_are_the_same(tmp_path: Path, monkeypatch) -> None:
    """A run with FLATS_TRACE=1 writes what each lot ran under ``parts/trace``; its records and its
    timings are the run's without it."""
    from flats.ingest import batch, quadfit

    rows = [{"TLID": f"T{i}", "area_sqft": 5000.0 + i} for i in range(5)]
    monkeypatch.setattr(quadfit, "_work_chunk", lambda rs: [{"TLID": r["TLID"], "design": "pod", "colour": "red"} for r in rs])
    monkeypatch.setattr(trace, "_RECORDER", None)

    def run(where: Path) -> tuple[Any, Any]:
        where.mkdir()
        frame, timings, _ = batch.screen_rows(list(rows), where, processes=1, chunk_size=2, init=lambda *a: None,
                                              initargs=(), log=lambda *_: None)
        return frame, timings

    monkeypatch.delenv(trace.ENV, raising=False)
    plain, _ = run(tmp_path / "plain")
    assert not (tmp_path / "plain" / "trace").exists()
    monkeypatch.setenv(trace.ENV, "1")
    try:
        traced, timings = run(tmp_path / "traced")
    finally:
        if trace._RECORDER is not None:
            trace._RECORDER.stop()
    pd.testing.assert_frame_equal(plain, traced)
    assert trace.COLUMN not in timings.columns
    kept = pd.concat([pd.read_parquet(p) for p in sorted((tmp_path / "traced" / "trace").glob("*.parquet"))])
    assert sorted(kept["TLID"]) == [r["TLID"] for r in rows]
    assert all(json.loads(t)["t"] for t in kept[trace.COLUMN])


# --- end to end, on a small package in a git repository -----------------------------------


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com",
                           "-c", "core.autocrlf=false", *args], check=True, capture_output=True, text=True).stdout.strip()


def _commit(repo: Path, source: str) -> str:
    (repo / "flats").mkdir(exist_ok=True)
    (repo / "flats" / "screen.py").write_text(textwrap.dedent(source), encoding="utf-8", newline="\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "x")
    return _git(repo, "rev-parse", "HEAD")


def _load(repo: Path, tag: str) -> Any:
    # Compiled from the text, not imported: an import would reuse the bytecode of an earlier
    # commit when two commits of the file have the same size and second.
    path = (repo / "flats" / "screen.py").resolve()
    module = types.ModuleType(f"flats_reach_test_{tag}")
    module.__file__ = str(path)
    exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), module.__dict__)
    return module


def _probe(package: Path, **_: Any) -> dict[str, Any]:
    """The set-up probe for the small package: it builds nothing and reads nothing."""
    return {"layers": {}, "built": {}, "files": {"import": [], "load": []}, "statements": None,
            "table": SourceIndex.of_tree(package).digest(), "consts": {}, "kept": {}}


@pytest.fixture
def world(tmp_path: Path):
    """A repository holding the small screen at its base commit, every lot screened under the
    recorder, and the trace store that run fills."""
    repo = (tmp_path / "repo").resolve()
    repo.mkdir()
    _git(repo, "init", "-q")
    base = _commit(repo, BASE)
    module = _load(repo, "base")
    rec = Recorder(repo / "flats")
    rec.start()
    answers, timings = {}, []
    try:
        rec.init_begins()
        for lot in LOTS:
            rec.begin()
            answers[lot["TLID"]] = module.screen(lot)
            timings.append({"TLID": lot["TLID"], **rec.end()})
    finally:
        rec.stop()
    store = Store(tmp_path / "store")
    index = SourceIndex(reach.sources_at(repo, base))
    store.collect(pd.DataFrame(timings), index, base, "the base run")
    store.collect_pool(trace.ROWS, trace.pack([index.by_key["screen.py:rows_of"].gid0], index.statements), index.statements)
    lots = pd.DataFrame([{"TLID": lot["TLID"], "place": "or/x/city", "zone": "R5", "colour": answers[lot["TLID"]][0],
                          "screened": True} for lot in LOTS])
    return repo, base, store, lots, answers


def _rescreen(repo: Path, tag: str, tlids: set[str]) -> dict[str, Any]:
    """The new commit's answers for ``tlids``, on a worker started afresh, in file order."""
    module = _load(repo, tag)
    return {lot["TLID"]: module.screen(lot) for lot in LOTS if lot["TLID"] in tlids}


def _scope(world: Any, new_source: str) -> tuple[Reach, dict[str, Any], dict[str, Any]]:
    repo, base, store, lots, answers = world
    new = _commit(repo, new_source)
    got = reach.scope(repo, base, new, lots, store=store, prober=_probe, log=lambda *_: None)
    return got, answers, _rescreen(repo, new[:8], {lot["TLID"] for lot in LOTS})


def _code_reached(got: Reach) -> set[str]:
    return {t for t, why in got.lots.items() if set(why) - {reach.GREEN_GUARD, reach.YELLOW_GUARD}}


def test_a_changed_branch_reaches_only_the_lots_that_took_it(world) -> None:
    got, before, after = _scope(world, BASE.replace('return "yellow"', 'return "orange"'))
    assert not got.everything
    # W2 is the one wide lot under the limit: it alone ran the changed line.
    assert _code_reached(got) == {"W2"}
    assert {t for t in before if before[t] != after[t]} == {"W2"}
    # Every GREEN lot is in the scope whatever the reach says.
    assert {t for t, why in got.lots.items() if reach.GREEN_GUARD in why} == {"W1", "W3"}


def test_a_changed_constant_reaches_the_lots_that_ran_a_statement_naming_it(world) -> None:
    got, before, after = _scope(world, BASE.replace("LIMIT = 10", "LIMIT = 25"))
    assert _code_reached(got) == {"W1", "W2", "W3"}
    assert {t for t in before if before[t] != after[t]} == {"W1"} and "W1" in got.lots


def test_a_change_beneath_a_kept_answer_reaches_every_lot_that_reads_it(world) -> None:
    got, before, after = _scope(world, BASE.replace('{"wide": 3, "narrow": 1}', '{"wide": 4, "narrow": 2}'))
    # Only W1 and N1 ran weights() -- they filled the cache -- but every lot read the kept answer.
    assert _code_reached(got) == {lot["TLID"] for lot in LOTS}
    assert {t for t in before if before[t] != after[t]} == set(before)


def test_code_that_builds_the_rows_needs_the_rows_compared(world, tmp_path: Path) -> None:
    """``rows_of`` runs once for the whole run, in no lot's record. A change to it is a full scan
    until two ``rows.parquet`` say which rows it moved."""
    from flats.ingest import batch

    repo, base, store, lots, _ = world
    new = _commit(repo, BASE.replace("return [dict(r) for r in table]", "return [dict(r, extra=1) for r in table]"))
    blind = reach.scope(repo, base, new, lots, store=store, prober=_probe, log=lambda *_: None)
    assert any("rows are built" in why for why in blind.everything)
    batch.write_row_marks([{"TLID": lot["TLID"], "w": lot["w"]} for lot in LOTS], tmp_path / "a.parquet")
    batch.write_row_marks([{"TLID": lot["TLID"], "w": lot["w"] + (lot["TLID"] == "N2")} for lot in LOTS], tmp_path / "b.parquet")
    rows = (pd.read_parquet(tmp_path / "a.parquet"), pd.read_parquet(tmp_path / "b.parquet"))
    seen = reach.scope(repo, base, new, lots, store=store, prober=_probe, rows=rows, log=lambda *_: None)
    assert not seen.everything and _code_reached(seen) == {"N2"} and seen.lots["N2"] == ["row"]


def test_an_untouched_package_reaches_only_the_green_guard(world) -> None:
    got, before, after = _scope(world, BASE + "\n# a note\n")
    assert not got.everything and _code_reached(got) == set() and before == after


def test_every_yellow_is_in_when_the_code_changed_and_not_for_rules_or_a_comment(world, tmp_path: Path) -> None:
    """rel28: 5 YELLOW control lots changed their answer after an edit to the searches nobody had
    declared for them; no RED did."""
    repo, base, store, lots, _ = world
    extra = pd.DataFrame([{"TLID": t, "place": "or/x/city", "zone": "R5", "colour": c, "screened": s}
                          for t, c, s in (("Y", "yellow", True), ("U", "unknown", True), ("Q", "yellow", False))])
    lots = pd.concat([lots, extra], ignore_index=True)

    def guarded(new: str, **more: Any) -> tuple[set[str], Reach]:
        got = reach.scope(repo, base, new, lots, prober=_probe, log=lambda *_: None, declared_lots={"hand": ["N1"]}, **more)
        return {t for t, why in got.lots.items() if reach.YELLOW_GUARD in why}, got

    (repo / "flats" / "policy.yaml").write_text("a: 1\n", encoding="utf-8", newline="\n")
    said, got = guarded(_commit(repo, BASE + "\n# a note\n"))  # a config file and a comment
    assert said == set() and "no code changed" in got.notes[reach.YELLOW_GUARD]
    coded = _commit(repo, BASE.replace("def bonus(kind):\n    return 0", "def bonus(kind):\n    return 7"))
    said, got = guarded(coded)
    assert said == {"W2", "Y", "U"} and "N2" not in got.lots  # an unscreened lot is in no scan; a RED needs a reason
    summary = reach.write_scope(tmp_path / "s", lots, got, [], base=base, new=coded, declared=True)
    detail = json.loads((tmp_path / "s" / "reach.json").read_text(encoding="utf-8"))
    assert summary["yellow_guard_alone"] == 3 and detail["by_reason"][reach.YELLOW_GUARD] == 3
    # A YELLOW the assign answered alone (a city with no rules here) never met the code that changed.
    assert guarded(coded, bridge={"W2", "Y", "N2"})[0] == {"W2", "Y"}
    said, got = guarded(coded, yellow_guard=False)
    assert said == set() and "off" in got.notes[reach.YELLOW_GUARD]


def _bridge(path: Path, answers: dict[str, Any]) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([{"TLID": t, "design": "pod", "colour": a[0], "triage": "unknown", "if_signed": a[0], "score": a[1]}
                  for t, a in answers.items()]).to_parquet(path / "lots.parquet", index=False)
    return path


def test_a_planted_miss_is_caught_by_the_control_sample(world, tmp_path: Path) -> None:
    """``hidden`` keeps answers in a default argument, a shape the recorder does not know, so a
    change to ``bonus`` reaches (by the trace) only the two lots that filled it. The other four
    read the kept answer and move too. The scope misses them; the control sample must not."""
    repo, base, store, lots, before = world
    new = _commit(repo, BASE.replace("def bonus(kind):\n    return 0", "def bonus(kind):\n    return 7"))
    got = reach.scope(repo, base, new, lots, store=store, prober=_probe, log=lambda *_: None, yellow_guard=False)
    reached = _code_reached(got)
    assert reached == {"W1", "N1"}  # the miss, planted: W2, W3, N2 and N3 move as well
    scope = set(got.lots)
    control = reach.control_sample(lots, scope, size=10, seed=0)
    assert set(control) == {"N2", "N3", "W2"}  # W3 is GREEN: the guard already screens it
    out = tmp_path / "scope"
    reach.write_scope(out, lots, got, control, base=base, new=new, declared=False)
    scan = set((out / "scan.txt").read_text(encoding="utf-8").split())
    assert scan == {lot["TLID"] for lot in LOTS}
    partial = _bridge(tmp_path / "partial", _rescreen(repo, "planted", scan))
    whole = _bridge(tmp_path / "base", before)

    found = reach.check(out, whole, partial)
    assert {m["TLID"] for m in found["moved"]} == {"N2", "N3", "W2"} and not found["not_screened"]
    assert reach.main(["check", "--scope", str(out), "--base", str(whole), "--partial", str(partial)]) == 2
    said = json.loads((out / "scope.json").read_text(encoding="utf-8"))
    assert said["control_moves"] == 3
    assert reach.full_due([said]) == ["a control sample moved: a scope missed lots"]


def test_a_control_sample_that_did_not_move_passes_and_one_not_screened_fails(world, tmp_path: Path) -> None:
    repo, base, store, lots, before = world
    new = _commit(repo, BASE.replace('return "yellow"', 'return "orange"'))
    got = reach.scope(repo, base, new, lots, store=store, prober=_probe, log=lambda *_: None)
    control = reach.control_sample(lots, set(got.lots), size=10, seed=0)
    out = tmp_path / "scope"
    reach.write_scope(out, lots, got, control, base=base, new=new, declared=False)
    scan = set((out / "scan.txt").read_text(encoding="utf-8").split())
    whole = _bridge(tmp_path / "base", before)
    partial = _bridge(tmp_path / "partial", _rescreen(repo, "clean", scan))
    args = ["check", "--scope", str(out), "--base", str(whole)]
    assert reach.main([*args, "--partial", str(partial)]) == 0
    assert json.loads((out / "scope.json").read_text(encoding="utf-8"))["control_moves"] == 0
    # A scan that left the control lots out proves nothing.
    short = _bridge(tmp_path / "short", _rescreen(repo, "short", set(got.lots)))
    assert reach.main([*args, "--partial", str(short)]) == 2


def test_only_a_changed_answer_fails_a_hand_declared_scope(world, tmp_path: Path) -> None:
    repo, base, store, lots, before = world
    out = tmp_path / "scope"
    reach.write_scope(out, lots, Reach(), ["N1", "N2"], base=base, new=base, declared=True)
    whole = _bridge(tmp_path / "base", before)
    working = {t: (a[0], a[1] + 1) for t, a in before.items()}  # the working moved, the answer did not
    args = ["check", "--scope", str(out), "--base", str(whole)]
    assert reach.main([*args, "--partial", str(_bridge(tmp_path / "p1", working))]) == 0
    answer = {**before, "N1": ("green", before["N1"][1])}
    assert reach.main([*args, "--partial", str(_bridge(tmp_path / "p2", answer))]) == 2


def test_the_store_follows_the_code_and_marks_a_lot_it_can_no_longer_describe(world) -> None:
    repo, base, store, lots, _ = world
    new = _commit(repo, "# moved down\n\n" + BASE.replace('return "yellow"', 'return "orange"'))
    old_index, new_index = SourceIndex(reach.sources_at(repo, base)), SourceIndex(reach.sources_at(repo, new))
    stale = store.carry(old_index, new_index)
    marked = dict(zip(store.lots["TLID"], store.lots["stale"]))
    # W2 ran the statement that was replaced: its record no longer describes it.
    assert stale == 1 and [t for t, s in marked.items() if s] == ["W2"]
    # Everything else still names the same statements, though every line moved.
    unit = new_index.by_key["screen.py:narrow"]
    ran = trace.unpack(store.lots.set_index("TLID").loc["N1", "s"])
    assert unit.gid0 in ran


def test_a_control_lot_the_base_bridge_never_screened_is_set_aside(world, tmp_path: Path) -> None:
    """rel20b: 1,497 of 6,022 control lots were ones the assign answers without the bridge
    (outside the UGB, institutional, ...). They are in no base bridge, so the check sets them
    aside instead of failing as "not screened"."""
    repo, base, store, lots, before = world
    lots = pd.concat([lots, pd.DataFrame([{"TLID": "GHOST", "place": "or/x/city", "zone": "R5", "colour": "red",
                                           "screened": True}])], ignore_index=True)
    out = tmp_path / "scope"
    reach.write_scope(out, lots, Reach(), ["N1", "N2", "GHOST"], base=base, new=base, declared=False)
    whole = _bridge(tmp_path / "base", before)
    partial = _bridge(tmp_path / "partial", before)
    found = reach.check(out, whole, partial)
    assert found["not_in_base"] == ["GHOST"] and found["control"] == 2 and not found["not_screened"]
    assert reach.main(["check", "--scope", str(out), "--base", str(whole), "--partial", str(partial)]) == 0


def _assign(path: Path, lots: pd.DataFrame, bridge: Path | None) -> Path:
    path.mkdir(parents=True)
    frame = lots.rename(columns={"place": "layer_id"}).assign(jurisdiction=lambda f: f["layer_id"])
    # The assign answers every lot; it measured ("fits") only the ones the bridge screened.
    frame["fits"] = [True] * len(frame)
    frame.drop(columns=["screened"]).to_parquet(path / "lots.parquet", index=False)
    (path / "meta.json").write_text(json.dumps({"bridge_dir": str(bridge) if bridge else None}), encoding="utf-8")
    return path


def test_the_control_is_drawn_only_from_lots_the_base_bridge_screened(world, tmp_path: Path) -> None:
    repo, base, store, lots, before = world
    many = pd.DataFrame([{"TLID": f"L{i:03d}", "place": "or/x/city", "zone": "R5", "colour": "yellow",
                          "screened": True} for i in range(60)])
    screened = {f"L{i:03d}" for i in range(0, 60, 3)}
    bridge = _bridge(tmp_path / "bridge", {t: ("yellow", 0) for t in screened})
    (repo / "Lot Analysis" / "quadfit").mkdir(parents=True)
    (repo / "Lot Analysis" / "quadfit" / "rules.py").write_text("X = 1\n", encoding="utf-8", newline="\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "rules")
    head = _git(repo, "rev-parse", "HEAD")
    (repo / "Lot Analysis" / "quadfit" / "tests").mkdir()
    (repo / "Lot Analysis" / "quadfit" / "tests" / "test_rules.py").write_text("def test(): pass\n", encoding="utf-8",
                                                                             newline="\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "a quadfit test")
    new = _git(repo, "rev-parse", "HEAD")
    args = ["scope", "--base", head, "--new", new, "--repo", str(repo), "--sample", "12"]
    # By the assign's meta.json bridge_dir.
    assert reach.main([*args, "--assign", str(_assign(tmp_path / "a1", many, bridge)), "--out", str(tmp_path / "s1")]) == 0
    control = (tmp_path / "s1" / "control.txt").read_text(encoding="utf-8").split()
    assert control and set(control) <= screened
    # By --bridge-base, when the assign does not say.
    assert reach.main([*args, "--assign", str(_assign(tmp_path / "a2", many, None)), "--out", str(tmp_path / "s2"),
                       "--bridge-base", str(bridge)]) == 0
    assert set((tmp_path / "s2" / "control.txt").read_text(encoding="utf-8").split()) <= screened


def test_a_change_to_a_quadfit_test_alone_is_not_a_full_scan(world) -> None:
    """rel21b went full for ``Lot Analysis/quadfit/tests/test_zone_mirror.py`` alone."""
    repo, base, store, lots, _ = world
    (repo / "Lot Analysis" / "quadfit" / "tests").mkdir(parents=True)
    (repo / "Lot Analysis" / "quadfit" / "tests" / "test_zone_mirror.py").write_text("def test(): pass\n",
                                                                                   encoding="utf-8", newline="\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "a quadfit test")
    tested = _git(repo, "rev-parse", "HEAD")
    got = reach.scope(repo, base, tested, lots, store=store, prober=_probe, log=lambda *_: None)
    assert not got.everything and got.notes["changed"]["quadfit_files"] == []
    (repo / "Lot Analysis" / "quadfit" / "rules.py").write_text("X = 1\n", encoding="utf-8", newline="\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "quadfit code")
    coded = _git(repo, "rev-parse", "HEAD")
    got = reach.scope(repo, tested, coded, lots, store=store, prober=_probe, log=lambda *_: None)
    assert any("quadfit's own files changed" in why for why in got.everything)


# --- a hand-made list names the lots in their own spelling (FOLLOWUPS 296) ------------------

MULTNOMAH = "1N2E20AC  -13300"


def _spelt() -> pd.DataFrame:
    return pd.DataFrame([
        {"TLID": MULTNOMAH, "place": "or/multnomah/portland", "zone": "RM2", "colour": "yellow", "screened": True},
        {"TLID": "1S112BC01600", "place": "or/washington/beaverton", "zone": "RMC", "colour": "red", "screened": True},
        {"TLID": "1S1E12BA  -16400", "place": "or/multnomah/portland", "zone": "R5", "colour": "green", "screened": True},
    ])


def test_a_hand_listed_tlid_is_matched_to_its_lot_in_any_spelling() -> None:
    lots = _spelt()
    got = reach.match_tlids(["1N2E20AC13300", "1n2e20ac-13300", "1S112BC01600 ", ""], lots, "test")
    assert got == [MULTNOMAH, MULTNOMAH, "1S112BC01600"]


def test_a_hand_listed_tlid_that_names_no_lot_fails_the_scope() -> None:
    with pytest.raises(SystemExit, match="1 of its TLIDs name no lot"):
        reach.match_tlids(["1N2E20AC13300", "1N2E99ZZ99999"], _spelt(), "--declared-lots rel21")


def test_rel21b_a_declared_list_without_multnomahs_spaces_still_holds_those_lots(world) -> None:
    """rel21b: the merged declaration wrote ``1N2E20AC13300``; the scope kept none of Multnomah's
    23,937 declared lots, said nothing, and 15 of them moved in the control sample."""
    repo, base, _, _, _ = world
    new = _commit(repo, BASE.replace('return "yellow"', 'return "orange"'))
    lots = _spelt()
    got = reach.scope(repo, base, new, lots, prober=_probe, log=lambda *_: None,
                      declared_lots={"rel21": ["1N2E20AC13300", "1S112BC01600"]})
    assert not got.everything  # the declaration stands in for the untraced code
    assert got.lots[MULTNOMAH] == ["declared:rel21", reach.YELLOW_GUARD] and got.lots["1S112BC01600"] == ["declared:rel21"]
    assert got.notes["declared"] == {"rel21": 2} and got.notes["declared_listed"] == {"rel21": 2}
    with pytest.raises(SystemExit, match="name no lot"):
        reach.scope(repo, base, new, lots, prober=_probe, log=lambda *_: None,
                    declared_lots={"rel21": ["1N2E20AC13300", "NOT-A-LOT"]})


def test_a_declared_rules_tlids_and_the_input_lots_match_in_any_spelling(world) -> None:
    lots = _spelt()
    r = Reach()
    reach.declared_reach([{"name": "named", "where": {"tlids": ["1N2E20AC-13300"]}}], lots, r)
    assert dict(r.lots) == {MULTNOMAH: ["declared:named"]}
    with pytest.raises(SystemExit, match="declared rule 'typo'"):
        reach.declared_reach([{"name": "typo", "where": {"tlids": ["1N2E20AC-1330"]}}], lots, Reach())
    repo, base, _, _, _ = world
    got = reach.scope(repo, base, base, lots, prober=_probe, log=lambda *_: None, inputs=["dem"],
                      input_lots=["1N2E20AC13300"])
    assert got.lots[MULTNOMAH] == ["input"]


def test_a_reached_lot_the_table_does_not_hold_is_reported_not_dropped_unseen(tmp_path: Path) -> None:
    lots = _spelt()
    r = Reach()
    r.add([MULTNOMAH, "1N2E20AC13300"], "row")
    reach.write_scope(tmp_path, lots, r, [], base="a", new="b", declared=False)
    notes = json.loads((tmp_path / "reach.json").read_text(encoding="utf-8"))["notes"]
    assert notes["not_in_lots"] == {"lots": 1, "e.g.": ["1N2E20AC13300"]}
    assert (tmp_path / "scope.txt").read_text(encoding="utf-8").split("\n")[0] == MULTNOMAH
