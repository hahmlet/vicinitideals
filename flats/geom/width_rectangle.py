"""Lot width by a rectangle along the front setback line (FOLLOWUPS 234
remainder; holds-batch-6, 2026-12-19).

Portland measures lot width differently in its single-dwelling zones from
everywhere else (PCC 33.930.100,
``or/multnomah/portland/33.930/33.930.100.txt#L3,L7-L9``):

    "In the single-dwelling zones, lot width is measured by placing a
    rectangle along the minimum front building setback line. ... The
    rectangle must have a minimum width equal to the minimum lot width ...
    The rectangle must have a minimum depth of 40 feet, or extend to the rear
    property line, whichever is less. The rectangle must fit entirely within
    the lot."

quadfit's s4 reads every Portland lot's width at the midpoints of its side
lines (33.930.100.B, the other zones' rule) and leaves the lot unmeasured
where its shape names no one front or no two side lines (rulings.yaml
2026-12-06-odd-lot-width-reading, 2026-12-06-regular-lot-width-faults). On
those lots the screen held the width as unmeasured (MEASURE-LOT-WIDTH-LINE).
This module takes the measurement the code itself names, on the lot polygon,
and answers it as BOUNDS (:attr:`flats.score.screen.LotFacts.lot_width_bounds`,
read by ``flats.score.screen._bounded``): the lot passes on the least only
where even the least clears, fails on the most only where even the most
misses, and is held between.

How it stays on the cautious side:

* **Every street line is tried as the front.** Which line is the front is
  exactly what s4 could not settle, so the least is the least over every
  street line and the most the most over every one. A street line made of
  pieces that do not run on one straight line (a curve, a jog, a corner
  clip turned off the street) is not measured: it gives a least of 0 and a
  most of infinity, so the lot is never passed with it a possible front.
* **Every front setback the zone may take.** The base figure and each
  variant's (Glendoveer's 30 ft in R7): the least is the least over them,
  the most the most.
* **The least** places the rectangle only along the street line's own run
  (not on the setback line carried past the line's ends) and always 40 ft
  deep. **The most** lets it run the whole setback line and, where the lot
  ends less than 40 ft behind the setback line, is not measured (infinity):
  the code then lets the rectangle stop at the rear line.
* A pass is never bought with noise: the lot is grown by only
  :data:`TOL_FT` before the rectangle is fitted in it.

Lots s4 DID measure (FOLLOWUPS 311, 2026-12-21). The midpoint width can read
wider than the rectangle (a lot that is wide behind a narrow front) or
narrower (one that tapers to the back). :func:`measured_cap` takes the
rectangle on the front the code names, and the screen lowers the measured
width to it where it misses the minimum (:attr:`LotFacts.lot_width_cap_ft`):
it can hold a lot, never open one (rulings.yaml
2026-12-21-portland-width-rectangle-measured-lots).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

#: Where the rectangle test is the code's lot width, by corpus layer id: the
#: zones, the rectangle's depth and the cite.
@dataclass(frozen=True, slots=True)
class Place:
    zones: frozenset[str]
    depth_ft: float
    quote: str


PLACES: dict[str, Place] = {
    "or/multnomah/portland": Place(
        # 33.930.100.A "the single-dwelling zones": RF, R20, R10, R7, R5 and
        # R2.5 (33.110.010). Only R20 to R5 state a width here (Table 110-3,
        # 36 ft), so only they ever ask.
        zones=frozenset({"RF", "R20", "R10", "R7", "R5", "R2.5"}),
        depth_ft=40.0,
        quote="or/multnomah/portland/33.930/33.930.100.txt#L3,L7-L9",
    ),
}

#: Layers whose measured lots are capped by the rectangle as well: Portland,
#: and the county's urban pockets, whose copy of Title 33 states the same 36 ft
#: (``or/multnomah/_unincorporated/33.110.txt#L368-L372``) and measures by the
#: same Chapter 33.930 (their unmeasured lots stay held, not opened here).
CAPPED: dict[str, Place] = {
    "or/multnomah/portland": PLACES["or/multnomah/portland"],
    "or/multnomah/_unincorporated": PLACES["or/multnomah/portland"],
}

#: How far the lot is grown before the rectangle is fitted in it, feet: the
#: float error of a transformed polygon, never a pass on a measurable gap.
TOL_FT = 0.01
#: Consecutive street edges are one straight street line where they turn by
#: no more than this, and no vertex lies further than :data:`LINE_DEV_FT` off
#: the line joining the run's ends.
TURN_DEG = 3.0
LINE_DEV_FT = 0.5
#: A curved street line: consecutive pieces each turning by less than
#: :data:`CURVE_TURN_DEG` and by less than :data:`CURVE_SWEEP_DEG` in all. "A
#: street that curves with angles that are 120 degrees or less ... is considered
#: two intersecting streets" (33.910.definitions.txt#L719-L722), so a line
#: sweeping 60 degrees or more is never one front.
CURVE_TURN_DEG = 30.0
CURVE_SWEEP_DEG = 60.0
#: A street line shorter than this is a corner clip, a jog or a stub, not the
#: front (rulings.yaml 2026-12-06-regular-lot-width-faults, the same floor),
#: unless the lot has no longer one.
FRONT_FLOOR_FT = 23.5
#: A rectangle sliver narrower than this is not a measurable width.
MIN_FT = 1.0


@dataclass(frozen=True, slots=True)
class Run:
    """One street line, as the edges that make it up, end to end."""

    points: tuple[tuple[float, float], ...]
    straight: bool
    dedication_ft: float = 0.0


def _bearing(x1: float, y1: float, x2: float, y2: float) -> float:
    return math.degrees(math.atan2(y2 - y1, x2 - x1)) % 360.0


def _turn(a: float, b: float) -> float:
    d = abs(a - b) % 360.0
    return min(d, 360.0 - d)


def street_runs(edges: Sequence[Any]) -> list[Run]:
    """The lot's street lines: maximal chains of consecutive street edges
    (front or street side, an alley not counted) that turn by no more than
    :data:`TURN_DEG` from one edge to the next. A chain whose vertices stray
    more than :data:`LINE_DEV_FT` off its chord is marked not straight.
    ``edges`` are :class:`flats.geom.edges.Edge` in ring order."""
    from flats.geom.edges import EdgeClass

    street = [e.cls in (EdgeClass.front, EdgeClass.street_side) and not e.alley for e in edges]
    n = len(edges)
    if not any(street):
        return []
    # Start the walk just after a non-street edge so a run is never cut in two
    # at the ring's seam (all-street lots start anywhere).
    start = next((i + 1 for i in range(n) if not street[i]), 0) % n
    chains: list[list[Any]] = []
    for k in range(n):
        i = (start + k) % n
        e = edges[i]
        if not street[i]:
            continue
        prev = (start + k - 1) % n
        joined = (
            k > 0
            and street[prev]
            and chains
            and math.hypot(edges[prev].x2 - e.x1, edges[prev].y2 - e.y1) <= 0.1
            and _turn(
                _bearing(edges[prev].x1, edges[prev].y1, edges[prev].x2, edges[prev].y2),
                _bearing(e.x1, e.y1, e.x2, e.y2),
            )
            <= TURN_DEG
        )
        if joined:
            chains[-1].append(e)
        else:
            chains.append([e])
    out: list[Run] = []
    for chain in chains:
        pts = [(chain[0].x1, chain[0].y1)] + [(e.x2, e.y2) for e in chain]
        (ax, ay), (bx, by) = pts[0], pts[-1]
        length = math.hypot(bx - ax, by - ay)
        straight = length > 0 and all(
            abs((bx - ax) * (ay - py) - (ax - px) * (by - ay)) / length <= LINE_DEV_FT
            for px, py in pts[1:-1]
        )
        ded = max((float(getattr(e, "dedication_ft", 0.0) or 0.0) for e in chain), default=0.0)
        out.append(Run(points=tuple(pts), straight=straight, dedication_ft=ded))
    return out


def _local(
    lot: Any, a: tuple[float, float], b: tuple[float, float], reach_ft: float = 1.0
) -> tuple[Any, float] | None:
    """``lot`` in the street line's frame -- u along a->b from a, v into the
    lot -- and the line's length; None where the lot lies on neither side.
    ``reach_ft`` is how far off the line's middle the lot is looked for."""
    from shapely import affinity
    from shapely.geometry import Point

    (ax, ay), (bx, by) = a, b
    length = math.hypot(bx - ax, by - ay)
    if length <= 0:
        return None
    ux, uy = (bx - ax) / length, (by - ay) / length
    # Which side is the lot: a point a foot off the line's middle.
    mx, my = (ax + bx) / 2, (ay + by) / 2
    left = lot.contains(Point(mx - uy * reach_ft, my + ux * reach_ft))
    right = lot.contains(Point(mx + uy * reach_ft, my - ux * reach_ft))
    if left == right:
        return None
    vx, vy = (-uy, ux) if left else (uy, -ux)
    # x' = (x-ax)*ux + (y-ay)*uy ; y' = (x-ax)*vx + (y-ay)*vy
    shifted = affinity.translate(lot, -ax, -ay)
    got = affinity.affine_transform(shifted, [ux, uy, vx, vy, 0.0, 0.0])
    return got, length


def _clear_stretches(
    local: Any, u0: float, u1: float, v0: float, v1: float
) -> list[tuple[float, float]]:
    """Every stretch of u in [u0, u1] over which the band v0..v1 lies wholly
    inside ``local`` (a rectangle that wide fits there)."""
    from shapely.geometry import box

    if u1 - u0 <= 0:
        return []
    band = box(u0, v0, u1, v1)
    bad = band.difference(local.buffer(TOL_FT))
    blocked: list[tuple[float, float]] = []
    parts = getattr(bad, "geoms", None)
    for part in parts if parts is not None else ([bad] if not bad.is_empty else []):
        if part.is_empty or part.area <= 0:
            continue
        lo, _, hi, _ = part.bounds
        blocked.append((lo, hi))
    blocked.sort()
    out, at = [], u0
    for lo, hi in blocked:
        if lo > at:
            out.append((at, lo))
        at = max(at, hi)
    if u1 > at:
        out.append((at, u1))
    return out


def _longest_clear(local: Any, u0: float, u1: float, v0: float, v1: float) -> float:
    """The longest of :func:`_clear_stretches`, 0 where none is a width."""
    best = max((hi - lo for lo, hi in _clear_stretches(local, u0, u1, v0, v1)), default=0.0)
    return best if best >= MIN_FT else 0.0


def run_bounds(lot: Any, run: Run, setback_ft: float, depth_ft: float) -> tuple[float, float]:
    """``(least, most)`` rectangle width with ``run`` as the front: the least
    along the run's own length, ``depth_ft`` deep; the most along the whole
    setback line, infinity where the lot ends less than ``depth_ft`` behind
    the setback line. ``(0, inf)`` for a street line that is not straight."""
    if not run.straight:
        return 0.0, math.inf
    got = _local(lot, run.points[0], run.points[-1])
    if got is None:
        return 0.0, math.inf
    local, length = got
    s = setback_ft + run.dedication_ft
    umin, vmin, umax, vmax = local.bounds
    least = _longest_clear(local, 0.0, length, s, s + depth_ft)
    if vmax < s + depth_ft:
        return least, math.inf
    most = _longest_clear(local, umin - 1.0, umax + 1.0, s, s + depth_ft)
    return least, max(least, most)


def rectangle_bounds(
    layer_id: str | None,
    zone: str | None,
    lot: Any,
    edges: Sequence[Any] | None,
    setbacks_ft: Sequence[float],
) -> tuple[float, float] | None:
    """``(least, most)`` lot width by the place's rectangle test, over every
    street line taken as the front and every front setback in
    ``setbacks_ft``; None where the place does not measure width so, the
    lot or its lines are not held, or no setback is stated."""
    place = PLACES.get(layer_id or "")
    if place is None or zone not in place.zones or lot is None or not edges:
        return None
    if not setbacks_ft or lot.is_empty or not lot.is_valid:
        return None
    runs = street_runs(edges)
    if not runs:
        return None
    least, most = math.inf, 0.0
    for run in runs:
        for s in setbacks_ft:
            lo, hi = run_bounds(lot, run, float(s), place.depth_ft)
            least, most = min(least, lo), max(most, hi)
    if not math.isfinite(least):
        return None
    return least, most


def frontages(edges: Sequence[Any]) -> list[list[Run]]:
    """The lot's street lines as the code's fronts, by frontage: each maximal
    chain of consecutive street edges is one frontage (two on a through lot),
    split into lines where it turns a corner. A gently curved line is one line,
    end to end; one that sweeps too far for that is given piece by piece."""
    from flats.geom.edges import EdgeClass

    street = [e.cls in (EdgeClass.front, EdgeClass.street_side) and not e.alley for e in edges]
    n = len(edges)
    if not any(street):
        return []
    start = next((i + 1 for i in range(n) if not street[i]), 0) % n
    chains: list[list[Any]] = []
    fresh = True
    for k in range(n):
        e = edges[(start + k) % n]
        if not street[(start + k) % n]:
            fresh = True
            continue
        if fresh or math.hypot(chains[-1][-1].x2 - e.x1, chains[-1][-1].y2 - e.y1) > 0.1:
            chains.append([])
        chains[-1].append(e)
        fresh = False

    def heading(e: Any) -> float:
        return _bearing(e.x1, e.y1, e.x2, e.y2)

    def as_run(pieces: Sequence[Any]) -> Run:
        pts = [(pieces[0].x1, pieces[0].y1)] + [(e.x2, e.y2) for e in pieces]
        ded = max(float(getattr(e, "dedication_ft", 0.0) or 0.0) for e in pieces)
        return Run(points=tuple(pts), straight=len(pieces) == 1, dedication_ft=ded)

    out: list[list[Run]] = []
    for chain in chains:
        lines: list[list[Any]] = [[chain[0]]]
        for e in chain[1:]:
            if _turn(heading(lines[-1][-1]), heading(e)) < CURVE_TURN_DEG:
                lines[-1].append(e)
            else:
                lines.append([e])
        got: list[Run] = []
        for line in lines:
            sweep = max(_turn(heading(a), heading(b)) for a in line for b in line)
            if sweep < CURVE_SWEEP_DEG:
                got.append(as_run(line))
            else:
                got.extend(as_run([e]) for e in line)
        out.append(got)
    return out


def _length(run: Run) -> float:
    (ax, ay), (bx, by) = run.points[0], run.points[-1]
    return math.hypot(bx - ax, by - ay)


def line_width(lot: Any, run: Run, setback_ft: float, depth_ft: float) -> float | None:
    """The widest rectangle ``depth_ft`` deep that stands in the lot on the
    setback line of ``run``; the setback line of a curved front is "the line
    between the intersection points of the setback line with the side lot
    lines" (33.930.100.txt#L4), drawn parallel to the line's chord. None where
    the lot ends less than ``depth_ft`` behind it (the code then stops the
    rectangle at the rear line, which this does not measure) or lies on
    neither side of the line."""
    (ax, ay), (bx, by) = run.points[0], run.points[-1]
    length = _length(run)
    if length <= 0:
        return None
    bow = max(
        (abs((bx - ax) * (ay - y) - (ax - x) * (by - ay)) / length for x, y in run.points[1:-1]),
        default=0.0,
    )
    got = _local(lot, run.points[0], run.points[-1], reach_ft=bow + 1.0)
    if got is None:
        return None
    local, _ = got
    s = setback_ft + run.dedication_ft
    umin, _, umax, vmax = local.bounds
    if vmax < s + depth_ft:
        return None
    return _longest_clear(local, umin - 1.0, umax + 1.0, s, s + depth_ft)


def measured_cap(
    layer_id: str | None,
    zone: str | None,
    lot: Any,
    edges: Sequence[Any] | None,
    setback_ft: float,
) -> float | None:
    """The rectangle's width on a lot s4 measured at its midpoints, or None
    where the place does not measure so or the rectangle was not taken.

    The front is the code's: on a corner "the shortest of the lot lines that
    abut a street" (33.910.definitions.txt#L771-L772). A through lot has two,
    and "the minimum front lot line and minimum width standards apply to one
    frontage of the through lot" (33.610/33.610.300.txt), so the wider
    counts. Where the shortest line on a frontage was not measured, that
    frontage says nothing."""
    place = CAPPED.get(layer_id or "")
    if place is None or zone not in place.zones or lot is None or not edges:
        return None
    if lot.is_empty or not lot.is_valid:
        return None
    sides = frontages(edges)
    if any(_length(r) >= FRONT_FLOOR_FT for side in sides for r in side):
        sides = [[r for r in side if _length(r) >= FRONT_FLOOR_FT] for side in sides]
    widths = [
        line_width(lot, min(side, key=_length), setback_ft, place.depth_ft) for side in sides if side
    ]
    got = [w for w in widths if w is not None]
    return max(got) if got else None


__all__ = [
    "CAPPED",
    "CURVE_SWEEP_DEG",
    "CURVE_TURN_DEG",
    "FRONT_FLOOR_FT",
    "LINE_DEV_FT",
    "MIN_FT",
    "PLACES",
    "Place",
    "Run",
    "TOL_FT",
    "TURN_DEG",
    "frontages",
    "line_width",
    "measured_cap",
    "rectangle_bounds",
    "run_bounds",
    "street_runs",
]
