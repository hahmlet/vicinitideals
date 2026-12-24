"""The street classes a corner lot's lowest-class driveway rule ranks by, read
off the map the city's driveway-spacing entry already holds (FOLLOWUPS 359).

A code that sends a corner lot's driveway to "the street with the lowest
classification" (``corner_access_street: lowest_class``) needs a class for
every street line. Until 2026-12-23 two gaps left a line without one although
the driveway-spacing check had read its class on the same row:

* the city's map was held for the spacing check only (Hillsboro, Cornelius,
  Forest Grove, Canby, Estacada, Molalla, Sandy, Troutdale and Clackamas
  County), so no corner of the place was ever ranked;
* the corner reading asks every sample point of a line to lie squarely beside
  a drawn street, where the spacing check also reads a line along a curve, at
  a street's end, on the part a street runs beside, and at a rounded corner
  (:func:`flats.geom.driveway_spacing.read_lot`).

:func:`filled` gives a line no rank was read for the class the spacing check
read, on the same map, so one line never carries two readings. It only fills:
a rank :func:`flats.geom.street_class.street_ranks` read stands. Only an
entry that quotes the code's own lowest-class sentence is read so
(``corner_rank`` in ``flats/config/driveway_spacing.yaml``); a map the city
has not adopted carries none (Sherwood's, until its adopted Figure 17 was
traced on 2026-12-23, FOLLOWUPS 393).

**A private road** takes the lowest class, as the spacing check reads it
(``private_class``; ruling 2026-12-13-private-road-frontage-read-local).
Where the code's rule reaches public streets alone (``private_roads``;
Portland, ruling 2026-12-07-private-road-frontage-no-public-cut: "D.6 chooses
among the public frontages only") a private road is no street to choose, so
its line ranks with the lot's quietest public street -- but only where that
street is of the lowest class, so that no rule reading a rank for something
else is told the road is a busy one; elsewhere it stays unread.

**Unread stays unread**: a frontage the spacing check could not class, and one
that may be an industrial street. So does a line of a classed frontage that
the maps show is not on that frontage's street (:func:`_on_street`): the
spacing check may read a frontage on the part a street runs beside
(2026-12-19-driveway-spacing-part-frontage), and the rest of it can face a
wide arterial whose centreline is too far off to be "beside" it (1S2E14CB
-10400: SE 123rd's class on the lines along SE 122nd). Nor is a line on an
unimproved street filled: its class is on the map, but whether the street is
built is not measured.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, NamedTuple, Sequence

from flats.geom.corridor import STREET_CLASS, abreast_of
from flats.geom.dedication import PRIVATE_TYPES
from flats.geom.street_class import (
    RAMP_TYPES,
    ClassMap,
    ClassSpec,
    _beside_each,
    _rank_of,
    _samples,
    edge_rank,
)

if TYPE_CHECKING:
    from flats.geom.driveway_spacing import SpacingRules

Line = tuple[float, float, float, float]

#: How far off a street running along a lot line can be the one it faces: half
#: the widest right-of-way of the three counties' arterials and highways, with
#: room for a line set back behind a strip. Wider than
#: :data:`flats.geom.corridor.FRONT_REACH_FT`, inside which a line is read.
FACES_FT = 100.0

#: Metro's busy types (highways, arterials, collectors): a street of one, not
#: drawn on the city's map, that a line may face is not of the lowest class.
BUSY_TYPES: frozenset[int] = RAMP_TYPES | {1200, 1300, 1400, 1450, 1471}

#: Metro's "unimproved" street (Portland only): the city's map classes its
#: right-of-way, built or not. NE 62nd at 1N2E19AA -00100 is a gravel lane in
#: use, NE 70th at 1N2E20BD -09200 is gardens (city aerial, summer 2023), and
#: nothing here measures which.
UNIMPROVED = 2000


class Classed(NamedTuple):
    """One street frontage as :func:`flats.geom.driveway_spacing.read_lot`
    classed it: its lines whole, the entry's word for its street's class
    (None unread), whether it is on a private road the entry's rule does not
    reach, whether it may be an industrial street, and whether it is on a
    private road read as the entry's lowest class (``private_class``)."""

    lines: tuple[Line, ...]
    cls: str | None
    private: bool = False
    industrial: bool = False
    private_road: bool = False


def _key(line: Sequence[Any]) -> tuple[float, ...]:
    return tuple(round(float(v), 2) for v in line[:4])


def rank_of(cls: str | None, rules: "SpacingRules", spec: ClassSpec | None) -> int | None:
    """The one map rank the entry's class word ``cls`` stands for; None where
    it stands for none, or for two."""
    if cls is None or spec is None:
        return None
    every = set(spec.rank.values()) | ({spec.unlisted} if spec.unlisted is not None else set())
    if rules.unlisted_default is not None:
        every.add(rules.unlisted_default.rank)
    if rules.quiet_unlisted is not None:
        every.add(rules.quiet_unlisted.rank)
    got = {r for r in every if rules.class_of_rank(r, spec) == cls}
    return got.pop() if len(got) == 1 else None


def _on_street(line: Sequence[Any], rank: int, cmap: ClassMap, *, private: bool, lowest: int | None) -> bool:
    """Whether ``line`` may carry ``rank``, the class of the frontage it is
    part of. Not where a street beside it reads another class, or only streets
    of no class are beside it (a private road aside, on a frontage read as
    one). Where no street is beside it, not where one of another class, or a
    busy one the map leaves out, runs along it within :data:`FACES_FT`. And
    not on an unimproved street alone (:data:`UNIMPROVED`): the rank would send
    the driveway to a street that may not be there."""
    got = _samples(line)
    if got is None:
        return True
    points, own = got
    unread = False
    built = False
    seen: set[int] = set()
    for p, (s, lines) in zip(points, _beside_each(points, own, cmap)):
        if s is None:
            continue
        r = _rank_of(p, own, s, lines, cmap)
        if r is not None:
            seen.add(r)
            built = built or cmap.types[s] != UNIMPROVED
        elif not (private and cmap.types[s] in PRIVATE_TYPES):
            unread = True
    if seen:
        return built and seen == {rank}
    if unread:
        return False
    if any(cmap.ranks[i] != rank for at in abreast_of(points, own, cmap.lines, FACES_FT) for i, _ in at):
        return False
    return rank != lowest or not any(
        cmap.types[i] in BUSY_TYPES or cmap.types[i] == UNIMPROVED
        for at in abreast_of(points, own, cmap.streets, FACES_FT)
        for i, _ in at
    )


def filled(
    edges: Sequence[Sequence[Any]],
    held: Sequence[int | None] | None,
    classed: Sequence[Classed],
    cmap: ClassMap | None,
    rules: "SpacingRules",
    spec: ClassSpec | None,
) -> list[int | None]:
    """Each s4 edge's class rank: ``held`` (:func:`flats.geom.street_class.
    street_ranks`) where it read one, else the map's own class of the line,
    else the class its whole frontage read where the line is on that street
    (module docstring)."""
    lowest = min(spec.rank.values(), default=None) if spec is not None else None
    if spec is not None and spec.unlisted is not None:
        lowest = spec.unlisted if lowest is None else min(lowest, spec.unlisted)
    out: list[int | None] = list(held) if held is not None and len(held) == len(edges) else [None] * len(edges)
    if cmap is None or rules.corner_rank is None:
        return out
    of: dict[tuple[float, ...], Classed] = {_key(line): c for c in classed for line in c.lines}
    private: list[int] = []
    public = False
    for i, e in enumerate(edges):
        if len(e) < 5 or e[4] != STREET_CLASS:
            continue
        c = of.get(_key(e))
        if c is not None and c.private and out[i] is None:
            private.append(i)
            continue
        public = True
        if out[i] is not None or c is None or c.industrial:
            continue
        if c.private_road:
            if lowest is not None and _on_street(e, lowest, cmap, private=True, lowest=lowest):
                out[i] = lowest
            continue
        rank = edge_rank(e, cmap)  # type: ignore[arg-type]
        if rank is not None:
            out[i] = rank
            continue
        rank = rank_of(c.cls, rules, spec)
        if rank is None and c.cls is not None:
            # A word for two ranks (Troutdale's local covers its Neighborhood
            # Collector): the busiest of the frontage's own lines of that word.
            lines = [edge_rank(line, cmap) for line in c.lines]
            rank = max((r for r in lines if r is not None and rules.class_of_rank(r, spec) == c.cls), default=None)
        if rank is not None and _on_street(e, rank, cmap, private=False, lowest=lowest):
            out[i] = rank
    if private:
        read = [r for i, r in enumerate(out) if r is not None and edges[i][4] == STREET_CLASS]
        if lowest is not None and (not public or (read and min(read) == lowest)):
            for i in private:
                if _on_street(edges[i], lowest, cmap, private=True, lowest=lowest):
                    out[i] = lowest
    return out


__all__ = ["Classed", "filled", "rank_of"]
