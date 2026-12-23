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
moved_by`), and a plan that is not GREEN at the end of
:func:`flats.ingest.quadfit.foundation_checked` is screened once more, whole,
with every search that moved it off (:func:`without`), the finished answer of
the better colour kept (:func:`flats.ingest.held_plan.beside`). One more
screen however many moved it. That answer passes or misses every check itself,
the hose and the maximum among them, measured where it stands: with its search
off a check is still read, and nothing is carried from the moved plan.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterable
from typing import Any

FLATTER = "flatter-search"
MAX_FRONT = "front-max-search"
HOSE = "hose-search"

#: What of a drawing says where the plan stands.
_PARTS = ("building", "lane", "court")


def stood(before: Any, after: Any, search: str) -> Any:
    """``after``, marked as moved by ``search`` where it is drawn elsewhere
    than ``before``."""
    was, now = before.drawing or {}, after.drawing or {}
    if after is before or all(was.get(p) == now.get(p) for p in _PARTS):
        return after
    return dataclasses.replace(after, moved_by=after.moved_by | {search})


def searched(s: Any, lot: Any, search: str, fitter: Any, read: Callable[[Any], Any]) -> Any:
    """``read(fitter)``, marked where it moved ``s``; ``read(None)``, which
    measures ``s`` where it stands, where ``lot`` has ``search`` off."""
    return read(None) if search in lot.searches_off else stood(s, read(fitter), search)


def movers(plans: Iterable[Any]) -> frozenset[str]:
    """Every search that moved one of ``plans``."""
    return frozenset().union(*(getattr(p, "moved_by", ()) for p in plans))


def without(lot: Any, searches: frozenset[str]) -> Any:
    """``lot``, in each of its readings, with ``searches`` off."""
    second = lot.second and dataclasses.replace(lot.second, searches_off=lot.second.searches_off | searches)
    return dataclasses.replace(lot, second=second, searches_off=lot.searches_off | searches)


__all__ = ["FLATTER", "MAX_FRONT", "HOSE", "movers", "searched", "stood", "without"]
