"""Homes' windows kept 5 ft off a commercial neighbour's line (PCC
33.130.215.B.2.c; :mod:`flats.ingest.home_windows`, FOLLOWUPS 562).

The rel36 read held four GREENs by name whose end-on building stood its long
wall 3 to 4.8 ft from a commercial neighbour's line.
"""

from __future__ import annotations

import dataclasses
import math
from types import SimpleNamespace as NS

import pytest
from shapely.geometry import Point

from flats.fit.searches import Searches
from flats.geom.edges import Edge, EdgeClass
from flats.geom.neighbour import Line
from flats.ingest import home_windows as hw
from flats.score import flags as flag_plan
from flats.score.screen import Screening, Triage

pytestmark = pytest.mark.unit

ZONED = "portland"
POD = NS(key="pod", footprint=NS(width_ft=80.0, depth_ft=25.0))


@dataclasses.dataclass(frozen=True)
class _Edges:
    edges: tuple[Edge, ...]

    def of_class(self, cls):
        return tuple(e for e in self.edges if e.cls is cls)


@dataclasses.dataclass(frozen=True)
class _Lot:
    edges: _Edges
    neighbour_lines: tuple
    zone: str = "CM2"
    layer_id: str = "or/multnomah/portland"
    jurisdiction: str = ZONED
    access: tuple = ()
    windows_closed: object = None
    second: object = None
    searches: Searches = dataclasses.field(default_factory=Searches)


@dataclasses.dataclass(frozen=True)
class _Plan:
    lot: _Lot
    drawing: dict
    screening: Screening
    signed: Screening
    design: object = None


def _edge(x0, y0, x1, y1, cls):
    return Edge(x1=x0, y1=y0, x2=x1, y2=y1, length_ft=math.hypot(x1 - x0, y1 - y0),
                bearing_deg=0.0, cls=cls)


def _lot(east=("CM2",), west=("RM1",), unread=0, **more):
    """50 ft along the street by 150 deep; the front is the south line."""
    edges = _Edges((
        _edge(0, 0, 50, 0, EdgeClass.front), _edge(50, 0, 50, 150, EdgeClass.side),
        _edge(50, 150, 0, 150, EdgeClass.rear), _edge(0, 150, 0, 0, EdgeClass.side),
    ))
    def line(zones):
        return Line(zones=tuple((ZONED, z) for z in zones), unresolved=unread)
    return _Lot(edges, (None, line(east), line(("R5",)), line(west)), **more)


def _plan(lot, x0, *, along=False):
    x1, y1 = (x0 + 80, 30) if along else (x0 + 25, 90)
    y0 = 5 if along else 10
    ring = [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]
    ok = Screening(Triage.green, (), ())
    return _Plan(lot, {"fits": True, "building": ring}, ok, ok, POD)


def _checked(plan, again=lambda lot, design: None):
    (got,) = hw.checked(plan.lot, [plan.design], [plan], again=again, shown=lambda d: d)
    return got


def test_an_end_on_wall_near_a_commercial_line_is_measured() -> None:
    assert hw.gap_ft(_plan(_lot(), 22), _plan(_lot(), 22).drawing) == pytest.approx(3.0)


def test_a_residential_neighbours_line_and_another_zones_lot_are_not_asked() -> None:
    near_west = _plan(_lot(), 3)  # 3 ft off the RM1 lot, 22 off the commercial one
    assert hw.gap_ft(near_west, near_west.drawing) == pytest.approx(22.0)
    assert _checked(near_west) is near_west
    lot = _lot(zone="RM2")
    assert _checked(_plan(lot, 22)).signed.colour is flag_plan.Colour.green


def test_a_neighbour_nobody_read_is_taken_as_commercial() -> None:
    lot = _lot(east=("RM1",), unread=1)
    assert _checked(_plan(lot, 22)).signed.colour is flag_plan.Colour.yellow


def test_homes_with_a_window_on_the_street_are_exempt() -> None:
    lot = dataclasses.replace(
        _lot(), edges=_Edges((
            _edge(0, 0, 100, 0, EdgeClass.front), _edge(100, 0, 100, 150, EdgeClass.side),
            _edge(100, 150, 0, 150, EdgeClass.rear), _edge(0, 150, 0, 0, EdgeClass.side),
        ))
    )
    plan = _plan(lot, 18, along=True)
    assert hw.gap_ft(plan, plan.drawing) is None
    # And one whose long side faces the other street of a corner.
    corner = _Edges((
        _edge(0, 0, 50, 0, EdgeClass.front), _edge(50, 0, 50, 150, EdgeClass.side),
        _edge(50, 150, 0, 150, EdgeClass.rear), _edge(0, 150, 0, 0, EdgeClass.street_side),
    ))
    plan = _plan(dataclasses.replace(_lot(), edges=corner), 22)
    assert hw.gap_ft(plan, plan.drawing) is None


def test_another_plan_with_the_strip_closed_to_the_building_is_taken() -> None:
    lot = _lot()
    seen = []

    def again(closed, design):
        seen.append(closed.windows_closed)
        return _plan(closed, 19.5)

    got = _checked(_plan(lot, 22), again)
    assert got.signed.colour is flag_plan.Colour.green
    assert got.drawing["building"][0][0] == 19.5
    # The strip is 5 ft off the commercial line alone.
    (strip,) = seen
    assert strip.covers(Point(45.5, 75)) and not strip.covers(Point(44.5, 75))
    assert not strip.covers(Point(1, 75))


def test_one_no_plan_clears_is_held_yellow_and_says_why() -> None:
    got = _checked(_plan(_lot(), 22), lambda lot, design: _plan(lot, 21))
    assert got.signed.colour is flag_plan.Colour.yellow
    (flag,) = [f for f in got.signed.flags if f.code == hw.FLAG]
    assert "3.0 ft" in flag.source and hw.CITE in flag.source
