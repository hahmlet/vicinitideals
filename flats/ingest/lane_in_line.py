"""A drive let further into the side yard than the parking it feeds, stood
nearer in line with it where that is the plan that works (FOLLOWUPS 563).

Four places let the drive nearer a side lot line than the parking spaces:
Hillsboro's townhouse lots, whose code lets the drive alone into the side yard,
and Beaverton, Gladstone and Estacada, whose codes keep the spaces and not the
drive off the line. The screen stands the drive as far over as the code lets
it, for the narrowest lot, and the court then begins inside the drive's outer
edge (:func:`flats.score.paper.lane_inset_ft`). A car turning in has what is
left of the drive's width to do it in: 5 ft over leaves 7 ft of a 12 ft drive
for a car 6.6 ft wide. Until rel36 that court was given the answer of one flush
with its drive, and 150 GREENs rested on a turn nobody had asked.

Now the car is asked the court as drawn (:attr:`flats.score.turns.Shape.inset_ft`),
and a lot that is not GREEN with the drive all the way over is screened again,
the whole way, with it brought back toward the parking: in line, then as little
over as :data:`OVER_FT`. All of them are plans the same code lets stand; each
asks the lot for that much more width, and a smaller court. The first GREEN is
taken; else the lot keeps its colour, or a YELLOW where it was RED. A lot GREEN
as it is keeps its plan.

A RED is asked only where all it misses is what the parking's shape or place
could change (:data:`MOVES`)."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Sequence
from typing import Any

from flats.fit.searches import Work
from flats.ingest import held_plan
from flats.score.paper import drive_width, lane_inset_ft, side_yard_mode, side_yard_stated_mode

#: How far past the court the drive is let, in the order tried: none, then the
#: feet over the turn is asked at. A search step, no figure of a code's.
OVER_FT = (0.0, 2.0, 3.0)


def _moves() -> frozenset[str]:
    from flats.ingest.quadfit import STRIP_MOVES

    return STRIP_MOVES | {"court_turns"}


class Over:
    """``rules`` with the drive let no more than ``past_ft`` further into a side
    yard than the parking: every resolution comes back with it."""

    def __init__(self, rules: Any, past_ft: float) -> None:
        self._rules = rules
        self._past_ft = past_ft

    def resolve(self, *args: Any, **kwargs: Any) -> Any:
        return dataclasses.replace(self._rules.resolve(*args, **kwargs), lane_past_court_ft=self._past_ft)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._rules, name)


def readings(held: Any) -> tuple[Any, ...]:
    """``held``, and the same zone read for only what its code states of the
    side yard where that is less (Canby states the drive and not the parking):
    a GREEN is asked on both (:mod:`flats.ingest.each_reading`)."""
    from flats.score.screen import _with_side_yard_mode

    stated = side_yard_stated_mode(held)
    return (held,) if stated == side_yard_mode(held) else (held, _with_side_yard_mode(held, stated))


def over_ft(s: Any, rules: Any) -> float:
    """How far past its court ``s``'s drive may stand, as the lot is read or as
    townhouses on lots of their own, in either of their :func:`readings`:
    whichever is most."""
    if s.lot.facts.corner:
        return 0.0
    lane = drive_width(s.rules, s.design.parking.lane_width_ft) or 0.0
    walk = s.rules.get("driveway_walkway_ft")
    lane += float(walk) if lane and isinstance(walk, (int, float)) else 0.0
    most = max(lane_inset_ft(r, lane) for r in readings(s.rules))
    if s.lot.layer_id is not None and "unit_lots" not in s.rules.conditions:
        try:
            own = rules.resolve(s.lot.layer_id, s.lot.zone, (*s.rules.conditions, "unit_lots"))
        except (KeyError, ValueError):
            return most
        most = max(most, *(lane_inset_ft(r, lane) for r in readings(own)))
    return most


def _again(lot: Any, past_ft: float) -> Any:
    """``lot``, in each of its readings, with a share of the searching of its own."""
    work = Work()

    def one(x: Any) -> Any:
        return dataclasses.replace(x, searches=x.searches.afresh("lane past court", past_ft, work=work))

    return dataclasses.replace(one(lot), second=lot.second and one(lot.second))


def checked(
    lot: Any,
    designs: Sequence[Any],
    got: Sequence[Any],
    *,
    rules: Any,
    again: Callable[[Any, Any, Any], Any | None],
) -> list[Any]:
    """``got``, the lot's finished answers, each that is not GREEN tried with its
    drive nearer in line with its parking (module docstring). ``again`` screens
    one design the whole way on the rules it is given."""

    def one(s: Any) -> Any:
        rank = held_plan.rank(s)
        if rank == held_plan.GREEN or not (most := over_ft(s, rules)):
            return s
        if not rank and not {b.check for b in s.signed.binds} <= _moves():
            return s
        design = next((d for d in designs if d.key == s.design.key), s.design)
        kept = s
        for past in (p for p in OVER_FT if p < most):
            found = again(_again(lot, past), design, Over(rules, past))
            if found is None:
                continue
            if held_plan.rank(found) == held_plan.GREEN:
                return found
            if held_plan.rank(found) > held_plan.rank(kept):
                kept = found
        return kept

    return [one(s) for s in got]


__all__ = ["OVER_FT", "Over", "checked", "over_ft", "readings"]
