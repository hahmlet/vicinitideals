"""A lot still RED on its steps alone, its building turned the other way round
as the last try (FOLLOWUPS 369).

:mod:`flats.ingest.steps_elsewhere` turns the building only where the RED plan
holds nothing a spot does not answer
(:func:`flats.ingest.steps_elsewhere.could_be_green`): another way was a whole
screen for a YELLOW at best. But a YELLOW is better than the RED it left. Of
the 5,223 lots RED on their steps alone in release 32, 4,424 were never turned
for that, 2,925 of them held for a side door (ENTRANCE-SIDE-DOOR), which itself
rests on which way round the building stands. 12E30DA10500 stood along its
street with a door 99 in up; end on to it every door is within the cap.

So where every search has ended, the floor set lower too
(:mod:`flats.ingest.lower_floor`), and the lot is RED on its steps alone, it is
screened once more with the building held the other way round where the code
lets it stand so (:func:`flats.ingest.turned.other_way`), at the floor as it is.
Every check reads that plan as any other, and it is taken only where it fails
nothing, its steps have room and its lane reaches a street. Asked last, it
takes no better answer's place; a lot with no ground flat enough either way
(:meth:`flats.ingest.steps_elsewhere.Ground.holds`) is not asked.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from flats.fit.rectangle import only_orientation
from flats.fit.searches import Work
from flats.ingest import foundation_cap as fc
from flats.ingest import held_plan, known_plan, steps_elsewhere, turned

WAY = "turned the other way round, last"


def screened(
    lot: Any, designs: Sequence[Any], got: Sequence[Any], run: Callable[[Any, Sequence[Any]], Sequence[Any]], terrain: Any,
) -> list[Any]:
    """``got`` -- the lot's finished answers -- with each one RED on its steps
    alone, where the whole lot is RED, taken from ``run`` with its building the
    other way round, where that stands (module docstring)."""
    out = list(got)
    if terrain is None or not turned.TURNED or not all(fc._red(s.signed) for s in out):
        return out
    for i, (design, s) in enumerate(zip(designs, out, strict=True)):
        if not steps_elsewhere.held_alone(s) or steps_elsewhere.could_be_green(s):
            continue
        way = turned.other_way(s)
        if way is None or not steps_elsewhere.Ground(terrain, lot.lot_geom, end=lot.facts.end_door).holds():
            continue
        with only_orientation(way):
            (alt,) = run(known_plan._afresh(lot, Work(), way, None), [design])
        held = turned.approach_held(alt, lot) if _stands(alt, way) else None
        if held is not None:
            out[i] = steps_elsewhere._noted(s, held.signed.colour, held, {"way": WAY})
    return out


def _stands(alt: Any, way: Any) -> bool:
    """Whether ``alt`` stands ``way`` round, fails nothing on either reading and
    has room for its steps."""
    if not held_plan.rank(alt) or alt.fit is None or alt.fit.orientation is not way:
        return False
    if not (alt.drawing or {}).get("fits") or fc.stair_hits(alt):
        return False
    return not any(fc._red(x) or x.binds for x in (alt.screening, alt.signed))


__all__ = ["WAY", "screened"]
