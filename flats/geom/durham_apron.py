"""Durham 3.7.1.7: bound whether an apron can clear mapped intersections.

The bridge has parcel street edges and RLIS street centerlines, but no
apron-location drawing. The Durham rule lets access use any frontage, so each
frontage is checked for a continuous apron-width interval against every mapped
street intersection. Centerline intersections are projected by station onto
the whole frontage chain. Passing subtracts the cross street's half-width and
a conservative curb-return allowance; failure uses the unadjusted centerline
distance. The interval between those bounds remains unmeasured.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import shapely
from shapely.geometry import LineString, Point
from shapely.geometry.base import BaseGeometry
from shapely.strtree import STRtree

from flats import kept
from flats.fit.frontage import street_chains
from flats.geom.corridor import FRONT_REACH_FT
from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier, bearing_deg, bearing_delta

DURHAM_APRON_MIN_CLEARANCE_FT = 100.0
DEFAULT_CROSS_STREET_HALF_ROW_FT = 40.0
# A conservative allowance, not a code figure, pending a measured curb layer.
CURB_RETURN_ALLOWANCE_FT = 35.0
# 3.7.1.7: the apron "shall be set back from adjacent property by at least 5
# feet" (ddc.3.site-design.txt#L356). Held on the pass bound only, at both ends
# of each frontage: where a frontage ends at a corner the intersection rule
# keeps the apron far further off anyway.
APRON_PROPERTY_SETBACK_FT = 5.0
# Street ends within this of one point are one node.
_NODE_TOL_FT = 0.5
_PARALLEL_TOL_DEG = 20.0
_COLLINEAR_TOL_DEG = 8.0
_BEARING_HALF_RUN_FT = 3.0
# Streets whose meetings one network keeps (:meth:`StreetNetwork.meetings`).
_MEETINGS_KEPT = 50_000


@dataclass(frozen=True)
class StreetNetwork:
    """Street centerlines from one acquire snapshot, spatially indexed."""

    geoms: tuple[BaseGeometry, ...]
    names: tuple[str, ...]
    tree: STRtree | None

    @classmethod
    def build(
        cls, geoms: Sequence[BaseGeometry], names: Sequence[object] = ()
    ) -> StreetNetwork:
        kept: list[BaseGeometry] = []
        kept_names: list[str] = []
        for i, geom in enumerate(geoms):
            if geom is None or geom.is_empty or geom.geom_type not in ("LineString", "MultiLineString"):
                continue
            kept.append(geom)
            name = names[i] if i < len(names) else ""
            kept_names.append("" if name is None or str(name).lower() in {"nan", "<na>"} else str(name))
        arr = np.asarray(kept, dtype=object)
        return cls(tuple(kept), tuple(kept_names), STRtree(arr) if len(arr) else None)

    @cached_property
    def array(self) -> Any:
        """:attr:`geoms` as an array, to ask shapely about many at once."""
        out = np.empty(len(self.geoms), dtype=object)
        out[:] = self.geoms
        return out

    @cached_property
    def _met(self) -> dict[int, dict[int, tuple[Point, ...]]]:
        return {}

    def meetings(self, idx: int) -> dict[int, tuple[Point, ...]]:
        """Every line that meets line ``idx`` at a point where a street meets
        another, and the points: not where the two run on in one direction,
        nor where one street only bends (:func:`_bend`). Read once per line:
        every lot along a street asks for the same street's meetings, and
        working them out lot by lot was a large part of the driveway-spacing
        step (2026-12-16)."""
        got = self._met.get(idx)
        if got is None:
            if len(self._met) >= _MEETINGS_KEPT:
                self._met.clear()
            got = self._met[idx] = self._read_meetings(idx)
        return got

    def _read_meetings(self, idx: int) -> dict[int, tuple[Point, ...]]:
        assert self.tree is not None
        line = self.geoms[idx]
        others = self.tree.query(line)
        others = others[others != idx]
        out: dict[int, tuple[Point, ...]] = {}
        hits = shapely.intersection(line, self.array[others])
        for k in np.flatnonzero(~shapely.is_empty(hits)).tolist():
            other_idx = int(others[k])
            other = self.geoms[other_idx]
            same_name = bool(self.names[idx]) and self.names[idx] == self.names[other_idx]
            found: list[Point] = []
            for point in shapely.get_parts(hits[k]):
                if point.geom_type != "Point" or point.is_empty:
                    continue
                theirs, ours = _bearing(other, point), _bearing(line, point)
                if theirs is None or ours is None or bearing_delta(theirs, ours) <= _COLLINEAR_TOL_DEG:
                    continue
                if same_name and _bend(self, line, other, point):
                    continue
                found.append(point)
            if found:
                out[other_idx] = tuple(found)
        return out

    def __getstate__(self) -> dict[str, Any]:
        # The lines alone: what is worked out from them is worked out again.
        return {"geoms": self.geoms, "names": self.names, "tree": self.tree}


def load_street_network(path: Path) -> StreetNetwork | None:
    """Load snapshot street lines; None when the file cannot measure them."""
    import pyarrow.parquet as pq

    if not path.is_file() or "wkb" not in pq.read_schema(path).names:
        return None
    return kept.keep("street_network", lambda: _read_network(path), module=__name__, files={"streets": path})


def _read_network(path: Path) -> StreetNetwork:
    import pandas as pd
    import pyarrow.parquet as pq

    columns = ["wkb"]
    names = set(pq.read_schema(path).names)
    if "name" in names:
        columns.append("name")
    frame = pd.read_parquet(path, columns=columns)
    geoms = shapely.from_wkb(frame["wkb"].to_numpy())
    return StreetNetwork.build(geoms, frame["name"].tolist() if "name" in columns else ())


def frontage_chains(
    edges_json: str | Sequence[Sequence[object]],
    bearings: Sequence[float],
) -> tuple[tuple[Edge, ...], ...]:
    """The lot's street frontages, split where a corner turns."""
    import json

    raw = json.loads(edges_json) if isinstance(edges_json, str) else edges_json
    edges: list[Edge] = []
    for row in raw:
        if len(row) < 5:
            continue
        x1, y1, x2, y2 = (float(v) for v in row[:4])
        length = math.hypot(x2 - x1, y2 - y1)
        if length <= 0:
            continue
        cls = EdgeClass.front if row[4] == "F" else EdgeClass.side
        edges.append(Edge(x1, y1, x2, y2, length, bearing_deg(x1, y1, x2, y2), cls))
    if not edges:
        return ()
    bounds = LotEdges(
        tier=Tier.corner if len(bearings) >= 2 else Tier.clean,
        edges=tuple(edges),
        front_bearings=tuple(float(b) for b in bearings[:2]),
        frontage_ft=sum(e.length_ft for e in edges if e.cls is EdgeClass.front),
        convexity=1.0,
    )
    return street_chains(bounds)


def maximum_clearance_ft(
    edges_json: str | Sequence[Sequence[object]],
    bearings: Sequence[float],
    streets: StreetNetwork | None,
    apron_width_ft: float | None,
    street_half_widths_ft: Mapping[str, float] | None = None,
) -> float | None:
    """A proved clearance, or None if the result is indeterminate.

    A known frontage that cannot fit an apron is a zero-clearance result. An
    unmeasurable frontage prevents a failure conclusion unless another
    measured frontage already proves a legal placement. A returned clearance
    of at least 100 ft is reduced by the ROW and curb-return allowances; a
    returned clearance below 100 ft is the unadjusted centerline bound.
    """
    if streets is None or streets.tree is None or not apron_width_ft or apron_width_ft < 0:
        return None
    chains = frontage_chains(edges_json, bearings)
    if not chains:
        return None

    measured_failures: list[float] = []
    passing: list[float] = []
    unknown = False
    for chain in chains:
        length = sum(edge.length_ft for edge in chain)
        found = chain_junctions(
            chain,
            streets,
            apron_width_ft,
            DURHAM_APRON_MIN_CLEARANCE_FT + CURB_RETURN_ALLOWANCE_FT,
            street_half_widths_ft,
        )
        if found is None:
            unknown = True
            continue
        events = [
            (j.station, j.half_width_ft + CURB_RETURN_ALLOWANCE_FT) for j in found
        ]
        centerline_clearance = _best_clearance(
            length, [station for station, _ in events], apron_width_ft
        )
        if centerline_clearance < DURHAM_APRON_MIN_CLEARANCE_FT:
            measured_failures.append(centerline_clearance)
            continue
        conservative_clearance = _best_clearance_with_allowances(
            length, events, apron_width_ft, inset=APRON_PROPERTY_SETBACK_FT
        )
        if conservative_clearance >= DURHAM_APRON_MIN_CLEARANCE_FT:
            passing.append(conservative_clearance)
        else:
            unknown = True

    if passing:
        return max(passing)
    if unknown or not measured_failures:
        return None
    return max(measured_failures)


@dataclass(frozen=True)
class Junction:
    """A mapped street meeting the frontage street near one frontage chain.

    ``station`` is the meeting point's distance along the chain from its
    first point (negative before it, past the chain's length after it);
    ``half_width_ft`` the cross street's measured half right-of-way (or
    :data:`DEFAULT_CROSS_STREET_HALF_ROW_FT`); ``others`` the indexes in
    :class:`StreetNetwork` of the crossing lines that meet there.
    """

    station: float
    half_width_ft: float
    point: tuple[float, float]
    others: tuple[int, ...]


def chain_junctions(
    chain: Sequence[Edge],
    streets: StreetNetwork,
    apron_width_ft: float,
    clearance_ft: float,
    street_half_widths_ft: Mapping[str, float] | None = None,
) -> list[Junction] | None:
    """Every mapped intersection on the street one frontage chain is on,
    within ``clearance_ft`` (plus the half-widths and the apron) of it.

    None where the chain cannot be read: no edge runs forward along it, or
    an apron-wide edge has no parallel centreline beside it. The reading is
    the one :func:`maximum_clearance_ft` has made since FOLLOWUPS 118, cut out
    so the per-city spacing rules (:mod:`flats.geom.driveway_spacing`) read
    the same intersections.
    """
    if streets.tree is None:
        return None
    street_half_widths_ft = street_half_widths_ft or {}
    largest_half_width = max(
        (DEFAULT_CROSS_STREET_HALF_ROW_FT, *street_half_widths_ft.values())
    )
    chain_line = LineString(
        [(chain[0].x1, chain[0].y1), *((edge.x2, edge.y2) for edge in chain)]
    )
    chain_bearing = max(chain, key=lambda edge: edge.length_ft).bearing_deg
    reach = FRONT_REACH_FT + clearance_ft + largest_half_width + apron_width_ft
    eligible_edges = [
        edge
        for edge in chain
        if edge.length_ft >= apron_width_ft
        or bearing_delta(edge.bearing_deg, chain_bearing) <= _PARALLEL_TOL_DEG
    ]
    chain_dx = chain[-1].x2 - chain[0].x1
    chain_dy = chain[-1].y2 - chain[0].y1
    forward_eligible_edges = [
        edge
        for edge in eligible_edges
        if (edge.x2 - edge.x1) * chain_dx
        + (edge.y2 - edge.y1) * chain_dy
        > 0.0
    ]
    if forward_eligible_edges:
        first = forward_eligible_edges[0]
        last = forward_eligible_edges[-1]
    else:
        forward_edges = [
            edge
            for edge in chain
            if (edge.x2 - edge.x1) * chain_dx
            + (edge.y2 - edge.y1) * chain_dy
            > 0.0
        ]
        if not forward_edges:
            return None
        first = last = max(forward_edges, key=lambda edge: edge.length_ft)
    first_ux = (first.x2 - first.x1) / first.length_ft
    first_uy = (first.y2 - first.y1) / first.length_ft
    last_ux = (last.x2 - last.x1) / last.length_ft
    last_uy = (last.y2 - last.y1) / last.length_ft
    extended_chain = LineString(
        [
            (chain[0].x1 - first_ux * reach, chain[0].y1 - first_uy * reach),
            *list(chain_line.coords),
            (chain[-1].x2 + last_ux * reach, chain[-1].y2 + last_uy * reach),
        ]
    )
    lines = shapely.linestrings(
        [((edge.x1, edge.y1), (edge.x2, edge.y2)) for edge in eligible_edges]
    )
    middles = shapely.line_interpolate_point(lines, shapely.length(lines) / 2.0)
    at_edge, at_road = streets.tree.query(
        middles, predicate="dwithin", distance=FRONT_REACH_FT
    )
    beside = streets.array[at_road]
    away = shapely.distance(beside, middles[at_edge]).tolist()
    ranked: list[list[tuple[float, int]]] = [[] for _ in eligible_edges]
    for k, idx, distance, road_bearing in zip(
        at_edge.tolist(), at_road.tolist(), away, _bearings(beside, middles[at_edge])
    ):
        own_bearing = eligible_edges[k].bearing_deg
        if road_bearing is None or bearing_delta(own_bearing, road_bearing) > _PARALLEL_TOL_DEG:
            continue
        ranked[k].append((distance, idx))
    nearest_names: set[str] = set()
    for found in ranked:
        if not found:
            return None
        nearest = min(d for d, _ in found)
        nearest_names.update(
            streets.names[idx]
            for distance, idx in found
            if distance <= nearest + 1e-6 and streets.names[idx]
        )

    nearby = streets.tree.query(
        chain_line.buffer(FRONT_REACH_FT), predicate="intersects"
    )
    roads, edges_of = np.repeat(nearby, len(lines)), np.tile(np.arange(len(lines)), len(nearby))
    within = shapely.distance(streets.array[roads], lines[edges_of]) <= FRONT_REACH_FT
    roads, edges_of = roads[within], edges_of[within]
    parallel: set[int] = set()
    if len(roads):
        beside = streets.array[roads]
        # The road's own end of the shortest line from the lot line to it.
        feet = shapely.get_point(shapely.shortest_line(lines[edges_of], beside), -1)
        for idx, k, road_bearing in zip(roads.tolist(), edges_of.tolist(), _bearings(beside, feet)):
            if (
                road_bearing is not None
                and bearing_delta(eligible_edges[k].bearing_deg, road_bearing)
                <= _PARALLEL_TOL_DEG
            ):
                parallel.add(idx)
    frontage_segments = [
        idx
        for idx in parallel
        if not nearest_names
        or not streets.names[idx]
        or streets.names[idx] in nearest_names
    ]
    candidates = streets.tree.query(
        chain_line.buffer(reach), predicate="intersects"
    )
    candidates = candidates.tolist()
    junctions: dict[tuple[float, float], tuple[float, float, set[int]]] = {}
    for primary_idx in frontage_segments:
        meetings = streets.meetings(primary_idx)
        if not meetings:
            continue
        for other_idx in candidates:
            for point in meetings.get(other_idx, ()):
                if point.distance(chain_line) > reach:
                    continue
                station = float(
                    shapely.line_locate_point(extended_chain, point) - reach
                )
                street_name = _street_key(streets.names[other_idx])
                half_width = street_half_widths_ft.get(
                    street_name, DEFAULT_CROSS_STREET_HALF_ROW_FT
                )
                if not math.isfinite(half_width) or half_width < 0:
                    half_width = DEFAULT_CROSS_STREET_HALF_ROW_FT
                key = (round(float(point.x), 6), round(float(point.y), 6))
                old = junctions.get(key)
                if old is None:
                    junctions[key] = (station, half_width, {other_idx})
                else:
                    old[2].add(other_idx)
                    junctions[key] = (station, max(half_width, old[1]), old[2])
    return [
        Junction(station, half_width, key, tuple(sorted(others)))
        for key, (station, half_width, others) in junctions.items()
    ]


def _best_clearance(length: float, events: Sequence[float], width: float) -> float:
    if width > length:
        return 0.0
    if not events:
        return DURHAM_APRON_MIN_CLEARANCE_FT

    ordered = sorted(events)
    latest_start = length - width
    candidates = {0.0, latest_start}
    for i, left in enumerate(ordered):
        for right in ordered[i + 1 :]:
            candidates.add(min(latest_start, max(0.0, (left + right - width) / 2.0)))

    best = 0.0
    for start in candidates:
        end = start + width
        clearance = min(max(start - point, point - end, 0.0) for point in ordered)
        best = max(best, clearance)
    return best


def _best_clearance_with_allowances(
    length: float,
    events: Sequence[tuple[float, float]],
    width: float,
    *,
    inset: float = 0.0,
) -> float:
    """Maximise centerline clearance after each intersection's allowances,
    the apron kept ``inset`` feet in from both ends of the frontage."""
    earliest = inset
    latest_start = length - width - inset
    if latest_start < earliest:
        return 0.0
    if not events:
        return DURHAM_APRON_MIN_CLEARANCE_FT

    candidates = {earliest, latest_start}
    branches: list[tuple[float, float]] = []
    for station, allowance in events:
        candidates.update((station - width, station))
        branches.extend(
            (
                (1.0, -station - allowance),
                (-1.0, station - width - allowance),
                (0.0, -allowance),
            )
        )
    for i, (left_slope, left_intercept) in enumerate(branches):
        for right_slope, right_intercept in branches[i + 1 :]:
            if left_slope == right_slope:
                continue
            start = (right_intercept - left_intercept) / (
                left_slope - right_slope
            )
            if earliest <= start <= latest_start:
                candidates.add(start)

    best = -math.inf
    for start in candidates:
        if not earliest <= start <= latest_start:
            continue
        end = start + width
        clearance = min(
            max(start - station, station - end, 0.0) - allowance
            for station, allowance in events
        )
        best = max(best, clearance)
    return best


def _bend(
    streets: StreetNetwork, primary: BaseGeometry, other: BaseGeometry, point: Point
) -> bool:
    """Whether two lines of one street meet at ``point`` only end to end, with
    no third line there: the street bends, it does not meet another
    (moveread F1, 2026-11-05). A leg of the same name joining at a T or a
    crossing is an intersection; the name alone no longer hides it."""
    ends = [
        shapely.boundary(line).distance(point) <= _NODE_TOL_FT for line in (primary, other)
    ]
    if not all(ends):
        return False
    assert streets.tree is not None
    touching = streets.tree.query(point, predicate="dwithin", distance=_NODE_TOL_FT)
    return len(touching) <= 2


def _bearings(lines: Any, points: Any) -> list[float | None]:
    """:func:`_bearing` of each of ``lines`` at the point beside it."""
    if not len(lines):
        return []
    length = shapely.length(lines)
    at = shapely.line_locate_point(lines, points)
    a = shapely.line_interpolate_point(lines, np.maximum(at - _BEARING_HALF_RUN_FT, 0.0))
    b = shapely.line_interpolate_point(lines, np.minimum(at + _BEARING_HALF_RUN_FT, length))
    out: list[float | None] = []
    for run, (x1, y1), (x2, y2) in zip(
        length.tolist(), shapely.get_coordinates(a).tolist(), shapely.get_coordinates(b).tolist()
    ):
        if run <= 0 or math.hypot(x2 - x1, y2 - y1) <= 1e-9:
            out.append(None)
        else:
            out.append(bearing_deg(x1, y1, x2, y2))
    return out


def _street_key(name: str) -> str:
    from flats.geom.street_class import street_key

    return street_key(name)


def _bearing(line: BaseGeometry, point: Point) -> float | None:
    length = float(shapely.length(line))
    if length <= 0:
        return None
    at = float(shapely.line_locate_point(line, point))
    a = shapely.line_interpolate_point(line, max(at - _BEARING_HALF_RUN_FT, 0.0))
    b = shapely.line_interpolate_point(line, min(at + _BEARING_HALF_RUN_FT, length))
    (x1, y1), (x2, y2) = shapely.get_coordinates([a, b])
    if math.hypot(x2 - x1, y2 - y1) <= 1e-9:
        return None
    return bearing_deg(float(x1), float(y1), float(x2), float(y2))


__all__ = [
    "CURB_RETURN_ALLOWANCE_FT",
    "Junction",
    "chain_junctions",
    "DEFAULT_CROSS_STREET_HALF_ROW_FT",
    "DURHAM_APRON_MIN_CLEARANCE_FT",
    "StreetNetwork",
    "frontage_chains",
    "load_street_network",
    "maximum_clearance_ft",
]
