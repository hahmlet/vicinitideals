"""The state's 100 ft riparian setback, measured from the plan drawn
(FOLLOWUPS 349, 2026-12-23).

A city with no OAR 660-023-0090 riparian programme "must apply a 100-foot
setback to Middle Housing developed along a riparian corridor" (OAR
660-046-0010(3)(a)(A)(iii), flats/provenance/docs/or/660/660-046-0010.txt#L30).
Middle Housing is the homes themselves, a "Quadplex" among them, and a setback
is a siting standard (660-046-0020), so what has to stand 100 ft off is the
building, not the lot. s5o flags the lot (quadfit's overlays.yaml
``state_riparian_*``: 125 ft from a stream's centreline, its 100 ft and 25 ft
for the half channel, and 100 ft from the edge of a river's, lake's or
reservoir's area).

:func:`split` holds those flags off the screen where the streams near the lot
are on file; :func:`checked` puts each one back on the finished answer unless
the whole plan it shows -- building with its doors' steps, parking, lane and
drive, though the setback is only the building's -- stands the same distances off every stream, river and
lake mapped. The flags read the federal map alone; letting a lot go also reads
the other stream maps held (Metro's, Washington County's, Gresham's, West
Linn's) and the wetlands beside the water, which are part of the corridor
(660-023-0090.txt#L14). No plan, a plan that does not fit, or ground off
the file keeps the flag. It only ever takes a GREEN away: the flag back is the
permit flag as it always was, YELLOW.
"""

from __future__ import annotations

import dataclasses
import functools
import json
import math
from collections.abc import Iterable, Mapping
from typing import Any

from flats.foundation import model, settings
from flats.score import flags as flag_plan
from flats.score.screen import CLOSER_LOOK_RESOURCE, Triage

#: The streams, rivers and lakes near every lot flagged, and the ground that
#: answers for (``scripts/flats_state_riparian_near.py``).
FILE = "or/state-riparian-near-flagged-lots.geojson"
#: From a stream's centreline, and from a river's, lake's, reservoir's or
#: wetland's edge:
#: the figures of the overlays.yaml rows that raise the flags.
LINE_FT = 125.0
AREA_FT = 100.0
#: The file's coordinates are rounded to 0.1 ft.
ROUNDING_FT = 0.5
PREFIX = "state_riparian_"
#: Not measured from the plan: Molalla's row also stands for the city's own
#: Water Resources overlay (MDC 17-2.4.030), whose map is not held. Estacada's
#: streams (a Medium City from 2027-01-01) are not in :data:`FILE` yet, and
#: ground it covers without them would let a lot go beside a stream; the script
#: reads them, so the next build of the file can take Estacada off this list.
KEPT = frozenset({"state_riparian_molalla", "state_riparian_estacada"})
#: Everything the drawing puts on the ground (its ``room`` is the window the
#: search found, not something built).
RINGS = ("building", "lane", "court", "drive")
CODE = "RESOURCE-PERMIT"


def measured_by_plan(key: str) -> bool:
    """Whether the permit flag ``key`` is one the plan's distance settles."""
    return key.startswith(PREFIX) and key not in KEPT


@functools.lru_cache(maxsize=1)
def held() -> tuple[Any, Any, Any]:
    """The stream lines, the river, lake and wetland areas, and the ground the file
    covers, each one prepared geometry."""
    import shapely
    from shapely.geometry import shape

    from flats.rules.loader import AREAS_ROOT

    data = json.loads((AREAS_ROOT / FILE).read_text(encoding="utf-8"))
    parts: dict[str, list[Any]] = {"line": [], "area": [], "coverage": []}
    for f in data["features"]:
        parts[f["properties"]["role"]].append(shape(f["geometry"]))
    out = tuple(shapely.union_all(parts[role]) for role in ("line", "area", "coverage"))
    for geom in out:
        shapely.prepare(geom)
    return out[0], out[1], out[2]


def split(keys: Iterable[str], lot_geom: Any) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """``keys`` as (what holds the lot, what the plan drawn on it settles). A
    lot with no shape, or whose widest reach leaves the file, settles none."""
    keys = tuple(keys)
    asked = tuple(k for k in keys if measured_by_plan(k))
    if not asked or lot_geom is None or lot_geom.is_empty:
        return keys, ()
    if not held()[2].covers(lot_geom.buffer(LINE_FT + ROUNDING_FT)):
        return keys, ()
    return tuple(k for k in keys if k not in asked), asked


def _steps(building: Any) -> list[tuple[float, float]]:
    """The building's box carried past both long walls, the two the doors open
    through, by the furthest a door's steps run: the most risers a GREEN takes
    (config/foundation.yaml ``cap_risers``). The drawing holds no steps, and
    where on the wall each door stands is not asked."""
    import shapely

    s = settings.load()
    out = model.unit_run_in(int(s.cap_risers), s) / 12.0
    a, b, c, d = shapely.Polygon(building).minimum_rotated_rectangle.exterior.coords[:4]
    if math.dist(a, b) < math.dist(b, c):
        a, b, c, d = b, c, d, a
    deep = math.dist(b, c)
    ux, uy = (c[0] - b[0]) / deep * out, (c[1] - b[1]) / deep * out
    ring = [(a[0] - ux, a[1] - uy), (b[0] - ux, b[1] - uy), (c[0] + ux, c[1] + uy), (d[0] + ux, d[1] + uy)]
    return [*ring, ring[0]]


def _plan(drawing: Mapping[str, Any] | None) -> Any | None:
    """The whole plan shown as one shape, None where none fits."""
    import shapely
    from shapely.geometry import LineString, Polygon

    if not drawing or not drawing.get("fits") or len(drawing.get("building") or ()) < 4:
        return None
    rings = [drawing[name] for name in RINGS if len(drawing.get(name) or ()) >= 2]
    rings.append(_steps(drawing["building"]))
    # A ring's own line too: a drive's strip may cross itself, and mending it
    # can drop part of it.
    return shapely.union_all([
        g for ring in rings for g in (
            LineString(ring), *([Polygon(ring).buffer(0)] if len(ring) >= 4 else [])
        )
    ])


def stands_clear(drawing: Mapping[str, Any] | None) -> bool:
    """Whether the plan ``drawing`` shows stands :data:`LINE_FT` from every
    stream's line and :data:`AREA_FT` from every river, lake, reservoir and
    wetland beside them, on ground the file covers."""
    plan = _plan(drawing)
    if plan is None or plan.is_empty:
        return False
    lines, areas, cover = held()
    if not cover.covers(plan.buffer(LINE_FT + ROUNDING_FT)):
        return False
    return all(
        there.is_empty or plan.distance(there) >= reach + ROUNDING_FT
        for there, reach in ((lines, LINE_FT), (areas, AREA_FT))
    )


def checked(s: Any, asked: tuple[str, ...], drawing: Mapping[str, Any] | None) -> Any:
    """``s`` with the permit flags ``asked`` back, unless ``drawing``, the plan
    its row shows, stands clear (:func:`stands_clear`). GREEN becomes YELLOW;
    any other colour stays."""
    if not asked or stands_clear(drawing):
        return s

    def back(x: Any) -> Any:
        have = {(f.code, f.key) for f in x.flags}
        flags = tuple(
            flag_plan.make(CODE, CLOSER_LOOK_RESOURCE, {"lot": flag_plan.LOT, "fact": k}, source="mapped") for k in asked
        )
        return dataclasses.replace(
            x,
            triage=Triage.yellow if x.triage is Triage.green else x.triage,
            reasons=x.reasons if CLOSER_LOOK_RESOURCE in x.reasons else (*x.reasons, CLOSER_LOOK_RESOURCE),
            flags=(*x.flags, *(f for f in flags if (f.code, f.key) not in have)),
        )

    return dataclasses.replace(s, screening=back(s.screening), signed=back(s.signed))


__all__ = ["AREA_FT", "FILE", "LINE_FT", "checked", "held", "measured_by_plan", "split", "stands_clear"]
