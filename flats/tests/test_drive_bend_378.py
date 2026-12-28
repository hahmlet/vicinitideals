"""A GREEN whose driveway bends: a car is driven over it (FOLLOWUPS 378).

89 GREEN lots of run 150 rested on a drive routed over the lot, and nothing
asked whether a car could take its corners.
"""

from __future__ import annotations

import dataclasses
import math
from types import SimpleNamespace

import pytest

shapely = pytest.importorskip("shapely")

from shapely.geometry import LineString, Polygon  # noqa: E402

from flats.fit import drive_bend as db  # noqa: E402
from flats.fit.turning import Court  # noqa: E402
from flats.fit.two_rows import TwoRowCourt  # noqa: E402
from flats.ingest import court_spot, drive_bends, quadfit  # noqa: E402
from flats.score import flags as flag_plan  # noqa: E402
from flats.score.screen import CLOSER_LOOK_DRIVE_BEND, DRIVE_BENDS, Triage  # noqa: E402
from flats.tests.test_drive_spot import _plan  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.unit

COURT = Court(stalls=4, stall_w_ft=8.5, stall_d_ft=18.0, aisle_ft=30.0, gap_ft=5.0, lane_ft=12.0, extra_ft=1.0)
# A 140 x 190 lot, its street along the south; the pod 60 ft back with its
# 12 ft lane on the east flank and the court behind.
LOT = shapely.box(0, 0, 140, 190)
SOUTH = (0.0, 0.0, 140.0, 0.0)


def _ring(shape) -> list[list[float]]:
    return [list(c) for c in shape.exterior.coords]


PLAN = {
    "fits": True,
    "building": _ring(shapely.box(20, 60, 100, 85)),
    "lane": _ring(shapely.box(100, 60, 112, 85)),
    "court": _ring(shapely.box(20, 85, 112, 138)),
}


def _drive(*path) -> Polygon:
    """A 12 ft drive along ``path``, from the lane's foot to past the street."""
    band = LineString(path).buffer(6.0, cap_style="flat", join_style="mitre")
    return band.intersection(LOT)


STRAIGHT = _drive((106, 60), (106, -5))
#: Eight feet across in thirty: a car follows it.
EASY = _drive((106, 60), (106, 50), (98, 20), (98, -5))
#: Out of the lane, square left, square right again: 12 ft of paving at each corner.
HARD = _drive((106, 60), (106, 40), (60, 40), (60, -5))


def _fits(run, **how):
    return db.car_fits(PLAN, run, LOT, [SOUTH], COURT, **how)


def test_the_car_takes_a_straight_drive_and_an_easy_bend_and_not_a_square_one() -> None:
    assert _fits(STRAIGHT) is True
    assert _fits(EASY) is True
    assert _fits(EASY, square_only=True) is True
    assert _fits(HARD) is False


def test_wider_paving_at_the_corners_lets_it_through() -> None:
    wide = shapely.union_all([HARD, shapely.box(60, 20, 112, 60)])
    assert _fits(wide) is True


def test_a_slanted_mouth_is_only_taken_where_the_code_names_no_angle() -> None:
    slant = _drive((106, 60), (106, 52), (70, -10))
    got = db.ways(PLAN, slant, LOT, [SOUTH], COURT)
    assert [round(math.degrees(w.out)) for w in got] == [-90, -120]
    assert len(db.ways(PLAN, slant, LOT, [SOUTH], COURT, square_only=True)) == 1


def test_what_cannot_be_asked_is_none() -> None:
    # A court nobody proved; no street; a court with no lane.
    odd = dataclasses.replace(COURT, aisle_ft=22.0)
    assert not db.proven(odd) and db.car_fits(PLAN, EASY, LOT, [SOUTH], odd) is None
    assert db.car_fits(PLAN, EASY, LOT, [], COURT) is None
    assert db.car_fits(PLAN, EASY, LOT, [SOUTH], dataclasses.replace(COURT, lane_ft=0.0)) is None


def test_two_facing_rows_off_a_bent_drive_are_not_asked() -> None:
    """The measure holds one row of stalls, its cars nose away from the
    building; the near of two rows faces it (FOLLOWUPS 569). None, which keeps
    the lot off GREEN, by the lane and by the court's far end, straight or
    bent -- and never a crash."""
    two = TwoRowCourt(far=5, near=3, aisle_ft=24.0, lane_ft=12.0)
    far_end = shapely.box(2, 0, 14, 120).union(shapely.box(2, 85, 26, 120))
    for run, paved in ((EASY, False), (STRAIGHT, False), (HARD, False), (far_end, True)):
        assert db.car_fits(PLAN, run, LOT, [SOUTH], two, court_paved=paved) is None


def test_a_drive_into_the_courts_far_end_is_asked_whole(monkeypatch) -> None:
    """Drawn round the building's other end: driven over the drawn court, and
    only where the lot has the ground to pave it."""
    behind = shapely.box(2, 0, 14, 120).union(shapely.box(2, 85, 26, 120))
    assert _fits(behind) is None
    (way,) = db.ways(PLAN, behind, LOT, [SOUTH], COURT, court_paved=True)
    assert isinstance(way, db.AtCourt)
    # Every other stall is taken, its own is not.
    assert way.ground(3).contains(COURT.stall(3).buffer(-0.1)) and not way.ground(3).intersects(COURT.stall(1).buffer(-0.1))
    # The far end of the aisle walled off: no way round to the stall.
    monkeypatch.setattr(db, "MAX_POSES", 2_000)
    walled = dataclasses.replace(way, paved=way.paved.difference(shapely.box(-90, -1, -60, 60)))
    assert not db._stall_used(walled, 3)
    # A car uses the plan where it uses every stall, whatever the ledger holds.
    asked = []
    monkeypatch.setattr(db, "_stall_used", lambda w, i: asked.append(i) or i != 1)
    assert _fits(behind, court_paved=True) is False and asked[:3] == [3, 2, 1]
    monkeypatch.setattr(db, "_stall_used", lambda w, i: True)
    assert _fits(behind, court_paved=True) is True


def test_a_mirrored_plan_reads_the_same() -> None:
    def flip(shape):
        return shapely.transform(shape, lambda xy: xy * [-1, 1] + [140, 0])

    plan = {"fits": True, **{k: _ring(flip(Polygon(PLAN[k]))) for k in ("building", "lane", "court")}}
    for run, want in ((EASY, True), (HARD, False)):
        assert db.car_fits(plan, flip(run), LOT, [SOUTH], COURT) is want


def test_the_court_ends_ledger_is_what_the_search_says() -> None:
    """The nearest stall of a court of the ledger, asked again."""
    assert len(db.proven(COURT)) == COURT.stalls and COURT.lane_ft / 2 == db.MIDDLE_X == db.IN_X[0]
    assert dataclasses.replace(COURT, lane_len_ft=db.LANE_FT).street_end().y == pytest.approx(db.IN_Y)
    assert db.prove(COURT, 2, db.IN_X[:1]) == db.IN_X[:1] and db.MIDDLE_X in db.proven(COURT)[2]
    held = db._ledger()
    assert all(len(stalls) == 4 and all(at and set(at) <= set(db.IN_X) for at in stalls) for stalls in held.values())


def test_the_court_of_a_nine_foot_lane_is_held_too() -> None:
    """The narrowest drive Portland lets a plan have (33.266.120.D.2), with
    the deeper aisle its court needs: every bend off it went unmeasured
    (FOLLOWUPS 526). A gentle bend is taken, a square one is not. The ledger's
    row is ``prove``'s answer of 2026-12-26, one to seven minutes a stall."""
    court = Court(stalls=4, stall_w_ft=9.0, stall_d_ft=18.0, aisle_ft=32.0, gap_ft=5.0, lane_ft=9.0, extra_ft=0.0)
    assert db.proven(court) == ((4.5,),) * 4
    plan = {**PLAN, "lane": _ring(shapely.box(100, 60, 109, 85)), "court": _ring(shapely.box(20, 85, 109, 140))}

    def drive(*path) -> Polygon:
        return LineString(path).buffer(4.5, cap_style="flat", join_style="mitre").intersection(LOT)

    slight = drive((104.5, 60), (104.5, 30), (99.5, 0), (98.7, -5))
    square = drive((104.5, 60), (104.5, 40), (60, 40), (60, -5))
    assert db.car_fits(plan, slight, LOT, [SOUTH], court) is True
    assert db.car_fits(plan, square, LOT, [SOUTH], court) is False


def test_a_court_further_back_is_the_same_court() -> None:
    """Hillsboro and Washington County plans stand it 6.25 ft off the building:
    the ledger's court with more straight lane before it."""
    back = dataclasses.replace(COURT, gap_ft=6.25)
    assert db.proven(back) == db.proven(COURT) and not db.proven(dataclasses.replace(COURT, gap_ft=4.0))
    (way,) = db.ways(PLAN, EASY, LOT, [SOUTH], back)
    assert way.deeper_ft == 1.25 and db.fits(way)


def test_each_stall_takes_any_place_across_the_lane_it_is_used_from(monkeypatch) -> None:
    (way,) = db.ways(PLAN, EASY, LOT, [SOUTH], COURT)
    monkeypatch.setattr(db, "goes_out_from", lambda *a: True)
    monkeypatch.setattr(db, "comes_in_at", lambda way, x: x != 7.5)
    assert db.in_two_legs(dataclasses.replace(way, at=((6.0,), (7.5, 8.0))))
    assert not db.in_two_legs(dataclasses.replace(way, at=((6.0,), (7.5,))))


def test_no_is_only_said_after_the_whole_trip(monkeypatch) -> None:
    (way,) = db.ways(PLAN, EASY, LOT, [SOUTH], COURT)
    ground = way.ground(3)
    assert ground.contains(COURT.stall(3).buffer(-0.1)) and not ground.intersects(COURT.stall(1).buffer(-0.1))
    monkeypatch.setattr(db, "in_two_legs", lambda w: False)
    monkeypatch.setattr(db, "_stall_used", lambda w, i: True)
    assert db.fits(way)
    # Nor is one the car never stands square in the lane on refused unasked.
    monkeypatch.setattr(db, "comes_in_at", lambda w, x: False)
    monkeypatch.setattr(db, "goes_out_from", lambda *a: False)
    assert db.fits(way)
    monkeypatch.setattr(db, "_stall_used", lambda w, i: i != 0)
    assert not db.fits(way)


# --- on the screen -----------------------------------------------------------


def _bent(s, run, **route):
    held = {"building": s.drawing["building"], "drive": _ring(run), **route}
    return dataclasses.replace(s, drawing={**s.drawing, quadfit.STRIP_ROUTE_KEY: held})


@pytest.fixture()
def green(corpus, policies):  # noqa: F811
    return _plan(corpus, policies, lane_x=10, at=())


#: ``_plan``'s lane stands at x = 10 to 22: a route off to one side of it.
ASIDE = shapely.box(30, 0, 42, 20)


def test_a_search_of_many_places_asks_only_what_is_quick(monkeypatch) -> None:
    """1S2E10CC  -06000: the whole trip took the car a minute and more to refuse
    at each place, and the lot over fifteen (FOLLOWUPS 526)."""
    from flats.fit import end_bend

    driven = []
    monkeypatch.setattr(db, "in_two_legs", lambda way: False)
    monkeypatch.setattr(db, "_stall_used", lambda way, i: driven.append(i) or True)
    assert _fits(EASY, legs_only=True) is False and not driven
    assert _fits(EASY) is True and driven
    monkeypatch.setattr(db, "in_two_legs", lambda way: True)
    assert _fits(EASY, legs_only=True) is True
    driven.clear()
    monkeypatch.setattr(end_bend, "in_two_legs", lambda *a: True)
    monkeypatch.setattr(end_bend, "every_stall", lambda *a: driven.append("end") or True)
    for held, quick, said in ((True, True, True), (False, True, False), (False, False, True)):
        assert end_bend.fits(None, None, None, (), (), held, quick) is said
    assert driven == ["end"]


def test_only_a_routed_drive_off_the_lanes_line_bends(green) -> None:
    assert drive_bends.bend(green) is None
    lane = Polygon(green.drawing["lane"]).bounds
    assert drive_bends.bend(_bent(green, shapely.box(lane[0], 0, lane[2], lane[1]))) is None
    assert drive_bends.bend(_bent(green, ASIDE)).equals(ASIDE)
    assert drive_bends.bend(_bent(green, ASIDE, **{quadfit.OFF_COURT: True})) is None
    moved = _bent(green, ASIDE)
    moved.drawing[quadfit.STRIP_ROUTE_KEY]["building"] = []  # another plan's route
    assert drive_bends.bend(moved) is None


@pytest.mark.parametrize("got", [True, False, None])
def test_the_colour_follows_the_car(green, monkeypatch, got) -> None:
    monkeypatch.setattr(drive_bends, "_car_fits", lambda *a: got)
    assert drive_bends.checked(green, green.lot) is green
    s = drive_bends.checked(_bent(green, ASIDE), green.lot)
    codes = [f.code for f in s.signed.flags]
    if got:
        assert s.signed.triage is green.signed.triage and s.signed.reasons == green.signed.reasons
        assert codes.count(drive_bends.FLAG) == 1 and drive_bends.HELD not in codes
        assert s.signed.colour is flag_plan.Colour.green
    else:
        assert s.signed.triage is Triage.yellow and CLOSER_LOOK_DRIVE_BEND in s.signed.reasons
        assert codes.count(drive_bends.HELD) == 1 and s.signed.colour is flag_plan.Colour.yellow


def test_a_plan_not_green_is_left_alone(green, monkeypatch) -> None:
    monkeypatch.setattr(quadfit, "_shown_green", lambda s: False)
    s = _bent(green, ASIDE)
    assert drive_bends.checked(s, s.lot) is s


def test_a_straight_spot_is_looked_for_and_a_bent_one_never_taken(green, monkeypatch) -> None:
    s = _bent(green, ASIDE)
    monkeypatch.setattr(drive_bends.drive_elsewhere, "worth_trying", lambda *a: True)
    monkeypatch.setattr(drive_bends.drive_elsewhere, "passes", lambda *a: True)
    assert drive_bends._may(s, s.lot, None) and not drive_bends._may(green, green.lot, None)
    assert drive_bends._passes(green, s, s.lot, None) and not drive_bends._passes(s, s, s.lot, None)
    asks = drive_bends.needs_bend(lambda s, lot: False)
    assert asks(s, s.lot) and not asks(green, green.lot)
    # A straight drive the planted strip will bend later is no straight one.
    monkeypatch.setattr(quadfit, "strip_drawn_reading", lambda *a, **k: SimpleNamespace(short_ft=2.0))
    rules = SimpleNamespace(get=lambda k: True)
    assert asks(SimpleNamespace(drawing=green.drawing, rules=rules), green.lot)


def test_the_places_that_print_an_angle() -> None:
    from flats.config import __path__ as config
    from pathlib import Path

    docs = Path(list(config)[0]).parent / "provenance" / "docs"
    assert set(drive_bends.square_places()) == {
        "or/multnomah/portland", "or/multnomah/_unincorporated", "or/clackamas/_unincorporated",
    }
    for source in drive_bends.square_places().values():
        for one in source.split(", "):
            path, line = one.split("#L")
            said = (docs / path).read_text(encoding="utf-8").splitlines()[int(line.split("-L")[-1]) - 1].lower()
            assert "perpendicular" in said or "angle" in said


def test_the_words_are_held() -> None:
    from app.api.routers.ui_flats import _REASON_WORDS

    assert {CLOSER_LOOK_DRIVE_BEND, drive_bends.HELD} <= court_spot.SPOT_READ
    assert "bends" in _REASON_WORDS[DRIVE_BENDS] and "bends" in _REASON_WORDS[CLOSER_LOOK_DRIVE_BEND]


def test_the_whole_court_is_paved_only_where_the_ground_is_there(green, monkeypatch) -> None:
    from flats.ingest import pdx_behind

    s = _bent(green, shapely.box(60, 100, 95, 112))
    run = drive_bends.bend(s)
    monkeypatch.setattr(pdx_behind, "outdoor_square_ft", lambda *a: 1e3)
    monkeypatch.setattr(pdx_behind, "ground_left", lambda *a: True)
    assert drive_bends._court_paved(s, run) and not drive_bends._court_paved(s, ASIDE)
    monkeypatch.setattr(pdx_behind, "ground_left", lambda *a: False)
    assert not drive_bends._court_paved(s, run)
