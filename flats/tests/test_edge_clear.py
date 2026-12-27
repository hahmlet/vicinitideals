"""A plan across a traced district's line, stood off the other side's piece
(FOLLOWUPS 508, flats.ingest.edge_clear)."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest
import shapely

from flats.fit.searches import Searches
from flats.ingest import edge_clear as ec
from flats.ingest import side_drive
from flats.ingest.quadfit import DISTRICT_EDGE, DrawnEdge
from flats.score.flags import Colour
from flats.tests.test_dedication import X0, Y0
from flats.tests.test_utility_ground import D, _screen, corpus, lot  # noqa: F401

ON = {"fits": True, "building": [[0, 0], [40, 0], [40, 30], [0, 30], [0, 0]]}
OFF = {"fits": True, "building": [[20, 0], [60, 0], [60, 30], [20, 30], [20, 0]]}
DRIVE_ON = {**OFF, side_drive.KEY: [[0, 0], [12, 0], [12, 40], [0, 40], [0, 0]]}
STRIP = shapely.box(0, -10, 15, 90)


@dataclasses.dataclass(frozen=True)
class _Lot:
    drawn_edges: tuple = (DrawnEdge("a_district", False, STRIP.area, STRIP),)
    edges_closed: bool = False
    second: _Lot | None = None
    searches: Searches = dataclasses.field(default_factory=Searches, compare=False)


def _said(colour: Colour, plan=ON, *codes: str):
    x = SimpleNamespace(colour=colour, flags=tuple(SimpleNamespace(code=c) for c in codes))
    return SimpleNamespace(screening=x, signed=x, drawing=plan, design=SimpleNamespace(key="pod"))


def _ask(s, *found, lot=_Lot(second=_Lot())):  # noqa: F811
    seen, left = [], list(found)

    def again(here, design):
        seen.append(here)
        return left.pop(0)

    (got,) = ec.checked(lot, [], [s], again=again, shown=lambda d: d)
    return got, seen


def test_a_plan_held_on_the_line_is_taken_off_it_where_green() -> None:
    held, clear = _said(Colour.yellow, ON, DISTRICT_EDGE), _said(Colour.green, OFF)
    got, seen = _ask(held, clear)
    assert got is clear
    (here,) = seen
    assert here.edges_closed and here.second.edges_closed
    assert ec.FLAG == DISTRICT_EDGE


@pytest.mark.parametrize("found", [
    None, _said(Colour.yellow, OFF), _said(Colour.red, OFF), _said(Colour.green, ON),
    _said(Colour.green, DRIVE_ON), _said(Colour.green, None), _said(Colour.green, {"fits": False}),
])
def test_anything_short_of_green_and_clear_keeps_the_hold(found) -> None:
    held = _said(Colour.yellow, ON, DISTRICT_EDGE)
    got, seen = _ask(held, found)
    assert got is held and len(seen) == 1


def test_only_a_yellow_lot_held_on_the_line_is_asked_and_once() -> None:
    for s, here in (
        (_said(Colour.green, OFF), _Lot()),
        (_said(Colour.red, ON, DISTRICT_EDGE), _Lot()),
        (_said(Colour.yellow, ON), _Lot()),
        (_said(Colour.yellow, ON, DISTRICT_EDGE), _Lot(drawn_edges=())),
        (_said(Colour.yellow, ON, DISTRICT_EDGE), _Lot(edges_closed=True)),
    ):
        assert _ask(s, lot=here) == (s, [])


def test_the_fit_keeps_off_the_closed_piece(corpus, lot) -> None:  # noqa: F811
    """A strip down the flank the plan chose: closed, all of it stands off."""
    _, body = _screen(corpus, lot)
    x0, _, x1, _ = body.bounds
    at = x0 - 5 if x0 - X0 < 50 else x1 - 12  # the lot's outer side of it
    strip = shapely.box(at, Y0, at + 17, Y0 + D)
    edged = dataclasses.replace(lot, drawn_edges=(DrawnEdge("a_district", False, strip.area, strip),))
    assert not ec.stands_off(_screen(corpus, edged)[0].drawing, edged)
    got, moved = _screen(corpus, ec.closed(edged))
    assert ec.stands_off(got.drawing, edged) and not moved.equals(body)
    assert got.signed.colour is not Colour.red
