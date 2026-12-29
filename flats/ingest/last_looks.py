"""The looks at a lot kept back until everything else has left it RED
(FOLLOWUPS 585).

A plan with its parking beside the building, RED on its steps, has more to try:
the other car parks the lot holds (:func:`flats.ingest.quadfit._other_courts`,
:func:`flats.ingest.steps_elsewhere.opened`), the stalls stood against the
building (:func:`flats.ingest.quadfit._against_the_wall`), a spot whose steps
clear and whose drive nobody has proven (:func:`flats.ingest.steps_elsewhere.
spot_checked`). Most of them end YELLOW, and much of the screen asks a RED lot
alone: the floor set lower into the slope is one. Asked where the RED was first
met, they hid the GREEN that a later search finds: 9 of 666 GREENs whose floor
or spot a search had moved went YELLOW so (1S2E12AD  -00200).

So the whole lot is screened with none of them (:func:`held`), which only says
that one was wanted (:attr:`Looks.wanted`). One RED after everything is all of
it once more with them on (:func:`asked`), and takes that answer only where it
is not RED (:func:`settled`). No GREEN and no YELLOW can move by them, nor one
RED on anything else, and none of those takes longer.

Outside both, a plan screened by itself, they are on.
"""

from __future__ import annotations

import contextlib
import dataclasses
from collections.abc import Callable, Iterator
from contextvars import ContextVar
from typing import Any

from flats.ingest import held_plan, if_paved

#: The ``foundation`` note a plan found by them carries, with the checks it was
#: RED on without.
KEY = "last_looks"


@dataclasses.dataclass
class Looks:
    """One screen of one lot, with the looks ``on`` or not; off, ``wanted``
    says that some plan would have taken one."""

    on: bool
    wanted: bool = False


_NOW: ContextVar[Looks | None] = ContextVar("flats_last_looks", default=None)


def on() -> bool:
    """Whether the look about to be taken may be; where not, that it was
    wanted is kept. Asked only where there is one to take."""
    now = _NOW.get()
    if now is None or now.on:
        return True
    now.wanted = True
    return False


@contextlib.contextmanager
def _as(looks: Looks) -> Iterator[Looks]:
    token = _NOW.set(looks)
    try:
        yield looks
    finally:
        _NOW.reset(token)


def held() -> contextlib.AbstractContextManager[Looks]:
    """The screen of a lot with none of them, and whether one was wanted."""
    return _as(Looks(on=False))


def asked() -> contextlib.AbstractContextManager[Looks]:
    """The screen of a lot with all of them."""
    return _as(Looks(on=True))


def settled(s: Any, lot: Any, design: Any, looks: Looks, again: Callable[[Any, Any], Any]) -> Any:
    """``s``, a lot's finished answer without them, or where it is RED and one
    was wanted what ``again(lot, design)``, the same screen with them, finds."""
    if held_plan.rank(s) or not looks.wanted:
        return s
    with asked():
        other = again(if_paved.fresh(lot), design)
    if not held_plan.rank(other):
        return s
    note = {"instead_of": sorted({b.check for b in s.signed.binds})}
    return dataclasses.replace(other, foundation={**(other.foundation or {}), KEY: note})


__all__ = ["KEY", "Looks", "asked", "held", "on", "settled"]
