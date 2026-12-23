"""The half right-of-way of an alley meeting the street a lot fronts.

The driveway-spacing screen keeps a driveway so many feet from the corner of
the lot where two streets meet, and allows for the crossing street's half
right-of-way. :func:`flats.geom.driveway_spacing.fabric_half_width` reads that
off the taxlot fabric, but refuses any place where a lot lies within 10 ft of
the centreline (it reads as a lot drawn into the road) and any width under
40 ft. An alley is 12 to 20 ft wide, so every alley was refused and kept the
40 ft default half width of an unmeasured street: four times what is there
(FOLLOWUPS 327). Here an alley, and only an alley, is read with figures that
fit one. The spacing itself is still kept from it, as from any street.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any, Protocol

#: RLIS TYPE of an alley (Metro's street file).
ALLEY_TYPE = 1600

#: How far along the alley from the junction it is measured, feet: past the
#: corner lots' own rounded corners, and inside the first lots either way.
ALLEY_AT_FT: tuple[float, ...] = (40.0, 60.0, 80.0)

#: The fewest places both sides of the alley must be read at.
ALLEY_MIN_READ = 2

#: A lot this near the alley's centreline is drawn into it: not measured.
ALLEY_NEAR_FT = 4.0


class _Lots(Protocol):
    def first_hit(self, x: float, y: float, ux: float, uy: float) -> float | None: ...


class _Lines(Protocol):
    @property
    def geoms(self) -> Any: ...


def all_alleys(others: Sequence[int], types: Sequence[float | int | None]) -> bool:
    """Whether every line meeting the street is an alley. No lines, or a line
    whose type is not known: False."""
    if not others:
        return False
    for k in others:
        t = types[k] if 0 <= k < len(types) else None
        if t is None or t != t or int(t) != ALLEY_TYPE:
            return False
    return True


def alley_half_width(
    network: _Lines,
    others: Sequence[int],
    point: tuple[float, float],
    fabric: _Lots | None,
    types: Sequence[float | int | None],
) -> float | None:
    """The alley's half right-of-way at ``point``, feet, or None unmeasured.

    At :data:`ALLEY_AT_FT` along each alley line, both ways from the junction,
    the distance square off the centreline to the first private lot is read
    on both sides, and the LARGEST of all of them returned: where the
    centreline is drawn off the middle, the wider side is taken. None where
    any line there is not an alley, fewer than :data:`ALLEY_MIN_READ` places
    read on both sides, or any lot stands within :data:`ALLEY_NEAR_FT` of the
    centreline."""
    if fabric is None or not all_alleys(others, types):
        return None
    from shapely.geometry import Point

    at_point = Point(point)
    reads: list[float] = []
    for idx in others:
        road = network.geoms[idx]
        length = float(road.length)
        at = float(road.project(at_point))
        for sign in (1.0, -1.0):
            for f in ALLEY_AT_FT:
                s = at + sign * f
                if not 5.0 < s < length - 5.0:
                    continue
                p, a, b = road.interpolate(s), road.interpolate(s - 5.0), road.interpolate(s + 5.0)
                dx, dy = b.x - a.x, b.y - a.y
                run = math.hypot(dx, dy)
                if run <= 0:
                    continue
                nx, ny = -dy / run, dx / run
                left = fabric.first_hit(p.x, p.y, nx, ny)
                right = fabric.first_hit(p.x, p.y, -nx, -ny)
                if left is not None and left < ALLEY_NEAR_FT or right is not None and right < ALLEY_NEAR_FT:
                    return None
                if left is None or right is None:
                    continue
                reads.append(max(left, right))
    return max(reads) if len(reads) >= ALLEY_MIN_READ else None
