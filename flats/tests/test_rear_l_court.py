"""The L court fed from a REAR alley (FOLLOWUPS 281, lane rear-l-court
2026-12-16).

The rectangle behind the building is as wide as the building. A row of four
stalls backing straight out into the rear alley is 36 ft wide, so on a lot
that narrows toward its alley it stands behind one END of the building where
the rectangle misses (1N1E08CD17500). The L court was tried only for a court
reached down a lane from the street; any alley stopped it.

These tests hold that the L is found there, that it stands against the alley
and nowhere else (the false GREEN fixed 2026-12-15: an alley counted as the
aisle of a court that does not back onto it), and that a lot the rectangle
answers is left alone.
"""

from __future__ import annotations

import json

import pytest
import shapely

from flats.designs.model import load_catalog
from flats.encode.load import load_trusted
from flats.fit.draw import AlleyStretch, draw, stretch_window
from flats.fit.rectangle import Fitter
from flats.ingest import quadfit as q
from flats.score import relief, slack
from flats.score import screen as sc
from flats.score.flags import Colour
from flats.score.paper import Alley
from flats.tests.test_l_court import ACROSS, D, STRIP, R, _envelope
from flats.tests.test_quadfit_bridge import X0, Y0, row

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


@pytest.fixture(scope="module")
def design():
    """The live design: 80 x 25 ft."""
    return next(d for d in load_catalog().active() if d.footprint.width_ft == 80.0)


def _lot(corpus, *, width=96, deep=86, shallow=52, deep_w=48, zone="R5", alley_on="deep", cover=None):
    """Mid-block, the street south. ``deep`` ft deep over the west ``deep_w``
    ft and ``shallow`` over the rest, so the building's 80 ft stand along the
    street and only its west end has ground behind it for cars. The 14 ft
    alley runs behind the deep part, or (``alley_on="shallow"``) behind the
    other."""
    x, y, m, n = X0 + width, Y0 + deep, X0 + deep_w, Y0 + shallow
    far, near = ("A", "S") if alley_on == "deep" else ("S", "A")
    edges = [
        [X0, Y0, x, Y0, "F"],
        [x, Y0, x, n, "S"],
        [x, n, m, n, near],
        [m, n, m, y, "S"],
        [m, y, X0, y, far],
        [X0, y, X0, Y0, "S"],
    ]
    covers = [
        (cover or "1" * max(1, int(abs(e[2] - e[0]) // 5))) if e[4] == "A" else None for e in edges
    ]
    ground = shapely.Polygon([(e[0], e[1]) for e in edges])
    fields = dict(
        zone=zone,
        area_sqft=ground.area,
        lot_wkb=shapely.to_wkb(ground),
        edges_json=json.dumps(edges),
        alley_width_ft=14.0,
        alley_cover_json=json.dumps(covers),
    )
    return q.lot_from_row(row(**fields), corpus.layers)


def _screen(design, lot, corpus):
    (s,) = q.screen_lot(
        lot, [design], rules=corpus, policy=slack.load_policy(), relief=relief.load_policy(), step_deg=30.0
    )
    return s


def _box(ring):
    a = shapely.Polygon(ring).bounds
    return tuple(round(v - o, 1) for v, o in zip(a, (X0, Y0, X0, Y0)))


def test_the_row_stands_behind_one_end_of_the_building_on_the_alley(corpus, design, monkeypatch) -> None:
    lot = _lot(corpus)
    s = _screen(design, lot, corpus)
    assert s.signed.colour is not Colour.red and not s.signed.binds
    assert s.fit.court_across_ft is not None and q._alley_kind(s) == q.ALLEY_ROW
    assert s.drawing["court_shape"] == "L" and s.drawing["lane"] is None
    building, court = _box(s.drawing["building"]), _box(s.drawing["court"])
    assert building[2] - building[0] == 80.0  # along the street
    assert court[2] <= 48.0 and court[3] <= 86.0  # behind the west end, on the lot
    assert court[1] == building[3]
    assert not q.court_off_stretch(s, s.drawing)
    # And nothing but the L opens it.
    monkeypatch.setattr(sc, "L_COURT", False)
    off = _screen(design, lot, corpus)
    assert off.signed.colour is Colour.red and "fit_ft" in {b.check for b in off.signed.binds}


def test_a_court_that_does_not_back_onto_the_alley_stays_red(corpus, design) -> None:
    """The same ground, the alley behind the OTHER end: the row would back
    into the neighbour at the deep part's own line."""
    s = _screen(design, _lot(corpus, alley_on="shallow"), corpus)
    assert s.signed.colour is Colour.red and "fit_ft" in {b.check for b in s.signed.binds}
    assert s.fit.court_across_ft is None


def test_the_alley_has_to_cover_the_whole_row(corpus, design) -> None:
    """Steph 2026-09-28 (rulings.yaml 2026-09-28-partial-alley): 20 ft of
    alley behind a 36 ft row backs the end stalls into a neighbour's yard."""
    ground = dict(width=110, deep_w=60, deep=78)
    s = _screen(design, _lot(corpus, cover="1" * 4 + "0" * 8, **ground), corpus)
    assert s.signed.colour is Colour.red and s.fit.court_across_ft is None
    # Fifty feet of it behind the row, the rest of the line bare: enough.
    s = _screen(design, _lot(corpus, cover="0" * 2 + "1" * 10, **ground), corpus)
    assert s.signed.colour is not Colour.red and s.fit.court_across_ft is not None
    assert not q.court_off_stretch(s, s.drawing)


def test_a_lot_the_rectangle_answers_keeps_it(corpus, design) -> None:
    s = _screen(design, _lot(corpus, width=100, deep=100, shallow=99, deep_w=50), corpus)
    assert s.signed.colour is not Colour.red and s.fit.court_across_ft is None


def test_the_ground_the_cars_cross_is_no_garden(corpus, design, monkeypatch) -> None:
    """On a deeper lot the row stands well off the alley and its cars drive
    over the lot's own ground to it: no outdoor square stands there."""
    s = _screen(design, _lot(corpus, deep=108), corpus)
    assert s.fit.court_across_ft is not None and s.signed.colour is not Colour.red
    court = shapely.Polygon(s.drawing["court"])
    way = q._swept_out(court, [line for run in q._aisle_runs(s.lot) for line in run])
    x1, _, x2, top = court.bounds
    assert Y0 + 108 - top > 20 and way.covers(shapely.box(x1, top, x2, Y0 + 108))

    fitter = Fitter(s.envelope.geom, angles=[0.0, 90.0], ground=s.envelope.ground)
    square = (s.lot, design, s.rules, s.fit, fitter, s.envelope)
    left = q.outdoor_square(*square)
    monkeypatch.setattr(q, "_swept_out", lambda court, alley: None)
    assert left < q.outdoor_square(*square)


# --- the fit and the drawing ----------------------------------------------------


def test_an_alley_the_driveway_is_not_sent_to_changes_nothing() -> None:
    """A code with no word on alleys brings the lane in from the street, and
    the L stands against it as on any lot (Cornelius 1N333DA01400)."""
    env, plain = _envelope(0.0), None
    for alley in (None, Alley(width_ft=16.0, at_rear=True, at_side=False, rear_whole=True)):
        with sc.l_court_pass():
            fit = sc.fit_for(Fitter(env, angles=[0.0, 90.0]), D, R, alley=alley)
        assert fit.court_shape == "L"
        plain = plain or fit
        assert (fit.across_ft, fit.best_depth_ft, fit.angle_deg) == (
            plain.across_ft, plain.best_depth_ft, plain.angle_deg
        )
    assert plain.across_ft == pytest.approx(STRIP) and ACROSS.lane_ft > 0


GROUND = shapely.box(0, 0, 81, 26).union(shapely.box(0, 0, 37, 56))  # the court's run at the west end


def _laneless():
    fitter = Fitter(GROUND, angles=[0.0, 90.0])
    fit = fitter.fit_l(80.0, 25.0, lane_ft=0.0, court_width_ft=36.0, beyond_ft=29.0, over_ft=0.0)
    assert fit is not None
    kw = dict(width_ft=80.0, depth_ft=25.0, court_depth_ft=29.0, court_beyond_ft=29.0)
    return fitter, fit, kw


def _alley_at(x0: float, x1: float) -> AlleyStretch:
    got = AlleyStretch.of([[(x1, 57.0, x0, 57.0)]], 36.0, 4.0)
    assert got is not None
    return got


def test_the_alley_is_read_behind_the_court_not_the_whole_strip() -> None:
    fitter, fit, kw = _laneless()
    assert stretch_window(fitter, fit, stretch=_alley_at(0, 37), **kw)
    # Forty feet of alley behind the building's east end, none behind the court.
    assert not stretch_window(fitter, fit, stretch=_alley_at(41, 81), **kw)


def test_an_l_with_no_lane_and_no_alley_is_not_drawn() -> None:
    fitter, fit, kw = _laneless()
    street = [(0, 0, 81, 0)]
    assert draw(fitter, fit, lane_ft=0.0, street=street, **kw) is None
    got = draw(fitter, fit, lane_ft=0.0, street=street, stretch=_alley_at(0, 37), **kw)
    assert got is not None and got.fits and got.court_shape == "L"
    assert got.lane is None or got.lane.is_empty
    assert got.court.bounds[2] <= 37.5
