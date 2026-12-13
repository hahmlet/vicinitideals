"""A plan that passes every check wins over a yellow one at another spot
(FOLLOWUPS 267).

Steph 2026-11-03 (rulings.yaml ``2026-11-03-green-plan-beats-yellow-preferred``):
"If any layout passes every check, show green with that layout." A yellow
preferred plan never hides a fully passing one; nothing is waived.

The ground-grade yellow already has its search (:mod:`flats.ingest.flatter`).
This is the same ruling for the yellows the doors' foundation reading holds a
plan on -- readings that change with where the building stands:

* a door just over the six-step cap (FOUNDATION-NEAR-CAP);
* the ground under the doors unread (FOUNDATION-UNMEASURED), or its class
  unread (FOUNDATION-CLASS-UNREAD, rows written before 2026-12-04);
* the steps' room re-placement held at the first spot's colour or reading
  worse there (FOUNDATION-STAIR-MOVED);
* the main entrance held near its grade limit (ENTRANCE-GRADE-HELD);

with the ground grade (SLOPE-GRADE) allowed alongside them.

Where :func:`flats.ingest.quadfit.foundation_checked`'s answer is YELLOW on
those alone (:func:`may_clear`), the lot is screened again, the whole way,
with this search switched on (:func:`spot_pass`). Inside it, where the
flatter-spot search stands (:func:`spot_checked`), a plan whose drawn doors
do not read clear is stood at another placement the fit lists, through the
shared search (:func:`flats.ingest.wall_openings.stood_elsewhere`: each
angle the flatter search lists, nearest the street first, a lane in from the
street only, the drive clear, no worse than the drawn spot in anything) whose
doors do read clear (:func:`flats.ingest.foundation_cap.clear_of`). Every
check after it runs on the new spot as on any other, and the six-step cap
and the steps' room are worked on the answer as always.

The new answer is taken only where it passes every check outright
(:func:`passes_outright`: the signed reading, the map's colour, GREEN on
triage and colour with no bind and no reason; the other reading holding
nothing the first did not hold besides its spot, which leaves only the
rules not yet signed), its steps have room and it stands somewhere else;
otherwise the first answer stands as it came. So the search never
makes a lot greener than a plan that earns GREEN by itself, and never makes
one worse. The spot it took is kept in the row's ``foundation_cap`` facts
(``passing_plan``) for the move reader.
"""

from __future__ import annotations

import contextlib
import contextvars
import dataclasses
from collections.abc import Callable, Iterator
from typing import Any

from flats.ingest import foundation_cap as fc
from flats.score import flags as flag_plan

RULING = "Steph 2026-11-03, rulings.yaml 2026-11-03-green-plan-beats-yellow-preferred"

#: The yellows a plan's doors hold it on: each a reading of the spot the
#: building is drawn at (FOLLOWUPS 267).
DOOR_HELD = frozenset({
    fc.NEAR_REASON, fc.NEAR_FLAG,
    fc.UNMEASURED_REASON, fc.UNMEASURED_FLAG,
    fc.CLASS_UNREAD_REASON, fc.CLASS_UNREAD_FLAG,
    fc.STAIR_MOVED, fc.STAIR_MOVED_FLAG,
    fc.ENTRANCE_HELD, fc.ENTRANCE_HELD_FLAG,
})
#: The ground grade under the spot (:mod:`flats.ingest.flatter`), allowed
#: alongside a door's yellow: the spot searched is graded as any other.
GRADE_HELD = frozenset({"CLOSER_LOOK_SLOPE", "SLOPE-GRADE"})
SPOT_HELD = DOOR_HELD | GRADE_HELD
#: Placements whose doors are read, at most, per listing: each read is one
#: placement of the foundation model on the elevation model.
KEEP_MAX = 40
#: The row facts' key.
KEY = "passing_plan"


@dataclasses.dataclass
class SpotPass:
    """One search: how many plans it stood elsewhere."""

    moved: int = 0


_PASS: contextvars.ContextVar[SpotPass | None] = contextvars.ContextVar("passing_plan", default=None)


@contextlib.contextmanager
def spot_pass() -> Iterator[SpotPass]:
    """Screen with :func:`spot_checked` switched on."""
    got = SpotPass()
    token = _PASS.set(got)
    try:
        yield got
    finally:
        _PASS.reset(token)


def held(x: Any) -> frozenset[str]:
    """What a view is held on: its reasons and the codes of its flags at
    yellow or above (the steps' own move included)."""
    reg, at = flag_plan.registry(), flag_plan.colour_rules().yellow_at_severity
    return frozenset({*x.reasons, *(f.code for f in x.flags if flag_plan.severity_of(f, reg) >= at)})


def may_clear(s: Any) -> bool:
    """Whether ``s``'s map colour (the signed reading) is YELLOW only on what
    its doors' spot reads (:data:`SPOT_HELD`, at least one door reading
    among it), with no bind; the other reading (the code as held, which
    also names rules not yet signed) neither red nor bound."""
    views = (s.screening, s.signed)
    if not s.drawing or any(fc._red(x) or x.binds for x in views):
        return False
    if s.signed.colour is flag_plan.Colour.green:
        return False
    on = held(s.signed)
    return bool(on & DOOR_HELD) and on <= SPOT_HELD


def passes_outright(s: Any, first: Any) -> bool:
    """Whether ``s`` -- ``first``'s plan at another spot -- passes every
    check: the signed reading GREEN outright
    (:func:`flats.ingest.foundation_cap._clean_green`), its steps with room,
    and the other reading no worse than ``first``'s with nothing held but
    what ``first``'s held besides its spot (the rules not yet signed)."""
    if fc.stair_hits(s) or not fc._clean_green(s.signed):
        return False
    x, before = s.screening, first.screening
    if fc._red(x) or x.binds or fc._rank(x) > fc._rank(before):
        return False
    return held(x) <= held(before) - SPOT_HELD


def _ring(s: Any) -> Any:
    return (s.drawing or {}).get("building")


def passing_spot(s: Any, *, again: Callable[[Any], Any], cap: Callable[[Any], Any]) -> Any:
    """``s`` -- :func:`flats.ingest.quadfit.foundation_checked`'s answer --
    or, where it is YELLOW only on its spot (:func:`may_clear`), the plan
    screened again (``again(design)``, the whole screen with
    :func:`spot_pass` on) and capped (``cap``), where that passes every
    check outright (:func:`passes_outright`) at another spot."""
    if not may_clear(s):
        return s
    with spot_pass() as searched:
        alt = again(s.design)
    if not searched.moved or alt is None:
        return s
    cur = cap(alt)
    if not passes_outright(cur, s) or _ring(cur) == _ring(s):
        return s
    facts = dict(cur.foundation or {})
    facts[KEY] = {
        "state": "moved",
        "first_colour": s.signed.colour.value,
        "first_held": sorted(held(s.signed)),
        "first_building": _ring(s),
        "ruling": RULING,
    }
    return dataclasses.replace(cur, foundation=facts)


def spot_checked(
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
    """Inside :func:`spot_pass` only: ``s``, or the same plan stood at the
    nearest placement the fit lists whose doors read clear
    (:func:`flats.ingest.foundation_cap.clear_of`), through the whole chain
    again and no worse than ``s`` in anything
    (:func:`flats.ingest.wall_openings.stood_elsewhere`). Colours nothing:
    the cap is worked on the answer, once, as always."""
    from flats.ingest import quadfit as q
    from flats.ingest.wall_openings import stood_elsewhere

    searched = _PASS.get()
    if searched is None or fitter is None or terrain is None or s.facts is None or not s.drawing:
        return s
    if fc._red(s.screening) and fc._red(s.signed):
        return s
    inputs = q.cap_inputs(s)

    def keep(at: Any, drawn: dict[str, Any]) -> bool:
        return fc.clear_of(fc.facts_of(dataclasses.replace(at, drawing=drawn), terrain=terrain, **inputs))

    if keep(s, s.drawing):
        return s
    moved = stood_elsewhere(
        s, lot, fitter, terrain, keep, rules=rules, policy=policy, relief=relief,
        step_deg=step_deg, roads=roads, keep_max=KEEP_MAX,
    )
    if moved is None:
        return s
    searched.moved += 1
    return moved


__all__ = ["KEY", "RULING", "SPOT_HELD", "may_clear", "passes_outright", "passing_spot", "spot_checked", "spot_pass"]
