"""The Springwater Corridor's setback, set on the lot lines that abut it
(PCC 33.537.130; FOLLOWUPS 58, pass 3 "STILL YELLOW").

Portland's Johnson Creek Basin plan district keeps two things off a lot line
abutting the Springwater Corridor (``or/multnomah/portland/33.537.txt``):

* C.1.a, all zones: "Motor vehicle parking, loading, and maneuvering areas
  are not allowed within 20 feet of a lot line abutting the Springwater
  Corridor" (#L271-L273);
* C.2.a, a landscaped buffer that buildings, structures, fences, parking,
  and "paved and graveled areas" are set back behind (#L283-L288): 20 ft in
  R zones (#L289-L292), 10 ft in C, E and I zones (#L293-L296).

The pod is a building, a lane and a court, all paved but the building, so
one strip 20 ft deep along every abutting line keeps all three where the
code puts them in every zone it names (the C, E and I building could stand
10 ft off: the stricter 20 is kept, which can only cost colour). The screen
had no line to set it on and held every lot the corridor reaches
(``pdx_johnson_creek_unmeasured``, the ``johnson-creek-unmeasured-lots``
trace). :func:`strip` finds the line on the corridor's own land
(``springwater-corridor.geojson``, the Portland Parks property the trace
used) and returns the ground the strip takes; the bridge takes it off the
lot like the carve (:attr:`flats.ingest.quadfit.QuadfitLot.corridor_off`),
answers the fact False, and checks the drawn plan clear of it after the fit
(:func:`breached`) -- a plan that stands in it is held, never passed.

**Measured only where it is plain.** A lot abuts the corridor where
:data:`MIN_ABUT_FT` of its boundary lies within :data:`ABUT_FT` of the
corridor's land: the trace's own test. A lot the trace held only for lying
within 25 ft (a line misdrawn or a strip between, "not shown to be apart"),
one that overlaps the corridor's land (:data:`OWN_SHARE`), or one in a zone
the section does not name (OS, CI, IR) is not measured, and keeps its hold.
Every edge of the lot with :data:`MIN_ABUT_FT` of its length within
:data:`ABUT_FT` of the corridor is an abutting line, the whole of it (a side
line that only meets the corridor at its end is not); the strip also covers
every foot of the lot within 20 ft of any stretch of its boundary that near
the corridor, and within 20 ft of the corridor's land itself.
"""

from __future__ import annotations

import functools
import json
from pathlib import Path
from typing import Any, Sequence

#: The traced corridor parcel (Portland Parks property 679).
CORRIDOR = (
    Path(__file__).resolve().parents[1]
    / "config"
    / "areas"
    / "or"
    / "multnomah"
    / "portland"
    / "springwater-corridor.geojson"
)
#: The layer the section governs.
PORTLAND = "or/multnomah/portland"
#: The fact the strip answers.
FACT = "pdx_johnson_creek_unmeasured"
#: The code text the figures are read from.
QUOTE = "or/multnomah/portland/33.537.txt#L264-L266,L271-L273,L283-L296"
#: C.1.a: no motor vehicle area within 20 ft of the abutting line, all zones.
VEHICLE_SETBACK_FT = 20.0
#: C.2.a(1): the R zones' landscaped buffer.
BUFFER_R_FT = 20.0
#: C.2.a(2): the C, E and I zones' landscaped buffer.
BUFFER_CEI_FT = 10.0
#: The strip kept clear: the vehicle setback and the buffer, the larger.
STRIP_FT = max(VEHICLE_SETBACK_FT, BUFFER_R_FT, BUFFER_CEI_FT)
#: How near the corridor's land a lot line must come to abut it, feet (the
#: trace's test: the taxlot fabric leaves slivers between lots that share a
#: line).
ABUT_FT = 3.0
#: How much of the lot's boundary must lie that near, feet (the trace's).
MIN_ABUT_FT = 5.0
#: A lot this share or more inside the corridor's land is the corridor's own
#: or overlaps it: not measured.
OWN_SHARE = 0.01
#: Drawn parts a plan may not stand in the strip with, square feet: the
#: drawing rounds its rings to a tenth of a foot.
TOL_SQFT = 1.0

#: Portland's base zones the section names: R zones (C.2.a(1)), and C, E and
#: I zones (C.2.a(2)). OS, CI and IR are named by neither.
R_ZONES = frozenset({"RF", "R20", "R10", "R7", "R5", "R2.5", "RM1", "RM2", "RM3", "RM4", "RX", "RMP"})
CEI_ZONES = frozenset(
    {"CR", "CM1", "CM2", "CM3", "CE", "CX", "EG1", "EG2", "EX", "IG1", "IG2", "IH"}
)


@functools.lru_cache(maxsize=1)
def corridor() -> Any:
    """The corridor's land, one geometry (EPSG:2913, feet)."""
    import shapely
    from shapely.geometry import shape

    raw = json.loads(CORRIDOR.read_text(encoding="utf-8"))
    return shapely.union_all([shape(f["geometry"]) for f in raw["features"] if f.get("geometry")])


def named_zone(zone: str | None) -> bool:
    """Whether 33.537.130 names the lot's base zone."""
    base = str(zone or "").strip().upper()
    return base in R_ZONES or base in CEI_ZONES


def strip(
    lot_geom: Any, edges: Sequence[tuple[float, float, float, float]], zone: str | None, land: Any = None
) -> Any | None:
    """The ground of ``lot_geom`` the corridor's strip takes, or None where
    the lot cannot be measured (see the module). ``edges`` are the lot's
    lines ``(x1, y1, x2, y2)``; empty reads the polygon's own ring.
    ``land`` is the corridor (tests); None reads the traced parcel."""
    import shapely
    from shapely.geometry import LineString

    if lot_geom is None or lot_geom.is_empty or not named_zone(zone):
        return None
    land = corridor() if land is None else land
    if lot_geom.area <= 0 or lot_geom.intersection(land).area >= OWN_SHARE * lot_geom.area:
        return None
    near = land.buffer(ABUT_FT)
    if lot_geom.boundary.intersection(near).length < MIN_ABUT_FT:
        return None
    if not edges:
        ring = list(lot_geom.exterior.coords) if hasattr(lot_geom, "exterior") else []
        edges = [(*ring[i], *ring[i + 1]) for i in range(len(ring) - 1)]
    lines = [LineString(((x1, y1), (x2, y2))) for x1, y1, x2, y2 in edges]
    abutting = [ln for ln in lines if ln.length > 0 and ln.intersection(near).length >= MIN_ABUT_FT]
    shared = lot_geom.boundary.intersection(near)
    reach = shapely.union_all(
        [ln.buffer(STRIP_FT) for ln in abutting] + [shared.buffer(STRIP_FT), land.buffer(STRIP_FT)]
    )
    out = lot_geom.intersection(reach)
    return None if out.is_empty else out


def breached(strip_geom: Any, drawing: Any | None, lot_geom: Any = None) -> bool:
    """Whether the drawn plan stands in the strip: its building, lane,
    court, pavement, or the lane's run on to the street
    (:attr:`flats.fit.draw.Drawing.approach`, clipped by ``lot_geom``). No
    drawing, or one that does not fit, is a breach: nothing showed it clear."""
    if strip_geom is None:
        return False
    if drawing is None or not getattr(drawing, "fits", False):
        return True
    parts = [drawing.building, drawing.lane, drawing.court, *drawing.paved, *drawing.rows]
    run = getattr(drawing, "approach", None)
    if run is not None and lot_geom is not None:
        parts.append(run.intersection(lot_geom))
    return any(p is not None and not p.is_empty and p.intersection(strip_geom).area > TOL_SQFT for p in parts)


__all__ = [
    "ABUT_FT",
    "BUFFER_CEI_FT",
    "BUFFER_R_FT",
    "CEI_ZONES",
    "CORRIDOR",
    "FACT",
    "MIN_ABUT_FT",
    "OWN_SHARE",
    "PORTLAND",
    "QUOTE",
    "R_ZONES",
    "STRIP_FT",
    "TOL_SQFT",
    "VEHICLE_SETBACK_FT",
    "breached",
    "corridor",
    "named_zone",
    "strip",
]
