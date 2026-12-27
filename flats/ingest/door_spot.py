"""Two holds a drawing can lift by standing the plan in another spot the fit
allows: the doors drawn off every street, and a side-street court whose end
misses the side street.

**The doors (sizer lead 3, ENTRANCE-DRAWN).** Where the code makes the front
doors face a street (:func:`flats.score.paper.door_limit`; rulings.yaml
``2026-11-08-no-porch-end-door``), the fit stands the pod's door face along a
street direction, but the window the drawing takes -- nearest the named front
-- can put the building end-on to that front, its doors lined up with a side
street far across the lot (rel4 move-read finding 2;
:func:`flats.ingest.quadfit.drawn_door_turned`). The screen holds such a plan
YELLOW (``entrance_drawn_turned``, ENTRANCE-DRAWN): no drawing shows the doors
toward a street. :func:`doors_placed` lists the other spots the fit allows
and takes the first, nearest the street, whose building does hold its doors
toward a street the lot touches (:func:`flats.ingest.quadfit.
_doors_face_a_street`, the same reading the hold makes), its way in proven,
through the whole chain again and no worse in anything
(:func:`flats.ingest.wall_openings.stood_elsewhere`). Where none is found the
plan keeps its drawing and its hold: a search that found nothing has not
shown the pod fits only turned, so the side-door flag (rulings.yaml
``2026-11-10-side-door-fit-yellow``) is not raised on it; both are YELLOW.

**The court's end (sizer lead 5, ACCESS-COURT-END).** A corner court reached
straight off the side street (:func:`flats.score.paper.side_street_fed`) is
held YELLOW where its drawn aisle, run across the lot, meets that street's
line along less than the narrowest drive allowed
(:func:`flats.ingest.quadfit.court_end_checked`). The flag's own path names
the answer: the court stood where the street meets the lot.
:func:`court_end_placed` lists the other spots and takes the first whose
drive is proven to the street the code names (:func:`flats.ingest.side_drive.
proved`: its width, the lot's own ground, the corner kept clear, the court's
street yard, the city's driveway spacing) and whose court's end the hold
then reads as reaching it, through the whole chain again and no worse. The
plan is marked moved, so the end of the chain proves the drive again on the
drawing finally kept (:func:`flats.ingest.side_drive.settled`).

Neither spot may bring the other hold back: a court-end spot whose doors turn
off every street, where the first drawing's did not, is passed over, and a
door spot whose court's end misses where the first drawing's met is too.
Both steps run before anything else reads the drawing again (the drive's gap
to a lot line, the planted strip, the walls' openings, the porch distance, the
plan's distance from the street), so each of those measures the spot kept.
The holds themselves are still read at the end of the chain on the drawing
finally kept (:func:`flats.ingest.quadfit.entrance_drawn_checked`,
:func:`flats.ingest.quadfit.court_end_checked`): a later step that stands the
plan elsewhere again brings the hold back with it. Nothing here moves a lot
toward GREEN on a reading; only a drawing that shows the plan standing lifts
a hold.

A plan either step stood elsewhere is marked (:attr:`flats.ingest.quadfit.
Screened.door_moved`): where it is not GREEN after the foundation's searches,
:func:`flats.ingest.quadfit.foundation_checked` reads the plan as first drawn
too, whole, with both steps off (:func:`placing_off`), and keeps the better
colour. A spot no worse at this step can still read worse at the end (the
doors' steps toward the street over the six-step cap: 1S122CD08900 went RED
where its first plan was YELLOW on the doors alone), and a plan that fits
turned is YELLOW (rulings.yaml ``2026-11-10-side-door-fit-yellow``), not RED.
"""

from __future__ import annotations

import contextlib
import contextvars
import dataclasses
from collections.abc import Iterator
from typing import Any

#: Whether the two steps may stand a plan elsewhere. Switched off for
#: :func:`flats.ingest.quadfit.foundation_checked`'s reading of the plan as
#: first drawn.
_PLACING: contextvars.ContextVar[bool] = contextvars.ContextVar("door_spot_placing", default=True)


@contextlib.contextmanager
def placing_off() -> Iterator[None]:
    """Screen with neither step standing a plan elsewhere."""
    token = _PLACING.set(False)
    try:
        yield
    finally:
        _PLACING.reset(token)


def _at(at: Any, drawn: dict[str, Any]) -> Any:
    return dataclasses.replace(at, drawing=drawn)


def _court_end_clear(s: Any, drawn: dict[str, Any] | None = None) -> bool:
    """Whether the court's end meets what feeds it on ``drawn`` (``s``'s own
    drawing where omitted): :func:`flats.ingest.quadfit.court_end_source`."""
    from flats.ingest import quadfit as q

    here = s if drawn is None else _at(s, drawn)
    return q.court_end_source(here) is None


def _doors_turned(s: Any, drawn: dict[str, Any] | None = None) -> bool:
    """Whether ``drawn`` (``s``'s own where omitted) stands the doors off
    every street the code lets them face, where the code makes them face one
    (:func:`flats.score.paper.drawn_door_limit`), or its street end off every
    one where a front door stands on it (:func:`flats.ingest.end_door.stands`);
    False where no such rule binds."""
    from flats.ingest import end_door
    from flats.ingest import quadfit as q
    from flats.score.paper import drawn_door_limit

    if drawn_door_limit(s.rules, s.design) is None and not end_door.stands(s):
        return False
    return q.drawn_door_turned(s, drawn)


def _stood(s: Any, lot: Any, fitter: Any, terrain: Any, keep: Any, **kw: Any) -> Any | None:
    from flats.ingest.wall_openings import stood_elsewhere

    return stood_elsewhere(s, lot, fitter, terrain, keep, side_fed=True, keep_first=True, **kw)


def doors_placed(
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
    """``s``, or the same plan stood where its drawn doors face a street,
    where the code makes them face one and the drawing does not (module
    docstring). Called after the flatter spot."""
    from flats.ingest import quadfit as q
    from flats.ingest import side_drive
    from flats.ingest.wall_openings import _red

    if not _PLACING.get() or s.facts is None or fitter is None or _red(s) or not _doors_turned(s):
        return s
    court_ok = _court_end_clear(s)

    street = q._street_lines(lot)

    def keep(at: Any, drawn: dict[str, Any]) -> bool:
        if _doors_turned(at, drawn):
            return False
        if court_ok and not _court_end_clear(at, drawn):
            return False
        # A lane's way in is asked here too, not only after: the search
        # verifies the first few spots kept, and a facing spot whose lane
        # meets no street is no plan (:func:`flats.ingest.flatter._drive_clear`).
        return not drawn.get("lane") or side_drive.with_way_in(drawn, at, street) is not None

    moved = _stood(
        s, lot, fitter, terrain, keep, rules=rules, policy=policy, relief=relief,
        step_deg=step_deg, roads=roads,
    )
    return s if moved is None else dataclasses.replace(moved, door_moved=True)


def court_end_placed(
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
    """``s``, or the same plan stood where its side-street court's drive is
    proven and its end meets the street, where the drawn court's end does
    not (module docstring). Called after :func:`doors_placed`."""
    from flats.ingest import quadfit as q
    from flats.ingest import side_drive
    from flats.ingest.wall_openings import _red

    if not _PLACING.get() or s.facts is None or fitter is None or _red(s):
        return s
    feed = q.court_end_feed(s)
    if feed is None or feed[0] != "street" or not side_drive.side_fed(s):
        return s
    if _court_end_clear(s):
        return s
    doors_ok = not _doors_turned(s)

    def keep(at: Any, drawn: dict[str, Any]) -> bool:
        if side_drive.KEY not in drawn or not _court_end_clear(at, drawn):
            return False
        return not doors_ok or not _doors_turned(at, drawn)

    moved = _stood(
        s, lot, fitter, terrain, keep, rules=rules, policy=policy, relief=relief,
        step_deg=step_deg, roads=roads,
    )
    return s if moved is None else dataclasses.replace(side_drive.marked(moved), door_moved=True)


__all__ = ["court_end_placed", "doors_placed", "placing_off"]
