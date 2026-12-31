"""A mapped overhead line drawn from pole to pole (FOLLOWUPS 637).

A utility draws its main lines loosely: PGE's lies about 5 ft to one side of its
own poles. The wires hang between the poles, so each mapped stretch is laid on
the poles that stand beside it, straight from one to the next. Where no pole is
mapped at an end, or the line bends with none at the bend, it stays as drawn.
"""

from __future__ import annotations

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


__all__ = ["SAME_PLACE_FT", "pole_to_pole"]
