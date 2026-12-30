"""Where a zone's rules let the drive stand in a side yard, as the screen's two
second looks (:mod:`flats.ingest.silent_drive`, FOLLOWUPS 351;
:mod:`flats.ingest.lane_in_line`, FOLLOWUPS 563) and the turning ledger's
search (:func:`flats.score.turns.corpus_shapes`) all read it.

Kept apart from those two, which rest on the whole screen: the ledger is under
the county map readers, and a map is kept from run to run only where nothing it
rests on imports a module by name (:mod:`flats.kept`), as the screen's pool does."""

from __future__ import annotations

import dataclasses
from typing import Any

from flats.score.paper import lot_line_buffer_ft, side_yard_gaps, side_yard_mode, side_yard_stated_mode

#: How far past the court the drive is let, in the order tried: none, then the
#: feet over the turn is asked at. A search step, no figure of a code's.
OVER_FT = (0.0, 2.0, 3.0)
#: The feet over tried after those, where the lot is still RED (FOLLOWUPS 575).
#: None of the 120 YELLOW lots tried beside them was GREEN at one of these.
OVER_FT_LAST = (1.0, 4.0)


def readings(held: Any) -> tuple[Any, ...]:
    """``held``, and the same zone read for only what its code states of the
    side yard where that is less (Canby states the drive and not the parking):
    a GREEN is asked on both (:mod:`flats.ingest.each_reading`)."""
    from flats.score.screen import _with_side_yard_mode

    stated = side_yard_stated_mode(held)
    return (held,) if stated == side_yard_mode(held) else (held, _with_side_yard_mode(held, stated))


def side_ft(rules: Any) -> float | None:
    """The side setback, where one figure is stated for each side."""
    side = rules.get("setback_side_ft")
    if isinstance(side, bool) or not isinstance(side, (int, float)) or rules.get("setback_side_total_ft") is not None:
        return None
    return float(side)


class LaneAt:
    """``rules`` with the drive kept ``gap_ft`` off the side lines where the
    code is silent on a drive in the side yard, and the parking out of that yard:
    every resolution the screen asks for on the way comes back with it. At the
    side setback or past it, the drive is out of the yard too."""

    def __init__(self, rules: Any, gap_ft: float) -> None:
        self._rules = rules
        self._gap_ft = gap_ft

    def resolve(self, *args: Any, **kwargs: Any) -> Any:
        from flats.score import screen

        got = self._rules.resolve(*args, **kwargs)
        side = side_ft(got)
        if side is None:
            return got
        if str(got.jurisdiction) not in side_yard_gaps():
            # Nobody's yes: out of the yard, or as the code is read.
            return screen._with_side_yard_mode(got, "none") if self._gap_ft >= side else got
        clear = self._gap_ft >= side or side_yard_mode(got) == "none" or lot_line_buffer_ft(got) > 0
        got = screen._with_side_yard_mode(got, "none" if clear else "lane")
        return dataclasses.replace(got, lane_gap_ft=min(self._gap_ft, side))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._rules, name)


__all__ = ["LaneAt", "OVER_FT", "OVER_FT_LAST", "readings", "side_ft"]
