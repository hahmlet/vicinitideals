"""Who keeps up the streets a Portland lot fronts, by the city's own map (FOLLOWUPS 608).

Portland allows no fourplex on a lot "that [does] not have frontage on a maintained
street" (33.110.265.E), and a maintained street is one "accepted for maintenance by
the City of Portland, Clackamas, Multnomah, or Washington County, or the State of
Oregon" (33.910.030). The city maps both kinds: :data:`AREA` is that map, every
segment of it, written by ``scripts/flats_street_upkeep.py``. What the record says
of a segment (:func:`read`):

* :data:`KEPT`: the city, a county or the state keeps it up;
* :data:`NOT_KEPT`: "PRIVATE" on a street the city owns: public land, and nobody's
  crews;
* :data:`UNREAD`: "PRIVATE" on a county's own road, where this record does not know
  whether the county accepted it, and a park road the city's own ordinance took off
  its list.

**How much frontage counts.** The code names no length: frontage is "the part of a
site that abuts a street", and one street is enough ("at least one maintained
street", Ord. 192241's commentary). A corner touching the end of a kept stretch is
no such part, and the map draws a street's end at the middle of a crossing, so it
may be off by half a street. :meth:`Frontage.kept` therefore asks for
:data:`ENOUGH_FT` of lot line with the kept street straight in front of it, or for
all the street line there is where the lot has less (a flag lot's pole). Less than
that is not a no: it is unanswered.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import islice
from pathlib import Path
from typing import Any

import numpy as np
import shapely

from flats.rules.loader import AREAS_ROOT

AREA = AREAS_ROOT / "or" / "multnomah" / "portland" / "street-upkeep.geojson"
KEPT, NOT_KEPT, UNREAD = "kept", "not_kept", "unread"
#: A street line of a private road or drive with no street of the map behind it: this
#: map does not draw them.
PRIVATE = "private"
#: What a street line faces where the map draws no street.
NO_RECORD = "no_record"
#: Feet of lot line a kept street must run in front of (module docstring).
ENOUGH_FT = 20.0
#: How far out of the lot line a street's middle may be, as ``street_paved`` asks.
OUT_FT = 75.0
#: How often along a street line it is asked.
STEP_FT = 2.0
#: Where no street is straight ahead (the bulb of a dead end), the nearest one
#: counts if it lies no further than this off straight ahead: 20 ft of a straight line
#: 45 ft from the bulb's middle, and too little where a street only ends across the way.
ASIDE_DEG = 12.0
#: ... or if it runs straight at the lot and ends within this of the line: the whole
#: width of a street's end is street line, and half of that width is sideways.
END_FT, HALF_WIDTH_FT, HEAD_ON_DEG = 10.0, 30.0, 30.0
#: ``street_kind_json`` words for a line that is no street of Portland's code, that
#: no car can use, or that only a drive on somebody's own lot makes: no frontage.
NOT_A_STREET = frozenset({"freeway", "limited", "rail", "path", "lane", "drive_on_lot", "drive_off_lot"})
#: The word for a private road or drive on land of its own.
DRIVE = "drive"


def read(owner: str, kept_by: str) -> str:
    """What the record's own two words make of a segment. A word this has not met
    is unread."""
    if kept_by in ("PDXTRANS", "ODOT", "CLACKCO", "Other"):
        return KEPT
    return NOT_KEPT if (owner, kept_by) == ("PDXTRANS", "PRIVATE") else UNREAD


@dataclass(frozen=True)
class Frontage:
    """Feet of a lot's street line by what is in front of it, and the streets.
    ``joins``: what the map says of the nearest street to a private road's line, the
    one that road most likely meets, and that street's name; None without one."""

    feet: Mapping[str, float]
    streets: Mapping[str, tuple[str, ...]]
    joins: tuple[str, str] | None = None

    def ft(self, what: str) -> float:
        return self.feet.get(what, 0.0)

    def enough(self, what: str) -> bool:
        have, line = self.ft(what), sum(self.feet.values())
        return have > 0 and (have >= ENOUGH_FT or have >= line - STEP_FT)

    @property
    def kept(self) -> bool:
        return self.enough(KEPT)


@dataclass(frozen=True)
class Upkeep:
    """The map's segments, indexed."""

    geoms: np.ndarray
    what: np.ndarray
    names: np.ndarray
    tree: Any = field(init=False, repr=False, compare=False, default=None)

    def __post_init__(self) -> None:
        object.__setattr__(self, "tree", shapely.STRtree(self.geoms))

    def ahead(self, at: np.ndarray, out: np.ndarray) -> np.ndarray:
        """The index of the segment in front of each point of ``at`` (n x 2), looking
        along ``out`` (unit vectors), or -1."""
        got = np.full(len(at), -1)
        if not len(at) or not len(self.geoms):
            return got
        points = shapely.points(at)
        rays = shapely.linestrings(np.stack([at, at + out * OUT_FT], axis=1))
        ri, gi = self.tree.query(rays, predicate="intersects")
        off = shapely.distance(points[ri], shapely.intersection(rays[ri], self.geoms[gi]))
        far_first = np.argsort(-off, kind="stable")
        got[ri[far_first]] = gi[far_first]  # the nearest is written last
        left = np.flatnonzero(got < 0)
        if len(left):
            (pi, gi), off = self.tree.query_nearest(points[left], max_distance=OUT_FT, return_distance=True, all_matches=False)
            to = shapely.get_coordinates(
                shapely.line_interpolate_point(self.geoms[gi], shapely.line_locate_point(self.geoms[gi], points[left][pi]))
            ) - at[left][pi]
            faces = (to * out[left][pi]).sum(axis=1)
            straight = faces >= off * math.cos(math.radians(ASIDE_DEG))
            for i in np.flatnonzero(~straight & (off <= HALF_WIDTH_FT) & (abs(faces) <= END_FT)):
                straight[i] = _ends_at(self.geoms[gi[i]], points[left][pi[i]], out[left][pi[i]])
            got[left[pi[straight]]] = gi[straight]
        return got

    def front(self, edges: Any, kinds: Any) -> Frontage:
        """What the street lines of one lot face. ``edges`` and ``kinds`` are s4's
        ``edges_json`` and ``street_kind_json``, decoded or not."""
        return next(self.fronts([(edges, kinds)]))

    def fronts(self, lots: Iterable[tuple[Any, Any]]) -> Iterator[Frontage]:
        """:meth:`front` of each lot, some hundreds asked of the map at once."""
        lots = iter(lots)
        while some := list(islice(lots, 500)):
            asked = [_lines(edges, kinds) for edges, kinds in some]
            ahead = iter(self.ahead(np.concatenate([a.at for a in asked]), np.concatenate([a.out for a in asked])))
            for a in asked:
                feet: dict[str, float] = {}
                streets: dict[str, dict[str, None]] = {}
                for ft, bare, k in zip(a.feet, a.bare, ahead):
                    what = bare if k < 0 else str(self.what[k])
                    feet[what] = feet.get(what, 0.0) + ft
                    if k >= 0:
                        streets.setdefault(what, {})[str(self.names[k])] = None
                joins = None
                if PRIVATE in feet and len(self.geoms):
                    lines = a.at[[bare == PRIVATE for bare in a.bare]]
                    near = int(self.tree.nearest(shapely.multipoints(lines)))
                    joins = str(self.what[near]), str(self.names[near])
                yield Frontage(feet, {what: tuple(names) for what, names in streets.items()}, joins)


def _ends_at(street: Any, at: Any, out: np.ndarray) -> bool:
    """Whether the end of ``street`` nearest ``at`` points at the lot, against ``out``."""
    line = shapely.get_coordinates(street)
    a, b = (line[0], line[1]) if shapely.Point(line[0]).distance(at) <= shapely.Point(line[-1]).distance(at) else (line[-1], line[-2])
    away = b - a
    return float(away @ out) >= math.hypot(*away) * math.cos(math.radians(HEAD_ON_DEG)) > 0


@dataclass(frozen=True)
class _Lines:
    """A lot's street lines as the points they are asked at, the way out of each, the
    feet it stands for, and what it is where the map draws nothing in front of it."""

    at: np.ndarray
    out: np.ndarray
    feet: Sequence[float]
    bare: Sequence[str]


def _lines(edges: Any, kinds: Any) -> _Lines:
    edges, kinds = _told(edges), _told(kinds)
    kinds = kinds if len(kinds) == len(edges) else [None] * len(edges)
    turn = 1.0 if sum(e[0] * e[3] - e[2] * e[1] for e in _near_zero(edges)) >= 0 else -1.0
    at, out, feet, bare = [np.empty((0, 2))], [np.empty((0, 2))], [], []
    for e, kind in zip(edges, kinds, strict=True):
        length = math.dist(e[:2], e[2:4])
        if e[4] != "F" or not length or kind in NOT_A_STREET:
            continue
        n = max(1, round(length / STEP_FT))
        along = (np.arange(n) + 0.5) / n
        at.append(np.outer(1 - along, e[:2]) + np.outer(along, e[2:4]))
        out.append(np.tile([turn * (e[3] - e[1]) / length, -turn * (e[2] - e[0]) / length], (n, 1)))
        feet += [length / n] * n
        bare += [PRIVATE if kind == DRIVE else NO_RECORD] * n
    return _Lines(np.concatenate(at), np.concatenate(out), feet, bare)


def _told(said: Any) -> Sequence[Any]:
    return json.loads(said) if isinstance(said, str) and said else (said if isinstance(said, (list, tuple)) else [])


def _near_zero(edges: Sequence[Any]) -> list[tuple[float, float, float, float]]:
    """The ring moved to its first corner, so the area under it keeps its digits."""
    if not edges:
        return []
    x, y = edges[0][:2]
    return [(e[0] - x, e[1] - y, e[2] - x, e[3] - y) for e in edges]


@lru_cache(maxsize=2)
def load(path: Path = AREA) -> Upkeep:
    """The map as :data:`AREA` holds it."""
    rows = json.loads(path.read_text(encoding="utf-8"))["features"]
    said = [r["properties"] for r in rows]
    return Upkeep(
        np.asarray([shapely.LineString(r["geometry"]["coordinates"]) for r in rows], dtype=object),
        np.asarray([read(p["OWNER"], p["KEPT_BY"]) for p in said], dtype=object),
        np.asarray([p["STREET"] for p in said], dtype=object),
    )
