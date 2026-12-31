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

from flats.ingest import lane_mouths, strip_lines
from flats.ingest import window_check as w

pytestmark = pytest.mark.unit

#: With the side-door building alone approved and a miss noted. The file's own words are
#: read by two tests, so approving more glass there changes those and no other.
RULES = dataclasses.replace(w.load_rules(), approved=frozenset({w.SIDE_DOOR}), colour=w.NOTE)
GLASS = w.load_glass()["pod80x25@3"]
DESIGNS = w.load_glass()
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
        "drawing": json.dumps({"fits": True, "building": ring, **drawing}),
        "observed": json.dumps({"corner_lot": True, **(seen or {})}),
        "foundation_cap": json.dumps({"door_face": face, "door_face_rule": rule}),
    }


def _flat(ft=0.0, **by):
    """Ground that leaves ``ft`` of foundation bare along every wall."""
    return lambda fr, row: {**dict.fromkeys(w.WALLS, ft), **by}


def _ask(lot, ground=_flat(), **kw):
    return w.check(_row(**kw), lot, RULES, DESIGNS, ground, _stands)


def _stands(fr, row, edges, streets):
    """The steps at the side-door building's end door fit where the plan stands."""
    return ""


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


def test_a_miss_turns_a_lot_yellow_and_a_side_door_plan_is_held():
    rules = w.load_rules()
    assert (rules.colour, rules.side_door_only) == (w.HOLD, w.HOLD)  # Steph, 2026-12-27: "Yes"


@pytest.mark.parametrize("line", ["colour", "side_door_only"])
def test_a_switch_that_says_neither_word_stops_the_run(tmp_path, line):
    doc = yaml.safe_load(w.RULES.read_text(encoding="utf-8"))
    (tmp_path / "r.yaml").write_text(yaml.safe_dump({**doc, line: "maybe"}), encoding="utf-8")
    with pytest.raises(ValueError, match=f"{line} is note or hold"):
        w.load_rules(tmp_path / "r.yaml")


def test_the_building_carries_factorys_figures():
    std, side = GLASS[w.STANDARD], GLASS[w.SIDE_DOOR]
    assert std.area["front"] / 4 == pytest.approx(372.7, abs=0.1)  # to the finished faces, 79.98 x 25 ft
    assert std.area["stair_end"] == pytest.approx(466.0, abs=0.1)
    assert std.has("front", window="glass", door="slab") / 4 == pytest.approx(60.9)
    assert std.has("back", window="glass", door="slab") == pytest.approx(42)  # a back door is no entrance
    assert side.has("stair_end", window="glass", door="slab") == pytest.approx(70.3)
    far = {b: GLASS[b].has("plumbing_end", window="frame", door="slab") for b in (w.STANDARD, w.SIDE_DOOR, *w.FAR_ENDS)}
    assert far == pytest.approx({w.STANDARD: 0, w.SIDE_DOOR: 0, "far_end_a": 39.3, "far_end_ab": 103.2})  # blank till Steph approves
    more = GLASS["side_door+stair_end_4"]  # one more 36x60: enough up to 2.9 ft of bare foundation at 15 percent
    assert more.has("stair_end", window="glass", door="slab") == pytest.approx(80.8)
    assert (80.8 / 0.15 - more.area["stair_end"]) / more.wide_ft["stair_end"] == pytest.approx(2.9, abs=0.05)
    assert std.has("front", window="frame", door="slab") / 4 == pytest.approx(74.0)
    assert side.has("stair_end", window="frame", door="slab") == pytest.approx(83.9)


def test_the_options_stand_together_on_either_building():
    def glass(name):
        g = GLASS[name]
        return [round(g.has(wall, window="glass", door="slab"), 1) for wall in ("front", "stair_end", "plumbing_end")]

    assert len(w.NEEDS) == 18 and "stair_end_4" not in w.NEEDS and "far_end_a+far_end_ab" not in w.NEEDS
    assert glass("front_70") == [281.2, 0, 0]  # 70.3 a home
    assert glass("side_door+front_70") == [270.6, 70.3, 0]  # home 1 has its two already, and no door in front
    assert glass("front_70+far_end_ab") == [281.2, 0, 80.7]
    assert glass("side_door+front_70+stair_end_4+far_end_ab") == [270.6, 80.8, 80.7]
    assert glass("far_end_a") == [243.6, 0, 30.4]


def test_only_what_steph_agreed_and_the_design_holds_is_approved():
    # Upstairs windows alone in the far end wall were not put to Steph.
    assert w.load_rules().approved == {w.SIDE_DOOR, w.FRONT, w.HOME1_END, "far_end_ab"}


def test_the_three_places_steph_was_asked_about_rest_on_his_answer():
    doc = yaml.safe_load(w.RULES.read_text(encoding="utf-8"))
    register = {r["id"] for r in yaml.safe_load((w.ROOT / "flats/config/rulings.yaml").read_text(encoding="utf-8"))}
    silent = {r["id"]: r.get("ruling") for r in doc["rules"] if any(o["window"] == "unsaid" for o in r.get("owes") or ())}
    assert silent.pop("multnomah-pockets") is None and set(silent) == {"washington-county", "clackamas-county", "beaverton"}
    assert set(silent.values()) <= register


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (lambda d: d["buildings"]["standard"].pop("back"), "the walls are"),
        (lambda d: d["options"].pop("far_end_a"), "the options"),
        (lambda d: d["options"]["front_70"].pop("side_door"), "not drawn on the side_door building"),
        (lambda d: d["buildings"]["standard"]["back"][0].update(upper=["w9x9"]), "no window or door"),
        (lambda d: d["buildings"]["standard"]["back"][0].update(homes=5), "more homes"),
    ],
)
def test_a_building_file_that_cannot_be_read_stops_the_run(tmp_path, change, said):
    doc = yaml.safe_load(w.GLASS.read_text(encoding="utf-8"))
    change(doc["designs"]["pod80x25@3"])
    (tmp_path / "g.yaml").write_text(yaml.safe_dump(doc), encoding="utf-8")
    with pytest.raises(ValueError, match=said):
        w.load_glass(tmp_path / "g.yaml")


# --- one design at a time (FOLLOWUPS 560) --------------------------------------------


@pytest.mark.parametrize("design", ["pod84x28@1", "pod80x25@4", None])
def test_a_design_with_no_sizes_held_is_not_judged(design):
    lot = _lot(SOUTH)
    assert _ask(lot).state == "passes"
    a = w.check({**_row(), "design": design}, lot, RULES, DESIGNS, _flat())
    assert a.state == "unmeasured" and a.clears == () and f"no sizes or windows are held for the design {design}" in w.said(a)
    # A place that asks for no window needs no sizes.
    assert w.check({**_row(place=("or/clackamas/canby", "R-1")), "design": design}, lot, RULES, DESIGNS).state == "no_rule"


def test_a_design_nobody_sized_is_noted_and_a_side_door_one_is_held():
    looks = {"wall": [], "looks": [-1, 0], "others_look": [0, -1]}
    rows = [{**_row(), "design": "pod84x28@1"}, {**_row(end_door=looks), "design": "pod84x28@1", "TLID": "A  -2"}]
    got, said = w.run(pd.DataFrame(rows), {t: _lot(SOUTH, WEST) for t in ("A  -1", "A  -2")}, RULES, DESIGNS, _flat())
    assert list(got["colour"]) == ["green", "yellow"] and said["held"] == ["A  -2"]
    assert json.loads(got["flags"][0])[0]["by"] == w.WINDOWS_UNCHECKED


def test_each_design_is_judged_on_its_own_walls(tmp_path):
    doc = yaml.safe_load(w.GLASS.read_text(encoding="utf-8"))
    taller = {**doc["designs"]["pod80x25@3"], "wall_height_in": 300.0}
    (tmp_path / "g.yaml").write_text(yaml.safe_dump({**doc, "designs": {**doc["designs"], "tall@1": taller}}), encoding="utf-8")
    both = w.load_glass(tmp_path / "g.yaml")
    lot = _lot(SOUTH, EAST)
    old, tall = (w.check({**_row(), "design": d}, lot, RULES, both, _flat()) for d in ("pod80x25@3", "tall@1"))
    assert old == w.check(_row(), lot, RULES, DESIGNS, _flat())
    assert tall.short[-1].owes == pytest.approx(old.short[-1].owes * 300 / 223.7)


# --- which wall --------------------------------------------------------------------


def test_an_inside_lot_passes_on_its_front():
    a = _ask(_lot(SOUTH))
    assert a.state == "passes" and a.at.street == ("front",)


def test_the_last_homes_end_is_on_the_right_seen_from_the_street():
    # From the south street, looking north at the building, right is east.
    a = _ask(_lot(SOUTH, EAST))
    assert a.state == "misses" and a.at.street == ("front", "plumbing_end")
    assert [(m.walls, round(m.short, 1)) for m in a.short] == [(("plumbing_end",), 69.9)]
    assert a.clears[0] == "far_end_ab" and a.by == w.WINDOWS_FAR_END and not a.cleared_by(RULES.approved)
    assert "Two upstairs and three downstairs windows in the far end wall fix it" in w.said(a)
    a = _ask(_lot(SOUTH, WEST))
    assert a.at.street == ("front", "stair_end") and a.clears[0] == w.SIDE_DOOR
    assert a.by == w.WINDOWS_SIDE_DOOR and a.cleared_by(RULES.approved)
    assert "The side-door building fixes it (flats/" in w.said(a) and "0 sq ft of the 70" in w.said(a)


def test_a_ring_drawn_clockwise_reads_the_same():
    back = [[e[2], e[3], e[0], e[1]] for e in (WEST, NORTH, EAST, SOUTH)]
    lot = _lot(back[3], back[2], lines=back)
    assert _ask(lot).at.street == ("front", "plumbing_end")


def test_a_wall_faces_a_street_up_to_45_degrees_and_a_cut_of_under_a_foot_is_none():
    cut = [[100, 0, 180, 80], [180, 80, 0, 80], [0, 80, 0, 0]]  # 45 degrees off both
    assert "plumbing_end" in _ask(_lot(SOUTH, cut[0], lines=(SOUTH, *cut))).at.street
    flat = [[100, 0, 180, 60], [180, 60, 0, 80], [0, 80, 0, 0]]  # turned further to the front
    assert "plumbing_end" not in _ask(_lot(SOUTH, flat[0], lines=(SOUTH, *flat))).at.street
    # A corner cut counts at any length but the map's own error (FOLLOWUPS 650).
    for ft, state in ((3, "misses"), (0.5, "passes")):
        nick = ([0, 0, 100 - ft, 0], [100 - ft, 0, 100, ft], [100, ft, 100, 120], NORTH, WEST)
        assert _ask(_lot(nick[0], nick[1], lines=nick)).state == state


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
    assert a.state == "misses" and a.clears[0] == "side_door+far_end_ab" and a.by == w.WINDOWS_FAR_END


# --- the bare foundation -------------------------------------------------------------


def test_bare_foundation_is_wall_and_a_foot_of_it_costs_three_and_a_half_square_feet():
    # Portland: 25 ft of end wall, 15 percent of each foot: both floors of windows carry 8.9 ft of it.
    corner = _lot(SOUTH, EAST)
    assert _ask(corner, _flat(0.0, plumbing_end=8.8)).clears[0] == "far_end_ab"
    assert _ask(corner, _flat(9.3)).clears == ()
    assert _ask(corner, _flat(1.3)).short[0].owes == pytest.approx(0.15 * (466.04 + 1.3 * 25), abs=0.05)
    # The side entrance carries 3.7 ft; the front 6.0, so an inside lot passes on any floor.
    assert w.SIDE_DOOR in _ask(_lot(SOUTH, WEST), _flat(3.6)).clears
    assert w.SIDE_DOOR not in _ask(_lot(SOUTH, WEST), _flat(3.9)).clears
    assert _ask(_lot(SOUTH), _flat(5.9)).state == "passes" and _ask(_lot(SOUTH), _flat(6.2)).state == "misses"


def test_the_bare_foundation_stays_on_its_side_of_the_lot_when_the_plan_turns():
    a = _ask(_lot(SOUTH, EAST), _flat(0.0, plumbing_end=10.0))
    assert a.at.turned().bare["stair_end"] == 10.0 and a.at.turned().bare["plumbing_end"] == 0.0
    # Turned, home 1's end takes the east street, and 10 ft of bare wall there is too much for it.
    assert _ask(_lot(EAST), _flat(0.0, plumbing_end=10.0), rule="toward_parking").clears == ()


def test_where_the_code_does_not_say_the_foundation_is_counted_and_said():
    beaverton = ("or/washington/beaverton", "RMB")
    assert _ask(_lot(SOUTH), place=beaverton, ground=_flat(1.5)).state == "passes"
    a = _ask(_lot(SOUTH), place=beaverton, ground=_flat(2.5))
    assert a.state == "misses" and a.by == w.WINDOWS_BARE_BASE and "It has enough if bare foundation" in w.said(a)
    a = _ask(_lot(SOUTH, WEST), place=beaverton, ground=_flat(1.5))
    assert a.clears[0] == "side_door+stair_end_4" and all("stair_end_4" in c for c in a.clears) and a.clears_unless_bare[0] == w.SIDE_DOOR
    assert a.by == w.WINDOWS_HOME1_END
    assert not a.cleared_by(RULES.approved)  # held, if misses are ever held: it is not known to pass
    assert "with one more window in home 1's end wall fixes it, by a margin that rests on the factory's glass estimate" in w.said(a)
    assert "The side-door building fixes it if bare foundation is not counted" in w.said(a)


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
    a = w.check(row, _lot(SOUTH, EAST), RULES, DESIGNS)
    assert a.guessed and set(a.at.bare.values()) == {1.5} and "was not read" in w.said(a)
    row["foundation_cap"] = json.dumps({**json.loads(row["foundation_cap"]), "height_in": 30.0})
    assert set(w.check(row, _lot(SOUTH, EAST), RULES, DESIGNS).at.bare.values()) == {2.5}
    assert w.ground_at(None) is None and w.ground_at("no/such/place") is None


def test_the_ground_of_a_building_of_another_size_is_not_read_off_ours():
    read = w.bare_ground(_Slope())
    row = _row(ring=[[10, 10], [94, 10], [94, 38], [10, 38], [10, 10]])
    fr = w.posed(row, _lot(SOUTH), RULES)[0][0]
    assert read(fr, row) is None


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
    assert [round(m.owes, 1) for m in side.short] == [23.3]
    short = [[0, 0, 100, 0], [100, 0, 100, 60], [100, 60, 0, 60], [0, 60, 0, 0]]
    front = _ask(_lot(short[0], short[1], lines=short), place=WASHCO)
    assert [round(m.owes, 1) for m in front.short] == [69.9]


def test_hillsboro_asks_a_fifth_of_the_ground_floor_too():
    place = ("or/washington/hillsboro", "R-7")
    assert _ask(_lot(SOUTH), place=place).state == "passes"
    a = _ask(_lot(SOUTH, WEST), place=place)
    assert [m.ground for m in a.short] == [False, True] and a.clears == ()  # the side entrance has 34.7 of 46.6
    assert _ask(_lot(SOUTH), place=place, seen={"south_hillsboro_plan_district": True}).state == "unread"


def test_gresham_adds_its_street_walls_up_and_asks_every_other_wall():
    a = _ask(_lot(SOUTH), place=("or/multnomah/gresham", "LDR-5"))
    assert [(m.walls, round(m.short)) for m in a.short] == [
        (("front",), 10), (("back",), 17), (("stair_end",), 23), (("plumbing_end",), 23)]


def test_forest_grove_s_community_commercial_is_no_town_center_zone():
    at = "or/washington/forest-grove"
    assert _ask(_lot(SOUTH), place=(at, "CC")).state == "passes" and _ask(_lot(SOUTH, EAST), place=(at, "CC")).state == "misses"
    assert {_ask(_lot(SOUTH), place=(at, z)).state for z in ("TCC", "TCT")} == {"unread"}


def test_gateway_borrows_the_central_zone_s_window_rule_and_a_fourplex_there_is_left_unjudged():
    cx = ("or/multnomah/portland", "CX")
    assert _ask(_lot(SOUTH), place=cx).state == "no_rule"
    assert _ask(_lot(SOUTH), place=cx, seen={"pdx_gateway_min_far": True}).state == "unread"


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
    got, said = w.run(frame, lots, RULES, DESIGNS, _flat(), _stands)
    assert list(got["colour"]) == ["green", "red", "green"] and list(got["reasons"]) == ["", "", ""]
    flag = lambda i: [(f["code"], f["by"]) for f in json.loads(got["flags"][i])]  # noqa: E731
    assert flag(0) == [(w.FLAG, w.WINDOWS_FAR_END)] and flag(1) == [] and flag(2) == [(w.FLAG, w.WINDOWS_SIDE_DOOR)]
    assert said["lots"] == ["A  -1", "A  -3"] and said["held"] == []
    assert said["by_place"] == {"portland-houses": {"misses": 2}}
    assert said["fixes"] == {w.WINDOWS_FAR_END: 1, w.WINDOWS_SIDE_DOOR: 1}

    # Held: only the miss no approved building clears. The side-door building is approved.
    got, said = w.run(frame, lots, HELD, DESIGNS, _flat(), _stands)
    assert list(got["colour"]) == ["yellow", "red", "green"] and list(got["reasons"]) == [w.WINDOWS_FAR_END, "", ""]
    assert said["held"] == ["A  -1"] and said["held_by_place"] == {"portland-houses": 1}
    assert said["side_door_swap"] == {"shown": 1}
    every = dataclasses.replace(HELD, approved=RULES.approved | set(w.FAR_ENDS))
    assert list(w.run(frame, lots, every, DESIGNS, _flat(), _stands)[0]["colour"]) == ["green", "red", "green"]


HELD = dataclasses.replace(RULES, colour=w.HOLD)


def test_what_nobody_can_judge_is_counted_and_never_held_for_a_miss():
    rows = [_row(), {**_row(place=("or/nowhere", "R1")), "TLID": "A  -2"},
            {**_row(place=("or/washington/forest-grove", "TCT")), "TLID": "A  -3"}]
    got, said = w.run(pd.DataFrame(rows), {}, HELD, DESIGNS, _flat(), _stands)
    assert list(got["colour"]) == ["green"] * 3 and said["held"] == []
    assert [json.loads(f)[0]["by"] for f in got["flags"]] == [w.WINDOWS_UNCHECKED] * 3
    assert [k.split(":")[0] for k in said["not_judged"]] == ["forest-grove-town-center", "or/nowhere R1", "portland-houses"]
    assert sorted(sum(said["not_judged"].values(), [])) == ["A  -1", "A  -2", "A  -3"]


def test_a_lot_stays_green_on_the_side_door_building_only_where_its_end_door_was_shown_to_stand():
    frame, lots = pd.DataFrame([_row()]), {"A  -1": _lot(SOUTH, WEST)}

    def colour(swap):
        got, said = w.run(frame, lots, HELD, DESIGNS, _flat(), swap)
        return got["colour"][0], json.loads(got["flags"][0])[0]["source"], said["side_door_swap"]

    assert colour(_stands)[0] == "green"
    held, words, count = colour(lambda *a: "that door's 5 steps run 1.2 ft into the lane")
    assert held == "yellow" and count == {"held": 1}
    assert "The side-door building fixes it, but that was not shown to work here: that door's 5 steps run 1.2 ft into the lane" in words
    assert colour(None)[0] == "yellow"  # no ground to read it on
    # A front no street faces: the end door would be the only one that does.
    alone = w.check(_row(), _lot(WEST), HELD, DESIGNS, _flat(), _stands)
    assert alone.swap == "the other three front doors would face no street" and not alone.cleared_by(HELD.approved)


def test_a_plan_turned_end_for_end_keeps_no_lot_green():
    # Its front doors would stand where the back ones do, on ground nobody read.
    a = _ask(_lot(NORTH), rule="toward_parking", face="street")
    row = _row(rule="toward_parking", face="away")
    a = w.check(row, _lot(SOUTH), HELD, DESIGNS, _flat(), _stands)
    assert a.state == "misses" and a.clears[0] == w.TURNED and not a.cleared_by(HELD.approved)
    assert "Turning the plan end for end fixes it, but that was not shown to work here" in w.said(a)
    assert w.run(pd.DataFrame([row]), {"A  -1": _lot(SOUTH)}, HELD, DESIGNS, _flat(), _stands)[1]["held"] == ["A  -1"]


@pytest.mark.parametrize("corner", [True, False, None])
def test_far_end_windows_need_no_corner_only_a_wall_the_code_asks_windows_of(corner):
    """FOLLOWUPS 629: Steph, 2026-12-31. Until then a true corner was asked for."""
    a = _ask(_lot(SOUTH, EAST), seen={"corner_lot": corner})
    assert a.at.street == ("front", "plumbing_end") and a.clears[0] == "far_end_ab" and a.by == w.WINDOWS_FAR_END
    # The end that owes nothing is never given windows: the street is behind, or at home 1's end.
    for lot in (_lot(SOUTH, NORTH), _lot(SOUTH, WEST)):
        a = _ask(lot, _flat(9.0), seen={"corner_lot": corner})
        assert a.state == "misses" and not any(w._asks(c) & set(w.FAR_ENDS) and not c.endswith("_turned") for c in a.clears)


#: The lot of ``_lot`` with a neighbour standing on the corner between its two streets.
ROUND_A_NEIGHBOUR = [[0, 0, 95, 0], [95, 0, 95, 6], [95, 6, 100, 6], [100, 6, 100, 120], NORTH, WEST]


def test_a_lot_whose_two_streets_never_meet_opens_with_far_end_windows_and_not_without():
    south, _, _, east = ROUND_A_NEIGHBOUR[:4]
    apart = _lot(south, east, lines=ROUND_A_NEIGHBOUR)
    every = dataclasses.replace(HELD, approved=w.load_rules().approved)
    without = dataclasses.replace(HELD, approved=every.approved - {"far_end_ab"})
    seen = [w.run(pd.DataFrame([_row()]), {"A  -1": apart}, r, DESIGNS, _flat(), _stands) for r in (every, without)]
    assert [(list(got["colour"]), said["held"]) for got, said in seen] == [(["green"], []), (["yellow"], ["A  -1"])]
    # What the owner must know stands on the GREEN: the building change it rests on.
    words = json.loads(seen[0][0]["flags"][0])[0]["source"]
    assert "two upstairs and three downstairs windows in the far end wall" in words


#: As window_rules.yaml ``not_designed`` read until the factory had the version (2026-12-31).
WAITING = (frozenset({"side_door", "far_end_ab"}),)


def _both_ends(switch=None):
    """A standard plan with streets at its front and both ends: only the side-door building
    with the five far-end windows has enough. ``switch`` stands in for ``not_designed``."""
    rules = w.load_rules()
    rules = rules if switch is None else dataclasses.replace(rules, undesigned=switch)
    lot = _lot(SOUTH, WEST, EAST)
    got, said = w.run(pd.DataFrame([_row()]), {"A  -1": lot}, rules, DESIGNS, _flat(), _stands)
    return w.check(_row(), lot, rules, DESIGNS, _flat(), _stands), got, said


def test_a_building_nobody_has_designed_yet_saves_no_lot_until_the_switch_is_turned():
    a, got, said = _both_ends(WAITING)
    assert a.clears[0] == "side_door+far_end_ab" and a.waits and a.by == w.WINDOWS_NOT_DESIGNED
    assert w.WINDOWS_NOT_DESIGNED in _reasons()
    assert list(got["colour"]) == ["yellow"] and said["held"] == ["A  -1"] and said["fixes"] == {w.WINDOWS_NOT_DESIGNED: 1}
    flag = json.loads(got["flags"][0])[0]
    assert (flag["code"], flag["by"]) == (w.HELD_FLAG, w.WINDOWS_NOT_DESIGNED)
    assert (
        "The side-door building with two upstairs and three downstairs windows in the far end wall fixes it, "
        "but that version of the building is not designed yet"
    ) in flag["source"]
    # The switch: the factory has it, and the row is out of window_rules.yaml.
    a, got, said = _both_ends()
    assert not a.waits and a.cleared_by(w.load_rules().approved)
    assert list(got["colour"]) == ["green"] and said["held"] == []
    # What it costs and what is still open stands on the lot.
    note = json.loads(got["flags"][0])[0]["source"]
    assert "about $3,900 more in materials" in note and "an engineer still has to confirm its bracing" in note


def test_the_standard_building_has_the_five_far_end_windows_today():
    rules = w.load_rules()
    got, said = w.run(pd.DataFrame([_row()]), {"A  -1": _lot(SOUTH, EAST)}, rules, DESIGNS, _flat(), _stands)
    assert list(got["colour"]) == ["green"] and said["held"] == []
    flag = json.loads(got["flags"][0])[0]
    assert flag["by"] == w.WINDOWS_FAR_END and "$3,900" not in flag["source"]


def test_a_plan_drawn_with_the_side_door_waits_for_the_design_too():
    for undesigned, waits in ((WAITING, True), (w.load_rules().undesigned, False)):
        rules = dataclasses.replace(w.load_rules(), undesigned=undesigned)
        a = w.check(_row(end_door=STREET_END), _lot(SOUTH, EAST), rules, DESIGNS, _flat())
        assert a.drawn == w.SIDE_DOOR and a.waits is waits and a.cleared_by(rules.approved) is not waits


def test_a_lot_that_fails_for_more_than_the_design_does_not_say_it_waits_for_it():
    # Nobody showed the side door's steps to stand here: the design alone would not open the lot.
    rules = dataclasses.replace(w.load_rules(), undesigned=WAITING)
    a = w.check(_row(), _lot(SOUTH, WEST, EAST), rules, DESIGNS, _flat())
    assert a.swap and not a.waits and a.by == w.WINDOWS_FAR_END
    assert "is not designed yet, and it was not shown to work here" in w.said(a)


@pytest.mark.parametrize("row", [
    "{options: [side_door], why: x}", "{options: [far_end_a, far_end_ab], why: x}",
    "{options: [side_door, far_end_abc], why: x}", "{options: [side_door, far_end_ab]}",
])
def test_the_not_designed_switch_refuses_what_is_no_building(tmp_path, row):
    text = w.RULES.read_text(encoding="utf-8")
    start, end = text.index("\nnot_designed:") + 1, text.index("remarks:\n")
    path = tmp_path / "window_rules.yaml"
    path.write_text(text[:start] + "not_designed: []\n" + text[end:], encoding="utf-8")
    assert w.load_rules(path).undesigned == ()
    path.write_text(text[:start] + f"not_designed: [{row}]\n" + text[end:], encoding="utf-8")
    with pytest.raises(ValueError, match="not_designed"):
        w.load_rules(path)


def test_far_end_windows_are_used_only_where_nothing_else_works():
    every = dataclasses.replace(HELD, approved=w.load_rules().approved)
    # Home 1's end on the street: the side-door building does it. A bigger front window does the next.
    for lot, ground, first in ((_lot(SOUTH, WEST), _flat(), w.SIDE_DOOR), (_lot(SOUTH), _flat(9.0), "front_70")):
        assert w.check(_row(), lot, every, DESIGNS, ground, _stands).clears[0] == first


def test_the_states_share_may_rest_on_far_end_windows_wherever_that_wall_owes_them():
    south, _, _, east = ROUND_A_NEIGHBOUR[:4]
    every = dataclasses.replace(HELD, approved=w.load_rules().approved)

    def on(lot):
        return w.check(_row(place=CLACK), lot, every, DESIGNS, _flat(5.0), waiver=(0.30, 0.12)).waived_on

    assert "far end" in on(_lot(SOUTH, EAST)) and "far end" in on(_lot(south, east, lines=ROUND_A_NEIGHBOUR))
    assert "far end" not in on(_lot(SOUTH, NORTH))


def test_a_corner_read_by_hand_is_named_with_its_reason(tmp_path):
    doc = yaml.safe_load(w.RULES.read_text(encoding="utf-8"))
    assert set(doc["corner_read"]) == {"1S1E07DC  -04400"}
    doc["corner_read"] = {"A  -1": " "}
    (tmp_path / "rules.yaml").write_text(yaml.safe_dump(doc), encoding="utf-8")
    with pytest.raises(ValueError, match="says why"):
        w.load_rules(tmp_path / "rules.yaml")


def test_state_law_is_named_where_its_share_would_do_and_the_lot_stays_yellow():
    # The front holds 163.6 sq ft of glass and 80 of doors: at 12 percent, enough with the doors to 6.9 ft of foundation.
    law, front, corner = (0.30, 0.12), _lot(SOUTH), _lot(SOUTH, EAST)

    def ask(lot, ft, law=law, **kw):
        return w.check(_row(place=CLACK, **kw), lot, HELD, DESIGNS, _flat(ft), waiver=law).waived

    assert ask(front, 2.5) == w.ONLY_DOORS and ask(front, 7.5) == ask(front, 2.5, None) == ask(corner, 2.5) == ""
    # With one more window in home 1's end, 60.8 of glass is 12 percent of the wall and 1.6 ft: no door is needed.
    more = dataclasses.replace(HELD, approved=frozenset({w.SIDE_DOOR, w.HOME1_END}))
    lot, end = _lot(SOUTH, WEST), {"wall": [], "looks": [-1, 0], "others_look": [0, -1]}
    a = w.check(_row(place=WASHCO, end_door=end), lot, more, DESIGNS, _flat(1.5, front=3.0), waiver=law)
    assert a.state == "misses" and a.waived == w.ONLY_DOORS  # its front needs them
    # Hillsboro's end wall is short even with one more window there: only the state's share saves it, so
    # the law is named where that building's door was shown to stand, and not where it was not.
    hills, more = "or/washington/hillsboro", dataclasses.replace(HELD, approved=frozenset({w.SIDE_DOOR, w.HOME1_END}))
    row, lot = _row(place=(hills, "R-7")), _lot(SOUTH, WEST)
    stands = [w.check(row, lot, more, DESIGNS, _flat(1.5), swap, law) for swap in (_stands, None)]
    assert [(a.clears, a.waived, a.waived_on) for a in stands] == [((), w.YES, "the side-door building"), ((), "", "")]
    rule = w.Rule("x", "y", ("*",), (w.Owe("street", 0.17, "glass", "slab"), w.Owe("not_street", 0.05, "glass", "slab")))
    assert [round(o.share, 3) for o in w.cut(rule, law).owes] == [0.12, 0.05]

    frame = pd.DataFrame([_row(place=CLACK), {**_row(place=CLACK), "TLID": "A  -2"}])
    got, said = w.run(frame, {"A  -1": front, "A  -2": corner}, HELD, DESIGNS, _flat(2.5), _stands, law, lambda row, doors, on: f"Ask, {on}, {doors}")
    words = [next(x["source"] for x in json.loads(f) if x["code"] == w.HELD_FLAG) for f in got["flags"]]
    assert list(got["colour"]) == ["yellow", "yellow"] and said["state_could_waive"] == ["A  -1"]
    assert words[0].endswith("Ask, the building, True") and "Ask" not in words[1]


def test_one_more_window_in_home_1s_end_fixes_a_street_end_on_bare_foundation():
    end = {"wall": [], "looks": [-1, 0], "others_look": [0, -1]}
    lot, place = _lot(WEST), ("or/clackamas/_unincorporated", "R-10")
    assert _ask(lot, place=place, end_door=end).state == "passes"  # 70.3 of the 69.9 asked
    a = _ask(lot, _flat(2.5), place=place, end_door=end)
    assert a.state == "misses" and a.clears[0] == "side_door+stair_end_4" and a.unless_bare
    assert "with one more window in home 1's end wall fixes it" in w.said(a) and not a.cleared_by(RULES.approved)
    # Where the code itself counts the foundation, the reason names the window.
    pdx = _ask(lot, _flat(5.0), end_door=end)
    assert pdx.by == w.WINDOWS_HOME1_END and w.WINDOWS_HOME1_END in _reasons()
    assert _ask(lot, _flat(9.0), end_door=end).by == w.WINDOWS_SHORT


CLACK = ("or/clackamas/_unincorporated", "R-10")


def test_a_lot_that_needs_more_front_and_far_end_glass_passes_only_with_both():
    # 2.5 ft of foundation is too much for the front as drawn, and the last home's end is blank.
    lot, ground = _lot(SOUTH, EAST), _flat(0.0, front=2.5)
    a = _ask(lot, ground, place=CLACK)
    assert [m.walls for m in a.short] == [("front",), ("plumbing_end",)]
    assert a.clears[0] == "front_70+far_end_ab" and all({"front_70", "far_end_ab"} <= w.NEEDS[c] for c in a.clears)
    assert a.by == w.WINDOWS_SEVERAL
    assert "A bigger upstairs front window in each home and two upstairs and three downstairs windows in the far end wall fix it" in w.said(a)
    frame = pd.DataFrame([_row(place=CLACK)])

    def colour(*more):
        rules = dataclasses.replace(RULES, colour=w.HOLD, approved=RULES.approved | set(more))
        return w.run(frame, {"A  -1": lot}, rules, DESIGNS, ground, _stands)[0]["colour"][0]

    assert [colour(), colour("front_70"), colour("far_end_ab"), colour("front_70", "far_end_ab")] == ["yellow"] * 3 + ["green"]
    front = _ask(_lot(SOUTH), ground, place=CLACK)
    assert front.clears[0] == "front_70" and "front window in each home fixes it" in w.said(front)
    assert _ask(_lot(SOUTH), _flat(3.0), place=CLACK, seen={}).by == w.WINDOWS_BARE_BASE
    assert _ask(_lot(SOUTH), _flat(9.0)).by == w.WINDOWS_FRONT  # Portland counts the foundation itself


def test_end_windows_come_last_and_the_fewer_first():
    # Washington County asks 5 percent of a side street's wall: the upstairs pair is enough.
    side = _ask(_lot(SOUTH, EAST), place=WASHCO)
    assert side.clears[0] == "far_end_a" and side.by == w.WINDOWS_FAR_END
    assert "Two upstairs windows in the far end wall fix it" in w.said(side)
    assert "The building fronting the lot's other street was not tried" in w.said(side)
    # Portland asks 15: both floors.
    assert "far_end_a" not in " ".join(_ask(_lot(SOUTH, EAST)).clears).replace("far_end_ab", "")
    # Every change that leaves the end blank is named before one that does not.
    every = dataclasses.replace(RULES, approved=RULES.approved | set(w.OPTIONS))
    west = w.check(_row(), _lot(SOUTH, WEST), every, DESIGNS, _flat())
    assert west.clears[0] == w.SIDE_DOOR and not any(w._asks(c) & set(w.FAR_ENDS) for c in west.clears)
    far = [bool(w._asks(c) & set(w.FAR_ENDS)) for c in w.check(_row(), _lot(SOUTH, EAST), every, DESIGNS, _flat(0.0, plumbing_end=2.0)).clears]
    assert far and far == sorted(far)
    # One street, and the last home's end is what faces it.
    one = w.check(_row(rule="toward_parking"), _lot(EAST), every, DESIGNS, _flat(2.5))
    assert one.at.street == ("plumbing_end",) and one.clears[0] == "far_end_ab"
    assert "other street" not in w.said(one)
    none = w.check(_row(rule="toward_parking"), _lot(EAST), every, DESIGNS, _flat(0.0, plumbing_end=10.0))
    assert none.clears == () and none.by == w.WINDOWS_SHORT


def test_five_far_end_windows_carry_the_slab_edge_and_most_of_three_feet_of_foundation():
    # Clackamas County: 8 in of slab edge owes 72.4 sq ft, 3 ft owes 81.2; five windows hold 80.7 of glass.
    lot = _lot(SOUTH, EAST)
    a = _ask(lot, _flat(8 / 12), place=CLACK)
    assert a.clears[0] == "far_end_ab" and a.by == w.WINDOWS_FAR_END
    assert "Two upstairs and three downstairs windows in the far end wall fix it" in w.said(a)
    assert _ask(lot, _flat(0.0, plumbing_end=2.8), place=CLACK).clears[0] == "far_end_ab"
    assert _ask(lot, _flat(0.0, plumbing_end=3.0), place=CLACK).clears == ()


def test_a_wall_near_what_it_owes_on_glass_says_it_rests_on_the_estimate_and_moves_no_colour():
    assert RULES.near == 0.05
    # The front as drawn: 243.6 sq ft of glass and doors. 1 ft of foundation owes 235.6; 0 owes 223.6 (8.9 percent under).
    near, far = _ask(_lot(SOUTH), _flat(1.0), place=CLACK), _ask(_lot(SOUTH), _flat(0.0), place=CLACK)
    assert near.state == far.state == "passes" and [m.walls for m in near.near] == [("front",)] and far.near == ()
    short = _ask(_lot(SOUTH), _flat(2.5), place=CLACK)
    assert short.state == "misses" and short.near and "rests on the factory's glass estimate: the front, 243.6 sq ft" in w.said(short)
    assert _ask(_lot(SOUTH), _flat(5.8)).near == ()  # Portland counts the whole window, not its glass
    # The side-door end holds 70.3 of the 69.9 asked: a fix, by that little.
    assert "by a margin that rests on" in w.said(_ask(_lot(SOUTH, WEST), place=CLACK))
    frame = pd.DataFrame([_row(place=CLACK), {**_row(place=CLACK), "TLID": "A  -2"}])
    lots = {"A  -1": _lot(SOUTH), "A  -2": _lot(SOUTH, EAST)}
    got, said = w.run(frame, lots, RULES, DESIGNS, _flat(1.0))
    codes = [[(f["code"], f["by"]) for f in json.loads(x)] for x in got["flags"]]
    assert codes[0] == [(w.NEAR_FLAG, w.WINDOWS_ESTIMATE)] and codes[1][1] == codes[0][0] and codes[1][0][0] == w.FLAG
    assert list(got["colour"]) == ["green", "green"] and said["near"] == {"clackamas-county": {"passes": 1, "misses": 1}}
    assert said["lots"] == ["A  -2"] and said["held"] == []


def test_an_approved_change_is_named_before_a_smaller_one_that_is_not():
    lot = _lot(SOUTH, EAST)
    assert _ask(lot, place=WASHCO).clears[0] == "far_end_a"
    rules = dataclasses.replace(RULES, approved=RULES.approved | {"far_end_ab"})
    a = w.check(_row(place=WASHCO), lot, rules, DESIGNS, _flat())
    assert a.clears[0] == "far_end_ab" and "Two upstairs and three downstairs windows in the far end wall fix it" in w.said(a)


def test_once_approved_more_glass_opens_a_side_door_lot_where_it_stands_and_a_turn_does_not():
    end = {"wall": [], "looks": [-1, 0], "others_look": [0, -1]}
    frame = pd.DataFrame([_row(place=CLACK, end_door=end), {**_row(place=CLACK, end_door=end), "TLID": "A  -2"}])
    lots = {"A  -1": _lot(WEST), "A  -2": _lot(EAST)}  # the second is answered only by turning the door to the street
    assert w.run(frame, lots, RULES, DESIGNS, _flat(2.5))[1]["held"] == ["A  -1", "A  -2"]
    more = dataclasses.replace(RULES, approved=RULES.approved | {"stair_end_4"})
    got, said = w.run(frame, lots, more, DESIGNS, _flat(2.5))
    assert said["held"] == ["A  -2"] and got["colour"][0] == "green"
    assert "already approved: the side-door building with one more window in home 1's end wall" in json.loads(got["flags"][0])[0]["source"]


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
    got, said = w.run(frame, lots, RULES, DESIGNS, ground)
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
    got, said = w.run(frame, lots, dataclasses.replace(RULES, side_door_only=w.NOTE), DESIGNS, ground)
    assert set(got["colour"]) == {"green"} and said["held"] == []
    assert [len(json.loads(x)) for x in got["flags"]] == [0, 1, 1, 1, 1, 1]
    # The general switch holds the standard building's miss alone.
    only = dataclasses.replace(RULES, side_door_only=w.NOTE, colour=w.HOLD)
    assert w.run(frame, lots, only, DESIGNS, ground)[1]["held"] == ["A  -6"]


def test_a_side_door_green_is_found_off_its_drawing():
    frame, _, _ = _side_door_lots()
    frame.loc[0, "colour"] = "yellow"
    assert w.side_door_greens(frame) == ["A  -2", "A  -3", "A  -4", "A  -5"]
    assert w.side_door_greens(frame.iloc[:0]) == []


def test_a_lot_that_passes_is_left_alone():
    frame = pd.DataFrame([_row()])
    got, said = w.run(frame, {"A  -1": _lot(SOUTH)}, RULES, DESIGNS, _flat())
    assert got["flags"][0] == "[]" and said["lots"] == []


def test_the_street_table_is_read_by_number_and_a_shared_number_is_not_judged(tmp_path):
    a, b = _lot(SOUTH), _lot(SOUTH, EAST)
    pd.DataFrame([{**a, "TLID": "A1 "}, a, b]).to_parquet(tmp_path / w.LOTS)
    got = w.street_table(tmp_path, ["A1", "A  -1"])
    assert got["A1"]["edges_json"] == a["edges_json"] and got["A  -1"]["edges_json"] is None
    assert w.street_table(tmp_path, ["B"]) == {}


def _read_again(kind, *streets, plain=SOUTH, **more):
    """The lot table's row on ``plain`` alone, and the screen's reading of it with ``streets``."""
    was, new = _lot(plain), _lot(*streets, **more)
    got = {"was": strip_lines.lines_key(was["edges_json"]), "columns": {c: new[c] for c in ("edges_json", "street_kind_json")}}
    return was, {"A  -1": {**got, **({"kind": kind} if kind else {})}}


@pytest.mark.parametrize("kind", ["jog", "street", "unbuilt", "path", "alley", "either", None])
def test_the_lines_asked_are_the_ones_the_screen_read(kind, tmp_path, monkeypatch):
    # FOLLOWUPS 582: the lot table shows the south line alone, and the screen counted the east one too.
    was, readings = _read_again(kind, SOUTH, EAST)
    pd.DataFrame([was, {**was, "TLID": "B"}]).to_parquet(tmp_path / w.LOTS)
    monkeypatch.setattr(strip_lines, "_all", lambda: readings)
    table = w.street_table(tmp_path, ["A  -1", "B"])
    got, said = w.run(pd.DataFrame([_row()]), table, HELD, DESIGNS, _flat(), _stands)
    assert list(got["colour"]) == ["yellow"] and said["held"] == ["A  -1"] and list(got["reasons"]) == [w.WINDOWS_FAR_END]
    assert table["A  -1"]["edges_json"] == readings["A  -1"]["columns"]["edges_json"]
    assert (w.AGAIN in table["A  -1"]) == (kind not in ("jog", "street", "path"))
    assert table["B"] == {**was, "TLID": "B"}  # no reading, no change


@pytest.mark.parametrize(("kind", "colour"), [("path", "green"), ("street", "green"), ("unbuilt", "yellow"), (None, "yellow")])
def test_a_line_nobody_has_settled_has_to_pass_both_ways(kind, colour, tmp_path, monkeypatch):
    # The lot table's lines miss (two streets), the screen's own pass (one). Taken alone they clear
    # the plan only where the line is known; in doubt the worse answer stands.
    was, readings = _read_again(kind, SOUTH)
    two = _lot(SOUTH, EAST)
    readings["A  -1"]["was"] = strip_lines.lines_key(two["edges_json"])
    pd.DataFrame([two]).to_parquet(tmp_path / w.LOTS)
    monkeypatch.setattr(strip_lines, "_all", lambda: readings)
    got, _ = w.run(pd.DataFrame([_row()]), w.street_table(tmp_path, ["A  -1"]), HELD, DESIGNS, _flat(), _stands)
    assert list(got["colour"]) == [colour]


def test_a_street_behind_a_strip_is_asked_of_as_the_other_reading(tmp_path, monkeypatch):
    # FOLLOWUPS 591, 1S2E15AB  -01600: windows toward SE 116th are no windows toward a street of the lot's.
    was, readings = _read_again("strip", SOUTH)
    two = _lot(SOUTH, EAST)
    readings["A  -1"]["was"] = strip_lines.lines_key(two["edges_json"])
    pd.DataFrame([two]).to_parquet(tmp_path / w.LOTS)
    monkeypatch.setattr(strip_lines, "_all", lambda: readings)
    table = w.street_table(tmp_path, ["A  -1"])
    assert table["A  -1"]["edges_json"] == two["edges_json"]
    assert table["A  -1"][w.AGAIN]["edges_json"] == readings["A  -1"]["columns"]["edges_json"]
    got, _ = w.run(pd.DataFrame([_row()]), table, HELD, DESIGNS, _flat(), _stands)
    assert list(got["colour"]) == ["yellow"]


def test_a_reading_made_from_other_lines_is_not_laid_over_the_table(tmp_path, monkeypatch):
    was, readings = _read_again("jog", SOUTH, EAST)
    readings["A  -1"]["was"] = "another lot map"
    pd.DataFrame([was]).to_parquet(tmp_path / w.LOTS)
    monkeypatch.setattr(strip_lines, "_all", lambda: readings)
    assert w.street_table(tmp_path, ["A  -1"]) == {"A  -1": was}


def test_an_estimate_note_quotes_the_wall_that_is_short_and_says_so_when_none_is():
    # FOLLOWUPS 565: "too little window by a small margin ... the front, 244 of the 236 asked".
    assert w._estimate(_ask(_lot(SOUTH), _flat(1.0), place=CLACK)).startswith("Enough window, but only narrowly")
    # Front near and enough (243.6 of 235.6); the bare end wall has nothing.
    a = _ask(_lot(SOUTH, EAST), _flat(1.0), place=CLACK)
    said = w.estimated(a)
    assert a.state == "misses" and [m.short < 0 for m in a.near] == [True]
    assert said.startswith("one wall has enough window, but only by a small margin")
    assert "The miss on this lot is another wall's: " in said and "too little window by a small margin" not in said
    # The front itself is the near miss.
    b = w.estimated(_ask(_lot(SOUTH), _flat(2.5), place=CLACK))
    assert b.startswith("too little window by a small margin on a wall") and "the front: 243.6" in b.replace("front, ", "front: ")


def test_a_miss_under_a_square_foot_keeps_its_decimal():
    assert w.Miss(("front",), 243.6, 244.1, False).text().endswith("243.6 sq ft of the 244.1 asked, 0.5 short")
    assert w.Miss(("front",), 200.0, 244.1, False).text().endswith("200 sq ft of the 244 asked, 44 short")


# --- a private lane only OpenStreetMap shows (FOLLOWUPS 610) ------------------------


def _beside(line=EAST, lots=3, on="lot", **more):
    return {"lines": [line], "lots": lots, "on": on, "own": lots == 1, "osm": "1", "name": "", "class": "service", **more}


def _with(*lanes, streets=(SOUTH,), place=CLACK, rules=None, **row):
    lot = {**_lot(*streets), w.LANES: list(lanes)}
    rules = rules or HELD
    got, said = w.run(pd.DataFrame([_row(place=place, **row)]), {"A  -1": lot}, rules, DESIGNS, _flat(), _stands)
    words = " ".join(f.get("source", "") for f in json.loads(got["flags"][0]))
    return got["colour"][0], words, said


def test_the_wall_beside_a_private_lane_that_serves_other_homes_owes_a_streets_windows():
    # 15765 SE Ruby Dr (21E11DA03600), GREEN until false-green round 10 found the lane.
    assert _with()[0] == "green"
    colour, words, said = _with(_beside(lots=5))
    assert colour == "yellow" and said["held"] == ["A  -1"] and said["lanes"] == {"clackamas-county": {"lots": 1, "held": 1}}
    assert "the last home's end" in words and "A private lane that serves 5 lots runs along the side of the lot" in words
    assert "zdo.202.definitions.txt#L469" in words


def test_clackamas_county_counts_a_way_to_one_home_over_somebody_elses_land():
    # ZDO 202: a road is a way to "one or more lots", and a home's drive on its own land is its driveway.
    assert _with(_beside(lots=1, own=False))[0] == "yellow" and _with(_beside(lots=1, own=True))[0] == "green"
    assert _with(_beside(lots=1, own=False), place=WASHCO)[0] == "green"


def test_a_plan_with_home_1s_door_on_the_street_end_is_counted_for_its_lane_too():
    """4546 NE 47th Ave: held as it should be, and left out of the count and of the one-house list."""
    door = {"end_door": STREET_END}
    rules = dataclasses.replace(HELD, side_door_only=w.HOLD)
    colour, _, said = _with(_beside(lots=5), rules=rules, **door)
    assert colour == "yellow" and said["lanes"] == {"clackamas-county": {"lots": 1, "held": 1}}
    colour, _, said = _with(_beside(lots=1), rules=rules, **door)
    assert colour == "green" and said["one_house_lanes"] == {"clackamas-county": ["A  -1"]}


def test_a_drive_to_one_house_is_no_street_and_the_lot_is_listed_until_steph_says_it_is():
    colour, words, said = _with(_beside(lots=1))
    assert (colour, words) == ("green", "") and said["one_house_lanes"] == {"clackamas-county": ["A  -1"]} and not said["lanes"]
    one = dataclasses.replace(HELD, lanes={k: dataclasses.replace(v, from_lots=1) for k, v in HELD.lanes.items()})
    assert _with(_beside(lots=1), rules=one)[0] == "yellow"
    # A lane with a name, or drawn as a road, is more than one house's.
    assert _with(_beside(lots=1, name="Elm Lane"))[0] == _with(_beside(lots=1, **{"class": "residential"}))[0] == "yellow"
    # 219 NW Ebberts Ave, Hillsboro, beside NW Arch Lane: a named way is a street's own ground there too.
    assert _with(_beside(lots=3, name="Arch Lane"), place=("or/washington/hillsboro", "R-7"))[0] == "yellow"


@pytest.mark.parametrize(("place", "lots", "on", "colour"), [
    (PDX, 3, "lot", "green"), (PDX, 3, "tract", "yellow"), (PDX, 1, "tract", "green"),
    (WASHCO, 2, "lot", "yellow"), (WASHCO, 1, "lot", "green"),
    (("or/washington/hillsboro", "R-7"), 3, "lot", "green"), (("or/washington/hillsboro", "R-7"), 2, "tract", "yellow"),
    (("or/washington/beaverton", "RMB"), 2, "lot", "yellow"),
    (("or/washington/forest-grove", "R-5"), 2, "tract", "green"), (("or/washington/forest-grove", "R-5"), 3, "lot", "yellow"),
    (("or/washington/sherwood", "MDRH"), 9, "tract", "green"), (("or/clackamas/oregon-city", "R-6"), 9, "tract", "green"),
])
def test_each_place_says_which_private_lane_is_a_street(place, lots, on, colour):
    assert _with(_beside(lots=lots, on=on), place=place)[0] == colour


def test_a_lane_beside_home_1s_end_is_answered_by_the_side_door_building_and_never_picks_the_front():
    colour, words, _ = _with(_beside(WEST))
    assert colour == "green" and words.startswith("enough window for the code with a building change that is already approved")
    # A lane nearer the back wall than the street is the front: the doors stay where they were drawn.
    row = _row(place=CLACK, ring=[[10, 90], [90, 90], [90, 115], [10, 115], [10, 90]])
    lot = w.with_lanes(_lot(SOUTH), [_beside(NORTH)])
    (_, at), _ = w.posed(row, lot, HELD)
    assert at.street == ("front", "back")
    near = _lot(SOUTH, NORTH)
    assert w.posed(row, near, HELD)[0][0].fl != w.posed(row, lot, HELD)[0][0].fl


def test_far_end_windows_answer_a_private_lane_the_place_counts_as_a_street():
    lot = w.with_lanes(_lot(SOUTH), [_beside()])
    every = dataclasses.replace(HELD, approved=w.load_rules().approved)
    a = w.check(_row(place=CLACK), lot, every, DESIGNS, _flat(), _stands)
    assert a.state == "misses" and a.clears[0] == "far_end_ab" and a.cleared_by(every.approved)
    assert _with(_beside(), rules=every)[0] == "green" and _with(_beside())[0] == "yellow"


def test_a_lane_never_lowers_what_the_street_wall_owes():
    # Washington County asks 15 percent of the front street and 5 of another: a lane narrower than the street may be the front too.
    short = [100, 0, 100, 60]
    lot = w.with_lanes(
        _lot(SOUTH, lines=(SOUTH, short, [100, 60, 100, 120], NORTH, WEST)), [_beside(short)])
    (_, at), _ = w.posed(_row(place=WASHCO), lot, HELD)
    assert set(at.front_street) == {"front", "plumbing_end"}


def test_every_reading_is_asked_with_and_without_each_lane():
    lot = {**_lot(SOUTH), w.AGAIN: _lot(SOUTH, WEST)}
    got = w.readings(lot, [_beside(EAST), _beside(NORTH)])
    assert [len(some) for _, some in got] == [0, 0, 1, 1, 1, 1, 2, 2]
    # A line that is a street's already asks nothing new.
    assert len(w.readings(_lot(SOUTH, EAST), [_beside(EAST)])) == 1


def test_a_lane_read_off_older_lot_lines_is_counted_and_changes_nothing():
    colour, _, said = _with(_beside([140, 0, 140, 120]))
    assert colour == "green" and said["lanes_moved"] == ["A  -1"]


def test_a_plan_asked_about_by_itself_answers_for_its_lanes_as_the_assign_step_does(monkeypatch):
    """What another check asks before it moves a building (FOLLOWUPS 598): the lanes are found by lot number."""
    row, ask = _row(place=CLACK), lambda: w.judged(row, _lot(SOUTH), HELD, DESIGNS, _flat(), _stands)
    assert not w.holds(row, ask(), HELD)
    monkeypatch.setattr(w.side_lanes, "load", lambda: {"A  -1": [_beside(lots=5)]})
    assert w.holds(row, ask(), HELD)
    # Lanes read off lot lines that have moved since are nobody's.
    monkeypatch.setattr(w.side_lanes, "load", lambda: {"A  -1": [_beside([7, 7, 9, 9], lots=5)]})
    assert not w.holds(row, ask(), HELD)


def test_the_street_table_brings_the_lanes_of_the_file(tmp_path, monkeypatch):
    pd.DataFrame([_lot(SOUTH)]).to_parquet(tmp_path / w.LOTS)
    monkeypatch.setattr(w.side_lanes, "load", lambda: {"A  -1": [_beside()], "B": [_beside()]})
    assert w.street_table(tmp_path, ["A  -1"])["A  -1"][w.LANES] == [_beside()]
    assert w.streets_beside("A  -1 ", CLACK[0], HELD) == [_beside()] and w.streets_beside("A  -1", "or/multnomah/gresham", HELD) == []


@pytest.mark.parametrize("layer", list(HELD.lanes))
def test_every_place_quotes_its_own_words_for_a_street(layer):
    lane = HELD.lanes[layer]
    path, _, at = lane.cite.partition("#L")
    first, _, last = at.partition("-L")
    lines = (w.ROOT / path).read_text(encoding="utf-8", errors="replace").splitlines()
    text = _words(" ".join(lines[int(first) - 1:int(last or first)]))
    assert _words(lane.quote) and _words(lane.quote) in text


@pytest.mark.parametrize("change", [
    lambda d: d["lanes"].pop("or/washington/beaverton"),
    lambda d: d["lanes"]["or/washington/beaverton"].update(from_lots=0),
    lambda d: d["lanes"]["or/washington/beaverton"].update(ground="hill"),
    lambda d: d["lanes"]["or/washington/beaverton"].update(one_lot="any"),
])
def test_a_place_with_a_window_share_and_no_answer_on_lanes_stops_the_run(change, tmp_path):
    doc = yaml.safe_load(w.RULES.read_text(encoding="utf-8"))
    change(doc)
    (tmp_path / "r.yaml").write_text(yaml.safe_dump(doc), encoding="utf-8")
    with pytest.raises(ValueError, match="lanes"):
        w.load_rules(tmp_path / "r.yaml")


def _with_way(tlid, osm, rules=None, **row):
    lot = {**_lot(SOUTH), "TLID": tlid, w.LANES: [_beside(lots=5, osm=osm)]}
    got, _ = w.run(pd.DataFrame([{**_row(place=CLACK), "TLID": tlid, **row}]), {tlid: lot}, rules or HELD, DESIGNS, _flat(), _stands)
    return got["colour"][0]


def test_a_shops_own_drive_is_no_street_for_the_lot_it_was_read_beside_and_for_no_other(monkeypatch):
    # 8220 SE Cornwell Ave, beside the drive of the shops at 8864 SE 82nd Ave (FOLLOWUPS 627).
    assert _with_way("12E28BB12500", "1363166473") == "green"
    assert _with_way("12E28BB12500", "1") == _with_way("12E28BB99999", "1363166473") == "yellow"
    # A second look at the same lot, by itself, says the same.
    rows = [_beside(lots=5, osm="1363166473"), _beside(lots=5, osm="1")]
    monkeypatch.setattr(w.side_lanes, "load", lambda: {"12E28BB12500": rows, "B": rows})
    assert w.streets_beside("12E28BB12500", CLACK[0], HELD) == rows[1:] and w.streets_beside("B", CLACK[0], HELD) == rows


def test_every_way_let_off_is_still_beside_its_lot_and_its_place_says_so_in_its_own_words():
    doc, held = yaml.safe_load(w.RULES.read_text(encoding="utf-8"))["no_street"], w.side_lanes.load()
    for way, row in doc["ways"].items():
        if row.get("for") == "drive_spacing":
            assert not any(x["osm"] == way for tlid in row["lots"] for x in held.get(tlid, ()))
            assert any(m.osm == way for m in lane_mouths.load().all)
            continue
        for tlid in row["lots"]:
            beside = [x for x in held[tlid] if x["osm"] == way]
            assert beside and any(HELD.lanes[row["in"]].counts(x) for x in beside), (way, tlid)
    said = {r["id"] for r in yaml.safe_load((w.ROOT / "flats/config/rulings.yaml").read_text(encoding="utf-8"))}
    for text in (t for kinds in doc["texts"].values() for t in kinds.values()):
        if "ruling" in text:
            assert text["ruling"] in said
            continue
        path, _, at = text["cite"].partition("#L")
        first, _, last = at.partition("-L")
        lines = (w.ROOT / path).read_text(encoding="utf-8", errors="replace").splitlines()
        assert _words(text["quote"]) in _words(" ".join(lines[int(first) - 1:int(last or first)]))


@pytest.mark.parametrize("change", [
    lambda d: d["ways"]["461461615"].update(saw=" "),
    lambda d: d["ways"]["461461615"].update({"is": "alley"}),
    lambda d: d["ways"]["461461615"].update(lots=[]),
    lambda d: d["texts"]["or/washington/beaverton"]["parking_aisle"].pop("cite"),
])
def test_a_way_let_off_without_its_reason_stops_the_run(change, tmp_path):
    doc = yaml.safe_load(w.RULES.read_text(encoding="utf-8"))
    change(doc["no_street"])
    (tmp_path / "r.yaml").write_text(yaml.safe_dump(doc), encoding="utf-8")
    with pytest.raises(ValueError, match="no_street"):
        w.load_rules(tmp_path / "r.yaml")


# --- the words where an approved change fixes it ------------------------------------


def test_a_lot_an_approved_change_fixes_says_that_first_and_never_too_little_window():
    # False-green round 10: 31 of 50 GREEN pages said "too little window for the code".
    a = _ask(_lot(SOUTH, WEST), place=CLACK)
    assert w.said(a).startswith("too little window for the code on ")
    words = w.said(a, RULES.approved)
    assert words.startswith("enough window for the code with a building change that is already approved: the side-door building")
    assert "too little" not in words and "fixes it" not in words and "The standard drawing alone is short on " in words
    # One not approved, or not shown to work, is short as before.
    assert w.said(a, frozenset()).startswith("too little window")
    assert w.said(dataclasses.replace(a, swap=w.UNREAD), RULES.approved).startswith("too little window")
