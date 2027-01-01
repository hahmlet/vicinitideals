"""A mapped overhead line drawn from pole to pole (FOLLOWUPS 637).

A utility draws its main lines loosely: PGE's lies about 5 ft to one side of its
own poles. The wires hang between the poles, so each mapped stretch is laid on
the poles that stand beside it, straight from one to the next. Where no pole is
mapped at an end, or the line bends with none at the bend, it stays as drawn.

In back yards the map is no guide to the distance at all: the poles stand on the
lot line, and the line is drawn up to 35 ft off it. :func:`lot_lines_beside`
says which lot lines such a line really follows.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

#: Poles nearer together along a line than this, feet, are one place: the one
#: nearest the drawing carries it. A stretch ends on a pole this near its end.
SAME_PLACE_FT = 15.0


def pole_to_pole(lines: Sequence[Any], poles: Sequence[Any], snap_ft: float) -> list[Any]:
    """``lines`` (shapely LineStrings) laid on the ``poles`` (Points) within
    ``snap_ft`` of each, one straight line a span; the same span once."""
    import numpy as np
    from shapely.geometry import LineString
    from shapely.ops import substring
    from shapely.strtree import STRtree

    lines = [x for x in lines if x.length > 1.0]
    beside: list[list[int]] = [[] for _ in lines]
    if len(lines) and len(poles):
        for i, j in zip(*STRtree(poles).query(np.array(lines, dtype=object), predicate="dwithin", distance=snap_ft)):
            beside[int(i)].append(int(j))
    out: list[Any] = []
    seen: set[tuple[Any, ...]] = set()
    for line, near in zip(lines, beside):
        # (feet along the line, the pole, feet off the drawing)
        chain: list[tuple[float, Any, float]] = []
        for along, j in sorted((line.project(poles[j]), j) for j in near):
            off = line.distance(poles[j])
            if chain and along - chain[-1][0] < SAME_PLACE_FT:
                if off < chain[-1][2]:
                    chain[-1] = (along, poles[j], off)
            else:
                chain.append((along, poles[j], off))
        stops = [(along, p.coords[0][:2]) for along, p, _ in chain]
        if not stops or stops[0][0] > SAME_PLACE_FT:
            stops.insert(0, (0.0, line.coords[0][:2]))
        if stops[-1][0] < line.length - SAME_PLACE_FT or len(stops) == 1:
            stops.append((line.length, line.coords[-1][:2]))
        for (a, first), (b, last) in zip(stops, stops[1:]):
            bends = [c[:2] for c in substring(line, a, b).simplify(snap_ft / 2.0).coords[1:-1]]
            span = [first, *bends, last]
            key = tuple((round(x), round(y)) for x, y in span)
            if key in seen or key[::-1] in seen or len(set(key)) < 2:
                continue
            seen.add(key)
            out.append(LineString(span))
    return out


#: How far from a lot line a power line is drawn and still taken to stand on it
#: (16235 SE Brooklyn St: drawn 33 ft off, really on it), how far their
#: directions may differ, degrees, and the least length side by side, feet.
LOT_LINE_FT, LOT_LINE_DEG, BESIDE_FT = 35.0, 20.0, 15.0
#: Two stretches whose ends are this near, feet, are one line.
JOIN_FT = 3.0


def _way(a: Sequence[float], b: Sequence[float]) -> float:
    return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180.0


def _same_way(one: float, other: float) -> bool:
    off = abs(one - other)
    return min(off, 180.0 - off) <= LOT_LINE_DEG


def lines_followed(edges: Sequence[Sequence[Any]], lines: Sequence[Any], far_ft: float = LOT_LINE_FT) -> list[tuple[Any, set[int]]]:
    """The side, rear and alley lot lines a mapped power line follows, each as a LineString with the
    places in ``lines`` of those that follow it.

    ``edges``: the lot's own, [x, y, x, y, kind], ``F`` a street's. ``lines``: what
    is mapped about the lot. A stretch belongs to the nearest lot line that goes its
    way, so a street's own line, drawn inside the lot, is the front's and not the rear's."""
    import shapely
    from shapely.geometry import LineString

    sides = [(LineString([e[:2], e[2:4]]), str(e[4])) for e in edges if math.dist(e[:2], e[2:4]) > 1.0]
    out: dict[int, set[int]] = {}
    for n, line in enumerate(lines):
        for part in shapely.get_parts(line):
            for a, b in zip(part.coords, part.coords[1:]):
                if a[:2] == b[:2]:
                    continue
                span, way = LineString([a[:2], b[:2]]), _way(a, b)
                near: list[tuple[float, int]] = []
                for i, (side, _) in enumerate(sides):
                    if not _same_way(way, _way(*side.coords)):
                        continue
                    beside = span.intersection(side.buffer(far_ft, cap_style="flat"))
                    if beside.length >= min(BESIDE_FT, side.length / 2.0):
                        near.append((side.distance(beside.interpolate(0.5, normalized=True)), i))
                if near and sides[i := min(near)[1]][1] != "F":
                    out.setdefault(i, set()).add(n)
    return [(sides[i][0], out[i]) for i in sorted(out)]


def lot_lines_beside(edges: Sequence[Sequence[Any]], lines: Sequence[Any], far_ft: float = LOT_LINE_FT) -> list[Any]:
    """The lot lines of :func:`lines_followed` alone."""
    return [side for side, _ in lines_followed(edges, lines, far_ft)]


def straight_runs(lines: Sequence[Any]) -> list[int]:
    """A number for each of ``lines`` (two points each): the same for those that meet end to end
    and go the same way, as the wires of one row of back yards do."""
    from shapely.geometry import Point
    from shapely.strtree import STRtree

    run = list(range(len(lines)))

    def first(i: int) -> int:
        while run[i] != i:
            run[i] = run[run[i]]
            i = run[i]
        return i

    ends = [(i, Point(c[:2])) for i, x in enumerate(lines) for c in (x.coords[0], x.coords[-1])]
    if ends:
        at = [p for _, p in ends]
        ways = [_way(x.coords[0], x.coords[-1]) for x in lines]
        for p, q in zip(*(x.tolist() for x in STRtree(at).query(at, predicate="dwithin", distance=JOIN_FT))):
            i, j = ends[p][0], ends[q][0]
            if i < j and _same_way(ways[i], ways[j]):
                run[first(j)] = first(i)
    return [first(i) for i in range(len(lines))]


__all__ = ["LOT_LINE_FT", "SAME_PLACE_FT", "lines_followed", "lot_lines_beside", "pole_to_pole", "straight_runs"]
