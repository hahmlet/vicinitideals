"""The low wall and the steps up of a floor set lower into a slope, on one
drawing (FOLLOWUPS 528; Steph 2026-12-24, rulings.yaml
2026-12-24-lower-floor-green-with-flags).

:mod:`flats.foundation.lowered` says what the lowered floor takes on the ground:
the dig, the wall 5 ft out, the steps up at each door facing it. This module lays
the wall on the drawing beside the steps (:func:`flats.ingest.foundation_cap.
stair_room_of`) and says the rest of it on the lot:

* :class:`WallGround` -- the ground a wall may stand on here: the lot less the
  street yards, less the other yards, and less what no wall may stand on (land
  given up to the street, a planted strip, a place's bar beside the street, an
  assumed utility easement), with
  the place's own rule (:mod:`flats.rules.yard_walls`);
* :func:`landings` -- where the wall lands on the parking, the drive, past the
  lot line or in a yard its place keeps it out of;
* :func:`facts_of` -- the dig, the wall, the doors, the cars behind it, the street
  against the drain and the cost, for the lot's flag.

A wall past the lot line is never within a tolerance: it would be dug into the
neighbour's ground.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from flats.foundation import model
from flats.foundation.cost import dollars
from flats.foundation.lowered import Lowered, Station
from flats.rules.yard_walls import OTHER, STREET, YardWall

#: What a side of the wall is called on the lot.
WALL = "the low wall"
#: Feet between the points the street's ground is read at.
STREET_STEP_FT = 5.0
#: Feet of a pipe's ground the wall may cut and be clear of it: the drawing's
#: corners are rounded to a tenth of a foot.
PIPE_TOUCH_FT = 0.1


@dataclass(frozen=True)
class WallGround:
    """Where a low wall may stand on one lot, and the rule there."""

    rule: YardWall
    #: The lot less its street yards, less its other yards, and less what no
    #: wall may stand on at all.
    street: Any
    other: Any
    kept: Any
    #: The setbacks and grounds themselves (the cache key).
    key: Any
    #: What a public pipe, a sewer easement or a tower keeps a building off, as
    #: (what it is, the ground) (:meth:`flats.geom.utility_ground.Reading.no_wall`):
    #: a wall dug on it or across it holds the lot YELLOW.
    pipes: Sequence[tuple[str, Any]] = ()


@dataclass(frozen=True)
class Low:
    """One drawn building's lowered floor, for the drawing's checks."""

    low: Lowered
    wall: tuple[Station, ...]
    ground: WallGround | None
    #: The building as drawn, the ground along the street and the slab's top.
    ring: Any = None
    street: Sequence[tuple[float, float, float]] = ()
    slab_z: float = 0.0
    #: The place's street-yard rule does not reach this site: it falls away
    #: from the street.
    below_street: bool = False

    @property
    def held(self) -> list[Station]:
        return [st for st in self.wall if st.held_in > 0]


def lines_of(fr: Any, stations: Sequence[Station], s: Any) -> list[Any]:
    """Each station's line on the ground, from the building to the wall's outer
    face, in the drawing's coordinates."""
    import numpy as np
    import shapely

    if not stations:
        return []
    base = np.asarray(fr.world([st.base[0] for st in stations], [st.base[1] for st in stations],
                               s.length_ft, s.width_ft, s.box_ft))
    out = np.asarray(fr.world([st.out[0] for st in stations], [st.out[1] for st in stations],
                              s.length_ft, s.width_ft, s.box_ft))
    # Its own length on the ground, whatever the frame stretches (as the steps).
    run = np.maximum(np.hypot(*(out - base).T), 1e-9)[:, None]
    out = base + (out - base) * (s.lower_out_ft / run)
    return [shapely.LineString([tuple(a), tuple(b)]) for a, b in zip(base, out, strict=True)]


def landings(
    fr: Any, low: Low, s: Any, *, lot: Any, paving: Sequence[tuple[str, Any, float]], tol_ft: float,
    lot_line: str, yard: str,
) -> list[dict[str, Any]]:
    """Where the wall has no room: one entry a side for each thing it lands on,
    the most it lands by."""
    import shapely

    held = low.held
    lines = lines_of(fr, held, s)
    worst: dict[tuple[str, str], tuple[float, float]] = {}

    def hit(st: Station, kind: str, by: float) -> None:
        if by > worst.get((st.side, kind), (0.0, 0.0))[0]:
            worst[(st.side, kind)] = (by, st.held_in)

    def off(ground: Any, end: Any, line: Any) -> float:
        if ground is None:
            return 0.0
        if ground.is_empty:
            return float(line.length)
        by = float(end.distance(ground))
        return by if by > tol_ft else 0.0

    g = low.ground
    for st, line in zip(held, lines, strict=True):
        end = shapely.Point(line.coords[-1])
        for kind, shape, allowed in paving:
            if shape is None or not line.intersects(shape):
                continue
            into = float(line.intersection(shape).length) - allowed
            if into > tol_ft:
                hit(st, kind, into)
        past = 0.0 if lot is None or lot.is_empty else float(end.distance(lot))
        if past > tol_ft:
            hit(st, lot_line, past)
            continue
        if g is None:
            continue
        by = off(g.kept, end, line)
        if g.rule.read:
            for where, ground in ((STREET, g.street), (OTHER, g.other)):
                if where == STREET and low.below_street:
                    continue
                if not g.rule.allows(where, st.held_in, s.lower_embed_in):
                    by = max(by, off(ground, end, line))
        if by > 0:
            hit(st, yard, by)
    return [{"door": f"{WALL}, {side}", "risers": 0, "run_ft": round(s.lower_out_ft, 2), "hits": kind,
             "by_ft": max(round(by, 2), tol_ft), "wall": True, "held_in": round(h, 1)}
            for (side, kind), (by, h) in sorted(worst.items())]


def strip_of(fr: Any, low: Low, s: Any) -> Any | None:
    """The ground dug for the wall and its landings, as one shape: a drive drawn
    to the street keeps off it as off the steps."""
    import shapely

    lines = lines_of(fr, low.held, s)
    return shapely.union_all([ln.buffer(s.station_ft / 2, cap_style="flat") for ln in lines]) if lines else None


def street_ground(z_of: Callable[[Any], Any] | None, lines: Sequence[tuple[float, float, float, float]]) -> list[
        tuple[float, float, float]]:
    """(x, y, z ft) along the lot's street lines; empty where it is not read."""
    import numpy as np

    pts: list[tuple[float, float]] = []
    for x1, y1, x2, y2 in lines:
        n = max(1, math.ceil(math.hypot(x2 - x1, y2 - y1) / STREET_STEP_FT))
        pts += [(x1 + (x2 - x1) * k / n, y1 + (y2 - y1) * k / n) for k in range(n + 1)]
    if z_of is None or not pts:
        return []
    z = np.asarray(z_of(np.asarray(pts, dtype=float)), dtype=float)
    return [(x, y, float(h)) for (x, y), h in zip(pts, z, strict=True) if not math.isnan(h)]


def facts_of(
    fr: Any, low: Low, r: model.MethodResult, s: Any, *, paving: Sequence[tuple[str, Any, float]],
) -> dict[str, Any]:
    """What the lowered floor is, with its numbers (the lot's flag and record)."""
    import shapely

    got = low.low
    lines = lines_of(fr, low.held, s)
    ends = [shapely.Point(ln.coords[-1]) for ln in lines]
    cars = []
    for kind, shape, _ in paving:
        if shape is None or not ends:
            continue
        near = min(float(p.distance(shape)) for p in ends)
        if near <= s.lower_cars_ft:
            cars.append({"what": kind, "ft": round(near, 1)})
    drain = None
    if low.street:
        x, y, z = min(low.street, key=lambda p: p[2])
        run = float(shapely.Point(x, y).distance(shapely.Polygon(low.ring)))
        above = (low.slab_z - z) * 12.0
        need = s.lower_drain_above_in + s.lower_drain_fall * run * 12.0
        drain = {"slab_above_street_in": round(above, 1), "needs_in": round(need, 1), "uphill": above < need - 1e-6}
    added = [ln for ln in r.cost.lines if ln.name in ADDED]
    ground = low.ground
    rule = ground.rule if ground is not None else None
    out: dict[str, Any] = {
        "lower_in": got.lower_in, "dig_yd3": round(got.dig_yd3, 1), "wall_ft": round(got.wall_ft),
        "wall_max_in": round(got.wall_max_in, 1), "wall_mean_in": round(got.wall_mean_in, 1),
        "doors_up": [{"door": model.up_door_name(d, r.doors), "risers": d.risers, "rise_in": round(d.rise_in, 1),
                      "run_ft": round(d.run_in / 12.0, 2)} for d in got.doors],
        # Over the six-step cap the foundation is not built, and not priced.
        "cost": None if r.over_cap else [dollars(r.cost.low), dollars(r.cost.high)],
        "added_cost": [dollars(sum(ln.low for ln in added)), dollars(sum(ln.high for ln in added))] if added else None,
        "cars_behind": cars, "drain": drain,
        "place": rule.place if rule is not None else None,
        "unread": None if not ends or (rule is not None and rule.read) else (
            rule.why if rule is not None else "the place's rule on walls is not read"),
        "pipes": on_pipes(lines, ground.pipes) if ground is not None else [],
        "say": rule.say if rule is not None and ends else None,
        "cite": list(rule.cite) if rule is not None else [],
    }
    out["words"] = words(out)
    return out


def on_pipes(lines: Sequence[Any], pipes: Sequence[tuple[str, Any]]) -> list[str]:
    """The public pipes, easements and towers whose own ground the wall is dug
    on or across."""
    return list(dict.fromkeys(
        what for what, ground in pipes if any(ln.intersection(ground).length > PIPE_TOUCH_FT for ln in lines)
    ))


#: The cost lines the lowered floor adds (:func:`flats.foundation.cost.lowered_lines`).
ADDED = ("digging hauled away, lower floor", "concrete, low wall", "bars, low wall", "forms, low wall",
         "steps up from the dug ground")


def words(f: Mapping[str, Any]) -> str:
    """The lowered floor in a sentence, for the flag."""
    said = [f"foundation: the floor is set {f['lower_in']:g} in lower into the slope: about {f['dig_yd3']:.0f} cu yd "
            f"dug and hauled away"]
    if f["wall_ft"]:
        said.append(f"a low wall about {f['wall_ft']} ft long holds back up to {f['wall_max_in']:.0f} in of ground "
                    f"({f['wall_mean_in']:.0f} in on average)")
    else:
        said.append("no wall needed")
    ups = f["doors_up"]
    if ups:
        said.append(f"{len(ups)} door{'s' if len(ups) > 1 else ''} with steps up to the ground: "
                    + ", ".join(f"{d['risers']} at {d['door']}" for d in ups))
    for car in f["cars_behind"]:
        said.append(f"the {CARS.get(car['what'], car['what'])} is {car['ft']:g} ft from the wall, so cars load it and "
                    "an engineer sizes it")
    drain = f["drain"]
    if drain is None:
        said.append("the street's ground is not read, so the drain's way out is not checked")
    elif drain["uphill"]:
        at = drain["slab_above_street_in"]
        said.append(f"the slab's top is {abs(at):.0f} in {'above' if at >= 0 else 'below'} the lowest ground at the "
                    f"street and needs {drain['needs_in']:.0f} in above it to drain there, so the drain needs another way out")
    if f["cost"]:
        cost = f"foundation about ${f['cost'][0]:,} to ${f['cost'][1]:,}"
        if f["added_cost"]:
            cost += f", ${f['added_cost'][0]:,} to ${f['added_cost'][1]:,} of it for the lower floor"
        said.append(cost)
    said.append("a permit is assumed; the drain, engineer, permit and crew are not in the cost")
    if f["say"]:
        said.append(str(f["say"]))
    return "; ".join(said)


CARS = {"court": "parking", "lane": "drive lane", "drive": "drive to the street"}


__all__ = ["ADDED", "Low", "WALL", "WallGround", "facts_of", "landings", "lines_of", "street_ground", "strip_of", "words"]
