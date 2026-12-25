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

And so is what a search asks of each place it lists (rel29-speed,
2026-12-23): the ways a drive could run from it and the drive proven to it
were worked out four times in five for a place already read, once for each
foundation and each way the plan is stood. :meth:`Searches.kept` hands back the answer to exactly the
same question, and nothing else: what the answer rests on is the key.

Much of what an answer rests on is a big thing asked after again and again: a
zone's rules, the lot, an envelope. :meth:`Searches.one` hands back one small
object for all that are equal, so a key holds that and is quick to compare
(FOLLOWUPS 394).

One listing is dear however it is held: the window nearest the street at every
cell across the lot (``across_sweep``) measures every window against every foot
of street. :attr:`Searches.swept` counts that work, in windows times street
points, and :attr:`Searches.sought` the part of it asked for by a search that
stops at its share (:data:`flats.ingest.all_holds.SWEPT_MAX`). It counts work and not seconds, so a
lot is cut at the same place every time.

And one lot is dear however its searches are held: big ones ask for thousands
of listings (32E05D 01204, over two hours on release 31). :class:`Work` counts
every search, listing and drawing made for a lot, over all the times it is screened,
the same way, and past :data:`WORK_MAX` (:attr:`Searches.spent`) the searches
that would stand a plan somewhere better look no more (FOLLOWUPS 526). The
plan drawn by then is read by every check as always; the lot only misses what
was still to be tried.
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Any, Callable, Hashable, Iterable, Mapping, TypeVar
from weakref import WeakKeyDictionary, ref

import shapely

from flats.fit.draw import Drawing, _grids_at, _Placed, outline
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
#: Answers kept of one kind of question (:meth:`Searches.kept`), a few
#: kilobytes each: more places than a lot's searches list between them. Past it
#: the one asked longest ago goes, and is worked out again.
KEPT_ANSWERS = 12_000

#: What :func:`flats.fit.draw.draw` reads of a :class:`~flats.fit.rectangle.
#: Fit`: two that share these are drawn alike.
DRAWN_OF_FIT = ("across_ft", "angle_deg", "orientation", "court_across_ft")

#: What a listing costs beside its cells and its sweep, and a window drawn, in
#: cells of ground read. Measured on release 31's slowest lots, where a second
#: does 4 to 11 million of it.
LISTING_WORK = 20_000
WINDOW_WORK = 3_000
#: A search built reads its cells, over every angle, this many times as fast.
SEARCH_SHARE = 40
#: How much of it one lot may have before nothing more is looked for: some ten to
#: fifteen minutes. Fifteen of release 31's 58,847 lots took over ten.
WORK_MAX = 4e9

T = TypeVar("T")
#: Outlines of a searched ground kept.
KEPT_OUTLINES = 32
#: Things told apart by :meth:`Searches.one`: some dozens on the lots sampled.
KEPT_ONES = 512
#: Hose grounds kept: one lot has one lot line and a few sets of streets.
KEPT_HOSE = 8


class Itself:
    """``it``, alike only to itself: a key's word for what is too big to
    compare and is the same object all through a run (the roads, the ground's
    elevations). It holds it, so nothing else is ever taken for it."""

    __slots__ = ("it",)

    def __init__(self, it: Any) -> None:
        self.it = it

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Itself) and other.it is self.it

    def __hash__(self) -> int:
        return id(self.it)


class Work:
    """The work done for one lot, shared by all the :class:`Searches` it is
    screened with."""

    __slots__ = ("done",)

    def __init__(self) -> None:
        self.done = 0


class Searches:
    """One lot's searches, by exactly what each was built on."""

    __slots__ = ("_answers", "_drawn", "_grounds", "_cell", "_held", "_hose", "_last_outline", "_ones", "_outlines", "_told", "sought", "swept", "work")

    def __init__(self, work: Work | None = None) -> None:
        self.work = work or Work()
        self._held: OrderedDict[tuple[Any, ...], tuple[Fitter, int]] = OrderedDict()
        self._grounds: OrderedDict[tuple[Any, ...], Any] = OrderedDict()
        # By the search itself, and gone with it.
        self._drawn: WeakKeyDictionary[
            Fitter, tuple[OrderedDict[tuple[Any, ...], Any], OrderedDict[tuple[Any, ...], Any]]
        ] = WeakKeyDictionary()
        self._outlines: OrderedDict[bytes, list[list[list[float]]]] = OrderedDict()
        self._hose: OrderedDict[tuple[Any, ...], HoseGround] = OrderedDict()
        self._answers: dict[str, OrderedDict[Hashable, Any]] = {}
        self._told: tuple[Any, Hashable, Any] | None = None
        # The last asked of each: a search asks the same of window after window.
        self._cell: tuple[Any, float | None, tuple[float, ...]] | None = None
        self._last_outline: tuple[Any, list[list[list[float]]]] | None = None
        # By the thing's id, which is its own while it is held here.
        self._ones: OrderedDict[int, tuple[Any, Itself]] = OrderedDict()
        #: The work of every ``across_sweep`` listing of a fit not asked about
        #: before.
        self.swept = 0
        #: How much of it a search that stops when it has had its share asked for.
        self.sought = 0

    @property
    def spent(self) -> bool:
        """Whether the lot has had all the work it may (:data:`WORK_MAX`)."""
        return self.work.done >= WORK_MAX

    def afresh(self) -> Searches:
        """Nothing held, for another screen of the same lot: its work goes on
        being counted."""
        return Searches(self.work)

    def __reduce__(self) -> tuple[type[Searches], tuple[()]]:
        """A copy of a lot starts with nothing held, and works out the same."""
        return Searches, ()

    def kept(self, kind: str, key: Hashable, ask: Callable[[], T]) -> T:
        """``ask()``, or its answer where this ``kind`` of question was asked
        with exactly this ``key``: everything the answer rests on. What comes
        back is shared, so ``ask`` answers with something nobody changes."""
        held = self._answers.setdefault(kind, OrderedDict())
        if key in held:
            held.move_to_end(key)
            return held[key]
        got = held[key] = ask()
        if len(held) > KEPT_ANSWERS:
            held.popitem(last=False)
        return got

    def one(self, value: Any) -> Itself:
        """One word for ``value`` and all that equal it: the first of them."""
        got = self._ones.get(id(value))
        if got is not None:
            return got[1]
        word = next(
            (w for v, w in self._ones.values() if w.it is v and type(v) is type(value) and _equal(v, value)), None
        ) or Itself(value)
        self._ones[id(value)] = value, word
        if len(self._ones) > KEPT_ONES:
            self._ones.popitem(last=False)
        return word

    def told(self, plan: Any, key: Hashable, ask: Callable[[], T]) -> T:
        """``ask()``, what ``plan`` itself says to a question ``key``, or its
        answer where that was the last thing asked: a search stands one plan
        at hundreds of windows in a row. ``plan`` is told apart as an object
        and is never held."""
        if self._told is not None and self._told[0]() is plan and self._told[1] == key:
            return self._told[2]
        got = ask()
        self._told = ref(plan), key, got
        return got

    def drawn_at(
        self,
        draw: Callable[..., Drawing | None],
        fitter: Fitter,
        fit: Fit,
        *,
        where: _Placed,
        how: object,
        **asked: Any,
    ) -> dict[str, Any] | None:
        """``draw`` of exactly these at the window ``where``, as
        :meth:`~flats.fit.draw.Drawing.to_json` gives it without the ground:
        the caller's own lists. ``how`` stands for the fit and ``asked``
        (:meth:`how`)."""
        grid = where.grid
        key = (
            how, self._cell_at(fitter, fit.angle_deg),
            grid.angle_deg, grid.res, grid.minx, grid.miny, tuple(grid.origin),
            where.row, where.col, where.d_cells, where.low, where.left,
        )

        def ask() -> dict[str, Any] | None:
            self.work.done += WINDOW_WORK
            got = draw(fitter, fit, where=where, **asked)
            return None if got is None else got.to_json()

        got = self.kept("window", key, ask)
        return None if got is None else {
            name: [point[:] for point in v] if isinstance(v, list) else v for name, v in got.items()
        }

    def _cell_at(self, fitter: Fitter, angle_deg: float | None) -> tuple[float, ...]:
        """The size of cell ``fitter`` was searched at at this angle."""
        last = self._cell
        if last is None or last[0]() is not fitter or last[1] != angle_deg:
            last = self._cell = ref(fitter), angle_deg, tuple(g.res for g in _grids_at(fitter, angle_deg)[:1])
        return last[2]

    def how(self, fit: Fit, asked: Mapping[str, Any]) -> object:
        """One object for every drawing asked for in exactly these words."""
        key = (*map(fit.__getattribute__, DRAWN_OF_FIT), *((name, _fixed(asked[name])) for name in sorted(asked)))
        return self.kept("how drawn", key, object)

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
        held, made = self._drawn.setdefault(fitter, (OrderedDict(), OrderedDict()))
        how = (listing is None, *((name, _fixed(asked[name])) for name in sorted(asked)))
        got = held.pop((fit, how), None)
        if got is None:
            # Another fit of the same room: drawn the same, and its sweep
            # counted, so what a search is allowed does not rest on this.
            same = (*map(fit.__getattribute__, DRAWN_OF_FIT), how)
            got = made.pop(same, None)
            if got is None:
                listed: list[Any] | None = None if listing is None else []
                work: list[int] = []
                more = {"swept_work": work} if asked.get("across_sweep") else {}
                got = draw(fitter, fit, listing=listed, **asked, **more), tuple(listed or ()), sum(work)
                cells = sum(g.rows * g.cols for g in _grids_at(fitter, fit.angle_deg))
                self.work.done += LISTING_WORK + cells + got[2]
            made[same] = got
            if len(made) > KEPT_DRAWINGS:
                made.popitem(last=False)
            self.swept += got[2]
        held[(fit, how)] = got
        if len(held) > KEPT_DRAWINGS:
            held.popitem(last=False)
        if listing is not None:
            listing.extend(got[1])
        return got[0]

    def outline(self, envelope: Any) -> list[list[list[float]]]:
        """:func:`flats.fit.draw.outline` of exactly this ground: the caller's
        own lists, as a drawing's are."""
        if self._last_outline is not None and self._last_outline[0] is envelope:
            got = self._last_outline[1]
        else:
            key = _exact(envelope)
            got = self._outlines.pop(key, None)
            if got is None:
                got = outline(envelope)
            self._outlines[key] = got
            if len(self._outlines) > KEPT_OUTLINES:
                self._outlines.popitem(last=False)
            self._last_outline = envelope, got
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

    def fitter(
        self, geom: Any, angles: Iterable[float], ground: Any, *, res: float = GRID_FT, building_off: Any = None
    ) -> Fitter:
        """The :class:`Fitter` on this envelope, ground, set of angles and
        size of cell, with the ground closed to the building alone."""
        angles = tuple(angles)
        key = (_exact(geom), angles, _exact(ground), res, _exact(building_off))
        got = self._held.pop(key, None)
        if got is None:
            fitter = Fitter(geom, angles, res=res, ground=ground, building_off=building_off)
            got = fitter, sum(grid.cells.x.nbytes for grid in fitter.grids)
            self.work.done += sum(grid.rows * grid.cols for grid in fitter.grids) // SEARCH_SHARE
        self._held[key] = got
        size = sum(held for _fitter, held in self._held.values())
        while size > KEPT_BYTES and len(self._held) > 1:
            _key, (_fitter, gone) = self._held.popitem(last=False)
            size -= gone
        return got[0]


def kept(lot: Any, kind: str, key: Hashable, ask: Callable[[], T]) -> T:
    """:meth:`Searches.kept` of ``lot``'s own searches; asked straight out of
    one that holds none."""
    held = getattr(lot, "searches", None)
    return ask() if held is None else held.kept(kind, key, ask)


def _equal(a: Any, b: Any) -> bool:
    """Whether two things are equal; those that cannot say are not."""
    try:
        return bool(a == b)
    except (TypeError, ValueError):
        return False


def _fixed(value: Any) -> Any:
    return tuple(value) if isinstance(value, list) else value


def rings(plan: Mapping[str, Any] | None, names: Iterable[str]) -> tuple[Any, ...]:
    """The rings ``plan`` draws under ``names``, as a key."""
    return tuple(None if not (ring := (plan or {}).get(name)) else tuple(map(tuple, ring)) for name in names)


def _exact(geom: Any) -> bytes | None:
    return None if geom is None else shapely.to_wkb(geom)


exact = _exact
