"""The lines of a lot beside a private road only OpenStreetMap shows, for the rules that
keep parking off a street (FOLLOWUPS 627).

A code that keeps parking behind the building line of every street, or out of the ground
between the building and the street, means a private street as well where its own text makes
one a street. The lot table takes its street lines from Metro's file, which misses many
(:mod:`flats.ingest.side_lanes`): at 654 S Palatine Hill Rd (1S1E27CD -01700) a road for
seven lots runs along one side, and the parking was drawn 20 ft nearer to it than the
building.

:func:`beside` gives those lines, by the same reading of what a street is as the window
check (:func:`flats.ingest.window_check.streets_beside`): ``lanes`` in ``window_rules.yaml``,
place by place, less the ways somebody looked at and found no street (``no_street``), so a
drive to one home is none (rulings.yaml ``2026-12-30-drive-to-one-home-is-no-street``).

**Only where the parking rule itself reaches a private street** (``parking`` of a place's
``lanes`` row, with the rule's own words). A place with no such row is not read here: its
rule names a public street, a class of street or the front yard, or nobody has settled which.

They are read for where the parking stands beside the building and for nothing else: not the
yards, the front line, the driveway or the way in.

A lot whose lines have moved since the file was written keeps the file's own line: the road
is still there, and what is read is only which of the building and the parking is nearer.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from functools import lru_cache
from typing import Any

from flats.ingest import side_lanes
from flats.ingest import window_check as wc

Line = tuple[float, float, float, float]
#: One road's lines along the lot.
Road = tuple[Line, ...]


@lru_cache(maxsize=1)
def _rules() -> wc.Rules:
    return wc.load_rules()


def _line(e: Sequence[Any]) -> Line:
    return (float(e[0]), float(e[1]), float(e[2]), float(e[3]))


def lines_of(edges: Sequence[Sequence[Any]], lanes: Iterable[Mapping[str, Any]]) -> tuple[Road, ...]:
    """Each of ``lanes`` as the lot's lines it runs beside, of ``edges`` (``edges_json``).
    A line that is a street's already is left out: it is read as one."""
    roads: list[Road] = []
    for lane in lanes:
        at = side_lanes.matched(edges, lane)
        road = tuple(_line(edges[k]) for k in at if edges[k][4] != "F") if at else tuple(_line(x) for x in lane["lines"])
        if road and road not in roads:
            roads.append(road)
    return tuple(roads)


def beside(tlid: str, layer: str | None, zone: str | None, edges_json: str | None) -> tuple[Road, ...]:
    """The private roads beside the lot ``tlid`` that its place's parking rule keeps parking behind."""
    lane = _rules().lanes.get(str(layer))
    if lane is None or not lane.keeps_parking(zone):
        return ()
    lanes = wc.streets_beside(tlid, layer, _rules())
    return lines_of(json.loads(edges_json or "[]"), lanes) if lanes else ()


__all__ = ["Line", "Road", "beside", "lines_of"]
