"""The smaller Portland plan districts measured on the drawn plan
(:mod:`flats.geom.pdx_plan_rules`; pdx-plan-measures-2, 2026-12-05).

* a lot is read in a district only nine tenths inside it, and the hold is
  answered only where every rule the trace holds it for is measured;
* access from a named street is a miss only where the site has other
  frontage (Northwest 240.F, North Interstate 300.B, Hollywood 280.C.2);
* Sandy's walls are parallel to the Sandy lot line, Lombard's corner
  standards, Hayden Island's Jantzen Beach .75 FAR;
* a miss is MEASURE-PDX-PLAN-RULE: GREEN goes YELLOW, never RED.
"""

from __future__ import annotations

import dataclasses
import json

import pytest

shapely = pytest.importorskip("shapely")
from shapely.geometry import LineString, box  # noqa: E402

from flats.geom import pdx_plan_parking as pp  # noqa: E402
from flats.geom import pdx_plan_rules as pr  # noqa: E402
from flats.ingest import quadfit  # noqa: E402
from flats.ingest.quadfit import PLAN_RULE, plan_parking_checked  # noqa: E402
from flats.rules.loader import AREAS_ROOT  # noqa: E402
from flats.score.screen import FACT_UNOBSERVED, Triage  # noqa: E402
from flats.tests.test_pdx_plan_parking import ended  # noqa: E402,F401  (fixture)
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.unit

OUTLINES = {pr.NORTHWEST: box(0, 0, 1000, 1000), pr.MACADAM: box(1000, 0, 2000, 1000)}

# --- which lots are read ---------------------------------------------------


@pytest.mark.parametrize(
    "lot, want",
    [
        (box(100, 100, 160, 200), pr.NORTHWEST),
        (box(-3, 100, 57, 200), pr.NORTHWEST),
        (box(-50, 100, 50, 200), ""),
        # Macadam is not read: its lots keep the hold.
        (box(1100, 100, 1160, 200), ""),
    ],
)
def test_a_lot_is_read_only_nine_tenths_inside_a_read_district(lot, want) -> None:
    assert pr.district_of(lot, OUTLINES) == want


def test_macadam_keeps_the_hold_with_its_reason() -> None:
    ok, why = pr.answers(pr.MACADAM, box(0, 0, 50, 100), "CM2")
    assert not ok and "light rail" in why and "33.550.txt#L106-L117" in why


def test_north_interstate_answers_multi_dwelling_lots_and_those_far_from_a_building_line(monkeypatch) -> None:
    monkeypatch.setattr(pr, "ni_building_lines", lambda: LineString([(0, 0), (1000, 0)]))
    near = box(0, 50, 60, 150)
    far = box(0, 200, 60, 300)
    assert pr.answers(pr.NORTH_INTERSTATE, near, "RM2") == (True, "")
    assert pr.answers(pr.NORTH_INTERSTATE, far, "CM3") == (True, "")
    ok, why = pr.answers(pr.NORTH_INTERSTATE, near, "CM3")
    assert not ok and "561-4" in why


def test_hollywood_subdistrict_a_off_cm2_cm3_and_northwest_zero_height_keep_the_hold(monkeypatch) -> None:
    monkeypatch.setattr(pr, "subdistrict", lambda d, n: box(0, 0, 100, 100))
    # Steph 2026-12-07: 210.B does not bind the pod; CM2 and CM3 read 240.C's
    # 1:1 in the zone file, so they are answered; any other zone keeps it.
    assert pr.answers(pr.HOLLYWOOD, box(50, 50, 110, 150), "CM2") == (True, "")
    assert pr.answers(pr.HOLLYWOOD, box(50, 50, 110, 150), "cm3") == (True, "")
    ok, why = pr.answers(pr.HOLLYWOOD, box(50, 50, 110, 150), "OS")
    assert not ok and "240.C" in why and "33.536.240.txt#L5-L7" in why
    assert pr.answers(pr.HOLLYWOOD, box(500, 500, 560, 600), "CM2") == (True, "")
    monkeypatch.setattr(pr, "zero_height", lambda: box(0, 0, 100, 100))
    assert not pr.answers(pr.NORTHWEST, box(100.5, 0, 160, 100), "CM2")[0]
    assert pr.answers(pr.NORTHWEST, box(200, 0, 260, 100), "CM2") == (True, "")


def test_the_bridge_answers_the_hold_only_where_every_rule_is_measured(monkeypatch) -> None:
    monkeypatch.setattr(pp, "outlines", lambda file=pp.DISTRICTS: {})
    monkeypatch.setattr(pr, "outlines", lambda file=pr.DISTRICTS: OUTLINES)
    monkeypatch.setattr(pr, "zero_height", lambda: box(900, 900, 1000, 1000))
    observed = {pr.FACT: True}
    assert quadfit._plan_parking(pr.SERVES, observed, box(100, 100, 160, 200), "CM2") == pr.NORTHWEST
    assert observed[pr.FACT] is False
    # Read, but a rule is still held: measured, and the hold stands.
    observed = {pr.FACT: True}
    assert quadfit._plan_parking(pr.SERVES, observed, box(890, 890, 950, 950), "CM2") == pr.NORTHWEST
    assert observed[pr.FACT] is True
    # Macadam: not read at all.
    assert quadfit._plan_parking(pr.SERVES, observed, box(1100, 100, 1160, 200), "CM2") == ""
    assert observed[pr.FACT] is True


# --- streets -----------------------------------------------------------------

NAMED = LineString([(-1000, -40), (1000, -40)])


def test_a_lot_line_is_on_a_named_street_off_it_or_maybe() -> None:
    assert pr.line_on((0, 0, 60, 0), NAMED) == pr.ON
    # Square to it (a side street meeting it): off.
    assert pr.line_on((0, 0, 0, 60), NAMED) == pr.OFF
    # Far from it: off.
    assert pr.line_on((0, 400, 60, 400), NAMED) == pr.OFF
    # Parallel but 100 ft back: may be.
    assert pr.line_on((0, 60, 60, 60), NAMED) == pr.MAYBE


FRONT = (0.0, 0.0, 60.0, 0.0)
SIDE = (60.0, 0.0, 60.0, 200.0)
DRIVE_FRONT = box(40, 0, 52, 110)
DRIVE_SIDE = box(0, 150, 60, 162)


def test_access_from_the_named_street_is_a_miss_only_with_other_frontage() -> None:
    # Only frontage is the named street: allowed.
    assert pr.access_misses(NAMED, [FRONT], [], [("drive", DRIVE_FRONT)], "Interstate") == []
    # A side street too, and the drive comes off Interstate: a miss.
    got = pr.access_misses(NAMED, [FRONT, SIDE], [], [("drive", DRIVE_FRONT)], "Interstate")
    assert got and "Interstate" in got[0]
    # The drive comes off the side street instead: clear.
    assert pr.access_misses(NAMED, [FRONT, SIDE], [], [("drive", box(48, 150, 60, 162))], "Interstate") == []
    # An alley is other frontage too.
    assert pr.access_misses(NAMED, [FRONT], [(0, 200, 60, 200)], [("drive", DRIVE_FRONT)], "Interstate")
    # No line on the named street: nothing asked.
    assert pr.access_misses(NAMED, [SIDE], [], [("drive", DRIVE_FRONT)], "Interstate") == []


# --- Sandy ---------------------------------------------------------------------


def test_sandy_walls_parallel_to_the_lot_line_pass_and_a_turned_building_fails() -> None:
    assert pr.sandy_misses(box(5, 20, 85, 45), [FRONT]) == []
    turned = shapely.affinity.rotate(box(5, 20, 85, 45), 3.0)
    got = pr.sandy_misses(turned, [FRONT])
    assert got and "off parallel" in got[0]


def test_sandy_holds_a_line_that_may_be_on_sandy_or_strays_from_its_centreline(monkeypatch) -> None:
    monkeypatch.setattr(pr, "sandy_blvd", lambda: NAMED)
    building = box(5, 20, 85, 45)
    lot = box(0, 0, 90, 200)
    assert pr.misses(pr.SANDY, lot, building, [], [FRONT]) == []
    got = pr.misses(pr.SANDY, lot, building, [], [(0, 60, 60, 60)])
    assert any("may be on Sandy" in m for m in got)
    # A lot line 5 degrees off Sandy's centreline (still read on it).
    skew = (0.0, 0.0, 60.0, 60.0 * 0.0875)
    got = pr.misses(pr.SANDY, lot, shapely.affinity.rotate(building, 5.0, origin=(0, 0)), [], [skew])
    assert any("not read as parallel to Sandy" in m for m in got)


# --- Lombard -----------------------------------------------------------------

WEST = (0.0, 0.0, 0.0, 200.0)


def test_lombard_corner_standards() -> None:
    building = box(5, 5, 30, 85)
    court_far = box(5, 120, 55, 190)
    assert pr.lombard_misses(building, court_far, [FRONT, WEST]) == []
    # The court within 40 ft of the corner.
    got = pr.lombard_misses(building, box(35, 5, 55, 30), [FRONT, WEST])
    assert any("from the corner" in m for m in got)
    # The building set 20 ft back from the west line.
    got = pr.lombard_misses(box(20, 5, 45, 85), court_far, [FRONT, WEST])
    assert any("street-facing facade" in m for m in got)
    # One street only: not plainly a corner, held.
    got = pr.lombard_misses(building, court_far, [FRONT])
    assert got and "two-street corner" in got[0]


# --- Hayden Island -----------------------------------------------------------


def test_jantzen_beach_holds_a_pod_over_the_far(monkeypatch) -> None:
    monkeypatch.setattr(pr, "jantzen_beach", lambda: box(0, 0, 1000, 1000))
    assert pr.far_misses(box(0, 0, 100, 100), 4000.0) == []  # 0.4 to 1
    assert pr.far_misses(box(0, 0, 50, 100), 4000.0)
    assert pr.far_misses(box(0, 0, 100, 100), None)
    assert pr.far_misses(box(5000, 5000, 5100, 5100), 4000.0) == []


# --- the plan the lot ends on --------------------------------------------------


def test_a_green_missing_a_measured_rule_is_held_with_the_rule_flag(ended, monkeypatch) -> None:  # noqa: F811
    lot, s = ended
    lot = dataclasses.replace(lot, plan_parking=pr.NORTH_INTERSTATE)
    monkeypatch.setattr(pr, "misses", lambda *a, **k: ["the drive comes in from Interstate Avenue"])
    got = plan_parking_checked(s, lot)
    for x in (got.screening, got.signed):
        assert x.triage is Triage.yellow
        assert FACT_UNOBSERVED in x.reasons
        flag = next(f for f in x.flags if f.code == PLAN_RULE)
        assert "33.561.txt#L197-L198" in flag.source
    assert plan_parking_checked(got, lot) == got
    red = dataclasses.replace(
        s,
        screening=dataclasses.replace(s.screening, triage=Triage.red),
        signed=dataclasses.replace(s.signed, triage=Triage.red),
    )
    assert plan_parking_checked(red, lot).screening.triage is Triage.red


def test_the_plan_passes_alleys_apart_from_streets_and_the_pods_floor_area(ended, monkeypatch) -> None:  # noqa: F811
    lot, s = ended
    lot = dataclasses.replace(lot, plan_parking=pr.HAYDEN_ISLAND)
    seen = {}

    def spy(district, lot_geom, building, parts, street_lines, other_lines=(), floor_area_sqft=None, **kw):
        seen.update(district=district, streets=street_lines, other=other_lines, floor=floor_area_sqft, **kw)
        return []

    monkeypatch.setattr(pr, "misses", spy)
    assert plan_parking_checked(s, lot) is s
    assert seen["district"] == pr.HAYDEN_ISLAND
    assert seen["streets"]
    assert seen["floor"] == pytest.approx(float(s.design.ground_sqft) * float(s.design.stories))
    # pdx-plan-measures-3: the zone, the lot's edges and the plan go along too.
    assert seen["zone"] == lot.zone and seen["edges"] is s.lot.edges and seen["drawing"] is s.drawing


# --- the stored areas -----------------------------------------------------------


def _source(file: str) -> dict:
    return json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "file",
    [
        pr.PEDESTRIAN_STREETS,
        pr.ZERO_HEIGHT,
        "or/multnomah/portland/northwest-min-far-cm2.geojson",
        "or/multnomah/portland/northwest-min-far-cm3.geojson",
        "or/multnomah/portland/north-interstate-building-line-lots.geojson",
    ],
)
def test_every_new_area_says_where_it_came_from(file) -> None:
    got = _source(file)
    assert got.get("source") and got["features"]


def test_the_traced_north_interstate_lots_are_outside_the_multi_dwelling_zones() -> None:
    got = _source("or/multnomah/portland/north-interstate-building-line-lots.geojson")
    zones = {f["properties"]["ZONE"] for f in got["features"]}
    assert not zones & pr.MULTI_DWELLING
    assert {"1N1E22CB  -07100", "1N1E22CB  -07300", "1N1E16DD  -20000"} <= {
        f["properties"]["TLID"] for f in got["features"]
    }


def test_the_named_streets_are_read_off_the_stored_layers() -> None:
    for district in (pr.NORTHWEST, pr.NORTH_INTERSTATE, pr.HOLLYWOOD):
        got = pr.named_streets(district)
        assert got is not None and not got.is_empty
        assert got.intersects(pr.outlines()[district].buffer(300.0))
    assert not pr.sandy_blvd().is_empty
    assert not pr.ni_building_lines().is_empty
    assert pr.district_of(pr.outlines()[pr.SANDY].representative_point().buffer(20)) == pr.SANDY
