"""A door wall that faces a street from across the lot's own yard (FOLLOWUPS 367).

The drawn-door hold (ENTRANCE-DRAWN; :func:`flats.ingest.quadfit.
drawn_door_turned`) credits a long wall against a street only where the wall
stands within 20 ft of the building's nearest reach to any street
(``DOOR_STREET_REACH_FT``). That 20 ft is ours, a judgement of 2026-11-08; no
code prints it. The entrance sections copied from the state's Large Cities
Model Code test the door by its place on the longest street-facing wall and by
its angle to the street, and print no distance; Portland's defines the
street-facing facade by the angle alone (33.910.030, "at an angle of 45
degrees or less from a street lot line"). So a corner lot's building that
stands end-on to one street, its 80 ft door wall looking across its own yard
at the other, meets them, and was held YELLOW.

This module reads that case, and only that one. A wall faces a far street
where all of these hold (:func:`faces`; rulings.yaml
``2026-12-23-doors-face-a-street-across-their-own-yard``):

* the zone's own entrance rule is one of the sections of
  ``flats/config/door_street.yaml`` (:func:`reached`), read whole for a
  distance and for a named street and printing neither;
* the wall is the one the front doors and their steps are drawn on
  (:func:`flats.foundation.frame.frame`'s front), never merely either long
  wall;
* one public street line lies straight out in front of at least ``min_ft`` of
  that wall, measured along the wall, within the code's printed angle
  (:func:`stretch_ahead`): a street the wall only lines up with, off to one
  side, is not faced;
* the ground from the wall to that stretch is the lot's own, with neither the
  drawn parking court nor the drawn lane on it.

Anything else keeps the nearer reading and its hold.

At every distance the ground between is asked about too (FOLLOWUPS 531): a
foot of wall that sees the street only over the drawn parking court is no foot
of wall facing it (``past`` of :func:`ahead_ft`), and a row of townhouse lots,
which is held to no distance, faces a street past the 20 ft only across open
yard (:func:`open_ahead`).
"""

from __future__ import annotations

import functools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from flats.foundation.frame import frame
from flats.geom.edges import bearing_deg, bearing_delta

CONFIG = Path(__file__).resolve().parents[1] / "config" / "door_street.yaml"

FACES_FIELD = "entrance_faces_street"
ANGLE_FIELD = "entrance_angle_max_deg"

#: The lot's outline and the drawn rings are rounded to 0.1 ft or finer; ground
#: this near the outline, or this thin a touch of the court, is no gap.
_EDGE_TOL_FT = 0.5
_AREA_TOL_SQFT = 1.0
#: A gently curved frontage is read as one straight line, and the outline bows
#: in from it: 1.3 ft on 22E28CA00702's 81 ft, 20 sq ft that are nobody's yard
#: but the street line's own error.
_BOW_FT = 2.0

Pt = tuple[float, float]


@dataclass(frozen=True, slots=True)
class Section:
    """One entrance section read as naming neither a distance nor a street."""

    name: str
    faces: str
    angle: str
    choice: str
    says: str


@functools.lru_cache(maxsize=1)
def sections(path: Path = CONFIG) -> tuple[Section, ...]:
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return tuple(Section(**{k: str(v) for k, v in body.items()}) for body in doc.get("sections") or ())


def _quote(rules: Any, field: str) -> str | None:
    value = (getattr(rules, "values", None) or {}).get(field)
    return getattr(getattr(value, "prov", None), "quote", None)


def reached(rules: Any) -> bool:
    """Whether the zone's entrance rule is one of :func:`sections`: required
    of any street, a printed angle, both quoting the same section's lines."""
    if rules.get(FACES_FIELD) != "required" or not float(rules.get(ANGLE_FIELD) or 0.0) > 0.0:
        return False
    faces, angle = _quote(rules, FACES_FIELD), _quote(rules, ANGLE_FIELD)
    return any(s.faces == faces and s.angle == angle for s in sections())


def stretch_ahead(
    wall: tuple[Sequence[float], Sequence[float]],
    centre: Pt,
    line: Sequence[Pt],
    turn_deg: float,
    min_ft: float,
    band_ft: float,
) -> Any | None:
    """The part of the street ``line`` (its points in order) straight out in
    front of the ``wall`` of a building centred on ``centre`` -- between the
    lines square to the wall at its two ends, on the side away from the
    building -- or None where it lies in front of less than ``min_ft`` of the
    wall (:func:`_across_ft`) or its chord stands more than ``turn_deg`` off
    the wall."""
    from shapely.geometry import LineString, Point, Polygon

    if len(line) < 2:
        return None
    (ax, ay), (bx, by) = (float(wall[0][0]), float(wall[0][1])), (float(wall[1][0]), float(wall[1][1]))
    length = math.hypot(bx - ax, by - ay)
    if length <= 0.0:
        return None
    nx, ny = -(by - ay) / length, (bx - ax) / length
    mx, my = (ax + bx) / 2.0, (ay + by) / 2.0
    if (centre[0] - mx) * nx + (centre[1] - my) * ny > 0.0:
        nx, ny = -nx, -ny
    band = Polygon(
        (
            (ax, ay),
            (bx, by),
            (bx + nx * band_ft, by + ny * band_ft),
            (ax + nx * band_ft, ay + ny * band_ft),
        )
    )
    street = LineString(line)
    seen = street.intersection(band)
    if seen.is_empty or _across_ft((ax, ay), (bx, by), (seen,)) < min_ft:
        return None
    parts = getattr(seen, "geoms", (seen,))
    along = [street.project(Point(p)) for g in parts if hasattr(g, "coords") for p in g.coords]
    if not along:
        return None
    p0, p1 = street.interpolate(min(along)), street.interpolate(max(along))
    if bearing_delta(bearing_deg(ax, ay, bx, by), bearing_deg(p0.x, p0.y, p1.x, p1.y)) > turn_deg:
        return None
    return seen


def _across_ft(a: Pt, b: Pt, seen: Sequence[Any], past: Any = None) -> float:
    """How many feet of the wall from ``a`` to ``b`` the street stretches
    ``seen`` lie in front of, each foot of the wall counted once. A street
    running off at an angle is longer than the wall it stands before: 23 ft of
    39th Avenue at 45 degrees is ahead of 16 ft of the wall (1S204BA00103).
    Where the ground ``past`` (the parking court) is given, a foot of wall that
    sees the stretch only over it is not counted (FOLLOWUPS 531)."""
    length = math.hypot(b[0] - a[0], b[1] - a[1])
    ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
    spans = []
    for part in (g for s in seen for g in getattr(s, "geoms", (s,))):
        if hasattr(part, "coords"):
            at = [(x - a[0]) * ux + (y - a[1]) * uy for x, y in part.coords]
            shut = () if past is None else _shut_spans(a, (ux, uy), at, part, past)
            spans.extend(_less((min(at), max(at)), shut))
    total, end = 0.0, -math.inf
    for lo, hi in sorted(spans):
        total += max(0.0, hi - max(lo, end))
        end = max(end, hi)
    return total


def _shut_spans(a: Pt, u: Pt, at: Sequence[float], part: Any, past: Any) -> list[tuple[float, float]]:
    """The spans of the wall through ``a`` along ``u`` that have ``past``
    between them and the street stretch ``part``, whose points stand ``at``
    feet along it."""
    from shapely import make_valid
    from shapely.geometry import Polygon

    foot = [(a[0] + u[0] * t, a[1] + u[1] * t) for t in at]
    if len(foot) < 2 or max(at) - min(at) <= 1e-6:
        return []
    cut = make_valid(Polygon([*part.coords, *reversed(foot)])).intersection(past)
    out = []
    for g in getattr(cut, "geoms", (cut,)):
        if g.area > 0.0:
            t = [(x - a[0]) * u[0] + (y - a[1]) * u[1] for x, y in g.exterior.coords]
            out.append((min(t), max(t)))
    return out


def _less(span: tuple[float, float], shut: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    """``span`` with the ``shut`` spans taken out of it."""
    left, at = [], span[0]
    for lo, hi in sorted(shut):
        if lo > at:
            left.append((at, min(lo, span[1])))
        at = max(at, hi)
    if at < span[1]:
        left.append((at, span[1]))
    return left


def ground(ring: Any) -> Any | None:
    """The drawn ``ring`` (the parking court) as ground a door may not look
    over, drawn in by :data:`_EDGE_TOL_FT` so that a touch of it, or the wall
    it is drawn against, is nothing between; None where none is drawn."""
    shape = _ring(ring)
    return None if shape is None else shape.buffer(-_EDGE_TOL_FT)


def joined(
    wall: tuple[Sequence[float], Sequence[float]],
    lines: Sequence[tuple[float, float, float, float]],
    turn_deg: float,
    reach_ft: float,
) -> list[tuple[float, float, float, float]]:
    """The street ``lines`` within ``turn_deg`` of the ``wall`` that come
    within ``reach_ft`` of it, and those within the angle they run on into end
    to end: a frontage drawn in pieces, as where it rounds a corner, is one
    street."""
    from shapely.geometry import LineString

    face = bearing_deg(*wall[0][:2], *wall[1][:2])
    line = LineString([tuple(p[:2]) for p in wall])
    turned = [ln for ln in lines if bearing_delta(face, bearing_deg(*ln)) <= turn_deg]
    return _grown([ln for ln in turned if line.distance(LineString((ln[:2], ln[2:]))) <= reach_ft], turned)


def run_on(
    wall: tuple[Sequence[float], Sequence[float]],
    seen: Sequence[tuple[float, float, float, float]],
    lines: Sequence[tuple[float, float, float, float]],
    turn_deg: float,
) -> list[tuple[float, float, float, float]]:
    """The street pieces ``seen`` a ``wall`` is already found to face, with every
    piece of the lot's own street ``lines`` within ``turn_deg`` of it that they
    run on into end to end, however short: the rounding of a corner, a bend's
    chords beside a straight stretch (FOLLOWUPS 544)."""
    face = bearing_deg(*wall[0][:2], *wall[1][:2])
    return _grown(seen, [ln for ln in lines if bearing_delta(face, bearing_deg(*ln)) <= turn_deg])


def _grown(
    seeds: Sequence[tuple[float, float, float, float]], lines: Sequence[tuple[float, float, float, float]]
) -> list[tuple[float, float, float, float]]:
    """``seeds`` and the ``lines`` they reach, touching end to end."""
    got = list(seeds)
    rest = [ln for ln in lines if ln not in got]
    for near in got:  # grows as pieces join
        for ln in [ln for ln in rest if _touch(near, ln)]:
            got.append(ln)
            rest.remove(ln)
    return got


def not_own(lot: Any, court: Any = None) -> Any | None:
    """Ground a home's door may not look across to a street: the drawn parking
    ``court`` (as :func:`ground` gives it), and all that is not the ``lot``'s own.
    A street the door sees only over a neighbour's land runs past the lot, not in
    front of the door along the lot's own line (FOLLOWUPS 544). The lot is taken
    out to :data:`_BOW_FT`, the street line's own error."""
    from shapely import box, union

    if lot is None:
        return court
    x1, y1, x2, y2 = lot.bounds
    far = max(x2 - x1, y2 - y1)
    others = box(x1 - far, y1 - far, x2 + far, y2 + far).difference(lot.buffer(_BOW_FT))
    return others if court is None else union(others, court)


def _touch(a: Sequence[float], b: Sequence[float]) -> bool:
    return any(math.dist(p, q) <= _EDGE_TOL_FT for p in (a[:2], a[2:]) for q in (b[:2], b[2:]))


def ahead_ft(
    wall: tuple[Sequence[float], Sequence[float]],
    centre: Pt,
    lines: Sequence[tuple[float, float, float, float]],
    turn_deg: float,
    band_ft: float,
    past: Any = None,
) -> float:
    """How many feet of the ``wall`` have one of the street ``lines``, each
    within ``turn_deg`` of it, straight out in front (:func:`stretch_ahead`,
    :func:`_across_ft`). Pieces of one street add up. The band opens :data:`_EDGE_TOL_FT` behind the wall,
    so a wall drawn on its street line still faces it. A foot of wall that sees
    the street only over the ground ``past`` (:func:`ground`) is not counted."""
    (ax, ay), (bx, by) = wall[0][:2], wall[1][:2]
    back = math.hypot(centre[0] - (ax + bx) / 2.0, centre[1] - (ay + by) / 2.0)
    if back <= 0.0:
        return 0.0
    # The wall is square to the line from its middle to the centre.
    ux = (centre[0] - (ax + bx) / 2.0) / back * _EDGE_TOL_FT
    uy = (centre[1] - (ay + by) / 2.0) / back * _EDGE_TOL_FT
    set_in = ((ax + ux, ay + uy), (bx + ux, by + uy))
    seen = (stretch_ahead(set_in, centre, ((x1, y1), (x2, y2)), turn_deg, 0.0, band_ft) for x1, y1, x2, y2 in lines)
    return _across_ft(*set_in, [s for s in seen if s is not None], past)


def _ring(points: Any) -> Any | None:
    from shapely import make_valid
    from shapely.geometry import Polygon

    return make_valid(Polygon(points)) if points and len(points) >= 4 else None


def _open_yard(wall: tuple[Pt, Pt], seen: Any, lot: Any, drawn: Sequence[Any], bow_ft: float = 0.0) -> bool:
    """Whether the ground between ``wall`` and the street stretch ``seen`` is
    all the lot's own and carries none of the ``drawn`` rings: the hull of
    the stretch and the part of the wall it lies straight in front of. Ground
    within ``bow_ft`` of the stretch itself is the street line's
    (:data:`_BOW_FT`)."""
    from shapely.geometry import LineString, MultiPoint, Point

    line = LineString(wall)
    pts = [p for g in getattr(seen, "geoms", (seen,)) if hasattr(g, "coords") for p in g.coords]
    foot = [line.interpolate(line.project(Point(p))) for p in pts]
    yard = MultiPoint([*pts, *((p.x, p.y) for p in foot)]).convex_hull
    past = yard.difference(lot.buffer(_EDGE_TOL_FT))
    if (past.difference(seen.buffer(bow_ft)) if bow_ft else past).area > _AREA_TOL_SQFT:
        return False
    return all(ring is None or yard.intersection(ring).area <= _AREA_TOL_SQFT for ring in drawn)


def open_ahead(
    drawing: Mapping[str, Any],
    walls: Sequence[tuple[Pt, Pt]],
    lines: Sequence[tuple[float, float, float, float]],
    runs: Sequence[Sequence[Pt]],
    lot: Any,
    turn_deg: float,
    min_ft: float,
    band_ft: float,
) -> bool:
    """Whether one of the door ``walls`` of a row of townhouse lots has the
    street ``lines`` (each within ``turn_deg`` of it), or one bent frontage of
    ``runs``, straight out in front of ``min_ft`` of it at whatever distance,
    all the ground between open yard of the row's own (:func:`_open_yard`):
    every home of the row has its door on that wall, so what stands before any
    of them counts (FOLLOWUPS 531)."""
    building = _ring(drawing.get("building"))
    if building is None or lot is None:
        return False
    centre = (building.centroid.x, building.centroid.y)
    drawn = [_ring(drawing.get("court")), _ring(drawing.get("lane"))]
    for wall in walls:
        a, b = (float(wall[0][0]), float(wall[0][1])), (float(wall[1][0]), float(wall[1][1]))
        ways = [((x1, y1), (x2, y2)) for x1, y1, x2, y2 in lines]
        ahead = [stretch_ahead((a, b), centre, way, turn_deg, 0.0, band_ft) for way in ways]
        near = [s for s in ahead if s is not None]
        bends = [stretch_ahead((a, b), centre, run, turn_deg, min_ft, band_ft) for run in runs]
        for seen in (near, *([s] for s in bends if s is not None)):
            if _across_ft(a, b, seen) >= min_ft and all(_open_yard((a, b), s, lot, drawn, _BOW_FT) for s in seen):
                return True
    return False


def faces(
    drawing: Mapping[str, Any],
    streets: Sequence[tuple[float, float, float, float]],
    lines: Sequence[Sequence[Pt]],
    lot: Any,
    turn_deg: float,
    min_ft: float,
    band_ft: float,
) -> bool:
    """Whether ``drawing`` stands its front doors toward one of the public
    street ``lines`` across the lot's own open yard (module docstring).
    ``streets`` are the lines the foundation names the front wall by, ``lot``
    the lot's outline."""
    ring = drawing.get("building")
    if not ring or lot is None or not streets:
        return False
    try:
        fr = frame(ring, streets)
    except ValueError:
        return False
    wall = (tuple(map(float, fr.fl)), tuple(map(float, fr.fr)))
    centre = (
        (fr.fl[0] + fr.fr[0] + fr.bl[0] + fr.br[0]) / 4.0,
        (fr.fl[1] + fr.fr[1] + fr.bl[1] + fr.br[1]) / 4.0,
    )
    drawn = [_ring(drawing.get("court")), _ring(drawing.get("lane"))]
    for line in lines:
        seen = stretch_ahead(wall, centre, line, turn_deg, min_ft, band_ft)
        if seen is not None and _open_yard(wall, seen, lot, drawn):
            return True
    return False


__all__ = ["CONFIG", "Section", "ahead_ft", "faces", "ground", "joined", "not_own", "open_ahead", "reached", "run_on", "sections", "stretch_ahead"]
