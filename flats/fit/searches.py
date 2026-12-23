"""The searches one lot has already built, and the grounds already cut on it.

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

The ground itself is cut over and over too: nine cuts in ten on the sample of
2026-12-22 asked for one this lot had already made. :meth:`Searches.ground` hands
that back, on the same terms: the exact lot line, edges, setbacks, ground taken
off and least part kept, which are everything
:func:`~flats.geom.envelope.buildable` reads.
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Any, Iterable

import shapely

from flats.fit.raster import GRID_FT
from flats.fit.rectangle import Fitter
from flats.geom.edges import LotEdges
from flats.geom.envelope import MIN_PART_SQFT, Setbacks, buildable

#: Bytes of grids kept: an infill lot's searches many times over. Past it the
#: one asked longest ago goes, and is built again if it is asked again.
KEPT_BYTES = 48_000_000
#: Cut grounds kept, a few kilobytes each. No lot in the sample cut more than
#: a few dozen different ones.
KEPT_GROUNDS = 128


class Searches:
    """One lot's searches, by exactly what each was built on."""

    __slots__ = ("_grounds", "_held")

    def __init__(self) -> None:
        self._held: OrderedDict[tuple[Any, ...], tuple[Fitter, int]] = OrderedDict()
        self._grounds: OrderedDict[tuple[Any, ...], Any] = OrderedDict()

    def ground(
        self,
        lot: Any,
        edges: LotEdges,
        setbacks: Setbacks,
        *,
        min_part_sqft: float = MIN_PART_SQFT,
        less: Any = None,
    ) -> Any:
        """:func:`~flats.geom.envelope.buildable` of exactly these."""
        key = (_exact(lot), edges, setbacks, min_part_sqft, _exact(less))
        got = self._grounds.pop(key, None)
        if got is None:
            got = buildable(lot, edges, setbacks, min_part_sqft=min_part_sqft, less=less)
        self._grounds[key] = got
        if len(self._grounds) > KEPT_GROUNDS:
            self._grounds.popitem(last=False)
        return got

    def fitter(self, geom: Any, angles: Iterable[float], ground: Any, *, res: float = GRID_FT) -> Fitter:
        """The :class:`Fitter` on this envelope, ground, set of angles and
        size of cell."""
        angles = tuple(angles)
        key = (_exact(geom), angles, _exact(ground), res)
        got = self._held.pop(key, None)
        if got is None:
            fitter = Fitter(geom, angles, res=res, ground=ground)
            got = fitter, sum(grid.cells.x.nbytes for grid in fitter.grids)
        self._held[key] = got
        size = sum(held for _fitter, held in self._held.values())
        while size > KEPT_BYTES and len(self._held) > 1:
            _key, (_fitter, gone) = self._held.popitem(last=False)
            size -= gone
        return got[0]


def _exact(geom: Any) -> bytes | None:
    return None if geom is None else shapely.to_wkb(geom)
