"""A street's FULL right-of-way width beside a lot line (FOLLOWUPS 239).

Gladstone sizes its corner clear-vision area by the street's right-of-way
width: "80'" -> 20 ft along each lot line, "60'" -> 30 ft, "50' or less" ->
40 ft (GMC 17.54.020(1), data/flats/books/sight-manuals/gladstone/
gmc-17.54-clear-vision.txt#L30-L39). Until this module every Gladstone corner
was held at the 40 ft leg, since nothing measured the full width.

Two readings exist, and each can read a street too WIDE (which would draw a
smaller triangle -- the false-GREEN side):

* twice the lot line's half-width to the mapped centre line
  (:attr:`flats.geom.edges.Edge.half_width_ft`,
  :func:`flats.geom.dedication.half_width_ft`): too wide wherever the centre
  line is drawn off-centre away from the lot;
* the gap across the street to the first private lot of the taxlot fabric
  (:func:`line_gap`, the county's own lot lines: the gap between them IS the
  right-of-way): too wide where nothing private stands across (a river, a
  rail line, the far side of an intersection).

The width taken is the LESSER of the two (:func:`full_width_ft`), and None
-- unmeasured, the largest leg -- where either is missing. Coordinator call
2026-12-05 (rulings.yaml 2026-12-05-gladstone-sight-row-width), after a
read-only spot check of 40 Gladstone corner lots on the rel14 splice: the
fabric gaps read the platted widths to the foot (50.0, 60.0, 80.0) along
every ray where a lot stands across, while the doubled half-width strayed
by up to 11 ft either way (a 50 ft street read 60.8; a 60 ft street 57.1).
The lesser keeps every false-wide half-width out at the cost of some
true-wide streets read narrower: the conservative side.

The width is read only for the layers in :data:`LAYERS` (the bridge's
:func:`flats.ingest.quadfit.with_row_gaps`), and only on street lines at
least :data:`MIN_EDGE_FT` long.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

#: Layers whose street lines get a measured gap across the street: those
#: whose clear-vision corner rule turns on the right-of-way width
#: (``row_width_legs_ft``). A test holds every such rule's layer to the list.
LAYERS: tuple[str, ...] = ("or/clackamas/gladstone",)

#: s4's street class letter (:data:`flats.geom.corridor.STREET_CLASS`).
STREET_CLASS = "F"
#: Where along a street line a ray is cast: s4's ``ALLEY_SAMPLES``
#: (`Lot Analysis/quadfit/s4_edges.py`), the same five points its
#: across-the-street reading uses.
SAMPLES: tuple[float, ...] = (0.1, 0.3, 0.5, 0.7, 0.9)
#: How far out a ray looks for the lot across: s4's
#: ``STREET_ACROSS_RAY_FT``, past any right-of-way in the region.
RAY_FT = 150.0
#: A lot entered nearer than this is no street's width (s4's
#: ``STREET_ACROSS_MIN_FT``): an overlap, a tract strip, a drive drawn as a
#: street. It leaves the whole line unmeasured, never read as a gap.
NEAR_FT = 15.0
#: How far inside the lot the point lies that says which polygons are the
#: lot itself (or stacked on it) and are looked through.
SELF_FT = 2.0
#: Rays that must find a lot across for the line to be read: a majority of
#: :data:`SAMPLES`. A ray that finds none reads wider than any that did, so
#: leaving it out never lowers the line's reading.
MIN_READ = len(SAMPLES) // 2 + 1
#: A street line shorter than this (a rounded corner's chord) is not read.
MIN_EDGE_FT = 15.0


def applies(layer_id: str | None) -> bool:
    """Whether the lots of ``layer_id`` get a measured gap."""
    return bool(layer_id) and any(layer_id == s or layer_id.startswith(f"{s}/") for s in LAYERS)


def _outward(x1: float, y1: float, x2: float, y2: float, lot: Any) -> tuple[float, float] | None:
    """The unit normal of the line pointing OFF ``lot``; None where the
    lot's shape does not tell (neither side within a probe's reach)."""
    from shapely.geometry import Point

    n = math.hypot(x2 - x1, y2 - y1)
    if n == 0:
        return None
    nx, ny = -(y2 - y1) / n, (x2 - x1) / n
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    left = lot.contains(Point(mx + nx * 0.5, my + ny * 0.5))
    right = lot.contains(Point(mx - nx * 0.5, my - ny * 0.5))
    if left == right:
        return None
    return (-nx, -ny) if left else (nx, ny)


def line_gap(edge: Sequence[Any], lot: Any, tree: Any, polys: Sequence[Any]) -> float | None:
    """The gap across the street from one street lot line: the smallest
    distance, over the :data:`SAMPLES` rays square to the line and out of
    the lot, to the first polygon of ``polys`` (the PRIVATE lots of the
    taxlot fabric, indexed by ``tree``) a ray enters, other than the lot
    itself or anything stacked on it.

    None -- unmeasured -- where the line is shorter than
    :data:`MIN_EDGE_FT`, the lot's shape does not tell which side is off it,
    any ray enters a lot nearer than :data:`NEAR_FT`, or fewer than
    :data:`MIN_READ` rays find a lot within :data:`RAY_FT`."""
    from shapely.geometry import LineString, Point

    x1, y1, x2, y2 = (float(v) for v in edge[:4])
    if math.hypot(x2 - x1, y2 - y1) < MIN_EDGE_FT or lot is None or lot.is_empty:
        return None
    out = _outward(x1, y1, x2, y2, lot)
    if out is None:
        return None
    ox, oy = out
    read: list[float] = []
    for f in SAMPLES:
        px, py = x1 + (x2 - x1) * f, y1 + (y2 - y1) * f
        origin = Point(px, py)
        inside = Point(px - ox * SELF_FT, py - oy * SELF_FT)
        ray = LineString([(px, py), (px + ox * RAY_FT, py + oy * RAY_FT)])
        best: float | None = None
        for i in tree.query(ray, predicate="intersects"):
            poly = polys[int(i)]
            if poly.contains(inside):
                continue
            hit = ray.intersection(poly)
            if hit.is_empty:
                continue
            d = float(origin.distance(hit))
            best = d if best is None else min(best, d)
        if best is None:
            continue
        if best < NEAR_FT:
            return None
        read.append(best)
    return min(read) if len(read) >= MIN_READ else None


def gaps(edges: Sequence[Sequence[Any]], lot: Any, tree: Any, polys: Sequence[Any]) -> list[list[Any]]:
    """Every street line of one lot (s4 ``edges_json``) as ``[x1, y1, x2,
    y2, gap_ft or None]`` (:func:`line_gap`), coordinates rounded as
    :func:`flats.geom.dedication.measure` rounds them, so the bridge finds
    each line by :func:`flats.geom.dedication.key`."""
    out: list[list[Any]] = []
    for e in edges:
        if len(e) < 5 or e[4] != STREET_CLASS:
            continue
        g = line_gap(e, lot, tree, polys)
        out.append([*(round(float(v), 3) for v in e[:4]), None if g is None else round(g, 3)])
    return out


def full_width_ft(half_width_ft: float | None, gap_ft: float | None) -> float | None:
    """The right-of-way width a lot line reads (module docstring): the lesser
    of twice its half-width and its gap across the street; None where either
    is unmeasured, or the centre line runs on the lot's side of the line (a
    zero or negative half-width: a tax lot drawn over the road)."""
    if half_width_ft is None or gap_ft is None or half_width_ft <= 0 or gap_ft <= 0:
        return None
    return min(2.0 * float(half_width_ft), float(gap_ft))


def leg_ft(width_ft: float | None, table: Sequence[Sequence[float]]) -> float | None:
    """The leg a right-of-way ``width_ft`` takes under a printed table of
    ``(right-of-way, leg)`` rows (Gladstone's 80 -> 20, 60 -> 30, 50 or less
    -> 40), or None where the width is unmeasured.

    Coordinator defaults (rulings.yaml 2026-12-05-gladstone-sight-row-width):
    a printed width is a floor ("80'" means at least 80, so 79.5 is under it);
    a width between rows takes the next narrower row's (larger) leg; over the
    widest row, that row's leg; under every row (the "or less" row), the
    largest leg."""
    if width_ft is None or not table:
        return None
    rows = sorted(((float(w), float(leg)) for w, leg in table), reverse=True)
    for w, leg in rows:
        if width_ft >= w:
            return leg
    return max(leg for _, leg in rows)


__all__ = [
    "LAYERS",
    "MIN_EDGE_FT",
    "MIN_READ",
    "NEAR_FT",
    "RAY_FT",
    "SAMPLES",
    "applies",
    "full_width_ft",
    "gaps",
    "leg_ft",
    "line_gap",
]
