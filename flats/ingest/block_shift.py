"""How far the county's lot map of a block is off, from how its houses sit on it (FOLLOWUPS 662).

A block whose lot lines are drawn 5 or 15 ft off puts every house over the same side of its
own lot. So every house near a lot is moved in 2 ft steps, up to 18 ft each way, and at each
step the part of it outside its own lot is added up. The step where the houses fit best says
how far the lines are off: the houses move one way, the true line lies the **opposite** way.

It is measured on building outlines, which are themselves a map. In N Portland the fences and
drives on the photos follow the moved line; elsewhere most readings of 4 to 6 ft turned out to
be the outlines lying off the roofs, with the fences right on the county's line. So a reading
proves nothing about one lot until a person has looked: :mod:`flats.ingest.map_shift` holds a
new GREEN in a block that reads as shifted until then. A shift over 18 ft, a turned block and
a block of fewer than 12 houses are not found.

Pure geometry; ``scripts/flats_map_shift.py`` reads the files.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

#: The moves tried, in feet: 2 ft steps, 18 ft each way.
_S = np.arange(-18, 18.1, 2)
MOVES = np.array([(x, y) for x in _S for y in _S])
_STILL = int(np.flatnonzero((MOVES == 0).all(1))[0])
#: A dwelling or a big garage; a shed or a warehouse says nothing about its lot's lines.
HOUSE_SQFT = (450.0, 6000.0)
LOT_SQFT = (1200.0, 60000.0)
#: A lot holding this share of an outline may be its own lot.
OWN_SHARE = 0.15
#: A house is asked to stand this far inside its lot as well, at a quarter of the weight.
INSIDE_FT = 3.0
CAPS_SQFT = (200.0, 250.0)
BLOCK_FT, AROUND_FT = 350.0, 300.0
ENOUGH = 12
FEWEST = 6


@dataclass(frozen=True)
class Shift:
    """The best fit of one lot's block. ``x``/``y``: how the HOUSES must move to stand on their lots."""

    houses: int
    x: float
    y: float
    spread: float
    sqft_before: float
    sqft_after: float
    over_before: float
    over_after: float

    @property
    def feet(self) -> float:
        return math.hypot(self.x, self.y)

    @property
    def reads(self) -> bool:
        """The houses fit clearly better 4 ft or more away."""
        return (
            self.feet >= 4 and self.sqft_before - self.sqft_after >= 8 and self.sqft_after <= 0.7 * self.sqft_before
            and self.over_before - self.over_after >= 0.08
        )

    @property
    def proven(self) -> bool:
        """... in 12 houses or more, about 4 of them a foot over the line, and any half of them says the same."""
        return (
            self.reads and self.houses >= ENOUGH and self.over_before * self.houses >= 3.6 and self.over_before >= 0.15
            and self.sqft_before - self.sqft_after >= 15 and self.sqft_after <= 0.5 * self.sqft_before and self.spread <= 4.5
        )


def _outside(houses: Any, lots: Any, pair_h: Any, pair_l: Any, inset: float) -> Any:
    """Each house (row) at each move (column): the area outside the lot that holds it best."""
    import shapely

    area = shapely.area(houses)
    ground = shapely.buffer(lots, -inset, join_style="mitre") if inset else lots
    out = np.zeros((len(pair_h), len(MOVES)), np.float32)
    # A house deep inside a big lot stays inside at every move.
    deep = shapely.covers(shapely.buffer(lots, -26 - inset)[pair_l], houses[pair_h])
    for s in range(0, len(pair_h), 400):
        q = np.arange(s, min(s + 400, len(pair_h)))
        q = q[~deep[q]]
        if not len(q):
            continue
        h, g = houses[pair_h[q]], ground[pair_l[q]]
        shapely.prepare(g)
        for n, move in enumerate(MOVES):
            at = shapely.transform(h, lambda c, m=move: c + m)
            out[q, n] = area[pair_h[q]] - shapely.area(shapely.intersection(at, g))
    order = np.argsort(pair_h, kind="stable")
    first = np.searchsorted(pair_h[order], np.arange(len(houses)))
    return np.minimum.reduceat(out[order], first, axis=0)


def _blocks(lots: Any) -> Any:
    """A number per lot, the same for lots that touch each other in a chain: the block between streets."""
    from shapely.strtree import STRtree

    a, b = STRtree(lots).query(lots, predicate="dwithin", distance=1.0)
    comp = np.arange(len(lots))
    while True:
        low = comp.copy()
        np.minimum.at(low, a, comp[b])
        low = low[low]
        if (low == comp).all():
            return comp
        comp = low


def _fit(bare: Any, inside: Any, side: Any) -> Shift:
    """The middle of every move within 10% of the best, and how far 40 random halves of the houses stray from it."""
    cost = np.minimum(bare, CAPS_SQFT[0]) + 0.25 * np.minimum(inside, CAPS_SQFT[1])
    n = len(cost)
    total = cost.sum(0)
    base, best = float(total[_STILL]), float(total.min())
    at = MOVES[total <= best + max(0.1 * (base - best), 4 * n)].mean(0)
    halves, rng = [], np.random.default_rng(5)  # the same answer whatever else is measured
    for _ in range(40):
        z = cost[rng.choice(n, max(n // 2, 1), replace=False)].sum(0)
        halves.append(MOVES[z <= z.min() + max(0.1 * (z[_STILL] - z.min()), 2 * n)].mean(0))
    sx, sy = np.percentile(np.abs(np.array(halves) - at), 90, axis=0)
    near = int(np.argmin(np.abs(MOVES - at).sum(1)))

    def over(step: int) -> float:  # over the line by about a foot along one side
        return float((bare[:, step] > 12 + side).mean())

    x, y = float(at[0]), float(at[1])
    spread = (abs(x) * sx + abs(y) * sy) / max(math.hypot(x, y), 0.1)
    return Shift(n, round(x, 1), round(y, 1), round(float(spread), 1), round(base / n), round(best / n), round(over(_STILL), 2), round(over(near), 2))


def measure(asked: Sequence[str], lots: Mapping[str, Any], outlines: Sequence[Any]) -> dict[str, Shift | None]:
    """The shift of the block of each ``asked`` lot; ``None`` where too few houses stand near it.
    ``lots`` and ``outlines`` hold everything within about 450 ft of the asked lots."""
    import shapely
    from shapely.strtree import STRtree

    names = list(lots)
    ground = np.array([lots[t] for t in names])
    prints = np.array(outlines, dtype=object)
    size = shapely.area(prints) if len(prints) else np.array([])
    prints = prints[(size >= HOUSE_SQFT[0]) & (size <= HOUSE_SQFT[1])] if len(prints) else prints
    if not len(prints):
        return dict.fromkeys(asked)
    h, g = STRtree(ground).query(prints, predicate="intersects")
    share = shapely.area(shapely.intersection(prints[h], ground[g])) / shapely.area(prints[h])
    lot_sqft = shapely.area(ground)[g]
    own = (share >= OWN_SHARE) & (lot_sqft > LOT_SQFT[0]) & (lot_sqft < LOT_SQFT[1])
    h, g = h[own], g[own]
    if not len(h):
        return dict.fromkeys(asked)
    kept, h = np.unique(h, return_inverse=True)
    prints = prints[kept]
    bare, inside = _outside(prints, ground, h, g, 0.0), _outside(prints, ground, h, g, INSIDE_FT)
    side, middle = np.sqrt(shapely.area(prints)), shapely.centroid(prints)
    comp = _blocks(ground)
    of_house = np.full(len(prints), -1)
    q, on = STRtree(ground).query(middle, predicate="within")
    of_house[q] = comp[on]
    tree, at = STRtree(middle), {t: n for n, t in enumerate(names)}
    out: dict[str, Shift | None] = {}
    for t in asked:
        p = shapely.centroid(ground[at[t]])
        near = tree.query(p, predicate="dwithin", distance=BLOCK_FT)
        far = shapely.distance(middle[near], p)
        block, around = near[of_house[near] == comp[at[t]]], near[far <= AROUND_FT]
        use = block if len(block) >= ENOUGH or len(around) < ENOUGH and len(block) >= FEWEST else around
        out[t] = _fit(bare[use], inside[use], side[use]) if len(use) >= FEWEST else None
    return out


def still_over(lot: Any, outlines: Sequence[Any], shift: Shift) -> float:
    """How far, in feet, a neighbour's building reaches over the line of ``lot`` once the shift is taken out."""
    import shapely

    deepest = 0.0
    for b in outlines:
        moved = shapely.transform(b, lambda c: c + (shift.x, shift.y))
        on = shapely.intersection(moved, lot)
        if on.is_empty or on.area < 1 or on.area >= 0.5 * b.area:
            continue
        points = shapely.points(shapely.get_coordinates(shapely.segmentize(on, 1.0)))
        deepest = max(deepest, float(shapely.distance(points, lot.boundary).max()))
    return round(deepest, 1)
