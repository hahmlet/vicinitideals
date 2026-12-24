"""Where a street's pavement surely ends, from a recorded width: the least
distance from a lot line to it (FOLLOWUPS 373).

A code that measures a drive's clear-vision area from the curb or the edge of
the pavement is read with that edge AT the lot line wherever no curb is drawn
(Steph 2026-11-09, rulings.yaml ``2026-11-09-curb-position-middle-way``), which
is the worst the area can be: a real curb stands several feet out, and the area
on the lot is that much smaller. Where the road's owner records how wide its
pavement is, the edge is measured instead (rulings.yaml
``2026-12-23-recorded-pavement-sight-coordinator-call``).

**The safe side is the opposite of the fire hose's.** :mod:`flats.geom.curbs`
takes half the recorded width LESS a margin, so the truck stands no nearer the
lot than it surely may. Here an edge put too far from the lot would shrink the
area and pass a building that stands in it, so half the width is taken PLUS a
margin, off whichever of the two centrelines is nearer the lot, the width's own
line or RLIS's, and the widest road recorded there counts.

:data:`MARGIN_FT` is measured: on 18,537 Portland points where the curb is
drawn and the width recorded, half the width falls short of the real curb by
5.1 ft or less at 97 in 100, off either line (137, 2026-12-23). That is
Portland's record and no proof of Washington County's, so a plan clear on a
recorded width alone says so (``SIGHT-CURB-RECORDED``): confirm on site.

A width that cannot hold the lanes recorded beside it is not used, nor is a
road beside it read in its place: the edge there is the lot line.

What is recorded: the roads Washington County maintains
(``areas/or/washington/pavement-width.geojson``, held in the repo, so a run
never lacks it without saying so) and the widths of an acquire snapshot
(:data:`flats.geom.curbs.WIDTH_KEYS`). A city street with neither is not
estimated from its right-of-way: that stays the ruling's YELLOW.
"""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

import numpy as np
import shapely

from flats.geom.curbs import PARALLEL_DEG, WIDTH_REACH_FT, StreetEdges, _bearing
from flats.rules.loader import AREAS_ROOT

#: The recorded widths held in the repo, by the area file's path.
FILES: tuple[str, ...] = ("or/washington/pavement-width.geojson",)
#: Added to half a recorded width (module docstring).
MARGIN_FT = 5.0
#: A lot line farther than this from its street's centreline is not that
#: street's line (half of a 120 ft right-of-way): nothing is read.
MAX_HALF_ROW_FT = 60.0
#: The bases a recorded width places: the edge a car drives on. The back of a
#: curb (Gresham) stands nearer the lot than its pavement does, and no width is
#: recorded there.
BASES: frozenset[str] = frozenset({"curb", "pavement_edge", "travel_lane"})


@lru_cache(maxsize=1)
def recorded() -> StreetEdges:
    """The widths of :data:`FILES`, indexed."""
    from shapely.geometry import shape

    # An unusable record reaches every lot line (module docstring).
    widths = [
        (shape(f["geometry"]), float(f["properties"]["WIDTH_FT"] or "inf"))
        for name in FILES
        for f in json.loads((AREAS_ROOT / name).read_text(encoding="utf-8"))["features"]
    ]
    return StreetEdges.build(widths=widths, keys=FILES)


def edge_at_least_ft(
    at: tuple[float, float],
    along: tuple[float, float],
    foot: tuple[float, float],
    held: StreetEdges | None = None,
) -> float | None:
    """The least distance from ``at``, on a street lot line that runs
    ``along`` (a unit direction), to that street's pavement; None where no
    width is recorded beside it. ``foot`` is the nearest point of the street's
    centreline, ``held`` the snapshot's own widths. 0 where the pavement may
    reach the lot line."""
    point, beside = shapely.Point(at), shapely.Point(foot)
    gap = point.distance(beside)
    if gap > MAX_HALF_ROW_FT:
        return None
    way = np.degrees(np.arctan2(along[1], along[0])) % 180.0
    edges: list[float] = []
    for source in (recorded(), held):
        if source is None or source._widths is None:
            continue
        for i in source._widths.query(beside, predicate="dwithin", distance=WIDTH_REACH_FT):
            line: Any = source.width_geoms[i]
            turn = abs(float(_bearing(np.array([line]), np.array([beside]))[0]) - way) % 180.0
            if min(turn, 180.0 - turn) <= PARALLEL_DEG:
                near = min(gap, point.distance(line))
                edges.append(near - float(source.width_ft[i]) / 2.0 - MARGIN_FT)
    return max(min(edges), 0.0) if edges else None


__all__ = ["BASES", "FILES", "MARGIN_FT", "MAX_HALF_ROW_FT", "edge_at_least_ft", "recorded"]
