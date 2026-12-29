"""A lot held or RED on the parking's share of a street, screened once more
with that check waiting for another layout (FOLLOWUPS 577).

A code caps how much of a street's frontage parking may face (Forest Grove
FGDC 17.8.710 F.5.c, half of it). The screen reads that where the fit first
puts the plan. On a lot with one street it waits for the plan's own drawing
first (:func:`flats.ingest.quadfit.cap_deferred`); on two or more a miss was
final, though another layout keeps the cap: 16 Forest Grove lots read RED so.

Such a lot (:func:`worth_trying`) is screened the whole way again with
:func:`on` true, where

* a plan over the cap waits on any lot, whatever its streets;
* its court may be cut to the row of stalls it holds, which is then what is
  drawn, paved and counted (:func:`flats.ingest.cap_layouts.trimmed`);
* a street that bends is read line by line in listing the layouts to try;
* a plan held for the lane its drive leaves over
  (:mod:`flats.ingest.unused_lane`) has a layout with less paving looked for;
* a layout no drawing can show yet, or one left untried, is a question and not
  a miss (:func:`flats.ingest.cap_layouts.loose_keeps`), and stays one where
  the plan tried instead is RED on its steps.

A lot the first screen had RED so, and that bringing its drive in line with its
parking left YELLOW, is asked as well (FOLLOWUPS 575).

That answer is taken only where its colour is the better, so none of this can
lose a plan the first screen found, nor change a lot it left GREEN. Nothing is
waived: the second screen asks every check of the plan it keeps."""

from __future__ import annotations

import contextlib
import contextvars
import dataclasses
from collections.abc import Callable, Iterator, Sequence
from typing import Any

from flats.fit.searches import Work
from flats.ingest import foundation_cap as fc
from flats.ingest import held_plan, unused_lane

#: The checks a cap on parking along a street frontage is.
CAPS = frozenset({"parking_frontage_share", "parking_frontage_width"})
#: What a lot YELLOW on such a cap is held for: a layout left untried, or the
#: lane of its drive.
HELD = frozenset({"MEASURE-PARKING-LAYOUT", unused_lane.FLAG})
#: Misses no layout answers.
STUCK = frozenset({
    "use", "min_lot_area_sqft", "min_lot_width_ft", "max_lot_depth_ratio", "density_du_per_acre", "min_height_ft",
    "roof_pitch", "far", "coverage_pct", "impervious_pct", "landscaped_pct", "mapped_open_space",
    "public_sewer_service", "historic_listed",
})

_ON: contextvars.ContextVar[bool] = contextvars.ContextVar("cap_waits", default=False)


def on() -> bool:
    """Whether this is the second screen."""
    return _ON.get()


@contextlib.contextmanager
def waiting() -> Iterator[None]:
    """The second screen, inside."""
    token = _ON.set(True)
    try:
        yield
    finally:
        _ON.reset(token)


def _missed(s: Any) -> list[frozenset[str]]:
    """The checks ``s`` misses, and each of its two forms where it holds them."""
    forms = [f for f in (s.forms or {}).values() if isinstance(f, dict)]
    return [
        frozenset(b.check for b in s.signed.binds),
        *(frozenset(b["check"] for b in f.get("binds") or ()) for f in forms),
    ]


def worth_trying(s: Any, streets: int) -> bool:
    """Whether another layout might better ``s``, a finished answer on a lot of
    so many ``streets`` a cap reads (none where the zone has no cap): held on the cap; or RED in a form no fixed miss stops,
    on the cap, or on two streets or more on its steps with a plan that fits
    (the cap may have chosen it)."""
    rank = held_plan.rank(s)
    if rank == held_plan.GREEN or not streets:
        return False
    if rank:
        return bool(HELD & {f.code for f in s.signed.flags})
    live = [m for m in _missed(s) if m and not m & STUCK]
    return any(m & CAPS for m in live) or (
        streets > 1 and any(m & {fc.CHECK, fc.STAIR_CHECK} and "fit_ft" not in m for m in live)
    )


def checked(
    lot: Any,
    designs: Sequence[Any],
    got: Sequence[Any],
    *,
    again: Callable[[Any, Any], Any | None],
    streets: Callable[[Any], int],
    first: Sequence[Any] = (),
) -> list[Any]:
    """``got``, a lot's finished answers, each :func:`worth_trying` screened
    again (``again``, one design the whole way) with the cap waiting, and that
    answer taken where its colour is the better. ``first`` is what each was
    before the drive was tried nearer its parking: one RED and worth trying
    then still is, short of GREEN."""
    before = {f.design.key: f for f in first if not held_plan.rank(f)}

    def asked(s: Any) -> bool:
        was = before.get(s.design.key)
        return worth_trying(s, streets(s)) or (
            was is not None and 0 < held_plan.rank(s) < held_plan.GREEN and worth_trying(was, streets(was))
        )

    def afresh(x: Any) -> Any:
        return dataclasses.replace(x, searches=x.searches.afresh("cap waits", work=work))

    out = []
    for s in got:
        if asked(s):
            work = Work()
            here = dataclasses.replace(afresh(lot), second=lot.second and afresh(lot.second))
            design = next((d for d in designs if d.key == s.design.key), s.design)
            with waiting():
                found = again(here, design)
            if found is not None and held_plan.rank(found) > held_plan.rank(s):
                s = found
        out.append(s)
    return out


__all__ = ["CAPS", "HELD", "STUCK", "checked", "on", "waiting", "worth_trying"]
