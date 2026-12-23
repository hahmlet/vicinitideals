"""Clear ground a code keeps beside the drawn building, measured against the
drawn plan after the fit (cards-live-wash 2026-12-10).

Two standards the fit knows nothing of, each held on the plan it kept:

* **The alley's fire corridor** (Hillsboro 12.50.130 J.1): beside an alley
  under 20 ft wide the building stands at least 10 ft from the alley's
  centreline. The centreline is half the alley's width off the lot line;
  where nothing measured the width it is taken at the line (the full
  10 ft), and an alley measured 20 ft or wider owes nothing.
  :func:`alley_centreline_checked`.
* **The entrance walkway** (Beaverton 60.05.20.7.A): a walkway 10 ft wide,
  internal to the site, along the building elevation with the primary
  entrance, kept off the parking by a curb. The pod's doors stand on one of
  its long walls, so a plan is clear where a 10 ft strip before either long
  wall lies on the lot and off the drawn lane and court.
  :func:`entrance_walkway_checked`.

Each holds a GREEN (on either reading) at YELLOW with its flag and reason,
never moves a lot toward GREEN and never makes one RED: another placement
may clear it, and what each turns on (the alley's real width, a public
sidewalk beside a building at the line) is not measured. A GREEN with no
fitting plan drawn is held: nothing showed it clear. The figures live in
``flats/config/plan_clearances.yaml``.
"""

from __future__ import annotations

import dataclasses
import functools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

CONFIG = Path(__file__).resolve().parents[1] / "config" / "plan_clearances.yaml"

#: The flags a held plan carries.
ALLEY_FLAG = "MEASURE-ALLEY-CENTRELINE"
WALKWAY_FLAG = "MEASURE-ENTRANCE-WALKWAY"
#: How far inside a clearance a drawn part may stand before it is in it,
#: feet: the drawing rounds its rings to 0.1 ft.
TOL_FT = 0.1
#: How much of a walkway strip may fall off the lot or on the lane or court
#: before it is not clear, square feet: slivers the rounding leaves.
SLIVER_SQFT = 2.0
#: How near a wall's length must come to the design's width to be a door
#: wall, feet.
WALL_TOL_FT = 1.0


@dataclass(frozen=True)
class AlleyPlace:
    """One place's alley-centreline setback, as printed."""

    zones: frozenset[str]
    from_centreline_ft: float
    below_width_ft: float
    quote: str


@dataclass(frozen=True)
class WalkwayPlace:
    """One place's entrance walkway, as printed."""

    zones: frozenset[str]
    width_ft: float
    quote: str


def _number(layer: str, body: Mapping[str, Any], key: str) -> float:
    value = body.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise ValueError(f"{layer}: {key} must be a positive number")
    return float(value)


def _quote(layer: str, body: Mapping[str, Any]) -> str:
    quote = body.get("quote")
    if not isinstance(quote, str) or "#L" not in quote:
        raise ValueError(f"{layer}: a quote into the stored code text")
    return quote


@functools.cache
def _raw(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def alley_places(path: Path = CONFIG) -> dict[str, AlleyPlace]:
    """Every place's alley-centreline setback, keyed by corpus layer id."""
    out = {}
    for layer, body in (_raw(path).get("alley_centreline") or {}).items():
        out[str(layer)] = AlleyPlace(
            zones=frozenset(str(z) for z in body.get("zones") or ()),
            from_centreline_ft=_number(layer, body, "from_centreline_ft"),
            below_width_ft=_number(layer, body, "below_width_ft"),
            quote=_quote(layer, body),
        )
    return out


def walkway_places(path: Path = CONFIG) -> dict[str, WalkwayPlace]:
    """Every place's entrance walkway, keyed by corpus layer id."""
    out = {}
    for layer, body in (_raw(path).get("entrance_walkway") or {}).items():
        out[str(layer)] = WalkwayPlace(
            zones=frozenset(str(z) for z in body.get("zones") or ()),
            width_ft=_number(layer, body, "width_ft"),
            quote=_quote(layer, body),
        )
    return out


def _polygon(ring: Any) -> Any | None:
    from shapely.geometry import Polygon

    if not ring or len(ring) < 4:
        return None
    shape = Polygon(ring)
    return shape if shape.is_valid else shape.buffer(0)


def alley_breaches(
    place: AlleyPlace,
    edges: Sequence[Any] | None,
    alley_width_ft: float | None,
    drawing: Mapping[str, Any] | None,
) -> list[str]:
    """Where the drawn building stands nearer an alley's centreline than
    ``place`` allows, in words; empty where it does not or no alley line is
    known. ``edges`` None (nothing traced) on a lot read as on an alley is
    for the caller."""
    if alley_width_ft is not None and alley_width_ft >= place.below_width_ft:
        return []
    alleys = [e for e in edges or () if getattr(e, "alley", False)]
    if not alleys:
        return []
    half = 0.0 if alley_width_ft is None else max(0.0, float(alley_width_ft)) / 2.0
    need = place.from_centreline_ft - half
    if need <= 0:
        return []
    building = _polygon((drawing or {}).get("building")) if drawing and drawing.get("fits") else None
    if building is None:
        return ["no fitting plan drawn"]
    from shapely.geometry import LineString

    width = "unmeasured" if alley_width_ft is None else f"{alley_width_ft:g} ft"
    out = []
    for e in alleys:
        gap = building.distance(LineString(((e.x1, e.y1), (e.x2, e.y2))))
        if gap + TOL_FT < need:
            out.append(f"building {gap:.1f} ft off an alley line (alley width {width}; {need:g} ft owed)")
    return out


def door_walls(ring: Any, door_width_ft: float | None) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """The building ring's walls that may carry the doors: those as long as
    the design's width (``door_face`` "width"), else its longest walls."""
    pts = [tuple(p) for p in ring]
    if pts and pts[0] == pts[-1]:
        pts = pts[:-1]
    sides = [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
    if not sides:
        return []
    length = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in sides]
    want = door_width_ft if door_width_ft else max(length)
    walls = [s for s, n in zip(sides, length, strict=True) if abs(n - want) <= WALL_TOL_FT]
    return walls or sides


def walkway_clear(
    place: WalkwayPlace,
    lot_geom: Any,
    drawing: Mapping[str, Any] | None,
    door_width_ft: float | None,
) -> str | None:
    """None where a ``place.width_ft`` strip before some door wall lies on
    the lot and off the drawn lane and court; else why not, in words."""
    if not drawing or not drawing.get("fits"):
        return "no fitting plan drawn"
    building = _polygon(drawing.get("building"))
    if building is None or building.is_empty:
        return "no building drawn"
    if lot_geom is None or lot_geom.is_empty:
        return "no lot outline"
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    vehicle = [g for g in (_polygon(drawing.get(k)) for k in ("lane", "court")) if g is not None]
    paved = unary_union(vehicle) if vehicle else None
    centre = building.centroid
    why = []
    for a, b in door_walls(drawing["building"], door_width_ft):
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy)
        if n <= 0:
            continue
        nx, ny = -dy / n, dx / n
        mid = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
        if (mid[0] - centre.x) * nx + (mid[1] - centre.y) * ny < 0:
            nx, ny = -nx, -ny
        w = place.width_ft
        strip = Polygon([a, b, (b[0] + nx * w, b[1] + ny * w), (a[0] + nx * w, a[1] + ny * w)])
        off = strip.difference(lot_geom).area
        on = strip.intersection(paved).area if paved is not None else 0.0
        if off <= SLIVER_SQFT and on <= SLIVER_SQFT:
            return None
        why.append(f"{n:.0f} ft wall: {off:,.0f} sq ft off the lot, {on:,.0f} sq ft on the lane or court")
    return "; ".join(why) or "no door wall drawn"


def _hold(s: Any, code: str, flag: Any) -> Any:
    from flats.score.screen import Triage

    def ask(x: Any) -> Any:
        reasons = x.reasons if code in x.reasons else (*x.reasons, code)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        flags = x.flags if any(f.code == flag.code for f in x.flags) else (*x.flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


def _green(s: Any) -> bool:
    from flats.score.flags import shown_green

    return shown_green(s)


def _owed(places: Mapping[str, Any], lot: Any) -> Any | None:
    """The clearance of ``places`` owed on ``lot``, or None."""
    place = places.get(lot.layer_id or "")
    return None if place is None or (place.zones and lot.zone not in place.zones) else place


def _alley_found(place: AlleyPlace, s: Any, lot: Any) -> list[str]:
    """Where the plan ``s`` draws stands too near an alley's centreline."""
    facts = lot.facts
    width = getattr(facts, "alley_width_ft", None)
    on_alley = bool(getattr(facts, "alley_at_rear", False) or getattr(facts, "alley_at_side", False))
    if lot.edges is None:
        return ["no lot lines traced"] if on_alley else []
    return alley_breaches(place, lot.edges.edges, width, s.drawing)


def alley_centreline_checked(s: Any, lot: Any) -> Any:
    """``s`` held out of GREEN where its drawn building stands nearer an
    alley's centreline than the code allows (Hillsboro 12.50.130 J.1). A lot
    read as on an alley with no traced lines is held."""
    from flats.score import flags as flag_plan
    from flats.score.screen import CLOSER_LOOK_ALLEY_CENTRELINE

    place = _owed(alley_places(), lot)
    if place is None or not _green(s):
        return s
    found = _alley_found(place, s, lot)
    if not found:
        return s
    flag = flag_plan.Flag(
        ALLEY_FLAG,
        flag_plan.LOT,
        CLOSER_LOOK_ALLEY_CENTRELINE,
        source=f"{place.from_centreline_ft:g} ft from an alley's centreline ({place.quote}): " + "; ".join(found),
    )
    return _hold(s, CLOSER_LOOK_ALLEY_CENTRELINE, flag)


def _walkway_found(place: WalkwayPlace, s: Any, lot: Any) -> str | None:
    """Why the plan ``s`` draws has no clear entrance walkway, or None."""
    design = getattr(s, "design", None)
    door_width = None
    if design is not None and getattr(design, "door_face", None) == "width":
        door_width = float(design.footprint.width_ft)
    return walkway_clear(place, lot.lot_geom, s.drawing, door_width)


def stands_clear(s: Any, lot: Any) -> bool:
    """Whether the plan ``s`` draws clears both, whatever its colour: what
    :mod:`flats.ingest.all_holds` asks of a spot before it is screened."""
    alley, walkway = _owed(alley_places(), lot), _owed(walkway_places(), lot)
    if alley is not None and _alley_found(alley, s, lot):
        return False
    return walkway is None or _walkway_found(walkway, s, lot) is None


def entrance_walkway_checked(s: Any, lot: Any) -> Any:
    """``s`` held out of GREEN where no clear walkway strip of the code's
    width stands before either wall that may carry the doors (Beaverton
    60.05.20.7.A)."""
    from flats.score import flags as flag_plan
    from flats.score.screen import CLOSER_LOOK_ENTRANCE_WALKWAY

    place = _owed(walkway_places(), lot)
    if place is None or not _green(s):
        return s
    why = _walkway_found(place, s, lot)
    if why is None:
        return s
    flag = flag_plan.Flag(
        WALKWAY_FLAG,
        flag_plan.LOT,
        CLOSER_LOOK_ENTRANCE_WALKWAY,
        source=f"{place.width_ft:g} ft entrance walkway ({place.quote}): {why}",
    )
    return _hold(s, CLOSER_LOOK_ENTRANCE_WALKWAY, flag)


__all__ = [
    "ALLEY_FLAG",
    "CONFIG",
    "WALKWAY_FLAG",
    "AlleyPlace",
    "WalkwayPlace",
    "alley_breaches",
    "alley_centreline_checked",
    "alley_places",
    "door_walls",
    "entrance_walkway_checked",
    "stands_clear",
    "walkway_clear",
    "walkway_places",
]
