"""The rel22 move read's findings A and C (FOLLOWUPS 298, lane rel22-read-fixes).

A. The side-door swap (rel21b read fixes, finding 3) shows a sideways reading
   that fits and is RED on another check in place of the street-facing plan
   RED on its fit. After the swap the court's miss was gone from the reading
   the last tries read (:func:`flats.ingest.quadfit.court_short`), so the L
   court and the parallel court were never tried and 17 lots lost the rel20b
   YELLOW plan they had (1N3E32AD -03200, 1S202CC17000, 1S115CA00400, ...).
   The swap now changes only the reading shown: the side-door lot is marked
   (:attr:`~flats.ingest.quadfit.QuadfitLot.side_court_short`), the mark
   rides through every later re-screen of the plan, and the last tries still
   answer the street-facing miss.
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
    monkeypatch.setattr(q, "_street_fit_missed", lambda s, design: (26.84, 29.84))
    monkeypatch.setattr(q, "door_bearings", lambda lot: (0.0,))
    monkeypatch.setattr(q, "side_doors", lambda lot, missed: lot)
    monkeypatch.setattr(q, "_screen_lot_plain", lambda lot, designs, **kw: [side])
    lot = SimpleNamespace(facts=SimpleNamespace(entrance_side_fit=None, landlocked=False))
    (out,) = q.side_door_checked(lot, [object()], [street], rules=None, policy=None, relief=None)
    return out


@pytest.mark.parametrize("side", [FIRE_ROUTE, WALL_GAP], ids=["fire-route", "wall-gap"])
def test_the_red_reading_shown_still_reads_as_the_court_miss(monkeypatch, side) -> None:
    assert q.court_short(STREET_MISS)
    assert not q.court_short(side)
    out = _side_door(monkeypatch, side)
    # The sideways reading is the one shown, its RED its own ...
    assert out.signed is side.signed and out.fit is side.fit
    # ... and the last tries still see the street-facing plan's court miss,
    # on the lot the reading carries and the one it was screened on.
    assert out.lot.side_court_short and out.screened_on.side_court_short
    assert out.lot.second.side_court_short
    assert q.court_short(out)


def test_the_mark_rides_through_a_later_re_screen(monkeypatch) -> None:
    """1S115CA00400: a later pass screens the plan again on the lot it was
    screened on, and the reading comes back RED on another check: the mark
    is on that lot, so the court miss is still the last tries'."""
    out = _side_door(monkeypatch, FIRE_ROUTE)
    again = dataclasses.replace(WALL_GAP, lot=out.screened_on, screened_on=out.screened_on)
    assert q.court_short(again)
    # A re-screen that reads it YELLOW, or RED on its own fit, is no longer
    # the sideways RED standing in for the miss.
    yellow = _reading(Colour.yellow, fits=True, binds=())
    assert not q.court_short(dataclasses.replace(yellow, lot=out.screened_on, screened_on=out.screened_on))
    own_fit = _reading(Colour.red, fits=False, binds=("fit_across_ft",), slack_ft=-3.0)
    assert not q.court_short(dataclasses.replace(own_fit, lot=out.screened_on, screened_on=out.screened_on))


def test_a_street_miss_whose_strip_does_not_stand_marks_nothing(monkeypatch) -> None:
    """A street-facing plan whose building strip itself does not stand is no
    L's to rescue (:func:`court_short`): the swap marks nothing."""
    no_strip = _reading(Colour.red, fits=False, binds=("fit_ft",), triage=Triage.yellow, side=False, slack_ft=-1.0)
    assert not q.court_short(no_strip)
    out = _side_door(monkeypatch, FIRE_ROUTE, street=no_strip)
    assert out is FIRE_ROUTE and not q.court_short(out)


def test_a_yellow_sideways_reading_is_taken_as_before(monkeypatch) -> None:
    """The YELLOW swap is rel20b's: the plan fits sideways, held out of GREEN,
    unmarked, and no court miss for the last tries."""
    yellow = _reading(Colour.yellow, fits=True, binds=(), triage=Triage.yellow)
    out = _side_door(monkeypatch, yellow)
    assert out is yellow and not q.court_short(out)


def test_the_l_court_is_kept_over_the_red_reading_shown(monkeypatch) -> None:
    """1N3E32AD -03200 and the others: the L court's YELLOW is kept over the
    sideways RED shown, as rel20b kept it over the street-facing miss."""
    rect = _side_door(monkeypatch, FIRE_ROUTE)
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
    marked = _side_door(monkeypatch, FIRE_ROUTE)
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
