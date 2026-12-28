"""One flag laid over a plan a check of the screen would not pass."""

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


__all__ = ["held"]
