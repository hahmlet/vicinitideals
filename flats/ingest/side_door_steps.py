"""The side-yard doors tried for a plan RED only on the steps at its doors
(FOLLOWUPS 399).

Where a code makes the front doors face a street the pod is searched that way
alone, and :func:`flats.ingest.quadfit.side_door_checked` frees the doors only
where that search missed its fit. A plan that fits and then needs more than six
steps at its doors, or has no room for them, was RED with the side yard never
tried: Portland 1S1E29BB  -00700 and 1S1E30AD  -10100 face their doors to the
transit street, downhill, and passed facing the other way.

The same reading as for the fit, on the same terms (Steph 2026-11-10,
rulings.yaml ``2026-11-10-side-door-fit-yellow``, carried to the steps by
``2026-12-24-side-doors-where-only-the-steps-fail-coordinator-call``): the
whole screen once more with the doors free, the lot marked so that every screen
of it is held out of GREEN (ENTRANCE-SIDE-DOOR), and the answer taken only where
it is YELLOW with nothing missed. So nothing here makes a lot GREEN, and a lot
that is not RED is never asked.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from flats.ingest import foundation_cap as fc
from flats.ingest import held_plan
from flats.score.flags import Colour
from flats.score.paper import door_rule

#: The checks of the steps at the doors.
STEPS = frozenset({fc.CHECK, fc.STAIR_CHECK})


def steps_missed(s: Any, design: Any) -> tuple[float, float] | None:
    """What ``s``, a finished answer of ``design``, measured at its doors and
    the most allowed, where it is a plan that fits, facing the street its code
    makes it face, RED on its steps alone; else None."""
    if held_plan.rank(s) or not (s.drawing or {}).get("fits") or s.lot.facts.entrance_side_fit is not None:
        return None
    binds = [b for x in (s.signed, s.screening) for b in x.binds]
    if not s.signed.binds or not {b.check for b in binds} <= STEPS or door_rule(s.rules, design) is None:
        return None
    return float(binds[0].observed), float(binds[0].threshold)


def stands(s: Any) -> bool:
    """Whether ``s``, the lot with its doors free, may take the RED's place:
    YELLOW, held on its doors, and nothing missed on either reading."""
    return (
        s is not None
        and s.signed.colour is Colour.yellow
        and s.screening.colour is not Colour.green
        and s.lot.facts.entrance_side_fit is not None
        and bool((s.drawing or {}).get("fits"))
        and not any(x.binds or fc._red(x) for x in (s.signed, s.screening))
    )


def checked(
    designs: Sequence[Any],
    got: Sequence[Any],
    *,
    again: Callable[[Any, tuple[float, float]], Any | None],
) -> list[Any]:
    """``got``, the lot's finished answers, each RED on its steps alone
    (:func:`steps_missed`) taken YELLOW where the building with its doors to a
    side yard passes (:func:`stands`). ``again`` screens a design the whole way
    with its doors free, marked with what was missed facing the street."""
    out = list(got)
    for i, (design, s) in enumerate(zip(designs, out, strict=True)):
        missed = steps_missed(s, design)
        side = None if missed is None else again(design, missed)
        if stands(side):
            out[i] = side
    return out


__all__ = ["STEPS", "checked", "stands", "steps_missed"]
