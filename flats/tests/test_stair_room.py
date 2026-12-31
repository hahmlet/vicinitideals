"""Room for the precast steps at the doors (FOLLOWUPS 213; Steph 2026-11-20).

rulings.yaml ``2026-11-20-stair-room-reserved``: placement keeps a strip
between each door face and the drawn court or lane as deep as the face's
steps need, and keeps every stair inside the lot.
``2026-11-20-stair-no-room-red-flag``: where there still is no room, RED with
a flag naming the door, what it lands on and by how much.

Covered here: where a unit lands (:func:`flats.ingest.foundation_cap.
stair_room_of`), the room kept (:meth:`flats.designs.model.Design.reserving`,
the fit's wider room, the drawing's strip and lot test), the answer
(:func:`~flats.ingest.foundation_cap.next_room`, ``no_room``, ``reconciled``)
and the screen's loop (:func:`flats.ingest.quadfit.foundation_checked`), worked
once on the answer every search kept (fd8-fix).
"""

from __future__ import annotations

import dataclasses
import json
from types import SimpleNamespace

import pytest
import shapely

from flats.designs.model import StairRoom
from flats.fit.draw import StairLot, draw, stairs_off_lot
from flats.fit.rectangle import Fitter
from flats.foundation import model
from flats.foundation import settings as foundation_settings
from flats.foundation.frame import frame
from flats.ingest import foundation_cap as fc
from flats.ingest import stair_slide

pytestmark = pytest.mark.unit


# --- where a unit lands ---------------------------------------------------------


def _door(face: str, x_ft: float, units: int) -> model.DoorResult:
    return model.DoorResult(face, x_ft, 30.0, units + 1, 0.0, False, False, 0.0, units=units)


#: An 80 x 25 building with the street along its south face (y = 0).
RING = [[0.0, 0.0], [80.0, 0.0], [80.0, 25.0], [0.0, 25.0], [0.0, 0.0]]
STREET = ((-50.0, -20.0, 150.0, -20.0),)
#: The court flush to the rear wall, the 5 ft standoff inside it.
COURT = [[0.0, 25.0], [92.0, 25.0], [92.0, 72.0], [0.0, 72.0], [0.0, 25.0]]


def _room(doors, *, lot, court=COURT, lane=None, standoff=5.0, beside=False, fit_miss=0.0):
    s = foundation_settings.load()
    fr = frame(RING, STREET)
    return fc.stair_room_of(fr, SimpleNamespace(doors=doors), s, lot=lot, court=court, lane=lane,
                            standoff_ft=standoff, beside=beside, fit_miss_ft=fit_miss)


def test_steps_inside_the_standoff_have_room() -> None:
    """Two risers run 53 in: inside the 5 ft standoff off the rear wall, not
    on the stalls -- the court ring is drawn from the wall, standoff and all."""
    s = foundation_settings.load()
    assert model.unit_run_in(2, s) / 12 < 5.0
    got = _room([_door("back", 20.0, 2), _door("front", 20.0, 1)], lot=shapely.box(-10, -15, 100, 90))
    assert got["hits"] == []


def test_a_unit_past_the_standoff_lands_on_the_court_and_names_the_door() -> None:
    s = foundation_settings.load()
    run = model.unit_run_in(4, s) / 12  # 75 in
    got = _room([_door("back", 20.0, 4), _door("back", 60.0, 1)], lot=shapely.box(-10, -15, 100, 90))
    assert [(h["door"], h["hits"]) for h in got["hits"]] == [("back door 1", fc.COURT)]
    assert got["hits"][0]["by_ft"] == pytest.approx(run - 5.0, abs=0.3)
    assert got["need"]["court_ft"] == pytest.approx(run, abs=0.01)
    assert got["need"]["flank_ft"] == 0.0 and got["need"]["lot_ft"] == 0.0


def test_a_unit_past_the_lot_line_and_onto_a_lane() -> None:
    lot = shapely.box(-10, -2, 100, 90)  # the front lot line 2 ft off the wall
    lane = [[30.0, -10.0], [42.0, -10.0], [42.0, -0.05], [30.0, -0.05], [30.0, -10.0]]
    got = _room([_door("front", 10.0, 1), _door("front", 36.0, 1)], lot=lot, lane=lane)
    kinds = {(h["door"], h["hits"]) for h in got["hits"]}
    assert ("front door 1", fc.LOT_LINE) in kinds and ("front door 2", fc.LANE) in kinds
    assert got["need"]["lot_ft"] == pytest.approx(3.5, abs=0.01)
    assert got["need"]["flank_ft"] == pytest.approx(3.5, abs=0.01)


#: A court beside the building, flush to the long face (y = 0): the clear
#: strip, the aisle and the stalls, in that order away from the wall.
BESIDE = [[0.0, -43.0], [36.0, -43.0], [36.0, 0.0], [0.0, 0.0], [0.0, -43.0]]


def test_a_door_level_with_the_ground_keeps_its_landing_on_the_lot() -> None:
    """36 in outside every door (ORSC R311.3), with no step: read against the
    lot line alone, for it is paving (FOLLOWUPS 562, 1S2E10BA  -03901)."""
    doors = [_door("front", 20.0, 0), _door("back", 20.0, 0)]
    # The rear door opens on the court: paving on paving.
    assert _room(doors, lot=shapely.box(-10, -3, 100, 90), standoff=0.0)["hits"] == []
    (hit,) = _room(doors, lot=shapely.box(-10, -1, 100, 90))["hits"]
    assert (hit["door"], hit["hits"], hit["risers"]) == ("front door 1", fc.LOT_LINE, 0)
    assert hit["by_ft"] == pytest.approx(2.0, abs=0.2)
    room = _room(doors, lot=shapely.box(-10, -1, 100, 90))
    assert room["need"]["lot_ft"] == 3.0


def test_a_level_landing_without_room_is_yellow_never_red(green) -> None:
    hit = {"door": "front door 1", "risers": 0, "run_ft": 3.0, "hits": fc.LOT_LINE, "by_ft": 2.4}
    held = fc.no_room(_with_hits(green, hits=[hit]))
    assert held.signed.colour.value == "yellow" and not held.signed.binds
    assert "needs no step" in held.foundation["stair_room"]["words"]
    # A step within its half foot beside it changes nothing; one past it does.
    near = {"door": "back door 1", "risers": 2, "run_ft": 4.4, "hits": fc.YARD, "by_ft": 0.3}
    assert fc.no_room(_with_hits(green, hits=[hit, near])).signed.colour.value == "yellow"
    assert fc.no_room(_with_hits(green, hits=[hit, {**near, "by_ft": 1.3}])).signed.colour.value == "red"


def test_a_plan_held_on_a_level_door_is_not_traded_for_a_red_one(green) -> None:
    """1S2E16CA  -12100: the floor set lower had two level doors at the
    sidewalk; stood again, four doors' steps crossed the lot line and the lot
    read RED on that plan."""
    level = {"door": "front door 1", "risers": 0, "run_ft": 3.0, "hits": fc.LOT_LINE, "by_ft": 2.4}
    steps = {"door": "front door 1", "risers": 2, "run_ft": 4.4, "hits": fc.LOT_LINE, "by_ft": 3.5}
    first, worse = _with_hits(green, hits=[level]), fc.no_room(_with_hits(green, hits=[steps]))
    assert fc.reconciled(first, worse).signed.colour.value == "yellow"
    assert fc.reconciled(_with_hits(green, hits=[steps]), worse) is worse
    assert not fc.blocked(first) and fc.blocked(worse)


def test_steps_in_the_clear_strip_of_a_court_beside_the_building_have_room() -> None:
    """FOLLOWUPS 333 (1N2E35BB  -05300, 1N1W01DD  -08300): the band a court
    beside the building is drawn as opens with the same clear strip the court
    behind does, and steps standing on it read as landing on the parking."""
    got = _room([_door("front", 10.0, 1), _door("front", 30.0, 2)], lot=shapely.box(-10, -60, 100, 90),
                court=BESIDE, beside=True)
    assert got["hits"] == [] and set(got["need"].values()) == {0.0}


def test_a_unit_past_that_strip_lands_on_the_aisle_and_asks_only_the_rest() -> None:
    """The strip kept outside the band is what the run asks past the band's
    own: the whole run would ask the lot for that ground twice."""
    run = model.unit_run_in(4, foundation_settings.load()) / 12  # 75 in
    kw = dict(lot=shapely.box(-10, -60, 100, 90), beside=True)
    got = _room([_door("front", 10.0, 4)], court=BESIDE, **kw)
    assert [(h["hits"], h["by_ft"]) for h in got["hits"]] == [(fc.COURT, pytest.approx(run - 5.0, abs=0.3))]
    assert got["need"]["flank_ft"] == pytest.approx(run - 5.0, abs=0.01) and got["need"]["court_ft"] == 0.0
    # Stood again with that strip kept, the same unit is clear.
    off = got["need"]["flank_ft"]
    moved = [[x, y - off] for x, y in BESIDE]
    assert _room([_door("front", 10.0, 4)], court=moved, **kw)["hits"] == []
    # A band with no strip free for steps (the code's walk stands on it).
    walked = _room([_door("front", 10.0, 1)], court=BESIDE, standoff=0.0, **kw)
    assert [h["hits"] for h in walked["hits"]] == [fc.COURT]
    assert walked["need"]["flank_ft"] == pytest.approx(model.unit_run_in(1, foundation_settings.load()) / 12, abs=0.01)


def test_a_landing_the_half_foot_let_pass_asks_the_same_strip(green) -> None:
    hit = {"door": "front door 1", "risers": 4, "run_ft": 6.25, "hits": fc.COURT, "by_ft": 0.3}
    room = {"hits": [], "tight": [hit], "need": {}, "standoff_ft": 5.95}
    s = dataclasses.replace(green, foundation={"state": "fits", "stair_room": room},
                            fit=dataclasses.replace(green.fit, beside=True))
    assert fc.unforgiven(s).foundation["stair_room"]["need"]["flank_ft"] == pytest.approx(0.3)
    behind = dataclasses.replace(s, fit=green.fit)
    assert fc.unforgiven(behind).foundation["stair_room"]["need"]["court_ft"] == 6.25


# --- the room kept --------------------------------------------------------------


def _pod():
    from flats.tests.test_quadfit_bridge import pod

    return pod()


def test_reserving_raises_the_standoff_and_keeps_the_key() -> None:
    d = _pod()
    kept = d.reserving(StairRoom(court_ft=8.0, flank_ft=4.0, lot_ft=3.0, passes=1))
    assert kept.key == d.key and kept != d and hash(kept) != hash(d)
    assert kept.parking.building_gap_ft == 8.0 and kept.flank_reserve_ft == 4.0
    assert kept.parking.court_depth_ft == pytest.approx(d.parking.court_depth_ft + 8.0 - d.parking.building_gap_ft)
    # A standoff already deeper is not cut.
    assert d.reserving(StairRoom(court_ft=1.0)).parking.building_gap_ft == d.parking.building_gap_ft
    assert d.flank_reserve_ft == 0.0 and d.stairs is None


def test_the_fit_asks_the_flank_strip_across() -> None:
    d = _pod()
    fitter = Fitter(shapely.box(0, 0, 200, 200), angles=(0.0,))
    plain = fitter.fit_design(d, axis_required=True, placement=False)
    kept = fitter.fit_design(d.reserving(StairRoom(flank_ft=6.0)), axis_required=True, placement=False)
    assert kept.across_ft == pytest.approx(plain.across_ft + 6.0)


ENVELOPE = shapely.box(0, 0, 70, 120)
SOUTH = ((0.0, -2.0, 70.0, -2.0),)


def _drawn(*, flank=0.0, stairs=None, lot=None):
    fitter = Fitter(ENVELOPE, angles=(0.0,))
    fit = fitter.fit(50.0, 25.0, allow_flip=False, placement=False, lane_ft=12.0 + flank)
    return draw(fitter, fit, width_ft=50.0, depth_ft=25.0, lane_ft=12.0, court_depth_ft=30.0,
                court_beyond_ft=10.0, street=SOUTH, flank_gap_ft=flank,
                stair_lot=None if stairs is None else StairLot(lot, stairs))


def test_the_drawing_keeps_the_strip_between_the_building_and_its_lane() -> None:
    got = _drawn(flank=5.0)
    assert got is not None and got.fits
    b, lane = got.building.bounds, got.lane.bounds
    gap = lane[0] - b[2] if lane[0] >= b[2] else b[0] - lane[2]
    assert gap == pytest.approx(5.0)
    assert got.room.buffer(1e-6).contains(got.lane)


def test_a_strip_kept_for_a_yard_slides_the_building_and_lane_over_the_court() -> None:
    # FOLLOWUPS 617: on 60 ft a 50 ft court fills the envelope and the end-on
    # building hugs one side of it, the ground left over lying past its lane.
    def drawn(**kept):
        fitter = Fitter(shapely.box(0, 0, 50, 120), angles=(0.0,))
        fit = fitter.fit(25.0, 80.0, allow_flip=False, placement=False, lane_ft=12.0, court_width_ft=50.0)
        return draw(fitter, fit, width_ft=25.0, depth_ft=80.0, lane_ft=12.0, court_depth_ft=30.0,
                    court_beyond_ft=30.0, street=SOUTH, **kept)

    plain, kept = drawn(), drawn(yard_strip_ft=8.0)
    # No strip asked for: the drawing every other plan has, to the bit.
    assert drawn(yard_strip_ft=0.0).to_json() == plain.to_json()
    assert kept.fits and kept.court.equals(plain.court)
    b, was, lane, court = (g.bounds for g in (kept.building, plain.building, kept.lane, kept.court))
    lane_east = lane[0] >= b[2] - 1e-6
    aside = b[0] - court[0] if lane_east else court[2] - b[2]
    assert aside == pytest.approx(8.0)
    assert (was[0] - court[0] if lane_east else court[2] - was[2]) == pytest.approx(0.0)
    # The lane beside it still, meeting the court nearer its end and inside it.
    assert (lane[0] - b[2] if lane_east else b[0] - lane[2]) == pytest.approx(0.0)
    assert court[0] <= lane[0] and lane[2] <= court[2]
    assert b[1] == pytest.approx(was[1]) and court[1] == pytest.approx(b[3])


def test_the_strip_is_charged_across_and_kept_when_the_steps_ask_for_more(green) -> None:
    d = _pod().reserving(StairRoom(yard_ft=8.0, flank_ft=3.5))
    assert (d.flank_gap_ft, d.yard_strip_ft, d.flank_reserve_ft) == (3.5, 8.0, 11.5)
    s = _with_hits(green)
    slid = dataclasses.replace(s, design=s.design.reserving(StairRoom(yard_ft=8.0)))
    got = fc.next_room(slid)
    assert got is not None and got.yard_ft == 8.0 and (got.court_ft, got.lot_ft) == (6.25, 3.5)


def test_the_drawing_stands_the_building_back_so_its_steps_stay_on_the_lot() -> None:
    lot = shapely.box(-5, -2, 75, 125)  # the front lot line 2 ft off the envelope
    plain = _drawn()
    assert plain.building.bounds[1] == pytest.approx(0.0, abs=0.51)
    assert stairs_off_lot(plain.building, StairLot(lot, 4.0))
    kept = _drawn(stairs=4.0, lot=lot)
    assert kept is not None and kept.fits
    assert kept.building.bounds[1] >= 2.0 - 0.06
    assert not stairs_off_lot(kept.building, StairLot(lot, 4.0))


def test_a_court_whose_drive_is_not_drawn_still_stands_back_to_keep_the_steps() -> None:
    """fd8b move read F1 (1N1E23BB  -19300, 1N1E28CD  -02700): a court fed
    off a side street, from a rear alley, beside or in a column has a drive
    the drawing does not place (``yard_moves`` False), so its plan is not
    moved back from the street for the yards. The steps stand on the
    building, though: the plan stands back to keep their room, and no further."""
    lot = shapely.box(-5, -2, 75, 125)
    fitter = Fitter(ENVELOPE, angles=(0.0,))
    fit = fitter.fit(50.0, 25.0, allow_flip=False, placement=False, lane_ft=12.0)

    def drawn(stairs):
        return draw(fitter, fit, width_ft=50.0, depth_ft=25.0, lane_ft=12.0, court_depth_ft=30.0,
                    court_beyond_ft=10.0, street=SOUTH, yard=SOUTH, yard_moves=False,
                    stair_lot=None if stairs is None else StairLot(lot, stairs))

    # The first placement (nothing kept) is where it always was: at the street.
    first = drawn(None)
    assert first is not None and first.fits
    assert first.building.bounds[1] == pytest.approx(0.0, abs=0.51)
    kept = drawn(4.0)
    assert kept is not None and kept.fits
    assert not stairs_off_lot(kept.building, StairLot(lot, 4.0))
    # Stood back only as far as the steps need (2 ft past the envelope's front).
    assert 2.0 - 0.06 <= kept.building.bounds[1] <= 2.0 + 1.0


def test_no_window_with_room_still_draws_the_nearest() -> None:
    """Where no window keeps the steps on the lot the plan is drawn where it
    would stand, and the screen reads the steps there (RED)."""
    lot = shapely.box(-5, -2, 75, 122)
    got = _drawn(stairs=200.0, lot=lot)
    assert got is not None and got.fits
    assert stairs_off_lot(got.building, StairLot(lot, 200.0))


def test_a_corner_plan_keeping_its_steps_stands_back_from_both_streets() -> None:
    """FOLLOWUPS 221 F-A (fd8c move read, 1S2E16CB  -04300, Portland CM3):
    on a corner, the plan stood back to keep its steps' room was ranked by
    its distance to the NEAREST street point, so it slid along one street
    and 43 ft away from the other, past the 10 ft maximum front setback.
    Here a corner clip (a lot line, not a street) keeps the north steps'
    strip off the corner: every stair-clear window stands A ft from the
    north street and B ft from the east one with A >= 4 and A + B >= 10.
    Nearest-point ranking took A = 10, B = 0; the farthest street the plan
    faces is least at A = B = 5."""
    w, h = 100.0, 131.6
    lot = shapely.Polygon([(0, 0), (w, 0), (w, h - 6.0), (w - 6.0, h), (0, h)])
    north, east = (0.0, h, w - 6.0, h), (w, 0.0, w, h - 6.0)
    fitter = Fitter(lot, angles=(0.0,))
    fit = fitter.fit(80.0, 30.0, allow_flip=False, placement=False, lane_ft=12.0)

    def drawn(stairs):
        return draw(fitter, fit, width_ft=80.0, depth_ft=30.0, lane_ft=12.0, court_depth_ft=43.0,
                    court_beyond_ft=0.0, street=(north, east),
                    stair_lot=None if stairs is None else StairLot(lot, stairs))

    def gaps(got):
        b = got.building.bounds
        return h - b[3], w - b[2]

    # The first placement keeps no room: it stands against a street, as before.
    first = drawn(None)
    assert first is not None and first.fits
    assert min(gaps(first)) == pytest.approx(0.0, abs=0.6)
    kept = drawn(4.0)
    assert kept is not None and kept.fits
    assert not stairs_off_lot(kept.building, StairLot(lot, 4.0))
    a, b = gaps(kept)
    assert a >= 4.0 - 0.06 and a + b >= 10.0 - 0.6
    assert max(a, b) <= 5.0 + 1.0  # was A = 10 ft, B = 0


# --- the answer -----------------------------------------------------------------


@pytest.fixture(scope="module")
def green():
    from flats.score.screen import Triage
    from flats.tests.test_historic_lists import _screened

    s = _screened("1S3E10BC  -99999", zone="R-5", jurisdiction="gresham")
    clean = dataclasses.replace(s.signed, triage=Triage.green, binds=(), flags=(), reasons=())
    return dataclasses.replace(s, signed=clean, screening=clean)


HITS = [{"door": "back door 2", "risers": 4, "run_ft": 6.25, "hits": fc.COURT, "by_ft": 1.25},
        {"door": "front door 1", "risers": 1, "run_ft": 3.5, "hits": fc.LOT_LINE, "by_ft": 1.5}]
NEED = {"court_ft": 6.25, "flank_ft": 0.0, "lot_ft": 3.5}


def _with_hits(s, hits=HITS, need=NEED):
    return dataclasses.replace(s, foundation={"state": "fits", "stair_room": {"hits": hits, "need": need}})


def test_next_room_widens_what_is_kept_and_stops(green) -> None:
    s = _with_hits(green)
    got = fc.next_room(s)
    assert got == StairRoom(court_ft=6.25, flank_ft=0.0, lot_ft=3.5, passes=1)
    # Already keeping that much: another placement would find no more.
    kept = dataclasses.replace(s, design=s.design.reserving(got))
    assert fc.next_room(kept) is None
    # Out of passes.
    last = dataclasses.replace(s, design=s.design.reserving(StairRoom(passes=fc.STAIR_PASSES)))
    assert fc.next_room(last) is None
    assert fc.next_room(green) is None


def test_no_room_is_red_with_the_flag_naming_each_door(green) -> None:
    from flats.score import flags as flag_plan
    from flats.score.flags import Colour

    out = fc.no_room(_with_hits(green))
    for x in (out.signed, out.screening):
        assert x.colour is Colour.red and fc.STAIR_ROOM in x.reasons
        bind = next(b for b in x.binds if b.check == fc.STAIR_CHECK)
        assert bind.shortfall == pytest.approx(1.5)
        (flag,) = [f for f in x.flags if f.code == fc.STAIR_ROOM_FLAG]
        assert "back door 2" in flag.source and "court" in flag.source
        assert "front door 1" in flag.source and "lot line" in flag.source
        assert "2026-11-20-stair-no-room-red-flag" in bind.source
    assert out.foundation["stair_room"]["state"] == "no_room"
    assert fc.STAIR_ROOM_FLAG in flag_plan.registry()
    assert fc.no_room(out).signed == out.signed  # idempotent


def test_a_lot_already_red_is_left_alone(green) -> None:
    from flats.score.screen import Triage

    red = dataclasses.replace(green.signed, triage=Triage.red, binds=(green.signed.binds or ()))
    s = _with_hits(dataclasses.replace(green, signed=red, screening=red))
    out = fc.no_room(s)
    assert out.signed is red and out.screening is red


def test_reconciled_never_makes_a_lot_greener(green) -> None:
    from flats.score import flags as flag_plan
    from flats.score.flags import Colour
    from flats.score.screen import Triage

    # Held on something the new placement does not measure again (its
    # court's turns): a first held only on its own doors' foundation reading
    # reads the new GREEN instead (FOLLOWUPS 221 F-B, tested below).
    yellow_flag = flag_plan.Flag("MEASURE-COURT-TURNS", flag_plan.LOT, "COURT_TURNS", source="x")
    yellow = dataclasses.replace(green.signed, triage=Triage.yellow, flags=(yellow_flag,))
    first = _with_hits(dataclasses.replace(green, signed=yellow, screening=yellow))
    # The kept-room plan reads no flag but is not certified (a reason, the
    # triage unknown): it does not pass every check, so the hold stands.
    uncertain = dataclasses.replace(green.signed, triage=Triage.unknown, reasons=("STANDARD_NOT_ENCODED",))
    alt = dataclasses.replace(green, design=green.design.reserving(StairRoom(court_ft=6.25, passes=1)),
                              foundation={"state": "fits", "stair_room": {"hits": [], "need": NEED}},
                              signed=uncertain, screening=uncertain)
    out = fc.reconciled(first, alt)
    assert out.signed.colour is Colour.yellow and fc.STAIR_MOVED in out.signed.reasons
    assert out.foundation["stair_room"]["state"] == "moved"
    assert out.foundation["stair_room"]["kept"]["court_ft"] == 6.25
    assert flag_plan.severity_of(
        next(f for f in out.signed.flags if f.code == fc.STAIR_MOVED_FLAG), flag_plan.registry()
    ) >= flag_plan.colour_rules().yellow_at_severity
    # A green first placement takes the kept-room plan as it reads.
    clean = dataclasses.replace(alt, signed=green.signed, screening=green.screening)
    plain = fc.reconciled(_with_hits(green), clean)
    assert plain.signed.colour is Colour.green and fc.STAIR_MOVED not in plain.signed.reasons
    # A view red on the first placement stays red, whatever the second reads
    # (found on 137: 11E25AB04400 read red, then yellow kept-room).
    bind = flag_plan.Bind("fit_ft", 80.0, 90.0, 10.0)
    red = dataclasses.replace(green.signed, triage=Triage.red, binds=(bind,))
    half = _with_hits(dataclasses.replace(green, signed=red, screening=yellow))
    mixed = fc.reconciled(half, alt)
    assert mixed.signed is red and mixed.screening.colour is Colour.yellow


def test_reconciled_red_elsewhere_is_red_on_the_steps(green) -> None:
    from flats.score import flags as flag_plan
    from flats.score.flags import Colour
    from flats.score.screen import Triage

    bind = flag_plan.Bind("fit_ft", 80.0, 90.0, 10.0)
    red = dataclasses.replace(green.signed, triage=Triage.red, binds=(bind,))
    alt = dataclasses.replace(green, signed=red, screening=red)
    out = fc.reconciled(_with_hits(green), alt)
    assert out.signed.colour is Colour.red and fc.STAIR_ROOM in out.signed.reasons
    assert "fit_ft" in next(b for b in out.signed.binds if b.check == fc.STAIR_CHECK).source
    # The kept-room plan red on its own steps' room answers for itself.
    own = fc.no_room(_with_hits(green))
    assert fc.reconciled(_with_hits(green), own) is own



def _porch_red(green, *extra):
    """The first placement's views on a Tigard lot (18.280.040.I, rulings.yaml
    2026-11-30-tigard-rowhouse-porch-red): signed RED on the porch the pod
    lacks at every spot, the screening view not red (the field unverified)."""
    from flats.score import flags as flag_plan
    from flats.score.screen import Triage

    binds = (flag_plan.Bind("front_porch_sqft", 0.0, 48.0, 48.0), *extra)
    signed = dataclasses.replace(green.signed, triage=Triage.red, binds=binds)
    screening = dataclasses.replace(green.signed, triage=Triage.unknown, reasons=("RULE_UNVERIFIED",))
    return dataclasses.replace(green, signed=signed, screening=screening)


def test_a_red_the_first_placement_shares_is_not_the_steps(green) -> None:
    """1S125DA00200 and 275 more Tigard lots (stair-churn rel16): the kept-room
    plan read red only on the porch every placement fails, and the lot was
    called RED on its steps' room. The red is the lot's: the signed view stays
    the first's red, the other view reads the plan that leaves the steps room."""
    from flats.score import flags as flag_plan
    from flats.score.flags import Colour

    first = _with_hits(_porch_red(green))
    alt = dataclasses.replace(_porch_red(green), design=green.design.reserving(StairRoom(court_ft=6.25, passes=1)),
                              foundation={"state": "fits", "stair_room": {"hits": [], "need": NEED}})
    assert not fc.red_anew(alt, first)
    out = fc.reconciled(first, alt)
    assert out.signed is first.signed and out.signed.colour is Colour.red
    for x in (out.signed, out.screening):
        assert fc.STAIR_ROOM not in x.reasons
        assert not any(b.check == fc.STAIR_CHECK for b in x.binds)
    assert out.screening.colour is not Colour.red
    assert out.foundation["stair_room"]["state"] == "moved"
    # A red the first did not have is still the steps': the plan that leaves
    # them room is red on something new.
    fire = flag_plan.Bind("fire_access_ft", 150.0, 170.0, 20.0)
    worse = dataclasses.replace(alt, signed=_porch_red(green, fire).signed)
    assert fc.red_anew(worse, first)
    assert fc.STAIR_ROOM in fc.reconciled(first, worse).screening.reasons
    # Red in a view the first was not red in is the steps' too.
    both = dataclasses.replace(alt, screening=alt.signed)
    assert fc.red_anew(both, first)
    assert fc.STAIR_ROOM in fc.reconciled(first, both).screening.reasons


def test_the_loop_widens_past_a_red_the_first_placement_shares(green, monkeypatch) -> None:
    """The loop stopped on the first kept-room plan red anywhere; one red only
    on the first placement's shared porch is not the room's, so the steps are
    stood clear and the lot is not RED on their room."""
    from flats.score.flags import Colour

    first = _porch_red(green)
    out, seen = _loop(monkeypatch, first, lambda d: _porch_red(green))
    assert len(seen) == 1
    assert out.signed.colour is Colour.red and out.screening.colour is not Colour.red
    for x in (out.signed, out.screening):
        assert fc.STAIR_ROOM not in x.reasons

# --- the screen's loop ----------------------------------------------------------


def _yellow(s, code="MEASURE-COURT-TURNS"):
    from flats.score import flags as flag_plan
    from flats.score.screen import Triage

    flag = flag_plan.Flag(code, flag_plan.LOT, "COURT_TURNS", source="x")
    v = dataclasses.replace(s.signed, triage=Triage.yellow, flags=(*s.signed.flags, flag))
    return dataclasses.replace(s, signed=v, screening=v)


def _loop(monkeypatch, first, alt_of):
    """``foundation_checked`` on ``first`` with the cap faked: the first
    placement's steps land (HITS), a placement keeping room has them clear;
    the whole screen again (``_screen_lot_plain``) answers ``alt_of(design)``."""
    from flats.ingest import quadfit

    seen = []

    def plain(lot, designs, **kw):
        from flats.ingest import passing_plan

        # The passing-plan search's screen of a RED answer (FOLLOWUPS 267)
        # is not a stair-room pass; here it moves nothing, so it changes
        # nothing.
        if passing_plan._PASS.get() is None:
            seen.append(designs[0])
        return [dataclasses.replace(alt_of(designs[0]), design=designs[0])]

    def cap(s, **kw):
        hits = HITS if s.design.stairs is None else []
        return dataclasses.replace(s, foundation={"state": "fits", "stair_room": {"hits": hits, "need": NEED}})

    monkeypatch.setattr(quadfit, "_screen_lot_plain", plain)
    monkeypatch.setattr(fc, "checked", cap)
    # A place with no step row: the loop alone. The readings of the rows
    # (objective, whole yards, judgement) are test_step_projections.py's.
    monkeypatch.setattr(quadfit.step_projections, "rows_for", lambda *a, **k: ())
    kw = dict(rules=None, policy=None, relief=None, step_deg=30.0, roads=None, terrain=object())
    (out,) = quadfit.foundation_checked(first.lot, [first.design], [first], **kw)
    return out, seen


def test_the_loop_screens_again_keeping_the_room(green, monkeypatch) -> None:
    from flats.ingest import quadfit

    out, seen = _loop(monkeypatch, green, lambda d: green)
    assert [d.stairs for d in seen] == [StairRoom(court_ft=6.25, lot_ft=3.5, passes=1)]
    assert out.design.parking.building_gap_ft == 6.25
    assert out.signed.colour is green.signed.colour
    assert fc.STAIR_MOVED not in out.signed.reasons  # same colour: nothing moved
    # No terrain: the cap is off and nothing is screened again.
    assert quadfit.foundation_checked(green.lot, [green.design], [green], rules=None, policy=None,
                                      relief=None, terrain=None) == [green]


def test_a_better_re_placement_is_held_with_the_flag(green, monkeypatch) -> None:
    """11E25AA02800 (fd8 bound): first YELLOW, the plan with room kept reading
    no flag but not certified (triage unknown on a reason) -- held YELLOW,
    FOUNDATION-STAIR-MOVED."""
    from flats.score.flags import Colour
    from flats.score.screen import Triage

    v = dataclasses.replace(green.signed, triage=Triage.unknown, reasons=("STANDARD_NOT_ENCODED",))
    uncertain = dataclasses.replace(green, signed=v, screening=v)
    out, seen = _loop(monkeypatch, _yellow(green), lambda d: uncertain)
    assert len(seen) == 1
    for x in (out.signed, out.screening):
        assert x.colour is Colour.yellow and fc.STAIR_MOVED in x.reasons
        assert any(f.code == fc.STAIR_MOVED_FLAG and "held" in f.source for f in x.flags)


@pytest.mark.parametrize("code", [fc.NEAR_FLAG, fc.CLASS_UNREAD_FLAG, fc.UNMEASURED_FLAG])
def test_a_first_held_only_on_its_own_doors_reads_the_new_green(green, monkeypatch, code) -> None:
    """FOLLOWUPS 221 F-B (1S2E04BA  -15800, 1S2E09BA  -08500, 1S1E12CA  -03600
    first YELLOW on FOUNDATION-NEAR-CAP; 1N1E35DC  -04200 on
    FOUNDATION-CLASS-UNREAD): the first placement was held only on its own
    doors' foundation reading, and the cap, worked again at the new doors,
    is clear. Nothing the first colour stood on is left: GREEN, unflagged."""
    from flats.score.flags import Colour

    out, _ = _loop(monkeypatch, _yellow(green, code), lambda d: green)
    for x in (out.signed, out.screening):
        assert x.colour is Colour.green
        assert fc.STAIR_MOVED not in x.reasons
        assert not any(f.code == fc.STAIR_MOVED_FLAG for f in x.flags)
    assert out.foundation["stair_room"]["state"] == "moved"


def test_a_clean_green_re_placement_leaves_the_stair_blocked_yellow_behind(green, monkeypatch) -> None:
    """fd8c F-B (1S2E04BA  -15800, 1S2E09BA  -08500, 1N1E35DC  -04200,
    1S1E12CA  -03600; FOLLOWUPS 221): the first placement, whose steps had no
    room, read YELLOW; the plan stood again with room kept passes every check
    outright. That YELLOW was the stair-blocked spot's: the GREEN stands, no
    FOUNDATION-STAIR-MOVED, the first colour kept in the facts."""
    from flats.score.flags import Colour

    out, _ = _loop(monkeypatch, _yellow(green, code=fc.NEAR_FLAG), lambda d: green)
    for x in (out.signed, out.screening):
        assert x.colour is Colour.green and fc.STAIR_MOVED not in x.reasons
        assert not any(f.code == fc.STAIR_MOVED_FLAG for f in x.flags)
    assert out.design.stairs is not None  # the kept-room plan, not the first
    assert out.foundation["stair_room"]["state"] == "moved"
    assert out.foundation["stair_room"]["first_colour"] == "yellow"


def test_a_re_placement_short_of_clean_green_keeps_the_hold(green, monkeypatch) -> None:
    """The other way (never a false GREEN): the kept-room plan carries a bind
    with a path round it (triage yellow) or a reason with its triage still
    green -- either is short of passing every check, so the first YELLOW
    holds with FOUNDATION-STAIR-MOVED."""
    from flats.score import flags as flag_plan
    from flats.score.flags import Colour

    reasoned = dataclasses.replace(green.signed, reasons=("STANDARD_NOT_ENCODED",))
    alts = [dataclasses.replace(green, signed=reasoned, screening=reasoned)]
    for alt in alts:
        out, _ = _loop(monkeypatch, _yellow(green), lambda d, a=alt: a)
        for x in (out.signed, out.screening):
            assert x.colour is Colour.yellow and fc.STAIR_MOVED in x.reasons
    # A first view RED stays red whatever the clean re-placement reads.
    bind = flag_plan.Bind("fit_ft", 80.0, 90.0, 10.0)
    from flats.score.screen import Triage

    red = dataclasses.replace(green.signed, triage=Triage.red, binds=(bind,))
    first = _with_hits(dataclasses.replace(green, signed=red, screening=_yellow(green).signed))
    out = fc.reconciled(first, green)
    assert out.signed is red and out.screening.colour is Colour.green


def test_a_first_spots_drive_too_near_the_line_is_left_behind_with_it(green) -> None:
    """FOLLOWUPS 340, 1S123BC03703: the first placement's drive ran 0 ft off
    the lot line (YELLOW); the plan with room for its steps draws it 27 ft off
    and is GREEN with a note of its own. The gap was read again there, so the
    first spot's hold does not follow it; a hold on anything else does."""
    from flats.score import flags as flag_plan
    from flats.score.flags import Colour
    from flats.score.screen import CLOSER_LOOK_DRIVEWAY_LOT_LINE, Triage

    noted = dataclasses.replace(green.signed, reasons=("CLOSER_LOOK_MIN_DENSITY",))
    alt = dataclasses.replace(green, signed=noted, screening=noted)

    def first(reason, code):
        flag = flag_plan.Flag(code, flag_plan.LOT, reason)
        v = dataclasses.replace(green.signed, triage=Triage.yellow, reasons=("CLOSER_LOOK_MIN_DENSITY", reason),
                                flags=(*green.signed.flags, flag))
        assert v.colour is Colour.yellow
        return _with_hits(dataclasses.replace(green, signed=v, screening=v))

    out = fc.reconciled(first(CLOSER_LOOK_DRIVEWAY_LOT_LINE, "ACCESS-DRIVEWAY-LOT-LINE"), alt)
    assert out.signed.colour is Colour.green and fc.STAIR_MOVED not in out.signed.reasons
    kept = fc.reconciled(first("CLOSER_LOOK_COURT_TURNS", "MEASURE-COURT-TURNS"), alt)
    assert kept.signed.colour is Colour.yellow and fc.STAIR_MOVED in kept.signed.reasons


def test_a_worse_re_placement_reads_worse_with_the_flag(green, monkeypatch) -> None:
    """11E25AA01700 (fd8 bound): first GREEN, the plan with room kept YELLOW
    on its court's turns -- YELLOW as it reads, and FOUNDATION-STAIR-MOVED
    names why (the bound's 1,326 green -> yellow moves named nothing)."""
    from flats.score.flags import Colour

    out, _ = _loop(monkeypatch, green, lambda d: _yellow(green))
    for x in (out.signed, out.screening):
        assert x.colour is Colour.yellow and fc.STAIR_MOVED in x.reasons
        assert any(f.code == "MEASURE-COURT-TURNS" for f in x.flags)
        assert any(f.code == fc.STAIR_MOVED_FLAG and "stands" in f.source for f in x.flags)


def test_a_same_colour_re_placement_on_another_reason_carries_the_flag(green, monkeypatch) -> None:
    """fd8b move read F2 (8 lots): first YELLOW on the cap (NEAR-CAP), the
    plan with room kept YELLOW on its court's turns. The colour is the same
    but what holds it is not: FOUNDATION-STAIR-MOVED says the plan moved."""
    from flats.score.flags import Colour

    first = _yellow(green, code=fc.NEAR_FLAG)
    out, _ = _loop(monkeypatch, first, lambda d: _yellow(green))
    for x in (out.signed, out.screening):
        assert x.colour is Colour.yellow and fc.STAIR_MOVED in x.reasons
        (flag,) = [f for f in x.flags if f.code == fc.STAIR_MOVED_FLAG]
        assert "MEASURE-COURT-TURNS" in flag.source and fc.NEAR_FLAG in flag.source
    # Held on the same thing after the move: nothing to attribute.
    same, _ = _loop(monkeypatch, _yellow(green), lambda d: _yellow(green))
    assert fc.STAIR_MOVED not in same.signed.reasons
    assert not any(f.code == fc.STAIR_MOVED_FLAG for f in same.signed.flags)


def test_a_red_re_placement_is_red_on_the_steps(green, monkeypatch) -> None:
    from flats.score import flags as flag_plan
    from flats.score.flags import Colour
    from flats.score.screen import Triage

    bind = flag_plan.Bind("fit_ft", 80.0, 90.0, 10.0)
    red = dataclasses.replace(green.signed, triage=Triage.red, binds=(bind,))
    out, _ = _loop(monkeypatch, green, lambda d: dataclasses.replace(green, signed=red, screening=red))
    assert out.signed.colour is Colour.red and fc.STAIR_ROOM in out.signed.reasons
    assert out.design.stairs is None  # the first placement, red on its steps' room


#: A deeper court's carried fixes, the ledger's order: the deeper aisle,
#: then the dead end alone (dcourt move read, finding 1).
AISLE, DEAD = (8.0, 0.0, 0.0), (0.0, 0.0, 16.0)


def _fixes_loop(monkeypatch, green, first, passes_on, offered=(AISLE, DEAD)):
    """``_loop`` with a court whose ledger offers ``offered``: the fit takes
    the first fix not withheld; a placement on a fix in ``passes_on`` reads
    ``green``, any other red on ``fire_access_ft`` (the plan with room kept
    is red, so the steps have no room)."""
    from types import SimpleNamespace as NS

    from flats.ingest import quadfit
    from flats.score import flags as flag_plan
    from flats.score.screen import Triage

    def left(design):
        tried = design.stairs.fixes_tried if design.stairs is not None else ()
        return tuple(f for f in offered if f not in tried)

    monkeypatch.setattr(quadfit, "court_across", lambda design, *a, **kw: NS(fixes=left(design)))
    # A place with no step row: the loop alone. The readings of the rows
    # (objective, whole yards, judgement) are test_step_projections.py's.
    monkeypatch.setattr(quadfit.step_projections, "rows_for", lambda *a, **k: ())

    def alt_of(design):
        got = left(design)
        fix = got[0] if got else None
        fit = dataclasses.replace(green.fit, court_fix=fix, beside=False, column=False)
        if fix in passes_on:
            return dataclasses.replace(green, fit=fit)
        bind = flag_plan.Bind("fire_access_ft", 150.0, 170.0, 20.0)
        red = dataclasses.replace(green.signed, triage=Triage.red, binds=(bind,))
        return dataclasses.replace(green, fit=fit, signed=red, screening=red)

    return _loop(monkeypatch, first, alt_of)


def test_a_stair_room_red_tries_the_dead_end_before_red(green, monkeypatch) -> None:
    """FOLLOWUPS 225 (22E28BB00900 and 135 more in the dcourt bound): the
    re-placement took the deeper aisle and read red, so the lot went RED on
    its steps' room; the same court passes on the dead end alone. Steph
    2026-10-03 makes the dead end the last resort -- tried, not skipped. The
    dead-end plan here passes every check outright, so the first YELLOW is
    left behind with the stair-blocked spot (FOLLOWUPS 221 F-B, the general
    rule, rel14 pack); short of that it would be held at its first colour."""
    from flats.score.flags import Colour

    out, seen = _fixes_loop(monkeypatch, green, _yellow(green), passes_on={DEAD})
    assert [d.stairs.fixes_tried for d in seen] == [(), (AISLE,)]
    assert seen[1].stairs.passes == 1  # the passes start again from the first room
    assert out.fit.court_fix == DEAD
    for x in (out.signed, out.screening):
        assert x.colour is Colour.green and fc.STAIR_ROOM not in x.reasons
    assert out.foundation["stair_room"]["first_colour"] == "yellow"
    assert out.foundation["stair_room"]["fixes_tried"] == [list(AISLE)]


def test_the_preferred_fix_is_kept_when_it_passes(green, monkeypatch) -> None:
    """The dead end is the last resort: where the deeper aisle passes, it is
    the one kept and nothing else is screened."""
    out, seen = _fixes_loop(monkeypatch, green, _yellow(green), passes_on={AISLE, DEAD})
    assert [d.stairs.fixes_tried for d in seen] == [()]
    assert out.fit.court_fix == AISLE
    assert "fixes_tried" not in out.foundation["stair_room"]


def test_a_court_no_fix_passes_on_stays_red(green, monkeypatch) -> None:
    """Every fix the ledger offers tried, in its order, and none leaves the
    steps room: RED on the steps' room, as the first pass read it."""
    from flats.score.flags import Colour

    out, seen = _fixes_loop(monkeypatch, green, _yellow(green), passes_on=set())
    assert [d.stairs.fixes_tried for d in seen] == [(), (AISLE,)]
    for x in (out.signed, out.screening):
        assert x.colour is Colour.red and fc.STAIR_ROOM in x.reasons
    assert out.design.stairs is None  # the first placement, red on its steps' room
    assert out.foundation["stair_room"]["fixes_tried"] == [list(AISLE)]
    # A court the ledger offers one fix: nothing else to try.
    one, seen = _fixes_loop(monkeypatch, green, _yellow(green), passes_on=set(), offered=(AISLE,))
    assert len(seen) == 1 and fc.STAIR_ROOM in one.signed.reasons
    assert "fixes_tried" not in one.foundation["stair_room"]


def _roomy(s, spare=5.5):
    """``s`` with ``spare`` feet of depth to move in."""
    return dataclasses.replace(s, screening=dataclasses.replace(s.screening, fit_slack_ft=spare))


def _near_loop(monkeypatch, green, clears_at, by=1.25):
    """:func:`_loop` with steps that land until the standoff kept is no more
    than ``clears_at`` (no spot holds a deeper one, so the plan is drawn
    where it stood)."""
    from flats.ingest import quadfit

    seen = []

    def plain(lot, designs, **kw):
        from flats.ingest import passing_plan

        if passing_plan._PASS.get() is None:
            seen.append(designs[0].stairs)
        return [dataclasses.replace(green, design=designs[0])]

    def cap(s, **kw):
        kept = s.design.stairs
        hits = [] if kept is not None and kept.court_ft <= clears_at else [{**HITS[0], "by_ft": by}]
        need = {"court_ft": 6.25, "flank_ft": 0.0, "lot_ft": 0.0}
        return dataclasses.replace(s, foundation={"state": "fits", "stair_room": {"hits": hits, "need": need}})

    monkeypatch.setattr(quadfit, "_screen_lot_plain", plain)
    monkeypatch.setattr(fc, "checked", cap)
    monkeypatch.setattr(quadfit.step_projections, "rows_for", lambda *a, **k: ())
    kw = dict(rules=None, policy=None, relief=None, step_deg=30.0, roads=None, terrain=object())
    (out,) = quadfit.foundation_checked(green.lot, [green.design], [green], **kw)
    return out, seen


def test_the_last_placement_asks_half_a_foot_less(green, monkeypatch) -> None:
    """1N1E13CD17500 (red-leftovers, 2026-12-16): the steps wanted a strip no
    spot held whole, so the plan was never moved and read RED by the whole
    distance, though a spot inside the steps' own half foot stood open."""
    out, seen = _near_loop(monkeypatch, _roomy(green), clears_at=5.8)
    assert [(r.court_ft, r.short_ft) for r in seen] == [(6.25, 0.0), (5.75, 0.5)]
    assert fc.STAIR_ROOM not in out.signed.reasons and out.design.stairs.short_ft == 0.5
    assert out.signed.colour is green.signed.colour


def test_half_a_foot_less_that_clears_nothing_stays_red(green, monkeypatch) -> None:
    out, seen = _near_loop(monkeypatch, _roomy(green), clears_at=5.0)
    assert len(seen) == 2  # one more placement, not the passes over again
    assert fc.STAIR_ROOM in out.signed.reasons


def test_the_last_placement_is_not_tried_past_the_depth_to_spare(green, monkeypatch) -> None:
    """A landing further out than the plan's whole depth to spare cannot be
    moved off, so nothing more is screened."""
    from flats.designs.model import Orientation

    s = dataclasses.replace(
        green, fit=dataclasses.replace(green.fit, orientation=Orientation.width_facing),
        screening=dataclasses.replace(green.screening, fit_slack_ft=1.0),
    )
    out, seen = _near_loop(monkeypatch, s, clears_at=5.8, by=2.5)
    assert [r.short_ft for r in seen] == [0.0] and fc.STAIR_ROOM in out.signed.reasons


# --- the plan slid to where its steps have room (flats.ingest.stair_slide) ------------


def _at(drawn):
    return shapely.Polygon(drawn["building"]).bounds


def _column(green):
    """``green``'s plan as a column along an alley, in an envelope 4 ft wider
    and 6 ft longer than its room."""
    ring = [[0.0, 0.0], [80.0, 0.0], [80.0, 25.0], [0.0, 25.0], [0.0, 0.0]]
    room = [[0.0, 0.0], [80.0, 0.0], [80.0, 64.0], [0.0, 64.0], [0.0, 0.0]]
    drawing = {"fits": True, "building": ring, "room": room, "court": None, "lane": None}
    env = dataclasses.replace(green.envelope, geom=shapely.box(-3, 0, 83, 68))
    return dataclasses.replace(green, drawing=drawing, envelope=env, fit=dataclasses.replace(green.fit, column=True))


def _facts(hits=()):
    return {"state": "fits", "stair_room": {"hits": list(hits), "need": {"lot_ft": 6.25}}}


def test_a_column_is_slid_to_the_nearest_spot_its_steps_have_room(green) -> None:
    """1N1E13CA01700 (red-leftovers, 2026-12-16): no strip as deep as the
    worst door's steps fits along both walls, but a few feet along every
    door reads clear."""
    s, read = _column(green), []

    def clear_from(x_ft, y_ft):
        def facts(x):
            read.append(_at(x.drawing)[:2])
            return _facts(() if read[-1][0] >= x_ft and read[-1][1] >= y_ft else HITS)
        return facts

    got = stair_slide.slid_room((s,), clear_from(2.0, 1.0))
    assert shapely.Polygon(got.spot).bounds == pytest.approx((2.0, 1.0, 82.0, 26.0))
    assert got.passes == fc.STAIR_PASSES and got.lot_ft == 0.0
    # Nearest first, and only where the plan's whole room is inside the setbacks.
    far = [x * x + y * y for x, y in read]
    assert far == sorted(far) and all(abs(x) <= 3.0 and 0.0 <= y <= 4.0 for x, y in read)
    assert stair_slide.slid_room((s,), clear_from(3.5, 0.0)) is None
    assert stair_slide.slid_room((s,), lambda x: None) is None  # unread is not clear
    over = {**_facts(), "state": "over_cap"}
    assert stair_slide.slid_room((s,), lambda x: over) is None


def test_only_a_column_that_fails_nothing_else_is_slid(green) -> None:
    s = _column(green)
    plain = dataclasses.replace(s, fit=dataclasses.replace(s.fit, column=False))
    tight = dataclasses.replace(s, drawing={**s.drawing, "tight": True})
    for x in (plain, tight, dataclasses.replace(s, drawing=None)):
        assert stair_slide.slid_room((x,), lambda _: _facts()) is None
    assert stair_slide.slid_room((plain, s), lambda _: _facts()) is not None


def test_the_drawing_stands_the_plan_on_the_spot_read() -> None:
    ring = tuple(shapely.box(6.0, 5.0, 56.0, 30.0).exterior.coords)
    fitter = Fitter(ENVELOPE, angles=(0.0,))
    fit = fitter.fit(50.0, 25.0, allow_flip=False, placement=False, lane_ft=12.0)

    def drawn(spot):
        return draw(fitter, fit, width_ft=50.0, depth_ft=25.0, lane_ft=12.0, court_depth_ft=30.0,
                    court_beyond_ft=10.0, street=SOUTH, stair_lot=stair_slide.stand_at(spot))

    assert drawn(ring).building.bounds == pytest.approx((6.0, 5.0, 56.0, 30.0), abs=stair_slide.SPOT_TOL_FT)
    # A spot the fit does not hold is not forced: the plan stands where it did.
    off = tuple((x - 30.0, y) for x, y in ring)
    assert drawn(off).building.bounds[1] == pytest.approx(0.0, abs=0.51)


def test_a_spot_asked_for_at_any_angle_is_drawn_at_its_own(green) -> None:
    """Another reading's plan (:mod:`flats.ingest.each_reading`; 32E06AC00600,
    six-step-302b): this reading's fit chose 30 degrees, and the plan shown
    stands square. It is drawn where it stands, the fit untouched."""
    ring = tuple(shapely.box(6.0, 5.0, 56.0, 30.0).exterior.coords)
    fitter = Fitter(ENVELOPE, angles=(0.0, 30.0))
    room = StairRoom(spot=ring, spot_any_angle=True)
    there = {"fits": True, "building": [list(p) for p in ring]}
    away = {"fits": True, "building": [[0, 0], [43, 25], [30, 47], [-13, 22], [0, 0]]}
    asked = []

    def at(room, *, first=away, square=there, angle=30.0):
        s = dataclasses.replace(
            green, design=green.design.reserving(room), fit=dataclasses.replace(green.fit, angle_deg=angle),
        )
        return stair_slide.on_spot(s, fitter, first, lambda x, f: asked.append(x.fit.angle_deg) or square)

    assert at(room) is there and asked == [0.0]
    # The spot's corners are stored to a tenth of a foot, so its angle reads a
    # little off the fit's (31E12DB08400).
    turned = tuple(shapely.affinity.rotate(shapely.Polygon(ring), 0.3).exterior.coords)
    assert at(StairRoom(spot=turned, spot_any_angle=True)) is there
    asked[:] = [0.0]
    # A cell or two off, where none stands nearer; no further.
    off = [{"fits": True, "building": [[x + d, y] for x, y in ring]} for d in (0.9, 1.6)]
    assert at(room, square=off[0]) is off[0] and asked == [0.0] * 3
    assert at(room, square=off[1]) is away and asked == [0.0] * 5
    assert at(room, first=off[0]) is there  # the spot itself before a plan near it
    # Left as it came: on the spot already, no plan standing there, one short
    # of its room, or a spot asked for at the fit's own angle alone.
    asked.clear()
    assert at(room, first=there) is there and asked == []
    assert at(room, square=None) is away
    assert at(room, square={**there, "tight": True}) is away
    asked.clear()
    assert at(StairRoom(spot=ring)) is away and at(StairRoom()) is away
    # Nor where this lot's fit holds no plan at any angle (FOLLOWUPS 526's
    # first trial stopped on one).
    assert at(room, first=None, angle=None) is None
    assert asked == []


@pytest.mark.parametrize("holds", [True, False])
def test_the_slid_plan_is_screened_again_and_its_answer_kept(green, monkeypatch, holds) -> None:
    """The spot only says where to stand: the whole screen answers there, and
    a plan whose steps land all the same stays RED."""
    from flats.ingest import quadfit

    s, kept = _column(green), []

    def plain(lot, designs, **kw):
        kept.append(designs[0].stairs)
        spot = designs[0].stairs.spot
        drawing = {**s.drawing, "building": [list(p) for p in spot]} if spot and holds else s.drawing
        return [dataclasses.replace(s, design=designs[0], drawing=drawing)]

    def facts(x, **kw):
        return _facts(() if _at(x.drawing)[0] >= 2.0 else [{**HITS[0], "hits": fc.LOT_LINE}])

    monkeypatch.setattr(quadfit, "_screen_lot_plain", plain)
    monkeypatch.setattr(quadfit, "cap_inputs", lambda x: {})
    monkeypatch.setattr(fc, "facts_of", facts)
    monkeypatch.setattr(fc, "checked", lambda x, **kw: dataclasses.replace(x, foundation=facts(x)))
    out = quadfit._foundation_one(
        s.lot, s.design, s, rules=None, policy=None, relief=None, step_deg=30.0, roads=None, terrain=object()
    )
    assert kept[-1].spot and [bool(k.spot) for k in kept].count(True) == 1
    assert (fc.STAIR_ROOM in out.signed.reasons) is not holds
    assert bool(out.design.stairs and out.design.stairs.spot) is holds


def test_the_cap_is_never_worked_inside_a_search(green, monkeypatch) -> None:
    """fd8 bound, 11E25AA00301 / 1S112BD01300: the cap worked inside
    ``_screen_lot_once`` turned the side-door reading red, so
    :func:`side_door_checked` kept the street-facing miss -- RED on
    ``fit_ft`` with no foundation reason. Every search now chooses without
    the cap, and the cap reds the plan the search kept, by name."""
    from flats.foundation import cap as caps
    from flats.ingest import quadfit
    from flats.score import flags as flag_plan
    from flats.score.flags import Colour
    from flats.score.screen import Triage

    def boom(*a, **kw):
        raise AssertionError("the six-step cap was worked inside a search")

    monkeypatch.setattr(fc, "checked", boom)
    # The street-facing plan missed its fit; the side-door plan fits, yellow.
    miss = flag_plan.Bind("fit_ft", 60.0, 80.0, 20.0)
    red = dataclasses.replace(green.signed, triage=Triage.red, binds=(miss,))
    street = dataclasses.replace(green, signed=red, screening=red)
    side = _yellow(green, code="ENTRANCE-SIDE-DOOR")
    monkeypatch.setattr(quadfit, "_street_fit_missed", lambda s, d: (60.0, 80.0))
    monkeypatch.setattr(quadfit, "door_bearings", lambda lot: (0.0,))
    monkeypatch.setattr(quadfit, "_screen_lot_plain", lambda lot, designs, **kw: [side])
    kw = dict(rules=None, policy=None, relief=None, step_deg=30.0, roads=None, terrain=object())
    (kept,) = quadfit.side_door_checked(green.lot, [green.design], [street], **kw)
    assert kept is side

    # The cap, worked once on what the search kept, names itself.
    def over(s, **kw):
        facts = {"state": caps.RED, "height_in": 60.0, "cap_in": 51.5, "over_by_in": 8.5, "words": "w",
                 "stair_room": {"hits": [], "need": NEED}}
        return dataclasses.replace(s, foundation=facts, screening=fc._apply(s.screening, facts),
                                   signed=fc._apply(s.signed, facts))

    monkeypatch.setattr(fc, "checked", over)
    (out,) = quadfit.foundation_checked(green.lot, [green.design], [kept], **kw)
    assert out.signed.colour is Colour.red and fc.FOUNDATION_STEPS_CAP in out.signed.reasons
    assert [b.check for b in out.signed.binds] == [fc.CHECK]


def test_a_real_screen_never_works_the_cap_inside(monkeypatch) -> None:
    """The whole real screen of a lot, the cap patched to fail if worked: no
    pass inside :func:`screen_lot` works it (only :func:`foundation_checked`,
    off without terrain), and the answer keeps the reading it stood on."""
    from flats.ingest.quadfit import lot_from_row, screen_lot
    from flats.score import relief, slack
    from flats.tests.test_historic_lists import _corpus
    from flats.tests.test_quadfit_bridge import row

    def boom(*a, **kw):
        raise AssertionError("the six-step cap was worked inside a search")

    monkeypatch.setattr(fc, "checked", boom)
    corpus = _corpus()
    x0, y0, w, d = 7_650_000.0, 680_000.0, 160.0, 200.0
    lot = shapely.box(x0, y0, x0 + w, y0 + d)
    edges = [[x0, y0, x0 + w, y0, "F"], [x0 + w, y0, x0 + w, y0 + d, "S"],
             [x0 + w, y0 + d, x0, y0 + d, "R"], [x0, y0 + d, x0, y0, "S"]]
    r = row(TLID="1S3E10BC  -99999", zone="R-5", jurisdiction="gresham", area_sqft=w * d,
            frontage_ft=w, lot_width_ft=w, lot_depth_ft=d, edges_json=json.dumps(edges),
            lot_wkb=shapely.to_wkb(lot), wkb=shapely.to_wkb(shapely.box(x0 + 5, y0 + 2, x0 + w - 5, y0 + d - 5)))
    (s,) = screen_lot(lot_from_row(r, corpus.layers), [_pod()], rules=corpus, policy=slack.load_policy(),
                      relief=relief.load_policy(), step_deg=30.0)
    assert s.screened_on is not None and s.screened_on.tlid == s.lot.tlid


def test_a_screen_keeping_room_draws_it(green) -> None:
    """The kept room runs through the real screen: the fit, the drawing and
    every check after them, with the strip and the standoff drawn."""
    from flats.ingest.quadfit import lot_from_row, screen_lot
    from flats.score import relief, slack
    from flats.tests.test_historic_lists import _corpus
    from flats.tests.test_quadfit_bridge import row

    corpus = _corpus()
    x0, y0, w, d = 7_650_000.0, 680_000.0, 160.0, 200.0
    lot = shapely.box(x0, y0, x0 + w, y0 + d)
    edges = [[x0, y0, x0 + w, y0, "F"], [x0 + w, y0, x0 + w, y0 + d, "S"],
             [x0 + w, y0 + d, x0, y0 + d, "R"], [x0, y0 + d, x0, y0, "S"]]
    r = row(TLID="1S3E10BC  -99999", zone="R-5", jurisdiction="gresham", area_sqft=w * d,
            frontage_ft=w, lot_width_ft=w, lot_depth_ft=d, edges_json=json.dumps(edges),
            lot_wkb=shapely.to_wkb(lot), wkb=shapely.to_wkb(shapely.box(x0 + 5, y0 + 2, x0 + w - 5, y0 + d - 5)))
    kept = _pod().reserving(StairRoom(court_ft=8.0, flank_ft=6.0, lot_ft=6.0, passes=1))
    (s,) = screen_lot(lot_from_row(r, corpus.layers), [kept], rules=corpus, policy=slack.load_policy(),
                      relief=relief.load_policy(), step_deg=30.0)
    assert s.design.stairs == kept.stairs
    assert s.drawing and s.drawing.get("fits")
    b = shapely.Polygon(s.drawing["building"])
    if s.drawing.get("lane"):
        assert b.distance(shapely.Polygon(s.drawing["lane"])) == pytest.approx(6.0, abs=0.2)
    assert not stairs_off_lot(b, StairLot(lot, 6.0))


def test_a_kept_room_plan_red_on_a_variance_miss_is_red_on_the_steps(green, monkeypatch) -> None:
    """fd8 bound, 1S1E19CC  -10100 / 1S1E16CC  -05900 / 1N1E36BA  -05700: the
    kept-room plan missed its fit with a variance path -- triage YELLOW,
    colour RED -- and passed as it read, red with only FOUNDATION-NEAR-CAP or
    -CLASS-UNREAD on it. It is RED on the steps' room, by name."""
    from flats.score import flags as flag_plan
    from flats.score.flags import Colour
    from flats.score.screen import Triage

    miss = flag_plan.Bind("fit_ft", 100.0, 120.0, 20.0, relief="variance", relief_tier="discretionary")
    soft = dataclasses.replace(green.signed, triage=Triage.yellow, binds=(miss,))
    assert soft.colour is Colour.red and soft.triage is Triage.yellow
    alt = dataclasses.replace(green, signed=soft, screening=dataclasses.replace(soft, binds=()))
    out = fc.reconciled(_with_hits(green), alt)
    assert out.design.stairs is None
    for x in (out.signed, out.screening):
        assert x.colour is Colour.red and fc.STAIR_ROOM in x.reasons
    # Through the loop too.
    out, _ = _loop(monkeypatch, green, lambda d: alt)
    assert out.signed.colour is Colour.red and fc.STAIR_ROOM in out.signed.reasons


# --- the stand-back on a corner (FOLLOWUPS 221, fd8c F-A) -----------------------

#: A corner: the door street along the south, the side street along the west,
#: its line a foot farther off the envelope than the south one.
CORNER_ENVELOPE = shapely.box(0, 0, 140, 120)
CORNER_STREETS = ((0.0, -2.0, 140.0, -2.0), (-3.0, 0.0, -3.0, 120.0))
#: The south lot line 2 ft off the envelope near the corner, 6 ft off it
#: from x = 70 on: the steps (4 ft) fit off the south face only east of 70
#: unless the plan stands back 2 ft.
CORNER_LOT = shapely.Polygon([(-5, -2), (70, -2), (70, -6), (145, -6), (145, 125), (-5, 125)])


def _corner_drawn(*, streets=CORNER_STREETS, lot=CORNER_LOT, stairs=4.0):
    fitter = Fitter(CORNER_ENVELOPE, angles=(0.0,))
    fit = fitter.fit(50.0, 25.0, allow_flip=False, placement=False, lane_ft=12.0)
    return draw(fitter, fit, width_ft=50.0, depth_ft=25.0, lane_ft=12.0, court_depth_ft=30.0,
                court_beyond_ft=10.0, street=streets,
                stair_lot=None if stairs is None else StairLot(lot, stairs))


def test_a_corner_stands_back_from_the_door_street_not_along_it() -> None:
    """1S2E16CB  -04300: ranked by the nearest street point, the window that
    slides along the door street (2 ft from it, ~70 ft from the side street)
    beat the one stepped 2 ft back in the corner (4 ft and 3 ft), and the
    side street's maximum front setback then failed. Ranked by the farthest
    street direction the stand-back keeps both faces near."""
    got = _corner_drawn()
    assert got is not None and got.fits
    assert not stairs_off_lot(got.building, StairLot(CORNER_LOT, 4.0))
    x0, y0, _, _ = got.building.bounds
    assert x0 == pytest.approx(0.0, abs=0.51)  # still against the side street
    assert 2.0 - 0.06 <= y0 <= 2.0 + 1.0  # stood back only as far as the steps need


def test_the_nearest_ranking_would_have_slid_off_the_side_street(monkeypatch) -> None:
    """The same lot with the farthest-street ranking switched off slides the
    plan east along the door street: the failure the new ranking closes."""
    from flats.fit import draw as draw_mod

    monkeypatch.setattr(draw_mod._Windows, "far", lambda self, at: self.building[at])
    got = _corner_drawn()
    assert got is not None and got.fits
    x0, y0, _, _ = got.building.bounds
    assert x0 >= 60.0 and y0 == pytest.approx(0.0, abs=0.51)


def test_one_street_direction_is_unchanged_by_the_corner_ranking(monkeypatch) -> None:
    """An interior lot (the door street only) slides along it exactly as
    before: with one street direction there is no farther street to keep."""
    from flats.fit import draw as draw_mod

    south = (CORNER_STREETS[0],)
    got = _corner_drawn(streets=south)
    monkeypatch.setattr(draw_mod._Windows, "far", lambda self, at: self.building[at])
    before = _corner_drawn(streets=south)
    assert got.building.equals(before.building)
    assert got.building.bounds[1] == pytest.approx(0.0, abs=0.51)


def test_a_corner_the_steps_do_not_push_is_unchanged() -> None:
    """Where the corner window keeps the steps' room, it is drawn where it
    is drawn with nothing kept: flush with both streets."""
    lot = shapely.box(-5, -10, 145, 125)
    kept = _corner_drawn(lot=lot)
    plain = _corner_drawn(stairs=None)
    assert kept.building.equals(plain.building)
    x0, y0, _, _ = kept.building.bounds
    assert x0 == pytest.approx(0.0, abs=0.51) and y0 == pytest.approx(0.0, abs=0.51)


def test_next_room_keeps_the_court_fixes_withheld(green) -> None:
    """1S124CC07300 (rel16): the second pass dropped the fixes the
    other-fixes search withheld, took the same fix again, and the search
    tried one fix six times."""
    s = _with_hits(green)
    kept = dataclasses.replace(s, design=s.design.reserving(StairRoom(passes=1, fixes_tried=((6.0, 0.0, 1.0),))))
    got = fc.next_room(kept)
    assert got is not None and got.passes == 2 and got.fixes_tried == ((6.0, 0.0, 1.0),)


# --- a hair past clear (Steph 2026-12-14) ---------------------------------------


def test_steps_a_tenth_of_a_foot_past_the_lot_line_pass_with_the_tight_note() -> None:
    """Steph 2026-12-14 (rulings.yaml 2026-12-14-steps-inch-not-a-failure):
    "no, missing by about an inch is not a failure" (rel19, Portland
    1S1E24DC07400, back steps 0.1 ft past the north line). Inside the fit's
    half foot the landing is no hit -- no room kept, no RED -- and is kept
    to be noted."""
    s = foundation_settings.load()
    run = model.unit_run_in(1, s) / 12  # 3.5 ft
    # The frame sets the drawn wall 0.13 ft off the plan's (the stretch onto
    # the ring), so the line sits 0.23 ft in from the plan foot: 0.1 ft past.
    lot = shapely.box(-10, -(run - 0.23), 100, 90)
    got = _room([_door("front", 10.0, 1)], lot=lot)
    assert got["hits"] == []
    assert [(h["hits"], h["by_ft"]) for h in got["tight"]] == [(fc.LOT_LINE, pytest.approx(0.1, abs=0.03))]
    assert all(v == 0.0 for v in got["need"].values())


def test_steps_six_tenths_past_the_lot_line_still_have_no_room() -> None:
    s = foundation_settings.load()
    run = model.unit_run_in(1, s) / 12
    lot = shapely.box(-10, -(run - 0.73), 100, 90)  # 0.6 ft past (see above)
    got = _room([_door("front", 10.0, 1)], lot=lot)
    assert [h["hits"] for h in got["hits"]] == [fc.LOT_LINE]
    assert got["hits"][0]["by_ft"] == pytest.approx(0.6, abs=0.03)
    assert "tight" not in got
    assert got["need"]["lot_ft"] == pytest.approx(run, abs=0.01)


def test_steps_a_hair_onto_the_court_pass_with_the_tight_note() -> None:
    s = foundation_settings.load()
    run = model.unit_run_in(4, s) / 12  # 75 in
    got = _room([_door("back", 20.0, 4)], lot=shapely.box(-10, -15, 100, 90), standoff=run - 0.3)
    assert got["hits"] == [] and [h["hits"] for h in got["tight"]] == [fc.COURT]


def test_the_tight_note_rides_below_the_yellow_line(green) -> None:
    from flats.score import flags as flag_plan
    from flats.score.flags import Colour

    tight = [{"door": "front door 1", "risers": 1, "run_ft": 3.5, "hits": fc.LOT_LINE, "by_ft": 0.1}]
    facts = {"state": "fits", "words": "foundation: fits", "stair_room": {"hits": [], "tight": tight}}
    out = fc._apply(green.signed, facts)
    assert out.colour is Colour.green
    (flag,) = [f for f in out.flags if f.code == fc.STAIR_TIGHT_FLAG]
    assert flag_plan.severity_of(flag, flag_plan.registry()) < flag_plan.colour_rules().yellow_at_severity
    assert "2026-12-14" in flag.source and "front door 1" in flag.source
    assert fc._apply(out, facts) == out  # idempotent


# --- a yard nobody can answer (rel19-fix) -----------------------------------------


def test_steps_on_the_court_share_the_half_foot_with_a_tight_fit() -> None:
    """1S110AA03700 and 1S2E18AD03900 (rel19-fix move read, finding 1): the
    fit misses by 0.5 ft and the steps land 0.2 ft on the court -- 0.7 ft of
    the same ground, past the half foot (coordinator 2026-12-15, Steph to
    confirm). A landing in a yard or past the lot line is other ground."""
    run = model.unit_run_in(1, foundation_settings.load()) / 12.0
    kw = dict(lot=shapely.box(-10, -30, 100, 90), standoff=run - 0.2)
    for miss, passes in ((0.0, True), (0.25, True), (0.5, False)):
        got = _room([_door("back", 10.0, 1)], fit_miss=miss, **kw)
        assert (got["hits"] == []) is passes, miss
        assert ("tight" in got) is passes
    assert got["need"]["court_ft"] == pytest.approx(run, abs=0.01)
    past = shapely.box(-10, -run + 0.2, 100, 90)
    assert _room([_door("front", 10.0, 1)], lot=past, fit_miss=0.5)["hits"] == []


def test_the_fits_own_miss_counts_only_inside_its_half_foot() -> None:
    def s(*checks, beside=False):
        view = SimpleNamespace(checks=tuple(SimpleNamespace(check=c, slack=v, tolerance=0.5) for c, v in checks))
        return SimpleNamespace(screening=view, signed=view, fit=SimpleNamespace(beside=beside))

    assert fc.fit_miss_of(s(("fit_ft", -0.5))) == 0.5
    assert fc.fit_miss_of(s(("fit_ft", 3.0))) == 0.0
    assert fc.fit_miss_of(s(("fit_ft", -14.0))) == 0.0  # RED on the fit itself
    assert fc.fit_miss_of(s(("fit_ft", 3.0), ("fit_across_ft", -0.4))) == 0.0
    assert fc.fit_miss_of(s(("fit_ft", 3.0), ("fit_across_ft", -0.4), beside=True)) == 0.4


def _tight(s, kind=fc.COURT, by=0.1):
    hit = {"door": "back door 1", "risers": 2, "run_ft": 4.42, "hits": kind, "by_ft": by}
    room = {"hits": [], "tight": [hit], "need": {}}
    return dataclasses.replace(s, foundation={"state": "fits", "stair_room": room})


def _tight_loop(monkeypatch, first, alt, kind=fc.COURT):
    """``foundation_checked`` on ``first``, its steps passing on their half
    foot (``kind``), the placement with room for them answering ``alt``."""
    from flats.ingest import quadfit

    seen = []

    def plain(lot, designs, **kw):
        seen.append(designs[0].stairs)
        return [dataclasses.replace(alt, design=designs[0])]

    def cap(s, **kw):
        clear = {"state": "fits", "stair_room": {"hits": [], "need": {}}}
        return _tight(s, kind) if s.design.stairs is None else dataclasses.replace(s, foundation=clear)

    monkeypatch.setattr(quadfit, "_screen_lot_plain", plain)
    monkeypatch.setattr(fc, "checked", cap)
    (out,) = quadfit.foundation_checked(first.lot, [first.design], [first], rules=None, policy=None, relief=None,
                                        step_deg=30.0, roads=None, terrain=object())
    return out, seen


def test_a_tight_first_spot_held_yellow_gives_way_to_a_clean_green_one(green, monkeypatch) -> None:
    """1N2E19BC10600, 1N2E25CD04200, 22E09BC02200 (rel19-fix move read,
    finding 4): YELLOW where the steps pass on their half foot, GREEN one
    placement on with the steps clear."""
    from flats.score.flags import Colour

    out, seen = _tight_loop(monkeypatch, _yellow(green), green)
    assert seen == [StairRoom(court_ft=4.42, passes=1)]
    assert out.signed.colour is Colour.green and out.foundation["stair_room"]["state"] == "moved"
    # No better there: the first spot and its note stand.
    out, seen = _tight_loop(monkeypatch, _yellow(green), _yellow(green))
    assert len(seen) == 1 and out.signed.colour is Colour.yellow and out.foundation["stair_room"]["tight"]


def test_a_green_drawn_with_steps_past_the_lot_line_takes_the_spot_that_keeps_them_on(green, monkeypatch) -> None:
    """1S1E29AA01100 (finding 6): GREEN either way, the steps drawn 0.5 ft
    past the lot line with 26 ft to spare. A GREEN whose steps only touch
    the court is not stood again, and a worse spot never replaces it."""
    out, seen = _tight_loop(monkeypatch, green, green, kind=fc.LOT_LINE)
    assert seen == [StairRoom(lot_ft=4.42, passes=1)] and not out.foundation["stair_room"].get("tight")
    out, seen = _tight_loop(monkeypatch, green, _yellow(green), kind=fc.LOT_LINE)
    assert out.foundation["stair_room"]["tight"] and out.signed.colour is green.signed.colour
    _out, seen = _tight_loop(monkeypatch, green, green)
    assert seen == []


def test_a_building_that_misses_the_smaller_yard_is_not_held_for_it(green) -> None:
    """Wilsonville 31W24DB00900 (finding 5): the open street-side yard is
    charged at its ten-foot floor and the building still misses by 22.5 ft.
    The yard left open is not what stops it: RED."""
    from types import SimpleNamespace

    from flats.score.flags import Colour

    yard = [{"door": "front door 1", "risers": 3, "run_ft": 5.3, "hits": fc.YARD, "by_ft": 4.0}]
    tied = dataclasses.replace(green, rules=dataclasses.replace(green.rules, ambiguous=("setback_street_side_ft",)))

    def with_fit(slack):
        check = SimpleNamespace(check="fit_ft", slack=slack, tolerance=0.5)
        rest = tuple(c for c in tied.signed.checks if c.check not in ("fit_ft", "fit_across_ft"))
        v = dataclasses.replace(tied.signed, checks=(*rest, check))
        return dataclasses.replace(tied, signed=v, screening=v)

    assert fc.yard_unsettled(with_fit(-22.5), yard) == ()
    assert fc.yard_unsettled(with_fit(-0.5), yard) == ("setback_street_side_ft",)
    assert fc.yard_unsettled(with_fit(3.0), yard) == ("setback_street_side_ft",)
    assert fc.no_room(_with_hits(with_fit(-22.5), hits=yard)).signed.colour is Colour.red


def test_steps_only_in_a_yard_the_code_leaves_open_are_held_not_red(green) -> None:
    """Wilsonville PDR3 31W24DB00800 (rel19 move read, finding 5): the
    street-side yard is 20% of a lot width nobody measured (RULE-AMBIGUOUS
    setback_street_side_ft) and the steps cleared the narrower figure. A
    yard-only landing on an unanswered setback is YELLOW with the flag, never
    RED; on a signed setback, or with a hit off the yard, it is RED."""
    from flats.score.flags import Colour

    yard = [{"door": "front door 1", "risers": 3, "run_ft": 5.3, "hits": fc.YARD, "by_ft": 4.0}]
    # The fixture's own fit misses; the lot read here fits under the open yard.
    fits = dataclasses.replace(green.signed, checks=())
    green = dataclasses.replace(green, signed=fits, screening=fits)
    tied = dataclasses.replace(green, rules=dataclasses.replace(green.rules, ambiguous=("setback_street_side_ft",)))
    out = fc.no_room(_with_hits(tied, hits=yard))
    for x in (out.signed, out.screening):
        assert x.colour is Colour.yellow and not any(b.check == fc.STAIR_CHECK for b in x.binds)
        (flag,) = [f for f in x.flags if f.code == fc.STAIR_ROOM_FLAG]
        assert "setback_street_side_ft" in flag.source and "held YELLOW" in flag.source
    assert fc.yard_unsettled(tied, yard) == ("setback_street_side_ft",)
    # Signed setbacks: RED as before.
    signed = dataclasses.replace(green, rules=dataclasses.replace(green.rules, ambiguous=(), untrusted=()))
    assert fc.no_room(_with_hits(signed, hits=yard)).signed.colour is Colour.red
    # Unsigned is the corpus's ordinary state, not an unanswered rule: RED.
    unsigned = dataclasses.replace(green, rules=dataclasses.replace(green.rules, ambiguous=(),
                                                                   untrusted=("setback_side_ft",)))
    assert fc.no_room(_with_hits(unsigned, hits=yard)).signed.colour is Colour.red
    # A landing past the lot line binds whatever the yard reads.
    assert fc.no_room(_with_hits(tied, hits=[*yard, HITS[1]])).signed.colour is Colour.red


# --- two half feet on one strip: held, not red (coordinator 2026-12-16) ---------------


def _shared(s, by=0.21, miss=0.5):
    hits = [{"door": "back door 1", "risers": 2, "run_ft": 4.42, "hits": fc.COURT, "by_ft": by}]
    room = {"hits": hits, "need": {"court_ft": 4.42, "flank_ft": 0.0, "lot_ft": 0.0}, "shared_ft": miss}
    return dataclasses.replace(s, foundation={"state": "fits", "stair_room": room})


def test_the_steps_say_when_only_the_fits_miss_takes_them_past() -> None:
    run = model.unit_run_in(1, foundation_settings.load()) / 12.0
    lot = shapely.box(-10, -30, 100, 90)
    both = _room([_door("back", 10.0, 1)], lot=lot, standoff=run - 0.2, fit_miss=0.5)
    assert both["hits"] and both["shared_ft"] == 0.5
    # Past the steps' own half foot it is a landing like any other.
    far = _room([_door("back", 10.0, 1)], lot=lot, standoff=run - 0.8, fit_miss=0.5)
    assert far["hits"] and "shared_ft" not in far
    alone = _room([_door("back", 10.0, 1)], lot=lot, standoff=run - 0.8, fit_miss=0.0)
    assert alone["hits"] and "shared_ft" not in alone


def test_a_lot_using_both_half_feet_is_held_yellow_where_no_other_spot_does_better(green) -> None:
    """1S2E06AD04200 and 1S212AA03800 read RED beside 1S110AA03700's YELLOW:
    the moved plan failed another check, and the first placement's steps miss
    only by what its fit does."""
    from flats.score.flags import Colour

    first = _shared(green)
    out = fc.no_room(first)
    assert out.signed.colour is Colour.yellow and not out.signed.binds
    assert fc.STAIR_SHARED in out.signed.reasons and fc.STAIR_ROOM not in out.signed.reasons
    assert [f.code for f in out.signed.flags] == [fc.STAIR_SHARED_FLAG]
    # The moved plan red on another check, or on its own steps: YELLOW.
    for alt in (_reds(green, "steep_ground"), fc.no_room(_with_hits(green))):
        got = fc.reconciled(first, alt)
        assert got.signed.colour is Colour.yellow and fc.STAIR_SHARED in got.signed.reasons
    # A first placement whose steps miss by more keeps its RED, and a lot
    # already red is not lifted.
    assert fc.reconciled(_with_hits(green), _reds(green, "steep_ground")).signed.colour is Colour.red
    assert fc.no_room(_shared(_reds(green, "fit_ft"))).signed.colour is Colour.red


def _reds(s, check):
    from flats.score import flags as flag_plan
    from flats.score.screen import Triage

    v = dataclasses.replace(s.signed, triage=Triage.red, binds=(flag_plan.Bind(check, 1.0, 0.0, 1.0),))
    return dataclasses.replace(s, signed=v, screening=v)


# --- somebody else's road or only driveway across the lot (FOLLOWUPS 578) ----------


def _on_way(doors, others, *, lot=shapely.box(-10, -15, 100, 90), yards=True):
    """The front wall is y = 0, the street south of it; the whole lot less
    ``others`` is ground for every count of steps, as Portland's low steps read."""
    s = foundation_settings.load()
    ground = lot if others is None else lot.difference(others)
    return fc.stair_room_of(frame(RING, STREET), SimpleNamespace(doors=doors), s, lot=lot, court=None, lane=None,
                            standoff_ft=5.0, beside=False, yards={0: ground} if yards else None, others=others)


@pytest.mark.parametrize("yards", [True, False])
def test_steps_do_not_stand_on_a_private_road_the_yard_would_let_them_into(yards) -> None:
    """1S2E15BB  -09200 and four more, GREEN with steps 2 to 3.4 ft out on one."""
    road = shapely.box(-10, -15, 100, -1)
    run = model.unit_run_in(2, foundation_settings.load()) / 12
    assert _on_way([_door("front", 20.0, 2)], None, yards=yards)["hits"] == []
    got = _on_way([_door("front", 20.0, 2), _door("back", 20.0, 2)], road, yards=yards)
    (hit,) = got["hits"]
    assert (hit["door"], hit["hits"], hit[fc.OTHERS]) == ("front door 1", fc.YARD, True)
    assert hit["by_ft"] == pytest.approx(run - 1.0, abs=0.2)
    assert got["need"]["lot_ft"] == pytest.approx(run, abs=0.01) and got["need"][fc.YARD_RISERS] == 2
    assert "somebody else's road" in fc._hit_words(got["hits"]) and "required yard" not in fc._hit_words(got["hits"])


def test_a_landing_level_with_the_ground_keeps_off_it_too(green) -> None:
    road = shapely.box(-10, -15, 100, -1)
    got = _on_way([_door("front", 20.0, 0)], road)
    (hit,) = got["hits"]
    assert (hit["risers"], hit["hits"], hit["by_ft"]) == (0, fc.YARD, pytest.approx(2.0, abs=0.2))
    # No step stands in a yard: only the way and the lot line are kept clear of.
    assert got["need"]["lot_ft"] == 3.0 and fc.YARD_RISERS not in got["need"]
    held = fc.no_room(_with_hits(green, hits=[hit]))
    assert held.signed.colour.value == "yellow" and not held.signed.binds


def test_steps_within_half_a_foot_of_it_are_noted_not_held() -> None:
    """1S2E01DC  -03000: an inch is not a failure (Steph 2026-12-14)."""
    run = model.unit_run_in(1, foundation_settings.load()) / 12
    got = _on_way([_door("front", 20.0, 1)], shapely.box(-10, -15, 100, 0.3 - run))
    assert got["hits"] == [] and [h["by_ft"] for h in got["tight"]] == [pytest.approx(0.3, abs=0.2)]
    assert _on_way([_door("front", 20.0, 1)], shapely.box(-10, -15, 100, 0.9 - run))["hits"]


def test_steps_right_across_a_narrow_way_are_not_near_its_far_side() -> None:
    way = shapely.box(-10, -4.2, 100, -1)
    run = model.unit_run_in(2, foundation_settings.load()) / 12
    (hit,) = _on_way([_door("front", 20.0, 2)], way)["hits"]
    assert run > 4.2 and hit["by_ft"] == pytest.approx(3.2, abs=0.05)
