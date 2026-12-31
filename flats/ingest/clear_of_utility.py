"""A plan whose building stands on a public pipe, or at a power line, stood
clear of it (FOLLOWUPS 514).

:func:`checked` is the last thing the screen does with a lot: it reads the plan
the row will show against :class:`flats.geom.utility_ground.Reading`. A plan
that stands clear is the answer, untouched. One that does not is all of the
screen once more with that ground closed to the building, two ways:

* ``building`` -- only the building keeps off it: the drive and the court may
  cross it, as they may on the ground (:func:`flats.fit.draw._ways`), at the
  angle the fit chose;
* ``room`` -- the building, the drive beside it and what of the court the yards
  leave no other room for all keep off it, at every angle.

The first whose colour is no worse, and whose own shown plan is clear, is the
answer. Where neither is, the lot keeps its plan and is YELLOW with the flag
(rulings.yaml ``2026-12-24-building-clear-of-pipes-and-power-lines``, a
coordinator call): **never RED for this alone**, since the owner of a pipe or
line may move it or allow the building, and never GREEN. A RED lot is RED on
something else and is left as it is.

A drive or a parking court may stand under a high-voltage line, and a GREEN
whose does says so (:func:`noted`). Under Bonneville Power's it may not without
Bonneville's own approval, so there the paving is moved off as the building is,
and the lot is YELLOW where it cannot be (Steph 2026-12-24, rulings.yaml
``2026-12-24-parking-under-power-lines``).

An easement a city draws from its recorded papers is ground of the same sort
(FOLLOWUPS 646, rulings.yaml ``2026-12-30-building-in-a-recorded-easement-
coordinator-call``): the building moves off it, or the lot is YELLOW until it is
read. Paving may cross most of them, and a GREEN whose does says so
(:func:`noted_recorded`); not one that keeps trees or ground as they are, or
that gives a neighbour the way across, where it is moved off as Bonneville's is.

A main power line on ordinary poles (FOLLOWUPS 637, rulings.yaml ``2026-12-31-
building-clear-of-main-power-lines-coordinator-call``) is asked one way more:

* ``mirrored`` -- the plan the lot has, stood at any other spot clear of that
  ground, its drive on the lot's other side too
  (:func:`flats.ingest.drive_elsewhere.spot_checked`).

Such a line often runs along one side or the back of a lot, and the fit draws
the drive on one side alone.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Sequence
from typing import Any

from flats.geom.utility_maps import APPROVAL, HOLD, RECORDED, WIRE
from flats.ingest import held_plan
from flats.score import flags as flag_plan

BUILDING = "building"
ROOM = "room"
WAYS = (BUILDING, ROOM)
MIRRORED = "mirrored"

PIPE_FLAG = "PIPE-UNDER-BUILDING"
PIPE_REASON = "PIPE_UNDER_BUILDING"
POWER_FLAG = "POWER-LINE-AT-BUILDING"
POWER_REASON = "POWER_LINE_AT_BUILDING"
#: A main line on ordinary poles (FOLLOWUPS 637).
WIRE_FLAG = "MAIN-LINE-AT-BUILDING"
WIRE_REASON = "MAIN_LINE_AT_BUILDING"
#: What kind of ground each flag is for.
APPROVAL_FLAG = "POWER-LINE-APPROVAL"
APPROVAL_REASON = "POWER_LINE_APPROVAL"
NOTE_FLAG = "POWER-LINE-OVER-PAVING"
#: An easement drawn from a recorded paper (FOLLOWUPS 646).
RECORDED_FLAG = "RECORDED-EASEMENT-AT-BUILDING"
RECORDED_REASON = "RECORDED_EASEMENT_AT_BUILDING"
RECORDED_PAVING_FLAG = "RECORDED-EASEMENT-AT-PAVING"
RECORDED_PAVING_REASON = "RECORDED_EASEMENT_AT_PAVING"
RECORDED_NOTE_FLAG = "RECORDED-EASEMENT-CROSSED"
#: A GREEN with no water, storm or sewer map by it (FOLLOWUPS 533): a note.
UNMAPPED_FLAG = "PIPE-MAP-NOT-HELD"
RULING = (
    "rulings.yaml 2026-12-24-building-clear-of-pipes-and-power-lines (coordinator call): "
    "yellow where no other plan clears it, never red for this alone"
)
PAVING_RULING = "rulings.yaml 2026-12-24-parking-under-power-lines (Steph)"
RECORDED_RULING = "rulings.yaml 2026-12-30-building-in-a-recorded-easement-coordinator-call"
WIRE_RULING = "rulings.yaml 2026-12-31-building-clear-of-main-power-lines-coordinator-call"
_HELD = (
    (PIPE_FLAG, PIPE_REASON, ("main", "easement"), RULING),
    (POWER_FLAG, POWER_REASON, ("power", "tower"), RULING),
    (WIRE_FLAG, WIRE_REASON, (WIRE,), WIRE_RULING),
    (APPROVAL_FLAG, APPROVAL_REASON, (APPROVAL,), PAVING_RULING),
    (RECORDED_FLAG, RECORDED_REASON, (RECORDED,), RECORDED_RULING),
    (RECORDED_PAVING_FLAG, RECORDED_PAVING_REASON, (HOLD,), RECORDED_RULING),
)


def closed(lot: Any, way: str) -> Any:
    """``lot``, in each of its readings, with that ground closed ``way`` and
    nothing held from the screen before."""
    def off(one: Any) -> Any:
        return dataclasses.replace(one, utility_closed=way, searches=one.searches.afresh("closed", way))

    return dataclasses.replace(off(lot), second=lot.second and off(lot.second))


def building_off(lot: Any) -> Any:
    """The ground closed to the building alone, for the lot's
    :meth:`~flats.fit.searches.Searches.fitter`; None on a lot not :func:`closed`.
    With it the strip closed for homes' windows
    (:func:`flats.ingest.home_windows.closed`)."""
    off = lot.utility.building_off if lot.utility_closed in WAYS and lot.utility is not None else None
    strip = getattr(lot, "windows_closed", None)
    return strip if off is None else off if strip is None else off.union(strip)


def placing(lot: Any, fitter: Any) -> Any:
    """``fitter`` as a plan is stood elsewhere with it: on a lot closed
    :data:`MIRRORED`, no window with the building on that ground is listed. The
    lot's own fit is as it was, so there is a plan to stand elsewhere."""
    if fitter is None or getattr(lot, "utility_closed", "") != MIRRORED or lot.utility is None:
        return fitter
    return fitter.closed_to(lot.utility.building_off)


def on_ground(s: Any, lot: Any, shown: Callable[[Any], Any]) -> bool:
    """Whether ``s``'s plan stands on that ground of a lot closed :data:`MIRRORED`."""
    return bool((s.drawing or {}).get("fits")) and bool(lot.utility.stands_on(shown(s.drawing)))


def room(lot: Any, env: Any) -> Any:
    """``env`` (:class:`flats.ingest.quadfit.Envelope`) less the ground nothing
    stands on, and less the building's too where the lot is closed that way."""
    if not lot.utility_closed or lot.utility is None:
        return env
    paving, all_off = lot.utility.paving_off, lot.utility.building_off
    if lot.utility_closed != ROOM:
        all_off = paving

    def less(geom: Any, off: Any) -> Any:
        return geom if geom is None or off is None else geom.difference(off)

    return dataclasses.replace(
        env, geom=less(env.geom, all_off), ground=less(env.ground, paving), side_ground=less(env.side_ground, paving)
    )


def held(s: Any, on: Sequence[tuple[Any, str]]) -> Any:
    """``s`` with a flag for each kind of thing its plan stands ``on``, YELLOW
    where it was GREEN."""
    from flats.score.screen import Triage

    def hold(x: Any) -> Any:
        for code, reason, kinds, ruling in _HELD:
            words = list(dict.fromkeys(w for p, w in on if p.kind in kinds))
            if not words or any(f.code == code for f in x.flags):
                continue
            flag = flag_plan.Flag(code, flag_plan.LOT, reason, source=f"{'; '.join(words)} -- {ruling}")
            x = dataclasses.replace(
                x,
                triage=Triage.yellow if x.triage is Triage.green else x.triage,
                flags=(*x.flags, flag),
                reasons=x.reasons if reason in x.reasons else (*x.reasons, reason),
            )
        return x

    return dataclasses.replace(s, screening=hold(s.screening), signed=hold(s.signed))


def noted(s: Any, on: Sequence[str]) -> Any:
    """``s`` with a note of the lines its paving stands under, ``on``, where it
    is GREEN. The colour does not move."""
    from flats.score.screen import POWER_OVER_PAVING_NOTED

    if not on or held_plan.rank(s) != held_plan.GREEN:
        return s
    flag = flag_plan.Flag(
        NOTE_FLAG, flag_plan.LOT, POWER_OVER_PAVING_NOTED, source=f"{'; '.join(on)} -- {PAVING_RULING}"
    )

    def add(x: Any) -> Any:
        return dataclasses.replace(x, flags=(*x.flags, flag))

    return dataclasses.replace(s, screening=add(s.screening), signed=add(s.signed))


def noted_recorded(s: Any, on: Sequence[str]) -> Any:
    """``s`` with a note of the recorded easements its paving crosses, ``on``,
    where it is GREEN (FOLLOWUPS 646). The colour does not move."""
    from flats.score.screen import RECORDED_EASEMENT_NOTED

    if not on or held_plan.rank(s) != held_plan.GREEN:
        return s
    flag = flag_plan.Flag(
        RECORDED_NOTE_FLAG, flag_plan.LOT, RECORDED_EASEMENT_NOTED, source=f"{'; '.join(on)} -- {RECORDED_RULING}"
    )

    def add(x: Any) -> Any:
        return dataclasses.replace(x, flags=(*x.flags, flag))

    return dataclasses.replace(s, screening=add(s.screening), signed=add(s.signed))


def unmapped(s: Any, maps: Sequence[str]) -> Any:
    """``s`` with a note of the pipe ``maps`` (water, storm, sewer) that
    measured nothing by the lot, where it is GREEN (FOLLOWUPS 533). The colour
    does not move and nothing is screened again."""
    from flats.score.screen import PIPE_MAP_NOT_HELD

    if not maps or held_plan.rank(s) != held_plan.GREEN:
        return s
    flag = flag_plan.Flag(
        UNMAPPED_FLAG, flag_plan.LOT, PIPE_MAP_NOT_HELD,
        source=f"no {' or '.join(maps)} pipe map measured the lot: none is held for its place, or its edge is past it",
    )

    def add(x: Any) -> Any:
        return x if any(f.code == UNMAPPED_FLAG for f in x.flags) else dataclasses.replace(x, flags=(*x.flags, flag))

    return dataclasses.replace(s, screening=add(s.screening), signed=add(s.signed))


def checked(
    lot: Any,
    designs: Sequence[Any],
    got: Sequence[Any],
    *,
    again: Callable[[Any, Any], Any | None],
    shown: Callable[[Any], Any],
) -> list[Any]:
    """``got``, the lot's finished answers, each clear of the ground a pipe or
    a power line keeps a building off, or held (module docstring). ``again``
    screens one design on another reading of the lot, the whole way; ``shown``
    is a drawing as the row stores it."""
    ground = lot.utility
    if lot.utility_closed:
        return list(got)
    gaps = tuple(getattr(lot, "pipe_maps_missing", ()) or ())
    if ground is None:
        return [unmapped(x, gaps) for x in got]

    def one(s: Any) -> Any:
        if not held_plan.rank(s):
            return s
        on = ground.stands_on(shown(s.drawing))
        if not on:
            return s
        design = next((d for d in designs if d.key == s.design.key), s.design)
        for way in (*WAYS, MIRRORED) if any(p.kind == WIRE for p, _ in on) else WAYS:
            found = again(closed(lot, way), design)
            if (
                found is not None
                and held_plan.rank(found) >= held_plan.rank(s)
                and not ground.stands_on(shown(found.drawing))
            ):
                return found
        return held(s, on)

    def said(s: Any) -> Any:
        plan = shown(s.drawing)
        return unmapped(noted_recorded(noted(s, ground.over_paving(plan)), ground.over_recorded(plan)), gaps)

    return [said(x) for x in map(one, got)]


__all__ = [
    "APPROVAL_FLAG",
    "APPROVAL_REASON",
    "BUILDING",
    "MIRRORED",
    "NOTE_FLAG",
    "PIPE_FLAG",
    "PIPE_REASON",
    "POWER_FLAG",
    "POWER_REASON",
    "RECORDED_FLAG",
    "RECORDED_NOTE_FLAG",
    "RECORDED_PAVING_FLAG",
    "RECORDED_PAVING_REASON",
    "RECORDED_REASON",
    "ROOM",
    "UNMAPPED_FLAG",
    "WAYS",
    "WIRE_FLAG",
    "WIRE_REASON",
    "building_off",
    "checked",
    "closed",
    "held",
    "noted",
    "noted_recorded",
    "on_ground",
    "placing",
    "room",
    "unmapped",
]
