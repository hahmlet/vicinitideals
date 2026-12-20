"""Which of a Portland lot's lines front a transit street, off the city's map.

Four of the Centers Main Street overlay's rules (33.415.200, 300.B, 330.B,
and 340's windows with 200) turn on a *transit street*: "a street that is
classified in the Transportation System Plan as: A Major Transit Priority
Street, Transit Access Street, or Community Transit Street; or A Regional
Transitway not also classified as a Regional Trafficway" (33.910). Until
2026-11-08 the screen took every street as one, the worst case. The city
publishes the classification -- Portland Maps
``Public/Transportation_System_Plan/MapServer/3``, "Transit Classifications"
-- and two files under ``flats/config/areas`` hold it:

* :data:`TRACED` -- every segment classed MTP, TA, RT or RTMTP (7,417,
  fetched 2026-10-22; the layer has no CT rows). Regional Transitways that
  are also Regional Trafficways, or entirely underground, are kept: a line
  too many is a flag too many, never a false GREEN.
* :data:`UNCLASSIFIED` -- the segments the layer gives no class (``UNK``, or
  blank; 210, fetched 2026-11-08). A line beside one may be on a transit
  street.

The layer census of 2026-11-08 (``UNCLASSIFIED``'s ``source.note``) counts
exactly the 7,417 transit segments the first file holds, so a street the
two files leave out is one the plan classes Local Service Transit, No
Transit Class, or does not draw: by 33.910's own words, not a transit street.

**A street lot line, at points along it** (:data:`~flats.geom.corridor.SAMPLES`,
ends excluded), reads:

* :data:`TRANSIT` where a transit segment runs abreast of the point, parallel
  and within :data:`~flats.geom.corridor.FRONT_REACH_FT` (the street the line
  abuts, :func:`flats.geom.corridor._fronted`);
* :data:`CLEAR` where no segment of either file lies within :data:`CLEAR_FT`
  of the point at a bearing closer than :data:`CROSS_DEG` to the line's own --
  a segment crossing it more steeply is the cross street at a corner, which
  this line does not front;
* :data:`MAYBE` otherwise.

A line is TRANSIT where at least :data:`~flats.geom.corridor.MIN_SHARE` of its
points are, CLEAR only where every point is, and MAYBE otherwise; a street
(one of :func:`flats.fit.frontage.street_chains`) is TRANSIT where any of its
lines is, CLEAR where every one is. A lot line the lot's edges do not call a
street line, with a segment of either file abreast of it within
``FRONT_REACH_FT``, may be a street line nothing drew: the lot is then never
read as fronting no transit street.

**Within 100 ft** (33.415.300.B) is read on the drawn building (the houses the
section bars), or the lot where nothing is drawn: clear where it lies beyond
:data:`BAN_CLEAR_FT` of every segment of either file -- 100 ft past the widest
a street can sit from its centreline (``CORRIDOR_REACH_FT``) -- and within,
short of that, wherever a street line of the lot reads TRANSIT.

**The multi-dwelling maximum setback** (Table 120-4, "Transit Street or
Pedestrian District", PCC 33.120.220.C.1; FOLLOWUPS 205 item 1) reaches a
street of the lot on this map or, for a site in a Pedestrian District, every
street (:func:`front_max_reach`). The districts are the plan's own polygons,
:data:`PEDESTRIAN` (43, fetched 2026-11-27). A lot inside or touching one owes
the maximum on every street; a lot clear of every district owes it on each
street the map does not read CLEAR. A lot line the edges do not call a street
line with a segment of either file abreast of it (``hidden``) may be a transit
street nothing measured: the screen then holds the lot out of GREEN.

**Sandy** (:func:`front_max_map`, lane sandy-transit, 2026-12-04). SDC
17.82.10: "A transit street is defined as any street designated as a
collector or arterial, or other streets meeting the 'transit street'
definition in the 2020 Sandy Transit Master Plan"
(or/clackamas/sandy/17.82/17.82.10.txt#L5). Its 25 ft entrance (17.82.20 A.2
with B) is the maximum front setback this map limits. The 2023 TSP's Figure
13 is a picture, traced onto Metro's centrelines into :data:`SANDY_TRACED`
(principal arterial, minor arterial, collector; planned lines included); the
TSP reads every other city street local (tsp.2023.functional-class.txt
#L43-L45). The 2020 plan prints no definition of its own -- it reports the
2009 plan's "any street down which existing or planned fixed route transit
runs" and calls collectors and arterials "a reasonable interpretation"
(tmp.2020.transit-street.txt#L1-L15) -- so every bus route the two published
GTFS feeds draw is held as MAYBE, in :data:`SANDY_UNCLASSIFIED`, with the
figure's coloured strokes no centreline matched and the centrelines its
colours only partly cover. Sandy has no Pedestrian District
(:data:`NO_DISTRICTS`).

**Otherwise only Portland.** The map is the city's plan; the unincorporated pockets the
city's zoning answers (:data:`flats.geom.pdx_overlays.ANSWERS`) and a lot off
the map's extent are not read (:func:`read` gives None), and every street
there is still taken as a transit street.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from flats.geom.corridor import CORRIDOR_REACH_FT, FRONT_REACH_FT, MIN_SHARE, SAMPLES, Lines, _along, _fronted
from flats.geom.edges import bearing_deg, bearing_delta
from flats.rules.loader import AREAS_ROOT

#: The held layer, under ``flats/config/areas``.
TRACED = "or/multnomah/portland/transit-streets.geojson"
UNCLASSIFIED = "or/multnomah/portland/transit-streets-unclassified.geojson"
#: The plan's Pedestrian Districts (Portland Maps
#: ``Public/Transportation_System_Plan/MapServer/16``), under ``flats/config/areas``.
PEDESTRIAN = "or/multnomah/portland/pedestrian-districts.geojson"
#: The map's source, said on the flags.
SOURCE = "the city's Transportation System Plan transit classification map (Portland Maps, fetched 2026-10-22)"

#: The one jurisdiction the map reads (the bridge's ``jurisdiction``).
SERVES = "portland"

#: Sandy's transit streets (module docstring), under ``flats/config/areas``,
#: and the bridge's spelling of the city.
SANDY_TRACED = "or/clackamas/sandy/transit-streets.geojson"
SANDY_UNCLASSIFIED = "or/clackamas/sandy/transit-streets-unclassified.geojson"
SANDY = "sandy"
#: Sandy's traced classes, as the TSP names them (Figure 13's legend).
SANDY_CLASS_WORDS = {"PA": "Principal Arterial", "MA": "Minor Arterial", "C": "Collector"}

TRANSIT = "transit"
CLEAR = "clear"
MAYBE = "maybe"

#: How far from a point of a street lot line a segment still may be the
#: street the line abuts: the corridor maps' reach, wide enough for Barbur's
#: divided lanes.
CLEAR_FT = CORRIDOR_REACH_FT
#: A segment crossing a lot line at more than this is a cross street.
CROSS_DEG = 60.0
#: 33.415.300.B's 100 ft, from the street's edge, read from its centreline.
BAN_FT = 100.0
BAN_CLEAR_FT = BAN_FT + CORRIDOR_REACH_FT

#: The layer's ``Transit`` codes, as the plan names them.
CLASS_WORDS = {
    "MTP": "Major Transit Priority Street",
    "TA": "Transit Access Street",
    "CT": "Community Transit Street",
    "RT": "Regional Transitway",
    "RTMTP": "Regional Transitway / Major Transit Priority Street",
}


@dataclass(frozen=True)
class TransitMap:
    """The transit segments, the unclassified ones, and both together."""

    transit: Lines
    words: tuple[str, ...]
    unclassified: Lines
    every: Lines
    bounds: tuple[float, float, float, float]

    @classmethod
    def build(
        cls,
        transit: Iterable[tuple[Any, str, str]],
        unclassified: Iterable[Any] = (),
        words: dict[str, str] | None = None,
    ) -> TransitMap:
        """``transit`` as (line, street name, Transit code); ``words`` names
        the codes (Portland's :data:`CLASS_WORDS` by default)."""
        words = CLASS_WORDS if words is None else words
        rows = [(g, n, c) for g, n, c in _parts3(transit)]
        loose = [g for g in _parts(unclassified)]
        every = [g for g, _, _ in rows] + loose
        import shapely

        box = shapely.total_bounds(every) if every else (0.0, 0.0, 0.0, 0.0)
        return cls(
            Lines.build([g for g, _, _ in rows], [n for _, n, _ in rows]),
            tuple(f"{n or 'an unnamed street'} ({words.get(c, c)})" for _, n, c in rows),
            Lines.build(loose),
            Lines.build(every),
            tuple(float(v) for v in box),  # type: ignore[arg-type]
        )

    def covers(self, geom: Any) -> bool:
        """Whether ``geom`` lies within the map's extent."""
        x0, y0, x1, y1 = geom.bounds
        bx0, by0, bx1, by1 = self.bounds
        return x0 >= bx0 and y0 >= by0 and x1 <= bx1 and y1 <= by1

    def point(self, p: Any, own: float, *, street: bool = True) -> tuple[str, int | None]:
        """One sample point of a lot line of bearing ``own``: its reading and
        the transit segment it fronts. ``street`` False reads a line the
        edges do not call a street line: MAYBE where a segment of either file
        is abreast of it, CLEAR otherwise."""
        s = _fronted(p, own, self.transit)
        if s is not None:
            return (TRANSIT if street else MAYBE), s
        if _fronted(p, own, self.unclassified) is not None:
            return MAYBE, None
        if not street:
            return CLEAR, None
        for i in self.every.near(p, CLEAR_FT):
            if bearing_delta(own, _along(self.every.lines[i], p)) < CROSS_DEG:
                return MAYBE, None
        return CLEAR, None

    def line(self, edge: Any, *, street: bool = True) -> tuple[str, frozenset[int]]:
        """One lot line (an :class:`flats.geom.edges.Edge`): its reading and
        the transit segments it fronts."""
        from shapely.geometry import Point

        x1, y1, x2, y2 = float(edge.x1), float(edge.y1), float(edge.x2), float(edge.y2)
        if x1 == x2 and y1 == y2:
            return CLEAR, frozenset()
        own = float(edge.bearing_deg)
        got = [
            self.point(
                Point(x1 + (x2 - x1) * k / (SAMPLES + 1), y1 + (y2 - y1) * k / (SAMPLES + 1)),
                own,
                street=street,
            )
            for k in range(1, SAMPLES + 1)
        ]
        hits = frozenset(s for r, s in got if r == TRANSIT and s is not None)
        if sum(r == TRANSIT for r, _ in got) / SAMPLES >= MIN_SHARE:
            return TRANSIT, hits
        if all(r == CLEAR for r, _ in got):
            return CLEAR, frozenset()
        return MAYBE, frozenset()

    def clear_of(self, geom: Any, distance: float) -> bool:
        """Whether ``geom`` lies beyond ``distance`` of every segment."""
        return not self.every.near(geom, distance)


@dataclass(frozen=True)
class Frontage:
    """What the map says of one lot."""

    #: 33.415.200's "frontage on a transit street": TRANSIT, CLEAR or MAYBE.
    fronts: str
    #: Each street of :func:`flats.fit.frontage.street_chains`, in order.
    streets: tuple[str, ...]
    #: 33.415.300.B's "within 100 feet of a transit street".
    near: str
    #: The transit streets the lot fronts, as the plan names them.
    names: tuple[str, ...] = ()

    def words(self) -> str:
        """The reading said in a clause, for a flag's source."""
        if self.fronts == TRANSIT:
            return f"the lot fronts {', '.join(self.names)} on {SOURCE}"
        if self.near == CLEAR:
            return f"no transit street lies within {BAN_FT:.0f} ft of the lot on {SOURCE}"
        return f"{SOURCE} does not settle every street of the lot, so each unsettled one is taken as one"


def _parts(geoms: Iterable[Any]) -> Iterable[Any]:
    for g in geoms:
        if g is None or g.is_empty:
            continue
        yield from (getattr(g, "geoms", None) or (g,))


def _parts3(rows: Iterable[tuple[Any, str, str]]) -> Iterable[tuple[Any, str, str]]:
    for g, n, c in rows:
        for part in _parts((g,)):
            yield part, n, c


@lru_cache(maxsize=None)
def load(traced: str = TRACED, unclassified: str = UNCLASSIFIED) -> TransitMap:
    """The two held files (under ``flats/config/areas``)."""
    from shapely.geometry import shape

    def feats(file: str) -> list[dict[str, Any]]:
        data = json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))
        return [f for f in data["features"] if f.get("geometry")]

    return TransitMap.build(
        (
            (shape(f["geometry"]), str(f["properties"].get("StreetName") or ""), str(f["properties"].get("Transit") or ""))
            for f in feats(traced)
        ),
        (shape(f["geometry"]) for f in feats(unclassified)),
        SANDY_CLASS_WORDS if traced == SANDY_TRACED else CLASS_WORDS,
    )


@dataclass(frozen=True)
class Districts:
    """The plan's Pedestrian Districts: each one's name and shape."""

    names: tuple[str, ...]
    shapes: tuple[Any, ...]

    def touching(self, geom: Any) -> tuple[str, ...]:
        """The districts ``geom`` lies in or touches, by name."""
        return tuple(n for n, g in zip(self.names, self.shapes, strict=True) if g.intersects(geom))

    def inside(self, geom: Any) -> bool:
        """Whether ``geom`` lies within the districts, short of a sliver
        (:data:`INSIDE_SHARE` of its area) a boundary drawn a little off the
        lot line leaves outside. A lot that only touches one may lie outside
        it, where the code reads it otherwise (PCC 33.120.220.C.1.b-c)."""
        from shapely.ops import unary_union

        hit = [g for g in self.shapes if g.intersects(geom)]
        if not hit or geom.is_empty or geom.area <= 0:
            return False
        return geom.difference(unary_union(hit)).area <= INSIDE_SHARE * geom.area


#: The share of a lot's area that may lie outside a Pedestrian District for
#: the lot still to be read as in it (:meth:`Districts.inside`).
INSIDE_SHARE = 0.005


@lru_cache(maxsize=None)
def load_districts(file: str = PEDESTRIAN) -> Districts:
    """The held district file (under ``flats/config/areas``)."""
    from shapely.geometry import shape

    data = json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))
    feats = [f for f in data["features"] if f.get("geometry")]
    return Districts(
        tuple(str(f["properties"].get("PedDistrictName") or "") for f in feats),
        tuple(shape(f["geometry"]) for f in feats),
    )


#: No Pedestrian District: a city whose transit-street rule has none (Sandy).
NO_DISTRICTS = Districts((), ())


def front_max_map(jurisdiction: object) -> tuple[TransitMap, Districts] | None:
    """The transit map and districts a maximum front setback held only on a
    transit street (``setback_front_max_streets: transit_or_district`` or
    ``transit_else_one``) is read off, for a lot of ``jurisdiction`` (the
    bridge's spelling); None where no map is held, and every street is held.
    Portland's TSP map and Pedestrian Districts; Sandy's traced TSP Figure 13
    with its bus routes, and no district (module docstring)."""
    if jurisdiction == SERVES:
        # Through the overlay module's own accessor, which the main street
        # rules read too (:func:`flats.geom.pdx_overlays.transit_map`).
        from flats.geom import pdx_overlays

        tm = pdx_overlays.transit_map(jurisdiction)
        return None if tm is None else (tm, load_districts())
    if jurisdiction == SANDY:
        return load(SANDY_TRACED, SANDY_UNCLASSIFIED), NO_DISTRICTS
    return None


def front_max_reach(
    tm: TransitMap | None,
    districts: Districts | None,
    lot: Any,
    chains: Sequence[Sequence[Any]],
    edges: Any,
) -> tuple[tuple[bool, ...] | None, bool]:
    """Which of the lot's streets (``chains``, each a run of
    :class:`flats.geom.edges.Edge`, in the order the maximum front setback
    measures them) Table 120-4's multi-dwelling maximum may reach, and
    whether a lot line nothing calls a street line may be a transit street
    (``hidden``).

    PCC 33.120.220.C.1: the maximum applies "on a transit street or in a
    Pedestrian District"; outside a district it is met on the transit
    street frontages (C.1.b), inside one on all street frontages (C.1.c).
    A lot in or touching a district reaches every street; any other lot
    the streets the map does not read CLEAR (a MAYBE street may be one).
    A street read MAYBE only because a transit street another of the lot's
    own streets fronts runs within reach of it, with the lot itself between,
    is CLEAR (:func:`_behind_only`, as :func:`front_max_classes` reads it;
    pdx-measure-leftovers 2026-12-09): a through lot's far local street does
    not front the near street's transit line.
    ``(None, False)`` where the maps do not reach the lot: nothing here
    says which street, and every one is held."""
    if tm is None or districts is None or lot is None or lot.is_empty or not tm.covers(lot):
        return None, False
    in_chain = {id(e) for chain in chains for e in chain}
    others = [e for e in getattr(edges, "edges", ()) or () if id(e) not in in_chain]
    hidden = any(
        not e.alley and tm.line(e, street=False)[0] != CLEAR for e in others
    )
    if districts.touching(lot):
        return tuple(True for _ in chains), hidden
    read = [[tm.line(e) for e in chain] for chain in chains]
    fronted = frozenset(i for got in read for r, hits in got if r == TRANSIT for i in hits)
    out = []
    for got, chain in zip(read, chains, strict=True):
        if all(r == CLEAR for r, _ in got):
            out.append(False)
        elif any(r == TRANSIT for r, _ in got):
            out.append(True)
        else:
            out.append(not (fronted and all(_behind_only(tm, e, fronted, lot) for e in chain)))
    return tuple(out), hidden


#: A street read TRANSIT only on Regional Transitway segments is a transit
#: street only where it is not also a Regional Trafficway (33.910.030,
#: ``33.910/33.910.030.txt#L1014-L1017``), which the map does not say.
RT_ALONE = "(Regional Transitway)"


def certain_transit(tm: TransitMap, chain: Sequence[Any]) -> bool:
    """Whether a street (``chain``) the map reads TRANSIT is a transit street
    on every reading: one of its lines fronts a segment classed other than a
    Regional Transitway alone (:data:`RT_ALONE`)."""
    for e in chain:
        reading, hits = tm.line(e)
        if reading == TRANSIT and any(not tm.words[i].endswith(RT_ALONE) for i in hits):
            return True
    return False


def front_max_classes(
    tm: TransitMap | None, lot: Any, chains: Sequence[Sequence[Any]]
) -> tuple[str, ...] | None:
    """Each of the lot's streets (``chains``, in the order the maximum front
    setback measures them) on the map: :data:`TRANSIT` where any of its lines
    is, :data:`CLEAR` where every one is, :data:`MAYBE` otherwise (the module
    docstring's street reading). None where the map does not reach the lot.

    Read for the commercial maximum's choice of street on a through lot or a
    site on three or more streets (PCC 33.130.215.C.2.c, "the streets with the
    highest transit street classifications"): a TRANSIT street is classed
    Major Transit Priority, Transit Access or a Regional Transitway, and a
    CLEAR one is none of these (Local Service Transit, no class, or not
    drawn), so a TRANSIT street outranks every CLEAR one."""
    if tm is None or lot is None or lot.is_empty or not tm.covers(lot):
        return None
    read = [[tm.line(e) for e in chain] for chain in chains]
    out = []
    for got in read:
        if any(r == TRANSIT for r, _ in got):
            out.append(TRANSIT)
        elif got and all(r == CLEAR for r, _ in got):
            out.append(CLEAR)
        else:
            out.append(MAYBE)
    # A street read MAYBE only because a transit street another of the lot's
    # streets fronts runs within reach of it, with the lot itself between, is
    # CLEAR: a through lot's far street does not front the near one's transit
    # street (:func:`_behind_only`).
    fronted = frozenset(i for got in read for r, hits in got if r == TRANSIT for i in hits)
    if fronted:
        out = [
            CLEAR if c == MAYBE and all(_behind_only(tm, e, fronted, lot) for e in chain) else c
            for c, chain in zip(out, chains, strict=True)
        ]
    return tuple(out)


#: How far a sight line from a lot line to a street must run inside the lot
#: before the lot is taken to stand between them (:func:`_behind_only`).
BEHIND_FT = 10.0


def _behind_only(tm: TransitMap, edge: Any, fronted: frozenset[int], lot: Any) -> bool:
    """Whether every sample point of ``edge`` reads CLEAR once the transit
    segments in ``fronted`` (fronted by another street line of the same lot)
    are set aside where the lot stands between the point and them: a sight
    line from the point to the segment's nearest point runs at least
    :data:`BEHIND_FT` inside the lot. Any other segment abreast, an
    unclassified one fronted, or a transit one fronted keeps the point's own
    reading (:meth:`TransitMap.point`)."""
    from shapely.geometry import LineString, Point
    from shapely.ops import nearest_points

    x1, y1, x2, y2 = float(edge.x1), float(edge.y1), float(edge.x2), float(edge.y2)
    if x1 == x2 and y1 == y2:
        return True
    own = float(edge.bearing_deg)
    inner = lot.buffer(-0.01)
    for k in range(1, SAMPLES + 1):
        p = Point(x1 + (x2 - x1) * k / (SAMPLES + 1), y1 + (y2 - y1) * k / (SAMPLES + 1))
        if _fronted(p, own, tm.transit) is not None or _fronted(p, own, tm.unclassified) is not None:
            return False
        for i in tm.every.near(p, CLEAR_FT):
            line = tm.every.lines[i]
            if bearing_delta(own, _along(line, p)) >= CROSS_DEG:
                continue
            if i not in fronted:
                return False
            sight = LineString([(p.x, p.y), nearest_points(p, line)[1].coords[0]])
            if sight.intersection(inner).length < BEHIND_FT:
                return False
    return True


def read(tm: TransitMap | None, lot: Any, edges: Any, building: Any | None = None) -> Frontage | None:
    """The map's reading for one lot (EPSG:2913) and its edges; None where
    the map does not reach it (no map, no lot, off its extent): every street
    is then taken as a transit street."""
    if tm is None or lot is None or lot.is_empty or not tm.covers(lot):
        return None
    from flats.fit.frontage import street_chains

    chains = street_chains(edges) if edges is not None else ()
    in_chain = {id(e) for chain in chains for e in chain}
    streets: list[str] = []
    fronted: set[int] = set()
    for chain in chains:
        got = [tm.line(e) for e in chain]
        for _, hits in got:
            fronted |= hits
        kinds = {r for r, _ in got}
        streets.append(TRANSIT if TRANSIT in kinds else CLEAR if kinds == {CLEAR} else MAYBE)
    others = [e for e in getattr(edges, "edges", ()) if id(e) not in in_chain]
    hidden = any(tm.line(e, street=False)[0] != CLEAR for e in others)
    outline = building if building is not None and not building.is_empty else lot
    far = tm.clear_of(outline, BAN_CLEAR_FT)
    lot_far = tm.clear_of(lot, BAN_CLEAR_FT)
    if lot_far:
        streets = [CLEAR] * len(streets)
    if TRANSIT in streets:
        fronts = TRANSIT
    elif lot_far or (chains and set(streets) == {CLEAR} and not hidden):
        fronts = CLEAR
    else:
        fronts = MAYBE
    near = CLEAR if far else TRANSIT if fronts == TRANSIT else MAYBE
    names = tuple(sorted({tm.words[i] for i in fronted}))
    return Frontage(fronts, tuple(streets), near, names)


#: Places whose code widens a yard on a "collector or arterial street" and
#: whose traced TSP map is the one read for it (the ``local_street`` fact,
#: :func:`flats.ingest.quadfit.with_local_street`): Sandy SDC 17.80.20, "a
#: minimum setback of 20 ft from the property line on a collector or arterial
#: street" (or/clackamas/sandy/17.80/17.80.20.txt#L4-L5), with the zone's 10 ft
#: front and street-side yards on every other street. The same traced Figure
#: 13 the 17.82 transit-street rule reads (FOLLOWUPS 53(f), 2026-12-13).
LOCAL_STREET_MAPS: dict[str, tuple[str, str]] = {
    "or/clackamas/sandy": (SANDY_TRACED, SANDY_UNCLASSIFIED),
}


@dataclass(frozen=True)
class _Line:
    """A lot line as :meth:`TransitMap.line` reads it."""

    x1: float
    y1: float
    x2: float
    y2: float
    bearing_deg: float


def street_lines_read(
    layer_id: str | None,
    lot: Any,
    edges: Sequence[Sequence[object]],
    street_class: str,
) -> tuple[str, ...] | None:
    """How the place's traced TSP map (:data:`LOCAL_STREET_MAPS`) reads each
    street line of one lot, from s4's ``edges_json`` (``[x1, y1, x2, y2,
    cls]``, a street line's ``cls`` being ``street_class``): :data:`TRANSIT`
    (a drawn collector or arterial), :data:`CLEAR` (no drawn, partly drawn or
    bus-route line near it) or :data:`MAYBE`, in edge order.

    None where no map serves the place, the lot lies off the map's extent,
    the lot has no street line, or a line nothing calls a street line has a
    drawn line abreast of it (a street nothing measured may run there)."""
    files = LOCAL_STREET_MAPS.get(str(layer_id or ""))
    if files is None or lot is None or lot.is_empty:
        return None
    tm = load(*files)
    if not tm.covers(lot):
        return None
    streets: list[_Line] = []
    others: list[_Line] = []
    for e in edges:
        if len(e) < 5:
            continue
        x1, y1, x2, y2 = (float(v) for v in e[:4])  # type: ignore[arg-type]
        line = _Line(x1, y1, x2, y2, bearing_deg(x1, y1, x2, y2))
        (streets if e[4] == street_class else others).append(line)
    if not streets:
        return None
    if any(tm.line(o, street=False)[0] != CLEAR for o in others):
        return None
    return tuple(tm.line(s)[0] for s in streets)


__all__ = [
    "BAN_CLEAR_FT",
    "CLEAR",
    "CLEAR_FT",
    "CROSS_DEG",
    "LOCAL_STREET_MAPS",
    "Districts",
    "Frontage",
    "MAYBE",
    "NO_DISTRICTS",
    "PEDESTRIAN",
    "SANDY",
    "SANDY_CLASS_WORDS",
    "SANDY_TRACED",
    "SANDY_UNCLASSIFIED",
    "SERVES",
    "TRANSIT",
    "TRACED",
    "TransitMap",
    "UNCLASSIFIED",
    "front_max_map",
    "front_max_classes",
    "front_max_reach",
    "load",
    "load_districts",
    "read",
    "street_lines_read",
]
