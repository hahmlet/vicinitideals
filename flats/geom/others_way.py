"""A road or driveway on the lot that belongs to somebody else (FOLLOWUPS 336).

Two kinds of paved way lie on lots the taxlot map draws whole (false-GREEN
round 8, W1 and W2): a private road whose pavement runs inside the lot line,
and the only driveway of a built neighbour whose own lot touches no road.
Neither is ground the pod may stand or park on. No county publishes the
easements, so each way is measured off the map and the aerial, once, into a
committed table (:data:`TABLE`), one row a lot line:

* ``measured`` -- the way lies along the named lot line, its far edge
  ``depth_ft`` inside it; or it runs through the middle of the lot along
  ``path``, ``width_ft`` wide. The strip comes off the lot.
* ``likely`` -- a way probably crosses the lot and nobody has measured where:
  the lot is not GREEN (:data:`REASON`), never RED on this alone.
* ``clear`` -- looked at on the aerial and no such way lies on the lot: the
  driveway is the lot's own, or it runs on other land. Nothing changes; the
  row keeps the look on record.

A lot in no row was not suspected: no mapped way crosses it to a neighbour
without a road, and no private road runs over or along it on private ground.
Its own driveway, an alley, and a condominium unit's drive are never rows.

**Where the yard is then measured from is the place's code, not ours**
(``flats/config/others_ways.yaml``, each with its text). Where the code runs
the yard from the easement (unincorporated Clackamas: a boundary line parts a
lot "from an easement granted for ... private motor vehicle access";
Washington County: from the "easement for public travel, whichever is closest
to the building line"; Beaverton's front line on a private street) the lot
line itself moves to the strip's inner edge (:func:`cut`), so every yard, the
front steps and the lot's width run from there. Where the code runs it from
the lot line, the line stays and the strip is ground nothing stands on
(:func:`with_ways` records it, the bridge takes it off like a carve), and the
drawn plan is checked clear of it (:func:`checked`). A way through the middle
of a lot is ground nothing stands on everywhere; where the code runs a yard
from the easement, the lot's largest yard goes with it. A place not read takes
the easement answer, the stricter one.

A way through the middle has two sides, and the ground on each keeps the yard
of the lot line BEYOND the way, which the way's edge now stands in for: a drive
along the side line takes the side yard, not the largest on the lot
(:func:`_through`, FOLLOWUPS 568). Lot area loses the way's ground alone, never
the yards beside it, which stay the lot's own.

A lot RED once its line has moved is looked at once more on the lot as the map
draws it, and is YELLOW where that plan stands clear of the way and its yard
(:mod:`flats.ingest.moved_line`): the bridge keeps the row from before the first
line moved (:data:`UNCUT_KEY`) and what each one took (:class:`Moved`).

The homes are never assumed to share a neighbour's driveway; a lot RED for want
of that alone is YELLOW (:mod:`flats.ingest.shared_drive`). A private road
is different: the right to use it is assumed (Steph 2026-12-05, rulings.yaml
2026-12-05-private-road-right-assumed), so the lot's own drive may cross its
strip to reach it.

**The pavement is measured, the easement is not.** The recorded easement may
be wider than the paving; a GREEN on such a lot carries :data:`TAKEN` for the
title report (rulings.yaml 2026-12-23-others-way-off-the-lot, a coordinator
call).
"""

from __future__ import annotations

import csv
import dataclasses
import functools
import json
import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from flats.score import flags as flag_plan

_CONFIG = Path(__file__).resolve().parents[1] / "config"
#: The measured, likely and cleared lots, one row a lot line.
TABLE = _CONFIG / "others_ways.csv"
#: The lots the maps make suspect and nobody has looked at
#: (``scripts/flats_others_ways.py``); a lot in :data:`TABLE` is not read here.
UNSEEN = _CONFIG / "others_ways_likely.csv"
#: Where each place's code measures its yards from.
PLACES = _CONFIG / "others_ways.yaml"

MEASURED = "measured"
LIKELY = "likely"
CLEAR = "clear"
STATUSES = frozenset({MEASURED, LIKELY, CLEAR})
PRIVATE_ROAD = "private_road"
NEIGHBOUR_DRIVE = "neighbour_drive"
KINDS = frozenset({PRIVATE_ROAD, NEIGHBOUR_DRIVE})
EASEMENT = "easement"
LOT_LINE = "lot_line"

#: The row keys the bridge carries.
ROW_KEY = "others_way_json"
OFF_KEY = "others_way_off_wkb"
#: The row as it was before the first lot line moved, its lot sizes those of
#: the lot after; absent where no line moved.
UNCUT_KEY = "others_way_uncut"
#: What a moved line takes off the lot's sizes (:func:`cut`), which the row
#: from before it is given too: no lot is large enough by its neighbour's drive.
_SIZES = ("area_sqft", "lot_width_ft", "lot_depth_ft", "frontage_ft", "lot_widths_json")
#: s4's letter for a street line.
STREET_CLASS = "F"

#: The reason on a lot held for a way nobody measured, or whose drawn plan
#: stands on a measured one. Never GREEN on it, never RED on it alone.
REASON = "CLOSER_LOOK_OTHERS_WAY"
#: The reason behind the note on a lot whose strip came off: no colour.
TAKEN_REASON = "OTHERS_WAY_TAKEN"
REASONS: tuple[str, ...] = (REASON, TAKEN_REASON)
#: The flag on a lot held for a way nobody measured, or whose plan stands on one.
HOLD = "OTHERS-WAY-UNMEASURED"
#: The note on a lot whose strip was taken off.
TAKEN = "OTHERS-WAY-TAKEN"

#: How near a lot line of the row must lie to the table's, feet: the stage
#: file rounds a coordinate, a re-cut fabric moves it.
MATCH_FT = 1.0
#: How far past the line's ends the strip is drawn before the lot clips it.
_RUN_FT = 2000.0
#: How long a piece of lot line the strip has passed is kept, in feet.
_SLIVER_FT = 0.05
#: A lot line crossing a way at more than this many degrees is not beyond it:
#: it is the line the way comes in or goes out by.
_CROSSES_DEG = 60.0
#: How much of a lot line, feet, must lie beside a way to give it its yard.
_BESIDE_FT = 3.0
#: How far a way's path is carried past its ends to tell its two sides.
_REACH_FT = 1000.0
#: Drawn parts a plan may not stand on the strip with, square feet: the
#: drawing rounds its rings to a tenth of a foot.
TOL_SQFT = 2.0


def compact(tlid: object) -> str:
    """A TLID with its spaces run together: the counties pad them."""
    return " ".join(str(tlid or "").split())


@dataclass(frozen=True, slots=True)
class Way:
    """One row of the table: what lies along (or somewhere on) one lot."""

    tlid: str
    status: str
    kind: str
    #: The lot line the way lies along, as the stage file draws it; None
    #: where nothing was measured.
    line: tuple[float, float, float, float] | None
    #: How far inside that line the way's far edge lies, feet.
    depth_ft: float | None
    #: Whose way it is: the neighbour's TLID, or the road's name.
    serves: str
    source: str
    seen: str
    note: str = ""
    #: The centre line of a way through the middle of the lot, and how wide
    #: it is; None for one along a lot line.
    path: tuple[tuple[float, float], ...] | None = None
    width_ft: float | None = None

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise ValueError(f"{self.tlid}: status {self.status!r}")
        if self.kind not in KINDS:
            raise ValueError(f"{self.tlid}: kind {self.kind!r}")
        if not self.source or not self.seen:
            raise ValueError(f"{self.tlid}: a row needs its source and its date")
        along = self.line is not None and (self.depth_ft or 0) > 0
        through = self.path is not None and len(self.path) > 1 and (self.width_ft or 0) > 0
        if self.status == MEASURED and along == through:
            raise ValueError(f"{self.tlid}: a measured way needs its lot line and depth, or its path and width")

    @property
    def words(self) -> str:
        if self.kind == PRIVATE_ROAD:
            return f"the private road {self.serves}".rstrip() if self.serves else "a private road"
        if not self.serves:
            return "a driveway a neighbour uses"
        return f"the only driveway of {self.serves}, which touches no road"

    @property
    def size(self) -> str:
        if self.path is not None:
            return f"{self.width_ft:g} ft wide through the lot"
        return f"{self.depth_ft:g} ft inside the lot line"


def _points(text: str) -> tuple[tuple[float, float], ...] | None:
    """``x y; x y; ...`` as points."""
    got = tuple(tuple(float(v) for v in p.split()) for p in text.split(";") if p.strip())
    return got or None  # type: ignore[return-value]


@functools.lru_cache(maxsize=2)
def load(path: Path = TABLE, unseen: Path | None = UNSEEN) -> dict[str, tuple[Way, ...]]:
    """The table by compact TLID, the lots nobody has looked at behind it."""
    seen = _read(path)
    return seen if unseen is None else {**_read(unseen), **seen}


def _read(path: Path) -> dict[str, tuple[Way, ...]]:
    out: dict[str, list[Way]] = {}
    with path.open(encoding="utf-8", newline="") as src:
        for r in csv.DictReader(line for line in src if not line.startswith("#")):
            xy = [(r.get(k) or "").strip() for k in ("x1", "y1", "x2", "y2")]
            line = tuple(float(v) for v in xy) if all(xy) else None
            way = Way(
                tlid=compact(r["tlid"]),
                status=r["status"].strip(),
                kind=r["kind"].strip(),
                line=line,  # type: ignore[arg-type]
                depth_ft=float(r["depth_ft"]) if (r.get("depth_ft") or "").strip() else None,
                serves=r["serves"].strip(),
                source=r["source"].strip(),
                seen=r["seen"].strip(),
                note=(r.get("note") or "").strip(),
                path=_points(r.get("path") or ""),
                width_ft=float(r["width_ft"]) if (r.get("width_ft") or "").strip() else None,
            )
            out.setdefault(way.tlid, []).append(way)
    return {k: tuple(v) for k, v in out.items()}


@dataclass(frozen=True, slots=True)
class Place:
    """Where one place's code measures a yard from on a lot such a way
    crosses, and whether its lot area leaves the way out."""

    front: str = EASEMENT
    other: str = EASEMENT
    area_excludes: bool = True
    doc: tuple[str, ...] = ()

    def datum(self, letter: str) -> str:
        return self.front if letter == STREET_CLASS else self.other


@functools.lru_cache(maxsize=2)
def places(path: Path = PLACES) -> dict[str, Place]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out: dict[str, Place] = {}
    for layer, spec in (raw.get("places") or {}).items():
        got = Place(
            front=str(spec["front_yard_from"]),
            other=str(spec["other_yards_from"]),
            area_excludes=bool(spec["lot_area_excludes_way"]),
            doc=tuple(str(d) for d in spec["doc"]),
        )
        if {got.front, got.other} - {EASEMENT, LOT_LINE}:
            raise ValueError(f"{layer}: a yard runs from {EASEMENT} or {LOT_LINE}")
        out[str(layer)] = got
    return out


def place_for(layer_id: str | None) -> Place:
    """The place's reading; the stricter answer where its code is unread."""
    return places().get(str(layer_id or ""), Place())


# --- the lot line -------------------------------------------------------------


def _along(line: tuple[float, float, float, float], edges: list[Any]) -> list[int]:
    """The edges of ``edges_json`` that lie along the table's line, in ring
    order: one, or the run of near-straight pieces between its two ends.

    A line may be written from either end. Followed against the ring, it would
    reach its other end the long way round, over every OTHER side of the lot
    (FOLLOWUPS 586: five rows did), so both ways are walked and the shorter
    kept."""
    x1, y1, x2, y2 = line
    runs = [run for run in (_walk((x1, y1), (x2, y2), edges), _walk((x2, y2), (x1, y1), edges)) if run]
    return min(runs, key=lambda run: sum(_long(edges[i]) for i in run), default=[])


def _long(edge: Any) -> float:
    return math.dist((float(edge[0]), float(edge[1])), (float(edge[2]), float(edge[3])))


def _walk(start: tuple[float, float], end: tuple[float, float], edges: list[Any]) -> list[int]:
    """The edges met going round the ring from ``start`` to ``end``."""
    n = len(edges)
    ends = [(float(e[0]), float(e[1]), float(e[2]), float(e[3])) for e in edges]
    for i in range(n):
        if math.dist(ends[i][:2], start) > MATCH_FT:
            continue
        run: list[int] = []
        for step in range(n):
            j = (i + step) % n
            run.append(j)
            if math.dist(ends[j][2:], end) <= MATCH_FT:
                return run
            if j != run[0] and math.dist(ends[j][:2], ends[run[-2]][2:]) > MATCH_FT:
                break
    return []


def _follow(way: Way, was: list[Any], now: list[Any]) -> Way:
    """``way`` with each end of its line that stood on a corner an earlier cut
    moved, moved with it: two ways on lines that meet share that corner."""
    if way.line is None:
        return way

    def at(x: float, y: float) -> tuple[float, float]:
        for old, new in zip(was, now, strict=True):
            for k in (0, 2):
                if math.dist((float(old[k]), float(old[k + 1])), (x, y)) <= MATCH_FT:
                    return float(new[k]), float(new[k + 1])
        return x, y

    return dataclasses.replace(way, line=(*at(*way.line[:2]), *at(*way.line[2:])))


def _normal(line: tuple[float, float, float, float], lot: Any) -> tuple[float, float, float, float]:
    """The line's direction and the way into the lot, unit vectors."""
    from shapely.geometry import Point

    x1, y1, x2, y2 = line
    long = math.dist((x1, y1), (x2, y2))
    ux, uy = (x2 - x1) / long, (y2 - y1) / long
    nx, ny = -uy, ux
    inside = sum(
        1 if lot.contains(Point(x1 + (x2 - x1) * f + nx, y1 + (y2 - y1) * f + ny)) else -1
        for f in (0.2, 0.35, 0.5, 0.65, 0.8)
    )
    return (ux, uy, nx, ny) if inside >= 0 else (ux, uy, -nx, -ny)


def band(line: tuple[float, float, float, float], lot: Any, depth_ft: float) -> Any:
    """The ground within ``depth_ft`` of the line, and everything beyond it."""
    from shapely.geometry import Polygon

    ux, uy, nx, ny = _normal(line, lot)
    x1, y1, x2, y2 = line
    r = _RUN_FT
    return Polygon(
        [
            (x1 - ux * r - nx * r, y1 - uy * r - ny * r),
            (x2 + ux * r - nx * r, y2 + uy * r - ny * r),
            (x2 + ux * r + nx * depth_ft, y2 + uy * r + ny * depth_ft),
            (x1 - ux * r + nx * depth_ft, y1 - uy * r + ny * depth_ft),
        ]
    )


def _moved(value: Any, to: Mapping[tuple[float, float], tuple[float, float]]) -> Any:
    """``value`` with every coordinate pair named in ``to`` moved: the side
    tables of the row are keyed by their line's end points."""
    if isinstance(value, dict):
        return {k: _moved(v, to) for k, v in value.items()}
    if not isinstance(value, (list, tuple)):
        return value
    out = [_moved(v, to) for v in value]
    k = 0
    while k < len(out) - 1:
        a, b = value[k], value[k + 1]
        if isinstance(a, float) and isinstance(b, float) and (a, b) in to:
            out[k], out[k + 1] = to[(a, b)]
            k += 2
            continue
        k += 1
    return out if isinstance(value, list) else tuple(out)


def _carried(
    lines: Any, run: list[tuple[float, float, float, float]], by: tuple[float, float]
) -> tuple[bool, bool, Any]:
    """Whether any of ``lines`` lies on the cut lot line (``run``, its pieces),
    whether all do, and the lines moved ``by`` as one: rigidly, so a distance
    measured along them stays the distance it was."""
    from shapely.geometry import MultiLineString, Point

    cut_line = MultiLineString([((x1, y1), (x2, y2)) for x1, y1, x2, y2 in run])

    def on(line: Any) -> bool:
        return all(cut_line.distance(Point(line[k], line[k + 1])) <= MATCH_FT for k in (0, 2)) and math.dist(
            line[:2], line[2:4]
        ) > 0

    held = [on(line) for line in lines or ()]
    dx, dy = by
    moved = tuple((x1 + dx, y1 + dy, x2 + dx, y2 + dy) for x1, y1, x2, y2 in lines or ())
    return any(held), all(held), moved


def _spacing_carried(
    each: Any, run: list[tuple[float, float, float, float]], by: tuple[float, float]
) -> tuple[Any, ...]:
    """The row's driveway-spacing frontages
    (:data:`flats.geom.driveway_spacing.FrontageAt`) with each that lies on the
    cut line moved with it. The whole frontage moves, a stretch of it read
    alone too, its distances and its answer as they were read: a drive on the
    new line is held to them as one on the old was. Where a part of a frontage
    lies off the cut line it stands where it was as well, for a drive on that
    part. A frontage off the cut line is left alone, one the cut only shortens
    among them: its distances run from the corner the map draws."""
    out: list[Any] = []
    for got in each:
        whole = got[3] if len(got) > 3 and got[3] else got[0]
        some, every, _ = _carried(whole, run, by)
        if not some or not every:
            out.append(got)
        if some:
            new = [_carried(got[0], run, by)[2], *got[1:]]
            if len(got) > 3 and got[3]:
                new[3] = _carried(got[3], run, by)[2]
            out.append(tuple(new))
    return tuple(out)


def _passed(
    edges: list[Any], run: list[int], left: Any, first: tuple[float, float, float], last: tuple[float, float, float],
    along: tuple[float, float],
) -> dict[tuple[float, float], tuple[float, float]]:
    """Where the corners the strip runs past go: on a rounded corner, or beside
    a jog, the new line meets the ring beyond the cut line's own neighbour, and
    the pieces between are off the lot. Left where they were they cross the new
    line, and the ring is no longer a lot's (FOLLOWUPS 611: 1N128CD03000, a
    corner lot 165 ft across, could not be told from a flag lot). They keep
    their place in the row, whose side tables count by it, as slivers
    :data:`_SLIVER_FT` long at the end of the new line. Nothing where the walk
    would go right round."""
    from shapely.geometry import Point

    n, out = len(edges), {}

    def off(p: tuple[float, float]) -> bool:
        return left.distance(Point(p)) > _SLIVER_FT

    for ends, step, near, (_, x, y), way in (
        (edges[run[-1]][2:4], 1, slice(2, 4), last, -1.0),
        (edges[run[0]][:2], -1, slice(0, 2), first, 1.0),
    ):
        gone = [tuple(float(v) for v in ends)]
        i = (run[-1] if step > 0 else run[0]) + step
        while i % n not in run and off(far := tuple(float(v) for v in edges[i % n][near])):  # type: ignore[arg-type]
            gone.append(far)
            i += step
        if len(gone) == 1:
            continue
        if i % n in run:
            return {}
        for k, corner in enumerate(gone):
            back = way * _SLIVER_FT * (len(gone) - 1 - k)
            out[corner] = (round(x + along[0] * back, 2), round(y + along[1] * back, 2))
    return out


def cut(row: dict[str, Any], way: Way, *, area_excludes: bool) -> bool:
    """Move the row's lot line ``way.line`` to the way's inner edge, in
    place: the lot polygon and quadfit's envelope lose the strip, the line
    and its neighbours meet on the new edge, the lot's measured widths and
    depths shrink by it. False, and nothing changed, where the row's lot has
    no such line (the fabric was re-cut since the look) or the strip leaves
    no lot: the caller then holds the lot."""
    import shapely

    if way.line is None or not way.depth_ft or not row.get("lot_wkb"):
        return False
    lot = shapely.from_wkb(bytes(row["lot_wkb"]))
    edges = json.loads(row.get("edges_json") or "[]")
    run = _along(way.line, edges)
    if not run:
        return False
    line = (*(float(v) for v in edges[run[0]][:2]), *(float(v) for v in edges[run[-1]][2:4]))
    ux, uy, nx, ny = _normal(line, lot)  # type: ignore[arg-type]
    strip = band(line, lot, way.depth_ft)  # type: ignore[arg-type]
    left = lot.difference(strip)
    if left.is_empty or left.area < 1.0:
        return False
    w = way.depth_ft
    inner = shapely.LineString(
        [
            (line[0] - ux * _RUN_FT + nx * w, line[1] - uy * _RUN_FT + ny * w),
            (line[2] + ux * _RUN_FT + nx * w, line[3] + uy * _RUN_FT + ny * w),
        ]
    ).intersection(lot)
    if inner.is_empty:
        return False
    xy = shapely.get_coordinates(inner)
    along = [(float(x - line[0]) * ux + float(y - line[1]) * uy, float(x), float(y)) for x, y in xy]
    first, last = min(along), max(along)
    to: dict[tuple[float, float], tuple[float, float]] = {}
    corners = [tuple(float(v) for v in edges[run[0]][:2])]
    corners += [tuple(float(v) for v in edges[i][2:4]) for i in run]
    for k, (x, y) in enumerate(corners):
        if k == 0:
            got = first[1:]
        elif k == len(corners) - 1:
            got = last[1:]
        else:
            s = (x - line[0]) * ux + (y - line[1]) * uy
            got = (line[0] + ux * s + nx * w, line[1] + uy * s + ny * w)
        to[(x, y)] = (round(got[0], 2), round(got[1], 2))
    to.update(_passed(edges, run, left, first, last, (ux, uy)))
    for key, value in list(row.items()):
        if key.endswith("_json") and isinstance(value, str) and value[:1] in "[{":
            row[key] = json.dumps(_moved(json.loads(value), to))
    pieces = [tuple(float(v) for v in edges[i][:4]) for i in run]
    by = (nx * w, ny * w)
    if row.get("driveway_spacing_at"):
        row["driveway_spacing_at"] = _spacing_carried(row["driveway_spacing_at"], pieces, by)  # type: ignore[arg-type]
    if row.get("driveway_spacing_sans"):
        # The spacing of s4's readings without a doubtful street line.
        row["driveway_spacing_sans"] = {
            k: (*v[:2], _spacing_carried(v[2], pieces, by), *v[3:]) if v and len(v) > 2 and v[2] else v  # type: ignore[arg-type]
            for k, v in row["driveway_spacing_sans"].items()
        }
    if row.get("state_highway_at"):
        # A drive onto the new line still opens on the highway the old one lay on.
        row["state_highway_at"] = (
            *row["state_highway_at"],
            *((moved[0], words) for line, words in row["state_highway_at"]
              for some, _, moved in (_carried((line,), pieces, by),) if some),  # type: ignore[arg-type]
        )
    row["lot_wkb"] = shapely.to_wkb(left)
    if row.get("wkb"):
        # Quadfit's envelope stood its own yard off the old line: the same
        # yard off the new one (the largest of its yards where the side has
        # none on record).
        row["wkb"] = shapely.to_wkb(
            shapely.from_wkb(bytes(row["wkb"])).difference(
                band(line, lot, w + _yard_ft(row, str(edges[run[0]][4])))  # type: ignore[arg-type]
            )
        )
    lost = lot.area - left.area
    if area_excludes and row.get("area_sqft"):
        row["area_sqft"] = max(0.0, float(row["area_sqft"]) - lost)
    sides = {str(edges[i][4]) for i in run}
    for key in ("lot_width_ft", "lot_depth_ft", "frontage_ft"):
        # Which of the two shrinks depends on the side; both do (the strict
        # reading), but a street line's own length is not its depth.
        if key == "frontage_ft" and sides == {STREET_CLASS}:
            continue
        if row.get(key) is not None:
            row[key] = max(0.0, float(row[key]) - w)
    if row.get("lot_widths_json"):
        row["lot_widths_json"] = json.dumps(_less(json.loads(row["lot_widths_json"]), w))
    return True


def _yard_ft(row: Mapping[str, Any], letter: str) -> float:
    """The yard quadfit cut its envelope with on a line of this class."""
    try:
        cut_with = json.loads(row.get("env_setbacks_json") or "{}")
    except (TypeError, ValueError):
        cut_with = {}
    held = [float(v) for v in cut_with.values() if isinstance(v, (int, float))] if isinstance(cut_with, dict) else []
    own = cut_with.get(letter) if isinstance(cut_with, dict) else None
    return float(own) if isinstance(own, (int, float)) else max(held, default=0.0)


def _less(value: Any, w: float) -> Any:
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return max(0.0, float(value) - w)
    if isinstance(value, dict):
        return {k: _less(v, w) for k, v in value.items()}
    if isinstance(value, list):
        return [_less(v, w) for v in value]
    return value


# --- the bridge ---------------------------------------------------------------


def with_ways(
    rows: Iterable[dict[str, Any]],
    layer_of: Callable[[Mapping[str, Any]], str | None],
    table: Mapping[str, tuple[Way, ...]] | None = None,
) -> dict[str, int]:
    """Take each measured way off its lot and mark each lot still to be
    measured, in place. Runs after every reading of the row that looks at the
    ground beyond the lot line (street widths, the gap across the street, the
    neighbours): they were taken from the line the map draws."""
    import shapely

    table = load() if table is None else table
    counts = {MEASURED: 0, LIKELY: 0}
    for row in rows:
        ways = table.get(compact(row.get("TLID")))
        if not ways:
            continue
        place = place_for(layer_of(row))
        hold: list[str] = []
        taken: list[dict[str, Any]] = []
        off: list[Any] = []
        uncut: dict[str, Any] | None = None
        cuts: list[tuple[list[Any], list[Any]]] = []  # the lot lines before and after each cut
        for way in ways:
            for was, now in cuts:
                way = _follow(way, was, now)
            if way.status == CLEAR:
                continue
            if way.status == LIKELY:
                hold.append(f"{way.words}: {way.note or 'not measured'} ({way.source}, {way.seen})")
                continue
            lot = shapely.from_wkb(bytes(row["lot_wkb"])) if row.get("lot_wkb") else None
            if lot is not None and way.path is not None:
                strip, own = _through(row, lot, way, place)
                if place.area_excludes and row.get("area_sqft"):
                    row["area_sqft"] = max(0.0, float(row["area_sqft"]) - own.area)
                off.append(strip)
                taken.append(_mark(way, strip))
                continue
            edges = json.loads(row.get("edges_json") or "[]")
            run = _along(way.line, edges) if way.line is not None else []
            if lot is None or not run:
                hold.append(f"{way.words}: its lot line is not on the map any more, measure it again ({way.source}, {way.seen})")
                continue
            strict = any(place.datum(str(edges[i][4])) == EASEMENT for i in run)
            shut = moved = None
            if strict:
                before = dict(row)
                if way.kind == NEIGHBOUR_DRIVE and any(str(edges[i][4]) == STREET_CLASS for i in run):
                    # The neighbour's driveway runs between the lot and its
                    # street: a drive onto the new line opens on it.
                    shut = lot.intersection(band(way.line, lot, way.depth_ft or 0.0)).buffer(MATCH_FT)  # type: ignore[arg-type]
                if not cut(row, way, area_excludes=place.area_excludes):
                    hold.append(f"{way.words}: it takes the whole lot as measured ({way.source}, {way.seen})")
                    continue
                uncut = uncut or before
                cuts.append((edges, json.loads(row["edges_json"])))
                moved = _taken_by(before, lot, way, {str(edges[i][4]) for i in run}, place)
            else:
                strip = lot.intersection(band(way.line, lot, way.depth_ft or 0.0))  # type: ignore[arg-type]
                if place.area_excludes and row.get("area_sqft"):
                    row["area_sqft"] = max(0.0, float(row["area_sqft"]) - strip.area)
                off.append(strip)
            taken.append(_mark(way, None if strict else off[-1], shut, moved))
        if hold or taken:
            row[ROW_KEY] = json.dumps({"hold": hold, "taken": taken})
        if off:
            row[OFF_KEY] = shapely.to_wkb(shapely.union_all(off))
        if uncut is not None and not hold:
            row[UNCUT_KEY] = {**uncut, **{k: row[k] for k in (*_SIZES, ROW_KEY, OFF_KEY) if k in row}}
        counts[LIKELY] += bool(hold)
        counts[MEASURED] += bool(taken)
    return counts


def _side_yard(row: Mapping[str, Any], way: Way, place: Place, letters: Iterable[str]) -> float:
    """The yard the ground beside ``way`` keeps from it, where the lot lines of
    ``letters`` lie beyond: the largest the code runs from the easement among
    them, and beside a private road at least the front yard, for a lot line on
    one is a front lot line (or/clackamas/_unincorporated/
    zdo.202.definitions.txt#L285)."""
    yards = [_yard_ft(row, c) for c in letters if place.datum(c) == EASEMENT]
    if way.kind == PRIVATE_ROAD and place.front == EASEMENT:
        yards.append(_yard_ft(row, STREET_CLASS))
    return max(yards, default=0.0)


def _sides(path: tuple[tuple[float, float], ...]) -> tuple[Any, Any] | None:
    """The ground on the left of ``path`` and on its right, as far off as
    :data:`_REACH_FT` and that far past its ends; None where the path carried
    on meets itself and parts no two sides."""
    from shapely.geometry import LineString, Point
    from shapely.ops import split

    wide = LineString(_longer(path, _REACH_FT)).buffer(_REACH_FT, cap_style="flat", join_style="mitre")
    parts = list(split(wide, LineString(_longer(path, _REACH_FT + 1.0))).geoms)
    if len(parts) != 2:
        return None
    (x1, y1), (x2, y2) = max(zip(path, path[1:]), key=lambda leg: math.dist(*leg))
    long = math.dist((x1, y1), (x2, y2))
    beside = Point((x1 + x2) / 2 - (y2 - y1) / long * 0.1, (y1 + y2) / 2 + (x2 - x1) / long * 0.1)
    if parts[0].contains(beside) == parts[1].contains(beside):
        return None
    return (parts[0], parts[1]) if parts[0].contains(beside) else (parts[1], parts[0])


def _beyond(path: tuple[tuple[float, float], ...], edges: Iterable[Any], ground: Any) -> set[str]:
    """The letters of the lot lines lying in ``ground``, one side of ``path``.
    A line counts where :data:`_BESIDE_FT` of it or more lies there and runs
    within :data:`_CROSSES_DEG` of the way's direction beside it: the line a
    drive comes in by, cut across, lies on neither side."""
    from shapely.geometry import Point

    path = _longer(path, _REACH_FT)
    legs = [(a, b, math.dist(a, b)) for a, b in zip(path, path[1:])]
    least = math.cos(math.radians(_CROSSES_DEG))
    feet: dict[str, float] = {}
    for e in edges:
        ax, ay, bx, by = (float(v) for v in e[:4])
        long = math.dist((ax, ay), (bx, by))
        n = math.ceil(long)
        for k in range(n):
            x, y = ax + (bx - ax) * (k + 0.5) / n, ay + (by - ay) * (k + 0.5) / n
            near = []
            for (px, py), (qx, qy), run in legs:
                ux, uy = (qx - px) / run, (qy - py) / run
                s = min(max((x - px) * ux + (y - py) * uy, 0.0), run)
                near.append((math.dist((x, y), (px + ux * s, py + uy * s)), ux, uy))
            _, ux, uy = min(near)
            if abs((bx - ax) * ux + (by - ay) * uy) / long >= least and ground.contains(Point(x, y)):
                feet[str(e[4])] = feet.get(str(e[4]), 0.0) + long / n
    return {letter for letter, ft in feet.items() if ft >= _BESIDE_FT}


def _longer(path: tuple[tuple[float, float], ...], by: float) -> tuple[tuple[float, float], ...]:
    """``path`` carried straight on ``by`` feet past each end."""

    def on(end: tuple[float, float], back: tuple[float, float]) -> tuple[float, float]:
        long = math.dist(end, back)
        return end[0] + (end[0] - back[0]) / long * by, end[1] + (end[1] - back[1]) / long * by

    return (on(path[0], path[1]), *path, on(path[-1], path[-2]))


def _through(row: Mapping[str, Any], lot: Any, way: Way, place: Place) -> tuple[Any, Any]:
    """A way through the middle of the lot: the strip nothing stands on, and
    the way's own ground, which is all the lot's area loses.

    Where the code runs a yard from the easement the strip is the way and that
    yard on each side. The ground on one side keeps the yard of the lot lines
    beyond the way (:func:`_side_yard`), the largest of them where it has more
    than one there (a way across a corner parts the lot from its front line and
    its side), and the largest yard on the lot where none is known to lie
    there or the two sides cannot be told apart."""
    from shapely.geometry import LineString

    half = (way.width_ft or 0.0) / 2.0
    path = tuple(p for k, p in enumerate(way.path or ()) if not k or p != way.path[k - 1])  # type: ignore[index]
    own = LineString(path).buffer(half, cap_style="square", join_style="mitre").intersection(lot)
    if EASEMENT not in (place.front, place.other):
        return own, own
    most = _yard_ft(row, "")

    def wide(yard: float) -> Any:
        line = LineString(_longer(path, half + most))
        return line.buffer(half + yard, cap_style="flat", join_style="mitre").intersection(lot)

    sides = _sides(path)
    if sides is None:
        return own.union(wide(most)), own
    edges = json.loads(row.get("edges_json") or "[]")
    strip = own
    for ground, across in (sides, sides[::-1]):
        lines = _beyond(path, edges, across)
        strip = strip.union(wide(_side_yard(row, way, place, lines) if lines else most).intersection(ground))
    return strip, own


def own_ground(tlid: object, lot: Any) -> Any:
    """The ground of every way measured on ``lot`` as the map draws it, with no
    yard past it; None where the table holds none. For a check that has the lot
    and not the bridge's row (:mod:`flats.ingest.end_door_swap`)."""
    import shapely

    got = []
    for way in load().get(compact(tlid), ()):
        if way.status != MEASURED:
            continue
        if way.path is not None:
            got.append(shapely.LineString(way.path).buffer((way.width_ft or 0.0) / 2.0, cap_style="square", join_style="mitre"))
        else:
            got.append(band(way.line, lot, way.depth_ft or 0.0))  # type: ignore[arg-type]
    ground = shapely.union_all(got).intersection(lot) if got else None
    return None if ground is None or ground.is_empty else ground


def _taken_by(row: Mapping[str, Any], lot: Any, way: Way, letters: set[str], place: Place) -> dict[str, Any]:
    """What moving ``way``'s lot line takes off ``row``'s lot, as the row
    carries it: the way's own ground, and that with the yard past it."""
    import shapely

    depth = way.depth_ft or 0.0
    yard = max([_side_yard(row, way, place, letters), *(_yard_ft(row, c) for c in letters)])
    return {
        name: shapely.to_wkb(lot.intersection(band(way.line, lot, ft)), hex=True)  # type: ignore[arg-type]
        for name, ft in (("strip", depth), ("keep", depth + yard))
    }


def _mark(way: Way, strip: Any, shut: Any = None, moved: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """One strip taken off, as the row carries it; ``strip`` None where the
    lot line moved instead, ``shut`` then the ground beyond the moved line
    where the lot's own drive would open on a neighbour's driveway, and
    ``moved`` what the move took (:func:`_taken_by`)."""
    import shapely

    return {
        "words": f"{way.words}, {way.size} ({way.source}, {way.seen})",
        "crossable": way.kind == PRIVATE_ROAD,
        "wkb": None if strip is None else shapely.to_wkb(strip, hex=True),
        **({} if shut is None else {"shut": shapely.to_wkb(shut, hex=True)}),
        **({} if moved is None else {"moved": dict(moved)}),
    }


@dataclass(frozen=True, slots=True)
class Moved:
    """What one moved lot line took off the lot the map draws."""

    #: The way's own ground, between the old line and the new.
    strip: Any
    #: That, and the yard the new line keeps beside it.
    keep: Any
    #: The lot's own drive may cross it: a private road, never a neighbour's.
    crossable: bool


@dataclass(frozen=True, slots=True)
class Reading:
    """What the row carries of somebody else's way, for the screen."""

    #: Why the lot is held: each way nobody measured, in words.
    hold: tuple[str, ...] = ()
    #: Each strip taken off, in words.
    taken: tuple[str, ...] = ()
    #: The ground nothing stands or parks on, the lot line kept; None where
    #: every strip moved its line.
    off: Any = None
    #: The part of :attr:`off` the lot's own drive may not cross either: a
    #: neighbour's driveway, never a private road. Beside it, on a lot whose
    #: street line moved off one, the driveway just past the new line.
    no_drive: Any = None
    #: Each lot line that moved, on the lot as the map draws it.
    moved: tuple[Moved, ...] = ()


NONE = Reading()


def of_row(row: Mapping[str, Any]) -> Reading:
    raw = row.get(ROW_KEY)
    if not raw:
        return NONE
    import shapely

    got = json.loads(raw)
    strips = [(t, shapely.from_wkb(t["wkb"])) for t in got["taken"] if t.get("wkb")]
    shut = [g for t, g in strips if not t["crossable"]]
    shut += [shapely.from_wkb(t["shut"]) for t in got["taken"] if t.get("shut")]
    return Reading(
        hold=tuple(got["hold"]),
        taken=tuple(t["words"] for t in got["taken"]),
        off=shapely.union_all([g for _, g in strips]) if strips else None,
        no_drive=shapely.union_all(shut) if shut else None,
        moved=tuple(
            Moved(shapely.from_wkb(m["strip"]), shapely.from_wkb(m["keep"]), bool(t["crossable"]))
            for t in got["taken"]
            if (m := t.get("moved"))
        ),
    )


# --- the screen ---------------------------------------------------------------


def checked(s: Any, reading: Reading, drives: Callable[[], Iterable[Any]]) -> Any:
    """``s`` with the lot's ways answered, last: a way nobody measured, or a
    plan drawn on a measured strip, is not GREEN (:data:`REASON`, YELLOW,
    never RED on this alone); a strip taken off is noted for the title
    report. ``drives`` draws the plan's runs from the street to its parking,
    asked only of a would-be GREEN plan on a lot whose strip keeps its line.
    """
    if not reading.hold and not reading.taken:
        return s
    from flats.score.screen import Triage

    # The triage and the map's colour can differ; a lot GREEN on either is
    # shown GREEN (``flats.ingest.quadfit._shown_green``).
    shown = {v for x in (s.screening, s.signed) for v in (x.triage.value, x.colour.value)}
    if not shown & {Triage.green.value, Triage.yellow.value}:
        # Shut on something else: the lot stays as it is.
        return s
    why = list(reading.hold)
    if (reading.off is not None or reading.no_drive is not None) and Triage.green.value in shown:
        why += standing(s.drawing, reading, drives)
    flags: list[flag_plan.Flag] = []
    if why:
        flags.append(
            flag_plan.Flag(HOLD, flag_plan.LOT, REASON, source="; ".join(why))
        )
    if reading.taken:
        flags.append(
            flag_plan.Flag(TAKEN, flag_plan.LOT, TAKEN_REASON, source="; ".join(reading.taken))
        )

    def ask(x: Any) -> Any:
        have = {f.code for f in x.flags}
        new = tuple(f for f in flags if f.code not in have)
        reasons = x.reasons
        triage = x.triage
        if why:
            if REASON not in reasons:
                reasons = (*reasons, REASON)
            triage = Triage.yellow if triage is Triage.green else triage
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=(*x.flags, *new))

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


def stands_on(plan: Mapping[str, Any] | None, reading: Reading) -> bool:
    """Whether the building, lane or court ``plan`` draws stands on a strip
    measured on this lot; what drives to it is :func:`checked`'s to read."""
    return reading.off is not None and bool(standing(plan, reading, lambda: ()))


def standing(plan: Mapping[str, Any] | None, reading: Reading, drives: Callable[[], Iterable[Any]]) -> list[str]:
    """What of the drawn plan stands on the strips, in words."""
    from shapely.geometry import Polygon

    if not plan or not plan.get("fits"):
        return ["no plan clear of it was drawn"]
    on: list[str] = []
    for name in ("building", "lane", "court"):
        ring = plan.get(name)
        if not ring or len(ring) < 4:
            continue
        shape = Polygon(ring)
        if not shape.is_valid:
            shape = shape.buffer(0)
        # The lane is a drive: it may cross a private road's strip, not a
        # neighbour's driveway.
        ground = reading.no_drive if name == "lane" else reading.off
        under = 0.0 if ground is None else shape.intersection(ground).area
        if under > TOL_SQFT:
            on.append(f"the drawn {name} stands on it ({under:,.0f} sq ft)")
    if reading.no_drive is not None:
        under = max((d.intersection(reading.no_drive).area for d in drives()), default=0.0)
        if under > TOL_SQFT:
            on.append(f"the drawn drive crosses it ({under:,.0f} sq ft)")
    return on


__all__ = [
    "CLEAR",
    "EASEMENT",
    "HOLD",
    "KINDS",
    "LIKELY",
    "LOT_LINE",
    "MEASURED",
    "NEIGHBOUR_DRIVE",
    "NONE",
    "OFF_KEY",
    "PLACES",
    "PRIVATE_ROAD",
    "REASON",
    "REASONS",
    "ROW_KEY",
    "TABLE",
    "TAKEN",
    "TAKEN_REASON",
    "UNCUT_KEY",
    "UNSEEN",
    "Moved",
    "Place",
    "Reading",
    "Way",
    "band",
    "checked",
    "compact",
    "cut",
    "load",
    "of_row",
    "own_ground",
    "place_for",
    "places",
    "standing",
    "with_ways",
]
