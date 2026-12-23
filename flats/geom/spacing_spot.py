"""What the driveway spacing reading knows of a frontage beyond clear or not:
where a drive may stand on it, and its street's class (drive-spot-344,
FOLLOWUPS 344).

:mod:`flats.geom.driveway_spacing` answers a lot frontage by frontage, and
:func:`~flats.geom.driveway_spacing.span_clear` then holds the drive as drawn
to that answer. Three things it read were not passed on, and each held a drive
that stands:

* a frontage at a street's dead end every intersection is far enough from:
  every spot on it clears, wherever the street's own open ground meets it
  (:func:`open_stretch`);
* the class of the street, read for the spacing and never told to the check
  that asks which street a corner lot's drive may use (:func:`agreed_rank`);
* whether a code's figure runs to the drive's centre or its nearest edge
  (:func:`clears`).

Nothing here answers a lot: a drive still has to be drawn where these say.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable, Sequence
from typing import Any

#: Ground this far straight out from the lot line must be the street's own
#: for a drive to leave the lot there, feet. Not a code figure.
OUT_FT = 10.0
#: How much of that may cross a private lot: drafting between two lot lines
#: drawn a little apart. Not a code figure.
OUT_SLACK_FT = 1.0
#: The open part of the frontage is found this far apart. Not a code figure.
STEP_FT = 1.0


def open_stretch(
    chain: Sequence[Any], ends: Sequence[tuple[float, float]], lot: Any, fabric: Any
) -> tuple[float, float] | None:
    """The stretch of a frontage at a street's dead end that the street's own
    ground meets, as feet along ``chain`` from and to: where a line straight
    out of the lot (:data:`OUT_FT`) crosses no private lot. A lot line often
    runs on past the street's right-of-way behind the neighbour's yard, and a
    drive drawn there reaches no street. Only the unbroken stretch nearest one
    of ``ends`` (the dead ends the frontage was read at) counts, the longest
    where they differ; None where there is none."""
    from shapely.geometry import LineString, Point

    if lot is None or fabric is None or not chain:
        return None
    stations: list[float] = []
    open_: list[bool] = []
    points: list[tuple[float, float]] = []
    run = 0.0
    for e in chain:
        n = max(1, math.ceil(e.length_ft / STEP_FT))
        ux, uy = (e.x2 - e.x1) / e.length_ft, (e.y2 - e.y1) / e.length_ft
        mid = Point((e.x1 + e.x2) / 2 - uy, (e.y1 + e.y2) / 2 + ux)
        sign = -1.0 if lot.contains(mid) else 1.0
        ox, oy = -uy * sign, ux * sign
        for k in range(n):
            f = (k + 0.5) / n
            x, y = e.x1 + (e.x2 - e.x1) * f, e.y1 + (e.y2 - e.y1) * f
            out = LineString([(x + ox * 0.1, y + oy * 0.1), (x + ox * OUT_FT, y + oy * OUT_FT)])
            crossed = out.intersection(lot).length + sum(
                out.intersection(fabric.polys[int(i)]).length
                for i in fabric.tree.query(out, predicate="intersects")
            )
            stations.append(run + e.length_ft * f)
            points.append((x, y))
            open_.append(crossed <= OUT_SLACK_FT)
        run += e.length_ft
    best: tuple[float, float] | None = None
    for end in ends:
        k = min(range(len(points)), key=lambda i: math.dist(points[i], end))
        if not open_[k]:
            continue
        lo = hi = k
        while lo > 0 and open_[lo - 1]:
            lo -= 1
        while hi < len(open_) - 1 and open_[hi + 1]:
            hi += 1
        start = 0.0 if lo == 0 else stations[lo]
        stop = run if hi == len(open_) - 1 else stations[hi]
        if best is None or stop - start > best[1] - best[0]:
            best = (start, stop)
    return best


def agreed_rank(
    ranks: Sequence[int], cmap: Any, quiet: int | None, again: Callable[[Any], Sequence[int]]
) -> int | None:
    """The map rank a frontage's street reads for the question of which
    street is quieter, from ``ranks`` (each line's, or point's, as the spacing
    read them): all of them one rank, else None.

    ``quiet`` is the rank an entry gives every street its map leaves out on
    Metro's word alone (Portland's ``unlisted_default``: the code's own class
    for the spacing). Which street is the quieter takes both sources (Steph
    2026-10-09, rulings.yaml ``2026-10-09-quiet-street-both-agree``), so that
    rank stands only where ``again`` -- the same frontage read once more on a
    map that asks OpenStreetMap too -- reads the same."""
    got = set(ranks)
    if len(got) != 1:
        return None
    (rank,) = got
    if quiet is None or rank != quiet:
        return rank
    if cmap is None:
        return None
    return rank if set(again(dataclasses.replace(cmap, unlisted_osm=True))) == {rank} else None


def clears(need: Sequence[Any], near: float, far: float) -> bool:
    """Whether a drive from ``near`` to ``far`` feet along a frontage keeps
    ``need`` -- ``(station, feet)`` measured to the drive's nearest edge, or
    ``(station, feet, True)`` where the code measures to its centre
    (:attr:`flats.geom.driveway_spacing.IntersectionRule.centre`)."""
    station, feet = need[0], need[1]
    if len(need) > 2 and need[2]:
        near = far = (near + far) / 2.0
    return near >= station + feet - 1e-6 or far <= station - feet + 1e-6


def half_width(need: Sequence[Any], width: Any) -> Any:
    """How much of a drive ``width`` wide (one, or an array) stands between
    its centre and the point ``need`` is measured to: half of it, or none
    where the code measures to the centre."""
    return width * 0.0 if len(need) > 2 and need[2] else width / 2.0


def edges_to_try(need: Sequence[Any], width: float) -> tuple[float, float]:
    """The near edges of a drive ``width`` wide that stand exactly at
    ``need``, past it and before it."""
    station, feet = need[0], need[1]
    if len(need) > 2 and need[2]:
        return station + feet - width / 2.0, station - feet - width / 2.0
    return station + feet, station - feet - width


__all__ = ["OUT_FT", "agreed_rank", "clears", "edges_to_try", "half_width", "open_stretch"]
