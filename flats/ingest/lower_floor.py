"""A lot RED on its steps alone, read with the floor set lower into the slope
(FOLLOWUPS 528).

Steph 2026-12-24 (rulings.yaml ``2026-12-24-lower-floor-green-with-flags``,
``2026-12-24-lower-floor-24-inches``): the slab may stand lower, with a low wall
on the uphill side, and a lot that opens that way and passes everything else is
GREEN with flags; 6, 12, 18, then 24 in, the least that works kept.

So where every answer of a lot is RED, and one is bound on nothing but its
steps -- too many at a door, or no room for them (:func:`flats.ingest.
steps_elsewhere.held_alone`) -- the lot is screened again, the whole way, once a
depth: the building stood wherever the screen looks, its steps, the wall and the
steps up read on the dug ground (:mod:`flats.foundation.lowered`,
:mod:`flats.ingest.low_wall`). The first depth that is GREEN is kept; with none,
the first YELLOW one within the six steps, else the
first YELLOW one at all (coordinator reading, from Steph 2026-11-03
``2026-11-03-green-plan-beats-yellow-preferred``). Else the RED stands, object for
object. A lot with a GREEN or YELLOW answer is never asked, so none can move.

Most of these lots are too steep at any depth, and the bare ground says so first
(:meth:`flats.ingest.steps_elsewhere.Ground.holds`): a depth at which no spot on
the lot could have its doors within the cap is not screened.

It is the last thing done with a lot (:func:`flats.ingest.quadfit._work_chunk`),
its searches counted by themselves: how much was looked for before it does not
cut it short, and all its depths share one lot's allowance. The ground, the
drives and the hose are the same at every depth, so what one screen worked out
of them the next is handed (:class:`flats.fit.searches.Behind`), counted as if
it had worked it out: no answer is another for it.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Sequence
from typing import Any

from flats.fit.searches import Behind, Searches
from flats.foundation import lowered
from flats.foundation import settings as foundation_settings
from flats.ingest import foundation_cap as fc
from flats.ingest import held_plan, steps_elsewhere

GREEN, YELLOW = 2, 1


def _afresh(lot: Any, searches: Searches) -> Any:
    """``lot`` with nothing held from another depth, all of it counted on
    ``searches``' work; what is read alike at every depth is not worked out
    again (:class:`flats.fit.searches.Behind`)."""
    def held(one: Any) -> Any:
        return dataclasses.replace(one, searches=Searches(searches.work, one.searches.behind))

    return dataclasses.replace(held(lot), second=lot.second and held(lot.second))


def _way_deg(s: Any) -> float:
    return float(s.fit.angle_deg) if s.fit is not None else 0.0


def _near(s: Any) -> bool:
    """Still over the six steps, by the 2 in that hold a lot YELLOW."""
    return any(f.code == fc.NEAR_FLAG for f in s.signed.flags)


def screened(
    lot: Any, designs: Sequence[Any], run: Callable[[Any, Sequence[Any]], Sequence[Any]], terrain: Any,
) -> list[Any]:
    """``run(lot, designs)``, each answer RED on its steps alone put lower into
    the slope where the whole lot is RED (module docstring)."""
    lot.searches.behind = Behind()
    if lot.second is not None:
        lot.second.searches.behind = lot.searches.behind.part("second")
    out = list(run(lot, designs))
    if terrain is None or not out or not all(fc._red(s.signed) for s in out):
        return out
    ask = [i for i, s in enumerate(out) if steps_elsewhere.held_alone(s)]
    if not ask:
        return out
    searches = Searches()
    ground = steps_elsewhere.Ground(terrain, lot.lot_geom)
    for i in ask:
        out[i] = _lowered(out[i], designs[i], lot, run, ground, searches)
    return out


def _lowered(
    first: Any, design: Any, lot: Any, run: Callable[[Any, Sequence[Any]], Sequence[Any]],
    ground: steps_elsewhere.Ground, searches: Searches,
) -> Any:
    best, tried = None, []
    for depth in foundation_settings.load().lower_steps_in:
        with lowered.to(depth):
            if not ground.holds(_way_deg(first)):
                continue
            fc.forget()
            tried.append(depth)
            (got,) = run(_afresh(lot, searches), [design])
        rank = held_plan.rank(got)
        if not rank or not (got.foundation or {}).get(fc.LOWER):
            continue
        if best is None or rank == GREEN or (_near(best) and not _near(got)):
            best = _noted(got, first, tried, searches)
        # A place whose rule on walls is not read is held at every depth.
        if rank == GREEN or any(f.code == fc.LOWER_UNREAD_FLAG for f in got.signed.flags):
            break
    fc.forget()
    return first if best is None else best


def stood_as(
    s: Any, lot: Any, designs: Sequence[Any], run: Callable[[Any, Sequence[Any]], Sequence[Any]],
) -> Sequence[Any]:
    """``run(lot, designs)`` with the floor as low as ``s``'s plan has it: the
    lot's other form, asked about for the record of a plan already kept."""
    depth = ((s.foundation or {}).get(fc.LOWER) or {}).get("lower_in")
    if not depth:
        return run(lot, designs)
    with lowered.to(depth):
        fc.forget()
        return run(_afresh(lot, Searches()), designs)


def _noted(s: Any, first: Any, tried: Sequence[float], searches: Searches) -> Any:
    facts = dict(s.foundation)
    facts[fc.LOWER] = {**facts[fc.LOWER], "tried": list(tried),
                       "first_over_in": (first.foundation or {}).get("over_by_in")}
    if searches.spent:
        facts["searches_spent"] = True
    return dataclasses.replace(s, foundation=facts)


__all__ = ["screened", "stood_as"]
