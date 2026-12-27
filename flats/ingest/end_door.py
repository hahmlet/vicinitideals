"""The front door on the building's street end, as a plan is drawn (FOLLOWUPS
179; rulings.yaml ``2026-12-27-street-end-front-door``, Steph: "Side door
entrance is approved.").

Where a lot's code makes the main entrance face the street and the building
fits only end-on, home 1's front door stands on the 25 ft end wall toward that
street, and the other three front doors keep the long side. Home 1 is the first
from the left along the front, so the building is handed: seen from the street
the other three doors face right, and it is never mirrored
(:mod:`flats.foundation.doors`).

:func:`wall_of` finds the end wall that faces the street on a drawing;
:func:`looks` says which way it looks, for the doors' steps
(:mod:`flats.ingest.foundation_cap`) and the distance from its openings to a
lot line (:mod:`flats.ingest.wall_openings`). :func:`checked` is the screen's
last look at a lot held on its doors: the whole screen once more with that door
on the building, taken where it is GREEN. Whether the place's text takes one
such door is :func:`flats.rules.end_door.read`'s alone.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from flats.foundation import doors
from flats.rules import end_door
from flats.score import flags as flag_plan

#: How far a drawn end wall's length may stand off the design's ``depth`` (ft).
END_TOL_FT = 1.0
#: The drawing's key for the street end shown (:func:`shown`), read by the
#: window check (FOLLOWUPS 187).
KEY = "end_door"

Wall = tuple[tuple[float, float], tuple[float, float]]


def stands(s: Any) -> bool:
    """Whether ``s`` was searched with a front door on its street end."""
    return bool(getattr(getattr(getattr(s, "lot", None), "facts", None), "end_door", False))


def _ends(ring: Sequence[Sequence[float]], depth_ft: float) -> list[Wall]:
    pts = [(float(p[0]), float(p[1])) for p in ring]
    if pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) != 4:
        return []
    sides = [(pts[i], pts[(i + 1) % 4]) for i in range(4)]
    got = [w for w in sides if abs(math.dist(*w) - depth_ft) <= END_TOL_FT]
    return got if len(got) == 2 else []


def wall_of(s: Any, drawing: Mapping[str, Any] | None = None) -> tuple[Wall, tuple[float, float]] | None:
    """The end wall of the building on ``drawing`` (``s``'s own where omitted)
    that faces a street the code lets the doors face, and the way it looks
    (unit): read as :func:`flats.ingest.quadfit.drawn_door_turned` reads a long
    wall, with 20 ft of street straight out in front, within the code's angle,
    not over the parking court. The nearer the street where both ends face one.
    None where neither does."""
    from shapely.geometry import LineString

    from flats.ingest import quadfit as q

    plan = (s.drawing if drawing is None else drawing) or {}
    ring = plan.get("building")
    limit = q.door_rule(s.rules, s.design)
    if limit is None or not ring or len(ring) < 4:
        return None
    ends = _ends(ring, float(s.design.footprint.depth_ft))
    if not ends:
        return None
    lines, runs, _ = q._door_faces(s, s.lot)
    faced = q.walls_facing(ring, ends, lines, limit, runs, court=plan.get("court"))
    if not faced:
        return None
    streets = [LineString(((x1, y1), (x2, y2))) for x1, y1, x2, y2 in lines]
    streets += [LineString(r) for r in runs if len(r) >= 2]
    near = min(faced, key=lambda w: min(LineString(w).distance(line) for line in streets))
    far = next(w for w in ends if w != near)
    (ax, ay), (bx, by) = near
    (cx, cy), (dx, dy) = far
    ox, oy = (ax + bx - cx - dx) / 2.0, (ay + by - cy - dy) / 2.0
    size = math.hypot(ox, oy)
    return near, (ox / size, oy / size)


def looks(s: Any, drawing: Mapping[str, Any] | None = None) -> tuple[float, float] | None:
    """The way the street end with home 1's front door looks; None where the
    plan was not searched with one, or no end faces the street."""
    if not stands(s):
        return None
    got = wall_of(s, drawing)
    return None if got is None else (round(got[1][0], 9), round(got[1][1], 9))


def marked(lot: Any, missed: tuple[float, float]) -> Any:
    """``lot`` (and its second reading) to be searched with its doors to a side
    yard and a front door on the street end: what facing the street ``missed``
    by is kept (:attr:`flats.score.screen.LotFacts.entrance_side_fit`)."""
    facts = dataclasses.replace(lot.facts, entrance_side_fit=missed, end_door=True)
    second = None if lot.second is None else marked(lot.second, missed)
    return dataclasses.replace(lot, facts=facts, second=second)


def _asks(s: Any, lot: Any) -> bool:
    """Whether ``s`` is a finished answer held for its street-facing door in a
    place whose text takes one on the street end."""
    facts = getattr(s.lot, "facts", None)
    return (
        s.signed.colour is not flag_plan.Colour.green
        and getattr(facts, "entrance_side_fit", None) is not None
        and not facts.end_door
        and end_door.read(s.rules, s.design, corner=bool(lot.facts.corner)).passes
    )


def _proven(s: Any) -> bool:
    """Whether a GREEN ``s`` is drawn with its street end facing the street and
    its steps measured at the door there. The checks hold a plan without
    either; asked once more because GREEN rests on both."""
    return looks(s) is not None and (s.foundation or {}).get("door_face_rule") == doors.STREET_END


def shown(s: Any) -> Any:
    """``s`` with its street end on the drawing: the ``wall`` home 1's front
    door stands on, the way it ``looks`` out of the building, and the way the
    other three front doors do (``others_look``), a quarter turn from it --
    right, as seen from the street."""
    got = wall_of(s) if stands(s) else None
    if got is None:
        return s
    wall, (ox, oy) = got
    mark = {
        "wall": [[round(v, 2) for v in p] for p in wall],
        "looks": [round(ox, 4), round(oy, 4)],
        "others_look": [round(-oy, 4), round(ox, 4)],
    }
    return dataclasses.replace(s, drawing={**s.drawing, KEY: mark})


def checked(
    lot: Any,
    designs: Sequence[Any],
    got: Sequence[Any],
    *,
    again: Callable[[Any, Any], Any | None],
) -> list[Any]:
    """``got``, the lot's finished answers, each held for its street-facing door
    (:func:`_asks`) screened the whole way once more with a front door on the
    street end. That answer is taken where it is GREEN (:func:`_proven`), or
    where it fits and is YELLOW: it then says what holds the lot besides its
    door. A lot with a GREEN is never asked, so none can lose one here."""
    out = list(got)
    if lot.facts.end_door:
        return out
    for i, (design, s) in enumerate(zip(designs, out, strict=True)):
        if not _asks(s, lot):
            continue
        side = again(marked(lot, s.lot.facts.entrance_side_fit), design)
        if side is None or not (side.drawing or {}).get("fits"):
            continue
        colour = side.signed.colour
        if colour is flag_plan.Colour.green:
            if _proven(side):
                out[i] = shown(side)
        elif colour is flag_plan.Colour.yellow:
            out[i] = shown(side)
    return out


__all__ = ["KEY", "checked", "looks", "marked", "shown", "stands", "wall_of"]
