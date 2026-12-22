"""A plan whose drawn parking court stands in a front yard, stood at another
spot the fit allows whose court stands clear of every one (FOLLOWUPS 142;
sizer lead 4, PARKING-COURT-FRONT-YARD).

Parking in the front yard is a hard limit (rulings.yaml
``2026-11-08-no-front-yard-parking-silent-codes``): a plan whose final
drawing stands its court there is held out of GREEN. The first drawing takes
the nearest window whose court is clear, and :func:`flats.ingest.quadfit.
court_turned` tries a few other angles, but neither moves a court fed off a
corner's side street -- its drive is one the drawing does not place, so it is
never stood back from the street (:func:`flats.fit.draw._place`'s
``yard_moves``) -- and the turn reads one window an angle. Since
:mod:`flats.ingest.side_drive` proves that drive, such a plan can be stood
wherever a drive is proven.

:func:`court_yard_placed` lists the other spots the fit allows, the listing
holding only courts that stand clear, and takes the first, nearest the
street, that :func:`flats.ingest.quadfit.court_in_front_yard` -- the hold's
own reading, every one of its three limits: between the building and a front
line, ahead of a building line, inside the parking setback -- reads clear,
its way in proven, through the whole chain again and no worse in anything
(:func:`flats.ingest.wall_openings.stood_elsewhere`). Which street lines are
fronts is not read here: the hold's own lines are used, as the city's code
names them (:func:`flats.ingest.quadfit.court_yard_lines`). Where none is
found the plan keeps its drawing and its hold.

A through lot is left alone: whether a court facing its back street is YELLOW
or RED waits on Steph (FOLLOWUPS 142).

The hold is read again at the end of the chain on the drawing finally kept
(:func:`flats.ingest.quadfit.court_yard_checked`), so a later step that
stands the plan elsewhere again brings it back. A plan stood elsewhere is
marked ``door_moved`` as :mod:`flats.ingest.door_spot`'s are: where it does
not end GREEN the plan as first drawn is read too, and the better colour kept.
"""

from __future__ import annotations

import dataclasses
from typing import Any


def through_lot(lot: Any) -> bool:
    """Whether the lot runs street to street, or was not read as not doing so."""
    return lot.observed.get("through_lot") is not False


def court_yard_placed(
    s: Any,
    lot: Any,
    fitter: Any,
    terrain: Any,
    *,
    rules: Any,
    policy: Any,
    relief: Any,
    step_deg: float,
    roads: Any,
) -> Any:
    """``s``, or the same plan stood where its court is clear of every front
    yard and its way in is proven, where the drawn court is not (module
    docstring). Called after :func:`flats.ingest.door_spot.court_end_placed`."""
    from flats.ingest import door_spot
    from flats.ingest import quadfit as q
    from flats.ingest.wall_openings import _red, stood_elsewhere

    if not door_spot._PLACING.get() or s.facts is None or fitter is None or _red(s):
        return s
    if not q.court_in_front_yard(s) or through_lot(lot):
        return s
    doors_ok = not door_spot._doors_turned(s)
    end_ok = door_spot._court_end_clear(s)

    def keep(at: Any, drawn: dict[str, Any]) -> bool:
        if q.court_in_front_yard(at, drawn):
            return False
        if doors_ok and door_spot._doors_turned(at, drawn):
            return False
        return not end_ok or door_spot._court_end_clear(at, drawn)

    moved = stood_elsewhere(
        s, lot, fitter, terrain, keep, rules=rules, policy=policy, relief=relief,
        step_deg=step_deg, roads=roads, side_fed=True,
    )
    return s if moved is None else dataclasses.replace(moved, door_moved=True)


__all__ = ["court_yard_placed", "through_lot"]
