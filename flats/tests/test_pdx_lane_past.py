"""East Corridor's one lawful plan on one street: the court wholly behind the
building, a straight driveway past its side (FOLLOWUPS 383;
:mod:`flats.ingest.pdx_lane_past`).

PCC 33.521.290.C.1 bars parking between the building and any street; C.3.b
(``33.521.txt#L332-L336``) allows a straight driveway there to parking that is
allowed. The contracts:

* a frontage that bends is one line: a court square behind the building is not
  beside it from a short piece turned off the rest, a court beside or in front
  of the building still is, and Gateway is read from every piece as before;
* every plan the search yields clears the district's own reading, its way in
  one straight lane or drive over the lot's own ground;
* a court squarely behind a building whose street runs at an angle to it is
  held and not failed, and never passed;
* Gateway, and a lot with another way in, are not searched;
* a street whose driveway spacing nobody read does not end the search, and the
  plan is held on it; one read as blocked ends it;
* only a RED on where the plan stands is looked at, and only a plan failing
  nothing on either reading replaces it; one within the light rail band is
  held, never passed.
"""

from __future__ import annotations

import dataclasses

import pytest

shapely = pytest.importorskip("shapely")
from shapely.geometry import LineString, Polygon, box  # noqa: E402

from flats.geom import driveway_spacing as ds  # noqa: E402
from flats.geom import pdx_plan_parking as pp  # noqa: E402
from flats.geom.edges import EdgeClass  # noqa: E402
from flats.ingest import pdx_behind as pb  # noqa: E402
from flats.ingest import pdx_lane_past as lane_past  # noqa: E402
from flats.ingest import quadfit as q  # noqa: E402
from flats.ingest import side_drive  # noqa: E402
from flats.score import flags as flag_plan  # noqa: E402
from flats.score.flags import Colour  # noqa: E402
from flats.score.screen import FRONT_MAX, PDX_PLAN_VEHICLE_AREA, Triage  # noqa: E402
from flats.tests.test_kept_plan import _over_the_cap  # noqa: E402
from flats.tests.test_quadfit_bridge import corpus  # noqa: E402,F401  (fixture)

pytestmark = pytest.mark.unit

FAR_RAIL = LineString([(-50000, 50000), (50000, 50000)])
#: 80 ft of street, then 14 ft of it turned 30 degrees off.
BENT = ((0.0, 0.0, 80.0, 0.0), (80.0, 0.0, 92.0, -7.0))
LOT = box(0, -7, 92, 160)
BUILDING = box(5, 20, 35, 96)
BEHIND = box(5, 100, 80, 145)
LANE = box(66, -2, 78, 100)
NO_WAY = dict(alley=False, private_road=False)


# --- a frontage that bends --------------------------------------------------


def test_a_bent_frontage_is_read_whole() -> None:
    assert pp.whole_frontage(BENT) == (0.0, 0.0, 92.0, -7.0)
    assert pp.whole_frontage(tuple(reversed(BENT))) in ((0.0, 0.0, 92.0, -7.0), (92.0, -7.0, 0.0, 0.0))
    assert pp.whole_frontage((*BENT, (0.0, 160.0, 92.0, 160.0))) is None
    assert pp.whole_frontage(()) is None


def test_a_court_behind_is_not_beside_from_a_short_piece() -> None:
    assert pp.beside_between(BUILDING, BEHIND, BENT)  # from the 14 ft piece
    parts = [("court", BEHIND)]
    assert pp.barred(pp.EAST_CORRIDOR, BUILDING, parts, BENT, **NO_WAY) == []
    assert pp.misses(pp.EAST_CORRIDOR, LOT, BUILDING, parts, BENT, rail=FAR_RAIL) == []
    # Gateway is read from every piece, as before.
    assert pp.barred(pp.GATEWAY, BUILDING, parts, BENT, **NO_WAY)
    assert pp.misses(pp.GATEWAY, LOT, BUILDING, parts, BENT, rail=FAR_RAIL)


@pytest.mark.parametrize("court", [
    box(40, 30, 90, 80),  # beside
    box(40, 70, 90, 120),  # half behind
    box(5, 2, 80, 18),  # in front
])
def test_a_court_beside_or_in_front_is_still_barred(court) -> None:
    parts = [("court", court)]
    assert pp.barred(pp.EAST_CORRIDOR, BUILDING, parts, BENT, **NO_WAY)
    assert pp.misses(pp.EAST_CORRIDOR, LOT, BUILDING, parts, BENT, rail=FAR_RAIL)


def test_a_bent_lane_is_still_barred() -> None:
    bent = box(66, -2, 78, 60).union(box(50, 48, 78, 60)).union(box(50, 48, 62, 100))
    parts = [("court", BEHIND), ("lane", bent)]
    assert pp.barred(pp.EAST_CORRIDOR, BUILDING, parts, BENT, **NO_WAY)
    straight = [("court", BEHIND), ("lane", LANE)]
    assert pp.barred(pp.EAST_CORRIDOR, BUILDING, straight, BENT, **NO_WAY) == []
    assert pp.barred(pp.GATEWAY, BUILDING, straight, BENT, **NO_WAY)


def _turned(*shapes, deg=20.0):
    from shapely import affinity

    return [affinity.rotate(g, deg, origin=(40.0, 60.0)) for g in shapes]


def test_a_court_squarely_behind_on_an_angled_street_is_held_not_failed() -> None:
    street = ((0.0, 0.0, 80.0, 0.0),)
    building, behind, beside = _turned(box(15, 30, 65, 60), box(5, 64, 75, 110), box(67, 30, 100, 75))
    assert pp.beside_between(building, behind, street)
    assert pp.parted(building, behind, street)
    assert pp.barred(pp.EAST_CORRIDOR, building, [("court", behind)], street, **NO_WAY) == []
    [why] = pp.misses(pp.EAST_CORRIDOR, LOT, building, [("court", behind)], street, rail=FAR_RAIL)
    assert "squarely behind" in why
    # Beside it is beside, however the building stands, and past the end of a
    # short street too; Gateway holds nothing back.
    for lines in (street, ((20.0, 0.0, 50.0, 0.0),)):
        assert not pp.parted(building, beside, lines)
        assert pp.barred(pp.EAST_CORRIDOR, building, [("court", beside)], lines, **NO_WAY)
    assert pp.barred(pp.GATEWAY, building, [("court", behind)], street, **NO_WAY)
    # A street running on past the line of the rear wall is not parted from it.
    assert not pp.parted(building, behind, ((-400.0, 0.0, 80.0, 0.0),))


# --- the plans --------------------------------------------------------------


@pytest.fixture
def one_street(corpus, monkeypatch):  # noqa: F811
    """A lot 140 x 200 ft on one street, its plan's court not wholly behind."""
    monkeypatch.setattr(pp, "max_lines", lambda file=None: FAR_RAIL)
    s = _over_the_cap(corpus)
    lines = [(e.x1, e.y1, e.x2, e.y2) for e in s.lot.edges.of_class(EdgeClass.front)]
    lot = dataclasses.replace(
        s.lot, plan_parking=pp.EAST_CORRIDOR, driveway_spacing_at=tuple(((ln,), ds.CLEAR, ()) for ln in lines),
    )
    return dataclasses.replace(s, lot=lot, screened_on=None)


def test_every_plan_clears_the_rule_with_one_straight_way_in(one_street) -> None:
    s, lines = one_street, pb.street_lines(one_street, one_street.lot)
    seen = set()
    for n, (at, drawn, clear) in enumerate(lane_past.plans(s, s.lot, None, q._LANE_PAST)):
        assert clear
        building, court = Polygon(drawn["building"]), Polygon(drawn["court"])
        assert not pp.beside_between(building, court, lines)
        way = Polygon(drawn.get("lane") or drawn[side_drive.KEY])
        assert way.intersection(building).area < 0.5
        parts = [("court", court), ("lane", way), *(("drive", d) for d in q._front_drives(at, s.lot, drawn))]
        if drawn.get("lane"):
            assert pp.straight_enough(pp.connection(parts), court, lines)
            assert pp.barred(pp.EAST_CORRIDOR, building, parts, lines, **NO_WAY) == []
        for part in (building, court, way):
            assert s.lot.lot_geom.buffer(1.1).covers(part)
        seen.add("lane" if drawn.get("lane") else "drive")
        if n >= 30:
            break
    assert "lane" in seen


def test_a_plan_within_the_light_rail_band_is_not_clear(one_street, monkeypatch) -> None:
    e = one_street.lot.edges.of_class(EdgeClass.front)[0]
    monkeypatch.setattr(pp, "max_lines", lambda file=None: LineString([(e.x1, e.y1), (e.x2, e.y2)]))
    _, _, clear = next(lane_past.plans(one_street, one_street.lot, None, q._LANE_PAST))
    assert not clear


def test_another_way_in_is_not_this_searchs(one_street) -> None:
    s = one_street
    assert lane_past.frontage(s) is not None
    road = dataclasses.replace(s, lot=dataclasses.replace(s.lot, access=((0.0, 0.0, 9.0, 9.0),)))
    assert lane_past.frontage(road) is None
    assert next(lane_past.plans(road, road.lot, None, q._LANE_PAST), None) is None


def _spaced(s, answer, needs):
    at = tuple((lines, answer, needs) for lines, *_ in s.lot.driveway_spacing_at)
    return dataclasses.replace(s, lot=dataclasses.replace(s.lot, driveway_spacing_at=at))


def test_a_street_whose_spacing_nobody_read_is_searched_and_held(one_street) -> None:
    s = _spaced(one_street, ds.UNREAD, None)
    at, drawn, _ = next(lane_past.plans(s, s.lot, None, q._LANE_PAST))
    # The end of the chain proves no way in on it: held, never passed.
    assert not (side_drive.lane_proved(at, drawn) if drawn.get("lane") else side_drive.proved(at, drawn))
    blocked = _spaced(one_street, ds.BLOCKED, ())
    assert next(lane_past.plans(blocked, blocked.lot, None, q._LANE_PAST), None) is None


def test_the_steps_room_is_kept_off_the_lane_and_the_front_yard(one_street) -> None:
    s, env = one_street, one_street.envelope.geom
    lines = shapely.union_all([LineString([ln[:2], ln[2:]]) for ln in pb.street_lines(s, s.lot)])
    laned = 0
    for n, (_, drawn, _) in enumerate(lane_past.plans(s, s.lot, None, q._LANE_PAST, 5.0, 3.0)):
        building = Polygon(drawn["building"])
        assert building.distance(lines) >= env.distance(lines) + 3.0 - 0.3
        if drawn.get("lane"):
            laned += 1
            assert Polygon(drawn["lane"]).distance(building) >= 5.0 - 0.2
        if n >= 30:
            break
    assert laned


def test_what_the_steps_ask_is_read_off_the_drawing() -> None:
    hits = [{"hits": "lane", "run_ft": 4.2, "by_ft": 3.0}, {"hits": "yard", "run_ft": 6.0, "by_ft": 1.1}]
    assert lane_past.steps_want({"stair_room": {"hits": hits}}) == (4.5, 1.5)
    assert lane_past.steps_want({"stair_room": {"hits": []}}) == lane_past.steps_want(None) == (0.0, 0.0)


# --- which answers are searched, and what replaces them ---------------------


def _red(s, *checks):
    binds = tuple(flag_plan.Bind(c, 1.0, 0.0, -1.0) for c in checks)
    v = dataclasses.replace(s.signed, triage=Triage.red, binds=binds, reasons=checks, flags=())
    return dataclasses.replace(s, signed=v, screening=v)


def _clean(s, *codes):
    flags = tuple(flag_plan.Flag(c, flag_plan.LOT, pb.REASON, source="x") for c in codes)
    v = dataclasses.replace(
        s.signed, triage=Triage.yellow if codes else Triage.green, binds=(), flags=flags,
        reasons=(pb.REASON,) if codes else (),
    )
    court = [[x + 1.0, y] for x, y in s.drawing["court"]]
    return dataclasses.replace(s, signed=v, screening=v, drawing={**s.drawing, "court": court})


def test_only_a_red_on_where_the_plan_stands_is_searched(one_street) -> None:
    held = _red(one_street, PDX_PLAN_VEHICLE_AREA)
    assert lane_past.may_open(held)
    assert lane_past.may_open(_red(one_street, PDX_PLAN_VEHICLE_AREA, "fire_access_ft", FRONT_MAX))
    assert not lane_past.may_open(_red(one_street, "fire_access_ft"))
    assert not lane_past.may_open(_red(one_street, PDX_PLAN_VEHICLE_AREA, "height_ft"))
    assert not lane_past.may_open(_clean(one_street))
    gateway = dataclasses.replace(held.lot, plan_parking=pp.GATEWAY)
    assert not lane_past.may_open(dataclasses.replace(held, lot=gateway))
    assert not lane_past.may_open(dataclasses.replace(held, drawing=None))


def _place(first, alt, stand=True):
    def again(design):
        searched = pb._PASS.get()
        assert searched.one_street
        if stand:
            searched.stood[pb._key(alt.drawing)] = None
        return alt

    return pb.placed(first, again=again, cap=lambda x: x, worse=lambda a, b: a)


def test_red_stays_unless_the_plan_stood_fails_nothing(one_street) -> None:
    first = _red(one_street, PDX_PLAN_VEHICLE_AREA)
    got = _place(first, _clean(one_street))
    assert got.signed.colour is Colour.green and got.foundation[pb.KEY]["state"] == "moved"
    # Something unread is a YELLOW: the light rail band's hold.
    got = _place(first, _clean(one_street, pb.FLAG))
    assert got.signed.colour is Colour.yellow
    for alt in (_red(one_street, PDX_PLAN_VEHICLE_AREA), _red(one_street, "fire_access_ft")):
        assert _place(first, alt) is first
    # A plan the search did not stand is not its answer.
    assert _place(first, _clean(one_street), stand=False) is first
    half = dataclasses.replace(_clean(one_street), screening=first.screening)
    assert _place(first, half) is first


def test_a_yellow_on_an_angled_street_is_searched_and_takes_only_a_green(one_street, monkeypatch) -> None:
    first = _clean(one_street, pb.FLAG)
    monkeypatch.setattr(lane_past, "beside", lambda s: True)
    assert _place(first, _clean(one_street)).signed.colour is Colour.green
    assert _place(first, _clean(one_street, pb.FLAG)) is first


def test_the_red_says_what_the_plan_does_not_that_none_can(one_street) -> None:
    s = one_street
    drawn = {**s.drawing, "lane": None}
    beside = Polygon(drawn["building"]).buffer(0)
    x0, y0, x1, y1 = beside.bounds
    drawn["court"] = [[x1 + 2, y0], [x1 + 42, y0], [x1 + 42, y1], [x1 + 2, y1], [x1 + 2, y0]]
    s = dataclasses.replace(_clean(s), drawing=drawn)
    for district, says in ((pp.EAST_CORRIDOR, "the plan drawn is not one"), (pp.GATEWAY, "every placement is barred")):
        lot = dataclasses.replace(s.lot, plan_parking=district)
        got = q.plan_parking_checked(dataclasses.replace(s, lot=lot), lot)
        bind = next(b for b in got.signed.binds if b.check == PDX_PLAN_VEHICLE_AREA)
        assert says in bind.source, district
