"""A lot's width where it is enough whichever street line is the front
(FOLLOWUPS 328; :mod:`flats.geom.any_front_width`)."""

from __future__ import annotations

import json
import math

import pytest

pytest.importorskip("shapely")

import shapely  # noqa: E402
from shapely.geometry import Polygon  # noqa: E402

from flats.encode.load import load_trusted  # noqa: E402
from flats.geom import any_front_width as af  # noqa: E402
from flats.geom.edges import Edge, EdgeClass  # noqa: E402
from flats.ingest.quadfit import lot_from_row  # noqa: E402
from flats.score.screen import _bounded  # noqa: E402

pytestmark = pytest.mark.unit

PORTLAND = "or/multnomah/portland"
BEAVERTON = "or/washington/beaverton"
WEST_LINN = "or/clackamas/west-linn"
NO_FLAG = {"pdx_flag_lot": False, "flag_lot_by_code": False}
F, S, R = EdgeClass.front, EdgeClass.side, EdgeClass.rear


def ring(points, classes, alley=()) -> tuple[Edge, ...]:
    out = []
    for i, (x1, y1) in enumerate(points):
        x2, y2 = points[(i + 1) % len(points)]
        out.append(
            Edge(
                x1=x1, y1=y1, x2=x2, y2=y2, length_ft=math.hypot(x2 - x1, y2 - y1),
                bearing_deg=math.degrees(math.atan2(y2 - y1, x2 - x1)) % 360,
                cls=classes[i], alley=i in alley,
            )
        )
    return tuple(out)


def least(points, classes, layer=PORTLAND, zone="R5", setbacks=(10.0,), observed=NO_FLAG, alley=()):
    return af.least_widths(
        layer, zone, Polygon(points), ring(points, classes, alley), setbacks, observed
    )


CLIPPED = [(0, 0), (64, 0), (80, 16), (80, 120), (0, 120)]
#: The same with a 14 ft clip: 10 ft behind it the lot is only 34 ft across.
SHORT_CLIP = [(0, 0), (70, 0), (80, 10), (80, 120), (0, 120)]


@pytest.mark.parametrize("zone", ["R5", "RM1"])
def test_a_clipped_corner_wide_from_every_line_is_measured(zone: str) -> None:
    got = least(CLIPPED, [F, F, F, R, S], zone=zone)["lot_width_ft"]
    assert got >= 36.0
    assert _bounded(None, af.raised(None, got), 36.0) == got


def test_a_short_clip_is_tried_too_and_keeps_the_lot_held() -> None:
    assert least(SHORT_CLIP, [F, F, F, R, S])["lot_width_ft"] == pytest.approx(34.17, abs=0.05)


@pytest.mark.parametrize("zone", ["R5", "RM1"])
def test_one_front_that_fails_keeps_the_lot_held(zone: str) -> None:
    """30 ft wide from the short street, 118 ft from the long one."""
    pts = [(0, 0), (22, 0), (30, 8), (30, 118), (0, 118)]
    got = least(pts, [F, F, F, R, S], zone=zone)["lot_width_ft"]
    assert got <= 30.1
    assert _bounded(None, af.raised(None, got), 33.0) is None


@pytest.mark.parametrize("zone", ["R5", "RM1"])
def test_a_pole_to_a_second_street_keeps_the_lot_held(zone: str) -> None:
    """100 ft square on one street with a 20 ft arm to the next."""
    pts = [(0, 0), (100, 0), (100, 100), (20, 100), (20, 160), (0, 160)]
    got = least(pts, [F, S, R, S, F, S], zone=zone)["lot_width_ft"]
    assert got <= 20.1


def test_a_rectangle_on_another_arm_is_not_behind_the_front() -> None:
    """A 14 ft pole beside a wide arm that reaches the same depth
    (1N1E02CB -01900): from the pole's end the width is the pole's."""
    pts = [(0, 0), (100, 0), (100, 100), (150, 100), (150, 0), (164, 0), (164, 200), (0, 200)]
    got = least(pts, [F, S, S, S, F, S, R, S])["lot_width_ft"]
    assert got == pytest.approx(14.0, abs=0.1)


def test_a_gentle_curve_is_one_front_and_a_sweeping_one_is_tried_in_pieces() -> None:
    gentle = ring([(0, 0), (30, -3), (60, 0), (60, 100), (0, 100)], [F, F, S, R, S])
    assert [len(own) for _, own in af.fronts(gentle)] == [2]
    pts, x, y = [(0.0, 0.0)], 0.0, 0.0
    for deg in (0, 25, 50):
        x, y = x + 30 * math.cos(math.radians(deg)), y + 30 * math.sin(math.radians(deg))
        pts.append((x, y))
    pts.append((0.0, 150.0))
    assert sorted(len(own) for _, own in af.fronts(ring(pts, [F, F, F, R, S]))) == [1, 1, 1, 3]


def test_an_alley_is_no_front() -> None:
    pts = [(0, 0), (50, 0), (50, 100), (0, 100)]
    assert len(af.fronts(ring(pts, [F, S, F, S], alley={2}))) == 1
    assert least(pts, [S, S, R, S]) == {}


def test_the_deepest_setback_of_the_zone_counts() -> None:
    """Narrows to 30 ft from 60 ft back: a rectangle at 15 ft clears it, one at
    30 ft does not."""
    pts = [(0, 0), (50, 0), (50, 60), (30, 60), (30, 120), (0, 120)]
    kinds = [F, S, S, S, R, S]
    assert least(pts, kinds, zone="R7", setbacks=(15.0,))["lot_width_ft"] == pytest.approx(50, abs=0.1)
    assert least(pts, kinds, zone="R7", setbacks=(15.0, 30.0))["lot_width_ft"] == pytest.approx(30, abs=0.1)
    # And with no setback held there is no line to stand it on.
    assert least(pts, kinds, zone="R7", setbacks=())["lot_width_ft"] == 0.0


def test_the_midpoints_take_the_narrowest_pair_square_to_the_sides() -> None:
    notched = [(0, 0), (60, 0), (60, 40), (25, 40), (25, 120), (0, 120)]
    assert least(notched, [F, S, S, S, R, S], zone="RM1")["lot_width_ft"] == pytest.approx(25.0)
    # 60 ft along the street, sides leaning 45 degrees: 42.4 ft square across.
    leaning = [(0, 0), (60, 0), (160, 100), (100, 100)]
    assert least(leaning, [F, S, R, S], zone="RM1")["lot_width_ft"] == pytest.approx(42.43, abs=0.01)
    # A line that runs across the lot is no side: a triangle has one pair at most.
    assert least([(0, 0), (60, 0), (0, 10)], [F, S, S], zone="RM1")["lot_width_ft"] == 0.0


def test_the_ring_may_run_either_way() -> None:
    pts, kinds = CLIPPED, [F, F, F, R, S]
    back = [pts[0], *pts[:0:-1]]
    kinds_back = [kinds[(len(pts) - 1 - i) % len(pts)] for i in range(len(pts))]
    a, b = (least(p, k, zone="RM1") for p, k in ((pts, kinds), (back, kinds_back)))
    assert a["lot_width_ft"] == pytest.approx(b["lot_width_ft"])


def test_west_linn_answers_both_rows() -> None:
    """The front line's own length and the width at the midpoints are two
    standards (35 ft and 50 ft in R-10); a 23 ft clip fails the first."""
    pts = [(0, 0), (40, 0), (60, 100), (-20, 100)]
    got = least(pts, [F, S, R, S], layer=WEST_LINN, zone="R-10")
    assert got["lot_width_ft"] == pytest.approx(40 * math.sin(math.atan2(100, 20)))
    assert got["avg_lot_width_ft"] == pytest.approx(60 * math.sin(math.atan2(100, 20)))
    clipped = least(CLIPPED, [F, F, F, R, S], layer=WEST_LINN, zone="R-10")
    assert clipped["lot_width_ft"] < 35.0


def test_a_lot_that_may_be_a_flag_lot_is_not_measured_so() -> None:
    kinds = [F, F, F, R, S]
    for observed in ({}, {"pdx_flag_lot": True}):
        assert least(CLIPPED, kinds, observed=observed) == {}
    assert least(CLIPPED, kinds, layer=WEST_LINN, zone="R-10", observed={}) == {}
    assert least(CLIPPED, kinds, layer=BEAVERTON, zone="RMB", observed={})
    assert least(CLIPPED, kinds, layer="or/clackamas/molalla", zone="R-2") == {}


def test_a_floor_never_fails_a_lot() -> None:
    assert af.raised(None, None) is None
    assert af.raised((0.0, 80.0), None) == (0.0, 80.0)
    assert af.raised(None, 12.0) == (12.0, math.inf)
    assert _bounded(None, af.raised(None, 12.0), 36.0) is None
    assert af.raised((0.0, 80.0), 40.0) == (40.0, 80.0)
    assert af.raised((45.0, 80.0), 40.0) == (45.0, 80.0)


def test_every_place_is_cited_and_measured_a_known_way() -> None:
    for layer, place in af.places().items():
        assert any(not m.zones for m in place.measures), layer
        for m in place.measures:
            assert "#L" in m.quote and layer in m.quote


# --- the bridge -------------------------------------------------------------


@pytest.fixture(scope="module")
def layers():
    return load_trusted(strict=False).rules.layers


def _row(points, kinds, **more) -> dict:
    from flats.tests.test_fire import X0, Y0, bridge_row

    pts = [(X0 + x, Y0 + y) for x, y in points]
    n = len(pts)
    edges = [[*pts[i], *pts[(i + 1) % n], kinds[i]] for i in range(n)]
    lot = Polygon(pts)
    return bridge_row(
        **{
            "TLID": "1S2E20AA  -99206",
            "jurisdiction": "portland",
            "zone": "R5",
            "has_z_overlay": False,
            "area_sqft": lot.area,
            "lot_depth_ft": 110.0,
            "frontage_ft": 50.0,
            "lot_width_ft": float("nan"),
            "edges_json": json.dumps(edges),
            "wkb": shapely.to_wkb(lot.buffer(-5)),
            "lot_wkb": shapely.to_wkb(lot),
            **more,
        }
    )


@pytest.mark.parametrize("zone", ["R5", "RM1"])
def test_the_bridge_opens_a_clipped_corner(layers, zone: str) -> None:
    facts = lot_from_row(_row(CLIPPED, "FFFRS", zone=zone), layers).facts
    assert facts.lot_width_ft is None
    assert facts.lot_width_bounds is not None and facts.lot_width_bounds[0] >= 36.0


def test_the_bridge_leaves_a_measured_lot_alone(layers) -> None:
    facts = lot_from_row(_row(CLIPPED, "FFFRS", lot_width_ft=30.0), layers).facts
    assert facts.lot_width_ft == 30.0
    assert facts.lot_width_bounds is None
