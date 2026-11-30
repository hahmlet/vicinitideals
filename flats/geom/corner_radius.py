"""The corner a street intersection's curb return takes off a corner lot
(mil-wl-read, 2026-11-29).

Milwaukie dedicates right-of-way "at the corners of street Intersections to
accommodate the required turning radii" (MMC 19.708.1.D.3), and its Public
Works Standards print the curb return those radii are (PWS 5.0051: 35 ft at
transit routes and where arterials meet, 25 ft elsewhere). The straight strip
each street line gives up is :func:`flats.ingest.quadfit.dedicated`'s; this
is the rounded corner beyond it, cut from the dedicated corner so the two are
never counted twice. ``flats/config/corner_radius.yaml`` holds the printed
figures and says how a corner is answered.

The property line round the corner is an arc concentric with the curb
return, the width behind the curb (sidewalk, planter, the 6 inch gap) inside
it: radius ``R - d``. The arc is drawn at the dedicated lines with the
narrowest printed ``d``. That pair never passes a building the code would
not: for a fixed property line a narrower ``d`` is a larger arc, which
cuts deeper; and the lot's buildable ground (its street yards off two lines
and the arc) only shrinks as the lines move into the lot, so a street the
City Engineer narrows (a line nearer the street, its own wider or narrower
``d``) leaves at least the ground this leaves.

:func:`fillets` gives each corner's dedicated ground beyond the arc
(:attr:`Fillet.ground`) and the street yard measured from the arc
(:meth:`Fillet.barred`): a building that keeps its yard from both straight
lines still stands too near the arc where the arc's radius is over the yard.
Measured, not a fit input: :func:`flats.ingest.quadfit.corner_radius_checked`
holds a GREEN whose drawing stands on either.
"""

from __future__ import annotations

import functools
import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.base import BaseGeometry

from flats.geom import sight_triangle as sight
from flats.geom.edges import Edge, EdgeClass, LotEdges

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "corner_radius.yaml"

#: How far the wedge's far corners stand out from the arc's centre, in radii:
#: enough to hold the whole sector at the sharpest corner
#: :func:`flats.geom.sight_triangle.corners` finds (40 degrees, a 140 degree
#: sector, 1 / cos 70 = 2.92).
_WEDGE_REACH = 4.0
#: Segments per quarter circle on the drawn arcs.
_QUAD_SEGS = 32


@dataclass(frozen=True)
class Rule:
    """One jurisdiction's corner dedication (``corner_radius.yaml``)."""

    curb_radius_ft: float
    curb_radius_large_ft: float
    small_radius_row_at_most_ft: float
    behind_curb_min_ft: float
    property_gap_ft: float
    behind_curb_unread_zones: frozenset[str]
    cite: str

    def curb_radius(self, needs: tuple[float | None, float | None]) -> float:
        """The curb return at a corner of streets reaching ``needs`` from
        their centre lines (half the full-width right-of-way; None unread):
        the large return where either is unread or wider than a collector."""
        half = self.small_radius_row_at_most_ft / 2
        if any(n is None or n > half for n in needs):
            return self.curb_radius_large_ft
        return self.curb_radius_ft

    def behind_curb(self, zone: str | None) -> float:
        """The width from the curb face to the property line: the narrowest
        printed, or none where the zone's section is unread."""
        if zone is None or zone in self.behind_curb_unread_zones:
            return 0.0
        return self.behind_curb_min_ft + self.property_gap_ft


@functools.lru_cache(maxsize=1)
def _config() -> dict[str, Any]:
    with CONFIG_PATH.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def rule_for(layer_id: str | None) -> Rule | None:
    """The corner dedication the lot's layer states, or None."""
    entry = (_config().get("jurisdictions") or {}).get(layer_id or "")
    if not entry:
        return None

    def v(key: str) -> float:
        return float(entry[key]["value"])

    return Rule(
        curb_radius_ft=v("curb_radius_ft"),
        curb_radius_large_ft=v("curb_radius_large_ft"),
        small_radius_row_at_most_ft=v("small_radius_row_at_most_ft"),
        behind_curb_min_ft=v("behind_curb_min_ft"),
        property_gap_ft=v("property_gap_in") / 12.0,
        behind_curb_unread_zones=frozenset(entry.get("behind_curb_unread_zones") or ()),
        cite=str(entry["dedication"]["cite"]),
    )


@dataclass(frozen=True)
class Fillet:
    """One corner's arc: its centre, radius, tangent points on the two
    dedicated lines, and the dedicated corner beyond it."""

    cx: float
    cy: float
    radius_ft: float
    curb_radius_ft: float
    ta: tuple[float, float]
    tb: tuple[float, float]
    ground: BaseGeometry

    def barred(self, yard_ft: float) -> BaseGeometry:
        """Where a building may not stand: the dedicated corner and the
        street yard measured from the arc (the ring ``yard_ft`` deep inside
        it, over the arc's span)."""
        k = _WEDGE_REACH
        wedge = Polygon([
            (self.cx, self.cy),
            (self.cx + (self.ta[0] - self.cx) * k, self.cy + (self.ta[1] - self.cy) * k),
            (self.cx + (self.tb[0] - self.cx) * k, self.cy + (self.tb[1] - self.cy) * k),
        ])
        centre = Point(self.cx, self.cy)
        band = wedge.intersection(centre.buffer(self.radius_ft, quad_segs=_QUAD_SEGS))
        inner = self.radius_ft - max(yard_ft, 0.0)
        if inner > 0:
            band = band.difference(centre.buffer(inner, quad_segs=_QUAD_SEGS))
        return band.union(self.ground)


def _edge_of(line: sight.StreetLine, edges: LotEdges) -> Edge | None:
    """The street edge a corner's line was read off (the nearest to a point
    a foot along it from the corner)."""
    probe = Point(line.px + line.ux, line.py + line.uy)
    best: tuple[float, Edge] | None = None
    for e in edges.edges:
        if e.alley or e.cls not in (EdgeClass.front, EdgeClass.street_side):
            continue
        d = LineString([(e.x1, e.y1), (e.x2, e.y2)]).distance(probe)
        if best is None or d < best[0]:
            best = (d, e)
    return None if best is None else best[1]


def _meet(
    pa: tuple[float, float], ua: tuple[float, float], pb: tuple[float, float], ub: tuple[float, float]
) -> tuple[float, float]:
    den = ua[0] * ub[1] - ua[1] * ub[0]
    if abs(den) < 1e-9:
        return pa
    t = ((pb[0] - pa[0]) * ub[1] - (pb[1] - pa[1]) * ub[0]) / den
    return pa[0] + ua[0] * t, pa[1] + ua[1] * t


def fillet(
    c: sight.Corner, curb_radius_ft: float, behind_ft: float, ded_a: float = 0.0, ded_b: float = 0.0
) -> Fillet | None:
    """The arc at corner ``c``, each line first moved ``ded_a`` / ``ded_b``
    ft into the lot (its strip), or None where the curb return leaves none."""
    r = curb_radius_ft - behind_ft
    if r <= 0:
        return None
    a, b = c.a, c.b
    pa = (a.px + a.nx * ded_a, a.py + a.ny * ded_a)
    pb = (b.px + b.nx * ded_b, b.py + b.ny * ded_b)
    ax, ay = _meet(pa, (a.ux, a.uy), pb, (b.ux, b.uy))
    theta = math.acos(max(-1.0, min(1.0, a.ux * b.ux + a.uy * b.uy)))
    half = theta / 2
    if half <= 1e-6:
        return None
    bx, by = a.ux + b.ux, a.uy + b.uy
    n = math.hypot(bx, by) or 1.0
    reach = r / math.sin(half)
    cx, cy = ax + bx / n * reach, ay + by / n * reach
    t = r / math.tan(half)
    ta = (ax + a.ux * t, ay + a.uy * t)
    tb = (ax + b.ux * t, ay + b.uy * t)
    ground = Polygon([(ax, ay), ta, tb]).difference(Point(cx, cy).buffer(r, quad_segs=_QUAD_SEGS))
    return Fillet(cx, cy, r, curb_radius_ft, ta, tb, ground)


def fillets(
    lot: BaseGeometry,
    edges: LotEdges | None,
    rule: Rule,
    need_of: Callable[[Edge], float | None],
    zone: str | None,
) -> tuple[Fillet, ...]:
    """Every street corner's arc on the lot. ``edges`` carry the strips
    already (:attr:`Edge.dedication_ft`); ``need_of`` is each line's distance
    from its centre line (None unread). A corner whose line no street edge
    answers takes the large return and no strip."""
    out: list[Fillet] = []
    behind = rule.behind_curb(zone)
    for c in sight.corners(lot, edges):
        ea, eb = _edge_of(c.a, edges), _edge_of(c.b, edges)
        needs = (
            None if ea is None or ea.road_private else need_of(ea),
            None if eb is None or eb.road_private else need_of(eb),
        )
        radius = rule.curb_radius(needs)
        f = fillet(
            c,
            radius,
            behind,
            ea.dedication_ft if ea is not None else 0.0,
            eb.dedication_ft if eb is not None else 0.0,
        )
        if f is not None:
            out.append(f)
    return tuple(out)
