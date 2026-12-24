"""A street beside a lot that its map lines missed (FOLLOWUPS 520): the lot is
screened with it and without it, and a lot with no reading of its own is never
GREEN (:mod:`flats.ingest.missed_streets`)."""

from __future__ import annotations

import json

import pandas as pd
import pytest

from flats.ingest import missed_streets as ms
from flats.ingest import quadfit as qf
from flats.ingest import strip_lines as sl
from flats.score.flags import Colour
from flats.score.screen import STREET_UNCONFIRMED
from flats.tests.test_each_reading_302 import green  # noqa: F401 -- the fixture
from flats.tests.test_strip_lines import NEW, OLD, _as, _frame, _reading

pytestmark = pytest.mark.unit

A, B, C = _frame()["TLID"]


def _street(tlid, columns, kind=ms.STREET, was=NEW):
    was = None if columns is None else sl.lines_key(was)
    return {tlid: {"tlid": tlid, "kind": kind, "was": was, "columns": columns}}


def test_a_lot_read_with_its_street_carries_both_rows():
    frame = _frame().assign(edges_json=[NEW] * 3)
    got, opened = sl.both(frame, _street(A, {"edges_json": OLD, "frontage_ft": 300.0}))
    rows = sl.fold(got.astype(object).where(got.notna(), None).to_dict("records"), opened)
    assert len(rows) == 3 and rows[0]["edges_json"] == OLD and rows[0][sl.OPEN]["edges_json"] == NEW
    assert [r[ms.KIND] for r in rows] == [ms.STREET, None, None]
    assert not any(r.get(ms.MARK) for r in rows)


def test_a_lot_with_no_reading_and_one_of_other_lines_are_marked():
    """Unlike a strip's: a street known to be missed is not forgotten because
    the map was drawn again."""
    readings = {
        **_street(A, None, ms.UNBUILT), **_street(B, {"edges_json": OLD}, was=OLD), **_reading(C, {"tier": "A"}, was=OLD),
    }
    got, opened = sl.both(_frame().assign(edges_json=[NEW] * 3), readings)
    assert opened == 0 and got["edges_json"].tolist() == [NEW] * 3
    assert got[ms.MARK].tolist() == [ms.UNBUILT, ms.STREET, None]
    assert sl.UNSURE not in got.columns


def test_a_lot_of_both_files_keeps_its_strips_readings_and_the_mark(monkeypatch):
    monkeypatch.setattr(sl, "load", lambda: _reading(A, {"tier": "A"}))
    monkeypatch.setattr(ms, "load", lambda: _street(A, None))
    got, opened = sl.both(_frame())
    assert opened == 1 and got["tier"].tolist()[0] == "A"
    assert got[ms.MARK].tolist()[0] == ms.STREET


@pytest.mark.parametrize("kind", sorted(ms.DOUBTS))
def test_a_marked_lot_is_never_green_and_moves_no_other_colour(green, kind):  # noqa: F811
    held = qf._missed_held(green, kind)
    assert held.signed.colour is Colour.yellow and held.screening.colour is not Colour.green
    (flag,) = [f for f in held.signed.flags if f.code == "ACCESS-STREET-UNCONFIRMED"]
    assert ms.DOUBTS[kind] in flag.source and flag.by == STREET_UNCONFIRMED
    assert qf._missed_held(green, None) is green
    for colour in (Colour.yellow, Colour.red):
        s = _as(green, colour)
        assert qf._missed_held(s, kind) is s


def test_red_on_one_reading_says_what_parts_the_two(green):  # noqa: F811
    lot = green.lot
    pair = sl.two_readings(lot, lot, ms.UNBUILT)
    assert pair.strip_reading == ms.UNBUILT and pair.second is not None
    assert sl.doubt_of(pair) == ms.DOUBTS[ms.UNBUILT]
    assert sl.doubt_of(sl.two_readings(lot, lot)) == sl.DOUBT


def test_the_switch_leaves_unbuilt_ground_out(tmp_path):
    path = tmp_path / "missed.jsonl"
    path.write_text('{"tlid":"X","kind":"unbuilt"}\n{"tlid":"Y","kind":"street"}\n', encoding="utf-8")
    assert sorted(ms.load(path, ms.BOTH)) == ["X", "Y"]
    assert sorted(ms.load(path, ms.IGNORE)) == ["Y"]
    odd = tmp_path / "missed.yaml"
    odd.write_text("unbuilt: green\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unbuilt is yellow or ignore"):
        ms.unbuilt_as(odd)
    assert ms.unbuilt_as() == ms.BOTH  # Steph's call to make


def test_build_reads_the_lots_given_a_reading_and_marks_the_rest():
    old = _frame().assign(edges_json=[NEW] * 3)
    new = old.assign(edges_json=[OLD, NEW, NEW], frontage_ft=[300.0, 200.0, 200.0])[:2]
    got = ms.build(old, {A: ms.STREET, B: ms.UNBUILT, "Z": ms.UNBUILT}, new)
    assert got == [
        {"tlid": A, "kind": "street", "was": sl.lines_key(NEW), "columns": {"frontage_ft": 300.0, "edges_json": OLD}},
        {"tlid": B, "kind": "unbuilt"},
        {"tlid": "Z", "kind": "unbuilt"},
    ]


def test_the_file_adds_street_and_takes_none():
    readings = ms.load()
    assert readings
    for got in readings.values():
        if got["columns"] is None:
            continue
        lines = json.loads(got["columns"]["edges_json"])
        assert any(e[4] == "F" for e in lines), got["tlid"]
    assert pd.Series([r["kind"] for r in readings.values()]).isin(ms.DOUBTS).all()
