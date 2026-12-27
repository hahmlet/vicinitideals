"""A plan that stands across a traced district's line, stood off the other
district's piece of the lot (FOLLOWUPS 508).

A lot nine parts in ten on one side of a traced district's line is answered as
wholly there, and a plan standing on the other tenth is YELLOW, DISTRICT-EDGE
(:func:`flats.ingest.quadfit.drawn_edge_checked`). The fit never knew that
piece was better kept off: 1N127DC03000 stood its building on the shaded corner
of the county's street-connection map with room to stand beside it.

:func:`checked` is all of the screen once more for such a lot with the other
side's pieces closed to the building, the drive and the court, taken only where
it is GREEN outright with every drawn piece, the drive from the street among
them, off those pieces. Otherwise the lot keeps its plan and its hold: never
RED for this, and never GREEN on a plan that crosses the line. A piece whose
district is unanswered (between one and nine tenths of the lot) is no piece
here: that lot's rules are in doubt wherever its plan stands.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Sequence
from typing import Any

import shapely

from flats.fit.kept_plan import polygon
from flats.geom import split_zone
from flats.ingest import held_plan, side_drive

#: The hold this tries to lift.
FLAG = "DISTRICT-EDGE"
#: What a plan draws, the drive from the street with it.
PIECES = ("building", "lane", "court", side_drive.KEY)


def closed(lot: Any) -> Any:
    """``lot``, in each of its readings, with the other side's pieces closed to
    the plan and nothing held from the screen before."""
    def off(one: Any) -> Any:
        return dataclasses.replace(one, edges_closed=True, searches=one.searches.afresh("edges closed"))

    return dataclasses.replace(off(lot), second=lot.second and off(lot.second))


def room(lot: Any, env: Any) -> Any:
    """``env`` (:class:`flats.ingest.quadfit.Envelope`) less those pieces,
    where the lot is :func:`closed`."""
    if not lot.edges_closed or not lot.drawn_edges:
        return env
    off = shapely.union_all([e.geom for e in lot.drawn_edges])

    def less(geom: Any) -> Any:
        return None if geom is None else geom.difference(off)

    return dataclasses.replace(env, geom=less(env.geom), ground=less(env.ground), side_ground=less(env.side_ground))


def stands_off(plan: Any, lot: Any) -> bool:
    """Whether every piece ``plan`` draws is off them, but for the split-zone
    rule's own sliver. A plan nobody drew is not."""
    drawn = [g for g in (polygon((plan or {}).get(k)) for k in PIECES) if g is not None]
    if not (plan or {}).get("fits") or not drawn:
        return False
    stood = shapely.union_all(drawn)
    return all(stood.intersection(e.geom).area <= split_zone.REACH_MIN_SQFT for e in lot.drawn_edges)


def checked(
    lot: Any,
    designs: Sequence[Any],
    got: Sequence[Any],
    *,
    again: Callable[[Any, Any], Any | None],
    shown: Callable[[Any], Any],
) -> list[Any]:
    """``got``, the lot's finished answers, each one held on a district's line
    stood off it where that is GREEN (module docstring). ``again`` screens one
    design on another reading of the lot, the whole way; ``shown`` is a drawing
    as the row stores it."""
    if lot.edges_closed or not lot.drawn_edges:
        return list(got)

    def one(s: Any) -> Any:
        if held_plan.rank(s) in (0, held_plan.GREEN) or not any(f.code == FLAG for f in s.signed.flags):
            return s
        design = next((d for d in designs if d.key == s.design.key), s.design)
        found = again(closed(lot), design)
        if found is None or held_plan.rank(found) != held_plan.GREEN or not stands_off(shown(found.drawing), lot):
            return s
        return found

    return [one(s) for s in got]


__all__ = ["FLAG", "PIECES", "checked", "closed", "room", "stands_off"]
