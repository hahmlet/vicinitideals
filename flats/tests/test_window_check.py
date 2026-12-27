"""Our building's windows against each place's rule, on the walls the rule
reaches (FOLLOWUPS 187; :mod:`flats.ingest.window_check`)."""

from __future__ import annotations

import dataclasses
import json
import re

import numpy as np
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


def _flat(ft=0.0, **by):
    """Ground that leaves ``ft`` of foundation bare along every wall."""
    return lambda fr, row: {**dict.fromkeys(w.WALLS, ft), **by}


def _ask(lot, ground=_flat(), **kw):
    return w.check(_row(**kw), lot, RULES, GLASS, ground)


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


def test_the_switch_is_off_until_steph_decides_but_a_side_door_plan_is_held():
    assert (RULES.colour, RULES.side_door_only) == (w.NOTE, w.HOLD)


@pytest.mark.parametrize("line", ["colour", "side_door_only"])
def test_a_switch_that_says_neither_word_stops_the_run(tmp_path, line):
    doc = yaml.safe_load(w.RULES.read_text(encoding="utf-8"))
    (tmp_path / "r.yaml").write_text(yaml.safe_dump({**doc, line: "maybe"}), encoding="utf-8")
    with pytest.raises(ValueError, match=f"{line} is note or hold"):
        w.load_rules(tmp_path / "r.yaml")


def test_the_building_carries_factorys_figures():
    std, side = GLASS[w.STANDARD], GLASS[w.SIDE_DOOR]
    assert std.area["front"] / 4 == pytest.approx(370.1, abs=0.1)
    assert std.area["stair_end"] == pytest.approx(461.3, abs=0.2)
    assert std.has("front", window="glass", door="slab") / 4 == pytest.approx(60.9)
    assert std.has("back", window="glass", door="slab") == pytest.approx(42)  # a back door is no entrance
    assert side.has("stair_end", window="glass", door="slab") == pytest.approx(70.3)
    assert [GLASS[b].has("plumbing_end", window="frame", door="slab") for b in w.NEEDS] == pytest.approx(
        [0, 0, 73.8, 88.5, 0, 73.8, 88.5])  # Steph: blank, till she approves windows there
    more = GLASS["side_door+stair_end_4"]  # one more 36x60: enough up to 3.1 ft of bare foundation at 15 percent
    assert more.has("stair_end", window="glass", door="slab") == pytest.approx(80.8)
    assert (80.8 / 0.15 - more.area["stair_end"]) / more.wide_ft["stair_end"] == pytest.approx(3.1, abs=0.05)
    assert std.has("front", window="frame", door="slab") / 4 == pytest.approx(74.0)
    assert side.has("stair_end", window="frame", door="slab") == pytest.approx(83.9)


def test_only_the_side_door_building_is_approved():
    assert RULES.approved == {w.SIDE_DOOR}


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (lambda d: d["buildings"]["standard"].pop("back"), "the walls are"),
        (lambda d: d["options"].pop("far_end_3"), "the options"),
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
    assert a.clears[:2] == w.FAR_ENDS and a.by == w.WINDOWS_FAR_END and not a.cleared_by(RULES.approved)
    assert "Three windows in the far end wall fix it (flats/" in w.said(a)
    a = _ask(_lot(SOUTH, WEST))
    assert a.at.street == ("front", "stair_end") and a.clears[0] == w.SIDE_DOOR
    assert a.by == w.WINDOWS_SIDE_DOOR and a.cleared_by(RULES.approved)
    assert "The side-door building fixes it (flats/" in w.said(a) and "0 sq ft of the 69" in w.said(a)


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
    assert [m.walls for m in a.short] == [("back",)] and a.clears == () and a.by == w.WINDOWS_SHORT
    assert "Nothing tried fixes it: not the side-door building" in w.said(a)


def test_doors_that_face_the_parking_are_turned_back_where_the_code_lets_them():
    # The front doors look north, away from the one street: the back wall owes.
    a = _ask(_lot(SOUTH), face="away", rule="toward_parking")
    assert a.at.street == ("back",) and w.TURNED in a.clears


def test_a_plan_drawn_with_the_side_door_is_that_building():
    looks = {"wall": [], "looks": [-1, 0], "others_look": [0, -1]}
    assert _ask(_lot(SOUTH, WEST), end_door=looks).state == "passes"
    a = _ask(_lot(SOUTH, EAST), end_door=looks)
    assert a.state == "misses" and a.clears[0] == "side_door+far_end_3" and a.by == w.WINDOWS_FAR_END


# --- the bare foundation -------------------------------------------------------------


def test_bare_foundation_is_wall_and_a_foot_of_it_costs_three_and_a_half_square_feet():
    # Portland: 24.6 ft of end wall, 15 percent of each foot: three windows carry 1.2 ft of it, four 5.2.
    corner = _lot(SOUTH, EAST)
    assert _ask(corner, _flat(1.2)).clears[:2] == w.FAR_ENDS
    assert _ask(corner, _flat(1.3)).clears[0] == w.FAR_ENDS[1]
    assert "Four windows in the far end wall fix it" in w.said(_ask(corner, _flat(1.3)))
    assert _ask(corner, _flat(1.3)).short[0].owes == pytest.approx(0.15 * (461.33 + 1.3 * 24.74), abs=0.05)
    # The side entrance carries 3.9 ft; the front 6.2, so an inside lot passes on any floor.
    assert w.SIDE_DOOR in _ask(_lot(SOUTH, WEST), _flat(3.9)).clears
    assert w.SIDE_DOOR not in _ask(_lot(SOUTH, WEST), _flat(4.1)).clears
    assert _ask(_lot(SOUTH), _flat(6.1)).state == "passes" and _ask(_lot(SOUTH), _flat(6.4)).state == "misses"


def test_the_bare_foundation_stays_on_its_side_of_the_lot_when_the_plan_turns():
    a = _ask(_lot(SOUTH, EAST), _flat(0.0, plumbing_end=9.0))
    assert a.at.turned().bare["stair_end"] == 9.0 and a.at.turned().bare["plumbing_end"] == 0.0
    # Turned, home 1's end takes the east street, and 9 ft of bare wall there is too much for it.
    assert _ask(_lot(EAST), _flat(0.0, plumbing_end=9.0), rule="toward_parking").clears == ()


def test_where_the_code_does_not_say_the_foundation_is_counted_and_said():
    beaverton = ("or/washington/beaverton", "RMB")
    assert _ask(_lot(SOUTH), place=beaverton, ground=_flat(1.5)).state == "passes"
    a = _ask(_lot(SOUTH), place=beaverton, ground=_flat(2.5))
    assert a.state == "misses" and a.by == w.WINDOWS_BARE_BASE and "It has enough if bare foundation" in w.said(a)
    a = _ask(_lot(SOUTH, WEST), place=beaverton, ground=_flat(1.5))
    assert a.clears == ("side_door+stair_end_4",) and a.clears_unless_bare[0] == w.SIDE_DOOR
    assert a.by == w.WINDOWS_HOME1_END
    assert not a.cleared_by(RULES.approved)  # held, if misses are ever held: it is not known to pass
    assert "with one more window in home 1's end wall fixes it. The side-door building fixes it if bare foundation is not counted" in w.said(a)


def test_three_places_only_draw_the_foundation_as_wall_and_say_where_that_was_seen():
    drawn = {r.id for r in RULES.rules if r.base == w.DRAWN}
    assert drawn == {"washington-county", "beaverton", "clackamas-county"}
    row = next(r for r in yaml.safe_load(w.RULES.read_text(encoding="utf-8"))["rules"] if r["id"] == "beaverton")
    with pytest.raises(ValueError, match="where it was seen"):
        w._rule({**row, "drawn": None})
    hillsboro = _ask(_lot(SOUTH), _flat(9.0), place=("or/washington/hillsboro", "R-7"))
    assert hillsboro.rule.base == w.UNSAID and "and the code does not say" in w.said(hillsboro)


def test_ground_that_was_not_read_is_the_worst_door_all_round_and_18_inches_at_least():
    row = _row()
    a = w.check(row, _lot(SOUTH, EAST), RULES, GLASS)
    assert a.guessed and set(a.at.bare.values()) == {1.5} and "was not read" in w.said(a)
    row["foundation_cap"] = json.dumps({**json.loads(row["foundation_cap"]), "height_in": 30.0})
    assert set(w.check(row, _lot(SOUTH, EAST), RULES, GLASS).at.bare.values()) == {2.5}
    assert w.ground_at(None) is None and w.ground_at("no/such/place") is None


class _Slope:
    """Ground falling 1 ft in 10 to the east."""

    def z_reader(self, ring, *, coarse=False):
        return (lambda pts: 100.0 - 0.1 * np.asarray(pts, dtype=float).reshape(-1, 2)[:, 0]), "dem_1m", 1.0


def test_the_bare_foundation_is_the_floor_over_the_highest_ground_and_the_fall_along_the_wall():
    read = w.bare_ground(_Slope())
    row = _row()
    fr = w.posed(row, _lot(SOUTH), RULES)[0][0]
    raised = read(fr, row)
    assert raised["stair_end"] == pytest.approx(1.5, abs=0.05)  # 18 in, at the high end (west)
    assert raised["plumbing_end"] == pytest.approx(1.5 + 8.0, abs=0.1)
    assert raised["front"] == pytest.approx(raised["back"]) == pytest.approx(1.5 + 4.0, abs=0.1)
    row["foundation_cap"] = json.dumps({"best": "A dry"})
    assert read(fr, row)["stair_end"] == pytest.approx(8 / 12, abs=0.05)
    row["foundation_cap"] = json.dumps({"best": "A dry", "lowered": {"lower_in": 12}})
    assert read(fr, row)["plumbing_end"] == pytest.approx(8 / 12 + 7.0, abs=0.1)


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
    assert [m.ground for m in a.short] == [False, True] and a.clears == ()  # the side entrance has 34.7 of 46
    assert _ask(_lot(SOUTH), place=place, seen={"south_hillsboro_plan_district": True}).state == "unread"


def test_gresham_adds_its_street_walls_up_and_asks_every_other_wall():
    a = _ask(_lot(SOUTH), place=("or/multnomah/gresham", "LDR-5"))
    assert [(m.walls, round(m.short)) for m in a.short] == [
        (("front",), 8), (("back",), 16), (("stair_end",), 23), (("plumbing_end",), 23)]


def test_a_place_nobody_has_read_or_a_lot_with_no_lines_never_passes():
    assert _ask(_lot(SOUTH), place=("or/nowhere", "R-1")).state == "unread"
    assert _ask(None).state == "unmeasured" and _ask(None).by == w.WINDOWS_UNCHECKED
    assert _ask(_lot()).state == "unmeasured"
    assert _ask(_lot(SOUTH, EAST), place=("or/multnomah/portland", "CM1")).state == "no_rule"
    assert _ask(_lot(SOUTH, EAST), seen={"pdx_flag_lot": True}).state == "no_rule"


# --- what it does to a lot ------------------------------------------------------------


def test_a_miss_is_noted_and_keeps_its_colour_until_the_switch_is_thrown():
    frame = pd.DataFrame([_row(), {**_row(colour="red"), "TLID": "A  -2"}, {**_row(), "TLID": "A  -3"}])
    lots = {"A  -1": _lot(SOUTH, EAST), "A  -2": _lot(SOUTH, EAST), "A  -3": _lot(SOUTH, WEST)}
    got, said = w.run(frame, lots, RULES, GLASS, _flat())
    assert list(got["colour"]) == ["green", "red", "green"] and list(got["reasons"]) == ["", "", ""]
    flag = lambda i: [(f["code"], f["by"]) for f in json.loads(got["flags"][i])]  # noqa: E731
    assert flag(0) == [(w.FLAG, w.WINDOWS_FAR_END)] and flag(1) == [] and flag(2) == [(w.FLAG, w.WINDOWS_SIDE_DOOR)]
    assert said["lots"] == ["A  -1", "A  -3"] and said["held"] == []
    assert said["by_place"] == {"portland-houses": {"misses": 2}}
    assert said["fixes"] == {w.WINDOWS_FAR_END: 1, w.WINDOWS_SIDE_DOOR: 1}

    # Held: only the miss no approved building clears. The side-door building is approved.
    got, said = w.run(frame, lots, dataclasses.replace(RULES, colour=w.HOLD), GLASS, _flat())
    assert list(got["colour"]) == ["yellow", "red", "green"] and list(got["reasons"]) == [w.WINDOWS_FAR_END, "", ""]
    assert said["held"] == ["A  -1"]
    every = dataclasses.replace(RULES, colour=w.HOLD, approved=RULES.approved | set(w.FAR_ENDS))
    assert list(w.run(frame, lots, every, GLASS, _flat())[0]["colour"]) == ["green", "red", "green"]


def test_one_more_window_in_home_1s_end_fixes_a_street_end_on_bare_foundation():
    end = {"wall": [], "looks": [-1, 0], "others_look": [0, -1]}
    lot, place = _lot(WEST), ("or/clackamas/_unincorporated", "R-10")
    assert _ask(lot, place=place, end_door=end).state == "passes"  # 70.3 of the 69.2 asked
    a = _ask(lot, _flat(2.5), place=place, end_door=end)
    assert a.state == "misses" and a.clears[0] == "side_door+stair_end_4" and a.unless_bare
    assert "with one more window in home 1's end wall fixes it" in w.said(a) and not a.cleared_by(RULES.approved)
    # Where the code itself counts the foundation, the reason names the window.
    pdx = _ask(lot, _flat(5.0), end_door=end)
    assert pdx.by == w.WINDOWS_HOME1_END and w.WINDOWS_HOME1_END in _reasons()
    assert _ask(lot, _flat(9.0), end_door=end).by == w.WINDOWS_SHORT


def _reasons():
    from flats.score import flags

    note, hold = flags.registry()[w.FLAG], flags.registry()[w.HELD_FLAG]
    assert note.raised_from == hold.raised_from
    assert note.severity < flags.colour_rules().yellow_at_severity <= hold.severity
    return note.raised_from


STREET_END = {"wall": [], "looks": [-1, 0], "others_look": [0, -1]}


def _side_door_lots():
    """Six GREENs: drawn with the side door and passing, missing, missing only on
    bare foundation the code does not mention, in a place nobody has read, and
    missing but for a turn end for end; and the standard building missing."""
    washco = {"place": WASHCO, "end_door": STREET_END}
    rows = [_row(end_door=STREET_END), _row(end_door=STREET_END), _row(**washco),
            _row(place=("or/nowhere", "R1"), end_door=STREET_END), _row(end_door=STREET_END), _row()]
    streets = [_lot(SOUTH, WEST), _lot(SOUTH, EAST), _lot(SOUTH), _lot(SOUTH), _lot(NORTH, EAST), _lot(SOUTH, EAST)]
    ids = [f"A  -{n}" for n in range(1, 7)]
    frame = pd.DataFrame([{**r, "TLID": t} for r, t in zip(rows, ids, strict=True)])
    # The front of the Washington County plan stands on 6 ft of foundation.
    return frame, dict(zip(ids, streets, strict=True)), lambda fr, row: _flat(6.0 if row["layer_id"] == WASHCO[0] else 0.0)(fr, row)


def test_a_lot_green_only_through_the_side_door_is_held_where_it_misses():
    frame, lots, ground = _side_door_lots()
    got, said = w.run(frame, lots, RULES, GLASS, ground)
    assert list(got["colour"]) == ["green", "yellow", "yellow", "yellow", "yellow", "green"]
    assert list(got["reasons"][:4]) == ["", w.WINDOWS_FAR_END, w.WINDOWS_BARE_BASE, w.WINDOWS_UNCHECKED]
    assert got["reasons"][4] and got["reasons"][5] == ""
    codes = [[f["code"] for f in json.loads(x)] for x in got["flags"]]
    assert codes == [[], *[[w.HELD_FLAG]] * 4, [w.FLAG]]
    words = [[f["source"] for f in json.loads(x)] for x in got["flags"]]
    assert words[0] == [] and len(words[5]) == 1  # the standard building's miss stays a note
    assert "It has enough if bare foundation is not counted as wall: the code's figure counts it" in words[2][0]
    assert said["held"] == ["A  -2", "A  -3", "A  -4", "A  -5"] and said["side_door_only"] == w.HOLD


def test_the_side_door_line_turns_on_its_own():
    frame, lots, ground = _side_door_lots()
    got, said = w.run(frame, lots, dataclasses.replace(RULES, side_door_only=w.NOTE), GLASS, ground)
    assert set(got["colour"]) == {"green"} and said["held"] == []
    assert [len(json.loads(x)) for x in got["flags"]] == [0, 1, 1, 1, 1, 1]
    # The general switch holds the standard building's miss alone.
    only = dataclasses.replace(RULES, side_door_only=w.NOTE, colour=w.HOLD)
    assert w.run(frame, lots, only, GLASS, ground)[1]["held"] == ["A  -6"]


def test_a_side_door_green_is_found_off_its_drawing():
    frame, _, _ = _side_door_lots()
    frame.loc[0, "colour"] = "yellow"
    assert w.side_door_greens(frame) == ["A  -2", "A  -3", "A  -4", "A  -5"]
    assert w.side_door_greens(frame.iloc[:0]) == []


def test_a_lot_that_passes_is_left_alone():
    frame = pd.DataFrame([_row()])
    got, said = w.run(frame, {"A  -1": _lot(SOUTH)}, RULES, GLASS, _flat())
    assert got["flags"][0] == "[]" and said["lots"] == []


def test_the_street_table_is_read_by_number_and_a_shared_number_is_not_judged(tmp_path):
    a, b = _lot(SOUTH), _lot(SOUTH, EAST)
    pd.DataFrame([{**a, "TLID": "A1 "}, a, b]).to_parquet(tmp_path / w.LOTS)
    got = w.street_table(tmp_path, ["A1", "A  -1"])
    assert got["A1"]["edges_json"] == a["edges_json"] and got["A  -1"]["edges_json"] is None
    assert w.street_table(tmp_path, ["B"]) == {}
