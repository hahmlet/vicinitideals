"""Which of an unincorporated Clackamas lot's streets is a major transit street.

ZDO 1005.02(E) asks half the development site's street frontage to have
buildings at the minimum front setback line, and (E)(3) says on which street
when there are several (or/clackamas/_unincorporated/1005/1005.02.txt#L56-L62):
"If a development has frontage on more than one street, Subsection 1005.02(E)
must be met on only one frontage, as follows: a. If one of the streets is a
major transit street, the standard shall be met on that street. b. If neither
or both are a major transit street, then the standard shall be met on the
street with the higher functional classification. c. If neither
1005.02(E)(3)(a) or (b) applies, then the standard shall be met on the longest
frontage."

ZDO 202 defines the street (zdo.202.definitions.txt#L331): "MAJOR TRANSIT
STREET: A street with a Frequent Service Bus Line, as identified on
Comprehensive Plan Map 5-8a, Transit, Urban; existing or planned High Capacity
Transit, as identified on Comprehensive Plan Map 5-8c, High Capacity Transit
(HCT) System Plan; or both."

No GIS layer carries the designation (scouted 2026-12-10). Both maps are PDFs,
each printed "Last Amended March 1, 2014". The code adopts the maps, so the
maps govern, not today's TriMet routes: a route TriMet has since made frequent
is not a major transit street until the county amends the map, and one it has
cut still is. Two held files, under ``flats/config/areas`` (their ``source``
says how they were made):

* :data:`TRACED` -- the Metro centrelines Map 5-8a's Frequent Service line
  follows where it reaches unincorporated land: SE McLoughlin Blvd (99E) from
  Milwaukie to the Oregon City Transit Center and SE 82nd Ave from the map's
  north edge to the turn into Clackamas Town Center. Traced by name.
* :data:`UNCLASSIFIED` -- every line that may make a street a major transit
  street but is not placed on one surely: the rest of the Frequent Service
  line, the MAX and WES lines of both maps, and Map 5-8c's planned High
  Capacity Transit Corridors (drawn as corridors, not alignments), with the
  centrelines beside them; and the centrelines running beside the traced
  streets (frontage roads, the other carriageway). A lot line beside one
  reads MAYBE.

Map 5-8a's legend draws no planned bus line ("TriMet Frequent Service" only),
so the definition's first limb has nothing planned to read. Its second limb
counts planned HCT; no corridor is placed on a street, so each stays MAYBE.

**Per street lot line** (:func:`edge_state`, on
:class:`flats.geom.pdx_transit.TransitMap`'s lines): TRANSIT where half its
sample points front a traced street (the nearest line of either file
parallel and within :data:`MAJOR_REACH_FT`), CLEAR where no line of either
file runs near any point within ``CLEAR_FT`` at less than ``CROSS_DEG``,
MAYBE otherwise -- written to the street
line as :data:`MAJOR`, :data:`flats.geom.transit_streets.NO_TRANSIT`, or None
(unread). A lot outside the part of the county both maps draw (``frame`` in
the traced file's source) is not read at all.

:func:`flats.score.screen._major_transit_primary` turns the readings into the
one street (E)(3) names, where it names one on what was read.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from flats.geom.corridor import MIN_SHARE, SAMPLES, STREET_CLASS, _abreast, _along
from flats.geom.edges import bearing_deg, bearing_delta
from flats.geom.pdx_transit import CLEAR, CLEAR_FT, CROSS_DEG, MAYBE, TRANSIT, TransitMap
from flats.geom.transit_streets import NO_TRANSIT
from flats.rules.loader import AREAS_ROOT

#: The held layers, under ``flats/config/areas``.
TRACED = "or/clackamas/_unincorporated/major-transit-streets.geojson"
UNCLASSIFIED = "or/clackamas/_unincorporated/major-transit-streets-unclassified.geojson"

#: The layers whose lots are read (the bridge's ``_layer_id``).
SERVES: tuple[str, ...] = ("or/clackamas/_unincorporated",)

#: A street line on a major transit street (ZDO 202), the state written to
#: ``street_transit_json`` (:func:`flats.ingest.quadfit.street_line_transit`).
MAJOR = "M"

#: How far from a street lot line the centreline of the street it abuts may
#: run. Wider than the corridor reach (``FRONT_REACH_FT``, 60 ft): McLoughlin
#: Blvd's right-of-way puts its lot lines 60-70 ft off the centreline Metro
#: draws (13 held lots, 2026-12-10). Safe because the nearest line abreast
#: decides, and the centrelines running beside the traced streets within
#: 150 ft (frontage roads, the other carriageway) are held in
#: :data:`UNCLASSIFIED`: a lot line nearer one of those reads MAYBE.
MAJOR_REACH_FT = 75.0

#: The traced layer's codes.
CLASS_WORDS = {"FS": "Frequent Service Bus Line, Comprehensive Plan Map 5-8a"}

@dataclass(frozen=True)
class MajorTransit:
    """The two held files read as one map, and the part of the county they
    draw."""

    map: TransitMap
    frame: Any

    def covers(self, geom: Any) -> bool:
        """Whether ``geom`` lies inside the part of the county both maps draw."""
        return geom is not None and not geom.is_empty and self.frame.contains(geom)


@lru_cache(maxsize=None)
def load(traced: str = TRACED, unclassified: str = UNCLASSIFIED) -> MajorTransit:
    """The two held files (under ``flats/config/areas``)."""
    from shapely.geometry import shape

    def data(file: str) -> dict[str, Any]:
        return json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))

    t, u = data(traced), data(unclassified)
    tm = TransitMap.build(
        (
            (shape(f["geometry"]), str(f["properties"].get("StreetName") or ""), str(f["properties"].get("Transit") or ""))
            for f in t["features"]
            if f.get("geometry")
        ),
        (shape(f["geometry"]) for f in u["features"] if f.get("geometry")),
        CLASS_WORDS,
    )
    return MajorTransit(tm, shape(t["source"]["frame"]))


def _point(p: Any, own: float, tm: TransitMap) -> str:
    """One sample point of a street lot line of bearing ``own``: TRANSIT
    where the nearest line of either file abreast of it within
    :data:`MAJOR_REACH_FT` is a traced street, MAYBE where it is any other
    line (an unplaced line, or a centreline running beside a traced street:
    a frontage road, the other carriageway), or where a line of either file
    runs within ``CLEAR_FT`` at less than ``CROSS_DEG``; CLEAR otherwise."""
    best: tuple[float, int] | None = None
    for i in tm.every.near(p, MAJOR_REACH_FT):
        line = tm.every.lines[i]
        if _abreast(line, p, own, MAJOR_REACH_FT):
            d = line.distance(p)
            if best is None or d < best[0]:
                best = (d, i)
    if best is not None:
        return TRANSIT if best[1] < len(tm.transit.lines) else MAYBE
    for i in tm.every.near(p, CLEAR_FT):
        if bearing_delta(own, _along(tm.every.lines[i], p)) < CROSS_DEG:
            return MAYBE
    return CLEAR


def edge_state(edge: Sequence[Any], mt: MajorTransit) -> str | None:
    """One street lot line ``(x1, y1, x2, y2, ...)``: :data:`MAJOR` where
    ``MIN_SHARE`` of its sample points front a traced street,
    :data:`~flats.geom.transit_streets.NO_TRANSIT` where every point is
    clear, None (unread) otherwise."""
    from shapely.geometry import Point

    x1, y1, x2, y2 = (float(v) for v in edge[:4])
    if x1 == x2 and y1 == y2:
        return NO_TRANSIT
    own = bearing_deg(x1, y1, x2, y2)
    got = [
        _point(Point(x1 + (x2 - x1) * k / (SAMPLES + 1), y1 + (y2 - y1) * k / (SAMPLES + 1)), own, mt.map)
        for k in range(1, SAMPLES + 1)
    ]
    if sum(g == TRANSIT for g in got) / SAMPLES >= MIN_SHARE:
        return MAJOR
    if all(g == CLEAR for g in got):
        return NO_TRANSIT
    return None


def read(edges: Iterable[Sequence[Any]], mt: MajorTransit, lot: Any) -> list[list[Any]]:
    """Every street line of one lot (s4's ``[x1, y1, x2, y2, cls]``) as
    ``[x1, y1, x2, y2, state]``; every state None where the lot lies outside
    the maps' frame."""
    inside = mt.covers(lot)
    return [
        [*e[:4], edge_state(e, mt) if inside else None]
        for e in edges
        if len(e) >= 5 and e[4] == STREET_CLASS
    ]


__all__ = ["CLASS_WORDS", "MAJOR", "SERVES", "TRACED", "UNCLASSIFIED", "MajorTransit", "edge_state", "load", "read"]
