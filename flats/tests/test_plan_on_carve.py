"""A drawn building, lane or court on carved ground is not a plan the lot
holds (carve-overlap, 2026-11-18).

The fit stands the building inside the envelope less the carve and checks the
court's run behind it against the lot less the carve, but the lane and court
it draws into a side setback (``side_yard_lane_overlap_ft``,
``side_yard_court_overlap_ft``) lie outside both and were measured against no
carve. A carve with no flag twin -- Portland's River Environmental overlay
``pdx_river_e`` (ruling 2026-11-18-river-e-clear-stays-green: GREEN only where
"the drawn building, court and lane sit clear of it"), and the CLEARED carves
in :mod:`flats.rules.resource_overlays` -- could then sit under drawn paving on
a GREEN. The contracts:

* a GREEN whose drawn building, lane or court stands more than half a foot
  onto the carve is YELLOW with MEASURE-PLAN-ON-CARVE, naming what and how much;
* a carved GREEN with no fitting drawing is YELLOW too (nothing showed it clear);
* a plan clear of the carve, a lot with no carve, a sliver along the carve's
  edge, and every lot that is not GREEN are untouched; nothing moves toward
  GREEN.
"""

from __future__ import annotations

import dataclasses
import json

import pytest

shapely = pytest.importorskip("shapely")

from flats.ingest.quadfit import (  # noqa: E402
    PLAN_ON_CARVE,
    lot_from_row,
    plan_on_carve_checked,
    screen_lot,
)
from flats.score import flags as flag_plan  # noqa: E402
from flats.score.screen import CLOSER_LOOK_PLAN_ON_CARVE, Triage  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    X0,
    Y0,
    corpus,  # noqa: F401  (fixture)
    pod,
    policies,  # noqa: F401  (fixture)
    row,
    walled,
)
from flats.tests.test_split_zone import D, W, big_row  # noqa: E402
from flats.tests.test_shown_green_gates import held_on_its_own, triage_only_yellow  # noqa: E402

pytestmark = pytest.mark.unit


def _greened(s):
    def green(x):
        return dataclasses.replace(x, triage=Triage.green, reasons=(), flags=(), binds=())

    return dataclasses.replace(s, screening=green(s.screening), signed=green(s.signed))


def _green(corpus, policies, carve=None):  # noqa: F811
    lot = lot_from_row(
        big_row(
            jurisdiction="oregon_city",
            zone="R-6",
            carve_wkb=None if carve is None else shapely.to_wkb(carve),
        ),
        corpus.layers,
    )
    (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)
    return lot, _greened(s)


def _box(x0: float, y0: float, x1: float, y1: float) -> list[list[float]]:
    return [list(p) for p in shapely.box(x0, y0, x1, y1).exterior.coords]


def _with(s, **rings):
    drawing = dict(s.drawing or {})
    drawing["fits"] = True
    drawing.update(rings)
    return dataclasses.replace(s, drawing=drawing)


def carve_flags(s):
    return [f for f in s.signed.flags if f.code == PLAN_ON_CARVE]


# A carve along the east side yard, 10 ft wide, the whole depth of the lot.
EAST = shapely.box(X0 + W - 10, Y0, X0 + W, Y0 + 150)


def test_paving_drawn_into_a_side_yard_carve_is_held_on_a_real_drawing(corpus, policies) -> None:  # noqa: F811
    """The finding itself, on the fitter's own drawing: a Portland RM2 lot
    whose lane and court ride the west side setback. A carve laid on exactly
    that strip leaves the fit passing and the paving drawn on it (the gap);
    the check holds such a plan out of GREEN."""
    w, d = 60, 160
    lot = shapely.box(X0, Y0, X0 + w, Y0 + d)
    edges = [
        [X0, Y0, X0 + w, Y0, "F"],
        [X0 + w, Y0, X0 + w, Y0 + d, "S"],
        [X0 + w, Y0 + d, X0, Y0 + d, "R"],
        [X0, Y0 + d, X0, Y0, "S"],
    ]

    def screened(area=None):
        r = row(
            zone="RM2",
            neighbour_zones_json=walled(("portland", "CX")),
            lot_wkb=shapely.to_wkb(lot),
            edges_json=json.dumps(edges),
            area_sqft=float(w * d),
            frontage_ft=float(w),
            lot_width_ft=float(w),
            lot_depth_ft=float(d),
            wkb=shapely.to_wkb(shapely.box(X0 + 5, Y0 + 5, X0 + w - 5, Y0 + d - 5)),
            carve_wkb=None if area is None else shapely.to_wkb(area),
        )
        here = lot_from_row(r, corpus.layers)
        (s,) = screen_lot(here, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)
        return here, s

    _, base = screened()
    assert base.drawing is not None and base.drawing["fits"]
    env = base.envelope.geom
    strip = [
        shapely.Polygon(base.drawing[k]).difference(env)
        for k in ("lane", "court")
        if base.drawing.get(k)
    ]
    strip = shapely.union_all([p for p in strip if p.area > 1.0])
    # The plan does draw paving outside the envelope, in the side setback.
    assert strip.area > 100.0

    here, s = screened(strip.buffer(0.01))
    drawn = shapely.union_all(
        [shapely.Polygon(s.drawing[k]) for k in ("lane", "court") if s.drawing and s.drawing.get(k)]
    )
    on_carve = drawn.intersection(here.carve).area
    if s.signed.triage is Triage.green:
        pytest.fail(f"GREEN with {on_carve:.0f} sq ft of paving on the carve")
    if s.drawing and s.drawing.get("fits") and on_carve > 1.0:
        # The fit still passes with the paving on the carve: had the lot been
        # GREEN on its other facts, only the drawing check would hold it.
        got = plan_on_carve_checked(_greened(s), here)
        (flag,) = carve_flags(got)
        assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow
        assert CLOSER_LOOK_PLAN_ON_CARVE in got.signed.reasons
        assert "lane" in flag.source or "court" in flag.source


def test_a_lane_on_the_carve_holds_the_lot_yellow(corpus, policies) -> None:  # noqa: F811
    lot, s = _green(corpus, policies, EAST)
    lane = _box(X0 + W - 14, Y0 + 20, X0 + W - 2, Y0 + 100)
    got = plan_on_carve_checked(_with(s, lane=lane, court=None, building=None), lot)

    (flag,) = carve_flags(got)
    assert "lane" in flag.source
    assert got.signed.colour is flag_plan.Colour.yellow
    assert CLOSER_LOOK_PLAN_ON_CARVE in got.signed.reasons


def test_a_map_green_lot_whose_triage_is_not_green_is_measured(corpus, policies) -> None:  # noqa: F811
    """GREEN on the map, its triage not: measured now (court-setback lane
    2026-12-17; the lost-green-fix read's never-measured gates)."""
    lot, s = _green(corpus, policies, EAST)
    lane = _box(X0 + W - 14, Y0 + 20, X0 + W - 2, Y0 + 100)
    got = plan_on_carve_checked(_with(triage_only_yellow(s), lane=lane, court=None, building=None), lot)
    assert carve_flags(got)
    assert got.signed.colour is flag_plan.Colour.yellow and got.screening.colour is flag_plan.Colour.yellow


def test_a_court_or_building_on_the_carve_is_held_too(corpus, policies) -> None:  # noqa: F811
    lot, s = _green(corpus, policies, EAST)
    for part in ("court", "building"):
        ring = _box(X0 + 40, Y0 + 60, X0 + W - 4, Y0 + 100)
        rings = {"lane": None, "court": None, "building": None, part: ring}
        got = plan_on_carve_checked(_with(s, **rings), lot)
        (flag,) = carve_flags(got)
        assert part in flag.source
        assert got.signed.triage is Triage.yellow


def test_a_carved_green_with_nothing_drawn_is_held(corpus, policies) -> None:  # noqa: F811
    lot, s = _green(corpus, policies, EAST)
    for drawing in (None, {**(s.drawing or {}), "fits": False}):
        got = plan_on_carve_checked(dataclasses.replace(s, drawing=drawing), lot)
        (flag,) = carve_flags(got)
        assert "no fitting plan" in flag.source
        assert got.signed.triage is Triage.yellow


def test_a_plan_clear_of_the_carve_is_untouched(corpus, policies) -> None:  # noqa: F811
    lot, s = _green(corpus, policies, EAST)
    clear = _with(
        s,
        building=_box(X0 + 10, Y0 + 10, X0 + 66, Y0 + 46),
        lane=_box(X0 + 66, Y0 + 10, X0 + 78, Y0 + 46),
        court=_box(X0 + 10, Y0 + 46, X0 + W - 10, Y0 + 100),
    )
    assert plan_on_carve_checked(clear, lot) is clear


def test_a_sliver_along_the_carve_edge_moves_nothing(corpus, policies) -> None:  # noqa: F811
    # The court's edge 0.4 ft onto the carve along 54 ft: the raster cell and
    # the drawing's rounding, not paving on the area.
    lot, s = _green(corpus, policies, EAST)
    edge = _with(s, building=None, lane=None, court=_box(X0 + 10, Y0 + 46, X0 + W - 9.6, Y0 + 100))
    got = plan_on_carve_checked(edge, lot)
    assert carve_flags(got) == []
    assert got.signed.triage is Triage.green


def test_a_lot_no_carve_touches_is_not_asked(corpus, policies) -> None:  # noqa: F811
    lot, s = _green(corpus, policies)
    assert lot.carve is None or lot.carve.is_empty
    for drawing in (None, _with(s, lane=_box(X0 + W - 14, Y0, X0 + W - 2, Y0 + 80)).drawing):
        x = dataclasses.replace(s, drawing=drawing)
        assert plan_on_carve_checked(x, lot) is x


def test_a_lot_that_is_not_green_is_untouched(corpus, policies) -> None:  # noqa: F811
    lot, s = _green(corpus, policies, EAST)
    for colour in (Triage.yellow, Triage.red):
        # Held on its own, on the map too: a lot only its triage holds is
        # measured (test_a_map_green_lot_whose_triage_is_not_green_is_measured).
        x = held_on_its_own(s, colour, PLAN_ON_CARVE, CLOSER_LOOK_PLAN_ON_CARVE)
        x = _with(x, lane=_box(X0 + W - 14, Y0, X0 + W - 2, Y0 + 80))
        assert plan_on_carve_checked(x, lot) is x
        assert plan_on_carve_checked(dataclasses.replace(x, drawing=None), lot).signed.triage is colour


# --- the drive from the street to the parking (FOLLOWUPS 206) -------------
#
# The drawing stops the lane at the building's street face; the run across the
# front yard (or, for a court fed from the side, across the side yard) is
# drawn by flats.fit.front_drive and measured against the carve as the drawn
# parts are. The plan below: the pod 80 x 25 ft, 20 ft back from the street
# (south), its 12-ft lane on the east flank, the court behind.

PLAN = dict(
    room=_box(X0 + 5, Y0 + 20, X0 + 97, Y0 + 90),
    building=_box(X0 + 5, Y0 + 20, X0 + 85, Y0 + 45),
    lane=_box(X0 + 85, Y0 + 20, X0 + 97, Y0 + 45),
    court=_box(X0 + 5, Y0 + 45, X0 + 97, Y0 + 90),
)


def _drawn(s, **rings):
    """``s`` drawn as ``rings``, square to the lot as the rings are: the
    drawing is the fit's, so the fit's angle is the rings' (0 degrees)."""
    return dataclasses.replace(_with(s, **rings), fit=dataclasses.replace(s.fit, angle_deg=0.0))


def test_a_drive_across_a_carved_front_yard_holds_the_lot_yellow(corpus, policies) -> None:  # noqa: F811
    # Under the lane's run to the street, clear of the building, lane and court.
    front = shapely.box(X0 + 80, Y0, X0 + W, Y0 + 15)
    lot, s = _green(corpus, policies, front)
    got = plan_on_carve_checked(_drawn(s, **PLAN), lot)

    (flag,) = carve_flags(got)
    assert "drive" in flag.source
    assert "lane" not in flag.source and "court" not in flag.source
    assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow
    assert CLOSER_LOOK_PLAN_ON_CARVE in got.signed.reasons


def test_a_carve_at_the_back_or_beside_the_drive_leaves_the_lot_green(corpus, policies) -> None:  # noqa: F811
    for carve in (
        shapely.box(X0, Y0 + 120, X0 + W, Y0 + D),  # behind the court
        shapely.box(X0, Y0, X0 + 40, Y0 + 15),  # the front yard, west of the drive
    ):
        lot, s = _green(corpus, policies, carve)
        plan = _drawn(s, **PLAN)
        assert plan_on_carve_checked(plan, lot) is plan


def _corner(corpus, policies, carve, *, lot_wkb=None):  # noqa: F811
    """A 100 x 150 corner lot: the street along the south and the east."""
    edges = [
        [X0, Y0, X0 + W, Y0, "F"],
        [X0 + W, Y0, X0 + W, Y0 + D, "F"],
        [X0 + W, Y0 + D, X0, Y0 + D, "R"],
        [X0, Y0 + D, X0, Y0, "S"],
    ]
    lot = lot_from_row(
        row(
            jurisdiction="oregon_city",
            zone="R-6",
            area_sqft=W * D,
            frontage_ft=W,
            lot_width_ft=W,
            lot_depth_ft=D,
            edges_json=json.dumps(edges),
            lot_wkb=shapely.to_wkb(lot_wkb or shapely.box(X0, Y0, X0 + W, Y0 + D)),
            carve_wkb=shapely.to_wkb(carve),
        ),
        corpus.layers,
    )
    (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)
    return lot, _greened(s)


# No lane: the court behind the building is fed across the east side yard
# from the side street.
SIDE_FED = dict(
    room=_box(X0 + 5, Y0 + 20, X0 + 85, Y0 + 90),
    building=_box(X0 + 5, Y0 + 20, X0 + 85, Y0 + 45),
    lane=None,
    court=_box(X0 + 5, Y0 + 45, X0 + 85, Y0 + 90),
)


def test_a_side_fed_court_on_a_corner_measures_the_run_to_the_side_street(corpus, policies) -> None:  # noqa: F811
    # The side yard between the court and the side street, carved: held.
    lot, s = _corner(corpus, policies, shapely.box(X0 + 88, Y0 + 50, X0 + W, Y0 + 85))
    got = plan_on_carve_checked(_drawn(s, **SIDE_FED), lot)
    (flag,) = carve_flags(got)
    assert "drive" in flag.source
    assert got.signed.triage is Triage.yellow

    # The other side yard, and the rear, carved: no drive runs there (the
    # side street is reached to the east), so nothing is held.
    for carve in (
        shapely.box(X0, Y0 + 50, X0 + 4, Y0 + 85),
        shapely.box(X0 + 5, Y0 + 110, X0 + 85, Y0 + D),
    ):
        lot, s = _corner(corpus, policies, carve)
        plan = _drawn(s, **SIDE_FED)
        assert plan_on_carve_checked(plan, lot) is plan


def test_a_lot_shape_short_of_the_street_line_is_extended_to_it(corpus, policies) -> None:  # noqa: F811
    from flats.fit.front_drive import corridors

    # The lot polygon stops 10 ft short of the street line its lines record;
    # the carve lies only in that strip, under the lane's run to the street.
    short = shapely.box(X0, Y0 + 10, X0 + W, Y0 + D)
    lot, s = _corner(corpus, policies, shapely.box(X0 + 84, Y0, X0 + W - 4, Y0 + 8), lot_wkb=short)
    plan = _drawn(s, **PLAN)
    edges = s.street_edges or lot.edges
    (drive,) = corridors(
        plan.drawing,
        short,
        angle_deg=plan.fit.angle_deg,
        lines=[(e.x1, e.y1, e.x2, e.y2) for e in edges.edges],
    )
    assert drive.bounds[1] == pytest.approx(Y0, abs=0.2)
    assert drive.area == pytest.approx(12 * 20, abs=3.0)

    got = plan_on_carve_checked(plan, lot)
    (flag,) = carve_flags(got)
    assert "drive" in flag.source
    assert got.signed.triage is Triage.yellow


def test_the_drive_is_drawn_however_the_fit_angle_reads(corpus, policies) -> None:  # noqa: F811
    from flats.fit.front_drive import corridors

    lot = shapely.box(X0, Y0, X0 + W, Y0 + D)
    for angle in (None, 0.0, 90.0, 30.0):
        (drive,) = corridors({**PLAN, "fits": True}, lot, angle_deg=angle)
        assert drive.bounds == pytest.approx((X0 + 85, Y0, X0 + 97, Y0 + 20), abs=0.2)
    # Nothing fitting, no building, or nothing parked: no drive.
    assert corridors({**PLAN, "fits": False}, lot) == ()
    assert corridors({**PLAN, "fits": True, "building": None}, lot) == ()
    assert corridors({**PLAN, "fits": True, "lane": None, "court": None}, lot) == ()


# --- the six carves with no flag twin, named with their code (FOLLOWUPS 206) --
#
# River e, Gresham's HSS, Oregon City's NROD, Tualatin's no-build wetland, the
# FEMA floodway and Title 3 in unincorporated Multnomah carry no flag of their
# own: a lot clear of them owes nothing (CLEARED; the 2026-11-18 rulings). A
# plan or drive on one is held by MEASURE-PLAN-ON-CARVE, whose source now says
# which carve and what its code asks of a drive across it.

from pathlib import Path  # noqa: E402

import yaml  # noqa: E402

from flats.rules.resource_overlays import (  # noqa: E402
    BY_KEY,
    CLEARED,
    CROSSING_BY_KEY,
    CROSSINGS,
    crossings_on,
)

ROOT = Path(__file__).resolve().parents[2]
SIX = ("pdx_river_e", "gresham_hillside", "oregon_city_nrod", "tualatin_wpd_nobuild", "fema_floodway", "metro_title3")

#: One sentence each crossing quotes, and the stored lines it is quoted from.
QUOTED = {
    "pdx_river_e": (
        "multnomah/portland/33.475.txt", 1482, 1486,
        "The maximum disturbance area allowed within the River Environmental overlay zone on the site",
    ),
    "gresham_hillside": (
        "multnomah/gresham/5.0200.hillside-geologic-risk.txt", 479, 479,
        "The disturbance area must be entirely outside the HSS except as provided in Section 5.0212",
    ),
    "oregon_city_nrod": (
        "clackamas/oregon-city/17.zoning.txt", 12368, 12371,
        "17.49.190 pursuant to a Type II process",
    ),
    "tualatin_wpd_nobuild": (
        "clackamas/tualatin/71/71.067.txt", 2, 2,
        "no additional crossings are contemplated",
    ),
    "fema_floodway": (
        "multnomah/gresham/5.0100.floodplain.txt", 206, 209,
        "retaining walls, and other development shall be prohibited",
    ),
    "metro_title3": (
        "multnomah/_unincorporated/39.sec.txt", 63, 66,
        "an SEC Overlays permit(s) is required for: (1) All development",
    ),
}


def test_the_six_carves_with_no_flag_twin_each_say_what_a_drive_across_owes(quadfit_carves) -> None:
    assert tuple(c.key for c in CROSSINGS) == SIX
    for c in CROSSINGS:
        # A quadfit carve, with no permit flag of its own on the same key.
        assert quadfit_carves[c.key] == "carve", c.key
        assert c.key not in BY_KEY
        # Cleared, or (Title 3) ruled clear-stays-green where it has no twin.
        assert c.key in CLEARED or c.jurisdictions == ("multnomah_unincorporated",)
        assert "flats/provenance/docs/or/" in c.asks and "#L" in c.asks


@pytest.mark.parametrize("key", SIX)
def test_each_crossing_quotes_its_stored_lines(key) -> None:
    path, first, last, quote = QUOTED[key]
    c = CROSSING_BY_KEY[key]
    assert f"flats/provenance/docs/or/{path}#L{first}" in c.asks
    lines = (ROOT / "flats/provenance/docs/or" / path).read_text(encoding="utf-8").splitlines()
    held = " ".join(" ".join(lines[first - 1 : last]).split())
    assert " ".join(quote.split()) in held, key


def test_title3_is_named_only_where_it_has_no_flag_twin() -> None:
    on = {"ovl_metro_title3": True, "ovl_fema_floodway": True}
    assert crossings_on(on, "multnomah_unincorporated") == ("fema_floodway", "metro_title3")
    # Wood Village's own wood_village_wqr flag names it there.
    assert crossings_on(on, "wood_village") == ("fema_floodway",)
    assert crossings_on({"ovl_pdx_river_e": None, "ovl_gresham_hillside": float("nan")}, "portland") == ()


def test_the_lot_reads_which_no_twin_carve_it_touches(corpus) -> None:  # noqa: F811
    lot = lot_from_row(big_row(jurisdiction="oregon_city", zone="R-6", ovl_oregon_city_nrod=True), corpus.layers)
    assert lot.carved_by == ("oregon_city_nrod",)
    assert lot_from_row(big_row(jurisdiction="oregon_city", zone="R-6"), corpus.layers).carved_by == ()


@pytest.mark.parametrize("key", SIX)
def test_a_drive_across_each_no_twin_carve_names_it_and_its_code(corpus, policies, key) -> None:  # noqa: F811
    front = shapely.box(X0 + 80, Y0, X0 + W, Y0 + 15)
    lot, s = _green(corpus, policies, front)
    lot = dataclasses.replace(lot, carved_by=(key,))
    got = plan_on_carve_checked(_drawn(s, **PLAN), lot)

    (flag,) = carve_flags(got)
    c = CROSSING_BY_KEY[key]
    assert "drive" in flag.source
    assert c.words in flag.source and c.asks in flag.source
    assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow


def test_a_plan_clear_of_a_named_carve_stays_green_with_nothing_said(corpus, policies) -> None:  # noqa: F811
    # The 2026-11-18 rulings: clear of River e or Title 3, the lot stays GREEN.
    back = shapely.box(X0, Y0 + 120, X0 + W, Y0 + 150)
    lot, s = _green(corpus, policies, back)
    plan = _drawn(s, **PLAN)
    for key in SIX:
        assert plan_on_carve_checked(plan, dataclasses.replace(lot, carved_by=(key,))) is plan


def test_a_named_carve_touching_with_no_carved_ground_is_held(corpus, policies) -> None:  # noqa: F811
    lot, s = _green(corpus, policies)
    plan = _drawn(s, **PLAN)
    # No carve and none named: not asked.
    assert plan_on_carve_checked(plan, lot) is plan
    held = dataclasses.replace(lot, carved_by=("fema_floodway",))
    got = plan_on_carve_checked(plan, held)
    (flag,) = carve_flags(got)
    assert "no carved ground was measured" in flag.source
    assert CROSSING_BY_KEY["fema_floodway"].words in flag.source
    assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow
    # A lot that is not GREEN, on its triage or the map, is untouched.
    not_green = held_on_its_own(plan, Triage.yellow, PLAN_ON_CARVE, CLOSER_LOOK_PLAN_ON_CARVE)
    assert plan_on_carve_checked(not_green, held) is not_green


@pytest.fixture(scope="module")
def quadfit_carves() -> dict[str, str]:
    held = yaml.safe_load((ROOT / "Lot Analysis" / "quadfit" / "config" / "overlays.yaml").read_text(encoding="utf-8"))
    return {o["key"]: o["action"] for o in held["overlays"]}
