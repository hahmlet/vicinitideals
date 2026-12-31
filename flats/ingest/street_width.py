"""GREEN lots whose fire truck comes by a street no record says is wide enough: YELLOW (FOLLOWUPS 648).

A fire truck needs 20 clear feet (OFC 503.2.1). The scan takes a street with no
recorded width as 20 ft wide, so a lot can be GREEN on a street that is narrower. Such
streets were read on aerial photos, stretch by stretch, and with two cities' pavement
surveys, into ``flats/config/street_widths.csv``: ``clear`` (20.5 ft or more), ``unsure``
(19 to 20 ft, its edge hidden, or gated) or ``narrow`` (19 ft or less). A photo of 22 ft or more
beats a survey under 20. Here, at the assign step, each GREEN lot is asked of the table, so
a new GREEN is asked too and a stretch read again needs no scan:

* a place takes the worst of its own stretch and of its way in: every street between it and
  the first arterial or highway (:data:`WIDE_TYPES`; one with a narrow or unsure stretch is
  no end). Of the ways in, the one with no narrow stretch, then no unsure, then no unread
  one, then the shortest;
* a width in the run's own data passes, at the place and on the way in, and so does a drawn
  curb beside a place: the scan already asked it (Steph 2026-12-24, trusted). Where the scan
  lets no truck through (:data:`SHUT`) the way in is narrow;
* ground on the way in that no record, no stretch and no pair of drawn curbs tells of is
  ``unread``, a gap between two stretches of one street too;
* a lot's own street is one answer: where part of it in front of the lot is unsure or
  narrow, all of it is. Only another street, or a recorded width, gets the lot off it. (A
  few lots seen to be served from the clear part are named in the yaml, ``by_stretch``);
* where the hose cannot start in front of the lot and is walked back to where the truck can
  stand, it is that place's way out that is asked;
* a lot the engine serves from the wide main road beside it (FIRE-WIDE-ROAD: an arterial or
  a highway, Steph 2026-11-19) passes: that road is the one asked, and it is wide;
* the lot passes where the hose reaches all round the drawn building from places that pass.
  Otherwise it is held for the least bad kind of place it needs (:data:`KINDS`), and every
  hold is YELLOW. A plan whose route cannot be drawn again here is held as unread.

``street_width.yaml`` is the switch, the words and the lots held or let through by name.
Stretches are matched to the street map by where they lie, not by number, so a refreshed
map keeps them; one whose line moved is unread. Nothing here opens a lot.
"""

from __future__ import annotations

import csv
import heapq
import json
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

from flats.ingest.holds import held as hold_rows

CONFIG = Path(__file__).resolve().parents[1] / "config" / "street_width.yaml"
REASON, FLAG = "STREET_WIDTH_NOT_PROVEN", "FIRE-STREET-WIDTH"
CLEAR, UNREAD, UNSURE, NARROW = KINDS = ("clear", "unread", "unsure", "narrow")
#: The flag of a lot served from the wide main road beside it (flats.score.screen).
WIDE_ROAD = "FIRE-WIDE-ROAD"
RANK = {k: n for n, k in enumerate(KINDS)}
#: What a stretch of each kind costs a way out, in feet: no way is so long that a worse
#: kind would be chosen over it.
COST = {CLEAR: 0.0, UNREAD: 90_000.0, UNSURE: 100_000.0, NARROW: 10_000_000.0}
#: Freeways, ramps and highways: no way out runs along one. A highway's end is a way out.
HIGHWAY = 1200
NO_WAY: frozenset[int] = frozenset({1110, HIGHWAY, 1121, 1122, 1123, 1221, 1222, 1223})
#: Classes wide enough where nothing says otherwise.
WIDE_TYPES: frozenset[int] = frozenset({HIGHWAY, 1300, 1321, 1400, 1421})
#: The parts of a street line a recorded width is looked up for, at 1/4, 1/2 and 3/4 of it.
PARTS = ((0.0, 0.375), (0.375, 0.625), (0.625, 1.0))
#: OFC 503.2.1, asked of the curbs drawn along a street nothing else is known of.
CLEAR_FT = 20.0
#: Why the scan's fire roads let no truck through a piece (:mod:`flats.fit.fire_roads`). Two
#: of its reasons are not here: a dead end, for a way in runs through none but the lot's own,
#: and ``lane_unread``, a private lane nobody measured: unread, till the table reads it.
SHUT: frozenset[str] = frozenset({
    "narrow", "narrow_row", "narrow_paving", "gravel", "gravel_unsure", "cut_off", "cut_off_row", "cut_off_gravel",
})
#: How far a stretch's middle and ends may lie from the street line it is matched to.
MATCH_FT = 3.0
#: A stretch counts where it runs over more than this of the way asked about.
TOUCH_FT = 5.0
#: The stretch at a place, and how far either side to look where that is at a gap.
AT_FT, NEAR_FT = 6.0, 20.0
#: Places on one street this near each other get one answer.
STEP_FT = 10.0


@dataclass(frozen=True)
class Stretch:
    street: str
    kind: str
    line: Any
    seen: str = ""
    record: str = ""
    edge_hidden: bool = False
    #: The figure is a city's survey, so the street is wide by record.
    surveyed: bool = False


@dataclass(frozen=True)
class Rules:
    hold: bool
    clear_ft: float
    route_ft: float
    says: Mapping[str, str]
    #: Lots held, and lots let through, by name: TLID -> the kind and the words.
    held: Mapping[str, tuple[str, str]]
    passed: Mapping[str, str]
    stretches: tuple[Stretch, ...] = ()
    #: Lots on whose own street each stretch counts for itself.
    by_stretch: frozenset[str] = frozenset()


@cache
def load_rules(path: Path = CONFIG) -> Rules:
    import yaml

    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    if set(d["says"]) != {UNREAD, UNSURE, NARROW} or type(d["hold"]) is not bool:
        raise ValueError(f"{path.name}: `says` words each of {UNREAD}, {UNSURE} and {NARROW}, and `hold` is true or false")
    held: dict[str, tuple[str, str]] = {}
    for t, v in (d.get("held") or {}).items():
        if v["kind"] not in d["says"] or not v["why"]:
            raise ValueError(f"{path.name}: {t} is held as {v['kind']!r}, which is no kind of hold, or with no words")
        held[str(t).rstrip()] = (v["kind"], v["why"])
    passed = {str(t).rstrip(): v["why"] for t, v in (d.get("passed") or {}).items()}
    if both := set(held) & set(passed):
        raise ValueError(f"{path.name}: held and passed: {sorted(both)}")
    return Rules(d["hold"], float(d["clear_ft"]), float(d["route_ft"]), dict(d["says"]), held, passed,
                 load_table(path.with_name(d["table"]), float(d["photo_beats_survey_ft"]), float(d["clear_ft"])),
                 frozenset(str(t).rstrip() for t in d.get("by_stretch") or {}))


def load_table(path: Path, photo_ft: float, clear_ft: float) -> tuple[Stretch, ...]:
    """The stretches read. A row that is clear against a survey under ``clear_ft`` must give
    a photo width of ``photo_ft`` or more."""
    import shapely

    out = []
    with path.open(encoding="utf-8", newline="") as f:
        for n, r in enumerate(csv.DictReader(line for line in f if not line.startswith("#")), 1):
            if r["verdict"] not in (CLEAR, UNSURE, NARROW):
                raise ValueError(f"{path.name}: row {n}: {r['verdict']!r} is no verdict")
            low = bool(r["survey_ft"]) and float(r["survey_ft"]) < clear_ft
            if r["verdict"] == CLEAR and low and not (r["photo_ft_least"] and float(r["photo_ft_least"]) >= photo_ft):
                raise ValueError(f"{path.name}: row {n}, {r['street']}: clear, against a survey of {r['survey_ft']} ft and no photo of {photo_ft:g}")
            out.append(Stretch(
                r["street"], r["verdict"], shapely.from_wkt(r["line_epsg2913"]), r["photo_ft"], r["survey_ft"],
                r["why_unsure"] == "edge hidden", bool(r["survey_ft"]) and not low,
            ))
    return tuple(out)


@dataclass
class Streets:
    """The street map as a graph, each line with its recorded width and the stretches of it
    that were read (from and to, in feet along it)."""

    lines: Sequence[Any]
    names: Sequence[str]
    types: Sequence[int]
    #: The least recorded width beside each line's first, middle and last part
    #: (:data:`PARTS`), a row a line; NaN where none.
    width: Any
    read: Mapping[int, list[tuple[float, float, Stretch]]]
    #: Where the scan lets no truck through on each line, from and to: under 20 ft by
    #: record or by its right-of-way, gravel, and what lies only beyond one (:data:`SHUT`).
    shut: Mapping[int, list[tuple[float, float]]] = field(default_factory=dict)
    unmatched: int = 0
    #: The curbs drawn along the streets, and their index: the width of a street with
    #: no recorded one and nothing read.
    curbs: tuple[Any, Any] | None = None
    tree: Any = None
    _next: dict[tuple[int, int], list[tuple[tuple[int, int], int]]] = field(default_factory=dict)
    _exits: set[tuple[int, int]] = field(default_factory=set)
    _said: dict[Any, tuple[str, tuple[Stretch | int, ...]]] = field(default_factory=dict)
    _whole: dict[int, list[tuple[str, Stretch | int]]] = field(default_factory=dict)
    _drawn: dict[int, bool] = field(default_factory=dict)

    def __post_init__(self) -> None:
        import shapely

        self.tree = shapely.STRtree(self.lines)
        self._ends = []
        for i, line in enumerate(self.lines):
            c = line.coords
            a, b = _node(c[0]), _node(c[-1])
            self._ends.append((a, b))
            if self.types[i] == HIGHWAY:
                self._exits |= {a, b}
            if self.types[i] in NO_WAY:
                continue
            self._next.setdefault(a, []).append((b, i))
            self._next.setdefault(b, []).append((a, i))

    def between_curbs(self, i: int) -> bool:
        """Whether the curbs drawn either side of the line ``i`` stand wide enough apart."""
        from flats.fit.narrow_paving import curb_to_curb

        if i not in self._drawn:
            apart = curb_to_curb(self.lines[i], *self.curbs) if self.curbs is not None else None
            self._drawn[i] = apart is not None and apart >= CLEAR_FT
        return self._drawn[i]

    def _read(self, i: int, a: float, b: float) -> list[tuple[str, Stretch | int]]:
        return [(s.kind, s) for x, y, s in self.read.get(i, ()) if y > a + TOUCH_FT and x < b - TOUCH_FT]

    def part(self, i: int, a: float, b: float) -> list[tuple[str, Stretch | int]]:
        """What is known of the line ``i`` from ``a`` to ``b`` feet along it, as a truck drives
        it. Where the scan lets no truck through it is narrow. Else a recorded width passes
        (the scan asked it), then what was read; ground neither says anything of is unread,
        unless the curbs drawn there or the street's class say it is wide."""
        whole = a <= 0.0 and b == math.inf
        if whole and i in self._whole:
            return self._whole[i]
        b = min(b, self.lines[i].length)
        out: list[tuple[str, Stretch | int]] = [(NARROW, i) for x, y in self.shut.get(i, ()) if min(y, b) - max(x, a) > TOUCH_FT]
        open_: list[tuple[float, float]] = []
        for (x, y), ft in zip(PARTS, self.width[i], strict=True):
            lo, hi = max(a, x * self.lines[i].length), min(b, y * self.lines[i].length)
            if math.isnan(ft) and hi > lo:
                open_.append((lo, hi))
                out += self._read(i, lo, hi)
        bare = sum(hi - lo for lo, hi in open_) - sum(
            max(0.0, min(hi, y) - max(lo, x)) for lo, hi in open_ for x, y, _s in self.read.get(i, ()))
        if bare > TOUCH_FT and self.types[i] not in WIDE_TYPES and not self.between_curbs(i):
            out.append((UNREAD, i))
        out = list(dict.fromkeys(out))
        if whole:
            self._whole[i] = out
        return out

    def main(self, i: int) -> bool:
        """Whether the line ``i`` is the way out's end: an arterial or a highway, and nothing
        read of it says otherwise. A short wide street is none: the truck has to get there."""
        return self.types[i] in WIDE_TYPES and all(s.kind == CLEAR for _a, _b, s in self.read.get(i, ()))

    def ask(self, i: int, at: float, toward: int | None = None, wide: bool = False) -> tuple[str, tuple[Stretch | int, ...]]:
        """The kind of a place ``at`` feet along the line ``i``, and the stretches (or
        lines of the map) that make it so. ``toward`` 0 or 1: the truck stands off that
        end of what lies there, so only the way out by it is asked. ``wide``: the run's own
        data gives the width there, so only the ways out are asked."""
        key = (i, round(at / STEP_FT) if toward is None else round(at), toward, wide)
        if key not in self._said:
            self._said[key] = self._ask(i, at, toward, wide)
        return self._said[key]

    def _ask(self, i: int, at: float, toward: int | None, wide: bool) -> tuple[str, tuple[Stretch | int, ...]]:
        here: list[tuple[str, Stretch | int]] = []
        if toward is None:
            if self.main(i):
                return CLEAR, ()
            if not wide:
                here = self._read(i, at - AT_FT, at + AT_FT) or self._read(i, at - NEAR_FT, at + NEAR_FT)
                here = here or self.part(i, max(0.0, at - NEAR_FT), at + NEAR_FT)
        length = self.lines[i].length
        heap: list[tuple[float, int, tuple[int, int], tuple[tuple[str, Stretch | int], ...]]] = []
        for side, (a, b) in enumerate(((0.0, at), (at, length))):
            if toward in (None, side):
                way = self.part(i, a, b) if b - a > TOUCH_FT else []
                heap.append((b - a + sum(COST[k] for k, _s in way), side, self._ends[i][side], _bad(way)))
        heapq.heapify(heap)
        done: set[tuple[int, int]] = set()
        n = 2
        while heap:
            far, _n, node, bad = heapq.heappop(heap)
            if node in done:
                continue
            done.add(node)
            onward = [(to, j) for to, j in self._next.get(node, ()) if j != i]
            if node in self._exits or any(self.main(j) for _to, j in onward):
                found = (*_bad(here), *bad)
                worst = max((k for k, _s in found), key=RANK.__getitem__, default=CLEAR)
                return worst, tuple(dict.fromkeys(s for k, s in found if k == worst))
            for to, j in onward:
                if to not in done:
                    more = self.part(j, 0.0, math.inf)
                    n += 1
                    heapq.heappush(heap, (far + self.lines[j].length + sum(COST[k] for k, _s in more), n, to, (*bad, *_bad(more))))
        return UNREAD, (i,)


def _bad(way: Iterable[tuple[str, Stretch | int]]) -> tuple[tuple[str, Stretch | int], ...]:
    return tuple(r for r in way if r[0] != CLEAR)


def _node(xy: Sequence[float]) -> tuple[int, int]:
    return round(xy[0]), round(xy[1])


def lay(stretches: Iterable[Stretch], lines: Any, tree: Any) -> tuple[dict[int, list[tuple[float, float, Stretch]]], int]:
    """Each stretch on the street line it lies along (``lines``' number -> from, to, it),
    and how many lie along none."""
    import numpy as np
    import shapely

    rows = list(stretches)
    if not rows or not len(lines):
        return {}, len(rows)
    shapes = np.asarray([s.line for s in rows], dtype=object)
    spots = [shapely.line_interpolate_point(shapes, f, normalized=True) for f in (0.0, 0.5, 1.0)]
    si, li = tree.query(spots[1], predicate="dwithin", distance=MATCH_FT)
    line_of = np.asarray(lines, dtype=object)[li]
    ok = np.logical_and.reduce([shapely.distance(line_of, p[si]) <= MATCH_FT for p in spots])
    # A line that runs the stretch's own way: at a crossing the ends alone can be near.
    ends = [shapely.line_locate_point(line_of, p[si]) for p in (spots[0], spots[2])]
    long, whole = shapely.length(shapes[si]), shapely.length(line_of)
    slack = np.maximum(2 * MATCH_FT, 0.05 * long)
    # A street that ends where it starts: one read all round starts and ends at one spot.
    loop = shapely.is_closed(line_of) & (np.abs(whole - long) <= slack) & (np.abs(shapely.line_locate_point(line_of, spots[1][si]) - whole / 2) <= slack)
    ends = [np.where(loop, 0.0, ends[0]), np.where(loop, whole, ends[1])]
    ok &= np.abs(np.abs(ends[1] - ends[0]) - long) <= slack
    out: dict[int, list[tuple[float, float, Stretch]]] = {}
    for s, i, a, b in zip(si[ok], li[ok], *(e[ok] for e in ends), strict=True):
        out.setdefault(int(i), []).append((float(min(a, b)), float(max(a, b)), rows[int(s)]))
    return {i: sorted(v, key=lambda r: r[:2]) for i, v in out.items()}, len(rows) - len(set(si[ok].tolist()))


def recorded(curbs_dir: Path | None) -> tuple[Any, Any]:
    """The street edges the hose is measured from (:func:`flats.geom.curbs.load`), and every
    recorded width beside a street: theirs, Washington County's and the measured lanes'."""
    from flats.fit import narrow_paving
    from flats.geom import curbs, private_lanes

    edges = curbs.load(curbs_dir) if curbs_dir is not None else None
    kept = [] if edges is None else list(zip(edges.width_geoms, edges.width_ft, strict=True))
    return edges, curbs.StreetEdges.build(widths=[*kept, *narrow_paving._washington(), *private_lanes.widths()])


def shut(fire_roads: Path, lines: Any, tree: Any) -> dict[int, list[tuple[float, float]]]:
    """Where the scan let no truck through (:data:`SHUT`), along each of ``lines``: read off
    its fire roads' statewide cut."""
    import numpy as np
    import pandas as pd
    import shapely

    from flats.fit.fire_roads import DEAD_END_FT

    rows = pd.read_parquet(fire_roads, columns=["dead_end_ft", "row_ft", "wkb", "why"], filters=[("why", "in", sorted(SHUT))])
    rows = rows[(rows["dead_end_ft"] == DEAD_END_FT) & rows["row_ft"].isna()]
    out: dict[int, list[tuple[float, float]]] = {}
    if not len(rows):
        return out
    pieces = shapely.from_wkb(rows["wkb"].to_numpy())
    pi, li = tree.query(shapely.line_interpolate_point(pieces, 0.5, normalized=True), predicate="dwithin", distance=1.0)
    on = np.asarray(lines, dtype=object)[li]
    ends = [shapely.line_locate_point(on, shapely.get_point(pieces[pi], k)) for k in (0, -1)]
    # A piece is a part of its line: at a crossing the other street is near its middle too.
    own = np.abs(np.abs(ends[1] - ends[0]) - shapely.length(pieces[pi])) <= 1.0
    for i, a, b in zip(li[own], ends[0][own], ends[1][own], strict=True):
        out.setdefault(int(i), []).append((float(min(a, b)), float(max(a, b))))
    return out


def load_streets(roads: Path, widths: Any, rules: Rules, fire_roads: Path, edges: Any = None) -> Streets:
    import numpy as np
    import pandas as pd
    import shapely

    table = pd.read_parquet(roads, columns=["name", "type", "wkb"])
    shapes = shapely.from_wkb(table["wkb"].to_numpy())
    lines, of = shapely.get_parts(shapes, return_index=True)
    keep = shapely.length(lines) > 0
    lines, of = lines[keep], of[keep]
    spots = np.concatenate([shapely.get_coordinates(shapely.line_interpolate_point(lines, f, normalized=True)) for f in (0.25, 0.5, 0.75)])
    width = widths.width_beside(spots, np.concatenate([lines] * 3)).reshape(3, -1).T
    tree = shapely.STRtree(lines)
    read, missing = lay(rules.stretches, lines, tree)
    names = table["name"].fillna("").astype(str).to_numpy()[of]
    drawn = None if edges is None or edges._curbs is None else (np.asarray(edges._curbs.geometries, dtype=object), edges._curbs)
    return Streets(lines, names, table["type"].fillna(0).astype(int).to_numpy()[of], width, read, shut(fire_roads, lines, tree), missing, drawn)


@dataclass
class Places:
    """Where the truck stands for each point of a lot's street lines, on one cut of the
    fire roads, and what kind of place that is."""

    streets: Streets
    net: Any
    edges: Any
    widths: Any

    def __post_init__(self) -> None:
        from flats.fit import fire

        self.start = fire.point_offset(self.net.tree, self.net.geoms, self.edges, self.net.walks)
        self._line: dict[int, int | None] = {}

    def line_of(self, piece: int) -> int | None:
        """The street line the piece of fire road was cut from."""
        import shapely

        if piece not in self._line:
            mid = shapely.line_interpolate_point(self.net.geoms[piece], 0.5, normalized=True)
            near = self.streets.tree.query(mid, predicate="dwithin", distance=1.0)
            self._line[piece] = int(min(near, key=lambda i: (self.streets.lines[i].distance(mid), i))) if len(near) else None
        return self._line[piece]

    def ask(self, points: Any) -> list[tuple[str, tuple[Stretch | int, ...], str | None]]:
        """The kind of place each of ``points`` is served from, why, and the street it is
        on: None where the run's own data gave the width."""
        import numpy as np
        import shapely

        from flats.geom.curbs import Source

        pts = shapely.points(points)
        at = self.net.tree.nearest(pts)
        lines = np.asarray(self.net.geoms, dtype=object)[at]
        feet = shapely.get_coordinates(shapely.shortest_line(pts, lines)).reshape(-1, 2, 2)[:, 1]
        width = self.widths.width_beside(feet, lines)
        drawn = np.zeros(len(at), dtype=bool) if self.edges is None else self.edges.near(points, feet, lines)[1] == Source.curb
        walks = self.net.walks
        out: list[tuple[str, tuple[Stretch | int, ...], str | None]] = []
        for k, piece in enumerate(at):
            # A width beside a place counts only where the truck can stand there.
            stands = bool(walks.stand[piece])
            i = self.line_of(int(piece))
            if i is None:
                out.append((UNREAD, (), ""))
                continue
            line = self.streets.lines[i]
            at_ = line.project(shapely.Point(feet[k]))
            if stands and (drawn[k] or np.isfinite(width[k])):
                out.append((*self.streets.ask(i, at_, wide=True), None))
                continue
            toward = None
            if not stands:
                along = lines[k].project(shapely.Point(feet[k]))
                back = along + walks.walk0[piece] <= lines[k].length - along + walks.walk1[piece]
                off, other = (line.project(shapely.Point(lines[k].coords[e])) for e in ((0, -1) if back else (-1, 0)))
                toward = 0 if off <= other else 1
                # The hose is walked on past the piece's end to where the truck stands: no truck drives that part.
                walk = float(walks.walk0[piece] if back else walks.walk1[piece])
                at_ = max(0.0, off - walk) if toward == 0 else min(line.length, off + walk)
            out.append((*self.streets.ask(i, at_, toward), self.streets.names[i] or f"line {i}"))
        return out


def judge(building: Any, lot: Any, lines: Sequence[tuple[float, float, float, float]], places: Places, limit: float,
          by_stretch: bool = False) -> tuple[str, tuple[Stretch | int, ...]]:
    """The kind of place a lot's ``building`` must be reached from (module docstring), and
    the stretches that make it so. ``by_stretch``: a lot of that name in the yaml."""
    import numpy as np

    from flats.fit import fire

    if building is None or lot is None or not lines:
        return UNREAD, ()
    points = fire._sources(lines)
    live = np.isfinite(places.start(points))
    if not live.any():
        return UNREAD, ()
    said = places.ask(points[live])
    street: dict[str | None, str] = {}
    for k, _by, name in said:
        if name is not None and RANK[k] >= RANK[UNSURE] and not by_stretch:
            street[name] = max(k, street.get(name, k), key=RANK.__getitem__)

    def kind(k: str, name: str | None) -> str:
        return max(k, street.get(name, k), key=RANK.__getitem__)

    kinds = {kind(k, name) for k, _by, name in said}
    if kinds == {CLEAR}:
        return CLEAR, ()
    for worst in KINDS:
        if worst not in kinds:
            continue

        def offset(p: Any, worst: str = worst) -> Any:
            out = np.asarray(places.start(p), dtype=float).copy()
            on = np.flatnonzero(np.isfinite(out))
            if len(on):
                at = places.ask(p[on])
                out[[i for i, (k, _by, name) in zip(on, at, strict=True) if RANK[kind(k, name)] > RANK[worst]]] = math.inf
            return out

        ft = fire.route_ft(building, lot, lines, offset)
        if ft is not None and ft <= limit:
            return worst, tuple(dict.fromkeys(s for k, by, _name in said if k == worst for s in by))
    return UNREAD, ()


def words(kind: str, by: Sequence[Stretch | int], streets: Streets, rules: Rules) -> str:
    """What the lot page says of a hold."""
    needs = "A fire truck needs 20 feet"
    first = by[0] if by else None
    raw = first.street if isinstance(first, Stretch) else streets.names[first] if isinstance(first, int) else ""
    name = " ".join(w.capitalize() for w in raw.split())
    street = f"{name}, the street the fire truck comes by," if name else "the street the fire truck comes by"
    if kind == UNREAD:
        return f"{rules.says[kind]}: no record gives a width for {street.rstrip(',')}, and nobody has read it on a photo. {needs}"
    if not isinstance(first, Stretch):
        return f"{rules.says[kind]}: the records show {street} under 20 feet wide, or gravel, on the way in. {needs}"
    feet = re.match(r"(\d[\d.]*(?: to \d[\d.]*)?(?: or more)?)[, ]*(.*)", first.seen)
    seen = "" if first.edge_hidden or not feet else f"it {'looks' if kind == NARROW else 'reads'} {feet[1]} feet wide in photos{feet[2] and f' ({feet[2]})'}"
    if first.record and float(first.record) < rules.clear_ft:
        also = f", and {seen}" if seen else ""
        return f"{rules.says[kind]}: the city's pavement survey gives {street} {first.record} feet{also}. {needs}"
    if first.edge_hidden:
        seen = "its edge is hidden in the photos"
    elif not feet:
        seen = f"in photos it shows as: {first.seen}"
    close = ", too close to tell" if kind == UNSURE and feet and not first.edge_hidden else ""
    return f"{rules.says[kind]}: no record gives a width for {street} and {seen}{close}. {needs}"


def shapes(quadfit_dir: Path, tlids: set[str]) -> dict[str, Any]:
    """The outlines of ``tlids``; None for a number two outlines carry."""
    import pyarrow.parquet as pq
    import shapely

    from flats.ingest.window_check import LOTS

    raw: dict[str, Any] = {}
    for b in pq.ParquetFile(quadfit_dir / LOTS).iter_batches(4000, columns=["TLID", "wkb"]):
        for k, t in enumerate(b.column(0).to_pylist()):
            if (key := str(t).rstrip()) in tlids:
                wkb = b.column(1)[k].as_py()
                raw[key] = wkb if raw.get(key, wkb) == wkb else None
    return {t: shapely.from_wkb(w) if w is not None else None for t, w in raw.items()}


def plan(green: Any, table: Mapping[str, Mapping[str, Any]], outlines: Mapping[str, Any], net: Any, streets: Streets,
         widths: Any, rules: Rules) -> dict[str, tuple[str, str]]:
    """TLID -> the kind of hold and its words, for each row of ``green`` that is held.
    ``table`` is :func:`flats.ingest.window_check.street_table`'s: a lot with two readings
    of its street lines passes on both or not at all. ``net`` is the run's fire roads
    (:class:`flats.fit.fire_roads.Network`)."""
    from shapely.geometry import Polygon

    from flats.ingest.window_check import AGAIN

    out: dict[str, tuple[str, str]] = {}
    cuts: dict[int, Places] = {}
    for tlid, layer, drawing, flags in zip(*(green[c] for c in ("TLID", "layer_id", "drawing", "flags")), strict=True):
        t = str(tlid).rstrip()
        if t in rules.passed:
            continue
        if t in rules.held:
            kind, why = rules.held[t]
            out[t] = kind, f"{rules.says[kind]}: {why}"
            continue
        if isinstance(flags, str) and any(f.get("code") == WIDE_ROAD for f in json.loads(flags or "[]")):
            continue
        cut = net.at(layer)
        if id(cut) not in cuts:
            cuts[id(cut)] = Places(streets, cut, net.edges, widths)
        ring = (json.loads(drawing) if isinstance(drawing, str) and drawing else {}).get("building")
        row = table.get(t) or {}
        for read in (row, row.get(AGAIN)):
            if read is None:
                continue
            lines = [tuple(map(float, e[:4])) for e in json.loads(read.get("edges_json") or "[]") if len(e) >= 5 and e[4] == "F"]
            kind, by = judge(Polygon(ring) if ring else None, outlines.get(t), lines, cuts[id(cut)], rules.route_ft, t in rules.by_stretch)  # type: ignore[arg-type]
            if kind != CLEAR and (t not in out or RANK[kind] > RANK[out[t][0]]):
                out[t] = kind, words(kind, by, streets, rules)
    return out


def fire_roads_file(given: Path | None, bridge: Path, quadfit_dir: Path | None) -> Path | None:
    """The fire roads the scan was run on (:func:`flats.ingest.quadfit.build_fire_roads`):
    the one named, else the bridge run's, else the one beside quadfit's tables."""
    if given is not None:
        return given
    for d in (bridge, quadfit_dir):
        if d is not None and (d / "fire_roads.parquet").is_file():
            return d / "fire_roads.parquet"
    return None


def run(frame: Any, quadfit_dir: Path | None, roads: Path | None, curbs_dir: Path | None, fire_roads: Path | None,
        rules: Rules | None = None) -> tuple[Any, dict[str, list[str]] | None, int]:
    """The assign ``frame`` with every such GREEN held, the lots by kind of hold, and how
    many stretches of the table lie on no street of the map. None for the lots where the
    check is switched off (``hold`` in the yaml), and nowhere else: a GREEN lot in a run that
    names no street map stops it."""
    from flats.fit import fire_roads as network
    from flats.ingest.window_check import LOTS, street_table

    rules = rules or load_rules()
    if not rules.hold:
        return frame, None, 0
    green = frame[frame["colour"] == "green"] if len(frame) else frame
    if not len(green):
        return frame, {k: [] for k in KINDS[1:]}, 0
    lots = quadfit_dir / LOTS if quadfit_dir is not None else None
    missing = [n for n, p in (("the street map (`roads` in the run's meta.json)", roads), ("quadfit's lot table", lots), ("the scan's fire_roads.parquet", fire_roads))
               if p is None or not p.is_file()]
    if missing or quadfit_dir is None or fire_roads is None or roads is None:
        raise ValueError(
            f"{len(green):,} GREEN rows cannot be asked how wide the fire truck's street is without {' and '.join(missing)}: "
            "name the file (--fire-roads), or put it in the bridge folder or beside quadfit's tables"
        )
    edges, widths = recorded(curbs_dir)
    streets = load_streets(roads, widths, rules, fire_roads, edges)
    want = {str(t).rstrip() for t in green["TLID"]}
    net = network.Network(network.load_all(fire_roads), network.rules(), edges)
    said = plan(green, street_table(quadfit_dir, want), shapes(quadfit_dir, want), net, streets, widths, rules)
    frame, _lots = hold_rows(frame, {t: w for t, (_k, w) in said.items()}, FLAG, REASON)
    return frame, {k: sorted(t for t, (kind, _w) in said.items() if kind == k) for k in KINDS[1:]}, streets.unmatched


__all__ = ["CLEAR", "FLAG", "KINDS", "NARROW", "REASON", "UNREAD", "UNSURE", "Places", "Rules", "Stretch", "Streets",
           "fire_roads_file", "judge", "lay", "load_rules", "load_streets", "load_table", "plan", "recorded", "run", "words"]
