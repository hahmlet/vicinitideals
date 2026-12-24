"""A lot line with another owner's strip between it and the street is not a
street line (FOLLOWUPS 331): the corrected s4 readings laid over the scan's
rows (:mod:`flats.ingest.strip_lines`), and every screen reading the lot both
ways, the strip closed and the strip as street."""

from __future__ import annotations

import csv
import dataclasses
import json

import pandas as pd
import pytest

from flats.ingest import held_plan
from flats.ingest import foundation_cap as fc
from flats.ingest import quadfit as qf
from flats.ingest import strip_lines as sl
from flats.ingest.quadfit import lot_from_row
from flats.score.flags import Colour
from flats.score.screen import STREET_UNCONFIRMED
from flats.tests.test_each_reading_302 import _red, green  # noqa: F401 -- the fixture
from flats.tests.test_passing_plan import _held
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


# --- both readings, in every screen ------------------------------------------------


def _rows(readings):
    frame, opened = sl.both(_frame(), readings)
    return frame, opened, sl.fold(frame.to_dict("records"), opened)


def test_a_lot_behind_a_strip_carries_its_row_on_s4s_own_lines_too():
    """Each reading is a whole row while the columns are measured off its
    lines, and one lot is one row at the end."""
    frame, opened, rows = _rows(_reading("1N1E15AC  -07700", {"tier": "A", "edges_json": NEW}))
    assert opened == 1 and frame["edges_json"].tolist() == [NEW, OLD, OLD, OLD]
    assert [r["TLID"] for r in rows] == ["1N1E15AC  -07700", "1N1E15AC  -07900", "1N1E15AC  -08000"]
    assert rows[0]["edges_json"] == NEW and rows[0]["tier"] == "A"
    assert rows[0][sl.OPEN]["edges_json"] == OLD and rows[0][sl.OPEN]["tier"] == "B"
    assert sl.OPEN not in rows[1] and sl.OPEN not in rows[2]
    n = sl.unfold(rows)
    assert n == 1 and len(rows) == 4 and sl.OPEN not in rows[0]
    rows[3]["street"] = "on the open lines"
    sl.fold(rows, n)
    assert len(rows) == 3 and rows[0][sl.OPEN]["street"] == "on the open lines"


@pytest.mark.parametrize("readings", [
    {}, _reading("1N1E15AC  -07700", None), _reading("1N1E15AC  -07700", {"tier": "A"}, was=NEW),
    _reading("1N1E99ZZ  -00100", {"tier": "A", "edges_json": NEW}),
])
def test_a_lot_with_one_reading_has_one_row(readings):
    frame, opened, rows = _rows(readings)
    assert opened == 0 and len(frame) == len(rows) == 3 and not any(sl.OPEN in r for r in rows)


def test_the_screens_lot_holds_both_readings():
    lot = row()
    edges = json.loads(lot["edges_json"])
    at = next(i for i, e in enumerate(edges) if e[4] == "S")
    streets = json.dumps([[*e[:4], "F"] if i == at else e for i, e in enumerate(edges)])
    got = lot_from_row({**lot, sl.OPEN: {**lot, "edges_json": streets, "frontage_ft": 222.0}})
    assert got.strip_reading == "closed" and got.second.strip_reading == "open"
    assert got.second.facts.frontage_ft == 222.0 != got.facts.frontage_ft
    assert not got.second_better and got.second.second is None
    assert not got.facts.street_unconfirmed and not got.second.facts.street_unconfirmed


@pytest.mark.parametrize("which", ["closed", "opened"])
def test_a_lot_with_another_second_reading_is_held_unconfirmed(which):
    """Four ways is not screened: a private drive's line or a freeway's beside
    the strip leaves the street unconfirmed, and the lot is never GREEN."""
    one = lot_from_row(row())
    two = dataclasses.replace(one, second=one)
    got = sl.two_readings(*((two, one) if which == "closed" else (one, two)))
    assert got.facts.street_unconfirmed and not got.strip_reading
    assert (got.second is None) == (which == "opened")
    assert got.second is None or got.second.facts.street_unconfirmed


def _pair(green):  # noqa: F811
    opened = dataclasses.replace(green.lot, edges=dataclasses.replace(green.lot.edges))
    lot = sl.two_readings(green.lot, opened)
    here = dataclasses.replace(lot, second=None)
    flats = dataclasses.replace(green.envelope, source="flats")
    return tuple(
        dataclasses.replace(green, lot=x, screened_on=x, envelope=flats) for x in (here, lot.second)
    )


def _as(s, colour):
    if colour == "green":
        return s
    return _held(s, fc.NEAR_FLAG) if colour == "yellow" else _red(s)


@pytest.mark.parametrize("closed,opened,want", [
    ("green", "green", "green"), ("green", "yellow", "yellow"), ("yellow", "green", "yellow"),
    ("green", "red", "yellow"), ("red", "green", "yellow"), ("yellow", "red", "yellow"),
    ("red", "yellow", "yellow"), ("red", "red", "red"),
])
def test_green_needs_both_and_red_needs_both(green, closed, opened, want):  # noqa: F811
    a, b = _pair(green)
    out = qf._strip_worse(_as(a, closed), _as(b, opened))
    assert out.signed.colour is Colour(want)
    if {closed, opened} in ({"green", "red"}, {"yellow", "red"}):
        (flag,) = [f for f in out.signed.flags if f.code == held_plan.UNSETTLED]
        assert sl.DOUBT in flag.source and fc.CHECK in flag.source
        assert out.lot.strip_reading == ("open" if closed == "red" else "closed")


def test_a_green_shows_the_plan_the_strip_does_not_stop(green):  # noqa: F811
    a, b = _pair(green)
    assert qf._strip_worse(a, b).lot.strip_reading == "closed"


def test_a_fit_on_s5os_envelope_is_never_green(green):  # noqa: F811
    """s5o cut it with the strip as street: the closed reading was not fitted."""
    a, b = _pair(green)
    a = dataclasses.replace(a, envelope=dataclasses.replace(a.envelope, source="quadfit"))
    out = qf._strip_worse(a, b)
    assert out.signed.colour is Colour.yellow and STREET_UNCONFIRMED in out.signed.reasons


@pytest.mark.parametrize("alt,want", [("green", Colour.green), ("yellow", Colour.yellow), ("red", Colour.yellow)])
def test_each_reading_is_a_whole_screen_of_its_own(green, alt, want):  # noqa: F811
    """1N2E36CB  -00100 was GREEN closed and YELLOW open, and nothing screened
    it open after the rules moved."""
    a, b = _pair(green)
    lot = dataclasses.replace(a.lot, second=b.lot)
    asked = []

    def screen(here, designs):
        asked.append((here.strip_reading, here.second))
        return [_as(b, alt) if here.strip_reading == "open" else a for _ in designs]

    (out,) = sl.screened(lot, ["a design"], screen, qf._strip_worse)
    assert asked == [("closed", None), ("open", None)] and out.signed.colour is want


def test_a_lot_with_no_strip_is_screened_once_as_it_is(green):  # noqa: F811
    """A private drive's second reading is the screen's own to settle."""
    lot = dataclasses.replace(green.lot, second=green.lot)
    asked = []
    sl.screened(lot, ["a design"], lambda here, designs: asked.append(here) or [green], qf._strip_worse)
    assert len(asked) == 1 and asked[0] is lot


# --- the file ----------------------------------------------------------------------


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
