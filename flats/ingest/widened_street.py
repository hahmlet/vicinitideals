"""The fire truck on the street as the lot's own strip will widen it
(FOLLOWUPS 380).

Where a code makes a lot give up a strip to widen its street, the screen cuts
the strip off the lot and stands the yard behind the new line
(:mod:`flats.geom.dedication`), so the building moves back. The hose was still
started from the truck on today's narrow street, and was longer by the strip:
the lot was charged for the wider street and not given it. About 240 lots were
RED on nothing else (wrong-red-2, cause 1).

The other reading stands the truck on the widened street. The curb moves in
with the lot line, by the strip and no more, so the hose starts that much
nearer the building (:func:`offset`). No sidewalk, planting or curb width is
assumed: what lies between the curb and the lot line today stays as it is, and
the hose never starts past the old lot line. A line gains nothing where

* its street's half width is not measured. The strip is then the whole distance
  the code states, not a shortfall anyone measured;
* the truck cannot stand on the street today: a dead end
  (:class:`flats.fit.fire_roads.Walks`), or no road within reach. That hold is
  the fire marshal's and a wider front of one lot does not lift it;
* the road is private; or
* the code keeps one distance off every street whatever its class (West Linn
  CDC 38.030 C). That is a yard measured from the middle of the road, not a
  street to be widened (:func:`widens`).

A street too narrow for the truck, by its record or its public strip, is YELLOW
and never RED for that alone (rulings.yaml
``2026-12-24-recorded-paving-under-20-narrow``). So where the hose does not
reach from the streets a truck drives today, the strip is asked for again with
the narrow ones driven (:func:`with_narrow`, FOLLOWUPS 535): 1N135BC01507 and
1S224AA01101, 160 ft of hose up a street recorded under 20 ft and 5 to 12 ft of
strip, went RED at 700 ft from the next street. The lot then says both things.

**Never GREEN.** The street is not widened yet, so a lot that passes only this
way is held YELLOW with FIRE-WIDENED-STREET
(:data:`flats.score.screen.FIRE_WIDENED_STREET`; rulings.yaml
``2026-12-23-fire-truck-on-the-widened-street``, a coordinator call).

**Asked last, and only of a RED.** :func:`checked` runs after the whole screen
on a lot RED on the hose alone, and screens it once more with
:attr:`flats.ingest.quadfit.QuadfitLot.street_widened` set. That answer is
taken only where it is YELLOW and holds this very reading. Every other lot is
returned untouched, so no GREEN and no YELLOW can move.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Sequence
from typing import Any

import numpy as np
import shapely

from flats.fit.fire import tied_roads
from flats.geom import dedication
from flats.geom.edges import EdgeClass, LotEdges
from flats.ingest import held_plan
from flats.score.screen import fire_reach_ft
from flats.score.slack import Verdict

CHECK = "fire_access_ft"
#: Feet within which a hose point is on a street line.
ON_LINE_FT = 0.5

Line = tuple[float, float, float, float]
Offset = Callable[[np.ndarray], np.ndarray]


def widens(rule: dedication.Rule | None) -> bool:
    """Whether the code states what its streets are to be widened to: a
    distance by class, by name or for a county road. One figure for every
    street alike is a yard, not a street's width."""
    return rule is not None and bool(
        rule.classes or rule.named or rule.floor is not None or rule.floor_rows or rule.county is not None
    )


def strips(edges: LotEdges | None, rules: Any) -> tuple[tuple[Line, float], ...]:
    """Each street line of ``edges`` (:func:`flats.ingest.quadfit.dedicated`)
    with the feet its street moves in: 0 where the module docstring gives it
    nothing. Empty where no line moves."""
    if edges is None or not widens(dedication.rule_of(rules)):
        return ()
    out = tuple(
        (
            (e.x1, e.y1, e.x2, e.y2),
            e.dedication_ft if e.public_road and not e.road_private and e.half_width_ft is not None else 0.0,
        )
        for e in edges.edges
        if not e.alley and e.cls in (EdgeClass.front, EdgeClass.street_side)
    )
    return out if any(ft > 0 for _, ft in out) else ()


def offset(
    now: Offset,
    plain: Offset,
    moved: Sequence[tuple[Line, float]],
    centrelines: shapely.STRtree,
    geoms: Sequence[Any],
    walks: Any = None,
) -> Offset:
    """``now``, the hose's start past each street line point, with the street
    moved in by its strip. ``plain`` is the start before a turning circle is
    read: the circle's own curb is not moved. A point on two lines (a corner)
    takes the lesser strip."""
    lines = [shapely.linestrings([(x1, y1), (x2, y2)]) for (x1, y1, x2, y2), _ in moved]
    feet = [ft for _, ft in moved]

    def read(points: np.ndarray) -> np.ndarray:
        was = np.asarray(now(points), dtype=float)
        if not len(points) or not lines:
            return was
        pts = shapely.points(points)
        strip = np.full(len(pts), np.inf)
        for line, ft in zip(lines, feet):
            strip = np.where(shapely.distance(pts, line) <= ON_LINE_FT, np.minimum(strip, ft), strip)
        strip = np.where(np.isfinite(strip), strip, 0.0)
        if walks is not None:
            # Any road as near as the nearest, as the hose itself is started
            # (FOLLOWUPS 595).
            at, road = tied_roads(pts, centrelines, geoms)
            stands = np.zeros(len(pts), dtype=bool)
            np.logical_or.at(stands, at, np.asarray(walks.stand)[road])
            strip = np.where(stands, strip, 0.0)
        start = np.asarray(plain(points), dtype=float)
        # An infinite start (no road within reach) stays infinite.
        return np.minimum(was, np.maximum(0.0, start - strip))

    return read


def with_narrow(net: Any) -> Any:
    """``net``'s (:class:`flats.fit.fire_roads.Roads`) streets as the truck
    walks them with the narrow ones driven, standing on those and on the ones
    it stands on today: the long dead ends that reading drives too move by no
    strip."""
    return dataclasses.replace(net.row, stand=net.walks.stand | (net.row.stand & ~net.freed.stand))


def _misses(screening: Any) -> bool:
    return any(c.check == CHECK and c.verdict is Verdict.fails for c in screening.checks)


def route_ft(out: Any, limit: float, measure: Callable[[Any, Offset], float | None], start: Offset) -> float | None:
    """The hose's route round the plan ``out`` as drawn from the widened
    street, where its hose misses on every reading of today's street and
    reaches on this one; else None."""
    if not (_misses(out.screening) or _misses(out.signed)):
        return None
    got = measure(out.drawing, start)
    return got if got is not None and got <= limit else None


def asked(lot: Any) -> Any:
    """``lot``, in each of its readings, with its streets widened."""
    second = lot.second and dataclasses.replace(lot.second, street_widened=True)
    return dataclasses.replace(lot, second=second, street_widened=True)


def _could_reach(s: Any, moved: Sequence[tuple[Line, float]]) -> bool:
    """Whether the deepest strip is as much as ``s``'s hose is too long by, on
    today's street or with the narrow ones driven: the hose is never shortened
    by more than the strip it starts behind."""
    got = () if s.facts is None else (s.facts.fire_route_ft, s.facts.fire_route_row_ft)
    route = min((ft for ft in got if ft is not None), default=None)
    reach = fire_reach_ft(s.rules)
    return bool(moved) and route is not None and reach is not None and route - max(ft for _, ft in moved) <= reach


def checked(
    lot: Any,
    got: Sequence[Any],
    moved: Callable[[Any], tuple[tuple[Line, float], ...]],
    again: Callable[[Any, Any], Any | None],
) -> list[Any]:
    """``got``, the finished answers, each RED on the hose alone taken YELLOW
    where the hose reaches from the widened street (module docstring).
    ``moved`` is an answer's :func:`strips`; ``again`` screens one design on
    another reading of the lot."""
    out: list[Any] = []
    for s in got:
        binds = s.signed.binds
        alone = not held_plan.rank(s) and bool(binds) and all(b.check == CHECK for b in binds)
        found = again(asked(lot), s.design) if alone and _could_reach(s, moved(s)) else None
        holds = (
            found is not None
            and held_plan.rank(found) == 1
            and found.facts is not None
            and found.facts.fire_route_widened_ft is not None
        )
        out.append(found if holds else s)
    return out


__all__ = ["CHECK", "asked", "checked", "offset", "route_ft", "strips", "widens", "with_narrow"]
