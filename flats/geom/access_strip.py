"""The access strip nobody has mapped, for a place whose lot area leaves it out.

West Linn measures lot area "exclusive of public and private roads, and
easements of access to other property or the private driveway area of a flag
lot" (CDC 02.030 Lot area, ``LOT_AREA_CITE``). No map of the access easements
that cross a lot to reach a neighbour is held, so the lot area the screen reads
off the taxlot may be too large by such a strip.

Steph 2026-12-05 (rulings.yaml 2026-12-05-west-linn-access-strip-close-calls):
"Hold only close calls". A lot is held YELLOW (AREA-ACCESS-STRIP-UNSEEN) only
where an area-based limit -- minimum lot size, density, coverage, floor area --
passes on the taxlot's area and fails once a typical access strip is taken off
it; a lot with plenty of room is not held.

The strip (coordinator call, rulings.yaml
2026-12-05-west-linn-access-strip-margin): ``STRIP_WIDTH_FT`` wide along the
lot's whole depth from its front lot line (:func:`depth_from_front`). Twenty
feet is the widest access West Linn's code asks for a driveway to a
neighbour's homes: "Two to four single-family residential homes shall provide
a driveway with 14- to 20-foot-wide paved or all-weather surface" (CDC
48.050.B.2), "the total horizontal clearance is 20 feet" for homes more than
150 ft from the street (48.050.C.4), and a flag lot's access strip is "no less
than 15 feet in width" (02.030 Flag lot) -- ``WIDTH_CITES``. The whole depth
is the longest such a strip runs across a lot to reach the land behind it.
"""

from __future__ import annotations

import math
from typing import Any

from flats.geom.edges import EdgeClass, LotEdges

WEST_LINN = "or/clackamas/west-linn"
#: The ruling this module builds, and the coordinator call that sets its margin.
RULING = "2026-12-05-west-linn-access-strip-close-calls"
MARGIN_CALL = "2026-12-05-west-linn-access-strip-margin"
LOT_AREA_CITE = "or/clackamas/west-linn/02.definitions.txt#L614"
WIDTH_CITES = (
    "or/clackamas/west-linn/48.access.txt#L111",
    "or/clackamas/west-linn/48.access.txt#L125",
    "or/clackamas/west-linn/02.definitions.txt#L281",
)
#: The width of the unseen strip, in feet (see the module docstring).
STRIP_WIDTH_FT = 20.0
#: The places whose lot area leaves an access strip out, and its width.
LAYERS: dict[str, float] = {WEST_LINN: STRIP_WIDTH_FT}


def depth_from_front(geom: Any, edges: LotEdges | None) -> float | None:
    """How far the lot reaches back from its longest street line, in feet:
    the farthest of its corners, measured square to that line. None where the
    lot has no outline or no street line."""
    if geom is None or getattr(geom, "is_empty", True) or edges is None:
        return None
    fronts = edges.of_class(EdgeClass.front)
    if not fronts:
        return None
    import shapely

    longest = max(fronts, key=lambda e: e.length_ft)
    if longest.length_ft <= 0:
        return None
    ux = (longest.x2 - longest.x1) / longest.length_ft
    uy = (longest.y2 - longest.y1) / longest.length_ft
    nx, ny = -uy, ux
    base = (longest.x1 + longest.x2) / 2 * nx + (longest.y1 + longest.y2) / 2 * ny
    centre = geom.centroid
    if centre.x * nx + centre.y * ny < base:
        nx, ny, base = -nx, -ny, -base
    ring = shapely.get_coordinates(geom)
    deepest = float((ring[:, 0] * nx + ring[:, 1] * ny).max()) - base
    return deepest if deepest > 0 else None


def strip_sqft(
    layer_id: str | None,
    geom: Any,
    edges: LotEdges | None,
    lot_sqft: float,
    depth_ft: float | None = None,
) -> float:
    """The area an unseen access strip could take off this lot's lot area,
    in square feet; zero outside the places in ``LAYERS``. Its length is the
    lot's depth from its front (:func:`depth_from_front`), else s4's measured
    depth, else the side of a square of the lot's area. Never more than the
    lot."""
    width = LAYERS.get(layer_id or "")
    if width is None or lot_sqft <= 0:
        return 0.0
    length = depth_from_front(geom, edges) or depth_ft or math.sqrt(lot_sqft)
    return min(width * float(length), float(lot_sqft))


__all__ = [
    "LAYERS",
    "LOT_AREA_CITE",
    "MARGIN_CALL",
    "RULING",
    "STRIP_WIDTH_FT",
    "WEST_LINN",
    "WIDTH_CITES",
    "depth_from_front",
    "strip_sqft",
]
