"""The parking court stood behind the building from every street, in the
Gateway and East Corridor plan districts (FOLLOWUPS 312).

Both districts bar parking between the building and any street (PCC
33.526.340.C.1, ``or/multnomah/portland/33.526.txt#L714-L723``;
33.521.290.C.1, ``33.521.txt#L302-L312``), and Steph reads a court or lane
BESIDE the building as between it and that street (rulings.yaml
``2026-12-05-gateway-side-drive-is-between``,
``2026-12-06-east-corridor-hollywood-same-as-gateway``). On a corner lot the
usual plan -- the court straight behind the building, fed off the side street
-- therefore always stands beside the building from that side street, and the
lot is held YELLOW (MEASURE-PDX-PLAN-PARKING): another placement may clear it.

This is that placement, looked for. The court stands past the building's far
face from EVERY street: past its back from one and past its end from the
other. Its way in is

* **the straight driveway East Corridor allows** between a building and a
  street (33.521.290.C.3.b, ``33.521.txt#L332-L336``): a drive off the
  court's end, straight along its aisle, to the street the city sends the
  drive to, proven by :func:`flats.ingest.side_drive.proved` (its width, the
  lot's own ground, the corner kept clear, the court's street yard, the
  city's driveway spacing);
* **the alley**, in either district: the row against the rear alley it backs
  into, no drive crossing any yard to a street.

Gateway allows a driveway between only to parking INSIDE the building
(33.526.340.C.1.c, ``33.526.txt#L720-L723``), which the pod has none of, so a
Gateway lot without an alley finds nothing here. The exceptions for a Local
Service Transit Street (C.1.a and b, both districts) are not taken: no layer
the screen holds names one.

**When it runs.** Only on an answer the six-step cap has been worked on that
is YELLOW on this hold (its doors' spot aside, which moves with the plan):
:func:`placed`, the pattern of :mod:`flats.ingest.passing_plan`. The lot is
screened again, the whole way, with the search on (:func:`behind_pass`);
inside it :func:`checked` stands the plan at the first placement that

* clears the plan district's own reading (:func:`flats.geom.
  pdx_plan_parking.misses`, the same call the hold is made by);
* leaves the outdoor area, the landscaping and the paving cap their share on
  the plan AS DRAWN, the long drive with it (:func:`ground_left`,
  :func:`outdoor_square_ft`): the first plan was measured with a short drive;
* turns its doors no worse to the street, keeps the court out of the yards
  parking may not stand in, and reads clear at every door;

and is then screened like any other spot (:func:`flats.ingest.wall_openings.
restood`). Every later check runs on it. The answer is taken only where the
map's reading is GREEN with nothing failed, nothing asked that the first did
not ask, and the steps have room (:func:`passes`); otherwise the first answer
stands as it came. "If any layout passes every check, show green with that
layout" (Steph, rulings.yaml ``2026-11-03-green-plan-beats-yellow-preferred``).
Where a street the drive could take has no class read, the lot keeps its
YELLOW (:func:`flats.ingest.side_drive.rank_unread`).

An East Corridor lot with ONE street is RED on this, not YELLOW, and has its
own way in, a straight driveway past the building's side:
:mod:`flats.ingest.pdx_lane_past` (FOLLOWUPS 383), asked in the same second
screen (:attr:`BehindPass.one_street`).
"""

from __future__ import annotations

import contextlib
import contextvars
import dataclasses
import math
from collections.abc import Callable, Iterator, Sequence
from typing import Any

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import MultiLineString, Polygon

from flats.geom import pdx_plan_parking as districts
from flats.geom.edges import EdgeClass
from flats.ingest import foundation_cap as fc
from flats.ingest import passing_plan, pdx_lane_past, side_drive

Line = tuple[float, float, float, float]

#: The hold this answers (:data:`flats.ingest.quadfit.PLAN_PARKING`'s code).
FLAG = "MEASURE-PDX-PLAN-PARKING"
#: The reason the hold is made with.
REASON = "FACT_UNOBSERVED"
#: The row facts' key, in ``foundation_cap``.
KEY = "pdx_behind"
RULING = passing_plan.RULING

#: Steps the building is slid in, feet, and the most places tried along each
#: frame before the steps are widened (a lot of an acre or more).
STEP_FT = 4.0
PLACES_MAX = 900
#: How far off the building's back the court may stand, feet past the
#: standoff its own depth already holds; a row backing into an alley stands
#: against it instead.
BACK_FT = (0.0, 2.0, 4.0, 8.0, 12.0, 18.0, 24.0, 32.0, 40.0)
#: How far past the building's end, feet; less than nothing is the sliver the
#: screen ignores everywhere (:data:`flats.geom.pdx_plan_parking.SIDE_SLIVER_FT`).
END_FT = (-2.0, 0.0, 4.0, 8.0, 12.0, 18.0, 24.0, 32.0, 40.0)
#: Placements looked at, whose way in is asked, whose doors are read, and that
#: are screened whole, at most, per screen of a lot.
PLACED_MAX = 1600
DRIVES_MAX = 400
DOORS_MAX = 24
SCREENED_MAX = 6
#: Grids and drawn rings are rounded to a tenth of a foot.
TOL_FT = 0.1
#: How far inside the buildable ground's edge a court against an alley stands.
EDGE_FT = 0.2


@dataclasses.dataclass
class BehindPass:
    """One search: the rings of the plans it stood, and the drive each has
    (None: read off the drawing); ``one_street`` where it is
    :mod:`flats.ingest.pdx_lane_past`'s."""

    stood: dict[Any, tuple[Any, ...] | None] = dataclasses.field(default_factory=dict)
    one_street: bool = False


@dataclasses.dataclass(frozen=True)
class Place:
    """One placement: the two rectangles ``(x0, y0, x1, y1)`` in a frame
    turned ``turn`` degrees, and the way the car turns in the court."""

    rank: float
    turn: float
    building: tuple[float, float, float, float]
    court: tuple[float, float, float, float]
    fix: Any

    def shapes(self) -> tuple[Any, Any]:
        """The building and the court, on the ground."""
        return tuple(  # type: ignore[return-value]
            affinity.rotate(shapely.box(*b), self.turn, origin=(0.0, 0.0)) for b in (self.building, self.court)
        )


_PASS: contextvars.ContextVar[BehindPass | None] = contextvars.ContextVar("pdx_behind", default=None)


@contextlib.contextmanager
def behind_pass(one_street: bool = False) -> Iterator[BehindPass]:
    """Screen with :func:`checked` switched on."""
    got = BehindPass(one_street=one_street)
    token = _PASS.set(got)
    try:
        yield got
    finally:
        _PASS.reset(token)


def access(rules: Any, measured: Any) -> Any:
    """The reading of ``corner_access_street`` the lot is screened with:
    ``measured`` (:func:`flats.geom.street_class.measured_access`), but inside
    the search the code's own ``rules``. ``measured`` reads a corner whose
    front is the lower-classed street as fed by a lane down the building's
    flank; here the court is fed off its end by a drive to whichever street is
    the lowest-classed (:func:`flats.ingest.side_drive.named_lines` reads the
    front's lines, its yard's paving cap asked), and no lane is drawn."""
    return measured if _PASS.get() is None else rules


def _key(drawn: Any) -> Any:
    def ring(name: str) -> Any:
        return tuple(tuple(p) for p in (drawn or {}).get(name) or ())

    return ring("building"), ring("court")


def drives_of(drawn: Any) -> tuple[Any, ...] | None:
    """The drive runs of a plan this search stood -- the one drive proven for
    it, or none for a row backing into its alley -- in place of every run the
    court's whole band could take; None for any other plan, or outside the
    search."""
    searched = _PASS.get()
    return None if searched is None else searched.stood.get(_key(drawn))


def street_lines(s: Any, lot: Any) -> tuple[Line, ...]:
    """Every street line the plan district's reading asks
    (:func:`flats.ingest.quadfit.plan_parking_checked`): the lot's front and
    side streets, and a private road a car may come in from."""
    lines: list[Line] = []
    for edges in (s.lot.edges, getattr(s, "street_edges", None)):
        for e in () if edges is None else edges.edges:
            line = (e.x1, e.y1, e.x2, e.y2)
            if e.cls in (EdgeClass.front, EdgeClass.street_side) and not e.alley and line not in lines:
                lines.append(line)
    lines.extend(a for a in lot.access if a not in lines)
    return tuple(lines)


def _asked(x: Any) -> frozenset[str]:
    """The codes of a view's flags that hold it out of GREEN."""
    from flats.score import flags as flag_plan

    reg, at = flag_plan.registry(), flag_plan.colour_rules().yellow_at_severity
    return frozenset(f.code for f in x.flags if flag_plan.severity_of(f, reg) >= at)


def may_open(s: Any) -> bool:
    """Whether ``s`` is a Gateway or East Corridor plan whose map colour is
    YELLOW on where its parking stands, and on nothing else but its spot
    (:data:`flats.ingest.passing_plan.SPOT_HELD`): nothing failed on either
    reading, the plan fitted and drawn."""
    from flats.score import flags as flag_plan

    here = getattr(s, "screened_on", None) or s.lot
    if here.plan_parking not in districts.NAMES or not s.drawing or s.facts is None:
        return False
    if not s.drawing.get("fits") or s.drawing.get("tight"):
        return False
    if any(fc._red(x) or x.binds for x in (s.screening, s.signed)):
        return False
    if s.signed.colour is flag_plan.Colour.green:
        return False
    on = _asked(s.signed)
    return FLAG in on and on <= passing_plan.SPOT_HELD | {FLAG}


def passes(s: Any, first: Any) -> bool:
    """Whether ``s`` -- ``first``'s plan stood behind -- passes every check:
    the map's reading GREEN, neither reading failing or holding anything
    ``first``'s did not, the hold itself gone from both, the steps with room."""
    from flats.score import flags as flag_plan

    if fc.stair_hits(s) or s.signed.colour is not flag_plan.Colour.green:
        return False
    gone = passing_plan.SPOT_HELD | {REASON, FLAG}
    for x, before in ((s.signed, first.signed), (s.screening, first.screening)):
        if fc._red(x) or x.binds or fc._rank(x) > fc._rank(before):
            return False
        if FLAG in {f.code for f in x.flags}:
            return False
    if not set(s.signed.reasons) <= set(first.signed.reasons) - gone:
        return False
    return passing_plan.held(s.screening) <= passing_plan.held(first.screening) - (gone - {REASON})


def placed(
    s: Any,
    *,
    again: Callable[[Any], Any],
    cap: Callable[[Any], Any],
    worse: Callable[[Any, Any], Any],
) -> Any:
    """``s`` -- :func:`flats.ingest.quadfit.foundation_checked`'s answer --
    or, where :func:`may_open`, the plan stood behind the building from every
    street, where that passes every check (:func:`passes`); a RED on one
    street by :mod:`flats.ingest.pdx_lane_past`'s own two, whose search a
    YELLOW on one street is given too, its court squarely behind the building
    on a street at an angle, and answers only with a GREEN. ``again`` and
    ``worse`` as :func:`flats.ingest.passing_plan.passing_spot` takes them:
    each reading of a lot screened twice meets the cap before the worse is
    kept."""
    red = pdx_lane_past.may_open(s)
    if not red and not may_open(s):
        return s
    one_street = red or pdx_lane_past.beside(s)
    with behind_pass(one_street) as searched:
        alt = again(s.design)
        readings = tuple(alt) if isinstance(alt, (tuple, list)) else (alt,)
        if not searched.stood or not readings or any(a is None for a in readings):
            return s
        cur = cap(readings[0])
        for other in readings[1:]:
            cur = worse(cur, cap(other))
        if _key(cur.drawing) not in searched.stood:
            return s
        if not (pdx_lane_past.passes(cur) if red else passes(cur, s)):
            return s
    facts = dict(cur.foundation or {})
    facts[KEY] = {
        "state": "moved",
        "way_in": "drive" if (cur.drawing or {}).get(side_drive.KEY) else "lane" if one_street else "alley",
        "first_held": sorted(passing_plan.held(s.signed)),
        "first_building": s.drawing.get("building"),
        "first_court": s.drawing.get("court"),
        "ruling": RULING,
    }
    return dataclasses.replace(cur, foundation=facts)


# -- the placements ---------------------------------------------------------


def _number(rules: Any, field: str) -> float | None:
    got = rules.get(field)
    return float(got) if isinstance(got, (int, float)) and not isinstance(got, bool) else None


def ground_left(s: Any, building: Any, vehicles: Any) -> bool:
    """Whether the lot less ``building`` and the drawn ``vehicles`` (the court,
    its standoff with it, and the drive) keeps what the zone asks it to keep:
    landscaping, open space as a share or an area, and the cap on buildings
    and paving together. A standard stated as anything but a number is not
    kept."""
    lot_sqft = float(s.lot.facts.lot_sqft)
    left = lot_sqft - building.area - vehicles.difference(building).area
    from flats.score.screen import _stacked_share

    for field, kept in (
        ("min_landscaped_pct", left / lot_sqft * 100.0),
        ("open_space_min_pct", left / lot_sqft * 100.0),
        ("open_space_min_sqft", left - _stacked_share(s.rules, s.facts)),
    ):
        if s.rules.get(field) is None:
            continue
        need = _number(s.rules, field)
        if need is None or kept < need:
            return False
    if s.rules.get("max_impervious_pct") is not None:
        cap = _number(s.rules, "max_impervious_pct")
        if cap is None or (lot_sqft - left) / lot_sqft * 100.0 > cap:
            return False
    return True


def outdoor_square_ft(s: Any, shapes: Sequence[Any]) -> float | None:
    """The largest outdoor square the drawn plan leaves
    (:func:`flats.ingest.quadfit.outdoor_square`'s measure on these shapes);
    None where it cannot be measured."""
    from flats.ingest import quadfit as q

    lot = s.lot
    front_ft = q._yard(s.rules, "setback_front_ft")
    street = () if lot.edges is None else tuple(
        (e.x1, e.y1, e.x2, e.y2) for e in lot.edges.of_class(EdgeClass.front)
    )
    side = s.rules.get("open_space_min_dimension_ft")
    if lot.lot_geom is None or front_ft is None or not street or side is None:
        return None
    return q._largest_left(lot, s.rules, side, street, front_ft, s.fit, [tuple(shapes)])


def _courts(s: Any, alley: bool) -> list[tuple[float, float, Any]]:
    """The courts the plan may be drawn with, ``(along, deep, fix)``: the row
    as long as the car needs it and the court as deep as it is charged, one
    for each way the car was seen to turn in it, least paving first."""
    from flats.ingest import quadfit as q
    from flats.score import paper
    from flats.score.turns import AS_DRAWN

    facts = s.lot.facts

    def of(fix: Any) -> tuple[float, float, Any] | None:
        across = q.court_across(s.design, s.rules, facts.alley, corner=facts.corner, fix=fix)
        deep = paper.court_depth(s.design, s.rules, facts.alley, corner=facts.corner, fix=fix)[0]
        return (across.width_ft, deep, fix) if across.stalls and deep > 0 else None

    base = q.court_across(s.design, s.rules, facts.alley, corner=facts.corner)
    if alley:
        fixes: tuple[Any, ...] = (q._fix(s.fit),)
    elif base.turns is not True:
        return []
    else:
        fixes = base.fixes or (AS_DRAWN,)
    got = {c[:2]: c for c in (of(f) for f in fixes) if c is not None}
    return sorted(got.values(), key=lambda c: c[0] * c[1])


def _bearings(s: Any, lines: Sequence[Line]) -> list[float]:
    """The frames searched, degrees in [0, 90): square to each street, and to
    the angle the plan was fitted at."""
    long = sorted(lines, key=lambda ln: -math.hypot(ln[2] - ln[0], ln[3] - ln[1]))
    turns = [math.degrees(math.atan2(y2 - y1, x2 - x1)) for x1, y1, x2, y2 in long if math.hypot(x2 - x1, y2 - y1) > 10.0]
    if s.drawing and s.drawing.get("building"):
        (x1, y1), (x2, y2) = s.drawing["building"][:2]
        turns.append(math.degrees(math.atan2(y2 - y1, x2 - x1)))
    out: list[float] = []
    for t in (t % 90.0 for t in turns):
        if all(min(abs(t - o), 90.0 - abs(t - o)) > 1.0 for o in out):
            out.append(t)
    return out


def _spots(lo: float, hi: float, step: float) -> np.ndarray:
    """Places from ``lo`` to ``hi``, each end taken."""
    if hi < lo:
        return np.array([])
    return np.unique(np.append(np.arange(lo, hi, step), hi))


def _corners(x0: np.ndarray, y0: np.ndarray, x1: np.ndarray, y1: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    return np.stack([x0, x1, x1, x0], -1), np.stack([y0, y0, y1, y1], -1)


def candidates(s: Any, lot: Any) -> list[Place]:
    """The placements whose court stands past the building's far face from
    every street, each building on the ground the envelope leaves and each
    court on it too, at the frames :func:`_bearings` names: the building
    nearest its front first (never past the zone's maximum front setback,
    :func:`flats.ingest.flatter._max_front_ft`), then the court nearest it.
    Nothing here is a plan yet: the drive, the plan district's own reading and
    every check are still to be asked."""
    lines = street_lines(s, lot)
    env = None if s.envelope is None else s.envelope.geom
    if env is None or env.is_empty or not lines or not s.drawing.get("building"):
        return []
    env = env if env.is_valid else env.buffer(0)
    ring = s.drawing["building"]
    (ax, ay), (bx, by), (cx, cy) = (p[:2] for p in ring[:3])
    a, b = math.hypot(bx - ax, by - ay), math.hypot(cx - bx, cy - by)
    alley = bool(s.lot.facts.alley_at_rear)
    courts = _courts(s, alley)
    from flats.ingest import flatter
    from flats.ingest import quadfit as q

    fronts = q._street_lines(s.lot) or lines
    most = flatter._max_front_ft(s, q._street_lines(s.lot))
    out: list[Place] = []
    for turn in _bearings(s, lines):
        c, n = math.cos(math.radians(-turn)), math.sin(math.radians(-turn))

        def seg(ln: Line, c: float = c, n: float = n) -> Line:
            x1, y1, x2, y2 = ln
            return c * x1 - n * y1, n * x1 + c * y1, c * x2 - n * y2, n * x2 + c * y2

        # The places run to the ground's own edges; the hair past them takes up
        # an edge a fraction of a degree off the frame.
        flush = affinity.rotate(env, -turn, origin=(0.0, 0.0))
        x_lo, y_lo, x_hi, y_hi = flush.bounds
        land = flush.buffer(TOL_FT, join_style="mitre")
        shapely.prepare(land)
        framed = [seg(ln) for ln in lines if math.hypot(ln[2] - ln[0], ln[3] - ln[1]) > 1.0]
        front = MultiLineString([[(p[0], p[1]), (p[2], p[3])] for p in (seg(ln) for ln in fronts)])
        for wide, deep in ((a, b), (b, a)):
            span = max(x_hi - x_lo - wide, 0.0) * max(y_hi - y_lo - deep, 0.0)
            step = max(STEP_FT, math.sqrt(span / PLACES_MAX))
            xs, ys = _spots(x_lo, x_hi - wide, step), _spots(y_lo, y_hi - deep, step)
            if not len(xs) or not len(ys):
                continue
            gx, gy = (g.ravel() for g in np.meshgrid(xs, ys))
            on = shapely.covers(land, shapely.box(gx, gy, gx + wide, gy + deep))
            gx, gy = gx[on], gy[on]
            if not len(gx):
                continue
            near = shapely.distance(front, shapely.box(gx, gy, gx + wide, gy + deep))
            if most is not None:
                reach = near <= most + flatter.FRONT_TOL_FT
                gx, gy, near = gx[reach], gy[reach], near[reach]
                if not len(gx):
                    continue
            # Each street's own direction into the lot, and how far off its
            # line the building's far face stands.
            bxs, bys = _corners(gx, gy, gx + wide, gy + deep)
            faces = []
            for x1, y1, x2, y2 in framed:
                long = math.hypot(x2 - x1, y2 - y1)
                nx, ny = -(y2 - y1) / long, (x2 - x1) / long
                out_ = (bxs - x1) * nx + (bys - y1) * ny
                way = np.where(out_.mean(-1) < 0, -1.0, 1.0)
                faces.append((x1, y1, nx, ny, way, (out_ * way[:, None]).max(-1)))
            for along, depth, fix in courts:
                for flat in (True, False):
                    cw, ch = (along, depth) if flat else (depth, along)
                    for back_ft in (None,) if alley else BACK_FT:
                        for end_ft in END_FT:
                            # Further past the building's back than past its
                            # end: the readers of a drawn court take the axis
                            # that parts the two the more as its depth
                            # (:func:`flats.ingest.side_drive._frame`).
                            if back_ft is not None and end_ft >= back_ft:
                                continue
                            for sx in (1, -1):
                                for sy in (1, -1):
                                    if back_ft is None:
                                        # The row backs into its alley: the
                                        # court stands against the ground's edge.
                                        off = (
                                            (y_hi - ch - EDGE_FT - gy - deep if sy > 0 else gy - ch - y_lo - EDGE_FT)
                                            if flat
                                            else (x_hi - cw - EDGE_FT - gx - wide if sx > 0 else gx - cw - x_lo - EDGE_FT)
                                        )
                                    else:
                                        off = np.full(len(gx), back_ft)
                                    dx, dy = (end_ft, off) if flat else (off, end_ft)
                                    x0 = gx + wide + dx if sx > 0 else gx - dx - cw
                                    y0 = gy + deep + dy if sy > 0 else gy - dy - ch
                                    cxs, cys = _corners(x0, y0, x0 + cw, y0 + ch)
                                    ok = (off >= max(end_ft + 1.0, 0.0)) & (x0 >= x_lo - TOL_FT) & (y0 >= y_lo - TOL_FT)
                                    ok &= (x0 + cw <= x_hi + TOL_FT) & (y0 + ch <= y_hi + TOL_FT)
                                    for x1, y1, nx, ny, way, far in faces:
                                        nearest = (((cxs - x1) * nx + (cys - y1) * ny) * way[:, None]).min(-1)
                                        ok &= nearest >= far - districts.SIDE_SLIVER_FT
                                    if not ok.any():
                                        continue
                                    at = np.flatnonzero(ok)
                                    at = at[shapely.covers(
                                        land, shapely.box(x0[at], y0[at], x0[at] + cw, y0[at] + ch)
                                    )]
                                    for i in at:
                                        gx0, gy0, cx0, cy0 = (float(v[i]) for v in (gx, gy, x0, y0))
                                        out.append(Place(
                                            float(near[i]) + (float(off[i]) + max(end_ft, 0.0)) / 10.0, turn,
                                            (gx0, gy0, gx0 + wide, gy0 + deep), (cx0, cy0, cx0 + cw, cy0 + ch), fix,
                                        ))
    out.sort(key=lambda p: p.rank)
    return out


def _ring(geom: Any) -> list[list[float]]:
    return [[round(x, 1), round(y, 1)] for x, y in geom.exterior.coords]


def _spread(found: list[Any], most: int) -> list[Any]:
    """At most ``most`` of ``found``, in its order: the first half of them,
    and as many again spread over the rest."""
    if len(found) <= most:
        return found
    first = most // 2
    rest, step = found[first:], (len(found) - first - 1) / (most - first - 1)
    return found[:first] + [rest[round(i * step)] for i in range(most - first)]


def plans(s: Any, lot: Any) -> Iterator[tuple[Any, dict[str, Any], tuple[Any, ...], dict[str, Any]]]:
    """The plans :func:`candidates` can be drawn as, ``(at, drawing, drives,
    facts)``: the way in proven, the plan district's reading clear on the
    drawn parts, the ground left, the doors and the court no worse placed."""
    from flats.ingest import quadfit as q

    alley = bool(s.lot.facts.alley_at_rear)
    if not alley and not side_drive.side_fed(s):
        return
    if alley and q.alley_stretch(s.lot, s.design, s.rules, s.envelope, s.fit) is None:
        return
    if not alley and side_drive.rank_unread(s):
        return  # a street of no class read: the lot keeps its YELLOW
    lines = street_lines(s, lot)
    doors_ok = not q.drawn_door_turned(s)
    base = {k: v for k, v in s.drawing.items() if k not in ("lane", side_drive.KEY, "tight", "court_shape")}
    asked = 0
    for place in _spread(candidates(s, lot), PLACED_MAX):
        (building, court), fix = place.shapes(), place.fix
        if doors_ok and q.drawn_door_turned(s, {**s.drawing, "building": _ring(building), "court": _ring(court)}):
            continue
        asked += 1
        if asked > DRIVES_MAX:
            return
        ring = _ring(building)
        drawn: dict[str, Any] = {**base, "fits": True, "room": ring, "building": ring, "lane": None, "court": _ring(court)}
        fit = s.fit if alley else dataclasses.replace(s.fit, court_fix=tuple(fix) if any(fix) else None)
        at = dataclasses.replace(s, fit=fit, drawing=drawn)
        building, court = Polygon(drawn["building"]), Polygon(drawn["court"])
        parts: list[tuple[str, Any]] = [("court", court)]
        if alley:
            if q.court_off_stretch(at, drawn):
                continue
        else:
            got = side_drive.proved(at, drawn)
            if got is None:
                continue
            drawn = got
            parts.append(("drive", Polygon(drawn[side_drive.KEY])))
        if districts.misses(lot.plan_parking, lot.lot_geom, building, parts, lines):
            continue
        if q.court_in_front_yard(at, drawn):
            continue
        vehicles = shapely.union_all([g for _, g in parts])
        if not ground_left(at, building, vehicles):
            continue
        facts: dict[str, Any] = {}
        if s.rules.get("open_space_min_dimension_ft") is not None:
            need, square = _number(s.rules, "open_space_min_dimension_ft"), outdoor_square_ft(at, (building, vehicles))
            if need is None or square is None or square < need:
                continue
            facts["outdoor_square_ft"] = square
        yield dataclasses.replace(at, drawing=drawn), drawn, tuple(g for n, g in parts if n != "court"), facts


def checked(
    s: Any,
    lot: Any,
    fitter: Any,
    terrain: Any,
    *,
    reads: Any,
    rules: Any,
    policy: Any,
    relief: Any,
    step_deg: float,
    roads: Any,
) -> Any:
    """Inside :func:`behind_pass` only: ``s``, or its plan stood at the first
    placement :func:`plans` finds whose doors read clear
    (:func:`flats.ingest.foundation_cap.clear_of`), through the whole chain
    again and no worse than ``s`` in anything. Colours nothing."""
    from flats.ingest import quadfit as q
    from flats.ingest.wall_openings import restood

    searched = _PASS.get()
    if searched is None or terrain is None or s.facts is None or not s.drawing or s.fit is None:
        return s
    if searched.one_street:
        return pdx_lane_past.stood(
            s, lot, fitter, terrain, searched, reads=reads, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads,
        )
    if lot.plan_parking not in districts.NAMES or s.fit.beside or s.fit.column or not s.drawing.get("fits"):
        return s
    if fc._red(s.screening) or fc._red(s.signed):
        return s
    asked = tried = 0
    for at, drawn, drives, also in plans(s, lot):
        if asked >= DOORS_MAX or tried >= SCREENED_MAX:
            break
        searched.stood[_key(drawn)] = drives
        asked += 1
        if fc.clear_of(fc.facts_of(at, terrain=terrain, **q.cap_inputs(at))):
            tried += 1
            got = restood(
                s, at, drawn, lot, terrain, rules=rules, policy=policy, relief=relief,
                step_deg=step_deg, roads=roads, also=also,
            )
            if got is not None:
                return dataclasses.replace(got, fit=at.fit)
        del searched.stood[_key(drawn)]
    return s


__all__ = [
    "FLAG", "KEY", "behind_pass", "candidates", "checked", "drives_of", "ground_left", "may_open", "outdoor_square_ft",
    "passes", "placed", "plans", "street_lines",
]
