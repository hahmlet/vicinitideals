"""The street NEAREST the building, where a code names it as the one the front
doors must face (FOLLOWUPS 612; ``flats/config/door_nearest.yaml``).

Clackamas County's Ord. ZDO-294, effective 2027-01-01: "For corner or through
lots, the entry orientation requirement shall apply to the street located
nearest to the structure, unless one of the street-facing lot lines is
considered a rear lot line ... Where two streets are located equidistant to the
structure, the applicant may choose which street to orient the entry towards."
Before it, doors that faced either street served, so a building could stand its
end 5 ft from one street and its doors on the other, 40 ft off.

:func:`governs` says whether a zone's entrance rule is one of these on the day
whose law is applied. :func:`nearest` keeps the street lines of a lot that are
the nearest street's, given the drawn building; the callers then read the doors
against those lines alone.

What is read cautiously, since the drawing is held YELLOW and never RED here:

* a street line the doors may not face (a private drive) is still a street for
  finding the nearest one, and leaves nothing to face where it is nearest: the
  county's "road" takes in a private way to three lots or more;
* a through lot's line on a collector or a busier road may be its REAR line,
  which the rule leaves out. So where another street lies opposite, the nearest
  street serves only when it is read as local: then both readings name it.
"""

from __future__ import annotations

import functools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from flats.geom.corner import CORNER_MIN_DEG
from flats.geom.edges import BEARING_CLUSTER_TOL_DEG, Edge, EdgeClass, LotEdges, bearing_delta

CONFIG = Path(__file__).resolve().parents[1] / "config" / "door_nearest.yaml"

#: Two streets whose distances differ by no more than this are "equidistant":
#: the drawing's corners are rounded to 0.1 ft, so each distance is good to
#: about that. No allowance is given past it.
EQUAL_FT = 0.2
#: A line this near the line of another, measured across it, is the same
#: street frontage; past it, a street of its own (as
#: :data:`flats.geom.corner.END_LINE_REACH_FT` reads a through lot's end).
SAME_LINE_FT = 10.0
#: A piece shorter than this that meets a longer street line at less than a
#: corner's turn, or lies between two, is the rounding of a corner: part of
#: both streets and the nearest of neither
#: (:data:`flats.ingest.quadfit.DOOR_LINE_MIN_FT`).
ROUNDING_FT = 20.0
#: Two touching lines both this long or longer that turn less than a corner
#: does (:data:`flats.geom.corner.CORNER_MIN_DEG`) are one street that bends
#: (:data:`flats.ingest.quadfit.CURVE_PIECE_MAX_FT`).
BEND_FT = 40.0
_TOUCH_FT = 0.5


@dataclass(frozen=True, slots=True)
class Section:
    name: str
    entrance: str
    effective: date
    enacted: str
    quote: str
    says: str


@functools.lru_cache(maxsize=2)
def sections(path: Path = CONFIG) -> tuple[Section, ...]:
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return tuple(Section(**body) for body in doc.get("sections") or ())


def governs(rules: Any, on: date) -> Section | None:
    """The section that names the nearest street for the front doors of a zone
    on the day ``on``; None where its entrance rule is another text's, asks
    nothing, or the words are not yet law."""
    values = getattr(rules, "values", None)
    value = values.get("entrance_faces_street") if isinstance(values, Mapping) else None
    quote = str(getattr(getattr(value, "prov", None), "quote", None) or "")
    if not quote or rules.get("entrance_faces_street") in (None, "none", "not_required"):
        return None
    document = quote.split("#", 1)[0]
    return next((s for s in sections() if s.entrance == document and on >= s.effective), None)


def on_street(e: Edge) -> bool:
    """A street lot line, never an alley: also one a reading of a through lot
    has renamed its rear line (:func:`flats.geom.corner.rear_end`), which is
    still on a street."""
    if e.alley:
        return False
    if e.cls in (EdgeClass.front, EdgeClass.street_side):
        return True
    return e.public_road or e.street_rank is not None or e.through_rank is not None


def _ends(e: Edge) -> tuple[tuple[float, float], tuple[float, float]]:
    return (e.x1, e.y1), (e.x2, e.y2)


def _touch(a: Edge, b: Edge) -> bool:
    return any(math.dist(p, q) <= _TOUCH_FT for p in _ends(a) for q in _ends(b))


def _carries_on(a: Edge, b: Edge) -> bool:
    """Whether ``b`` starts where ``a`` stops and goes on ahead. Two streets
    that meet in the point of a wedge touch too, and turn back on each other."""
    for p, far in (_ends(a), _ends(a)[::-1]):
        for q, on in (_ends(b), _ends(b)[::-1]):
            if math.dist(p, q) <= _TOUCH_FT:
                return (far[0] - p[0]) * (on[0] - q[0]) + (far[1] - p[1]) * (on[1] - q[1]) < 0
    return False


def _across_ft(a: Edge, b: Edge) -> float:
    """How far ``b``'s middle lies from the endless line ``a`` is on."""
    size = math.hypot(a.x2 - a.x1, a.y2 - a.y1) or 1.0
    mx, my = (b.x1 + b.x2) / 2.0 - a.x1, (b.y1 + b.y2) / 2.0 - a.y1
    return abs(mx * (a.y2 - a.y1) - my * (a.x2 - a.x1)) / size


def _same(a: Edge, b: Edge) -> bool:
    turn = bearing_delta(a.bearing_deg, b.bearing_deg)
    if turn <= BEARING_CLUSTER_TOL_DEG and _across_ft(a, b) <= SAME_LINE_FT:
        return True
    return min(a.length_ft, b.length_ft) >= BEND_FT and turn < CORNER_MIN_DEG and _carries_on(a, b)


def _runs_on(run: Sequence[Edge], e: Edge) -> bool:
    """Whether the line ``e`` carries on from a bent frontage: one street, a
    cul-de-sac's straight and its bulb."""
    return any(_touch(o, e) and bearing_delta(o.bearing_deg, e.bearing_deg) < CORNER_MIN_DEG for o in run)


def _rounds(e: Edge, lines: Sequence[Edge]) -> bool:
    """Whether ``e`` is the rounding of a corner, not a street of its own."""
    beside = [o for o in lines if o is not e and o.length_ft > e.length_ft and _touch(e, o)]
    return e.length_ft < ROUNDING_FT and (
        len(beside) >= 2 or any(bearing_delta(e.bearing_deg, o.bearing_deg) < CORNER_MIN_DEG for o in beside)
    )


def _curves(a: Sequence[Edge], b: Sequence[Edge]) -> bool:
    """Whether two sets of lines are one street that curves: one carries on from
    the other, and no line of either stands at a corner's turn from any other,
    so small turns that add up to a corner stay two streets. (22E05CC03800 is
    one street: four 40 ft lines, each 9 degrees off the last.)"""
    both = [*a, *b]
    return any(_carries_on(p, q) for p in a for q in b) and all(
        bearing_delta(p.bearing_deg, q.bearing_deg) < CORNER_MIN_DEG for p in both for q in both
    )


def nearest(
    edges: LotEdges | None,
    ring: Sequence[Sequence[float]] | None,
    runs: Sequence[Sequence[Edge]] = (),
) -> tuple[Edge, ...] | None:
    """The street lines of the street nearest the drawn building ``ring``, both
    where two are equidistant. ``runs`` are the lot's bent frontages, each one
    street however it turns. None where the lot has one street, so the rule
    asks nothing new. Empty where which street the code means is not known."""
    from shapely.geometry import LineString, Polygon

    if edges is None or not ring or len({tuple(p) for p in ring}) < 3:
        return None
    lines = [e for e in edges.edges if on_street(e)]
    # The streets, each a set of lines: a bent frontage whole, then lines that
    # carry on along the same line.
    streets: list[list[Edge]] = [[e for e in run if e in lines] for run in runs]
    bent = len(streets)
    taken = {id(e) for run in streets for e in run}
    rest = sorted((e for e in lines if id(e) not in taken), key=lambda e: -e.length_ft)
    for e in rest:
        if _rounds(e, lines):
            continue
        home = next(
            (s for n, s in enumerate(streets) if any(_same(o, e) for o in s) or (n < bent and _runs_on(s, e))), None
        )
        if home is None:
            streets.append([e])
        else:
            home.append(e)
    joined: list[list[Edge]] = []
    for street in (s for s in streets if s):
        while met := next((s for s in joined if _curves(s, street)), None):
            joined.remove(met)
            street = [*met, *street]
        joined.append(street)
    streets = joined
    if len(streets) < 2:
        return None
    building = Polygon([(float(p[0]), float(p[1])) for p in ring])
    far = [min(building.distance(LineString(_ends(e))) for e in s) for s in streets]
    near = [s for s, d in zip(streets, far, strict=True) if d <= min(far) + EQUAL_FT]
    others = [e for s in streets if s not in near for e in s]
    kept: list[Edge] = []
    for street in near:
        opposite = any(
            bearing_delta(e.bearing_deg, o.bearing_deg) <= BEARING_CLUSTER_TOL_DEG and _across_ft(e, o) > SAME_LINE_FT
            for e in street for o in (*others, *(x for s in near if s is not street for x in s))
        )
        ranks = {e.street_rank if e.street_rank is not None else e.through_rank for e in street}
        if opposite and ranks != {0}:
            continue
        kept.extend(street)
    return tuple(kept)


__all__ = ["CONFIG", "EQUAL_FT", "Section", "governs", "nearest", "on_street", "sections"]
