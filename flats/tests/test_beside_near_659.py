"""A court beside the building an inch short, or a little turned (FOLLOWUPS 659).

The court beside the end-on building was taken only where it cleared on the
half-foot grid at the street's own bearing; every other lot was read on the row
behind the building. So a Portland R7 lot 75 ft wide and 99.9 ft deep -- 80 ft
of room asked, 79.9 ft there -- was RED "58 ft short", out of reach of the
half-foot tolerance (Steph 2026-09-25) and of the finer grid (FOLLOWUPS 334);
and a lot whose side lines lean a degree and a half off its street had no room
at all.
"""

from __future__ import annotations

import json
import math

import pytest
import shapely

from flats.designs.model import load_catalog
from flats.encode.load import load_trusted
from flats.fit import finer
from flats.fit.draw import draw
from flats.fit.rectangle import Fitter
from flats.ingest import quadfit as q
from flats.score import relief, slack
from flats.score import screen as sm
from flats.score.flags import Colour
from flats.tests.test_fire import bridge_row

pytestmark = pytest.mark.unit

RULES = load_trusted(strict=False).rules
POD = load_catalog().latest("pod80x25")
X0, Y0 = 7645000.0, 680000.0


def _row(width: float, depth: float, lean_deg: float = 0.0):
    """An R7 lot ``width`` by ``depth`` whose street and rear line stand
    ``lean_deg`` off square to its side lines."""
    up = width * math.tan(math.radians(lean_deg))
    at = [(0.0, 0.0), (width, up), (width, depth + up), (0.0, depth)]
    at = [(X0 + x, Y0 + y) for x, y in at]
    edges = [[*at[i], *at[(i + 1) % 4], kind] for i, kind in enumerate("FSRS")]
    lot = shapely.Polygon(at)
    return bridge_row(
        TLID="1S2E20AA  -99999",
        jurisdiction="portland",
        zone="R7",
        edges_json=json.dumps(edges),
        area_sqft=lot.area,
        frontage_ft=math.hypot(width, up),
        lot_width_ft=width,
        lot_depth_ft=depth,
        front_bearings_json=json.dumps([lean_deg]),
        wkb=shapely.to_wkb(lot.buffer(-5)),
        lot_wkb=shapely.to_wkb(lot),
    )


def _screen(width: float, depth: float, lean_deg: float = 0.0) -> q.Screened:
    (got,) = q.screen_lot(
        q.lot_from_row(_row(width, depth, lean_deg), RULES.layers),
        [POD],
        rules=RULES,
        policy=slack.load_policy(),
        relief=relief.load_policy(),
        step_deg=1.0,
    )
    return got


def _fit_check(s: q.Screened):
    return next(c for c in s.signed.checks if c.check == "fit_ft")


def test_an_inch_short_beside_is_read_as_an_inch():
    got = _screen(75.0, 99.9)
    assert got.fit.beside
    assert -0.5 <= _fit_check(got).slack < 0
    assert got.signed.tight_fit
    assert got.signed.colour is not Colour.red
    assert got.drawing["fits"] and got.drawing["court"]
    street = shapely.LineString([(X0, Y0), (X0 + 75.0, Y0)])
    assert shapely.Polygon(got.drawing["court"]).distance(street) < 20.0


def test_most_of_a_foot_short_beside_is_a_near_miss():
    got = _screen(75.0, 99.3)
    assert got.fit.beside
    assert -1.0 < _fit_check(got).slack < -0.5
    assert got.signed.colour is Colour.yellow


def test_over_a_foot_short_beside_stays_red():
    got = _screen(75.0, 98.7)
    assert got.signed.colour is Colour.red


def test_a_lot_leaning_off_its_street_is_turned_to_fit():
    got = _screen(75.0, 103.0, lean_deg=1.6)
    assert got.fit.beside
    assert _fit_check(got).slack >= 0
    assert sm.off_bearing_deg(got.fit.angle_deg, 1.6) > 0.5
    assert got.signed.colour is not Colour.red


def test_a_width_a_drawing_cannot_hold_is_not_kept():
    """The court beside a building 0.3 ft too wide for the lot: inside the
    tolerance by the sums, but no plan is drawn, so none is taken."""
    got = _screen(72.7, 105.0)
    assert got.signed.colour is Colour.red


def test_a_court_beside_that_clears_is_never_asked_again(monkeypatch):
    def never(*_a, **_k):
        raise AssertionError("the pass ran on a lot whose court beside clears")

    monkeypatch.setattr(sm, "beside_near_pass", never)
    got = _screen(75.0, 105.0)
    assert got.fit.beside and _fit_check(got).slack >= 0


# The search itself.


def _zone():
    """The zone as an ordinary R7 lot reads it."""
    return _screen(75.0, 105.0)


@pytest.fixture(scope="module")
def r7():
    return _zone()


def _fit(rules, width: float, depth: float, **kw):
    room = shapely.box(X0, Y0, X0 + width, Y0 + depth)
    return sm.fit_for(
        # Any door face may turn to a side yard: the end-on building.
        Fitter(room, angles=(0.0, 1.0, 2.0, 90.0)).facing((90.0,), 45.0),
        POD,
        rules,
        placement=False,
        carved_rear_ft=None,
        frontage_ft=width + 10.0,
        street_deg=(0.0,),
        lot_width_ft=width + 10.0,
        **kw,
    )


def test_outside_the_pass_the_row_is_the_answer_and_the_miss_is_noted(r7):
    seen: set[str] = set()
    plain = _fit(r7.rules, 65.0, 79.5)
    with sm.beside_near_seen(seen):
        noted = _fit(r7.rules, 65.0, 79.5)
    assert noted == plain and not plain.beside
    assert seen == {POD.id}


def test_in_the_pass_the_nearest_court_beside_is_the_answer(r7):
    with sm.beside_near_pass():
        got = _fit(r7.rules, 65.0, 79.5)
        far = _fit(r7.rules, 65.0, 80.0 - finer.WITHIN_FT - 1.0)
    assert got.beside and got.best_depth_ft == 79.5
    assert not far.beside
    # Outside the block nothing of it is left.
    assert not _fit(r7.rules, 65.0, 79.5).beside


def test_far_from_fitting_beside_is_not_noted(r7):
    seen: set[str] = set()
    with sm.beside_near_seen(seen):
        _fit(r7.rules, 55.0, 79.5)
    assert not seen


# What is kept.


class _Read:
    def __init__(self, signed, unsigned, *, beside=True, drawing=None):
        self.fit = type("F", (), {"beside": beside})()
        self.signed = type("S", (), {"colour": signed})()
        self.screening = type("S", (), {"colour": unsigned})()
        self.drawing = {"fits": True, "court": [[0, 0]]} if drawing is None else drawing


RED = _Read(Colour.red, Colour.red, beside=False)
YELLOW = _Read(Colour.yellow, Colour.yellow, beside=False)


@pytest.mark.parametrize(
    ("got", "beside", "kept"),
    [
        (RED, _Read(Colour.green, Colour.green), True),
        (RED, _Read(Colour.yellow, Colour.yellow), True),
        (YELLOW, _Read(Colour.green, Colour.green), True),
        (YELLOW, _Read(Colour.yellow, Colour.yellow), False),
        (YELLOW, _Read(Colour.red, Colour.red), False),
        (YELLOW, _Read(Colour.green, Colour.red), False),
        (RED, _Read(Colour.green, Colour.green, beside=False), False),
        (RED, _Read(Colour.green, Colour.green, drawing={"fits": False, "court": [[0, 0]]}), False),
        (RED, _Read(Colour.yellow, Colour.yellow, drawing={"fits": False, "court": [[0, 0]]}), True),
        (RED, _Read(Colour.yellow, Colour.yellow, drawing={}), False),
        (RED, None, False),
    ],
)
def test_the_pass_only_ever_betters_a_lot(got, beside, kept):
    assert q.beside_near_kept(got, beside) is (beside if kept else got)


@pytest.mark.parametrize("street_above", [False, True])
@pytest.mark.parametrize("deep", [80.5, 79.9, 79.4])
def test_the_court_beside_starts_at_the_street_on_a_short_lot(deep, street_above):
    """3810 SE 130th Ave: the building stood on its far end in a room an inch
    short, so the car park beside it was drawn 45 ft back from the street line
    in place of 15. The last depth is past the half foot, drawn as a miss."""
    fitter = Fitter(shapely.box(0.0, 0.0, 68.0, deep), angles=(0.0,), res=0.125)
    fit = fitter.fit_beside(80.0, 25.0, band_ft=43.0, beyond=lambda _deep: 0.0, angles=(0.0,))
    y = deep + 15.0 if street_above else -15.0
    got = draw(
        fitter, fit, width_ft=80.0, depth_ft=25.0, lane_ft=0.0, court_depth_ft=0.0, court_beyond_ft=0.0,
        street=((0.0, y, 68.0, y),), beside_band_ft=43.0, beside_len_ft=45.0, short_ft=0.5,
    )
    assert got.fits == (deep > 79.5)
    assert got.court.distance(shapely.LineString([(0.0, y), (68.0, y)])) < 16.0
