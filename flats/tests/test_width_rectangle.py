"""Lot width by Portland's rectangle, and the planted strip read per line
(holds-batch-6, 2026-12-19).

* PCC 33.930.100.A measures lot width in the single-dwelling zones by a
  rectangle along the front setback line, 40 ft deep (or to the rear line),
  that must fit in the lot. Where s4 left a lot's width unmeasured, the
  bridge takes that test over every street line as the front and every
  front setback the zone states, as BOUNDS (:mod:`flats.geom.width_rectangle`).
* PCC 33.130.215.B.2: the 10 ft landscaped strip is owed only along a line
  that abuts an RF-RM4, RMP or IR zone; a line read wholly across an OS, RX,
  C, E or CI zone owes none (:func:`flats.ingest.quadfit.strip_free_edges`).
"""

from __future__ import annotations

import json
import math
from types import SimpleNamespace

import pytest

pytest.importorskip("shapely")

from shapely.geometry import Polygon, box  # noqa: E402

from flats.encode.load import load_trusted  # noqa: E402
from flats.geom import width_rectangle as wr  # noqa: E402
from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier  # noqa: E402
from flats.geom.neighbour import Line  # noqa: E402
from flats.ingest.quadfit import _strip_lines, lot_from_row, strip_free_edges  # noqa: E402
from flats.score.screen import _bounded  # noqa: E402

pytestmark = pytest.mark.unit

PORTLAND = "or/multnomah/portland"


@pytest.fixture(scope="module")
def trusted():
    return load_trusted(strict=False)


def edge(x1, y1, x2, y2, cls: EdgeClass, alley: bool = False) -> Edge:
    return Edge(
        x1=x1, y1=y1, x2=x2, y2=y2, length_ft=math.hypot(x2 - x1, y2 - y1),
        bearing_deg=math.degrees(math.atan2(y2 - y1, x2 - x1)) % 360, cls=cls, alley=alley,
    )


def ring(points, classes) -> tuple[Edge, ...]:
    return tuple(
        edge(*points[i], *points[(i + 1) % len(points)], classes[i]) for i in range(len(points))
    )


F, S, R, SS = EdgeClass.front, EdgeClass.side, EdgeClass.rear, EdgeClass.street_side


# --- the geometry -----------------------------------------------------------


def test_a_plain_lot_measures_its_frontage() -> None:
    pts = [(0, 0), (50, 0), (50, 100), (0, 100)]
    got = wr.rectangle_bounds(PORTLAND, "R5", Polygon(pts), ring(pts, [F, S, R, S]), [10.0])
    assert got is not None
    lo, hi = got
    assert lo == pytest.approx(50.0, abs=0.05) and hi == pytest.approx(50.0, abs=0.05)
    assert _bounded(None, got, 36.0) == lo


def test_a_narrow_lot_fails_on_the_most() -> None:
    pts = [(0, 0), (30, 0), (30, 100), (0, 100)]
    lo, hi = wr.rectangle_bounds(PORTLAND, "R5", Polygon(pts), ring(pts, [F, S, R, S]), [10.0])
    assert hi < 36.0
    assert _bounded(None, (lo, hi), 36.0) == hi


def test_a_lot_that_narrows_behind_the_setback_is_measured_there() -> None:
    """40 ft at the street, 30 ft from 20 ft back: the rectangle starts at the
    10 ft setback line and must run 40 ft deep, so it is 30 ft wide."""
    pts = [(0, 0), (40, 0), (40, 20), (30, 20), (30, 100), (0, 100)]
    lo, hi = wr.rectangle_bounds(PORTLAND, "R5", Polygon(pts), ring(pts, [F, S, S, S, R, S]), [10.0])
    assert lo == pytest.approx(30.0, abs=0.05)
    assert hi == pytest.approx(30.0, abs=0.05)


def test_every_street_line_is_tried_as_the_front() -> None:
    """A corner lot 60 wide on one street and 120 on the other: the least is
    the shorter front's, the most the longer's (depth 40 caps nothing here)."""
    pts = [(0, 0), (60, 0), (60, 120), (0, 120)]
    lo, hi = wr.rectangle_bounds(PORTLAND, "R5", Polygon(pts), ring(pts, [F, SS, R, S]), [10.0])
    assert lo == pytest.approx(60.0, abs=0.05)
    assert hi == pytest.approx(120.0, abs=0.05)


def test_a_corner_clip_leaves_the_lot_unmeasured() -> None:
    """A 15 ft clip is a street line too, and may be the code's front."""
    pts = [(0, 0), (50, 0), (60, 10), (60, 120), (0, 120)]
    lo, hi = wr.rectangle_bounds(
        PORTLAND, "R5", Polygon(pts), ring(pts, [F, SS, SS, R, S]), [10.0]
    )
    assert lo < 36.0 < hi
    assert _bounded(None, (lo, hi), 36.0) is None


def test_a_bent_street_line_is_never_passed() -> None:
    pts = [(0, 0), (25, 1.5), (50, 0), (50, 100), (0, 100)]
    got = wr.rectangle_bounds(PORTLAND, "R5", Polygon(pts), ring(pts, [F, F, S, R, S]), [10.0])
    # Two street lines of 25 ft each (the bend is past TURN_DEG): either may
    # be the front, so the least is a 25 ft piece's and the lot is held.
    assert got is not None and got[0] < 36.0 < got[1]
    assert _bounded(None, got, 36.0) is None


def test_collinear_pieces_are_one_street_line() -> None:
    pts = [(0, 0), (25, 0), (50, 0), (50, 100), (0, 100)]
    lo, _ = wr.rectangle_bounds(PORTLAND, "R5", Polygon(pts), ring(pts, [F, F, S, R, S]), [10.0])
    assert lo == pytest.approx(50.0, abs=0.05)


def test_the_deepest_setback_counts_for_the_least() -> None:
    pts = [(0, 0), (40, 0), (40, 25), (30, 25), (30, 100), (0, 100)]
    classes = [F, S, S, S, R, S]
    lo10, _ = wr.rectangle_bounds(PORTLAND, "R7", Polygon(pts), ring(pts, classes), [10.0])
    lo30, hi30 = wr.rectangle_bounds(PORTLAND, "R7", Polygon(pts), ring(pts, classes), [10.0, 30.0])
    assert lo10 == pytest.approx(30.0, abs=0.05)
    assert lo30 == pytest.approx(30.0, abs=0.05)
    assert hi30 == pytest.approx(30.0, abs=0.05)


def test_a_shallow_lot_is_not_failed_on_the_most() -> None:
    """The code lets the rectangle stop at the rear line: a lot under 40 ft
    behind its setback is never failed here."""
    pts = [(0, 0), (30, 0), (30, 35), (0, 35)]
    lo, hi = wr.rectangle_bounds(PORTLAND, "R5", Polygon(pts), ring(pts, [F, S, R, S]), [10.0])
    assert math.isinf(hi)


def test_only_the_places_and_zones_named() -> None:
    pts = [(0, 0), (50, 0), (50, 100), (0, 100)]
    lot, edges = Polygon(pts), ring(pts, [F, S, R, S])
    assert wr.rectangle_bounds(PORTLAND, "RM1", lot, edges, [10.0]) is None
    assert wr.rectangle_bounds("or/clackamas/west-linn", "R-10", lot, edges, [10.0]) is None
    assert wr.rectangle_bounds(PORTLAND, "R5", lot, edges, []) is None


# --- the bridge -------------------------------------------------------------


def _row(zone: str, width: float, deep: float, lot_width) -> dict:
    from flats.tests.test_fire import X0, Y0, bridge_row

    import shapely

    pts = [(X0, Y0), (X0 + width, Y0), (X0 + width, Y0 + deep), (X0, Y0 + deep)]
    kinds = ["F", "S", "R", "S"]
    edges = [[*pts[i], *pts[(i + 1) % 4], kinds[i]] for i in range(4)]

    return bridge_row(
        TLID="1S2E20AA  -99206",
        jurisdiction="portland",
        zone=zone,
        has_z_overlay=False,
        area_sqft=width * deep,
        lot_depth_ft=deep,
        frontage_ft=width,
        lot_width_ft=lot_width,
        edges_json=json.dumps(edges),
        wkb=shapely.to_wkb(box(X0 + 5, Y0 + 10, X0 + width - 5, Y0 + deep - 5)),
        lot_wkb=shapely.to_wkb(Polygon(pts)),
    )


def test_the_bridge_measures_an_unmeasured_r5_lot(trusted) -> None:
    lot = lot_from_row(_row("R5", 60, 110, float("nan")), trusted.rules.layers)
    assert lot.facts.lot_width_ft is None
    assert lot.facts.lot_width_bounds is not None
    lo, _ = lot.facts.lot_width_bounds
    assert lo == pytest.approx(60.0, abs=0.1)


def test_the_bridge_leaves_a_measured_lot_alone(trusted) -> None:
    lot = lot_from_row(_row("R5", 60, 110, 58.0), trusted.rules.layers)
    assert lot.facts.lot_width_ft == pytest.approx(58.0)
    assert lot.facts.lot_width_bounds is None


def test_the_bridge_does_not_measure_rm_lots_so(trusted) -> None:
    lot = lot_from_row(_row("RM1", 60, 110, float("nan")), trusted.rules.layers)
    assert lot.facts.lot_width_bounds is None


# --- the planted strip, per line ---------------------------------------------


def test_portland_s_strip_is_owed_line_by_line(trusted) -> None:
    home = trusted.rules.layers[PORTLAND]
    lines = (
        None,
        Line(zones=(("portland", "CM2"),), unresolved=0),
        Line(zones=(("portland", "R5"),), unresolved=0),
        Line(zones=(("portland", "CM2"),), unresolved=1),
        Line(zones=(("gresham", "CM2"),), unresolved=0),
        Line(zones=(("portland", "OS"), ("portland", "EX")), unresolved=0),
    )
    assert strip_free_edges(lines, home, "portland", "CM2", 6) == (
        False, True, False, False, False, True,
    )
    # Readings that do not line up with the edges read nothing.
    assert strip_free_edges(lines, home, "portland", "CM2", 5) == ()


def test_a_zone_whose_strip_has_no_per_line_variant_owes_it_on_every_line(trusted) -> None:
    home = trusted.rules.layers[PORTLAND]
    lines = (None, Line(zones=(("portland", "CM2"),), unresolved=0))
    # IR's strip is owed beside any "R zoned" lot, not the declared list.
    assert strip_free_edges(lines, home, "portland", "IR", 2) == ()
    assert strip_free_edges(lines, home, "portland", "R5", 2) == ()


def test_other_places_read_nothing_per_line(trusted) -> None:
    home = trusted.rules.layers["or/washington/beaverton"]
    lines = (None, Line(zones=(("beaverton", "RMC"),), unresolved=0))
    assert strip_free_edges(lines, home, "beaverton", "RMC", 2) == ()


def test_a_free_line_is_not_a_strip_line() -> None:
    pts = [(0, 0), (80, 0), (80, 100), (0, 100)]
    edges = LotEdges(
        tier=Tier.clean, edges=ring(pts, [F, S, R, S]), front_bearings=(0.0,),
        frontage_ft=80.0, convexity=1.0,
    )
    s = SimpleNamespace(street_edges=None)
    base = SimpleNamespace(edges=edges, access=(), strip_free=())
    lines, _ = _strip_lines(s, base)
    assert len(lines) == 3
    freed = SimpleNamespace(edges=edges, access=(), strip_free=(False, True, False, False))
    lines, _ = _strip_lines(s, freed)
    assert len(lines) == 2


def test_a_gently_curved_street_line_is_not_measured() -> None:
    """Each piece turns less than TURN_DEG, so they are one street line, but
    the line strays off its chord: no straight setback line, (0, inf)."""
    pts = [(0, 0), (20, 0.9), (40, 2.4), (60, 4.5), (60, 100), (0, 100)]
    run = wr.street_runs(ring(pts, [F, F, F, S, R, S]))
    assert len(run) == 1 and not run[0].straight
    assert wr.run_bounds(Polygon(pts), run[0], 10.0, 40.0) == (0.0, math.inf)
