"""The clear-vision area at the drive's mouth, read where the drive meets its
street (FOLLOWUPS 373). The check read the drawn lane alone, so a lane that
stopped short of the street line was never asked and the lot was GREEN with
nothing said."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest
import shapely

from flats.fit.searches import Searches
from flats.geom import sight_triangle as sight
from flats.geom.edges import Edge, EdgeClass
from flats.ingest import drive_elsewhere as de
from flats.ingest import quadfit
from flats.rules.model import SightRule
from flats.score.flags import Colour
from flats.score.screen import SIGHT_CURB_RECORDED, SIGHT_DRIVEWAY, SIGHT_DRIVEWAY_UNREAD, Triage
from flats.tests.test_quadfit_bridge import corpus, pod, policies  # noqa: F401
from flats.tests.test_shown_green_gates import held_on_its_own
from flats.tests.test_sight_triangle import _screen
from flats.tests.test_front_drive_street import X0, Y0, _end_on, _ring

LEGS_30 = dict(status="read", kind="edge", legs_ft=(30.0,), basis="lot_line", note="x" * 40)


def _asked(lot, **rule):
    return dataclasses.replace(
        lot, clear_vision=SimpleNamespace(driveway=SightRule(**{**LEGS_30, **rule}), corner=None)
    )


def _across(corpus, policies, *, back=20.0):  # noqa: F811
    """The building across the lot ``back`` ft off the street, its lane on the
    west flank drawn no further than the building, the court behind."""
    lot, s = _end_on(corpus, policies)
    y = Y0 + back
    drawing = {
        "fits": True,
        "building": _ring(shapely.box(X0 + 16, y, X0 + 96, y + 25)),
        "lane": _ring(shapely.box(X0 + 4, y, X0 + 16, y + 25)),
        "court": _ring(shapely.box(X0 + 4, y + 25, X0 + 96, y + 70)),
    }
    return lot, dataclasses.replace(s, drawing=drawing, fit=dataclasses.replace(s.fit, angle_deg=0.0))


def _read(s, lot, policies):  # noqa: F811
    return quadfit.sight_driveway_checked(s, lot, policy=policies[0], relief=policies[1])


def test_a_lane_that_stops_short_of_the_street_is_read_where_it_meets_it(corpus, policies) -> None:  # noqa: F811
    lot, s = _across(corpus, policies)
    lot = _asked(lot)
    lane = shapely.Polygon(s.drawing["lane"])
    assert sight.drive_mouth(lane, lot.lot_geom, lot.edges) is None
    # 30 ft along the street and 30 ft up the drive: 10 ft of it past the
    # building's face, 20 ft back.
    assert quadfit.drive_sight(s, lot) == quadfit.SIGHT_HIT
    held = _read(s, lot, policies)
    assert held.facts.sight_driveway_doubt and not held.facts.sight_driveway_unread
    # Further back, or a smaller area, clears it.
    _, back = _across(corpus, policies, back=30.0)
    assert quadfit.drive_sight(back, lot) == quadfit.SIGHT_CLEAR
    assert quadfit.drive_sight(s, _asked(lot, legs_ft=(15.0,))) == quadfit.SIGHT_CLEAR


def test_a_plan_clear_on_the_recorded_width_alone_says_so_and_keeps_its_colour(corpus, policies, monkeypatch) -> None:  # noqa: F811
    lot, s = _across(corpus, policies)
    lot = _asked(lot, basis="curb")
    assert quadfit.drive_sight(s, lot) == quadfit.SIGHT_HIT
    monkeypatch.setattr(quadfit, "_mouth_curb_ft", lambda *a: (12.0, True))
    lot = dataclasses.replace(lot, searches=Searches())  # another curb: nothing read of the last one
    assert quadfit.drive_sight(s, lot) == quadfit.SIGHT_RECORDED
    assert not quadfit.drive_sight_holds(s, lot)
    got = _read(s, lot, policies)
    assert got.facts.sight_curb_recorded and not got.facts.sight_driveway_doubt
    # Clear with the curb at the lot line: nothing to confirm.
    _, back = _across(corpus, policies, back=30.0)
    assert quadfit.drive_sight(back, lot) == quadfit.SIGHT_CLEAR
    assert not _read(back, lot, policies).facts.sight_curb_recorded
    # The record too short: held, with no note.
    monkeypatch.setattr(quadfit, "_mouth_curb_ft", lambda *a: (2.0, True))
    lot = dataclasses.replace(lot, searches=Searches())  # another curb: nothing read of the last one
    held = _read(s, lot, policies)
    assert held.facts.sight_driveway_doubt and not held.facts.sight_curb_recorded
    noted, plain = _screen(sight_curb_recorded=True), _screen()
    assert noted.triage is plain.triage is Triage.green and noted.colour is plain.colour
    assert SIGHT_CURB_RECORDED in {f.by for f in noted.flags}


def test_a_note_and_an_engineers_area_hold_nothing_and_move_nothing(corpus, policies) -> None:  # noqa: F811
    lot, s = _across(corpus, policies)
    note, engineer = _asked(lot, note_only=True), _asked(lot, status="unsettled", engineer_set="a ruling")
    assert quadfit.drive_sight_holds(s, _asked(lot))
    for here, field in ((note, "sight_driveway_note"), (engineer, "sight_driveway_engineer")):
        got = _read(s, here, policies)
        assert getattr(got.facts, field) and not got.facts.sight_driveway_doubt
        assert not quadfit.drive_sight_holds(s, here)


def test_a_court_with_no_lane_is_clear_on_the_drive_that_clears_it(corpus, policies, monkeypatch) -> None:  # noqa: F811
    lot, s = _end_on(corpus, policies)
    lot = _asked(lot)
    s = dataclasses.replace(s, drawing={**s.drawing, "lane": None})
    # The court opens 48 ft of the front beside the building: a drive at its
    # far end keeps 30 ft clear.
    assert quadfit.drive_sight(s, lot) == quadfit.SIGHT_CLEAR
    # The spacing lets the drive stand only against the building: that is the
    # drive read, not the one that would clear.
    monkeypatch.setattr(
        quadfit, "_run_missed", lambda *a, **k: lambda run: [] if run.bounds[0] < X0 + 45 else ["too near"]
    )
    _, nearer = _end_on(corpus, policies, court_y0=10.0)
    nearer = dataclasses.replace(nearer, drawing={**nearer.drawing, "lane": None})
    assert quadfit.drive_sight(nearer, lot) == quadfit.SIGHT_HIT


def test_a_drive_is_read_on_a_private_road_and_not_on_an_alley(corpus, policies) -> None:  # noqa: F811
    lot, s = _across(corpus, policies)
    south = lambda e: e.y1 == e.y2 == Y0  # noqa: E731

    def edges(**how):
        return dataclasses.replace(
            lot.edges, edges=tuple(dataclasses.replace(e, **how) if south(e) else e for e in lot.edges.edges)
        )

    s = dataclasses.replace(s, street_edges=None)
    alley = dataclasses.replace(_asked(lot), edges=edges(cls=EdgeClass.rear, alley=True))
    assert quadfit.drive_sight(s, alley) == quadfit.SIGHT_CLEAR
    line = (X0, Y0, X0 + 100, Y0)
    road = dataclasses.replace(_asked(lot), edges=edges(cls=EdgeClass.side), access=(line,))
    assert quadfit.drive_sight(s, road) == quadfit.SIGHT_HIT


def test_a_drive_whose_street_is_not_known_is_held_and_never_silent(corpus, policies) -> None:  # noqa: F811
    lot, s = _across(corpus, policies)
    # A drive drawn for the plan, its end on no line the maps hold.
    off = _ring(shapely.box(X0 + 4, Y0 + 60, X0 + 16, Y0 + 90))
    s = dataclasses.replace(s, drawing={**s.drawing, "lane": None, "drive": off})
    assert quadfit.drive_sight(s, _asked(lot)) == quadfit.SIGHT_UNREAD
    held = _read(s, _asked(lot), policies)
    assert held.facts.sight_driveway_unread and not held.facts.sight_driveway_doubt
    screened = _screen(sight_driveway_unread=True)
    assert screened.triage is Triage.yellow and SIGHT_DRIVEWAY_UNREAD in screened.reasons
    assert any(f.code == "SIGHT-DRIVEWAY-UNREAD" for f in screened.flags)
    # A drawing with no drive at all is the drive check's to hold.
    none = dataclasses.replace(s, drawing={**s.drawing, "drive": None, "court": None})
    assert _read(none, _asked(lot), policies) is none


def test_the_search_passes_over_a_spot_the_area_reaches(corpus, policies) -> None:  # noqa: F811
    lot, s = _across(corpus, policies)
    _, back = _across(corpus, policies, back=30.0)
    lot = _asked(lot)
    by = de.DriveTry(missed=lambda *a: (), ranks=quadfit.street_line_ranks, sight=quadfit.drive_sight_holds)
    assert not de.stands(s, lot, by) and de.stands(back, lot, by)
    assert {"SIGHT-DRIVEWAY", "SIGHT-DRIVEWAY-UNREAD"} <= de.DRIVE_HELD


def test_a_plan_held_for_the_area_is_not_lost_to_a_red_one(corpus, policies, monkeypatch) -> None:  # noqa: F811
    """The rule of 329, as for a plan that draws no drive."""
    lot, s = _across(corpus, policies)
    lot = _asked(lot)
    s = dataclasses.replace(s, screened_on=lot)
    asked_screen = _screen(sight_driveway_doubt=True)
    monkeypatch.setattr(quadfit, "screen", lambda *a, **k: asked_screen)
    monkeypatch.setattr(quadfit, "_if_signed", lambda *a, **k: asked_screen)
    how = {"policy": policies[0], "relief": policies[1]}
    red = held_on_its_own(s, Triage.red, "", "")
    seen = []

    def run(some):
        seen.append(quadfit._DRIVE_HOLDS.get().waits)
        got = quadfit.sight_driveway_checked(s, lot, **how)
        return [red if got.signed is asked_screen else got]

    (out,) = quadfit.drive_holds_kept(
        lot, [s.design], run, lambda x, here: quadfit._sight_held_last(x, here, **how)
    )
    assert seen == [False, True]
    assert out.signed.triage is Triage.yellow and out.screening.triage is Triage.yellow
    assert SIGHT_DRIVEWAY in out.signed.reasons and out.facts.sight_driveway_doubt
    assert [f.code for f in out.signed.flags] == ["SIGHT-DRIVEWAY"]
    # What a later check left on the plan stays on it.
    near = held_on_its_own(s, Triage.yellow, "FOUNDATION-NEAR-CAP", "FACT_UNOBSERVED")
    both = quadfit._sight_held_last(near, lot, **how)
    assert {f.code for f in both.signed.flags} >= {"FOUNDATION-NEAR-CAP", "SIGHT-DRIVEWAY"}


@pytest.mark.parametrize("rank, zone, leg", [(0, None, 30.0), (3, None, 35.0), (None, None, 35.0), (3, "C", 10.0)])
def test_a_figure_by_class_or_zone(rank, zone, leg) -> None:
    rule = SightRule(**{
        **LEGS_30, "legs_ft": (30.0, 35.0), "class_map": "m", "class_rank_min": 3, "zone_legs_ft": {"C": (10.0,)},
    })
    mouth = sight.Mouth(0.0, 0.0, 1.0, 0.0, 0.0, 1.0, 6.0, rank)
    x0, _, x1, y1 = sight.driveway_area(mouth, rule, zone=zone).bounds
    assert (x0, x1, y1) == pytest.approx((-6 - leg, 6 + leg, leg))


def test_the_mouth_carries_its_streets_class() -> None:
    lot = shapely.box(0, 0, 100, 100)
    line = Edge(0, 0, 100, 0, 100.0, 90.0, EdgeClass.front, street_rank=3)
    edges = SimpleNamespace(edges=(line,), front_bearings=(90.0,), tier=None)
    assert sight.drive_mouth(shapely.box(10, 0, 22, 40), lot, edges).rank == 3


def test_another_readings_drive_leaves_the_fact_flag_and_is_searched(corpus, monkeypatch) -> None:  # noqa: F811
    """A lot GREEN but for a fact, whose plan on the other answer to that fact
    is held only on its drive: YELLOW on the fact as before, and looked at for
    a spot that clears it on both (Portland RX)."""
    from flats.tests import test_portland_plan_districts_3 as pdx

    fact = "pdx_site_frontage_neighbour_exception"
    lot, seen = pdx._clear(corpus, "RX"), []
    checked = quadfit.drive_street_checked
    monkeypatch.setattr(
        quadfit, "drive_street_checked",
        lambda s, here: quadfit._drive_undrawn(s) if here.observed.get(fact) else checked(s, here),
    )
    monkeypatch.setattr(de, "replaced", lambda lot, got, **k: seen.append(list(got)) or list(got))
    got = pdx._screen(corpus, lot)
    assert got.colour is Colour.yellow and pdx.fact_code(fact) in {f.code for f in got.flags}
    ((s,), *_) = seen
    assert s.drive_bound == {pdx.fact_code(fact)} and de.may_clear(s)
    assert not de.may_clear(dataclasses.replace(s, drive_bound=frozenset()))
    assert not de.may_clear(held_on_its_own(s, Triage.red, "", ""))


@pytest.mark.parametrize("zone", ["CM2", "RM2"])
def test_a_note_leaves_a_cleared_fact_lowered(corpus, zone) -> None:  # noqa: F811
    """A Portland lot GREEN once its facts are cleared on every answer stays
    GREEN with the clear-zone note beside them: the note's own screen brought
    the facts back at full weight, and the lot read YELLOW."""
    from flats.tests import test_portland_plan_districts_3 as pdx

    got = pdx._screen(corpus, pdx._clear(corpus, zone))
    assert got.colour is Colour.green
    assert "SIGHT-DRIVEWAY-NOTE" in {f.code for f in got.flags} and 0 in {f.severity for f in got.flags}
