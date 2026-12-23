"""A corner lot's streets ranked by the class its driveway spacing read
(drive-spot-344, FOLLOWUPS 344).

Which street a corner lot's drive may use is read off each street line's rank
on the city's class map. A city whose map is traced for its driveway spacing
alone ranks none there, and a line past a street's end or round a bend reads
none on any map, though the spacing named both streets' classes on the same
map. The search for a plan whose drive stands
(:mod:`flats.ingest.drive_elsewhere`) then found no street it could use and
drew nothing. :func:`read_on` gives that search the ranks the spacing read.

Every one of the lot's streets must have been read, each at one class, on the
one map (:func:`flats.geom.spacing_spot.agreed_rank`: a quiet reading only
where Metro and OpenStreetMap agree, Steph 2026-10-09, rulings.yaml
``2026-10-09-quiet-street-both-agree``), and nothing the lot's own lines read
may differ. A private road's frontage, read local for the spacing only
(``2026-12-13-private-road-frontage-read-local``), ranks nothing here. Else
the streets stay unranked, as before.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from flats.geom import driveway_spacing
from flats.geom.edges import EdgeClass

#: A street line lies on the frontage the spacing read within this, feet:
#: both are the lot's own lines, so only rounding parts them.
ON_FT = 0.5


def _ranked(edges: Any, each: Any) -> Any | None:
    """``edges`` with every street line at its frontage's rank, or None."""
    from shapely.geometry import Point

    if edges is None or len(each) < 2 or any(len(got) < 5 or got[4] is None for got in each):
        return None
    paths = [(driveway_spacing.path_of(got[3] or got[0]), int(got[4])) for got in each]
    out = []
    for e in edges.edges:
        if e.cls not in (EdgeClass.front, EdgeClass.street_side) or e.alley:
            out.append(e)
            continue
        mid = Point((e.x1 + e.x2) / 2.0, (e.y1 + e.y2) / 2.0)
        path, rank = min(paths, key=lambda p: p[0].distance(mid))
        if path.distance(mid) > ON_FT or (e.street_rank is not None and e.street_rank != rank):
            return None
        out.append(dataclasses.replace(e, street_rank=rank))
    return dataclasses.replace(edges, edges=tuple(out))


def read_on(lot: Any) -> Any | None:
    """``lot``, each of its readings, with its streets ranked by what the
    driveway spacing read (module docstring); None where any is not known."""
    edges = _ranked(lot.edges, tuple(lot.driveway_spacing_at or ()))
    if edges is None:
        return None
    second = lot.second
    if second is not None:
        second = read_on(second)
        if second is None:
            return None
    return dataclasses.replace(lot, edges=edges, second=second)


__all__ = ["ON_FT", "read_on"]
