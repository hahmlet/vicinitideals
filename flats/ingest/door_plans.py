"""The other places a building held on its townhouses' doors could stand
(the reading of rel33's second scan, cause 1).

A lot that works only as four townhouses is held YELLOW where one home's front
door has no street in front of it as the plan is drawn
(:func:`flats.ingest.quadfit.home_doors_checked`). The screen draws one plan,
and nothing in how it picks one asks where the doors would face: of the 18 lots
the check took out of GREEN, 13 had room a few feet over with all four doors on
the street, and passed the whole screen there.

So before the lot is held its building is stood about its yards, on a lattice
:data:`STEP_FT` apart, as it is drawn, turned square, and along each of its
streets, and every spot where all four doors have a street in front of them
(the check's own count, :func:`flats.ingest.quadfit.townhouse_doors`) is a
place to look. The nearest :data:`TRIES`, no two :data:`APART_FT` or less
apart, are screened the whole way, the building asked for on that spot, then
within a couple of feet of it
(:mod:`flats.ingest.known_plan` asks the same way), the held check last of all.
The first plan the map would show GREEN is taken, as drawn there. Where none
is, the lot keeps the answer it had.

The doors bind the townhouses alone. A lot whose one apartment building is held
YELLOW where it is drawn, and misses nothing, may work as that a few feet over,
its doors not asked (1N119DB03600, 15 ft over): after the spots where the doors
all face a street, the nearest :data:`NEXT_TRIES` others are screened as well.

Only where to look is worked out here, never an answer: the count on the moved
building leaves out its court, which only the screen draws, so it can offer a
spot that fails, and the screen of that spot says so.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any

import shapely
from shapely import affinity

from flats.ingest import held_plan, known_plan

#: The foundation facts' key for what was looked for.
KEY = "door_plan"
#: How far apart the lattice of places the building could stand is.
STEP_FT = 4.0
#: How many of them are screened. Each is the whole screen of the lot, and
#: some 20 lots of the three counties are asked.
TRIES = 14
#: How many more, where the doors do not all face a street, for a lot its
#: apartment building may yet be GREEN on.
NEXT_TRIES = 8
#: How far apart two of those stand, centre to centre, or they are one look.
APART_FT = 9.0
#: How far each way of the spot the building may stand, tried in turn: as near
#: it as the screen's own steps land, then loose enough to square to the
#: screen's angles and its windows' limits. The first is needed where the doors
#: have a foot or two to spare: left loose the screen picks its own best place,
#: which is back where they failed (22E28CA00702).
NEAR_FT = (0.0, 2.0)
#: How far over its yards' line the drawn outline may read.
TOL_FT = 0.25
#: The shortest street line the building is stood along.
STREET_FT = 25.0
#: Two turns nearer than this are one.
TURN_DEG = 1.0


def _turns(ring: Sequence[Any], streets: Sequence[Sequence[float]]) -> list[float]:
    """How far to turn the building: not at all, square, and along each of
    ``streets``."""
    sides = [(math.dist(a[:2], b[:2]), a, b) for a, b in zip(ring, ring[1:], strict=False)]
    _, a, b = max(sides, key=lambda side: side[0])
    drawn = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
    out = [0.0, 90.0]
    for x1, y1, x2, y2 in streets:
        if math.dist((x1, y1), (x2, y2)) < STREET_FT:
            continue
        turn = (math.degrees(math.atan2(y2 - y1, x2 - x1)) - drawn) % 180.0
        if all(min(abs(turn - t), 180.0 - abs(turn - t)) > TURN_DEG for t in out):
            out.append(turn)
    return out


def spots(
    s: Any, streets: Sequence[Sequence[float]], doors: Callable[[Any], int | None], homes: int, more: int = 0,
) -> list[tuple[float, float, Any]]:
    """Where ``s``'s building could stand in its yards with all ``homes`` of
    its doors on a street by ``doors``, how far off each is and how far turned:
    nearest first, thinned to :data:`TRIES`. Then as it is turned now, the
    nearest ``more`` where they are not."""
    drawing = s.drawing or {}
    ground = getattr(s.envelope, "geom", None)
    if not drawing.get("building") or ground is None or ground.is_empty:
        return []
    drawn = shapely.Polygon(drawing["building"])
    inside = ground.buffer(TOL_FT)
    shapely.prepare(inside)
    x0, y0, x1, y1 = ground.bounds
    reach = math.ceil(max(x1 - x0, y1 - y0) / STEP_FT)
    centre = drawn.centroid

    def standing() -> Iterator[tuple[float, float, Any]]:
        for turn in _turns(drawing["building"], streets):
            turned = affinity.rotate(drawn, turn, origin=(centre.x, centre.y))
            for a in range(-reach, reach + 1):
                for b in range(-reach, reach + 1):
                    if not (a or b or turn):
                        continue
                    there = affinity.translate(turned, a * STEP_FT, b * STEP_FT)
                    if inside.covers(there):
                        yield STEP_FT * math.hypot(a, b), turn, there

    def far(turn: float, there: Any, spots: Sequence[tuple[float, float, Any]]) -> bool:
        return all(turn != t or there.centroid.distance(k.centroid) > APART_FT for _, t, k in spots)

    kept: list[tuple[float, float, Any]] = []
    others: list[tuple[float, float, Any]] = []
    for off, turn, there in sorted(standing(), key=lambda at: at[:2]):
        if len(kept) == TRIES or not far(turn, there, kept):
            continue
        ring = [[float(x), float(y)] for x, y in there.exterior.coords]
        if doors(dataclasses.replace(s, drawing={**drawing, "building": ring, "court": None})) == homes:
            kept.append((off, turn, there))
        elif not turn and len(others) < more and far(turn, there, others):
            others.append((off, turn, there))
    return [*kept, *others]


def _apartment_held(s: Any) -> bool:
    """Whether ``s`` works as townhouses with its apartment building only held
    YELLOW, on no miss (:attr:`flats.ingest.quadfit.Screened.forms`)."""
    building = (getattr(s, "forms", None) or {}).get("apartment") or {}
    return building.get("colour") == "yellow" and not building.get("binds")


def _noted(s: Any, facts: Mapping[str, Any]) -> Any:
    return dataclasses.replace(s, foundation={**(s.foundation or {}), KEY: dict(facts)})


def tried(
    s: Any, design: Any, flag: str, streets: Sequence[Sequence[float]], doors: Callable[[Any], int | None], homes: int,
    screen: Callable[[Any], Any],
) -> Any:
    """``s``, the answer of ``design``, or where it is held with ``flag`` the first plan shown GREEN of
    those ``screen`` -- the whole screen of a design, every late check on it --
    finds with the building at one of its :func:`spots`."""
    if not any(f.code == flag for f in s.signed.flags):
        return s
    room = known_plan._room_of(s.foundation or {})
    looked = 0
    for off, turn, there in spots(s, streets, doors, homes, NEXT_TRIES if _apartment_held(s) else 0):
        looked += 1
        for near in NEAR_FT:
            other = screen(known_plan._asked(design, {"building": list(there.exterior.coords), "room": room}, near))
            if held_plan.rank(other) == held_plan.GREEN:
                return _noted(other, {"tried": looked, "moved_ft": round(off, 1), "turned_deg": round(turn, 1)})
    return _noted(s, {"tried": looked})


__all__ = ["APART_FT", "KEY", "NEAR_FT", "NEXT_TRIES", "STEP_FT", "TRIES", "spots", "tried"]
