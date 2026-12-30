"""The other places a GREEN plan short of window could stand (FOLLOWUPS 598).

A place's window rule is read at the assign step, off the one plan the screen
drew (:mod:`flats.ingest.window_check`), and a GREEN lot whose plan misses it is
held YELLOW. Nothing in how the screen picks a plan asks which walls would face
a street: of the 697 lots held so in run 173, 386 have ground where the same
building, turned or a few feet over, would have window enough.

So the rule is asked here as well, of a lot's finished GREEN answer. Where the
plan would be held, its building is stood about its yards on the lattice of
:mod:`flats.ingest.door_plans` (as drawn, square, and along each street), its
front doors on either long side, or home 1's on a street end where the place
lets one door serve (:mod:`flats.rules.end_door`), and every spot the rule would
not hold, with those doors where the code lets them face, is a place to look.
The nearest :data:`TRIES` are screened the whole way, as
:mod:`flats.ingest.known_plan` asks for a spot, until the lot has had one share
of work for them all (:data:`flats.fit.searches.WORK_MAX`). The first plan that is
GREEN and that the window rule, read on the plan as it is then drawn, does not
hold is taken. Where none is, the lot keeps the answer it had, and is held at
the assign step as before.

Only where to look is worked out here, never an answer. The screen reads the
steps, court, drive, turning, hose and doors of the plan it draws, and the
assign step reads the windows of that plan again. What a spot is read on leaves
out its court and drive, which only the screen draws, so it can offer a spot
that fails, and the screen of that spot says so.
"""

from __future__ import annotations

import dataclasses
import functools
import json
import math
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import shapely
from shapely import affinity

from flats.foundation import doors as door_face
from flats.ingest import door_plans, held_plan, known_plan
from flats.ingest import window_check as wc

#: The foundation facts' key for what was looked for.
KEY = "window_spot"
#: How many places are screened, each the whole screen of the lot.
TRIES = 8
#: How many spots have the ground along their walls and at home 1's end door read.
READ_MAX = 160
#: The furthest the lattice goes each way from the drawn plan, ft.
REACH_FT = 240.0

STREET, AWAY, END = door_face.STREET, door_face.AWAY, "end"


@dataclass(frozen=True)
class Reader:
    """The window rule as the assign step reads it, on one terrain."""

    rules: wc.Rules
    designs: wc.Designs
    ground: wc.Ground | None
    swap: wc.Swap | None

    def held(self, row: Mapping[str, Any], lines: Mapping[str, Any]) -> bool:
        """Whether the assign step would hold a GREEN ``row`` for its windows."""
        return wc.holds(row, wc.judged(row, lines, self.rules, self.designs, self.ground, self.swap), self.rules)

    def passes(self, row: Mapping[str, Any], lines: Mapping[str, Any]) -> bool:
        """Whether ``row`` was judged and is not held, its front doors on a street where
        the code asks it of them: a spot not judged is no place to look."""
        a = wc.judged(row, lines, self.rules, self.designs, self.ground, self.swap)
        if a.state not in ("passes", "misses") or a.at is None or wc.holds(row, a, self.rules):
            return False
        if wc.by_side_door(row):
            return "stair_end" in a.at.street
        cap = json.loads(row.get("foundation_cap") or "{}") or {}
        return cap.get("door_face_rule") != wc.DOORS_TO_STREET or "front" in a.at.street


@lru_cache(maxsize=1)
def _tables() -> tuple[wc.Rules, wc.Designs]:
    return wc.load_rules(), wc.load_glass()


def reader(terrain: Any) -> Reader | None:
    """:class:`Reader` off a run's elevation models; None without any."""
    from flats.ingest import end_door_swap, foundation_cap

    if terrain is None:
        return None
    rules, designs = _tables()
    return Reader(rules, designs, wc.bare_ground(foundation_cap.dem_of(terrain)), end_door_swap.reader(terrain))


def lines_of(row: Mapping[str, Any]) -> dict[str, Any]:
    """The street lines the assign step reads a scan ``row``'s lot by: before any line
    was moved off a neighbour's driveway (:data:`flats.geom.others_way.UNCUT_KEY`)."""
    from flats.geom import others_way

    row = row.get(others_way.UNCUT_KEY) or row
    return wc.read_lines(row) or {c: row.get(c) for c in ("TLID", "edges_json", "street_kind_json")}


def _streets(lines: Mapping[str, Any], rules: wc.Rules) -> list[wc.StreetLine]:
    edges = json.loads(lines.get("edges_json") or "[]")
    kinds = json.loads(lines.get("street_kind_json") or "null") or [None] * len(edges)
    return wc.street_lines(edges, kinds, rules)


def _stood(row: Mapping[str, Any], ring: Sequence[Sequence[float]], way: str, streets: Sequence[wc.StreetLine]) -> Iterator[dict[str, Any]]:
    """``row`` with its building on ``ring`` and its front doors ``way``: to the street,
    :data:`AWAY`, or home 1's on each street :data:`END`. The floor is the ground's own there."""
    from flats.foundation.frame import frame

    cap = {k: v for k, v in (json.loads(row.get("foundation_cap") or "{}") or {}).items() if k != "lowered"}
    was = json.loads(row["drawing"])
    drawing = {"building": [[float(x), float(y)] for x, y in ring], "envelope": was.get("envelope")}
    if way != END:
        cap["door_face"] = way
        yield {**row, "drawing": json.dumps(drawing), "foundation_cap": json.dumps(cap)}
        return
    look = wc.looks(frame(drawing["building"], [s.seg for s in streets]))
    for ox, oy in (look["stair_end"], look["plumbing_end"]):
        # The other three doors look right, seen from the street (flats.ingest.end_door.shown).
        mark = {"looks": [ox, oy], "others_look": [-oy, ox]}
        yield {**row, "drawing": json.dumps({**drawing, wc.END_DOOR: mark}), "foundation_cap": json.dumps(cap)}


def _ways(row: Mapping[str, Any], end_door: bool) -> tuple[str, ...]:
    """The sides the front doors could be on: never the far one where the code makes
    them face a street."""
    cap = json.loads(row.get("foundation_cap") or "{}") or {}
    ways = (STREET,) if cap.get("door_face_rule") == wc.DOORS_TO_STREET else (STREET, AWAY)
    return (*ways, END) if end_door else ways


def spots(
    row: Mapping[str, Any], yards: Any, lines: Mapping[str, Any], read: Reader, *, end_door: bool = False,
    doors: Callable[[Sequence[Any], bool], bool] = lambda ring, end: True,
) -> list[tuple[float, float, Any, bool]]:
    """Where the building of a GREEN ``row`` could stand in its ``yards`` and its place's
    window rule not hold it: how far off each is, how far turned, the building there, and
    whether only home 1's door on its end does it, nearest first, thinned to :data:`TRIES`. ``doors`` says whether the building on a ring
    has its front doors, or home 1's on its ``end``, where the code lets them face."""
    drawing = json.loads(row.get("drawing") or "{}") or {}
    if not drawing.get("building") or yards is None or yards.is_empty:
        return []
    streets = _streets(lines, read.rules)
    if not streets:
        return []
    drawn = shapely.Polygon(drawing["building"])
    inside = yards.buffer(door_plans.TOL_FT)
    shapely.prepare(inside)
    centre = drawn.centroid
    # With no bare foundation and every end door's steps clear: what no spot turned so can beat.
    best = dataclasses.replace(read, ground=lambda fr, row: dict.fromkeys(wc.WALLS, 0.0), swap=lambda *_: "")
    x0, y0, x1, y1 = yards.bounds
    step = door_plans.STEP_FT
    reach = math.ceil(min(max(x1 - x0, y1 - y0), REACH_FT) / step)
    there: list[tuple[float, float, Any, tuple[str, ...]]] = []
    # Walls face what they face wherever the building is; only which long side is
    # nearer a street moves with it, so each turn's ways are asked with both.
    for turn in door_plans._turns(drawing["building"], [s.seg for s in streets]):
        turned = affinity.rotate(drawn, turn, origin=(centre.x, centre.y))
        ring = list(turned.exterior.coords)
        asked = [w for w in (STREET, AWAY, END) if w in _ways(row, end_door) or w == AWAY]
        good = {w for w in asked if any(best.passes(r, lines) for r in _stood(row, ring, w, streets))}
        if not good:
            continue
        ways = tuple(w for w in _ways(row, end_door) if w == END and END in good or w != END and good & {STREET, AWAY})
        for a in range(-reach, reach + 1):
            for b in range(-reach, reach + 1):
                if not (a or b or turn):
                    continue
                at = affinity.translate(turned, a * step, b * step)
                if ways and inside.covers(at):
                    there.append((step * math.hypot(a, b), turn, at, ways))
    kept: list[tuple[float, float, Any, bool]] = []
    for off, turn, at, ways in _thinned(sorted(there, key=lambda t: t[:2])):
        if len(kept) == TRIES:
            break
        if any(turn == t and at.centroid.distance(k.centroid) <= door_plans.APART_FT for _, t, k, _ in kept):
            continue
        ring = list(at.exterior.coords)
        way = next((w for w in ways if doors(ring, w == END) and any(read.passes(r, lines) for r in _stood(row, ring, w, streets))), None)
        if way is not None:
            kept.append((off, turn, at, way == END))
    return kept


def _thinned(there: Sequence[Any]) -> Sequence[Any]:
    """At most :data:`READ_MAX` of ``there``, nearest first: every one near the drawn
    plan, then evenly through the rest."""
    if len(there) <= READ_MAX:
        return there
    near = READ_MAX // 2
    rest = there[near:]
    return [*there[:near], *(rest[int(i * len(rest) / (READ_MAX - near))] for i in range(READ_MAX - near))]


def checked(
    s: Any, design: Any, lines: Mapping[str, Any], read: Reader | None, row_of: Callable[[Any], Mapping[str, Any]],
    screen: Callable[[Any, bool], Any], end_door: Callable[[Any], bool] = lambda s: False,
    doors: Callable[[Any, Sequence[Any], bool], bool] = lambda s, ring, end: True, spent: Callable[[], bool] = lambda: False,
) -> Any:
    """``s``, a lot's finished answer of ``design``, or where it is GREEN and the assign step
    would hold it for its windows, the first plan of those ``screen`` finds at one of its
    :func:`spots` that is GREEN and is not held. ``screen`` is the whole screen of a design,
    every late check on it, with home 1's front door on the street end where it is told so
    (None where it finds no such plan), ``row_of`` the row an answer is written as,
    ``doors`` what :func:`spots` asks of ``s``'s building stood elsewhere, and ``spent`` whether the lot has had its share of looking."""
    if read is None or held_plan.rank(s) != held_plan.GREEN or not (s.drawing or {}).get("building"):
        return s
    row = row_of(s)
    if not read.held(row, lines):
        return s
    room = known_plan._room_of(s.foundation or {})
    looked = 0
    there_too = functools.partial(doors, s)
    for off, turn, there, end in spots(row, getattr(s.envelope, "geom", None), lines, read, end_door=end_door(s), doors=there_too):
        looked += 1
        looks = [(near, end) for near in door_plans.NEAR_FT]
        if not end and end_door(s) and there_too(list(there.exterior.coords), True):
            # Where the drive or court drawn there takes the ground of home 1's end door:
            # the same spot drawn with that door, which keeps them off it.
            looks.append((door_plans.NEAR_FT[0], True))
        for i, (near, door) in enumerate(looks):
            if spent():
                return _noted(s, {"tried": looked - (not i), "spent": True})
            other = screen(known_plan._asked(design, {"building": list(there.exterior.coords), "room": room}, near), door)
            if other is not None and held_plan.rank(other) == held_plan.GREEN and read.passes(row_of(other), lines):
                return _noted(other, {"tried": looked, "moved_ft": round(off, 1), "turned_deg": round(turn, 1)})
    return _noted(s, {"tried": looked})


def _noted(s: Any, facts: Mapping[str, Any]) -> Any:
    return dataclasses.replace(s, foundation={**(s.foundation or {}), KEY: dict(facts)})


__all__ = ["KEY", "READ_MAX", "TRIES", "Reader", "checked", "lines_of", "reader", "spots"]
