"""Vehicle area over half of a deep rear setback, read on the plan drawn
(FOLLOWUPS 562).

Portland's Eastern Pattern Area takes a rear setback of a quarter of the
site's depth, and "No more than 50 percent of the Eastern Pattern Area rear
setback can be vehicle area" (PCC 33.120.220.B.2.a,
``portland/33.120/33.120.220.txt#L26-L27``; West Portland's Subdistrict C the
same, ``portland/33.595/33.595.270.txt#L7-L9``). Vehicle area is stalls, aisle
and drive, by area and any shape (rulings.yaml
``2026-11-04-pdx-epa-rear-parking-half-area``). The paper charges the court the
lot needs, four stalls; the court DRAWN runs the width of the room it was
found in, and in the rel36 read 29 GREENs drew over half.

So the drawn court is measured, and one over the share is cut to the stalls
the lot is charged for, on the side its drive meets it: four are enough
(rulings.yaml ``2026-09-18-four-stalls-enough``), and the ground given back is open yard. A
plan still over is stood elsewhere (:func:`flats.ingest.quadfit.
rear_half_placed`), and one over everywhere is YELLOW.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Mapping
from typing import Any

import shapely
from shapely import affinity
from shapely.geometry import Polygon

from flats.fit import kept_plan
from flats.geom.edges import EdgeClass
from flats.geom.envelope import _farthest_rear_edges

FLAG = "PARKING-REAR-YARD-SHARE"
CITE = "or/multnomah/portland/33.120/33.120.220.txt#L25-L33"
CITE_C = "or/multnomah/portland/33.595/33.595.270.txt#L3-L9"
#: Rings are stored to a tenth of a foot, so a share is good to about this.
TOL_PCT = 0.05
#: How far a drive or lane may stand off the court it feeds, feet.
MEET_FT = 1.0

Line = tuple[float, float, float, float]


def share_cap(s: Any) -> float | None:
    """The share of the rear setback the plan's place lets vehicles take, in
    percent, or None. Portland's alone: Wood Village's is ruled on depth
    (``wood-village.yaml``) and charged by the paper."""
    if getattr(s.lot, "jurisdiction", None) != "portland":
        return None
    cap = s.rules.get("parking_rear_yard_max_pct")
    return None if cap is None else float(cap)


def rear_lines(edges: Any) -> list[Line]:
    """The far rear line the setback is taken from
    (:func:`flats.geom.envelope._farthest_rear_edges`); where the outline names
    none, the imaginary one, or on a lot with one street the line farthest from
    it. None on a lot with a street at each end, which has no rear line."""
    far = _farthest_rear_edges(edges)
    if far:
        return [(e.x1, e.y1, e.x2, e.y2) for i, e in enumerate(edges.edges) if i in far]
    if edges.rear_lines:
        return [tuple(line) for line in edges.rear_lines]
    fronts = [e for e in edges.edges if e.cls is EdgeClass.front]
    if len(fronts) != 1:
        return []
    front = shapely.LineString([(fronts[0].x1, fronts[0].y1), (fronts[0].x2, fronts[0].y2)])
    sides = [e for e in edges.edges if e.cls is EdgeClass.side]
    if not sides:
        return []
    last = max(sides, key=lambda e: front.distance(shapely.Point((e.x1 + e.x2) / 2, (e.y1 + e.y2) / 2)))
    return [(last.x1, last.y1, last.x2, last.y2)]


def _depth_ft(s: Any, lines: list[Line]) -> float | None:
    """How deep the rear setback is: the zone's figure where the lot's depth
    was read, else a quarter of the farthest the lot reaches from its street."""
    got = s.rules.get("setback_rear_ft")
    if isinstance(got, (int, float)) and s.lot.facts.lot_depth_ft is not None:
        return float(got)
    streets = [
        shapely.LineString([(e.x1, e.y1), (e.x2, e.y2)]) for e in s.lot.edges.edges if e.cls is EdgeClass.front
    ]
    if not streets:
        return None
    front = shapely.union_all(streets)
    return 0.25 * max(front.distance(shapely.Point(p)) for p in shapely.get_coordinates(s.lot.lot_geom))


def yard(s: Any) -> Any | None:
    """The rear setback's ground, or None where the lot has no rear line."""
    lot, edges = s.lot.lot_geom, s.lot.edges
    if lot is None or lot.is_empty or edges is None:
        return None
    lines = rear_lines(edges)
    deep = _depth_ft(s, lines) if lines else None
    if not deep:
        return None
    strips = []
    at = lot.representative_point()
    for x1, y1, x2, y2 in lines:
        length = math.hypot(x2 - x1, y2 - y1)
        if length < kept_plan.LINE_MIN_FT:
            continue
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        nx, ny = -uy, ux
        if (at.x - x1) * nx + (at.y - y1) * ny < 0:
            nx, ny = -nx, -ny
        # The line run on past its ends: the setback is the width of the lot.
        ax, ay = x1 - ux * kept_plan.REACH_FT, y1 - uy * kept_plan.REACH_FT
        bx, by = x2 + ux * kept_plan.REACH_FT, y2 + uy * kept_plan.REACH_FT
        strips.append(Polygon([(ax, ay), (bx, by), (bx + nx * deep, by + ny * deep), (ax + nx * deep, ay + ny * deep)]))
    ground = lot.intersection(shapely.union_all(strips)) if strips else Polygon()
    return None if ground.is_empty else ground


def _ways(drawing: Mapping[str, Any]) -> list[Any]:
    """The lane and the drives ``drawing`` paves."""
    route = drawing.get("strip_route") or {}
    rings = [drawing.get("lane"), drawing.get("drive")]
    if route.get("drive") and route.get("building") == drawing.get("building"):
        rings.append(route["drive"])
    return [g for ring in rings if (g := kept_plan.polygon(ring)) is not None and not g.is_empty]


def taken_pct(ground: Any, drawing: Mapping[str, Any]) -> float:
    """The share of ``ground`` that ``drawing``'s court, lane and drive take."""
    parts = [g for g in (kept_plan.polygon(drawing.get("court")), *_ways(drawing)) if g is not None]
    return 100.0 * shapely.union_all(parts).intersection(ground).area / ground.area if parts else 0.0


def trimmed(s: Any, drawing: Mapping[str, Any], ground: Any) -> dict[str, Any] | None:
    """``drawing`` with its court cut across to the stalls the lot is charged,
    where every lane and drive that met it still does: of the ways to stand the
    row, the one that takes least of ``ground``. None where the court has
    nothing to give (or its shape is not one the row can be read in)."""
    from flats.ingest.quadfit import _kept_rows

    if drawing.get("court_shape") == "L":
        return None
    got = _kept_rows(dataclasses.replace(s, drawing=drawing))
    if got is None:
        return None
    plan, rows, band = got
    if band:
        from flats.ingest.quadfit import _drawn_row_ft

        rows = tuple(kept_plan.row_spots(plan, rows, _drawn_row_ft(s)))
    x0, y0, x1, y1 = plan.court_up.bounds
    fed = [way for way in _ways(drawing) if way.distance(plan.court) <= MEET_FT]
    best: tuple[float, dict[str, Any]] | None = None
    for row in rows:
        left, _, right, _ = affinity.rotate(row, plan.turn_deg, origin=(0.0, 0.0)).bounds
        if right - left >= x1 - x0 - 0.1:
            continue
        court = plan.world(shapely.box(left, y0, right, y1))
        if any(way.boundary.intersection(court.buffer(MEET_FT)).length + 0.2
               < way.boundary.intersection(plan.court.buffer(MEET_FT)).length for way in fed):
            continue
        ring = [[round(x, 1), round(y, 1)] for x, y in court.exterior.coords]
        cut = {**drawing, "court": ring}
        share = taken_pct(ground, cut)
        if best is None or share < best[0]:
            best = share, cut
    return None if best is None else best[1]


def within(s: Any, drawing: Mapping[str, Any] | None) -> tuple[float, dict[str, Any] | None] | None:
    """``(share, drawing)``: the share of the rear setback the plan takes at
    the least, and the drawing that takes it (None: the one given). None where
    the place caps none, the lot has no rear line, or no plan is drawn."""
    cap = share_cap(s)
    if cap is None or not drawing or not drawing.get("fits") or not drawing.get("court"):
        return None
    ground = yard(s)
    if ground is None:
        return None
    share = taken_pct(ground, drawing)
    if share <= cap + TOL_PCT:
        return share, None
    cut = trimmed(s, drawing, ground)
    return (share, None) if cut is None else (taken_pct(ground, cut), cut)


def clear(s: Any, drawing: Mapping[str, Any] | None) -> bool:
    """Whether the plan drawn as ``drawing`` can keep to the share."""
    got = within(s, drawing)
    return got is None or got[0] <= float(share_cap(s) or 0.0) + TOL_PCT


def checked(s: Any, usable: Any) -> Any:
    """``s`` with its court cut to its share where it was drawn over, or held
    YELLOW where no cut keeps to it. ``usable(s)``: whether a car still gets in
    and out of the court cut; one it does not is not cut."""
    from flats.ingest.plan_hold import held
    from flats.score.screen import CLOSER_LOOK_REAR_YARD_SHARE

    got = within(s, s.drawing)
    if got is None:
        return s
    share, cut = got
    cap = float(share_cap(s) or 0.0)
    if cut is None and share <= cap + TOL_PCT:
        return s
    if cut is not None and share <= cap + TOL_PCT:
        at = dataclasses.replace(s, drawing=cut)
        if usable(at):
            return at
        share = taken_pct(yard(s), s.drawing)
    where = CITE_C if s.lot.observed.get("pdx_wp_subdistrict_c") is True else CITE
    return held(
        s, FLAG, CLOSER_LOOK_REAR_YARD_SHARE,
        f"the drawn parking and drive take {share:.1f} percent of the rear setback, against {cap:g} ({where})",
    )


__all__ = ["FLAG", "checked", "clear", "rear_lines", "share_cap", "taken_pct", "trimmed", "within", "yard"]
