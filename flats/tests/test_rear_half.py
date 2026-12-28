"""No GREEN whose drawn parking takes over half of Portland's deep rear
setback (PCC 33.120.220.B.2.a; :mod:`flats.ingest.rear_half`, FOLLOWUPS 562).

The rel36 read held 29 GREENs by name: the paper charged each its four-stall
court, and the court drawn ran the width of the room it was found in.
"""

from __future__ import annotations

import dataclasses

import pytest
import shapely
from shapely.geometry import box

from flats.designs.model import load_catalog
from flats.encode.load import load_trusted
from flats.fit import kept_plan
from flats.ingest import rear_half
from flats.ingest.quadfit import screen_lot
from flats.score import flags as flag_plan
from flats.score import relief, slack
from flats.score.screen import Triage
from flats.tests.test_portland_map_120 import EASTERN, FRONTAGE, _answered, _lot

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


def _screened(corpus, wide, deep, **facts):
    lot = _answered(_lot(corpus, "RM1", wide, deep), **{FRONTAGE: False, EASTERN: True, "corner_lot": False, **facts})
    (s,) = screen_lot(
        lot, [load_catalog().latest("pod80x25")], rules=corpus, policy=slack.load_policy(),
        relief=relief.load_policy(), step_deg=90.0,
    )
    return s


@pytest.fixture(scope="module")
def east(corpus):
    s = _screened(corpus, 65, 150)
    assert [f.code for f in s.signed.flags if f.code == rear_half.FLAG] == []
    # Its doors open to a side yard, a question of its own: put aside here.
    clean = dataclasses.replace(s.signed, triage=Triage.green, flags=(), reasons=())
    return dataclasses.replace(s, signed=clean, screening=clean)


def test_the_yard_is_a_quarter_of_the_depth_across_the_lot(east) -> None:
    ground = rear_half.yard(east)
    assert ground.area == pytest.approx(65 * 150 * 0.25, rel=0.001)


def test_a_green_draws_no_more_than_half_of_it_for_cars(east) -> None:
    assert east.signed.colour is flag_plan.Colour.green
    share = rear_half.taken_pct(rear_half.yard(east), east.drawing)
    assert 0 < share <= 50.0 + rear_half.TOL_PCT


def _wide(s, by=0.0):
    """``s`` with its court drawn the lot's whole width, ``by`` further back."""
    plan = kept_plan.read(s.drawing)
    x0, y0, x1, y1 = plan.court_up.bounds
    lane = plan.lane_up.bounds
    left = lane[2] < (plan.building_up.bounds[0] + plan.building_up.bounds[2]) / 2
    more = (x0, x1 + 14) if left else (x0 - 14, x1)
    court = plan.world(box(more[0], y0, more[1], y1 + by))
    return dataclasses.replace(s, drawing={**s.drawing, "court": [list(p) for p in court.exterior.coords]})


def test_a_court_drawn_too_wide_is_cut_to_the_stalls_charged_against_its_lane(east) -> None:
    wide = _wide(east)
    ground = rear_half.yard(wide)
    assert rear_half.taken_pct(ground, wide.drawing) > 50
    got = rear_half.checked(wide, lambda at: True)
    assert got.signed.colour is flag_plan.Colour.green
    assert rear_half.taken_pct(ground, got.drawing) <= 50.0 + rear_half.TOL_PCT
    court, lane = (kept_plan.polygon(got.drawing[k]) for k in ("court", "lane"))
    # Four 9 ft stalls still stand in it, and the lane still runs into it.
    x0, _, x1, _ = kept_plan.read(got.drawing).court_up.bounds
    assert x1 - x0 >= 35.9
    assert lane.distance(court) <= 0.2
    assert lane.boundary.intersection(court.buffer(1.0)).length >= 9.0


def test_one_a_car_cannot_use_cut_or_still_over_is_held_yellow(east) -> None:
    for got in (
        rear_half.checked(_wide(east), lambda at: False),
        rear_half.checked(_wide(east, by=12.0), lambda at: True),
    ):
        assert got.signed.colour is flag_plan.Colour.yellow
        assert rear_half.FLAG in {f.code for f in got.signed.flags}


def test_nothing_is_asked_of_a_corner_a_short_lot_or_one_outside_the_area(corpus, east) -> None:
    for s in (
        _screened(corpus, 65, 150, corner_lot=True),
        _screened(corpus, 100, 100),
        _screened(corpus, 65, 150, **{EASTERN: False}),
    ):
        assert rear_half.share_cap(s) is None
        assert rear_half.checked(s, lambda at: False) is s


def test_the_far_rear_line_is_the_one_measured(east) -> None:
    lines = rear_half.rear_lines(east.lot.edges)
    assert len(lines) == 1
    line = shapely.LineString([lines[0][:2], lines[0][2:]])
    front = [e for e in east.lot.edges.edges if e.cls.value == "front"][0]
    assert line.distance(shapely.Point(front.x1, front.y1)) == pytest.approx(150, abs=0.1)
