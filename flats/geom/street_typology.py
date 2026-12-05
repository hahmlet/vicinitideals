"""Which Beaverton Downtown street type each of a lot's streets is.

BDC 70.15.15 sorts every street of the Downtown Design District into a type
on **Figure 70.15.15.1, the Street Typology Diagram** (Loop, Commercial,
Connector, Major, Local), and two provisions the screen reads turn on it:

* Table 70.20.05.4.A **S1**, the building's share of each street frontage,
  set per type and, for some types, per named stretch
  (70.20/70.20.05.txt#L109-L130): Hall and Watson between Canyon and Fourth
  90, the other Loop stretches 75, Commercial 90, Canyon between Rose Biggi
  and East and Farmington between Main and Tucker 70, Cedar Hills between
  Beaverton Creek and Millikan 60, the other Major frontages 50, Millikan
  between Cedar Hills and East 75, the other Connectors 60, Local 75;
* 70.15.15.1.B, the **primary frontage** of a site with several: the street
  of the highest type in the order Loop, Commercial, Connector, Major, Local
  (70.15/70.15.15.txt#L12-L17), the applicant's pick between two of the
  same type (#L18).

The city publishes the figure only as a picture (BDC Chapter 70, printed
DD-19), so the layer traces it:
``flats/config/areas/or/washington/beaverton/street-typology.geojson`` holds
every RLIS centreline in and beside the district, each with the type the
figure draws on it (``street_type``) and the S1 row its stretch falls in
(``row``, the row's words as ``building_frontage_min_pct_by_street_type``
prints them). A line the figure leaves undrawn, or that the trace could not
read surely, is ``undrawn`` with no row (the file's ``source`` says how).
70.15.15's only catch-all reaches "New streets dedicated after establishment
of this code" and leaves them to the Director (#L6), so an undrawn street is
never taken as Local.

**The answer, per street of a lot** (:func:`observed_typology`): each street
the screen measures (:func:`flats.fit.frontage.street_chains`, in that
order) is ``(street_type, row)`` where every one of its lines that reads a
traced centreline reads the same drawn type and row, and those lines cover at
least :data:`~flats.ingest.quadfit.RANKED_SHARE` of it; else None. A line
reads the centreline it abuts at :data:`~flats.geom.corridor.SAMPLES`
points, the nearest parallel centreline within
:data:`~flats.geom.corridor.FRONT_REACH_FT`, as :mod:`flats.geom.street_types`
reads Gresham's map, and takes it where at least
:data:`~flats.geom.corridor.MIN_SHARE` of its points agree. One street
reading two types or rows, an undrawn line, or too little read leaves that
street None, and the screen then holds the lot out of GREEN on the street
type as it did before the trace.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from flats.geom.corridor import MIN_SHARE, SAMPLES, Lines, _fronted
from flats.geom.edges import bearing_deg
from flats.rules.loader import AREAS_ROOT

#: The layer the map serves and the Downtown zones whose share reads it.
SERVES = "or/washington/beaverton"
ZONES = frozenset({"RC-BC", "RC-OT", "RC-MU", "RC-DT"})
#: The traced figure, under ``flats/config/areas``.
TRACED = "or/washington/beaverton/street-typology.geojson"

LOOP, COMMERCIAL, CONNECTOR, MAJOR, LOCAL, UNDRAWN = (
    "loop", "commercial", "connector", "major", "local", "undrawn",
)
#: 70.15.15.1.B: the primary frontage is the street of the highest type,
#: "ranked in the following order" (70.15/70.15.15.txt#L12-L17).
PRIMARY_ORDER: tuple[str, ...] = (LOOP, COMMERCIAL, CONNECTOR, MAJOR, LOCAL)
DRAWN = frozenset(PRIMARY_ORDER)
TYPES = DRAWN | {UNDRAWN}
#: The share a street of a lot reads: (street type, S1 row as printed).
StreetType = tuple[str, str]
#: The least share of a street's line the read lines must cover for the
#: street to carry a type: the same 0.8 a street's class needs
#: (flats.ingest.quadfit.RANKED_SHARE). A rounded corner's chords read
#: nothing; the rest of the street must, and all of it the same.
COVERED_SHARE = 0.8


def primary_rank(street_type: str) -> int:
    """The street type's place in 70.15.15.1.B's order, 0 the highest."""
    return PRIMARY_ORDER.index(street_type)


@dataclass(frozen=True)
class StreetTypology:
    """The traced centrelines, each with its drawn type and S1 row."""

    streets: Lines
    kinds: tuple[StreetType | None, ...]

    @classmethod
    def build(cls, lines: Sequence[Any], kinds: Sequence[str], rows: Sequence[str | None]) -> StreetTypology:
        if not (len(lines) == len(kinds) == len(rows)):
            raise ValueError("every traced line needs a street type and a row")
        unknown = sorted(set(kinds) - TYPES)
        if unknown:
            raise ValueError(f"unknown Downtown street type(s): {unknown}")
        kept = [(g, k, r) for g, k, r in zip(lines, kinds, rows) if g is not None and not g.is_empty]
        streets = Lines.build([g for g, _, _ in kept])
        return cls(
            streets,
            tuple((k, r) if k in DRAWN and r else None for _, k, r in kept),
        )

    def edge_kind(self, edge: Any) -> StreetType | None | bool:
        """What one lot line reads: the ``(type, row)`` of the centreline it
        abuts at :data:`MIN_SHARE` or more of its points; ``False`` where
        that centreline is undrawn (or drawn with no row); None where it
        reads no traced centreline surely."""
        from shapely.geometry import Point

        x1, y1, x2, y2 = float(edge.x1), float(edge.y1), float(edge.x2), float(edge.y2)
        if x1 == x2 and y1 == y2:
            return None
        own = bearing_deg(x1, y1, x2, y2)
        seen: Counter[int] = Counter()
        for k in range(1, SAMPLES + 1):
            p = Point(x1 + (x2 - x1) * k / (SAMPLES + 1), y1 + (y2 - y1) * k / (SAMPLES + 1))
            s = _fronted(p, own, self.streets)
            if s is not None:
                seen[s] += 1
        if not seen:
            return None
        # Points split between centrelines of one kind still agree on it.
        by_kind: Counter[StreetType | None] = Counter()
        for s, n in seen.items():
            by_kind[self.kinds[s]] += n
        kind, hits = by_kind.most_common(1)[0]
        if hits / SAMPLES < MIN_SHARE:
            return None
        return False if kind is None else kind

    def chain_kind(self, chain: Sequence[Any]) -> StreetType | None:
        """One street's ``(type, row)`` (see the module docstring), or None."""
        total = sum(float(e.length_ft) for e in chain)
        if total <= 0:
            return None
        got: set[StreetType] = set()
        covered = 0.0
        for e in chain:
            k = self.edge_kind(e)
            if k is False:
                return None
            if k is None:
                continue
            got.add(k)  # type: ignore[arg-type]
            covered += float(e.length_ft)
        if len(got) != 1 or covered < COVERED_SHARE * total:
            return None
        return next(iter(got))


@lru_cache(maxsize=None)
def load_street_typology(file: str = TRACED) -> StreetTypology:
    """The traced figure in ``file`` (under ``flats/config/areas``)."""
    from shapely.geometry import shape

    data = json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))
    feats = [f for f in data["features"] if f.get("geometry")]
    return StreetTypology.build(
        [shape(f["geometry"]) for f in feats],
        [str(f["properties"]["street_type"]) for f in feats],
        [f["properties"].get("row") for f in feats],
    )


def observed_typology(edges: Any, layer_id: str | None, zone: object) -> tuple[StreetType | None, ...]:
    """Each of the lot's streets' ``(street type, S1 row)``, in the order
    :func:`flats.fit.frontage.street_chains` gives them, for a lot of
    :data:`ZONES` on Beaverton's layer; ``()`` elsewhere, which leaves the
    share to the zone's highest and lowest figure."""
    if edges is None or layer_id != SERVES or zone is None or str(zone) not in ZONES:
        return ()
    from flats.fit.frontage import street_chains

    traced = load_street_typology()
    return tuple(traced.chain_kind(chain) for chain in street_chains(edges))
