"""Driveway spacing read where it was unread (lane driveway-unread-2, 2026-12-05).

The cross street's half right-of-way at a corner lot is measured off the lot
itself: a tax lot is private land, so the cross street's right-of-way line is
no farther from its centreline than the lot's own corner.
"""

from __future__ import annotations

import json

import pytest
from shapely.geometry import LineString

from flats.geom import driveway_spacing as ds
from flats.geom.durham_apron import StreetNetwork
from flats.geom.edges import Edge, bearing_deg
from flats.geom.street_class import build
from flats.tests.test_utility_easement import X0, Y0

pytestmark = pytest.mark.unit

TIGARD = "or/washington/tigard"


def _edge(x1: float, y1: float, x2: float, y2: float) -> Edge:
    from flats.geom.edges import EdgeClass

    length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
    return Edge(x1, y1, x2, y2, length, bearing_deg(x1, y1, x2, y2), EdgeClass.front)


# --- lot_half_width --------------------------------------------------------


def test_a_junction_past_the_lot_corner_takes_the_lot_gap() -> None:
    chain = (_edge(0, 0, 100, 0),)
    # Cross centreline 28 ft before the lot's corner: its right-of-way line
    # is at most 28 ft out, less than the 40 ft default.
    assert ds.lot_half_width(chain, -28.0, 40.0) == pytest.approx(28.0)
    # And past the far end.
    assert ds.lot_half_width(chain, 130.0, 40.0) == pytest.approx(30.0)


def test_a_measured_width_smaller_than_the_gap_stands() -> None:
    chain = (_edge(0, 0, 100, 0),)
    assert ds.lot_half_width(chain, -35.0, 25.0) == pytest.approx(25.0)


def test_a_lot_drawn_into_the_road_keeps_the_row_width() -> None:
    chain = (_edge(0, 0, 100, 0),)
    # The lot stops 10 ft from the cross centreline (inside any right-of-way):
    # it may be drawn into the road; the width the row holds stands.
    assert ds.lot_half_width(chain, -10.0, 40.0) == pytest.approx(40.0)


def test_a_junction_inside_the_frontage_keeps_the_row_width() -> None:
    chain = (_edge(0, 0, 100, 0),)
    # The top of a "T": the stem meets across the street, mid-frontage.
    assert ds.lot_half_width(chain, 50.0, 40.0) == pytest.approx(40.0)


def test_a_rounded_corner_is_measured_from_the_end_of_the_straight_run() -> None:
    # A 12 ft corner chord turned 45 degrees at the start, then 100 ft of
    # straight frontage: the corner of the straight run is 12 * cos(45) ...
    # along the chain the chord counts its own length, 12 ft.
    chain = (_edge(-8.485, -8.485, 0, 0), _edge(0, 0, 100, 0))
    # Cross centreline 20 ft before the chain's start: gap 20, room 32.
    assert ds.lot_half_width(chain, -20.0, 40.0) == pytest.approx(32.0, abs=0.01)


# --- read through a lot ----------------------------------------------------


def _tigard_map(front: LineString, cross: LineString, front_rank: int, cross_rank: int):
    return build(
        [TIGARD],
        [front, cross],
        ["", ""],
        ["MAIN ST", "OAK ST"],
        [front, cross],
        ["MAIN ST", "OAK ST"],
        [1500, 1500],
        [front_rank, cross_rank],
        key="street_class_tigard",
        access=False,
        by_name=True,
    )


def _read(w: float, gap: float) -> tuple[str, str]:
    """A local frontage ``w`` ft long, a collector's centreline ``gap`` ft
    west of the lot (TDC 18.920.030.I.2: 150 ft from its right-of-way line)."""
    edges = json.dumps(
        [
            [X0, Y0, X0 + w, Y0, "F"],
            [X0 + w, Y0, X0 + w, Y0 + 200, "S"],
            [X0 + w, Y0 + 200, X0, Y0 + 200, "R"],
            [X0, Y0 + 200, X0, Y0, "S"],
        ]
    )
    front = LineString(((X0 - 600, Y0 - 20), (X0 + w + 600, Y0 - 20)))
    cross = LineString(((X0 - gap, Y0 - 300), (X0 - gap, Y0 + 300)))
    network = StreetNetwork.build([front, cross], ["MAIN ST", "OAK ST"])
    cmap = _tigard_map(front, cross, 0, 2)
    return ds.read_lot(edges, [0.0], network, cmap, ds.rules_for(TIGARD))


def test_a_corner_measured_off_the_lot_clears() -> None:
    # 180 ft of frontage, the collector's centreline 25 ft off the lot's
    # corner. At the 40 ft default the apron would start 165 ft along (past
    # the 175 ft inset end): unread. Measured off the lot, 25 ft: it starts
    # at 150 and ends at 170.
    answer, why = _read(180.0, 25.0)
    assert answer == ds.CLEAR, why


def test_a_corner_too_close_to_measure_stays_unread() -> None:
    # The lot stops 10 ft from the collector's centreline: not measured off
    # the lot, the 40 ft default holds, the apron cannot clear: unread.
    answer, why = _read(180.0, 10.0)
    assert answer == ds.UNREAD, why


def test_a_corner_short_of_the_figure_is_still_unread_or_blocked() -> None:
    # 120 ft: even measured off the lot (25 ft) the apron needs 175 ft.
    answer, why = _read(120.0, 25.0)
    assert answer in (ds.UNREAD, ds.BLOCKED), why


# --- fabric_half_width -------------------------------------------------------


def _cross(gap_left: float, gap_right: float, *, length: float = 200.0) -> tuple:
    """A north-running cross street at x=0 from y=0, with a row of lots
    ``gap_left`` ft west and ``gap_right`` ft east of its centreline."""
    from shapely.geometry import box

    network = StreetNetwork.build([LineString([(0, 0), (0, length)])], ["SE CROSS ST"])
    lots = [box(-gap_left - 100, y, -gap_left, y + 50) for y in range(0, int(length), 50)]
    lots += [box(gap_right, y, gap_right + 100, y + 50) for y in range(0, int(length), 50)]
    return network, ds.Fabric.build(lots)


def test_the_fabric_reads_the_farther_side() -> None:
    network, fabric = _cross(25.0, 30.0)
    assert ds.fabric_half_width(network, [0], (0.0, 100.0), fabric) == pytest.approx(30.0)


def test_a_lot_drawn_into_the_road_is_unmeasured() -> None:
    network, fabric = _cross(5.0, 30.0)
    assert ds.fabric_half_width(network, [0], (0.0, 100.0), fabric) is None


def test_a_reading_narrower_than_a_forty_foot_street_is_unmeasured() -> None:
    network, fabric = _cross(15.0, 15.0)
    assert ds.fabric_half_width(network, [0], (0.0, 100.0), fabric) is None


def test_a_street_with_too_few_places_read_is_unmeasured() -> None:
    # A 50 ft stub: only one place (40 ft one way) lies on the line.
    network, fabric = _cross(25.0, 25.0, length=50.0)
    assert ds.fabric_half_width(network, [0], (0.0, 0.0), fabric) is None


def test_one_junction_reads_each_cross_street_its_own_width() -> None:
    # A narrow street (25 ft half) along y=100 crosses a wide one (35 ft half)
    # along x=0. A lot on the narrow street reads the wide one at the junction,
    # a lot on the wide street reads the narrow one: the same point, two
    # different answers, whichever lot is read first (rel18-repro 2026-12-11:
    # the memo keyed by the point alone gave the second lot the first's).
    from shapely.geometry import box

    network = StreetNetwork.build(
        [LineString([(0, -200), (0, 400)]), LineString([(-300, 100), (300, 100)])],
        ["SE WIDE AVE", "SE NARROW ST"],
    )
    lots = []
    for qx, qy in ((-1, -1), (-1, 1), (1, -1), (1, 1)):
        x0 = 35.0 if qx > 0 else -35.0 - 200.0
        y0 = 100.0 + 25.0 if qy > 0 else 100.0 - 25.0 - 200.0
        lots += [box(x0 + i * 50, y0 + j * 50, x0 + i * 50 + 50, y0 + j * 50 + 50) for i in range(4) for j in range(4)]
    point = (0.0, 100.0)
    wide_first = ds.Fabric.build(lots)
    assert ds.fabric_half_width(network, [0], point, wide_first) == pytest.approx(35.0)
    assert ds.fabric_half_width(network, [1], point, wide_first) == pytest.approx(25.0, abs=0.5)
    narrow_first = ds.Fabric.build(lots)
    assert ds.fabric_half_width(network, [1], point, narrow_first) == pytest.approx(25.0, abs=0.5)
    assert ds.fabric_half_width(network, [0], point, narrow_first) == pytest.approx(35.0)


def test_no_fabric_is_unmeasured() -> None:
    network, _ = _cross(25.0, 25.0)
    assert ds.fabric_half_width(network, [0], (0.0, 100.0), None) is None


# --- cross_abuts_lot ----------------------------------------------------------


def test_a_cross_street_on_the_lots_side_abuts_it() -> None:
    # Frontage street along y=0, the lot north of it (front line at y=25);
    # the cross street runs north from (-20, 0) past the lot's corner.
    chain = (_edge(0, 25, 100, 25),)
    network = StreetNetwork.build([LineString([(-20, -100), (-20, 200)])], ["SE CROSS ST"])
    assert ds.cross_abuts_lot(chain, network, [0], (-20.0, 0.0))


def test_a_t_stem_from_across_the_street_does_not_abut_it() -> None:
    # The stem meets the frontage street from the south: its right-of-way is
    # on the far side, and the lot's corner says nothing of its width.
    chain = (_edge(0, 25, 100, 25),)
    network = StreetNetwork.build([LineString([(-20, -200), (-20, 0)])], ["SE STEM AVE"])
    assert not ds.cross_abuts_lot(chain, network, [0], (-20.0, 0.0))
