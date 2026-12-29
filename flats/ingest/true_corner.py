"""Do two of a lot's streets really meet at the lot (FOLLOWUPS 590)?

The screen calls a lot a corner lot where its street lines run two ways, 45
degrees or more apart (``observed_facts``, ``corner_lot``). Two streets a lot
reaches at far ends pass that test and never meet: 1N1E22DC  -09400 fronts NE
Garfield and reaches Fremont down a 26 ft strip, with three houses on the
corner between. Every place that defines a corner lot asks that the streets, or
the lot lines on them, meet: Portland "where the lot frontages intersect"
(33.910.030), Milwaukie "at their intersection", Clackamas County "at least two
front lot lines intersect". Washington County defines none and its guides say
nothing, so the lines have to touch there too.

:func:`meets` asks it of the lot's own ring. Two streets meet where one
unbroken stretch of street line turns outward 45 degrees or more, with
:data:`LEG_FT` of line along each of the two ways:

* A rounded corner, or one cut off by the street, is street line itself, so the
  stretch is unbroken and it meets.
* A jog in one street's line, or a cul-de-sac's bulb biting into the lot, turns too, but
  one of its two ways is short, or it turns inward.
* A gap in the stretch is somebody else's ground on the corner: a neighbour,
  a sign tract. The two lines are not joined across it, however short it is
  (1N230AA03200: 45 ft, and the ground beyond is a tract of its own).

One gap is no gap: a tax-district line through one platted lot. Those are read
by hand and named in ``window_rules.yaml`` (``corner_read``).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

#: The street line a lot needs along each of two streets that meet, ft: a shorter
#: piece is a jog or a bulb. Ours; no code prints it. Of the 1,301 lots the far-end
#: windows were offered to in rel38, none lies between 19 and 49 ft.
LEG_FT = 25.0
#: How far apart two ways are before they are two streets, degrees: the screen's own
#: (:func:`flats.geom.corner.two_streets`), and the 135 degrees between the lines most
#: places print.
TURN_DEG = 45.0
#: Pieces within this of a way run along it, degrees: s4's own cluster of bearings.
ALONG_DEG = 20.0
#: A piece shorter than this is digitising: it is passed over, ft.
SPECK_FT = 1.0


def _apart(a: float, b: float) -> float:
    """From way ``a`` to way ``b``, degrees, -180 to 180: anticlockwise is up."""
    return (b - a + 180.0) % 360.0 - 180.0


def _stretches(street: Sequence[bool]) -> list[list[int]]:
    """The runs of street line round the ring, each in ring order."""
    n = len(street)
    if all(street):
        return [list(range(n))] if n else []
    start = next(i for i in range(n) if not street[i])
    out: list[list[int]] = [[]]
    for k in range(1, n + 1):
        i = (start + k) % n
        if street[i]:
            out[-1].append(i)
        elif out[-1]:
            out.append([])
    return [run for run in out if run]


def meets(edges: Sequence[Sequence[Any]], street: Sequence[bool]) -> bool:
    """Whether two of the lot's streets meet at the lot. ``edges``: its ring in order
    (``edges_json``: x1, y1, x2, y2, letter); ``street``: which are street line."""
    turn = 1.0 if sum(e[0] * e[3] - e[2] * e[1] for e in edges) > 0 else -1.0
    ft = [math.hypot(e[2] - e[0], e[3] - e[1]) for e in edges]
    way = [math.degrees(math.atan2(e[3] - e[1], e[2] - e[0])) for e in edges]
    for run in _stretches(street):
        run = [i for i in run if ft[i] >= SPECK_FT]
        # Round the ring the way turns; a whole block turns past where it began too.
        turned, at = [0.0], 0.0
        for a, b in zip(run, run[1:]):
            at += turn * _apart(way[a], way[b])
            turned.append(at)
        for a, first in enumerate(turned):
            for b in range(a + 1, len(run)):
                if turned[b] - first < TURN_DEG:
                    continue
                legs = (
                    sum(ft[run[k]] for k in range(len(run)) if abs(_apart(turned[k], turned[one])) <= ALONG_DEG)
                    for one in (a, b)
                )
                if min(legs) >= LEG_FT:
                    return True
    return False


__all__ = ["ALONG_DEG", "LEG_FT", "SPECK_FT", "TURN_DEG", "meets"]
