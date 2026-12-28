"""A street beside a lot that its map lines missed (FOLLOWUPS 520): the lot is
screened with it and without it, and a lot with no reading of its own is never
GREEN (:mod:`flats.ingest.missed_streets`)."""

from __future__ import annotations

import dataclasses
import json
from types import SimpleNamespace

import pandas as pd
import pytest

from flats.ingest import missed_streets as ms
from flats.ingest import quadfit as qf
from flats.ingest import strip_lines as sl
from flats.score.flags import Colour, registry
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


def test_a_street_behind_a_strip_is_the_second_reading_and_s4s_lines_the_lots():
    """1S2E15AB  -01600: the city's 3 ft lot across the end of SE 116th (FOLLOWUPS 591)."""
    frame = _frame().assign(edges_json=[NEW] * 3)
    readings = _street(A, {"edges_json": OLD, "frontage_ft": 300.0}, ms.STRIP)
    assert sl.apply(frame, readings)["edges_json"].tolist() == [NEW] * 3
    got, opened = sl.both(frame, readings)
    rows = sl.fold(got.astype(object).where(got.notna(), None).to_dict("records"), opened)
    assert len(rows) == 3 and rows[0]["edges_json"] == NEW and rows[0]["frontage_ft"] == 200.0
    assert rows[0][sl.OPEN]["edges_json"] == OLD and rows[0][sl.OPEN]["frontage_ft"] == 300.0
    assert not any(r.get(ms.KIND) or r.get(ms.MARK) for r in rows)  # a strip like any other from here on
    # On other lines, or with no reading, it is marked: never GREEN.
    for left in (_street(A, {"edges_json": OLD}, ms.STRIP, was=OLD), _street(A, None, ms.STRIP)):
        got, opened = sl.both(frame, left)
        assert opened == 0 and got[ms.MARK].tolist() == [ms.STRIP, None, None]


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


def test_a_lot_with_a_second_reading_of_its_own_keeps_the_maps_lines(green):  # noqa: F811
    """21E12CD04300: a private drive's line already gave it two readings, and
    the unbuilt strip read alone turned it RED."""
    lot = green.lot
    own = dataclasses.replace(lot, second=lot)
    for new, old in ((own, lot), (lot, own), (own, own)):
        assert sl.two_readings(new, old, ms.UNBUILT) is old
    assert sl.two_readings(own, lot).facts.street_unconfirmed


def test_the_switch_leaves_unbuilt_ground_out(tmp_path):
    path = tmp_path / "missed.jsonl"
    path.write_text('{"tlid":"X","kind":"unbuilt"}\n{"tlid":"Y","kind":"street"}\n', encoding="utf-8")
    assert sorted(ms.load(path, ms.BOTH)) == ["X", "Y"]
    assert sorted(ms.load(path, ms.IGNORE)) == ["Y"]
    odd = tmp_path / "missed.yaml"
    odd.write_text("unbuilt: green\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unbuilt is yellow or ignore"):
        ms.unbuilt_as(odd)
    assert ms.unbuilt_as() == ms.BOTH  # Steph, 2026-12-24


def test_build_reads_the_lots_given_a_reading_and_marks_the_rest():
    old = _frame().assign(edges_json=[NEW] * 3)
    new = old.assign(edges_json=[OLD, NEW, NEW], frontage_ft=[300.0, 200.0, 200.0])[:2]
    got = ms.build(old, {A: ms.STREET, B: ms.UNBUILT, "Z": ms.UNBUILT}, new)
    assert got == [
        {"tlid": A, "kind": "street", "was": sl.lines_key(NEW), "columns": {"frontage_ft": 300.0, "edges_json": OLD}},
        {"tlid": B, "kind": "unbuilt"},
        {"tlid": "Z", "kind": "unbuilt"},
    ]


def test_a_strip_beside_other_missed_ground_is_read_neither_way():
    old = _frame().assign(edges_json=[NEW] * 3)
    new = old.assign(edges_json=[OLD] * 3, open_ground_json=['["street","strip",null]', '[null,"strip"]', '["street"]'])
    got = ms.build(old, {A: ms.STREET, B: ms.STRIP, C: ms.STREET}, new)
    assert [(r["kind"], "columns" in r) for r in got] == [("street", False), ("strip", True), ("street", True)]


#: Lots whose missed street lies behind another owner's thin parcel (FOLLOWUPS 591).
BEHIND_A_STRIP = ("1S2E15AB  -01600", "1S2E14CA  -00200", "1S2E15AA  -06800", "1S2E11CA  -05600", "1S2E19AA  -00900")


def test_no_street_behind_a_strip_is_the_lots_own():
    got = ms.load()
    assert [(t, got[t]["kind"], got[t]["columns"] is None) for t in BEHIND_A_STRIP] == [
        (t, ms.STRIP, False) for t in BEHIND_A_STRIP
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


def test_an_unbuilt_strip_that_costs_a_lot_its_green_is_flagged(green):  # noqa: F811
    """Steph, 2026-12-24 (1S1E13DA  -00900, Cesar Chavez and SE Ellis): the
    strip counts as a second street, YELLOW with a flag."""
    here = dataclasses.replace(green, lot=dataclasses.replace(green.lot, strip_reading=ms.UNBUILT))
    out = qf._strip_worse(here, _as(green, Colour.yellow))
    assert out.signed.colour is not Colour.yellow or ms.REASON not in out.signed.reasons  # the strip is not what holds it
    out = qf._strip_worse(dataclasses.replace(_as(green, "yellow"), lot=here.lot), green)
    for x in (out.screening, out.signed):
        (flag,) = [f for f in x.flags if f.code == ms.FLAG]
        assert "no street built on it" in flag.source and ms.UNBUILT_RULING in flag.source
        assert x.reasons.count(ms.REASON) == 1
    assert registry()[ms.FLAG].severity >= 1


def test_the_flag_is_for_unbuilt_ground_on_a_yellow_lot_alone(green):  # noqa: F811
    codes = lambda s: {f.code for f in s.signed.flags}  # noqa: E731
    assert ms.FLAG in codes(qf._missed_held(green, ms.UNBUILT))
    assert ms.FLAG not in codes(qf._missed_held(green, ms.STREET))
    street = dataclasses.replace(_as(green, "yellow"), lot=dataclasses.replace(green.lot, strip_reading=ms.STREET))
    assert ms.FLAG not in codes(qf._strip_worse(street, green))
    assert ms.MISSED_FLAG not in codes(qf._missed_held(green, ms.UNBUILT))
    for s in (green, _as(green, "red")):
        assert ms.flagged(s) is s


@pytest.mark.parametrize("kind", [ms.STREET, ms.ALLEY, ms.EITHER, ms.FOOTPATH, ms.JOG])
def test_any_kind_that_costs_a_lot_its_green_says_so(green, kind):  # noqa: F811
    """1S2E11AC  -01300 and 1S2E23BA  -01500 (FOLLOWUPS 534): YELLOW in rel32
    with an empty reasons column."""
    from flats.score.flags import registry as flags

    lot = dataclasses.replace(green.lot, strip_reading=kind)
    out = qf._strip_worse(dataclasses.replace(_as(green, "yellow"), lot=lot), green)
    for x in (out.screening, out.signed):
        (flag,) = [f for f in x.flags if f.code == ms.MISSED_FLAG]
        assert ms.DOUBTS[kind] in flag.source and "rulings.yaml" in flag.source
        assert x.reasons.count(ms.MISSED_REASON) == 1
    assert flags()[ms.MISSED_FLAG].severity >= 1
    # Not where the lot is not GREEN without it either.
    out = qf._strip_worse(dataclasses.replace(_as(green, "yellow"), lot=lot), _as(green, "yellow"))
    assert ms.MISSED_REASON not in out.signed.reasons


@pytest.mark.parametrize("required", [True, False, None])
def test_a_drive_onto_a_strip_nothing_shows_built_is_not_green(green, required):  # noqa: F811
    """Portland 33.266.120.C.3 (FOLLOWUPS 537): a plan off the street is held by
    flats.ingest.busier_street; one off the strip itself is a question too."""
    values = {**green.rules.values, "parking_alley_access_required": SimpleNamespace(value=required)}
    green = dataclasses.replace(green, envelope=None, rules=dataclasses.replace(green.rules, values=values))
    for kind in ms.DOUBTS:
        both = dataclasses.replace(green, lot=dataclasses.replace(green.lot, strip_reading=kind))
        out = qf._strip_worse(both, green)
        if kind in (ms.ALLEY, ms.EITHER) and required:
            assert out.signed.colour is Colour.yellow and out.screening.colour is not Colour.green
            assert {STREET_UNCONFIRMED, ms.MISSED_REASON} <= set(out.signed.reasons)
        else:
            assert out.signed.colour is Colour.green


def test_every_kind_has_its_place_in_the_order():
    assert set(ms.ORDER) == set(ms.DOUBTS) == {ms.STREET, ms.UNBUILT, ms.ALLEY, ms.EITHER, ms.FOOTPATH, ms.JOG, ms.STRIP}


#: The lots a person held YELLOW for a narrow public strip or a short street piece (FOLLOWUPS 572).
HELD_BY_HAND = (
    "1N2E34BA  -07300", "1S1E19DC  -05500", "1N1E08CD  -16000", "1N1E08CD  -17100", "1N1W01DC  -04900",
    "1N1W01DC  -05200", "1N2E21AA  -00600", "1N2E21AA  -00700", "1N2E32DA  -02600", "1N2E33CA  -06501",
    "1N2E33CA  -09900", "1N2E33DB  -04200", "1S1E24AA  -05800", "1S2E03CA  -09100", "1S2E04BA  -00200",
    "1S2E04BA  -00300", "1S2E04BA  -00400", "1S2E04BA  -00500", "1S2E04BA  -14900", "1S2E04BA  -15800",
    "1S2E04BA  -17800", "1S2E04BB  -01700", "1S2E04CD  -01900", "1S2E16BD  -05900", "1S2E16CB  -02200",
    "1S2E16CB  -02300", "1S2E19BB  -07400", "1N2E27DA  -03900", "1N2E27DA  -05200", "1N2E27DA  -05300",
    "1S2E02BB  -04800", "1S2E08AB  -06600", "1S2E11BB  -04400", "1S3E06CA  -00800", "11E26AB00900",
    "1N1E07AB  -07300", "1N1E08AC  -00200", "1N1E08AD  -04500", "1N1E08AD  -13600", "1N2E27DA  -04000",
    "1N2E34BC  -07600", "1N2E34BC  -09500", "1S2E01CC  -05600", "1S2E02BA  -09500", "1S2E02BB  -06400",
    "1S2E02BD  -08100", "1S2E15BD  -00500", "1S2E19DC  -01600", "1S2E19DC  -02100", "1S3E06CA  -00900",
    "1N231BC02000", "1N336DA05400", "1S2E15BC  -07900", "1S2E17AC  -00800", "1S2E02BC  -03900",
    "1S2E02CA  -08900", "1S2E15BC  -15000", "1S2E15BC  -17100", "1S2E19AB  -06200",
)


def test_the_lots_a_hand_hold_came_off_are_read_with_their_strip():
    """Their holds were lifted because the screen now reads the ground; a file
    rebuilt without them would make GREENs of them again."""
    got = ms.load()
    assert len(HELD_BY_HAND) == 59
    assert [t for t in HELD_BY_HAND if got.get(t, {}).get("columns") is None] == []


def _beside_path(s):
    return dataclasses.replace(s, lot=dataclasses.replace(s.lot, strip_reading=ms.FOOTPATH))


def test_a_footpath_the_plan_keeps_its_yards_from_leaves_the_lot_green_with_a_note(green):  # noqa: F811
    """Steph, 2026-12-28: "treat them as nothing"; the yards of a street are
    still kept where the city's code calls a way for walkers one."""
    green = dataclasses.replace(green, envelope=None)
    out = qf._strip_worse(_beside_path(green), green)
    for x in (out.screening, out.signed):
        assert x.colour is Colour.green
        (flag,) = [f for f in x.flags if f.code == ms.PATH_FLAG]
        assert "no car in off it" in flag.source and ms.PATH_RULING in flag.source
        assert ms.MISSED_REASON not in x.reasons
    assert registry()[ms.PATH_FLAG].severity == 1  # the least there is: a note


@pytest.mark.parametrize("colour", ["yellow", "red"])
def test_a_footpath_whose_yards_cannot_be_kept_is_yellow_and_never_red(green, colour):  # noqa: F811
    out = qf._strip_worse(_beside_path(_as(green, colour)), green)
    assert out.signed.colour is Colour.yellow and out.screening.colour is Colour.yellow
    assert ms.PATH_FLAG not in {f.code for f in out.signed.flags}
    if colour == "yellow":
        assert ms.MISSED_REASON in out.signed.reasons


def test_a_drive_in_off_a_footpath_is_held(green, monkeypatch):  # noqa: F811
    from flats.ingest import busier_street as bs

    monkeypatch.setattr(bs, "lets", lambda s, lot: lambda seg: False)
    monkeypatch.setattr(qf, "drive_spot_missed", lambda *a, **k: (bs.WRONG,))
    green = dataclasses.replace(green, envelope=None)
    out = qf._strip_worse(_beside_path(green), green)
    assert out.signed.colour is Colour.yellow and out.screening.colour is Colour.yellow
    assert ms.PATH_FLAG not in {f.code for f in out.signed.flags}


def test_a_city_whose_code_calls_no_footpath_a_street_asks_nothing(tmp_path, monkeypatch):
    path = tmp_path / "missed.jsonl"
    path.write_text(
        '{"tlid":"X","kind":"path","place":"a"}\n{"tlid":"Y","kind":"path","place":"b"}\n{"tlid":"Z","kind":"path"}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(ms, "paths_as", lambda: {"a": ms.IGNORE, "b": ms.IS_STREET})
    ms._held.cache_clear()
    assert sorted(ms.load(path, ms.BOTH)) == ["Y", "Z"]  # a city nobody read is asked, the cautious way
    ms._held.cache_clear()
    monkeypatch.undo()
    assert ms.paths_as()["or/multnomah/portland"] == ms.IS_STREET
    odd = tmp_path / "missed.yaml"
    odd.write_text("path:\n  a: {as: green}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="a path is street or ignore"):
        ms.paths_as(odd)


def test_every_footpath_row_is_one_a_person_read_and_no_car_uses_it():
    import csv
    from pathlib import Path

    with (Path(ms.__file__).parents[1] / "config" / "ground_read.csv").open(encoding="utf-8") as f:
        read = {r["tlid"] for r in csv.DictReader(f) if r["is"] == "path"}
    rows = {t: r for t, r in ms.load().items() if r["kind"] == ms.FOOTPATH}
    assert set(rows) == read and len(read) == 47
    for t, r in rows.items():
        assert r["place"] in ms.paths_as(), t
        kinds = json.loads(r["columns"]["street_kind_json"])
        lines = json.loads(r["columns"]["edges_json"])
        assert [e[4] for e, k in zip(lines, kinds) if k == qf.PATH_KIND] and all(
            e[4] == "F" for e, k in zip(lines, kinds) if k == qf.PATH_KIND
        ), t


def test_a_driveway_standard_is_not_asked_of_a_footpaths_line():
    row = {"edges_json": '[[0,0,9,0,"F"],[9,0,9,9,"F"]]', "street_kind_json": '["street","path"]'}
    assert [e[4] for e in json.loads(qf._car_lines(row))] == ["F", "S"]
    row["street_kind_json"] = '["street","street"]'
    assert qf._car_lines(row) == row["edges_json"]


def test_each_reading_beside_a_footpath_may_stand_its_own_past_plan(green):  # noqa: F811
    """1S2E21CD  -00100: GREEN with the path's yards kept, GREEN without them
    only where a past release's plan stood, where those yards are not kept."""
    import functools

    green = dataclasses.replace(green, envelope=None)
    seen = []

    def one(lot, designs):
        """The whole screen of one reading: with the path GREEN, without it YELLOW."""
        return [dataclasses.replace(green if lot.strip_reading == ms.FOOTPATH else _as(green, "yellow"), lot=lot)]

    def known(lot, designs, run):
        """The past plan's place, GREEN with the path not counted alone."""
        (s,) = run(lot, designs)
        seen.append(lot.strip_reading)
        return [s if s.signed.colour is Colour.green or lot.strip_reading == ms.FOOTPATH
                else dataclasses.replace(green, lot=lot)]

    pair = sl.two_readings(green.lot, dataclasses.replace(green.lot), ms.FOOTPATH)
    (out,) = qf._known_by_reading(functools.partial(known, run=None), one)(pair, [None])
    assert seen == [ms.FOOTPATH, "open"]
    assert out.signed.colour is Colour.green and ms.PATH_FLAG in {f.code for f in out.signed.flags}
