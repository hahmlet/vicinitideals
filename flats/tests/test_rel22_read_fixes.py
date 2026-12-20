"""The rel22 move read's findings A and C (FOLLOWUPS 298, lane rel22-read-fixes).

A. The side-door swap (rel21b read fixes, finding 3) shows a sideways reading
   that fits and is RED on another check in place of the street-facing plan
   RED on its fit. After the swap the court's miss was gone from the reading
   the last tries read (:func:`flats.ingest.quadfit.court_short`), so the L
   court and the parallel court were never tried and 17 lots lost the rel20b
   YELLOW plan they had (1N3E32AD -03200, 1S202CC17000, 1S115CA00400, ...).
   The swap now changes only the reading shown: the reading is marked
   (:attr:`~flats.ingest.quadfit.Screened.street_court_short`) and the last
   tries still answer the street-facing miss.
"""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

from flats.ingest import quadfit as q
from flats.score.flags import Colour
from flats.score.screen import Triage
from flats.tests.test_rel21b_read_fixes import (
    FIRE_ROUTE,
    STREET_MISS,
    VEHICLE_AREA,
    _reading,
    _side_door,
)

pytestmark = pytest.mark.unit


# --- A. the side-door swap leaves the court's miss to the last tries ----------------


@pytest.mark.parametrize("side", [VEHICLE_AREA, FIRE_ROUTE], ids=["vehicle-area", "fire-route"])
def test_the_red_reading_shown_still_reads_as_the_court_miss(monkeypatch, side) -> None:
    assert q.court_short(STREET_MISS)
    assert not q.court_short(side)
    out = _side_door(monkeypatch, side)
    # The sideways reading is the one shown, its RED its own ...
    assert out.signed is side.signed and out.signed.colour is Colour.red
    # ... and the last tries still see the street-facing plan's court miss.
    assert out.street_court_short is True
    assert q.court_short(out)


def test_a_street_miss_whose_strip_does_not_stand_is_no_court_miss(monkeypatch) -> None:
    """A street-facing plan whose building strip itself does not stand is no
    L's to rescue (:func:`court_short`): the swap marks nothing."""
    monkeypatch.setattr(q, "_street_fit_missed", lambda s, design: (26.84, 29.84))
    monkeypatch.setattr(q, "door_bearings", lambda lot: (0.0,))
    monkeypatch.setattr(q, "side_doors", lambda lot, missed: lot)
    monkeypatch.setattr(q, "_screen_lot_plain", lambda lot, designs, **kw: [VEHICLE_AREA])
    no_strip = _reading(Colour.red, fits=False, binds=("fit_ft",), triage=Triage.yellow, side=False, slack_ft=-1.0)
    assert not q.court_short(no_strip)
    lot = SimpleNamespace(facts=SimpleNamespace(entrance_side_fit=None, landlocked=False))
    (out,) = q.side_door_checked(lot, [object()], [no_strip], rules=None, policy=None, relief=None)
    assert out.signed is VEHICLE_AREA.signed
    assert out.street_court_short is False and not q.court_short(out)


def test_a_yellow_sideways_reading_is_taken_as_before(monkeypatch) -> None:
    """The YELLOW swap is rel20b's: the plan fits sideways, held out of GREEN,
    and is no court miss for the last tries."""
    yellow = _reading(Colour.yellow, fits=True, binds=(), triage=Triage.yellow)
    out = _side_door(monkeypatch, yellow)
    assert out is yellow and not q.court_short(out)


def _swapped(monkeypatch):
    return _side_door(monkeypatch, VEHICLE_AREA)


def test_the_l_court_is_kept_over_the_red_reading_shown(monkeypatch) -> None:
    """1N3E32AD -03200 and the 16 others: the L court YELLOW is kept over the
    sideways RED shown, as rel20b kept it over the street-facing miss."""
    rect = _swapped(monkeypatch)
    view = SimpleNamespace(colour=Colour.yellow)
    ell = SimpleNamespace(
        fit=SimpleNamespace(court_across_ft=36.0),
        drawing={"fits": True, "court": [[0, 0], [1, 0], [1, 1], [0, 1]], "court_shape": "L"},
        signed=view, screening=view,
    )
    assert q.l_court_kept(rect, ell) is ell
    # Unmarked, the RED shown is not a court miss, and the L is not taken.
    assert q.l_court_kept(dataclasses.replace(rect, street_court_short=False), ell) is not ell


@dataclasses.dataclass(frozen=True)
class _Planned:
    design: SimpleNamespace
    signed: SimpleNamespace
    street_court_short: bool = False


def test_the_parallel_court_is_tried_for_the_red_reading_shown(monkeypatch) -> None:
    """1S115CA00400, 1S115BC04601: the parallel court is tried for the
    sideways RED shown, as for the street-facing miss it stands in for."""
    design = SimpleNamespace(id="pod80x25@3")
    red = SimpleNamespace(colour=Colour.red)
    marked = _Planned(design=design, signed=red, street_court_short=True)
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
    plain = dataclasses.replace(marked, street_court_short=False)
    monkeypatch.setattr(q, "court_short", lambda s: getattr(s, "street_court_short", False))
    assert q.parallel_court_checked([design], [plain], [plain], again=again) == [plain]
    assert asked == []
