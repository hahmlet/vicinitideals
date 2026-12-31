"""Gateway and East Corridor parking, measured on the drawn plan
(FACT-PDX-PLAN-DISTRICT-UNMEASURED; pdx-plan-measures 2026-12-05).

The plan-district trace held Gateway and East Corridor lots for one rule
each, where vehicle areas may stand (PCC 33.526.340.C,
``or/multnomah/portland/33.526.txt#L714-L726``; 33.521.290.C,
``or/multnomah/portland/33.521.txt#L302-L308,L313-L338``). The contracts:

* a lot at least 90 percent inside the two outlines is read in the one that
  holds more of it; any other lot is not read, and keeps the hold;
* the bridge answers the hold False on a lot it reads, and only there;
* a drawn court, lane or drive between the building and any street line, or
  within 250 ft of a MAX centreline (100 ft from the street edge, read from
  the centreline past the widest a street may be), is a miss; East Corridor
  asks the light rail band only of a lot within 150 ft of a centreline (the
  sites that may front one), Gateway of every lot;
* a miss is MEASURE-PDX-PLAN-PARKING with FACT_UNOBSERVED: GREEN goes
  YELLOW, YELLOW and RED keep their colour and carry the flag; a GREEN with
  nothing drawn is held; a clear plan is untouched.
"""

from __future__ import annotations

import dataclasses
import json

import pytest

shapely = pytest.importorskip("shapely")
from shapely.geometry import LineString, box  # noqa: E402

from flats.geom import pdx_plan_parking as pp  # noqa: E402
from flats.ingest import quadfit  # noqa: E402
from flats.ingest.quadfit import PLAN_PARKING, lot_from_row, plan_parking_checked, screen_lot  # noqa: E402
from flats.rules.loader import AREAS_ROOT  # noqa: E402
from flats.score.screen import FACT_UNOBSERVED, Triage  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    pod,
    policies,  # noqa: F401  (fixture)
)
from flats.tests.test_split_zone import big_row  # noqa: E402
from flats.tests.test_shown_green_gates import held_on_its_own, triage_only_yellow  # noqa: E402

pytestmark = pytest.mark.unit

#: Two districts side by side: Gateway west of x = 1000, East Corridor east.
OUTLINES = {pp.GATEWAY: box(0, 0, 1000, 1000), pp.EAST_CORRIDOR: box(1000, 0, 2000, 1000)}


# --- which lots are read ---------------------------------------------------


@pytest.mark.parametrize(
    "lot, want",
    [
        (box(100, 100, 160, 200), pp.GATEWAY),
        (box(1100, 100, 1160, 200), pp.EAST_CORRIDOR),
        # Across the line between them: wholly inside the two, the larger.
        (box(960, 100, 1060, 200), pp.EAST_CORRIDOR),
        # 95 percent inside: read.
        (box(-3, 100, 57, 200), pp.GATEWAY),
        # Half outside both (ground in another district, or none): not read.
        (box(-50, 100, 50, 200), ""),
        (box(5000, 5000, 5060, 5100), ""),
    ],
)
def test_a_lot_is_read_in_the_district_holding_nearly_all_of_it(lot, want) -> None:
    assert pp.district_of(lot, OUTLINES) == want


def test_a_lot_with_no_shape_is_not_read() -> None:
    assert pp.district_of(None, OUTLINES) == ""
    assert pp.district_of(box(0, 0, 0, 0), OUTLINES) == ""


def test_the_bridge_answers_the_hold_only_on_a_lot_it_reads(monkeypatch) -> None:
    monkeypatch.setattr(pp, "outlines", lambda file=pp.DISTRICTS: OUTLINES)
    observed = {pp.FACT: True}
    assert quadfit._plan_parking(pp.SERVES, observed, box(100, 100, 160, 200)) == pp.GATEWAY
    assert observed[pp.FACT] is False
    # Not held: measured all the same, the fact left as it was.
    observed = {}
    assert quadfit._plan_parking(pp.SERVES, observed, box(1100, 100, 1160, 200)) == pp.EAST_CORRIDOR
    assert pp.FACT not in observed
    # Outside the districts, or not Portland: the hold stands.
    observed = {pp.FACT: True}
    assert quadfit._plan_parking(pp.SERVES, observed, box(-50, 100, 50, 200)) == ""
    assert observed[pp.FACT] is True
    assert quadfit._plan_parking("or/multnomah/gresham", observed, box(100, 100, 160, 200)) == ""
    assert observed[pp.FACT] is True


# --- the measure -------------------------------------------------------------

#: A 60 x 200 ft lot fronting a street on its south line (y = 0).
LOT = box(0, 0, 60, 200)
FRONT = ((0.0, 0.0, 60.0, 0.0),)
BUILDING = box(5, 20, 30, 100)
COURT_BEHIND = box(5, 110, 55, 190)
LANE_BESIDE = box(40, 0, 52, 110)
FAR_RAIL = LineString([(-5000, 5000), (5000, 5000)])


def test_a_court_behind_and_a_lane_beside_the_building_far_from_rail_are_clear() -> None:
    """East Corridor only since Steph 2026-12-05: in Gateway a lane past the
    building's side is between it and the street
    (``2026-12-05-gateway-side-drive-is-between``); East Corridor's C.3.b
    takes a straight lane (flats/tests/test_rulings_1205_a.py)."""
    parts = [("court", COURT_BEHIND), ("lane", LANE_BESIDE)]
    assert pp.misses(pp.EAST_CORRIDOR, LOT, BUILDING, parts, FRONT, rail=FAR_RAIL) == []
    assert pp.misses(pp.GATEWAY, LOT, BUILDING, [("court", COURT_BEHIND)], FRONT, rail=FAR_RAIL) == []


def test_a_court_or_lane_in_front_of_the_building_is_between_it_and_the_street() -> None:
    court = box(5, 2, 30, 18)
    got = pp.misses(pp.GATEWAY, LOT, BUILDING, [("court", court)], FRONT, rail=FAR_RAIL)
    assert got == ["the court stands between the building and a street"]
    lane = box(10, 0, 22, 20)
    got = pp.misses(pp.EAST_CORRIDOR, LOT, BUILDING, [("lane", lane)], FRONT, rail=FAR_RAIL)
    assert got == ["the lane stands between the building and a street"]


def test_a_court_behind_a_through_lots_far_street_is_between() -> None:
    # The north line is a street too: the court behind the building faces it.
    lines = FRONT + ((0.0, 200.0, 60.0, 200.0),)
    got = pp.misses(pp.GATEWAY, LOT, BUILDING, [("court", COURT_BEHIND)], lines, rail=FAR_RAIL)
    assert got == ["the court stands between the building and a street"]


def test_gateway_holds_a_vehicle_area_within_250_ft_of_a_max_centreline() -> None:
    # The rail runs east-west 300 ft south of the lot: the lane and court
    # (y >= 0) are 300 ft or more away, clear; at 240 ft the lane is held.
    # The street line is not asked here (the beside-the-building reading,
    # Steph 2026-12-05, is tested in test_rulings_1205_a.py).
    clear = LineString([(-500, -300), (500, -300)])
    parts = [("court", COURT_BEHIND), ("lane", LANE_BESIDE)]
    assert pp.misses(pp.GATEWAY, LOT, BUILDING, parts, (), rail=clear) == []
    near = LineString([(-500, -240), (500, -240)])
    got = pp.misses(pp.GATEWAY, LOT, BUILDING, parts, (), rail=near)
    assert got == [
        "the lane is 240 ft from a MAX centreline, within 250 ft (100 ft from the street edge, read from the centreline)"
    ]
    assert pp.BAND_FT == pp.BAN_FT + 150.0


def test_east_corridor_asks_the_band_only_of_a_lot_that_may_front_the_rail() -> None:
    parts = [("court", COURT_BEHIND), ("lane", LANE_BESIDE)]
    # 160 ft south of the lot: no East Corridor site this far fronts the
    # alignment, so C.2 and C.3.a do not reach it; Gateway's C.2 does.
    rail = LineString([(-500, -160), (500, -160)])
    assert pp.misses(pp.EAST_CORRIDOR, LOT, BUILDING, parts, FRONT, rail=rail) == []
    assert pp.misses(pp.GATEWAY, LOT, BUILDING, parts, FRONT, rail=rail)
    # 140 ft: it may front it.
    rail = LineString([(-500, -140), (500, -140)])
    assert pp.misses(pp.EAST_CORRIDOR, LOT, BUILDING, parts, FRONT, rail=rail)


def test_the_max_lines_file_holds_the_citys_light_rail_and_reaches_both_districts() -> None:
    data = json.loads((AREAS_ROOT / pp.MAX_LINES).read_text(encoding="utf-8"))
    assert data["source"]["count"] == len(data["features"]) == 84
    assert all("MAX" in f["properties"]["TYPE"] for f in data["features"])
    assert "33.910.030.txt#L459-L460" in data["source"]["note"]
    rail = pp.max_lines()
    got = pp.outlines()
    assert set(got) == {pp.GATEWAY, pp.EAST_CORRIDOR}
    # The Blue line runs through both (I-205 at Gateway, E Burnside east).
    for outline in got.values():
        assert outline.intersects(rail)


# --- the plan the lot ends on ------------------------------------------------


def _greened(s):
    def green(x):
        return dataclasses.replace(x, triage=Triage.green, reasons=(), flags=(), binds=())

    return dataclasses.replace(s, screening=green(s.screening), signed=green(s.signed))


@pytest.fixture(scope="module")
def ended(corpus, policies):  # noqa: F811
    lot = lot_from_row(big_row(jurisdiction="oregon_city", zone="R-6"), corpus.layers)
    (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)
    assert s.drawing and s.drawing.get("building") and s.drawing.get("court")
    drawn = dataclasses.replace(_greened(s), drawing={**s.drawing, "fits": True})
    return dataclasses.replace(lot, plan_parking=pp.GATEWAY), drawn


def _rail_at(s, gap: float):
    """An east-west line ``gap`` ft below the drawn court's lowest point."""
    court = shapely.Polygon(s.drawing["court"])
    y = court.bounds[1] - gap
    return LineString([(court.bounds[0] - 5000, y), (court.bounds[2] + 5000, y)])


def test_a_green_whose_court_is_near_the_rail_is_held(ended, monkeypatch) -> None:
    lot, s = ended
    monkeypatch.setattr(pp, "barred", lambda *a, **k: [])
    monkeypatch.setattr(quadfit, "_front_drives", lambda *a: ())
    monkeypatch.setattr(pp, "max_lines", lambda file=pp.MAX_LINES: _rail_at(s, 20.0))
    got = plan_parking_checked(s, lot)
    for x in (got.screening, got.signed):
        assert x.triage is Triage.yellow
        assert FACT_UNOBSERVED in x.reasons
        flag = next(f for f in x.flags if f.code == PLAN_PARKING)
        assert "MAX centreline" in flag.source and "33.526.txt#L714-L726" in flag.source
    # Asked again, nothing is added twice.
    assert plan_parking_checked(got, lot) == got


def test_a_clear_plan_and_a_lot_not_read_are_untouched(ended, monkeypatch) -> None:
    lot, s = ended
    monkeypatch.setattr(quadfit, "_front_drives", lambda *a: ())
    monkeypatch.setattr(pp, "max_lines", lambda file=pp.MAX_LINES: FAR_RAIL)
    monkeypatch.setattr(pp, "misses", lambda *a, **k: [])
    monkeypatch.setattr(pp, "barred", lambda *a, **k: [])
    assert plan_parking_checked(s, lot) is s
    assert plan_parking_checked(s, dataclasses.replace(lot, plan_parking="")) is s


def test_a_yellow_or_red_miss_keeps_its_colour_and_carries_the_flag(ended, monkeypatch) -> None:
    lot, s = ended
    monkeypatch.setattr(pp, "misses", lambda *a, **k: ["the court stands between the building and a street"])
    monkeypatch.setattr(pp, "barred", lambda *a, **k: [])
    for triage in (Triage.yellow, Triage.red):
        held = dataclasses.replace(
            s,
            screening=dataclasses.replace(s.screening, triage=triage),
            signed=dataclasses.replace(s.signed, triage=triage),
        )
        got = plan_parking_checked(held, lot)
        assert got.screening.triage is triage
        assert any(f.code == PLAN_PARKING for f in got.screening.flags)


def test_the_drive_shown_last_is_asked_and_only_holds(ended, monkeypatch) -> None:
    """The drive a late step drew is asked as shown, not by the reach of the
    court's end (1N2E34DB  -12900: a straight 12 ft drive read as a 50 ft
    slab), and its miss holds, never fails (FOLLOWUPS 521)."""
    lot, s = ended
    asked = []

    def misses(district, geom, building, parts, *a, **k):
        asked.append([p for n, p in parts if n == "drive"])
        return ["the drive runs beside the building between it and a street"]

    monkeypatch.setattr(quadfit, "_front_drives", lambda *a: pytest.fail("the drive shown is known"))
    monkeypatch.setattr(pp, "barred", lambda *a, **k: ["the drive stands between the building and the street"])
    monkeypatch.setattr(pp, "misses", misses)
    ring = [[0, 0], [12, 0], [12, 30], [0, 30], [0, 0]]
    got = quadfit._vehicle_area_checked(dataclasses.replace(s, drawing={**s.drawing, "drive": ring}), lot)
    assert [d.area for d in asked[0]] == [360.0]
    assert got.signed.triage is Triage.yellow
    assert any(f.code == PLAN_PARKING for f in got.signed.flags)
    # With no drive drawn the answer already given stands.
    bare = dataclasses.replace(s, drawing={**s.drawing, "drive": None})
    assert quadfit._vehicle_area_checked(bare, lot) is bare


def test_nothing_drawn_holds_a_green_and_leaves_any_other_lot(ended) -> None:
    lot, s = ended
    got = plan_parking_checked(dataclasses.replace(s, drawing=None), lot)
    assert got.screening.triage is Triage.yellow
    flag = next(f for f in got.screening.flags if f.code == PLAN_PARKING)
    assert "no fitting building and court drawn" in flag.source
    red = dataclasses.replace(held_on_its_own(s, Triage.red, PLAN_PARKING, FACT_UNOBSERVED), drawing=None)
    assert plan_parking_checked(red, lot) is red


def test_a_map_green_lot_whose_triage_is_not_green_is_measured(ended) -> None:
    """GREEN on the map, its triage not, nothing drawn: held now (court-setback
    lane 2026-12-17; the lost-green-fix read's never-measured gates)."""
    from flats.score.flags import Colour

    lot, s = ended
    got = plan_parking_checked(dataclasses.replace(triage_only_yellow(s), drawing=None), lot)
    for x in (got.screening, got.signed):
        assert any(f.code == PLAN_PARKING for f in x.flags)
        assert x.colour is not Colour.green


# --- East Corridor: parking squarely behind the building (FOLLOWUPS 605) ----
# 33.521.290.C.2.a and Figure 521-2, ``33.521/33.521.290.txt#L20``; rulings.yaml
# ``2026-12-30-east-corridor-parking-behind-building-coordinator-call``.

#: The street, along the south; an end-on building 25 ft across, 10 to 90 ft
#: back; the lane down its side; the rail 40 ft out in that street.
STREET = ((0.0, 0.0, 64.0, 0.0),)
END_ON = box(15.5, 10, 40.5, 90)
SIDE_LANE = box(0, 0, 12, 101)
IN_STREET = LineString([(-3000, -40), (3000, -40)])
WHOLE_LOT = box(0, 0, 64, 160)


def _rail_misses(court, *, lines=STREET, lane=SIDE_LANE, rail=IN_STREET, district=pp.EAST_CORRIDOR, **more):
    asked = {"only_street": True, **more}
    parts = [("court", court), ("lane", lane)]
    return [m for m in pp.misses(district, WHOLE_LOT, END_ON, parts, lines, rail, **asked) if "MAX" in m]


def test_a_court_inside_the_buildings_shadow_is_behind_it_from_the_rail() -> None:
    assert pp.rail_clear(END_ON, box(15.5, 90, 40.5, 140), STREET, IN_STREET)
    # Beside that ground it is parking 100 ft from the street or none: the
    # figure's own words there are "not allowed".
    for back, clear in ((90, False), (99, False), (101, True), (110, True)):
        assert pp.rail_clear(END_ON, box(0, back, 40.5, back + 40), STREET, IN_STREET) is clear
        assert (not _rail_misses(box(0, back, 40.5, back + 40))) is clear


def test_the_ground_kept_clear_behind_the_wall_is_not_parking() -> None:
    drawn = box(0, 90, 40.5, 141)
    assert _rail_misses(drawn)
    assert not _rail_misses(drawn, parked=box(0, 101, 40.5, 141))


def test_only_a_lot_with_one_way_to_the_rail_is_read_so() -> None:
    far = box(0, 102, 40.5, 142)
    assert not _rail_misses(far)
    # An alley or a private road, a second street, a drive that bends, rail
    # anywhere but across the street, or a district that prints no exception.
    assert _rail_misses(far, only_street=False)
    assert _rail_misses(far, lines=(*STREET, (64.0, 0.0, 64.0, 160.0)))
    bent = shapely.union_all([box(0, 0, 12, 50), box(0, 38, 60, 50), box(48, 38, 60, 110)])
    assert _rail_misses(far, lane=bent)
    assert _rail_misses(far, rail=LineString([(104, -3000), (104, 3000)]))
    assert _rail_misses(far, district=pp.GATEWAY)
