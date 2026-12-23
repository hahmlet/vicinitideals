"""A lot's width where it is enough whichever street line is the front
(FOLLOWUPS 328, 2026-12-22; rulings.yaml 2026-12-22-lot-width-whichever-front).

quadfit's s4 leaves a lot's width unmeasured where its street lines name no
one front (a corner clip, a curve, a jog, a stub on a second street) or its
shape has more than two side lines (2026-12-06-odd-lot-width-reading,
2026-12-06-regular-lot-width-faults), and the screen holds the lot on
MEASURE-LOT-WIDTH-LINE. The doubt is about WHICH line the width is taken from.
It does not matter where the width taken from every one of them clears.

So every street line is tried as the front: each line whole (a gentle curve on
its chord), each piece of a line that bends, and every corner clip too. From
each, the width is taken by the place's own definition, which
``flats/config/any_front_width.yaml`` names and cites:

* ``rectangle``: the widest rectangle standing on the front setback line, to
  the place's depth or the lot's far edge if nearer, behind this front and not
  on another arm of the lot, at every front setback the zone states (:mod:`flats.geom.width_rectangle`).
* ``midpoints``: between the midpoints of opposite side lot lines. Where the
  shape has several, any left line and any right line facing it may be "the"
  pair, so the narrowest pair counts, and the most slanted of the long side
  lines shortens it again ("at right angles to the lot depth").
* ``front_line``: the length of the line itself.

The answer is the least of them all, and only ever a floor: the screen passes
the lot where the floor clears the minimum (``flats.score.screen._bounded``)
and otherwise holds it as before. Nothing here can fail a lot.
"""

from __future__ import annotations

import functools
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Collection, Iterable, Mapping, Sequence

import yaml

from flats.geom.edges import EdgeClass
from flats.geom.width_rectangle import (
    CURVE_TURN_DEG,
    PLACES,
    Run,
    _bearing,
    _clear_stretches,
    _length,
    _local,
    _turn,
)

CONFIG = Path(__file__).resolve().parents[1] / "config" / "any_front_width.yaml"

MEASURES = frozenset({"rectangle", "midpoints", "front_line"})
ROWS = frozenset({"lot_width_ft", "avg_lot_width_ft"})

#: A line within this many degrees of the front runs across the lot, not down
#: it: it is not a side (2026-12-06-odd-lot-width-reading call (2)).
SIDE_TILT_DEG = 30.0
#: A curved line sweeping this much or more may be read as several fronts, so
#: its pieces are tried as well as its chord. Under the 60 degrees at which the
#: code itself splits a street in two (``width_rectangle.CURVE_SWEEP_DEG``).
PIECES_SWEEP_DEG = 45.0
#: Side lines at least this share of the longest one set the slant.
LONG_SHARE = 0.4
#: The lot polygon may stand this far off its simplified lines.
OFF_LINE_FT = 2.0


@dataclass(frozen=True, slots=True)
class Measure:
    zones: frozenset[str]
    rows: Mapping[str, str]
    quote: str


@dataclass(frozen=True, slots=True)
class Place:
    measures: tuple[Measure, ...]
    #: Lot facts that must be read False before the lot is measured.
    not_flag_lot: tuple[str, ...] = ()

    def of(self, zone: str) -> Measure | None:
        """The entry naming ``zone``, else the one for every other zone."""
        named = next((m for m in self.measures if zone in m.zones), None)
        return named or next((m for m in self.measures if not m.zones), None)


@functools.lru_cache(maxsize=1)
def places() -> Mapping[str, Place]:
    raw = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))["places"]
    out: dict[str, Place] = {}
    for layer, body in raw.items():
        got = []
        for m in body["measures"]:
            rows = {str(k): str(v) for k, v in m["rows"].items()}
            if not rows or not set(rows) <= ROWS or not set(rows.values()) <= MEASURES:
                raise ValueError(f"{layer}: rows {rows} name no known row or measure")
            if "rectangle" in rows.values() and layer not in PLACES:
                raise ValueError(f"{layer}: width_rectangle holds no rectangle here")
            quote = " ".join(str(m.get("cite") or "").split())
            if "#L" not in quote:
                raise ValueError(f"{layer}: a measure needs a cite")
            got.append(Measure(frozenset(str(z) for z in m.get("zones") or ()), rows, quote))
        out[str(layer)] = Place(tuple(got), tuple(str(f) for f in body.get("not_flag_lot") or ()))
    return out


def fronts(edges: Sequence[Any]) -> list[tuple[Run, frozenset[int]]]:
    """Every street line that could be the front, with the edges it is made
    of. An alley is no street."""
    n = len(edges)
    street = [e.cls in (EdgeClass.front, EdgeClass.street_side) and not e.alley for e in edges]
    if not any(street):
        return []
    # Start just after a line that is no street, so no street line is cut at
    # the ring's seam.
    start = next((i + 1 for i in range(n) if not street[i]), 0) % n
    lines: list[list[int]] = []

    def heading(i: int) -> float:
        return _bearing(edges[i].x1, edges[i].y1, edges[i].x2, edges[i].y2)

    previous = None
    for k in range(n):
        i = (start + k) % n
        if not street[i]:
            previous = None
            continue
        if previous is not None and _turn(heading(previous), heading(i)) < CURVE_TURN_DEG:
            lines[-1].append(i)
        else:
            lines.append([i])
        previous = i
    out: list[tuple[Run, frozenset[int]]] = []

    def add(pieces: Sequence[int]) -> None:
        es = [edges[i] for i in pieces]
        out.append(
            (
                Run(
                    points=((es[0].x1, es[0].y1), *((e.x2, e.y2) for e in es)),
                    straight=len(es) == 1,
                    dedication_ft=max(float(getattr(e, "dedication_ft", 0.0) or 0.0) for e in es),
                ),
                frozenset(pieces),
            )
        )

    for line in lines:
        add(line)
        if len(line) > 1:
            sweep = max(_turn(heading(a), heading(b)) for a in line for b in line)
            if sweep >= PIECES_SWEEP_DEG:
                for i in line:
                    add([i])
    return out


def _frame(lot: Any, run: Run) -> tuple[Any, float] | None:
    """The lot in the line's own frame and how far the line bows off its
    chord, or None where the lot stands on neither side of the line (or on
    both)."""
    (ax, ay), (bx, by) = run.points[0], run.points[-1]
    length = _length(run)
    if length <= 0:
        return None
    bow = max(
        (abs((bx - ax) * (ay - y) - (ax - x) * (by - ay)) / length for x, y in run.points[1:-1]),
        default=0.0,
    )
    got = _local(lot, run.points[0], run.points[-1], reach_ft=bow + OFF_LINE_FT)
    return (got[0], bow) if got is not None else None


def _behind(local: Any, length: float, bow: float, s: float) -> tuple[float, float] | None:
    """The ends of the setback line of this front: where the ground between
    the front and ``s`` ft behind it reaches that line. Ground at the same
    depth on another arm of the lot is not behind this front."""
    from shapely.geometry import box

    umin, _, umax, _ = local.bounds
    near = bow + OFF_LINE_FT
    yard = local.intersection(box(umin - 1.0, -near, umax + 1.0, s))
    at_front = box(0.0, -near, length, near)
    parts = [g for g in getattr(yard, "geoms", [yard]) if g.area > 0]
    own = max(parts, key=lambda g: g.intersection(at_front).area, default=None)
    if own is None or own.intersection(at_front).area <= 0:
        return None
    line = own.intersection(box(umin - 1.0, s - 0.1, umax + 1.0, s))
    return (line.bounds[0], line.bounds[2]) if not line.is_empty else None


def rectangle_ft(lot: Any, run: Run, setback_ft: float, depth_ft: float) -> float:
    """The widest rectangle on ``run``'s setback line, ``depth_ft`` deep or to
    the lot's far edge if nearer; 0 where the line cannot be measured from."""
    got = _frame(lot, run)
    s = setback_ft + run.dedication_ft
    if got is None or s <= 0:
        return 0.0
    local, bow = got
    umin, _, umax, vmax = local.bounds
    deep = min(depth_ft, vmax - s)
    ends = _behind(local, _length(run), bow, s) if deep > 0 else None
    if ends is None:
        return 0.0
    stretches = _clear_stretches(local, umin - 1.0, umax + 1.0, s, s + deep)
    return max((b - a for a, b in stretches if b > ends[0] and a < ends[1]), default=0.0)


def _slant(tilts: Iterable[tuple[float, float]]) -> float:
    """The most the long side lines' slant can shorten a width taken along the
    front: the sine of the least tilt among them."""
    held = list(tilts)
    longest = max(length for length, _ in held)
    return min(math.sin(math.radians(t)) for length, t in held if length >= LONG_SHARE * longest)


def midpoints_ft(
    lot: Any, edges: Sequence[Any], run: Run, own: frozenset[int]
) -> tuple[float, float]:
    """``(width, slant)``: the narrowest distance across the lot, square to its
    long side lines, between the midpoints of a left and a right side line with
    ``run`` as the front; and the slant used. Zero where no pair faces."""
    if _frame(lot, run) is None:
        return 0.0, 0.0
    (ax, ay), (bx, by) = run.points[0], run.points[-1]
    length = _length(run)
    ux, uy = (bx - ax) / length, (by - ay) / length
    ccw = sum(e.x1 * e.y2 - e.x2 * e.y1 for e in edges) > 0
    left: list[float] = []
    right: list[float] = []
    tilts: list[tuple[float, float]] = []
    for i, e in enumerate(edges):
        dx, dy = e.x2 - e.x1, e.y2 - e.y1
        long = math.hypot(dx, dy)
        if i in own or long <= 1e-6:
            continue
        along, off = (dx * ux + dy * uy) / long, (dy * ux - dx * uy) / long
        tilt = math.degrees(math.atan2(abs(off), abs(along)))
        if tilt <= SIDE_TILT_DEG:
            continue
        # The way into the lot from this line: a left line faces along the
        # front, a right one back along it.
        inward = (-dy * ux + dx * uy) * (1 if ccw else -1)
        middle = ((e.x1 + e.x2) / 2 - ax) * ux + ((e.y1 + e.y2) / 2 - ay) * uy
        (left if inward > 0 else right).append(middle)
        tilts.append((long, tilt))
    gaps = [b - a for a in left for b in right if b > a]
    if not gaps:
        return 0.0, 0.0
    slant = _slant(tilts)
    return min(gaps) * slant, slant


def least_widths(
    layer_id: str | None,
    zone: str | None,
    lot: Any,
    edges: Sequence[Any] | None,
    setbacks_ft: Sequence[float],
    observed: Mapping[str, bool],
    unmeasured: Collection[str] = ROWS,
) -> dict[str, float]:
    """The narrowest width of each ``unmeasured`` width row of the place over
    every street line taken as the front; empty where the place is not one read so, the lot
    may be a flag lot measured another way, or the lot or its lines are not
    held."""
    place = places().get(layer_id or "")
    measure = place.of(zone) if place is not None and zone is not None else None
    if place is None or measure is None or lot is None or not edges:
        return {}
    rows = {row: kind for row, kind in measure.rows.items() if row in unmeasured}
    if not rows or lot.is_empty or not lot.is_valid:
        return {}
    if any(observed.get(f) is not False for f in place.not_flag_lot):
        return {}
    tried = fronts(edges)
    if not tried:
        return {}

    def width(kind: str, run: Run, own: frozenset[int]) -> float:
        if kind == "rectangle":
            depth = PLACES[str(layer_id)].depth_ft
            return min((rectangle_ft(lot, run, s, depth) for s in setbacks_ft), default=0.0)
        across, slant = midpoints_ft(lot, edges, run, own)
        return across if kind == "midpoints" else _length(run) * slant

    return {row: min(width(kind, *f) for f in tried) for row, kind in rows.items()}


def raised(
    bounds: tuple[float, float] | None, least: float | None
) -> tuple[float, float] | None:
    """``bounds`` with its least raised to ``least``; a floor alone says
    nothing about the most, so it can only pass a lot."""
    if least is None:
        return bounds
    if bounds is None:
        return least, math.inf
    return max(bounds[0], least), max(bounds[1], least)


__all__ = [
    "CONFIG",
    "Measure",
    "Place",
    "fronts",
    "least_widths",
    "midpoints_ft",
    "places",
    "raised",
    "rectangle_ft",
]
