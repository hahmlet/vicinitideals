"""The plan as the screen finds it with a search that moved it switched off
(FOLLOWUPS 370, 371).

Three searches stand a passing or near-passing plan somewhere else before the
steps at its doors, its court and its drive are read: for the maximum front
setback (:func:`flats.ingest.quadfit.front_max_checked`), for a fire hose that
reaches (:func:`flats.ingest.quadfit.fire_checked`) and for flatter ground
(:func:`flats.ingest.flatter.flatter_checked`). Each keeps a spot no worse on
the checks read so far, and the later ones can still fail there where they
pass at the first (1S124AC00800: a back door 55.2 in up at the flatter spot,
35.9 in where the plan first stood).

So each marks the plan it moves (:attr:`flats.ingest.quadfit.Screened.
moved_by`), and a lot whose finished answer is not GREEN is screened once more,
whole, with every search off that moved a plan its answer was chosen from
(:func:`settled`), the finished answer of the better colour kept
(:func:`flats.ingest.held_plan.better_of`). One more screen however many moved
it, and around the whole screen, not inside each of its passes: a later try can
start from where the plan stands (1N2E33CC  -09600: the court opened on the
quieter street is tried only of a plan held on its drive, and passed only where
the maximum had moved nothing in any pass). A plan any pass compared counts,
not the one kept alone: the pass whose first plan is GREEN can lose to another
pass where nothing moved (1N2E19AA  -11200; :func:`logged`). That answer passes
or misses every check itself, the hose and the maximum among them, measured
where it stands: with its search off a check is still read, and nothing is
carried from the moved plan.

A lot read more than one way can need the hose's search on one reading and not
on another. Where the hose reaches a plan only with a question open, a narrow
street driven, the search still stands it nearer, and what it finds may miss on
every count: 1S2E20AB  -08000 was 484 ft by the code's reading and 103 with the
street behind it driven, and was moved to 212 on both. With the search off, the
other reading misses. So a lot RED still is screened once more with the search
on and its RED never taken over the plan it moved (:data:`KEEP_REACHED`,
FOLLOWUPS 538), and that answer too is kept only where its colour is the better.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterable, Sequence
from typing import Any

from flats.ingest import held_plan

FLATTER = "flatter-search"
MAX_FRONT = "front-max-search"
HOSE = "hose-search"
#: Not a search: with it among a lot's searches off, a plan :data:`HOSE` moves
#: to a RED is left where it was, if it is not RED there.
KEEP_REACHED = "hose-search-to-a-miss"

#: What of a drawing says where the plan stands.
_PARTS = ("building", "lane", "court")


def stood(before: Any, after: Any, search: str) -> Any:
    """``after``, marked as moved by ``search`` where it is drawn elsewhere
    than ``before``."""
    was, now = before.drawing or {}, after.drawing or {}
    if after is before or all(was.get(p) == now.get(p) for p in _PARTS):
        return after
    return dataclasses.replace(after, moved_by=after.moved_by | {search})


def searched(
    s: Any, lot: Any, search: str, fitter: Any, read: Callable[[Any], Any], failed: str | None = None
) -> Any:
    """``read(fitter)``, marked where it moved ``s``; ``read(None)``, which
    measures ``s`` where it stands, where ``lot`` has ``search`` off. Not
    marked where ``s`` stands measured to miss the check ``failed`` there: the
    move is what passed it, and the lot screened without it misses it again."""
    if search in lot.searches_off:
        return read(None)
    moved = read(fitter)
    marked = stood(s, moved, search)
    if marked is moved or failed is None:
        return marked
    there = read(None)
    if any(b.check == failed for b in there.signed.binds):
        return moved
    if KEEP_REACHED in lot.searches_off and not held_plan.rank(moved) and held_plan.rank(there):
        return there
    return marked


def without(lot: Any, searches: frozenset[str]) -> Any:
    """``lot``, in each of its readings, with ``searches`` off and nothing held
    from the screen before (:class:`flats.fit.searches.Searches`): what a search
    is allowed is counted there, so a lot read once already was cut short where
    the same lot read alone finds its plan (1N2E19AA  -11200)."""
    def off(one: Any) -> Any:
        held = one.searches.afresh("off", searches)
        return dataclasses.replace(one, searches_off=one.searches_off | searches, searches=held)

    return dataclasses.replace(off(lot), second=lot.second and off(lot.second))


def logged(lot: Any, plans: Iterable[Any]) -> None:
    """Note in ``lot.moved_log`` each search that moved one of ``plans``."""
    log = getattr(lot, "moved_log", None)
    if log is not None:
        log.update((p.design.key, search) for p in plans for search in getattr(p, "moved_by", ()))


def settled(lot: Any, designs: Sequence[Any], screen: Callable[[Any, Sequence[Any]], list[Any]]) -> list[Any]:
    """``screen(lot, designs)``, the lot's whole screen, with each answer that
    is not GREEN and was chosen among moved plans put beside the screen of the
    lot with their movers off, and one RED still that the hose's search moved
    beside the screen that keeps the plans the hose reached."""
    out: list[Any] = []
    log: set[tuple[str, str]] = set()
    second = lot.second and dataclasses.replace(lot.second, moved_log=log)
    for s in screen(dataclasses.replace(lot, second=second, moved_log=log), designs):
        movers = s.moved_by | {search for key, search in log if key == s.design.key}
        if movers and held_plan.rank(s) < held_plan.GREEN and not lot.searches.spent:
            (first,) = screen(without(lot, movers), [s.design])
            s = held_plan.better_of(s, first)
            if HOSE in movers and not held_plan.rank(s):
                (first,) = screen(without(lot, frozenset({KEEP_REACHED})), [s.design])
                s = held_plan.better_of(s, first)
        out.append(s)
    return out


__all__ = ["FLATTER", "HOSE", "MAX_FRONT", "logged", "searched", "settled", "stood", "without"]
