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


def test_two_neighbours_one_drive_on_the_shared_line_serves_both():
    # 3800 NW Chemult Pl (1N225BA01300): half of the drive is on that lot, and it was the other house's own.
    lots = s.Lots(["OWN", "NEXT"], [OWN, box(100, 0, 200, 120)], [True, True], {"OWN", "NEXT"})
    def drive(x):
        return [[(115.0, -20.0), (x, 0.0), (x, 80.0), (140.0, 80.0)]]
    for x in (99.0, 101.5):
        [got] = _ask(drive(x), lots)
        assert (got["lots"], got["own"]) == (2, False)
    # Off the line, the neighbour's own drive is still one home's; so is one that only touches the line.
    for way in (drive(105.0), [[(115.0, -20.0), (101.0, 0.0), (101.0, 20.0), (106.0, 25.0), (106.0, 80.0), (140.0, 80.0)]]):
        [got] = _ask(way, lots)
        assert (got["lots"], got["own"]) == (1, True)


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
    [chemult] = held["1N225BA01300"]  # 3800 NW Chemult Pl: one drive, two garages (FOLLOWUPS 639)
    assert (chemult["lots"], chemult["own"]) == (2, False)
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


# --- a condominium's own drive (FOLLOWUPS 627) --------------------------------------

#: A condominium east of ours: its common ground with two units on it, and the drive up the ground's west side.
GROUND = box(100, 0, 230, 300).difference(box(140, 40, 180, 80)).difference(box(140, 120, 180, 160))
CONDO = [("1S2E  -70000", GROUND, False), ("1S2E  -70001", box(140, 40, 180, 80), True), ("1S2E  -70002", box(140, 120, 180, 160), True)]
DRIVE = [(115.0, -20.0), (115.0, 60.0), (115.0, 140.0), (145.0, 140.0)]
SPUR = [(115.0, 60.0), (145.0, 60.0)]


def _condo(ways, *more, rows=CONDO, reasons=(s.COMMON_GROUND, s.UNIT, s.UNIT), edges=SIDES, roads=()):
    rows = [("OWN", OWN, True), *rows, *more]
    condos = s.condominiums([r[0] for r in rows[1:4]], reasons)
    lots = s.Lots([r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows], {"OWN"}, condos)
    net = s.Lanes(ways, STREET)
    return s.beside(edges, lots.named["OWN"], net, range(len(ways)), lots, roads)


def test_a_condominiums_drive_on_its_common_ground_is_known_by_the_countys_numbers():
    [got] = _condo([DRIVE, SPUR])
    assert got["condo"] == "1S2E  -70000" and got["lots"] == 2 and got["on"] == s.TRACT


@pytest.mark.parametrize("case", ["no units", "not the ground", "a tract", "named", "another lot", "ours", "over a neighbour", "no way out"])
def test_any_other_drive_beside_a_lot_is_no_condominiums(case):
    ways, more, kw = [DRIVE, SPUR], [], {}
    if case == "no units":
        kw["reasons"] = (s.COMMON_GROUND, None, None)
    elif case == "not the ground":
        kw["reasons"] = (None, s.UNIT, s.UNIT)
    elif case == "a tract":  # platted as part of a land division: an ordinary number of its own under the drive
        kw["rows"] = [("1S2E  -70000", GROUND.difference(STRIP), False), *CONDO[1:]]
        more = [("1S2E  -04500", STRIP, False)]
    elif case == "named":
        kw["roads"] = {0, 1}
    elif case == "another lot":  # the house behind goes out by the same drive
        ways, more = [DRIVE, SPUR, [(115.0, 140.0), (115.0, 330.0)]], [("NORTH", box(0, 300, 230, 420), True)]
    elif case == "ours":
        ways = [DRIVE, SPUR, [(115.0, 60.0), (60.0, 60.0)]]
    elif case == "over a neighbour":  # it comes in from the east over somebody's land
        ways = [[(500.0, -20.0), (500.0, 140.0), (115.0, 140.0), (115.0, 20.0)], [(115.0, 60.0), (145.0, 60.0)]]
        more = [("EAST", box(230, 0, 600, 300), False)]
    elif case == "no way out":
        ways = [[(115.0, 10.0), *DRIVE[1:]], SPUR]
    got = _condo(ways, *more, **kw)
    assert got and all("condo" not in x for x in got)


def test_a_lane_that_may_be_a_street_is_kept_before_the_condominiums_drive_on_the_same_side():
    # A strip of its own lies between, with the way in to one home; the condominium's drive behind it has two units.
    strip, ground = box(100, 0, 112, 420), GROUND.difference(box(100, 0, 112, 420))
    ways = [[(106.0, -20.0), (106.0, 330.0), (60.0, 330.0)], [(120.0, -20.0), (120.0, 140.0), (145.0, 140.0)]]
    rows = [("1S2E  -70000", ground, False), *CONDO[1:]]
    [got] = _condo(ways, ("STRIP", strip, False), ("HOME", box(0, 300, 100, 420), True), rows=rows)
    assert "condo" not in got and got["way"] == 0


def test_only_the_countys_run_of_numbers_with_its_ground_and_a_unit_is_a_condominium():
    names = ["1S2E12BC  -70000", "1S2E12BC  -70001", "1S2E12BC  -80000", "1S2E12BC  -90001", "1S2E12BC  -00100", "11E25AA70000"]
    why = [s.COMMON_GROUND, s.UNIT, s.COMMON_GROUND, s.UNIT, None, s.COMMON_GROUND]
    assert s.condominiums(names, why) == {"1S2E12BC  -70000": "1S2E12BC  -70000", "1S2E12BC  -70001": "1S2E12BC  -70000"}


# --- the tax map's own access strips (FOLLOWUPS 644) --------------------------------------------

#: Two flag lots whose 12 ft strips run side by side up our east line.
FLAG_A = box(100, 0, 112, 200).union(box(0, 200, 112, 320))
FLAG_B = box(112, 0, 124, 200).union(box(112, 200, 220, 320))


def _strips(*rows, edges=SIDES, side=1, own="OWN"):
    rows = [(own, OWN, True), *rows]
    lots = s.Lots([r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows], {r[0] for r in rows if r[0] != "BACK"} - {"LEFT", "RIGHT"})
    return s.strips([edges[side]], lots.named[own], s.turn_of(edges), lots, {})


def test_two_built_flag_lots_strips_side_by_side_are_a_lane_the_street_map_misses():
    got = _strips(("A", FLAG_A, True), ("B", FLAG_B, True))
    assert (got["lots"], got["on"], got["osm"], got["of"]) == (2, s.LOT, s.STRIP + "A", ["A", "B"])
    assert got["lines"] == [[100, 0, 100, 120]]
    # Only the side they lie along: not the west line, nor the rear line their houses stand behind.
    assert _strips(("A", FLAG_A, True), ("B", FLAG_B, True), side=3) is None


@pytest.mark.parametrize("rows", [
    [("A", FLAG_A, True), ("B", FLAG_B, False)],  # 16025 Hunter Ave: one strip runs to empty land.
    [("A", FLAG_A, True)],  # A strip to one home is a drive.
    [("A", FLAG_A, True), ("B", box(112, 0, 220, 320), True)],  # Next to it a plain lot, not a strip.
    [("GAP", box(100, 0, 125, 120), True), ("A", FLAG_A.difference(box(100, 0, 125, 120)), True)],
])
def test_a_strip_to_one_home_or_to_empty_land_is_no_lane(rows):
    assert _strips(*rows) is None


def test_a_thin_tract_to_two_homes_with_no_street_of_their_own_is_a_lane():
    tract = ("TRACT", box(100, 0, 115, 300), False)
    homes = [("LEFT", box(0, 125, 100, 300), True), ("RIGHT", box(115, 125, 220, 300), True)]
    got = _strips(tract, *homes)
    assert (got["lots"], got["on"], got["of"]) == (2, s.TRACT, ["LEFT", "RIGHT"])
    assert _strips(tract, homes[0]) is None
    assert _strips(tract, homes[0], (homes[1][0], homes[1][1], False)) is None


#: Built lots either side of a strip up our east line, and behind us, all without a street.
NEXT = ("RIGHT", box(103, -5, 220, 300), True)
REAR = ("LEFT", box(0, 125, 100, 300), True)


def test_a_sliver_between_our_line_and_the_next_house_is_no_lane():
    """16320 SE Stephens St (1S3E06CB  -10601): 3 ft of hedge that two houses lie on was counted a street."""
    sliver = ("SLIVER", box(100, 0, 103, 300), False)
    assert _strips(sliver, NEXT, REAR) is None
    # With the street, or another strip, right behind it a lane may run there: kept.
    beside = ("RIGHT", box(103, 125, 220, 300), True)
    assert _strips(sliver, beside, REAR)["on"] == s.TRACT
    # A lane's width for part of our line is a lane's ground.
    turnout = ("SLIVER", box(100, 0, 103, 300).union(box(100, 60, 115, 100)), False)
    assert _strips(turnout, ("RIGHT", NEXT[1].difference(turnout[1]), True), REAR)["lots"] == 2


@pytest.mark.parametrize("ft", [9.9, 12.0, 15.0, 20.0])
def test_a_strip_a_car_can_drive_is_kept(ft):
    strip = ("STRIP", box(100, 0, 100 + ft, 300), False)
    assert _strips(strip, ("RIGHT", box(100 + ft, -5, 220, 300), True), REAR)["lots"] == 2


def test_a_condominiums_common_ground_carries_its_number_as_its_drive_does():
    """7326 SE Henderson St (1S2E20AC  -06000): the planted side yard of the flats next door was a lane."""
    ground = box(100, 0, 118, 300)
    homes = [("1S2E  -70001", box(118, 0, 220, 140), True), ("1S2E  -70002", box(118, 150, 220, 300), True)]
    rows = [("OWN", OWN, True), ("1S2E  -70000", ground, False), *homes]
    why = {"1S2E  -70000": s.COMMON_GROUND, "1S2E  -70001": s.UNIT, "1S2E  -70002": s.UNIT}
    names = [r[0] for r in rows]
    lots = s.Lots(names, [r[1] for r in rows], [r[2] for r in rows], {"OWN"}, s.condominiums(names, [why.get(n) for n in names]))
    got = s.strips([SIDES[1]], 0, s.turn_of(SIDES), lots, {})
    assert got["condo"] == "1S2E  -70000" and got["lots"] == 2
    portland = w.load_rules().lanes["or/multnomah/portland"]
    assert portland.condo_drive and not portland.counts(got)
    assert w.Lane(2).counts(got)  # A place with no such ruling counts it still.


def test_the_lots_own_strip_is_no_street_beside_it():
    own = box(88, 0, 100, 200).union(box(0, 200, 100, 320))
    edges = [[88, 0, 100, 0, "F"], [100, 0, 100, 320, "S"], [100, 320, 0, 320, "R"], [0, 320, 0, 200, "S"], [0, 200, 88, 200, "S"], [88, 200, 88, 0, "S"]]
    rows = [("OWN", own, True), ("A", box(100, 0, 112, 330).union(box(100, 330, 200, 450)), True), ("B", box(76, 0, 88, 190).union(box(0, 100, 76, 190)), True)]
    lots = s.Lots([r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows], {"OWN", "A", "B"})
    assert s.strips([edges[5]], 0, s.turn_of(edges), lots, {}) is None


def test_the_central_point_strips_are_in_the_file():
    for tlid, first in (("32E07BB00400", "32E07BB00300"), ("32E07AC11400", "32E07AC11401")):
        assert s.STRIP + first in {x["osm"] for x in s.load()[tlid]}


#: FOLLOWUPS 663: GREEN lots lost to a strip with no lane on it, each read on the photo.
NO_LANE = [
    ("1S2E20AC  -06000", "portland"), ("1S3E06CB  -10601", "portland"), ("1N2E19DD  -01500", "portland"),
    ("1N2E19DA  -06700", "portland"), ("1S2E12CB  -06200", "portland"), ("1N2E31DC  -17400", "portland"),
    ("1N2E17CD  -00100", "portland"), ("22E17BD00400", "gladstone"), ("22E17BD00300", "gladstone"),
    ("1N234DB04200", "hillsboro"), ("1N128CD03100", "washington_unincorporated"),
]


@pytest.mark.parametrize(("tlid", "place"), NO_LANE)
def test_a_strip_with_no_lane_on_it_is_no_street(tlid, place):
    from flats.ingest import lane_streets as ls

    lane = {s.jurisdiction(k): v for k, v in ls.listed().items()}[place]
    assert not [x for x in s.load()[tlid] if x["osm"].startswith(s.STRIP) and lane.counts(x)] if tlid in s.load() else True
    assert tlid not in ls.load()
