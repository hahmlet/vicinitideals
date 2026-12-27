"""The rows of a rasterized envelope, held as runs or as bits.

:mod:`flats.fit.raster` asks "does a rectangle fit" of a grid of cells, one
grid for each angle of the sweep (some 180). FOLLOWUPS 289 (2026-12-21)
measured those questions, asked cell by cell, at two thirds of a county scan.
This module holds the same cells in two smaller ways:

- :class:`Runs`: most envelopes, turned any way, cross each row of cells in ONE
  unbroken run, so the grid is two numbers a row. A window ``d`` rows deep and
  ``w`` cells wide stands from row ``r`` where the least end of rows ``r ..
  r+d-1`` less their greatest start is ``w`` or more;
- :class:`Bits`: where some row is crossed twice (a notch, a hole), the grid
  is one bit a cell, sixty-four to a word. A window stands where the rows' bits,
  taken together, hold ``w`` in a row.

**The cells are the same cells, not near ones.** Which corners stand inside is
computed by one arithmetic (:func:`_crossings`, :func:`_reach`), in one order,
whichever way the rows are held and however many angles are read together; the
tests hold it to the cell-by-cell reading it replaced.

Every array keeps the row as its LAST axis, and any axis before the second to
last is a stack of grids: the same methods answer one grid or a whole sweep.
"""

from __future__ import annotations

import math
from collections import OrderedDict
from typing import Any, Callable, Sequence
from weakref import ref

import numpy as np
import shapely

#: Start of an empty row's run: past any column, so no window reaches over it.
FAR = 1 << 29
#: Widths a :class:`Bits` grid remembers its rows at.
WIDTHS_KEPT = 3
#: Bytes of those joined rows held at once by every grid there is. A lot's
#: searches are counted by their cells alone, and these are thirty times as many:
#: on a half acre at an eighth of a foot two gigabytes a screen, five screens of
#: it held together (1S102BD03800, 2026-12-26, twelve in all). Past it the rows
#: asked longest ago go, and are joined again if they are asked again.
WIDES_BYTES = 512_000_000
#: Words of :class:`Bits` worked on together: what a processor's cache holds.
BLOCK_WORDS = 1 << 16
#: ``_LOW[n]`` is a word with its ``n`` lowest bits set.
_LOW = np.array([(1 << n) - 1 for n in range(65)], dtype=np.uint64)


def _words(cols: int) -> int:
    return (cols + 63) >> 6


def _span_bits(first: np.ndarray, end: np.ndarray, words: int) -> np.ndarray:
    """The bits ``first <= c < end``, ``words`` words along a new first axis."""
    at = 64 * np.arange(words).reshape((-1,) + (1,) * first.ndim)
    return _LOW[np.clip(end - at, 0, 64)] & ~_LOW[np.clip(first - at, 0, 64)]


def _on(x: np.ndarray, n: int) -> np.ndarray:
    """Bit ``c`` answers for column ``c + n`` (the words are the second to
    last axis); off the end, unset."""
    if n < 0:
        return _back(x, -n)
    q, r = n >> 6, n & 63
    if q:
        y = np.zeros_like(x)
        if q < x.shape[-2]:
            y[..., :-q, :] = x[..., q:, :]
        x = y
    if not r:
        return x
    out = x >> np.uint64(r)
    if x.shape[-2] > 1:
        out[..., :-1, :] |= x[..., 1:, :] << np.uint64(64 - r)
    return out


def _back(x: np.ndarray, n: int) -> np.ndarray:
    q, r = n >> 6, n & 63
    out = np.zeros_like(x)
    words = x.shape[-2]
    if q < words:
        out[..., q:, :] = x[..., : words - q, :] << np.uint64(r)
        if r and q + 1 < words:
            out[..., q + 1 :, :] |= x[..., : words - q - 1, :] >> np.uint64(64 - r)
    return out


#: The most cells in a row some grid of a stack holds, and which grids hold it
#: (none: 0, and none of them).
Most = tuple[int, np.ndarray]
_NONE: Most = (0, np.zeros(0, dtype=np.int64))


def _joined(x: np.ndarray, after: Callable[[np.ndarray, int], np.ndarray], steps: int) -> np.ndarray:
    """``steps`` steps together from each: ``after(x, n)`` is ``x`` here and
    ``n`` steps on together, so two joins that overlap join as one."""
    size = 1
    while 2 * size <= steps:
        x = after(x, size)
        size *= 2
    return after(x, steps - size) if steps > size else x


def _most(
    x: np.ndarray,
    left: np.ndarray,
    size: int,
    after: Callable[[np.ndarray, int], np.ndarray],
    good: Callable[[np.ndarray], np.ndarray],
    limit: int,
) -> Most:
    """The most steps in a row any grid holds, up to ``limit``: ``x`` is
    ``size`` steps joined, on the grids ``left`` that hold so many, one or
    more. ``good(x)`` says which grids hold anywhere. A shorter hold always
    stands inside a longer one, so the answer is doubled up to, then settled by
    halves, and a grid that holds fewer than another is dropped there."""
    while 2 * size <= limit:
        twice = after(x, size)
        held = good(twice)
        if not held.any():
            break
        left, x, size = left[held], twice[held], 2 * size
    more, half = 0, 1 << (size.bit_length() - 1)
    while half:
        if more + half < size and size + more + half <= limit:
            held = good(after(x, more + half))
            if held.any():
                left, x, more = left[held], x[held], more + half
        half >>= 1
    return size + more, left


class Starts:
    """The columns a window may start on, row by row: what :meth:`Rows.starts`
    answers, and what a court behind a building is matched against."""

    __slots__ = ("x", "bits")

    def __init__(self, x: np.ndarray, bits: bool) -> None:
        #: As :class:`Bits` holds its rows where ``bits``; else, as
        #: :class:`Runs`, the first column and minus the last.
        self.x = x
        self.bits = bits

    def any(self) -> bool:
        return bool(self.x.any() if self.bits else ((self.x[0] + self.x[1]) <= 0).any())

    def first(self) -> tuple[int, int] | None:
        """The first window's row and column."""
        held = self.x.any(axis=0) if self.bits else (self.x[0] + self.x[1]) <= 0
        row = int(held.argmax())
        if not held[row]:
            return None
        if not self.bits:
            return row, int(self.x[0, row])
        word = int((self.x[:, row] != 0).argmax())
        low = int(self.x[word, row])
        return row, 64 * word + (low & -low).bit_length() - 1

    def mask(self, across: int) -> np.ndarray:
        """One bool a window, ``across`` columns of them."""
        if self.bits:
            flat = np.unpackbits(
                np.ascontiguousarray(self.x.T).astype("<u8").view(np.uint8), axis=1, bitorder="little"
            )
            return flat[:, :across].astype(bool)
        c = np.arange(across, dtype=np.int32)
        return (c >= self.x[0][:, None]) & (c <= -self.x[1][:, None])

    def moved(self, rows: int, cols: int, dr: int, dc: int) -> "Starts":
        """Row ``r`` and column ``c`` of a grid ``rows`` by ``cols`` answer
        for ``r + dr`` and ``c + dc`` here; nothing where that is off the end."""
        n = self.x.shape[1]
        r0, r1 = max(0, -dr), min(rows, n - dr)
        deep = max(len(self.x), _words(cols)) if self.bits else 2
        out = np.full((deep, rows), 0 if self.bits else FAR, dtype=self.x.dtype)
        if r0 < r1:
            out[: len(self.x), r0:r1] = self.x[:, r0 + dr : r1 + dr]
        if self.bits:
            return Starts(_on(out, dc), True)
        out[0] -= dc
        out[1] += dc
        return Starts(out, False)

    def _as_bits(self, words: int) -> np.ndarray:
        if not self.bits:
            return _span_bits(self.x[0], 1 - self.x[1], words)
        out = np.zeros((words, self.x.shape[1]), dtype=np.uint64)
        n = min(words, len(self.x))
        out[:n] = self.x[:n]
        return out

    def meet(self, other: "Starts") -> "Starts":
        """The windows both hold."""
        if not (self.bits or other.bits):
            return Starts(np.maximum(self.x, other.x), False)
        words = len(self.x) if self.bits else len(other.x)
        return Starts(self._as_bits(words) & other._as_bits(words), True)


class Rows:
    """The rows of one grid, or of a stack of them (module docstring)."""

    __slots__ = ("x", "cols", "_levels")
    #: Two rows' cells together.
    join: Any

    def __init__(self, x: np.ndarray, cols: int) -> None:
        self.x = x
        self.cols = cols
        #: ``_levels[k]`` joins the ``2**k`` rows from each. Built as asked.
        self._levels = [x]

    @property
    def rows(self) -> int:
        return self.x.shape[-1]

    def _down(self, x: np.ndarray, n: int) -> np.ndarray:
        return self.join(x[..., :-n], x[..., n:])

    def over(self, d: int) -> np.ndarray:
        """The ``d`` rows from each of one grid, joined; it keeps the steps,
        asked many depths in turn."""
        k = d.bit_length() - 1
        while len(self._levels) <= k:
            self._levels.append(self._down(self._levels[-1], 1 << (len(self._levels) - 1)))
        more = d - (1 << k)
        return self._down(self._levels[k], more) if more else self._levels[k]

    def starts(self, d: int, w: int) -> Starts | None:
        """Where a window ``d`` deep and ``w`` wide may start; None where the
        grid is smaller than the window."""
        if d < 1 or w < 1 or d > self.rows or w > self.cols:
            return None
        return self._starts(d, w)

    def _starts(self, d: int, w: int) -> Starts:
        raise NotImplementedError

    def _all(self) -> np.ndarray:
        return self.x if self.x.ndim == 3 else self.x[None]

    def deepest(self, w: int, beat: int = 0) -> Most:
        """The deepest window ``w`` wide any grid holds; none where it is no
        deeper than ``beat``."""
        if w < 1 or w > self.cols or beat >= self.rows:
            return _NONE
        # Rows first: they are quick to join, and few grids are left to narrow.
        x, left = self._wide_enough(_joined(self._all(), self._down, beat + 1), w)
        return _most(x, left, beat + 1, self._down, self._good(w), self.rows) if len(left) else _NONE

    def widest(self, d: int, beat: int = 0) -> Most:
        """The widest window ``d`` rows deep any grid holds; none where it is
        no wider than ``beat``."""
        if d < 1 or d > self.rows or beat >= self.cols:
            return _NONE
        return self._widest(_joined(self._all(), self._down, d), beat)

    def _wide_enough(self, x: np.ndarray, w: int) -> tuple[np.ndarray, np.ndarray]:
        """The grids with ``w`` cells in a row somewhere in ``x``, and which
        they are, as :meth:`_good` reads them."""
        raise NotImplementedError

    def _good(self, w: int) -> Callable[[np.ndarray], np.ndarray]:
        raise NotImplementedError

    def _widest(self, x: np.ndarray, beat: int) -> Most:
        raise NotImplementedError

    def any(self) -> bool:
        """Whether one grid holds any cell at all."""
        return bool(self.counts().any())


class Runs(Rows):
    """``x[0]`` is each row's first buildable cell and ``x[1]`` MINUS the cell
    past its last, so joining rows is one maximum; ``(FAR, 0)`` where empty."""

    __slots__ = ()
    join = np.maximum

    def _starts(self, d: int, w: int) -> Starts:
        x = self.over(d).copy()
        x[1] += w
        return Starts(x, False)

    def _good(self, w: int) -> Callable[[np.ndarray], np.ndarray]:
        return lambda x: (x[:, 0] + x[:, 1] <= -w).any(axis=1)

    def _wide_enough(self, x: np.ndarray, w: int) -> tuple[np.ndarray, np.ndarray]:
        held = self._good(w)(x)
        return x[held], np.nonzero(held)[0]

    def _widest(self, x: np.ndarray, beat: int) -> Most:
        wide = -(x[:, 0] + x[:, 1]).min(axis=1)
        best = int(wide.max())
        return (best, np.nonzero(wide == best)[0]) if best > beat else _NONE

    def counts(self) -> np.ndarray:
        """Buildable cells in each row of one grid."""
        return np.maximum(-(self.x[0].astype(np.int64) + self.x[1]), 0)

    def turned(self) -> "Runs":
        """One grid read half a turn round: the last row first, each from its
        far end."""
        first, past = self.x[0, ::-1], -self.x[1, ::-1]
        full = first < past
        return Runs(np.where(full, np.stack((self.cols - past, first - self.cols)), self._none()), self.cols)

    def _none(self) -> np.ndarray:
        """An empty row, as this grid holds one."""
        return np.array([[FAR], [0]], dtype=self.x.dtype)

    def bits(self) -> "Bits":
        """One grid, held the other way."""
        return Bits(_span_bits(self.x[0], -self.x[1], _words(self.cols)), self.cols)


class _Wides:
    """The joined rows every :class:`Bits` holds, the one asked longest ago
    first, no more than :data:`WIDES_BYTES` of them."""

    def __init__(self) -> None:
        self._held: OrderedDict[int, tuple[ref[Bits], ref[Bits], int, int]] = OrderedDict()
        self.size = 0

    def asked(self, of: Bits, w: int, at: Bits) -> None:
        """``of`` was asked its cells ``w`` in a row, and answered from
        ``at``."""
        word, size = id(at), at.x.nbytes * len(at._levels)
        got = self._held.pop(word, None)
        self.size += size - (got[3] if got else 0)
        self._held[word] = (*(got[:2] if got else (ref(of), ref(at, lambda _: self._gone(word)))), w, size)
        while self.size > WIDES_BYTES and len(self._held) > 1:
            _word, (of_ref, _at, wide, less) = self._held.popitem(last=False)
            self.size -= less
            held = of_ref()
            if held is not None:
                held._wides.pop(wide, None)

    def _gone(self, word: int) -> None:
        got = self._held.pop(word, None)
        self.size -= got[3] if got else 0


_WIDES = _Wides()


class Bits(Rows):
    """Bit ``c % 64`` of ``x[c // 64]`` is a row's cell ``c``."""

    __slots__ = ("_wides", "__weakref__")
    join = np.bitwise_and

    def __init__(self, x: np.ndarray, cols: int) -> None:
        super().__init__(x, cols)
        #: Where so many cells in a row stand, by how many (:meth:`_starts`).
        self._wides: dict[int, Bits] = {}

    @staticmethod
    def of(cells: np.ndarray) -> "Bits":
        """A grid given one bool a cell, ``cells[row, column]``."""
        rows, cols = cells.shape
        full = np.zeros((rows, 64 * _words(cols)), dtype=np.uint8)
        full[:, :cols] = cells
        packed = np.packbits(full, axis=1, bitorder="little").view("<u8").astype(np.uint64)
        return Bits(packed.T.copy(), cols)

    @staticmethod
    def _wide(x: np.ndarray, w: int) -> np.ndarray:
        """Bit ``c`` set where ``c .. c+w-1`` all are."""
        have = 1
        while have < w:
            step = min(have, w - have)
            x = x & _on(x, step)
            have += step
        return x

    def _starts(self, d: int, w: int) -> Starts:
        # A search asks many depths of one width: the last few widths are kept.
        at = self._wides.pop(w, None)
        if at is None:
            at = Bits(self._wide(self.x, w), self.cols)
            if len(self._wides) >= WIDTHS_KEPT:
                del self._wides[next(iter(self._wides))]
        self._wides[w] = at
        got = Starts(at.over(d), True)
        _WIDES.asked(self, w, at)
        return got

    @staticmethod
    def _held(x: np.ndarray) -> np.ndarray:
        return x.any(axis=(1, 2))

    def _good(self, w: int) -> Callable[[np.ndarray], np.ndarray]:
        return self._held

    def _wide_enough(self, x: np.ndarray, w: int) -> tuple[np.ndarray, np.ndarray]:
        # A row with fewer than ``w`` cells holds no ``w`` running.
        left = np.nonzero((np.bitwise_count(x).sum(axis=1, dtype=np.int32) >= w).any(axis=1))[0]
        x = self._wide(x[left], w)
        held = self._held(x)
        return x[held], left[held]

    def _widest(self, x: np.ndarray, beat: int) -> Most:
        x, left = self._wide_enough(x, beat + 1)
        if not len(left):
            return _NONE
        return _most(x, left, beat + 1, lambda y, n: y & _on(y, n), self._held, self.cols)

    def turned(self) -> "Bits":
        """One grid read half a turn round (:meth:`Runs.turned`)."""
        return Bits.of(Starts(self.x, True).mask(self.cols)[::-1, ::-1])

    def bits(self) -> "Bits":
        return self

    def counts(self) -> np.ndarray:
        return np.bitwise_count(self.x).sum(axis=0, dtype=np.int64)


def middle(rows: Runs | Bits) -> tuple[int, int] | None:
    """One grid's middle buildable cell, counted along its rows."""
    upto = np.cumsum(rows.counts())
    if not len(upto) or not upto[-1]:
        return None
    nth = int(upto[-1]) // 2
    r = int(np.searchsorted(upto, nth, side="right"))
    nth -= int(upto[r - 1]) if r else 0
    if isinstance(rows, Runs):
        return r, int(rows.x[0, r]) + nth
    line = Starts(rows.x[:, r : r + 1], True).mask(rows.cols)[0]
    return r, int(np.nonzero(line)[0][nth])


def stack(grids: Sequence[Runs | Bits]) -> Runs | Bits:
    """Grids held one way, as one stack: short ones padded with empty rows."""
    top = max(g.rows for g in grids)
    kind = type(grids[0])
    deep = max(g.x.shape[0] for g in grids)
    x = np.zeros((len(grids), deep, top), dtype=grids[0].x.dtype)
    if kind is Runs:
        x[:, 0] = FAR
    for i, g in enumerate(grids):
        x[i, : g.x.shape[0], : g.rows] = g.x
    return kind(x, max(g.cols for g in grids))


# --- reading the envelope ------------------------------------------------------


class _Lattice:
    """Corner points at each of many angles: ``nx[a]`` across and ``ny[a]`` up
    from ``(minx[a], miny[a])``, ``res`` apart."""

    def __init__(self, minx: np.ndarray, miny: np.ndarray, nx: np.ndarray, ny: np.ndarray, res: float) -> None:
        self.minx, self.miny, self.nx, self.ny, self.res = minx, miny, nx, ny, res
        self.top = int(ny.max())
        # The columns' step as their own first two corners have it.
        self.step = (minx + 1 * res) - minx

    def only(self, idx: np.ndarray, top: int) -> "_Lattice":
        out = _Lattice(self.minx[idx], self.miny[idx], self.nx[idx], self.ny[idx], self.res)
        out.top = top
        return out


def _reach(target: np.ndarray, on: _Lattice, dy: float) -> np.ndarray:
    """The first row whose reading ``(miny + r * res) + dy`` is at or past
    ``target``, clipped to ``0 .. ny``. Guessed by division, then settled
    against the reading itself, so rounding in the guess decides nothing."""
    base, ny, res = on.miny[:, None], on.ny[:, None], on.res
    r = np.clip(np.ceil((target - dy - base) / res), 0, ny).astype(np.int64)
    while True:
        less = (r > 0) & ((base + (r - 1) * res) + dy >= target)
        more = ~less & (r < ny) & ((base + r * res) + dy < target)
        if not (less.any() or more.any()):
            return r
        r = r - less + more


class _Edges:
    """The edges of one part at many angles, ``(angles, edges)``."""

    def __init__(self, x: np.ndarray, y: np.ndarray, start: np.ndarray, end: np.ndarray) -> None:
        self.x0, self.y0 = x[:, start], y[:, start]
        x1, y1 = x[:, end], y[:, end]
        #: A level edge crosses no reading: none sits on a vertex's line.
        self.level = self.y0 == y1
        self.low, self.high = np.minimum(self.y0, y1), np.maximum(self.y0, y1)
        with np.errstate(divide="ignore", invalid="ignore"):
            self.slope = (x1 - self.x0) / (y1 - self.y0)
        self.rise = y1 > self.y0


#: A crossing's row, how far along it, and whether the edge rises.
_Read = tuple[np.ndarray, np.ndarray, np.ndarray]


def _crossings(e: _Edges, on: _Lattice, dy: float) -> _Read:
    """Every place an edge crosses a row read ``dy`` off its line: the row
    (``angle * top + row``), how far along it, and whether the edge rises."""
    r0, r1 = _reach(e.low, on, dy), _reach(e.high, on, dy)
    many = np.where(e.level, 0, r1 - r0)
    aa, ee = np.nonzero(many > 0)
    count = many[aa, ee]
    total = int(count.sum())
    before = np.cumsum(count) - count
    rr = np.arange(total) - np.repeat(before - r0[aa, ee], count)
    yy = (np.repeat(on.miny[aa], count) + rr * on.res) + dy
    at = np.repeat(e.x0[aa, ee], count) + (yy - np.repeat(e.y0[aa, ee], count)) * np.repeat(e.slope[aa, ee], count)
    return np.repeat(aa * on.top, count) + rr, at, np.repeat(e.rise[aa, ee], count)


def _columns(
    a: np.ndarray, b: np.ndarray, minx: np.ndarray, step: np.ndarray, nx: np.ndarray, h: float
) -> tuple[np.ndarray, np.ndarray]:
    """The corners from ``a - h`` to ``b + h``: the first, and one past the last."""
    first = np.clip(np.ceil((a - h - minx) / step), 0, nx).astype(np.int64)
    last = np.clip(np.floor((b + h - minx) / step) + 1, 0, nx).astype(np.int64)
    return first, last


def _run_corners(reads: Sequence[_Read], on: _Lattice, h: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The corners inside each row, ``first <= c < last`` (``(angles, top)``),
    and which angles that is good for: False where some row is crossed more
    than twice, or its two readings do not join."""
    n, top = len(on.nx), on.top
    ok = np.ones(n, dtype=bool)
    got = []
    for key, at, rise in reads:
        # A closed ring crosses a row going up as often as going down: one of
        # each is one run, and which came first needs no sorting.
        ends = []
        for way in (rise, ~rise):
            where, seen = np.full(n * top, np.nan), np.bincount(key[way], minlength=n * top)
            where[key[way]] = at[way]
            ok &= ~(seen.reshape(n, top) > 1).any(axis=1)
            ends.append(where.reshape(n, top))
        a, b = np.minimum(*ends), np.maximum(*ends)
        ok &= ~(np.isnan(ends[0]) != np.isnan(ends[1])).any(axis=1)
        some = ~np.isnan(a)
        first, last = _columns(
            np.where(some, a, 0.0), np.where(some, b, 0.0), on.minx[:, None], on.step[:, None], on.nx[:, None], h
        )
        some &= first < last
        got.append((np.where(some, first, FAR), np.where(some, last, 0), some))
    (f0, l0, s0), (f1, l1, s1) = got
    ok &= ~(s0 & s1 & (np.maximum(f0, f1) > np.minimum(l0, l1))).any(axis=1)
    return np.minimum(f0, f1), np.maximum(l0, l1), ok


def _run_cells(reads: Sequence[_Read], on: _Lattice, h: float) -> tuple[np.ndarray, np.ndarray]:
    """:class:`Runs`' rows of cells at each angle, and which angles are good."""
    first, last, ok = _run_corners(reads, on, h)
    # A cell is inside where all four of its corners are.
    lo = np.maximum(first[:, :-1], first[:, 1:])
    hi = np.minimum(last[:, :-1], last[:, 1:]) - 1
    empty = lo >= hi
    return np.stack([np.where(empty, FAR, lo), np.where(empty, 0, -hi)], axis=1).astype(np.int32), ok


def _bit_cells(reads: Sequence[_Read], on: _Lattice, h: float) -> np.ndarray:
    """:class:`Bits`' rows of cells at each angle, crossed however often."""
    n, top, words = len(on.nx), on.top, _words(int(on.nx.max()))
    corners = np.zeros((words, n * top), dtype=np.uint64)
    for key, at, _rise in reads:
        # Each row's crossings, in order along it, pair off into the runs the
        # row spends inside (holes by the same crossings).
        order = np.lexsort((at, key))
        key, at = key[order], at[order]
        key, a, b = key[0::2], at[0::2], at[1::2]
        aa = key // top
        first, last = _columns(a, b, on.minx[aa], on.step[aa], on.nx[aa], h)
        full = first < last
        key, first, last = key[full], first[full], last[full]
        if not len(key):
            continue
        new = np.nonzero(np.diff(key, prepend=-1))[0]
        corners[:, key[new]] |= np.bitwise_or.reduceat(_span_bits(first, last, words), new, axis=1)
    corners = corners.reshape(words, n, top).transpose(1, 0, 2)
    both = corners[..., :-1] & corners[..., 1:]
    return both & _on(both, 1)


def _cells(e: _Edges, on: _Lattice, eps: float) -> list[Runs | Bits]:
    """The part's cells at each angle, held whichever way they allow."""
    h, top = eps / 2, on.top
    reads = [_crossings(e, on, dy) for dy in (-h, h)]
    x, ok = _run_cells(reads, on, h)
    out: list[Runs | Bits] = [
        Runs(rows[:, : ny - 1], nx - 1) for rows, nx, ny in zip(x, on.nx.tolist(), on.ny.tolist())
    ]
    idx = np.nonzero(~ok)[0]
    # A few angles at a time: arrays that stay in the processor's cache.
    block = max(1, BLOCK_WORDS // (top * _words(int(on.nx.max()))))
    for i0 in range(0, len(idx), block):
        some = idx[i0 : i0 + block]
        part = []
        for key, at, rise in reads:
            # The crossings come angle by angle: these angles', counted anew.
            begin, end = np.searchsorted(key, some * top), np.searchsorted(key, (some + 1) * top)
            mine = np.concatenate([np.arange(b, e) for b, e in zip(begin, end)])
            part.append((key[mine] - np.repeat((some - np.arange(len(some))) * top, end - begin), at[mine], rise[mine]))
        for i, rows in zip(some.tolist(), _bit_cells(part, on.only(some, top), h)):
            nx = int(on.nx[i]) - 1
            out[i] = Bits(rows[: _words(nx), : int(on.ny[i]) - 1], nx)
    return out


def _turned(xy: np.ndarray, angles: Sequence[float], origin: tuple[float, float]) -> tuple[np.ndarray, np.ndarray]:
    """``xy`` turned by minus each angle about ``origin``, ``(angles,
    vertices)`` each way: ``shapely.affinity.rotate``'s arithmetic, its order
    kept, so the coordinates are the ones it gives."""
    x0, y0 = origin
    rows = []
    for angle in angles:
        rad = -angle * math.pi / 180.0
        cosp, sinp = math.cos(rad), math.sin(rad)
        cosp = 0.0 if abs(cosp) < 2.5e-16 else cosp
        sinp = 0.0 if abs(sinp) < 2.5e-16 else sinp
        rows.append((cosp, sinp, x0 - x0 * cosp + y0 * sinp, y0 - x0 * sinp - y0 * cosp))
    cosp, sinp, xoff, yoff = (np.array(c)[:, None] for c in zip(*rows))
    x, y = xy[:, 0], xy[:, 1]
    return cosp * x + -sinp * y + xoff, sinp * x + cosp * y + yoff


class Turned:
    """One polygon turned to each of many angles about one point."""

    def __init__(self, part: Any, angles: Sequence[float], origin: tuple[float, float]) -> None:
        self._rings = [np.asarray(ring.coords)[:, :2] for ring in (part.exterior, *part.interiors)]
        ends = np.cumsum([len(ring) for ring in self._rings])
        #: Each edge runs from a vertex to the next, but for each ring's last.
        self._start = np.setdiff1d(np.arange(ends[-1]), ends - 1)
        self._ends = [0, *ends.tolist()]
        self._x, self._y = _turned(np.concatenate(self._rings), angles, origin)

    def bounds(self) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        x, y = self._x[:, : self._ends[1]], self._y[:, : self._ends[1]]
        return x.min(axis=1), y.min(axis=1), x.max(axis=1), y.max(axis=1)

    def polygons(self) -> np.ndarray:
        """As shapes, one an angle."""
        both = np.stack([self._x, self._y], axis=-1)
        rings = [shapely.linearrings(both[:, a:b]) for a, b in zip(self._ends, self._ends[1:])]
        return shapely.polygons(rings[0], holes=np.stack(rings[1:], axis=1) if rings[1:] else None)

    def cells(self, at: np.ndarray, on: tuple[np.ndarray, ...], res: float, eps: float) -> list[Runs | Bits]:
        """Its cells at the angles ``at`` names, on a lattice each: ``on`` is
        their ``(minx, miny, columns, rows)``."""
        if not len(at):
            return []
        minx, miny, ncols, nrows = on
        edges = _Edges(self._x[at], self._y[at], self._start, self._start + 1)
        return _cells(edges, _Lattice(minx, miny, ncols + 1, nrows + 1, res), eps)


def sweep(
    part: Any, angles: Sequence[float], res: float, origin: tuple[float, float], eps: float, most: int
) -> list[tuple[Runs | Bits, float, float] | None]:
    """One polygon turned to each angle: its rows of cells, and the corner
    they are counted from. None where no cell is buildable, or where the grid
    is past ``most`` cells."""
    turned = Turned(part, angles, origin)
    minx, miny, maxx, maxy = turned.bounds()
    ncols = np.maximum(1, np.ceil((maxx - minx) / res)).astype(np.int64)
    nrows = np.maximum(1, np.ceil((maxy - miny) / res)).astype(np.int64)
    at = np.nonzero(ncols * nrows <= most)[0]
    out: list[tuple[Runs | Bits, float, float] | None] = [None] * len(angles)
    found = turned.cells(at, (minx[at], miny[at], ncols[at], nrows[at]), res, eps)
    for i, cells in zip(at.tolist(), found):
        if cells.any():
            out[i] = (cells, float(minx[i]), float(miny[i]))
    return out


def with_run(
    grids: Sequence[Runs | Bits], grounds: Sequence[tuple[Runs | Bits, int, int]], over: int
) -> Runs | Bits:
    """The windows of each grid whose court runs ``over`` rows on, as rows.

    ``grounds`` is each grid's ``(cells, row0, col0)``: its cell ``(r, c)`` is
    the ground's ``(r + row0, c + col0)``. A window from row ``r`` with its run
    past the high-row end stands on the grid's rows ``r .. r+d-1`` and the
    ground's ``r .. r+d-1+over``: that is ``d`` rows running of "this row of the
    grid, and the ground's ``over + 1`` from it". So the deepest window with its
    run is :meth:`deepest` of those rows, and the widest is :meth:`widest`.
    Twice as many grids come back: the run past the high-row end, then past the
    low-row end. All of one kind: runs where every grid and ground is runs."""
    env = stack(grids)
    top = env.rows
    runs = isinstance(env, Runs)
    x = np.zeros((len(grids), env.x.shape[1], top + 2 * over), dtype=env.x.dtype)
    if runs:
        x[:, 0] = FAR
    for i, (cells, row0, col0) in enumerate(grounds):
        # The ground's own row g is this frame's g - row0 + over.
        g0, g1 = max(0, row0 - over), min(cells.rows, top + over + row0)
        if g0 >= g1:
            continue
        rows = Starts(cells.x[:, g0:g1], isinstance(cells, Bits)).moved(g1 - g0, env.cols, 0, col0).x
        deep = min(len(rows), x.shape[1])
        x[i, :deep, g0 - row0 + over : g1 - row0 + over] = rows[:deep]
    on = _joined(x, env._down, over + 1)
    return type(env)(
        np.concatenate([env.join(env.x, on[..., over : over + top]), env.join(env.x, on[..., :top])]), env.cols
    )
