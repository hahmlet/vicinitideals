"""The private lanes beside a lot that only OpenStreetMap shows (FOLLOWUPS 610;
:mod:`flats.ingest.side_lanes`)."""

from __future__ import annotations

import json

import pandas as pd
import pytest
from shapely.geometry import LineString, box

from flats.ingest import side_lanes as s
from flats.ingest import window_check as w

pytestmark = pytest.mark.unit

# Our lot, 100 x 120, on a street along y = 0. A 30 ft strip runs up its east side to homes behind.
OWN, STRIP = box(0, 0, 100, 120), box(100, 0, 130, 300)
BEHIND, FAR, EAST = box(0, 120, 100, 300), box(0, 300, 200, 420), box(130, 0, 230, 120)
STREET = [(-500.0, -20.0), (115.0, -20.0), (500.0, -20.0)]
SIDES = [[0, 0, 100, 0, "F"], [100, 0, 100, 120, "S"], [100, 120, 0, 120, "S"], [0, 120, 0, 0, "S"]]
UP = [(115.0, -20.0), (115.0, 200.0)]


def _lots(*more, strip=False):
    rows = [("OWN", OWN, True), ("STRIP", STRIP, strip), ("EAST", EAST, True), *more]
    return s.Lots([r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows], {"OWN", "EAST"})


def _ask(ways, lots, edges=SIDES):
    net = s.Lanes(ways, STREET)
    return s.beside(edges, lots.named["OWN"], net, range(len(ways)), lots)


def test_a_lane_up_the_side_is_found_with_the_homes_it_serves():
    # 15765 SE Ruby Dr: nothing in Metro's file, a paved road to the homes behind on the map.
    lots = _lots(("BEHIND", BEHIND, True), ("FAR", FAR, True))
    [got] = _ask([[*UP, (90.0, 200.0)], [(115.0, 200.0), (115.0, 310.0)]], lots)
    assert got["lines"] == [[100.0, 0.0, 100.0, 120.0]] and got["lots"] == 2
    assert got["on"] == s.TRACT and not got["own"]
    # The home across the lane that has the street too, and that no drive runs into, is not one of them.
    assert _ask([[*UP, (90.0, 200.0)]], lots)[0]["lots"] == 1


def test_a_house_on_its_own_strip_is_one_home_on_its_own_land():
    flag = box(100, 0, 130, 300).union(BEHIND)
    lots = s.Lots(["OWN", "FLAG"], [OWN, flag], [True, True], {"OWN"})
    [got] = _ask([[*UP, (50.0, 200.0)]], lots)
    assert (got["lots"], got["on"], got["own"]) == (1, s.LOT, True)


def test_a_shared_drive_on_built_lots_is_on_a_lot_ours_included_and_one_in_a_strip_is_not():
    # 3223 SE 118th Ave: the drive to the house behind runs on the lot itself, and Portland asks for a tract.
    next_door = box(100, 0, 200, 120)
    lots = s.Lots(["OWN", "NEXT", "BEHIND"], [OWN, next_door, BEHIND], [True] * 3, {"OWN", "NEXT"})
    drive = [(96.0, -20.0), (96.0, 100.0), (96.0, 200.0), (60.0, 200.0)]
    assert _ask([drive], lots)[0]["on"] == s.LOT
    # 12910 SE Harold St: drawn as far inside our line, and the strip it is on lies beside it.
    assert _ask([drive], _lots(("BEHIND", BEHIND, True)))[0]["on"] == s.TRACT
    # Half on us and half on the neighbour is on no strip either.
    halves = [(97.0, -20.0), (97.0, 60.0), (103.0, 60.0), (103.0, 200.0), (60.0, 200.0)]
    assert _ask([halves], lots)[0]["on"] == s.LOT


def test_our_own_use_of_the_lane_counts_and_a_clip_of_the_corner_does_not():
    lots = _lots(("BEHIND", BEHIND, True))
    into = [(115.0, 60.0), (60.0, 60.0)]
    assert _ask([[(115.0, -20.0), (115.0, 60.0), (115.0, 200.0), (90.0, 200.0)], into], lots)[0]["lots"] == 2
    assert _ask([[(115.0, -20.0), (115.0, 60.0), (115.0, 200.0), (90.0, 200.0)], [(115.0, 60.0), (96.0, 60.0)]], lots)[0]["lots"] == 1


def test_a_branch_to_one_home_off_the_way_in_to_others_is_one_homes():
    # The way in runs along y = 200 from a street in the west to three homes; ours is beside the spur alone.
    three = [(f"H{i}", box(200 + 60 * i, 210, 250 + 60 * i, 260), True) for i in range(3)]
    ways = [
        [(-300.0, 200.0), (115.0, 200.0), (400.0, 200.0)], [(115.0, 200.0), (115.0, 20.0)],
        *([(225.0 + 60 * i, 200.0), (225.0 + 60 * i, 230.0)] for i in range(3)),
    ]
    ways[0][1:1] = []
    lots = _lots(*three, strip=True)
    net = s.Lanes([[*ways[0][:2], *((225.0 + 60 * i, 200.0) for i in range(3)), ways[0][2]], *ways[1:]], [(-300.0, 200.0)])
    [got] = s.beside(SIDES, lots.named["OWN"], net, [1], lots)
    assert got["lots"] == 1


@pytest.mark.parametrize("ways", [
    [[(140.0, -20.0), (140.0, 200.0), (90.0, 200.0)]],  # past the strip, on the next lot
    [[(115.0, -20.0), (115.0, 15.0), (225.0, 15.0)]],  # leaves the line after 15 ft
    [[(60.0, -20.0), (60.0, 90.0)]],  # our own drive
])
def test_what_is_not_beside_the_line_is_left_alone(ways):
    lots = s.Lots(
        ["OWN", "STRIP", "EAST", "BEHIND"], [OWN, box(100, 0, 125, 300), box(125, 0, 230, 120), BEHIND],
        [True, False, True, True], {"OWN", "EAST"})
    got = _ask(ways, lots)
    assert not [r for r in got if r["lots"] > 1]


def test_two_strips_side_by_side_share_one_drive_that_runs_on_the_far_one():
    # 14640 SW 141st Ave: the drive to the two homes behind is drawn on the second strip off.
    near = box(100, 0, 115, 200).union(box(100, 120, 230, 200))
    far = box(115.01, 0, 130, 119.9).union(box(130, 100, 330, 119.9))
    lots = s.Lots(["OWN", "NEAR", "FAR"], [OWN, near, far], [True, True, True], {"OWN"})
    [got] = _ask([[(124.0, -20.0), (124.0, 110.0), (140.0, 150.0)], [(124.0, 110.0), (200.0, 110.0)]], lots)
    assert got["lots"] == 2


def test_an_empty_lot_the_lane_ends_on_is_served_and_condominiums_are_one_lot():
    lots = _lots(("BEHIND", BEHIND, False), ("FAR", FAR, True), ("FAR 2", FAR, True))
    [got] = _ask([[*UP, (90.0, 200.0)], [(115.0, 200.0), (115.0, 310.0)]], lots)
    assert got["lots"] == 2


def test_a_side_bent_a_little_is_one_side_and_a_corner_is_not():
    edges = [*SIDES[:1], [100, 0, 100, 20, "S"], [100, 20, 101, 60, "S"], [101, 60, 100, 120, "S"], *SIDES[2:]]
    assert [len(x) for x in s.sides(edges)] == [3, 1, 1]
    # No piece alone has 40 ft beside this lane, or a share of a long line; the side has.
    lots = _lots(("BEHIND", BEHIND, True), ("FAR", FAR, True))
    [got] = _ask([[*UP, (90.0, 200.0)], [(115.0, 200.0), (115.0, 310.0)]], lots, edges)
    assert len(got["lines"]) == 3


def test_the_files_line_is_found_on_the_lot_as_it_is_now():
    lane = {"lines": [[100, 0, 100, 120]]}
    assert s.matched([*SIDES[:1], [100.5, 0, 100.5, 70, "S"], [100.5, 70, 100.4, 120, "S"], *SIDES[2:]], lane) == [1, 2]
    assert s.matched([[x + 30 if isinstance(x, int) else x for x in e] for e in SIDES], lane) == []


def test_the_file_is_built_for_the_places_that_count_a_lane_and_on_the_ground_they_ask():
    s4 = pd.DataFrame([{"TLID": "OWN ", "jurisdiction": p, "edges_json": json.dumps(SIDES)} for p in ("a", "b", "c")])
    way = {"osm": "1", "name": "", "class": s.LANE}
    lanes = [{**way, "points": [*UP, (90.0, 200.0)]}, {**way, "points": [(115.0, 200.0), (115.0, 310.0)]}]
    roads = [{"osm": "2", "name": "Main St", "class": "residential", "points": STREET}]
    lots = _lots(("BEHIND", BEHIND, True), ("FAR", FAR, True), strip=True)
    got = s.build(s4, lots, lanes, roads, [LineString(STREET)], {"a": w.Lane(2), "b": w.Lane(2, s.TRACT)})
    assert [r["tlid"] for r in got] == ["OWN"]  # b asks ground of its own, c counts none
    assert got[0]["lanes"][0]["lots"] == 3 and "way" not in got[0]["lanes"][0]
    # A road the map names and Metro's file has nowhere near is a lane too, whatever it serves.
    road = {"osm": "3", "name": "Elm Ln", "class": "residential", "points": [*UP, (90.0, 200.0)]}
    [got] = s.build(s4[:1], _lots(("BEHIND", BEHIND, True)), [], [*roads, road], [LineString(STREET)], {"a": w.Lane(2)})
    assert got["lanes"][0]["lots"] == 1 and w.Lane(2).counts(got["lanes"][0])


def test_the_stored_file_reads_and_holds_the_lot_that_was_wrong():
    held = s.load()
    [ruby] = held["21E11DA03600"]  # 15765 SE Ruby Dr, false-green round 10
    assert ruby["lots"] >= 3 and ruby["on"] == s.LOT
    assert [x["lots"] for x in held["2S109BB02000"]] == [1, 1]  # 14165 SW 141st Ave: one house's drive
    assert all(t == t.rstrip() for t in held)


@pytest.mark.parametrize("row", [
    {"tlid": "A", "lanes": [{"lines": [], "lots": 2, "on": "lot"}]},
    {"tlid": "A", "lanes": [{"lines": [[0, 0, 1, 1]], "lots": 2, "on": "hill"}]},
])
def test_a_row_nobody_can_read_stops_the_run(row, tmp_path):
    (tmp_path / "f.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no lane this can read"):
        s.load(tmp_path / "f.jsonl")


def test_a_lot_table_place_is_named_off_its_rules_layer():
    assert s.jurisdiction("or/washington/_unincorporated") == "washington_unincorporated"
    assert s.jurisdiction("or/washington/forest-grove") == "forest_grove"
