"""The yard along a corner's side street, where the code states it as a side
yard (FOLLOWUPS 664).

Portland's setback tables name a front, a side and a rear, and no row for the
side street. Unstated, the envelope keeps the FRONT's number there, the larger.
But 33.910 says which row it is: "On a corner lot, the longer lot line which
abuts a street is a side lot line", and a "side street lot line" is "both a side
lot line and a street lot line". So Table 110-4's side row (5 ft, 10 in the
largest zones) and Table 120-4's reach it. The commercial zones state one number
for every street lot line, and are not read here.

Read only by the screen's last try (:attr:`flats.designs.model.Design.
corner_yard`), of a lot RED on everything else, so no plan that stands moves.
"""

from __future__ import annotations

import dataclasses
from typing import Any

SIDE = "setback_side_ft"
STREET_SIDE = "setback_street_side_ft"

#: Each place whose definitions make a corner's longer street line a side lot
#: line, where that is said, and its zones whose table states a side yard and no
#: other for that line.
STATED: dict[str, tuple[str, frozenset[str]]] = {
    "or/multnomah/portland": (
        "or/multnomah/portland/33.910/33.910.030.txt#L546-L551",
        # 33.110.txt#L444-L453 (Table 110-4); 33.120.txt#L530-L534 (Table 120-4).
        frozenset({"RF", "R20", "R10", "R7", "R5", "R2.5", "RM1", "RM2"}),
    ),
}


def read(rules: Any) -> Any:
    """``rules`` with the side street's yard the side yard's, or ``rules``."""
    held = STATED.get(rules.jurisdiction)
    side = rules.values.get(SIDE)
    if held is None or rules.zone not in held[1] or side is None or STREET_SIDE in rules.values or STREET_SIDE in rules.exempted:
        return rules
    return dataclasses.replace(rules, values={**rules.values, STREET_SIDE: dataclasses.replace(side, name=STREET_SIDE)})


class Rules:
    """A rule set every resolution of which is :func:`read`."""

    def __init__(self, rules: Any) -> None:
        self._rules = rules

    def resolve(self, *args: Any, **kwargs: Any) -> Any:
        return read(self._rules.resolve(*args, **kwargs))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._rules, name)


def of(rules: Any, designs: Any) -> Any:
    """``rules``, or :class:`Rules` of them where ``designs`` ask for it."""
    return Rules(rules) if not isinstance(rules, Rules) and any(d.corner_yard for d in designs) else rules


__all__ = ["STATED", "Rules", "of", "read"]
