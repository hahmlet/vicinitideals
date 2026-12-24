"""A plan held only because its doors stand far from the street they face, read
once more (FOLLOWUPS 367).

The screen asks every plan it tries for doors within
:data:`flats.ingest.quadfit.DOOR_STREET_REACH_FT` of a street. That figure is
ours; the sections of ``flats/config/door_street.yaml`` print no distance. So a
finished answer YELLOW on ENTRANCE-DRAWN, in a zone under one of them, is
screened once more, the whole way, with a wall across the lot's own open yard
from a street counted as facing it (:attr:`flats.ingest.quadfit.QuadfitLot.
doors_far`; :func:`flats.ingest.quadfit.drawn_doors_far`).

On the finished answer and not inside the screen, so that such a plan never
stands in for one whose doors are by the street: read as it went along, it was
kept over a GREEN of another reading before the steps at its doors were
measured, and lost on them (1S2E06AB  -01500, 1S1E07DC  -06100, GREEN to
YELLOW). A lot the first screen answers without the hold is not read here, so
none can move. The second answer is a whole screen of its own, every check of a
GREEN plan with it; nothing is lifted from the first.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Sequence
from typing import Any

from flats.geom import door_far
from flats.ingest import held_plan
from flats.ingest.passing_plan import held

FLAG = "ENTRANCE-DRAWN"


def allowed(lot: Any) -> Any:
    """``lot``, in each of its readings, with doors far from a street read."""
    second = lot.second and dataclasses.replace(lot.second, doors_far=True)
    return dataclasses.replace(lot, second=second, doors_far=True)


def due(s: Any) -> bool:
    """Whether ``s`` is YELLOW with the drawn doors among its holds, in a zone
    whose entrance rule prints no distance."""
    return held_plan.rank(s) == 1 and FLAG in held(s.signed) and door_far.reached(s.rules)


def _fewer(other: Any, first: Any) -> bool:
    """Whether ``other``, the same colour as ``first``, is held on less of the
    same: the doors at least."""
    return held_plan.rank(other) == held_plan.rank(first) and all(
        held(x) < held(y) for x, y in ((other.signed, first.signed), (other.screening, first.screening))
    )


def screened(lot: Any, designs: Sequence[Any], run: Callable[[Any, Sequence[Any]], list[Any]]) -> list[Any]:
    """``run(lot, designs)``, each answer :func:`due` replaced by the second
    screen's where its colour is the better, or the same with nothing held the
    first did not hold and the doors' hold gone."""
    out = []
    for design, s in zip(designs, run(lot, designs), strict=True):
        if due(s):
            (other,) = run(allowed(lot), [design])
            if held_plan.rank(other) > held_plan.rank(s) or _fewer(other, s):
                s = other
        out.append(s)
    return out


__all__ = ["allowed", "due", "screened"]
