"""A lot RED only because its homes may not use a neighbour's driveway that
crosses it (FOLLOWUPS 336, falls-reader-1 pattern A).

A neighbour's only driveway comes off the lot as ground nothing stands or
drives on (:mod:`flats.geom.others_way`). Whether new homes may drive on it as
well is an open question for Steph, and the answer in force until then (no) is
a coordinator call (rulings.yaml ``2026-12-23-others-way-off-the-lot``). A RED
is a proven miss, and a miss that rests on an open question is not proven: the
lot is YELLOW, in the words of the question.

The question is asked only of a lot that is RED with the driveway shut and
whose lot line the way leaves where it is. The lot is screened once more as if
the driveway were its own, and that plan is kept only where the building stands
clear of the driveway, and the court too or slid along the building until it
does (:func:`clear_of`): the homes would drive on it, and nothing would stand
or park there. Never GREEN (:func:`flats.ingest.held_plan.held_over`).

Where the code runs the yards from the easement the lot line has already moved
to the driveway's edge, and there sharing buys nothing: a line a lot takes its
car across is a front lot line in unincorporated Clackamas
(or/clackamas/_unincorporated/zdo.202.definitions.txt#L289), so the larger
front yard comes off as well. The three lots of that kind that go RED were run
that way (falls-reader-1) and none fits, so sharing is not asked of such a lot;
whether its plan stands clear of the way without sharing is
(:mod:`flats.ingest.moved_line`). A private road is not asked either: the right
to use one is assumed already.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any

from flats.designs.model import Orientation
from flats.geom import others_way
from flats.ingest import held_plan

#: How the open question reads in the flag.
DOUBT = (
    "it lets the new homes drive on {ways}, and whether they may share it is an open question"
)


def _poly(ring: Any) -> Any:
    from shapely.geometry import Polygon

    if not ring or len(ring) < 4:
        return None
    shape = Polygon(ring)
    return shape if shape.is_valid else shape.buffer(0)


def _slid(court: Any, strip: Any, building: Any, least_ft: float | None) -> Iterator[Any]:
    """``court`` moved along the building's long side just far enough to leave
    ``strip``, whichever way is shorter: as long as drawn, then where it was
    drawn longer than the fit asked, ``least_ft`` long from the strip's edge."""
    from shapely import affinity, get_coordinates
    from shapely.geometry import LineString

    ring = list(building.minimum_rotated_rectangle.exterior.coords)
    sides = [(ring[k + 1][0] - ring[k][0], ring[k + 1][1] - ring[k][1]) for k in range(2)]
    ax, ay = max(sides, key=lambda v: v[0] ** 2 + v[1] ** 2)
    long = (ax**2 + ay**2) ** 0.5
    ux, uy = ax / long, ay / long

    def reach(g: Any) -> tuple[float, float]:
        at = get_coordinates(g) @ (ux, uy)
        return float(at.min()), float(at.max())

    c, s = reach(court), reach(strip.intersection(court.buffer(others_way.MATCH_FT)))
    by = min((s[1] - c[0], s[0] - c[1]), key=abs)
    moved = affinity.translate(court, ux * by, uy * by)
    yield moved
    if least_ft is None or least_ft >= c[1] - c[0]:
        return
    # The end at the strip stays, and the run of ``least_ft`` from it.
    at = c[0] + by if by > 0 else c[1] + by - least_ft
    wide = court.length
    mid = get_coordinates(moved.centroid)[0]
    off = float(mid @ (-uy, ux))
    start = (ux * at - uy * off, uy * at + ux * off)
    run = LineString((start, (start[0] + ux * least_ft, start[1] + uy * least_ft)))
    yield moved.intersection(run.buffer(wide, cap_style="flat"))


def clear_of(
    plan: Mapping[str, Any] | None, strip: Any, ground: Any, least_ft: float | None = None
) -> dict[str, Any] | None:
    """``plan``, a drawing made as if the driveway ``strip`` were the lot's
    own, with nothing standing on it: the building as drawn, the court as drawn
    or slid along the building onto the rest of ``ground`` (where a court may
    lie), no shorter than ``least_ft``, the run of it the fit asked for (None:
    as long as drawn). None where either cannot."""
    if not plan or not plan.get("fits") or strip is None:
        return None
    tol = others_way.TOL_SQFT
    building, court = _poly(plan.get("building")), _poly(plan.get("court"))
    if building is None or court is None or building.intersection(strip).area > tol:
        return None
    if court.intersection(strip).area <= tol:
        return dict(plan)
    if ground is None:
        return None
    for moved in _slid(court, strip, building, least_ft):
        if (
            moved.geom_type == "Polygon"
            and moved.intersection(strip).area <= tol
            and moved.difference(ground).area <= tol
            and moved.intersection(building).area <= max(tol, court.intersection(building).area + 0.5)
        ):
            return {**plan, "court": [[round(x, 1), round(y, 1)] for x, y in moved.exterior.coords]}
    return None


def _least_ft(fit: Any) -> float | None:
    """How long a court behind the building the fit was charged for, along the
    building: the room's width where the building lies across it (the drawing
    draws the court as wide as a wider lane leaves it). None for every other
    court: as drawn."""
    plain = fit.orientation is Orientation.width_facing and not (fit.column or fit.beside or fit.court_across_ft)
    return fit.across_ft if plain else None


def checked(
    lot: Any, designs: Sequence[Any], got: Sequence[Any], again: Callable[[Any, Any], Any | None]
) -> list[Any]:
    """``got``, each RED on a lot with a neighbour's driveway taken off it held
    YELLOW where the homes sharing that driveway is all it wants (module
    docstring). ``again`` screens one design on another reading of the lot."""
    way = lot.others_way
    if way.off is None or way.no_drive is None or way.hold:
        return list(got)
    out: list[Any] = []
    for s in got:
        if held_plan.rank(s):
            out.append(s)
            continue
        # The strip is the lot's own ground again, but for a private road's.
        kept = dataclasses.replace(way, off=None, no_drive=None, taken=())
        road = way.off.difference(way.no_drive.buffer(0.01))
        if not road.is_empty and road.area > others_way.TOL_SQFT:
            kept = dataclasses.replace(kept, off=road)
        found = again(dataclasses.replace(lot, others_way=kept), s.design)
        plan = None
        if found is not None and held_plan.rank(found):
            env = found.envelope
            plan = clear_of(
                found.drawing, way.no_drive, None if env is None else env.ground, _least_ft(found.fit)
            )
        if found is None or plan is None:
            out.append(s)
            continue
        found = dataclasses.replace(found, lot=s.lot, drawing=plan)
        out.append(held_plan.held_over(found, s, DOUBT.format(ways=" and ".join(way.taken))))
    return out


__all__ = ["DOUBT", "checked", "clear_of"]
