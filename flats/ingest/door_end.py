"""Front doors that face only the end of a dead-end street (FOLLOWUPS 517).

Hillsboro takes frontage off a line that abuts the end of a street which is no
cul-de-sac (CDC 12.50.110 D.4, or/washington/hillsboro/12.50/12.50.110.txt#L35)
and makes a street-facing home's entry face the street. The screen read the
first rule for the frontage minimum alone, so a building could stand its doors
to a street's end and be GREEN (1N235CD02000, 1S204AB01400). Steph, 2026-12-24:
YELLOW with a flag, in Hillsboro alone (rulings.yaml
``2026-12-24-hillsboro-doors-at-a-street-end``).

:func:`at_end` asks it of the plan as drawn: with the lines at a street's end
(:func:`flats.geom.stub_end.stub_end_edges`, the unsure ones with them) taken
off the lines doors may face, do its doors still face a street? A street that
runs PAST the doors is one they face, wherever it stops: 8th Ave ends on
1S206D000800 and 1S206D000900 after running along their fronts, so at least
half the wall with a centreline alongside, straight out in front, clears it.

:func:`checked` screens such a lot once more with those lines shut to the
doors, takes that answer where it is GREEN with its doors on a street, and
otherwise holds the plan YELLOW. Never RED for this.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable, Sequence
from typing import Any

from flats.fit.frontage import street_chains
from flats.geom import door_far
from flats.geom.stub_end import stub_end_edges
from flats.ingest import held_plan
from flats.score import flags as flag_plan

FLAG = "DOORS-AT-STREET-END"
REASON = "DOORS_AT_STREET_END"
#: The rule that makes a street's end no frontage, and its value.
RULE = ("min_frontage_street_end", "excluded")
RULING = "rulings.yaml 2026-12-24-hillsboro-doors-at-a-street-end"
#: How far off the lot a street's centreline may lie and still run past it, in
#: feet: half of a 60 ft right-of-way, and the map's own error.
BESIDE_FT = 45.0
#: How far a street may turn from the wall and still run past it.
TURN_DEG = 45.0
#: The part of the wall a street must run past.
PAST = 0.5


def end_lines(lot: Any) -> frozenset[int]:
    """Which of the lot's lines (by their place in its edges) abut the end of a
    street, surely or not."""
    if lot.edges is None or not lot.stub_ends:
        return frozenset()
    every = lot.edges.edges
    got = stub_end_edges(every, [e for chain in street_chains(lot.edges) for e in chain], lot.stub_ends)
    return frozenset(i for i, e in enumerate(every) if id(e) in got)


def shut(lot: Any) -> Any:
    """``lot``, in each of its readings, with the lines at a street's end no
    lines its doors may face, and nothing held from the screen before."""
    def off(one: Any) -> Any:
        held = one.searches.afresh("ends shut")
        return dataclasses.replace(_without(one, end_lines(one)), door_ends_shut=True, searches=held)

    return dataclasses.replace(off(lot), second=lot.second and off(lot.second))


def _without(lot: Any, ends: frozenset[int]) -> Any:
    if not ends:
        return lot
    edges = tuple(dataclasses.replace(e, door_street=False) if i in ends else e for i, e in enumerate(lot.edges.edges))
    return dataclasses.replace(lot, edges=dataclasses.replace(lot.edges, edges=edges))


def at_end(s: Any, roads: Any = None) -> bool:
    """Whether the plan ``s`` shows stands its front doors toward the end of a
    street and no other street."""
    from flats.ingest import quadfit as q

    if s.rules.get(RULE[0]) != RULE[1] or s.design.door_face != "width":
        return False
    if q.door_limit(s.rules, s.design) is None and q.drawn_door_limit(s.rules, s.design) is None:
        return False
    ends = end_lines(s.lot)
    if not ends:
        return False
    here = dataclasses.replace(s, lot=_without(s.lot, ends))
    lines, runs, _ = q._door_faces(here, here.lot, (here.drawing or {}).get("building"))
    faced = (lines or runs) and (
        not q.drawn_door_turned(here) or (s.lot.doors_far and q.drawn_doors_far(here))
    )
    return not faced and not _run_past(s, roads)


def _run_past(s: Any, roads: Any) -> bool:
    """Whether a street runs along the wall the doors stand on, in front of it."""
    from shapely.geometry import Polygon, box

    from flats.ingest import quadfit as q

    ring = (s.drawing or {}).get("building")
    if roads is None or s.lot.lot_geom is None or not ring or len(ring) < 4:
        return False
    beside = s.lot.lot_geom.buffer(BESIDE_FT)
    if hasattr(roads, "at"):
        cut = roads.at(s.lot.layer_id)
        roads = (cut.tree, cut.geoms)
    near = []
    for i in roads[0].query(box(*beside.bounds)):
        got = roads[1][int(i)].intersection(beside)
        for part in getattr(got, "geoms", (got,)):
            pts = list(part.coords) if part.geom_type == "LineString" else []
            near += [(*a[:2], *b[:2]) for a, b in zip(pts, pts[1:])]
    if not near:
        return False
    pts = [tuple(p[:2]) for p in ring]
    pts = pts[:-1] if pts[0] == pts[-1] else pts
    body = Polygon(pts)
    centre = (body.centroid.x, body.centroid.y)
    walls = [(a, b) for a, b in zip(pts, [*pts[1:], pts[0]])]
    return any(
        door_far.ahead_ft((a, b), centre, near, TURN_DEG, q._BAND_FT) >= PAST * math.dist(a, b)
        for a, b in walls
        if abs(math.dist(a, b) - s.design.footprint.width_ft) <= 1.0
    )


def held(s: Any) -> Any:
    """``s`` YELLOW with the flag."""
    from flats.score.screen import Triage

    flag = flag_plan.Flag(
        FLAG, flag_plan.LOT, REASON,
        source=f"the only street line the drawn building's doors face is the end of a dead-end street -- {RULING}",
    )

    def hold(x: Any) -> Any:
        return dataclasses.replace(
            x,
            triage=Triage.yellow if x.triage is Triage.green else x.triage,
            flags=(*x.flags, flag),
            reasons=(*x.reasons, REASON),
        )

    return dataclasses.replace(s, screening=hold(s.screening), signed=hold(s.signed))


def checked(
    lot: Any, designs: Sequence[Any], got: Sequence[Any], *, again: Callable[[Any, Any], Any | None], roads: Any = None
) -> list[Any]:
    """``got``, the lot's finished answers, each GREEN one with its doors on a
    street, or held (module docstring). ``again`` screens one design on another
    reading of the lot, the whole way."""
    if lot.door_ends_shut:
        return list(got)

    def one(s: Any) -> Any:
        if held_plan.rank(s) != held_plan.GREEN or not at_end(s, roads):
            return s
        design = next((d for d in designs if d.key == s.design.key), s.design)
        found = again(shut(lot), design)
        if found is not None and held_plan.rank(found) == held_plan.GREEN and not at_end(found, roads):
            return found
        return held(s)

    return [one(s) for s in got]


__all__ = ["FLAG", "REASON", "at_end", "checked", "end_lines", "held", "shut"]
