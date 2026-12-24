"""Which transit service the street beside each street lot line carries.

Beaverton picks a site's Primary Frontage by transit first: BDC 60.05.15.6.A.1
(60.05/60.05.15.txt#L93-L98), "The Primary Frontage shall be determined in
order of importance as follows: a. Street with Frequent Transit Service b.
Street with non-frequent transit service c. Street with the highest
classification, (excepting those with freeway or principal arterial
functional classifications) d. A Primary Accessway". Until this module FLATS
held no transit per street, so a lot on two streets owed the 60 percent on
every street for GREEN and was held on ``MEASURE-FRONTAGE-STREET`` between
(the census's 285 lots, about 120 of them in Beaverton's commercial and
multiple-use zones).

Chapter 90 defines the first: "Frequent Transit Service. Transit service,
inclusive of both bus and rail transit, arriving with a scheduled frequency
of at least four times an hour during peak service"
(bdc.90.definitions.txt#L1091-L1092). The only layer is Metro's RLIS copy of
TriMet's route lines (``transit_routes``: bus, MAX, WES, streetcar, tram),
whose FREQUENT flag is TriMet's Frequent Service -- every 15 minutes or
better most of the day. A flagged line is frequent by Beaverton's measure
too; an unflagged one may still be (peak-only service, or two routes sharing
a street), so it is read as transit of a frequency not known.

**Per street lot line**, the corridor reading (:mod:`flats.geom.corridor`):
the street a line abuts is the nearest parallel centreline beside it, and a
route is on that street when a route line runs abreast of the point and
within :data:`~flats.geom.corridor.COINCIDE_FT` of the centreline. Four
answers:

* :data:`FREQUENT` -- every sample point is on a street a flagged route runs
  along (the strict reading: never the drawn line alone);
* :data:`TRANSIT` -- every sample point is on a street some route runs
  along, and the line is surely off every flagged route;
* :data:`NO_TRANSIT` -- the line is surely off every route: none drawn within
  :data:`~flats.geom.corridor.CORRIDOR_REACH_FT`, or every sample placed on a
  street no route runs along and no route drawn abreast of it;
* None -- anything else (a route that turns part way along the line, a
  point no centreline explains): unread.

The screen asks a whole street (:func:`flats.ingest.quadfit.street_line_transit`)
and holds the primary only where the order decides it on what was read
(:func:`flats.score.screen._transit_primary`).

What it does not see: a bus route not in Metro's copy (TriMet only: no
SMART, no private shuttles), and a schedule change since the copy. A street
whose route was dropped reads as transit, one a new route took reads as
none; the monthly probe dates the layer.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from flats.geom.corridor import (
    CORRIDOR_REACH_FT,
    FRONT_REACH_FT,
    STREET_CLASS,
    CorridorMap,
    Lines,
    _dataset_path,
    off_corridor,
    on_corridor,
)
from flats.geom.street_class import _is_alley, _street_label, load_roads
from flats.geom.transit import ROUTES_KEY

#: The places whose code orders the primary frontage by transit
#: (``building_frontage_corner: transit_then_class``). Only these lots are read.
SERVES: tuple[str, ...] = ("or/washington/beaverton",)

#: A street a route TriMet flags Frequent Service runs along.
FREQUENT = "F"
#: A street some route runs along, none of them flagged frequent.
TRANSIT = "T"
#: A street no route runs along.
NO_TRANSIT = "N"
STATES: frozenset[str] = frozenset({FREQUENT, TRANSIT, NO_TRANSIT})

_TRUE = frozenset({"TRUE", "T", "Y", "YES", "1"})


@dataclass(frozen=True)
class TransitStreets:
    """The two route maps a street lot line is read against."""

    frequent: CorridorMap
    every: CorridorMap


def _flag(value: Any) -> bool:
    return str(value).strip().upper() in _TRUE


def build(
    routes: Iterable[dict[str, Any]],
    streets: Iterable[dict[str, Any]],
    bounds: tuple[float, float, float, float] | None = None,
) -> TransitStreets | None:
    """The route maps from GeoJSON features: every route line, and the flagged
    ones, read against the street centrelines (alleys left out: an alley is
    not a street a route runs along, nor one a lot line may take as its
    street). ``bounds`` (feet) keeps only the streets inside; None where
    there is no route or no street."""
    from shapely.geometry import box, shape

    area = box(*bounds) if bounds is not None else None
    lines: list[Any] = []
    names: list[str] = []
    for f in streets:
        props = f.get("properties") or {}
        if not f.get("geometry") or _is_alley(props):
            continue
        g = shape(f["geometry"])
        if area is not None and not g.intersects(area):
            continue
        lines.append(g)
        names.append(_street_label(props))
    return _on(routes, lines, names)


def _on(routes: Iterable[dict[str, Any]], lines: list[Any], names: list[str]) -> TransitStreets | None:
    """The route maps read against the streets ``lines``."""
    from shapely.geometry import shape

    every: list[Any] = []
    frequent: list[Any] = []
    for f in routes:
        if not f.get("geometry"):
            continue
        g = shape(f["geometry"])
        every.append(g)
        if _flag((f.get("properties") or {}).get("FREQUENT")):
            frequent.append(g)
    if not every or not lines:
        return None
    net = Lines.build(lines, names)
    return TransitStreets(
        frequent=CorridorMap.from_lines("transit_frequent_street", SERVES, frequent, None, net),
        every=CorridorMap.from_lines("transit_street", SERVES, every, None, net),
    )


def load(sources: Path, bounds: tuple[float, float, float, float]) -> TransitStreets | None:
    """The route maps from an acquire snapshot, the streets cut to ``bounds``;
    None where the snapshot lacks the routes or the streets (every line is
    then unread, and the primary unheld)."""
    from flats.ingest.delta import iter_features

    manifest_path = sources / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    entry = (manifest.get("datasets") or {}).get(ROUTES_KEY) or {}
    if entry and entry.get("status") not in ("acquired", "present"):
        return None
    routes = _dataset_path(sources, manifest, ROUTES_KEY)
    roads = load_roads(sources) if routes.is_file() else None
    if roads is None:
        return None
    return _held(iter_features(routes), roads, bounds)


def _held(routes: Iterable[dict[str, Any]], roads: Any, bounds: tuple[float, float, float, float]) -> TransitStreets | None:
    """:func:`build` on Metro's street file as :func:`load_roads` holds it."""
    import shapely

    inside = shapely.intersects(roads.lines.array, shapely.box(*bounds))
    at = [i for i, (near, alley) in enumerate(zip(inside.tolist(), roads.alleys)) if near and not alley]
    return _on(routes, [roads.lines.lines[i] for i in at], [roads.labels[i] for i in at])


def edge_transit(edge: Sequence[Any], maps: TransitStreets) -> str | None:
    """One street lot line ``(x1, y1, x2, y2, ...)``: :data:`FREQUENT`,
    :data:`TRANSIT`, :data:`NO_TRANSIT`, or None where unread."""
    e = [float(v) for v in edge[:4]]
    if on_corridor(e, maps.frequent, strict=True):
        return FREQUENT
    if off_corridor(e, maps.every):
        return NO_TRANSIT
    if on_corridor(e, maps.every, strict=True) and off_corridor(e, maps.frequent):
        return TRANSIT
    return None


def read(edges: Iterable[Sequence[Any]], maps: TransitStreets) -> list[list[Any]]:
    """Every street line of one lot (s4's ``[x1, y1, x2, y2, cls]``) as
    ``[x1, y1, x2, y2, state]``, for :func:`flats.ingest.quadfit.lot_edges` to
    find by the line's coordinates."""
    return [
        [*e[:4], edge_transit(e, maps)]
        for e in edges
        if len(e) >= 5 and e[4] == STREET_CLASS
    ]


def bounds_of(rows_edges: Iterable[Sequence[Sequence[Any]]]) -> tuple[float, float, float, float] | None:
    """The box around every street line given, grown by the reach a line is
    read to (the street beside it, and the route beside that street)."""
    xs: list[float] = []
    ys: list[float] = []
    for edges in rows_edges:
        for e in edges:
            xs += [float(e[0]), float(e[2])]
            ys += [float(e[1]), float(e[3])]
    if not xs:
        return None
    reach = CORRIDOR_REACH_FT + FRONT_REACH_FT
    return (min(xs) - reach, min(ys) - reach, max(xs) + reach, max(ys) + reach)
