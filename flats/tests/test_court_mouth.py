"""A drive narrower than the aisle, into the end of a court no longer than its
row, stands only where a car was found to use every stall off it
(:mod:`flats.ingest.court_mouth`, :mod:`flats.score.drive_mouth`; FOLLOWUPS
385). The answers are searched, not tested: minutes a drive
(``python -m flats.score.drive_mouth``)."""

from __future__ import annotations

import dataclasses
import json

import pytest

shapely = pytest.importorskip("shapely")

from flats.fit.turning import END_RUN_FT, Court, usable  # noqa: E402
from flats.ingest import court_mouth, quadfit as q  # noqa: E402
from flats.ingest import side_drive as sd  # noqa: E402
from flats.score import drive_mouth as dm  # noqa: E402
from flats.score.drive_mouth import Drive  # noqa: E402
from flats.score.screen import Triage  # noqa: E402
from flats.score.slack import CheckResult, Verdict  # noqa: E402
from flats.tests.test_court_end import _box  # noqa: E402
from flats.tests.test_side_drive import plan  # noqa: E402,F401  (fixture)
from flats.tests.test_quadfit_bridge import corpus, policies  # noqa: E402,F401  (fixtures)

pytestmark = pytest.mark.unit

WIDENED = Drive(12.0, 6.0, 10.0)


@pytest.fixture
def ledger(monkeypatch, tmp_path):
    def hold(*rows):
        path = tmp_path / "mouth.json"
        path.write_text(json.dumps({"courts": [{"court": list(k), "drives": [[*d, ok] for d, ok in ds]} for k, ds in rows]}))
        monkeypatch.setattr(dm, "LEDGER", path)
        dm._held.cache_clear()

    yield hold
    dm._held.cache_clear()


def _short(plan, monkeypatch, *, off=12.0, **kw):  # noqa: F811
    """A plan whose court is its row and dead end long, its west end ``off``
    from the side street, and the court's key."""
    s = plan(parking_max_per_unit=1.0, **kw)
    need = sd.Site(s).mouth
    fix = need.fixes[0]
    long = need.shape.stalls * (need.pitch_ft + fix.stall_ft) + fix.dead_end_ft
    deep = need.gap_ft + need.shape.stall_d_ft + need.shape.aisle_ft + fix.aisle_ft
    court = shapely.box(off, 60, off + long, 60 + deep)
    key = (
        need.shape.stalls, need.shape.stall_w_ft + fix.stall_ft, need.shape.stall_d_ft,
        need.shape.aisle_ft + fix.aisle_ft, fix.dead_end_ft,
    )
    return dataclasses.replace(s, drawing={**s.drawing, "court": _box(court)}), key


def _drawn(s):
    return sd.mouth_drawn(s, lambda way: q._drive_ground_kept(s, s.lot, way))


def _shape(s):
    return shapely.Polygon(s.drawing[sd.KEY])


# --- the car --------------------------------------------------------------


def test_the_car_has_the_drives_own_ground_outside_the_court_and_no_more() -> None:
    court = Court(4, 9.0, 18.0, 27.0, 0.0, 0.0)
    straight, widened = (dm.mouth(court, Drive(12.0, 7.5, f)).ground(0) for f in (0.0, 10.0))
    out = straight.intersection(shapely.box(0.5, -50, END_RUN_FT, 100))
    assert out.bounds[1] == pytest.approx(7.5) and out.bounds[3] == pytest.approx(19.5)
    inside = shapely.box(-36, -50, 0, 100)
    assert straight.intersection(inside).symmetric_difference(court.ground(0).intersection(inside)).area == pytest.approx(0)
    assert widened.difference(straight).area == pytest.approx((27.0 - 12.0) / 2 * 10.0, abs=1.0)
    assert widened.intersection(shapely.box(10.0, -50, END_RUN_FT, 100)).bounds[3] == pytest.approx(19.5)


def test_a_drive_widened_to_the_aisle_lets_the_car_use_a_stall_the_straight_one_does_not() -> None:
    """The most common court in Portland's houses' zones (4 stalls of 9 by 18,
    a 27 ft aisle): the first stall, a 12 ft drive hard by the far side."""
    court = Court(4, 9.0, 18.0, 27.0, 0.0, 0.0)
    assert usable(dm.mouth(court, Drive(12.0, 7.5, 10.0)), 0)


def test_a_stall_along_the_aisle_is_parked_in_along_it(monkeypatch) -> None:
    """No car stands nose in in a stall 9 ft deep: asked that way, every
    parallel court came back unusable."""
    asked: list[str] = []
    monkeypatch.setattr(dm.parallel, "usable", lambda court, i: asked.append("along") or True)
    monkeypatch.setattr(dm.turning, "usable", lambda court, i: asked.append("nose in") or True)
    assert dm.every_stall((4, 26.0, 9.0, 22.0, 0.0), Drive(12.0, 5.0, 10.0))
    assert set(asked) == {"along"}
    asked.clear()
    assert dm.every_stall((4, 9.0, 18.0, 27.0, 0.0), Drive(12.0, 7.5, 10.0))
    assert set(asked) == {"nose in"}


def test_only_a_place_that_was_asked_about_and_passed_is_held(ledger) -> None:
    key = (4, 9.0, 18.0, 27.0, 0.0)
    ledger((key, [(Drive(12, 7.5, 10), True), (Drive(12, 0, 0), False), (Drive(12, 11.25, 0), True)]))
    assert dm.passing(key) == (Drive(12.0, 11.25, 0.0), Drive(12.0, 7.5, 10.0))
    assert dm.passing((4, 9.0, 18.0, 20.0, 14.0)) == ()


def test_the_kept_answers_are_of_drives_inside_their_aisles() -> None:
    rows = json.loads(dm.LEDGER.read_text(encoding="utf-8"))["courts"]
    assert rows and any(d[3] for r in rows for d in r["drives"])
    for row in rows:
        aisle = row["court"][3]
        assert all(d[0] < aisle and 0.0 <= d[1] <= aisle - d[0] and d[2] < END_RUN_FT for d in row["drives"])


# --- where the drive may stand ----------------------------------------------


def test_a_court_well_past_its_row_needs_no_widening_but_a_place_found_to_serve(plan, monkeypatch, ledger) -> None:  # noqa: F811
    """36 ft of aisle past the row (the Washington County courts of rel29's
    fifth read), and a drive on the aisle's edge: the car still has to line
    up with it."""
    _, key = _short(plan, monkeypatch)
    s = plan(parking_max_per_unit=1.0, court=shapely.box(10, 60, 95, 110))
    ledger((key, [(WIDENED, True)]))
    need = sd.Site(s).mouth
    assert need.runs_on(85.0, 50.0)
    asked = need.openings(85.0, 50.0, 12.0)
    assert asked and all(at.flare_ft == 0.0 for at in asked)
    # None drawn: the ledger's own answer, aisle-wide past the row, stands.
    assert sd.mouth_open(s, s.drawing)
    lo = min(at.lo for at in asked)
    edge = {**s.drawing, sd.KEY: _box(shapely.box(0, 60 + lo, 10, 72 + lo))}
    assert not sd.mouth_open(s, edge)
    got = _drawn(s)
    assert _shape(got).bounds[3] - _shape(got).bounds[1] == pytest.approx(12.0, abs=0.2)
    # On the edge too, once that is found to serve.
    ledger((key, [(WIDENED, True), (Drive(12.0, 0.0, 18.0), True), (Drive(12.0, key[3] - 12.0, 18.0), True)]))
    assert sd.mouth_open(s, edge)


def test_a_drive_as_wide_as_the_aisle_is_the_ledgers_own(plan, monkeypatch, ledger) -> None:  # noqa: F811
    ledger()
    s, key = _short(plan, monkeypatch)
    need = sd.Site(s).mouth
    x0, y0, x1, y1 = shapely.Polygon(s.drawing["court"]).bounds
    long, deep = x1 - x0, y1 - y0
    assert need.openings(long, deep, key[3]) is None
    assert need.openings(long, deep, 12.0) == ()


def test_the_drive_is_drawn_widening_to_the_aisle(plan, monkeypatch, ledger) -> None:  # noqa: F811
    s, key = _short(plan, monkeypatch)
    ledger((key, [(WIDENED, True)]))
    assert not sd.mouth_open(s, s.drawing)
    got = _drawn(s)
    drive = _shape(got)
    at_street, at_court = (drive.intersection(shapely.box(x, 0, x + 0.1, 200)).bounds for x in (0.1, 11.8))
    assert at_street[3] - at_street[1] == pytest.approx(12.0, abs=0.2)
    assert at_court[3] - at_court[1] == pytest.approx(key[3], abs=0.8)
    assert sd.mouth_open(got, got.drawing)
    # Its centreline, for its grade, still ends on the street.
    line, _ = sd.centreline(got.drawing[sd.KEY])
    assert line.coords[0][0] == pytest.approx(0.0, abs=0.1)


def test_a_straight_drive_into_the_same_court_is_not_open(plan, monkeypatch, ledger) -> None:  # noqa: F811
    s, key = _short(plan, monkeypatch)
    ledger((key, [(WIDENED, True)]))
    x0, y0, _, y1 = shapely.Polygon(s.drawing["court"]).bounds
    for low in (y0 + 5, y1 - 13):
        assert not sd.mouth_open(s, {**s.drawing, sd.KEY: _box(shapely.box(0, low, x0, low + 12))})
    # One as wide as the aisle all the way is.
    whole = shapely.box(0, y1 - key[3], x0, y1)
    assert sd.mouth_open(s, {**s.drawing, sd.KEY: _box(whole)})


def test_a_wider_drive_holds_the_one_asked_about(plan, monkeypatch, ledger) -> None:  # noqa: F811
    s, key = _short(plan, monkeypatch)
    ledger((key, [(WIDENED, True)]))
    need = sd.Site(s).mouth
    x0, y0, x1, y1 = shapely.Polygon(s.drawing["court"]).bounds
    long, deep = x1 - x0, y1 - y0
    assert need.openings(long, deep, 12.0)
    for wide in (12.0, 18.0):
        for at in need.openings(long, deep, wide):
            assert at.lo <= at.start and at.start + wide <= at.hi
            sides = {round(at.start - at.lo, 3), round(at.hi - at.start - wide, 3)}
            low = min(6.0, max(0.0, 6.0 - (wide - 12.0) / 2))
            assert round(low, 3) in sides
    assert not need.openings(long, deep, 11.0)


def test_a_yard_shorter_than_the_widening_draws_none_and_holds_the_lot(plan, monkeypatch, ledger) -> None:  # noqa: F811
    s, key = _short(plan, monkeypatch, off=9.0)
    ledger((key, [(WIDENED, True)]))
    assert _drawn(s) is None
    held = q.court_mouth_checked(s, s.lot)
    assert held.signed.triage is Triage.yellow
    assert q.COURT_MOUTH in {f.code for f in held.signed.flags}
    # Held once, not twice, and nothing but a GREEN is asked.
    assert q.court_mouth_checked(held, s.lot).signed.reasons == held.signed.reasons


def test_the_widening_keeps_the_yards_and_the_frontages_shares(plan, monkeypatch, ledger) -> None:  # noqa: F811
    # The side street is 150 ft long: 10 percent of its yard is a 15 ft drive.
    s, key = _short(plan, monkeypatch, parking_side_street_yard_max_pct=10)
    ledger((key, [(WIDENED, True)]))
    assert _drawn(s) is None
    s, _ = _short(plan, monkeypatch, parking_side_street_yard_max_pct=20)
    assert _drawn(s) is not None
    s, _ = _short(plan, monkeypatch, driveway_max_frontage_pct=10)
    assert _drawn(s) is None


def test_the_widening_keeps_the_open_space_the_plan_passed(plan, monkeypatch, ledger) -> None:  # noqa: F811
    s, key = _short(plan, monkeypatch)
    ledger((key, [(WIDENED, True)]))

    def left(slack):
        check = CheckResult("open_space_sqft", 200.0 + slack, 200.0, False, slack, 0.0, Verdict.passes)
        checks = (*(c for c in s.signed.checks if c.check not in court_mouth.SHARES), check)
        return dataclasses.replace(s, signed=dataclasses.replace(s.signed, checks=checks))

    assert _drawn(left(20.0)) is None
    assert _drawn(left(200.0)) is not None


def test_the_widening_stays_out_of_the_strip_kept_between_parking_and_the_street(plan, monkeypatch, ledger) -> None:  # noqa: F811
    """It starts 2 ft off the side street: inside a 5 ft strip, though the
    court stands 12 ft back and the straight drive may cross it."""
    s, key = _short(plan, monkeypatch, parking_street_setback_ft=5.0)
    ledger((key, [(WIDENED, True)]))
    assert _drawn(s) is None
    held = q.court_mouth_checked(q.way_in_drawn(s, s.lot), s.lot)
    assert held.signed.triage is Triage.yellow
    # Drawn there all the same, it is held.
    clear, _ = _short(plan, monkeypatch, parking_street_setback_ft=1.0)
    ring = _drawn(clear).drawing
    assert sd.mouth_open(clear, ring) and not sd.mouth_open(s, ring)
    # Where the code states the share of that yard vehicles may take instead, the share is what it keeps.
    s, _ = _short(plan, monkeypatch, parking_street_setback_ft=5.0, parking_side_street_yard_max_pct=20)
    assert _drawn(s) is not None


def test_the_widening_comes_no_nearer_a_neighbour_than_the_court_or_the_yard() -> None:
    court = shapely.box(12, 60, 48, 105)
    widening = shapely.box(4, 60, 12, 70)
    straight, slanted = (0.0, 50.0, 48.0, 50.0), (0.0, 58.0, 48.0, 48.0)
    assert court_mouth.KeptOff((), (straight,), 20.0).clear(widening, court)
    assert not court_mouth.KeptOff((), (slanted,), 20.0).clear(widening, court)
    # Past the widest yard, strip or buffer owed there, nothing is.
    assert court_mouth.KeptOff((), (slanted,), 2.0).clear(widening, court)


def test_the_yards_share_is_measured_on_the_drive_as_it_is_drawn(plan, monkeypatch, ledger) -> None:  # noqa: F811
    from flats.fit import kept_plan

    s, key = _short(plan, monkeypatch, parking_side_street_yard_max_pct=50)
    ledger((key, [(WIDENED, True)]))
    drawn = _drawn(s).drawing
    x0, y0, _, _ = shapely.Polygon(s.drawing["court"]).bounds
    straight = {**s.drawing, sd.KEY: _box(shapely.box(0, y0 + 10, x0, y0 + 22))}

    def share(drawing):
        at = dataclasses.replace(s, drawing=drawing)
        return q._paved_facts(at, s.lot, q._kept_rows(at)).side_yard_paved_most_pct

    assert kept_plan.read(drawn).drive is not None
    assert share(straight) < share(drawn)
    s, _ = _short(plan, monkeypatch, parking_side_street_yard_max_pct=(share(straight) + share(drawn)) / 2)
    assert q._drive_ground_kept(s, s.lot, straight) and not q._drive_ground_kept(s, s.lot, drawn)


def test_the_outdoor_square_is_measured_on_the_drive_as_it_is_drawn(plan, monkeypatch, ledger) -> None:  # noqa: F811
    s, key = _short(plan, monkeypatch, open_space_min_dimension_ft=10.0)
    ledger((key, [(WIDENED, True)]))
    drawn = _drawn(s).drawing
    asked = []

    def left(at, lot):
        asked.append(at.drawing[sd.KEY])
        return dataclasses.replace(at.facts, outdoor_square_drawn_ft=9.0)

    monkeypatch.setattr(q, "_kept_ground", left)
    assert not q._drive_ground_kept(s, s.lot, drawn)
    assert asked == [drawn[sd.KEY]]
    # No less than the plan had already been let through with.
    passed = dataclasses.replace(s, facts=dataclasses.replace(s.facts, outdoor_square_drawn_ft=9.0))
    assert q._drive_ground_kept(passed, s.lot, drawn)


def test_a_lane_is_the_turning_ledgers_own_but_a_drive_off_the_courts_end_is_asked(plan, monkeypatch, ledger) -> None:  # noqa: F811
    s, key = _short(plan, monkeypatch)
    ledger((key, [(WIDENED, True)]))
    x0, y0, _, _ = shapely.Polygon(s.drawing["court"]).bounds
    laned = {**s.drawing, "lane": _box(shapely.box(90, 0, 100, 60))}
    assert sd.mouth_open(s, laned)
    straight = _box(shapely.box(0, y0 + 5, x0, y0 + 17))
    for off_court in (True, False):
        route = {"building": laned["building"], "drive": straight, **({q.OFF_COURT: True} if off_court else {})}
        at = dataclasses.replace(s, drawing={**laned, q.STRIP_ROUTE_KEY: route})
        held = q.court_mouth_checked(at, at.lot)
        assert (held.signed.triage is Triage.yellow) is off_court


def test_a_drive_drawn_again_keeps_the_planted_strip_or_what_the_plan_passed_with(plan, monkeypatch, ledger) -> None:  # noqa: F811
    s, key = _short(plan, monkeypatch, parking_lot_line_buffer_binds=True, parking_lot_line_buffer_ft=5.0)
    ledger((key, [(WIDENED, True)]))
    x0, y0, _, _ = shapely.Polygon(s.drawing["court"]).bounds
    drawn = {**s.drawing, sd.KEY: _box(shapely.box(0, y0 + 10, x0, y0 + 22))}
    line = shapely.LineString(((0, y0 + 6), (x0, y0 + 6)))
    monkeypatch.setattr(q, "_strip_lines", lambda s, lot: ([line], [line]))
    assert not q._drive_ground_kept(s, s.lot, drawn)
    tight = dataclasses.replace(s, drawing={**s.drawing, q.STRIP_SHORT_KEY: 1.0})
    assert q._drive_ground_kept(tight, s.lot, drawn)
    monkeypatch.setattr(q, "_strip_lines", lambda s, lot: ([line], []))
    assert q._drive_ground_kept(s, s.lot, drawn)


def test_a_drive_drawn_again_replaces_the_one_routed_round_the_strip(plan, monkeypatch, ledger) -> None:  # noqa: F811
    s, key = _short(plan, monkeypatch)
    ledger((key, [(WIDENED, True)]))
    x0, y0, _, _ = shapely.Polygon(s.drawing["court"]).bounds
    route = {"building": s.drawing["building"], "drive": _box(shapely.box(0, y0 + 5, x0, y0 + 17))}
    s = dataclasses.replace(s, drawing={**s.drawing, q.STRIP_ROUTE_KEY: route})
    monkeypatch.setattr(q, "_shown_green", lambda s: True)
    assert not q._mouth_open(s, s.lot)
    drawn = q.way_in_drawn(s, s.lot)
    assert q.STRIP_ROUTE_KEY not in drawn.drawing and q._mouth_open(drawn, s.lot)


def test_a_court_open_on_the_street_takes_the_drive_the_clear_stretch_holds(plan, monkeypatch, ledger) -> None:  # noqa: F811
    """FOLLOWUPS 624 (Cornelius, Hillsboro): with no drive drawn the court's
    whole end reads as the mouth, and a clear stretch as wide as the code's
    own drive never held it. Drawn there, in the last look alone."""
    from flats.geom import driveway_spacing as ds
    from flats.ingest import drive_elsewhere as de

    _, key = _short(plan, monkeypatch)
    s = plan(parking_max_per_unit=1.0, court=shapely.box(10, 60, 95, 110))
    ledger((key, [(WIDENED, True)]))
    monkeypatch.setattr(q, "_shown_green", lambda s: True)
    monkeypatch.setattr(q, "drive_drawn", lambda s, lot: s)
    s = dataclasses.replace(s, street_edges=None)
    y0, y1 = _shape(_drawn(s)).bounds[1::2]

    def on(lo, hi):
        return dataclasses.replace(s.lot, driveway_spacing_at=((((0.0, hi, 0.0, lo),), ds.CLEAR, ()),))

    by = de.DriveTry(missed=q.drive_spot_missed, ranks=q.street_line_ranks, nearby=True)
    lot = on(y0 - 1, y1 + 1)
    here = dataclasses.replace(s, lot=lot)
    assert q.drive_spot_missed(here, lot)
    # Every other screen draws what it drew.
    for how in (None, dataclasses.replace(by, nearby=False)):
        assert q.way_in_drawn(here, de.asked(lot, how), lambda at: at).drawing == s.drawing
    got = q.way_in_drawn(here, de.asked(lot, by), lambda at: at)
    assert _shape(got).bounds[1::2] == pytest.approx((y0, y1), abs=0.2)
    assert not q.drive_spot_missed(got, lot)
    # No place a car can use every stall from lies on the stretch: as it came.
    far = on(112.0, 128.0)
    here = dataclasses.replace(s, lot=far)
    assert q.way_in_drawn(here, de.asked(far, by), lambda at: at).drawing == s.drawing
    # And where a later check does not pass it.
    monkeypatch.setattr(q, "_shown_green", lambda x: sd.KEY not in (x.drawing or {}))
    here = dataclasses.replace(s, lot=lot)
    assert q.way_in_drawn(here, de.asked(lot, by), lambda at: at).drawing == s.drawing
