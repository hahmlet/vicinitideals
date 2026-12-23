"""A court fed across a side yard must reach what feeds it (FOLLOWUPS 4(e)(iii)).

A corner lot's court reached straight off the side street
(:func:`flats.score.paper.side_street_fed`), or a court whose aisle runs out
into a side alley, is charged no lane, and the drawing paves its band clean
across the lot. Nothing checked that the band ever met the side street: a side
street that ends before the rear of the lot left the court with no way in, and
the plan read GREEN. The contracts:

* the drawn aisle, run across the lot, meets the feeding line along at least
  the narrowest drive allowed, or a GREEN plan is YELLOW with
  ACCESS-COURT-END (CLOSER_LOOK_COURT_END), never RED;
* the aisle is the court's depth past the building gap and one row of stalls,
  at either end (the row may stand on either side of it);
* a plan with a lane from the front, or no parking, is not asked;
* a side-fed plan that shows no court is held (nothing showed it reach);
* a RED or YELLOW plan is left as it is; nothing ever moves toward GREEN.
"""

from __future__ import annotations

import dataclasses

import pytest

shapely = pytest.importorskip("shapely")

from shapely import affinity  # noqa: E402

from flats.fit.draw import court_end_opening_ft  # noqa: E402
from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier, bearing_deg  # noqa: E402
from flats.ingest.quadfit import (  # noqa: E402
    COURT_END,
    court_end_checked,
    court_end_feed,
    court_front_feed_lines,
)
from flats.score import flags as flag_plan  # noqa: E402
from flats.score.screen import CLOSER_LOOK_COURT_END, Triage  # noqa: E402
from flats.tests.test_plan_on_lot import _green  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.unit

# A 100 x 150 lot: front street along the south line, side street along the
# west line from the corner north to ``side_to``; the building 20..60 deep,
# the court 65..110 behind it (a 5 ft gap, an 18 ft row, a 22 ft aisle).
LOT = shapely.box(0, 0, 100, 150)
BUILDING = shapely.box(10, 20, 90, 60)
COURT = shapely.box(10, 65, 90, 110)


def _lines(side_to: float) -> list[tuple[float, float, float, float]]:
    return [(0.0, 0.0, 0.0, side_to)]


def _open(side_to: float, *, turn: float = 0.0, **kw) -> float:
    def r(g):
        return affinity.rotate(g, turn, origin=(0.0, 0.0))

    line = shapely.LineString([(0.0, 0.0), (0.0, side_to)])
    (x1, y1), (x2, y2) = list(r(line).coords)
    kw = {"gap_ft": 5.0, "stall_ft": 18.0, **kw}
    return court_end_opening_ft(r(BUILDING), r(COURT), r(LOT), [(x1, y1, x2, y2)], **kw)


def test_a_side_street_the_whole_way_meets_the_aisle_along_its_width() -> None:
    assert _open(150.0) == pytest.approx(22.0, abs=0.01)


def test_a_side_street_that_stops_short_of_the_court_meets_nothing() -> None:
    # The street ends at 60 ft: the court (65..110) is past it.
    assert _open(60.0) == 0.0


def test_a_street_that_reaches_only_part_of_the_aisle_is_measured_on_that_part() -> None:
    # The near aisle stands 70..92; the street stops at 80.
    assert _open(80.0) == pytest.approx(10.0, abs=0.01)


def test_the_far_aisle_counts_too() -> None:
    # A street running only 95..150 meets the far aisle (88..110) along 15.
    lines = [(0.0, 95.0, 0.0, 150.0)]
    got = court_end_opening_ft(BUILDING, COURT, LOT, lines, gap_ft=5.0, stall_ft=18.0)
    assert got == pytest.approx(15.0, abs=0.01)


def test_the_stall_row_alone_is_no_opening() -> None:
    # A row deeper than leaves no aisle past it: the whole paved band (70..110)
    # is read instead, and a street running 85..150 meets 25 of it.
    lines = [(0.0, 85.0, 0.0, 150.0)]
    got = court_end_opening_ft(BUILDING, COURT, LOT, lines, gap_ft=5.0, stall_ft=60.0)
    assert got == pytest.approx(25.0, abs=0.01)


@pytest.mark.parametrize("turn", [30.0, 90.0, 137.0, 225.0])
def test_the_court_is_read_in_its_own_frame(turn: float) -> None:
    assert _open(150.0, turn=turn) == pytest.approx(22.0, abs=0.05)
    assert _open(80.0, turn=turn) == pytest.approx(10.0, abs=0.05)
    assert _open(60.0, turn=turn) == 0.0


def test_a_line_on_the_far_side_of_the_lot_is_met_too() -> None:
    # Only the east line is a street: the band runs clean across to it.
    lines = [(100.0, 0.0, 100.0, 150.0)]
    got = court_end_opening_ft(BUILDING, COURT, LOT, lines, gap_ft=5.0, stall_ft=18.0)
    assert got == pytest.approx(22.0, abs=0.01)


def test_a_line_the_lot_holds_off_is_not_met() -> None:
    # An L-shaped lot whose north-west arm stands past a neighbour's corner:
    # the band through the court never reaches the street line beyond it.
    lot = shapely.Polygon([(0, 0), (100, 0), (100, 150), (0, 150), (0, 112), (-40, 112), (-40, 60), (0, 60)])
    lines = [(-40.0, 60.0, -40.0, 112.0)]
    got = court_end_opening_ft(BUILDING, COURT, lot, lines, gap_ft=5.0, stall_ft=18.0)
    assert got == pytest.approx(22.0, abs=0.01)
    hold_off = lot.difference(shapely.box(-30, 60, -20, 112))
    got = court_end_opening_ft(BUILDING, COURT, hold_off, lines, gap_ft=5.0, stall_ft=18.0)
    assert got == 0.0


# --- the hold -----------------------------------------------------------


def _edge(x1, y1, x2, y2, cls, *, alley=False):
    length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
    return Edge(x1, y1, x2, y2, length, bearing_deg(x1, y1, x2, y2), cls, alley=alley)


def _corner_edges(side_to: float) -> LotEdges:
    edges = [
        _edge(0, 0, 100, 0, EdgeClass.front),
        _edge(100, 0, 100, 150, EdgeClass.side),
        _edge(100, 150, 0, 150, EdgeClass.rear),
        _edge(0, 150, 0, side_to, EdgeClass.side),
        _edge(0, side_to, 0, 0, EdgeClass.street_side),
    ]
    return LotEdges(Tier.clean, tuple(edges), (90.0, 180.0), 100.0, 1.0)


def _rules_with(s, **values):
    some = next(iter(s.rules.values.values()))
    held = {k: dataclasses.replace(some, name=k, value=v) for k, v in values.items()}
    return dataclasses.replace(s.rules, values={**s.rules.values, **held})


def _box(g) -> list[list[float]]:
    return [list(p) for p in g.exterior.coords]


def _side_fed(corpus, policies, side_to: float, *, drawn: bool = True):  # noqa: F811
    _, s = _green(corpus, policies)
    rules = _rules_with(s, corner_access_street="side")
    lot = dataclasses.replace(
        s.lot,
        facts=dataclasses.replace(s.lot.facts, corner=True, alley_at_rear=False),
        edges=_corner_edges(side_to),
        lot_geom=LOT,
    )
    drawing = {"fits": True, "building": _box(BUILDING), "court": _box(COURT) if drawn else None}
    return dataclasses.replace(s, rules=rules, lot=lot, drawing=drawing)


def end_flags(s):
    return [f for f in s.signed.flags if f.code == COURT_END]


def test_a_side_street_court_is_read_as_fed_off_that_street(corpus, policies) -> None:  # noqa: F811
    s = _side_fed(corpus, policies, 150.0)
    assert court_end_feed(s) == ("street", ((0, 150.0, 0, 0),))


def test_a_court_that_meets_the_side_street_is_untouched(corpus, policies) -> None:  # noqa: F811
    s = _side_fed(corpus, policies, 150.0)
    assert court_end_checked(s) is s


def test_a_side_street_that_ends_before_the_court_holds_the_lot_yellow(corpus, policies) -> None:  # noqa: F811
    s = _side_fed(corpus, policies, 60.0)
    got = court_end_checked(s)

    (flag,) = end_flags(got)
    assert "0.0 ft" in flag.source
    assert got.signed.colour is flag_plan.Colour.yellow
    assert got.screening.triage is Triage.yellow
    assert CLOSER_LOOK_COURT_END in got.signed.reasons
    assert CLOSER_LOOK_COURT_END in got.screening.reasons


def test_a_ruled_narrow_lane_is_the_width_asked(corpus, policies) -> None:  # noqa: F811
    # The street meets the near aisle along 10 ft: short of the pod's 12 ft
    # lane, enough for a ruled 9 ft one (rulings.yaml 2026-11-10).
    s = _side_fed(corpus, policies, 80.0)
    assert end_flags(court_end_checked(s))
    narrow = dataclasses.replace(s, rules=_rules_with(s, driveway_lane_narrow_ft=9.0))
    assert court_end_checked(narrow) is narrow


def test_a_side_fed_plan_with_no_court_drawn_is_held(corpus, policies) -> None:  # noqa: F811
    s = _side_fed(corpus, policies, 150.0, drawn=False)
    (flag,) = end_flags(court_end_checked(s))
    assert "no court is drawn" in flag.source


def test_a_plan_with_a_lane_from_the_front_is_not_asked(corpus, policies) -> None:  # noqa: F811
    s = _side_fed(corpus, policies, 60.0)
    front = dataclasses.replace(s, rules=_rules_with(s, corner_access_street="front"))
    assert court_end_feed(front) is None
    assert court_end_checked(front) is front


def test_a_red_or_yellow_plan_is_left_as_it_is(corpus, policies) -> None:  # noqa: F811
    s = _side_fed(corpus, policies, 60.0)
    for triage in (Triage.red, Triage.yellow):

        def to(x, triage=triage):
            return dataclasses.replace(x, triage=triage)

        held = dataclasses.replace(s, screening=to(s.screening), signed=to(s.signed))
        got = court_end_checked(held)
        assert (got.screening, got.signed) == (held.screening, held.signed)
        # Shown GREEN on the map past its triage: marked, never held (348).
        assert got.court_unmet


def test_the_reason_has_words() -> None:
    from app.api.routers.ui_flats import _REASON_WORDS

    assert CLOSER_LOOK_COURT_END in _REASON_WORDS


# --- a court the drawing feeds off the named front (rel16 Multnomah read, 3) --
#
# The building stands along the side street (the west line) and the court
# beside it to the east: the court's band runs north-south, out to the front
# line (south), and never meets the side street. The guard measured the side
# street alone and held about 270 Portland GREENs whose drive simply comes in
# off the front. Measured there too where the code lets the drive use the
# front, with the front yard's own cap asked of the drive.

ALONG = shapely.box(10, 20, 35, 100)
BESIDE = shapely.box(40, 20, 85, 100)


def _front_fed_edges(front_rank: int | None, side_rank: int | None) -> LotEdges:
    def ranked(e: Edge, rank: int | None) -> Edge:
        return dataclasses.replace(e, street_rank=rank)

    edges = [
        ranked(_edge(0, 0, 100, 0, EdgeClass.front), front_rank),
        _edge(100, 0, 100, 150, EdgeClass.side),
        _edge(100, 150, 0, 150, EdgeClass.rear),
        ranked(_edge(0, 150, 0, 0, EdgeClass.street_side), side_rank),
    ]
    return LotEdges(Tier.clean, tuple(edges), (90.0, 180.0), 100.0, 1.0)


def _front_fed(corpus, policies, access, *, front_rank=0, side_rank=0, cap=40.0, width=100.0):  # noqa: F811
    _, s = _green(corpus, policies)
    rules = _rules_with(s, corner_access_street=access, parking_front_yard_max_pct=cap)
    lot = dataclasses.replace(
        s.lot,
        facts=dataclasses.replace(s.lot.facts, corner=True, alley_at_rear=False, lot_width_ft=width),
        edges=_front_fed_edges(front_rank, side_rank),
        lot_geom=LOT,
    )
    drawing = {"fits": True, "building": _box(ALONG), "court": _box(BESIDE)}
    return dataclasses.replace(s, rules=rules, lot=lot, drawing=drawing)


def test_the_band_meets_the_front_and_not_the_side_street() -> None:
    kw = {"gap_ft": 5.0, "stall_ft": 18.0}
    assert court_end_opening_ft(ALONG, BESIDE, LOT, [(0.0, 150.0, 0.0, 0.0)], **kw) == 0.0
    assert court_end_opening_ft(ALONG, BESIDE, LOT, [(0.0, 0.0, 100.0, 0.0)], **kw) == pytest.approx(22.0, abs=0.01)


def test_a_code_that_names_the_side_street_keeps_the_hold(corpus, policies) -> None:  # noqa: F811
    s = _front_fed(corpus, policies, "side")
    assert court_front_feed_lines(s) == ()
    (flag,) = end_flags(court_end_checked(s))
    assert "0.0 ft" in flag.source


def test_a_code_that_names_no_street_lets_the_front_feed_it(corpus, policies) -> None:  # noqa: F811
    s = _front_fed(corpus, policies, "any", front_rank=None, side_rank=None)
    assert court_front_feed_lines(s) == ((0, 0, 100, 0),)
    assert court_end_checked(s) is s


def test_the_lowest_class_front_feeds_it_only_when_no_busier(corpus, policies) -> None:  # noqa: F811
    # Two streets of one class: either is the lowest (PBOT TRN-10.40 D.6).
    s = _front_fed(corpus, policies, "lowest_class", front_rank=0, side_rank=0)
    assert court_end_checked(s) is s
    # The side street the quieter: the drive must use it, and it does not
    # reach the court.
    busier = _front_fed(corpus, policies, "lowest_class", front_rank=1, side_rank=0)
    assert court_front_feed_lines(busier) == ()
    assert end_flags(court_end_checked(busier))


@pytest.mark.parametrize("front_rank, side_rank", [(None, 0), (0, None), (None, None)])
def test_an_unread_class_on_either_street_keeps_the_hold(corpus, policies, front_rank, side_rank) -> None:  # noqa: F811
    s = _front_fed(corpus, policies, "lowest_class", front_rank=front_rank, side_rank=side_rank)
    assert court_front_feed_lines(s) == ()
    assert end_flags(court_end_checked(s))


def test_the_front_yard_cap_is_asked_of_the_drive(corpus, policies) -> None:  # noqa: F811
    # 40 percent of a 100 ft front clears the drive; of a 25 ft lot it does not.
    narrow = _front_fed(corpus, policies, "any", width=25.0)
    got = court_end_checked(narrow)
    (flag,) = end_flags(got)
    assert "front yard" in flag.source and "40 percent" in flag.source
    assert got.signed.colour is flag_plan.Colour.yellow
    wide = _front_fed(corpus, policies, "any", width=100.0)
    assert court_end_checked(wide) is wide


def test_the_front_never_moves_a_held_plan_toward_green(corpus, policies) -> None:  # noqa: F811
    s = _front_fed(corpus, policies, "any")
    for triage in (Triage.red, Triage.yellow):

        def to(x, triage=triage):
            return dataclasses.replace(x, triage=triage)

        held = dataclasses.replace(s, screening=to(s.screening), signed=to(s.signed))
        assert court_end_checked(held) is held
