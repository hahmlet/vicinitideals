"""The drive from the parking reaches a street (drive-to-side-line, 2026-12-06).

Lane rulings-1205-strip re-screened 354 lots and found the drive drawn from the
parking to a SIDE lot line: :func:`flats.fit.front_drive.corridors` ran the lane
straight on from the building's street face, and on a skewed or pie-shaped lot
(2S108BA01600, 1N128BD00800) the side line cut that run off short of the front,
while where the fit stood the building's street face toward a side line
(1N231AA00200, 1S111CA05300) the run met only the side line. A drive across a
neighbour's lot is no drive, and the drawn-strip check refused the plan on it
(possible wrong REDs). Now a straight run counts only where its whole width
meets a street line; otherwise the drive is routed over the lot to one, and
where none fits, :func:`reaches_street` says so (and the old runs are kept, so
every check that measures the drive still measures at least as much).
"""

from __future__ import annotations

import pytest
import shapely
from shapely import affinity
from shapely.geometry import LineString, Polygon

from flats.fit.front_drive import DRIVE_FT, PREFER_CLEAR_FT, corridors, reaches_street


def _ring(geom) -> list[list[float]]:
    return [list(c) for c in geom.exterior.coords]


def _plan(**shapes) -> dict:
    return {"fits": True, **{k: (None if v is None else _ring(v)) for k, v in shapes.items()}}


def _lines(lot: Polygon) -> list[tuple[float, float, float, float]]:
    c = list(lot.exterior.coords)
    return [(*c[i], *c[i + 1]) for i in range(len(c) - 1)]


def _street_contact(drives, street) -> float:
    line = LineString([street[:2], street[2:]])
    return max((line.intersection(d.buffer(0.5)).length for d in drives), default=0.0)


def _off(drives, lines) -> float:
    return min(d.distance(LineString([ln[:2], ln[2:]])) for d in drives for ln in lines)


# A 100 x 150 lot, the street along the south (y = 0).
LOT = shapely.box(0, 0, 100, 150)
SOUTH = (0.0, 0.0, 100.0, 0.0)
OTHERS = [ln for ln in _lines(LOT) if ln != SOUTH and ln != (100.0, 0.0, 0.0, 0.0)]
#: The pod 80 x 25 ft, 20 ft back, its 12 ft lane on the east flank, the court behind.
SQUARE = dict(
    room=shapely.box(5, 20, 97, 90),
    building=shapely.box(5, 20, 85, 45),
    lane=shapely.box(85, 20, 97, 45),
    court=shapely.box(5, 45, 97, 90),
)


def test_a_straight_run_that_meets_the_street_is_kept_as_it_was() -> None:
    plan = _plan(**SQUARE)
    bare = corridors(plan, LOT, angle_deg=0.0)
    got = corridors(plan, LOT, angle_deg=0.0, lines=_lines(LOT), streets=[SOUTH])
    assert len(got) == len(bare) == 1
    assert got[0].equals(bare[0])
    assert got[0].bounds == pytest.approx((85, 0, 97, 20), abs=0.2)
    assert reaches_street(plan, LOT, angle_deg=0.0, lines=_lines(LOT), streets=[SOUTH]) is True


def test_a_plan_facing_a_side_line_is_driven_to_the_street() -> None:
    # 1S111CA05300's shape: the street on the east (x = 150); the building's
    # street face, and its lane, turned to the north line, the court south of
    # it. The straight run meets only the north line.
    lot = shapely.box(0, 0, 150, 100)
    east = (150.0, 0.0, 150.0, 100.0)
    lines = _lines(lot)
    others = [ln for ln in lines if ln != east]
    plan = _plan(
        room=shapely.box(28, 10, 120, 75),
        building=shapely.box(40, 50, 120, 75),
        lane=shapely.box(28, 50, 40, 75),
        court=shapely.box(28, 10, 120, 50),
    )
    straight = corridors(plan, lot, angle_deg=0.0, lines=lines)
    assert straight and _street_contact(straight, east) == 0.0  # the old drive: to the north line
    got = corridors(plan, lot, angle_deg=0.0, lines=lines, streets=[east])
    assert len(got) == 1
    assert _street_contact(got, east) >= DRIVE_FT - 0.6
    # It keeps off the lot's other lines, and off the building.
    assert _off(got, others) >= PREFER_CLEAR_FT - 0.6
    assert got[0].intersection(Polygon(plan["building"])).area < 1.0
    assert reaches_street(plan, lot, angle_deg=0.0, lines=lines, streets=[east]) is True


def test_a_run_a_skewed_side_line_cuts_short_is_bent_to_the_street() -> None:
    # 1N128BD00800's shape: the plan turned 20 degrees on the lot, its lane on
    # the west flank, so the lane run on straight heads for the west line and
    # meets the street only at the corner.
    lot = shapely.box(0, 0, 130, 150)
    south = (0.0, 0.0, 130.0, 0.0)
    lines = _lines(lot)
    others = [ln for ln in lines if ln != south]
    plan_shapes = {k: affinity.rotate(g, -20.0, origin=(65, 75)) for k, g in dict(
        room=shapely.box(27, 35, 119, 105),
        building=shapely.box(39, 35, 119, 60),
        lane=shapely.box(27, 35, 39, 60),
        court=shapely.box(27, 60, 119, 105),
    ).items()}
    plan = _plan(**plan_shapes)
    straight = corridors(plan, lot, angle_deg=-20.0, lines=lines)
    assert straight and _street_contact(straight, south) < DRIVE_FT - 0.6
    got = corridors(plan, lot, angle_deg=-20.0, lines=lines, streets=[south])
    assert len(got) == 1
    assert _street_contact(got, south) >= DRIVE_FT - 0.6
    assert _off(got, others) >= PREFER_CLEAR_FT - 0.6


def test_parking_no_drive_can_leave_reaches_no_street() -> None:
    # A flag lot whose pole is 10 ft wide: no 12 ft drive gets from the
    # parking in the body down the pole to the street.
    lot = shapely.union_all([shapely.box(0, 60, 100, 160), shapely.box(45, 0, 55, 60)])
    lot = shapely.Polygon(lot.exterior)
    south = (45.0, 0.0, 55.0, 0.0)
    lines = _lines(lot)
    plan = _plan(
        room=shapely.box(5, 80, 97, 150),
        building=shapely.box(5, 80, 85, 105),
        lane=shapely.box(85, 80, 97, 105),
        court=shapely.box(5, 105, 97, 150),
    )
    assert reaches_street(plan, lot, angle_deg=0.0, lines=lines, streets=[south]) is False
    # The straight runs stand, as before: every check measures at least them.
    old = corridors(plan, lot, angle_deg=0.0, lines=lines)
    got = corridors(plan, lot, angle_deg=0.0, lines=lines, streets=[south])
    assert old and len(got) == len(old) and all(a.equals(b) for a, b in zip(got, old, strict=True))
    # The same lot with a 14 ft pole: the drive goes down it.
    wide = shapely.Polygon(shapely.union_all([shapely.box(0, 60, 100, 160), shapely.box(43, 0, 57, 60)]).exterior)
    street = (43.0, 0.0, 57.0, 0.0)
    got = corridors(plan, wide, angle_deg=0.0, lines=_lines(wide), streets=[street])
    assert len(got) == 1 and _street_contact(got, street) >= DRIVE_FT - 0.6


def test_without_street_lines_nothing_is_classified() -> None:
    plan = _plan(**SQUARE)
    assert reaches_street(plan, LOT, angle_deg=0.0, lines=_lines(LOT)) is None
    assert reaches_street({**plan, "fits": False}, LOT, streets=[SOUTH]) is None
    assert corridors({**plan, "fits": False}, LOT, streets=[SOUTH]) == ()


def test_the_drive_takes_the_width_it_is_given_where_no_lane_is_drawn() -> None:
    # A court beside the building (no lane), turned to face the north line:
    # the routed drive is as wide as asked.
    lot = shapely.box(0, 0, 150, 100)
    east = (150.0, 0.0, 150.0, 100.0)
    plan = _plan(
        room=shapely.box(10, 10, 130, 75),
        building=shapely.box(50, 50, 130, 75),
        lane=None,
        court=shapely.box(10, 10, 50, 75),
    )
    got = corridors(plan, lot, angle_deg=0.0, lines=_lines(lot), streets=[east], width_ft=20.0)
    assert len(got) == 1
    assert _street_contact(got, east) >= 20.0 - 0.6


# --- the lot failed where nothing reaches a street: DRIVE_NO_STREET (RED) ----

import dataclasses  # noqa: E402
import json  # noqa: E402

from flats.ingest.quadfit import DRIVE_NO_STREET_RULING, drive_street_checked, lot_from_row, screen_lot  # noqa: E402
from flats.score.screen import CLOSER_LOOK_DRIVE_NO_STREET, DRIVE_NO_STREET_CHECK, Triage  # noqa: E402
from flats.tests.test_quadfit_bridge import X0, Y0, corpus, pod, policies, row  # noqa: E402,F401
from flats.tests.test_shown_green_gates import held_on_its_own, triage_only_yellow  # noqa: E402


def _flag_lot(corpus, policies, pole_ft: float):  # noqa: F811
    """A 100 x 100 body behind a pole ``pole_ft`` wide and 60 ft long, the
    street across the pole's end; screened, then made GREEN and drawn with
    the parking in the body."""
    x0 = X0 + 50 - pole_ft / 2
    shape = shapely.Polygon(
        shapely.union_all(
            [shapely.box(X0, Y0 + 60, X0 + 100, Y0 + 160), shapely.box(x0, Y0, x0 + pole_ft, Y0 + 60)]
        ).exterior
    )
    c = list(shape.exterior.coords)
    edges = [
        [*c[i], *c[i + 1], "F" if c[i][1] == c[i + 1][1] == Y0 else "S"] for i in range(len(c) - 1)
    ]
    lot = lot_from_row(
        row(
            jurisdiction="oregon_city",
            zone="R-6",
            edges_json=json.dumps(edges),
            lot_wkb=shapely.to_wkb(shape),
            area_sqft=shape.area,
            frontage_ft=pole_ft,
            lot_width_ft=100.0,
            lot_depth_ft=160.0,
        ),
        corpus.layers,
    )
    (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)

    def green(x):
        return dataclasses.replace(x, triage=Triage.green, reasons=(), flags=(), binds=())

    drawing = {
        "fits": True,
        "room": _ring(shapely.box(X0 + 5, Y0 + 80, X0 + 97, Y0 + 150)),
        "building": _ring(shapely.box(X0 + 5, Y0 + 80, X0 + 85, Y0 + 105)),
        "lane": _ring(shapely.box(X0 + 85, Y0 + 80, X0 + 97, Y0 + 105)),
        "court": _ring(shapely.box(X0 + 5, Y0 + 105, X0 + 97, Y0 + 150)),
    }
    s = dataclasses.replace(
        s,
        screening=green(s.screening),
        signed=green(s.signed),
        drawing=drawing,
        fit=dataclasses.replace(s.fit, angle_deg=0.0),
    )
    return lot, s


def test_a_green_whose_parking_no_drive_reaches_fails_red(corpus, policies) -> None:  # noqa: F811
    """Steph 2026-12-07 (rulings.yaml 2026-12-07-no-drive-as-placed-red): no
    drive fits as the building is placed -> RED, not the 2026-12-06 hold."""
    lot, s = _flag_lot(corpus, policies, 10.0)
    got = drive_street_checked(s, lot)
    for x in (got.screening, got.signed):
        assert x.triage is Triage.red
        assert DRIVE_NO_STREET_CHECK in x.reasons
        assert CLOSER_LOOK_DRIVE_NO_STREET not in x.reasons
        (bind,) = [b for b in x.binds if b.check == DRIVE_NO_STREET_CHECK]
        # The plan's lane is 12 ft; nothing reaches the street.
        assert bind.threshold == pytest.approx(12.0) and bind.observed == 0.0
        assert "no drive 12 ft wide" in bind.source and DRIVE_NO_STREET_RULING in bind.source
    # Asked again, nothing is added twice.
    again = drive_street_checked(got, lot)
    assert again.signed.reasons.count(DRIVE_NO_STREET_CHECK) == 1
    assert sum(b.check == DRIVE_NO_STREET_CHECK for b in again.signed.binds) == 1


def test_one_green_reading_fails_both(corpus, policies) -> None:  # noqa: F811
    """A failing check fails the lot on both readings: a YELLOW screening
    beside a GREEN signed reading goes RED with it."""
    lot, s = _flag_lot(corpus, policies, 10.0)
    mixed = dataclasses.replace(s, screening=dataclasses.replace(s.screening, triage=Triage.yellow))
    got = drive_street_checked(mixed, lot)
    assert got.screening.triage is Triage.red and got.signed.triage is Triage.red


def test_a_yellow_or_red_lot_is_left_as_it_is(corpus, policies) -> None:  # noqa: F811
    from flats.ingest.quadfit import PLAN_UNDRAWN
    from flats.score.screen import CLOSER_LOOK_PLAN_UNDRAWN

    lot, s = _flag_lot(corpus, policies, 10.0)
    for colour in (Triage.yellow, Triage.red):
        held = held_on_its_own(s, colour, PLAN_UNDRAWN, CLOSER_LOOK_PLAN_UNDRAWN)
        assert drive_street_checked(held, lot) is held


def test_a_map_green_lot_whose_triage_is_not_green_is_measured(corpus, policies) -> None:  # noqa: F811
    """GREEN on the map, its triage not: measured now (court-setback lane
    2026-12-17; the lost-green-fix read's never-measured gates)."""
    from flats.score.flags import Colour

    lot, s = _flag_lot(corpus, policies, 10.0)
    got = drive_street_checked(triage_only_yellow(s), lot)
    for x in (got.screening, got.signed):
        assert x.colour is Colour.red
        assert DRIVE_NO_STREET_CHECK in [b.check for b in x.binds]


def test_no_street_line_known_asks_nothing(corpus, policies) -> None:  # noqa: F811
    """Where no street line is known the reach is None, never a fail."""
    lot, s = _flag_lot(corpus, policies, 10.0)
    assert reaches_street(s.drawing, lot.lot_geom, angle_deg=0.0, lines=(), streets=()) is None


def test_the_fail_is_said_in_words_and_cited() -> None:
    from app.api.routers.ui_flats import _REASON_WORDS
    from flats import rulings
    from flats.score import cites

    assert DRIVE_NO_STREET_RULING in cites.register().binds[DRIVE_NO_STREET_CHECK].ruling
    assert DRIVE_NO_STREET_RULING in {e.id for e in rulings.load()}
    assert "no way in" in _REASON_WORDS[DRIVE_NO_STREET_CHECK]


def test_a_green_whose_drawn_lane_runs_to_the_street_is_left_green(corpus, policies) -> None:  # noqa: F811
    lot, s = _flag_lot(corpus, policies, 16.0)
    # The building stood so its lane lines up with the pole.
    s = dataclasses.replace(s, drawing={
        "fits": True,
        "building": _ring(shapely.box(X0 + 56, Y0 + 80, X0 + 81, Y0 + 160)),
        "lane": _ring(shapely.box(X0 + 44, Y0 + 80, X0 + 56, Y0 + 160)),
        "court": None,
    })
    assert drive_street_checked(s, lot) is s
    # Nothing drawn: not this check's (MEASURE-PLAN-UNDRAWN asks it).
    bare = dataclasses.replace(s, drawing=None)
    assert drive_street_checked(bare, lot) is bare


# --- a plan passes only on the drive it draws (FOLLOWUPS 355) -----------------

from flats.ingest.quadfit import DRIVE_UNDRAWN, STRIP_ROUTE_KEY, drive_needs_route, shown_drawing  # noqa: E402
from flats.score.screen import CLOSER_LOOK_DRIVE_UNDRAWN  # noqa: E402


def test_a_green_only_a_routed_drive_reaches_is_held(corpus, policies) -> None:  # noqa: F811
    """The pole is wide enough for a drive, but the drawn lane does not line
    up with it: a drive could be bent to it and the drawing shows none."""
    lot, s = _flag_lot(corpus, policies, 16.0)
    assert drive_needs_route(s, lot)
    got = drive_street_checked(s, lot)
    for x in (got.screening, got.signed):
        assert x.triage is Triage.yellow and not x.binds
        assert CLOSER_LOOK_DRIVE_UNDRAWN in x.reasons
        assert [f.code for f in x.flags] == [DRIVE_UNDRAWN]
    # The search for another spot is told (:mod:`flats.ingest.drive_elsewhere`).
    assert got.drive_held
    assert drive_street_checked(got, lot) is got
    # The same drive drawn: the plan shows its way in.
    (run,) = corridors(
        s.drawing, lot.lot_geom, angle_deg=0.0,
        lines=[(e.x1, e.y1, e.x2, e.y2) for e in lot.edges.edges], streets=[(X0 + 42, Y0, X0 + 58, Y0)],
    )
    route = {"building": s.drawing["building"], "drive": _ring(run)}
    drawn = dataclasses.replace(s, drawing={**s.drawing, STRIP_ROUTE_KEY: route})
    assert drive_street_checked(drawn, lot) is drawn
    # Drawn past another building, it is not this plan's.
    stale = dataclasses.replace(s, drawing={**s.drawing, STRIP_ROUTE_KEY: {**route, "building": None}})
    assert drive_street_checked(stale, lot).signed.triage is Triage.yellow


@pytest.mark.parametrize("y", [0.0, 0.3, 5.0, -0.3])
def test_a_lane_on_the_street_line_is_its_own_way_in(y) -> None:
    """Portland RX and CM1 (no front yard): the building and its lane end on
    the street line, no ground is left to run a drive over, and the lot was
    held for drawing none (FOLLOWUPS 373)."""
    from flats.fit.front_drive import straight

    lot, street = shapely.box(0, 0, 100, 200), (0, 0, 100, 0)
    how = {"angle_deg": 0.0, "lines": [street, (100, 0, 100, 200), (100, 200, 0, 200), (0, 200, 0, 0)]}
    plan = {
        "fits": True,
        "building": _ring(shapely.box(15, y, 71, y + 36)),
        "lane": _ring(shapely.box(71, y, 83, y + 36)),
        "court": _ring(shapely.box(15, y + 36, 83, y + 87)),
    }
    (run,) = straight(plan, lot, streets=[street], lane_alone=True, **how)
    assert (run.bounds[0], run.bounds[2]) == pytest.approx((71, 83)) and run.bounds[1] == pytest.approx(0)
    # The same lane ending on a neighbour's line is no way in.
    assert not straight(plan, lot, streets=[(0, 0, 60, 0)], lane_alone=True, **how)
    # A court with no lane, its end on the street line at the side.
    side = {**plan, "lane": None, "court": _ring(shapely.box(15, y + 36, 100, y + 87))}
    runs = straight(side, lot, streets=[(100, 0, 100, 200)], **how)
    assert runs and all(r.bounds[2] == pytest.approx(100) for r in runs)
    assert not straight({**side, "court": _ring(shapely.box(15, y + 36, 83, y + 87))}, lot, streets=[(90, 0, 90, 5)], **how)


def _compared(lot, s, other, *, kept_red=False, last=None):
    """:func:`drive_holds_kept` where ``s``, held, loses to ``other``;
    ``last``, what the pass with the hold left for the end keeps."""
    from flats.ingest import quadfit as q

    asked = []

    def run(some):
        asked.append(q._DRIVE_HOLDS.get().waits)
        got = drive_street_checked(s, lot)
        if asked[-1] and last is not None:
            return [last]
        return [got if q._colour_rank(got) == 2 and not kept_red else other]

    (out,) = q.drive_holds_kept(lot, [s.design], run)
    return out, asked


def test_a_plan_held_for_no_drive_is_not_lost_to_a_red_one(corpus, policies) -> None:  # noqa: F811
    """32E08AC13100, 1S3E13DB  -02601 and 1N231AA00200 read RED: the plan
    held lost to one that ended RED (FOLLOWUPS 373, the rule of 329)."""
    from flats.score.flags import Colour

    lot, s = _flag_lot(corpus, policies, 16.0)
    red = held_on_its_own(s, Triage.red, "", "")
    out, asked = _compared(lot, s, red)
    assert asked == [False, True]
    assert out.signed.colour is Colour.yellow and out.screening.colour is not Colour.green
    assert CLOSER_LOOK_DRIVE_UNDRAWN in out.signed.reasons and out.drive_held
    # RED with the hold left for the end too: measured to miss, it stays RED.
    out, asked = _compared(lot, s, red, kept_red=True)
    assert asked == [False, True] and out is red
    # The plan kept there draws its drive: another reading's was held, so it
    # is YELLOW for that, never GREEN.
    _, drawn = _end_on(corpus, policies)
    drawn = dataclasses.replace(drawn, screened_on=_end_on(corpus, policies)[0])
    out, _ = _compared(lot, s, red, last=drawn)
    assert out.signed.colour is Colour.yellow and out.screening.colour is not Colour.green
    assert "LOT-READING-UNSETTLED" in {f.code for f in out.signed.flags}
    # Lost to a plan not RED, or nothing held: one screen, as before.
    near = held_on_its_own(s, Triage.yellow, "FOUNDATION-NEAR-CAP", "FACT_UNOBSERVED")
    out, asked = _compared(lot, s, near)
    assert asked == [False] and out is near


def _end_on(corpus, policies, court_y0: float = 30.0):  # noqa: F811
    """A 100 x 150 lot, the street along its south: the building stood end to
    the street, its lane pointed at the west line, the court east of it from
    ``court_y0`` ft back opening straight on the street."""
    shape = shapely.box(X0, Y0, X0 + 100, Y0 + 150)
    c = list(shape.exterior.coords)
    edges = [[*c[i], *c[i + 1], "F" if c[i][1] == c[i + 1][1] == Y0 else "S"] for i in range(len(c) - 1)]
    lot = lot_from_row(
        row(
            jurisdiction="oregon_city", zone="R-6", edges_json=json.dumps(edges), lot_wkb=shapely.to_wkb(shape),
            area_sqft=shape.area, frontage_ft=100.0, lot_width_ft=100.0, lot_depth_ft=150.0,
        ),
        corpus.layers,
    )
    (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)

    def green(x):
        return dataclasses.replace(x, triage=Triage.green, reasons=(), flags=(), binds=())

    y = Y0 + court_y0
    drawing = {
        "fits": True,
        "building": _ring(shapely.box(X0 + 15, y, X0 + 40, y + 80)),
        "lane": _ring(shapely.box(X0 + 15, y + 80, X0 + 40, y + 92)),
        "court": _ring(shapely.box(X0 + 40, y, X0 + 88, y + 92)),
    }
    # The city spaces driveways: the whole front reads clear.
    lot = dataclasses.replace(lot, driveway_spacing_at=((((X0, Y0, X0 + 100, Y0),), "clear", (), None),))
    return lot, dataclasses.replace(
        s, lot=lot, screening=green(s.screening), signed=green(s.signed), drawing=drawing,
        fit=dataclasses.replace(s.fit, fits=True, angle_deg=90.0),
        envelope=dataclasses.replace(s.envelope, geom=shapely.box(X0 + 5, Y0 + 20, X0 + 95, Y0 + 130)),
    )


def test_a_court_that_opens_straight_on_the_street_is_given_its_drive(corpus, policies) -> None:  # noqa: F811
    lot, s = _end_on(corpus, policies)
    lines = [(e.x1, e.y1, e.x2, e.y2) for e in lot.edges.edges]
    south = [(X0, Y0, X0 + 100, Y0)]
    # The way in every check reads: the court's band, straight to the street.
    (band,) = corridors(s.drawing, lot.lot_geom, angle_deg=90.0, lines=lines, streets=south)
    assert band.bounds == pytest.approx((X0 + 40, Y0, X0 + 88, Y0 + 30), abs=0.2)
    assert not drive_needs_route(s, lot)
    got = drive_street_checked(s, lot)
    assert got.signed.triage is Triage.green and got.signed.flags == ()
    drive = Polygon(shown_drawing(got.drawing)["drive"])
    x0, y0, x1, y1 = drive.bounds
    assert y0 == pytest.approx(Y0, abs=0.2) and y1 == pytest.approx(Y0 + 30, abs=0.2)
    # A drive's width, in the court's band, touching no building.
    assert x0 >= X0 + 40 and x1 <= X0 + 88.1 and 9.0 <= x1 - x0 <= 24.0
    assert drive.intersection(Polygon(s.drawing["building"])).area < 1.0
    # Nothing else of the drawing moves.
    assert {k: v for k, v in got.drawing.items() if k != STRIP_ROUTE_KEY} == s.drawing


def test_a_court_whose_way_out_is_not_proven_is_held(corpus, policies) -> None:  # noqa: F811
    # Ground the drive may not pave across the whole of the court's way out.
    lot, s = _end_on(corpus, policies)
    carve = shapely.box(X0, Y0 + 10, X0 + 100, Y0 + 15)
    s = dataclasses.replace(s, lot=dataclasses.replace(s.lot, carve=carve))
    got = drive_street_checked(s, lot)
    assert got.signed.triage is Triage.yellow and CLOSER_LOOK_DRIVE_UNDRAWN in got.signed.reasons
    assert STRIP_ROUTE_KEY not in got.drawing


def test_the_clear_vision_areas_are_read_at_the_drive_drawn(corpus, policies, monkeypatch) -> None:  # noqa: F811
    from types import SimpleNamespace

    from flats.geom import sight_triangle as sight
    from flats.ingest.quadfit import sight_corner_court_checked, sight_driveway_checked, way_in_drawn
    from flats.rules.model import SightRule

    lot, s = _end_on(corpus, policies)
    got = way_in_drawn(s, lot)
    assert got.signed is s.signed and got.screening is s.screening
    drive = Polygon(shown_drawing(got.drawing)["drive"])
    read = []
    monkeypatch.setattr(sight, "drive_mouth", lambda shape, *a: read.append(shape))
    rule = SightRule(status="read", kind="edge", legs_ft=(15.0,), basis="lot_line", note="x" * 40)
    asked = dataclasses.replace(lot, clear_vision=SimpleNamespace(driveway=rule, corner=None))
    held = sight_driveway_checked(got, asked, policy=policies[0], relief=policies[1])
    # No street line known for it: held, never passed over (FOLLOWUPS 373).
    assert held.facts.sight_driveway_unread and not held.facts.sight_driveway_doubt
    assert [shape.equals(drive) for shape in read] == [True]

    monkeypatch.setattr(sight, "corner_areas", lambda *a: SimpleNamespace(high="area", reason=None, cite=""))
    monkeypatch.setattr(sight, "reaches", lambda area, shape, lot: read.append(shape) or False)
    corner = SimpleNamespace(vehicles=False, driveways=True)
    asked = dataclasses.replace(lot, clear_vision=SimpleNamespace(driveway=None, corner=corner))
    sight_corner_court_checked(got, asked, policy=policies[0], relief=policies[1])
    assert any(shape.equals(drive) for shape in read[1:])


def test_a_drive_across_a_barred_setback_is_not_drawn(corpus, policies, monkeypatch) -> None:  # noqa: F811
    from types import SimpleNamespace

    from flats.geom import access_setback

    lot, s = _end_on(corpus, policies)
    crossed = []
    monkeypatch.setattr(access_setback, "place_for", lambda *a: SimpleNamespace(depth_ft=5.0))
    monkeypatch.setattr(access_setback, "barred_lines", lambda edges, shape, *a: crossed.append(shape) or ("line",))
    got = drive_street_checked(s, lot)
    assert crossed and crossed[0].bounds[1] == pytest.approx(Y0, abs=0.2)
    assert CLOSER_LOOK_DRIVE_UNDRAWN in got.signed.reasons and STRIP_ROUTE_KEY not in got.drawing


def test_the_grade_is_read_along_the_drive_drawn(corpus, policies) -> None:  # noqa: F811
    from types import SimpleNamespace

    from flats.ingest.quadfit import slope_checked

    lot, s = _end_on(corpus, policies)
    lines = []
    terrain = SimpleNamespace(
        grade=lambda pads: SimpleNamespace(pct=2.0, source="dem1m"),
        profile=lambda line, width: lines.append(line),
    )
    slope_checked(
        s, lot, terrain, rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0, roads=None,
    )
    (line,) = lines
    # From the street at the south, not along the lane at the building's far end.
    assert line.bounds[1] == pytest.approx(Y0, abs=0.2) and line.length >= 10.0
    assert line.bounds[2] - line.bounds[0] == pytest.approx(0.0, abs=0.2)


def test_the_undrawn_hold_is_said_in_words_and_cited() -> None:
    from app.api.routers.ui_flats import _REASON_WORDS
    from flats.score import cites

    assert "no driveway" in _REASON_WORDS[CLOSER_LOOK_DRIVE_UNDRAWN]
    assert "drawn lane" in cites.register().flags[DRIVE_UNDRAWN].measure


def test_a_run_left_out_for_the_street_it_cannot_reach_was_never_kept():
    """rel29-speed: :class:`flats.fit.front_drive.Crossing` drops a run before
    it is cut to the lot only where :func:`flats.fit.front_drive._meeting`
    would have dropped it."""
    import random

    import shapely
    from shapely import affinity

    from flats.fit import front_drive as fd

    rng, kept, dropped = random.Random(29), 0, 0
    for _ in range(400):
        turn = rng.choice((0.0, 90.0, rng.uniform(0, 180)))
        lot = affinity.rotate(shapely.box(0, 0, 120, 160), turn, origin=(0, 0))
        ring = [p[:2] for p in lot.exterior.coords]
        streets = tuple((*ring[i], *ring[i + 1]) for i in rng.sample(range(4), rng.choice((1, 2))))
        x, y = rng.uniform(5, 45), rng.uniform(5, 60)
        off = turn + rng.choice((0.0, rng.uniform(-8, 8)))
        if rng.random() < 0.3:
            y, off = 0.0, turn  # the building on the lot's own line (FOLLOWUPS 373)

        def at(*b, off=off):
            return affinity.rotate(shapely.box(*b), off, origin=(0, 0))

        building, court = at(x, y, x + 60, y + 35), at(x, y + 35, x + 60, y + 78)
        lane = rng.choice((None, at(x + 60, y, x + 72, y + 35)))
        lines = [shapely.LineString((s[:2], s[2:])) for s in streets]
        street, wide = shapely.union_all(lines), 12.0
        for one in (None, wide):
            how = (building, lane, court, None, lot, None, one)
            want = fd._meeting(fd._straight(*how), street, wide)
            runs = fd._straight(*how, fd.Crossing(lines, wide - fd.TOL_FT))
            got = fd._meeting(runs, street, wide)
            assert [g.wkb for g in got] == [w.wkb for w in want]
            kept += len(want)
            dropped += len(fd._straight(*how)) - len(runs)
    assert kept > 500 and dropped > 5000
