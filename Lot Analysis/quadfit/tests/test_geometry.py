"""Synthetic-lot tests for the quadfit geometry stages (s2/s4/s5/s6)."""

from __future__ import annotations

import json
import math

import pytest

pytest.importorskip("shapely")
pytest.importorskip("numpy")

import numpy as np  # noqa: E402
import shapely  # noqa: E402
from shapely import affinity  # noqa: E402
from shapely.geometry import LineString, Polygon  # noqa: E402
from shapely.strtree import STRtree  # noqa: E402

pytestmark = pytest.mark.unit

STREET_THRESHOLD = 50.0
SIMPLIFY_TOL = 1.5


def _classify(lot, streets):
    from s4_edges import classify_lot

    geoms = np.array(streets, dtype=object)
    return classify_lot(lot, STRtree(geoms), geoms, STREET_THRESHOLD, SIMPLIFY_TOL)


def _square_lot():
    """100x100 lot with a street 30 ft south of its front (south) edge."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    street = LineString([(-60, -30), (160, -30)])
    return lot, [street]


def _fit_setup(res=0.5, widths=(12.0, 90.0, 0.5)):
    import s6_fit

    lo, hi, step = widths
    grid = [round(lo + i * step, 4) for i in range(int((hi - lo) / step) + 1)]
    cfg = {
        "res": res,
        "width_cells": [round(w / res) for w in grid],
        "footprints": [("25x25", 25.0, 25.0), ("18x32", 18.0, 32.0), ("90x90", 90.0, 90.0)],
    }
    s6_fit._init_worker(cfg)
    return s6_fit, grid


# ---------------------------------------------------------------------------
# s4 — edge classification
# ---------------------------------------------------------------------------


def test_square_lot_tier_a_and_edge_classes():
    lot, streets = _square_lot()
    r = _classify(lot, streets)
    assert r["tier"] == "A"
    assert len(r["front_bearings"]) == 1
    assert abs(r["front_bearings"][0] % 180.0) < 1.0
    classes = {cls for *_xy, cls in r["edges"]}
    assert classes == {"F", "R", "S"}
    fronts = [e for e in r["edges"] if e[4] == "F"]
    assert len(fronts) == 1
    assert r["frontage_ft"] == pytest.approx(100, abs=1)


def test_corner_lot_tier_b_two_bearings():
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    streets = [LineString([(-60, -30), (160, -30)]),  # south
               LineString([(130, -60), (130, 160)])]  # east
    r = _classify(lot, streets)
    assert r["tier"] == "B"
    assert len(r["front_bearings"]) == 2
    deltas = sorted(abs(b % 90) for b in r["front_bearings"])
    assert deltas[0] < 1 and deltas[1] < 1


def test_flag_lot_tier_c():
    # 80x80 body + 12 ft wide x 60 ft long pole down to the street.
    lot = Polygon([
        (0, 60), (34, 60), (34, 0), (46, 0), (46, 60), (80, 60), (80, 140), (0, 140)
    ])
    streets = [LineString([(-60, -30), (160, -30)])]
    r = _classify(lot, streets)
    assert r["tier"] == "C"


def test_a_flag_lot_says_why_it_is_tier_c():
    lot = Polygon([
        (0, 60), (34, 60), (34, 0), (46, 0), (46, 60), (80, 60), (80, 140), (0, 140)
    ])
    r = _classify(lot, [LineString([(-60, -30), (160, -30)])])
    assert r["tier"] == "C" and "concave outline" in r["tier_why"]
    square, streets = _square_lot()
    assert _classify(square, streets)["tier_why"] == ""


def _rounded_block(radius=40.0, chords=12):
    """A 200 x 150 ft block, a street on all four sides, each corner rounded
    on ``radius`` and drawn as ``chords`` chords -- the curb return the
    county digitises as a fan of short segments."""
    pts = []
    for cx, cy, a0 in ((200 - radius, radius, -90), (200 - radius, 150 - radius, 0),
                       (radius, 150 - radius, 90), (radius, radius, 180)):
        for i in range(chords + 1):
            a = math.radians(a0 + 90.0 * i / chords)
            pts.append((cx + radius * math.cos(a), cy + radius * math.sin(a)))
    streets = [LineString([(-60, -30), (260, -30)]), LineString([(230, -60), (230, 210)]),
               LineString([(-60, 180), (260, 180)]), LineString([(-30, -60), (-30, 210)])]
    return Polygon(pts), streets


def test_rounded_corners_drawn_as_many_chords_read_as_four_lot_lines():
    """holds-outlines (2026-12-05): a lot is tier C past `MAX_EDGES_REGULAR`
    SEGMENTS, and a curb return digitised as a fan of chords is a dozen of
    them where a person sees a rounded corner. Read as lot lines the block
    has four, the segments' street directions are the lines', and it keeps
    tier B -- two street directions -- with no reason to be held."""
    from s4_edges import MAX_EDGES_REGULAR, read_as_lines

    lot, streets = _rounded_block()
    r = _classify(lot, streets)
    assert len(r["edges"]) > MAX_EDGES_REGULAR
    assert r["tier"] == "B" and r["tier_why"] == ""
    reads, why, lines = read_as_lines(r["edges"])
    assert reads and lines == 4, why


def test_twelve_real_lot_lines_stay_tier_c_and_say_so():
    """A dodecagon is twelve lot lines however it is read: still tier C, the
    reason on record."""
    pts = [(100 + 70 * math.cos(math.radians(15 + 30 * i)),
            100 + 70 * math.sin(math.radians(15 + 30 * i))) for i in range(12)]
    r = _classify(Polygon(pts), [LineString([(-60, 0), (260, 0)])])
    assert r["tier"] == "C"
    assert r["tier_why"] == "12 boundary segments: 12 lot lines, more than 10"


def test_a_line_the_segments_class_two_ways_is_not_read():
    """Nothing is reclassed: where one lot line's ordinary segments carry a
    class its chord does not give it, the lot is not read."""
    from s4_edges import read_as_lines

    # A 100 x 150 lot on a street to the south; its east side line drawn as
    # three segments, the middle one wrongly classed rear.
    classed = [
        [0, 0, 100, 0, "F"],
        [100, 0, 100, 50, "S"],
        [100, 50, 100.5, 100, "R"],
        [100.5, 100, 100, 150, "S"],
        [100, 150, 0, 150, "R"],
        [0, 150, 0, 0, "S"],
    ]
    reads, why, lines = read_as_lines(classed)
    assert not reads and lines == 4
    assert why == "its segments class a lot line differently from the line"
    fixed = [c[:4] + ["S" if c[4] == "R" and c[1] == 50 else c[4]] for c in classed]
    assert read_as_lines(fixed)[0]


def test_a_rear_line_too_close_to_call_is_not_read():
    """A line within `READ_MARGIN_DEG` of the rear/side cut-off is neither."""
    from s4_edges import read_as_lines

    tilt = math.radians(31.0)
    classed = [
        [0, 0, 100, 0, "F"],
        [100, 0, 100, 150, "S"],
        [100, 150, 100 - 100 * math.cos(tilt), 150 + 100 * math.sin(tilt), "S"],
        [100 - 100 * math.cos(tilt), 150 + 100 * math.sin(tilt), 0, 0, "S"],
    ]
    reads, why, _lines = read_as_lines(classed)
    assert not reads and why == "a lot line too close to call rear or side"


def test_a_lot_whose_back_reads_only_as_sides_is_not_read():
    """A peaked back (two lines 45 degrees off the street) leaves no rear
    line, so per-line strips would set no rear setback: the lot stays C."""
    from s4_edges import read_as_lines

    classed = [
        [0, 0, 100, 0, "F"],
        [100, 0, 100, 100, "S"],
        [100, 100, 50, 150, "S"],
        [50, 150, 0, 100, "S"],
        [0, 100, 0, 0, "S"],
    ]
    reads, why, _lines = read_as_lines(classed)
    assert not reads and why == "no rear lot line"
    squared = classed[:2] + [[100, 100, 0, 100, "R"], classed[4]]
    assert read_as_lines(squared)[0]


def test_a_lot_read_as_lines_is_read_again_without_its_dropped_streets():
    """`without_streets` keeps a lot `read_as_lines` let out of tier C only
    where the lines still read on the classes the streets left give it."""
    from s4_edges import read_as_lines, without_streets

    lot, streets = _rounded_block()
    r = _classify(lot, streets)
    south = {i for i, e in enumerate(r["edges"]) if e[4] == "F" and max(e[1], e[3]) < 1.0}
    keep_south = {i for i, e in enumerate(r["edges"]) if e[4] == "F"} - south
    alt = without_streets(r, keep_south)
    assert alt["tier"] in ("A", "C")
    assert (alt["tier"] == "A") == read_as_lines(alt["edges"])[0]
    if alt["tier"] == "C":
        assert alt["tier_why"].endswith(read_as_lines(alt["edges"])[1])


def test_landlocked_tier_d():
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    streets = [LineString([(-60, -500), (160, -500)])]
    r = _classify(lot, streets)
    assert r["tier"] == "D"


def _bulb_lot(radius=45.0):
    """A wedge on a cul-de-sac bulb of ``radius`` about the origin: four
    chords of arc from 250 to 330 degrees, the body 100 ft outward."""
    angs = [math.radians(250 + 20 * k) for k in range(5)]
    arc = [(radius * math.cos(a), radius * math.sin(a)) for a in angs]
    far = radius + 100.0
    return Polygon(arc + [(far * math.cos(angs[-1]), far * math.sin(angs[-1])),
                          (far * math.cos(angs[0]), far * math.sin(angs[0]))])


def _fronts_bulb(lot, streets):
    from shapely.strtree import STRtree

    from s4_edges import dead_ends, fronts_cul_de_sac

    r = _classify(lot, streets)
    ends = dead_ends(streets)
    return fronts_cul_de_sac(r["edges"], STRtree(ends) if ends else None, ends), r


def test_a_lot_on_a_bulb_fronts_a_cul_de_sac_only_where_the_street_ends_in_it():
    """Both halves of Happy Valley's definition. The lot line on "the outer
    radius of a curve" is the same four chords in both cases; what differs
    is the street. A centreline that runs into the bulb and stops is "a
    street ... permanently terminated and provided with a vehicular
    turnaround", and the lot fronts a cul-de-sac. The same centreline
    carried on through -- a knuckle in a winding street, surveyed at the
    same radius, its ends 300 ft away -- is not.
    """
    lot = _bulb_lot()
    on_bulb, r = _fronts_bulb(lot, [LineString([(0, 300), (0, 0)])])
    assert sum(e[4] == "F" for e in r["edges"]) == 4
    assert on_bulb is True

    knuckle, r = _fronts_bulb(lot, [LineString([(0, 300), (0, 0), (-300, 0)])])
    assert sum(e[4] == "F" for e in r["edges"]) == 4, "the same four chords"
    assert knuckle is False


def _classify_with_alleys(lot, streets, alleys):
    from s4_edges import classify_lot

    sg = np.array(streets, dtype=object)
    ag = np.array(alleys, dtype=object)
    return classify_lot(
        lot, STRtree(sg), sg, STREET_THRESHOLD, SIMPLIFY_TOL,
        alley_tree=STRtree(ag), alley_geoms=ag,
    )


def _lot_with_an_alley_behind():
    """100x100, street 30 ft south of the front edge, alley 10 ft north of the
    back one -- the ordinary Portland block."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    street = LineString([(-60, -30), (160, -30)])
    alley = LineString([(-60, 110), (160, 110)])
    return lot, [street], [alley]


def test_an_alley_behind_the_lot_is_the_rear_lot_line_not_a_second_front():
    """Portland 33.910: "Street lot line does not include lot lines that abut
    an alley." Gresham 3.0100 and Oregon City 17.04.1000: "A lot line abutting
    an alley is a rear lot line."

    Until 2026-09-11 the alley was in the street file s4 classified against
    and nothing told it apart, so the line along it was ``F``: it was summed
    into the street frontage, it took the front setback, and it was a
    candidate front lot line. Told apart, it is class ``A`` and none of those.
    """
    lot, streets, alleys = _lot_with_an_alley_behind()
    r = _classify_with_alleys(lot, streets, alleys)
    assert r["tier"] == "A", "one street, one frontage direction"
    assert len(r["front_bearings"]) == 1
    classes = [cls for *_xy, cls in r["edges"]]
    assert classes.count("F") == 1 and classes.count("A") == 1
    assert "R" not in classes, "the alley line IS the rear; nothing else is"
    assert r["frontage_ft"] == pytest.approx(100, abs=1), "the street's length only"


def test_where_the_code_says_an_alley_is_a_street_it_is_read_as_one():
    """Clackamas County ZDO 202 ("STREET: See ROAD") and Fairview 19.13
    ("Alley means a narrow street") say the opposite of the other eleven, and
    those two are run against the whole file: the alley is a street edge with
    everything that follows. The same parcel, the other reading."""
    lot, streets, alleys = _lot_with_an_alley_behind()
    r = _classify(lot, streets + alleys)
    classes = [cls for *_xy, cls in r["edges"]]
    assert classes.count("F") == 2 and "A" not in classes
    assert r["frontage_ft"] == pytest.approx(200, abs=1)


def test_a_lot_whose_only_public_way_is_an_alley_keeps_it_as_frontage():
    """Demoting the alley on a lot with nothing else would turn a lot on a
    public way into a landlocked one. Portland 33.910: "Where primary access
    is not possible, the alley may provide primary vehicle access." So it is
    read as it was before alleys were told apart."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    far_street = LineString([(-60, -500), (160, -500)])
    alley = LineString([(-60, 110), (160, 110)])
    r = _classify_with_alleys(lot, [far_street], [alley])
    assert r["tier"] == "A"
    classes = [cls for *_xy, cls in r["edges"]]
    assert classes.count("F") == 1 and "A" not in classes
    assert r["frontage_ft"] == pytest.approx(100, abs=1)


def _classify_with_fabric(lot, streets, alleys, lots, rows=()):
    """s4 as it runs since 2026-09-13: the alley centrelines AND the taxlot
    fabric -- this lot, its neighbours (``lots``) and the right-of-way
    polygons (``rows``), which are not private land."""
    from s4_edges import classify_lot

    sg = np.array(streets, dtype=object)
    ag = np.array(alleys, dtype=object)
    lg = np.array([lot, *lots, *rows], dtype=object)
    private = np.array([True] * (1 + len(lots)) + [False] * len(rows))
    return classify_lot(
        lot, STRtree(sg), sg, STREET_THRESHOLD, SIMPLIFY_TOL,
        alley_tree=STRtree(ag), alley_geoms=ag,
        lot_tree=STRtree(lg), lot_geoms=lg, lot_private=private,
    )


def test_the_alleys_width_is_the_gap_to_the_lot_across_it():
    """The alley is the gap in the taxlot fabric between this lot and the
    first private lot beyond, with the centreline inside it. A neighbour
    whose front line is 14 ft behind a 100 x 100 lot's rear line, the
    centreline 7 ft out: the edge is class A and `alley_width_ft` is 14 --
    the typical Portland alley -- whether the file draws the right-of-way
    as a `-STR` polygon in the gap or as nothing at all (179 of Portland's
    alleys are drawn as nothing; the first run demoted every one)."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    street = LineString([(-60, -30), (160, -30)])
    alley = LineString([(-60, 107), (160, 107)])
    behind = shapely.box(0, 114, 100, 214)
    strip = shapely.box(-60, 100, 160, 114)
    for rows in ([], [strip]):
        r = _classify_with_fabric(lot, [street], [alley], [behind], rows)
        assert r["tier"] == "A"
        classes = [cls for *_xy, cls in r["edges"]]
        assert classes.count("A") == 1 and classes.count("F") == 1
        assert r["alley_width_ft"] == pytest.approx(14.0, abs=0.1)
        assert r["alley_edges_demoted"] == 0
    # The same lot the other way round in the file -- clockwise -- measures
    # the same: the ray is cast out of the lot whichever way the ring runs.
    r_cw = _classify_with_fabric(Polygon(list(lot.exterior.coords)[::-1]),
                                 [street], [alley], [behind])
    assert r_cw["alley_width_ft"] == pytest.approx(14.0, abs=0.1)
    # And a lot stacked on this one (a condo file, the same footprint twice)
    # is not the far side of anything.
    r_st = _classify_with_fabric(lot, [street], [alley], [lot, behind])
    assert r_st["alley_width_ft"] == pytest.approx(14.0, abs=0.1)


def test_an_alley_edge_with_a_neighbour_across_it_is_not_on_the_alley():
    """Fifty feet of centreline is not an alley. On the 2026-09-13 probe
    937 class-A edges abutted a neighbour's lot with an address, the alley
    running behind THAT lot, and 82 of them stood under a green that parked
    four cars in the neighbour's yard. With the fabric in hand the test is
    whether the alley lies across the edge: here the neighbour does, and
    the centreline runs 27 ft behind its front line, so the edge is the
    rear lot line it always was."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    street = LineString([(-60, -30), (160, -30)])
    alley = LineString([(-60, 127), (160, 127)])      # 27 ft out: within 50
    neighbour = shapely.box(0, 100, 100, 200)          # but directly across
    r = _classify_with_fabric(lot, [street], [alley], [neighbour])
    assert r["tier"] == "A"
    classes = [cls for *_xy, cls in r["edges"]]
    assert "A" not in classes and classes.count("R") == 1
    assert r["alley_width_ft"] is None
    assert r["alley_edges_demoted"] == 1
    # And a lot whose only public way was that centreline is landlocked,
    # not fronted on the alley behind the neighbour.
    far_street = LineString([(-60, -500), (160, -500)])
    r = _classify_with_fabric(lot, [far_street], [alley], [neighbour])
    assert r["tier"] == "D" and r["alley_edges_demoted"] == 1


def test_a_sliver_between_the_lot_and_the_alley_is_not_the_alley():
    """A 2 ft private sliver along the rear line, the alley behind it: the
    gap to the first private lot is 2 ft, which is no alley's width, and
    the centreline is 9 ft out, past the far side by more than the
    tolerance, so the gap is not the alley and the edge is not on it."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    street = LineString([(-60, -30), (160, -30)])
    alley = LineString([(-60, 109), (160, 109)])
    sliver = shapely.box(0, 100, 100, 102)
    behind = shapely.box(0, 116, 100, 216)
    r = _classify_with_fabric(lot, [street], [alley], [sliver, behind])
    classes = [cls for *_xy, cls in r["edges"]]
    assert "A" not in classes
    assert r["alley_width_ft"] is None and r["alley_edges_demoted"] == 1


def test_a_right_of_way_split_down_the_middle_is_one_alley():
    """Multnomah's `-STR` lots are one per quarter-section, and a section
    line can run down an alley's centre. The ray looks through both halves
    to the lot beyond, so a 7 + 7 alley measures 14, not 7."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    street = LineString([(-60, -30), (160, -30)])
    alley = LineString([(-60, 107), (160, 107)])
    halves = [shapely.box(-60, 100, 160, 107), shapely.box(-60, 107, 160, 114)]
    behind = shapely.box(0, 114, 100, 214)
    r = _classify_with_fabric(lot, [street], [alley], [behind], halves)
    assert r["alley_width_ft"] == pytest.approx(14.0, abs=0.1)


def test_a_lot_at_the_alleys_dead_end_is_not_on_it():
    """An alley that ends against a 50 ft rear line touches 14 ft of it.
    The midpoint's ray runs down the alley's length -- 80 ft with no lot
    across it, which is what the 145 chords over 40 ft on the probe were --
    and the rays either side of it start on the flanking neighbours' lot
    lines, a gap of nothing. None of five finds an alley; the lot parks
    nothing in anyone's yard."""
    lot = Polygon([(0, 0), (50, 0), (50, 100), (0, 100)])
    street = LineString([(-60, -30), (160, -30)])
    alley = LineString([(25, 100), (25, 300)])
    strip = shapely.box(18, 100, 32, 300)
    flanks = [shapely.box(-50, 100, 18, 200), shapely.box(32, 100, 100, 200)]
    r = _classify_with_fabric(lot, [street], [alley], flanks, [strip])
    classes = [cls for *_xy, cls in r["edges"]]
    assert "A" not in classes
    assert r["alley_width_ft"] is None and r["alley_edges_demoted"] == 1


def test_a_side_alley_opposite_the_midpoint_is_not_a_hole_in_the_alley():
    """A T: the alley behind the lot has another leaving it opposite the
    lot's midpoint. The midpoint's ray runs up that leg and finds no lot
    within 80 ft, which is not a width; the four rays either side find
    the lots across at 14 ft. Four of five is the alley. (The second run
    wanted the midpoint itself and demoted `1N1E13CB -09300`, a green on a
    10 ft alley, for the T behind it.)"""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    street = LineString([(-60, -30), (160, -30)])
    alleys = [LineString([(-60, 107), (160, 107)]), LineString([(50, 107), (50, 400)])]
    across = [shapely.box(-60, 114, 43, 214), shapely.box(57, 114, 160, 214)]
    r = _classify_with_fabric(lot, [street], alleys, across)
    classes = [cls for *_xy, cls in r["edges"]]
    assert classes.count("A") == 1
    assert r["alley_width_ft"] == pytest.approx(14.0, abs=0.1)
    assert r["alley_edges_demoted"] == 0


def test_a_centreline_drawn_short_of_its_right_of_way_is_still_the_alley():
    """RLIS draws a platted alley's centreline shorter than the strip the
    taxlot file holds for it: behind this 50 ft lot the strip runs on and
    the lot across is 16 ft out, but the centreline stops 10 ft before
    the lot's first corner. No ray crosses it; four of the five rays'
    bands along the alley reach it (`ALLEY_CL_ALONG_FT`), so the edge is
    on the alley and the width is 16. (The second run wanted the crossing
    and demoted 170 such lots, 52 of them greens.) Draw the centreline 30
    ft out instead -- inside the lot across, not in the gap -- and no band
    holds it: the strip is not this alley."""
    lot = Polygon([(0, 0), (50, 0), (50, 100), (0, 100)])
    street = LineString([(-60, -30), (160, -30)])
    strip = shapely.box(-300, 100, 300, 116)
    behind = shapely.box(-300, 116, 300, 216)
    short = LineString([(-300, 108), (-10, 108)])
    r = _classify_with_fabric(lot, [street], [short], [behind], [strip])
    classes = [cls for *_xy, cls in r["edges"]]
    assert classes.count("A") == 1
    assert r["alley_width_ft"] == pytest.approx(16.0, abs=0.1)
    elsewhere = LineString([(-300, 130), (300, 130)])
    r = _classify_with_fabric(lot, [street], [elsewhere], [behind], [strip])
    classes = [cls for *_xy, cls in r["edges"]]
    assert "A" not in classes and r["alley_edges_demoted"] == 1


def test_an_alley_along_the_freeway_is_measured_off_its_centreline():
    """Behind the lot a 16 ft strip, and beyond it the freeway: public land
    as far as the ray reaches, no private lot to measure to (72 Portland
    lots back onto I-5 this way, 17 onto the St. Johns rail cut). The lot
    line is on public land and the centreline crosses the ray 8 ft out,
    so the alley is 16 ft wide. Take the strip away -- the lot line on
    private land, the same centreline, nothing across for 80 ft -- and
    there is no alley to stand the centreline in for."""
    lot = Polygon([(0, 0), (50, 0), (50, 100), (0, 100)])
    street = LineString([(-60, -30), (160, -30)])
    alley = LineString([(-300, 108), (300, 108)])
    strip = shapely.box(-300, 100, 300, 116)
    freeway = shapely.box(-300, 116, 300, 400)
    r = _classify_with_fabric(lot, [street], [alley], [], [strip, freeway])
    classes = [cls for *_xy, cls in r["edges"]]
    assert classes.count("A") == 1
    assert r["alley_width_ft"] == pytest.approx(16.0, abs=0.1)
    r = _classify_with_fabric(lot, [street], [alley], [], [])
    classes = [cls for *_xy, cls in r["edges"]]
    assert "A" not in classes and r["alley_edges_demoted"] == 1


def test_an_eight_foot_strip_is_the_narrowest_alley():
    """`ALLEY_WIDTH_MIN_FT` is tested on the width as reported, to a tenth:
    a strip that measures 7.98 ft is an 8 ft alley (a block of eight in
    NE Portland), and one that measures 7.9 is not."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    street = LineString([(-60, -30), (160, -30)])
    alley = LineString([(-60, 104), (160, 104)])
    r = _classify_with_fabric(lot, [street], [alley], [shapely.box(0, 107.98, 100, 208)])
    assert r["alley_width_ft"] == pytest.approx(8.0, abs=0.01)
    r = _classify_with_fabric(lot, [street], [alley], [shapely.box(0, 107.9, 100, 208)])
    assert r["alley_width_ft"] is None and r["alley_edges_demoted"] == 1


def test_a_gap_too_wide_to_be_an_alley_is_not_one():
    """The far side 60 ft out with the centreline 7 ft out is a ray across
    the alley and on through the street beyond, not a 60 ft alley: past
    `ALLEY_WIDTH_MAX_FT` nothing is a width."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    street = LineString([(-60, -30), (160, -30)])
    alley = LineString([(-60, 107), (160, 107)])
    behind = shapely.box(0, 160, 100, 260)
    r = _classify_with_fabric(lot, [street], [alley], [behind])
    classes = [cls for *_xy, cls in r["edges"]]
    assert "A" not in classes
    assert r["alley_width_ft"] is None and r["alley_edges_demoted"] == 1


def test_the_cover_is_a_ray_every_five_feet_and_all_of_them_on_a_whole_alley():
    """`alley_cover` is parallel to `edges`: None off the alley, and on the
    alley edge one character per ray, 2.5 ft in from each corner and no
    more than 5 ft apart -- twenty on a 100 ft line, every one finding the
    14 ft alley behind the ordinary Portland lot."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    street = LineString([(-60, -30), (160, -30)])
    alley = LineString([(-60, 107), (160, 107)])
    behind = shapely.box(-60, 114, 160, 214)
    r = _classify_with_fabric(lot, [street], [alley], [behind])
    cover = dict(zip((e[4] for e in r["edges"]), r["alley_cover"]))
    assert cover["A"] == "1" * 20
    assert [c for c, e in zip(r["alley_cover"], r["edges"]) if e[4] != "A"] == [None] * 3
    # Without the fabric nothing measured the stretch, which is not a no.
    r = _classify_with_alleys(lot, [street], [alley])
    assert all(c is None for c in r["alley_cover"])


def test_a_stub_along_half_the_line_classes_it_A_and_the_cover_says_which_half():
    """FOLLOWUPS 3(c). The alley runs behind the western 55 ft of a 100 ft
    rear line and dead-ends there; the neighbour's lot is across the rest.
    Three of the five rays find it (10, 30 and 50 %), so the line is an
    alley line -- right for "a lot line abutting an alley" -- and only the
    cover says the eastern 45 ft face a fence."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    street = LineString([(-60, -30), (160, -30)])
    alley = LineString([(-60, 107), (55, 107)])
    strip = shapely.box(-60, 100, 55, 114)
    across = [shapely.box(-60, 114, 160, 214), shapely.box(55, 100, 160, 114)]
    r = _classify_with_fabric(lot, [street], [alley], across, [strip])
    (edge, cover), = [(e, c) for e, c in zip(r["edges"], r["alley_cover"]) if e[4] == "A"]
    assert r["alley_width_ft"] == pytest.approx(14.0, abs=0.1)
    # The ring runs east to west along the rear line (counter-clockwise).
    assert edge[0] > edge[2]
    assert cover == "0" * 9 + "1" * 11


def test_a_real_alley_that_turns_away_leaves_the_end_of_the_line_uncovered():
    """1N1E25DD -09400, NE Portland, at real coordinates (EPSG:2913, the
    2026-09-24 s4 fabric within 60 ft). The 18 ft alley runs west to east
    behind the lot and turns north about 8 ft short of its north-east corner,
    where the lot beside it begins; the north line classes A on three rays
    of five, and was screened as a side alley on run 33. Eighteen of the
    twenty rays find the alley and the last two, at the east end, do not.
    """
    import json
    from pathlib import Path

    d = json.loads((Path(__file__).parent / "fixtures" / "alley_turns_away_1N1E25DD_09400.json").read_text())
    from s4_edges import classify_lot

    lot = shapely.from_wkt(d["lot"])
    sg = np.array([shapely.from_wkt(w) for w in d["streets"]], dtype=object)
    ag = np.array([shapely.from_wkt(w) for w in d["alleys"]], dtype=object)
    lg = np.array([lot] + [shapely.from_wkt(f["wkt"]) for f in d["fabric"]], dtype=object)
    private = np.array([True] + [f["private"] for f in d["fabric"]])
    r = classify_lot(
        lot, STRtree(sg), sg, STREET_THRESHOLD, SIMPLIFY_TOL,
        alley_tree=STRtree(ag), alley_geoms=ag,
        lot_tree=STRtree(lg), lot_geoms=lg, lot_private=private,
    )
    assert sorted(e[4] for e in r["edges"]) == sorted(e[4] for e in d["edges"]), "s4's own classes"
    assert r["alley_width_ft"] == pytest.approx(d["width"], abs=0.1)
    ((edge, cover),) = [(e, c) for e, c in zip(r["edges"], r["alley_cover"]) if c is not None]
    west_to_east = cover if edge[0] < edge[2] else cover[::-1]
    assert west_to_east == "1" * 18 + "0" * 2


def test_a_real_rear_alley_that_stops_short_leaves_the_north_of_the_line_uncovered():
    """1S2E05AB -11900, Portland R5, at real coordinates (EPSG:2913, the
    2026-09-24 s4 fabric within 150 ft). The street is east; the 13 ft alley
    behind the lot is drawn only as far north as the lot's south-west
    corner, so the 88.7 ft rear line classes A on three rays of five while
    only its southern half has an alley to back onto. FLATS used to read the
    whole line as the court's aisle and waive the whole rear yard
    (FOLLOWUPS 3(d)/(e)). Ten of the eighteen rays, from the south, find
    the alley; the eight to the north do not.
    """
    import json
    from pathlib import Path

    d = json.loads((Path(__file__).parent / "fixtures" / "alley_stops_short_1S2E05AB_11900.json").read_text())
    from s4_edges import classify_lot

    lot = shapely.from_wkt(d["lot"])
    sg = np.array([shapely.from_wkt(w) for w in d["streets"]], dtype=object)
    ag = np.array([shapely.from_wkt(w) for w in d["alleys"]], dtype=object)
    lg = np.array([lot] + [shapely.from_wkt(f["wkt"]) for f in d["fabric"]], dtype=object)
    private = np.array([True] + [f["private"] for f in d["fabric"]])
    r = classify_lot(
        lot, STRtree(sg), sg, STREET_THRESHOLD, SIMPLIFY_TOL,
        alley_tree=STRtree(ag), alley_geoms=ag,
        lot_tree=STRtree(lg), lot_geoms=lg, lot_private=private,
    )
    assert sorted(e[4] for e in r["edges"]) == sorted(e[4] for e in d["edges"]), "s4's own classes"
    assert r["alley_width_ft"] == pytest.approx(d["width"], abs=0.1)
    ((edge, cover),) = [(e, c) for e, c in zip(r["edges"], r["alley_cover"]) if c is not None]
    south_to_north = cover if edge[1] < edge[3] else cover[::-1]
    assert south_to_north == "1" * 10 + "0" * 8


# ---------------------------------------------------------------------------
# s4 -- a lot line on a road too wide for the 50 ft midpoint test
# ---------------------------------------------------------------------------


def _classify_wide(lot, streets, lots, rows=(), barriers=(), wide=True):
    """s4 as it runs since 2026-11-18: the fabric (this lot, private
    neighbours ``lots``, right-of-way ``rows``, river/rail/water
    ``barriers``) and the public street centrelines the open-way test looks
    across to. ``wide=False`` is s4 before that day."""
    from s4_edges import classify_lot

    sg = np.array(streets, dtype=object)
    lg = np.array([lot, *lots, *rows, *barriers], dtype=object)
    private = np.array([True] * (1 + len(lots)) + [False] * (len(rows) + len(barriers)))
    barrier = np.array([False] * (1 + len(lots) + len(rows)) + [True] * len(barriers))
    extra = dict(way_tree=STRtree(sg), way_geoms=sg, lot_barrier=barrier) if wide else {}
    return classify_lot(
        lot, STRtree(sg), sg, STREET_THRESHOLD, SIMPLIFY_TOL,
        lot_tree=STRtree(lg), lot_geoms=lg, lot_private=private, **extra,
    )


def _farmington():
    """1S117CA01500 (15970 SW Farmington Rd, Washington County R-9), squared
    off: 263 ft along Farmington Rd on the north, its centreline 60 ft out
    (the lot line's midpoint is 59.8 ft from it in s1_streets); 127 ft along
    SW 160th Ave on the west, its centreline 36 ft out; private lots south
    and east."""
    lot = Polygon([(0, 0), (263, 0), (263, 127), (0, 127)])
    farmington = LineString([(-300, 187), (600, 187)])
    sw_160th = LineString([(-36, -300), (-36, 400)])
    neighbours = [shapely.box(0, -100, 263, 0), shapely.box(263, 0, 400, 127)]
    return lot, [farmington, sw_160th], neighbours


def test_a_corner_on_a_wide_arterial_is_a_corner_lot():
    """FOLLOWUPS 201 item 5: the Farmington line's midpoint is past the 50 ft
    test, so s4 read the corner lot as a one-street lot on 160th and the
    busy-road driveway spacing check never ran -- a false GREEN. With the
    right-of-way open across the line, it is a street line and the lot a
    corner lot."""
    lot, streets, neighbours = _farmington()
    before = _classify_wide(lot, streets, neighbours, wide=False)
    assert [e[4] for e in before["edges"]].count("F") == 1
    assert before["tier"] == "A"

    for rows in ([], [shapely.box(-300, 127, 600, 247)]):  # a gap, or a ROADS polygon
        r = _classify_wide(lot, streets, neighbours, rows)
        fronts = [e for e in r["edges"] if e[4] == "F"]
        assert len(fronts) == 2
        assert r["tier"] == "B"
        assert r["frontage_ft"] == pytest.approx(263 + 127, abs=1)
        north = [e for e in fronts if min(e[1], e[3]) > 120]
        assert len(north) == 1 and abs(north[0][2] - north[0][0]) == pytest.approx(263, abs=1)


def test_a_wide_road_behind_a_neighbours_lot_is_not_frontage():
    """The 50 ft threshold stays: a street 60 ft away across a neighbour's
    lot (audit_landlocked's 6,947) is not frontage, however open the rest of
    the gap is."""
    lot, streets, neighbours = _farmington()
    between = shapely.box(-10, 127, 300, 160)
    r = _classify_wide(lot, streets, [*neighbours, between])
    assert [e[4] for e in r["edges"]].count("F") == 1
    assert r["tier"] == "A"


def test_a_street_beyond_a_river_or_rail_line_is_not_frontage():
    """A river, rail or water polygon is not private land, but a street on
    its far side is not one the lot abuts."""
    lot, streets, neighbours = _farmington()
    river = shapely.box(-300, 140, 600, 170)
    r = _classify_wide(lot, streets, neighbours, barriers=[river])
    assert [e[4] for e in r["edges"]].count("F") == 1


def test_a_lot_on_the_wide_road_alone_fronts_it():
    """FOLLOWUPS 201 open 2 (2026-12-05): a lot whose only street is too
    wide for the midpoint test was tier D (RED) with the right-of-way open
    across its line to the street. The open-way test now gives it that
    street: the line is its front."""
    lot, (farmington, _sw_160th), neighbours = _farmington()
    west = shapely.box(-100, 0, 0, 127)
    before = _classify_wide(lot, [farmington], [*neighbours, west], wide=False)
    assert before["tier"] == "D" and before["edges"] == []
    r = _classify_wide(lot, [farmington], [*neighbours, west])
    fronts = [e for e in r["edges"] if e[4] == "F"]
    assert len(fronts) == 1 and min(fronts[0][1], fronts[0][3]) > 120
    assert r["tier"] != "D"
    assert r["frontage_ft"] == pytest.approx(263, abs=1)


@pytest.mark.parametrize("kind", ["freeway", "connector", "limited"])
def test_a_lot_on_a_wide_freeway_alone_stays_landlocked(kind):
    """A landlocked lot is given only a plain public street: open ground to
    a freeway's, a ramp's or a slip road's centreline leaves it tier D."""
    from s4_edges import classify_lot

    lot, (farmington, _sw_160th), neighbours = _farmington()
    west = shapely.box(-100, 0, 0, 127)
    sg = np.array([farmington], dtype=object)
    lots = [lot, *neighbours, west]
    lg = np.array(lots, dtype=object)
    r = classify_lot(
        lot, STRtree(sg), sg, STREET_THRESHOLD, SIMPLIFY_TOL,
        lot_tree=STRtree(lg), lot_geoms=lg, lot_private=np.array([True] * len(lots)),
        way_tree=STRtree(sg), way_geoms=sg, lot_barrier=np.array([False] * len(lots)),
        way_limited=np.array([kind], dtype=object),
    )
    assert r["tier"] == "D"
    assert r["edges"] == []


def test_a_short_stretch_of_open_road_does_not_make_the_line_a_street():
    """Three rays of five must find the road: a neighbour across most of the
    line, the road open only past its east end, leaves it a side line."""
    lot, streets, neighbours = _farmington()
    across = shapely.box(-10, 127, 200, 160)  # covers the 10/30/50/70 % rays
    r = _classify_wide(lot, streets, [*neighbours, across])
    assert [e[4] for e in r["edges"]].count("F") == 1


# ---------------------------------------------------------------------------
# s4 -- a freeway, a ramp or a railroad across the line is not a street
# ---------------------------------------------------------------------------


def _real_lot(tlid, *, kinds=True, rail=True, drop=()):
    """One lot of ``fixtures/open_way_lots.json`` through s4 as `main` runs
    it: the fabric round it, the street centrelines by RLIS type, the
    railroads. ``kinds=False`` is s4 as release 10 ran it (no freeway, ramp
    or railroad known); ``drop`` leaves street names out."""
    import json
    import re
    from pathlib import Path

    from common import NOT_A_TAXLOT_RE
    from s4_edges import DRIVE_TYPES, WIDE_ROAD_BARRIER_RE, classify_lot, limited_kind

    fx = json.loads((Path(__file__).parent / "fixtures" / "open_way_lots.json").read_text())[tlid]
    lot = shapely.from_wkt(fx["lot"])
    fabric = [(tlid, fx["lot"]), *fx["fabric"]]
    lg = np.array([shapely.from_wkt(w) for _, w in fabric], dtype=object)
    private = np.array([not re.search(NOT_A_TAXLOT_RE, t) for t, _ in fabric])
    barrier = np.array([bool(re.search(WIDE_ROAD_BARRIER_RE, t)) for t, _ in fabric])
    streets = [s for s in fx["streets"] if s[0] not in drop]
    sg = np.array([shapely.from_wkt(s[3]) for s in streets], dtype=object)
    limited = np.array([limited_kind(s[1], s[2], s[0]) for s in streets], dtype=object)
    drive = np.array([s[1] in DRIVE_TYPES for s in streets])
    plain = np.array([k is None and not d for k, d in zip(limited, drive)])
    ways = sg[~drive]
    extra = {}
    if kinds:
        rails = np.array([shapely.from_wkt(w) for w in fx["rail"]], dtype=object)
        extra = dict(
            street_limited=limited, street_plain=plain, way_limited=limited[~drive],
            rail_tree=STRtree(rails) if rail and len(rails) else None, rail_geoms=rails,
        )
    r = classify_lot(
        lot, STRtree(sg), sg, STREET_THRESHOLD, SIMPLIFY_TOL,
        lot_tree=STRtree(lg), lot_geoms=lg, lot_private=private,
        way_tree=STRtree(ways), way_geoms=ways, lot_barrier=barrier, **extra,
    )
    return fx, r


def _way_of(r, x1, y1, x2, y2):
    """The ``way_kinds`` entry of the street edge between two corners."""
    for e, k in zip(r["edges"], r.get("way_kinds") or [None] * len(r["edges"])):
        ends = {(round(e[0]), round(e[1])), (round(e[2]), round(e[3]))}
        if ends == {(round(x1), round(y1)), (round(x2), round(y2))}:
            return e[4], k
    raise AssertionError("no such edge")


def test_a_line_facing_only_a_freeway_ramp_is_marked_a_freeway_line():
    """1S2E04AC -09600 (Portland R2.5), release 10's false GREEN: the east
    line faces the Washington St ramp of I-205 and the freeway behind it and
    no street. The open-way test crossed the ramp centreline and called the
    lot a corner lot. s4 now says what the way is; the reading without the
    line is the one-street lot on Taylor St it was before."""
    from s4_edges import limited_readings, with_way_kinds

    fx, before = _real_lot("1S2E04AC  -09600", kinds=False)
    assert before["tier"] == fx["new"]["tier"] == "B"
    assert _way_of(before, 421.1, 515.3, 417.4, 377.1) == ("F", None)

    _, r = _real_lot("1S2E04AC  -09600")
    assert [e[:5] for e in r["edges"]] == [e[:5] for e in before["edges"]]  # s4's classes do not move
    assert _way_of(r, 421.1, 515.3, 417.4, 377.1) == ("F", "freeway")
    assert _way_of(r, 331.1, 517.7, 421.1, 515.3) == ("F", None)  # Taylor St

    kinds = with_way_kinds([["street" if e[4] == "F" else None for e in r["edges"]]], [r])
    assert kinds[0].count("freeway") == 1 and kinds[0].count("street") == 1
    (alt,) = limited_readings([r], kinds, [None])
    assert set(alt) == {"limited"}
    assert alt["limited"]["tier"] == fx["base"]["tier"] == "A"
    fronts = [e for e in alt["limited"]["edges"] if e[4] == "F"]
    assert len(fronts) == 1 and round(fronts[0][1]) in (515, 518)


def test_a_street_beyond_a_railroad_is_marked_a_rail_line():
    """1S205CD03601 (Hillsboro MR-2), release 10's false GREEN: the 303 ft
    line looks across open right-of-way to Tualatin Valley Hwy 91 ft out,
    and the Portland & Western track lies 30 ft out between them. The taxlot
    file draws no rail polygon there, so only the OSM railway can say."""
    fx, before = _real_lot("1S205CD03601", kinds=False)
    assert before["tier"] == fx["new"]["tier"] == "B"
    assert _way_of(before, 316.2, 556.5, 572.4, 394.6) == ("F", None)

    _, r = _real_lot("1S205CD03601")
    assert _way_of(r, 316.2, 556.5, 572.4, 394.6) == ("F", "rail")
    assert _way_of(r, 572.4, 394.6, 514.9, 295) == ("F", None)  # Minter Bridge Rd

    # No railroad given: the highway is a street the lot is open to.
    _, bare = _real_lot("1S205CD03601", rail=False)
    assert _way_of(bare, 316.2, 556.5, 572.4, 394.6) == ("F", None)


def test_a_street_nearer_than_the_freeway_keeps_the_line_a_street_line():
    """The Farmington corner with a freeway beyond the arterial: the street
    is crossed first, so the line is the street's. With the freeway nearer
    than the street, it is the freeway's."""
    from s4_edges import _open_way_kind

    lot, (farmington, sw_160th), neighbours = _farmington()
    lg = np.array([lot, *neighbours], dtype=object)
    private = np.array([True] * len(lg))
    args = (0.0, 127.0, 263.0, 127.0, -1.0, STRtree(lg), lg, private, None)
    far = LineString([(-300, 240), (600, 240)])
    near = LineString([(-300, 150), (600, 150)])
    for freeway, want in ((far, "street"), (near, "freeway")):
        wg = np.array([farmington, sw_160th, freeway], dtype=object)
        kinds = np.array([None, None, "freeway"], dtype=object)
        assert _open_way_kind(*args, STRtree(wg), wg, way_limited=kinds) == want
        assert _open_way_kind(*args, STRtree(wg), wg) == "street"  # `_open_way` exactly
    rail = np.array([LineString([(-300, 160), (600, 160)])], dtype=object)
    wg = np.array([farmington, sw_160th], dtype=object)
    assert _open_way_kind(*args, STRtree(wg), wg, rail_tree=STRtree(rail), rail_geoms=rail) == "rail"
    beyond = np.array([LineString([(-300, 230), (600, 230)])], dtype=object)
    assert _open_way_kind(*args, STRtree(wg), wg, rail_tree=STRtree(beyond), rail_geoms=beyond) == "street"

    # A slip road of the street grid nearer than the street: the line is the
    # connector's (FOLLOWUPS 215 F2); one with a freeway beside it on the
    # same rays is neither, ``limited``.
    for kind, want in (("connector", "connector"), ("limited", "limited")):
        wg = np.array([farmington, sw_160th, near], dtype=object)
        kinds = np.array([None, None, kind], dtype=object)
        assert _open_way_kind(*args, STRtree(wg), wg, way_limited=kinds) == want
    nearer = LineString([(-300, 140), (600, 140)])
    wg = np.array([farmington, sw_160th, near, nearer], dtype=object)
    kinds = np.array([None, None, "freeway", "connector"], dtype=object)
    assert _open_way_kind(*args, STRtree(wg), wg, way_limited=kinds) == "connector"


def test_which_rlis_segments_are_freeways_and_ramps():
    """RLIS STREETS TYPE 1110 is a freeway, 1120-1123 its ramps; Portland's
    33.910.030 names "the interstate freeways and the Sunset Highway
    including their ramps", so those are ``freeway`` and the rest of the
    class (Hwy 217, the US 30 stub, a ramp typed as a street) ``limited``.
    The ramp of an arterial is ``limited`` only where the file calls it a
    ramp; a highway (1200) is a street."""
    from s4_edges import limited_kind

    assert limited_kind(1110, "FWY", "I205") == "freeway"
    assert limited_kind(1110, "FWY", "SUNSET") == "freeway"
    assert limited_kind(1110, "HWY", "HWY 217") == "limited"
    assert limited_kind(1121, "RAMP", "WASHINGTON ST-I205 FWY") == "freeway"
    assert limited_kind(1122, "ST", "GLISAN") == "limited"
    assert limited_kind(1221, "RAMP", "HWY 224-17TH AVE") == "limited"
    assert limited_kind(1421, "BLVD", "MARTIN LUTHER KING JR") is None
    assert limited_kind(1200, "HWY", "TUALATIN VALLEY") is None
    assert limited_kind(1500, "ST", "TAYLOR") is None
    assert limited_kind(1121) == "freeway" and limited_kind(1321) == "limited"


def test_a_slip_road_of_the_street_grid_is_a_connector():
    """RLIS 1321/1421/1471/1521 are slip roads into or out of an arterial,
    a tertiary or a residential street (Metro's Streets metadata), no
    freeway's ramp: ``connector``, which FLATS reads by each place's code
    (FOLLOWUPS 215 F2: Portland's 33.910.030 leaves them streets). Named for
    a freeway or a bridge, unnamed, or a highway's ramp: still ``limited``."""
    from s4_edges import _stricter, limited_kind

    assert limited_kind(1321, "RAMP", "FOSTER RD-WOODSTOCK BLVD") == "connector"
    assert limited_kind(1321, "RAMP", "82ND AVE-FOSTER RD") == "connector"
    assert limited_kind(1471, "RAMP", "COLUMBIA WAY-COLUMBIA BLVD") == "connector"
    assert limited_kind(1521, "RAMP", "121ST PL-122ND AVE") == "connector"
    assert limited_kind(1421, "RAMP", "FREMONT ST-WILLIAMS AVE") == "connector"
    assert limited_kind(1421, "RAMP", "MORRISON BRG-BELMONT ST") == "limited"
    assert limited_kind(1521, "RAMP", "13TH AVE-I405 FWY") == "limited"
    assert limited_kind(1521, "RAMP", "SUNSET HWY-CANYON RD") == "limited"
    assert limited_kind(1521, "RAMP", None) == "limited"
    assert limited_kind(1222, "RAMP", "MCLOUGHLIN BLVD-POWELL BLVD") == "limited"
    assert limited_kind(1321, "WAY", "COLUMBIA WAY") is None
    assert _stricter("connector", "freeway") == "limited" == _stricter("freeway", "connector")
    assert _stricter("connector", None) == "connector"
    assert _stricter("connector", "rail") == "rail"
    assert _stricter("limited", "connector") == "limited"


def test_only_a_surface_railroad_is_read_from_the_osm_extract(tmp_path):
    """Light rail and streetcars run in streets and a tunnel is in nobody's
    way: neither stops a lot line reaching its street."""
    import json

    from s4_edges import load_rail

    def feature(**tags):
        return {"type": "Feature", "properties": tags,
                "geometry": {"type": "LineString", "coordinates": [[0, 0], [10, 0]]}}

    path = tmp_path / "osm_land_use.geojson"
    path.write_text(json.dumps({"type": "FeatureCollection", "features": [
        feature(railway="rail"), feature(railway="rail", tunnel="yes"),
        feature(railway="light_rail"), feature(landuse="railway"), feature(railway="rail", tunnel="no"),
    ]}))
    assert len(load_rail(path)) == 2
    assert load_rail(tmp_path / "absent.geojson") is None


# ---------------------------------------------------------------------------
# s4 -- the zone across each lot line
# ---------------------------------------------------------------------------


def _across(lot, streets, alleys, fabric, rows=()):
    """`classify_lot` and then `neighbour_zones` on one lot, the way s4's main
    runs them: ``fabric`` is a list of (polygon, jurisdiction, zone_raw,
    split_zone) for every private neighbour; ``rows`` are right-of-way
    polygons. The lot itself is in the fabric, zoned like a Portland CM2 lot."""
    from s4_edges import classify_lot, neighbour_zones

    sg = np.array(streets, dtype=object)
    ag = np.array(alleys, dtype=object)
    polys = [lot, *[f[0] for f in fabric], *rows]
    lg = np.array(polys, dtype=object)
    private = np.array([True] * (1 + len(fabric)) + [False] * len(rows))
    juris = np.array(["portland", *[f[1] for f in fabric], *[None] * len(rows)], dtype=object)
    zone = np.array(["CM2", *[f[2] for f in fabric], *[None] * len(rows)], dtype=object)
    split = np.array([False, *[f[3] for f in fabric], *[False] * len(rows)])
    tree = STRtree(lg)
    r = classify_lot(
        lot, STRtree(sg), sg, STREET_THRESHOLD, SIMPLIFY_TOL,
        alley_tree=STRtree(ag) if len(ag) else None, alley_geoms=ag if len(ag) else None,
        lot_tree=tree, lot_geoms=lg, lot_private=private,
    )
    across = neighbour_zones([r], tree, lg, private, juris, zone, split)[0]
    return r, across


def test_the_zone_across_each_non_street_line_is_read_off_the_fabric():
    """Portland 33.130.215.B.2 asks, of every lot line that is not a street
    lot line, what zone the lot across it is in. A 100 x 100 CM2 lot with
    the street south: R5 behind it, CM2 to the east, and to the west a
    neighbour the rules have never zoned. The street edge is not asked;
    the other three are answered per line, with what was found and what
    was not, and this lot is nobody's own neighbour."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    street = LineString([(-60, -30), (160, -30)])
    behind = (shapely.box(0, 100, 100, 200), "portland", "R5", False)
    east = (shapely.box(100, 0, 200, 100), "portland", "CM2", False)
    west = (shapely.box(-100, 0, 0, 100), "portland", None, False)
    r, across = _across(lot, [street], [], [behind, east, west])
    classes = [cls for *_xy, cls in r["edges"]]
    assert len(across) == len(r["edges"]) == 4
    by_class = dict(zip(classes, across))
    assert by_class["F"] is None, "the street is what is across a street edge"
    assert by_class["R"] == {"z": [["portland", "R5"]], "split": 0, "none": 0}
    sides = [a for cls, a in zip(classes, across) if cls == "S"]
    assert {"z": [["portland", "CM2"]], "split": 0, "none": 0} in sides
    assert {"z": [], "split": 5, "none": 0} in sides, "an unzoned neighbour is not a zone"
    # Clockwise in the file, the same answers: the points are cast out of
    # the lot whichever way the ring runs.
    r_cw, across_cw = _across(Polygon(list(lot.exterior.coords)[::-1]), [street], [], [behind, east, west])
    assert sorted(str(a) for a in across_cw) == sorted(str(a) for a in across)


def test_a_zoning_line_meeting_the_rear_line_reads_as_both_zones():
    """The rear neighbour is two lots, R5 for the western 40 ft and CM2 for
    the rest: two of five points find R5, three find CM2, and BOTH are
    reported. The reader decides what a line that is partly residential
    means; s4 does not vote."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    street = LineString([(-60, -30), (160, -30)])
    fabric = [
        (shapely.box(0, 100, 40, 200), "portland", "R5", False),
        (shapely.box(40, 100, 100, 200), "portland", "CM2", False),
        (shapely.box(100, 0, 200, 100), "portland", "CM2", False),
        (shapely.box(-100, 0, 0, 100), "portland", "CM2", False),
    ]
    r, across = _across(lot, [street], [], fabric)
    rear = [a for (*_xy, cls), a in zip(r["edges"], across) if cls == "R"][0]
    assert rear == {"z": [["portland", "CM2"], ["portland", "R5"]], "split": 0, "none": 0}


def test_a_split_zone_neighbour_and_public_land_are_not_answers():
    """A neighbour whose own majority zone covers under 90 % of it says
    nothing about the shared line, and a park drawn as right-of-way, or a
    gap in the fabric, is no zoned lot: both are counted as what they are,
    not read as a zone, so the reader can refuse to certify on them."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    street = LineString([(-60, -30), (160, -30)])
    fabric = [
        (shapely.box(0, 100, 100, 200), "portland", "R5", True),   # split
        (shapely.box(100, 0, 200, 100), "portland", "CM2", False),
    ]
    park = shapely.box(-100, 0, 0, 100)
    r, across = _across(lot, [street], [], fabric, rows=[park])
    by_class = {}
    for (*_xy, cls), a in zip(r["edges"], across):
        by_class.setdefault(cls, []).append(a)
    assert by_class["R"] == [{"z": [], "split": 5, "none": 0}]
    assert {"z": [], "split": 0, "none": 5} in by_class["S"], "the park"
    assert {"z": [["portland", "CM2"]], "split": 0, "none": 0} in by_class["S"]
    # A stacked lot on the same footprint (a condo file) is not a neighbour.
    stacked = [(lot, "portland", "CM2", False), *fabric]
    r2, across2 = _across(lot, [street], [], stacked, rows=[park])
    assert sorted(str(a) for a in across2) == sorted(str(a) for a in across)


def test_an_alley_line_is_read_across_the_alley():
    """Portland 33.910: an alley line is not a street lot line, so
    33.130.215.B.2 asks what it abuts. The zoning map runs to the
    centreline, so what a lot line on an alley abuts is the far side of
    the alley: the sample is cast the alley's measured width and two feet
    out, into the lot beyond. R5 across a 14 ft alley reads R5; the
    right-of-way strip in the gap, where the file draws one, is looked
    through and not counted."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    street = LineString([(-60, -30), (160, -30)])
    alley = LineString([(-60, 107), (160, 107)])
    behind = (shapely.box(0, 114, 100, 214), "portland", "R5", False)
    flank_e = (shapely.box(100, 0, 200, 100), "portland", "CM2", False)
    flank_w = (shapely.box(-100, 0, 0, 100), "portland", "CM2", False)
    strip = shapely.box(-60, 100, 160, 114)
    for rows in ([], [strip]):
        r, across = _across(lot, [street], [alley], [behind, flank_e, flank_w], rows)
        classes = [cls for *_xy, cls in r["edges"]]
        assert classes.count("A") == 1 and r["alley_width_ft"] == pytest.approx(14.0, abs=0.1)
        a = across[classes.index("A")]
        assert a == {"z": [["portland", "R5"]], "split": 0, "none": 0}


def test_a_neighbour_in_another_city_is_named_with_its_city():
    """The city line runs down the rear lot line: the lot behind is
    Gresham's, in Gresham's zone. It is reported as such, and it is the
    reader's business that Portland's list of residential zones says
    nothing about Gresham's codes."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    street = LineString([(-60, -30), (160, -30)])
    fabric = [
        (shapely.box(0, 100, 100, 200), "gresham", "LDR-7", False),
        (shapely.box(100, 0, 200, 100), "portland", "CM2", False),
        (shapely.box(-100, 0, 0, 100), "portland", "CM2", False),
    ]
    r, across = _across(lot, [street], [], fabric)
    rear = [a for (*_xy, cls), a in zip(r["edges"], across) if cls == "R"][0]
    assert rear == {"z": [["gresham", "LDR-7"]], "split": 0, "none": 0}


def test_a_landlocked_lot_has_no_lines_to_ask():
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    far_street = LineString([(-60, -500), (160, -500)])
    r, across = _across(lot, [far_street], [], [])
    assert r["tier"] == "D" and across == []


# ---------------------------------------------------------------------------
# s4 -- the zone across the STREET from each street line
# ---------------------------------------------------------------------------


def _across_street(lot, streets, fabric, rows=()):
    """`classify_lot` and then `street_across` on one lot, as s4's main runs
    them; the fabric as in `_across`."""
    from s4_edges import classify_lot, street_across

    sg = np.array(streets, dtype=object)
    polys = [lot, *[f[0] for f in fabric], *rows]
    lg = np.array(polys, dtype=object)
    private = np.array([True] * (1 + len(fabric)) + [False] * len(rows))
    juris = np.array(["portland", *[f[1] for f in fabric], *[None] * len(rows)], dtype=object)
    zone = np.array(["CM2", *[f[2] for f in fabric], *[None] * len(rows)], dtype=object)
    split = np.array([False, *[f[3] for f in fabric], *[False] * len(rows)])
    tree = STRtree(lg)
    r = classify_lot(
        lot, STRtree(sg), sg, STREET_THRESHOLD, SIMPLIFY_TOL,
        lot_tree=tree, lot_geoms=lg, lot_private=private,
    )
    return r, street_across([r], tree, lg, private, juris, zone, split)[0]


def test_the_zone_across_the_street_is_the_first_lot_past_the_right_of_way():
    """Portland 33.130.215.B.1.b sets a street setback on a street lot line
    facing an R zone across a local street. A 100 x 100 lot, the street
    south with a 60 ft right-of-way: five rays square to the line, over
    the right-of-way strip (looked through: not private), each find the
    R5 lot beyond. Only the street edge is asked."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    street = LineString([(-60, -30), (160, -30)])
    across = (shapely.box(-20, -160, 120, -60), "portland", "R5", False)
    row = shapely.box(-100, -60, 200, 0)
    r, got = _across_street(lot, [street], [across], rows=[row])
    classes = [cls for *_xy, cls in r["edges"]]
    assert [a is None for a in got] == [c != "F" for c in classes]
    assert got[classes.index("F")] == {"z": [["portland", "R5"]], "split": 0, "none": 0, "near": 0}


def test_what_the_rays_cannot_place_is_counted_not_read():
    """Nothing within reach (a freeway, a river), a split-zone lot, and a
    lot nearer than any street is wide -- each is counted for what it is,
    and none of them is a zone. An unzoned lot stacked on a zoned one (a
    condominium file) leaves the ray split: every lot the ray meets first
    has to be readable."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    street = LineString([(-60, -30), (160, -30)])

    def south(fabric):
        r, got = _across_street(lot, [street], fabric)
        return got[[c for *_xy, c in r["edges"]].index("F")]

    assert south([]) == {"z": [], "split": 0, "none": 5, "near": 0}
    split = (shapely.box(-20, -160, 120, -60), "portland", "R5", True)
    assert south([split]) == {"z": [], "split": 5, "none": 0, "near": 0}
    close = (shapely.box(-20, -160, 120, -8), "portland", "CM2", False)
    assert south([close]) == {"z": [], "split": 0, "none": 0, "near": 5}
    zoned = (shapely.box(-20, -160, 120, -60), "portland", "CM2", False)
    condo = (shapely.box(-20, -160, 120, -60), "portland", None, False)
    got = south([zoned, condo])
    assert got["split"] == 5 and got["none"] == 0 and got["near"] == 0


def test_the_zone_across_the_street_at_a_real_corner():
    """Taxlot 1S2E18CD 07200, CM2, the corner of SE Woodstock Blvd and SE
    50th Ave (Oregon State Plane North, ft), with s1's centrelines and s2's
    private fabric as the 2026-09-28 run holds them. Across the 79 ft of
    Woodstock is CM2 (1S2E18CA 06300 and 07200); across 50th is RM2
    (1S2E18CD 00400), an RF-RM2 zone 33.130.215.B.1.b names. The run's own
    street_across for the lot is in the fixture, and this rebuilds it."""
    import json
    from pathlib import Path

    d = json.loads((Path(__file__).parent / "fixtures" / "street_across_1S2E18CD_07200.json").read_text())
    lot = shapely.from_wkt(d["lot"])
    streets = [shapely.from_wkt(s["wkt"]) for s in d["streets"] if not s["alley"]]
    fabric = [(shapely.from_wkt(f["wkt"]), f["jurisdiction"], f["zone"], f["split"]) for f in d["fabric"]]
    r, got = _across_street(lot, streets, fabric)
    assert [e[4] for e in r["edges"]] == [e[4] for e in d["edges"]], "s4's own classes"
    for mine, run in zip(r["edges"], d["edges"]):
        assert mine[:4] == pytest.approx(run[:4], abs=0.05)
    assert got == d["street_across"]
    woodstock, fiftieth = got[2], got[3]
    assert woodstock["z"] == [["portland", "CM2"]]
    assert fiftieth["z"] == [["portland", "RM2"]]


def test_without_the_fabric_the_centreline_alone_decides():
    """The fabric is optional: a caller without it (the two cities whose
    code says an alley is a street never pass alleys at all, and a stage
    run before 2026-09-13 passed no polygons) gets the centreline test
    alone, no width and no demotion."""
    lot, streets, alleys = _lot_with_an_alley_behind()
    r = _classify_with_alleys(lot, streets, alleys)
    classes = [cls for *_xy, cls in r["edges"]]
    assert classes.count("A") == 1
    assert r["alley_width_ft"] is None and r["alley_edges_demoted"] == 0


def test_an_alley_edge_takes_the_rear_setback_in_the_envelope():
    """s5 sets the alley line back as a rear lot line. With front 20, rear 5
    and side 5 on a 100x100 lot, an ``A`` rear leaves the same envelope an
    ``R`` rear does, and 15 ft more than an ``F`` one."""
    from s5_envelope import build_envelope

    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    setbacks = {"F": 20.0, "R": 5.0, "S": 5.0}
    setbacks["A"] = setbacks["R"]

    def env_with(rear_cls):
        edges = [
            [0, 0, 100, 0, "F"],
            [100, 0, 100, 100, "S"],
            [100, 100, 0, 100, rear_cls],
            [0, 100, 0, 0, "S"],
        ]
        return build_envelope(lot, edges, setbacks, "A").area

    assert env_with("A") == pytest.approx(env_with("R"))
    assert env_with("A") == pytest.approx(90 * 75)
    assert env_with("F") == pytest.approx(90 * 60)


def test_s5_writes_down_the_strip_it_cut_off_each_edge_class():
    """``env_setbacks_json`` is what `build_envelope` really took: the class's
    own setback on a traced A/B lot, the largest of the four on every class
    where the inset is uniform (tier C, or nothing traced), nothing on a tier
    D lot that keeps no envelope. FLATS charges its parking court against
    this strip rather than against the setback its own rules resolve."""
    from s5_envelope import build_envelope, cuts_made

    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    setbacks = {"F": 20.0, "R": 5.0, "S": 5.0, "A": 0.0}
    edges = [[0, 0, 100, 0, "F"], [100, 0, 100, 100, "S"],
             [100, 100, 0, 100, "R"], [0, 100, 0, 0, "S"]]

    assert cuts_made(setbacks, edges, "A") == setbacks
    assert cuts_made(setbacks, edges, "B") == setbacks
    uniform = {"F": 20.0, "R": 20.0, "S": 20.0, "A": 20.0}
    assert cuts_made(setbacks, edges, "C") == uniform
    assert cuts_made(setbacks, [], "A") == uniform
    assert cuts_made(setbacks, edges, "D") is None
    # And the record matches the geometry: a tier C lot really is inset by
    # the largest number on every side.
    env_c = build_envelope(lot, edges, setbacks, "C")
    assert env_c.bounds == pytest.approx((20.0, 20.0, 80.0, 80.0))
    env_a = build_envelope(lot, edges, setbacks, "A")
    assert env_a.bounds == pytest.approx((5.0, 20.0, 95.0, 95.0))


def test_a_zero_alley_setback_runs_the_envelope_to_the_alley_line():
    """PCC 33.110.220.D.9 / 33.120.220.B.3.g: no side or rear setback from a
    lot line abutting an alley. s5 takes the ``A`` number it is handed and
    nothing else -- at zero the envelope reaches the alley line, at the rear's
    five it stops five short. ``lot_setbacks`` hands the zero for the zones
    that state it, Gresham's alley column with the rear roof plane on top of
    it (7.0420(G)(1) puts the 21 ft roof "at the rear setback line", and with
    an alley that line is the alley column's), and the rear for every other."""
    from common import load_rules
    from s5_envelope import build_envelope, lot_setbacks

    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    edges = [[0, 0, 100, 0, "F"], [100, 0, 100, 100, "S"],
             [100, 100, 0, 100, "A"], [0, 100, 0, 0, "S"]]
    base = {"F": 20.0, "R": 5.0, "S": 5.0}
    env0 = build_envelope(lot, edges, {**base, "A": 0.0}, "A")
    env5 = build_envelope(lot, edges, {**base, "A": 5.0}, "A")
    assert env0.area == pytest.approx(90 * 80)
    assert env0.bounds[3] == pytest.approx(100.0)   # on the alley line
    assert env5.area == pytest.approx(90 * 75)
    assert env5.bounds[3] == pytest.approx(95.0)

    rules = load_rules()
    pdx = lot_setbacks(rules.jurisdictions["portland"].rule_for("R5"), 5000.0, "A")
    assert pdx["A"] == 0.0 and pdx["R"] > 0
    # Gresham LDR-5: Table 4.0131 reads rear 15 / with alley 8, and the pod
    # owes the roof plane above 21 ft off either line: five feet for the old
    # 26 ft pod (20 and 13), none for the 20 ft pod screened since 2026-11-12.
    from common import DESIGN_HEIGHT_FT

    owed = max(0.0, DESIGN_HEIGHT_FT - 21)
    gre_rule = rules.jurisdictions["gresham"].rule_for("LDR-5")
    gre = lot_setbacks(gre_rule, 5000.0, "A")
    assert gre_rule.setback_rear_ft == 15 and gre_rule.setback_alley_ft == 8
    assert gre["R"] == pytest.approx(15.0 + owed) and gre["A"] == pytest.approx(8.0 + owed)
    assert gre_rule.effective_setback_alley_ft(height_ft=21.0) == pytest.approx(8.0)
    # HDR-PV states no roof plane, so its alley five is five; CMF states no
    # alley column on the quadplex row, so its alley line is its rear line.
    hdr = rules.jurisdictions["gresham"].rule_for("HDR-PV")
    assert lot_setbacks(hdr, 5000.0, "A")["A"] == pytest.approx(5.0)
    cmf = rules.jurisdictions["gresham"].rule_for("CMF")
    cmf_sb = lot_setbacks(cmf, 12000.0, "A")
    assert cmf.setback_alley_ft is None and cmf_sb["A"] == cmf_sb["R"] == pytest.approx(15.0)
    # and the envelope on a Gresham alley lot runs to the alley column (13 ft
    # for the 26 ft pod, 8 for the 20 ft one), not the rear's 20 / 15
    env_g = build_envelope(lot, edges, {**base, "R": gre["R"], "A": gre["A"]}, "A")
    assert env_g.bounds[3] == pytest.approx(100.0 - (8.0 + owed))
    # Tier C is one uniform inset by the LARGEST of the four; the alley's zero
    # never shrinks it, and the strict side is said so in s5's docstring.
    assert max(lot_setbacks(rules.jurisdictions["portland"].rule_for("R5"), 5000.0, "C").values()) == pdx["F"]


# ---------------------------------------------------------------------------
# s5 — envelope
# ---------------------------------------------------------------------------


def test_envelope_exact_area_square_lot():
    from s5_envelope import build_envelope

    lot, streets = _square_lot()
    r = _classify(lot, streets)
    env = build_envelope(lot, r["edges"], {"F": 10, "R": 5, "S": 5}, r["tier"])
    # front 10 (south), rear 5 (north), sides 5: 90 wide x 85 deep
    assert env.area == pytest.approx(90 * 85, rel=1e-6)
    minx, miny, maxx, maxy = env.bounds
    assert (minx, miny, maxx, maxy) == pytest.approx((5, 10, 95, 95))


def test_envelope_subset_of_lot_property():
    from s5_envelope import build_envelope

    rng = np.random.default_rng(7)
    for _ in range(20):
        pts = rng.uniform(0, 120, size=(6, 2))
        lot = shapely.convex_hull(shapely.multipoints(pts))
        if lot.geom_type != "Polygon" or lot.area < 2000:
            continue
        streets = [LineString([(-200, -30), (300, -30)])]
        r = _classify(lot, streets)
        env = build_envelope(lot, r["edges"], {"F": 10, "R": 5, "S": 5}, r["tier"])
        assert env.is_empty or env.within(lot.buffer(0.01))


# ---------------------------------------------------------------------------
# s6 — rectangle fit
# ---------------------------------------------------------------------------


def test_fit_square_envelope():
    s6, grid = _fit_setup()
    env = shapely.geometry.MultiPolygon([Polygon([(5, 10), (95, 10), (95, 95), (5, 95)])])
    r = s6.fit_lot(shapely.to_wkb(env), [0.0], True)
    assert r["fits"]["25x25"] == (True, True)
    assert r["fits"]["18x32"][0] is True
    assert r["fits"]["90x90"] == (False, False)
    # Exact-boundary rectangles are rejected (strict interior containment is
    # conservative by design): a hair under the envelope must fit.
    wi = grid.index(89.0)
    assert r["frontier"][wi] * 0.5 == pytest.approx(84.5, abs=1.0)
    # monotone non-increasing
    f = r["frontier"]
    assert all(a >= b for a, b in zip(f, f[1:]))


def test_fit_rotation_invariance():
    s6, grid = _fit_setup()
    env = shapely.geometry.MultiPolygon([Polygon([(5, 10), (95, 10), (95, 95), (5, 95)])])
    rot = affinity.rotate(env, 33.0, origin="centroid")
    r0 = s6.fit_lot(shapely.to_wkb(env), [0.0], True)
    r1 = s6.fit_lot(shapely.to_wkb(rot), [33.0], True)
    assert r0["fits"]["25x25"] == r1["fits"]["25x25"]
    assert r0["fits"]["90x90"] == r1["fits"]["90x90"]
    wi = grid.index(60.0)
    assert abs(r0["frontier"][wi] - r1["frontier"][wi]) <= 2  # ±1 cell tolerance


def test_fit_flip_gating():
    """Deep narrow envelope: 20 wide x 40 deep. 18x32 fits width-facing;
    32x18 would need the flip."""
    s6, _ = _fit_setup()
    env = shapely.geometry.MultiPolygon([Polygon([(0, 0), (20, 0), (20, 40), (0, 40)])])
    r = s6.fit_lot(shapely.to_wkb(env), [0.0], True)
    wf, df = r["fits"]["18x32"]
    assert wf is True
    # 25x25 cannot fit in 20-wide either orientation
    assert r["fits"]["25x25"] == (False, False)
    # axis_required: flip disabled
    r2 = s6.fit_lot(shapely.to_wkb(env), [0.0], False)
    assert r2["fits"]["18x32"][1] is False


def test_fit_flip_only_case():
    """Envelope 35 wide x 20 deep: 18x32 fits ONLY via the 90° flip
    (32 along front, 18 deep)."""
    s6, _ = _fit_setup()
    env = shapely.geometry.MultiPolygon([Polygon([(0, 0), (35, 0), (35, 20), (0, 20)])])
    r = s6.fit_lot(shapely.to_wkb(env), [0.0], True)
    wf, df = r["fits"]["18x32"]
    assert wf is False and df is True


def test_fit_monotone_in_size_property():
    """If a rectangle fits, every smaller rectangle fits (same orientation)."""
    s6, grid = _fit_setup()
    poly = Polygon([(0, 0), (60, 0), (60, 44), (30, 44), (30, 70), (0, 70)])
    env = shapely.geometry.MultiPolygon([poly])
    r = s6.fit_lot(shapely.to_wkb(env), [0.0], True)
    f = r["frontier"]
    assert all(a >= b for a, b in zip(f, f[1:]))


def test_placement_inside_envelope():
    s6, _ = _fit_setup()
    env = shapely.geometry.MultiPolygon([Polygon([(5, 10), (95, 10), (95, 95), (5, 95)])])
    r = s6.fit_lot(shapely.to_wkb(env), [0.0], True, collect_placement=(25.0, 25.0))
    rect = shapely.from_wkb(r["placement"])
    assert rect.within(env.buffer(0.6))  # within half-cell tolerance
    assert rect.area == pytest.approx(625, rel=1e-6)


# ---------------------------------------------------------------------------
# s4 -- what kind of way makes a street edge one
# ---------------------------------------------------------------------------

#: State-plane feet (EPSG 2913) in Wilsonville, south of Boones Ferry Primary:
#: the shape of 31W13BD01800, whose rear line s4 read as a street because the
#: school's unnamed drive (RLIS TYPE 1800) runs 39 ft behind it.
X0, Y0 = 7_634_000.0, 609_000.0


def _kinds(lot, ways, fabric, *, types_known=True, tract=None):
    """`classify_lot` and `street_kinds` on one lot, the way s4's main runs
    them. ``ways`` is (line, RLIS TYPE); ``fabric`` is (polygon, TLID,
    building value, private) for everything but the lot, which is in the
    fabric first as TLID "LOT"."""
    from s4_edges import classify_lot, street_kinds

    geoms = np.array([w for w, _t in ways], dtype=object)
    types = np.array([t for _w, t in ways])
    tree = STRtree(geoms)
    r = classify_lot(lot, tree, geoms, STREET_THRESHOLD, SIMPLIFY_TOL)
    polys = np.array([lot, *[f[0] for f in fabric]], dtype=object)
    tlids = np.array(["LOT", *[f[1] for f in fabric]], dtype=object)
    built = np.array([100_000.0, *[f[2] for f in fabric]])
    private = np.array([True, *[f[3] for f in fabric]])
    way = (tree, geoms, types) if types_known else None
    lot_tract = None if tract is None else [False, *tract]
    out = street_kinds([r], [lot], ["LOT"], [way], STREET_THRESHOLD,
                       STRtree(polys), polys, private, built, tlids, lot_tract)[0]
    return r, out


def _by_side(r, kinds):
    """Each edge's kind, keyed by which side of the lot's box it runs along."""
    got = {}
    for (x1, y1, x2, y2, cls), k in zip(r["edges"], kinds):
        side = "S" if max(y1, y2) < Y0 + 1 else "N" if min(y1, y2) > Y0 + 99 else "EW"
        got.setdefault(side, set()).add((cls, k))
    return got


def test_a_drive_across_a_built_parcel_is_not_a_street_the_lot_abuts():
    """s4 fronts an edge within 50 ft of any non-alley centreline, and RLIS
    carries private roads (TYPE 1700) and unnamed drives (1800) beside the
    public ways. Wilsonville 4.001(157) and Wood Village 720.030 count a
    private drive the lot ABUTS as a street; none counts a school's drive
    running across the school's own land behind the lot's rear line. The
    edge stays F -- the classes are not moved -- and says which it is."""
    lot = shapely.box(X0, Y0, X0 + 100, Y0 + 100)
    public = (LineString([(X0 - 60, Y0 - 30), (X0 + 160, Y0 - 30)]), 1500)
    school_drive = (LineString([(X0 - 60, Y0 + 139), (X0 + 160, Y0 + 139)]), 1800)
    school = (shapely.box(X0 - 200, Y0 + 100, X0 + 300, Y0 + 400), "SCHOOL", 20_794_230.0, True)
    r, kinds = _kinds(lot, [public, school_drive], [school])
    got = _by_side(r, kinds)
    assert got["S"] == {("F", "street")}
    assert got["N"] == {("F", "drive_off_lot")}, "the line abuts the school, not a street"
    assert all(k is None for (_c, k) in got["EW"])


def test_a_private_drive_on_its_own_tract_is_the_street_the_code_counts():
    """The same drive on an unbuilt 24-ft HOA tract the rear line abuts is a
    private drive the lot fronts, which is a street in Wilsonville and Wood
    Village: ``drive``, not doubted. Behind a neighbour's lot instead, the
    line abuts the neighbour: ``drive_off_lot``. Through the lot itself:
    ``drive_on_lot``. And an s1 with no TYPE column measures nothing."""
    lot = shapely.box(X0, Y0, X0 + 100, Y0 + 100)
    public = (LineString([(X0 - 60, Y0 - 30), (X0 + 160, Y0 - 30)]), 1500)
    lane = (LineString([(X0 - 60, Y0 + 112), (X0 + 160, Y0 + 112)]), 1700)
    tract = (shapely.box(X0 - 200, Y0 + 100, X0 + 300, Y0 + 124), "TRACT A", 0.0, True)
    r, kinds = _kinds(lot, [public, lane], [tract])
    assert _by_side(r, kinds)["N"] == {("F", "drive")}
    # A 30-ft deep neighbour between the rear line and the lane.
    between = (shapely.box(X0 - 200, Y0 + 100, X0 + 300, Y0 + 106), "NEXT DOOR", 250_000.0, True)
    far = (LineString([(X0 - 60, Y0 + 130), (X0 + 160, Y0 + 130)]), 1700)
    tract2 = (shapely.box(X0 - 200, Y0 + 106, X0 + 300, Y0 + 150), "TRACT B", 0.0, True)
    r, kinds = _kinds(lot, [public, far], [between, tract2])
    assert _by_side(r, kinds)["N"] == {("F", "drive_off_lot")}
    # A drive running 20 ft inside the lot's own rear line.
    inside = (LineString([(X0 - 60, Y0 + 80), (X0 + 160, Y0 + 80)]), 1800)
    r, kinds = _kinds(lot, [public, inside], [])
    assert ("F", "drive_on_lot") in _by_side(r, kinds)["N"]
    # A public street behind wins: whatever else is near, the line fronts it.
    r, kinds = _kinds(lot, [public, school_drive_and(1500)], [])
    assert _by_side(r, kinds)["N"] == {("F", "street")}
    r, kinds = _kinds(lot, [public, lane], [tract], types_known=False)
    assert kinds is None


def school_drive_and(rlis_type: int):
    return (LineString([(X0 - 60, Y0 + 130), (X0 + 160, Y0 + 130)]), rlis_type)


def test_a_drive_across_a_vacant_lot_is_not_a_tract():
    """A vacant lot next door is unbuilt as a tract is, and a driveway
    easement across it is not the private street Portland, Happy Valley and
    Milwaukie count "in a tract": a strip wider than 40 ft is other land."""
    lot = shapely.box(X0, Y0, X0 + 100, Y0 + 100)
    public = (LineString([(X0 - 60, Y0 - 30), (X0 + 160, Y0 - 30)]), 1500)
    lane = (LineString([(X0 - 60, Y0 + 130), (X0 + 160, Y0 + 130)]), 1700)
    vacant = (shapely.box(X0 - 200, Y0 + 100, X0 + 300, Y0 + 160), "VACANT", 0.0, True)
    r, kinds = _kinds(lot, [public, lane], [vacant])
    assert _by_side(r, kinds)["N"] == {("F", "drive_off_lot")}


def test_a_wide_road_tract_the_roll_calls_a_tract_is_the_drives_tract():
    """access-street-400 (2026-12-05): 174 lots were held with an
    unconfirmed street only because their private road's own tract is wider
    than 40 ft somewhere -- a turnaround bulb (NW 139th Pl, 1N128CD03100), an
    HOA common area the road runs through (NW Circle A Dr, 1N128CA00600).
    The county roll calls each a tract ($0, no address or a tract number), as
    FLATS's roll reading does: the line abuts the drive's tract, ``drive``.
    A wide unbuilt parcel the roll does not call a tract (a vacant lot next
    door) stays other land, and a built one stays built whatever the roll."""
    lot = shapely.box(X0, Y0, X0 + 100, Y0 + 100)
    public = (LineString([(X0 - 60, Y0 - 30), (X0 + 160, Y0 - 30)]), 1500)
    lane = (LineString([(X0 - 60, Y0 + 130), (X0 + 160, Y0 + 130)]), 1700)
    common = (shapely.box(X0 - 200, Y0 + 100, X0 + 300, Y0 + 160), "TRACT C", 0.0, True)
    r, kinds = _kinds(lot, [public, lane], [common], tract=[True])
    assert _by_side(r, kinds)["N"] == {("F", "drive")}
    r, kinds = _kinds(lot, [public, lane], [common], tract=[False])
    assert _by_side(r, kinds)["N"] == {("F", "drive_off_lot")}
    built = (shapely.box(X0 - 200, Y0 + 100, X0 + 300, Y0 + 160), "CLUBHOUSE", 90_000.0, True)
    r, kinds = _kinds(lot, [public, lane], [built], tract=[True])
    assert _by_side(r, kinds)["N"] == {("F", "drive_off_lot")}
    # Another lot between the line and the tract: still not abutted.
    between = (shapely.box(X0 - 200, Y0 + 100, X0 + 300, Y0 + 106), "NEXT DOOR", 250_000.0, True)
    tract2 = (shapely.box(X0 - 200, Y0 + 106, X0 + 300, Y0 + 170), "TRACT D", 0.0, True)
    r, kinds = _kinds(lot, [public, lane], [between, tract2], tract=[False, True])
    assert _by_side(r, kinds)["N"] == {("F", "drive_off_lot")}


def test_the_roll_tract_test_is_flats_roll_reading():
    """`RollTracts` answers as :mod:`flats.geom.roll`'s ``tract`` and
    ``no_address`` tiers do: $0 on all four values and a tract number, or
    $0 and no address unless three lots on the same map page within 500 ft
    were built since 2021; a $0 lot with an address, or any value, is not."""
    import pandas as pd
    from s4_edges import RollTracts

    far = 10_000.0
    rows = [
        # TLID, address, land value, geometry x, year built
        ("1N128CD06300", None, 0.0, 0.0, None),          # $0, no address: tract
        ("1N128CD06400", "2274 NW 139TH PL", 0.0, far, None),  # $0 with an address
        ("1N128CD06500", None, 15_000.0, 2 * far, None),  # valued
        ("1S2E15BD  -TR-A", "123 MAIN", 0.0, 3 * far, None),  # tract number wins
        ("2S1E01AA90000", None, 0.0, 4 * far, None),      # 9xxxx number
        ("1N128CD07000", None, 0.0, 5 * far, None),       # new houses round it
        ("1N128CD07100", "1 A ST", 400.0, 5 * far + 100, 2022),
        ("1N128CD07200", "2 A ST", 400.0, 5 * far + 200, 2023),
        ("1N128CD07300", "3 A ST", 400.0, 5 * far - 150, 2024),
    ]
    fabric = pd.DataFrame(
        [
            {"TLID": t, "COUNTY": "W", "SITEADDR": a, "LANDVAL": v, "BLDGVAL": 0.0 if v == 0 else 1.0,
             "TOTALVAL": v, "ASSESSVAL": v, "YEARBUILT": y}
            for t, a, v, _x, y in rows
        ]
    )
    geoms = np.array([shapely.box(x, 0, x + 50, 50) for *_r, x, _y in rows], dtype=object)
    got = RollTracts(fabric, geoms)
    assert [got[i] for i in range(6)] == [True, False, False, True, True, False]
    assert not any(got[i] for i in range(6, 9))


def test_the_lot_read_again_without_its_drive_streets():
    """`without_streets`: the rear line a school's drive made a street is a
    rear line again, with the neighbour sample points every other lot line
    carries; the lot's side lines stay sides; one street direction left is
    tier A. `drive_readings` offers ``doubtful`` alone where every drive
    edge is on other land, both where the lot also abuts a private street,
    and a lot left with no street is tier D."""
    from s4_edges import drive_readings, without_streets

    lot = shapely.box(X0, Y0, X0 + 100, Y0 + 100)
    public = (LineString([(X0 - 60, Y0 - 30), (X0 + 160, Y0 - 30)]), 1500)
    school_drive = (LineString([(X0 - 60, Y0 + 139), (X0 + 160, Y0 + 139)]), 1800)
    school = (shapely.box(X0 - 200, Y0 + 100, X0 + 300, Y0 + 400), "SCHOOL", 20_794_230.0, True)
    r, kinds = _kinds(lot, [public, school_drive], [school])
    assert r["tier"] == "A" and len(r["front_bearings"]) == 1
    rear = kinds.index("drive_off_lot")
    alt = without_streets(r, {rear})
    assert alt["edges"][rear][4] == "R"
    assert alt["tier"] == "A" and alt["frontage_ft"] == 100.0
    assert [e[4] for e in alt["edges"]].count("F") == 1
    assert [e[4] for e in alt["edges"]].count("S") == 2
    samples = alt["neighbour_samples"][rear]
    assert samples is not None and len(samples) == 5
    # Out of the lot on the school's side, in on the lot's own.
    out_y, in_y = samples[2][1], samples[2][3]
    assert out_y > Y0 + 100 > in_y
    got = drive_readings([r], [kinds])[0]
    assert set(got) == {"doubtful"}
    street = kinds.index("street")
    both = drive_readings([r], [["drive" if i == street else k for i, k in enumerate(kinds)]])[0]
    assert set(both) == {"doubtful", "drives"}
    assert both["drives"]["tier"] == "D" and both["drives"]["edges"] == []
    assert drive_readings([r], [None]) == [None]
    assert drive_readings([r], [["street" if k else None for k in kinds]]) == [None]


# ---------------------------------------------------------------------------
# s2 — majority zone
# ---------------------------------------------------------------------------


def test_z_overlay_any_portion_but_not_boundary_touch():
    """PCC 33.418: flag lots with ANY portion inside a z polygon; a shared
    boundary with a neighboring z polygon must NOT count."""
    from s2_assign import flag_z_overlay

    z = Polygon([(50, -100), (200, -100), (200, 200), (50, 200)])
    overlapping = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])  # 50 ft inside
    adjacent = Polygon([(-100, 0), (50, 0), (50, 100), (-100, 100)])  # touches x=50
    clear = Polygon([(-300, 0), (-200, 0), (-200, 100), (-300, 100)])
    flags = flag_z_overlay([overlapping, adjacent, clear], [z])
    assert flags.tolist() == [True, False, False]


def test_majority_zone_split_lot():
    from s2_assign import assign_majority_zone

    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    za = Polygon([(-10, -10), (60, -10), (60, 110), (-10, 110)])   # covers 60%
    zb = Polygon([(60, -10), (200, -10), (200, 110), (60, 110)])  # covers 40%
    zones, fracs = assign_majority_zone([lot], [za, zb], ["A", "B"])
    assert zones[0] == "A"
    assert fracs[0] == pytest.approx(0.6, abs=0.01)


# ---------------------------------------------------------------------------
# s4 -- a street line is a street line only where the street is (FOLLOWUPS 172)
# ---------------------------------------------------------------------------


def _stub_lot(neighbour=True, tract=False):
    """A 100 x 100 lot on a street to the south, with a street stub to the
    west whose right-of-way meets the west line along its southern 6 ft and
    whose centreline ends 12 ft out, within reach of the line's midpoint
    (48.5 ft).
    The rest of the west line borders a neighbour (or, with ``tract``, a
    private road tract the stub's centreline runs through)."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    south = LineString([(-200, -30), (300, -30)])
    stub = LineString([(-200, 3), (-12, 3)]) if not tract else LineString([(-200, 50), (-1, 50)])
    lots = [shapely.box(-100, 6, 0, 106)] if neighbour else []
    return lot, [south, stub], lots


def test_a_line_a_street_end_touches_for_a_few_feet_is_a_street_line_only_there():
    """1N2E35DC -09200's shape: a centreline ending near a lot line made the
    whole line a street line from its midpoint, and the drive was drawn
    across the neighbour beside the street's end. With the fabric the line
    is cut: 6 ft of street, 94 ft of side line along the neighbour, and the
    frontage is the street's 100 plus the 6."""
    lot, streets, lots = _stub_lot()
    bare = _classify(lot, streets)
    assert [e[4] for e in bare["edges"] if e[0] == e[2] == 0] == ["F"]
    r = _classify_with_fabric(lot, streets, [LineString([(-500, -500), (-490, -500)])], lots)
    west = [e for e in r["edges"] if e[0] == e[2] == 0]
    lengths = {e[4]: 0.0 for e in west}
    for e in west:
        lengths[e[4]] += abs(e[3] - e[1])
    assert lengths["F"] == pytest.approx(6, abs=1)
    assert lengths["S"] == pytest.approx(94, abs=1)
    assert r["frontage_ft"] == pytest.approx(106, abs=1)
    # The neighbour stretch is asked what zone it abuts, like any side line.
    assert [s is None for s in r["neighbour_samples"]] == [e[4] == "F" for e in r["edges"]]


def test_a_street_line_with_the_street_all_along_it_is_left_exactly_as_it_was():
    """No neighbour across the west line: the stub's right-of-way runs the
    whole of it, and the line comes back uncut, coordinates and all."""
    lot, streets, _ = _stub_lot(neighbour=False)
    bare = _classify(lot, streets)
    r = _classify_with_fabric(lot, streets, [LineString([(-500, -500), (-490, -500)])], [])
    assert r["edges"] == bare["edges"]
    assert r["frontage_ft"] == bare["frontage_ft"]


def test_a_private_road_tract_the_street_runs_through_is_still_the_street():
    """A private polygon a centreline crosses is the road's own tract (an HOA
    street), not a neighbour: the line along it stays a street line."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    road = LineString([(-200, 50), (-10, 50)])
    tract = shapely.box(-20, -50, 0, 150)
    r = _classify_with_fabric(lot, [road], [LineString([(-500, -500), (-490, -500)])], [tract])
    west = [e for e in r["edges"] if e[0] == e[2] == 0]
    assert [e[4] for e in west] == ["F"]


def test_a_street_end_touching_a_real_lot_line_at_state_plane_coordinates():
    """1N2E35DC -09200, 13214 SE Ankeny Ct, Portland R5, at real coordinates
    (EPSG:2913; the s1 fabric within 60 ft, streets within 150). The west
    line is 30.7 ft and read a street line off the SE Ash St / 132nd end;
    6.3 ft of it touches the right-of-way and 24.4 ft borders 13143 SE Ash St
    (1N2E35CD -01400). Cut: about 6 ft of street and the rest a side line,
    and the frontage is the bulb's 33.2 plus the touch, not 63.8."""
    import json
    from pathlib import Path

    from s4_edges import classify_lot

    d = json.loads((Path(__file__).parent / "fixtures" / "street_touch_1N2E35DC_09200.json").read_text())
    lot = shapely.from_wkt(d["lot"])
    sg = np.array([shapely.from_wkt(w) for w in d["streets"]], dtype=object)
    lg = np.array([lot] + [shapely.from_wkt(f["wkt"]) for f in d["fabric"]], dtype=object)
    private = np.array([True] + [f["private"] for f in d["fabric"]])
    bare = classify_lot(lot, STRtree(sg), sg, STREET_THRESHOLD, SIMPLIFY_TOL)
    assert bare["frontage_ft"] == pytest.approx(63.8, abs=0.2)
    r = classify_lot(
        lot, STRtree(sg), sg, STREET_THRESHOLD, SIMPLIFY_TOL,
        lot_tree=STRtree(lg), lot_geoms=lg, lot_private=private,
    )
    west = [e for e in r["edges"] if min(e[0], e[2]) < 7_682_520]
    west = [e for e in west if max(e[0], e[2]) < 7_682_520]
    by = {}
    for e in west:
        by[e[4]] = by.get(e[4], 0.0) + math.hypot(e[2] - e[0], e[3] - e[1])
    assert by["F"] == pytest.approx(6.3, abs=1.0)
    assert by["S"] == pytest.approx(24.4, abs=1.0)
    assert r["frontage_ft"] == pytest.approx(33.2 + 6.3, abs=1.0)


# ---------------------------------------------------------------------------
# s4 -- a strip another owner holds between the lot and the street (331)
# ---------------------------------------------------------------------------


def _strip_west(x0, x1, *, y0=-20, y1=120, own=(), tract=None):
    """The corner lot 100 x 100, streets south and west, with a parcel from
    ``x0`` to ``x1`` along the west line. Returns the classified record."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    streets = [LineString([(-200, -30), (300, -30)]), LineString([(-30, -200), (-30, 300)])]
    lots = [*([shapely.box(x0, y0, x1, y1)] if x1 > x0 else []), *own]
    alleys = [tract] if tract is not None else [LineString([(-500, -500), (-490, -500)])]
    return _classify_with_fabric(lot, streets, alleys, lots)


def _west(r):
    out = {}
    for x1, y1, x2, y2, c in r["edges"]:
        if x1 == x2 == 0:
            out[c] = out.get(c, 0.0) + abs(y2 - y1)
    return out


def test_a_one_foot_strip_along_the_side_street_makes_it_a_side_line():
    """1N1E15AC -07700, 6805 N Williams Ave: a county-held parcel 0.4 to 1.2
    ft wide lies along the whole of the side street. The two-foot point
    stepped over it; now the line is a side line, the lot fronts one street
    and what is across the line is the strip."""
    r = _strip_west(-1.0, 0.0)
    assert _west(r) == {"S": pytest.approx(100, abs=0.1)}
    assert r["frontage_ft"] == pytest.approx(100, abs=0.5)
    assert r["tier"] == "A"
    side = next(s for s, e in zip(r["neighbour_samples"], r["edges"]) if e[0] == e[2] == 0)
    assert all(-1.0 < x < 0.0 for x, *_ in side)


@pytest.mark.parametrize("x0,x1", [(0, 0), (-0.1, 0.0), (-0.2, 0.0), (-0.2, 0.3)])
def test_two_outlines_drawn_a_hair_apart_are_no_strip(x0, x1):
    """Nothing there, or a sliver under STRIP_MIN_FT outside the lot (the
    part drawn over the lot itself is not counted): still a street line."""
    r = _strip_west(x0, x1)
    assert _west(r) == {"F": pytest.approx(100, abs=0.1)}


def test_a_strip_along_part_of_the_line_cuts_only_that_part():
    r = _strip_west(-1.0, 0.0, y0=60, y1=120)
    got = _west(r)
    assert got["F"] == pytest.approx(60, abs=1) and got["S"] == pytest.approx(40, abs=1)


@pytest.mark.parametrize("arm,street", [(20, 100), (40, 60)])
def test_a_neighbours_corner_is_no_strip_but_its_long_arm_is(arm, street):
    """A wide lot next door that noses a foot past the line for 20 ft is two
    plats drawn against each other; 40 ft of it is land in the way."""
    nose = Polygon([(-1, 100 - arm), (0, 100 - arm), (0, 100), (0, 200), (-20, 200), (-20, 110), (-1, 110)])
    got = _west(_strip_west(0, 0, own=[nose]))
    assert got["F"] == pytest.approx(street, abs=1)


def test_a_neighbour_that_tapers_past_where_he_stands_is_measured_past_it():
    """He lies four feet deep along 60 ft of the line and narrows to a point
    over the next 20: the last ten, under two feet deep, are his corner."""
    wedge = Polygon([(0, 20), (0, 200), (-20, 200), (-20, 110), (-4, 110), (-4, 40)])
    got = _west(_strip_west(0, 0, own=[wedge]))
    assert got["F"] == pytest.approx(30, abs=1)


def test_a_strip_that_tapers_is_in_the_way_to_its_tip():
    """1S4E18BC -00400, 6180 SE Lusted Rd: Gresham's Tract D narrows to
    nothing along the side street, and the drawn drive crossed its last 6 ft,
    under STRIP_MIN_FT thick. A neighbour's corner that never counts has no
    tip to follow."""
    tip = Polygon([(0, 20), (0, 120), (-2, 120), (-2, 100)])  # 0.25 ft thick at y = 30
    got = _west(_strip_west(0, 0, own=[tip]))
    assert got["F"] == pytest.approx(21, abs=1) and got["S"] == pytest.approx(79, abs=1)
    corner = Polygon([(0, 80), (0, 200), (-40, 200), (-40, 160)])
    assert _west(_strip_west(0, 0, own=[corner]))["F"] == pytest.approx(100, abs=1)


@pytest.mark.parametrize("wide,street", [(3.0, 0), (30.0, 100)])
def test_a_strip_is_no_road_because_a_centreline_runs_onto_it(wide, street):
    """1S2E12CC -01000, 14430 SE Center St: the side street's centreline ends
    on the City of Portland's 3 ft plug. A road's own tract, wide enough to be
    one, still carries its street."""
    onto = LineString([(-60, 50), (-1, 50)])
    got = _west(_strip_west(-wide, 0.0, tract=onto))
    assert got.get("F", 0) == pytest.approx(street, abs=1)


def test_a_strip_under_a_stacked_parcel_is_the_lots_own():
    """A second parcel on the same ground (a roll account stacked on the
    lot) that reaches a foot past the line is not somebody in between."""
    r = _strip_west(0, 0, own=[shapely.box(-1.0, 0, 100, 100)])
    assert _west(r) == {"F": pytest.approx(100, abs=0.1)}


def test_a_strip_the_record_says_is_street_is_looked_through(tmp_path):
    from s4_edges import load_street_strips

    f = tmp_path / "strips.csv"
    f.write_text("tlid,reading,why\nA  -1  ,street,dedicated\nB  -2,parcel,deeded\n", encoding="utf-8")
    assert load_street_strips(f) == {"A  -1"}
    assert load_street_strips() is not None


# ---------------------------------------------------------------------------
# s4 -- a public street's end that meets the lot (dead-end-frontage, 2026-12-05)
# ---------------------------------------------------------------------------


def _classify_ends(lot, streets, lots, rows=(), barriers=(), *, drives=(), ends=True):
    """s4 with the fabric, the open-way test and the public street ends
    (`public_dead_ends`). ``streets`` are public centrelines, ``drives``
    private roads (in the midpoint file, not the public one). ``ends=False``
    is s4 before 2026-12-05."""
    from s4_edges import classify_lot, public_dead_ends

    sg = np.array([*streets, *drives], dtype=object)
    wg = np.array(streets, dtype=object)
    plain = np.array([True] * len(streets) + [False] * len(drives))
    lg = np.array([lot, *lots, *rows, *barriers], dtype=object)
    private = np.array([True] * (1 + len(lots)) + [False] * (len(rows) + len(barriers)))
    barrier = np.array([False] * (1 + len(lots) + len(rows)) + [True] * len(barriers))
    extra = {}
    if ends:
        pts, brg = public_dead_ends(wg)
        extra = dict(end_tree=STRtree(pts) if pts else None, end_points=pts, end_bearings=brg)
    return classify_lot(
        lot, STRtree(sg), sg, STREET_THRESHOLD, SIMPLIFY_TOL,
        lot_tree=STRtree(lg), lot_geoms=lg, lot_private=private,
        way_tree=STRtree(wg), way_geoms=wg, lot_barrier=barrier,
        street_limited=np.array([None] * len(sg), dtype=object), street_plain=plain,
        way_limited=np.array([None] * len(wg), dtype=object), **extra,
    )


def _stub_end_lot():
    """1S2E08DB -01100's shape (3711 SE 77th Ave, Portland R5), squared off:
    a 125 x 95 lot whose north line is met by a north-south street ending
    a foot off the lot's north-east corner. The street's 50 ft right-of-way runs
    down to the lot line, so its west half -- 25 ft -- lies on the north
    line's east end, 62.5 ft from that line's midpoint and square to the
    open-way rays' path. Private lots on every other side, and the street
    grid to the south far off."""
    lot = Polygon([(0, 0), (125, 0), (125, 95), (0, 95)])
    stub = LineString([(125, 400), (125, 96)])
    row = shapely.box(100, 95, 150, 400)
    lots = [
        shapely.box(-100, 95, 100, 300),   # north-west, beside the street
        shapely.box(150, 95, 300, 300),    # north-east, across the street
        shapely.box(125, -100, 300, 95),   # east
        shapely.box(-100, -100, 125, 0),   # south
        shapely.box(-100, 0, 0, 95),       # west
    ]
    return lot, stub, row, lots


def _north(r, y=95):
    out = {}
    for x1, y1, x2, y2, cls in r["edges"]:
        if min(y1, y2) > y - 1:
            out[cls] = out.get(cls, 0.0) + abs(x2 - x1)
    return out


def test_a_street_ending_on_a_long_line_off_its_middle_is_frontage_there():
    """The midpoint test missed it (62.5 ft) and the open-way rays, square to
    the line, run down the street beside its centreline and never cross it:
    the lot was landlocked. The street's end is followed to the line, and
    the 25 ft its right-of-way opens onto is a street line, the rest of the
    north line a side line along the neighbour."""
    lot, stub, row, lots = _stub_end_lot()
    before = _classify_ends(lot, [stub], lots, [row], ends=False)
    assert before["tier"] == "D"
    r = _classify_ends(lot, [stub], lots, [row])
    assert r["tier"] != "D"
    north = _north(r)
    assert north["F"] == pytest.approx(25, abs=1)
    assert north["S"] == pytest.approx(100, abs=1)
    assert r["frontage_ft"] == pytest.approx(25, abs=1)
    assert [p is True for p in r["public_way"]] == [e[4] == "F" for e in r["edges"]]


def test_a_street_end_reaches_no_further_than_half_a_right_of_way():
    """With no neighbour beside the street the fabric gap runs the whole
    north line, but the street ending at its east corner reaches 30 ft of it
    (`STREET_END_HALF_ROW_FT`), not 125: a frontage minimum is never met by
    land the street does not reach."""
    lot, stub, row, lots = _stub_end_lot()
    r = _classify_ends(lot, [stub], lots[1:], [row])
    north = _north(r)
    assert north["F"] == pytest.approx(30, abs=1)
    assert north["S"] == pytest.approx(95, abs=1)


def test_a_street_end_in_a_gap_in_the_fabric_is_the_same_street_end():
    """Where the taxlot file draws the right-of-way as nothing, the gap is
    the street's land as a ROADS polygon is."""
    lot, stub, _row, lots = _stub_end_lot()
    r = _classify_ends(lot, [stub], lots)
    assert _north(r)["F"] == pytest.approx(25, abs=1)


def test_a_street_end_short_of_the_line_still_meets_it_over_open_ground():
    """The centreline drawn to the throat of the street, 30 ft short of the
    lot line, with the right-of-way running on to it."""
    lot, _stub, row, lots = _stub_end_lot()
    short = LineString([(125, 400), (125, 125)])
    r = _classify_ends(lot, [short], lots, [row])
    assert _north(r)["F"] == pytest.approx(25, abs=1)


def test_a_street_ending_behind_a_neighbours_lot_is_not_frontage():
    """The end within reach, but the neighbour's lot stands between it and
    the line: nothing opens onto the lot."""
    lot, _stub, _row, lots = _stub_end_lot()
    short = LineString([(125, 400), (125, 125)])
    row = shapely.box(100, 130, 150, 400)
    across = shapely.box(100, 95, 150, 130)
    r = _classify_ends(lot, [short], [*lots, across], [row])
    assert r["tier"] == "D"


def test_a_street_end_beyond_a_river_is_not_frontage():
    lot, _stub, row, lots = _stub_end_lot()
    short = LineString([(125, 400), (125, 130)])
    river = shapely.box(100, 95, 150, 120)
    r = _classify_ends(lot, [short], lots, [shapely.box(100, 120, 150, 400)], [river])
    assert r["tier"] == "D"


def test_a_line_running_beside_a_street_end_is_not_met_by_it():
    """1S118CC00308's shape: the street ends at the lot's corner and a
    private road runs on in an unmapped strip along the west line. The west
    line runs beside the street's end, not across it; the corner touch is
    no frontage on the public street."""
    lot = Polygon([(0, 0), (100, 0), (100, 150), (0, 150)])
    street = LineString([(-20, 450), (-20, 175)])  # ends 25 ft off the corner
    row = shapely.box(-45, 170, 0, 450)
    lots = [shapely.box(0, 150, 200, 400), shapely.box(100, -100, 300, 400),
            shapely.box(-200, -100, 100, 0), shapely.box(-200, 0, -45, 450)]
    r = _classify_ends(lot, [street], lots, [row])
    assert r["tier"] == "D"


def test_a_corner_the_street_land_only_brushes_is_not_frontage():
    """An opening narrower than `STREET_ACROSS_MIN_FT` -- 10 ft of the north
    line -- is no street's end."""
    lot, _stub, _row, lots = _stub_end_lot()
    stub = LineString([(130, 400), (130, 96)])
    row = shapely.box(115, 95, 145, 400)
    lots = [shapely.box(-100, 95, 115, 300), *lots[1:]]
    r = _classify_ends(lot, [stub], lots, [row])
    assert r["tier"] == "D"


def test_a_centreline_drawn_a_foot_into_the_lot_still_ends_on_it():
    """An end a fraction inside the lot polygon (the fabric and the street
    file do not quite meet) is on the line; one drawn deep into the lot is
    a street the lot holds, not one it abuts."""
    lot, _stub, row, lots = _stub_end_lot()
    r = _classify_ends(lot, [LineString([(124, 400), (124, 94.5)])], lots, [row])
    assert _north(r)["F"] == pytest.approx(25, abs=1)
    r = _classify_ends(lot, [LineString([(124, 400), (124, 60)])], lots, [row])
    assert not any(r.get("public_way") or [])


def test_a_bulb_lot_reads_exactly_as_before():
    """The street ends inside the bulb its lots front by the midpoint test:
    nothing is added and no chord is cut."""
    lot = _bulb_lot()
    street = LineString([(0, 0), (0, 300)])
    row = shapely.Point(0, 0).buffer(45.0, quad_segs=32).union(shapely.box(-25, 0, 25, 300))
    before = _classify_ends(lot, [street], [], [row], ends=False)
    after = _classify_ends(lot, [street], [], [row])
    assert after["edges"] == before["edges"]
    assert after["frontage_ft"] == before["frontage_ft"]


def test_a_line_only_a_drive_made_takes_the_public_streets_end():
    """1S2E20AB -09700's shape in reverse: a drive runs along the north line
    (so the midpoint test made it a street line on the drive alone) and the
    public street ends on that line. The stretch it opens onto is the
    public street's; `street_kinds` reads it so whatever drive runs nearer."""
    from s4_edges import street_kinds

    lot, stub, row, lots = _stub_end_lot()
    short = LineString([(125, 400), (125, 140)])
    drive = LineString([(-100, 110), (100, 110)])
    tract = shapely.box(-100, 95, 100, 125)  # the drive's own unbuilt strip
    lots = [tract, shapely.box(-100, 125, 100, 300), *lots[1:]]
    r = _classify_ends(lot, [short], lots, [row], drives=[drive])
    north = [(e, p) for e, p in zip(r["edges"], r["public_way"]) if min(e[1], e[3]) > 94]
    pub = sum(abs(e[2] - e[0]) for e, p in north if p)
    assert pub == pytest.approx(25, abs=1)
    sg = np.array([short, drive], dtype=object)
    lg = np.array([lot, *lots, row], dtype=object)
    kinds = street_kinds(
        [r], [lot], ["LOT"], [(STRtree(sg), sg, np.array([1500, 1700]))], STREET_THRESHOLD,
        STRtree(lg), lg, np.array([True] * (1 + len(lots)) + [False]),
        np.zeros(len(lg)), np.array(["LOT", *["N"] * len(lots), "ROW"], dtype=object),
    )[0]
    assert {k for (e, p), k in zip(north, [k for e, k in zip(r["edges"], kinds)
                                         if min(e[1], e[3]) > 94]) if p} == {"street"}


def test_a_drive_line_on_a_road_too_wide_for_the_midpoint_test_is_the_roads():
    """1N131CB01500's shape (18202 NW Walker Rd, Beaverton): an apartment
    drive inside the lot made its 700 ft north line a street line on the
    drive alone; NW Walker Rd's centreline runs 50.5 ft off the line's
    midpoint, over open right-of-way. The line is the public street's."""
    lot = Polygon([(0, 0), (700, 0), (700, 300), (0, 300)])
    walker = LineString([(-500, 350.5), (1200, 350.5)])
    drive = LineString([(350, 260), (350, 100)])
    lots = [shapely.box(-200, -200, 900, 0), shapely.box(-200, 0, 0, 300),
            shapely.box(700, 0, 900, 300)]
    before = _classify_ends(lot, [walker], lots, drives=[drive], ends=False)
    r = _classify_ends(lot, [walker], lots, drives=[drive])
    assert before["edges"] == r["edges"]
    north = [p for e, p in zip(r["edges"], r["public_way"]) if min(e[1], e[3]) > 299]
    assert north == [True]


def test_the_public_street_ends():
    """An end a private road runs on from is an end (the right-of-way stops
    where the drive begins); an end on a ramp is not; each end carries its
    street's last bearing."""
    from s4_edges import public_dead_ends

    a = LineString([(0, 0), (0, 100)])
    b = LineString([(0, 100), (100, 100)])
    ramp = LineString([(100, 100), (200, 150)])
    pts, brg = public_dead_ends(np.array([a, b, ramp], dtype=object),
                                np.array([None, None, "freeway"], dtype=object))
    got = {(round(p.x), round(p.y)): round(d) for p, d in zip(pts, brg)}
    assert got == {(0, 0): 90}  # (100,100) meets the ramp; (200,150) is the ramp's own


def test_a_street_end_meeting_a_real_lot_line_at_state_plane_coordinates():
    """1S2E08DB -01100, 3711 SE 77th Ave, Portland R5, at real coordinates
    (EPSG:2913, run 142's s1 streets within 200 ft and fabric within 80).
    SE 77th Ave ends at the lot's north-east corner and its right-of-way
    (1S2E08DB -STR) meets the north line's east 25 ft. Before, the lot's
    only street line was 18 ft of the east line along an unnamed drive on
    the lot next door (ACCESS-STREET-UNCONFIRMED, held YELLOW); now the
    25 ft is a street line on SE 77th."""
    import json
    from pathlib import Path

    from s4_edges import classify_lot, limited_kind, public_dead_ends

    d = json.loads((Path(__file__).parent / "fixtures" / "street_end_1S2E08DB_01100.json").read_text())
    lot = shapely.from_wkt(d["lot"])
    st = [s for s in d["streets"] if not s["alley"]]
    sg = np.array([shapely.from_wkt(s["wkt"]) for s in st], dtype=object)
    lim = np.array([limited_kind(s["type"], s["ftype"], s["name"]) for s in st], dtype=object)
    plain = np.array([k is None and s["type"] not in (1700, 1800) for k, s in zip(lim, st)])
    wg, wl = sg[plain], lim[plain]
    lg = np.array([lot] + [shapely.from_wkt(f["wkt"]) for f in d["fabric"]], dtype=object)
    private = np.array([True] + [f["private"] for f in d["fabric"]])
    barrier = np.array([False] + [f["barrier"] for f in d["fabric"]])
    pts, brg = public_dead_ends(wg, wl)
    kw = dict(lot_tree=STRtree(lg), lot_geoms=lg, lot_private=private, way_tree=STRtree(wg),
              way_geoms=wg, lot_barrier=barrier, street_limited=lim, street_plain=plain,
              way_limited=wl)
    before = classify_lot(lot, STRtree(sg), sg, STREET_THRESHOLD, SIMPLIFY_TOL, **kw)
    r = classify_lot(lot, STRtree(sg), sg, STREET_THRESHOLD, SIMPLIFY_TOL, **kw,
                     end_tree=STRtree(pts), end_points=pts, end_bearings=brg)
    assert before["frontage_ft"] == pytest.approx(18.0, abs=1.0)
    top = max(max(e[1], e[3]) for e in r["edges"])
    pub = [e for e, p in zip(r["edges"], r["public_way"]) if p]
    assert len(pub) == 1 and min(pub[0][1], pub[0][3]) > top - 5  # the north line
    assert math.hypot(pub[0][2] - pub[0][0], pub[0][3] - pub[0][1]) == pytest.approx(25, abs=1.5)
    assert r["frontage_ft"] == pytest.approx(18.0 + 25, abs=1.5)
    assert r["tier"] == "B"


# ---------------------------------------------------------------------------
# s4 -- the screen labels odd-shaped lots (Steph 2026-12-05 "Screen decides")
# ---------------------------------------------------------------------------


def _l_lot():
    """A 100 x 100 lot with its back right 65 x 55 cut away (an L), street
    south: concave (0.78 of its hull), so s4 leaves it tier C."""
    lot = Polygon([(0, 0), (100, 0), (100, 45), (35, 45), (35, 100), (0, 100)])
    return lot, [LineString([(-60, -30), (160, -30)])]


def _hand(points, front_idx=(0,)):
    """A tier-C record by hand: ``points`` the ring, the edges from
    ``front_idx`` street lines, every other edge "S"."""
    n = len(points)
    edges = [[*points[i], *points[(i + 1) % n], "F" if i in front_idx else "S"]
             for i in range(n)]
    return {"tier": "C", "tier_why": "13 boundary segments: no rear lot line",
            "edges": edges, "front_bearings": [0.0], "pole": False}


def _cls_at(r, a, b):
    for e in r["edges"]:
        if (round(e[0]), round(e[1]), round(e[2]), round(e[3])) == (*a, *b):
            return e[4]
    raise AssertionError(f"no edge {a}->{b}")


def test_an_l_lot_is_labelled_rear_where_its_lines_face_the_street():
    from s4_edges import screen_labels

    lot, streets = _l_lot()
    r = _classify(lot, streets)
    assert r["tier"] == "C" and "concave outline" in r["tier_why"] and r["pole"] is False
    got = screen_labels(r, "nearly_opposite", geom=lot)
    assert got["tier"] == "A" and got["tier_why"] == ""
    assert got["lines_by"].startswith("nearly_opposite: concave outline")
    assert got["lines_mode"] == "nearly_opposite" and got["irregular_why"] == r["tier_why"]
    assert _cls_at(got, (100, 45), (35, 45)) == "R"     # the notch's back, facing the street
    assert _cls_at(got, (35, 100), (0, 100)) == "R"     # the far back
    assert _cls_at(got, (35, 45), (35, 100)) == "S"
    assert _cls_at(got, (100, 0), (100, 45)) == "S"
    assert got["rear_lines"] == []                      # nearly_opposite draws none
    # imaginary: the same labels plus the 10 ft line at the greatest depth.
    imag = screen_labels(r, "imaginary", geom=lot)
    assert imag["tier"] == "A" and len(imag["rear_lines"]) == 1
    x1, y1, x2, y2 = imag["rear_lines"][0]
    assert y1 > 99 and y2 > 99 and abs(x2 - x1) >= 34


def test_a_peaked_back_has_rear_lines_where_they_touch_no_street_line():
    from s4_edges import screen_labels

    r = _hand([(0, 0), (100, 0), (100, 60), (50, 120), (0, 60)])
    near = screen_labels(r, "nearly_opposite")
    assert near["tier"] == "A"
    assert _cls_at(near, (100, 60), (50, 120)) == "R"
    assert _cls_at(near, (50, 120), (0, 60)) == "R"
    assert _cls_at(near, (100, 0), (100, 60)) == "S"
    assert near["rear_lines"] == []
    opp = screen_labels(r, "opposite")
    assert _cls_at(opp, (50, 120), (0, 60)) == "R" and len(opp["rear_lines"]) == 1
    fb = screen_labels(r, "fallback")
    assert _cls_at(fb, (50, 120), (0, 60)) == "S" and len(fb["rear_lines"]) == 1
    assert fb["lines_by"].startswith("fallback: ")


def test_a_triangle_has_no_rear_line_but_the_imaginary_one():
    from s4_edges import screen_labels

    r = _hand([(0, 0), (100, 0), (50, 100)])
    near = screen_labels(r, "nearly_opposite")
    assert near["tier"] == "A" and near["rear_lines"] == []
    assert [e[4] for e in near["edges"]].count("S") == 2
    imag = screen_labels(r, "imaginary")
    assert imag["tier"] == "A" and len(imag["rear_lines"]) == 1
    x1, y1, x2, y2 = imag["rear_lines"][0]
    assert abs(x2 - x1) == pytest.approx(10.0, abs=0.5) and y1 == pytest.approx(90.0, abs=0.5)


def test_a_flag_lot_is_labelled_but_keeps_the_largest_yard_all_round():
    from s4_edges import screen_labels

    lot = Polygon([(0, 60), (34, 60), (34, 0), (46, 0), (46, 60), (80, 60), (80, 140), (0, 140)])
    r = _classify(lot, [LineString([(-60, -30), (160, -30)])])
    # s4's own pole test wants the shrunk lot in pieces; this pole vanishes
    # whole, so it is the body's width against the pole's that finds it.
    assert r["tier"] == "C" and r["pole"] is False
    got = screen_labels(r, "imaginary", geom=lot)
    assert got["tier"] == "C" and got["tier_why"] == r["tier_why"]
    assert "flag lot" in got["lines_by"] and got["lines_mode"] == "imaginary"
    # A lot whose narrow arm reaches the street and widens behind it too.
    arm = Polygon([(0, 0), (20, 0), (20, 60), (100, 60), (100, 140), (0, 140)])
    r2 = _classify(arm, [LineString([(-60, -30), (160, -30)])])
    assert screen_labels(r2, "nearly_opposite", geom=arm)["tier"] == "C"


def test_wider_behind_is_the_flag_shape():
    from s4_edges import wider_behind

    flag = Polygon([(0, 60), (34, 60), (34, 0), (46, 0), (46, 60), (80, 60), (80, 140), (0, 140)])
    assert wider_behind(flag, [[34, 0, 46, 0, "F"]])
    lot, _ = _l_lot()
    assert not wider_behind(lot, [[0, 0, 100, 0, "F"]])
    assert not wider_behind(lot, [])


def test_a_lot_stays_held_where_the_code_or_the_zone_leaves_no_call():
    from s4_edges import screen_labels

    lot, streets = _l_lot()
    r = _classify(lot, streets)
    held = screen_labels(r, "held", geom=lot, held_why="figure not held")
    assert held["tier"] == "C" and "lines_by" not in held
    assert held["tier_why"].endswith("; figure not held")
    over = screen_labels(r, "imaginary", geom=lot, side_over=True)
    assert over["tier"] == "C" and "lines_by" not in over and "side setback" in over["tier_why"]
    square, sq_streets = _square_lot()
    plain = _classify(square, sq_streets)
    assert screen_labels(plain, "imaginary", geom=square) is plain


def test_side_over_rear_and_the_lot_lines_table():
    from types import SimpleNamespace

    from s4_edges import LABEL_MODES, load_lot_lines, lot_lines_for, side_over_rear

    assert side_over_rear(SimpleNamespace(setback_side_ft=10, setback_rear_ft=5))
    assert not side_over_rear(SimpleNamespace(setback_side_ft=5, setback_rear_ft=15))
    assert not side_over_rear(SimpleNamespace(setback_side_ft=None, setback_rear_ft=5))
    assert not side_over_rear(None)
    table = load_lot_lines()
    assert lot_lines_for(table, "portland")["mode"] == "nearly_opposite"
    assert lot_lines_for(table, "gresham")["mode"] == "imaginary"
    assert lot_lines_for(table, "hillsboro")["mode"] == "held"
    assert "Figure 12.50.130-C" in lot_lines_for(table, "hillsboro")["why"]
    assert lot_lines_for(table, "nowhere")["mode"] == "fallback"
    assert all(e["mode"] in LABEL_MODES for e in table["jurisdictions"].values())


def test_the_lot_lines_table_refuses_an_unknown_mode(tmp_path):
    from s4_edges import load_lot_lines

    bad = tmp_path / "lot_lines.yaml"
    bad.write_text("default: fallback\njurisdictions:\n  x: {mode: guess}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_lot_lines(bad)


def test_a_labelled_lot_read_again_without_a_street_stays_labelled():
    from s4_edges import screen_labels, without_streets

    lot, _ = _l_lot()
    streets = [LineString([(-60, -30), (160, -30)]), LineString([(-30, -60), (-30, 160)])]
    r = _classify(lot, streets)
    got = screen_labels(r, "imaginary", geom=lot)
    assert got["tier"] == "B"
    west = next(i for i, e in enumerate(got["edges"])
                if e[4] == "F" and round(e[0]) == 0 and round(e[2]) == 0)
    alt = without_streets(got, {west})
    assert alt["tier"] in ("A", "B") and alt.get("lines_mode") == "imaginary"
    assert alt["lines_by"].startswith("imaginary: concave outline")


def test_an_imaginary_rear_line_takes_the_rear_setback_in_the_envelope():
    import s5_envelope

    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    edges = [[0, 0, 100, 0, "F"], [100, 0, 100, 100, "S"],
             [100, 100, 0, 100, "S"], [0, 100, 0, 0, "S"]]
    sb = {"F": 10.0, "S": 5.0, "R": 20.0, "A": 0.0}
    plain = s5_envelope.build_envelope(lot, edges, sb, "A")
    with_rear = s5_envelope.build_envelope(lot, edges, sb, "A", rear_lines=[[0, 95, 100, 95]])
    assert with_rear.area < plain.area
    assert with_rear.bounds[3] <= 75.0 + 1e-6


def test_a_curved_front_faces_the_line_across_from_its_ends():
    """A half-round lot: the straight back runs with the chord across the
    curved front's ends, so it is the rear line, not a side."""
    from s4_edges import _front_run_bearings, screen_labels

    arc = [(50 + 50 * math.cos(math.radians(a)), 50 * math.sin(math.radians(a)))
           for a in range(0, 181, 15)]
    n = len(arc)   # the last edge closes the ring along the straight base
    edges = [[*arc[i], *arc[(i + 1) % n], "F" if i < n - 1 else "S"] for i in range(n)]
    assert [round(b) % 180 for b in _front_run_bearings(edges)] == [0]
    r = {"tier": "C", "tier_why": "13 boundary segments: no rear lot line", "edges": edges,
         "front_bearings": [45.0, 135.0], "pole": False}
    got = screen_labels(r, "opposite")
    assert [e[4] for e in got["edges"] if e[4] != "F"] == ["R"]


def test_which_odd_lots_are_measured_for_width():
    """Steph 2026-12-06 (2026-12-06-odd-lot-width-measured): a lot the screen
    labelled is measured on its shape; a flag lot is not."""
    from s4_edges import measure_tier, screen_labels, street_width_ft

    street = [LineString([(-60, -30), (160, -30)])]
    square, _ = _square_lot()
    plain = _classify(square, street)
    assert measure_tier(plain, square, 50.0) == (plain["tier"], False)
    # A pole 12 ft wide is a flag lot: unmeasured whatever the zone asks.
    flag = Polygon([(0, 60), (34, 60), (34, 0), (46, 0), (46, 60), (80, 60), (80, 140), (0, 140)])
    rf = screen_labels(_classify(flag, street), "imaginary", geom=flag)
    assert street_width_ft(flag, rf["edges"], 30.0) < 30.0
    assert measure_tier(rf, flag, 25.0) == ("C", False)
    # A labelled tier-C lot whose street part is wider than 30 ft and the
    # zone's minimum is measured as odd; one narrower than the minimum is not.
    wide = Polygon([(0, 0), (50, 0), (50, 60), (100, 60), (100, 140), (0, 140)])
    rw = dict(_classify(wide, street), tier="C", lines_by="test", pole=False)
    assert street_width_ft(wide, rw["edges"], 60.0) == pytest.approx(50.0, abs=0.2)
    assert measure_tier(rw, wide, 40.0) == ("A", True)
    assert measure_tier(rw, wide, 60.0) == ("C", False)
    assert measure_tier(dict(rw, pole=True), wide, 40.0) == ("C", False)
    # A labelled lot on per-line yards is measured as odd at its own tier.
    assert measure_tier(dict(rw, tier="B"), wide, 60.0) == ("B", True)


# --- a step in one street's line is not a second street (geometry-leftovers) ---

#: 1N129BD14700 (Washington County R-5), moved to the origin: a 55 x 103 ft
#: lot whose west front steps 2.5 ft. Read as two street directions, the lot
#: was a corner lot and both long side lines were rear lines.
_STEPPED = Polygon([
    (105.61, 54.93), (102.86, 0.0), (0.0, 5.2), (1.75, 40.15),
    (4.24, 40.03), (5.24, 60.0), (105.61, 54.93),
])


def _stepped_street(dx: float = 0.0) -> list:
    # The street centreline 30 ft west of the front, running with it.
    return [LineString([(-28.25 + dx, -40.0), (-24.76 + dx, 100.0)])]


def test_a_stepped_front_is_one_street_and_its_sides_are_sides() -> None:
    r = _classify(_STEPPED, _stepped_street())
    classes = [e[4] for e in r["edges"]]
    assert classes.count("F") == 3  # both pieces and the step face the street
    assert r["tier"] == "A" and len(r["front_bearings"]) == 1
    # The two long lines are side lines, the east line the rear.
    longs = [e for e in r["edges"] if math.hypot(e[2] - e[0], e[3] - e[1]) > 90]
    assert [e[4] for e in longs] == ["S", "S"]
    east = [e for e in r["edges"] if min(e[0], e[2]) > 100]
    assert [e[4] for e in east] == ["R"]


def test_joined_steps_names_only_the_step() -> None:
    from s4_edges import joined_steps

    lines = [list(c) for c in zip(_STEPPED.exterior.coords[:-1], _STEPPED.exterior.coords[1:])]
    lines = [[a[0], a[1], b[0], b[1]] for a, b in lines]
    street = [False, False, True, True, True, False]
    assert joined_steps(lines, street) == frozenset({3})
    # A step longer than 10 ft is a second street line, as before.
    long_step = [[0, 0, 0, 40], [0, 40, 12, 40], [12, 40, 12, 90], [12, 90, 100, 90], [100, 90, 100, 0],
                 [100, 0, 0, 0]]
    assert joined_steps(long_step, [True, True, True, False, False, False]) == frozenset()


def test_a_real_corner_keeps_two_streets() -> None:
    # The square lot with a second street along its east side: a corner lot.
    lot, streets = _square_lot()
    r = _classify(lot, [*streets, LineString([(130, -60), (130, 160)])])
    assert r["tier"] == "B" and len(r["front_bearings"]) == 2


def test_without_streets_reads_the_step_as_one_street() -> None:
    from s4_edges import without_streets

    r = _classify(_STEPPED, _stepped_street())
    # Read back as the old two-direction record, then a dropped nothing-street:
    # the re-reading of the lines left keeps the sides as sides.
    old = dict(r, tier="B", edges=[[*e[:4], "R" if e[4] == "S" else e[4]] for e in r["edges"]])
    rear = next(i for i, e in enumerate(r["edges"]) if e[4] == "R")
    alt = without_streets(old, {rear})
    assert alt["tier"] == "A" and len(alt["front_bearings"]) == 1
    assert [e[4] for e in alt["edges"]].count("S") >= 2


# ---------------------------------------------------------------------------
# s4 -- public ground along a line no street was read on (FOLLOWUPS 520)
# ---------------------------------------------------------------------------


def _classify_ground(lot, streets, lots, rows=(), *, barriers=(), unbuilt=False, asked=True, known=None, tlid=""):
    from s4_edges import classify_lot, public_dead_ends

    sg = np.array(streets, dtype=object)
    lg = np.array([lot, *lots, *rows, *barriers], dtype=object)
    private = np.array([True] * (1 + len(lots)) + [False] * (len(rows) + len(barriers)))
    barrier = np.array([False] * (1 + len(lots) + len(rows)) + [True] * len(barriers))
    pts, brg = public_dead_ends(sg)
    return classify_lot(
        lot, STRtree(sg), sg, STREET_THRESHOLD, SIMPLIFY_TOL,
        lot_tree=STRtree(lg), lot_geoms=lg, lot_private=private,
        way_tree=STRtree(sg), way_geoms=sg, lot_barrier=barrier,
        end_tree=STRtree(pts), end_points=pts, end_bearings=brg,
        unbuilt=unbuilt, known=known, tlid=tlid, **(dict(ground_tree=STRtree(sg), ground_geoms=sg) if asked else {}),
    )


#: 300 ft deep, its front on a street to the south; a neighbour on every other
#: side but where a test opens the ground.
_DEEP = Polygon([(0, 0), (100, 0), (100, 300), (0, 300)])
_SOUTH = LineString([(-300, -30), (400, -30)])


def _east(r):
    return [(min(y1, y2), max(y1, y2), c, g)
            for (x1, y1, x2, y2, c), g in zip(r["edges"], r["open_ground"]) if x1 == x2 == 100]


def test_a_street_along_part_of_a_long_line_is_a_street_line_there():
    """1S2E17BA -12400: SE Raymond St runs beside 200 of a 507 ft line, its
    centreline too far from the line's middle for the midpoint test and across
    two of the five rays."""
    side = LineString([(125, -30), (125, 100)])
    lots = [shapely.box(100, 120, 400, 300), shapely.box(-300, 0, 0, 300), shapely.box(-300, 300, 400, 500)]
    rows = [shapely.box(100, 0, 150, 120), shapely.box(-300, -60, 400, 0)]
    before = _classify_ground(_DEEP, [_SOUTH, side], lots, rows, asked=False)
    assert [c for *_, c, _ in _east(before)] == ["S"]
    r = _classify_ground(_DEEP, [_SOUTH, side], lots, rows)
    assert sorted(_east(r)) == [(0, pytest.approx(120, abs=1), "F", "street"),
                                (pytest.approx(120, abs=1), 300, "S", None)]
    assert [bool(p) for p in r["public_way"]] == [g is not None for g in r["open_ground"]]
    assert r["tier"] == "B"


def test_public_ground_with_no_built_street_is_one_only_where_asked():
    """1N2E25BA -01100: a 30 ft right-of-way along the side, no pavement."""
    lots = [shapely.box(130, 0, 400, 300), shapely.box(-300, 0, 0, 300), shapely.box(-300, 300, 400, 500)]
    rows = [shapely.box(100, 0, 130, 300), shapely.box(-300, -60, 400, 0)]
    r = _classify_ground(_DEEP, [_SOUTH], lots, rows)
    assert [(c, g) for *_, c, g in _east(r)] == [("S", None)]
    r = _classify_ground(_DEEP, [_SOUTH], lots, rows, unbuilt=True)
    assert [(c, g) for *_, c, g in _east(r)] == [("F", "unbuilt")]


@pytest.mark.parametrize("east", [
    [shapely.box(100, 0, 400, 300)],      # a neighbour
    [shapely.box(110, 0, 400, 300)],      # a gap no street is as narrow as
])
def test_a_neighbour_or_a_narrow_gap_is_no_street(east):
    lots = [*east, shapely.box(-300, 0, 0, 300), shapely.box(-300, 300, 400, 500)]
    r = _classify_ground(_DEEP, [_SOUTH], lots, [shapely.box(-300, -60, 400, 0)], unbuilt=True)
    assert [(c, g) for *_, c, g in _east(r)] == [("S", None)]


def test_a_river_is_no_street():
    lots = [shapely.box(-300, 0, 0, 300), shapely.box(-300, 300, 400, 500)]
    r = _classify_ground(_DEEP, [_SOUTH], lots, [shapely.box(-300, -60, 400, 0)],
                         barriers=[shapely.box(100, 0, 400, 300)], unbuilt=True)
    assert [(c, g) for *_, c, g in _east(r)] == [("S", None)]


@pytest.mark.parametrize("wide", [0.5, 1, 3])
@pytest.mark.parametrize("street", [True, False])
def test_a_street_ending_behind_a_strip_is_a_strips_line_and_no_street(street, wide):
    """1S2E15AB -01600 and 1S2E14CA -00200: a city's reserve strip lies across
    the whole end of the street. The lot does not touch it (FOLLOWUPS 591)."""
    strip = shapely.box(100, 200, 100 + wide, 240)
    lots = [strip, shapely.box(100, 0, 400, 200), shapely.box(100, 240, 400, 300),
            shapely.box(-300, 0, 0, 300), shapely.box(-300, 300, 400, 500)]
    rows = [shapely.box(100 + wide, 200, 400, 240), shapely.box(-300, -60, 400, 0)]
    streets = [_SOUTH, *([LineString([(400, 220), (110, 220)])] if street else [])]
    r = _classify_ground(_DEEP, streets, lots, rows, unbuilt=True)
    assert [(round(a), round(b), c) for a, b, c, g in _east(r) if g] == [(200, 240, "F")]
    assert {g for *_, g in _east(r)} == {None, "strip"}
    # The county-wide file, which has one reading a lot, keeps the lot's own line.
    r = _classify_ground(_DEEP, streets, lots, rows)
    assert {(c, g) for *_, c, g in _east(r)} == {("S", None)}


def test_a_neighbour_under_part_of_a_street_line_is_no_strip():
    """A strip across a small part of the run leaves the rest on the street."""
    lots = [shapely.box(100, 0, 103, 30), shapely.box(100, 120, 400, 300), _WEST, _NORTH]
    rows = [shapely.box(103, 0, 150, 30), shapely.box(100, 30, 150, 120), _ROW]
    r = _classify_ground(_DEEP, [_SOUTH, LineString([(125, -30), (125, 100)])], lots, rows, unbuilt=True)
    assert "street" in {g for *_, g in _east(r)} and "strip" not in {g for *_, g in _east(r)}


def test_a_street_end_drawn_to_the_strip_itself_is_no_street_either():
    """1S2E14CA -00200 as drawn: the end lies within reach of the line, whose
    own street test then stops at the strip."""
    lots = [shapely.box(100, 200, 103, 240), shapely.box(100, 0, 400, 200), shapely.box(100, 240, 400, 300),
            shapely.box(-300, 0, 0, 300), shapely.box(-300, 300, 400, 500)]
    rows = [shapely.box(103, 200, 400, 240), shapely.box(-300, -60, 400, 0)]
    streets = [_SOUTH, LineString([(400, 220), (103, 220)])]
    assert not [c for *_, c, _ in _east(_classify_ground(_DEEP, streets, lots, rows)) if c == "F"]
    r = _classify_ground(_DEEP, streets, lots, rows, unbuilt=True)
    assert [(round(a), round(b), g) for a, b, c, g in _east(r) if c == "F"] == [(200, 240, "strip")]


# ---------------------------------------------------------------------------
# s4 -- public ground that is no unbuilt street (FOLLOWUPS 534)
# ---------------------------------------------------------------------------

_WEST, _NORTH = shapely.box(-300, 0, 0, 300), shapely.box(-300, 300, 400, 500)
_ROW = shapely.box(-300, -60, 400, 0)


def _known(**kinds):
    from s4_edges import Ground

    return Ground(**kinds)


def _ground_kinds(r):
    return {(c, g) for e, g in zip(r["edges"], r["open_ground"]) if g for c in [e[4]]}


@pytest.mark.parametrize("names", [None, ("SE 136TH AVE",)])
def test_a_jog_in_the_lots_own_street_is_more_of_it_and_no_second_street(names):
    """1S124DB00400: the street's land is 30 ft wider in front of the next
    lot. 1S2E11AC -01300: the same with the lot's own street seen square out."""
    lots = [shapely.box(100, 30, 400, 300), _WEST, _NORTH]
    streets = [_SOUTH] if names is None else [LineString([(-300, -30), (150, -30), (150, 25)])]
    known = _known(names=names or ())
    r = _classify_ground(_DEEP, streets, lots, [_ROW, shapely.box(100, 0, 400, 30)], unbuilt=True, known=known)
    assert _ground_kinds(r) == {("F", "jog")}
    assert len(r["front_bearings"]) == 1  # not a corner lot
    assert [c for *_, c, g in _east(r) if g is None] == ["S"]


def test_a_jog_on_a_street_at_a_slant_ends_where_the_streets_own_land_begins():
    """1S104BD01200: past the jog the next lot is 36 ft deep, and then Murray
    Blvd's own land again."""
    slant = LineString([(-300, -230), (400, 340)])
    row = shapely.box(-300, -60, 400, 500)
    lot = Polygon([(0, 60), (30, 85), (30, 300), (0, 300)])
    near = shapely.box(30, 115, 66, 130)
    r = _classify_ground(lot, [slant], [near, Polygon([(30, 130), (66, 130), (150, 215), (150, 300), (30, 300)]),
                                        shapely.box(-300, 60, 0, 500), shapely.box(0, 300, 400, 500)],
                         [row], unbuilt=True, known=_known(names=("MURRAY BLVD",)))
    assert _ground_kinds(r) == {("F", "jog")}


def test_a_longer_run_or_one_the_ground_goes_on_past_is_no_jog():
    known = _known()
    long = [shapely.box(100, 60, 400, 300), _WEST, _NORTH]
    r = _classify_ground(_DEEP, [_SOUTH], long, [_ROW, shapely.box(100, 0, 400, 60)], unbuilt=True, known=known)
    assert _ground_kinds(r) == {("F", "unbuilt")}
    # The strip turns behind the next lot's corner: it goes somewhere.
    bent = [shapely.box(100, 30, 115, 300), shapely.box(190, 30, 400, 300), _WEST, _NORTH]
    r = _classify_ground(_DEEP, [_SOUTH], bent, [_ROW, shapely.box(100, 0, 400, 30)], unbuilt=True, known=known)
    assert _ground_kinds(r) == {("F", "unbuilt")}


def test_an_alley_wide_strip_is_an_alley_line_unless_it_lines_up_with_a_street():
    """Cornelius: 20 ft of public ground between two rows of lots."""
    lots = [shapely.box(100, 0, 400, 300), _WEST, shapely.box(-300, 320, 400, 500)]
    rows = [_ROW, shapely.box(-300, 300, 400, 320)]
    r = _classify_ground(_DEEP, [_SOUTH], lots, rows, unbuilt=True, known=_known())
    assert _ground_kinds(r) == {("A", "alley")}
    assert r["alley_width_ft"] == pytest.approx(20, abs=0.2)
    assert set("".join(c for c in r["alley_cover"] if c)) == {"0"}  # nothing says a car may use it
    assert len(r["front_bearings"]) == 1
    ahead = LineString([(900, 312), (1200, 312)])
    r = _classify_ground(_DEEP, [_SOUTH], lots, rows, unbuilt=True, known=_known(streets=[ahead]))
    assert _ground_kinds(r) == {("F", "either")}  # an alley or half that street: no record says (FOLLOWUPS 572)
    aside = LineString([(900, 380), (1200, 380)])
    r = _classify_ground(_DEEP, [_SOUTH], lots, rows, unbuilt=True, known=_known(streets=[aside]))
    assert _ground_kinds(r) == {("A", "alley")}


@pytest.mark.parametrize("wide", [25, 50])
def test_a_wider_strip_is_still_an_unbuilt_street(wide):
    lots = [shapely.box(100, 0, 400, 300), _WEST, shapely.box(-300, 300 + wide, 400, 500)]
    rows = [_ROW, shapely.box(-300, 300, 400, 300 + wide)]
    r = _classify_ground(_DEEP, [_SOUTH], lots, rows, unbuilt=True, known=_known())
    assert _ground_kinds(r) == {("F", "unbuilt")}


@pytest.mark.parametrize("wide", [10, 20, 50])
def test_a_public_footpaths_strip_is_a_street_line_of_its_own_kind(wide):
    """1S2E02BB -04800: an alley's width, but the city's street map draws a
    footpath along it. A street line for the yards; `path` says no car uses it."""
    lots = [shapely.box(100, 0, 400, 300), _WEST, shapely.box(-300, 300 + wide, 400, 500)]
    rows = [_ROW, shapely.box(-300, 300, 400, 300 + wide)]
    known = _known(path=frozenset({"X"}))
    r = _classify_ground(_DEEP, [_SOUTH], lots, rows, unbuilt=True, known=known, tlid="X  ")
    assert _ground_kinds(r) == {("F", "path")}
    r = _classify_ground(_DEEP, [_SOUTH], lots, rows, unbuilt=True, known=known, tlid="Y")
    assert ("F", "path") not in _ground_kinds(r)


def test_a_footpath_behind_another_owners_strip_is_a_strips_line():
    """1S2E15AA -04400: a tax lot 3 ft wide stands between the lot and the path."""
    strip = shapely.box(-300, 300, 400, 303)
    lots = [shapely.box(100, 0, 400, 300), _WEST, strip, shapely.box(-300, 320, 400, 500)]
    rows = [_ROW, shapely.box(-300, 303, 400, 320)]
    r = _classify_ground(_DEEP, [_SOUTH], lots, rows, unbuilt=True, known=_known(path=frozenset({"X"})), tlid="X")
    assert _ground_kinds(r) == {("F", "strip")}


def test_a_railroads_or_a_trails_land_is_no_street_and_its_line_an_ordinary_one():
    """11E26AB01200: the track in a 60 ft strip behind the lot. The line keeps
    the yard it had: it is not the lot's ground and no way in."""
    lots = [shapely.box(160, 0, 400, 300), _WEST, _NORTH]
    rows = [_ROW, shapely.box(100, 0, 160, 300)]
    track = LineString([(130, -400), (130, 700)])
    for known in (_known(tracks=[track]), _known(open_land=[rows[1]])):
        r = _classify_ground(_DEEP, [_SOUTH], lots, rows, unbuilt=True, known=known)
        assert _ground_kinds(r) == set() and [c for *_, c, _ in _east(r)] == ["S"]
        assert r["edges"] == _classify_ground(_DEEP, [_SOUTH], lots, rows)["edges"]
    ahead = LineString([(130, 900), (130, 1200)])
    known = _known(tracks=[track], streets=[ahead])
    r = _classify_ground(_DEEP, [_SOUTH], lots, rows, unbuilt=True, known=known, tlid="X")
    assert _ground_kinds(r) == {("F", "unbuilt")}  # it may be half of that street
    known.rail = frozenset({"X"})  # read by hand
    r = _classify_ground(_DEEP, [_SOUTH], lots, rows, unbuilt=True, known=known, tlid="X  ")
    assert _ground_kinds(r) == set()
    # 11E26AB00900: Exeter Dr ends past the track.
    past = LineString([(400, 150), (164, 150)])
    lots = [shapely.box(160, 0, 400, 130), shapely.box(160, 170, 400, 300), _WEST, _NORTH]
    rows = [*rows, shapely.box(160, 130, 400, 170)]
    for tlid, want in (("X", set()), ("Y", {("F", "street")})):
        r = _classify_ground(_DEEP, [_SOUTH, past], lots, rows, unbuilt=True, known=known, tlid=tlid)
        assert _ground_kinds(r) == want


def test_a_parcels_second_piece_is_somebodys_land(tmp_path):
    """32E08AD00400: the lot behind is drawn as two pieces, and s1 kept one."""
    from s4_edges import lost_parts

    lots = [shapely.box(160, 0, 400, 300), _WEST, _NORTH]
    lost = shapely.box(100, 0, 160, 300)
    path = tmp_path / "taxlots.geojson"

    def feature(tlid, *parts):
        return {"type": "Feature", "properties": {"TLID": tlid}, "geometry": shapely.MultiPolygon(parts).__geo_interface__}

    path.write_text(json.dumps({"type": "FeatureCollection", "features": [
        feature("32E08AD00100", shapely.box(1000, 0, 2000, 1000), lost), feature("32E08AD00200", _WEST),
        feature("32E08AD-STR", shapely.box(0, 0, 9, 9), shapely.box(20, 0, 25, 5)),
    ]}), encoding="utf-8")
    owned = lost_parts(path)
    assert [round(g.area) for g in owned] == [60 * 300]
    r = _classify_ground(_DEEP, [_SOUTH], lots, [_ROW], unbuilt=True, known=_known(owned=owned))
    assert _ground_kinds(r) == set() and [c for *_, c, _ in _east(r)] == ["S"]


def test_a_built_street_drawn_into_the_ground_is_a_street():
    """1S4E19BB -06700: 33rd ends in the ground beside the run, not square out
    of any point of it that sees it: a corner of the next lot is between."""
    lots = [shapely.box(100, 0, 400, 200), shapely.box(181, 200, 400, 250), shapely.box(100, 250, 140, 300),
            shapely.box(120, 226, 130, 250), shapely.box(160, 250, 400, 300), _WEST, _NORTH]
    rows = [_ROW, shapely.box(100, 200, 181, 250), shapely.box(140, 250, 160, 300)]

    def kinds(end):
        streets = [_SOUTH, LineString([(150, 299), (150, end)])]
        return _ground_kinds(_classify_ground(_DEEP, streets, lots, rows, unbuilt=True, known=_known()))

    assert kinds(243) == {("F", "street")}
    assert kinds(256) == {("F", "unbuilt")}


def test_a_track_in_a_streets_own_right_of_way_leaves_it_a_street():
    """1N1W12BD -05800: the track runs in N Bradford St's 60 ft."""
    lots = [shapely.box(160, 0, 400, 300), _WEST, _NORTH]
    track = LineString([(130, 0), (130, 300)])
    known = _known(tracks=[track], street=frozenset({"X"}))
    for tlid, want in (("X  ", {("F", "unbuilt")}), ("Y  ", set())):
        r = _classify_ground(_DEEP, [_SOUTH], lots, [_ROW], unbuilt=True, known=known, tlid=tlid)
        assert _ground_kinds(r) == want


# ---------------------------------------------------------------------------
# s4 -- narrow strips the county draws as street land (FOLLOWUPS 572)
# ---------------------------------------------------------------------------


def _strip_behind(wide, drawn=True, read=None, **kw):
    """Public ground ``wide`` ft deep along the whole rear line of `_DEEP`."""
    lots = [shapely.box(100, 0, 400, 300), _WEST, shapely.box(-300, 300 + wide, 400, 600)]
    rows = [_ROW, *([shapely.box(-300, 300, 400, 300 + wide)] if drawn else [])]
    return _classify_ground(_DEEP, [_SOUTH], lots, rows, unbuilt=True, known=_known(**(read or {})), **kw)


@pytest.mark.parametrize("wide", [6.0, 7.1, 9.8, 12.0, 14.99, 15.0])
def test_a_narrow_strip_the_county_draws_as_street_is_counted(wide):
    """1S2E04BA -00200: 9.8 ft of public land along the whole rear line."""
    r = _strip_behind(wide)
    assert _ground_kinds(r) == {("A", "alley")}
    assert r["alley_width_ft"] == pytest.approx(wide, abs=0.1)
    assert len(r["front_bearings"]) == 1


def test_a_strip_that_widens_at_one_end_may_be_an_alley_all_the_same():
    """1S2E04BA -00500: the strip behind its neighbour, opening on the avenue."""
    lots = [shapely.box(100, 0, 400, 300), _WEST, shapely.box(-300, 310, 82, 600), shapely.box(130, 310, 400, 600)]
    r = _classify_ground(_DEEP, [_SOUTH], lots, [_ROW, shapely.box(-300, 300, 400, 310), shapely.box(82, 310, 130, 600)],
                         unbuilt=True, known=_known())
    assert _ground_kinds(r) == {("F", "either")}


def test_a_sliver_or_a_narrow_gap_between_two_lots_is_not():
    assert _ground_kinds(_strip_behind(4.0)) == set()
    assert _ground_kinds(_strip_behind(10.0, drawn=False)) == set()


@pytest.mark.parametrize("wide, counted", [(14.4, False), (14.7, True), (14.99, True), (15.0, True)])
def test_a_gap_of_fifteen_feet_is_not_missed_by_rounding(wide, counted):
    """1N2E33CA -06501: 15.0 ft on the map, 14.99 on the ray."""
    assert bool(_ground_kinds(_strip_behind(wide, drawn=False))) is counted


def test_a_narrow_strip_the_city_records_as_a_footpath_is_a_street_and_no_alley():
    """1S3E06CA -00800: the city's sidewalk record covers the strip beside it."""
    r = _strip_behind(10.0, tlid="1S3E06CA  -00800", read={"street": frozenset({"1S3E06CA  -00800"})})
    assert _ground_kinds(r) == {("F", "unbuilt")}


def _lane_lot(plain, run=9.0, **read):
    """A lot whose street line is on one road (public where ``plain``), with
    ``run`` ft of its rear line on a public street's land behind it."""
    from s4_edges import classify_lot

    behind = LineString([(95.0, 600), (95.0, 330)])
    sg = np.array([_SOUTH, behind], dtype=object)
    lots = [shapely.box(100, 0, 400, 300), _WEST, shapely.box(-300, 300, 100 - run, 500), shapely.box(130, 300, 400, 500)]
    rows = [_ROW, shapely.box(100 - run, 300, 130, 500)]
    lg = np.array([_DEEP, *lots, *rows], dtype=object)
    private = np.array([True] * 5 + [False] * 2)
    return classify_lot(
        _DEEP, STRtree(sg), sg, STREET_THRESHOLD, SIMPLIFY_TOL,
        lot_tree=STRtree(lg), lot_geoms=lg, lot_private=private, way_tree=STRtree(sg[1:]), way_geoms=sg[1:],
        lot_barrier=np.zeros(len(lg), dtype=bool), street_plain=np.array([plain, True]),
        ground_tree=STRtree(sg), ground_geoms=sg, unbuilt=True, known=_known(names=("LANE", "107TH PL"), **read), tlid="L",
    )


def test_a_short_piece_of_street_counts_where_a_private_lane_is_all_the_lot_has():
    """1N2E34BA -07300: 9 ft of the line on 107th Pl, every other street line a
    private lane's. Where the lot has a public street, a piece that short is a
    corner the street behind touches, as it always was."""
    assert _ground_kinds(_lane_lot(plain=False)) == {("F", "street")}
    assert _ground_kinds(_lane_lot(plain=True)) == set()
    assert _ground_kinds(_lane_lot(plain=False, run=2.0)) == set()


def test_a_short_piece_read_by_hand_counts_beside_a_public_street():
    """1S2E15BC -07900: 8 ft of the back line on a street, a front line of a
    lot whose other street is public. By name only: 800 such corners are not."""
    assert _ground_kinds(_lane_lot(plain=True, piece=frozenset({"L"}))) == {("F", "street")}
    assert _ground_kinds(_lane_lot(plain=True, piece=frozenset({"M"}))) == set()


def test_the_strips_read_by_hand_say_what_and_why():
    import csv

    from s4_edges import GROUND_READ_PATH

    rows = list(csv.DictReader(GROUND_READ_PATH.open(encoding="utf-8", newline="")))
    assert rows and all(r["is"] in ("rail", "unbuilt", "piece", "path") and "read 20" in r["why"] for r in rows)
    assert len({r["tlid"] for r in rows}) == len(rows)
