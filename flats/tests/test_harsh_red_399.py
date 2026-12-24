"""FOLLOWUPS 399: three faults that made a lot RED for the wrong reason.

* **The side-door search and the other courts.** A pod that must face its
  street, and stands there on no reading, is searched again with its doors to
  a side yard. Where that plan stood and missed on its court alone it was
  dropped for the street-facing miss, whose building does not stand, and the
  L and parallel courts, asked only of a building that stands, never ran.
* **The yards at the two ends of a street** (Clackamas ZDO 1005.02(L)).
  :func:`flats.score.screen._pods_to_fill` charged the 34.6 ft owed toward the
  north at both ends of every street, the south end of one running north too.
"""

from __future__ import annotations

import math

import pytest

from flats.fit.street_ends import end_yards
from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier, bearing_deg
from flats.geom.envelope import Setbacks
from flats.ingest import quadfit as q
from flats.score.flags import Colour
from flats.score.screen import Triage
from flats.tests.test_building_frontage import codes
from flats.tests.test_rel22_read_fixes import _DESIGN, _reading, _side_door
from flats.tests.test_round2_rulings import facts, rules, run

pytestmark = pytest.mark.unit


# --- the side-door search -----------------------------------------------------------

#: Facing the street the building stands nowhere.
NOWHERE = _reading(Colour.red, fits=False, binds=("fit_ft",), side=False, slack_ft=-3.0)
#: Turned sideways it stands, and its court is what does not fit.
SIDE_COURT = _reading(Colour.red, fits=False, binds=("fit_ft",), slack_ft=2.0)
#: Turned sideways it stands nowhere either.
SIDE_NOWHERE = _reading(Colour.red, fits=False, binds=("fit_ft",), slack_ft=-1.0)


def test_a_sideways_court_miss_asks_for_the_other_courts(monkeypatch) -> None:
    assert not q.court_short(NOWHERE) and q.court_short(SIDE_COURT)
    out, seen = _side_door(monkeypatch, SIDE_COURT, street=NOWHERE)
    # The street-facing miss is still the answer shown ...
    assert out is NOWHERE and seen == {_DESIGN.id}
    # ... and now reads as a court miss, so the L and parallel passes run.
    (rect,) = q.side_court_marked([out], seen)
    assert rect.signed is NOWHERE.signed and q.court_short(rect)


def test_a_building_that_stands_neither_way_asks_for_nothing(monkeypatch) -> None:
    out, seen = _side_door(monkeypatch, SIDE_NOWHERE, street=NOWHERE)
    assert out is NOWHERE and not seen
    (rect,) = q.side_court_marked([out], seen)
    assert rect is NOWHERE and not q.court_short(rect)


def test_an_answer_no_longer_the_miss_is_not_marked(monkeypatch) -> None:
    _out, seen = _side_door(monkeypatch, SIDE_COURT, street=NOWHERE)
    yellow = _reading(Colour.yellow, fits=True, binds=(), triage=Triage.yellow)
    (kept,) = q.side_court_marked([yellow], seen)
    assert kept is yellow and not q.court_short(kept)


# --- the two ends of a street -------------------------------------------------------

NORTH, EAST_WEST, CREDIT = 34.641, 5.359, 15.0
YARDS = Setbacks(
    front_ft=15, side_ft=0, rear_ft=0, north_ft=NORTH, east_west_ft=EAST_WEST, north_street_credit_ft=CREDIT
)
F, S, R, SS = EdgeClass.front, EdgeClass.side, EdgeClass.rear, EdgeClass.street_side


def _lot(corners, classes, turned=False) -> LotEdges:
    """The lot of ``corners`` (counter-clockwise); ``turned`` runs its ring
    the other way round."""
    ring = [(*a, *b, c) for a, b, c in zip(corners, (*corners[1:], corners[0]), classes)]
    if turned:
        ring = [(x2, y2, x1, y1, c) for x1, y1, x2, y2, c in reversed(ring)]
    edges = tuple(
        Edge(
            x1, y1, x2, y2, length_ft=math.hypot(x2 - x1, y2 - y1), bearing_deg=bearing_deg(x1, y1, x2, y2),
            cls=c, public_road=c in (F, SS),
        )
        for x1, y1, x2, y2, c in ring
    )
    streets = {round(e.bearing_deg % 180.0, 1) for e in edges if e.cls in (F, SS)}
    return LotEdges(
        tier=Tier.corner if len(streets) > 1 else Tier.clean, edges=edges, front_bearings=tuple(sorted(streets)),
        frontage_ft=sum(e.length_ft for e in edges if e.cls in (F, SS)), convexity=1.0,
    )


def _box(w, d, classes, **kw) -> LotEdges:
    # south, east, north, west
    return _lot([(0, 0), (w, 0), (w, d), (0, d)], classes, **kw)


@pytest.mark.parametrize("turned", (False, True))
def test_a_street_running_north_owes_the_north_yard_at_its_north_end_alone(turned) -> None:
    (ends,) = end_yards(_box(200, 180, (S, F, S, R), turned=turned), YARDS, 80)
    assert sorted(ends) == pytest.approx([0.0, NORTH])


def test_a_street_running_east_owes_the_sideways_yard_at_each_end() -> None:
    (ends,) = end_yards(_box(200, 180, (F, S, R, S)), YARDS, 80)
    assert ends == pytest.approx((EAST_WEST, EAST_WEST))


def test_a_corners_other_street_answers_with_its_own_setback() -> None:
    # Front on the east, the side street on the north: 15 ft there, or the
    # north yard less the road's 15 ft where that is more.
    got = end_yards(_box(200, 180, (S, F, SS, R)), YARDS, 80)
    assert len(got) == 2
    assert sorted(got[0]) == pytest.approx([0.0, NORTH - CREDIT])
    assert sorted(got[1]) == pytest.approx([EAST_WEST, 15.0])


def test_true_north_can_only_add_to_a_yard() -> None:
    leaning = Setbacks(
        front_ft=15, side_ft=0, rear_ft=0, north_ft=NORTH, east_west_ft=EAST_WEST, true_north_deg=2.0
    )
    (ends,) = end_yards(_box(200, 180, (F, S, R, S)), leaning, 80)
    assert ends == pytest.approx((EAST_WEST, EAST_WEST), abs=1.3) and min(ends) >= EAST_WEST - 1e-9
    assert max(ends) > EAST_WEST


def test_a_line_that_leans_over_the_street_costs_its_run_along_it() -> None:
    # The north line falls 60 ft toward the south over 200 ft: square to it
    # the yard is north_ft x cos, and along the street north_ft again.
    lot = _lot([(0, 0), (200, 0), (200, 120), (0, 180)], (S, F, S, R))
    (ends,) = end_yards(lot, YARDS, 80)
    assert max(ends) >= NORTH


def test_the_lines_beside_the_building_all_count() -> None:
    # A jog 10 ft in from the street: the longer yard is the line behind it.
    lot = _lot([(0, 0), (200, 0), (200, 150), (190, 150), (190, 120), (0, 120)], (S, F, S, S, S, R))
    (ends,) = end_yards(lot, Setbacks(front_ft=15, side_ft=8, rear_ft=0, north_ft=5), 80)
    assert ends == pytest.approx((8.0, 8.0))


def test_a_zone_that_draws_no_yard_by_direction_is_left_alone() -> None:
    assert end_yards(_box(200, 180, (F, S, R, S)), Setbacks(front_ft=15, side_ft=5, rear_ft=5), 80) == ()
    assert end_yards(None, YARDS, 80) == () and end_yards(_box(9, 9, (F, S, R, S)), None, 80) == ()


HALF = {"building_frontage_min_pct": 50, "setback_front_max_ft": 16, "setback_side_ft": NORTH}


def test_each_end_of_the_street_takes_its_own_yard() -> None:
    """126 ft of street: 34.6 ft off both ends leaves 57 and one building;
    off the north end alone it leaves 91, and two stand end-on (36 + 10 + 36
    + 2 = 84) and fill 57 percent. YELLOW, never GREEN."""
    both = run(facts(street_lines_ft=(126.0,)), rules(**HALF))
    assert both.colour is Colour.red
    own = run(facts(street_lines_ft=(126.0,), street_end_yards_ft=((0.0, NORTH),)), rules(**HALF))
    assert own.colour is Colour.yellow and "FRONTAGE-MORE-BUILDINGS" in codes(own)
    # A street not read keeps the side yard's number, as does a reading that
    # does not line up with the streets.
    for unread in ((None,), ((0.0, NORTH), (0.0, 0.0))):
        got = run(facts(street_lines_ft=(126.0,), street_end_yards_ft=unread), rules(**HALF))
        assert got.colour is Colour.red


def test_a_street_too_short_for_two_buildings_stays_red() -> None:
    # 12E32AA04900's shape: what is left inside the two ends holds one.
    got = run(facts(street_lines_ft=(118.0,), street_end_yards_ft=((0.0, NORTH),)), rules(**HALF))
    assert got.colour is Colour.red and "FRONTAGE-MORE-BUILDINGS" not in codes(got)
