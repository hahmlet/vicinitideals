"""The searches one lot has already built.

The screen reads one lot many times over -- each foundation, each stair fix,
each side door, one row and two -- and most of those readings stand on the same
ground. FOLLOWUPS 289 (2026-12-21) measured the same search built again for
about seven builds in ten. :class:`Searches` hands back the one already built.

It is held by ONE lot (``QuadfitLot.searches``) and dies with it, so nothing
crosses from one lot to the next. A search is shared only where it would have
been built the same: the exact envelope, the exact ground the court may stand
on and the exact angles, which are everything a
:class:`~flats.fit.rectangle.Fitter` reads (FOLLOWUPS 74: anything looser, such
as the yards the ground was cut with, puts one design on another's ground).
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Any, Iterable

import shapely

from flats.fit.rectangle import Fitter

#: Bytes of grids kept: an infill lot's searches many times over. Past it the
#: one asked longest ago goes, and is built again if it is asked again.
KEPT_BYTES = 48_000_000


class Searches:
    """One lot's searches, by exactly what each was built on."""

    __slots__ = ("_held",)

    def __init__(self) -> None:
        self._held: OrderedDict[tuple[Any, ...], tuple[Fitter, int]] = OrderedDict()

    def fitter(self, geom: Any, angles: Iterable[float], ground: Any) -> Fitter:
        """The :class:`Fitter` on this envelope, ground and set of angles."""
        angles = tuple(angles)
        key = (_exact(geom), angles, _exact(ground))
        got = self._held.pop(key, None)
        if got is None:
            fitter = Fitter(geom, angles, ground=ground)
            got = fitter, sum(grid.cells.x.nbytes for grid in fitter.grids)
        self._held[key] = got
        size = sum(held for _fitter, held in self._held.values())
        while size > KEPT_BYTES and len(self._held) > 1:
            _key, (_fitter, gone) = self._held.popitem(last=False)
            size -= gone
        return got[0]


def _exact(geom: Any) -> bytes | None:
    return None if geom is None else shapely.to_wkb(geom)
