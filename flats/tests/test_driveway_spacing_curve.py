"""Driveway spacing off a street the lot line does not run beside point by
point (lane drive-unread-3, FOLLOWUPS 247 c).

Two strict second readings of a street lot line's class, each leaving the
line unread wherever it is not sure:

* along a curve (:func:`flats.geom.driveway_spacing.curve_reading`): the one
  street that runs along the whole of a lot line drawn as a chord across a
  bend, within a set offset and angle at every sample point. A skewed
  street, a stub ending at the line, or two streets along it read nothing;
  a street meeting round the bend that the frontage's junctions miss holds
  the frontage unread (:func:`~flats.geom.driveway_spacing.
  curve_junctions_missed`).
* between a divided street's carriageways
  (:func:`flats.geom.driveway_spacing.divided_reading`): Metro draws the
  two one-way carriageways, the city's TSP map one line down the middle.
"""

from __future__ import annotations

import json
import math

import pytest
from shapely.geometry import LineString, Point, box

from flats.geom import driveway_spacing as ds
from flats.geom.durham_apron import Junction, StreetNetwork
from flats.geom.edges import Edge, EdgeClass, bearing_deg
from flats.geom.street_class import build
from flats.tests.test_utility_easement import X0, Y0

pytestmark = pytest.mark.unit

PORTLAND = "or/multnomah/portland"

#: The lot: 100 ft of frontage on its south line, 100 ft deep.
FRONT = (X0, Y0, X0 + 100, Y0)
LOT = box(X0, Y0, X0 + 100, Y0 + 100)
FAR = LineString(((X0 - 3000, Y0 + 3000), (X0 - 2000, Y0 + 3000)))


def _arc(cx: float, cy: float, r: float, start: float, stop: float, n: int = 60) -> LineString:
    """A circular arc, ``start`` to ``stop`` degrees anticlockwise from east."""
    return LineString(
        [
            (cx + r * math.cos(math.radians(start + (stop - start) * k / n)),
             cy + r * math.sin(math.radians(start + (stop - start) * k / n)))
            for k in range(n + 1)
        ]
    )


#: A street bending round the lot's front: radius 40 ft, 15 ft off the lot
#: line's middle. At the line's first and last sample points the street
#: runs 36 degrees off it, past the 30-degree point-by-point tolerance.
BEND = _arc(X0 + 50, Y0 - 55, 40.0, 10.0, 170.0)


def _map(streets, tsp=(), *, names=None, by_name: bool = False, unlisted=None):
    lines = [FAR, *(g for g, _ in tsp)]
    return build(
        [PORTLAND],
        lines,
        ["other" for _ in lines],
        ["" for _ in lines],
        [g for g, _ in streets],
        names or ["" for _ in streets],
        [t for _, t in streets],
        [0, *(r for _, r in tsp)],
        unlisted=unlisted,
        key="street_class_test",
        by_name=by_name,
    )


def _chain(edge=FRONT) -> tuple[Edge, ...]:
    x1, y1, x2, y2 = edge
    return (Edge(x1, y1, x2, y2, math.hypot(x2 - x1, y2 - y1), bearing_deg(x1, y1, x2, y2), EdgeClass.front),)


# --- along a curve ----------------------------------------------------------


def test_a_bend_running_along_the_whole_line_is_read() -> None:
    cmap = _map([(BEND, 1500)], [(BEND, 2)])
    # Point by point the line's end points have no street beside them.
    assert ds.line_rank(FRONT, cmap) is None
    rank, why = ds.curve_reading(FRONT, cmap, LOT)
    assert (rank, why) == (2, "read along the curve")
    how: set[str] = set()
    assert ds.chain_class(_chain(), cmap, ds.rules_for(PORTLAND), LOT, how) == "district_collector"
    assert how == {"curve"}


def test_without_the_lot_the_curve_is_not_read() -> None:
    cmap = _map([(BEND, 1500)], [(BEND, 2)])
    assert ds.curve_reading(FRONT, cmap, None) == (None, "no lot polygon")
    assert ds.chain_class(_chain(), cmap, ds.rules_for(PORTLAND)) is None


def test_a_skewed_street_is_not_read() -> None:
    # A straight street 40 degrees off the lot line, 15 ft under its middle:
    # its run between the feet is far off the line's bearing.
    t = math.radians(40.0)
    mid = (X0 + 50, Y0 - 15)
    skew = LineString(((mid[0] - 300 * math.cos(t), mid[1] - 300 * math.sin(t)),
                       (mid[0] + 300 * math.cos(t), mid[1] + 300 * math.sin(t))))
    cmap = _map([(skew, 1500)], [(skew, 2)])
    rank, why = ds.curve_reading(FRONT, cmap, LOT)
    assert rank is None, why
    assert ds.chain_class(_chain(), cmap, ds.rules_for(PORTLAND), LOT) is None


def test_a_t_junction_stub_does_not_count() -> None:
    # A street meeting the lot line square on and ending 15 ft short of it:
    # every point's foot is its end, or the street turned off the line.
    stub = LineString(((X0 + 50, Y0 - 15), (X0 + 50, Y0 - 400)))
    cmap = _map([(stub, 1500)], [(stub, 2)])
    rank, why = ds.curve_reading(FRONT, cmap, LOT)
    assert rank is None
    assert why in {"past the street's end", "turned off the lot line"}
    assert ds.chain_class(_chain(), cmap, ds.rules_for(PORTLAND), LOT) is None


def test_two_streets_along_the_line_leave_it_unread() -> None:
    other = LineString([(x, y - 12.0) for x, y in BEND.coords])
    cmap = _map([(BEND, 1500), (other, 1500)], [(BEND, 2), (other, 2)])
    rank, why = ds.curve_reading(FRONT, cmap, LOT)
    assert rank is None
    assert (rank, why) == (None, "more than one street along the line")


def test_feet_reading_two_classes_leave_it_unread() -> None:
    west = LineString(BEND.coords[30:])
    east = LineString(BEND.coords[:31])
    # One street (the same name across the node), two classes along it.
    cmap = _map([(west, 1500), (east, 1500)], [(west, 2), (east, 1)], names=["SE BEND DR", "SE BEND DR"])
    rank, why = ds.curve_reading(FRONT, cmap, LOT)
    assert (rank, why) == (None, "the street's class not read")


def test_a_street_beside_every_point_keeps_the_point_by_point_reading() -> None:
    straight = LineString(((X0 - 300, Y0 - 15), (X0 + 400, Y0 - 15)))
    cmap = _map([(straight, 1500)], [(straight, 2)])
    assert ds.line_rank(FRONT, cmap) == 2
    assert ds.curve_reading(FRONT, cmap, LOT) == (None, "a street beside every point")
    how: set[str] = set()
    assert ds.chain_class(_chain(), cmap, ds.rules_for(PORTLAND), LOT, how) == "district_collector"
    assert how == set()


def test_a_street_meeting_round_the_bend_holds_the_frontage() -> None:
    # A street leaves the bend near its west end, where the bend runs
    # 60 degrees off the frontage: not a centreline the junctions read.
    x, y = BEND.coords[40]
    leg = LineString(((x, y), (x - 200, y + 200)))
    network = StreetNetwork.build([BEND, leg], ["SE BEND DR", "SE LEG ST"])
    chain = _chain()
    assert ds.curve_junctions_missed(chain, network, [], 200.0)
    found = [Junction(0.0, 30.0, (x, y), ("SE LEG ST",))]
    assert not ds.curve_junctions_missed(chain, network, found, 200.0)
    # Out of reach, nothing is held.
    assert not ds.curve_junctions_missed(chain, network, [], 1.0)


def test_a_lot_read_along_a_curve_says_so() -> None:
    cmap = _map([(BEND, 1500)], [(BEND, 0)])
    edges = json.dumps(
        [
            [*FRONT, "F"],
            [X0 + 100, Y0, X0 + 100, Y0 + 100, "S"],
            [X0 + 100, Y0 + 100, X0, Y0 + 100, "R"],
            [X0, Y0 + 100, X0, Y0, "S"],
        ]
    )
    network = StreetNetwork.build([BEND], ["SE BEND DR"])
    answer, why = ds.read_lot(edges, [0.0], network, cmap, ds.rules_for(PORTLAND))
    assert answer == ds.CLEAR, why
    assert why.startswith("street read along a curve: local_service: clear"), why


# --- between a divided street's carriageways ------------------------------

NEAR = LineString(((X0 - 400, Y0 - 15), (X0 + 500, Y0 - 15)))
FARSIDE = LineString(((X0 + 500, Y0 - 95), (X0 - 400, Y0 - 95)))
MIDDLE = LineString(((X0 - 400, Y0 - 55), (X0 + 500, Y0 - 55)))
NAMES = ["E BIG ST", "E BIG ST"]


def test_a_divided_street_reads_the_line_between_its_carriageways() -> None:
    cmap = _map([(NEAR, 1400), (FARSIDE, 1400)], [(MIDDLE, 1)], names=NAMES)
    # The middle line is 40 ft off the near carriageway: point by point,
    # past where a TSP line is taken to lie on it.
    assert ds.line_rank(FRONT, cmap) is None
    assert ds.divided_reading(FRONT, cmap) == (1, "read between the carriageways")
    how: set[str] = set()
    cls = ds.chain_class(_chain(), cmap, ds.rules_for(PORTLAND), LOT, how)
    assert cls == "traffic_access_neighborhood_collector"
    assert how == {"divided"}


def test_no_far_carriageway_no_divided_reading() -> None:
    cmap = _map([(NEAR, 1400)], [(MIDDLE, 1)], names=NAMES[:1])
    assert ds.divided_reading(FRONT, cmap) == (None, "no single far carriageway")


def test_a_far_street_of_another_name_is_not_a_carriageway() -> None:
    cmap = _map([(NEAR, 1400), (FARSIDE, 1400)], [(MIDDLE, 1)], names=["E BIG ST", "E OTHER ST"])
    assert ds.divided_reading(FRONT, cmap)[0] is None


def test_a_line_past_the_far_carriageway_is_not_read() -> None:
    beyond = LineString(((X0 - 400, Y0 - 115), (X0 + 500, Y0 - 115)))
    cmap = _map([(NEAR, 1400), (FARSIDE, 1400)], [(beyond, 1)], names=NAMES)
    assert ds.divided_reading(FRONT, cmap) == (None, "no TSP line between the carriageways")


def test_carriageways_too_far_apart_are_not_one_street() -> None:
    wide = LineString(((X0 + 500, Y0 - 145), (X0 - 400, Y0 - 145)))
    cmap = _map([(NEAR, 1400), (wide, 1400)], [(MIDDLE, 1)], names=NAMES)
    assert ds.divided_reading(FRONT, cmap)[0] is None


def test_an_unranked_middle_line_is_not_read() -> None:
    cmap = _map([(NEAR, 1400), (FARSIDE, 1400)], [(MIDDLE, None)], names=NAMES)
    assert ds.divided_reading(FRONT, cmap) == (None, "the middle line's class not read")


def test_a_map_read_by_name_never_takes_the_divided_reading() -> None:
    cmap = _map([(NEAR, 1400), (FARSIDE, 1400)], [(MIDDLE, 1)], names=NAMES, by_name=True)
    assert ds.divided_reading(FRONT, cmap) == (None, "a map read by name")


def test_the_middle_reading_needs_a_point_on_each_carriageway() -> None:
    # The point is the lot line's; a far carriageway behind the lot is not one.
    behind = LineString(((X0 + 500, Y0 + 130), (X0 - 400, Y0 + 130)))
    cmap = _map([(NEAR, 1400), (behind, 1400)], [(MIDDLE, 1)], names=NAMES)
    assert ds.divided_reading(FRONT, cmap)[0] is None
    assert Point(X0, Y0).distance(behind) > 0
