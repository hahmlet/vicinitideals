"""The Springwater Corridor's setback, set on the lot line that abuts it
(PCC 33.537.130; FOLLOWUPS 58, pass 3 "STILL YELLOW").

Every Portland lot the corridor reaches was held by its own fact
(``pdx_johnson_creek_unmeasured``): the screen had no line to set the 20 ft
vehicle setback and the 20 ft (R) or 10 ft (C, E, I) buffer on. The
contracts:

* a lot that plainly abuts the corridor's land, in a zone the section names,
  gets a 20 ft strip along its abutting lines, the fact answered and the
  strip taken off like a carve;
* a lot within 25 ft of the corridor's land without touching it ("not shown
  to be apart"), or one whose overlap is a sliver along the shared line, is
  read as abutting along the lines that face it (2026-12-05): the strip can
  only cost colour where the lot does not truly abut;
* a lot that overlaps the corridor deeper, stands farther than 25 ft from
  it, or sits in a zone the section does not name is not measured and keeps
  the fact;
* a drawn plan -- building, lane, court, or the drive out to the street --
  standing in the strip, or no fitting plan drawn, is held YELLOW with
  MEASURE-SPRINGWATER-STRIP, never RED and never moved toward GREEN.
"""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

shapely = pytest.importorskip("shapely")
from shapely.geometry import box  # noqa: E402

from flats.geom import springwater  # noqa: E402
from flats.ingest import quadfit  # noqa: E402
from flats.ingest.quadfit import (  # noqa: E402
    SPRINGWATER_STRIP,
    lot_from_row,
    screen_lot,
    springwater_checked,
)
from flats.score.flags import Colour  # noqa: E402
from flats.score.screen import FACT_UNOBSERVED, LotFacts, Triage  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    pod,
    policies,  # noqa: F401  (fixture)
)
from flats.tests.test_round2_rulings import rules, run  # noqa: E402
from flats.tests.test_split_zone import big_row  # noqa: E402
from flats.tests.test_shown_green_gates import held_on_its_own, triage_only_yellow  # noqa: E402

pytestmark = pytest.mark.unit

#: A corridor 30 ft wide running east-west along y = 100..130.
LAND = box(-500, 100, 500, 130)
#: A 60 x 100 ft lot whose rear line (y = 100) abuts it.
LOT = box(0, 0, 60, 100)


def test_an_abutting_lot_gets_a_strip_along_the_abutting_line() -> None:
    got = springwater.strip(LOT, [], "R5", land=LAND)
    assert got is not None
    minx, miny, maxx, maxy = got.bounds
    assert (minx, maxx, maxy) == pytest.approx((0.0, 60.0, 100.0))
    # The side lines only meet the corridor at their ends: not abutting
    # lines, so the strip is the rear 20 ft and a little more at the ends
    # of the 3 ft the side lines run beside the corridor.
    assert miny == pytest.approx(100.0 - springwater.ABUT_FT - springwater.STRIP_FT)
    assert got.area >= 60 * springwater.STRIP_FT - 1
    assert got.area <= 60 * (springwater.STRIP_FT + springwater.ABUT_FT)


def test_a_lot_line_partly_abutting_takes_the_strip_its_whole_length() -> None:
    # A rear line 60 ft long whose east 20 ft abut a corridor that ends.
    land = box(40, 100, 500, 130)
    got = springwater.strip(LOT, [], "R5", land=land)
    assert got is not None
    assert got.contains(box(0.5, 81, 10, 99.5))


def test_a_c_zone_lot_keeps_the_stricter_twenty_feet() -> None:
    got = springwater.strip(LOT, [], "CM2", land=LAND)
    assert got is not None
    assert got.bounds[1] == pytest.approx(100.0 - springwater.ABUT_FT - springwater.STRIP_FT)


def test_a_lot_within_25_ft_is_read_as_abutting_on_the_line_that_faces_it() -> None:
    # 10 ft apart: not shown to be apart, so the facing line (y = 90) takes
    # the strip as if it abutted.
    got = springwater.strip(box(0, 0, 60, 90), [], "R5", land=LAND)
    assert got is not None
    minx, miny, maxx, maxy = got.bounds
    assert (minx, maxx, maxy) == pytest.approx((0.0, 60.0, 90.0))
    assert got.contains(box(0.5, 90 - springwater.STRIP_FT + 0.5, 59.5, 89.5))
    assert miny == pytest.approx(90.0 - springwater.ABUT_FT - springwater.STRIP_FT)


def test_a_sliver_overlap_is_measured_with_the_sliver_in_the_strip() -> None:
    # The lot's rear line runs 2 ft inside the corridor's land: the parcel
    # fabric's misfit, not a lot the corridor crosses.
    lot = box(0, 0, 60, 102)
    got = springwater.strip(lot, [], "R5", land=LAND)
    assert got is not None
    assert got.contains(box(0.5, 100.0, 59.5, 101.5))
    assert got.contains(box(0.5, 102 - springwater.STRIP_FT + 0.5, 59.5, 101.5))


@pytest.mark.parametrize(
    "lot, zone",
    [
        (box(0, 90, 60, 200), "R5"),  # overlaps the corridor's land deep
        (box(0, 0, 60, 70), "R5"),  # 30 ft apart: farther than 25 ft
        (LOT, "OS"),  # a zone the section does not name
        (LOT, "CI2"),
        (LOT, None),
    ],
)
def test_a_lot_not_plainly_abutting_in_a_named_zone_is_not_measured(lot, zone) -> None:
    assert springwater.strip(lot, [], zone, land=LAND) is None


def _plan(**parts):
    base = dict(fits=True, building=None, lane=None, court=None, paved=(), rows=(), approach=None)
    base.update(parts)
    return SimpleNamespace(**base)


def test_a_plan_standing_in_the_strip_is_a_breach() -> None:
    off = springwater.strip(LOT, [], "R5", land=LAND)
    assert springwater.breached(off, _plan(building=box(10, 70, 50, 95)), LOT)
    assert springwater.breached(off, _plan(building=box(10, 5, 50, 40), court=box(10, 50, 50, 85)), LOT)


def test_a_plan_clear_of_the_strip_is_no_breach() -> None:
    off = springwater.strip(LOT, [], "R5", land=LAND)
    plan = _plan(
        building=box(10, 30, 50, 60),
        lane=box(20, 5, 32, 30),
        # The lane run on south to the front street: clipped by the lot.
        approach=box(20, -5000, 32, 5.5),
    )
    assert not springwater.breached(off, plan, LOT)


def test_a_drive_run_into_the_strip_is_a_breach() -> None:
    off = springwater.strip(LOT, [], "R5", land=LAND)
    plan = _plan(building=box(10, 5, 50, 40), approach=box(20, 39.5, 32, 5000))
    assert springwater.breached(off, plan, LOT)


@pytest.mark.parametrize("plan", [None, _plan(fits=False, building=box(10, 30, 50, 60))])
def test_nothing_drawn_clear_is_a_breach(plan) -> None:
    off = springwater.strip(LOT, [], "R5", land=LAND)
    assert springwater.breached(off, plan, LOT)


def test_no_strip_is_no_breach() -> None:
    assert not springwater.breached(None, None, LOT)


def test_the_bridge_answers_the_fact_where_the_strip_is_measured(monkeypatch) -> None:
    monkeypatch.setattr(springwater, "corridor", lambda: LAND)
    observed = {springwater.FACT: True}
    got = quadfit._corridor_off(springwater.PORTLAND, {"zone": "R5"}, observed, LOT, None, None)
    assert got is not None and not got.is_empty
    assert observed[springwater.FACT] is False


@pytest.mark.parametrize(
    "layer, zone, fact",
    [
        ("or/clackamas/happy-valley", "R5", True),  # not Portland
        (springwater.PORTLAND, "R5", False),  # the trace does not hold it
        (springwater.PORTLAND, "R5", None),
        (springwater.PORTLAND, "OS", True),  # not measured: the fact stands
    ],
)
def test_the_bridge_leaves_the_fact_where_nothing_measured_it(monkeypatch, layer, zone, fact) -> None:
    monkeypatch.setattr(springwater, "corridor", lambda: LAND)
    observed = {} if fact is None else {springwater.FACT: fact}
    got = quadfit._corridor_off(layer, {"zone": zone}, observed, LOT, None, None)
    assert got is None
    assert observed.get(springwater.FACT) is fact


def test_the_screen_holds_a_plan_in_the_strip_as_a_question() -> None:
    got = run(LotFacts(lot_sqft=20000, frontage_ft=100.0, lot_width_ft=100, corridor_strip_failed=True), rules())
    assert got.colour is Colour.yellow
    assert any(f.code == SPRINGWATER_STRIP for f in got.flags)
    assert FACT_UNOBSERVED in got.reasons


# --- the plan the lot ends on, measured last ------------------------------


def _greened(s):
    def green(x):
        return dataclasses.replace(x, triage=Triage.green, reasons=(), flags=(), binds=())

    return dataclasses.replace(s, screening=green(s.screening), signed=green(s.signed))


@pytest.fixture(scope="module")
def ended(corpus, policies):  # noqa: F811
    lot = lot_from_row(big_row(jurisdiction="oregon_city", zone="R-6"), corpus.layers)
    (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)
    return lot, dataclasses.replace(_greened(s), drawing={**(s.drawing or {}), "fits": True})


def _building(s):
    return shapely.Polygon(s.drawing["building"])


def test_a_green_ending_on_a_plan_in_the_strip_is_held(ended) -> None:
    lot, s = ended
    assert s.drawing and s.drawing.get("fits")
    strip = _building(s).buffer(-2)
    got = springwater_checked(s, dataclasses.replace(lot, corridor_off=strip))
    for x in (got.screening, got.signed):
        assert x.triage is Triage.yellow
        assert FACT_UNOBSERVED in x.reasons
        flag = next(f for f in x.flags if f.code == SPRINGWATER_STRIP)
        assert "building" in flag.source


def test_a_green_with_no_fitting_plan_and_a_strip_is_held(ended) -> None:
    lot, s = ended
    s = dataclasses.replace(s, drawing=None)
    got = springwater_checked(s, dataclasses.replace(lot, corridor_off=box(0, 0, 1, 1)))
    assert got.screening.triage is Triage.yellow
    assert "no fitting plan" in next(f for f in got.screening.flags if f.code == SPRINGWATER_STRIP).source


def test_a_plan_clear_of_the_strip_and_a_lot_without_one_are_untouched(ended) -> None:
    lot, s = ended
    far = _building(s).envelope.bounds
    clear = box(far[2] + 500, far[3] + 500, far[2] + 520, far[3] + 520)
    assert springwater_checked(s, dataclasses.replace(lot, corridor_off=clear)) is s
    assert springwater_checked(s, dataclasses.replace(lot, corridor_off=None)) is s


def test_a_lot_not_green_is_left_as_it_is(ended) -> None:
    lot, s = ended

    held = held_on_its_own(s, Triage.yellow, SPRINGWATER_STRIP, FACT_UNOBSERVED)
    strip = _building(s).buffer(-2)
    assert springwater_checked(held, dataclasses.replace(lot, corridor_off=strip)) is held


def test_a_map_green_lot_whose_triage_is_not_green_is_measured(ended) -> None:
    """GREEN on the map, its triage not: measured now (court-setback lane
    2026-12-17; the lost-green-fix read's never-measured gates)."""
    lot, s = ended
    strip = _building(s).buffer(-2)
    got = springwater_checked(triage_only_yellow(s), dataclasses.replace(lot, corridor_off=strip))
    for x in (got.screening, got.signed):
        assert any(f.code == SPRINGWATER_STRIP for f in x.flags)
        assert x.colour is not Colour.green
