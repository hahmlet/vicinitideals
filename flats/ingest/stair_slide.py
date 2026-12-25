"""The last look for the steps' room: the plan slid a few feet, read door by
door (red-leftovers, 2026-12-16).

Where a plan's steps have no room it is stood again keeping a strip along
BOTH long faces as deep as the WORST door's steps
(:class:`flats.designs.model.StairRoom`, :class:`flats.fit.draw.StairLot`).
Uniform is the cautious side for a spot nobody has read, but the ground
under each door is read here. A building endwise to an alley on a 50 ft lot
has 3 to 5 ft across it and no strip on both sides fits, though at a spot
three feet along or two across the taller steps stand on the side with room,
or every door is low enough (1N1E13CA14100 R5: RED by 1.04 ft, clear 1.75 ft
over; 1N1E13CA01700 R5: RED by 3.57, clear 3 ft along).

So before such a lot is RED the plan is slid on its own window -- same
angle, same way round, its whole room still inside the setbacks -- and the
steps are read at each spot, nearest first. This only FINDS the spot: the
plan is then stood there through the whole screen
(:func:`flats.ingest.quadfit._foundation_one`), and what that answers is
what the lot reads. The steps' own limits are untouched.

Only a column along an alley (:attr:`flats.fit.rectangle.Fit.column`).
Elsewhere the same question was put to 303 lots RED only on their doors and
none opened (:data:`flats.ingest.passing_plan.SEARCH_RED`); that search
moves only plans with a drive beside the building, so it never saw these.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterator, Mapping, Sequence
from itertools import islice
from types import SimpleNamespace
from typing import Any

import numpy as np
import shapely
from shapely import affinity

from flats.designs.model import StairRoom
from flats.fit.draw import STAIR_TOL_FT, StairLot
from flats.foundation import cap as caps
from flats.ingest import entrance_grade
from flats.ingest import foundation_cap as fc

#: The spots read lie on this lattice, in feet: two cells of the fit's grid.
#: Finer ones opened nothing: half a foot on 1N1E13CC14900 and 06300, and a
#: quarter foot at the far edge on 1N1E08DB08700, clear 5.25 ft over but not at
#: the 5 ft where the fit's own grid stands it.
STEP_FT = 1.0
#: Spots read, at most.
READ_MAX = 60
#: How far the plan stood may be from the spot asked for, each way: half a
#: cell of the fit's grid, and the drawing's rounding.
SPOT_TOL_FT = 0.3
#: How far off square to the spot an angle may be and still be tried for it:
#: a drawing's corners are stored to a tenth of a foot (31E12DB08400, 0.11 off
#: at the plan's own angle). Whether the plan stands on the spot is read on
#: the ground.
SPOT_TURN_DEG = 0.5
#: How far off another reading's spot its plan may stand, where none stands
#: nearer: two of the fit's cells. Its yards start its grid elsewhere, and a
#: big lot's cells are a foot. Only where to look: every check reads the plan
#: where it is then drawn.
SPOT_NEAR_FT = 1.0

#: The drawing's shapes that move with the building.
_SHAPES = ("building", "court", "lane", "room")


def stand_at(ring: tuple[tuple[float, float], ...]) -> StairLot:
    """The steps' room that only a plan standing on ``ring`` leaves: the
    drawing's own strip test, on a hair of strip and the ring itself."""
    return StairLot(shapely.Polygon(ring).buffer(SPOT_TOL_FT + STAIR_TOL_FT, join_style="mitre"), 2 * STAIR_TOL_FT)


def _stands(drawing: Mapping[str, Any] | None, spot: Any) -> bool:
    ring = (drawing or {}).get("building")
    return bool(ring) and bool(drawing.get("fits")) and bool(spot.covers(shapely.Polygon(ring)))


def on_spot(s: Any, fitter: Any, first: dict[str, Any] | None, draw: Callable[..., Any]) -> dict[str, Any] | None:
    """``first``, ``s``'s own drawing, or where it stands off a spot asked for
    at any angle (:attr:`flats.designs.model.StairRoom.spot_any_angle`) the
    drawing that stands on it: ``draw`` (:func:`flats.ingest.quadfit.
    drawing_for`) at the angles square to the spot, the fit untouched, as a
    plan stood off its windows' limits is (:func:`flats.ingest.wall_openings.
    stood_elsewhere`); on the spot itself first, then within
    :data:`SPOT_NEAR_FT` of it. ``first`` where none does."""
    room = s.design.stairs
    if room is None or not room.spot_any_angle or not room.spot or fitter is None:
        return first
    if s.fit is None or s.fit.angle_deg is None:  # nothing fits: no plan of it to stand anywhere
        return first
    sides = np.diff(np.asarray(room.spot, dtype=float), axis=0)
    side = sides[int(np.argmax(np.hypot(*sides.T)))]
    way = float(np.degrees(np.arctan2(side[1], side[0])))
    turns = {g.angle_deg: abs(g.angle_deg - way) % 90.0 for g in fitter.grids}
    off = {a: min(d, 90.0 - d) for a, d in turns.items()}
    angles = sorted((a for a, d in off.items() if d <= SPOT_TURN_DEG), key=lambda a: (off[a], a))
    for near in (0.0, SPOT_NEAR_FT - SPOT_TOL_FT):
        ring = shapely.Polygon(room.spot).buffer(near, join_style="mitre") if near else shapely.Polygon(room.spot)
        spot = ring.buffer(SPOT_TOL_FT + STAIR_TOL_FT, join_style="mitre")
        if _stands(first, spot):
            return first
        asked = room.model_copy(update={"spot": tuple((float(x), float(y)) for x, y in ring.exterior.coords)})
        at = dataclasses.replace(s, design=s.design.model_copy(update={"stairs": asked}))
        for angle in angles:
            got = draw(dataclasses.replace(at, fit=dataclasses.replace(s.fit, angle_deg=angle)), fitter)
            if _stands(got, spot) and not got.get("tight"):
                return got
    return first


def _moved(drawing: dict[str, Any], dx: float, dy: float) -> dict[str, Any]:
    """``drawing`` with its plan ``dx``, ``dy`` feet over."""
    out = dict(drawing)
    for key in _SHAPES:
        if drawing.get(key):
            out[key] = [[x + dx, y + dy] for x, y in drawing[key]]
    return out


def _spots(s: Any) -> Iterator[dict[str, Any]]:
    """``s``'s drawing at every spot of the lattice its room stands inside
    the setbacks at, nearest first."""
    drawing = s.drawing
    ring = np.asarray(drawing["building"], dtype=float)
    sides = np.diff(ring, axis=0)
    along = sides[int(np.argmax(np.hypot(*sides.T)))]
    along = along / np.hypot(*along)
    over = np.array([-along[1], along[0]])
    room = shapely.Polygon(drawing["room"])
    ground = s.envelope.geom.buffer(STAIR_TOL_FT)
    x0, y0, x1, y1 = ground.bounds
    reach = int(min(x1 - x0, y1 - y0) // STEP_FT)
    moves = [(a, b) for a in range(-reach, reach + 1) for b in range(-reach, reach + 1) if a or b]
    for a, b in sorted(moves, key=lambda m: (m[0] ** 2 + m[1] ** 2, m)):
        dx, dy = STEP_FT * (a * along + b * over)
        if ground.covers(affinity.translate(room, dx, dy)):
            yield _moved(drawing, float(dx), float(dy))


def _clear(facts: Mapping[str, Any] | None) -> bool:
    """Whether the doors read at a spot fail nothing: every step with room,
    the six-step cap and the entrance's grade not over. A door near a limit
    or unread there is the whole screen's to hold."""
    if not facts or facts.get("state") in (None, caps.RED):
        return False
    if fc.stair_hits(SimpleNamespace(foundation=facts)):
        return False
    return (facts.get("entrance") or {}).get("state") != entrance_grade.OVER


def _slides(s: Any) -> bool:
    """Whether ``s`` is a drawn column plan that fails nothing but its steps'
    room."""
    drawing = s.drawing or {}
    if s.fit is None or not s.fit.column or s.envelope is None or s.envelope.geom is None:
        return False
    if not drawing.get("fits") or drawing.get("tight") or drawing.get("drive"):
        return False
    if not (drawing.get("building") and drawing.get("room")):
        return False
    return all(b.check == fc.STAIR_CHECK for x in (s.screening, s.signed) for b in x.binds)


def slid_room(plans: Sequence[Any], read: Callable[[Any], Mapping[str, Any] | None]) -> StairRoom | None:
    """The spot to stand the plan of a lot RED on its steps' room: of the
    first of ``plans`` that slides (:func:`_slides`), the nearest spot whose
    doors read clear (``read``, the cap's facts on a plan where it is drawn);
    None where no spot read is."""
    s = next((p for p in plans if _slides(p)), None)
    if s is None:
        return None
    for drawn in islice(_spots(s), READ_MAX):
        if _clear(read(dataclasses.replace(s, drawing=drawn))):
            ring = tuple((float(x), float(y)) for x, y in drawn["building"])
            kept = s.design.stairs or StairRoom()
            return kept.model_copy(update={"lot_ft": 0.0, "yard_risers": 0, "passes": fc.STAIR_PASSES, "spot": ring})
    return None


__all__ = ["READ_MAX", "SPOT_TOL_FT", "STEP_FT", "on_spot", "slid_room", "stand_at"]
