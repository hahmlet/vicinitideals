"""Whether the drawn drive lane runs through a street setback a code bars
vehicle access through (FOLLOWUPS 222).

Portland 33.130.215.B.1.b(1), in CM2, CM3, CE and CX: the 5 ft setback from a
street lot line facing an RF through RM2 or RMP zone across a local service
street must be landscaped, and "Vehicle access is not allowed through the
setback unless the local service street facing the residential zone is the
only frontage for the site" (``portland/33.130/33.130.215.txt#L19-L24``).
The 2026-11-27 green check could not tell on CM2 and CE corner lots, because
nothing asked which street line the drawn lane crossed.

A street line is reached unless the envelope's own reading of the same
setback found it clear (:attr:`flats.geom.edges.Edge.across_clear`), or the
city's traffic map ranks its street above Local Service
(:attr:`Place.local_rank`, :func:`unbarred`). Where the drive crosses a
reached line, the crossing is clear when every point of it lies on or within
the place's distance of a transit street the lot itself fronts
(:attr:`Place.transit_ft`, :func:`free_zone`; pdx-corner-reads 2026-12-19).
A lane in a reached setback on a lot with more than one frontage is YELLOW
with :data:`FLAG`, never RED and never moved toward GREEN. A lot with one
frontage, a lane fed from an alley, or a lot in a zone the place does not
list is unchanged. The figures live in ``flats/config/access_setback.yaml``.
"""

from __future__ import annotations

import dataclasses
import functools
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from flats.geom.edges import Edge, EdgeClass, LotEdges
from flats.score import flags as flag_plan

CONFIG = Path(__file__).resolve().parents[1] / "config" / "access_setback.yaml"

#: The flag a lot held for it carries, and the reason code it raises.
FLAG = "ACCESS-STREET-SETBACK"
REASON = "CLOSER_LOOK_STREET_SETBACK_ACCESS"

#: Drawing slack: a lane this much inside the depth is not "in" the setback.
TOL_FT = 0.1

_STREET = (EdgeClass.front, EdgeClass.street_side)


@dataclass(frozen=True, slots=True)
class Place:
    zones: frozenset[str]
    depth_ft: float
    quote: str
    unmeasured: str
    #: A street line whose TSP traffic rank is known and above this is not on
    #: a local service street: no setback, no bar (None: not read).
    local_rank: int | None = None
    #: The setback does not apply on or within this distance of a transit
    #: street (None: not read), on the transit map of ``transit_map``.
    transit_ft: float | None = None
    transit_map: str | None = None


@functools.lru_cache(maxsize=1)
def load(path: Path = CONFIG) -> dict[str, Place]:
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out: dict[str, Place] = {}
    for place, body in (doc.get("places") or {}).items():
        zones = frozenset(str(z).upper() for z in body.get("zones") or ())
        if not zones:
            raise ValueError(f"{place}: zones must be listed")
        out[str(place)] = Place(
            zones=zones,
            depth_ft=float(body["depth_ft"]),
            quote=str(body["quote"]),
            unmeasured=" ".join(str(body.get("unmeasured") or "").split()),
            local_rank=None if body.get("local_rank") is None else int(body["local_rank"]),
            transit_ft=None if body.get("transit_ft") is None else float(body["transit_ft"]),
            transit_map=None if body.get("transit_map") is None else str(body["transit_map"]),
        )
    return out


def _base_zone(zone: str | None) -> str:
    # The map's lowercase suffixes (CM2d) are overlays, not the zone.
    return re.sub(r"[a-z]+$", "", str(zone or "").strip()).upper()


def place_for(layer_id: str | None, zone: str | None) -> Place | None:
    """The bar that reaches a lot in ``zone`` of ``layer_id``, or None."""
    got = load().get(str(layer_id or ""))
    if got is None or _base_zone(zone) not in got.zones:
        return None
    return got


def unbarred(e: Edge, place: Place | None) -> bool:
    """Whether no part of street line ``e`` carries the setback: it is read
    clear of the zones the setback names across the street
    (:attr:`Edge.across_clear`), or the city's traffic map ranks its street
    above Local Service (:attr:`Place.local_rank`; Portland 33.910.030, a
    Local Service Street is a Local Service Traffic Street in the TSP).
    An unranked street is not cleared, nor a public footpath, which no traffic
    map ranks: the tight side."""
    if e.across_clear:
        return True
    if place is None or place.local_rank is None or e.street_rank is None or e.foot:
        return False
    return e.street_rank > place.local_rank


def transit_lines(edges: LotEdges, place: Place | None) -> tuple[Any, ...]:
    """The lot's own street lines the place's transit map reads TRANSIT
    (:meth:`flats.geom.pdx_transit.TransitMap.line`) on every reading
    (:func:`flats.geom.pdx_transit.certain_transit`), each a LineString;
    a line fronting only a Regional Transitway is left out. Empty where
    the place reads no transit exception or no map serves it."""
    if place is None or place.transit_ft is None or place.transit_map is None:
        return ()
    from shapely.geometry import LineString

    from flats.geom import pdx_transit

    got = pdx_transit.front_max_map(place.transit_map)
    if got is None:
        return ()
    tm = got[0]
    out = []
    for e in edges.edges:
        if e.cls not in _STREET or e.alley:
            continue
        # A transit street on every reading: a Regional Transitway alone is
        # one only where it is not also a Regional Trafficway (33.910.030),
        # which the map does not say, so it frees nothing
        # (:func:`flats.geom.pdx_transit.certain_transit`).
        if not pdx_transit.certain_transit(tm, (e,)):
            continue
        out.append(LineString(((e.x1, e.y1), (e.x2, e.y2))))
    return tuple(out)


def free_zone(edges: LotEdges, place: Place | None) -> Any | None:
    """The ground on or within :attr:`Place.transit_ft` of the lot's own
    transit street lines (:func:`transit_lines`), where the setback does not
    apply (Portland 33.130.215.B.1.b: "on or within 100 feet of a transit
    street"); None where there is none."""
    lines = transit_lines(edges, place)
    if not lines:
        return None
    from shapely.ops import unary_union

    assert place is not None and place.transit_ft is not None
    return unary_union([g.buffer(place.transit_ft) for g in lines])


def _freed(line: Any, reach: Any, free: Any | None) -> bool:
    """Whether the stretch of street line ``line`` within ``reach`` (the
    drive part, buffered) lies wholly in ``free``."""
    if free is None:
        return False
    touched = line.intersection(reach)
    if touched.is_empty:
        return False
    return touched.difference(free).length <= TOL_FT


def barred_lines(
    edges: LotEdges, lane: Any, depth_ft: float, place: Place | None = None
) -> tuple[Edge, ...]:
    """The street lines ``lane`` comes within ``depth_ft`` of (crossing
    included) that carry the setback where it does (:func:`unbarred`), and
    where the stretch it comes within ``depth_ft`` of is not wholly on or
    within the transit distance of a transit street the lot fronts
    (:func:`free_zone`); empty where the lot has one frontage or fewer (the
    "only frontage" exception). ``place`` None reads the zone across alone,
    as before 2026-12-19."""
    from shapely.geometry import LineString

    from flats.fit.frontage import street_chains

    if len(street_chains(edges)) < 2:
        return ()
    free = free_zone(edges, place)
    reach = None
    out = []
    for e in edges.edges:
        if e.cls not in _STREET or e.alley or unbarred(e, place):
            continue
        line = LineString(((e.x1, e.y1), (e.x2, e.y2)))
        if lane.distance(line) >= depth_ft - TOL_FT:
            continue
        if free is not None:
            if reach is None:
                reach = lane.buffer(depth_ft - TOL_FT)
            if _freed(line, reach, free):
                continue
        out.append(e)
    return tuple(out)


def entry_clear(edges: LotEdges, lane: Any, entry: Edge, place: Place | None) -> bool:
    """Whether the drive into ``lane`` crosses ``entry`` (its street line,
    :func:`entry_line`) where no setback is barred: an alley, a line
    :func:`unbarred`, or a stretch -- the lane's width widened by its gap to
    the line on each side -- wholly on or within the transit distance of a
    transit street the lot fronts (:func:`free_zone`)."""
    if entry.alley or unbarred(entry, place):
        return True
    free = free_zone(edges, place)
    if free is None:
        return False
    from shapely.geometry import LineString

    line = LineString(((entry.x1, entry.y1), (entry.x2, entry.y2)))
    gap = lane.distance(line)
    return _freed(line, lane.buffer(gap + TOL_FT), free)


def entry_line(edges: LotEdges, lane: Any) -> Edge | None:
    """The street line ``lane`` is fed from: the street or alley line nearest
    it. A drawn lane stops at the setback line, so the drive that reaches it
    crosses this line's setback however far the lane stands back from it
    (rel17 second pack, 2026-12-05: a corner lane drawn 5 ft off an unread
    street measured "clear" of the 5 ft setback it has to cross)."""
    from shapely.geometry import LineString

    lines = [e for e in edges.edges if e.cls in _STREET]
    if not lines:
        return None
    return min(lines, key=lambda e: lane.distance(LineString(((e.x1, e.y1), (e.x2, e.y2)))))


def checked(s: Any) -> Any:
    """``s`` held out of GREEN where its drawn lane runs through a street
    setback its place bars vehicle access through; a worse colour stays and
    carries the flag. Adds nothing twice."""
    plan = s.drawing
    if not plan or not plan.get("fits"):
        return s
    place = place_for(s.lot.layer_id, s.lot.zone)
    if place is None:
        return s
    edges = getattr(s, "street_edges", None) or s.lot.edges
    ring = plan.get("lane")
    if edges is None or not edges.edges or not ring or len(ring) < 4:
        return s
    from shapely.geometry import Polygon

    lane = Polygon(ring)
    if not lane.is_valid:
        lane = lane.buffer(0)
    hit = barred_lines(edges, lane, place.depth_ft, place)
    if not hit:
        return s
    from flats.score.screen import Triage

    longest = max(e.length_ft for e in hit)
    flag = flag_plan.Flag(
        FLAG,
        flag_plan.LOT,
        REASON,
        source=(
            f"the drive lane runs within {place.depth_ft:g} ft of a {longest:.0f} ft street line "
            f"not read clear of an RF-RM2/RMP zone across the street, on a lot with more than one "
            f"frontage ({place.quote}); not measured: {place.unmeasured}"
        ),
    )

    def ask(x: Any) -> Any:
        if any(f.code == FLAG for f in x.flags):
            return x
        reasons = x.reasons if REASON in x.reasons else (*x.reasons, REASON)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        return dataclasses.replace(x, triage=triage, reasons=tuple(reasons), flags=(*x.flags, flag))

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


__all__ = [
    "CONFIG",
    "FLAG",
    "REASON",
    "Place",
    "barred_lines",
    "checked",
    "entry_clear",
    "entry_line",
    "free_zone",
    "load",
    "place_for",
    "transit_lines",
    "unbarred",
]
