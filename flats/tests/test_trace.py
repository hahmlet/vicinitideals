"""What each lot's screen ran (flats/ingest/trace.py, FOLLOWUPS 244 part b).

The record must name a statement the same way wherever the table is built,
must see a kept answer's first run on behalf of every lot that reads it
later, and must change no answer.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import textwrap
from pathlib import Path

import pytest

from flats.ingest import trace
from flats.ingest.trace import Recorder, SourceIndex, keeper_kind, only_adds_arguments, pack, unpack

pytestmark = pytest.mark.unit

SOURCE = '''
import functools

LIMIT = 10
_HELD = {}


@functools.lru_cache(maxsize=None)
def table(kind):
    return weights()[kind]


def weights():
    return {"wide": 3, "narrow": 1}


def held(key):
    if key not in _HELD:
        _HELD[key] = len(key)
    return _HELD[key]


def screen(lot):
    """Docstring."""
    if lot["kind"] == "wide":
        answer = "green" if lot["w"] > LIMIT else "yellow"
    else:
        answer = "red"
    return answer, table(lot["kind"])


class Box:
    def __init__(self):
        self.seen = {}

    def note(self, key):
        self.seen[key] = True

    def plain(self, key):
        return key
'''


def index_of(source: str, rel: str = "screen.py") -> SourceIndex:
    return SourceIndex({rel: textwrap.dedent(source)})


def test_a_unit_is_a_function_or_method_and_the_rest_is_the_module() -> None:
    index = index_of(SOURCE)
    assert sorted(index.by_key) == [
        "screen.py:<module>", "screen.py:Box.__init__", "screen.py:Box.note", "screen.py:Box.plain",
        "screen.py:held", "screen.py:screen", "screen.py:table", "screen.py:weights",
    ]
    # screen: the if, its two branches, the return; the docstring is no statement.
    assert len(index.by_key["screen.py:screen"].stmts) == 4


def test_comments_blank_lines_and_code_above_do_not_rename_a_statement() -> None:
    plain = index_of(SOURCE)
    moved = index_of("# a note\n\nSPARE = 1\n" + SOURCE.replace('answer = "red"', '# why\n        answer = "red"'))
    a, b = plain.by_key["screen.py:screen"], moved.by_key["screen.py:screen"]
    assert a.digest == b.digest
    assert [s.own for s in a.stmts] == [s.own for s in b.stmts]
    assert [s.first for s in a.stmts] != [s.first for s in b.stmts]


def test_the_table_is_the_same_wherever_it_is_built() -> None:
    assert index_of(SOURCE).digest() == index_of(SOURCE).digest()
    assert index_of(SOURCE).digest() != index_of(SOURCE + "\ndef more():\n    return 1\n").digest()


def test_functions_that_keep_something_are_found_and_the_rest_are_not() -> None:
    index = index_of(SOURCE)
    kinds = {key.split(":")[1]: unit.keeper for key, unit in index.by_key.items()}
    assert kinds["table"] == "cache"
    assert kinds["held"] == "module"
    assert kinds["Box.note"] == "self"
    # A constructor fills its own object; a function that only reads keeps nothing.
    assert kinds["Box.__init__"] is None and kinds["Box.plain"] is None
    assert kinds["screen"] is None and kinds["weights"] is None


def test_a_global_and_a_local_container_are_told_apart() -> None:
    import ast

    def kind(text: str) -> str | None:
        return keeper_kind(ast.parse(textwrap.dedent(text)).body[0], method=False)

    assert kind("def f():\n    global X\n    X = 1\n") == "global"
    assert kind("def f(k):\n    seen = {}\n    seen[k] = 1\n    out = []\n    out.append(k)\n    return seen\n") is None
    assert kind("def f(k):\n    CACHE.setdefault(k, 1)\n") == "module"


def test_an_added_argument_with_a_default_is_not_a_changed_def_line() -> None:
    def sig(text: str):
        return index_of(text).by_key["screen.py:f"].sig

    base = sig("def f(a, b=1, *, c=2):\n    return a\n")
    assert only_adds_arguments(base, sig("def f(a, b=1, d=None, *, c=2, e=3):\n    return a\n"))
    assert not only_adds_arguments(base, sig("def f(a, b=2, *, c=2):\n    return a\n"))  # a default changed
    assert not only_adds_arguments(base, sig("def f(a, d, b=1, *, c=2):\n    return a\n"))  # the order changed
    assert not only_adds_arguments(base, sig("def f(a, b=1, d=4, *, c=2, e):\n    return a\n"))  # a required one


def test_statement_ids_pack_and_unpack() -> None:
    ids = {1, 7, 8, 4095, 50_000}
    assert unpack(pack(ids, 50_506)) == ids


@pytest.fixture
def recorded(tmp_path: Path):
    """The source above as a package on disk, loaded, with a recorder listening."""
    root = (tmp_path / "pkg").resolve()
    root.mkdir()
    (root / "screen.py").write_text(textwrap.dedent(SOURCE), encoding="utf-8")
    (root / "words.yaml").write_text("a: 1\n", encoding="utf-8")
    spec = importlib.util.spec_from_file_location("flats_trace_test_screen", root / "screen.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    rec = Recorder(root)
    rec.start()
    try:
        yield rec, module, root
    finally:
        rec.stop()
        sys.modules.pop(spec.name, None)


def _run(rec: Recorder, fn, *args):
    rec.begin()
    got = fn(*args)
    out = rec.end()
    return got, json.loads(out[trace.COLUMN]), json.loads(out[trace.SHARED_COLUMN] or "{}")


def _ran(rec: Recorder, record: dict, unit: str) -> set[int]:
    u = rec.index.by_key[f"screen.py:{unit}"]
    return {g - u.gid0 for g in unpack(record["s"]) if u.gid0 <= g < u.gid0 + len(u.stmts)}


def test_a_lot_records_the_branch_it_took_and_not_the_other(recorded) -> None:
    rec, mod, _ = recorded
    rec.init_begins()
    _, wide, _ = _run(rec, mod.screen, {"kind": "wide", "w": 20})
    _, narrow, _ = _run(rec, mod.screen, {"kind": "narrow", "w": 20})
    # Statements of screen: 0 the if, 1 the wide branch, 2 the narrow branch, 3 the return.
    assert _ran(rec, wide, "screen") == {0, 1, 3}
    assert _ran(rec, narrow, "screen") == {0, 2, 3}
    assert wide["t"] == rec.index.digest() and "broken" not in wide


def test_every_lot_is_recorded_afresh(recorded) -> None:
    rec, mod, _ = recorded
    _, first, _ = _run(rec, mod.screen, {"kind": "wide", "w": 20})
    _, again, _ = _run(rec, mod.screen, {"kind": "wide", "w": 20})
    assert _ran(rec, first, "screen") == _ran(rec, again, "screen") == {0, 1, 3}


def test_what_runs_beneath_a_kept_answer_is_noted_once_for_every_later_reader(recorded) -> None:
    rec, mod, _ = recorded
    _, first, news = _run(rec, mod.screen, {"kind": "wide", "w": 20})
    _, second, later = _run(rec, mod.screen, {"kind": "wide", "w": 5})
    # The first lot filled the cache: it entered table, and weights ran beneath it.
    assert first["k"] == ["screen.py:table"]
    assert news["beneath"]["screen.py:table"] == ["screen.py:table", "screen.py:weights"]
    assert _ran(rec, first, "weights")
    # The second lot read the kept answer: it ran neither, and only the statement naming table shows it.
    assert second["k"] == [] and not _ran(rec, second, "weights") and "beneath" not in later
    assert 3 in _ran(rec, second, "screen")


def test_a_hand_kept_dictionary_is_entered_by_every_lot_that_reads_it(recorded) -> None:
    rec, mod, _ = recorded
    _, first, _ = _run(rec, mod.held, "abc")
    _, second, _ = _run(rec, mod.held, "abc")
    assert first["k"] == second["k"] == ["screen.py:held"]
    assert _ran(rec, first, "held") == {0, 1, 2} and _ran(rec, second, "held") == {0, 2}


def test_a_file_read_is_put_down_to_whoever_read_it(recorded) -> None:
    rec, mod, root = recorded

    def read() -> str:
        return (root / "words.yaml").read_text(encoding="utf-8")

    rec.init_begins()
    read()
    _, lot, news = _run(rec, read)
    assert news["files"] == {"init": ["words.yaml"]}
    assert lot["f"] == ["words.yaml"]
    (root / "out.txt").write_text("x", encoding="utf-8")  # a write is not a read
    _, lot, _ = _run(rec, lambda: None)
    assert lot["f"] == []


def test_recording_changes_no_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """The screen's own records, with the recorder off and on: the same, value for value."""
    from flats.ingest import batch, quadfit
    from flats.tests.test_quadfit_bridge import row

    rows = [row(), row(TLID="1S2E20AA  -15200", zone="R2.5"), row(TLID="1S2E20AA  -15300", frontage_ft=40.0)]
    monkeypatch.setattr(quadfit, "_WORKER", {})
    monkeypatch.delenv(trace.ENV, raising=False)
    monkeypatch.setattr(trace, "_RECORDER", None)
    quadfit._init_worker(5.0, law_on="2026-12-12")
    plain = [batch.screen_one(i, r) for i, r in enumerate(rows)]
    assert all(trace.COLUMN not in timing for _, timing in plain)

    monkeypatch.setenv(trace.ENV, "1")
    try:
        quadfit._init_worker(5.0, law_on="2026-12-12")
        traced = [batch.screen_one(i, r) for i, r in enumerate(rows)]
    finally:
        if trace._RECORDER is not None:
            trace._RECORDER.stop()
    assert json.dumps([r for r, _ in traced], sort_keys=True, default=str) == json.dumps(
        [r for r, _ in plain], sort_keys=True, default=str
    )
    for _, timing in traced:
        record = json.loads(timing[trace.COLUMN])
        assert len(unpack(record["s"])) > 500 and "broken" not in record
    # The first lot carries what ran while the worker set itself up.
    assert json.loads(traced[0][1][trace.SHARED_COLUMN])["init"]
