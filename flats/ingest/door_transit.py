"""The transit street the front doors must face on a lot with several streets
(PCC 33.120.231.B.3, ``or/multnomah/portland/33.120/33.120.231.txt#L11-L19``;
FOLLOWUPS 386).

Portland's multi-dwelling entrance rule names the street: "On all other sites
with more than one street frontage, the standards apply to the transit street.
If there is no transit street, the applicant may choose ... If there is more
than one transit street, the standards apply to the street with the highest
transit street classification. If all streets have the same ... the applicant
may choose". A zone holds that as ``entrance_faces_street: required_transit``.

The classes are the ones the maximum front setback already reads, off the
city's Transportation System Plan map (:mod:`flats.geom.pdx_transit`). Each of
the lot's streets (:func:`flats.fit.frontage.street_chains`) a door may face is
given the LEAST and the MOST it can rank:

* a street read CLEAR ranks 0, no transit street;
* one read TRANSIT ranks its own segments' class;
* one read MAYBE ranks anywhere from 0 to the highest class of the segments
  that keep the map from clearing it (an unclassified one: the top).

A street may take the doors only where the least it can rank is no lower than
the most any other can: on every reading of the map it is then the street the
code names, or one of several of the same class. The lines of the others stop
being door streets (:attr:`flats.geom.edges.Edge.door_street`), so the search
and the drawing are held to the street that is left. Where no street passes
the class is unread: nothing is narrowed and the screen holds the lot out of
GREEN (``ENTRANCE-STREET``).

A lot line nothing calls a street line, with a segment abreast of it, may be a
street nothing measured: it counts as one more street that no door faces.

Exempt, as the section exempts them (B.4, L20): a lot plainly a flag lot. Not
read: the 20 percent slope exemption and the 1990-1995 subdivisions, both of
which only leave more room.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence
from typing import Any

from shapely.geometry import Point

from flats.fit.frontage import street_chains
from flats.geom import pdx_transit
from flats.geom.corridor import FRONT_REACH_FT, SAMPLES, _along
from flats.geom.edges import Edge, LotEdges, bearing_delta

FIELD = "entrance_faces_street"
#: The value that names the transit street.
TRANSIT_STREET = "required_transit"
#: The section's flag-lot exemption, read True only on a plain flag lot.
FLAG_LOT = "pdx_flag_lot"

#: The least and the most each class can rank, by the words the map holds it
#: under (:data:`flats.geom.pdx_transit.CLASS_WORDS`). The plan's own order:
#: Regional Transitway, Major Transit Priority, Transit Access, Community
#: Transit. A Regional Transitway alone may also be a Regional Trafficway,
#: and is then no transit street (33.910.030, L1014-L1018); a segment classed
#: both a transitway and a Major Transit Priority Street is at least the latter.
TOP = 4
RANKS = {
    "Community Transit Street": (1, 1),
    "Transit Access Street": (2, 2),
    "Major Transit Priority Street": (3, 3),
    "Regional Transitway / Major Transit Priority Street": (3, TOP),
    "Regional Transitway": (0, TOP),
}


def _held(home: Any, zone: str | None, seen: tuple[str, ...] = ()) -> Any:
    """The entrance value ``zone`` holds: its own, or the one of the zone whose
    standards it adopts (``like:``, as campus housing takes RM1's), in the
    order that link says wins."""
    block = home.zones.get(zone) if home is not None and zone not in seen else None
    if block is None:
        return None
    own = block.values.get(FIELD)
    if block.like is None:
        return own
    adopted = _held(home, block.like.zone, (*seen, block.zone))
    first, second = (adopted, own) if block.like.wins == "referenced" else (own, adopted)
    return first if first is not None else second


def zone_names_it(home: Any, zone: str | None, observed: Mapping[str, bool]) -> bool:
    """Whether the entrance rule of ``zone``, in the layer ``home``, is
    :data:`TRANSIT_STREET` on this lot: the base value, or the last variant
    every condition of which reads True."""
    held = _held(home, zone)
    if held is None:
        return False
    got = held.value
    for v in held.variants:
        if all(observed.get(c) is True for c in v.when):
            got = v.value
    return got == TRANSIT_STREET


def _class_rank(tm: pdx_transit.TransitMap, i: int) -> tuple[int, int]:
    """The rank of segment ``i`` of the map's ``every`` lines: the transit
    segments first, in the order of ``words``, then the unclassified."""
    if i >= len(tm.words):
        return 0, TOP
    return RANKS.get(tm.words[i].rpartition(" (")[2].rstrip(")"), (0, TOP))


def _line_rank(tm: pdx_transit.TransitMap, e: Edge, *, street: bool = True) -> tuple[int, int, bool]:
    """``(least, most, transit)`` of one lot line."""
    reading, hits = tm.line(e, street=street)
    if reading == pdx_transit.CLEAR:
        return 0, 0, False
    if reading == pdx_transit.TRANSIT:
        ranks = [_class_rank(tm, i) for i in hits]
        return min(r[0] for r in ranks), max(r[1] for r in ranks), True
    most = 0
    reach = pdx_transit.CLEAR_FT if street else FRONT_REACH_FT
    for k in range(1, SAMPLES + 1):
        t = k / (SAMPLES + 1)
        p = Point(e.x1 + (e.x2 - e.x1) * t, e.y1 + (e.y2 - e.y1) * t)
        for i in tm.every.near(p, reach):
            if bearing_delta(float(e.bearing_deg), _along(tm.every.lines[i], p)) < pdx_transit.CROSS_DEG:
                most = max(most, _class_rank(tm, i)[1])
    return 0, most or TOP, False


def street_rank(tm: pdx_transit.TransitMap, chain: Sequence[Edge]) -> tuple[int, int]:
    """The least and the most one street of the lot can rank. Its own class
    counts for the least only where the lines that front it are half the
    street's length: a rounded corner's short piece lies along the crossing
    street and ranks nothing."""
    got = [(*_line_rank(tm, e), e.length_ft) for e in chain]
    most = max(m for _, m, _, _ in got)
    on = [(least, ft) for least, _, transit, ft in got if transit]
    if sum(ft for _, ft in on) * 2 < sum(ft for *_, ft in got) or not on:
        return 0, most
    return min(least for least, _ in on), most


def named_streets(
    tm: pdx_transit.TransitMap | None, lot: Any, chains: Sequence[Sequence[Edge]], others: Sequence[Edge]
) -> tuple[bool, ...] | None:
    """Which of the lot's streets ``chains`` the doors may face; None where
    the map does not settle it. ``others`` are the lot lines nothing calls a
    street line."""
    if tm is None or lot is None or lot.is_empty or not tm.covers(lot):
        return None
    ranks = [street_rank(tm, c) for c in chains]
    unseen = max((_line_rank(tm, e, street=False)[1] for e in others if not e.alley), default=0)
    got = tuple(
        least >= max([unseen, *(m for j, (_, m) in enumerate(ranks) if j != i)])
        for i, (least, _) in enumerate(ranks)
    )
    return got if any(got) else None


def held_to_transit(
    edges: LotEdges | None,
    lot: Any,
    jurisdiction: object,
    observed: Mapping[str, bool],
    *,
    only_drives: bool,
) -> tuple[LotEdges | None, bool | None]:
    """``edges`` with only the streets the code names left as door streets,
    and whether that is settled (:attr:`flats.score.screen.LotFacts.entrance_street_read`):
    True on a lot of one street, an exempt flag lot, or where the map names
    the street; False where it does not. ``only_drives``: s4 read every street
    line of the lot off a private road or drive."""
    if edges is None:
        return edges, None
    if observed.get(FLAG_LOT) is True:
        return edges, True
    streets = street_chains(edges)
    chains = [c for c in ([e for e in s if e.door_street] for s in streets) if c]
    if not chains:
        return edges, None
    if only_drives:
        # Only private drives touch the lot: none is a transit street, and
        # the applicant chooses (Steph 2026-11-28: the drive "is the street").
        return edges, True
    if len(chains) == 1 and len(streets) > 1:
        # A private street beside one public one: the public street's (L11).
        return edges, True
    in_street = {id(e) for s in streets for e in s}
    maps = pdx_transit.front_max_map(jurisdiction)
    got = named_streets(
        None if maps is None else maps[0], lot, chains, [e for e in edges.edges if id(e) not in in_street]
    )
    if got is None:
        return edges, False
    off = {id(e) for c, ok in zip(chains, got, strict=True) if not ok for e in c}
    if not off:
        return edges, True
    return (
        dataclasses.replace(
            edges,
            edges=tuple(dataclasses.replace(e, door_street=False) if id(e) in off else e for e in edges.edges),
        ),
        True,
    )
