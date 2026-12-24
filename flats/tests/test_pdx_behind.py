"""The court stood behind the building from every street, Gateway and East
Corridor (FOLLOWUPS 312; :mod:`flats.ingest.pdx_behind`).

PCC 33.521.290.C.1 and 33.526.340.C.1 bar parking between the building and
any street, and a court BESIDE the building is between it and that street
(rulings.yaml ``2026-12-05-gateway-side-drive-is-between``,
``2026-12-06-east-corridor-hollywood-same-as-gateway``). The contracts:

* every placement looked at stands on the buildable ground, its court past
  the building's far face from every street;
* East Corridor's way in is one straight drive, proven, and drawn; Gateway
  grants no drive between, so a Gateway corner with no alley finds nothing;
* a street of no class read finds nothing: the lot keeps its YELLOW;
* the ground the DRAWN plan leaves, its long drive with it, meets the
  zone's landscaping, open space and paving cap;
* only a YELLOW held on this hold is searched, and only a plan passing
  every check, asking nothing the first did not, replaces it;
* nothing is read outside the search's own pass.
"""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

shapely = pytest.importorskip("shapely")
from shapely.geometry import LineString, Polygon, box  # noqa: E402

from flats.geom import driveway_spacing as ds  # noqa: E402
from flats.geom import pdx_plan_parking as districts  # noqa: E402
from flats.geom.edges import EdgeClass, LotEdges, Tier  # noqa: E402
from flats.ingest import foundation_cap as fc  # noqa: E402
from flats.ingest import pdx_behind as pb  # noqa: E402
from flats.ingest import side_drive  # noqa: E402
from flats.score import flags as flag_plan  # noqa: E402
from flats.score.flags import Colour  # noqa: E402
from flats.score.screen import Triage  # noqa: E402
from flats.tests.test_court_end import _box, _edge, _rules_with  # noqa: E402
from flats.tests.test_plan_on_lot import _green  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.unit

FAR_RAIL = LineString([(-5000, 5000), (5000, 5000)])
#: A corner lot, the front street south, the side street west.
SIDE = 170.0
LOT = box(0, 0, SIDE, SIDE)
LINES = ((0.0, 0.0, SIDE, 0.0), (0.0, SIDE, 0.0, 0.0))
#: The usual plan: the court straight behind the building, beside it from the
#: side street.
BUILDING = box(12, 12, 92, 37)
COURT = box(12, 42, 92, 87)


@pytest.fixture(autouse=True)
def _far_from_rail(monkeypatch):
    monkeypatch.setattr(districts, "max_lines", lambda file=None: FAR_RAIL)


def _edges(front_rank=1, side_rank=0) -> LotEdges:
    def ranked(e, rank):
        return dataclasses.replace(e, street_rank=rank)

    return LotEdges(Tier.clean, (
        ranked(_edge(0, 0, SIDE, 0, EdgeClass.front), front_rank),
        _edge(SIDE, 0, SIDE, SIDE, EdgeClass.side),
        _edge(SIDE, SIDE, 0, SIDE, EdgeClass.rear),
        ranked(_edge(0, SIDE, 0, 0, EdgeClass.street_side), side_rank),
    ), (90.0, 180.0), SIDE, 1.0)


@pytest.fixture
def plan(corpus, policies):  # noqa: F811
    def make(*, district=districts.EAST_CORRIDOR, edges=None, envelope=None, side=SIDE, **rules):
        _, s = _green(corpus, policies)
        here = dataclasses.replace(
            s.lot,
            facts=dataclasses.replace(s.lot.facts, corner=True, alley_at_rear=False, lot_sqft=LOT.area),
            edges=edges or _edges(), lot_geom=LOT, carve=None, steep=None,
            # The city spaces drives: every street read clear here.
            driveway_spacing_at=tuple(((ln,), ds.CLEAR, ()) for ln in LINES),
        )
        env = dataclasses.replace(s.envelope, geom=envelope or box(10, 10, SIDE - 5, SIDE - 5))
        asked = {"corner_access_street": "lowest_class", **rules}
        s = dataclasses.replace(
            s, rules=_rules_with(s, **asked), lot=here, envelope=env, street_edges=None,
            drawing={"fits": True, "building": _box(BUILDING), "court": _box(COURT)},
        )
        return s, SimpleNamespace(access=(), plan_parking=district, lot_geom=LOT)

    return make


def _parts(drawn):
    out = [("court", Polygon(drawn["court"]))]
    if drawn.get(side_drive.KEY):
        out.append(("drive", Polygon(drawn[side_drive.KEY])))
    return out


# --- the placements -------------------------------------------------------


def test_the_usual_plan_misses_and_every_placement_looked_at_stands_behind(plan) -> None:
    s, lot = plan()
    assert districts.misses(lot.plan_parking, LOT, BUILDING, [("court", COURT)], LINES)
    found = pb.candidates(s, lot)
    assert found
    ground = s.envelope.geom.buffer(0.2)
    for place in found[:: max(1, len(found) // 50)]:
        building, court = place.shapes()
        assert ground.covers(building) and ground.covers(court)
        assert building.intersection(court).area < 1.0
        assert districts.misses(lot.plan_parking, LOT, building, [("court", court)], LINES) == []
        # The court's depth is read off the axis that parts it from the
        # building: it must be the one the court was laid out along.
        _, c, b = side_drive._frame(Polygon(_box(court)), Polygon(_box(building)))
        gap = max(c.bounds[1] - b.bounds[3], b.bounds[1] - c.bounds[3])
        side = max(c.bounds[0] - b.bounds[2], b.bounds[0] - c.bounds[2])
        assert gap > side + 0.5
        assert (round(c.bounds[2] - c.bounds[0]), round(c.bounds[3] - c.bounds[1])) in {
            (round(along), round(deep)) for along, deep, _ in pb._courts(s, False)
        }


def test_east_corridors_plan_has_one_straight_drive_proven_and_clear(plan) -> None:
    s, lot = plan()
    at, drawn, drives, _ = next(pb.plans(s, lot))
    assert drawn["fits"] and drawn["lane"] is None and len(drives) == 1
    drive = Polygon(drawn[side_drive.KEY])
    # The lower-classed street is the west one: the drive reaches it alone.
    assert drive.distance(LineString([(0, 0), (0, SIDE)])) < 0.1
    assert drive.distance(LineString([(0, 0), (SIDE, 0)])) > 20.0
    building = Polygon(drawn["building"])
    assert drive.intersection(building).area < 1.0
    assert districts.misses(lot.plan_parking, LOT, building, _parts(drawn), LINES) == []
    assert at.drawing == drawn


def test_gateway_grants_no_drive_between(plan) -> None:
    """33.526.340.C.1.c allows a driveway only to parking inside the building."""
    s, lot = plan(district=districts.GATEWAY)
    assert pb.candidates(s, lot)
    assert next(pb.plans(s, lot), None) is None


def test_a_quieter_front_feeds_the_court_and_no_lane_is_drawn(plan) -> None:
    """The lower-classed street is the front: outside the search the screen
    reads a lane down the building's flank; in it the court turns its end to
    the front and one straight drive reaches it there."""
    s, lot = plan(edges=_edges(0, 1))
    at, drawn, _, _ = next(pb.plans(s, lot))
    drive = Polygon(drawn[side_drive.KEY])
    assert drive.distance(LineString([(0, 0), (SIDE, 0)])) < 0.1
    assert drive.distance(LineString([(0, 0), (0, SIDE)])) > 20.0
    assert districts.misses(lot.plan_parking, LOT, Polygon(drawn["building"]), _parts(drawn), LINES) == []
    code, front = object(), object()
    assert pb.access(code, front) is front
    with pb.behind_pass():
        assert pb.access(code, front) is code


def test_an_alley_feeds_the_row_against_it_and_no_street_is_crossed(plan, monkeypatch) -> None:
    """Gateway too: the car comes in off the rear alley, so nothing crosses a
    yard to a street."""
    from flats.ingest import quadfit

    s, lot = plan(district=districts.GATEWAY, envelope=box(10, 10, SIDE - 5, SIDE))
    here = dataclasses.replace(s.lot, facts=dataclasses.replace(s.lot.facts, alley_at_rear=True))
    s = dataclasses.replace(s, lot=here)
    monkeypatch.setattr(pb, "_courts", lambda s, alley: [(36.0, 28.0, ())])
    monkeypatch.setattr(quadfit, "alley_stretch", lambda *a, **k: object())
    monkeypatch.setattr(quadfit, "court_off_stretch",
                        lambda at, drawn: Polygon(drawn["court"]).bounds[3] < SIDE - 1.0)
    got = list(pb.plans(s, lot))
    assert got
    for _, drawn, drives, _ in got:
        assert drives == () and side_drive.KEY not in drawn and drawn["lane"] is None
        court, building = Polygon(drawn["court"]), Polygon(drawn["building"])
        assert court.bounds[3] > SIDE - 1.0
        assert districts.misses(districts.GATEWAY, LOT, building, [("court", court)], LINES) == []


@pytest.mark.parametrize("ranks", [(None, 0), (1, None), (None, None)])
def test_a_street_of_no_class_read_finds_nothing(plan, ranks) -> None:
    s, lot = plan(edges=_edges(*ranks))
    assert next(pb.plans(s, lot), None) is None


def test_ground_too_small_for_the_two_apart_finds_nothing(plan) -> None:
    s, lot = plan(envelope=box(10, 10, 100, 95))
    assert pb.candidates(s, lot) == []


def test_a_private_road_a_car_may_use_is_a_street_too(plan) -> None:
    s, lot = plan()
    lot.access = ((SIDE, 0.0, SIDE, SIDE),)
    assert len(pb.street_lines(s, lot)) == 3
    # Past the building's end from the west is before its face from the east.
    assert pb.candidates(s, lot) == []


def test_most_of_a_long_list_is_the_best_of_it() -> None:
    assert pb._spread(list(range(9)), 10) == list(range(9))
    got = pb._spread(list(range(1000)), 100)
    assert len(got) == 100 and got[:50] == list(range(50)) and got[-1] == 999
    assert got == sorted(set(got))


# --- the ground the drawn plan leaves -------------------------------------


@pytest.mark.parametrize("field, enough, short", [
    ("min_landscaped_pct", 70.0, 85.0),
    ("open_space_min_pct", 70.0, 85.0),
    ("max_impervious_pct", 30.0, 15.0),
])
def test_the_drawn_paving_is_charged_whole(plan, field, enough, short) -> None:
    building, vehicles = box(0, 0, 80, 25), box(0, 25, 80, 70)  # 5,600 of 28,900 sq ft: 19.4 percent
    s, _ = plan(**{field: enough})
    assert pb.ground_left(s, building, vehicles)
    s, _ = plan(**{field: short})
    assert not pb.ground_left(s, building, vehicles)


def test_a_standard_that_is_no_number_is_not_kept(plan) -> None:
    s, _ = plan(min_landscaped_pct="see the table")
    assert not pb.ground_left(s, box(0, 0, 1, 1), box(1, 1, 2, 2))


# --- which answers are searched, and what replaces them ----------------------


def _held(s, *codes):
    flags = tuple(flag_plan.Flag(c, flag_plan.LOT, pb.REASON, source="x") for c in codes)
    v = dataclasses.replace(s.signed, triage=Triage.yellow, flags=(*s.signed.flags, *flags),
                            reasons=(*s.signed.reasons, pb.REASON))
    return dataclasses.replace(s, signed=v, screening=v)


@pytest.fixture
def green(plan):
    s, lot = plan()
    clean = dataclasses.replace(s.signed, triage=Triage.green, binds=(), flags=(), reasons=())
    here = dataclasses.replace(s.lot, plan_parking=districts.EAST_CORRIDOR)
    return dataclasses.replace(s, lot=here, screened_on=None, signed=clean, screening=clean)


def test_only_a_yellow_on_this_hold_is_searched(green) -> None:
    held = _held(green, pb.FLAG)
    assert pb.may_open(held)
    assert pb.may_open(_held(held, fc.NEAR_FLAG))  # its doors move with the plan
    assert not pb.may_open(green)
    assert not pb.may_open(_held(held, "MEASURE-COURT-TURNS"))
    assert not pb.may_open(_held(green, "MEASURE-COURT-TURNS"))
    red = dataclasses.replace(held.signed, triage=Triage.red)
    assert not pb.may_open(dataclasses.replace(held, signed=red))
    bound = dataclasses.replace(held.signed, binds=(flag_plan.Bind("fit_ft", 1.0, 0.5, 0.5),))
    assert not pb.may_open(dataclasses.replace(held, signed=bound))
    elsewhere = dataclasses.replace(held.lot, plan_parking="")
    assert not pb.may_open(dataclasses.replace(held, lot=elsewhere))
    assert not pb.may_open(dataclasses.replace(held, drawing=None))


def _finding(answer, drives=("drive",)):
    """``again`` that stands ``answer``, as the search in it would."""
    def again(design):
        pb._PASS.get().stood[pb._key(answer.drawing)] = drives
        return answer
    return again


def _place(first, again):
    return pb.placed(first, again=again, cap=lambda x: x, worse=lambda a, b: a)


def test_a_plan_passing_every_check_replaces_the_yellow(green) -> None:
    first = _held(green, pb.FLAG)
    there = dataclasses.replace(green, drawing={
        "fits": True, "building": _box(box(10, 10, 90, 35)), "court": _box(box(90, 40, 160, 85)),
        side_drive.KEY: [[90, 60], [0, 60], [0, 70], [90, 70]]})
    out = _place(first, _finding(there))
    assert out.signed.colour is Colour.green and out.drawing == there.drawing
    facts = out.foundation[pb.KEY]
    assert facts["state"] == "moved" and facts["way_in"] == "drive"
    assert facts["first_building"] == first.drawing["building"]
    # Nothing short of it: still held, a new hold, a new reason, a failure.
    red = dataclasses.replace(there.signed, triage=Triage.red)
    new = dataclasses.replace(there.signed, reasons=("STANDARD_NOT_ENCODED",))
    for alt in (_held(there, pb.FLAG), _held(there, "MEASURE-COURT-TURNS"),
                dataclasses.replace(there, signed=red), dataclasses.replace(there, screening=red),
                dataclasses.replace(there, signed=new)):
        assert _place(first, _finding(alt)) is first
    # A green the search did not stand is not its plan.
    assert _place(first, lambda design: there) is first


def test_a_reason_the_first_answer_carried_may_stay(green) -> None:
    """A count the lot must build to (a caution that stops no GREEN) is asked
    of the lot, not of the plan."""
    def with_reason(s):
        v = dataclasses.replace(s.signed, reasons=("CLOSER_LOOK_MIN_DENSITY", *s.signed.reasons))
        return dataclasses.replace(s, signed=v, screening=v)

    there = with_reason(dataclasses.replace(green, drawing={**green.drawing, "court": _box(box(95, 40, 160, 85))}))
    assert _place(with_reason(_held(green, pb.FLAG)), _finding(there)).signed.colour is Colour.green
    first = _held(green, pb.FLAG)
    assert _place(first, _finding(there)) is first


def test_nothing_is_read_outside_the_search(green) -> None:
    def boom(*a, **k):
        raise AssertionError("screened again")

    assert pb.placed(green, again=boom, cap=boom, worse=boom) is green
    assert pb.checked(green, None, None, object(), reads=None, rules=None, policy=None, relief=None, step_deg=1.0, roads=None) is green
    assert pb.drives_of(green.drawing) is None
    with pb.behind_pass() as searched:
        assert pb.drives_of(green.drawing) is None
        searched.stood[pb._key(green.drawing)] = ()
        assert pb.drives_of(green.drawing) == ()
    assert pb.drives_of(green.drawing) is None
