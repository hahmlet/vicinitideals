"""The other places an end-on building could stand, where it is held on a yard
alone (FOLLOWUPS 605).

A lot whose building fits only end-on is screened with a front door on the
street end (:mod:`flats.ingest.end_door`), and the screen draws that plan once,
as near the street as it fits. What the plan leaves of the yards is measured
where it stands, and nothing in how the place is picked asks for it. Portland's
single-dwelling zones ask each lot an outdoor area a 12 ft square fits in, 10
in R2.5 ("The shape of the outdoor area must be such that a square of the
stated dimension will fit entirely in the outdoor area",
``or/multnomah/portland/33.110/33.110.240.txt``), and a building against one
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

from flats.fit.searches import Work
from flats.ingest import known_plan
from flats.score import flags as flag_plan

#: The foundation facts' key for what was looked for.
KEY = "end_spot"
#: The check of the outdoor area's square.
SQUARE = "open_space_shape"
#: How far apart the places the plan could stand are: two cells of the fit's
#: grid, the least that moves what is measured on it.
STEP_FT = 1.0
#: How far over each way it is stood. The lots read needed 0 to 6 ft.
REACH_FT = 12.0
#: How many of the places are screened. Each is the whole screen of the lot.
TRIES = 6
#: How far apart two of them stand, or they are one look.
APART_FT = 2.0
#: How far over its yards' line the drawn outline may read.
TOL_FT = 0.25
#: The drawing's shapes that move with the building.
SHAPES = ("building", "court", "lane", "room")


def held_on(side: Any) -> str | None:
    """What a yard check alone holds ``side`` on, an answer screened with the
    street-end door and not GREEN: :data:`SQUARE` where its one apartment
    building misses the outdoor square and nothing else. None for any other."""
    building = (getattr(side, "forms", None) or {}).get("apartment") or {}
    binds = building.get("binds") or ()
    if side.signed.colour is flag_plan.Colour.green or not binds:
        return None
    return SQUARE if all(_check(b) == SQUARE for b in binds) else None


def afresh(lot: Any) -> Any:
    """``lot`` with a search of its own for one more look."""
    return known_plan._afresh(lot, Work())


def noted(s: Any, facts: Mapping[str, Any]) -> Any:
    """``s`` with what was looked for on its row."""
    return dataclasses.replace(s, foundation={**(s.foundation or {}), KEY: dict(facts)})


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


def stood(
    side: Any, design: Any, *, leaves: Callable[[Any, str], bool], screen: Callable[[Any], Any | None],
    takes: Callable[[Any], bool],
) -> tuple[Any | None, dict[str, Any] | None]:
    """The first plan ``takes`` accepts of those ``screen`` -- the whole screen
    of a design with its door on the street end -- finds with ``side``'s
    building at one of its :func:`spots`, and what was looked for; ``(None,
    None)`` where no yard check alone holds ``side`` (:func:`held_on`)."""
    held = held_on(side)
    if held is None:
        return None, None
    room, looked = known_plan._room_of(side.foundation or {}), 0
    for dx, dy, off in spots(side, lambda s: leaves(s, held)):
        looked += 1
        ring = moved(side.drawing, dx, dy)["building"]
        other = screen(known_plan._asked(design, {"building": ring, "room": room}, 0.0))
        if other is not None and takes(other):
            return other, {"for": held, "tried": looked, "moved_ft": round(off, 1)}
    return None, {"for": held, "tried": looked}


__all__ = ["KEY", "REACH_FT", "SQUARE", "STEP_FT", "TRIES", "afresh", "held_on", "moved", "noted", "spots", "stood"]
