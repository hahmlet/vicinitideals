"""A stream beside an unincorporated Washington County lot that the county's
drainage flags miss (FOLLOWUPS 349, 2026-12-23).

Clean Water Services asks for a site assessment "If Water Quality Sensitive
Areas appear on or within 200 feet of a site" (3.02.2(a),
flats/provenance/docs/or/cws.dc-standards.ch3.txt#L186-L188), and any stream is
one. In the cities that is the ``cws_offmap_nhd`` flag; in the unincorporated
county the drainage hazard flags stand for it, 250 ft around three stream maps.
The federal high-resolution map draws streams none of the three do, and there
the habitat flag was the only one on the lot, so a lot near one keeps it.
"""

from __future__ import annotations

import functools
import json
from typing import Any

#: Those streams, and the ground the federal map was asked for
#: (``scripts/flats_washington_streams_off_map.py``).
FILE = "or/washington/_unincorporated/federal-streams-off-the-drainage-maps.geojson"
REACH_FT = 200.0
#: The file's coordinates are rounded to 0.1 ft.
ROUNDING_FT = 0.5


@functools.lru_cache(maxsize=1)
def held() -> tuple[Any, Any]:
    """The streams and the ground covered, each one prepared geometry."""
    import shapely
    from shapely.geometry import shape

    from flats.rules.loader import AREAS_ROOT

    data = json.loads((AREAS_ROOT / FILE).read_text(encoding="utf-8"))
    parts: dict[str, list[Any]] = {"stream": [], "coverage": []}
    for f in data["features"]:
        parts[f["properties"]["role"]].append(shape(f["geometry"]))
    out = shapely.union_all(parts["stream"]), shapely.union_all(parts["coverage"])
    for geom in out:
        shapely.prepare(geom)
    return out


def clear(lot: Any) -> bool:
    """Whether ``lot`` stands :data:`REACH_FT` from every such stream, all of
    that reach on ground the map covers."""
    streams, cover = held()
    if not cover.covers(lot.buffer(REACH_FT)):
        return False
    return bool(streams.is_empty or lot.distance(streams) >= REACH_FT + ROUNDING_FT)


__all__ = ["FILE", "REACH_FT", "clear", "held"]
