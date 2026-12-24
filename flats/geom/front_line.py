"""Which street line of a corner lot is the shortest, where a code makes that
one the front (``front_lot_line_corner: shortest``; FOLLOWUPS 361).

The codes measure the lot line along the street: "the shortest of the lot
lines that abut a street" (Portland 33.910,
``or/multnomah/portland/33.910/33.910.030.txt#L535-L537``), "that with the
narrowest frontage", the frontage being "that portion of a parcel of property
which abuts a dedicated public street" (Oregon City 17.04.490 and 17.04.495,
``or/clackamas/oregon-city/17.zoning.txt#L1701-L1704,L1715-L1718``), "the line
separating the narrowest frontage from the street right-of-way" (Washington
County 106-113.1, ``or/washington/_unincorporated/cdc.106.definitions.txt#L627-L629``).

Until 2026-12-23 the screen read each street's length as the whole lot's extent
along it (:func:`flats.geom.corner.line_length`). On a rectangle the two are
one number. On a lot whose lines slant, step or run on behind a neighbour they
are not, and the extent can name the longer street: 22E28BD00800, 354 ft on one
street and 471 on the other, was read as 509 and 466. The extent was chosen
over the SUM of a street's edges, which took a 30 ft jog for a street and
added a block end's two streets together (738 lots, fcea6d57). Neither
happens here: :func:`flats.fit.frontage.street_chains` keeps a jog in the
street it steps in and each end of a block apart, and gives a rounded corner's
chords to the two streets it joins (Steph 2026-11-09, rulings.yaml
``2026-11-09-corner-frontage-keep-split``).

:func:`shortest` answers, in order:

1. The extent and the measured lines agree on a street: that street (both,
   where both call the two equal: the owner's choice stands only where neither
   reading takes it away).
2. They disagree and the measured line is a clear one: the measured line. The
   measured line that settles two equal extents need only name the same street
   with the corner's own chords left out.
3. Otherwise nobody can say which street the city would name, and both are
   returned as a DOUBT: the plan must pass with each as the front
   (:mod:`flats.ingest.each_reading`), as a lot width must from any front
   (rulings.yaml ``2026-12-22-lot-width-whichever-front``).

A measured line is no clear one where the two streets are within
:data:`TOO_CLOSE_FT`; where the shorter is no longer than a corner clip or a
jog may be (:data:`CLIP_MAX_FT`); where the street ends part way along the lot
line, and the lot line whole is not the shorter one ("a lot line, or segment
of a lot line"); where it is the shorter only by the chords of a cut or rounded
corner, which run with neither street and are given to one or the other whole;
or where one street has no line of its own.
"""

from __future__ import annotations

from typing import NamedTuple, Sequence

from flats.fit.frontage import street_chains
from flats.geom.corner import EQUAL_LINE_FT, line_length
from flats.geom.edges import BEARING_CLUSTER_TOL_DEG, Edge, EdgeClass, LotEdges, bearing_delta

#: Two street lines closer in length than this are too close to rank where the
#: two readings disagree: each line's drawing may be off by s4's 1.5 ft
#: simplify tolerance (``Lot Analysis/quadfit/s4_edges.py``).
TOO_CLOSE_FT = 3.0
#: A run of street line no longer than this may be a corner clip, a jog or the
#: end of a street rather than a front (quadfit ``lotdims`` ``_CLIP_MAX_FT``;
#: rulings.yaml ``2026-12-06-odd-lot-width-reading`` call (4)).
CLIP_MAX_FT = 45.0
#: And one shorter than this is no front where its street has a longer line
#: (``lotdims``' 25 ft floor less the simplify tolerance; rulings.yaml
#: ``2026-12-06-regular-lot-width-faults``).
STUB_FT = 23.5

_STREET = (EdgeClass.front, EdgeClass.street_side)


class Shortest(NamedTuple):
    """The street bearings that are, or may be, the shortest."""

    bearings: tuple[float, ...]
    #: Nobody can say which of ``bearings`` it is: not a choice, a question.
    doubt: bool


def _whole_line_ft(edges: LotEdges, chain: Sequence[Edge]) -> float:
    """The lot line ``chain`` lies on, past the street's end while it runs on
    the same way."""
    ring = edges.edges
    at = [i for i, e in enumerate(ring) if any(e is c for c in chain)]
    seen = set(at)
    total = sum(e.length_ft for e in chain)
    for i in at:
        for step in (1, -1):
            k = (i + step) % len(ring)
            while (
                k not in seen
                and (ring[k].cls not in _STREET or ring[k].alley)
                and bearing_delta(ring[k].bearing_deg, ring[i].bearing_deg) <= BEARING_CLUSTER_TOL_DEG
            ):
                seen.add(k)
                total += ring[k].length_ft
                k = (k + step) % len(ring)
    return total


def street_lines_ft(edges: LotEdges) -> tuple[tuple[tuple[float, float, float], ...], ...]:
    """For each of the lot's two street bearings, every line of street along
    it: ``(the length that abuts the street, the length of the lot line it is
    on, the length that runs with the street, a corner's chords left out)``. A stub (:data:`STUB_FT`) is left out where the street has a longer
    line."""
    bearings = [float(b) for b in edges.front_bearings[:2]]
    lines: list[list[tuple[float, float, float]]] = [[] for _ in bearings]
    for chain in street_chains(edges):
        share = [0.0] * len(bearings)
        for e in chain:
            share[min(range(len(bearings)), key=lambda i: bearing_delta(e.bearing_deg, bearings[i]))] += e.length_ft
        ft = sum(e.length_ft for e in chain)
        if ft > 0.0:
            at = share.index(max(share))
            runs = sum(
                e.length_ft for e in chain if bearing_delta(e.bearing_deg, bearings[at]) <= BEARING_CLUSTER_TOL_DEG
            )
            lines[at].append((ft, _whole_line_ft(edges, chain), runs))
    return tuple(tuple(x for x in line if x[0] >= STUB_FT) or tuple(line) for line in lines)


def _least(lengths: Sequence[float]) -> frozenset[int]:
    return frozenset(i for i, n in enumerate(lengths) if n <= min(lengths) + EQUAL_LINE_FT)


def shortest(edges: LotEdges) -> Shortest:
    """The shortest street line of corner ``edges`` (module docstring), its
    bearings in ``edges.front_bearings``' order."""
    streets = tuple(float(b) for b in edges.front_bearings[:2])

    def named(which: frozenset[int], doubt: bool = False) -> Shortest:
        return Shortest(tuple(b for i, b in enumerate(streets) if i in which), doubt)

    lines = street_lines_ft(edges)
    both = frozenset(range(len(streets)))
    if not all(lines):
        return named(both, True)
    extent = _least([line_length(edges, b) for b in streets])
    abuts, whole, runs = ([min(x[k] for x in line) for line in lines] for k in range(3))
    measured = _least(abuts)
    if extent <= measured:
        return named(extent)
    corner_aside = _least(runs) == measured
    if extent & measured and corner_aside:
        return named(measured)
    clear = min(abuts) > CLIP_MAX_FT and max(abuts) - min(abuts) > TOO_CLOSE_FT
    if clear and corner_aside and _least(whole) == measured:
        return named(measured)
    return named(both, True)


__all__ = ["CLIP_MAX_FT", "STUB_FT", "TOO_CLOSE_FT", "Shortest", "shortest", "street_lines_ft"]
