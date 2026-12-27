"""Our building's windows against each place's rule, on the walls the rule
reaches (FOLLOWUPS 187; :mod:`flats.ingest.window_check`)."""

from __future__ import annotations

import dataclasses
import json
import re

import pandas as pd
import pytest
import yaml

from flats.ingest import window_check as w

pytestmark = pytest.mark.unit

RULES, GLASS = w.load_rules(), w.load_glass()
PDX, WASHCO = ("or/multnomah/portland", "R5"), ("or/washington/_unincorporated", "R-5")
# A 100 x 120 lot, the street on the south; anticlockwise from the south west.
SOUTH, EAST, NORTH, WEST = [0, 0, 100, 0], [100, 0, 100, 120], [100, 120, 0, 120], [0, 120, 0, 0]
# The building 80 ft along the south street, 10 ft back.
WIDE = [[10, 10], [90, 10], [90, 35], [10, 35], [10, 10]]


def _lot(*streets, kinds=None, lines=(SOUTH, EAST, NORTH, WEST)):
    edges = [[*e, "F" if e in streets else "S"] for e in lines]
    kinds = kinds or ["street" if e[4] == "F" else None for e in edges]
    return {"TLID": "A  -1", "edges_json": json.dumps(edges), "street_kind_json": json.dumps(kinds)}


def _row(place=PDX, ring=WIDE, face="street", rule=w.DOORS_TO_STREET, colour="green", seen=None, **drawing):
    return {
        "TLID": "A  -1", "design": "pod80x25@3", "layer_id": place[0], "zone": place[1], "colour": colour,
        "triage": "unknown", "if_signed": colour, "reasons": "", "if_signed_reasons": "", "flags": "[]",
        "drawing": json.dumps({"fits": True, "building": ring, **drawing}), "observed": json.dumps(seen or {}),
        "foundation_cap": json.dumps({"door_face": face, "door_face_rule": rule}),
    }


def _ask(lot, **kw):
    return w.check(_row(**kw), lot, RULES, GLASS)


# --- the files ---------------------------------------------------------------------


def _words(text):
    return re.sub(r"[^a-z0-9%.]", "", text.lower().replace("ç", "c"))


@pytest.mark.parametrize("rule", [r for r in RULES.rules if r.cite], ids=lambda r: r.id)
def test_every_rule_quotes_its_stored_text_at_the_line_it_cites(rule):
    path, _, at = rule.cite.partition("#L")
    first, _, last = at.partition("-L")
    lines = (w.ROOT / path).read_text(encoding="utf-8").splitlines()
    # A sentence may run on past the line it starts on.
    text = _words(" ".join(lines[int(first) - 1:int(last or first) + 3]))
    assert _words(rule.quote) and _words(rule.quote) in text


def test_the_switch_is_off_until_steph_decides():
    assert RULES.colour == w.NOTE


def test_the_building_carries_factorys_figures():
    std, side = GLASS[w.STANDARD], GLASS[w.SIDE_DOOR]
    assert std.area["front"] / 4 == pytest.approx(370.1, abs=0.1)
    assert std.area["stair_end"] == pytest.approx(461.3, abs=0.2)
    assert std.has("front", window="glass", door="slab") / 4 == pytest.approx(60.9)
    assert std.has("back", window="glass", door="slab") == pytest.approx(42)  # a back door is no entrance
    assert side.has("stair_end", window="glass", door="slab") == pytest.approx(70.3)
    assert all(b.has("plumbing_end", window="frame", door="slab") == 0 for b in GLASS.values())  # Steph: blank


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (lambda d: d["buildings"]["standard"].pop("back"), "the walls are"),
        (lambda d: d["buildings"]["standard"]["back"][0].update(upper=["w9x9"]), "no window or door"),
        (lambda d: d["buildings"]["standard"]["back"][0].update(homes=5), "more homes"),
    ],
)
def test_a_building_file_that_cannot_be_read_stops_the_run(change, said):
    doc = yaml.safe_load(w.GLASS.read_text(encoding="utf-8"))
    change(doc)
    with pytest.raises(ValueError, match=said):
        w.buildings(doc)


# --- which wall --------------------------------------------------------------------


def test_an_inside_lot_passes_on_its_front():
    a = _ask(_lot(SOUTH))
    assert a.state == "passes" and a.at.street == ("front",)


def test_the_last_homes_end_is_on_the_right_seen_from_the_street():
    # From the south street, looking north at the building, right is east.
    a = _ask(_lot(SOUTH, EAST))
    assert a.state == "misses" and a.at.street == ("front", "plumbing_end")
    assert [(m.walls, round(m.short, 1)) for m in a.short] == [(("plumbing_end",), 69.2)]
    assert a.clears == ()
    a = _ask(_lot(SOUTH, WEST))
    assert a.at.street == ("front", "stair_end") and a.clears == (w.SIDE_DOOR,)
    assert "the side-door building" in w.said(a) and "0 sq ft of the 69" in w.said(a)


def test_a_ring_drawn_clockwise_reads_the_same():
    back = [[e[2], e[3], e[0], e[1]] for e in (WEST, NORTH, EAST, SOUTH)]
    lot = _lot(back[3], back[2], lines=back)
    assert _ask(lot).at.street == ("front", "plumbing_end")


def test_a_wall_faces_a_street_up_to_45_degrees_and_a_corner_cut_is_no_street():
    cut = [[100, 0, 180, 80], [180, 80, 0, 80], [0, 80, 0, 0]]  # 45 degrees off both
    assert "plumbing_end" in _ask(_lot(SOUTH, cut[0], lines=(SOUTH, *cut))).at.street
    flat = [[100, 0, 180, 60], [180, 60, 0, 80], [0, 80, 0, 0]]  # turned further to the front
    assert "plumbing_end" not in _ask(_lot(SOUTH, flat[0], lines=(SOUTH, *flat))).at.street
    nick = ([0, 0, 97, 0], [97, 0, 100, 3], [100, 3, 100, 120], NORTH, WEST)
    assert _ask(_lot(nick[0], nick[1], lines=nick)).state == "passes"


def test_a_freeway_is_no_street_and_a_private_drive_is():
    kinds = lambda k: ["street", k, None, None]  # noqa: E731
    assert _ask(_lot(SOUTH, EAST, kinds=kinds("freeway"))).state == "passes"
    assert _ask(_lot(SOUTH, EAST, kinds=kinds("drive"))).state == "misses"


def test_a_street_behind_is_the_back_walls_and_turning_does_not_help():
    a = _ask(_lot(SOUTH, NORTH))
    assert [m.walls for m in a.short] == [("back",)] and a.clears == ()


def test_doors_that_face_the_parking_are_turned_back_where_the_code_lets_them():
    # The front doors look north, away from the one street: the back wall owes.
    a = _ask(_lot(SOUTH), face="away", rule="toward_parking")
    assert a.at.street == ("back",) and w.TURNED in a.clears


def test_a_plan_drawn_with_the_side_door_is_that_building():
    looks = {"wall": [], "looks": [-1, 0], "others_look": [0, -1]}
    assert _ask(_lot(SOUTH, WEST), end_door=looks).state == "passes"
    a = _ask(_lot(SOUTH, EAST), end_door=looks)
    assert a.state == "misses" and a.clears == ()


# --- the places --------------------------------------------------------------------


def test_washington_county_asks_five_percent_of_the_side_street_and_fifteen_of_the_narrow_one():
    side = _ask(_lot(SOUTH, EAST), place=WASHCO)  # 100 ft on the south, 120 on the east
    assert [round(m.owes, 1) for m in side.short] == [23.1]
    short = [[0, 0, 100, 0], [100, 0, 100, 60], [100, 60, 0, 60], [0, 60, 0, 0]]
    front = _ask(_lot(short[0], short[1], lines=short), place=WASHCO)
    assert [round(m.owes, 1) for m in front.short] == [69.2]


def test_hillsboro_asks_a_fifth_of_the_ground_floor_too():
    place = ("or/washington/hillsboro", "R-7")
    assert _ask(_lot(SOUTH), place=place).state == "passes"
    a = _ask(_lot(SOUTH, WEST), place=place)
    assert [m.ground for m in a.short] == [False, True] and a.clears == ()  # the side entrance has 35 of 46
    assert _ask(_lot(SOUTH), place=place, seen={"south_hillsboro_plan_district": True}).state == "unread"


def test_gresham_adds_its_street_walls_up_and_asks_every_other_wall():
    a = _ask(_lot(SOUTH), place=("or/multnomah/gresham", "LDR-5"))
    assert [(m.walls, round(m.short)) for m in a.short] == [
        (("front",), 8), (("back",), 16), (("stair_end",), 23), (("plumbing_end",), 23)]


def test_a_place_nobody_has_read_or_a_lot_with_no_lines_never_passes():
    assert _ask(_lot(SOUTH), place=("or/nowhere", "R-1")).state == "unread"
    assert _ask(None).state == "unmeasured"
    assert _ask(_lot()).state == "unmeasured"
    assert _ask(_lot(SOUTH, EAST), place=("or/multnomah/portland", "CM1")).state == "no_rule"
    assert _ask(_lot(SOUTH, EAST), seen={"pdx_flag_lot": True}).state == "no_rule"


# --- what it does to a lot ------------------------------------------------------------


def test_a_miss_is_noted_and_keeps_its_colour_until_the_switch_is_thrown():
    frame = pd.DataFrame([_row(), {**_row(colour="red"), "TLID": "A  -2"}])
    lots = {"A  -1": _lot(SOUTH, EAST), "A  -2": _lot(SOUTH, EAST)}
    got, said = w.run(frame, lots, RULES, GLASS)
    assert list(got["colour"]) == ["green", "red"] and list(got["reasons"]) == ["", ""]
    assert [f["code"] for f in json.loads(got["flags"][0])] == [w.FLAG] and got["flags"][1] == "[]"
    assert said["lots"] == ["A  -1"] and said["by_place"] == {"portland-houses": {"misses": 1}}

    got, _ = w.run(frame, lots, dataclasses.replace(RULES, colour=w.HOLD), GLASS)
    assert list(got["colour"]) == ["yellow", "red"] and list(got["reasons"]) == [w.WINDOWS_SHORT, ""]


def test_a_lot_that_passes_is_left_alone():
    frame = pd.DataFrame([_row()])
    got, said = w.run(frame, {"A  -1": _lot(SOUTH)}, RULES, GLASS)
    assert got["flags"][0] == "[]" and said["lots"] == []


def test_the_street_table_is_read_by_number_and_a_shared_number_is_not_judged(tmp_path):
    a, b = _lot(SOUTH), _lot(SOUTH, EAST)
    pd.DataFrame([{**a, "TLID": "A1 "}, a, b]).to_parquet(tmp_path / w.LOTS)
    got = w.street_table(tmp_path, ["A1", "A  -1"])
    assert got["A1"]["edges_json"] == a["edges_json"] and got["A  -1"]["edges_json"] is None
    assert w.street_table(tmp_path, ["B"]) == {}
