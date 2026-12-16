"""A plan red only on where it stands is screened turned the other way round
(:mod:`flats.ingest.turned`; wrong-red round 2, cause 2; rulings.yaml
``2026-09-19-orientation-choice-order``,
``2026-11-03-green-plan-beats-yellow-preferred``).

The contracts:

* only a plan RED on placement checks alone, that fits, is turned, and only
  where the code leaves the way round open;
* the turned plan is kept only where its map colour is the better and neither
  reading is worse;
* a turned building whose lane reaches no street is never kept;
* a turned building stood back from the street pays for the longer drive: it
  stays out of GREEN where the ground left, or the outdoor square, no longer
  holds, or where only a drive bent round the building reaches its lane (held
  back in wrong-red round 2: 1S2E12AB 06900, R7, 57.1 ft back; 1S2E20CB
  06700, R5, 18.3 ft back).
"""

from __future__ import annotations

import dataclasses

import pytest

shapely = pytest.importorskip("shapely")

from flats.designs.model import Orientation  # noqa: E402
from flats.fit.rectangle import Fitter, only_orientation, orientation_held  # noqa: E402
from flats.geom.edges import EdgeClass, LotEdges, Tier  # noqa: E402
from flats.ingest import turned as tn  # noqa: E402
from flats.score import flags as flag_plan  # noqa: E402
from flats.score.flags import Colour  # noqa: E402
from flats.score.screen import Triage  # noqa: E402
from flats.score.slack import CheckResult, Verdict  # noqa: E402
from flats.tests.test_court_end import _box, _edge, _rules_with  # noqa: E402
from flats.tests.test_plan_on_lot import _green  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.unit

WIDE, DEEP = Orientation.width_facing, Orientation.depth_facing
LOT = shapely.box(0, 0, 100, 250)


# --- the fit, one way round alone ---------------------------------------------


def _fitter(wide: float, deep: float) -> Fitter:
    return Fitter(shapely.box(0, 0, wide, deep), angles=(0.0,))


def test_the_fit_is_held_to_one_way_round() -> None:
    f = _fitter(100, 60)
    free = f.fit(76.0, 35.0)
    assert free.fits and free.orientation is WIDE and orientation_held() is None
    with only_orientation(DEEP):
        assert orientation_held() is DEEP
        held = f.fit(76.0, 35.0)
        # 76 ft does not stand in 60: the miss of the way asked, never the
        # other way's pass.
        assert held.orientation is DEEP and not held.fits
        beside = f.fit_beside(76.0, 35.0, band_ft=40.0, beyond=lambda deep: 0.0, angles=(0.0,))
        assert beside.orientation is DEEP
    assert orientation_held() is None and f.fit(76.0, 35.0) == free


def test_a_footprint_the_code_fixes_is_still_searched_its_own_way() -> None:
    with only_orientation(DEEP):
        assert _fitter(100, 60).fit(76.0, 35.0, allow_flip=False).orientation is WIDE


# --- which plans are turned -----------------------------------------------------


@pytest.fixture
def green(corpus, policies):  # noqa: F811
    _, s = _green(corpus, policies)
    edges = LotEdges(
        Tier.clean,
        (
            _edge(0, 0, 100, 0, EdgeClass.front),
            _edge(100, 0, 100, 250, EdgeClass.side),
            _edge(100, 250, 0, 250, EdgeClass.rear),
            _edge(0, 250, 0, 0, EdgeClass.side),
        ),
        (90.0,), 100.0, 1.0,
    )
    lot = dataclasses.replace(
        s.lot, edges=edges, lot_geom=LOT, carve=None, steep=None,
        facts=dataclasses.replace(s.lot.facts, lot_sqft=25000.0),
    )
    fit = dataclasses.replace(s.fit, orientation=WIDE, slack_ft=10.0, fits=True, angle_deg=0.0, beside=False)
    bare = dataclasses.replace(s.signed, checks=(), binds=(), flags=(), reasons=(), triage=Triage.green)
    s = dataclasses.replace(s, lot=lot, fit=fit, signed=bare, screening=bare, street_edges=None)
    return dataclasses.replace(s, rules=_rules_with(s, setback_front_ft=10.0))


def _red(s, *checks):
    binds = tuple(flag_plan.Bind(c, 8.0, 6.0, -2.0) for c in checks)
    v = dataclasses.replace(s.signed, triage=Triage.red, binds=binds, reasons=checks)
    return dataclasses.replace(s, signed=v, screening=v)


def _stood(s, back: float, *, lane: bool = True):
    """``s`` turned: the building's face ``back`` ft from the street, its lane
    beside it, the court behind."""
    drawing = {
        "fits": True,
        "building": _box(shapely.box(10, back, 45, back + 76)),
        "lane": _box(shapely.box(45, back, 57, back + 81)) if lane else None,
        "court": _box(shapely.box(10, back + 81, 57, back + 126)),
    }
    return dataclasses.replace(s, drawing=drawing, fit=dataclasses.replace(s.fit, orientation=DEEP))


def test_only_a_plan_red_on_its_place_is_worth_turning(green) -> None:
    assert tn.worth_turning(_red(green, "fire_access_ft")) is DEEP
    assert tn.worth_turning(_red(green, "fire_access_ft", "foundation_steps_cap")) is DEEP
    assert tn.worth_turning(green) is None
    assert tn.worth_turning(_red(green, "fire_access_ft", "coverage_pct")) is None
    assert tn.worth_turning(_red(green, "fit_ft")) is None


def test_a_plan_with_no_room_or_one_way_round_is_not_turned(green) -> None:
    red = _red(green, "foundation_stair_room")
    tight = lambda ft: dataclasses.replace(red, fit=dataclasses.replace(red.fit, slack_ft=ft))  # noqa: E731
    assert tn.worth_turning(tight(-0.5)) is DEEP
    assert tn.worth_turning(tight(-0.6)) is None
    fixed = dataclasses.replace(red, rules=_rules_with(red, orientation_constraint="axis_required"))
    assert tn.worth_turning(fixed) is None


# --- what is kept ------------------------------------------------------------------


def test_the_turned_plan_is_screened_once_and_kept_where_better(green) -> None:
    asked = []

    def again(designs):
        asked.append((orientation_held(), [d.id for d in designs]))
        return [_stood(green, 10.0)]

    red = _red(green, "fire_access_ft")
    (out,) = tn.turned_checked(green.lot, [green.design], [red], again=again)
    assert asked == [(DEEP, [green.design.id])]
    assert out.signed.colour is Colour.green and out.fit.orientation is DEEP


def test_the_whole_turned_screen_runs_only_where_one_pass_of_it_is_not_red(green) -> None:
    red, good, ran = _red(green, "fire_access_ft"), _stood(green, 10.0), []

    def again(designs):
        ran.append(orientation_held())
        return [good]

    def one(plan):
        return lambda designs: [plan] if orientation_held() is DEEP else []

    miss = _stood(_red(green, "wall_opening_gap_ft"), 10.0)
    assert tn.turned_checked(green.lot, [green.design], [red], again=again, first=one(miss)) == [red]
    assert ran == []
    (out,) = tn.turned_checked(green.lot, [green.design], [red], again=again, first=one(good))
    assert ran == [DEEP] and out.signed.colour is Colour.green


def test_a_turned_plan_no_better_is_not_kept(green) -> None:
    red = _red(green, "fire_access_ft")
    alt = _stood(_red(green, "wall_opening_gap_ft"), 10.0)
    assert tn.turned_kept(red, alt, DEEP, green.lot) is red
    # The other reading worse: not kept.
    split = dataclasses.replace(red, screening=green.screening)
    worse = dataclasses.replace(_stood(green, 10.0), screening=alt.screening)
    assert tn.turned_kept(split, worse, DEEP, green.lot) is split


def test_a_plan_not_turned_or_not_drawn_is_not_kept(green) -> None:
    red, alt = _red(green, "fire_access_ft"), _stood(green, 10.0)
    same = dataclasses.replace(alt, fit=dataclasses.replace(alt.fit, orientation=WIDE))
    assert tn.turned_kept(red, same, DEEP, green.lot) is red
    for drawing in (None, {**alt.drawing, "fits": False}):
        assert tn.turned_kept(red, dataclasses.replace(alt, drawing=drawing), DEEP, green.lot) is red


def test_nothing_is_turned_inside_a_turned_screen_or_switched_off(green, monkeypatch) -> None:
    def never(designs):
        raise AssertionError("screened again")

    red = _red(green, "fire_access_ft")
    with only_orientation(DEEP):
        assert tn.turned_checked(green.lot, [green.design], [red], again=never) == [red]
    monkeypatch.setattr(tn, "TURNED", False)
    assert tn.turned_checked(green.lot, [green.design], [red], again=never) == [red]
    monkeypatch.setattr(tn, "TURNED", True)
    assert tn.turned_checked(green.lot, [green.design], [green], again=never) == [green]


# --- the drive from the street ---------------------------------------------------------


def _check(name: str, slack: float) -> CheckResult:
    return CheckResult(name, 50.0 + slack, 50.0, name == "impervious_pct", slack, 0.0, Verdict.passes)


def _with(s, *checks, **rules):
    v = dataclasses.replace(s.signed, checks=tuple(checks))
    return dataclasses.replace(s, signed=v, screening=v, rules=_rules_with(s, **rules))


@pytest.mark.parametrize("back", [57.1, 18.3])
@pytest.mark.parametrize("name", ["landscaped_pct", "open_space_pct", "impervious_pct", "open_space_sqft"])
def test_a_building_stood_back_pays_for_its_longer_drive(green, back, name) -> None:
    """1S2E12AB 06900 and 1S2E20CB 06700: the drive past the 10 ft setback."""
    extra = (back - 10.0) * 12.0
    unit = 1.0 if name == "open_space_sqft" else 250.0  # one percent of the lot
    red = _red(green, "fire_access_ft")
    short = _stood(_with(green, _check(name, (extra - 5.0) / unit)), back)
    out = tn.turned_kept(red, short, DEEP, green.lot)
    assert out.signed.colour is Colour.yellow and out.screening.triage is Triage.yellow
    assert tn.PAVEMENT in {f.code for f in out.signed.flags}
    flag_plan.validate(out.signed.flags)  # the write gate takes it
    room = _stood(_with(green, _check(name, (extra + 5.0) / unit)), back)
    assert tn.turned_kept(red, room, DEEP, green.lot).signed.colour is Colour.green


def test_a_drive_that_must_bend_round_the_building_is_not_green(green) -> None:
    """1S2E12AB 06900: an L-shaped lot whose street lies past its north arm;
    the lane's mouth faces a neighbour's lot, and only a drive bent round the
    building reaches the court."""
    lot_geom = shapely.union(shapely.box(0, 130, 120, 187), shapely.box(33, 0, 120, 130))
    edges = (
        _edge(0, 130, 0, 187, EdgeClass.front),
        _edge(0, 187, 120, 187, EdgeClass.side),
        _edge(120, 187, 120, 0, EdgeClass.rear),
        _edge(120, 0, 33, 0, EdgeClass.side),
        _edge(33, 0, 33, 130, EdgeClass.side),
        _edge(33, 130, 0, 130, EdgeClass.side),
    )
    lot = dataclasses.replace(
        green.lot, lot_geom=lot_geom, edges=dataclasses.replace(green.lot.edges, edges=edges)
    )
    s = dataclasses.replace(green, lot=lot)
    drawing = {
        "fits": True,
        "building": _box(shapely.box(40, 90, 65, 170)),
        "lane": _box(shapely.box(40, 78, 65, 90)),
        "court": _box(shapely.box(65, 78, 116, 170)),
    }
    fit = dataclasses.replace(s.fit, orientation=DEEP, angle_deg=90.0)
    alt = dataclasses.replace(s, drawing=drawing, fit=fit)
    out = tn.turned_kept(_red(s, "fire_access_ft"), alt, DEEP, lot)
    assert out.signed.colour is Colour.yellow
    assert "bends" in next(f.source for f in out.signed.flags if f.code == tn.PAVEMENT)


def test_the_outdoor_square_is_read_with_the_drive_paved(green) -> None:
    # 57 ft back on a lot 60 ft wide: the one clear square stands before the
    # building, and the drive cuts it from 47 ft to under 40.
    lot = dataclasses.replace(green.lot, lot_geom=shapely.box(0, 0, 60, 200))
    s = dataclasses.replace(green, lot=lot)
    red = _red(s, "fire_access_ft")
    for side, colour in ((30.0, Colour.green), (46.0, Colour.yellow)):
        alt = _stood(_with(s, open_space_min_dimension_ft=side), 57.1)
        assert tn.turned_kept(red, alt, DEEP, lot).signed.colour is colour


def test_a_drive_over_an_overlay_is_not_green(green) -> None:
    lot = dataclasses.replace(green.lot, carve=shapely.box(40, 20, 70, 30))
    s = dataclasses.replace(green, lot=lot)
    red = _red(s, "fire_access_ft")
    assert tn.turned_kept(red, _stood(s, 57.1), DEEP, lot).signed.colour is Colour.yellow


def test_a_lane_that_reaches_no_street_is_not_kept(green) -> None:
    # A flag lot whose pole is 8 ft wide, under the 12 ft drive.
    pole = shapely.union(shapely.box(0, 30, 100, 250), shapely.box(0, 0, 8, 30))
    edges = (
        _edge(0, 0, 8, 0, EdgeClass.front),
        _edge(8, 0, 8, 30, EdgeClass.side),
        _edge(8, 30, 100, 30, EdgeClass.side),
        _edge(100, 30, 100, 250, EdgeClass.side),
        _edge(100, 250, 0, 250, EdgeClass.rear),
        _edge(0, 250, 0, 0, EdgeClass.side),
    )
    lot = dataclasses.replace(
        green.lot, lot_geom=pole, edges=dataclasses.replace(green.lot.edges, edges=edges)
    )
    s = dataclasses.replace(green, lot=lot)
    red = _red(s, "fire_access_ft")
    assert tn.turned_kept(red, _stood(s, 57.1), DEEP, lot) is red


def test_the_flag_and_its_reason_have_words() -> None:
    from app.api.routers.ui_flats import _REASON_WORDS
    from flats.score.screen import FACT_UNOBSERVED

    assert tn.REASON == FACT_UNOBSERVED and tn.REASON in _REASON_WORDS
    assert tn.PAVEMENT in flag_plan.load_registry()
