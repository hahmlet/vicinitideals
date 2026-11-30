"""Which street is the front of a corner lot, where the code names it.

FOLLOWUPS 4(e), Steph 2026-09-26: *"Some cities allow developer choice,
others have strict standards. So we need to abide if Portland has guidance on
which is front and which is side."* Until then every street edge of a corner
lot was a front, both interior lines were rears, and the lane always ran
beside the building.
"""

from __future__ import annotations

import math

import shapely

import pytest

from flats.designs.model import load_catalog
from flats.geom.corner import (
    REAR_DIRECTOR,
    corner_rear_plans,
    depth_from,
    rear_beside_front,
    front_bearings,
    is_corner,
    line_length,
    name_front,
    through_lot,
    two_streets,
)
from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier, bearing_deg
from flats.geom.envelope import Setbacks, buildable
from flats.score.paper import Alley, court_across, front_lot_line_rule, side_street_fed

pytestmark = pytest.mark.unit


def edge(x1: float, y1: float, x2: float, y2: float, cls: EdgeClass, *, alley: bool = False) -> Edge:
    return Edge(
        x1,
        y1,
        x2,
        y2,
        length_ft=((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5,
        bearing_deg=bearing_deg(x1, y1, x2, y2),
        cls=cls,
        alley=alley,
    )


def corner_lot(
    width: float = 50.0, depth: float = 100.0, *, north_alley: bool = False, east_alley: bool = False
) -> LotEdges:
    """A ``width`` x ``depth`` lot, one street along the south line (bearing
    0) and one along the west (bearing 90), the way s4 names it: both
    streets front, both interior lines rear."""
    return LotEdges(
        tier=Tier.corner,
        edges=(
            edge(0, 0, width, 0, EdgeClass.front),
            edge(width, 0, width, depth, EdgeClass.rear, alley=east_alley),
            edge(width, depth, 0, depth, EdgeClass.rear, alley=north_alley),
            edge(0, depth, 0, 0, EdgeClass.front),
        ),
        front_bearings=(90.0, 0.0),
        frontage_ft=width + depth,
        convexity=1.0,
    )


# --- which street -------------------------------------------------------------


def test_the_shortest_rule_fronts_the_shorter_street_line() -> None:
    # Portland 33.910: the south line is 50 ft, the west 100 -- the south
    # street is the front, whichever s4 listed first (the longer, here).
    lot = corner_lot()
    assert line_length(lot, 0.0) == pytest.approx(50.0)
    assert line_length(lot, 90.0) == pytest.approx(100.0)
    assert front_bearings(lot, "shortest") == (0.0,)


def test_two_lines_within_a_foot_leave_the_choice_to_the_applicant() -> None:
    assert set(front_bearings(corner_lot(80.0, 80.5), "shortest")) == {0.0, 90.0}
    assert front_bearings(corner_lot(80.0, 81.5), "shortest") == (0.0,)


def test_the_owners_choice_tries_both_streets() -> None:
    for rule in ("owner", "entrance"):
        assert set(front_bearings(corner_lot(), rule)) == {0.0, 90.0}


def test_the_depth_rule_fronts_the_street_that_makes_the_minimum_depth() -> None:
    # Gresham 3.0100 (Steph, page check 2026-10-20 id 295): "the front lot
    # line is determined by the orientation necessary to achieve minimum
    # required lot depth. IF BOTH, then you choose." The 50 x 100 lot is 100
    # ft deep from the south street and 50 ft from the west one.
    lot = corner_lot()
    assert depth_from(lot, 0.0) == pytest.approx(100.0)
    assert depth_from(lot, 90.0) == pytest.approx(50.0)
    # LDR-5's 70 ft: only the south street makes it.
    assert front_bearings(lot, "depth", min_depth_ft=70.0) == (0.0,)
    # Met both ways: the applicant chooses, both tried.
    assert set(front_bearings(lot, "depth", min_depth_ft=50.0)) == {0.0, 90.0}
    # A zone with no depth standard leaves the choice too.
    assert set(front_bearings(lot, "depth")) == {0.0, 90.0}
    assert set(front_bearings(lot, "depth", min_depth_ft=0.0)) == {0.0, 90.0}
    # Met neither way: both offered, as before -- the depth check answers
    # that lot, and the code sends a disputed front to the Manager.
    assert set(front_bearings(lot, "depth", min_depth_ft=120.0)) == {0.0, 90.0}
    # On an alley only a street the alley runs behind is named (FOLLOWUPS
    # 4(e)(ii)): the north alley stays the rear under the south front; an
    # east alley would turn a side under it, so the lot is left as cut.
    assert front_bearings(corner_lot(north_alley=True), "depth", min_depth_ft=70.0) == (0.0,)
    assert front_bearings(corner_lot(east_alley=True), "depth", min_depth_ft=70.0) == ()
    # The depth is only read under `depth`: the owner's choice ignores it.
    assert set(front_bearings(lot, "owner", min_depth_ft=70.0)) == {0.0, 90.0}


def test_nothing_is_named_where_the_code_or_the_lot_does_not_settle_it() -> None:
    lot = corner_lot()
    # Every street line a front (Clackamas ZDO 202), or the rule unread.
    assert front_bearings(lot, "both") == ()
    assert front_bearings(lot, None) == ()
    # A street that bends is one street, not a corner (364c360e).
    bend = LotEdges(Tier.corner, lot.edges, (0.0, 30.0), 150.0, 1.0)
    assert not is_corner(bend) and front_bearings(bend, "shortest") == ()
    # One street.
    assert front_bearings(LotEdges(Tier.clean, lot.edges, (0.0,), 50.0, 1.0), "shortest") == ()
    # An alley's line is named against either frontage and its setback
    # resolved on that name; a front that would rename it is left alone
    # (test_a_corner_on_an_alley_names_only_the_street_the_alley_is_behind).
    assert front_bearings(corner_lot(east_alley=True), "shortest") == ()


def test_a_corner_on_an_alley_names_only_the_street_the_alley_is_behind() -> None:
    # FOLLOWUPS 4(e)(ii), 2026-11-30. s4 calls an alley that runs with
    # either street a rear, and the rules resolve its setback on that name.
    # Naming the south street the front keeps the north alley the rear (it
    # lies opposite), so the south front may be named; the west street would
    # make it a side line the resolution never described.
    north = corner_lot(north_alley=True)
    assert front_bearings(north, "shortest") == (0.0,)
    assert front_bearings(north, "owner") == (0.0,)
    assert front_bearings(north, "entrance") == (0.0,)
    # The code fronts the south street but the alley runs behind the west
    # one: naming the south would make the alley a side. Left as cut.
    east = corner_lot(east_alley=True)
    assert front_bearings(east, "shortest") == ()
    # The owner may take the west street, the alley then behind it.
    assert front_bearings(east, "owner") == (90.0,)
    # Alleys behind both streets: no front leaves both names alone.
    assert front_bearings(corner_lot(north_alley=True, east_alley=True), "owner") == ()
    # `worse` would try the front that turns the alley a side, and an
    # official's rear line may be the alley's neighbour: both left as cut.
    assert front_bearings(north, "worse") == ()
    assert front_bearings(north, "shortest", rear_rule="director") == ()
    # Without an alley the official's rear changes nothing here.
    assert front_bearings(corner_lot(), "shortest", rear_rule="director") == (0.0,)
    # The named lot keeps the alley a rear and the west street a street side.
    named = name_front(north, 0.0)
    assert [e.cls for e in named.edges] == [
        EdgeClass.front, EdgeClass.side, EdgeClass.rear, EdgeClass.street_side,
    ]
    assert named.edges[2].alley


def test_two_streets_is_the_one_test_and_it_measures_the_angle_both_ways_round() -> None:
    assert two_streets((0.0, 90.0)) and two_streets((0.0, 45.0))
    assert two_streets((170.0, 35.0))  # 45 degrees across the 180 wrap
    assert not two_streets((0.0, 44.9)) and not two_streets((170.0, 20.0))
    assert not two_streets((0.0,)) and not two_streets(())
    # is_corner is this test on a lot s4 read as tier corner, nothing more.
    lot = corner_lot()
    for bearings in ((0.0, 90.0), (0.0, 30.0)):
        edges = LotEdges(Tier.corner, lot.edges, bearings, 150.0, 1.0)
        assert is_corner(edges) is two_streets(bearings)


#: A point in east Gresham, EPSG:2913 feet, and a street bearing off the grid
#: (quadfit's ``_GRESHAM_XY``): each lot is drawn square and moved there, so
#: the through-lot test meets the magnitudes and rotation s4 hands it.
GRESHAM_XY = (7_690_412.3, 683_951.7)
GRESHAM_BEARING = 7.5


def at_gresham(*ring: tuple[float, float, str]) -> tuple[list[list[object]], list[float]]:
    """s4's ``edges_json`` for a lot drawn at the origin, one ``(x, y, cls)``
    per corner in ring order (the class is the edge leaving that corner),
    rotated and moved to east Gresham; plus its one street direction."""
    t = math.radians(GRESHAM_BEARING)
    x0, y0 = GRESHAM_XY

    def pt(x: float, y: float) -> tuple[float, float]:
        return x0 + x * math.cos(t) - y * math.sin(t), y0 + x * math.sin(t) + y * math.cos(t)

    edges = []
    for (xa, ya, cls), (xb, yb, _) in zip(ring, ring[1:] + ring[:1]):
        edges.append([*pt(xa, ya), *pt(xb, yb), cls])
    return edges, [GRESHAM_BEARING]


def test_a_street_along_two_opposite_lines_is_a_through_lot_and_nothing_else_is() -> None:
    """Gresham 3.0100 makes a corner of "frontage on two or more streets",
    and s4 clusters the two ends of a through lot into ONE direction, so
    :func:`two_streets` cannot see it. The test is quadfit's s6s
    ``_through_ends``: the street edges split across the bearing by at least
    40 ft and half the lot's depth."""
    # 50 x 120, a street across each end.
    through, bearings = at_gresham((0, 0, "F"), (50, 0, "S"), (50, 120, "F"), (0, 120, "S"))
    assert through_lot(through, bearings)
    # A shallow through lot along a block: 120 wide, streets 45 ft apart.
    shallow, _ = at_gresham((0, 0, "F"), (120, 0, "S"), (120, 45, "F"), (0, 45, "S"))
    assert through_lot(shallow, bearings)

    # One street, rear lot line -- the plain interior lot.
    interior, _ = at_gresham((0, 0, "F"), (50, 0, "S"), (50, 120, "R"), (0, 120, "S"))
    assert not through_lot(interior, bearings)
    # An alley behind is not a street: every code read says so.
    alley, _ = at_gresham((0, 0, "F"), (50, 0, "S"), (50, 120, "A"), (0, 120, "S"))
    assert not through_lot(alley, bearings)
    # A 30 ft jog in one frontage is one street, not two ends (1S2E15BB-02800).
    jog, _ = at_gresham(
        (0, 0, "F"), (40, 0, "F"), (40, 30, "F"), (80, 30, "S"), (80, 150, "R"), (0, 150, "S")
    )
    assert not through_lot(jog, bearings)
    # A corner lot is two directions, not two ends: that is two_streets' question.
    corner, _ = at_gresham((0, 0, "F"), (50, 0, "S"), (50, 120, "R"), (0, 120, "F"))
    assert not through_lot(corner, [GRESHAM_BEARING, GRESHAM_BEARING + 90.0])
    # A lot with no street edge at all (s4 tier D) has no ends.
    assert not through_lot([], bearings)


def test_naming_the_front_makes_the_other_street_a_street_side_and_its_neighbour_a_side() -> None:
    named = name_front(corner_lot(), 0.0)
    south, east, north, west = (e.cls for e in named.edges)
    assert south is EdgeClass.front
    assert west is EdgeClass.street_side
    # East runs with the west street: beside the front, a side line.
    assert east is EdgeClass.side
    # North is opposite the front: still the rear.
    assert north is EdgeClass.rear


def test_the_directors_rear_offers_the_line_beside_the_front_too() -> None:
    # OCMC 17.04.1000 (FOLLOWUPS 222): on a corner lot the director picks
    # the rear line, so the east line -- opposite the side street -- is
    # offered as the rear as well, the north line then a side.
    plain, other = corner_rear_plans(corner_lot(), 0.0, REAR_DIRECTOR)
    assert plain == name_front(corner_lot(), 0.0)
    south, east, north, west = (e.cls for e in other.edges)
    assert (south, west) == (EdgeClass.front, EdgeClass.street_side)
    assert east is EdgeClass.rear
    assert north is EdgeClass.side
    assert rear_beside_front(corner_lot(), 0.0) == other


def test_a_code_that_does_not_hand_the_rear_to_an_official_keeps_one_reading() -> None:
    for rule in (None, "opposite", "owner"):
        assert corner_rear_plans(corner_lot(), 0.0, rule) == (name_front(corner_lot(), 0.0),)


def test_the_worse_rear_is_kept_per_front_and_a_lot_passing_both_is_unchanged() -> None:
    from types import SimpleNamespace

    from flats.ingest.quadfit import _worst_rear
    from flats.score.flags import Colour

    def shot(colour: str, slack: float) -> tuple[object, object]:
        s = SimpleNamespace(
            signed=SimpleNamespace(colour=Colour(colour), triage=SimpleNamespace(value=colour)),
            screening=SimpleNamespace(
                triage=SimpleNamespace(value=colour), parking_band=None, fit_slack_ft=slack
            ),
            envelope=None,
        )
        return s, None

    plans = [(0.0, None, 0.0), (("rear", 0.0), None, 0.0)]
    # Passes with the rear opposite the front, fails with the other: red.
    green, red = shot("green", 4.0), shot("red", -3.0)
    tried, unranked, log = _worst_rear(plans, [green, red], [False, True], [{"a": 1}, {"a": 2}])
    assert tried == [red] and unranked == [True] and log == [{"a": 2}]
    # Passes both: the green stands (the tighter of the two, as the
    # through lot's unnamed end).
    roomy, tight = shot("green", 6.0), shot("green", 2.0)
    tried, _, _ = _worst_rear(plans, [roomy, tight], [False, False], [])
    assert [t[0].signed.colour for t in tried] == [Colour.green]
    # Two fronts the applicant chooses between: one worst per front, both kept.
    four = plans + [(90.0, None, 90.0), (("rear", 90.0), None, 90.0)]
    tried, _, _ = _worst_rear(four, [green, red, roomy, tight], [False] * 4, [])
    assert tried == [red, tight]


# --- the envelope ---------------------------------------------------------------


def test_a_named_front_cuts_the_second_street_at_its_own_setback_and_nothing_twice() -> None:
    lot = shapely.box(0, 0, 50, 100)
    yards = Setbacks(front_ft=10, side_ft=5, rear_ft=10, street_side_ft=5)
    both_fronts = buildable(lot, corner_lot(), yards)
    named = buildable(lot, name_front(corner_lot(), 0.0), yards)
    # Undecided: 10 off both streets, 10 off both interior lines.
    assert both_fronts.area == pytest.approx((50 - 10 - 10) * (100 - 10 - 10))
    # Named: 10 front, 5 street side, 5 side, 10 rear.
    assert named.area == pytest.approx((50 - 5 - 5) * (100 - 10 - 10))
    # A code with no street-side figure takes the front one on that street.
    no_street_side = Setbacks(front_ft=10, side_ft=5, rear_ft=10)
    assert buildable(lot, name_front(corner_lot(), 0.0), no_street_side).area == pytest.approx(
        (50 - 10 - 5) * (100 - 10 - 10)
    )


# --- the driveway off the side street -------------------------------------------


class Rules:
    def __init__(self, **values: object) -> None:
        self.values = values
        self.exempted = ()

    def get(self, name: str, default: object = None) -> object:
        return self.values.get(name, default)


DESIGN = load_catalog().latest("pod56x36")


def test_the_side_street_takes_the_driveway_where_the_code_lets_it() -> None:
    for value in ("any", "side", "lowest_class"):
        rules = Rules(corner_access_street=value)
        assert side_street_fed(rules, None, True)  # type: ignore[arg-type]
        across = court_across(DESIGN, rules, corner=True)  # type: ignore[arg-type]
        assert across.lane_ft == 0.0
        assert "corner_access_street" in across.from_code
    # Not on a lot with one street.
    assert court_across(DESIGN, Rules(corner_access_street="any")).lane_ft > 0  # type: ignore[arg-type]


def test_a_code_asking_for_the_lowest_class_street_takes_the_side_street() -> None:
    # Nothing measures a street's functional class. Steph 2026-10-02: the
    # building faces the busier street, so the lower class one is the side
    # street -- the court is reached off it, and no lane runs down the flank.
    rules = Rules(corner_access_street="lowest_class")
    assert side_street_fed(rules, None, True)  # type: ignore[arg-type]
    assert court_across(DESIGN, rules, corner=True).lane_ft == 0.0  # type: ignore[arg-type]
    # One street only: there is no other street to take.
    assert court_across(DESIGN, rules).lane_ft > 0  # type: ignore[arg-type]
    # A code nobody read for it keeps the lane.
    assert court_across(DESIGN, Rules(), corner=True).lane_ft > 0  # type: ignore[arg-type]


def test_the_alley_answer_comes_before_the_side_street() -> None:
    rules = Rules(corner_access_street="any", parking_alley_access_required=True)
    alley = Alley(20.0)
    assert not side_street_fed(rules, alley, True)  # type: ignore[arg-type]
    across = court_across(DESIGN, rules, alley, corner=True)  # type: ignore[arg-type]
    assert across.lane_ft == 0.0
    assert "parking_alley_access_required" in across.from_code
    assert "corner_access_street" not in across.from_code


def test_the_rule_is_read_as_the_code_states_it() -> None:
    assert front_lot_line_rule(Rules(front_lot_line_corner="shortest")) == "shortest"  # type: ignore[arg-type]
    assert front_lot_line_rule(Rules()) is None  # type: ignore[arg-type]
