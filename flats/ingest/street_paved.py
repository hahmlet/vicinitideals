"""A street the plan uses that the city's own paving record does not show
(FOLLOWUPS 532).

A lot line is a street line where a street is mapped beside it, and RLIS maps
132nd Ave past 1N2E26AB  -06100 as it maps any other: a line in a right-of-way.
Nobody built it. The drive opened onto grass and trees, the doors looked at
them, and the lot was GREEN.

Where a city records the pavement of its streets (:data:`RECORDS`), the record
is asked. The record is a list of paved streets, so a street absent from it may
still be there: a gravel one, or one the city does not keep up. Whether it is
built is then a fact nobody has read, and the lot is YELLOW, never RED
(coordinator 2026-12-25, rulings.yaml
``2026-12-25-street-not-on-the-paving-record-coordinator-call``). Two uses are
asked about:

* **the drive**: where the drawn drive, lane or parking court meets a street
  line (:func:`mouths`), and
* **the doors**, where the zone makes them face a street: the best door wall
  must have :data:`DOORS_MIN_FT` of recorded street in front of it.

Each is asked by a box straight out of the lot line, :data:`OUT_FT` deep: past
the far half of the widest city street and short of the next one. In it must
lie a recorded pavement line, or a street seen built and written down
(:data:`SEEN_PATH`: the point, who looked and at what).

An alley, a private road and a private drive are on no such record and are not
asked about. Nor is any place that keeps none: there the street stands on the
maps alone, as it always has.
"""

from __future__ import annotations

import csv
import dataclasses
import math
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence

from flats.geom.edges import EdgeClass

#: The places whose record is of every street the city keeps, by jurisdiction,
#: and the snapshot dataset it is. A county's own roads are no such record: a
#: street missing from it may be a city's.
RECORDS: Mapping[str, str] = {
    "portland": "pave_width_portland",
    "wilsonville": "street_width_wilsonville",
}
#: ``x,y,street,why``: streets not on the record that a reader saw built.
SEEN_PATH = Path(__file__).resolve().parents[1] / "config" / "streets_seen_built.csv"
#: How far along the street from such a point it is still that street.
SEEN_FT = 60.0
#: The box: half a drive's mouth to either side, and how deep.
HALF_FT, OUT_FT = 12.0, 75.0
#: Feet of door wall that must have recorded street before them, as the doors'
#: own check asks (:data:`flats.ingest.quadfit.DOOR_LINE_MIN_FT`), and the
#: spacing they are asked at.
DOORS_MIN_FT, STEP_FT = 20.0, 4.0
#: A street line farther off than this is not what the doors look at.
_LOOK_FT = 300.0
#: How near a drawn part must stand to a street line to open onto it.
_TOUCH_FT = 2.0
#: How far off a lot line its outer side is told from its inner.
_OUT_FT = 10.0

FLAG = "ACCESS-STREET-NOT-ON-RECORD"
REASON = "STREET_NOT_ON_PAVING_RECORD"
RULING = "rulings.yaml 2026-12-25-street-not-on-the-paving-record-coordinator-call"


@lru_cache(maxsize=2)
def seen(path: Path = SEEN_PATH) -> tuple[tuple[float, float], ...]:
    """The points of :data:`SEEN_PATH`."""
    with path.open(encoding="utf-8", newline="") as fh:
        return tuple((float(r["x"]), float(r["y"])) for r in csv.DictReader(fh))


def built(x: float, y: float, nx: float, ny: float, edges: Any, half: float = HALF_FT) -> bool:
    """Whether the record ``edges`` (:class:`flats.geom.curbs.StreetEdges`), or
    a reader, shows a street straight out of the lot line at ``(x, y)``."""
    import shapely
    from shapely.geometry import Polygon

    tx, ty = -ny, nx
    corners = ((half, 0.0), (-half, 0.0), (-half, OUT_FT), (half, OUT_FT))
    box = Polygon([(x + tx * w + nx * d, y + ty * w + ny * d) for w, d in corners])
    lines = edges.width_geoms
    if len(lines) and bool(shapely.intersects(lines[_near(edges, box)], box).any()):
        return True
    return any(math.dist((x, y), p) <= SEEN_FT + OUT_FT and box.distance(shapely.Point(p)) <= SEEN_FT for p in seen())


def _near(edges: Any, box: Any) -> Any:
    return edges._widths.query(box)


def _public(lot: Any) -> list[Any]:
    """The lot's street lines on a public street. A lot read without its
    freeway line carries no word of which are (1N2E26AB  -06100): there, the
    ones with a street's name."""
    lines = [e for e in lot.edges.edges if e.cls in (EdgeClass.front, EdgeClass.street_side) and not e.alley]
    return [e for e in lines if e.public_road] or [e for e in lines if e.street_name]


def _streets(lot: Any) -> tuple[list[tuple[Any, Any]], list[Any]]:
    """The lot's public street lines, and every other line a car may come in
    from: an alley, a private road or drive."""
    from shapely.geometry import LineString

    public, other, asked = [], [], _public(lot)
    for e in lot.edges.edges:
        line = LineString([(e.x1, e.y1), (e.x2, e.y2)])
        if any(e is p for p in asked):
            public.append((e, line))
        elif e.alley or e.cls in (EdgeClass.front, EdgeClass.street_side):
            other.append(line)
    return public, [*other, *(LineString([a[:2], a[2:]]) for a in lot.access)]


def _outward(lot: Any, e: Any) -> tuple[float, float]:
    """The unit vector square out of the lot at the middle of its line ``e``.
    Asked :data:`_OUT_FT` off, since a line read straight across a curved
    frontage runs a foot or two inside the lot or out of it."""
    from shapely.geometry import Point

    length = math.hypot(e.x2 - e.x1, e.y2 - e.y1)
    nx, ny = (e.y2 - e.y1) / length, -(e.x2 - e.x1) / length
    mid = ((e.x1 + e.x2) / 2, (e.y1 + e.y2) / 2)
    ins = [lot.lot_geom.distance(Point(mid[0] + k * nx, mid[1] + k * ny)) for k in (_OUT_FT, -_OUT_FT)]
    return (nx, ny) if ins[0] >= ins[1] else (-nx, -ny)


def _shape(ring: Any) -> Any | None:
    from shapely import make_valid
    from shapely.geometry import Polygon

    return make_valid(Polygon(ring)) if ring and len(ring) >= 4 else None


def _onward(court: Any, drive: Any) -> Any | None:
    """The line a car leaves by: from where the drawn ``drive`` meets the
    ``court``, on through the drive and past it. None where the two do not
    meet, or the drive has no length to tell a direction by."""
    from shapely.geometry import LineString

    met = drive.buffer(_TOUCH_FT).intersection(court)
    if met.is_empty:
        return None
    a, b = met.centroid, drive.centroid
    length = math.hypot(b.x - a.x, b.y - a.y)
    if length <= _TOUCH_FT:
        return None
    k = _LOOK_FT / length
    return LineString([(b.x, b.y), (b.x + (b.x - a.x) * k, b.y + (b.y - a.y) * k)])


def mouths(lot: Any, plan: Mapping[str, Any]) -> Iterator[tuple[float, float, float, float]]:
    """Where the drawn ``plan``'s cars come in from a public street, as a point
    on its lot line and the direction out of the lot: the drive's meeting with
    it, else the lane's, else the court's. Where none of them is drawn to one,
    the street line straight on from the court through the drive, else the
    nearest. Nothing where they come in from
    an alley or a private road."""
    from shapely.geometry import Point
    from shapely.ops import nearest_points

    public, other = _streets(lot)
    parts = [g for k in ("drive", "lane", "court") if (g := _shape(plan.get(k))) is not None]
    if not parts or not public:
        return
    for part in parts:
        room = part.buffer(_TOUCH_FT)
        met = [(got.length, e, got) for e, line in public if (got := room.intersection(line)).length > _TOUCH_FT * 2]
        off = max((room.intersection(line).length for line in other), default=0.0)
        if met:
            most, e, got = max(met, key=lambda m: m[0])
            if most >= off:
                at = got.interpolate(0.5, normalized=True) if got.geom_type == "LineString" else got.centroid
                yield (at.x, at.y, *_outward(lot, e))
            return
        if off > _TOUCH_FT * 2:
            return
    last = parts[0]
    if len(parts) > 1 and (way := _onward(parts[-1], last)) is not None:
        ahead = [(way.intersection(line).distance(Point(way.coords[0])), n, e) for n, (e, line) in enumerate(
            [*public, *((None, line) for line in other)]) if way.intersects(line)]
        if ahead:
            d, _n, e = min(ahead, key=lambda h: h[:2])
            if e is not None:
                at = way.interpolate(d)
                yield (at.x, at.y, *_outward(lot, e))
            return
    e, line = min(public, key=lambda p: p[1].distance(last))
    if any(o.distance(last) <= line.distance(last) for o in other):
        return
    ends = [line.project(p) for p in (nearest_points(line, last)[0],)]
    at = line.interpolate(ends[0])
    yield (at.x, at.y, *_outward(lot, e))


def doors_ft(walls: Sequence[Any], centre: tuple[float, float], lines: Sequence[Any], turn_cos: float, edges: Any) -> tuple[float, float]:
    """For the best of the door ``walls``: how many feet of it look at one of
    the street ``lines``, and how many of those at a street on the record."""
    from shapely.geometry import LineString, Point

    best = (0.0, 0.0)
    streets = [LineString([ln[:2], ln[2:]]) for ln in lines]
    for a, b in walls:
        length = math.dist(a[:2], b[:2])
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        nx, ny = -uy, ux
        if (centre[0] - a[0]) * nx + (centre[1] - a[1]) * ny > 0:
            nx, ny = -nx, -ny
        sees = paved = 0.0
        n = max(1, round(length / STEP_FT))
        for k in range(n):
            t = (k + 0.5) * length / n
            o = (a[0] + ux * t, a[1] + uy * t)
            ray = LineString([o, (o[0] + nx * _LOOK_FT, o[1] + ny * _LOOK_FT)])
            hits = []
            for ln, line in zip(lines, streets):
                run = math.dist(ln[:2], ln[2:])
                if run <= 0 or abs((ln[2] - ln[0]) * ux + (ln[3] - ln[1]) * uy) < turn_cos * run:
                    continue
                x = ray.intersection(line)
                if not x.is_empty:
                    hits.append((x.distance(Point(o)), x.centroid))
            if hits:
                _d, at = min(hits, key=lambda h: h[0])
                sees += length / n
                paved += length / n * built(at.x, at.y, nx, ny, edges, STEP_FT)
        best = max(best, (paved, sees))
    return best[1], best[0]


def why(s: Any, lot: Any, edges: Any) -> str:
    """What of the plan ``s`` shows uses a street the record does not hold, in
    words; empty where nothing does, or nothing is asked."""
    from flats.ingest import quadfit as q

    key = RECORDS.get(lot.jurisdiction)
    if key is None or edges is None or key not in edges.keys or lot.edges is None:
        return ""
    plan = q.shown_drawing(s.drawing) or {}
    if not plan.get("building"):
        return ""
    out = []
    if any(not built(*m, edges) for m in mouths(lot, plan)):
        out.append("the drive opens onto")
    limit = q.drawn_door_limit(s.rules, s.design)
    if limit is not None and s.design.door_face == "width":
        public = dataclasses.replace(lot.edges, edges=tuple(_public(lot)))
        lines, runs, _ = q._door_faces(s, dataclasses.replace(lot, edges=public))
        lines = [*lines, *((*p, *r) for run in runs for p, r in zip(run, run[1:]))]
        ring = [tuple(p[:2]) for p in plan["building"]]
        g = _shape(ring)
        if g is not None and lines:
            turn = math.cos(math.radians(q._door_turn(limit)))
            sees, paved = doors_ft(q._door_walls(ring, s.design.footprint.width_ft), (g.centroid.x, g.centroid.y), lines, turn, edges)
            if sees >= DOORS_MIN_FT > paved:
                out.append("the front doors face")
    return " and ".join(out)


def checked(s: Any, edges: Any) -> Any:
    """``s`` held out of GREEN where its plan uses a street the city's paving
    record does not show (module docstring). No other colour moves."""
    from flats.ingest import quadfit as q
    from flats.score import flags as flag_plan
    from flats.score.screen import Triage

    if not flag_plan.shown_green(s):
        return s
    lot = s.screened_on or s.lot
    uses = why(s, lot, edges)
    if not uses:
        return s
    flag = flag_plan.Flag(
        FLAG, flag_plan.LOT, REASON,
        source=f"{uses} a mapped street that the city's paving record does not show beside the lot: whether it is "
        f"built is not read ({RULING})",
    )

    def ask(x: Any) -> Any:
        if not flag_plan.view_green(x):
            return x
        return dataclasses.replace(
            x, triage=Triage.yellow if x.triage is Triage.green else x.triage, flags=(*x.flags, flag),
            reasons=x.reasons if REASON in x.reasons else (*x.reasons, REASON),
        )

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


__all__ = ["FLAG", "REASON", "RECORDS", "SEEN_PATH", "built", "checked", "doors_ft", "mouths", "seen", "why"]
