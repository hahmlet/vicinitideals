"""A fact is read on the plan a lot shows, and the drive shown is the one the
checks passed (FOLLOWUPS 319).

The audit of 6,857 GREENs (2026-12-21) found facts measured on the fit's first
placement and never again after a later step stood the plan elsewhere:

* the parking's width along the front, answered 0 unmeasured on a one-street
  lot: 32E08BC00602 and three more Oregon City lots stood GREEN with 46 to
  48 ft of parking in the front yard against the 40 ft of 17.16.060.D.1;
* a lane passed on a slide nobody drew: 156 GREENs;
* a drive drawn over an end home's front steps where another misses them.
"""

from __future__ import annotations

import dataclasses
import json
from types import SimpleNamespace

import pytest
import shapely

from flats.fit.searches import Searches
from flats.fit import kept_plan
from flats.foundation import settings as foundation_settings
from flats.foundation.frame import frame
from flats.ingest import foundation_cap as fc
from flats.ingest import quadfit as q
from flats.score import flags as flag_plan
from flats.score.screen import Triage
from flats.score.slack import Verdict
from flats.tests.test_drive_strip_firsttry import COURT, RING, _door, _routed_past_the_doors
from flats.tests.test_driveway_lot_line import _drawn_gap, _screened
from flats.tests.test_frontage_caps import BEAVERTON_AT, OREGON_CITY, _screen
from flats.tests.test_quadfit_bridge import corpus  # noqa: F401  (fixture)
from flats.tests.test_rel21b_read_fixes import _loop, _yellow, green  # noqa: F401  (fixture)
from flats.tests.test_round2_rulings import check
from flats.tests.test_shown_green_gates import held_on_its_own

pytestmark = pytest.mark.unit


def _ring(shape) -> list[list[float]]:
    return [list(p) for p in shape.exterior.coords]


def _drawing(building, court, lane=None) -> dict:
    return {"fits": True, "building": _ring(building), "court": _ring(court), "lane": lane and _ring(lane)}


# --- the shapes a stored drawing gives back ------------------------------------


@pytest.mark.parametrize("turn", [0.0, 33.0, 90.0, 200.0])
def test_the_rows_stand_in_the_court_past_the_standoff(turn: float) -> None:
    from shapely import affinity

    def at(shape):
        return affinity.rotate(shape, turn, origin=(0.0, 0.0))

    building, lane = at(shapely.box(0, 0, 80, 25)), at(shapely.box(82, 0, 94, 25))
    plan = kept_plan.read(_drawing(building, at(shapely.box(20, 25, 94, 72)), lane))
    assert plan is not None
    (row,) = kept_plan.parking_rows(plan, paved_ft=60.0, gap_ft=5.0)
    # Against the lane's outer edge, 60 ft wide, 5 ft off the rear wall.
    assert row.symmetric_difference(at(shapely.box(34, 30, 94, 72))).area < 1.0
    approach = kept_plan.approach(plan)
    assert approach.contains(at(shapely.box(83, -50, 93, 0)))


def test_a_court_beside_the_building_is_not_read() -> None:
    assert kept_plan.read(_drawing(shapely.box(0, 0, 80, 25), shapely.box(60, 0, 120, 40))) is None
    assert kept_plan.read({**_drawing(shapely.box(0, 0, 80, 25), shapely.box(0, 25, 80, 72)), "fits": False}) is None


@pytest.mark.parametrize("turn", [0.0, 57.0, 180.0])
def test_a_court_fed_off_a_side_street_paves_its_row_and_not_the_room_it_stands_in(turn: float) -> None:
    """1S2E07DB -04600 (Portland R5): an 80 ft court drawn for a 36 ft row
    leaves the 12 ft square of 33.110.240 in the rest of it. The row stands
    at the street's end; with no street or alley at either, the whole band
    from lot line to lot line is taken."""
    from shapely import affinity

    def at(shape):
        return affinity.rotate(shape, turn, origin=(0.0, 0.0))

    lot = at(shapely.box(-10, -10, 90, 73))
    plan = kept_plan.read(_drawing(at(shapely.box(0, 0, 80, 25)), at(shapely.box(0, 25, 80, 68))))
    assert plan is not None
    rows = kept_plan.parking_rows(plan, paved_ft=36.0, gap_ft=0.0, whole_band=True)
    (ax, ay), (bx, by) = at(shapely.LineString([(90, -10), (90, 73)])).coords
    ends = kept_plan.fed_ends(plan, rows, lot, [(ax, ay, bx, by)], 36.0)
    assert len(ends) == 1
    assert ends[0].intersection(lot).area == pytest.approx((36 + 10) * 43, abs=1.0)
    assert ends[0].intersection(at(shapely.box(-10, 25, 43, 68))).area == pytest.approx(0.0, abs=0.5)
    ((_, band, _),) = kept_plan.paved(plan, rows, whole_band=True, ends=ends)
    assert band is ends[0]
    assert kept_plan.fed_ends(plan, rows, lot, [], 36.0) == []
    ((_, band),) = kept_plan.paved(plan, rows, whole_band=True)
    assert band.intersection(lot).area == pytest.approx(100 * 43, abs=1.0)
    # Nor is the room paving in a street yard: PCC 33.266.120.C.1.b's share is
    # the row's where it stands clear of the yard, not the court's drawn there.
    spots = kept_plan.row_spots(plan, rows, 36.0)
    assert len(spots) == 45 and all(s.area == pytest.approx(36 * 43, abs=1.0) for s in spots)
    clear = at(shapely.box(0, 25, 60, 68))
    assert any(clear.buffer(0.1).covers(s) for s in spots)


def test_the_front_yards_paving_is_a_share_of_its_land() -> None:
    lot, building = shapely.box(0, 0, 100, 150), shapely.box(5, 20, 85, 45)
    lane = shapely.box(88, 0, 100, 45)
    front = [(0.0, 0.0, 100.0, 0.0)]
    assert kept_plan.yard_paved_pct(lot, front, building, [lane, None]) == pytest.approx((12.0, 12.0))
    # The front drawn in two pieces, one of them a 4 ft turn of a curb.
    broken = [(0.0, 0.0, 97.0, 0.0), (97.0, 0.0, 100.0, 3.0)]
    least, most = kept_plan.yard_paved_pct(lot, broken, building, [lane])
    assert most == pytest.approx(12.0) and least == pytest.approx(100.0 * 9 / 97)
    # The drive on to the street counts at the most only.
    run = shapely.box(50, 0, 80, 20)
    assert kept_plan.yard_paved_pct(lot, front, building, [lane], run) == pytest.approx((12.0, 42.0))
    assert kept_plan.yard_paved_pct(lot, front, shapely.box(5, 0, 85, 25), [lane]) is None


def test_the_run_to_a_street_a_hair_off_square_is_the_lanes_own() -> None:
    """22E17CC01000 (Gladstone): a street a tenth of a degree off the lane's
    end is nearest at the lane's corner, and the run was read half a lane to
    one side, over the building; no slide of the plan was ever sound."""
    lot, building = shapely.box(0, 0, 60, 150), shapely.box(20, 10, 45, 90)
    lane = shapely.box(8, 10, 20, 90)
    plan = kept_plan.read(_drawing(building, shapely.box(8, 90, 45, 137), lane))
    run = kept_plan.run_in(plan, lot, [(0.0, 0.1, 60.0, 0.0)], tol_ft=0.5)
    assert run.bounds[0] == pytest.approx(8.0) and run.bounds[2] == pytest.approx(20.0)
    assert run.intersection(building).area < 0.1
    # The street stops short of the lane: the run leaves the lot beside it.
    assert kept_plan.run_in(plan, lot, [(30.0, 0.0, 60.0, 0.0)], tol_ft=0.5) is None


def test_a_yard_over_the_cap_only_at_the_most_is_held_not_passed() -> None:
    from flats.tests.test_round2_rulings import facts, rules, run

    cap = rules(parking_front_yard_max_pct=40)
    for least, most, verdict in ((12.0, 30.0, Verdict.passes), (12.0, 45.0, Verdict.tolerated), (45.0, 45.0, None)):
        got = check(
            run(facts(front_yard_paved_pct=least, front_yard_paved_most_pct=most), cap),
            "front_yard_vehicle_share",
        )
        if verdict is None:
            assert got.verdict not in (Verdict.passes, Verdict.tolerated)
        else:
            assert got.verdict is verdict, (least, most)


# --- the parking a street frontage faces ----------------------------------------


def test_a_plan_left_where_it_was_first_put_reads_the_same_again(corpus) -> None:  # noqa: F811
    s = _screen(corpus, "oregon_city", "R-5", OREGON_CITY, 140.0, 200.0, "through")
    again = q.kept_facts(s)
    assert again.parking_frontage_run_ft == pytest.approx(s.facts.parking_frontage_run_ft, abs=0.3)
    assert again.parking_frontage_share_pct == pytest.approx(s.facts.parking_frontage_share_pct, abs=0.3)


def _one_street(corpus, width: float, depth: float):  # noqa: F811
    from flats.designs.model import load_catalog
    from flats.ingest.quadfit import lot_from_row, screen_lot
    from flats.score import relief, slack
    from flats.tests.test_fire import bridge_row

    x0, y0 = OREGON_CITY
    edges = [[x0, y0, x0 + width, y0, "F"], [x0 + width, y0, x0 + width, y0 + depth, "S"],
             [x0 + width, y0 + depth, x0, y0 + depth, "R"], [x0, y0 + depth, x0, y0, "S"]]
    whole = shapely.box(x0, y0, x0 + width, y0 + depth)
    row = bridge_row(
        jurisdiction="oregon_city", zone="R-5", edges_json=json.dumps(edges), front_bearings_json="[0.0]",
        frontage_ft=width, lot_width_ft=width, lot_depth_ft=depth, area_sqft=width * depth,
        wkb=shapely.to_wkb(whole.buffer(-0.01)), lot_wkb=shapely.to_wkb(whole), driveway_spacing="clear",
    )
    (s,) = screen_lot(
        lot_from_row(row, corpus.layers), load_catalog().active(), rules=corpus, policy=slack.load_policy(),
        relief=relief.load_policy(), step_deg=30.0,
    )
    return s


def test_a_one_street_lot_is_measured_on_the_plan_it_shows(corpus) -> None:  # noqa: F811
    s = _one_street(corpus, 140.0, 200.0)
    assert s.fit.fits and s.facts.parking_frontage_run_ft == pytest.approx(0.0)
    # The same plan turned along the street, its court beside the building and
    # facing the street, 47 ft of it, as 32E08BC00602 stood.
    x0, y0 = OREGON_CITY
    turned = _drawing(
        shapely.box(x0 + 10, y0 + 30, x0 + 35, y0 + 110), shapely.box(x0 + 35, y0 + 17, x0 + 82, y0 + 57)
    )
    moved = q.kept_facts(dataclasses.replace(s, drawing=turned))
    assert moved.parking_frontage_run_ft == pytest.approx(42.0, abs=1.5)
    assert not q._frontage_clear(s, turned)
    # Beside the building and no nearer the street, it is in no front yard
    # (17.04.1515: the yard ends at the main building; 31E12AD03600).
    level = _drawing(
        shapely.box(x0 + 10, y0 + 30, x0 + 35, y0 + 110), shapely.box(x0 + 35, y0 + 30, x0 + 82, y0 + 70)
    )
    assert q.kept_facts(dataclasses.replace(s, drawing=level)).parking_frontage_run_ft == 0.0
    assert q._frontage_clear(s, level)


def test_no_green_shows_more_parking_in_the_front_yard_than_the_cap(corpus) -> None:  # noqa: F811
    for width in (75.0, 95.0, 120.0):
        s = _one_street(corpus, width, 220.0)
        if s.signed.colour.value != "green":
            continue
        assert q._frontage_clear(s, s.drawing), width
        assert check(s.signed, "parking_frontage_width").verdict is Verdict.passes, width


# --- a one-street plan over the cap where the fit first puts it ------------------


def _policies():
    from flats.score import relief, slack

    return {"policy": slack.load_policy(), "relief": relief.load_policy()}


def _over_the_cap(corpus):  # noqa: F811
    """The plan of :func:`_one_street`, court behind, whose first placement
    faced the street with 46 ft of parking: RED on the cap."""
    s = _one_street(corpus, 140.0, 200.0)
    facts = dataclasses.replace(
        s.facts, parking_frontage_share_pct=74.0, parking_frontage_run_ft=46.0,
        parking_frontage_share_most_pct=79.0, parking_frontage_run_most_ft=47.0,
    )
    over = q._rescreened(s, facts, **_policies())
    assert q._frontage_missed(over.signed)
    return over


def _court_to_the_street() -> dict:
    x0, y0 = OREGON_CITY
    return _drawing(
        shapely.box(x0 + 10, y0 + 30, x0 + 35, y0 + 110), shapely.box(x0 + 35, y0 + 17, x0 + 82, y0 + 57)
    )


def test_a_one_street_cap_miss_waits_for_the_drawing_kept(corpus) -> None:  # noqa: F811
    """1N3E36DA -04200 (Troutdale LDR-1): the L turned court first took 74
    percent of its one street and was dropped RED, with no other spot tried,
    where the L stood court behind faces the street with none."""
    over = _over_the_cap(corpus)
    waiting = q.cap_deferred(over, **_policies())
    assert waiting.cap_first == (74.0, 46.0, 79.0, 47.0)
    assert not q._frontage_missed(waiting.signed)
    # The drawing kept stands its court behind the building: read on it.
    behind = q.cap_settled(waiting, **_policies())
    assert behind.cap_first is None
    assert behind.facts.parking_frontage_run_most_ft == pytest.approx(0.0)
    assert not q._frontage_missed(behind.signed)
    # Kept court to the street, it is over the cap as before.
    facing = q.cap_settled(dataclasses.replace(waiting, drawing=_court_to_the_street()), **_policies())
    assert facing.cap_first is None and q._frontage_missed(facing.signed)


@pytest.mark.parametrize("drawing", [None, {"fits": False}])
def test_a_cap_left_waiting_is_never_passed_unread(corpus, drawing) -> None:  # noqa: F811
    waiting = dataclasses.replace(q.cap_deferred(_over_the_cap(corpus), **_policies()), drawing=drawing)
    got = q.frontage_placed(
        waiting, waiting.lot, None, None, rules=corpus, step_deg=30.0, roads=None, **_policies()
    )
    assert got.cap_first is None
    assert got.facts.parking_frontage_share_pct == 74.0
    assert q._frontage_missed(got.signed)


def test_a_plan_that_waited_is_stood_elsewhere(corpus, monkeypatch) -> None:  # noqa: F811
    from flats.ingest import wall_openings

    asked = []
    monkeypatch.setattr(wall_openings, "stood_elsewhere", lambda s, *a, **k: asked.append(s))
    over = dataclasses.replace(_over_the_cap(corpus), drawing=_court_to_the_street())
    how = dict(rules=corpus, step_deg=30.0, roads=None, **_policies())
    fitter = SimpleNamespace()
    # One that did not wait had its tries at the fit.
    q.frontage_placed(over, over.lot, fitter, None, **how)
    assert not asked
    got = q.frontage_placed(q.cap_deferred(over, **_policies()), over.lot, fitter, None, **how)
    # Asked for one clear of the cap, then for one the measuring cannot say
    # misses it; then for another layout, which this row, with no driveway
    # spacing read, cannot be drawn: a question (FOLLOWUPS 345).
    assert len(asked) == 2 and got.facts.cap_layout_untried
    assert got.signed.colour is flag_plan.Colour.yellow and not got.signed.binds


def test_a_plan_that_waited_and_misses_the_hose_too_is_stood_elsewhere(corpus, monkeypatch) -> None:  # noqa: F811
    """1N231AA00200 (Hillsboro R-8.5): the L turned court first is over the
    half of its one street and 173.6 ft of hose from the truck; turned round,
    court behind, it is under both."""
    from flats.ingest import wall_openings

    keeps = []
    monkeypatch.setattr(wall_openings, "stood_elsewhere", lambda s, l, f, t, keep, **k: keeps.append(keep))
    over = dataclasses.replace(_over_the_cap(corpus), drawing=_court_to_the_street())
    how = dict(rules=corpus, step_deg=30.0, roads=None, **_policies())
    waiting = q.cap_deferred(over, **_policies())
    far = q._rescreened(
        waiting, dataclasses.replace(waiting.facts, fire_route_ft=400.0, fire_route_tried=True), **_policies()
    )
    assert {b.check for b in far.signed.binds} == {"fire_access_ft"}
    q.frontage_placed(far, far.lot, SimpleNamespace(), None, **how)
    assert len(keeps) == 2
    # A spot clear of the cap is taken only where the hose reaches it.
    clear = _over_the_cap(corpus).drawing
    for reaches in (True, False):
        monkeypatch.setattr(q, "_hose_reaches", lambda *a, _r=reaches, **k: _r)
        assert keeps[0](waiting, clear) is reaches
        assert not keeps[0](waiting, _court_to_the_street())
    # Held by anything else as well, no other spot is looked for.
    keeps.clear()
    small = dataclasses.replace(far.facts, lot_sqft=100.0)
    worse = q._rescreened(far, small, **_policies())
    assert {b.check for b in worse.signed.binds} - {"fire_access_ft", *q.FRONTAGE_CAPS}
    q.frontage_placed(worse, worse.lot, SimpleNamespace(), None, **how)
    assert not keeps


def test_the_hose_is_read_on_the_spot_asked_of(corpus, monkeypatch) -> None:  # noqa: F811
    from flats.fit import fire

    waiting = q.cap_deferred(_over_the_cap(corpus), **_policies())
    for route, reaches in ((120.0, True), (400.0, False), (None, False)):
        monkeypatch.setattr(fire, "route_ft", lambda *a, _r=route, **k: _r)
        lot = dataclasses.replace(waiting.lot, searches=Searches())  # another route: nothing read of the last one
        s = dataclasses.replace(waiting, lot=lot)
        assert q._hose_reaches(s, s.drawing, lot=lot, roads=None, **_policies()) is reaches


def test_a_share_the_measuring_cannot_settle_is_a_question_not_a_miss(corpus, monkeypatch) -> None:  # noqa: F811
    """1S205CB00102 (Hillsboro): 49.4 percent as measured, 51.7 at the most,
    against the half. The check reads that as a question, so a plan standing
    there is YELLOW and the lot is not RED on the 50.6 of another spot."""
    s = _over_the_cap(corpus)
    for run, most, clear, unsaid, verdict in (
        (38.0, 39.0, True, True, Verdict.passes), (39.0, 41.0, False, True, Verdict.tolerated),
        # Over by one look of the grid is a question too (FOLLOWUPS 345), by more a miss.
        (41.0, 43.0, False, False, Verdict.tolerated), (41.5, 43.0, False, False, Verdict.fails),
    ):
        facts = dataclasses.replace(
            s.facts, parking_frontage_share_pct=10.0, parking_frontage_run_ft=run,
            parking_frontage_share_most_pct=11.0, parking_frontage_run_most_ft=most,
        )
        monkeypatch.setattr(q, "kept_facts", lambda s, _f=facts: _f)
        assert (q._frontage_clear(s, s.drawing), q._frontage_unsaid(s, s.drawing)) == (clear, unsaid)
        got = check(q._rescreened(s, facts, **_policies()).signed, "parking_frontage_width").verdict
        assert got is verdict


def test_a_corner_plan_too_close_to_say_is_stood_elsewhere(corpus, monkeypatch) -> None:  # noqa: F811
    """1S113DA01800 (Beaverton RMC), a corner: 47.6 percent of one street as
    measured, 51.4 at the most, against the half. Such a plan had no other
    spot tried: the fit's own tries are for a miss (FOLLOWUPS 346)."""
    from flats.ingest import wall_openings

    asked = []
    monkeypatch.setattr(wall_openings, "stood_elsewhere", lambda s, *a, **k: asked.append(k["side_fed"]))
    s = _screen(corpus, "beaverton", "RMC", BEAVERTON_AT, 140.0, 200.0, "corner")
    assert s.facts.parking_frontage_share_pct is not None
    assert not q._one_front_yard(s.lot.edges, s.rules)
    how = dict(rules=corpus, step_deg=30.0, roads=None, **_policies())
    for share, most, tried in ((47.6, 51.4, 1), (40.0, 41.0, 0), (55.0, 57.0, 0)):
        facts = dataclasses.replace(
            s.facts, parking_frontage_share_pct=share, parking_frontage_run_ft=50.0,
            parking_frontage_share_most_pct=most, parking_frontage_run_most_ft=52.0,
        )
        monkeypatch.setattr(q, "kept_facts", lambda s, _f=facts: _f)
        close = q._rescreened(s, facts, **_policies())
        asked.clear()
        got = q.frontage_placed(close, close.lot, SimpleNamespace(), None, **how)
        # A court off the side street is moved too, on a drive proven to it.
        assert asked == [True] * tried, share
        # Nowhere else found: the plan keeps the question, or the miss, held
        # where another layout could not be tried (no driveway spacing on this
        # row, FOLLOWUPS 345).
        assert got.facts == dataclasses.replace(facts, cap_layout_untried=share == 55.0)


def test_a_cap_miss_does_not_keep_the_strips_other_readings_from_a_one_street_lot(
    corpus, monkeypatch  # noqa: F811
) -> None:
    """1N231AA00200 (Hillsboro R-8.5): the 40 ft L was over the cap and past
    the hose, and the 36 ft L drawn clear of the strip was never read."""
    asked = []

    def once(lot, designs, **k):
        asked.append((lot.facts.strip_drawn, lot.facts.stalls_assigned))
        return [clear]

    clear, over = _one_street(corpus, 140.0, 200.0), _over_the_cap(corpus)
    monkeypatch.setattr(q, "_screen_lot_once", once)
    monkeypatch.setattr(q, "lot_line_buffer_ft", lambda rules: 5.0)
    monkeypatch.setattr(q, "strip_drawn_clear", lambda *a: True)
    monkeypatch.setattr(q, "assigned_adjacent", lambda s: True)
    monkeypatch.setattr(type(over.rules), "get", lambda self, name, *d: name == "parking_assigned_stalls_exempt")
    how = dict(rules=corpus, step_deg=30.0, roads=None, bound=True, **_policies())
    assert q.strip_waived(over, over.lot, **how) is clear
    assert q.stalls_assigned(over, over.lot, **how) is clear
    assert asked == [(True, False), (False, True)]
    # Two streets: read on the cap where the fit first put it, as before.
    asked.clear()
    monkeypatch.setattr(q, "street_chains", lambda edges: [(), ()])
    assert q.strip_waived(over, over.lot, **how) is over
    assert q.stalls_assigned(over, over.lot, **how) is over
    assert not asked


def test_a_lot_on_two_streets_waits_too(corpus) -> None:  # noqa: F811
    """1S401AA00400 (Forest Grove RMH), a corner: RED on the first placement's
    share of a street, no other layout asked (FOLLOWUPS 577)."""
    s = _over_the_cap(corpus)
    x0, y0 = OREGON_CITY
    two = _screen(corpus, "oregon_city", "R-5", (x0, y0), 140.0, 200.0, "through")
    assert len(q.street_chains(two.street_edges)) == 2
    s = dataclasses.replace(s, street_edges=two.street_edges)
    # Only in the second screen: the first is as it was.
    assert q.cap_deferred(s, **_policies()) is s
    with q.cap_waits.waiting():
        waiting = q.cap_deferred(s, **_policies())
    assert waiting.cap_first == tuple(getattr(s.facts, name) for name in q._CAP_FACTS)
    # Waiting is no answer: the check comes back, read on the drawing kept.
    assert not q._frontage_missed(waiting.signed)
    back = q.cap_settled(waiting, **_policies())
    assert back.cap_first is None and back.facts.parking_frontage_share_pct is not None
    assert any(c.check in q.FRONTAGE_CAPS for c in back.signed.checks)


# --- the drive drawn where it was passed -----------------------------------------


def test_a_lane_that_clears_the_line_only_slid_is_drawn_slid(corpus, monkeypatch) -> None:  # noqa: F811
    # 108 ft wide: 5 ft of side yard, the 80 ft pod, a 12 ft lane and 6 ft
    # off the line all fit, so the plan is drawn with the 6 ft. (The bare row
    # is held on two unread facts; only a plan else GREEN is moved.)
    monkeypatch.setattr(q, "_green_once_bounded", lambda s: not s.signed.binds)
    lot = [(0, 0), (108, 0), (108, 220), (0, 220)]
    s = _screened(corpus, lot, ["F", "S", "R", "S"])
    assert _drawn_gap(s) + 0.1 >= 6.0
    monkeypatch.setattr(q, "driveway_lot_line_placed", lambda s, *a, **k: s)
    first = _screened(corpus, lot, ["F", "S", "R", "S"])
    # The picture alone moved.
    assert first.signed.colour is s.signed.colour


def _slid_looks(corpus, monkeypatch, *, near, wide, bent=False):  # noqa: F811
    """How far the drive's placing looks for a plan and which it takes, the
    near and the wide look answering None or whether theirs still passes, and
    whether the drive may be bent clear of the line past the plan drawn."""
    passes = {"near": near, "wide": wide}
    s = _screened(corpus, [(0, 0), (108, 0), (108, 220), (0, 220)], ["F", "S", "R", "S"])
    # As first drawn: its lane hard against the line, with 6 ft to slide.
    monkeypatch.setattr(q, "_green_once_bounded", lambda s: not s.signed.binds)
    monkeypatch.setattr(
        q, "_driveway_measured",
        lambda *a, **k: (SimpleNamespace(figures_ft=(3.0, 6.0), miss="red"), SimpleNamespace(drawn_ft=0.0), 6.0),
    )
    looked = []

    def nearby(s, *a, wide=False, **k):
        looked.append("wide" if wide else "near")
        return None if passes[looked[-1]] is None else dataclasses.replace(s, drawing={**s.drawing, "look": looked[-1]})

    monkeypatch.setattr(q, "_stood_nearby", nearby)
    monkeypatch.setattr(q, "_gap_routed", lambda s, place: (
        dataclasses.replace(s, drawing={**s.drawing, "look": "bent"}) if bent else None))
    monkeypatch.setattr(q, "_still_passes", lambda b, c, lot: passes[c.drawing["look"]])
    got = q.driveway_lot_line_placed(
        s, None, object(), None, rules=corpus, policy=None, relief=None, step_deg=30.0, roads=None,
    )
    return looked, got.drawing.get("look"), got.slid


@pytest.mark.parametrize("near,wide,looked,taken", [
    (True, True, ["near"], "near"),
    (None, True, ["near", "wide"], "wide"),
    (False, True, ["near", "wide"], "wide"),
    (False, None, ["near", "wide"], "near"),
])
def test_the_drive_is_looked_for_further_off_where_near_does_not_pass(
    corpus, monkeypatch, near, wide, looked, taken,  # noqa: F811
) -> None:
    assert _slid_looks(corpus, monkeypatch, near=near, wide=wide) == (looked, taken, True)


def test_with_no_spot_the_plan_is_left_as_drawn(corpus, monkeypatch) -> None:  # noqa: F811
    looked, taken, _ = _slid_looks(corpus, monkeypatch, near=None, wide=None)
    assert looked == ["near", "wide"] and taken is None


def test_still_passes_is_no_worse_colour_and_no_new_failure(corpus, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(q, "drive_street_checked", lambda s, lot: s)
    monkeypatch.setattr(q, "drive_spot_checked", lambda s, lot: s)
    monkeypatch.setattr(q, "_green_once_bounded", lambda s: False)
    s = _screened(corpus, [(0, 0), (120, 0), (120, 220), (0, 220)], ["F", "S", "R", "S"])
    s = dataclasses.replace(
        s, signed=dataclasses.replace(s.signed, binds=(), flags=()),
        screening=dataclasses.replace(s.screening, binds=(), flags=()),
    )
    assert q._still_passes(s, s, None)
    held = flag_plan.Flag(fc.NEAR_FLAG, flag_plan.LOT, fc.NEAR_REASON, source="x")
    failed = flag_plan.Bind("fit_ft", 1.0, 0.5, 0.5)
    for view in ("signed", "screening"):
        for worse in ({"flags": (held,)}, {"binds": (failed,)}):
            cand = dataclasses.replace(s, **{view: dataclasses.replace(getattr(s, view), **worse)})
            assert not q._still_passes(s, cand, None), (view, worse)
            assert q._still_passes(cand, s, None)
            assert q._still_passes(cand, cand, None)
    # GREEN once its assumed facts are lowered, and the other is not.
    monkeypatch.setattr(q, "_green_once_bounded", lambda x: x is s)
    assert not q._still_passes(s, dataclasses.replace(s), None)


# --- the drive drawn clear of the steps ------------------------------------------


def _over_the_steps(front_ft: float):
    s, lot_, lot = _routed_past_the_doors(front_ft)
    # A strip route along the door faces, as the strip's own search drew it.
    along = shapely.box(-10.0, -12.0, 100.0, 0.0)
    s.drawing[q.STRIP_ROUTE_KEY] = {"building": s.drawing["building"], "drive": _ring(along)}
    st = foundation_settings.load()
    fr = frame(RING, ((-50.0, -front_ft, 150.0, -front_ft),))
    doors = SimpleNamespace(doors=[_door("front", 20.0, 2), _door("front", 60.0, 2)])
    room = fc.stair_room_of(
        fr, doors, st, lot=lot, court=_ring(COURT), lane=None, standoff_ft=5.0, beside=False,
        drive=q.steps_drive_of(s, lot_),
    )
    return room, along


def test_the_drive_shown_is_the_one_that_misses_the_steps() -> None:
    room, along = _over_the_steps(24.0)
    assert [h for h in room["hits"] if h["hits"] == fc.DRIVE] == []
    ring = shapely.Polygon(room[fc.DRIVE_RING])
    steps = shapely.union_all([shapely.box(x - 3.0, -4.4, x + 3.0, 0.0) for x in (20.0, 60.0)])
    assert along.intersection(steps).area > 1.0
    assert ring.intersection(steps).area <= 1e-3


def test_with_no_way_round_the_steps_the_drawing_is_left() -> None:
    room, _ = _over_the_steps(14.0)
    assert fc.DRIVE_RING not in room
    assert any(h["hits"] == fc.DRIVE for h in room["hits"])


# --- a picture moved never costs the colour -----------------------------------------


def test_a_slid_plan_not_green_gives_way_to_the_plan_as_first_drawn(green, monkeypatch) -> None:  # noqa: F811
    moved = dataclasses.replace(_yellow(green), slid=True)
    out, asked = _loop(monkeypatch, moved, green)
    assert asked == [False] and out is green
    out, asked = _loop(monkeypatch, dataclasses.replace(green, slid=True), _yellow(green))
    assert asked == [] and out.signed.colour.value == "green"


def test_a_placement_slid_while_the_steps_were_tried_counts_too(green, monkeypatch) -> None:  # noqa: F811
    """1S128AB05000 (Beaverton): the first plan's drive needed no slide; the
    spot its steps passed at did, and slid the steps found no room."""
    first = _yellow(green)
    out, asked = _loop(monkeypatch, first, green)
    assert asked == [] and out is first

    def tried(lot, design, s, *, stood, **kw):
        stood["a spot"] = dataclasses.replace(s, slid=True)
        return s

    asked = []
    monkeypatch.setattr(q, "_screen_lot_plain", lambda *a, **k: asked.append(q._STRIP_PLACING.get()) or [green])
    monkeypatch.setattr(q, "_foundation_one", tried)
    (out,) = q.foundation_checked(first.lot, [first.design], [first], rules=None, policy=None, relief=None,
                                  step_deg=30.0, roads=None, terrain=object())
    assert asked and out.signed.colour.value == "green"


def test_the_drive_bends_only_where_no_spot_runs_it_straight(corpus, monkeypatch) -> None:  # noqa: F811
    assert _slid_looks(corpus, monkeypatch, near=True, wide=None, bent=True) == (["near"], "near", True)
    assert _slid_looks(corpus, monkeypatch, near=False, wide=None, bent=True) == (["near", "wide"], "bent", True)


def _red_after_the_steps(monkeypatch, green, first, *, gap=True):  # noqa: F811
    """``foundation_checked`` on a plan its steps turn RED, the lot read again
    answering ``first``: the answer, and how each reading was asked for."""
    asked = []
    red = held_on_its_own(green, Triage.red, "", "")
    hold = flag_plan.Flag(q.DRIVEWAY_LOT_LINE_FLAG, flag_plan.LOT, q.CLOSER_LOOK_DRIVEWAY_LOT_LINE, source="x")

    def held(s, policy=None):
        assert q._STRIP_PLACING.get() is True
        if s.signed.triage is Triage.red:
            return s
        return dataclasses.replace(s, signed=dataclasses.replace(s.signed, triage=Triage.yellow, flags=(hold,)))

    monkeypatch.setattr(q, "_driveway_measured", lambda *a, **k: ("a place", None, None) if gap else None)
    monkeypatch.setattr(q, "driveway_lot_line_checked", held)
    monkeypatch.setattr(q, "_screen_lot_plain", lambda *a, **k: asked.append(q._STRIP_PLACING.get()) or [first])
    monkeypatch.setattr(q, "_foundation_one", lambda lot, design, s, **kw: red if s is green else s)
    monkeypatch.setattr(q.passing_plan, "passing_spot", lambda x, **kw: x)
    (out,) = q.foundation_checked(green.lot, [green.design], [green], rules=None, policy=None, relief=None,
                                  step_deg=30.0, roads=None, terrain=object())
    return out, asked


def test_a_plan_held_for_its_drives_gap_never_leaves_the_lot_red(green, monkeypatch) -> None:  # noqa: F811
    """32E07CD05500 (Oregon City): the plan whose drive's gap no plan draws was
    held YELLOW and lost to one with no room for its steps, RED."""
    first = dataclasses.replace(green, gap_undrawn=True)
    out, asked = _red_after_the_steps(monkeypatch, green, first)
    assert asked == [None]
    assert out.gap_undrawn and out.signed.colour.value == "yellow"


def test_red_either_way_the_plan_the_hold_never_chose_against_is_kept(green, monkeypatch) -> None:  # noqa: F811
    """32E07CD05500 again: both plans RED on their steps. The one the gap's
    hold was not weighed against is one lot, not four, and may be turned
    end-on after (``turned_checked``), where its steps have room."""
    first = dataclasses.replace(held_on_its_own(green, Triage.red, "", ""), gap_undrawn=True)
    out, _ = _red_after_the_steps(monkeypatch, green, first)
    assert out.gap_undrawn and out.signed.colour.value == "red"


@pytest.mark.parametrize("undrawn,gap,looks", [(False, True, [None]), (True, False, [])])
def test_a_lot_red_on_its_steps_alone_stays_red(green, monkeypatch, undrawn, gap, looks) -> None:  # noqa: F811
    first = dataclasses.replace(green, gap_undrawn=undrawn)
    out, asked = _red_after_the_steps(monkeypatch, green, first, gap=gap)
    assert asked == looks and out.signed.colour.value == "red"


def _townhomes_short(monkeypatch, green, one, *, colour="yellow"):  # noqa: F811
    """``foundation_checked`` on four townhouses their steps turn RED, kept over
    ``one``, the pod on its one lot: the answer, and how it was read again."""
    from flats.designs.model import Plat

    asked = []
    red = held_on_its_own(green, Triage.red, "", "")
    row = dataclasses.replace(
        green, design=q.townhouse(green.design),
        forms={"kept": "townhomes", "apartment": {"colour": colour}, "townhomes": {"colour": "green"}},
    )
    monkeypatch.setattr(q, "_driveway_measured", lambda *a, **k: None)
    monkeypatch.setattr(q, "_screen_lot_plain", lambda *a, **k: asked.append(q._BOTH_FORMS.get()) or [one])
    monkeypatch.setattr(q, "_foundation_one", lambda lot, design, s, **kw: red if s is row else s)
    monkeypatch.setattr(q.passing_plan, "passing_spot", lambda x, **kw: x)
    (out,) = q.foundation_checked(green.lot, [green.design], [row], rules=None, policy=None, relief=None,
                                  step_deg=30.0, roads=None, terrain=object())
    assert q._BOTH_FORMS.get() is True
    return out, asked


def test_townhouses_with_no_room_for_steps_leave_the_pod_on_one_lot(green, monkeypatch) -> None:  # noqa: F811
    """32E08AC13100 (Oregon City): the pod on one lot, YELLOW, lost to four
    townhouses read GREEN before their steps, and RED after them."""
    out, asked = _townhomes_short(monkeypatch, green, _yellow(green))
    assert asked == [False] and out.signed.colour.value == "red"
    (shown,) = q.spared([out])
    assert shown.signed.colour.value == "yellow" and shown.forms["kept"] == "apartment"
    assert shown.forms["townhomes"]["colour"] == "red"


def test_a_pod_measured_to_miss_is_not_read_again(green, monkeypatch) -> None:  # noqa: F811
    out, asked = _townhomes_short(monkeypatch, green, _yellow(green), colour="red")
    assert asked == [] and out.spare is None
    red = held_on_its_own(green, Triage.red, "", "")
    out, asked = _townhomes_short(monkeypatch, green, red)
    assert asked == [False] and out.spare is None and out.signed.colour.value == "red"
