"""The other places an end-on building could stand, where it is held on a yard
alone (FOLLOWUPS 605).

A lot whose building fits only end-on is screened with a front door on the
street end (:mod:`flats.ingest.end_door`), and the screen draws that plan once,
as near the street as it fits. What the plan leaves of the yards is measured
where it stands, and nothing in how the place is picked asks for it. Portland's
single-dwelling zones ask each lot an outdoor area a 12 ft square fits in, 10
in R2.5 ("The shape of the outdoor area must be such that a square of the
stated dimension will fit entirely in the outdoor area",
``or/multnomah/portland/33.110/33.110.240.txt#L8``), and a building against one
side yard can leave 11.5 ft on each side of it where a foot over leaves 12.5
on one. Of the lots YELLOW with the end door in run 173, 211 were held by that
square and nothing else.

So before such a lot is held its plan is stood about its yards, on a lattice
:data:`STEP_FT` apart and :data:`REACH_FT` each way, building, lane and court
together, and every spot that leaves what the code asks by the screen's own
measure is a place to look: the plan's own spot first, for the square is asked
of the one apartment building, which may have been drawn on another. The nearest
:data:`TRIES`, no two nearer than :data:`APART_FT`, are screened the whole way,
the building asked for on that spot (:mod:`flats.ingest.known_plan` asks the
same way): its steps, the hose, the turn, the side yards, the lane and every
other check are read there as of any plan. The first the map would show GREEN,
its street end facing the street and its steps measured at that door, is taken.
Where none is, the lot keeps the answer it had.

**The court behind, not in line with the building.** A row of four stalls and
its dead end is 50 ft across; an end-on building, the room for its steps and
its lane 42. The screen stands the building flush with one end of the court, so
on a lot 60 ft across the 8 ft left over lie between the lane and the side line,
where the code lets the lane and the court run and no square fits, and 9.5 ft
are left on the building's other side. Where no spot of the whole plan leaves
the square, the building and its lane are asked for slid over the court toward
the lane's side (:func:`slid`, FOLLOWUPS 617; :attr:`flats.designs.model.
StairRoom.yard_ft`): the lane then meets the court's end, as the car was driven
(``flats/config/court_turns.json``), and the strip the square needs is kept on
the other side. The building faces the same way, the court stays behind it.

**Parking too near a light rail street.** On a street with a MAX line East
Corridor lets a car park stand behind the building, and past the building's
side only 100 ft back from the street (``or/multnomah/portland/33.521/
33.521.290.txt#L19-L20``, :func:`flats.geom.pdx_plan_parking.rail_clear`). An
end-on building is 25 ft across and its court 38 or more, so a court against its
back wall, 90 ft from the street, is some feet too near. The building stays and
the court is asked for further back (:func:`backed`): the strip of ground kept
behind the building, :attr:`flats.designs.model.StairRoom.court_ft`, deepened to
the least that clears.

Only where to look is worked out here, never an answer: the drawing moved whole
leaves out what a check would then move of it, so a spot can be offered that
fails, and the screen of that spot says so.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable, Iterator, Mapping
from typing import Any

import shapely
from shapely import affinity

from flats.designs.model import StairRoom
from flats.fit.searches import Work
from flats.ingest import known_plan
from flats.score import flags as flag_plan

#: The foundation facts' key for what was looked for.
KEY = "end_spot"
#: The check of the outdoor area's square.
SQUARE = "open_space_shape"
#: The flag of parking where a Portland plan district bars it.
BAND = "MEASURE-PDX-PLAN-PARKING"
#: The most ground added behind the building for :data:`BAND`.
BACK_FT = 15.0
#: How far apart the places the plan could stand are: two cells of the fit's
#: grid, the least that moves what is measured on it.
STEP_FT = 1.0
#: How far over each way it is stood. The lots read needed 0 to 6 ft.
REACH_FT = 12.0
#: How many of the places are screened. Each is the whole screen of the lot.
TRIES = 6
#: How many depths of the ground behind the building are.
BACK_TRIES = 2
#: What the strip kept for the square is past the square itself: a cell of the
#: ground the square is measured on at each side of it, then half that, for a
#: lot with no more to give.
SPARE_FT = (1.0, 0.5)
#: How far apart two of them stand, or they are one look.
APART_FT = 2.0
#: How far over its yards' line the drawn outline may read.
TOL_FT = 0.25
#: The drawing's shapes that move with the building.
SHAPES = ("building", "court", "lane", "room")


def held_on(side: Any) -> str | None:
    """What a yard check alone holds ``side`` on, an answer screened with the
    street-end door and not GREEN: :data:`SQUARE` where its one apartment
    building misses the outdoor square and nothing else, :data:`BAND` where
    nothing fails and that flag alone holds it. None for any other."""
    building = (getattr(side, "forms", None) or {}).get("apartment") or {}
    binds = building.get("binds") or ()
    if side.signed.colour is flag_plan.Colour.green:
        return None
    if not binds and not side.signed.binds:
        loud = flag_plan.colour_rules().yellow_at_severity
        return BAND if {f.code for f in side.signed.flags if flag_plan.severity_of(f) >= loud} == {BAND} else None
    if not binds:
        return None
    return SQUARE if all(_check(b) == SQUARE for b in binds) else None


def afresh(lot: Any) -> Any:
    """``lot`` with a search of its own for one more look."""
    return known_plan._afresh(lot, Work(), KEY)


def noted(s: Any, facts: Mapping[str, Any], key: str = KEY) -> Any:
    """``s`` with what was looked for on its row, under ``key``."""
    return dataclasses.replace(s, foundation={**(s.foundation or {}), key: dict(facts)})


def _check(bind: Any) -> Any:
    return bind.get("check") if isinstance(bind, Mapping) else bind


def moved(drawing: Mapping[str, Any], dx: float, dy: float) -> dict[str, Any]:
    """``drawing``'s building, lane and court ``dx``, ``dy`` feet over; what
    was drawn to a place (a drive, a door) is left out."""
    out = {k: v for k, v in drawing.items() if k in ("fits", "court_shape", "envelope")}
    for key in SHAPES:
        if drawing.get(key):
            out[key] = [[x + dx, y + dy] for x, y in drawing[key]]
    return out


def spots(side: Any, leaves: Callable[[Any], bool]) -> Iterator[tuple[float, float, float]]:
    """How far over ``side``'s plan could stand, across and up the map, with
    its building in its yards and what ``leaves`` asks left of them, and how
    far that is: itself first, then nearest first."""
    drawing = side.drawing or {}
    ground = getattr(side.envelope, "geom", None)
    if not drawing.get("building") or ground is None or ground.is_empty:
        return
    drawn = shapely.Polygon(drawing["building"])
    ring = list(drawn.exterior.coords)
    along = max(zip(ring, ring[1:], strict=False), key=lambda s: math.dist(*s))
    size = math.dist(*along)
    ux, uy = (along[1][0] - along[0][0]) / size, (along[1][1] - along[0][1]) / size
    inside = ground.buffer(TOL_FT)
    shapely.prepare(inside)
    reach = int(REACH_FT // STEP_FT)
    steps = [(a, b) for a in range(-reach, reach + 1) for b in range(-reach, reach + 1)]
    kept: list[tuple[float, float]] = []
    for a, b in sorted(steps, key=lambda s: (math.hypot(*s), s)):
        dx, dy = STEP_FT * (a * ux - b * uy), STEP_FT * (a * uy + b * ux)
        if any(math.dist((dx, dy), k) < APART_FT for k in kept) or not inside.covers(affinity.translate(drawn, dx, dy)):
            continue
        if leaves(dataclasses.replace(side, drawing=moved(drawing, dx, dy))):
            kept.append((dx, dy))
            yield dx, dy, STEP_FT * math.hypot(a, b)
            if len(kept) == TRIES:
                return


def backed(side: Any, design: Any, leaves: Callable[[Any], bool]) -> Iterator[tuple[Any, float]]:
    """``design`` asked for with ``side``'s building where it stands and the
    ground behind it deepened to the least that ``leaves`` reads clear, then a
    step more, each with how much deeper; none where the court would leave the
    lot."""
    drawing, lot = side.drawing or {}, side.lot.lot_geom
    if not (drawing.get("building") and drawing.get("court")) or lot is None or side.fit.beside:
        return
    building, court = shapely.Polygon(drawing["building"]), shapely.Polygon(drawing["court"])
    long = max(zip(drawing["building"], drawing["building"][1:], strict=False), key=lambda s: math.dist(*s))
    ux, uy = ((b - a) / math.dist(*long) for a, b in zip(*long, strict=True))
    if (court.centroid.x - building.centroid.x) * ux + (court.centroid.y - building.centroid.y) * uy < 0:
        ux, uy = -ux, -uy
    room = known_plan._room_of(side.foundation or {})
    behind, looked = max(side.design.parking.building_gap_ft, room.get("court_ft", 0.0)), 0
    # In whole feet: the depths a car was driven at (`flats/config/court_turns.json`).
    for deep in range(math.floor(behind) + 1, math.floor(behind + BACK_FT) + 1):
        back = deep - behind
        deeper = shapely.union_all([court, affinity.translate(court, back * ux, back * uy)]).convex_hull
        if deeper.difference(lot).area > TOL_FT:
            return
        plan = {"building": drawing["building"], "room": {**room, "court_ft": float(deep)}}
        asked = known_plan._asked(design, plan, 0.0)
        ring = [list(p) for p in deeper.exterior.coords]
        if leaves(dataclasses.replace(side, design=asked, drawing={**drawing, "court": ring})):
            yield asked, back
            looked += 1
            if looked == BACK_TRIES:
                return


def slid(side: Any, design: Any) -> Iterator[tuple[Any, float]]:
    """``design`` asked for with its building and lane slid over its court
    toward the lane, each with how wide a strip that keeps on the building's
    other side inside its yards: what the outdoor square asks past the side
    yard, which the square may stand in."""
    side_ft = side.rules.get("open_space_min_dimension_ft")
    yard = side.rules.get("setback_side_ft")
    if side_ft is None or not (side.drawing or {}).get("court") or side.fit.beside:
        return
    held = float(yard) if isinstance(yard, (int, float)) and not isinstance(yard, bool) else 0.0
    for spare in SPARE_FT:
        strip = float(side_ft) + spare - held
        if strip > 0:
            yield design.reserving(StairRoom(yard_ft=strip)), strip


def _looks(side: Any, design: Any, held: str, leaves: Callable[[Any], bool]) -> Iterator[tuple[Any, dict[str, float]]]:
    """The designs to screen for what ``side`` is held on, each with what it
    changes."""
    if held == BAND:
        for asked, back in backed(side, design, leaves):
            yield asked, {"court_back_ft": back}
        return
    room = known_plan._room_of(side.foundation or {})
    for dx, dy, off in spots(side, leaves):
        ring = moved(side.drawing, dx, dy)["building"]
        yield known_plan._asked(design, {"building": ring, "room": room}, 0.0), {"moved_ft": round(off, 1)}
    for asked, strip in slid(side, design):
        yield asked, {"yard_ft": strip}


def stood(
    side: Any, design: Any, *, leaves: Callable[[Any, str], bool], screen: Callable[[Any], Any | None],
    takes: Callable[[Any], bool],
) -> tuple[Any | None, dict[str, Any] | None]:
    """The first plan ``takes`` accepts of those ``screen`` -- the whole screen
    of a design with its door on the street end -- finds with ``side``'s
    building at one of its :func:`spots`, or slid over its court
    (:func:`slid`), or its court further back (:func:`backed`), and what was looked for; ``(None, None)`` where no yard
    check alone holds ``side`` (:func:`held_on`)."""
    held = held_on(side)
    if held is None:
        return None, None
    looked = 0
    for asked, change in _looks(side, design, held, lambda s: leaves(s, held)):
        looked += 1
        other = screen(asked)
        if other is not None and takes(other) and leaves(other, held):
            return other, {"for": held, "tried": looked, **change}
    return None, {"for": held, "tried": looked}


__all__ = ["BAND", "KEY", "REACH_FT", "SQUARE", "STEP_FT", "TRIES", "afresh", "backed", "held_on", "moved", "noted", "slid", "spots", "stood"]
