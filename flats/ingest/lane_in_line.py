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
over as each of :data:`OVER_FT`, and where it is RED still, of
:data:`OVER_FT_LAST`. All of them are plans the same code lets stand; each
asks the lot for that much more width, and a smaller court. The first GREEN is
taken; else the lot keeps its colour, or a YELLOW where it was RED. A lot GREEN
as it is keeps its plan.

A RED is asked only where all it misses is what the parking's shape or place
could change (:func:`_moves`), or what the lot read as townhouses on lots of their
own, or the steps' room, could (FOLLOWUPS 575: five Fairview lots missed the depth
to width ratio by 0.007 besides, and were not asked).

A RED means no plan works. The turn with the drive far over is known only for the
deepest courts, so a lot can miss the paving cap on a court 58 ft deep where one 51 ft
deep, whose turn nobody could show, keeps every other rule (20 Fairview lots of rel37).
So a RED lot is first screened with the turn answered as if the drive were level
(:class:`AsLevel`), all the way over: every place of the drive needs at least that
court and that width, so a building and court that do not fit there fit nowhere, and
the lot is RED with no more looks. Where all of the looks leave a lot RED that this
one does not, its plan is shown, YELLOW, with the turn as what is not shown
(:func:`flats.ingest.held_plan.held_over`), never GREEN.

A plan any of the looks found RED on its steps alone is told to
:mod:`flats.ingest.lower_floor`, whatever is kept over it: that lot is then asked
all of this with its floor set lower (seven of the 20 stood that way until rel36). A
place where the floor as it is leaves the lot RED on something else than its steps
is not looked at again at each depth: the floor moves nothing but the steps."""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from flats.fit.searches import Work
from flats.foundation import lowered
from flats.ingest import cap_waits, held_plan
from flats.score.paper import drive_width, lane_inset_ft
from flats.score.side_lane import OVER_FT, OVER_FT_LAST, readings

def _moves() -> frozenset[str]:
    from flats.ingest.foundation_cap import STAIR_CHECK
    from flats.ingest.quadfit import FRONTAGE_CAPS, STRIP_MOVES

    return STRIP_MOVES | FRONTAGE_CAPS | {"court_turns", STAIR_CHECK, "max_lot_depth_ratio"}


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


class AsLevel(Over):
    """``rules`` with the drive where the code lets it, and the turn into its
    court answered as if the two were level (:attr:`flats.rules.resolver.
    ZoneResolution.turn_as_level`). Nobody drove that turn: a plan found on these
    is held YELLOW at best."""

    def __init__(self, rules: Any) -> None:
        super().__init__(rules, math.inf)  # as far as the code lets it

    def resolve(self, *args: Any, **kwargs: Any) -> Any:
        return dataclasses.replace(self._rules.resolve(*args, **kwargs), turn_as_level=True)


#: What a lot kept YELLOW on such a plan waits for.
UNSHOWN = "no car has been shown to turn in and out with the drive up to {over:g} ft past the parking"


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


def _fits_nowhere(s: Any) -> bool:
    """Whether what ``s`` misses is the ground for the building and its court."""
    return any(b.check in ("fit_ft", "fit_across_ft") for b in s.signed.binds)


def _again(lot: Any, past_ft: float | str, work: Work) -> Any:
    """``lot``, in each of its readings, with a share of the searching of its
    own, counted on ``work``."""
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
    unshown: dict[str, tuple[Any, float]],
) -> list[Any]:
    """``got``, the lot's finished answers, each that is not GREEN tried with its
    drive nearer in line with its parking (module docstring). ``again`` screens
    one design the whole way on the rules it is given. A plan only a turn nobody
    has shown leaves a lot is put in ``unshown`` by its design, for :func:`held`
    once every other look at the lot is done."""

    def one(s: Any) -> Any:
        rank = held_plan.rank(s)
        if rank == held_plan.GREEN or not (most := over_ft(s, rules)):
            return s
        if not rank and not {b.check for b in s.signed.binds} <= _moves():
            return s
        design = next((d for d in designs if d.key == s.design.key), s.design)
        behind, low = lot.searches.behind, lowered.ACTIVE.get() > 0.0

        def noted(name: float | str, may: bool) -> None:
            # What the floor as it is found there, for the lower ones, over
            # every way the lot is read.
            if behind is not None and not low:
                key = design.key, cap_waits.on(), name
                behind.looks[key] = may or behind.looks.get(key, False)

        def look(name: float | str, on: Any) -> Any | None:
            if low and behind is not None and not behind.looks.get((design.key, cap_waits.on(), name), True):
                return None
            work = Work()
            found = again(_again(lot, name, work), design, on)
            for key, ways in work.on_steps.items():
                lot.searches.work.on_steps.setdefault(key, set()).update(ways)
            noted(name, bool(work.on_steps) or found is not None and bool(held_plan.rank(found)))
            return found

        if not rank and (level := look("as level", AsLevel(rules))) is not None:
            if held_plan.rank(level):
                unshown.setdefault(s.design.key, (level, most))
            elif _fits_nowhere(level):
                for past in (*OVER_FT, *OVER_FT_LAST):
                    noted(past, False)
                return s
        kept = s
        for past in (p for p in (*OVER_FT, *OVER_FT_LAST) if p < most):
            if past in OVER_FT_LAST and held_plan.rank(kept):
                break
            found = look(past, Over(rules, past))
            if found is None:
                continue
            if held_plan.rank(found) == held_plan.GREEN:
                return found
            if held_plan.rank(found) > held_plan.rank(kept):
                kept = found
        return kept

    return [one(s) for s in got]


def held(got: Sequence[Any], unshown: Mapping[str, tuple[Any, float]]) -> list[Any]:
    """``got``, each RED through every look at the lot shown as its plan in
    ``unshown``, YELLOW for the turn (:func:`flats.ingest.held_plan.held_over`)."""
    out = []
    for s in got:
        if (found := unshown.get(s.design.key)) is not None:
            s = held_plan.held_over(found[0], s, UNSHOWN.format(over=found[1]))
        out.append(s)
    return out


__all__ = ["AsLevel", "OVER_FT", "OVER_FT_LAST", "Over", "checked", "held", "over_ft", "readings"]
