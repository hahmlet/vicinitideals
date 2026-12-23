"""A street lot line no centreline runs along, where every street about it is
of one class.

At a knuckle, a turning circle or a street's end the lot line turns away from
the drawn centrelines, so no line runs beside it point by point and the
frontage reads no class. Which of the drawn streets it fronts cannot be told
from the shapes, but it need not be where they all read the same: whichever it
is, that is its class (FOLLOWUPS 327).

Everything here refuses on doubt. The lot line reads only where a public
street the map gives a class to is within reach of every point of it, and no
street of any other class, no private road, no unimproved street and no street
the map does not read lies within :data:`AROUND_FT` of any of it. A line beside
a street for only part of its length is not read here.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from flats.geom.corridor import COINCIDE_FT, FRONT_REACH_FT
from flats.geom.street_class import RLIS_LOCAL, ClassMap, _osm_agrees, _samples

#: Every street and every class line within this of the lot line must read
#: the one class: a full 60 ft right-of-way and the street behind it.
AROUND_FT = 80.0

#: RLIS TYPEs read here: the public surface streets (freeways and ramps below
#: 1300, alleys, private roads and unimproved streets are left out, and one
#: within :data:`AROUND_FT` leaves the lot line unread).
SURFACE_TYPES: frozenset[int] = frozenset({1300, 1400, 1450}) | RLIS_LOCAL

#: How far apart a street within reach is asked for its class, feet.
_STEP_FT = 10.0


def _points_on(line: Any, segment: Any) -> list[Any]:
    """Points every :data:`_STEP_FT` of the part of ``line`` within
    :data:`AROUND_FT` of ``segment``."""
    near = line.intersection(segment.buffer(AROUND_FT))
    if near.is_empty:
        return []
    out: list[Any] = []
    for part in getattr(near, "geoms", [near]):
        n = max(1, int(part.length // _STEP_FT))
        out.extend(part.interpolate((k + 0.5) / n, normalized=True) for k in range(n))
    return out


def rank_around(edge: Sequence[float], cmap: ClassMap) -> int | None:
    """The class rank of one street lot line where every street about it reads
    that one rank; None on any doubt (see the module)."""
    from shapely.geometry import LineString

    from flats.geom.corridor import _along, fronts_of

    if cmap.by_name or not cmap.types:
        return None
    got = _samples(edge)
    if got is None:
        return None
    points, own = got
    x1, y1, x2, y2 = (float(v) for v in edge[:4])
    # Beside a street for part of its length and past its end for the rest:
    # not a line turned from the streets, and a drive could be placed on the
    # part no street reaches (driveway_spacing.end_run, partial_reading).
    fronts = fronts_of((x1, y1, x2, y2), points, own, cmap.streets)
    if None in fronts and any(s is not None for s in fronts):
        return None
    segment = LineString(((x1, y1), (x2, y2)))
    streets = cmap.streets.near(segment, AROUND_FT)
    if not streets or any(cmap.types[s] not in SURFACE_TYPES for s in streets):
        return None
    typed = [i for i in cmap.lines.near(segment, AROUND_FT) if not (cmap.untyped and cmap.untyped[i])]
    ranks = {cmap.ranks[i] for i in typed}
    for s in streets:
        line = cmap.streets.lines[s]
        for p in _points_on(line, segment):
            if any(cmap.lines.lines[i].distance(p) <= COINCIDE_FT for i in typed):
                continue
            if cmap.unlisted is None or cmap.types[s] not in RLIS_LOCAL:
                return None
            if cmap.unlisted_osm and not _osm_agrees([p], _along(line, p), [s], cmap):
                return None
            ranks.add(cmap.unlisted)
    if len(ranks) != 1 or None in ranks:
        return None
    if any(min(cmap.streets.lines[s].distance(p) for s in streets) > FRONT_REACH_FT for p in points):
        return None
    return next(iter(ranks))
