"""The four findings of the rel21b move read (lane rel21b-read-fixes).

1. 1S112BC01600 (Beaverton RMC): the fit misses by 0.5 ft and both front
   steps land 0.4 ft on the lane -- 0.9 ft of the same paving, past the half
   foot. A landing on the lane or the drive shares the fit's miss as a court
   landing does (coordinator 2026-12-18, rulings.yaml
   2026-12-18-steps-on-the-drive-share-the-fits-half-foot). Was GREEN.
2. 1S101AC01300 (Washington County R-5): the plan the strip search stood
   elsewhere came out YELLOW on its doors; the plan as first drawn found a
   GREEN spot. The first plan is read too, whole, and the better kept (Steph
   2026-11-03, 2026-11-03-green-plan-beats-yellow-preferred).
3. Gateway's 1N2E34CC-05600, 1N2E34BC-04300, 1N2E34CC-06500, 1N2E36CB-02300
   (PDX_PLAN_VEHICLE_AREA) and 1S2E09BB-08902 (its fire route, 196.1 ft):
   RED, but shown on the street-facing fit miss, whose variance path read
   the if-signed answer YELLOW. The sideways reading that fits is shown.
4. 1N127AC04100: the colour rests on the routed drive, the row drew the
   one the rest of the screen drew.
"""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest
import shapely

from flats.foundation import model
from flats.foundation import settings as foundation_settings
from flats.foundation.frame import frame
from flats.ingest import foundation_cap as fc
from flats.ingest import quadfit as q
from flats.score.flags import Colour
from flats.score.screen import Triage
from flats.tests.test_passing_plan import _held, green  # noqa: F401
from flats.tests.test_quadfit_bridge import corpus, policies  # noqa: F401
from flats.tests.test_shown_green_gates import held_on_its_own

pytestmark = pytest.mark.unit


# --- 1. steps on the lane or the drive share the fit's half foot -------------------

#: An 80 x 25 building, the street along its south face (y = 0).
RING = [[0.0, 0.0], [80.0, 0.0], [80.0, 25.0], [0.0, 25.0], [0.0, 0.0]]
STREET = ((-50.0, -20.0, 150.0, -20.0),)
COURT = [[0.0, 25.0], [92.0, 25.0], [92.0, 72.0], [0.0, 72.0], [0.0, 25.0]]
LOT = shapely.box(-10, -30, 100, 90)


def _front_doors():
    return [model.DoorResult("front", x, 30.0, 2, 0.0, False, False, 0.0, units=1) for x in (20.0, 60.0)]


def _run_ft() -> float:
    return model.unit_run_in(1, foundation_settings.load()) / 12.0


def _room(*, fit_miss: float, lane=None, drive=None):
    fr = frame(RING, STREET)
    return fc.stair_room_of(fr, SimpleNamespace(doors=_front_doors()), foundation_settings.load(), lot=LOT,
                            court=COURT, lane=lane, standoff_ft=5.0, beside=False, fit_miss_ft=fit_miss,
                            drive=drive)


def _strip_under_the_doors(on_ft: float):
    """A strip of paving across the front, ``on_ft`` under the steps' feet."""
    top = -(_run_ft() - on_ft)
    return shapely.box(-5, top - 12.0, 85, top)


@pytest.mark.parametrize("kind", [fc.LANE, fc.DRIVE])
def test_steps_on_the_lane_or_drive_share_the_half_foot_with_a_tight_fit(kind) -> None:
    """1S112BC01600: fit 0.5 ft short, both front steps 0.4 ft on the lane.
    Alone, 0.4 ft is inside the half foot (tight, a note); with the fit's
    0.5 ft it is 0.9 ft of the same paving -- held, not passed."""
    paving = _strip_under_the_doors(0.4)
    kw = ({"lane": [list(c) for c in paving.exterior.coords]} if kind == fc.LANE
          else {"drive": lambda steps: (paving, 12.0)})
    alone = _room(fit_miss=0.0, **kw)
    assert alone["hits"] == [] and {h["hits"] for h in alone["tight"]} == {kind}
    assert len(alone["tight"]) == 2 and all(0.0 < h["by_ft"] <= fc.STAIR_TIGHT_FT for h in alone["tight"])
    shared = _room(fit_miss=0.5, **kw)
    assert {h["hits"] for h in shared["hits"]} == {kind} and len(shared["hits"]) == 2
    assert "tight" not in shared and shared["shared_ft"] == pytest.approx(0.5)


def test_a_lane_landing_held_on_the_shared_foot_is_yellow_not_green(green) -> None:  # noqa: F811
    """The held answer: YELLOW with FOUNDATION_STAIR_SHARED, never RED (the
    steps alone are inside the half foot) and never GREEN."""
    hits = [{"door": f"front door {i}", "risers": 1, "run_ft": 3.5, "hits": fc.LANE, "by_ft": 0.4} for i in (1, 2)]
    room = {"hits": hits, "need": {"flank_ft": 3.5}, "shared_ft": 0.5}
    held = dataclasses.replace(green, foundation={"state": "fits", "stair_room": room})
    assert fc.shared_only(held)
    out = fc.no_room(held)
    assert out.signed.colour is Colour.yellow
    assert fc.STAIR_SHARED in out.signed.reasons


def test_the_ruling_is_registered_as_the_coordinators_call() -> None:
    from pathlib import Path

    import yaml

    rows = yaml.safe_load((Path(__file__).resolve().parents[1] / "config" / "rulings.yaml").read_text(encoding="utf-8"))
    (row,) = [r for r in rows if r["id"] == "2026-12-18-steps-on-the-drive-share-the-fits-half-foot"]
    assert "COORDINATOR CALL" in row["ruling"] and "not a Steph ruling" in row["ruling"]
    assert "2026-12-18-steps-on-the-drive-share-the-fits-half-foot" in fc.SHARED_RULING


# --- 2. a plan moved for its strip, not GREEN: the first plan read too --------------


def _yellow(s):
    """``s`` held YELLOW on a door near the cap (1S101AC01300's moved plan)."""
    out = _held(s, fc.NEAR_FLAG)
    assert out.signed.colour is Colour.yellow
    return out


def _loop(monkeypatch, moved, first):
    """``foundation_checked`` on ``moved`` with the doors' searches passed
    straight through; the whole screen again answers ``first``, noting
    whether the strip move was switched off for it."""
    asked: list[bool] = []

    def plain(lot, designs, **kw):
        asked.append(q._STRIP_PLACING.get())
        return [first]

    monkeypatch.setattr(q, "_screen_lot_plain", plain)
    monkeypatch.setattr(q, "_foundation_one", lambda lot, design, s, **kw: s)
    monkeypatch.setattr(q.passing_plan, "passing_spot", lambda x, **kw: x)
    (out,) = q.foundation_checked(moved.lot, [moved.design], [moved], rules=None, policy=None, relief=None,
                                  step_deg=30.0, roads=None, terrain=object())
    return out, asked


def test_a_moved_plan_yellow_on_its_doors_gives_way_to_the_first_plan_green(green, monkeypatch) -> None:  # noqa: F811
    """1S101AC01300: the moved plan YELLOW (FOUNDATION_NEAR_CAP), the first
    plan GREEN -- the first plan is kept, whole, read with no strip move."""
    moved = dataclasses.replace(_yellow(green), strip_moved=True)
    first = dataclasses.replace(green, drawing={**green.drawing, "first": True})
    out, asked = _loop(monkeypatch, moved, first)
    assert asked == [False]
    assert out is first and out.signed.colour is Colour.green


def test_the_first_plan_is_kept_only_where_it_reads_better(green, monkeypatch) -> None:  # noqa: F811
    moved = dataclasses.replace(_yellow(green), strip_moved=True)
    out, asked = _loop(monkeypatch, moved, _yellow(green))
    assert asked == [False] and out is moved
    red = held_on_its_own(green, Triage.red, "", "")
    out, _ = _loop(monkeypatch, moved, red)
    assert out is moved


def test_a_plan_not_moved_or_green_is_not_read_again(green, monkeypatch) -> None:  # noqa: F811
    out, asked = _loop(monkeypatch, _yellow(green), green)
    assert asked == [] and out.signed.colour is Colour.yellow
    out, asked = _loop(monkeypatch, dataclasses.replace(green, strip_moved=True), _yellow(green))
    assert asked == [] and out.signed.colour is Colour.green


def test_the_strip_search_marks_the_plan_it_moves_and_stands_still_when_off(corpus, policies) -> None:  # noqa: F811
    """A real Washington County R-5 lot whose drive misses the strip: the
    strip search stands the plan elsewhere and marks it; with the strip move
    off (the first plan's reading) it is not moved and stays RED on the
    strip."""
    from flats.tests.test_lost_green_fix import WIDER_BEHIND, _screened

    _lot, after = _screened(corpus, policies, WIDER_BEHIND, "FSSSRS")
    assert after.strip_moved is True and after.signed.colour is Colour.green
    with q.strip_placing_off():
        _lot, still = _screened(corpus, policies, WIDER_BEHIND, "FSSSRS")
    assert still.strip_moved is False
    assert q.DRIVE_STRIP_CHECK in {b.check for b in still.signed.binds}


# --- 3. a sideways reading that fits and is RED elsewhere is the one shown ----------


@dataclasses.dataclass(frozen=True)
class _Reading:
    """The parts of a :class:`~flats.ingest.quadfit.Screened` the side-door
    search reads (a dataclass, so the swap can mark the reading it shows)."""

    signed: SimpleNamespace
    screening: SimpleNamespace
    fit: SimpleNamespace
    lot: SimpleNamespace
    street_court_short: bool = False


def _reading(colour: Colour, *, fits: bool, binds: tuple[str, ...], triage: Triage, side: bool = True,
             slack_ft: float = 2.0):
    checks = tuple(
        SimpleNamespace(check=b, verdict=q.CheckVerdict.fails) for b in binds if b == "fit_ft"
    )
    view = SimpleNamespace(colour=colour, triage=triage, binds=tuple(SimpleNamespace(check=b) for b in binds),
                           checks=checks)
    facts = SimpleNamespace(entrance_side_fit=(26.84, 29.84) if side else None, landlocked=False)
    fit = SimpleNamespace(fits=fits, court_across_ft=None, slack_ft=slack_ft)
    return _Reading(signed=view, screening=view, fit=fit, lot=SimpleNamespace(facts=facts))


#: The street-facing miss: RED on the fit, if signed YELLOW on its variance.
STREET_MISS = _reading(Colour.red, fits=False, binds=("fit_ft",), triage=Triage.yellow, side=False)
#: Gateway's townhouse form turned sideways: fits, RED on the vehicle area.
VEHICLE_AREA = _reading(Colour.red, fits=True, binds=("PDX_PLAN_VEHICLE_AREA",), triage=Triage.red)
#: 1S2E09BB-08902's narrow drive turned sideways: fits, RED on the fire route.
FIRE_ROUTE = _reading(Colour.red, fits=True, binds=("fire_access_ft",), triage=Triage.red)
#: The sideways apartment form: RED on its own fit.
SIDE_MISS = _reading(Colour.red, fits=False, binds=("fit_ft",), triage=Triage.yellow)


def _side_door(monkeypatch, side):
    monkeypatch.setattr(q, "_street_fit_missed", lambda s, design: (26.84, 29.84))
    monkeypatch.setattr(q, "door_bearings", lambda lot: (0.0,))
    monkeypatch.setattr(q, "side_doors", lambda lot, missed: lot)
    monkeypatch.setattr(q, "_screen_lot_plain", lambda lot, designs, **kw: [side])
    lot = SimpleNamespace(facts=SimpleNamespace(entrance_side_fit=None, landlocked=False))
    (out,) = q.side_door_checked(lot, [object()], [STREET_MISS], rules=None, policy=None, relief=None)
    return out


@pytest.mark.parametrize("side", [VEHICLE_AREA, FIRE_ROUTE], ids=["vehicle-area", "fire-route"])
def test_a_sideways_plan_red_on_another_check_is_the_reason_shown(monkeypatch, side) -> None:
    out = _side_door(monkeypatch, side)
    # The sideways reading is the one shown (marked, for the last tries, as
    # standing in for a court miss: rel22 move read, finding A).
    assert dataclasses.replace(out, street_court_short=False) == side
    # The if-signed answer is the true one: RED, not the fit miss's YELLOW.
    assert out.signed.colour is Colour.red and out.signed.triage is Triage.red


def test_a_sideways_plan_that_misses_its_own_fit_keeps_the_street_reading(monkeypatch) -> None:
    assert _side_door(monkeypatch, SIDE_MISS) is STREET_MISS


def test_within_the_side_search_the_form_that_fits_is_the_red_shown() -> None:
    """04300, 02300, 06500: the apartment form missed its fit sideways and
    the townhouse form fitted, RED on the vehicle area; 08902: the wide lane
    missed, the narrow drive fitted, RED on the fire route. Only on the
    side-door search: elsewhere a RED fit miss is what asks for that
    search, so it is never traded away there."""
    marked = SimpleNamespace(facts=SimpleNamespace(entrance_side_fit=(26.84, 29.84)))
    plain = SimpleNamespace(facts=SimpleNamespace(entrance_side_fit=None))
    assert q._shows_red_elsewhere(marked, SIDE_MISS, VEHICLE_AREA)
    assert q._shows_red_elsewhere(marked, SIDE_MISS, FIRE_ROUTE)
    assert not q._shows_red_elsewhere(plain, SIDE_MISS, VEHICLE_AREA)
    # The kept reading already fits (RED for its own reason): it stands.
    assert not q._shows_red_elsewhere(marked, FIRE_ROUTE, VEHICLE_AREA)
    # The other reading misses too: nothing better to show.
    assert not q._shows_red_elsewhere(marked, SIDE_MISS, SIDE_MISS)
    yellow = _reading(Colour.yellow, fits=True, binds=(), triage=Triage.yellow)
    assert not q._shows_red_elsewhere(marked, yellow, VEHICLE_AREA)


# --- 4. the routed drive is the drive drawn -----------------------------------------


BUILDING = [[0.0, 40.0], [80.0, 40.0], [80.0, 65.0], [0.0, 65.0], [0.0, 40.0]]
DRAWN = [[10.0, 0.0], [22.0, 0.0], [22.0, 40.0], [10.0, 40.0], [10.0, 0.0]]
ROUTE = [[12.0, 0.0], [24.0, 0.0], [24.0, 40.0], [12.0, 40.0], [12.0, 0.0]]


def test_the_row_draws_the_routed_drive_past_its_own_building() -> None:
    drawing = {"building": BUILDING, "drive": DRAWN, q.STRIP_ROUTE_KEY: {"building": BUILDING, "drive": ROUTE}}
    shown = q.shown_drawing(drawing)
    assert shown["drive"] == ROUTE and q.STRIP_ROUTE_KEY not in shown
    assert drawing["drive"] == DRAWN  # the screen's own drawing is not changed
    # A route measured past another building is not this plan's: dropped.
    moved = {**drawing, "building": [[x + 5, y] for x, y in BUILDING]}
    assert q.shown_drawing(moved)["drive"] == DRAWN
    assert q.shown_drawing({"building": BUILDING, "drive": DRAWN}) == {"building": BUILDING, "drive": DRAWN}
    assert q.shown_drawing(None) is None


def test_a_routed_strip_reading_carries_its_route_into_the_drawing(corpus, policies) -> None:  # noqa: F811
    """19 ft beside the building (test_drive_strip_firsttry's wide gap): the
    strip's drive is routed over the lot and keeps the 5 ft strip. The
    colour stands; the drawing carries that route, and the row draws it."""
    from flats.tests.test_drive_strip_firsttry import _washco

    lot, s = _washco(corpus, policies, width=110.0, building_x0=19.0)
    got = q.strip_drawn_reading(s, lot, s.rules, tol_ft=0.5)
    assert got.drive_routed and got.drive_ring
    out = q.strip_drive_checked(s, lot, policies[0])
    assert out.signed == s.signed and out.screening == s.screening
    route = out.drawing[q.STRIP_ROUTE_KEY]
    assert route["building"] == s.drawing["building"]
    shown = q.shown_drawing(out.drawing)
    assert shown["drive"] == route["drive"] and q.STRIP_ROUTE_KEY not in shown
    drive = shapely.Polygon(shown["drive"])
    # The route keeps the strip: 5 ft (less the half foot) off the side lines.
    west, east = lot.lot_geom.bounds[0], lot.lot_geom.bounds[2]
    assert drive.bounds[0] - west >= 4.5 and east - drive.bounds[2] >= 4.5
    # Asked again, the same.
    assert q.strip_drive_checked(out, lot, policies[0]) is out
