"""The rel22 move read's findings A and C (FOLLOWUPS 298, lane rel22-read-fixes).

A. The side-door swap (rel21b read fixes, finding 3) shows a sideways reading
   that fits and is RED on another check in place of the street-facing plan
   RED on its fit. After the swap the court's miss was gone from the reading
   the last tries read (:func:`flats.ingest.quadfit.court_short`), so the L
   court and the parallel court were never tried and 17 lots lost the rel20b
   YELLOW plan they had (1N3E32AD -03200, 1S202CC17000, 1S115CA00400, ...).
   The swap now changes only the reading shown: the search records the
   design, the rectangle's answer is marked where it is still that sideways
   RED (:attr:`~flats.ingest.quadfit.QuadfitLot.side_court_short`), and the
   last tries still answer the street-facing miss.
"""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

from flats.ingest import quadfit as q
from flats.score.flags import Colour
from flats.score.screen import Triage

pytestmark = pytest.mark.unit


# --- A. the side-door swap leaves the court's miss to the last tries ----------------


_DESIGN = SimpleNamespace(id="pod80x25@3")


@dataclasses.dataclass(frozen=True)
class _Lot:
    facts: SimpleNamespace
    second: _Lot | None = None
    side_court_short: bool = False


@dataclasses.dataclass(frozen=True)
class _Reading:
    """The parts of a :class:`~flats.ingest.quadfit.Screened` the side-door
    search and the last tries read."""

    signed: SimpleNamespace
    screening: SimpleNamespace
    fit: SimpleNamespace
    lot: _Lot
    screened_on: _Lot | None = None
    design: SimpleNamespace = dataclasses.field(default_factory=lambda: _DESIGN)


def _reading(colour: Colour, *, fits: bool, binds: tuple[str, ...], triage: Triage = Triage.red,
             side: bool = True, slack_ft: float = 2.0) -> _Reading:
    checks = tuple(SimpleNamespace(check=b, verdict=q.CheckVerdict.fails) for b in binds if b == "fit_ft")
    view = SimpleNamespace(colour=colour, triage=triage, binds=tuple(SimpleNamespace(check=b) for b in binds),
                           checks=checks)
    facts = SimpleNamespace(entrance_side_fit=(26.84, 29.84) if side else None, landlocked=False)
    lot = _Lot(facts=facts, second=_Lot(facts=facts) if side else None)
    return _Reading(signed=view, screening=view, fit=SimpleNamespace(fits=fits, court_across_ft=None, slack_ft=slack_ft),
                    lot=lot, screened_on=lot if side else None)


#: The street-facing plan: RED on its court's depth, its strip standing.
STREET_MISS = _reading(Colour.red, fits=False, binds=("fit_ft",), triage=Triage.yellow, side=False)
#: Gateway's or Gresham's plan turned sideways: fits, RED on the fire route.
FIRE_ROUTE = _reading(Colour.red, fits=True, binds=("fire_access_ft",))
#: ... or on the gap to a neighbour's wall (1S115CA00400).
WALL_GAP = _reading(Colour.red, fits=True, binds=("wall_opening_gap_ft",))


def _side_door(monkeypatch, side, street=STREET_MISS):
    """``side_door_checked`` of ``street`` whose sideways search found
    ``side``, as :func:`_screen_lot_whole_once` runs it: the reading kept and
    the designs it recorded as a court miss shown sideways."""
    monkeypatch.setattr(q, "_street_fit_missed", lambda s, design: (26.84, 29.84))
    monkeypatch.setattr(q, "door_bearings", lambda lot: (0.0,))
    monkeypatch.setattr(q, "side_doors", lambda lot, missed: lot)
    monkeypatch.setattr(q, "_screen_lot_plain", lambda lot, designs, **kw: [side])
    lot = SimpleNamespace(facts=SimpleNamespace(entrance_side_fit=None, landlocked=False))
    seen: set[str] = set()
    token = q._SIDE_COURT_SHORT.set(seen)
    try:
        (out,) = q.side_door_checked(lot, [_DESIGN], [street], rules=None, policy=None, relief=None)
    finally:
        q._SIDE_COURT_SHORT.reset(token)
    return out, seen


def _marked(monkeypatch, side):
    out, seen = _side_door(monkeypatch, side)
    (rect,) = q.side_court_marked([out], seen)
    return rect


@pytest.mark.parametrize("side", [FIRE_ROUTE, WALL_GAP], ids=["fire-route", "wall-gap"])
def test_the_red_reading_shown_still_reads_as_the_court_miss(monkeypatch, side) -> None:
    assert q.court_short(STREET_MISS)
    assert not q.court_short(side)
    out, seen = _side_door(monkeypatch, side)
    # The sideways reading is the one shown, its RED its own ...
    assert out is side and seen == {_DESIGN.id}
    # ... and once the rectangle is settled the last tries still see the
    # street-facing plan's court miss, on the lot the reading carries and the
    # one it was screened on.
    (rect,) = q.side_court_marked([out], seen)
    assert rect.signed is side.signed and rect.fit is side.fit
    assert rect.lot.side_court_short and rect.screened_on.side_court_short
    assert rect.lot.second.side_court_short
    assert q.court_short(rect)


def test_a_later_pass_that_stands_the_plan_again_keeps_the_miss(monkeypatch) -> None:
    """1S115CA00400: the steps' room stood the plan again and handed back a
    new reading of it, sideways, RED on the gap to a neighbour's wall: the
    mark is set on the rectangle's answer, so the court miss is still the
    last tries'."""
    _out, seen = _side_door(monkeypatch, FIRE_ROUTE)
    (rect,) = q.side_court_marked([WALL_GAP], seen)
    assert q.court_short(rect)
    # An answer YELLOW, the street-facing reading itself, or RED on its own
    # fit is not marked: it is no sideways RED standing in for the miss.
    yellow = _reading(Colour.yellow, fits=True, binds=())
    own_fit = _reading(Colour.red, fits=False, binds=("fit_across_ft",), slack_ft=-3.0)
    for other in (yellow, own_fit, STREET_MISS):
        (kept,) = q.side_court_marked([other], seen)
        assert kept is other
    assert not q.court_short(yellow) and not q.court_short(own_fit)
    # A design the search did not record is not marked.
    (kept,) = q.side_court_marked([WALL_GAP], set())
    assert kept is WALL_GAP and not q.court_short(kept)


def test_outside_the_whole_screen_nothing_is_recorded(monkeypatch) -> None:
    monkeypatch.setattr(q, "_street_fit_missed", lambda s, design: (26.84, 29.84))
    monkeypatch.setattr(q, "door_bearings", lambda lot: (0.0,))
    monkeypatch.setattr(q, "side_doors", lambda lot, missed: lot)
    monkeypatch.setattr(q, "_screen_lot_plain", lambda lot, designs, **kw: [FIRE_ROUTE])
    lot = SimpleNamespace(facts=SimpleNamespace(entrance_side_fit=None, landlocked=False))
    (out,) = q.side_door_checked(lot, [_DESIGN], [STREET_MISS], rules=None, policy=None, relief=None)
    assert out is FIRE_ROUTE and q._SIDE_COURT_SHORT.get() is None


def test_a_street_miss_whose_strip_does_not_stand_records_nothing(monkeypatch) -> None:
    """A street-facing plan whose building strip itself does not stand is no
    L's to rescue (:func:`court_short`): the swap records nothing."""
    no_strip = _reading(Colour.red, fits=False, binds=("fit_ft",), triage=Triage.yellow, side=False, slack_ft=-1.0)
    assert not q.court_short(no_strip)
    out, seen = _side_door(monkeypatch, FIRE_ROUTE, street=no_strip)
    assert out is FIRE_ROUTE and seen == set()


def test_a_yellow_sideways_reading_is_taken_as_before(monkeypatch) -> None:
    """The YELLOW swap is rel20b's: the plan fits sideways, held out of GREEN,
    unmarked, and no court miss for the last tries."""
    yellow = _reading(Colour.yellow, fits=True, binds=(), triage=Triage.yellow)
    out, seen = _side_door(monkeypatch, yellow)
    assert out is yellow and seen == set() and not q.court_short(out)


def test_the_l_court_is_kept_over_the_red_reading_shown(monkeypatch) -> None:
    """1N3E32AD -03200 and the others: the L court's YELLOW is kept over the
    sideways RED shown, as rel20b kept it over the street-facing miss."""
    rect = _marked(monkeypatch, FIRE_ROUTE)
    view = SimpleNamespace(colour=Colour.yellow)
    ell = SimpleNamespace(
        fit=SimpleNamespace(court_across_ft=36.0),
        drawing={"fits": True, "court": [[0, 0], [1, 0], [1, 1], [0, 1]], "court_shape": "L"},
        signed=view, screening=view,
    )
    assert q.l_court_kept(rect, ell) is ell
    # Unmarked (rel22), the RED shown is no court miss and the L is not taken.
    assert q.l_court_kept(FIRE_ROUTE, ell) is FIRE_ROUTE


def test_the_parallel_court_is_tried_for_the_red_reading_shown(monkeypatch) -> None:
    """1S115BC04601: the parallel court is tried for the sideways RED shown,
    as for the street-facing miss it stands in for."""
    marked = _marked(monkeypatch, FIRE_ROUTE)
    design = marked.design
    asked: list = []
    monkeypatch.setattr(q, "parallel_design", lambda d: d)
    monkeypatch.setattr(q, "parallel_court_flagged", lambda a: a)
    monkeypatch.setattr(q, "parallel_court_kept", lambda plan, alt: alt)

    def again(some):
        asked.extend(some)
        return ["parallel"]

    assert q.parallel_court_checked([design], [marked], [marked], again=again) == ["parallel"]
    assert asked == [design]
    asked.clear()
    assert q.parallel_court_checked([design], [FIRE_ROUTE], [FIRE_ROUTE], again=again) == [FIRE_ROUTE]
    assert asked == []


# --- C. a YELLOW only on its spot's grade takes the hold-on redraw that passes ------
#
# 1S2E15DD-02700 (Portland CM2): with the court-setback hold off the plan
# stands where the grade reads 5.29% against the 5% line (YELLOW,
# CLOSER_LOOK_SLOPE); the hold-on screen draws the court clear of the setback
# and the building about 17 ft east, at 4.71%, passing every check. A layout
# that passes every check shows GREEN (Steph 2026-11-03).

from flats.ingest import passing_plan as pp  # noqa: E402
from flats.score import flags as flag_plan  # noqa: E402
from flats.tests.test_passing_plan import THERE, _held, green  # noqa: E402, F401

SLOPE = "CLOSER_LOOK_SLOPE"


def _sloped(s):
    return _held(s, "SLOPE-GRADE", reason=SLOPE)


@pytest.fixture
def lined(monkeypatch):
    """A place whose code keeps parking back from the plan's street line."""
    monkeypatch.setattr(q, "court_setback_lines", lambda s: ((0.0, 0.0, 80.0, 0.0, 10.0),))
    monkeypatch.setattr(q, "setback_held", lambda s: False)


def test_only_a_yellow_held_on_its_spots_grade_is_redrawn(green, lined, monkeypatch) -> None:  # noqa: F811
    p = _sloped(green)
    assert p.signed.colour is Colour.yellow and SLOPE in p.signed.reasons
    assert q.spot_redraw_worth(p)
    assert not q.spot_redraw_worth(green)
    assert not q.spot_redraw_worth(_held(green, "DENSITY-MIN", reason="CLOSER_LOOK_MIN_DENSITY"))
    undrawn = dataclasses.replace(p, drawing=None)
    assert not q.spot_redraw_worth(undrawn)
    # Where the place keeps no parking back from a street line, the hold-on
    # screen is the hold-off one: nothing to redraw.
    monkeypatch.setattr(q, "court_setback_lines", lambda s: ())
    assert not q.spot_redraw_worth(p)


def test_the_redraw_that_passes_every_check_is_kept(green, lined) -> None:  # noqa: F811
    p = _sloped(green)
    r = dataclasses.replace(green, drawing=THERE)
    assert q.spot_redraw_kept(p, r) is r
    # Still on the grade, or held on anything the first spot was not: kept out.
    assert q.spot_redraw_kept(p, _sloped(r)) is p
    assert q.spot_redraw_kept(p, _held(r, "DENSITY-MIN", reason="CLOSER_LOOK_MIN_DENSITY")) is p
    assert q.spot_redraw_kept(p, None) is p
    assert q.spot_redraw_kept(p, dataclasses.replace(r, drawing=None)) is p


def test_a_first_spot_held_on_more_than_its_spot_keeps_its_yellow(green, lined) -> None:  # noqa: F811
    """What the redraw sheds must be only what the spot reads
    (passing_plan.SPOT_HELD): a YELLOW also held on a reading of the lot is
    not lifted by a redraw that, somehow, does not carry it."""
    p = _held(_sloped(green), "ACCESS-DRIVEWAY-SPACING-UNREAD", reason="DRIVEWAY_SPACING_UNREAD")
    r = dataclasses.replace(green, drawing=THERE)
    assert not ({"DRIVEWAY_SPACING_UNREAD"} <= pp.SPOT_HELD)
    assert q.spot_redraw_kept(p, r) is p


def test_a_redraw_whose_court_the_hold_still_catches_is_not_kept(green, lined, monkeypatch) -> None:  # noqa: F811
    p = _sloped(green)
    r = dataclasses.replace(green, drawing=THERE)
    monkeypatch.setattr(q, "setback_held", lambda s: True)
    assert q.spot_redraw_kept(p, r) is p


def test_only_the_spot_held_plans_are_screened_again_with_the_hold_on(green, lined) -> None:  # noqa: F811
    p = _sloped(green)
    r = dataclasses.replace(green, drawing=THERE)
    asked: list = []

    def run(some):
        asked.append((q._COURT_SETBACK.get(), [d.key for d in some]))
        return [r]

    assert q.spot_redrawn([p.design], run, [p]) == [r]
    assert asked == [(True, [p.design.key])]
    asked.clear()
    assert q.spot_redrawn([green.design], run, [green]) == [green]
    assert asked == []
    assert flag_plan.Colour.green is r.signed.colour
