"""A home's windows kept 5 ft off a commercial neighbour's line (FOLLOWUPS 562).

Portland's commercial zones ask no setback beside another C, E, I or CI lot,
so the fit may stand a wall on that line. The windows may not follow it:
"Windows in the walls of dwelling units must be setback a minimum of 5 feet
from a lot line that abuts a C, E, I, or CI zoned lot. Windows of dwelling
units that also have other windows facing a street lot line or facing a
dedicated open space that is at least 10 feet in depth ... are exempt" (PCC
33.130.215.B.2.c, ``portland/33.130/33.130.215.txt#L54-L56``).

Every home of the pod has windows on both long walls. Where a long wall faces
a street, every home has one there and all are exempt. An end-on building's do
not, and its homes past the first have no other window; no open space is drawn
dedicated, so that exemption is never taken. Where the windows sit on the wall
is the designer's, so the whole wall is held to the 5 ft.

The placement stands such a plan elsewhere first
(:func:`flats.ingest.quadfit.home_windows_placed`). :func:`checked` is one of
the screen's last looks: a plan with a long wall still too near is all of the screen once more with that strip closed to the building, and
YELLOW where no plan stands clear. Never RED: the windows may move or the
open space be dedicated.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import shapely

from flats.geom.edges import Edge, EdgeClass
from flats.geom.envelope import _strip
from flats.ingest import held_plan
from flats.ingest.end_door import _on_a_street
from flats.ingest.plan_hold import held
from flats.ingest.wall_openings import RAY_STEP_FT, _walls

LAYER = "or/multnomah/portland"
#: The zones of chapter 33.130.
ZONES = frozenset({"CR", "CM1", "CM2", "CM3", "CE", "CX"})
#: Zones across a line that owe nothing here: the chapter's R zones, and open
#: space. Every other answer, an unread one with it, is taken as named.
OTHERS = frozenset({
    "RF", "R20", "R10", "R7", "R5", "R2.5", "RM1", "RM2", "RM3", "RM4", "RX", "RMP", "IR", "OS",
})
WINDOW_FT = 5.0
#: Drawings are kept to a tenth of a foot.
TOL_FT = 0.05
#: How far from square a line may lie in front of a wall and be measured, as
#: the least cosine: past it the line is off the wall's end.
AHEAD_COS = 0.5
FLAG = "WINDOWS-COMMERCIAL-LINE"
CITE = "or/multnomah/portland/33.130/33.130.215.txt#L54-L56"


def applies(lot: Any) -> bool:
    return lot.layer_id == LAYER and str(lot.zone) in ZONES and lot.edges is not None


def lines(lot: Any) -> list[Edge]:
    """The lot lines that abut a C, E, I or CI lot, or one nobody read."""
    edges = lot.edges.edges
    across: Sequence[Any] = lot.neighbour_lines if len(lot.neighbour_lines) == len(edges) else [None] * len(edges)
    out = []
    for e, n in zip(edges, across, strict=True):
        if e.alley or e.cls in (EdgeClass.front, EdgeClass.street_side):
            continue
        if (
            n is not None and not n.unresolved and n.zones
            and all(juris == lot.jurisdiction and code in OTHERS for juris, code in n.zones)
        ):
            continue
        out.append(e)
    return out


def _long_walls(ring: Any, width_ft: float) -> list[tuple[float, float, float, float, float, float]]:
    return [w for w in _walls(ring) if abs(math.hypot(w[2] - w[0], w[3] - w[1]) - width_ft) <= 1.0]


def gap_ft(s: Any, drawing: Mapping[str, Any] | None) -> float | None:
    """The nearest a home's window wall stands to such a line on ``drawing``;
    None where the rule asks nothing of the plan."""
    lot = s.lot
    ring = (drawing or {}).get("building")
    if not applies(lot) or not (drawing or {}).get("fits") or not ring or len(ring) < 4:
        return None
    named = lines(lot)
    if not named:
        return None
    walls = _long_walls(ring, float(s.design.footprint.width_ft))
    if any(_on_a_street(lot, ((x1, y1), (x2, y2)), (nx, ny)) for x1, y1, x2, y2, nx, ny in walls):
        return None
    best = math.inf
    for x1, y1, x2, y2, nx, ny in walls:
        n = max(1, math.ceil(math.hypot(x2 - x1, y2 - y1) / RAY_STEP_FT))
        for k in range(n + 1):
            px, py = x1 + (x2 - x1) * k / n, y1 + (y2 - y1) * k / n
            for e in named:
                near = _nearest(px, py, e)
                away = math.hypot(near[0] - px, near[1] - py)
                ahead = (near[0] - px) * nx + (near[1] - py) * ny
                # A wall drawn up to the line, or a hair past it, is at it.
                if away <= TOL_FT or ahead >= AHEAD_COS * away or (ahead < 0 and away <= 0.5):
                    best = min(best, away)
    return best


def clear(s: Any, drawing: Mapping[str, Any] | None) -> bool:
    """Whether the plan drawn as ``drawing`` keeps its window walls clear."""
    gap = gap_ft(s, drawing)
    return gap is None or gap >= WINDOW_FT - TOL_FT


def _nearest(px: float, py: float, e: Edge) -> tuple[float, float]:
    dx, dy = e.x2 - e.x1, e.y2 - e.y1
    size = dx * dx + dy * dy
    t = 0.0 if not size else min(1.0, max(0.0, ((px - e.x1) * dx + (py - e.y1) * dy) / size))
    return e.x1 + t * dx, e.y1 + t * dy


def closed(lot: Any) -> Any:
    """``lot``, in each of its readings, with the 5 ft closed to the building."""
    def off(one: Any) -> Any:
        strips = [_strip(e.x1, e.y1, e.x2, e.y2, WINDOW_FT) for e in lines(one)]
        return dataclasses.replace(
            one, windows_closed=shapely.union_all(strips), searches=one.searches.afresh("windows closed")
        )

    return dataclasses.replace(off(lot), second=lot.second and off(lot.second))


def checked(
    lot: Any,
    designs: Sequence[Any],
    got: Sequence[Any],
    *,
    again: Callable[[Any, Any], Any | None],
    shown: Callable[[Any], Any],
) -> list[Any]:
    """``got``, the lot's finished answers, each with its homes' windows off
    those lines, or held (module docstring). ``again`` screens one design on
    another reading of the lot, the whole way."""
    if not applies(lot):
        return list(got)

    def short(s: Any) -> float | None:
        plan = shown(s.drawing)
        return None if clear(s, plan) else gap_ft(s, plan)

    def one(s: Any) -> Any:
        if not held_plan.rank(s) or (gap := short(s)) is None:
            return s
        if held_plan.rank(s) == held_plan.GREEN and lot.windows_closed is None:
            design = next((d for d in designs if d.key == s.design.key), s.design)
            found = again(closed(lot), design)
            if found is not None and held_plan.rank(found) == held_plan.GREEN and short(found) is None:
                return found
        from flats.score.screen import CLOSER_LOOK_WINDOWS_LINE

        return held(
            s, FLAG, CLOSER_LOOK_WINDOWS_LINE,
            f"a long wall with homes' windows stands {gap:.1f} ft from a lot line that abuts a C, E, I or CI lot "
            f"(or one not read), against {WINDOW_FT:g} ({CITE})",
        )

    return [one(s) for s in got]


__all__ = ["FLAG", "applies", "checked", "clear", "closed", "gap_ft", "lines"]
