"""Any length of street line a wall faces owes windows, but not a short line on the lot next
door (FOLLOWUPS 650; :mod:`flats.ingest.short_lines`)."""

from __future__ import annotations

import dataclasses
import json

import pytest
from shapely.geometry import Polygon, box

from flats.ingest import short_lines as s
from flats.ingest import window_check as wc

pytestmark = pytest.mark.unit

#: Without the last home's five end windows, which answer that wall since FOLLOWUPS 629.
RULES = dataclasses.replace(wc.load_rules(), approved=wc.load_rules().approved - {"far_end_ab"})
ROW = {
    "TLID": "A  -1", "design": "pod80x25@3", "layer_id": "or/multnomah/portland", "zone": "R5", "colour": "green",
    "triage": "unknown", "if_signed": "green", "reasons": "", "if_signed_reasons": "", "flags": "[]", "observed": "{}",
    # 80 ft along the south street, 10 ft back.
    "drawing": json.dumps({"fits": True, "building": [[10, 10], [90, 10], [90, 35], [10, 35], [10, 10]]}),
    "foundation_cap": json.dumps({"door_face": "street", "door_face_rule": wc.DOORS_TO_STREET}),
}


def _step(ft, kind="street"):
    """100 ft on the south street, whose line steps back ``ft`` at the south east corner and goes on."""
    edges = [[0, 0, 95, 0, "F"], [95, 0, 95, ft, "F"], [95, ft, 100, ft, "F"], [100, ft, 100, 120, "S"], [100, 120, 0, 120, "R"], [0, 120, 0, 0, "S"]]
    return {"TLID": "A  -1", "edges_json": json.dumps(edges), "street_kind_json": json.dumps(["street", kind, "street", None, None, None])}


def _ask(lot, monkeypatch, lines=()):
    monkeypatch.setattr(s, "load", lambda path=None: {"A  -1": tuple(lines)})
    return wc.judged(ROW, lot, RULES, wc.load_glass(), lanes=())


# --- rule 1: a jog in the street's line is a street line at any length ---------------------------


@pytest.mark.parametrize("ft", [3.1, 4.9, 12.0])
def test_a_wall_facing_a_step_in_the_street_owes_windows(ft, monkeypatch):
    got = _ask(_step(ft), monkeypatch)
    assert got.state == "misses" and [m.walls for m in got.short] == [("plumbing_end",)]
    assert wc.holds(ROW, got, RULES) and not wc.holds(ROW, got, wc.load_rules())


def test_a_line_shorter_than_the_maps_own_error_is_none(monkeypatch):
    assert not wc.holds(ROW, _ask(_step(0.6), monkeypatch), RULES)


def test_a_jog_never_becomes_the_front_street():
    """Else the walls on the real street would owe the side street's smaller share."""
    row = {**ROW, "layer_id": "or/washington/_unincorporated", "zone": "R-5"}
    (_, at), _ = wc.posed(row, _step(3.1), RULES)
    assert at.street == ("front", "plumbing_end") and at.front_street == ("front",)


# --- rule 2: a short line on the lot next door is no street line ----------------------------------


def test_a_short_line_on_the_lot_next_door_owes_nothing(monkeypatch):
    got = _ask(_step(3.1), monkeypatch, [(95.0, 3.1, 95.0, 0.0)])
    assert got.state == "passes" or not wc.holds(ROW, got, RULES)
    # A line of another place, of a private drive, or a lot's only street stays one.
    assert wc.holds(ROW, _ask(_step(3.1), monkeypatch, [(95.0, 8.0, 95.0, 4.0)]), RULES)
    drive = _step(3.1, "drive_off_lot")
    assert wc.without_short(drive, "A  -1") is drive
    only = {**drive, "edges_json": json.dumps([[0, 0, 3, 0, "F"], [3, 0, 3, 9, "S"], [3, 9, 0, 0, "R"]]), "street_kind_json": '["street", null, null]'}
    monkeypatch.setattr(s, "load", lambda path=None: {"A  -1": ((0.0, 0.0, 3.0, 0.0),)})
    assert wc.without_short(only, "A  -1") is only


LINE, EAST = (100.0, 0.0, 100.0, 12.0), (1.0, 0.0)


@pytest.mark.parametrize(("lots", "on"), [
    ({"N": box(100, -50, 180, 80)}, ["N"]),
    # Its outline is drawn a hair off ours.
    ({"N": box(100.2, -50, 180, 80)}, ["N"]),
    # A corner cut: the street runs away from our line at 45 degrees (1S205BD06600).
    ({"N": Polygon([(100, 0), (180, 80), (180, 100), (100, 100)])}, ["N"]),
    # The street runs along a part of it.
    ({"N": box(100, 6, 180, 80)}, []),
    # The lot touches the end alone, and the street's land lies along the line (1S2E03DB  -00701).
    ({"N": box(100, 12, 180, 80)}, []),
    # Ground on no tax lot lies between, and nobody's (1N2E26AD  -00800).
    ({"N": box(103, -50, 180, 80)}, []),
    ({}, []),
    # The tip of a lot along a street's curve: a hair, for READ (1N2E35BD  -07700).
    ({"N": Polygon([(100, 0), (101.2, 12), (106, 30), (180, 80), (100, 80)])}, []),
])
def test_what_lies_along_the_line_says_whose_it_is(lots, on):
    assert s.lies_on(LINE, EAST, lots) == on


@pytest.mark.parametrize(("name", "built", "area", "listed"), [
    ("NEXT", 150_000, 9_000, True),
    ("NEXT", 0, 9_000, False),  # empty: a tract, or the street's own land
    ("NEXT", 150_000, 500, False),
    ("1S2E03DB  -STR", 150_000, 9_000, False),
    ("OURS", 150_000, 9_000, False),
])
def test_only_a_built_lot_is_the_lot_next_door(name, built, area, listed):
    edges = [[0, 0, 100, 0, "F"], [100, 0, 100, 12, "F"], [100, 12, 100, 100, "S"], [100, 100, 0, 0, "R"]]
    kinds = ["street", "street", None, None]
    got = s.rows([("OURS", edges, kinds)], [([name], [built], [area], [box(100, -20, 200, 100)])])
    assert got == ([{"tlid": "OURS", "line": [100.0, 0.0, 100.0, 12.0], "on": ["NEXT"]}] if listed else [])
    assert not s.rows([("OURS", edges, ["street", "drive", None, None])], [([name], [built], [area], [box(100, -20, 200, 100)])])


# --- the file --------------------------------------------------------------------------------------


def test_the_lots_read_by_hand():
    held = s.load()
    # Corner cuts against the lots next door, and the tip of tax lot 7600.
    assert len(held["1S205BD06600"]) == 2 and held["1N2E35BD  -07700"] == ((7681941.2, 685162.8, 7681940.7, 685147.9),)
    # Steps in the street's own line, and ground no map names.
    assert not {"1S2E03DB  -00701", "1S1E19CA  -08900", "1N2E31AC  -00300", "1N2E26AD  -00800"} & set(held)


#: Held on a short piece of the street's own land (short-street-lines-650.csv, group 3).
@pytest.mark.parametrize("tlid", [
    "1S1E20AA  -03900", "1N2E24CD  -00800", "1S2E10DD  -02700", "1S2E11DA  -00500", "1S1E19DC  -07400", "1S1E24DC  -07400",
    "11E25AA03200", "1N2E26CA  -06500", "1N2E18CC  -06500", "1S2E08AB  -05800", "1S124DB00400", "1S1E12DD  -08400",
    "1S2E06BC  -14300", "1S123DB03501", "1S212BD12900", "1S212BD13000", "1S118DA01400", "1N223DA07400", "1S212BD12800",
    "1N127DB00500", "1S113CA00900", "1N119DB03600", "1S110AA03802", "1N129AC12100", "1S114AB02700", "1N127CC00110",
    "21E02CD01400", "22E08AD05500", "22E08BA02700", "1S128AB03400", "1S120DD00600", "1S203BD01400", "1S2E02BB  -03100", "22E06DA01000",
])
def test_a_short_piece_of_the_streets_own_land_is_not_in_the_file(tlid):
    assert tlid not in s.load()


def test_a_row_nobody_can_read_stops_the_run(tmp_path):
    path = tmp_path / "x.jsonl"
    path.write_text('{"tlid":"A","line":[0,0,1,1],"on":[]}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="no line"):
        s.load(path)
