"""Glass on every non-street wall, and no window within 3 ft of a side or rear
lot line (FOLLOWUPS 186; Steph 2026-11-12, rulings.yaml
2026-11-12-gresham-glass-each-facade).

Gresham 7.0420(I)(2) asks 5 percent clear glass of each facade that does not
face a street; ORSC Table R302.1 allows no opening in a wall under 3 ft from a
side or rear lot line. A plan whose end wall stands that close is moved where
the fit allows, else it is RED.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from shapely.geometry import box

from flats.encode.load import load_trusted
from flats.geom.edges import Edge, EdgeClass
from flats.ingest.wall_openings import RAY_REACH_FT, gap_ft, wall_opening_gap
from flats.score.flags import Colour
from flats.score.relief import NO_ZONING_RELIEF
from flats.score.screen import CHECK_FIELD, WALL_OPENINGS, WALL_OPENINGS_DRAWN, _MEASURED_FLAG
from flats.score.slack import Verdict
from flats.tests.test_round2_rulings import F, R, S, _edges, check, facts, rules, run

pytestmark = pytest.mark.unit

GRESHAM = "or/multnomah/gresham"
GLASS = {"facade_glass_other_pct": 5, "wall_opening_min_ft": 3}
#: Gresham 7.0420's opening list, as the corpus holds it (LDR-GB has no block).
ZONES_7_0420 = (
    "LDR-5", "LDR-7", "TR", "TLDR", "MDR-12", "MDR-24", "OFR", "LDR-PV", "MDR-PV", "HDR-PV",
    "VLDR-SW", "LDR-SW", "CMF", "CMU", "SC", "SC-RJ", "DCC", "DMU", "DTM", "DRL-1", "DRL-2",
)


def codes(result) -> set[str]:
    return {f.code for f in result.flags}


# --- the screen ---------------------------------------------------------------


def test_the_check_reads_the_glass_field_and_no_relief_reaches_it() -> None:
    # The threshold is the building code's distance, stated for every zone, so
    # a bind cites R302.1 and an unmeasured check is never "not encoded".
    assert CHECK_FIELD[WALL_OPENINGS] == "wall_opening_min_ft"
    assert _MEASURED_FLAG[WALL_OPENINGS_DRAWN] == "MEASURE-WALL-OPENINGS"
    assert WALL_OPENINGS in NO_ZONING_RELIEF


def test_an_end_wall_under_3_ft_from_a_side_line_is_red() -> None:
    lot = facts(wall_opening_gap_ft=1.18, wall_opening_tried=True)
    assert run(lot, rules()).colour is Colour.green
    got = run(lot, rules(**GLASS))
    assert check(got, WALL_OPENINGS).verdict is Verdict.fails
    assert got.colour is Colour.red


def test_a_wall_3_ft_off_the_line_may_have_windows() -> None:
    got = run(facts(wall_opening_gap_ft=3.0, wall_opening_tried=True), rules(**GLASS))
    assert check(got, WALL_OPENINGS).verdict is Verdict.passes
    assert got.colour is Colour.green


def test_tried_with_nothing_drawn_is_held_never_passed() -> None:
    got = run(facts(wall_opening_tried=True), rules(**GLASS))
    assert check(got, WALL_OPENINGS) is None
    assert "MEASURE-WALL-OPENINGS" in codes(got)
    assert got.colour is not Colour.green


def test_nobody_measuring_leaves_the_check_unrun() -> None:
    got = run(facts(), rules(**GLASS))
    assert check(got, WALL_OPENINGS) is None
    assert WALL_OPENINGS in got.unchecked
    assert "MEASURE-WALL-OPENINGS" not in codes(got)


def test_a_zone_asking_no_glass_still_holds_the_door_walls() -> None:
    # FOLLOWUPS 226: the pod's door walls carry doors in every zone, so ORSC
    # Table R302.1 (no opening under 3 ft, flats/provenance/docs/or/
    # orsc.2023.summary-of-amendments.txt#L35) is read with no glass rule too;
    # the bridge measures only the door walls there (door_wall_ft).
    near = run(facts(wall_opening_gap_ft=2.0, wall_opening_tried=True), rules(wall_opening_min_ft=3))
    assert check(near, WALL_OPENINGS).verdict is Verdict.fails
    assert near.colour is not Colour.green
    clear = run(facts(wall_opening_gap_ft=3.5, wall_opening_tried=True), rules(wall_opening_min_ft=3))
    assert check(clear, WALL_OPENINGS).verdict is Verdict.passes
    assert clear.colour is Colour.green


def test_a_zone_stating_no_distance_is_not_read() -> None:
    lot = facts(wall_opening_gap_ft=0.0, wall_opening_tried=True)
    got = run(lot, rules())
    assert check(got, WALL_OPENINGS) is None
    assert WALL_OPENINGS not in got.unchecked
    assert got.colour is Colour.green


# --- the measure --------------------------------------------------------------

LOT = [(0, 0, 100, 0, F), (100, 0, 100, 140, S), (100, 140, 0, 140, R), (0, 140, 0, 0, S)]


def _ring(geom) -> list[list[float]]:
    return [list(p) for p in geom.exterior.coords]


def test_an_end_wall_flush_with_a_side_line_measures_nought() -> None:
    edges = _edges(LOT, [0.0])
    assert gap_ft(_ring(box(0, 5, 80, 35)), edges.edges) == 0.0
    assert gap_ft(_ring(box(3, 5, 83, 35)), edges.edges) == 3.0
    # 1.18 ft off the right-hand line, the rel7 example's distance.
    assert gap_ft(_ring(box(18.82, 5, 98.82, 35)), edges.edges) == pytest.approx(1.18)


def test_a_wall_facing_the_street_is_not_measured_to_its_line() -> None:
    # At a zero front setback the front wall is on the street line: the code
    # measures it to the street's centre line.
    edges = _edges(LOT, [0.0])
    assert gap_ft(_ring(box(10, 0, 90, 30)), edges.edges) == 10.0


def test_a_line_square_to_the_wall_is_not_what_it_is_measured_to() -> None:
    # The side line runs on past the end of the back wall: the back wall's
    # rays never meet it, the end wall's do.
    edges = _edges(LOT, [0.0])
    assert gap_ft(_ring(box(10, 5, 90, 35)), edges.edges) == 10.0


def test_a_building_over_the_line_by_a_cell_reads_nought() -> None:
    edges = _edges(LOT, [0.0])
    assert gap_ft(_ring(box(-0.3, 5, 79.7, 35)), edges.edges) == 0.0


def test_an_alley_vouched_for_its_whole_length_is_a_public_way() -> None:
    def lot(cover):
        return (
            Edge(x1=0, y1=0, x2=100, y2=0, length_ft=100, bearing_deg=90.0, cls=EdgeClass.front),
            Edge(x1=100, y1=0, x2=100, y2=140, length_ft=140, bearing_deg=0.0, cls=EdgeClass.side,
                 alley=True, cover=cover),
            Edge(x1=100, y1=140, x2=0, y2=140, length_ft=100, bearing_deg=90.0, cls=EdgeClass.rear),
            Edge(x1=0, y1=140, x2=0, y2=0, length_ft=140, bearing_deg=0.0, cls=EdgeClass.side),
        )

    ring = _ring(box(19, 5, 99, 35))
    assert gap_ft(ring, lot("1111")) == 19.0
    assert gap_ft(ring, lot(None)) == 19.0
    # Partly a neighbour's line, or never measured: read as a neighbour's.
    assert gap_ft(ring, lot("1100")) == 1.0
    assert gap_ft(ring, lot("")) == 1.0


def test_a_through_lot_end_renamed_rear_is_still_a_street() -> None:
    through = [(0, 0, 100, 0, F), (100, 0, 100, 40, S), (100, 40, 0, 40, R), (0, 40, 0, 0, S)]
    edges = _edges(through, [0.0])
    ring = _ring(box(10, 8, 90, 38))
    assert gap_ft(ring, edges.edges) == 2.0
    street = Edge(x1=100, y1=40, x2=0, y2=40, length_ft=100, bearing_deg=90.0, cls=EdgeClass.front)
    assert gap_ft(ring, edges.edges, (street,)) == 10.0


def test_nothing_drawn_measures_nothing_and_far_walls_read_the_reach() -> None:
    edges = _edges(LOT, [0.0])
    s = SimpleNamespace(drawing={"fits": False}, lot=SimpleNamespace(edges=edges))
    assert wall_opening_gap(s) is None
    wide = [(0, 0, 400, 0, F), (400, 0, 400, 400, S), (400, 400, 0, 400, R), (0, 400, 0, 0, S)]
    assert gap_ft(_ring(box(160, 0, 240, 30)), _edges(wide, [0.0]).edges) == RAY_REACH_FT


# --- FOLLOWUPS 226: the door walls in every zone ---------------------------------

POD = SimpleNamespace(door_face="width", footprint=SimpleNamespace(width_ft=80.0, depth_ft=25.0))


def _plan(ring, rule_set, design=POD):
    return SimpleNamespace(
        drawing={"fits": True, "building": ring}, lot=SimpleNamespace(edges=_edges(LOT, [0.0])),
        rules=rule_set, design=design,
    )


def test_only_the_door_walls_are_measured_outside_the_glass_zones() -> None:
    from flats.ingest.wall_openings import door_wall_ft

    # End wall flush with the side line, back wall 10 ft off the rear line.
    flush_end = _ring(box(0, 105, 80, 130))
    no_glass = rules(wall_opening_min_ft=3)
    assert door_wall_ft(_plan(flush_end, no_glass)) == 80.0
    assert wall_opening_gap(_plan(flush_end, no_glass)) == 10.0
    # In a glass zone the end walls count too.
    assert door_wall_ft(_plan(flush_end, rules(**GLASS))) is None
    assert wall_opening_gap(_plan(flush_end, rules(**GLASS))) == 0.0
    # A design that does not say where its doors are: every wall.
    unstated = SimpleNamespace(door_face=None, footprint=POD.footprint)
    assert wall_opening_gap(_plan(flush_end, no_glass, unstated)) == 0.0
    # No drawn wall as long as the door face: every wall.
    assert gap_ft(flush_end, _edges(LOT, [0.0]).edges, door_ft=60.0) == 0.0


@pytest.mark.parametrize(("back_gap", "green"), [(2.0, False), (3.5, True)])
def test_a_back_wall_near_the_rear_line_reads_on_a_zone_with_no_glass_rule(back_gap, green) -> None:
    # The pod's back wall `back_gap` ft from the rear line (y = 140), its ends
    # well off the side lines, in a zone with no glass rule.
    ring = _ring(box(10, 140 - back_gap - 25, 90, 140 - back_gap))
    no_glass = rules(wall_opening_min_ft=3)
    gap = wall_opening_gap(_plan(ring, no_glass))
    assert gap == pytest.approx(back_gap)
    got = run(facts(wall_opening_gap_ft=gap, wall_opening_tried=True), no_glass)
    assert (got.colour is Colour.green) is green
    assert check(got, WALL_OPENINGS).verdict is (Verdict.passes if green else Verdict.fails)


# --- the encoding -------------------------------------------------------------


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


@pytest.mark.parametrize("zone", ZONES_7_0420)
def test_every_7_0420_zone_asks_glass_on_each_other_facade(corpus, zone) -> None:
    got = corpus.resolve(GRESHAM, zone)
    assert got.get("facade_glass_other_pct") == 5
    assert got.get("wall_opening_min_ft") == 3


@pytest.mark.parametrize("zone", ["RTC", "CC"])
def test_a_zone_off_the_7_0420_list_asks_none(corpus, zone) -> None:
    assert corpus.resolve(GRESHAM, zone).get("facade_glass_other_pct") is None


# --- FOLLOWUPS 187: the other places that put glass on a non-street wall ----------


def test_a_window_count_on_every_elevation_reads_the_same_as_a_share() -> None:
    lot = facts(wall_opening_gap_ft=1.18, wall_opening_tried=True)
    got = run(lot, rules(window_spacing_ft=15, wall_opening_min_ft=3))
    assert check(got, WALL_OPENINGS).verdict is Verdict.fails
    assert got.colour is Colour.red


@pytest.mark.parametrize("zone", ["DEM", "DCL", "CNTH", "CNTM", "CNRM"])
def test_gresham_downtown_and_civic_ask_it_of_the_townhouse_path_only(corpus, zone) -> None:
    # 4.1152 S9(b) and 4.1252 S13(b) sit under the Townhouse heading; the
    # one-lot quadplex is excepted (4.1102(C)) or NP (Table 4.1220(A)).
    assert corpus.resolve(GRESHAM, zone, ("unit_lots",)).get("facade_glass_other_pct") == 5
    assert corpus.resolve(GRESHAM, zone).get("facade_glass_other_pct") is None


BEAVERTON = "or/washington/beaverton"
#: BDC 10.25's Commercial and Multiple Use districts outside Downtown (70.05.15.7
#: exempts Downtown from 60.05) that allow the pod: OI-WS, C-WS and SC-E refuse
#: it and carry the use row alone.
BEAVERTON_C_MU = (
    "NS", "CS", "CC", "GC", "CM-CS", "CM-HDR", "RC-E", "TC-MU", "TC-HDR", "SC-MU", "SC-HDR",
    "SC-S",
)


@pytest.mark.parametrize("zone", BEAVERTON_C_MU)
def test_beaverton_commercial_and_multiple_use_zones_ask_30(corpus, zone) -> None:
    assert corpus.resolve(BEAVERTON, zone).get("facade_glass_other_pct") == 30


@pytest.mark.parametrize("zone", ["MR", "RMA"])
def test_beaverton_residential_zones_do_not(corpus, zone) -> None:
    assert corpus.resolve(BEAVERTON, zone).get("facade_glass_other_pct") is None


@pytest.mark.parametrize("zone", ["RC-BC", "RC-OT", "RC-MU", "RC-DT"])
def test_beaverton_downtown_asks_25_under_its_own_table(corpus, zone) -> None:
    # Downtown is exempt from 60.05 (70.05.15.7) but its own Table 70.20.10.4.A
    # S5.b/S6 glazes residential facades: 25 percent, the stricter of the two
    # rows (cards-wash, 2026-11-30).
    assert corpus.resolve(BEAVERTON, zone).get("facade_glass_other_pct") == 25


OREGON_CITY = "or/clackamas/oregon-city"


@pytest.mark.parametrize("zone", ["R-10", "R-8", "R-6", "R-5", "R-3.5", "R-2"])
def test_oregon_city_counts_windows_in_the_concept_plan_areas_only(corpus, zone) -> None:
    for area in ("oregon_city_south_end", "oregon_city_park_place"):
        assert corpus.resolve(OREGON_CITY, zone, (area,)).get("window_spacing_ft") == 15
    outside = corpus.resolve(OREGON_CITY, zone)
    assert outside.get("window_spacing_ft") is None
    # A variant, so a lot the boundary cuts is an open question, not outside.
    assert "oregon_city_south_end" in outside.levers


HILLSBORO = "or/washington/hillsboro"
SOUTH_HILLSBORO_ZONES = ("R-10", "R-8.5", "R-7", "R-6", "R-4.5", "MR-1", "MR-2", "MR-3", "MU-VTC")


@pytest.mark.parametrize("zone", SOUTH_HILLSBORO_ZONES)
def test_south_hillsboro_asks_8_of_each_side_inside_the_plan_district(corpus, zone) -> None:
    inside = corpus.resolve(HILLSBORO, zone, ("south_hillsboro_plan_district",))
    assert inside.get("facade_glass_other_pct") == 8
    assert corpus.resolve(HILLSBORO, zone).get("facade_glass_other_pct") is None


def test_the_south_hillsboro_area_is_the_city_plan_area_for_its_base_zones(corpus) -> None:
    from flats.geom.drawn import load_area
    from flats.rules.conditions import DRAWN_CONDITIONS

    assert "south_hillsboro_plan_district" in DRAWN_CONDITIONS
    (area,) = [
        a for a in corpus.layers[HILLSBORO].drawn_areas.values()
        if a.condition == "south_hillsboro_plan_district"
    ]
    assert set(area.zones) == set(SOUTH_HILLSBORO_ZONES)
    assert load_area(area.file).area > 0


def test_gladstone_asks_it_of_c2_in_the_town_center(corpus) -> None:
    inside = corpus.resolve("or/clackamas/gladstone", "C2", ("gladstone_town_center",))
    assert inside.get("facade_glass_other_pct") == 40
    outside = corpus.resolve("or/clackamas/gladstone", "C2")
    assert outside.get("facade_glass_other_pct") is None
    assert "gladstone_town_center" in outside.levers


def test_the_building_code_line_is_stated_for_every_zone(corpus) -> None:
    assert corpus.resolve("or/multnomah/portland", "R5").get("wall_opening_min_ft") == 3


# --- the bridge ---------------------------------------------------------------


def _screened(corpus, wide: float, deep: float, zone: str, *, through: bool = False):
    import shapely

    from flats.designs.model import load_catalog
    from flats.ingest.quadfit import lot_from_row, screen_lot
    from flats.score import relief, slack
    from flats.tests.test_fire import X0, Y0, bridge_row
    from flats.tests.test_quadfit_bridge import wide_streets

    edges = [
        [X0, Y0, X0 + wide, Y0, "F"],
        [X0 + wide, Y0, X0 + wide, Y0 + deep, "S"],
        [X0 + wide, Y0 + deep, X0, Y0 + deep, "F" if through else "R"],
        [X0, Y0 + deep, X0, Y0, "S"],
    ]
    whole = shapely.to_wkb(box(X0, Y0, X0 + wide, Y0 + deep))
    extra = {"front_bearings_json": "[0.0, 180.0]"} if through else {}
    row = bridge_row(
        TLID="1S3E99AA  -99999", jurisdiction="gresham", zone=zone, area_sqft=wide * deep,
        lot_depth_ft=deep, frontage_ft=wide * (2 if through else 1), lot_width_ft=wide,
        edges_json=json.dumps(edges), **extra,
        wkb=whole, lot_wkb=whole,
        # 2026-11-13 (drive-spacing, FOLLOWUPS 178): this city now holds a
        # driveway-spacing rule; the lot's frontage is read clear, as it would be
        # mid-block on a local street. These tests are not about spacing.
        driveway_spacing="clear",
        # rel15 pack (2026-11-29): Gresham now makes a lot dedicate right-of-way
        # (pws-gw); the street line is measured wide so no strip is taken. These
        # tests are not about dedication.
        road_widths_json=wide_streets(edges),
    )
    lot = lot_from_row(row, corpus.layers)
    (s,) = screen_lot(
        # 2026-11-12 (rel8): the screened design, not pod80x30 by name -- pod80x25@3
        # (flats/pod-80x25) archived 80x30; these tests are about the end wall.
        lot, load_catalog().active(), rules=corpus, policy=slack.load_policy(),
        relief=relief.load_policy(), step_deg=30.0,
    )
    return s


def test_the_bridge_moves_the_pod_off_the_side_line_where_the_lot_allows(corpus) -> None:
    # SC has no side setback: the drawing stands the pod in the street corner,
    # its end wall on the side line, and the lot is wide enough to slide it.
    s = _screened(corpus, 120.0, 160.0, "SC")
    assert s.facts.wall_opening_tried
    assert s.facts.wall_opening_gap_ft is not None and s.facts.wall_opening_gap_ft >= 3.0
    assert check(s.signed, WALL_OPENINGS).verdict is Verdict.passes
    # rel12 (2026-11-28): this Gresham fixture reads no neighbour across its lines, so
    # Gresham's 9.0111(A) 10 ft buffer (flats.geom.lot_line_buffer) holds the slid pod --
    # the only hold left; the wall openings no longer stand in the way.
    from flats.score.screen import CLOSER_LOOK_LOT_LINE_BUFFER

    assert s.signed.colour is Colour.green or (
        s.signed.colour is Colour.yellow
        and set(s.signed.reasons) <= {CLOSER_LOOK_LOT_LINE_BUFFER, "FACT_UNOBSERVED"}
    ), s.signed.reasons
    # rel18 round 4 (2026-12-08, lane state-gaps): Gresham SC is marked not residential
    # (OAR 660-046-0010(2)(b)), so the state's density relief stops and the local density
    # asks for net developable area, which nothing measures. That is the only unobserved
    # fact; the wall openings still pass.
    unobserved = {f.code for f in s.signed.flags if f.by == "FACT_UNOBSERVED"}
    assert unobserved <= {"FACT-NET-DEVELOPABLE-AREA"}, unobserved


def test_the_bridge_reads_red_where_no_placement_clears_3_ft(corpus) -> None:
    # 93 ft: the 80 ft pod and its 12 ft lane leave a foot to share.
    s = _screened(corpus, 93.0, 140.0, "SC")
    assert s.facts.wall_opening_gap_ft is not None and s.facts.wall_opening_gap_ft < 3.0
    assert WALL_OPENINGS in {c.check for c in s.signed.binds}
    assert s.signed.colour is Colour.red
    assert s.screening.colour is not Colour.green


# FOLLOWUPS 254 (2026-12-10): 1N3E31DC -09200 and -09300, NE Couch, Gresham SC --
# through lots about 100 ft wide and 205 ft deep, a street at each end. Both ends
# are fronts, so every placement's court stands in a front yard and the wall
# openings' search listed none: the pod stayed hugging a side line (0.42 ft) and
# read RED with 80 ft of slack. The search now tries the yard courts too; the
# court's own check holds the moved plan out of GREEN.
def test_a_through_lot_with_room_moves_the_pod_off_the_side_line(corpus) -> None:
    s = _screened(corpus, 100.0, 205.0, "SC", through=True)
    assert s.facts.wall_opening_tried
    assert s.facts.wall_opening_gap_ft is not None and s.facts.wall_opening_gap_ft >= 3.0
    assert check(s.signed, WALL_OPENINGS).verdict is Verdict.passes
    assert WALL_OPENINGS not in {c.check for c in s.signed.binds}
    assert s.signed.colour is Colour.yellow
    # The court stands in the far front yard: held, never passed.
    assert s.facts.court_front_yard
    assert "COURT_FRONT_YARD" in s.signed.reasons


def test_a_through_lot_too_narrow_to_keep_3_ft_stays_red(corpus) -> None:
    # 93 ft: the 80 ft pod and its 12 ft lane leave a foot; no placement clears.
    s = _screened(corpus, 93.0, 205.0, "SC", through=True)
    assert s.facts.wall_opening_gap_ft is not None and s.facts.wall_opening_gap_ft < 3.0
    assert WALL_OPENINGS in {c.check for c in s.signed.binds}
    assert s.signed.colour is Colour.red


def test_a_zone_off_the_list_keeps_its_corner_placement(corpus) -> None:
    # FOLLOWUPS 226: measured now, but on the door walls only -- the end wall
    # on the side line carries no opening here, and the placement stands. RED both
    # ways, the lot is shown as its townhouses (FOLLOWUPS 577): the apartment alone here.
    from flats.ingest import quadfit

    with quadfit.one_lot_alone():
        s = _screened(corpus, 93.0, 140.0, "RTC")
    assert s.facts.wall_opening_tried
    assert s.facts.wall_opening_gap_ft is not None and s.facts.wall_opening_gap_ft >= 3.0
    assert check(s.signed, WALL_OPENINGS).verdict is Verdict.passes
