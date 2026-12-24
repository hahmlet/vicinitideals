"""Which plan a lot shows where a doubt drops the one it stood on
(FOLLOWUPS 329).

A late check takes a plan out of GREEN on a doubt: the lot can also be read
another way, its steps are near the cap, its court stands in a front yard. The
screen then falls back on another plan, and that plan can be worse: RED on a
miss of its own, though the plan it replaced was never measured to miss
anything. The lot read RED for a plan nobody has to build. rel27 lost 5 GREEN
lots that way, and lots that were YELLOW as well.

One rule, here, for every place that falls back:

* a RED never replaces a plan nothing has measured to miss. The plan in hand is
  kept, YELLOW for the doubt that moved it (:func:`held_over`), or carried
  beside the RED for the end of the screen to show (:func:`better_of`,
  :func:`flats.ingest.quadfit.spared`);
* a plan measured to miss is RED, and is never kept over anything: a doubt is
  "not proven", a miss is proven;
* a fallback as good or better is taken as it always was.

Nothing here makes a lot GREEN: :func:`held_over` holds the plan at YELLOW and
gives back the RED where it cannot, and :func:`better_of` only chooses between
two finished answers. That a RED on one reading alone is YELLOW for a look is
Steph's reading of the same doubt on a freeway-side line (rulings.yaml
``2026-11-27-freeway-line-red-only-yellow``) and on a street with no class
(``2026-10-09-unranked-corner-yellow``); carrying it to every reading is a
coordinator call (``2026-12-23-held-plan-kept-yellow-coordinator-call``).
"""

from __future__ import annotations

import dataclasses
from typing import Any

from flats.score import flags as flag_plan

#: What a plan kept over another reading's RED is held with.
UNSETTLED = "LOT-READING-UNSETTLED"
REASON = "FACT_UNOBSERVED"

GREEN = 2
_RANK = {flag_plan.Colour.green: GREEN, flag_plan.Colour.yellow: 1}


def rank(s: Any) -> int:
    """GREEN 2, YELLOW 1, RED 0, on the colour the map shows."""
    return _RANK.get(s.signed.colour, 0)


def held_over(plan: Any, other: Any, doubt: str) -> Any:
    """``other``, unless it is RED where ``plan`` is not: then ``plan``, held
    YELLOW with LOT-READING-UNSETTLED on both its views, the flag naming the
    ``doubt`` between the two and what ``other`` misses. ``other`` too where
    the hold would not leave ``plan`` YELLOW, so this never shows a GREEN."""
    if rank(other) or not rank(plan):
        return other
    missed = ", ".join(sorted({b.check for b in other.signed.binds})) or "a check"
    flag = flag_plan.make(
        UNSETTLED, REASON, {"lot": flag_plan.LOT, "design": plan.design.key},
        source=f"the plan shown passes; {doubt}, and read the other way the lot misses {missed}",
    )

    def hold(x: Any) -> Any:
        from flats.score.screen import Triage

        reasons = x.reasons if REASON in x.reasons else (*x.reasons, REASON)
        triage = Triage.unknown if x.triage is Triage.green else x.triage
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=(*x.flags, flag))

    held = dataclasses.replace(plan, screening=hold(plan.screening), signed=hold(plan.signed))
    yellow = flag_plan.Colour.yellow
    return held if held.signed.colour is yellow and held.screening.colour is not flag_plan.Colour.green else other


def better_of(answer: Any, other: Any) -> Any:
    """``answer``, or ``other`` where its colour is the better. Where neither
    is, a RED ``answer`` with no plan to show in its place
    (:attr:`flats.ingest.quadfit.Screened.spare`) takes the one ``other``
    carries: both searched the same lot for one design, and the plan one of
    them found is not lost because the other's RED was kept."""
    if rank(other) > rank(answer):
        return other
    if not rank(answer) and answer.spare is None and other.spare is not None:
        return dataclasses.replace(answer, spare=other.spare)
    return answer


def beside(answer: Any, other: Any) -> Any:
    """:func:`better_of`, but a YELLOW ``other`` of a RED ``answer`` is carried
    beside it, not taken: the searches still to come ask a RED plan alone, and
    the GREEN one of them may find is not hidden by the YELLOW
    (:func:`flats.ingest.quadfit.spared` shows it where none does)."""
    if not rank(answer) and other.signed.colour is flag_plan.Colour.yellow:
        return dataclasses.replace(answer, spare=other) if answer.spare is None else answer
    return better_of(answer, other)


__all__ = ["REASON", "UNSETTLED", "beside", "better_of", "held_over", "rank"]
