"""Driveway spacing at a street end, three readings added (FOLLOWUPS 247,
lane street-end-247, 2026-12-13).

The driveway-street-end reading (2026-12-05) left three kinds of street-end
frontage unread that its own geometry can answer:

* a centreline drawn a foot or two past the lot line it ends on (the end
  falls just inside the lot): read as on the line, up to
  :data:`~flats.geom.driveway_spacing.END_OPEN_CROSS_FT`;
* a class map drawn short of a cul-de-sac's bulb, or bending into it, so the
  stretch just back from the end reads nothing: the stem is read on the next
  stretches back, never within ``CROSS_FROM_FT`` of its first intersection;
* a frontage whose nearest point is inside an intersection's figure while
  an apron farther along it is not: the apron is placed, on the lines that
  face the end only.

Anything doubtful stays unread, never blocked.
"""

from __future__ import annotations

import json
import math

import pytest
from shapely.geometry import LineString, Point, box

from flats.geom import driveway_spacing as ds
from flats.geom.durham_apron import StreetNetwork
from flats.geom.edges import Edge, EdgeClass
from flats.geom.street_class import build
from flats.tests.test_utility_easement import X0, Y0

pytestmark = pytest.mark.unit

TIGARD = "or/washington/tigard"
PUBLIC = 1500

# The subject lot: 100 ft of frontage along y = Y0, 200 ft deep to the north.
EDGES = json.dumps(
    [
        [X0, Y0, X0 + 100, Y0, "F"],
        [X0 + 100, Y0, X0 + 100, Y0 + 200, "S"],
        [X0 + 100, Y0 + 200, X0, Y0 + 200, "R"],
        [X0, Y0 + 200, X0, Y0, "S"],
    ]
)


def _scene(
    stem_x: float,
    end_y: float,
    stem_len: float,
    cross_rank: int,
    *,
    mapped_from: float = 0.0,
    lots: list = (),
):
    """A local stub ("ELM CT") running north from a cross street ("MAIN ST",
    two lines noded at the stub's foot) and ending at ``end_y``. The class
    map, matched by position, draws the stub only up to ``mapped_from`` feet
    short of its end."""
    jy = end_y - stem_len
    stem = LineString(((stem_x, jy), (stem_x, end_y)))
    west = LineString(((X0 - 600, jy), (stem_x, jy)))
    east = LineString(((stem_x, jy), (X0 + 700, jy)))
    lines = [stem, west, east]
    names = ["ELM CT", "MAIN ST", "MAIN ST"]
    drawn_stem = LineString(((stem_x, jy), (stem_x, end_y - mapped_from)))
    cmap = build(
        [TIGARD],
        [drawn_stem, west, east],
        ["", "", ""],
        names,
        [drawn_stem, west, east],
        names,
        [PUBLIC, PUBLIC, PUBLIC],
        [0, cross_rank, cross_rank],
        key="street_class_tigard",
        access=False,
        by_name=False,
    )
    network = StreetNetwork.build(lines, names)
    ends = ds.StreetEnds.build(network, [PUBLIC] * 3, [False] * 3)
    # The stub's neighbours: lots 20 ft either side of its centreline.
    fabric = ds.Fabric.build(
        [
            box(stem_x - 120, jy + 30, stem_x - 20, min(end_y, Y0) - 5),
            box(stem_x + 20, jy + 30, stem_x + 120, min(end_y, Y0) - 5),
            *lots,
        ]
    )
    return network, cmap, ends, fabric


def _read(*args, **kw) -> tuple[str, str]:
    network, cmap, ends, fabric = _scene(*args, **kw)
    return ds.read_lot(EDGES, [0.0], network, cmap, ds.rules_for(TIGARD), fabric=fabric, ends=ends)


# --- an end drawn just inside the lot ---------------------------------------


def test_an_end_drawn_two_feet_into_the_lot_is_read_on_its_line() -> None:
    # TDC 18.920.030.I.2: 150 ft from a collector's right-of-way line; the
    # junction 400 ft off clears 150 + 40 + 40.
    answer, why = _read(X0 + 50, Y0 + 2, 400.0, 2)
    assert answer == ds.CLEAR, why
    assert "street end" in why


def test_an_end_drawn_deep_into_the_lot_stays_unread() -> None:
    # Eight feet in, past END_OPEN_CROSS_FT: the street is not plainly
    # ending against the lot (it may run on as the lot's own drive).
    assert ds.END_OPEN_CROSS_FT < 8.0
    answer, why = _read(X0 + 50, Y0 + 8, 400.0, 2)
    assert answer == ds.UNREAD, why


def test_an_end_just_inside_the_lot_still_faces_the_short_stub_rule() -> None:
    # The end on the line, but the collector junction 120 ft off: unread.
    answer, why = _read(X0 + 50, Y0 + 2, 120.0, 2)
    assert answer == ds.UNREAD, why


# --- a stem whose map stops short of the end --------------------------------


def test_a_map_drawn_short_of_the_end_reads_the_stem_further_back() -> None:
    # The map stops 50 ft short of the end: the 20-60 ft stretch reads
    # nothing, the 60-100 ft stretch reads the stub local.
    answer, why = _read(X0 + 50, Y0 - 20, 400.0, 2, mapped_from=50.0)
    assert answer == ds.CLEAR, why
    assert "local at a street end" in why


def test_a_short_stem_is_never_read_off_its_cross_street() -> None:
    # A 90 ft stub whose map stops 50 ft short: the next stretch back
    # (60-100 ft) would reach the junction, so no stretch is read.
    network, cmap, ends, fabric = _scene(X0 + 50, Y0 - 20, 90.0, 2, mapped_from=50.0)
    k = min(range(len(ends.ends)), key=lambda i: Point(ends.ends[i]).distance(Point(X0 + 50, Y0 - 20)))
    stem, _ = ds._stem(ends, network, k)
    assert ds._stem_rank(stem, cmap) is None
    answer, why = ds.read_lot(EDGES, [0.0], network, cmap, ds.rules_for(TIGARD), fabric=fabric, ends=ends)
    assert answer == ds.UNREAD, why


def test_the_busiest_stretch_read_is_kept() -> None:
    # The first stretch reads nothing; two stretches back read local and a
    # collector: the collector is kept.
    stem = LineString(((X0, Y0), (X0, Y0 - 300)))
    far = LineString(((X0, Y0 - 100), (X0, Y0 - 300)))
    near = LineString(((X0, Y0 - 60), (X0, Y0 - 100)))
    cmap = build(
        [TIGARD],
        [near, far],
        ["", ""],
        ["ELM CT", "ELM CT"],
        [near, far],
        ["ELM CT", "ELM CT"],
        [PUBLIC, PUBLIC],
        [0, 2],
        key="street_class_tigard",
        access=False,
        by_name=False,
    )
    assert ds._stem_rank(stem, cmap) == 2


# --- the apron placed along the frontage -------------------------------------


def test_an_apron_away_from_the_junction_clears() -> None:
    # The stub ends at the lot's west corner; the collector junction 242 ft
    # below the end is 222 ft from the frontage's nearest point, inside the
    # 230 ft needed, but an apron at the east end (75-95 ft along) lies
    # sqrt(75^2 + 222^2) = 234 ft off.
    answer, why = _read(X0, Y0 - 20, 202.0, 2)
    assert answer == ds.CLEAR, why
    assert "clear for an apron" in why


def test_no_apron_clears_when_the_whole_frontage_is_short() -> None:
    # 212 ft: the far end of an apron is at most sqrt(95^2 + 212^2) = 232 ft
    # off, its near edge sqrt(75^2 + 212^2) = 225 ft: inside 230.
    answer, why = _read(X0, Y0 - 20, 192.0, 2)
    assert answer == ds.UNREAD, why


def _edge(x1: float, y1: float, x2: float, y2: float) -> Edge:
    length = math.hypot(x2 - x1, y2 - y1)
    bearing = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0
    return Edge(x1, y1, x2, y2, length, bearing, EdgeClass.front)


def test_end_apron_keeps_to_the_lines_at_the_end() -> None:
    # Two lines: 0-100 ft and 100-200 ft along y = 0. A junction at the
    # origin needs 150 ft: only an apron past 150 ft clears, on the second
    # line. Marked as a street's own frontage, the second takes no apron.
    chain = [_edge(0, 0, 100, 0), _edge(100, 0, 200, 0)]
    held = [(Point(0, 0), 150.0)]
    assert ds.end_apron(chain, held) == pytest.approx(150.0)
    assert ds.end_apron(chain, held, [False, True]) == pytest.approx(150.0)
    assert ds.end_apron(chain, held, [True, False]) is None


def test_end_apron_needs_joined_lines() -> None:
    chain = [_edge(0, 0, 100, 0), _edge(105, 0, 200, 0)]
    assert ds.end_apron(chain, [(Point(0, 0), 10.0)]) is None


def test_end_apron_needs_room_for_an_apron() -> None:
    chain = [_edge(0, 0, 8, 0)]
    assert ds.end_apron(chain, []) is None
