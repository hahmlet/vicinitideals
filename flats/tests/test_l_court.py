"""The parking court in an L (FOLLOWUPS 4(a), Steph 2026-11-30: "build the
L-shaped parking court").

The screen charged one court shape: a rectangle behind the building as wide
as the building and its lane. A lot that holds the building strip but not
that whole width behind it -- the court standing on a narrower run of ground
against the lane's outer edge -- failed on the court's depth. The L puts the
court there, the plan the turning ledger (:class:`flats.fit.turning.Court`)
models: the lane runs straight onto the court's aisle. A court centred on
the strip (a T) or off the lane's edge is never tried.

These tests hold that the L is found where only it fits, never where it does
not, that it is tried only where the rectangle misses outright (so no lot
the rectangle passes changes), that the drawing stands it where the fit
found it, and that an L the drawing does not show is never GREEN.
"""

from __future__ import annotations

import dataclasses
import random

import pytest

shapely = pytest.importorskip("shapely")

import yaml  # noqa: E402

from flats.designs.model import Design, Orientation  # noqa: E402
from flats.fit.draw import draw  # noqa: E402
from flats.fit.rectangle import Fit, Fitter  # noqa: E402
from flats.ingest import quadfit  # noqa: E402
from flats.ingest.quadfit import (  # noqa: E402
    L_COURT_UNDRAWN,
    court_short,
    l_court_checked,
    l_court_kept,
)
from flats.score import screen as sc  # noqa: E402
from flats.score.paper import court_across, court_depth  # noqa: E402
from flats.score.screen import CLOSER_LOOK_L_COURT_UNDRAWN, Triage  # noqa: E402
from flats.score.slack import CheckResult, Verdict  # noqa: E402
from flats.tests.test_plan_on_lot import _green  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)
from flats.tests.test_side_court import Rules  # noqa: E402

pytestmark = pytest.mark.unit

POD = """
version: 1
label: pod80
typology: townhome_rear_court
footprint: {width_ft: 80, depth_ft: 25}
units: 4
stories: 2
height_ft: 26
parking: {stalls_per_unit: 1, config: rear_court}
delivery: {method: modular, crane_required: true, crane_reach_ft: 60}
"""


def pod() -> Design:
    return Design(**{**yaml.safe_load(POD), "id": "pod80"})


D = pod()
R = Rules()
ACROSS = court_across(D, R)
#: The building strip's width: the building, its lane, the flank reserve.
STRIP = D.footprint.width_ft + ACROSS.lane_ft + D.flank_reserve_ft
DEEP = court_depth(D, R, None)[0]


def _envelope(court_x0: float) -> shapely.Polygon:
    """The strip along the street (1 ft spare each way) and the court's run
    behind it, ``ACROSS.width_ft`` + 1 wide, from ``court_x0``."""
    strip = shapely.box(0, 0, STRIP + 1, D.footprint.depth_ft + 1)
    court = shapely.box(
        court_x0,
        D.footprint.depth_ft,
        court_x0 + ACROSS.width_ft + 1,
        D.footprint.depth_ft + 1 + DEEP + 1,
    )
    return strip.union(court)


def _fit(env, *, l_court: bool = True):
    was = sc.L_COURT
    sc.L_COURT = l_court
    try:
        with sc.l_court_pass():
            return sc.fit_for(Fitter(env, angles=[0.0, 90.0]), D, R)
    finally:
        sc.L_COURT = was


def _room(fit) -> float:
    return fit.slack_ft - sc._court_beyond_rear(D, R, None, None, fix=sc._fix(fit))


def _drawn(env, fit):
    return draw(
        Fitter(env, angles=[0.0, 90.0]),
        fit,
        width_ft=D.footprint.width_ft,
        depth_ft=D.footprint.depth_ft,
        lane_ft=ACROSS.lane_ft,
        court_depth_ft=DEEP,
        court_beyond_ft=sc._court_beyond_rear(D, R, None, None, fix=sc._fix(fit)),
        street=[(0, 0, STRIP + 1, 0)],
        paved_across_ft=max(ACROSS.width_ft, ACROSS.lane_ft),
        gap_ft=D.parking.building_gap_ft,
        flank_gap_ft=D.flank_reserve_ft,
    )


def test_the_court_is_narrower_than_the_strip() -> None:
    # The shape only exists where the court is narrower than the building
    # and its lane: the pod's four stalls across, 36 ft against 92.
    assert ACROSS.width_ft < STRIP


@pytest.mark.parametrize("high", [True, False], ids=["lane-east", "lane-west"])
def test_a_court_against_the_lane_edge_fits_as_an_l(high: bool) -> None:
    x0 = STRIP + 1 - (ACROSS.width_ft + 1) if high else 0.0
    env = _envelope(x0)

    rect = _fit(env, l_court=False)
    assert rect.court_shape == "rect"
    assert _room(rect) < -sc.L_TRY_BELOW_FT  # the rectangle misses outright

    fit = _fit(env)
    assert fit.court_shape == "L"
    assert fit.court_across_ft == pytest.approx(ACROSS.width_ft)
    assert fit.across_ft == pytest.approx(STRIP)
    assert _room(fit) >= 0  # and the L clears the court's whole depth
    assert fit.stalls == ACROSS.stalls

    got = _drawn(env, fit)
    assert got is not None and got.fits and got.court_shape == "L"
    assert got.to_json()["court_shape"] == "L"
    near = env.buffer(0.01)
    for part in (got.building, got.lane, got.court):
        assert near.covers(part)
    # The court stands on the lane's side of the strip and meets the lane.
    assert got.court.bounds[2] - got.court.bounds[0] < STRIP - 1
    assert got.court.distance(got.lane) < 0.5
    lane_mid = (got.lane.bounds[0] + got.lane.bounds[2]) / 2
    court_mid = (got.court.bounds[0] + got.court.bounds[2]) / 2
    strip_mid = (STRIP + 1) / 2
    assert (lane_mid > strip_mid) == (court_mid > strip_mid)


@pytest.mark.parametrize("high", [True, False], ids=["east", "west"])
def test_a_side_streets_court_stands_flush_with_an_end_of_the_building(high: bool) -> None:
    # No lane beside the building: the court, as wide as its row needs, stands
    # behind one end of it, never past that end into the flank's own reserve
    # (FOLLOWUPS 376; 1N1E10CD-18300).
    wide, deep = D.footprint.width_ft, D.footprint.depth_ft
    x0 = wide + 6 - (ACROSS.width_ft + 0.5) if high else 0.0
    env = shapely.box(0, 0, wide + 6, deep + 1).union(shapely.box(x0, deep, x0 + ACROSS.width_ft + 0.5, 2 * deep + DEEP))
    fit = Fit(
        across_ft=wide + 4.0, angle_deg=0.0, orientation=Orientation.width_facing, court_across_ft=ACROSS.width_ft,
        fits=True, width_ft=wide, depth_ft=deep, best_depth_ft=deep + DEEP, slack_ft=0.0,
    )
    kw = dict(
        width_ft=wide, depth_ft=deep, lane_ft=0.0, court_depth_ft=DEEP, court_beyond_ft=DEEP, street=[(0, 0, wide, 0)],
    )
    assert draw(Fitter(env, angles=[0.0]), fit, **kw) is None  # nothing says what feeds it
    got = draw(Fitter(env, angles=[0.0]), fit, side_drive=True, **kw)
    assert got.fits and got.lane is None and got.court_shape == "L"
    b, c = got.building.bounds, got.court.bounds
    assert c[2] - c[0] == pytest.approx(ACROSS.width_ft, abs=0.5) and c[2] - c[0] >= ACROSS.width_ft
    assert (c[2] if high else c[0]) == pytest.approx(b[2] if high else b[0], abs=0.5)
    assert env.buffer(0.01).covers(got.building) and env.buffer(0.01).covers(got.court)


def test_a_court_centred_on_the_strip_is_no_l() -> None:
    # A T: the court's ground behind the middle of the building, off both
    # ends. The lane would have to turn to reach it; the ledger never drove
    # that, so it is not offered.
    env = _envelope((STRIP + 1 - (ACROSS.width_ft + 1)) / 2)
    fit = _fit(env)
    assert fit.court_shape == "rect"
    assert _room(fit) < 0


def test_the_l_is_off_when_switched_off() -> None:
    env = _envelope(0.0)
    assert _fit(env, l_court=False).court_shape == "rect"


def test_the_l_is_searched_only_inside_its_pass() -> None:
    # The bridge screens the rectangle whole first; a fit asked outside the
    # L pass is the rectangle's, whoever asks.
    env = _envelope(0.0)
    assert sc.fit_for(Fitter(env, angles=[0.0, 90.0]), D, R).court_shape == "rect"
    assert _fit(env).court_shape == "L"


def test_the_l_is_tried_only_past_the_fit_tolerance() -> None:
    # A rectangle inside the tolerance is a tight fit the screen already
    # reads; the L must never be what turns it.
    from flats.score import slack

    tol = slack.load_policy().tolerance_for("fit_ft")
    assert sc.L_TRY_BELOW_FT >= tol


def _shapes(rng: random.Random):
    for _ in range(60):
        w = rng.uniform(60, 140)
        d = rng.uniform(20, 120)
        base = shapely.box(0, 0, w, d)
        kind = rng.random()
        if kind < 0.3:
            yield base
            continue
        # A notch or an extension behind: the shapes an L or a T would use.
        cw = rng.uniform(20, w)
        cx = rng.uniform(0, w - cw)
        cd = rng.uniform(5, 80)
        if kind < 0.65:
            yield base.union(shapely.box(cx, d - 1, cx + cw, d + cd))
        else:
            yield base.difference(shapely.box(cx, d * rng.uniform(0.3, 0.9), cx + cw, d + 1))


def test_no_fit_the_rectangle_holds_changes() -> None:
    # The rectangle runs first: wherever it passes, or misses only inside
    # the tolerance, the L leaves the fit exactly as it was.
    rng = random.Random(20261130)
    ls = 0
    for env in _shapes(rng):
        off = _fit(env, l_court=False)
        on = _fit(env)
        if on.court_shape == "L":
            ls += 1
            assert _room(off) < -sc.L_TRY_BELOW_FT
            assert _room(on) >= 0
        else:
            assert on == off
    assert ls  # the sample does exercise the L


# --- the plan has to show it ------------------------------------------------


def _l_green(corpus, policies, drawing):  # noqa: F811
    _, s = _green(corpus, policies)
    fit = dataclasses.replace(s.fit, court_across_ft=36.0)
    return dataclasses.replace(s, fit=fit, drawing=drawing)


def _ring(x0, y0, x1, y1):
    return [list(p) for p in shapely.box(x0, y0, x1, y1).exterior.coords]


def test_an_undrawn_l_is_never_green(corpus, policies) -> None:  # noqa: F811
    for drawing in (
        None,
        {"fits": False, "court": _ring(0, 30, 36, 80), "court_shape": "L"},
        {"fits": True, "court": None, "court_shape": "L"},
        {"fits": True, "court": _ring(0, 30, 92, 80)},  # drawn as the rectangle
    ):
        s = _l_green(corpus, policies, drawing)
        got = l_court_checked(s)
        assert got.screening.triage is Triage.yellow
        assert got.signed.triage is Triage.yellow
        assert CLOSER_LOOK_L_COURT_UNDRAWN in got.signed.reasons
        assert [f.code for f in got.signed.flags if f.code == L_COURT_UNDRAWN]


def test_a_drawn_l_and_a_rectangle_are_left_alone(corpus, policies) -> None:  # noqa: F811
    drawn = {"fits": True, "court": _ring(56, 30, 92, 80), "court_shape": "L"}
    s = _l_green(corpus, policies, drawn)
    assert l_court_checked(s) is s
    _, rect = _green(corpus, policies)
    assert rect.fit.court_across_ft is None
    assert l_court_checked(dataclasses.replace(rect, drawing=None)).signed.triage is Triage.green


def test_the_l_is_driven_like_the_rectangle() -> None:
    # The car in the court is asked of every court that is not a column or
    # beside the building: an L is neither, so the same turning check
    # charges it (flats.score.screen, court_turns).
    fit = _fit(_envelope(0.0))
    assert fit.court_shape == "L"
    assert not fit.column and not fit.beside
    assert fit.court_fix is not None


# --- the rectangle's answer first ------------------------------------------


def _as(s, triage, *, short: bool, l_shape: bool = False):
    fit_check = CheckResult(
        check="fit_ft",
        observed=40.0,
        threshold=60.0 if short else 30.0,
        is_maximum=False,
        slack=-20.0 if short else 10.0,
        tolerance=0.5,
        verdict=Verdict.fails if short else Verdict.passes,
    )

    def to(x):
        return dataclasses.replace(x, triage=triage, checks=(fit_check,))

    fit = dataclasses.replace(
        s.fit, slack_ft=15.0, court_across_ft=36.0 if l_shape else None
    )
    drawing = {"fits": True, "court": _ring(56, 30, 92, 80), "court_shape": "L"} if l_shape else None
    return dataclasses.replace(
        s, fit=fit, screening=to(s.screening), signed=to(s.signed), drawing=drawing
    )


def test_only_a_court_miss_is_screened_again(corpus, policies) -> None:  # noqa: F811
    _, s = _green(corpus, policies)
    assert court_short(_as(s, Triage.red, short=True))
    assert not court_short(_as(s, Triage.red, short=False))
    # A strip that does not stand is no L's to rescue.
    no_strip = _as(s, Triage.red, short=True)
    no_strip = dataclasses.replace(no_strip, fit=dataclasses.replace(no_strip.fit, slack_ft=-1.0))
    assert not court_short(no_strip)


def _by_triage(monkeypatch) -> None:
    # Stand-in map colour: the test's lots carry their colour as a triage
    # (UNKNOWN shows YELLOW, as the flag plan shows it).
    shown = {Triage.green: 0, Triage.yellow: 1, Triage.unknown: 1, Triage.red: 2}
    monkeypatch.setattr(quadfit, "_l_colour", lambda x: shown[x.triage])


@pytest.mark.parametrize(
    ("rect", "ell", "kept"),
    [
        (Triage.red, Triage.green, "L"),
        (Triage.red, Triage.yellow, "L"),
        (Triage.red, Triage.unknown, "L"),
        (Triage.yellow, Triage.green, "L"),
        (Triage.unknown, Triage.green, "L"),
        (Triage.red, Triage.red, "rect"),
        (Triage.yellow, Triage.unknown, "rect"),
        (Triage.unknown, Triage.yellow, "rect"),
        (Triage.yellow, Triage.red, "rect"),
        (Triage.unknown, Triage.red, "rect"),
        (Triage.yellow, Triage.yellow, "rect"),
        (Triage.green, Triage.green, "rect"),
    ],
)
def test_the_l_is_kept_only_where_it_does_better(  # noqa: F811
    corpus, policies, monkeypatch, rect, ell, kept
) -> None:
    _by_triage(monkeypatch)
    _, s = _green(corpus, policies)
    r = _as(s, rect, short=True)
    e = _as(s, ell, short=False, l_shape=True)
    got = l_court_kept(r, e)
    assert (got is e) == (kept == "L")
    assert got is e or got is r


def test_the_unsigned_colour_may_not_get_worse(corpus, policies, monkeypatch) -> None:  # noqa: F811
    _by_triage(monkeypatch)
    _, s = _green(corpus, policies)
    r = _as(s, Triage.red, short=True)
    r = dataclasses.replace(r, screening=dataclasses.replace(r.screening, triage=Triage.green))
    e = _as(s, Triage.green, short=False, l_shape=True)
    e = dataclasses.replace(e, screening=dataclasses.replace(e.screening, triage=Triage.yellow))
    assert l_court_kept(r, e) is r


def test_the_real_colour_is_the_flag_plans(corpus, policies) -> None:  # noqa: F811
    # Without the stand-in the chooser reads the map colour: a green plan
    # has no bind and no flag, so an L that is also green is not better.
    _, s = _green(corpus, policies)
    r = _as(s, Triage.red, short=True)
    e = _as(s, Triage.green, short=False, l_shape=True)
    assert r.signed.colour is e.signed.colour
    assert l_court_kept(r, e) is r


def test_a_plan_that_does_not_miss_on_its_court_keeps_it(corpus, policies, monkeypatch) -> None:  # noqa: F811
    _by_triage(monkeypatch)
    _, s = _green(corpus, policies)
    r = _as(s, Triage.unknown, short=False)
    e = _as(s, Triage.green, short=False, l_shape=True)
    assert l_court_kept(r, e) is r
    # Nor is a better answer taken that does not stand on an L.
    r = _as(s, Triage.red, short=True)
    assert l_court_kept(r, _as(s, Triage.green, short=False)) is r
    assert l_court_kept(r, None) is r


def test_an_l_the_plan_does_not_draw_is_never_kept(corpus, policies, monkeypatch) -> None:  # noqa: F811
    # FOLLOWUPS 4(a) slice (b)'s safety rule, folded into slice 1: a better
    # colour on an L the drawing does not stand is no rescue; the
    # rectangle's answer stands, whatever colour the L reached.
    _by_triage(monkeypatch)
    _, s = _green(corpus, policies)
    r = _as(s, Triage.red, short=True)
    e = _as(s, Triage.green, short=False, l_shape=True)
    assert l_court_kept(r, e) is e
    for drawing in (
        None,
        {"fits": False, "court": _ring(0, 30, 36, 80), "court_shape": "L"},
        {"fits": True, "court": _ring(0, 30, 92, 80)},
        {"fits": True, "court": [], "court_shape": "L"},
    ):
        assert l_court_kept(r, dataclasses.replace(e, drawing=drawing)) is r
