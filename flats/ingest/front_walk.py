"""The walk from every front door to the street (FOLLOWUPS 562).

Portland's commercial zones ask an on-site walk of everything but houses,
attached houses and duplexes, so of four homes on one lot (PCC 33.130.240.B,
``portland/33.130/33.130.240.txt``):

* it joins "all main entrances on the site" (L28), and where a building has no
  lobby "each tenant's outside entrance is a main entrance" (33.910,
  ``33.910/33.910.030.txt#L575``): the four front doors. A door within 10 ft of
  a public sidewalk may use the sidewalk (L29);
* one front door's walk to the street is no longer than the lesser of 20 ft
  over and 120 percent of the straight line (L12-L17);
* a corner lot's other street has a walk to some door too, unless half the
  wall facing it stands within 10 ft of it (L25-L26);
* it is hard and 3 ft wide for four homes (L31-L32), may cross the drive where
  it is marked (L33), and may lie in the drive where 16 stalls or fewer are
  reached by it and all of it is paved in blocks (L39). Over the drive it takes
  no ground, and the plan is noted for the paving, crossing or not; on the
  stalls it is never laid.

It keeps 5 ft off a lot line shared with a residential zone
(``33.130/33.130.215.txt``: "Areas paved for pedestrian or bicycle use ... may
not extend closer than 5 feet").

The multi-dwelling zones ask the same (33.120.255), but join every front door
only on a site over 10,000 sq ft, and there only the doors more than 20 ft from
the street (``33.120/33.120.255.txt#L28-L29``); the one walk to the street is
owed on any site whose building stands within 40 ft of it (L15-L16). East
Corridor and Gateway ask the commercial zones' rule of every zone in them
(``33.521/33.521.240.txt``, ``33.526.txt#L454-L455``). EX and South Shore ask 6 ft and give no leave to
walk in the drive (33.140.240, ``33.140/33.140.240.txt#L29-L37``): the zones that
hold ``driveway_walkway_ft``.

Outside Portland (FOLLOWUPS 567, :func:`_elsewhere`):

* Beaverton asks one main entrance of a house or of middle housing to be joined
  to one street by a hard way 5 ft wide, "including a driveway"
  (``washington/beaverton/60.55/60.55.25.txt#L45-L50``): any front door, any
  length, over the drive or not, and no note for it. Its commercial, mixed-use
  and multi-dwelling zones ask more (60.05.20.7.A: 10 ft along the wall with
  the entrances; 60.55.25.10.B: every entrance joined): **not measured**, so
  nothing there is GREEN.
* Wilsonville joins every main entrance to the parking and the street, 5 ft
  wide and off the drive (4.154, ``clackamas/wilsonville/4/4.154.txt#L8-L17``).
* Clackamas County asks Section 1005's walks of four homes in every zone but
  the nine of Table 1001-1's middle housing rows: not measured there either.

Laid on the plan as drawn. The walk starts at the foot of each door's precast
steps, where the foundation check stands them (:func:`flats.ingest.
foundation_cap.steps_of`), or on a level door's own landing, and runs over the
lot's open ground clear of the building, of every door's steps and of the
stalls. The sidewalk is read at the street lot line.

:func:`checked` is one of the screen's last looks: a GREEN plan whose walk has
no room is all of the screen once more with the plan stood where it has
(:func:`placed`), then once more with the walk's width kept past the steps
(:func:`room_for`, the room the steps themselves are kept by), and YELLOW where
no such place is found. Never RED: the
steps may be turned to the side, or a kept tree lengthen the walk.
"""

from __future__ import annotations

import contextlib
import contextvars
import dataclasses
import heapq
import math
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any

import numpy as np
import shapely
import shapely.ops

from flats.designs.model import StairRoom
from flats.geom.edges import EdgeClass
from flats.ingest import held_plan
from flats.ingest.plan_hold import held, noted

LAYER = "or/multnomah/portland"
#: The zones of chapters 33.130, 33.120 and 33.140 with this rule.
COMMERCIAL = frozenset({"CR", "CM1", "CM2", "CM3", "CE", "CX"})
MULTI = frozenset({"RM1", "RM2", "RM3", "RM4", "RX", "RMP"})
EMPLOYMENT = frozenset({"EG1", "EG2", "EX"})
#: "an RF through RM4 or RMP zone": no walk within 5 ft of its line.
HOMES = frozenset({"RF", "R20", "R10", "R7", "R5", "R2.5", "RM1", "RM2", "RM3", "RM4", "RMP"})
WALK_FT = 3.0
OFF_HOMES_FT = 5.0
#: A door this near the public sidewalk needs no walk but the one to it.
SIDEWALK_FT = 10.0
#: The multi-dwelling zones' own three figures.
SITE_SQFT = 10_000.0
FAR_DOOR_FT = 20.0
NEAR_STREET_FT = 40.0
EXTRA_FT = 20.0
RATIO = 1.2
#: Drawings are kept to a tenth of a foot, and the steps to a hundredth.
TOL_FT = 0.1
#: A row on the code's own 10 ft line is drawn a tenth or so inside it.
NEAR_TOL_FT = 0.15
#: Street lines meeting at less than this turn are one street.
ONE_STREET_DEG = 45.0
JOG_FT = 10.0
BOW_FT = 1.0
#: Half the tenth the drawing is kept to.
SNAP_FT = 0.06
#: The doors stand on the built wall, an eighth of a foot inside the 25 ft the
#: plan draws: a level door's walk opens at the drawn one.
WALL_FT = 0.13
FLAG = "FRONT-DOOR-WALK"
NOTE = "FRONT-WALK-IN-DRIVE"
BEAVERTON = "or/washington/beaverton"
WILSONVILLE = "or/clackamas/wilsonville"
CLACKAMAS = "or/clackamas/_unincorporated"
#: Beaverton's zones whose four homes on one lot are middle housing
#: (``bdc.90.definitions.txt#L781-L790``), and those where row houses are.
BVT_HOMES = frozenset({"RMA", "RMB", "RMC", "CM-RM"})
BVT_ROWS = BVT_HOMES | {"MR", "CM-MR"}
#: Table 1001-1's middle housing rows leave Section 1005 blank in these.
CLACK_HOMES = frozenset({"R5", "R7", "R8.5", "R10", "R15", "R20", "R30", "VR45", "VR57"})
CITES = {
    "commercial": "or/multnomah/portland/33.130/33.130.240.txt#L10-L39",
    "multi": "or/multnomah/portland/33.120/33.120.255.txt#L12-L43",
    "employment": "or/multnomah/portland/33.140/33.140.240.txt#L9-L37",
    "beaverton homes": "or/washington/beaverton/60.55/60.55.25.txt#L45-L50",
    "beaverton": "or/washington/beaverton/60.05/60.05.20.txt#L119-L128; or/washington/beaverton/60.55/60.55.25.txt#L55-L66",
    "wilsonville": "or/clackamas/wilsonville/4/4.154.txt#L8-L17",
    "clackamas": "or/clackamas/_unincorporated/1005/1005.02.txt#L11-L36; or/clackamas/_unincorporated/1001/1001.03.txt#L64-L90",
}
#: The fact kept with the foundation's.
KEY = "front_walk"
#: Placements whose steps are read, at most, in one search.
KEEP_MAX = 40


@dataclasses.dataclass(frozen=True, slots=True)
class Rule:
    """What one lot's chapter asks."""

    kind: str
    wide_ft: float
    #: Every front door farther than ``near_ft`` is joined to the others.
    joined: bool
    near_ft: float
    in_drive: bool
    off_homes: bool
    #: One front door to one street is all, by any way, however long.
    one: bool = False
    #: The joined doors reach the parking too.
    parking: bool = False
    #: The code asks a walk nobody measures here: never GREEN.
    unread: bool = False

    @property
    def cite(self) -> str:
        return CITES[self.kind]


def rule_of(lot: Any, rules: Any, design: Any) -> Rule | None:
    """The walk the plan owes; None where the text asks none."""
    from flats.designs.model import Plat
    from flats.score.paper import townhouse_only

    zone = str(lot.zone)
    if lot.edges is None or lot.lot_geom is None:
        return None
    if lot.layer_id != LAYER:
        return _elsewhere(str(lot.layer_id), zone, getattr(design, "plat", None) is Plat.unit_lots or townhouse_only(rules))
    district = str(getattr(lot, "plan_parking", "") or "") in ("EC", "GA")
    if zone not in COMMERCIAL | MULTI | EMPLOYMENT and not district:
        return None
    if getattr(design, "plat", None) is Plat.unit_lots or townhouse_only(rules):
        return None  # attached houses
    wide = rules.get("driveway_walkway_ft")
    if zone in EMPLOYMENT or wide is not None:
        return Rule("employment", max(6.0, float(wide or 0.0)), True, SIDEWALK_FT, False, zone in COMMERCIAL)
    if zone in COMMERCIAL or district:
        return Rule("commercial", WALK_FT, True, SIDEWALK_FT, True, zone in COMMERCIAL)
    return Rule("multi", WALK_FT, lot.lot_geom.area > SITE_SQFT, FAR_DOOR_FT, True, False)


def _elsewhere(layer: str, zone: str, rows: bool) -> Rule | None:
    """The walk another place asks (module docstring); ``rows`` for a plan of
    attached houses, each on its own lot."""
    if layer == BEAVERTON:
        if zone in (BVT_ROWS if rows else BVT_HOMES):
            return Rule("beaverton homes", 5.0, False, 0.0, True, False, one=True)
        return Rule("beaverton", 10.0, True, 0.0, False, False, unread=True)
    if layer == WILSONVILLE:
        return Rule("wilsonville", 5.0, True, 0.0, False, False, parking=True)
    if layer == CLACKAMAS and zone not in CLACK_HOMES:
        return Rule("clackamas", 5.0, True, 0.0, False, False, unread=True)
    return None


def asked(s: Any) -> bool:
    """Whether the doors' steps of ``s``'s plan are kept for the walk."""
    lot = getattr(s, "screened_on", None) or getattr(s, "lot", None)
    if getattr(lot, "layer_id", None) not in (LAYER, BEAVERTON, WILSONVILLE):
        return False
    rule = rule_of(lot, s.rules, s.design)
    return rule is not None and not rule.unread


# --- the walk on one plan -----------------------------------------------------------


Line = tuple[float, float, float, float]


@dataclasses.dataclass(frozen=True, slots=True)
class Door:
    name: str
    at: tuple[float, float]
    out: tuple[float, float]
    #: How far out the middle of the walk is, straight off the steps.
    first_ft: float
    #: Every place the middle of the walk may start, and how far from the door.
    starts: tuple[tuple[tuple[float, float], float], ...]
    front: bool


def doors_of(steps: Sequence[Mapping[str, Any]], wide_ft: float) -> list[Door]:
    got = []
    # A door on dug ground has its steps up out of it: the walk opens past those.
    dug = {u["door"] for u in steps if u.get("up")}
    for u in steps:
        if u["door"] in dug and not u.get("up"):
            continue
        (ax, ay), (bx, by), (cx, cy), (dx, dy) = u["ring"]
        at = ((ax + bx) / 2, (ay + by) / 2)
        foot = ((cx + dx) / 2, (cy + dy) / 2)
        run = max(math.dist(at, foot), 1e-9)
        out = ((foot[0] - at[0]) / run, (foot[1] - at[1]) / run)
        first = (run if u["risers"] else WALL_FT) + wide_ft / 2
        starts = [((at[0] + out[0] * first, at[1] + out[1] * first), first)]
        if u["risers"] == 1 and not u.get("up"):
            # One step high all round: stepped off to either side too.
            over = math.dist((ax, ay), (bx, by)) / 2 + wide_ft / 2
            ahead = max(run / 2, wide_ft / 2)
            starts += [((at[0] + out[0] * ahead - out[1] * k, at[1] + out[1] * ahead + out[0] * k),
                        math.hypot(ahead, over)) for k in (-over, over)]
        got.append(Door(str(u["door"]), at, out, first, tuple(starts), not str(u["door"]).startswith("back")))
    return got


def streets_of(lines: Sequence[Line]) -> list[list[Line]]:
    """The lot's streets, each the run of its lines that turn little. A jog
    shorter than :data:`JOG_FT` belongs to the street it breaks."""
    out: list[list[Line]] = []
    for line in sorted(lines, key=lambda x: -math.dist(x[:2], x[2:])):
        x1, y1, x2, y2 = line
        here = shapely.LineString([(x1, y1), (x2, y2)])
        best: tuple[bool, float, int] | None = None
        for i, group in enumerate(out):
            for a, b, c, d in group:
                gap = here.distance(shapely.LineString([(a, b), (c, d)]))
                turn = abs(math.degrees(math.atan2(
                    (c - a) * (y2 - y1) - (d - b) * (x2 - x1), (c - a) * (x2 - x1) + (d - b) * (y2 - y1))))
                turned = min(turn, 180.0 - turn) > ONE_STREET_DEG
                if gap <= JOG_FT and (not turned or here.length < JOG_FT) and (
                    best is None or (turned, gap) < best[:2]
                ):
                    best = (turned, gap, i)
        if best is None:
            out.append([line])
        else:
            out[best[2]].append(line)
    return out


def _poly(ring: Any) -> Any:
    if not ring or len(ring) < 4:
        return shapely.Polygon()
    p = shapely.Polygon([(float(x), float(y)) for x, y, *_ in ring])
    return p if p.is_valid else shapely.make_valid(p)


def _parts(g: Any) -> list[Any]:
    return [p for p in shapely.get_parts(g) if p.geom_type == "Polygon" and p.area > 1e-6]


def _into(parts: Sequence[Any], at: tuple[float, float]) -> tuple[int, tuple[float, float]] | None:
    """The part ``at`` stands in, and where: a hair outside one is in it, the
    drawing being kept to a tenth of a foot."""
    p = shapely.Point(at)
    near = [(part.distance(p), i) for i, part in enumerate(parts)]
    if not near or min(near)[0] > SNAP_FT:
        return None
    gap, i = min(near)
    if gap <= 0:
        return i, at
    q = shapely.ops.nearest_points(parts[i], p)[0]
    return i, (float(q.x), float(q.y))


def _way_ft(ground: Any, start: tuple[float, float], ends: Any) -> float:
    """The shortest way over ``ground`` from ``start`` to the lines ``ends``;
    infinite where there is none."""
    pts = [start]
    for ring in (ground.exterior, *ground.interiors):
        pts += [(float(x), float(y)) for x, y in ring.simplify(0.02).coords[:-1]]
    cand = []
    for line in shapely.get_parts(ends):
        cand += [(float(x), float(y)) for x, y in line.coords]
        for p in pts:
            q = line.interpolate(line.project(shapely.Point(p)))
            cand.append((float(q.x), float(q.y)))
    first = len(pts)
    pts += list(dict.fromkeys(cand))
    at = np.asarray(pts)
    grown = ground.buffer(0.03)
    shapely.prepare(grown)
    best = np.full(len(pts), np.inf)
    best[0] = 0.0
    queue, done = [(0.0, 0)], set()
    while queue:
        d, i = heapq.heappop(queue)
        if i in done:
            continue
        done.add(i)
        if i >= first:
            return d
        legs = np.hypot(*(at - at[i]).T)
        go = np.nonzero(d + legs < best - 1e-9)[0]
        if not len(go):
            continue
        seen = shapely.covers(grown, shapely.linestrings(np.stack([np.broadcast_to(at[i], (len(go), 2)), at[go]], 1)))
        for j in go[seen]:
            best[j] = d + legs[j]
            heapq.heappush(queue, (float(best[j]), int(j)))
    return math.inf


def _straight_ft(d: Door, streets: Any) -> float | None:
    """How far the street line is straight out of the door; None where it is
    not ahead."""
    far = (d.at[0] + d.out[0] * (d.first_ft + 1.0), d.at[1] + d.out[1] * (d.first_ft + 1.0))
    hit = shapely.LineString([d.at, far]).intersection(streets)
    return None if hit.is_empty else float(hit.distance(shapely.Point(d.at)))


def _faces_near(building: Any, street: Any, near_ft: float) -> bool:
    """Whether half of a wall facing ``street`` stands within ``near_ft``."""
    ring = shapely.geometry.polygon.orient(building, 1.0).exterior.coords
    for (x1, y1), (x2, y2) in zip(ring[:-1], ring[1:], strict=True):
        size = math.hypot(x2 - x1, y2 - y1)
        if size < 1.0:
            continue
        mid = shapely.Point((x1 + x2) / 2, (y1 + y2) / 2)
        q = street.interpolate(street.project(mid)) if street.geom_type == "LineString" else (
            shapely.ops.nearest_points(mid, street)[1])
        far = mid.distance(q)
        ahead = ((q.x - mid.x) * (y2 - y1) - (q.y - mid.y) * (x2 - x1)) / size
        if far > 1e-6 and ahead < math.cos(math.radians(45)) * far:
            continue
        n = max(8, math.ceil(size))
        at = [shapely.Point(x1 + (x2 - x1) * k / n, y1 + (y2 - y1) * k / n) for k in range(n + 1)]
        if sum(p.distance(street) <= near_ft for p in at) >= (n + 1) / 2:
            return True
    return False


def walk(
    rule: Rule,
    lot: Any,
    drawing: Mapping[str, Any],
    steps: Sequence[Mapping[str, Any]],
    street_lines: Sequence[Line],
    homes_lines: Sequence[Line] = (),
    standoff_ft: float = 0.0,
) -> dict[str, Any]:
    """The walk on one drawn plan: ``ok``, the plain ``words`` of what has no
    room, and ``in_drive`` where it is only had in the drive. The drawn court
    opens with ``standoff_ft`` of clear ground off the wall
    (:func:`flats.ingest.foundation_cap.standoff_of`), which is no stall."""
    building = _poly(drawing.get("building"))
    rings = [_poly(u["ring"]) for u in steps if u.get("risers")]
    court = _poly(drawing.get("court"))
    if standoff_ft > 0:
        court = court.difference(building.buffer(standoff_ft, join_style="mitre"))
    solid = [building.buffer(0.01), *rings, court]
    paved = shapely.union_all([_poly(drawing.get(k)) for k in ("lane", "drive")])
    outside = shapely.union_all(
        [shapely.LineString([(a, b), (c, d)]).buffer(rule.wide_ft + 1.0) for a, b, c, d in street_lines]
    ).difference(lot).buffer(0.05)
    if rule.off_homes and homes_lines:
        off = shapely.union_all([shapely.LineString([(a, b), (c, d)]).buffer(OFF_HOMES_FT) for a, b, c, d in homes_lines])
        solid.append(off.intersection(lot))
    doors = doors_of(steps, rule.wide_ft)
    if not any(d.front for d in doors) or not street_lines:
        return {"ok": False, "words": "no front door or street line is read on the plan"}
    stalls = _poly(drawing.get("court"))
    first = _walk_on(rule, lot, lot.difference(shapely.union_all([*solid, paved])), outside, building, doors, street_lines, stalls, standoff_ft)
    if first is None:
        return {"ok": True}
    if rule.in_drive and not paved.is_empty:
        second = _walk_on(rule, lot, lot.difference(shapely.union_all(solid)), outside, building, doors, street_lines, stalls, standoff_ft)
        if second is None:
            return {"ok": True, "in_drive": True, "words": first}
        first = second
    return {"ok": False, "words": first}


def _walk_on(
    rule: Rule, lot: Any, ground: Any, outside: Any, building: Any, doors: Sequence[Door], street_lines: Sequence[Line],
    stalls: Any, standoff_ft: float,
) -> str | None:
    """What the walk has no room for on ``ground``, in plain words; None
    where it has all."""
    half = rule.wide_ft / 2 - TOL_FT / 2
    own = _parts(ground.buffer(-half, quad_segs=4))
    out = _parts(shapely.union_all([ground, outside]).buffer(-half, quad_segs=4))
    streets = [
        shapely.line_merge(shapely.MultiLineString([[(a, b), (c, d)] for a, b, c, d in g]))
        for g in streets_of(street_lines)
    ]
    every = shapely.union_all(streets)
    front = [d for d in doors if d.front]
    # The traced lines are chords: where the lot's own edge bows in, it is the
    # nearer.
    edge = shapely.boundary(lot).intersection(every.buffer(BOW_FT))
    away = {d.name: min(g.distance(shapely.Point(d.at)) for g in (every, edge) if not g.is_empty) for d in front}
    ends = [_lines(every.intersection(p.buffer(1e-6))) for p in out]

    # A door whose steps end at the street line, or past it, is there already.
    at_line = {d.name: ft for d in front if (ft := _straight_ft(d, every)) is not None and ft <= d.first_ft}

    def ways(d: Door) -> list[tuple[int, tuple[float, float], float]]:
        """The door's starts with a way to the street."""
        got = [(*on, ft) for at, ft in d.starts if (on := _into(out, at)) is not None]
        return [(i, at, ft) for i, at, ft in got if not ends[i].is_empty]

    if rule.one:
        if at_line or any(ways(d) for d in front):
            return None
        return f"no front door has a clear way {rule.wide_ft:g} ft wide from its steps to the street"

    # One front door's walk to the street, no longer than the code's limit.
    within = building.distance(every) <= NEAR_STREET_FT
    if within or rule.joined:
        short = math.inf
        for d in sorted(front, key=lambda d: -away[d.name]):
            if d.name in at_line:
                short = min(short, at_line[d.name] - min(away[d.name] + EXTRA_FT, RATIO * away[d.name]))
                if short <= TOL_FT:
                    break
                continue
            got = ways(d)
            if got and not within:
                short = 0.0
                break
            most = min(away[d.name] + EXTRA_FT, RATIO * away[d.name])
            for i, at, ft in got:
                short = min(short, ft + _way_ft(out[i], at, ends[i]) - most)
                if short <= TOL_FT:
                    break
            if short <= TOL_FT:
                break
        if short > TOL_FT:
            return (
                f"no front door has a clear walk {rule.wide_ft:g} ft wide from its steps to the street"
                if math.isinf(short) else
                f"the shortest walk from a front door to the street is {short:.1f} ft longer than the code allows"
            )
    # A corner's other street, to any door.
    if len(streets) > 1:
        close = min(streets, key=lambda st: min(st.distance(shapely.Point(d.at)) for d in front))
        for st in streets:
            if st is close or _faces_near(building, st, SIDEWALK_FT + NEAR_TOL_FT):
                continue
            # Out over that street's own line: round the corner on the first
            # street's sidewalk is no walk of the lot's.
            over = st.buffer(rule.wide_ft + 1.0, cap_style="flat").difference(lot).buffer(0.05)
            to = [p for p in _parts(shapely.union_all([ground, over]).buffer(-half, quad_segs=4)) if p.intersects(st)]
            if not any(_into(to, at) is not None for d in doors for at, _ in d.starts):
                return f"no door has a clear walk {rule.wide_ft:g} ft wide to the lot's other street"
    if not rule.joined:
        return None
    # Every front door not at the sidewalk, joined to the others and out.
    far = [d for d in front if away[d.name] > rule.near_ft + NEAR_TOL_FT]
    if rule.near_ft == SIDEWALK_FT:
        for d in front:
            if away[d.name] <= rule.near_ft + NEAR_TOL_FT and d.name not in at_line and not ways(d):
                return f"{d.name} has no clear walk {rule.wide_ft:g} ft wide to the sidewalk"
    at_part = {d.name: {on[0] for at, _ in d.starts if (on := _into(own, at)) is not None} for d in far}
    for name, parts in at_part.items():
        if not parts:
            return f"no clear ground {rule.wide_ft:g} ft wide past the steps of {name}"
    if far and not set.intersection(*at_part.values()):
        return f"no clear walk {rule.wide_ft:g} ft wide joins the front doors to one another"
    if far and not any(ways(d) for d in far):
        return f"the walk joining the front doors has no way {rule.wide_ft:g} ft wide to the street"
    if rule.parking and far and not stalls.is_empty:
        reach = half + max(standoff_ft, 0.0) + NEAR_TOL_FT
        if not any(own[i].distance(stalls) <= reach for i in set.intersection(*at_part.values())):
            return f"the walk joining the front doors has no way {rule.wide_ft:g} ft wide to the parking"
    return None


def _lines(g: Any) -> Any:
    return shapely.union_all([p for p in shapely.get_parts(g) if p.geom_type == "LineString" and p.length > 1e-3])


# --- on a screened lot ----------------------------------------------------------------


def _street_lines(lot: Any) -> list[Line]:
    return [(e.x1, e.y1, e.x2, e.y2) for e in lot.edges.edges
            if e.cls in (EdgeClass.front, EdgeClass.street_side) and not e.alley]


def homes_lines(lot: Any) -> list[Line]:
    """The lot lines shared with a home zone, or one nobody read."""
    edges = lot.edges.edges
    across: Sequence[Any] = lot.neighbour_lines if len(lot.neighbour_lines) == len(edges) else [None] * len(edges)
    out = []
    for e, n in zip(edges, across, strict=True):
        if e.alley or e.cls in (EdgeClass.front, EdgeClass.street_side):
            continue
        if n is None or n.unresolved or not n.zones or any(
            juris != lot.jurisdiction or code in HOMES for juris, code in n.zones
        ):
            out.append((e.x1, e.y1, e.x2, e.y2))
    return out


def read(s: Any, facts: Mapping[str, Any] | None, drawing: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The walk on ``s``'s plan as ``drawing`` shows it, its steps where the
    foundation's ``facts`` stand them; None where none is owed."""
    from flats.ingest.foundation_cap import STEPS

    lot = getattr(s, "screened_on", None) or s.lot
    rule = rule_of(lot, s.rules, s.design)
    if rule is None:
        return None
    if rule.unread:
        return {"ok": False, "words": "the walk this zone asks from the front doors is not measured", "cite": rule.cite}
    steps = (facts or {}).get(STEPS)
    if not steps or not (drawing or {}).get("building"):
        return {"ok": False, "words": "the doors' steps are not measured", "cite": rule.cite}
    shape = lot.lot_geom if lot.lot_geom.is_valid else shapely.make_valid(lot.lot_geom)
    off = float(((facts or {}).get("stair_room") or {}).get("standoff_ft") or 0.0)
    return {**walk(rule, shape, drawing or {}, steps, _street_lines(lot), homes_lines(lot), off), "cite": rule.cite}


def room_for(s: Any, drawing: Mapping[str, Any] | None) -> StairRoom | None:
    """The room to keep past the steps of ``s``'s front doors for the walk to
    run in, on whatever they look at: the court, the drive or the lot line
    (:class:`flats.designs.model.StairRoom`). None where none is short."""
    from flats.ingest.foundation_cap import STEPS

    lot = getattr(s, "screened_on", None) or s.lot
    rule = rule_of(lot, s.rules, s.design)
    steps = (s.foundation or {}).get(STEPS)
    if rule is None or rule.unread or not steps or not (drawing or {}).get("building"):
        return None
    doors = [d for d in doors_of(steps, rule.wide_ft) if d.front and "street end" not in d.name]
    if not doors:
        return None
    want = max(d.first_ft for d in doors) + rule.wide_ft / 2
    lot_line = shapely.boundary(lot.lot_geom)
    homes = shapely.MultiLineString([[(a, b), (c, d)] for a, b, c, d in homes_lines(lot)]) if rule.off_homes else None
    standoff = float((s.foundation.get("stair_room") or {}).get("standoff_ft") or 0.0)
    beside = bool(getattr(s.fit, "beside", False))
    keep: dict[str, float] = {}
    for name, shape, ft in (
        ("flank_ft" if beside else "court_ft", _poly((drawing or {}).get("court")), want - (standoff if beside else 0.0)),
        ("flank_ft", _poly((drawing or {}).get("lane")), want),
        ("lot_ft", lot_line, want),
        ("lot_ft", homes, want + OFF_HOMES_FT),
    ):
        if shape is None or shape.is_empty or ft <= 0:
            continue
        reach = ft + (standoff if name == "flank_ft" and beside else 0.0) - TOL_FT
        if any(shapely.LineString([d.at, (d.at[0] + d.out[0] * reach, d.at[1] + d.out[1] * reach)]).intersects(shape)
               for d in doors):
            keep[name] = max(keep.get(name, 0.0), ft)
    cur = getattr(s.design, "stairs", None) or StairRoom()
    more = {k: round(v, 2) for k, v in keep.items() if v > getattr(cur, k) + TOL_FT}
    return cur.model_copy(update={**more, "passes": 0, "spot": (), "spot_any_angle": False}) if more else None


#: On only inside the second screen of a plan whose walk has no room.
_SEARCH: contextvars.ContextVar[bool] = contextvars.ContextVar("front_walk_search", default=False)


@contextlib.contextmanager
def search() -> Iterator[None]:
    token = _SEARCH.set(True)
    try:
        yield
    finally:
        _SEARCH.reset(token)


def placed(
    s: Any, lot: Any, fitter: Any, terrain: Any, *, rules: Any, policy: Any, relief: Any, step_deg: float, roads: Any,
) -> Any:
    """Inside :func:`search` only: ``s``, or its plan stood at the nearest
    placement the fit lists whose doors read clear and whose walk has room.
    Colours nothing."""
    from flats.ingest import foundation_cap as fc
    from flats.ingest import quadfit as q
    from flats.ingest.wall_openings import stood_elsewhere

    if not _SEARCH.get() or fitter is None or terrain is None or s.facts is None or not s.drawing:
        return s
    if rule_of(lot, s.rules, s.design) is None or (fc._red(s.screening) and fc._red(s.signed)):
        return s
    inputs = q.cap_inputs(dataclasses.replace(s, screened_on=lot))

    def keep(at: Any, drawn: Mapping[str, Any]) -> bool:
        stood = dataclasses.replace(at, fit=s.fit, drawing=drawn, screened_on=lot)
        facts = fc.facts_of(stood, terrain=terrain, **{**inputs, **q.drive_inputs(stood)})
        got = read(stood, facts, drawn)
        return fc.clear_of(facts) and (got is None or bool(got["ok"]))

    if keep(s, s.drawing):
        return s
    moved = stood_elsewhere(
        s, lot, fitter, terrain, keep, rules=rules, policy=policy, relief=relief, step_deg=step_deg, roads=roads,
        keep_max=KEEP_MAX,
    )
    return s if moved is None else dataclasses.replace(moved, slid=True)


def checked(
    lot: Any,
    designs: Sequence[Any],
    got: Sequence[Any],
    *,
    again: Callable[[Any, Any], Any | None],
    shown: Callable[[Any], Any],
    terrain: Any,
) -> list[Any]:
    """``got``, the lot's finished answers, each GREEN with a walk from every
    front door or stood where it has one, or held (module docstring). A screen
    given no elevation at all asks nothing, as the foundation's check does
    (:func:`flats.ingest.foundation_cap.checked`); given one, steps nobody
    measured are held."""
    if terrain is None:
        return list(got)

    def look(s: Any) -> dict[str, Any] | None:
        return read(s, s.foundation, shown(s.drawing))

    def one(s: Any) -> Any:
        if held_plan.rank(s) != held_plan.GREEN or (at := look(s)) is None:
            return s
        rule = rule_of(getattr(s, "screened_on", None) or s.lot, s.rules, s.design)
        if not at["ok"] and not _SEARCH.get() and not (rule is not None and rule.unread):
            design = next((d for d in designs if d.key == s.design.key), s.design)
            room = room_for(s, shown(s.drawing))
            for ask in (design, *(() if room is None else (design.reserving(room),))):
                with search():
                    found = again(lot, ask)
                if found is not None and held_plan.rank(found) == held_plan.GREEN and (look(found) or at)["ok"]:
                    return found
        s = dataclasses.replace(s, foundation={**(s.foundation or {}), KEY: at})
        from flats.score.screen import CLOSER_LOOK_FRONT_WALK, FRONT_WALK_IN_DRIVE

        if at.get("in_drive") and not (rule is not None and rule.one):
            return noted(s, NOTE, FRONT_WALK_IN_DRIVE, f"off the drive, {at['words']} ({at['cite']})")
        if at["ok"]:
            return s
        return held(s, FLAG, CLOSER_LOOK_FRONT_WALK, f"{at['words']} ({at['cite']})")

    return [one(s) for s in got]


__all__ = ["FLAG", "KEY", "Rule", "asked", "checked", "doors_of", "placed", "read", "room_for", "rule_of", "search", "walk"]
