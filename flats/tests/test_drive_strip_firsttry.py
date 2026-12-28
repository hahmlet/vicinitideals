"""Every kept plan's drive is measured against the planted strip and the steps
(drive-strip-firsttry, 2026-12-12; false-GREEN round 6 on run 144).

Two faults:

* **The strip on a first try.** Where Steph ruled the planted strip designed
  into the plan (rulings.yaml ``2026-12-05-planted-strip-designed-in-*``:
  "where the strip stops the plan fitting, the rule fails"), the drawn court,
  lane and drive were measured against it only on the second reading
  :func:`flats.ingest.quadfit.strip_waived` asks of a plan that MISSED. A plan
  that passed first time never had its drive measured: 1S201CD07900
  (Washington County R-5, a cul-de-sac pie lot) went GREEN with its only drive
  passing the building in a 15.9 ft gap -- 12 ft of drive and a 5 ft strip,
  short by 1.1 ft. :func:`flats.ingest.quadfit.strip_drive_checked` now
  measures every kept GREEN plan there.
* **The steps beside a routed drive** (latent, 1S3E06BA -05000). Where the
  lane does not run to a street the screen routes the drive over the lot,
  clear of the building -- but the stair-room test
  (:func:`flats.ingest.foundation_cap.stair_room_of`) never looked at that
  drive, so a drive past a door face in a strip narrower than the steps' run
  plus the drive would have passed. It now reads the drive
  (:func:`flats.ingest.quadfit.steps_drive_of`), routed round the steps where
  the lot has room.
"""

from __future__ import annotations

import dataclasses
import json
from types import SimpleNamespace

import pytest
import shapely

from flats.fit.front_drive import routed, straight
from flats.foundation import model
from flats.foundation import settings as foundation_settings
from flats.foundation.frame import frame
from flats.geom.edges import Edge, EdgeClass
from flats.ingest import foundation_cap as fc
from flats.ingest.quadfit import (
    DRIVE_STRIP_FLAG,
    DRIVE_STRIP_TIGHT_FLAG,
    STRIP_DESIGNED_IN_RULINGS,
    STRIP_MOVES,
    lot_from_row,
    screen_lot,
    steps_drive_of,
    strip_drawn_reading,
    strip_drive_checked,
)
from flats.score import flags as flag_plan
from flats.score.screen import CLOSER_LOOK_DRIVE_STRIP, DRIVE_STRIP_CHECK, Triage
from flats.tests.test_quadfit_bridge import X0, Y0, corpus, pod, policies, row  # noqa: F401
from flats.tests.test_shown_green_gates import held_on_its_own, triage_only_yellow

pytestmark = pytest.mark.unit


def _ring(geom) -> list[list[float]]:
    return [list(c) for c in geom.exterior.coords]


# --- 1. the strip on a first-try plan --------------------------------------------


def _washco(corpus, policies, *, width: float, building_x0: float):  # noqa: F811
    """A ``width`` x 160 Washington County R-5 lot, its only street along the
    south line. The pod stands east-west across the lot 40 ft back from the
    street, ``building_x0`` off the west line, so the court behind it reaches
    the street only past its west end (the east gap is narrower than any
    drive): fg6 lot 27's shape, unrolled. Screened, then made a first-try
    GREEN and drawn as the fit would."""
    shape = shapely.box(X0, Y0, X0 + width, Y0 + 160)
    c = list(shape.exterior.coords)
    edges = [[*c[i], *c[i + 1], "F" if c[i][1] == c[i + 1][1] == Y0 else "S"] for i in range(len(c) - 1)]
    lot = lot_from_row(
        row(
            TLID="1S201CD07900",
            jurisdiction="washington_unincorporated",
            zone="R-5",
            edges_json=json.dumps(edges),
            lot_wkb=shapely.to_wkb(shape),
            area_sqft=shape.area,
            frontage_ft=width,
            lot_width_ft=width,
            lot_depth_ft=160.0,
        ),
        corpus.layers,
    )
    (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)

    def green(x):
        return dataclasses.replace(x, triage=Triage.green, reasons=(), flags=(), binds=())

    b0 = X0 + building_x0
    drawing = {
        "fits": True,
        "room": _ring(shapely.box(X0 + 5, Y0 + 40, X0 + width - 5, Y0 + 120)),
        "building": _ring(shapely.box(b0, Y0 + 40, b0 + 80, Y0 + 65)),
        "lane": None,
        "court": _ring(shapely.box(X0 + 5, Y0 + 65, X0 + width - 5, Y0 + 120)),
    }
    s = dataclasses.replace(
        s, screening=green(s.screening), signed=green(s.signed), drawing=drawing,
        fit=dataclasses.replace(s.fit, angle_deg=0.0),
    )
    return lot, s


def test_the_zone_designs_the_strip_in(corpus, policies) -> None:  # noqa: F811
    lot, s = _washco(corpus, policies, width=100.0, building_x0=15.9)
    assert s.rules.get("parking_lot_line_buffer_binds") is True
    assert s.rules.get("parking_lot_line_buffer_ft") == 5.0
    # The court stands the strip's width off both side lines: only the drive
    # can miss it.
    got = strip_drawn_reading(s, lot, s.rules, tol_ft=0.5)
    assert got.court_ft == pytest.approx(5.0, abs=0.01) and got.lane_ft is None


def test_a_first_try_green_whose_drive_misses_the_strip_by_a_foot_is_red(corpus, policies) -> None:  # noqa: F811
    """1S201CD07900: 15.9 ft beside the building for a 12 ft drive leaves
    3.9 ft of a 5 ft strip -- 1.1 ft short, past the fit's half foot: RED."""
    lot, s = _washco(corpus, policies, width=100.0, building_x0=15.9)
    got = strip_drawn_reading(s, lot, s.rules, tol_ft=0.5)
    assert got.drive_ft == pytest.approx(3.9, abs=0.6)
    assert got.short_ft > 0.5
    out = strip_drive_checked(s, lot, policies[0])
    for x in (out.screening, out.signed):
        assert x.triage is Triage.red
        assert DRIVE_STRIP_CHECK in x.reasons
        (bind,) = [b for b in x.binds if b.check == DRIVE_STRIP_CHECK]
        assert bind.threshold == 5.0 and bind.observed < 4.5
        assert STRIP_DESIGNED_IN_RULINGS[0] in bind.source
    # Asked again, nothing is added twice.
    again = strip_drive_checked(out, lot, policies[0])
    assert again is out or sum(b.check == DRIVE_STRIP_CHECK for b in again.signed.binds) == 1
    # The strip's readings (strip_waived, stalls_assigned) may still try.
    assert DRIVE_STRIP_CHECK in STRIP_MOVES


def test_a_lane_that_points_at_no_street_keeps_its_route_drawn(corpus, policies) -> None:  # noqa: F811
    """FOLLOWUPS 355: the court's own band runs straight to the street clear
    of the strip, but the plan draws no drive there: the route is still found
    and drawn, not passed over for a run nobody sees."""
    from flats.ingest.quadfit import STRIP_ROUTE_KEY

    lot, s = _washco(corpus, policies, width=100.0, building_x0=15.9)
    s = dataclasses.replace(s, fit=dataclasses.replace(s.fit, angle_deg=90.0), drawing={
        "fits": True,
        "building": _ring(shapely.box(X0 + 15, Y0 + 30, X0 + 40, Y0 + 110)),
        "lane": _ring(shapely.box(X0 + 15, Y0 + 110, X0 + 40, Y0 + 122)),
        "court": _ring(shapely.box(X0 + 40, Y0 + 30, X0 + 88, Y0 + 122)),
    })
    got = strip_drawn_reading(s, lot, s.rules, tol_ft=0.5)
    assert got.drive_routed and got.drive_ft + 1e-6 >= 5.0
    out = strip_drive_checked(s, lot, policies[0])
    assert out.signed.triage is Triage.green and out.drawing[STRIP_ROUTE_KEY]["drive"]


def test_the_screens_own_route_would_have_passed_it(corpus, policies) -> None:  # noqa: F811
    """Why it went GREEN: the drive the screen routes keeps only half its
    width off the lines (and may graze the wall by the raster's slack), so it
    reaches the street; nothing asked it for the strip."""
    from flats.fit.front_drive import reaches_street
    from flats.ingest.quadfit import _drive_lines

    lot, s = _washco(corpus, policies, width=100.0, building_x0=15.9)
    how = _drive_lines(s, lot)
    assert reaches_street(s.drawing, lot.lot_geom, angle_deg=0.0, **how) is True
    assert straight(s.drawing, lot.lot_geom, angle_deg=0.0, **how) == ()
    assert routed(s.drawing, lot.lot_geom, keep_ft=5.0, **how) is None


def test_a_comfortably_wide_gap_stays_green(corpus, policies) -> None:  # noqa: F811
    """19 ft beside the building: a 12 ft drive and the 5 ft strip with 2 ft
    to spare. The plan stands as it was."""
    lot, s = _washco(corpus, policies, width=110.0, building_x0=19.0)
    got = strip_drawn_reading(s, lot, s.rules, tol_ft=0.5)
    assert got.drive_ft >= 5.0 - 1e-6 and got.drive_routed
    out = strip_drive_checked(s, lot, policies[0])
    # The colour stands; the drawing carries the routed drive the strip was
    # measured on, for the row to draw (rel21b move read, finding 4).
    assert out.signed == s.signed and out.screening == s.screening
    assert set(out.drawing) - set(s.drawing) == {"strip_route"}


def test_a_miss_inside_the_fits_tolerance_keeps_its_colour_with_a_note(corpus, policies) -> None:  # noqa: F811
    """A gap a raster cell short of 17 ft: the strip short by no more than
    the fit's half foot. It was held YELLOW here until the rel20 move read
    (24 greens lost, F1); Steph's tight-fit ruling (rulings.yaml
    ``2026-09-25-tight-fit-green``) makes it GREEN with a note, never RED.
    ``test_lost_green_fix.py`` holds the rest."""
    lot, s = _washco(corpus, policies, width=100.0, building_x0=16.7)
    got = strip_drawn_reading(s, lot, s.rules, tol_ft=0.5)
    assert 0.0 < got.short_ft <= 0.5 + 1e-6
    out = strip_drive_checked(s, lot, policies[0])
    for x in (out.screening, out.signed):
        assert x.triage is Triage.green
        assert CLOSER_LOOK_DRIVE_STRIP not in x.reasons and DRIVE_STRIP_CHECK not in x.reasons
        assert [f.code for f in x.flags] == [DRIVE_STRIP_TIGHT_FLAG]


def test_a_place_with_no_strip_designed_in_is_not_asked(corpus, policies) -> None:  # noqa: F811
    lot, s = _washco(corpus, policies, width=100.0, building_x0=15.9)

    class _Off(dict):
        def get(self, name, default=None):
            return False if name == "parking_lot_line_buffer_binds" else s.rules.get(name, default)

    off = dataclasses.replace(s, rules=_Off())
    assert strip_drive_checked(off, lot, policies[0]) is off


def test_a_yellow_or_red_lot_is_left_as_it_is(corpus, policies) -> None:  # noqa: F811
    """Held on something of its own (a flag at the yellow line, a bind): not
    GREEN on its triage or on the map, so not asked."""
    lot, s = _washco(corpus, policies, width=100.0, building_x0=15.9)
    for colour in (Triage.yellow, Triage.red):
        held = held_on_its_own(s, colour, DRIVE_STRIP_FLAG, CLOSER_LOOK_DRIVE_STRIP)
        assert strip_drive_checked(held, lot, policies[0]) is held


def test_a_map_green_lot_whose_triage_is_not_green_is_measured(corpus, policies) -> None:  # noqa: F811
    """GREEN on the map, its triage not (a lowered fact): measured now
    (court-setback lane 2026-12-17; the lost-green-fix read's never-measured
    gates). Before, it stood GREEN with its drive 1.1 ft into the strip."""
    lot, s = _washco(corpus, policies, width=100.0, building_x0=15.9)
    out = strip_drive_checked(triage_only_yellow(s), lot, policies[0])
    for x in (out.screening, out.signed):
        assert x.colour is flag_plan.Colour.red
        assert DRIVE_STRIP_CHECK in [b.check for b in x.binds]


def test_unmeasurable_is_never_green(corpus, policies) -> None:  # noqa: F811
    """No lot lines to measure against: held YELLOW, never a pass on a guess."""
    lot, s = _washco(corpus, policies, width=110.0, building_x0=19.0)
    blind = dataclasses.replace(lot, edges=None)
    out = strip_drive_checked(s, blind, policies[0])
    assert out.signed.triage is Triage.yellow and CLOSER_LOOK_DRIVE_STRIP in out.signed.reasons


def test_the_new_reasons_are_said_in_words_and_cited() -> None:
    from app.api.routers.ui_flats import _REASON_WORDS
    from flats.score import cites

    assert "planted strip" in _REASON_WORDS[DRIVE_STRIP_CHECK]
    assert "planted strip" in _REASON_WORDS[CLOSER_LOOK_DRIVE_STRIP]
    reg = cites.register()
    assert STRIP_DESIGNED_IN_RULINGS[0] in reg.binds[DRIVE_STRIP_CHECK].ruling
    assert STRIP_DESIGNED_IN_RULINGS[0] in reg.flags[DRIVE_STRIP_FLAG].ruling


# --- 2. the steps beside a routed drive --------------------------------------------


def _edge(x1, y1, x2, y2, cls) -> Edge:
    import math

    return Edge(x1=x1, y1=y1, x2=x2, y2=y2, length_ft=math.dist((x1, y1), (x2, y2)), bearing_deg=0.0, cls=cls)


#: An 80 x 25 building with its door face along the south (y = 0) and the
#: court behind it; doors at 20 and 60 ft.
RING = [[0.0, 0.0], [80.0, 0.0], [80.0, 25.0], [0.0, 25.0], [0.0, 0.0]]
COURT = shapely.box(0.0, 25.0, 92.0, 72.0)


def _door(face: str, x_ft: float, units: int) -> model.DoorResult:
    return model.DoorResult(face, x_ft, 30.0, units + 1, 0.0, False, False, 0.0, units=units)


def _routed_past_the_doors(front_ft: float):
    """1S3E06BA -05000's shape: a lot from 10 ft west of the building to
    20 ft east of it, its south line ``front_ft`` in front of the door face.
    The street touches only the south line's west 20 ft, and the west gap
    (10 ft) takes no drive: the drive leaves the court down the east gap and
    runs west along the door face to the street."""
    lot = shapely.box(-10.0, -front_ft, 100.0, 90.0)
    y = -front_ft
    edges = (
        _edge(-10.0, y, 10.0, y, EdgeClass.front),
        _edge(10.0, y, 100.0, y, EdgeClass.side),
        _edge(100.0, y, 100.0, 90.0, EdgeClass.side),
        _edge(100.0, 90.0, -10.0, 90.0, EdgeClass.rear),
        _edge(-10.0, 90.0, -10.0, y, EdgeClass.side),
    )
    plan = {
        "fits": True,
        "building": _ring(shapely.Polygon(RING)),
        "lane": None,
        "court": _ring(COURT),
    }
    design = SimpleNamespace(parking=SimpleNamespace(parks=True, lane_width_ft=12.0))
    s = SimpleNamespace(
        drawing=plan, design=design, fit=SimpleNamespace(angle_deg=0.0), street_edges=None, rules={},
        lot=SimpleNamespace(facts=SimpleNamespace(alley=None)),
    )
    q = SimpleNamespace(edges=SimpleNamespace(edges=edges), lot_geom=lot, access=(), steep=None, carve=None)
    return s, q, lot


def _room(doors, *, front_ft: float):
    s_, q, lot = _routed_past_the_doors(front_ft)
    st = foundation_settings.load()
    fr = frame(RING, ((-50.0, -front_ft, 150.0, -front_ft),))
    return fc.stair_room_of(
        fr, SimpleNamespace(doors=doors), st, lot=lot, court=_ring(COURT), lane=None, standoff_ft=5.0,
        beside=False, drive=steps_drive_of(s_, q),
    )


def test_steps_in_a_strip_too_narrow_for_them_and_the_drive_land_on_it() -> None:
    """14 ft in front of the door face: a 2-riser unit runs ~4.4 ft, leaving
    ~9.6 ft for a 12 ft drive. No route round: the steps land on the drive,
    and the next placement keeps the face their run and the drive inside
    the lot."""
    st = foundation_settings.load()
    run = model.unit_run_in(2, st) / 12.0
    got = _room([_door("front", 20.0, 2), _door("front", 60.0, 2)], front_ft=14.0)
    kinds = {(h["door"], h["hits"]) for h in got["hits"]}
    assert ("front door 1", fc.DRIVE) in kinds or ("front door 2", fc.DRIVE) in kinds
    assert got["need"]["lot_ft"] == pytest.approx(run + 12.0, abs=0.01)
    assert "onto the drive to the street" in fc._hit_words(got["hits"])


def test_a_strip_wide_enough_routes_the_drive_round_the_steps() -> None:
    """24 ft in front: the drive runs past the steps with room to spare."""
    got = _room([_door("front", 20.0, 2), _door("front", 60.0, 2)], front_ft=24.0)
    assert [h for h in got["hits"] if h["hits"] == fc.DRIVE] == []


def test_without_a_drive_the_test_reads_as_before() -> None:
    s_, q, lot = _routed_past_the_doors(14.0)
    st = foundation_settings.load()
    fr = frame(RING, ((-50.0, -14.0, 150.0, -14.0),))
    got = fc.stair_room_of(
        fr, SimpleNamespace(doors=[_door("front", 20.0, 2)]), st, lot=lot, court=_ring(COURT), lane=None,
        standoff_ft=5.0, beside=False,
    )
    assert got["hits"] == []


def test_the_drive_the_steps_are_read_against_is_the_routed_one() -> None:
    """Sanity on the shape: without the steps, the screen's drive reaches the
    street along the door face (so the old test could not see it)."""
    s_, q, lot = _routed_past_the_doors(14.0)
    drive = steps_drive_of(s_, q)
    shape, wide = drive(shapely.box(200.0, 200.0, 201.0, 201.0))  # steps far away
    assert wide == pytest.approx(12.0)
    assert shape.intersects(shapely.box(0.0, -14.0, 80.0, 0.0))
