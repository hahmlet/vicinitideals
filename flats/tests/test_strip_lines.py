"""A lot line with another owner's strip between it and the street is not a
street line (FOLLOWUPS 331): the corrected s4 readings laid over the scan's
rows (:mod:`flats.ingest.strip_lines`)."""

from __future__ import annotations

import csv
import json

import pandas as pd
import pytest

from flats.ingest import strip_lines as sl
from flats.ingest.quadfit import lot_from_row
from flats.tests.test_quadfit_bridge import row

pytestmark = pytest.mark.unit

OLD = json.dumps([[0, 0, 100, 0, "F"], [100, 0, 100, 100, "S"], [100, 100, 0, 100, "R"], [0, 100, 0, 0, "F"]])
NEW = json.dumps([[0, 0, 100, 0, "F"], [100, 0, 100, 100, "S"], [100, 100, 0, 100, "R"], [0, 100, 0, 0, "S"]])


def _frame():
    return pd.DataFrame({
        "TLID": ["1N1E15AC  -07700", "1N1E15AC  -07900", "1N1E15AC  -08000"],
        "tier": ["B", "B", "B"],
        "frontage_ft": [200.0, 200.0, 200.0],
        "edges_json": [OLD, OLD, OLD],
        "zone": ["R5", "R5", "R5"],
    })


def _reading(tlid, columns, was=OLD):
    return {tlid: {"tlid": tlid, "was": sl.lines_key(was), "strips": ["S"], "columns": columns}}


def test_only_the_named_lot_is_read_again():
    got = sl.apply(_frame(), _reading("1N1E15AC  -07700", {"tier": "A", "frontage_ft": 100.0, "edges_json": NEW}))
    assert got["tier"].tolist() == ["A", "B", "B"]
    assert got["frontage_ft"].tolist() == [100.0, 200.0, 200.0]
    assert got["edges_json"].tolist() == [NEW, OLD, OLD]
    assert got["zone"].tolist() == ["R5"] * 3 and sl.UNSURE not in got.columns


def test_a_reading_of_other_lot_lines_is_not_used():
    """A rebuilt s4 wrote the lot's lines itself: the file speaks."""
    frame = _frame()
    assert sl.apply(frame, _reading("1N1E15AC  -07700", {"tier": "A"}, was=NEW)) is frame


def test_a_lot_with_no_street_left_is_marked_not_rewritten():
    got = sl.apply(_frame(), _reading("1N1E15AC  -07900", None))
    assert got[sl.UNSURE].tolist() == [False, True, False]
    assert got["edges_json"].tolist() == [OLD] * 3
    lot = row()
    assert not lot_from_row(lot).facts.street_unconfirmed
    assert lot_from_row({**lot, sl.UNSURE: True}).facts.street_unconfirmed


def test_build_writes_what_changed_and_only_that():
    old = _frame()
    new = old.assign(tier=["A", "B", "D"], edges_json=[NEW, OLD, "[]"], frontage_ft=[100.0, 200.0, 0.0])
    got = sl.build(old, new, {"1N1E15AC  -07700": ["1N1E15AC  -07800"]})
    assert [r["tlid"] for r in got] == ["1N1E15AC  -07700", "1N1E15AC  -08000"]
    assert got[0]["columns"] == {"tier": "A", "frontage_ft": 100.0, "edges_json": NEW}
    assert got[0]["strips"] == ["1N1E15AC  -07800"] and got[0]["was"] == sl.lines_key(OLD)
    assert got[1]["columns"] is None
    assert sl.apply(old, {r["tlid"]: r for r in got})["tier"].tolist() == ["A", "B", "B"]


def test_a_strip_the_lots_owner_holds_is_in_nobodys_way():
    old = _frame()
    new = old.assign(edges_json=[NEW, NEW, OLD], tier=["A", "A", "A"])
    got = sl.build(old, new, {"1N1E15AC  -07700": ["S1"], "1N1E15AC  -07900": ["S1", "S2"]},
                   {"1N1E15AC  -07700": ["S1"], "1N1E15AC  -07900": ["S1"]})
    assert [r["tlid"] for r in got] == ["1N1E15AC  -07900"]


def test_a_lot_the_strip_would_turn_green_or_red_is_held_instead():
    """A side line sets a smaller yard than a street line, and a strip's
    owner can let the lot across: GREEN or RED only where both readings say so."""
    before = pd.DataFrame({"TLID": ["A", "A", "B", "C", "D", "E"], "colour": ["red", "yellow", "yellow", "green", "red", "green"]})
    after = pd.DataFrame({"TLID": ["A", "A", "B", "C", "D", "E"], "colour": ["red", "green", "red", "yellow", "yellow", "green"]})
    assert sl.split(before, after) == {"A", "B"}
    old = _frame()
    new = old.assign(edges_json=[NEW, NEW, OLD])
    got = sl.build(old, new, {}, unsure={"1N1E15AC  -07700"})
    assert [r["columns"] is None for r in got] == [True, False]


def test_the_readings_on_file_only_take_street_away():
    """Each names the strip in the way, writes the s4 columns alone, and
    keeps no more street line than the lines it was made from had."""
    got = sl.load()
    assert len(got) > 250 and "1N1E15AC  -07700" in got
    for tlid, r in got.items():
        assert len(r["was"]) == 12 and r["strips"] == sorted(set(r["strips"])), tlid
        if r["columns"] is not None:
            assert set(r["columns"]) <= set(sl.COLUMNS) and "edges_json" in r["columns"], tlid
            assert any(e[4] == "F" for e in json.loads(r["columns"]["edges_json"])), tlid
    assert sum(not r["strips"] for r in got.values()) <= 1  # 1N3E26DC -00100: 3 ft of line


def test_the_strips_read_as_street_say_why():
    with (sl.PATH.parent / "street_strips.csv").open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            assert r["reading"] == "street" and r["why"], r
