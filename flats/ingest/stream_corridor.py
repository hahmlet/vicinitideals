"""Clackamas County's stream corridor flags dropped where the corridor was
measured and ends short of the lot (FOLLOWUPS 349, 2026-12-23).

ZDO 709.02 reaches a parcel "containing a Water Quality Resource Area": a
stream, river, lake or wetland and the corridor beside it
(flats/provenance/docs/or/clackamas/_unincorporated/zdo.709.txt#L7). Table 709-1
(#L27-L34) makes the corridor 50 ft where the ground slopes under 25 percent and
up to 200 ft where it is steeper; s5o's flags (quadfit's overlays.yaml
``clackamas_wqra_*``) take 200 ft everywhere, the slope unread.
``scripts/flats_clackamas_wqra_measured.py`` reads the slope off the 1 m ground
model and writes each lot it could measure, and how far outside the corridor it
stands, to :data:`FILE`.

Those lots are in the Oak Lodge district only. Inside Clackamas County Service
District No. 1 the county's chapter does not apply and the district's own
standards ask for a boundary verification within 200 ft of any water, so a lot
there keeps its flag, as does one in a district whose boundary is not held.

The dropped flag was also the only one standing for the state's 100 ft setback
from a stream there (:mod:`flats.ingest.stream_setback`), so the lot has to stand
clear of that too. The county's own mapped area (``clackamas_wqra``) and every
flood, habitat, wetland and open space flag are left alone.
"""

from __future__ import annotations

import functools
import json
from collections.abc import Mapping
from typing import Any

FILE = "or/clackamas/_unincorporated/zdo-709-corridors-measured.geojson"
#: The flags raised on Table 709-1's widest corridor.
KEYS = (
    "clackamas_wqra_nhd",
    "clackamas_wqra_nhd_area",
    "clackamas_wqra_nhd_lake",
    "clackamas_wqra_lwi",
    "clackamas_wqra_nwi",
)
#: How far off the measured corridor the lot stands: a coordinator margin
#: (2026-12-23, rulings.yaml 2026-12-23-clackamas-corridor-measured) for how the
#: federal stream map sits on the tax lots.
MARGIN_FT = 10.0
#: The file's coordinates are rounded to 0.1 ft.
ROUNDING_FT = 0.5


@functools.lru_cache(maxsize=1)
def clear() -> Any:
    """The ground of every lot measured :data:`MARGIN_FT` or more outside the
    corridor of every water near it and off the state's 100 ft, one prepared
    geometry."""
    import shapely
    from shapely.geometry import shape

    from flats.rules.loader import AREAS_ROOT

    data = json.loads((AREAS_ROOT / FILE).read_text(encoding="utf-8"))
    out = shapely.union_all(
        [
            shape(f["geometry"])
            for f in data["features"]
            if f["properties"]["gap_ft"] >= MARGIN_FT and f["properties"]["state_gap_ft"] > 0
        ]
    )
    shapely.prepare(out)
    return out


def released(row: Mapping[str, Any]) -> bool:
    """Whether the lot was measured and holds no corridor: all of it is
    :func:`clear` ground, so a lot redrawn since is asked again. Any other
    answer, a lot with no shape included, is False."""
    if row.get("jurisdiction") != "clackamas_unincorporated":
        return False
    lot_wkb = row.get("lot_wkb")
    if not isinstance(lot_wkb, (bytes, bytearray, memoryview)):
        return False
    import shapely

    lot = shapely.from_wkb(bytes(lot_wkb))
    if lot is None or lot.is_empty:
        return False
    lot = lot if lot.is_valid else lot.buffer(0)
    inner = lot.buffer(-ROUNDING_FT)
    return bool(not inner.is_empty and clear().covers(inner))


__all__ = ["FILE", "KEYS", "MARGIN_FT", "clear", "released"]
