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

So is the plan: on rel27's slowest lots one search listed the same windows up to
seven times over, for as many readings that differ in nothing the drawing asks
about. :meth:`Searches.drawn` hands back the drawing or the listing made of
exactly the same question to the same search.

One listing is dear however it is held: the window nearest the street at every
cell across the lot (``across_sweep``) measures every window against every foot
of street. :attr:`Searches.swept` counts that work, in cells of the ground times
feet of street, for a search that must know when to stop
(:data:`flats.ingest.all_holds.SWEPT_MAX`). It counts work and not seconds, so a
lot is cut at the same place every time.
"""

from __future__ import annotations

import math
from collections import OrderedDict
from typing import Any, Callable, Iterable
from weakref import WeakKeyDictionary

import shapely

from flats.fit.draw import Drawing, _grids_at, outline
from flats.fit.fire import HoseGround
from flats.fit.raster import GRID_FT
from flats.fit.rectangle import Fit, Fitter
from flats.geom.edges import LotEdges
from flats.geom.envelope import MIN_PART_SQFT, Setbacks, buildable

#: Bytes of grids kept: an infill lot's searches many times over. Past it the
#: one asked longest ago goes, and is built again if it is asked again.
KEPT_BYTES = 48_000_000
#: Cut grounds kept, a few kilobytes each. No lot in the sample cut more than
#: a few dozen different ones.
KEPT_GROUNDS = 128
#: Drawings and listings kept of one search, some kilobytes each.
KEPT_DRAWINGS = 256
#: Outlines of a searched ground kept.
KEPT_OUTLINES = 32
#: Hose grounds kept: one lot has one lot line and a few sets of streets.
KEPT_HOSE = 8


class Searches:
    """One lot's searches, by exactly what each was built on."""

    __slots__ = ("_drawn", "_grounds", "_held", "_hose", "_outlines", "swept")

    def __init__(self) -> None:
        self._held: OrderedDict[tuple[Any, ...], tuple[Fitter, int]] = OrderedDict()
        self._grounds: OrderedDict[tuple[Any, ...], Any] = OrderedDict()
        # By the search itself, and gone with it.
        self._drawn: WeakKeyDictionary[Fitter, OrderedDict[tuple[Any, ...], Any]] = WeakKeyDictionary()
        self._outlines: OrderedDict[bytes, list[list[list[float]]]] = OrderedDict()
        self._hose: OrderedDict[tuple[Any, ...], HoseGround] = OrderedDict()
        #: The work of every ``across_sweep`` listing worked out so far.
        self.swept = 0.0

    def __reduce__(self) -> tuple[type[Searches], tuple[()]]:
        """A copy of a lot starts with nothing held, and works out the same."""
        return Searches, ()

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

    def drawn(
        self,
        draw: Callable[..., Drawing | None],
        fitter: Fitter,
        fit: Fit,
        *,
        where: Any = None,
        listing: list[Any] | None = None,
        **asked: Any,
    ) -> Drawing | None:
        """``draw`` (:func:`flats.fit.draw.draw`) of exactly these. A window
        drawn ``where`` the caller says is quick and hardly asked twice: it is
        drawn again."""
        if where is not None and listing is None:
            return draw(fitter, fit, where=where, **asked)
        held = self._drawn.setdefault(fitter, OrderedDict())
        key = (listing is None, fit, *((name, _fixed(asked[name])) for name in sorted(asked)))
        got = held.pop(key, None)
        if got is None:
            if asked.get("across_sweep"):
                self.swept += _sweep_work(fitter, fit, asked.get("street") or ())
            listed: list[Any] | None = None if listing is None else []
            got = draw(fitter, fit, listing=listed, **asked), tuple(listed or ())
        held[key] = got
        if len(held) > KEPT_DRAWINGS:
            held.popitem(last=False)
        if listing is not None:
            listing.extend(got[1])
        return got[0]

    def outline(self, envelope: Any) -> list[list[list[float]]]:
        """:func:`flats.fit.draw.outline` of exactly this ground: the caller's
        own lists, as a drawing's are."""
        key = _exact(envelope)
        got = self._outlines.pop(key, None)
        if got is None:
            got = outline(envelope)
        self._outlines[key] = got
        if len(self._outlines) > KEPT_OUTLINES:
            self._outlines.popitem(last=False)
        return [[point[:] for point in ring] for ring in got]

    def hose(self, lot: Any, streets: Iterable[tuple[float, float, float, float]]) -> HoseGround | None:
        """The :class:`~flats.fit.fire.HoseGround` of exactly this lot line
        and these street lines."""
        streets = tuple(streets)
        if lot is None or lot.is_empty or not streets:
            return None
        key = (_exact(lot), streets)
        got = self._hose.pop(key, None)
        if got is None:
            got = HoseGround(lot, streets)
        self._hose[key] = got
        if len(self._hose) > KEPT_HOSE:
            self._hose.popitem(last=False)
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


def _sweep_work(fitter: Fitter, fit: Fit, street: Iterable[tuple[float, float, float, float]]) -> float:
    """Cells of ``fitter``'s grids at the fit's angle, times feet of street."""
    feet = sum(math.hypot(x2 - x1, y2 - y1) for x1, y1, x2, y2 in street)
    return sum(grid.rows * grid.cols for grid in _grids_at(fitter, fit.angle_deg)) * feet


def _fixed(value: Any) -> Any:
    return tuple(value) if isinstance(value, list) else value


def _exact(geom: Any) -> bytes | None:
    return None if geom is None else shapely.to_wkb(geom)
