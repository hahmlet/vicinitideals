"""One flag laid over a plan by a check of the screen: a hold, or a note."""

from __future__ import annotations

import dataclasses
from typing import Any

from flats.score import flags as flag_plan


def held(s: Any, code: str, reason: str, words: str) -> Any:
    """``s`` with the flag ``code`` on both its readings, YELLOW where one was
    GREEN; never RED, and never better than it was."""
    from flats.score.screen import Triage

    flag = flag_plan.Flag(code, flag_plan.LOT, reason, source=words)

    def hold(x: Any) -> Any:
        if any(f.code == code for f in x.flags):
            return x
        return dataclasses.replace(
            x,
            triage=Triage.yellow if x.triage is Triage.green else x.triage,
            flags=(*x.flags, flag),
            reasons=x.reasons if reason in x.reasons else (*x.reasons, reason),
        )

    return dataclasses.replace(s, screening=hold(s.screening), signed=hold(s.signed))


def noted(s: Any, code: str, reason: str, words: str) -> Any:
    """``s`` with the note ``code`` on both its readings, its colours and its
    reasons as they were."""
    flag = flag_plan.Flag(code, flag_plan.LOT, reason, source=words)

    def note(x: Any) -> Any:
        return x if any(f.code == code for f in x.flags) else dataclasses.replace(x, flags=(*x.flags, flag))

    return dataclasses.replace(s, screening=note(s.screening), signed=note(s.signed))


__all__ = ["held", "noted"]
