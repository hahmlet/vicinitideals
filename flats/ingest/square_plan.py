"""The plan square to a street, tried where the one kept is RED only on where
it stands (FOLLOWUPS 512).

The search turns a building by whole degrees and through the exact directions
of the streets, and keeps the roomiest plan before a check that reads the
drawing has run. On a wide lot that is often a plan stood askew, and every
search after it starts from that one: from its angles, its corner of the lot
and its way round. Where it then fails on the steps at its doors or the parking
along a street (the hose's reach too, or not), and none of those searches
stands it better, the lot read RED though the same building square to the
street passes (32E07A 00300: 45.8 ft of parking along a street that allows 40;
31W22AC00100: 90 percent of a frontage that allows half).

Such a lot (:func:`worth_trying`) is screened once more, every step there is,
with the slanted angles off (:data:`SLANTED`, one of
:attr:`flats.ingest.quadfit.QuadfitLot.searches_off`), and that answer is taken
where it fails nothing (:func:`stands`): GREEN by the bar a plan stood
elsewhere meets, or YELLOW for what it holds. So a yellow or red preferred plan
never hides a fully passing one, and a lot is RED on where its plan stands only
where every legal position tried is (rulings.yaml
``2026-11-03-green-plan-beats-yellow-preferred``, Steph;
``2026-12-17-judged-at-a-legal-position``, coordinator). A lot that is not RED
is never asked, so none can be lost to it.

Nothing is waived: an angle left out opens no plan the first search refused, and
the second screen asks every check of the plan it keeps.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Sequence
from typing import Any

from flats.ingest import all_holds, court_spot, held_plan, moved_plan, passing_plan, turned
from flats.ingest import foundation_cap as fc
from flats.score.flags import Colour

#: What of the search is off on the second look: every angle but the streets'.
SLANTED = "slanted-angles"
#: The hose's reach, tried only beside another of :data:`CHECKS`: of 285 lots
#: read RED on it alone 2 were lifted, for some four seconds a lot more
#: (coordinator, 2026-12-24).
HOSE = "fire_access_ft"
#: The checks a plan is tried square for: RED on these, and on nothing else.
CHECKS = frozenset({fc.CHECK, fc.STAIR_CHECK, HOSE, "parking_frontage_share", "parking_frontage_width"})
#: The row facts' key.
KEY = "square_plan"
RULING = ("Steph 2026-11-03, rulings.yaml 2026-11-03-green-plan-beats-yellow-preferred; coordinator "
          "2026-12-17, 2026-12-17-judged-at-a-legal-position")


def _binds(s: Any) -> frozenset[str]:
    return frozenset(b.check for x in (s.screening, s.signed) for b in x.binds)


def worth_trying(s: Any, lot: Any) -> bool:
    """Whether ``s``, a finished answer on ``lot``, is a plan that fits and is
    RED on :data:`CHECKS` alone, more than :data:`HOSE` among them, on a lot
    whose streets have a direction."""
    if held_plan.rank(s) or not (s.drawing or {}).get("fits") or SLANTED in lot.searches_off:
        return False
    binds = _binds(s)
    return bool(lot.front_bearings) and bool(s.signed.binds) and binds <= CHECKS and binds != {HOSE}


def stands(s: Any, first: Any, lot: Any) -> Any | None:
    """``s``, ``first``'s lot screened square to its streets, as it may take the
    RED's place; None where it may not. Nothing missed on either reading, the
    steps with room and its lane reaching a street; a GREEN with its court, its
    way in and its walls read as every plan stood elsewhere has them read
    (:func:`flats.ingest.court_spot.sound`, :func:`flats.ingest.all_holds.
    walls_near`)."""
    if s is None or not held_plan.rank(s) or not (s.drawing or {}).get("fits") or fc.stair_hits(s):
        return None
    if any(fc._red(x) or x.binds for x in (s.screening, s.signed)):
        return None
    held = turned.approach_held(s, lot)
    if held is None or not held_plan.rank(held):
        return None
    if held.signed.colour is Colour.green and not (court_spot.sound(first, s, lot) and all_holds.walls_near(s)):
        return None
    return held


def checked(
    lot: Any,
    designs: Sequence[Any],
    got: Sequence[Any],
    *,
    again: Callable[[Any, Any], Any | None],
    first: Callable[[Any, Any], Any | None],
) -> list[Any]:
    """``got``, the lot's finished answers, each that is :func:`worth_trying`
    taken from the lot screened square to its streets where that
    :func:`stands`. ``again(lot, design)`` is every step there is; ``first``
    the one pass a plan RED there on anything else is left at, for the whole
    costs some ten times as much."""
    out = list(got)
    for i, (design, s) in enumerate(zip(designs, out, strict=True)):
        if not worth_trying(s, lot):
            continue
        here = moved_plan.without(lot, frozenset({SLANTED}))
        tried = first(here, design)
        if tried is None or not (held_plan.rank(tried) or _binds(tried) <= CHECKS):
            continue
        answer = again(here, design)
        kept = stands(answer, s, lot)
        if kept is None:
            continue
        facts = dict(kept.foundation or {})
        facts[KEY] = {
            "first_failed": sorted(_binds(s)),
            "first_angle_deg": None if s.fit is None else s.fit.angle_deg,
            "first_building": passing_plan._ring(s),
            "ruling": RULING,
        }
        out[i] = dataclasses.replace(kept, foundation=facts)
    return out


__all__ = ["CHECKS", "KEY", "SLANTED", "checked", "stands", "worth_trying"]
