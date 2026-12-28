"""A lot RED once its lot line has moved to the edge of a neighbour's driveway
or a private road, looked at once more on the lot as the map draws it
(FOLLOWUPS 568).

Where the code runs the yards from the easement the bridge moves the lot line
to the way's edge (:func:`flats.geom.others_way.cut`), and the plan is then
looked for on the smaller lot alone. The search asks for a rectangle as wide as
the building, its lane and its court together, so the smaller lot can miss it
although the plan the whole lot shows stands clear of the way: only the end of
its parking lay on the way, and the parking runs further than it has to. Such a
RED is not a proven miss.

So a lot still RED after every search, on nothing but where its plan stands, is
screened once more with its line where the map draws it, on the sizes of the
smaller lot, and that plan is kept only where

* the building stands clear of the way and of the yard the moved line keeps
  beside it, and of everything else the smaller lot's building ground leaves out;
* the court does too, as drawn, slid along the building or trimmed to the run
  the fit asked for (:func:`flats.ingest.shared_drive.clear_of`), on ground the
  smaller lot lets a court stand on;
* neither the lane nor the drive to it touches a neighbour's driveway. They may
  cross a private road, whose use is assumed (rulings.yaml
  2026-12-05-private-road-right-assumed).

It is YELLOW then, never GREEN (:func:`flats.ingest.held_plan.held_over`): the
way was measured off an aerial and the parking in the drawing was moved by us,
not found by a search.

A lot that stays RED says how far off it is by its nearest plan, not by the one
the search ended on (:func:`nearest`): each reading of the lot, the building
each way round, and the whole lot's plan where its parking and drive clear the
way and the building alone stands in the yard. That changes the number, never
the colour, and never which standard is missed.
"""

from __future__ import annotations

import dataclasses
import functools
from collections.abc import Callable, Iterable, Iterator, Mapping
from typing import Any

from flats.designs.model import Orientation
from flats.fit.rectangle import only_orientation
from flats.geom import others_way
from flats.ingest import held_plan
from flats.ingest.shared_drive import _least_ft, _poly, clear_of

#: How the doubt reads in the flag.
DOUBT = (
    "it is drawn on the lot as the map shows it, clear of {ways} and of the yard beside it, and that way was "
    "measured on an aerial photo"
)
#: The checks that say how far, in feet, a plan is from fitting.
FIT = frozenset({"fit_ft", "fit_across_ft"})
#: A miss nearer by less than this many feet is the same miss.
NEARER_FT = 0.05

Again = Callable[[Any, Any], "Any | None"]
Drives = Callable[[Any, Mapping[str, Any]], Iterable[Any]]


def _binds(s: Any) -> frozenset[str]:
    return frozenset(b.check for x in (s.screening, s.signed) for b in x.binds)


def _join(parts: Iterable[Any]) -> Any:
    import shapely

    return shapely.union_all([p for p in parts if p is not None and not p.is_empty])


def _less(whole: Any, cut: Any) -> Any:
    """What of ``whole`` the smaller lot leaves out; None where either is unread."""
    return None if whole is None or cut is None else whole.difference(cut)


def _whole(s: Any, lot: Any, again: Again, drives: Drives) -> tuple[Any | None, float | None]:
    """The plan ``again`` finds on the lot as the map draws it, as it may take
    ``s``'s place, and None; or None and how far, in feet, its building stands
    in the ground shut to it, where that is all that is wrong with it."""
    found = again(lot.uncut, s.design)
    if found is None or not held_plan.rank(found) or found.envelope is None or s.envelope is None:
        return None, None
    way = lot.others_way
    built = _less(found.envelope.geom, s.envelope.geom)
    parked = _less(found.envelope.ground, s.envelope.ground)
    building = _poly((found.drawing or {}).get("building"))
    if built is None or parked is None or building is None:
        return None, None
    strips = _join([way.off, *(m.strip for m in way.moved)])
    plan = clear_of(
        # Of the building only the way itself is asked here; its yard below.
        found.drawing, _join([strips, parked]).difference(building.buffer(0.01)), s.envelope.ground, _least_ft(found.fit)
    )
    if plan is None:
        return None, None
    shut = others_way.Reading(
        off=strips, no_drive=_join([way.no_drive, *(m.strip for m in way.moved if not m.crossable)]) or None
    )
    on = others_way.standing({**plan, "building": None}, shut, lambda: drives(found, plan))
    if on:
        return None, None
    ground = _join([strips, built, *(m.keep for m in way.moved)])
    stands_in = building.intersection(ground)
    if stands_in.area <= others_way.TOL_SQFT:
        doubt = DOUBT.format(ways=" and ".join(way.taken))
        return held_plan.held_over(dataclasses.replace(found, lot=s.lot, drawing=plan), s, doubt), None
    return None, _depth_ft(stands_in, lot.uncut.lot_geom.difference(ground))


def _depth_ft(part: Any, free: Any) -> float | None:
    """How far ``part``, of the building, reaches into the ground it stands in:
    its farthest corner from ``free``."""
    import shapely
    from shapely.geometry import Point

    if free.is_empty:
        return None
    return max(free.distance(Point(x, y)) for x, y in shapely.get_coordinates(part))


def _missed_ft(s: Any) -> float | None:
    """How many feet ``s`` is from fitting; None where it is RED on more than
    the fit, or on none of it."""
    if not s.signed.binds or not _binds(s) <= FIT:
        return None
    return max(float(b.shortfall or 0.0) for x in (s.screening, s.signed) for b in x.binds)


def _readings(lot: Any) -> Iterator[Any]:
    """``lot`` on each of its readings, as if it were the only one."""
    yield dataclasses.replace(lot, second=None, uncut=None)
    if lot.second is not None:
        yield dataclasses.replace(lot.second, uncut=None)


def _by(s: Any, short_ft: float) -> Any:
    """``s``, its fit short by ``short_ft`` and nothing else about it changed."""

    def one(c: Any) -> Any:
        if c is None or c.check != "fit_ft":
            return c
        if hasattr(c, "slack"):
            return dataclasses.replace(c, observed=c.threshold - short_ft, slack=-short_ft)
        return dataclasses.replace(c, observed=c.threshold - short_ft, shortfall=short_ft)

    def view(x: Any) -> Any:
        return dataclasses.replace(
            x, checks=tuple(map(one, x.checks)), binding=tuple(map(one, x.binding)),
            binds=tuple(map(one, x.binds)), fit_slack_ft=-short_ft,
        )

    return dataclasses.replace(s, screening=view(s.screening), signed=view(s.signed))


def nearest(s: Any, lot: Any, again: Again, short_ft: float | None = None) -> Any:
    """``s``, RED on the fit alone, or the RED that comes nearest to fitting:
    each reading of ``lot`` with the building each way round, one missing no
    standard ``s`` does not. ``short_ft`` is how far off the whole lot's plan
    is (:func:`_whole`), where that is nearer than them all."""
    least = _missed_ft(s)
    if least is None:
        return s
    best = s
    for here in _readings(lot):
        for way in Orientation:
            with only_orientation(way):
                other = again(here, s.design)
            miss = None if other is None or held_plan.rank(other) else _missed_ft(other)
            if miss is not None and miss < least - NEARER_FT and _binds(other) <= _binds(s):
                best, least = dataclasses.replace(other, lot=s.lot), miss
    if short_ft is not None and short_ft < least - NEARER_FT and _binds(best) == {"fit_ft"}:
        best = _by(best, short_ft)
    return best


def checked(s: Any, lot: Any, *, placed: frozenset[str], again: Again, drives: Drives) -> Any:
    """``s``, the finished answer on ``lot``; where it is RED and a way was
    taken off the lot, the whole lot's plan held YELLOW where it stands clear
    of the way, or the RED with its smallest miss (module docstring).
    ``placed`` are the checks where the plan stands decides: a lot too small or
    too narrow without the way is RED whatever stands on it. ``again(lot,
    design)`` is every search there is; ``drives(s, plan)`` the runs ``plan``
    needs from a street to its parking."""
    way = lot.others_way
    if held_plan.rank(s) or not way.taken or way.hold or not s.signed.binds:
        return s
    short_ft = None
    if lot.uncut is not None and way.moved and _binds(s) <= placed:
        kept, short_ft = _whole(s, lot, functools.partial(_alone, again), drives)
        if kept is not None:
            return kept
    return nearest(s, lot, again, short_ft)


def _alone(again: Again, lot: Any, design: Any) -> Any | None:
    return again(dataclasses.replace(lot, uncut=None), design)


__all__ = ["DOUBT", "FIT", "checked", "nearest"]
