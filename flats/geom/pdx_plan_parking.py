"""Where the Gateway and East Corridor plan districts let the pod park, read
off the drawn plan (FACT-PDX-PLAN-DISTRICT-UNMEASURED; pdx-plan-measures,
2026-12-05).

Every Gateway and East Corridor lot the plan-district trace held
(``plan-district-unmeasured-lots.geojson``: lots with two or more street
faces, lots near a MAX line, lots near E Burnside) was held for one section
each, the location of vehicle areas:

* **Gateway, PCC 33.526.340.C** (``or/multnomah/portland/33.526.txt#L714-L726``):
  "1. Vehicle areas are not allowed between a primary structure and any
  street", except vehicle areas beside one or two Local Service Transit
  Streets on through lots, three-frontage sites and full blocks (C.1.a-b),
  and a driveway straight into parking inside the building (C.1.c); "2.
  Vehicle areas are not allowed on the portion of the site within 100 feet
  of a street that is a light rail alignment."
* **East Corridor, PCC 33.521.290.C** (``or/multnomah/portland/33.521.txt#L302-L308,L313-L338``):
  "1. Parking and loading areas are not allowed between a primary structure
  and any street" (the same two exceptions); "2. For sites with frontage on
  a light rail alignment, parking and loading areas are not allowed on the
  portion of the site within 100 feet of a light rail alignment", unless a
  building with a primary use stands between, a garage of 24 by 24 ft or
  less, or structured parking in C zones; "3.a ... driveways providing
  access from a light rail alignment are not allowed" unless it is the only
  frontage.

A vehicle area is "All the area on a site where vehicles may circulate or
park including parking areas, driveways" (33.910,
``or/multnomah/portland/33.910/33.910.030.txt#L1091``). The pod's vehicle
areas are the drawn court, its lane and the drive out to the street.

**Measured, the tight side of each:**

* *Between* is read as the screen reads it everywhere (:func:`flats.fit.draw.
  court_between`, rulings.yaml ``2026-11-08-no-front-yard-parking-silent-codes``
  and ``2026-12-05-gateway-lane-between-coordinator-call``): a vehicle area
  stands between the building and a street where, over the stretch of the
  street line both face, it comes nearer that line than the building. Every
  street line of the lot is asked -- front, side street, a through lot's far
  end, and a private road a car may come in from -- and the lane and drive as
  well as the court, in both districts (East Corridor's C.1 names parking and
  loading only, and C.3.b allows a straight driveway between; asking the lane
  can only hold more). The Local Service Transit exceptions are not taken:
  they can only allow more.
* *Within 100 ft of a light rail alignment* is read from the alignment's
  centreline (:data:`MAX_LINES`, the city's MAX Lines layer), so the 100 ft
  is taken from the farthest a street edge may sit from its centreline
  (:data:`flats.geom.corridor.CORRIDOR_REACH_FT`, 150 ft; the same reach
  33.415.300.B's 100 ft is read with, :data:`flats.geom.pdx_transit.BAN_CLEAR_FT`):
  a vehicle area :data:`BAND_FT` or more from every centreline is clear, and
  a nearer one is held, never failed (the street may be narrower; another
  placement may stand clear; a building between may excuse it in East
  Corridor). East Corridor's C.2 and C.3.a reach only sites with frontage on
  a light rail alignment, so an East Corridor lot farther than
  :data:`FRONTS_FT` from every centreline is not asked; every Gateway lot is.
  The drive within the band covers C.3.a: a drive that comes in from a light
  rail alignment lies on it.

A lot is read here only where it lies at least :data:`flats.geom.drawn.INSIDE_SHARE`
inside the two districts' outlines together (``plan-districts.geojson``
GA and EC), so no other plan district's rule rides on its hold; the bridge
then answers the hold False and the drawn plan carries the question
(:func:`flats.ingest.quadfit.plan_parking_checked`).
"""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any, Iterable, Mapping, Sequence

from flats.geom.corridor import CORRIDOR_REACH_FT
from flats.geom.drawn import INSIDE_SHARE
from flats.rules.loader import AREAS_ROOT

#: The bridge's layer id for Portland.
SERVES = "or/multnomah/portland"
#: The hold this module answers.
FACT = "pdx_plan_district_unmeasured"
#: The plan district outlines (BPS_Zoning_Code_Layers layer 0), under
#: ``flats/config/areas``.
DISTRICTS = "or/multnomah/portland/plan-districts.geojson"
#: The city's MAX Lines layer (Portland Maps Public/Transit/MapServer/4),
#: under ``flats/config/areas``.
MAX_LINES = "or/multnomah/portland/max-lines.geojson"

GATEWAY = "GA"
EAST_CORRIDOR = "EC"
#: The districts read here, by ``PLDIST``.
READ = (GATEWAY, EAST_CORRIDOR)
#: Each district's held words.
QUOTES = {
    GATEWAY: "or/multnomah/portland/33.526.txt#L714-L726",
    EAST_CORRIDOR: "or/multnomah/portland/33.521.txt#L302-L308,L313-L338",
}
NAMES = {GATEWAY: "Gateway (PCC 33.526.340.C)", EAST_CORRIDOR: "East Corridor (PCC 33.521.290.C)"}

#: The code's 100 ft from a light rail alignment.
BAN_FT = 100.0
#: Read from the centreline: the 100 ft past the widest a street may sit
#: from it.
BAND_FT = BAN_FT + CORRIDOR_REACH_FT
#: An East Corridor lot this far or farther from every MAX centreline fronts
#: no light rail alignment.
FRONTS_FT = CORRIDOR_REACH_FT


@lru_cache(maxsize=None)
def outlines(file: str = DISTRICTS) -> Mapping[str, Any]:
    """The outline of each district in :data:`READ`, one shapely geometry
    each, EPSG:2913."""
    from shapely.geometry import shape
    from shapely.ops import unary_union

    data = json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))
    parts: dict[str, list[Any]] = {k: [] for k in READ}
    for f in data["features"]:
        key = (f.get("properties") or {}).get("PLDIST")
        if key in parts:
            parts[key].append(shape(f["geometry"]).buffer(0))
    return {k: unary_union(v) for k, v in parts.items() if v}


@lru_cache(maxsize=None)
def max_lines(file: str = MAX_LINES) -> Any:
    """Every MAX centreline, one shapely geometry, EPSG:2913."""
    from shapely.geometry import shape
    from shapely.ops import unary_union

    data = json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))
    return unary_union([shape(f["geometry"]) for f in data["features"]])


def district_of(lot_geom: Any, districts: Mapping[str, Any] | None = None) -> str:
    """The district (:data:`GATEWAY` or :data:`EAST_CORRIDOR`) ``lot_geom``
    is read in, or "" where it lies less than
    :data:`~flats.geom.drawn.INSIDE_SHARE` inside the two together (a lot
    with ground in another plan district, or none) or has no shape. A lot in
    both takes the one holding more of it; both read alike."""
    if lot_geom is None or lot_geom.is_empty or lot_geom.area <= 0:
        return ""
    districts = outlines() if districts is None else districts
    lot = lot_geom if lot_geom.is_valid else lot_geom.buffer(0)
    shares = {k: lot.intersection(a).area / lot.area for k, a in districts.items()}
    if not shares or sum(shares.values()) < INSIDE_SHARE:
        return ""
    return max(shares, key=lambda k: shares[k])


def misses(
    district: str,
    lot_geom: Any,
    building: Any,
    parts: Iterable[tuple[str, Any]],
    street_lines: Sequence[tuple[float, float, float, float]],
    rail: Any | None = None,
) -> list[str]:
    """What keeps the drawn vehicle areas ``parts`` (named shapely polygons:
    court, lane, drive) from being read clear of ``district``'s location
    rules, around ``building`` on ``lot_geom``; empty where they are clear.
    ``rail`` is the MAX centrelines (:func:`max_lines` when None)."""
    from flats.fit.draw import court_between

    rail = max_lines() if rail is None else rail
    asks_rail = district == GATEWAY or (
        lot_geom is not None and not lot_geom.is_empty and lot_geom.distance(rail) < FRONTS_FT
    )
    out: list[str] = []
    for name, part in parts:
        if part is None or part.is_empty:
            continue
        if street_lines and court_between(building, part, street_lines):
            out.append(f"the {name} stands between the building and a street")
        if asks_rail:
            gap = part.distance(rail)
            if gap < BAND_FT:
                out.append(
                    f"the {name} is {gap:.0f} ft from a MAX centreline, within {BAND_FT:g} ft "
                    f"({BAN_FT:g} ft from the street edge, read from the centreline)"
                )
    return out


__all__ = [
    "BAND_FT",
    "BAN_FT",
    "DISTRICTS",
    "EAST_CORRIDOR",
    "FACT",
    "FRONTS_FT",
    "GATEWAY",
    "MAX_LINES",
    "NAMES",
    "QUOTES",
    "READ",
    "SERVES",
    "district_of",
    "max_lines",
    "misses",
    "outlines",
]
