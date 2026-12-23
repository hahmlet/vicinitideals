"""A placement a fire hose can be run to, passed over because its court stands
in a silent code's front yard (FOLLOWUPS 329).

Where the hose misses the plan as drawn, :func:`flats.ingest.quadfit.
fire_checked` stands it elsewhere and takes the first spot the hose reaches, or
the spot with the shortest way round (whether a narrow street lets the engine
nearer is read after, and holds the plan YELLOW). A spot that stands the
parking court in a yard the first drawing kept it out of is refused (Steph
2026-11-08). Since FOLLOWUPS 322 that yard is as wide as the lot where the code
says nothing about front-yard parking (rulings.yaml
``2026-12-22-front-yard-full-width-silent-codes``), and there it only holds a
plan YELLOW. Refusing a spot for it can leave a spot that is worse: 1N134C001600
took one whose back door is 55.3 inches up, RED on the six-step cap of 51.5,
where the search the spot passed over leads to ends at 48.9 inches.

So the refusal stands, and the answer remembers it (:attr:`flats.ingest.
quadfit.Screened.hose_passed_over`). Only where the plan ends RED,
:func:`flats.ingest.quadfit.foundation_checked` reads the lot once more, whole,
with the spot allowed (:func:`allowed`), and keeps that answer where its colour
is the better (:func:`flats.ingest.held_plan.better_of`). The court is still
held at the end of that reading (:func:`flats.ingest.quadfit.
court_yard_checked`), so the spot shows YELLOW for it, never GREEN; and it is
measured by every later check, so one that misses something stays RED. A yard
the code itself keeps parking out of is refused on both readings.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from typing import Any


@dataclasses.dataclass
class Yard:
    """One hose search's refusals for the front yard."""

    #: :func:`flats.ingest.quadfit.court_in_front_yard`.
    stands_in: Callable[..., bool]
    #: Whether a silent code's front yard, read across the lot, refuses a spot.
    full_width: bool
    #: Whether the plan's code is one of those.
    silent: bool
    #: Whether a hose route to a drawing is found, however long: the shortest
    #: is taken where none is short enough.
    reached: Callable[[Any], bool]
    #: A spot with a hose route was refused for that front yard alone.
    passed_over: bool = False

    def refuses(self, s: Any, drawn: Any) -> bool:
        """Whether ``drawn`` stands its court in a yard ``s``'s own drawing
        keeps it out of."""
        if self.silent and not self.full_width:
            return self.stands_in(s, drawn, full_width=False) and not self.stands_in(s, full_width=False)
        if not self.stands_in(s, drawn) or self.stands_in(s):
            return False
        if self.silent and not self.passed_over and not self.stands_in(s, drawn, full_width=False):
            self.passed_over = self.reached(drawn)
        return True

    def marked(self, s: Any) -> Any:
        """``s``, noted where a spot was passed over."""
        return dataclasses.replace(s, hose_passed_over=True) if self.passed_over else s


def allowed(lot: Any) -> Any:
    """``lot``, in each of its readings, with those spots allowed."""
    second = lot.second and dataclasses.replace(lot.second, hose_full_width=False)
    return dataclasses.replace(lot, second=second, hose_full_width=False)


__all__ = ["Yard", "allowed"]
