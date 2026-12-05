"""How far a Hillsboro lot is from a light-rail station's LAND, both ways.

Hillsboro's station community zones band their minimums on the distance to
"an LRT station" (Tables 12.21.850-1, 12.23.460-1, 12.24.460-1). The code
measures every distance "from nearest point to nearest point"
(hillsboro/12.01/12.01.400.txt#L10) and defines the station as land:
"Transit Station. Land owned or held through permanent easement by a transit
provider, on which facilities related to a high capacity transit stop are
located, such as a station platform, park and ride lots, larger shelters,
bike station..." (hillsboro/12.01/12.01.500.txt#L654).

The station point :mod:`flats.geom.transit` measures to sits mid-platform,
with 100 ft of doubt nearer (:data:`flats.rules.model.MEASURE_SLACK`), and a
band edge inside that doubt holds the lot. This module replaces the doubt
with two traced bounds, from ``lrt-station-land.geojson``
(``scripts/flats_station_land.py``):

* **far** -- the distance to the nearest light-rail platform, plus
  :data:`TOL_FT` for the tracing. Every reading of "station" holds its
  platform, so the station is never farther than this. Capped at the point
  distance, so a station this file does not trace still counts.
* **near** -- the distance to the nearest station LAND: the platforms,
  transit-centre bus platforms, park-and-ride lots (shared lots included)
  and every TriMet taxlot holding one of them, less :data:`TOL_FT`. That is
  wider than the defined Transit Station (a shared lot is not "owned or held"
  by TriMet; a TriMet taxlot holding a platform may be mostly trackway), so
  the station is never nearer. Capped at the point distance less its 100 ft
  of doubt, so land held only by easement and traced nowhere is still
  covered the way it was before.

The two are carried as ``lrt_station_land_ft`` and
``lrt_station_land_ft:near``; :meth:`flats.rules.model.Band.holds` places a
lot only where both ends fall on one side of a band edge, so neither the
platform reading nor the widest land reading can be the one guessed.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

from flats.rules.model import MEASURE_SLACK, NEAR_SUFFIX

#: The traced station land (EPSG:2913), built by
#: ``scripts/flats_station_land.py``.
LAND_FILE = (
    Path(__file__).resolve().parents[1]
    / "config/areas/or/washington/hillsboro/lrt-station-land.geojson"
)
#: The jurisdictions whose station bands read this measure: Hillsboro alone
#: defines the station as land (12.01.500); Beaverton bands on the platform
#: itself and keeps ``lrt_station_ft``.
LAYERS: frozenset[str] = frozenset({"or/washington/hillsboro"})
MEASURE = "lrt_station_land_ft"
#: Feet allowed each way for where OpenStreetMap and the assessor's map draw
#: a platform, lot or taxlot line against the lot's own taxlot line.
TOL_FT = 15.0
#: The station point's own doubt (:mod:`flats.geom.transit`), kept as the
#: floor of the near bound.
POINT_SLACK_FT = MEASURE_SLACK["lrt_station_ft"]


@lru_cache(maxsize=4)
def _load(path: str) -> tuple[Any, Any]:
    from shapely.geometry import shape
    from shapely.ops import unary_union

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    platforms, land = [], []
    for feature in data["features"]:
        reading = feature["properties"]["reading"]
        geom = shape(feature["geometry"])
        if reading == "platform":
            platforms.append(geom)
            land.append(geom)
        elif reading == "land":
            land.append(geom)
    if not platforms:
        raise ValueError(f"{path} holds no platform")
    return unary_union(platforms), unary_union(land)


def bounds(lot: Any, lrt_station_ft: float, path: Path = LAND_FILE) -> tuple[float, float]:
    """``(far, near)``, feet, for a lot's shape (EPSG:2913)."""
    platforms, land = _load(str(path))
    far = min(lot.distance(platforms) + TOL_FT, lrt_station_ft)
    near = min(lot.distance(land) - TOL_FT, lrt_station_ft - POINT_SLACK_FT)
    return round(far, 1), round(min(max(0.0, near), far), 1)


def from_row(
    row: Mapping[str, Any], layer_id: str | None, path: Path = LAND_FILE
) -> tuple[tuple[str, float], ...]:
    """The two bounds as ``transit_ft`` pairs, for a lot in :data:`LAYERS`.

    Nothing for a lot elsewhere, without a shape, or without a measured
    station-point distance: the band on the measure then cannot place it,
    and the lot is held rather than read as far from a station.
    """
    import math

    if layer_id not in LAYERS:
        return ()
    wkb = row.get("lot_wkb")
    point = row.get("lrt_station_ft")
    if not isinstance(wkb, (bytes, bytearray, memoryview)) or point is None:
        return ()
    try:
        point = float(point)
    except (TypeError, ValueError):
        return ()
    if not math.isfinite(point) or point < 0:
        return ()
    import shapely

    lot = shapely.from_wkb(bytes(wkb))
    if lot is None or lot.is_empty:
        return ()
    far, near = bounds(lot, point, path)
    return ((MEASURE, far), (f"{MEASURE}{NEAR_SUFFIX}", near))


__all__ = ["LAND_FILE", "LAYERS", "MEASURE", "TOL_FT", "bounds", "from_row"]
