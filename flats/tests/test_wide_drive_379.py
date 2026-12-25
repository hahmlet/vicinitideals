"""A drive the code asks wider than the court's aisle (FOLLOWUPS 379).

West Linn: a 24 ft service drive (CDC 48.030(E)) off a 23 ft aisle (CDC
46.150(E), Figure 2). Until now no such drive could be proven anywhere, so a
court standing open on its street read "no driveway drawn" (31E02AB02000).

The contracts:

* the width asked stays the code's own; the drive covers the whole aisle and
  the rest of it stays on the court's own paved end;
* it is proven as any other: on the lot, clear of the building, of barred
  ground and of the corner, its whole width onto one named street;
* where the aisle holds the drive nothing changes;
* the court's end passes on it only where it is proven and drawn.
"""

from __future__ import annotations

import dataclasses

import pytest

shapely = pytest.importorskip("shapely")

from flats.geom.edges import EdgeClass  # noqa: E402
from flats.ingest import quadfit as q  # noqa: E402
from flats.ingest import side_drive as sd  # noqa: E402
from flats.rules.loader import load_rules  # noqa: E402
from flats.rules.resolver import RuleSet  # noqa: E402
from flats.score.paper import drive_width  # noqa: E402
from flats.tests.test_court_end import LOT, _edge  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)
from flats.tests.test_side_drive import BUILDING, _edges, plan  # noqa: E402, F401  (fixture)

pytestmark = pytest.mark.unit

# The court runs from y = 65 to 110: 5 ft of standoff, then a row and its aisle,
# either way round (:func:`flats.ingest.side_drive._aisles`). Its paved end is 70 to 110.
WIDE = 24.0


def _wide(plan, width=WIDE, **kw):  # noqa: F811
    return plan(driveway_min_width_two_way_ft=width, **kw)


def _ring(s):
    got = sd.wide_drive(s)
    return None if got is None else shapely.Polygon(got)


@pytest.mark.parametrize("layer, zone, wide, aisle", [
    ("or/clackamas/west-linn", "R-10", 24, 23),
    ("or/clackamas/molalla", "R-3", 24, 23),
])
def test_the_figures_are_the_codes_own(layer, zone, wide, aisle) -> None:
    rules = RuleSet(load_rules()).resolve(layer, zone)
    assert drive_width(rules, 12.0) == wide
    assert rules.get("parking_aisle_two_way_ft") == aisle


@pytest.mark.parametrize("lo, hi, width, want", [
    (0.0, 24.0, 22.0, [0.0, 1.0, 2.0, 2.0]),  # inside the aisle, as ever
    (0.0, 23.0, 24.0, [0.0, 0.0]),  # the aisle by the building: over the row past it
    (18.0, 41.0, 24.0, [17.0, 17.0]),  # the aisle at the far edge: back over the row
    (0.0, 23.0, 42.0, []),  # wider than the whole paved end
])
def test_where_across_the_courts_end_it_may_stand(lo, hi, width, want) -> None:
    assert sd._starts(lo, hi, width, (0.0, 41.0)) == want


def test_a_drive_wider_than_the_aisle_covers_it_and_stays_on_the_paved_end(plan) -> None:  # noqa: F811
    s = _wide(plan)
    x0, y0, x1, y1 = _ring(s).bounds
    assert (x0, x1) == (0.0, 10.0)
    assert y1 - y0 == pytest.approx(WIDE)
    assert 70.0 <= y0 and y1 <= 110.0
    aisles = [(65.0 + a, 65.0 + b) for a, b in sd._aisles(s, 45.0)]
    assert all(b - a < WIDE for a, b in aisles)
    assert any(y0 <= a and b <= y1 for a, b in aisles)


def test_an_aisle_that_holds_the_drive_is_left_as_it_was(plan) -> None:  # noqa: F811
    s = _wide(plan, 20.0)
    assert sd.proved(s, s.drawing) is not None
    assert sd.wide_drive(s) is None
    s = dataclasses.replace(s, street_edges=None)
    assert q.drive_drawn(s, s.lot) is s


@pytest.mark.parametrize("why", ["neighbour", "overlay", "building", "corner", "short street", "too wide", "unranked"])
def test_it_is_proven_like_any_other_drive(plan, why) -> None:  # noqa: F811
    kw = {
        # Ground missing only beside the aisle: the 22 ft aisle would have run out clear.
        "neighbour": dict(lot=LOT.difference(shapely.box(0, 92.5, 4, 111)).difference(shapely.box(0, 60, 4, 87.5))),
        "overlay": dict(carve=shapely.box(3, 0, 7, 150)),
        # An arm of the building between the court's end and the street.
        "building": dict(building=shapely.union_all([shapely.box(2, 20, 90, 60), shapely.box(2, 60, 8, 112)])),
        # A third street at y = 150: the aisle alone keeps 25 ft off it, the drive does not.
        "corner": dict(
            court=shapely.box(10, 99, 90, 144), building=shapely.box(10, 50, 90, 94),
            edges=_edges(extra=[_edge(100, 150, 0, 150, EdgeClass.street_side)]), envelope=shapely.box(10, 10, 95, 145),
        ),
        "short street": dict(edges=_short_side()),
        "too wide": dict(width=41.0),
        "unranked": dict(access="lowest_class", edges=_edges(1, None)),
    }[why]
    ring = kw.pop("building", BUILDING)
    s = _wide(plan, **kw)
    s = dataclasses.replace(s, drawing={**s.drawing, "building": [list(p) for p in ring.exterior.coords]})
    assert _ring(s) is None


def _short_side():
    """The side street stops at y = 93: past it the line is a neighbour's."""
    edges = _edges()
    side = dataclasses.replace(_edge(0, 93, 0, 0, EdgeClass.street_side), street_rank=0)
    return dataclasses.replace(
        edges, edges=(*edges.edges[:3], side, _edge(0, 150, 0, 93, EdgeClass.side))
    )


def test_the_courts_end_passes_on_the_drive_drawn_and_on_nothing_less(plan) -> None:  # noqa: F811
    s = _wide(plan)
    assert q.court_end_source(s) is None
    drawn = q.drive_drawn(s, s.lot)
    ring = q.shown_drawing(drawn.drawing)["drive"]
    assert shapely.Polygon(ring).equals(_ring(s))
    assert q._run_out(s, drawn.drawing, route=False)[0].equals(_ring(s))
    # Overlay ground in the way: nothing proven, held as before.
    held = _wide(plan, carve=shapely.box(3, 0, 7, 150))
    assert "the narrowest drive allowed here is 24 ft" in q.court_end_source(held)


def test_a_yard_the_code_bars_a_drive_through_bars_this_one(plan, monkeypatch) -> None:  # noqa: F811
    s = _wide(plan)
    monkeypatch.setattr(q, "_setback_bars", lambda s, ring: True)
    assert q._wide_drive(s) is None
    assert q.court_end_source(s) is not None
