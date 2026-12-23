"""Whether a private way beside a lot can be a shared court (FOLLOWUPS 326).

A shared court is a street paved as one space for cars and people, and a lot
whose front lot line is on one may not hold a fourplex. No map marks one, so a
lot that touches a private road or drive was held. Two readings rule the court
out (``flats/config/shared_court.yaml`` holds the place, the dates and the
quotes):

* :data:`NO_NEW_PLAT` -- no land division recorded since the shared court was
  written into the code reaches the ground within :data:`BESIDE_FT` of any of
  the lot's private street lines. A court lies in a tract and a land division
  makes the tract, so the way is older than the concept or, like a
  condominium's drive, lies in no tract at all.
* :data:`PUBLIC_FRONT` -- the lot is a plain corner of one public street line
  and one private one, and the public line is the shorter: the code's front lot
  line is the shortest street line. The private line counts only for the length
  its tract lies along (:func:`tract_reach`), because a front lot line may be a
  SEGMENT of a lot line that abuts a street; a private way touching a few feet
  of a long side line could be the shorter.

Either is an answer of "not on one". Neither ever says a way IS a court, and a
lot neither reaches stays unread and held. Everything here is a pure function
of one lot's lines and the polygons handed in.
"""

from __future__ import annotations

import functools
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from flats.geom.corner import EQUAL_LINE_FT, two_streets
from flats.geom.private_street import DRIVE_KINDS, OFF_FT, STREET_CLASS, outward

CONFIG = Path(__file__).resolve().parents[1] / "config" / "shared_court.yaml"
#: The bridge row key: :data:`NO_NEW_PLAT`, :data:`PUBLIC_FRONT` or absent.
ROW_KEY = "shared_court_ruled_out"
NO_NEW_PLAT = "no_new_plat"
PUBLIC_FRONT = "public_front"
RULED_OUT: frozenset[str] = frozenset({NO_NEW_PLAT, PUBLIC_FRONT})
#: s4's street kind for a line on an ordinary public street.
PUBLIC_KIND = "street"
#: How far to either side of a private street line a newer plat is looked for:
#: past the full width of the narrowest private street, so a plat drawn a few
#: feet off the tax lots is still met.
BESIDE_FT = 25.0
#: A newer plat's ground in that strip that counts as touching it, in square
#: feet: the maps' own corners overlap by less.
TOUCH_SQFT = 10.0
#: How far apart the points along a private line are set when the tract beside
#: it is measured, :data:`flats.geom.private_street.OFF_FT` off the lot (the
#: city's tracts and the tax lots are drawn up to 4 ft apart).
STEP_FT = 1.0
#: Two street lines share the lot's corner where their ends are this close.
JOIN_FT = 1.0


@dataclass(frozen=True, slots=True)
class Place:
    layer_id: str
    first_partition_year: int
    last_book_before: int
    plats: str
    quotes: Mapping[str, str]


QUOTES = (
    "effective",
    "new_concept",
    "in_a_tract",
    "still_in_a_tract",
    "private_way_in_a_tract",
    "tract",
    "court",
    "front_line",
)


@functools.lru_cache(maxsize=2)
def load(path: Path = CONFIG) -> dict[str, Place]:
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {
        str(k): Place(
            layer_id=str(k),
            first_partition_year=int(v["first_partition_year"]),
            last_book_before=int(v["last_book_before"]),
            plats=str(v["plats"]),
            quotes={q: str(v[q]) for q in QUOTES},
        )
        for k, v in (doc.get("places") or {}).items()
    }


def private_lines(edges: Sequence[Sequence[Any]], kinds: Sequence[Any]) -> list[Sequence[Any]]:
    """The lot's street lines a private road or drive makes."""
    return [e for e, k in zip(edges, kinds, strict=True) if e[4] == STREET_CLASS and k in DRIVE_KINDS]


def new_plat_beside(line: Sequence[Any], tree: Any, plats: Sequence[Any]) -> bool:
    """Whether a plat of ``plats`` (indexed by ``tree``) covers ground within
    :data:`BESIDE_FT` of the line, on either side: the lot's own plat counts."""
    from shapely.geometry import LineString

    x1, y1, x2, y2 = (float(v) for v in line[:4])
    strip = LineString([(x1, y1), (x2, y2)]).buffer(BESIDE_FT, cap_style="flat")
    return any(plats[int(i)].intersection(strip).area > TOUCH_SQFT for i in tree.query(strip))


def tract_reach(line: Sequence[Any], lot: Any, tree: Any, tracts: Sequence[Any]) -> float:
    """The feet of the line one of ``tracts`` (indexed by ``tree``) lies along:
    the points :data:`STEP_FT` apart and :data:`OFF_FT` outside the lot that
    land in one. 0.0 where the lot's shape does not tell its outward side."""
    from shapely.geometry import Point

    x1, y1, x2, y2 = (float(v) for v in line[:4])
    length = math.hypot(x2 - x1, y2 - y1)
    out = outward(x1, y1, x2, y2, lot)
    if out is None or not length:
        return 0.0
    n = max(int(length / STEP_FT), 1)
    hits = 0
    for j in range(n):
        f = (j + 0.5) / n
        probe = Point(x1 + (x2 - x1) * f + out[0] * OFF_FT, y1 + (y2 - y1) * f + out[1] * OFF_FT)
        hits += any(tracts[int(i)].covers(probe) for i in tree.query(probe))
    return length * hits / n


def _joined(a: Sequence[Any], b: Sequence[Any]) -> bool:
    ends = lambda e: ((float(e[0]), float(e[1])), (float(e[2]), float(e[3])))  # noqa: E731
    return any(math.dist(p, q) <= JOIN_FT for p in ends(a) for q in ends(b))


def public_front(
    edges: Sequence[Sequence[Any]],
    kinds: Sequence[Any],
    bearings: Sequence[float],
    reach: Callable[[Sequence[Any]], float],
) -> bool:
    """Whether the lot's front lot line is plainly its public street line.

    Only a plain corner is read: exactly two street lines, one public and one
    private, in two directions (:func:`flats.geom.corner.two_streets`), meeting
    at the lot's own corner. A through lot has a front lot line on each street
    and a third street line needs its own measure, so neither is read. The
    public line must be shorter than the private way's own ``reach`` along the
    other by more than :data:`flats.geom.corner.EQUAL_LINE_FT`: between equal
    lines the owner chooses, and nothing here chooses for them."""
    street = [(e, k) for e, k in zip(edges, kinds, strict=True) if e[4] == STREET_CLASS]
    if len(street) != 2 or not two_streets(list(bearings)):
        return False
    public = [e for e, k in street if k == PUBLIC_KIND]
    private = [e for e, k in street if k in DRIVE_KINDS]
    if len(public) != 1 or len(private) != 1 or not _joined(public[0], private[0]):
        return False
    x1, y1, x2, y2 = (float(v) for v in public[0][:4])
    return math.hypot(x2 - x1, y2 - y1) + EQUAL_LINE_FT < reach(private[0])


__all__ = [
    "BESIDE_FT",
    "CONFIG",
    "NO_NEW_PLAT",
    "PUBLIC_FRONT",
    "QUOTES",
    "ROW_KEY",
    "RULED_OUT",
    "TOUCH_SQFT",
    "Place",
    "load",
    "new_plat_beside",
    "private_lines",
    "public_front",
    "tract_reach",
]
