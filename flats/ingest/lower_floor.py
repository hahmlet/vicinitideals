"""A lot RED on its steps alone, or YELLOW on a door just over its limit alone,
read with the floor set lower into the slope (FOLLOWUPS 528, 526).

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
the first YELLOW one within the six steps, and of those one not held for its side
door before one that is (1S101DD02200: held for it 12 in down, not at 18), else
the first YELLOW one at all (coordinator reading, from Steph 2026-11-03
``2026-11-03-green-plan-beats-yellow-preferred``). Else the RED stands, object for
object.

The plan kept need not be that one. Of a RED with no room for its cars and a RED
an inch over at a door the screen keeps the first it met, so a lot whose stalls
fit turned parallel, or where a past release had them, was never asked (1N1E09BC
-11600, FOLLOWUPS 526). Any plan of the lot that stood RED on its steps alone
(:attr:`flats.fit.searches.Work.on_steps`) has it asked.

And where no answer is GREEN and one is YELLOW on nothing but a door within 2 in
over its limit (:func:`held_near`), the same, for a GREEN alone: a door 8 in over
the six steps was lowered to a GREEN and one 1 in over was left YELLOW, unasked
(rulings.yaml ``2026-12-26-lower-floor-for-a-near-miss-lane-reading``; 1N1E25CB
-01500, 1.2 in over). With no GREEN depth the YELLOW stands, object for object.

The same again for a lot YELLOW as four townhouses whose apartment building
stood RED on its steps alone: the YELLOW was kept over that RED, so the floor was
never asked of it, though the lot would have been asked had the townhouses been
RED too (:func:`_apartment_ways`, FOLLOWUPS 369).

A lot with a GREEN answer, or YELLOW on anything more, is never asked, nor one no
plan of which came down to its steps, so none of those can move.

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
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from flats.fit.searches import Behind, Searches
from flats.foundation import lowered
from flats.foundation import settings as foundation_settings
from flats.ingest import foundation_cap as fc
from flats.ingest import held_plan, steps_elsewhere
from flats.ingest.finished_forms import APARTMENT, TOWNHOMES
from flats.score import flags as flag_plan

GREEN, YELLOW = 2, 1
#: What holds a lot YELLOW for a door within 2 in over its limit: the six steps,
#: or a place's own limit on the main entrance's height. An inch lower is an
#: inch off either.
DOOR_NEAR = frozenset({fc.NEAR_FLAG, fc.ENTRANCE_HELD_FLAG})
#: What holds a lot whose front doors open on a side yard.
SIDE_DOOR = "ENTRANCE-SIDE-DOOR"


def _afresh(lot: Any, searches: Searches) -> Any:
    """``lot`` with nothing held from another depth, all of it counted on
    ``searches``' work; what is read alike at every depth is not worked out
    again (:class:`flats.fit.searches.Behind`)."""
    def held(one: Any) -> Any:
        return dataclasses.replace(one, searches=Searches(searches.work, one.searches.behind))

    return dataclasses.replace(held(lot), second=lot.second and held(lot.second))


def _preferred(s: Any) -> tuple[bool, bool, bool]:
    """How good a finished answer is beside another depth's, best last: GREEN,
    then not over the six steps by the 2 in that hold a lot YELLOW, then not
    held for its side door."""
    on = {f.code for f in s.signed.flags}
    return held_plan.rank(s) == GREEN, fc.NEAR_FLAG not in on, SIDE_DOOR not in on


def _apartment_ways(s: Any, design: Any, seen: Mapping[str, set[float]]) -> set[float]:
    """The ways round the apartment ``design`` stood RED on its steps alone,
    where ``s``, the lot's YELLOW answer, is its townhouses' kept over that RED."""
    forms = getattr(s, "forms", None) or {}
    one = forms.get(APARTMENT) or {}
    if held_plan.rank(s) != YELLOW or forms.get("kept") != TOWNHOMES or one.get("colour") != "red":
        return set()
    return seen.get(design.id, set())


def held_near(s: Any) -> bool:
    """Whether ``s``, a lot's finished answer, is YELLOW on a door just over its
    limit (:data:`DOOR_NEAR`) and on nothing else but the steps' own move."""
    x = s.signed
    if held_plan.rank(s) != YELLOW or x.binds or not (s.drawing or {}).get("fits"):
        return False
    reg, at = flag_plan.registry(), flag_plan.colour_rules().yellow_at_severity
    on = {f.code for f in x.flags if flag_plan.severity_of(f, reg) >= at}
    return bool(on & DOOR_NEAR) and on <= DOOR_NEAR | {fc.STAIR_MOVED_FLAG}


def screened(
    lot: Any, designs: Sequence[Any], run: Callable[[Any, Sequence[Any]], Sequence[Any]], terrain: Any,
) -> list[Any]:
    """``run(lot, designs)``, each answer RED on its steps alone, or RED beside
    a plan that was, put lower into the slope where the whole lot is RED, and
    each held on a door just over its limit, or on townhouses kept over an
    apartment building RED on its steps, where none is GREEN (module
    docstring)."""
    lot.searches.behind = Behind()
    if lot.second is not None:
        lot.second.searches.behind = lot.searches.behind.part("second")
    out = list(run(lot, designs))
    if terrain is None or not out or any(held_plan.rank(s) == GREEN for s in out):
        return out
    red, seen = all(fc._red(s.signed) for s in out), lot.searches.work.on_steps

    def ways(s: Any, design: Any) -> set[float]:
        """The ways round a plan the floor may open stood."""
        if (steps_elsewhere.held_alone if red else held_near)(s):
            return {steps_elsewhere.way_deg(s)}
        return seen.get(design.id, set()) if red else _apartment_ways(s, design, seen)

    ask = {i: at for i, (s, design) in enumerate(zip(out, designs)) if (at := ways(s, design))}
    if not ask:
        return out
    searches = Searches()
    ground = steps_elsewhere.Ground(terrain, lot.lot_geom, end=lot.facts.end_door)
    for i, at in ask.items():
        out[i] = _lowered(out[i], designs[i], lot, run, ground, searches, at)
    return out


def _lowered(
    first: Any, design: Any, lot: Any, run: Callable[[Any, Sequence[Any]], Sequence[Any]],
    ground: steps_elsewhere.Ground, searches: Searches, ways: Iterable[float],
) -> Any:
    best, tried, least = None, [], held_plan.rank(first) + 1
    for depth in foundation_settings.load().lower_steps_in:
        with lowered.to(depth):
            if not any(ground.holds(way) for way in ways):
                continue
            fc.forget()
            tried.append(depth)
            (got,) = run(_afresh(lot, searches), [design])
        rank = held_plan.rank(got)
        if not rank or not (got.foundation or {}).get(fc.LOWER):
            continue
        if rank >= least and (best is None or _preferred(got) > _preferred(best)):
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


__all__ = ["DOOR_NEAR", "held_near", "screened", "stood_as"]
