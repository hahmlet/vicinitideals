"""A building is turned round before its lot is held on its drive, and a RED
that only one way round, or only a lane, gives is asked once more (FOLLOWUPS
388, :func:`flats.ingest.all_holds.held_turned`, :data:`flats.ingest.all_holds.
COURT_OPENED`).

The real lots are the scan's own rows (``fixtures/turned_real_lots.json``),
screened with no truck roads and no elevations held: 12E32BB00400 (Clackamas
County), 1S2E12CC  -00804 and 1S118AB02000, whose drive was held with the
building end-on and which pass broadside, the first by the spots' own search,
which now turns the building too (FOLLOWUPS 385); 1S1E20CD  -09600 (Portland),
a corner RED for want of a lane off its quieter front, whose court opens
straight on that front.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from shapely.geometry import MultiLineString, Polygon

from flats.designs.model import Orientation, load_catalog
from flats.encode.load import load_trusted
from flats.fit.rectangle import only_orientation, orientation_held
from flats.ingest import all_holds, court_spot, turned
from flats.ingest import quadfit as q
from flats.ingest.quadfit import DRIVE_STRIP_TIGHT_FLAG, StripDrawn, strip_drive_checked
from flats.score import flags as flag_plan
from flats.score import relief, slack
from flats.score.flags import Colour
from flats.tests.test_all_holds import BEHIND, ON, _held, _plan
from flats.tests.test_drive_spot import corpus, policies  # noqa: F401
from flats.tests.test_drive_strip_firsttry import _washco

pytestmark = pytest.mark.unit

LOTS = json.loads((Path(__file__).parent / "fixtures" / "turned_real_lots.json").read_text(encoding="utf-8"))["lots"]
WIDE, DEEP = Orientation.width_facing, Orientation.depth_facing


@pytest.fixture(autouse=True)
def _courts_as_drawn() -> None:
    """The real lots are screened as the scan does: the suite's courts, which
    ask a car for no room, are not."""


# --- the real lots -------------------------------------------------------------


@pytest.fixture(scope="module")
def rules():
    return load_trusted(strict=False).rules


def _held_as_read(v):
    if isinstance(v, dict):
        return bytes.fromhex(v["hex"])
    return tuple(_held_as_read(x) for x in v) if isinstance(v, list) else v


def _screen(tlid, rules):
    q.foundation_cap.forget()  # as the scan does before each lot
    lot = q.lot_from_row({k: _held_as_read(v) for k, v in LOTS[tlid].items()}, rules.layers)
    (s,) = q.screen_lot(
        lot, load_catalog().active(), rules=rules, policy=slack.load_policy(), relief=relief.load_policy(), step_deg=1.0,
    )
    return s


@pytest.mark.parametrize(
    ("tlid", "hold"),
    [("1S2E12CC  -00804", "ACCESS-DRIVE-UNDRAWN"), ("1S118AB02000", "SIGHT-DRIVEWAY")],
)
def test_a_lot_held_on_its_drive_end_on_is_green_broadside(rules, monkeypatch, tlid, hold) -> None:
    s = _screen(tlid, rules)
    assert s.signed.colour is Colour.green and s.fit.orientation is WIDE and not s.signed.binds
    facts = s.foundation[all_holds.TURNED_KEY]
    assert facts["way"] == WIDE.value and hold in facts["first_held"] and facts["first_missed"] == []
    assert orientation_held() is None
    monkeypatch.setattr(all_holds, "held_turned", lambda lot, designs, got, **k: got)
    was = _screen(tlid, rules)
    assert was.signed.colour is Colour.yellow and was.fit.orientation is DEEP
    assert hold in {f.code for f in was.signed.flags}
    # Its court opens elsewhere: the plan taken is not the held one let through.
    assert Polygon(was.drawing["court"]).symmetric_difference(Polygon(s.drawing["court"])).area > 1000


def test_a_corner_held_end_on_is_green_broadside_whichever_search_turns_it(rules) -> None:
    s = _screen("12E32BB00400", rules)
    assert s.signed.colour is Colour.green and s.fit.orientation is WIDE and not s.signed.binds
    assert all_holds.TURNED_KEY in s.foundation or all_holds.KEY in s.foundation


def test_a_corner_with_no_room_for_a_lane_opens_its_court_on_the_quiet_front(rules, monkeypatch) -> None:
    s = _screen("1S1E20CD  -09600", rules)
    assert s.signed.colour is Colour.green and not s.drawing.get("lane")
    assert "court_opened" in s.foundation
    # Its court's way out is to the front, the street of the lowest class.
    front = [e for e in s.lot.edges.edges if e.cls is q.EdgeClass.front]
    assert min(e.street_rank for e in front) == 0
    monkeypatch.setattr(all_holds, "COURT_OPENED", dataclasses.replace(all_holds.COURT_OPENED, may=lambda *a: False))
    was = _screen("1S1E20CD  -09600", rules)
    assert was.signed.colour is Colour.red and {b.check for b in was.signed.binds} == {"fit_ft"}


# --- which answers are turned -----------------------------------------------------


def _way(s, way=DEEP):
    """``s``, a real fitted plan, standing ``way``."""
    return dataclasses.replace(s, fit=dataclasses.replace(s.fit, orientation=way))


@pytest.fixture
def plan(corpus, policies, monkeypatch):  # noqa: F811
    s = _way(_plan(corpus, policies, ON, BEHIND))
    monkeypatch.setattr(turned, "other_way", lambda s: turned._OTHER[s.fit.orientation])
    return s


def _missing(s, *checks, colour=Colour.red):
    binds = tuple(flag_plan.Bind(c, 9.0, 0.0, -9.0, source="x") for c in checks)
    signed = dataclasses.replace(s.signed, binds=binds)
    s = dataclasses.replace(s, signed=signed, screening=dataclasses.replace(s.screening, binds=binds))
    assert s.signed.colour is colour
    return s


def test_only_a_lot_held_on_where_its_plan_stands_is_turned(plan) -> None:
    def ask(s, may=True):
        return all_holds.worth_turning_held(s, s.design, lambda s: may)

    assert ask(plan) is None  # GREEN
    for code in ("ACCESS-DRIVE-UNDRAWN", "SIDE-YARD-PARKING-SILENT", "FACT-ABUTS-NONRESIDENTIAL-ZONE"):
        assert ask(_held(plan, code)) is WIDE
    assert ask(_held(plan, "ACCESS-DRIVE-UNDRAWN", "RESOURCE-PERMIT")) is None  # the lot's own
    # No spot on the lot clears its drive: turning it does not either.
    assert ask(_held(plan, "ACCESS-DRIVE-UNDRAWN"), may=False) is None
    assert ask(_missing(_held(plan, "ACCESS-DRIVE-UNDRAWN"), "foundation_stair_room")) is None


def test_a_red_is_turned_only_where_the_spot_decides_it(plan) -> None:
    ask = all_holds.worth_turning_red
    assert ask(plan, plan.design) is None
    assert ask(_missing(plan, "foundation_stair_room", "fire_access_ft"), plan.design) is WIDE
    for check in ("fit_ft", "min_lot_area_sqft", "far"):
        assert ask(_missing(plan, "foundation_stair_room", check), plan.design) is None


# --- what is taken ------------------------------------------------------------------


def _turn(first, alt, *, plain=None):
    """``first``'s answer with ``alt`` the whole screen turned."""
    asked = []

    def again(some):
        asked.append(orientation_held())
        return [alt]

    got = all_holds.held_turned(
        first.lot, [first.design], [first], again=again, first=lambda some: [plain or alt], may=lambda s: True,
    )
    return got[0], asked


@pytest.fixture
def clear(monkeypatch):
    """The turned plan's way in and walls, measured in their own tests."""
    seen = {"sound": True, "walls": True}
    monkeypatch.setattr(court_spot, "sound", lambda first, s, lot, **k: seen["sound"])
    monkeypatch.setattr(all_holds, "walls_near", lambda s: seen["walls"])
    return seen


def test_a_green_turned_plan_wins_and_nothing_less_does(plan, clear) -> None:
    first = _held(plan, "ACCESS-DRIVE-UNDRAWN")
    alt = _way(plan, WIDE)
    got, asked = _turn(first, alt)
    assert got.signed.colour is Colour.green and got.fit.orientation is WIDE and asked == [WIDE]
    assert got.foundation[all_holds.TURNED_KEY]["first_held"] == ["ACCESS-DRIVE-UNDRAWN"]
    # Held on anything, missing anything, or drawn the first way round again.
    for less in (_held(alt, "RESOURCE-PERMIT"), _missing(alt, "fire_access_ft"), _way(plan, DEEP)):
        assert _turn(first, less)[0] is first
    for key in clear:
        clear[key] = False
        assert _turn(first, alt)[0] is first
        clear[key] = True


def test_the_whole_screen_is_spared_where_the_first_pass_turned_is_red(plan, clear) -> None:
    first = _held(plan, "ACCESS-DRIVE-UNDRAWN")
    alt = _way(plan, WIDE)
    assert _turn(first, alt, plain=_missing(alt, "fire_access_ft")) == (first, [])
    # Short of room for that pass's court alone: the drive as drawn is asked on.
    assert _turn(first, alt, plain=_missing(alt, "fit_ft"))[1] == [WIDE]
    other = _held(plan, "SIDE-YARD-PARKING-SILENT")
    assert _turn(other, alt, plain=_missing(alt, "fit_ft")) == (other, [])
    # Already screened one way round alone: never turned inside a turn.
    with only_orientation(DEEP):
        assert _turn(first, alt) == (first, [])
    assert _turn(plan, alt) == (plan, [])  # GREEN is never asked


def test_a_red_lot_takes_a_yellow_turned_plan_and_no_doubtful_green(plan, clear) -> None:
    first = _missing(plan, "foundation_stair_room")
    alt = _way(plan, WIDE)
    held = _held(alt, "RESOURCE-PERMIT")
    got, _ = _turn(first, held)
    assert got.signed.colour is Colour.yellow and got.fit.orientation is WIDE
    assert got.foundation[all_holds.TURNED_KEY]["first_missed"] == ["foundation_stair_room"]
    assert _turn(first, alt)[0].signed.colour is Colour.green
    # Its way in not shown sound: no GREEN, and not RED either.
    clear["sound"] = False
    assert _turn(first, alt)[0].signed.colour is Colour.yellow
    assert _turn(first, _missing(alt, "fire_access_ft"))[0] is first


# --- the court's own ground -----------------------------------------------------------


def test_a_court_with_no_lane_paves_the_lots_ground_to_its_street() -> None:
    def at(court, building=((0, 40), (30, 40), (30, 120), (0, 120))):
        lot = Polygon(((0, 0), (100, 0), (100, 150), (0, 150)))
        ring = lambda pts: [list(p) for p in (*pts, pts[0])]  # noqa: E731
        return SimpleNamespace(lot=SimpleNamespace(lot_geom=lot), drawing={"building": ring(building), "court": ring(court)})

    street = MultiLineString([((0, 0), (100, 0))])
    s = at(((30, 40), (80, 40), (80, 120), (30, 120)))
    assert court_spot.swept_out(s, street).area == pytest.approx(50 * 40)
    # The building between the court and the street: no way out that way.
    behind = at(((0, 120), (30, 120), (30, 145), (0, 145)))
    assert court_spot.swept_out(behind, street) is None


# --- the strip, as printed --------------------------------------------------------------


@pytest.mark.parametrize(("drive", "colour"), [(4.466, Colour.green), (4.44, Colour.red)])
def test_a_planted_strip_short_by_the_half_foot_as_printed_is_a_note(corpus, policies, monkeypatch, drive, colour) -> None:  # noqa: F811
    """1S103CA07500: 4.466 ft of a 5 ft strip, printed 4.5: RED for 0.03 ft
    past the half foot the drawing's own raster is allowed."""
    lot, s = _washco(corpus, policies, width=110.0, building_x0=19.0)
    monkeypatch.setattr(q, "strip_drawn_reading", lambda s, lot, rules, **k: StripDrawn(5.0, 5.0, None, drive))
    out = strip_drive_checked(s, lot, policies[0])
    assert out.signed.colour is colour
    if colour is Colour.green:
        assert [f.code for f in out.signed.flags] == [DRIVE_STRIP_TIGHT_FLAG]
        # The whole half foot is spent: steps on the same paving have none left.
        assert q.foundation_cap.paved_miss_of(out) == 0.5
