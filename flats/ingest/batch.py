"""How a bridge run spends 137's cores and memory: costliest lots first, answers kept.

A bound runs the bridge twice over the same lots -- the code before a
change, then after it -- and 137 runs one heavy job at a time
(docs/ops/parallel-agents.md rule 5). Measured 2026-10-06 (FOLLOWUPS 46),
two things made each run cost more than its lots:

- **The BEFORE was recomputed on every retry.** A lane iterating on a fix
  re-ran the same base commit over the same lots each time (street-class:
  four times in a day), although neither had moved.
- **The lots were dealt in file order.** A 37-acre right-of-way polygon in
  the last chunk ran alone for 21 minutes after 96% of the lots were done,
  fifteen of sixteen threads idle and the next lane waiting on the lock
  (rank-colour bound A: a third of the run).

:func:`plan` deals the costliest lots first, and a lot worth a chunk on its
own runs on its own, so the giants run beside the small lots instead of
after them. What a lot costs -- its seconds, and the memory its worker
reaches -- is read from the :class:`LotBook`: what the lot cost the last
time a run screened it. A lot the book does not hold is estimated from its
area (:func:`cost`, :func:`need_gb`). Area is a poor guide to either
(FOLLOWUPS 46 proof 2, 2026-10-07: a 2-acre lot took 5.2 GB and 224 s, a
54-acre one 1.9 GB and 189 s; the slowest 1% of lots were 37% of the
work), so the book is what puts a repeat run in the right order, and an
estimate is only where a first run starts.

Started together the giants are in memory together -- two runs' worth
OOM-killed 137 on 2026-10-03 -- so a chunk starts only while the memory the
machine has free, less what the chunks in flight may still grow into,
covers what it may add and a reserve (:func:`choose`). Both are read live:
the machine's ``MemAvailable`` and each worker's resident set, every
second. A chunk's lots run the hungriest first, and a chunk in flight is
held only to what its unfinished lots may reach. Proof 3 (2026-10-07)
measured the price of holding more: every chunk held to its hungriest lot
until it ended, a booked peak taken a quarter larger and an area estimate
twice what a lot reached kept 5 or 6 of 16 workers busy through the second
half of the run (3,220 s at 16 workers, 3,340 s at 14 with the book;
the old pool took 3,640 s at 14, and the work was ~1,950 s a worker).

A worker the kernel kills anyway costs one lot. Each worker reports the lot
it starts and every lot it finishes, so when one dies the lots it finished
are kept, the lot it was screening runs again alone -- no other heavy chunk
beside it -- and the rest of its chunk goes back in the queue, while a fresh
worker takes its place. A lot that kills a worker a second time stops the
run with an error naming it; the finished chunks are kept, and with
``--cache`` a re-launch resumes from them. (A ``multiprocessing.Pool``
quietly replaces a dead worker and waits forever for its chunk: rank-colour
bound3, 2026-10-06, hung 2 h 20 min holding the lock. A
``ProcessPoolExecutor`` breaks and loses every chunk in flight: proof 2 ran
83 chunks again and lost ~1,500 s.) Workers offer themselves first to the
OOM killer (``oom_score_adj`` 1000), so it takes a worker, not the parent
that holds the run.

:class:`AnswerCache` keeps every lot's records under a key that changes
when anything the answer is computed from changes: the lot's own row as
the worker receives it, every file under the ``flats`` package but its
tests (the code, ``flats/config`` and the provenance documents the corpus
loads -- the screen reads nothing else in the repository, audited
2026-10-06), the interpreter and installed packages, the sweep step, and
the name, size and modification time of every file in each input
directory a worker reads (corridor maps, street centrelines, curbs and
widths, elevation tiles). A key never names a stale answer; at worst it
misses. A run writes each computed chunk to the cache as it finishes, so a
run that dies resumes from its last chunk. The book sits beside the cached
answers (``book.parquet`` in the cache directory) and outlives code
versions: what a lot costs barely moves when the code does.

**The tail** (FOLLOWUPS 244, rel16 2026-12-04): a 160k-lot bound ended on
21 heavy chunks run one at a time, about one an hour. The parent held
10 GB, fifteen idle workers about 1 GB each, and with 3 GB free and a
3 GB reserve no second heavy chunk could start. So now:

- **An idle worker that waits on memory is retired.** When a chunk is held
  and a worker has sat idle :data:`RETIRE_AFTER_SECONDS`, it is sent home
  and its memory is the machine's again; a worker is spawned again, with
  the chunk it is for, when :func:`choose` finds room for the chunk and the
  worker's own baseline (a new worker is weighed as holding nothing). A
  worker that finishes is always the next idle one, so holding idle workers
  while every waiting chunk is held buys nothing.
- **The reserve shrinks when little is in flight** (:func:`reserve_for`):
  :data:`RESERVE_FLOOR_GB`, and :data:`RESERVE_PER_HEAVY_GB` more for each
  heavy chunk in flight, up to :data:`RESERVE_GB`. It covers the chunks in
  flight that may outgrow their estimate, and with one in flight there is
  one to cover.
- **A worker's memory is what it holds of its own.** Workers are forked from
  the parent, so a worker's resident set counts the pages it shares with the
  parent -- 10 GB of input rows on a big run -- which its exit does not free
  and its lots do not grow. Each worker reads that shared part when it is
  ready and at each chunk it starts (``smaps_rollup``, Linux 4.14+; none
  where it cannot be read), and both its resident set and each lot's peak
  are taken less it.
- **Why a chunk is held is logged**, once each time the reason changes:
  ``held: next chunk needs X GB, Y GB free, Z in flight``.
- **The book is saved as the run goes** (at most every
  :data:`BOOK_SAVE_SECONDS`, and after every chunk whose lots took that
  long), so a killed run keeps what its lots cost.
- **With ``release_rows`` the parent lets go of the rows it has dealt**: the
  lots the cache answered before any worker starts, and each lot once its
  records are kept.

None of it moves an answer: ``lots.parquet`` holds the same records in the
same order -- the order of the lots as read -- whatever order they ran in,
on whichever worker, and whichever came from the cache. ``timings.parquet``
beside it says what each lot cost: seconds, the worker's peak memory during
that lot alone (``peak_mb``), what the worker held after it (``rss_mb``),
and the estimate it was started under (``need_gb``).
"""

from __future__ import annotations

import gc
import hashlib
import json
import math
import os
import re
import sys
import time
import traceback
import uuid
from bisect import bisect_right
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SQFT_PER_ACRE = 43_560.0

#: A lot's seconds when the book does not hold it: a floor (loading, the
#: sweep's setup) and its area. Loosely fitted on proof 2 (2026-10-07):
#: medians 0.2 s under 0.1 acre, 16 s at 1-2 acres, 48 s at 2-5; generous
#: above that, so an unknown giant is dealt early.
SECONDS_FLOOR = 0.3
SECONDS_PER_ACRE = 10.0

#: A lot's peak memory when the book does not hold it, as the worker's
#: resident set in GB: ``NEED_BASE_GB + NEED_LOG_GB * ln(1 + acres)``.
#: Fitted to about the 90th percentile of each band of proof 3's peaks,
#: each a lot's own (2026-10-07, 9,936 lots): 0.95 GB under 0.25 acre,
#: 0.9 at 0.25-1, 1.3 at 1-2, 2.4 at 2-5, 2.7 at 5-20, 3.1 above; the
#: worst 5.1 GB at 3 acres and 8.6 at 37. (Proof 2's peaks were each
#: worker's highest of the run so far, and twice as high.) A lot the
#: estimate misses badly kills its worker once and is booked from then on.
#: A booked peak is taken as it was: the margin for a lot that grew since
#: is the reserve, shared, where a margin on each lot in flight is paid
#: sixteen times over.
NEED_BASE_GB = 0.85
NEED_LOG_GB = 0.75

#: The book's column saying its peaks are what a worker held of its own
#: (:func:`_shared_mb` taken off); a book without it has its peaks unread.
PEAK_BASIS_COLUMN = "peak_basis"


def old_peak_mb(seconds: float, peak_mb: float | None) -> float | None:
    """A peak booked with what its worker held from the lots before it, held to
    what a lot of its seconds can have reached (:data:`OLD_PEAK_GREW_GB`)."""
    if peak_mb is None:
        return None
    grew = next((g for under, g in OLD_PEAK_GREW_GB if seconds < under), None)
    return peak_mb if grew is None else min(peak_mb, (FRESH_GB + grew) * 1024)


def lot_peak_mb(peak_mb: float, held_mb: float, fresh_mb: float) -> float:
    """What a fresh worker would have reached in a lot: the worker's peak less
    what it held at the lot's start beyond what it held when it was fresh."""
    return peak_mb - max(0.0, held_mb - fresh_mb)

#: A booked lot whose area moved by more than this share is a new lot.
BOOK_AREA_TOLERANCE = 0.02

#: A lot's peak from the standing lot times is taken this much higher: it
#: was measured under other code (rel19 to rel20: the 99th percentile of the
#: change was 1.10x on lots over 4 GB, 1.27x under 1 GB; FOLLOWUPS 287).
STANDING_PEAK_MARGIN = 1.15

#: The environment variable naming the standing lot times (:class:`LotTimes`)
#: when a run is not given ``lot_times``; unset and not given, there is none.
LOT_TIMES_ENV = "FLATS_LOT_TIMES"

#: A chunk that may reach this much is heavy: a heavy chunk that cannot
#: start yet holds back the heavy chunks behind it.
SMALL_GB = 2.0

#: Where a run on the machine pool parts its lots by what they may reach
#: (:func:`need_gb`, GB) before it deals them into chunks (FOLLOWUPS 320). A
#: chunk is admitted at its hungriest lot, so one 2.5 GB lot among fifty booked
#: its whole chunk at 2.5 GB: rel25's 347 such lots of 40,038 put 211 of its
#: 860 chunks and 68% of its work at 2 GB or more; dealt apart, 23 and 17%.
NEED_TIERS_GB = (1.6, 2.0, 2.5, 3.5, 5.0, 8.0)

#: Memory kept free beside everything in flight and what it may grow into:
#: at most this (:func:`reserve_for`) ...
RESERVE_GB = 3.0

#: ... at least this, with no heavy chunk in flight ...
RESERVE_FLOOR_GB = 1.0

#: ... and this much more for each heavy chunk in flight.
RESERVE_PER_HEAVY_GB = 1.0

#: Memory left free on the host a machine is only a part of, in GB, for the others
#: on it (:func:`host_available_gb`). 137 is a container beside production's: at
#: 20:39 UTC on 2026-12-28 it said 17 GB free while the host had none left, and the
#: kernel killed one of its workers (FOLLOWUPS 574).
HOST_SPARE_GB = 4.0

#: A worker idle this long while every waiting chunk is held is retired, its
#: memory handed back to the machine (FOLLOWUPS 244).
RETIRE_AFTER_SECONDS = 60.0

#: The book is saved at most this often while a run goes, and after any
#: chunk whose lots took this long together.
BOOK_SAVE_SECONDS = 30.0

#: How often a parent releasing its rows hands its freed heap back.
PARENT_TRIM_SECONDS = 60.0

#: A worker whose lot took this much more than it held before hands its freed
#: heap back after it, or the high-water of that lot would stay resident for the
#: rest of the run.
TRIM_MB = 32.0
#: A worker whose lot took this much more collects what it left first: three lots
#: in a row were booked at 12 GB for the first of them (2026-12-26).
COLLECT_MB = 256.0

#: The book's word for peaks that are the lot's own (:func:`lot_peak_mb`): what a
#: fresh worker would have reached in it. Until FOLLOWUPS 574 a peak was all the
#: worker held, with what every lot before had left there: rel37's lots of under
#: a second were booked at 3.3 GB each, for they ran late on workers of 2.6 GB.
LOT_BASIS = "lot"

#: What a lot can have reached, by its seconds, for a peak booked before
#: :data:`LOT_BASIS`: (seconds under, GB over a fresh worker). A peak above it was
#: the worker's, not the lot's. A slower lot's peak is taken as booked. With this a
#: lot is booked at 1.2 GB under 3 s and at 1.7 GB over: 1,000 costly lots timed on
#: 2026-12-29 reached 1.04 GB under 3 s, and 6 of the rest over 1.7, 2.24 at most,
#: which the reserve covers. Over 1.74 GB, times :data:`STANDING_PEAK_MARGIN`, they
#: would be heavy (:data:`SMALL_GB`) and two filled a laptop.
OLD_PEAK_GREW_GB = ((3.0, 0.3), (300.0, 0.8))
#: What a fresh worker holds on the pool, in GB, for that reading (0.84 measured).
FRESH_GB = 0.9

#: Chunks per worker the costs are cut to: the finer, the shorter the tail
#: a run ends on (its last chunks are its cheapest lots).
CHUNKS_PER_WORKER = 8

#: How often the parent re-reads memory while nothing reports, in seconds.
POLL_SECONDS = 1.0

#: A worker whose shared memory fell this far, in MB, since it was ready
#: holds pages the parent freed after forking it, as its own: once the
#: parent and the other workers forked with it have let them go, they are
#: the worker's alone, though no lot of its uses them. Its lots' seconds are
#: booked, not their peaks, and what it holds is weighed less the drop.
SHARED_DROP_MB = 2048.0

#: How often the parent logs each worker's own and shared memory, in seconds.
MEMORY_LOG_SECONDS = 600.0

#: Bumped when the cache's layout or the key's recipe changes.
CACHE_FORMAT = 1


# --- what a lot costs ------------------------------------------------------------


def _area(row: Mapping[str, Any]) -> float:
    try:
        area = float(row.get("area_sqft") or 0.0)
    except (TypeError, ValueError):
        return 0.0
    return area if math.isfinite(area) and area > 0 else 0.0


def _acres(row: Mapping[str, Any]) -> float:
    return _area(row) / SQFT_PER_ACRE


def _same_lot(booked_acres: float, acres: float) -> bool:
    return abs(booked_acres - acres) <= BOOK_AREA_TOLERANCE * max(booked_acres, acres)


@contextmanager
def _locked(path: Path) -> Iterator[None]:
    """``path``'s lock file held, where the system has one (two runs ending
    together must not each write the table without the other's lots)."""
    try:
        import fcntl
    except ImportError:  # Windows: tests only; runs are on Linux
        yield
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name(f".{path.name}.lock"), "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


@dataclass
class LotTimes:
    """What each lot cost the last time any run screened it: one table that
    outlives run folders (FOLLOWUPS 286 and 287, 2026-12-17).

    A run's own :class:`LotBook` starts empty in a new run folder, so a new
    run was dealt by area, which says little of what a lot costs (rel19 to
    rel20, 355,309 lots: a lot's last time explains 93% of the spread of its
    next on a log scale, its area 4%). This table is read where the run's
    book holds nothing: a lot's seconds (:meth:`LotBook.seconds`), for the
    order the lots are dealt in and the pool's estimate of a chunk, and its
    peak (:meth:`LotBook.peak_gb`, FOLLOWUPS 287), for the memory a chunk is
    admitted on -- times :data:`STANDING_PEAK_MARGIN`, as it was measured
    under other code. A lot's peak barely moves between versions (rel19 to
    rel20, 443,002 lots: none grew by half, the 99th percentile 1.1x to
    1.27x; of the 273 lots that peaked over 3 GB, the last run's peak was
    within 80% for 99%, the area estimate for 18%) and the first hours of a
    scan, its biggest lots, are where every pool kill of rel20 fell. Every run
    folds the lots it timed back in as it ends (:meth:`absorb`), the newest
    timing of a lot replacing the last. The finish forecast on
    compute.ketch.media sums the seconds over a scan's list. Nothing here
    moves an answer: neither the order lots run in nor when they start does.

    On disk: ``TLID``, ``acres``, ``seconds``, ``peak_mb`` (a worker's own
    peak in that lot, MB; empty when it was not read), ``run`` (the run
    folder that timed it) and ``at`` (when that run folded it in, Unix
    seconds). A table written before peaks were kept reads as holding none.
    ``peak_basis`` is :data:`LOT_BASIS` where the peak is the lot's own; any
    other is read through :func:`old_peak_mb`.
    """

    path: Path
    #: TLID -> (acres, seconds, peak MB or None)
    entries: dict[str, tuple[float, float, float | None]] = field(default_factory=dict)

    COLUMNS = ("TLID", "acres", "seconds", "peak_mb", "run", "at", PEAK_BASIS_COLUMN)

    @classmethod
    def open(cls, path: Path | str) -> LotTimes:
        times = cls(Path(path))
        times.entries = times._taken(times._read())
        return times

    @staticmethod
    def _taken(held: Mapping[str, tuple[float, float, float | None, str, float, str | None]]) -> dict[
            str, tuple[float, float, float | None]]:
        return {
            tlid: (acres, seconds, peak if basis == LOT_BASIS else old_peak_mb(seconds, peak))
            for tlid, (acres, seconds, peak, _, _, basis) in held.items()
        }

    def _read(self) -> dict[str, tuple[float, float, float | None, str, float, str | None]]:
        if not self.path.exists():
            return {}
        import pandas as pd
        import pyarrow.parquet as pq

        have = set(pq.read_schema(self.path).names)
        frame = pd.read_parquet(self.path, columns=[c for c in self.COLUMNS if c in have])
        peaks = frame["peak_mb"] if "peak_mb" in frame.columns else [None] * len(frame)
        bases = frame[PEAK_BASIS_COLUMN] if PEAK_BASIS_COLUMN in frame.columns else [None] * len(frame)
        return {
            str(t): (float(a), float(s), None if p is None or pd.isna(p) else float(p), str(r), float(at),
                     LOT_BASIS if b == LOT_BASIS else None)
            for t, a, s, p, r, at, b in zip(frame["TLID"], frame["acres"], frame["seconds"], peaks, frame["run"],
                                            frame["at"], bases)
        }

    def _held(self, row: Mapping[str, Any]) -> tuple[float, float, float | None] | None:
        got = self.entries.get(str(row.get("TLID")))
        return got if got is not None and _same_lot(got[0], _acres(row)) else None

    def seconds(self, row: Mapping[str, Any]) -> float | None:
        got = self._held(row)
        return got[1] if got is not None else None

    def peak_gb(self, row: Mapping[str, Any]) -> float | None:
        """The lot's last peak in GB, times :data:`STANDING_PEAK_MARGIN`."""
        got = self._held(row)
        return got[2] * STANDING_PEAK_MARGIN / 1024 if got is not None and got[2] is not None else None

    def absorb(
        self, timed: Mapping[str, tuple[float, float, float | None]], run: str, at: float | None = None
    ) -> int:
        """Fold ``timed`` (TLID -> (acres, seconds, peak MB or None)) into the
        table on disk, read again under its lock so a run that ended meanwhile
        keeps its lots; written atomically. A lot timed without a peak keeps
        the peak it had, if its area has not moved. Returns how many lots the
        table holds after."""
        at = time.time() if at is None else at
        with _locked(self.path):
            held = self._read()
            for tlid, (acres, seconds, peak) in timed.items():
                if not (math.isfinite(seconds) and seconds >= 0):
                    continue
                basis: str | None = LOT_BASIS
                if peak is None or not math.isfinite(peak):
                    before = held.get(str(tlid))
                    same = before is not None and _same_lot(before[0], acres)
                    peak, basis = (before[2], before[5]) if same else (None, None)
                held[str(tlid)] = (float(acres), float(seconds), peak, run, at, basis)
            import pandas as pd

            frame = pd.DataFrame.from_records(
                [(tlid, *entry) for tlid, entry in held.items()], columns=list(self.COLUMNS)
            )
            frame["peak_mb"] = frame["peak_mb"].astype("float64")
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(f".{self.path.name}.{uuid.uuid4().hex[:12]}.tmp")
            frame.to_parquet(tmp, index=False)
            os.replace(tmp, self.path)
        self.entries = self._taken(held)
        return len(held)


def lot_times_path(given: Path | str | None) -> Path | None:
    """The standing lot times a run reads and feeds: ``given``, else
    :data:`LOT_TIMES_ENV`, else none."""
    if given:
        return Path(given)
    named = os.environ.get(LOT_TIMES_ENV, "").strip()
    return Path(named) if named else None


@dataclass
class LotBook:
    """What each lot cost the last time a run screened it, by TLID: its
    seconds, its worker's peak memory, and the acres it had then -- a lot
    whose area has moved is a new lot.

    ``standing``, given, is asked a lot's seconds (FOLLOWUPS 286) and its
    peak (FOLLOWUPS 287) where the book holds none."""

    path: Path | None = None
    #: TLID -> (acres, seconds, peak MB or None)
    entries: dict[str, tuple[float, float, float | None]] = field(default_factory=dict)
    standing: LotTimes | None = None
    #: TLID -> (acres, seconds, peak MB or None) of the lots timed since the
    #: book was opened: what this run folds into ``standing`` as it ends.
    fresh: dict[str, tuple[float, float, float | None]] = field(default_factory=dict)

    @classmethod
    def open(cls, path: Path, standing: LotTimes | None = None) -> LotBook:
        book = cls(Path(path), standing=standing)
        if book.path is not None and book.path.exists():
            import pandas as pd

            frame = pd.read_parquet(book.path)
            # A book written before FOLLOWUPS 244 took a worker's whole
            # resident set, which on a big run counts the parent's pages the
            # worker shares (10 GB on a 160k-lot bound): its peaks are not
            # what a lot costs a worker of its own, so only its seconds are read.
            own = PEAK_BASIS_COLUMN in frame.columns
            bases = frame[PEAK_BASIS_COLUMN] if own else [None] * len(frame)
            for tlid, acres, seconds, peak, basis in zip(
                    frame["TLID"], frame["acres"], frame["seconds"], frame["peak_mb"], bases):
                peak = None if not own or pd.isna(peak) else float(peak)
                if basis != LOT_BASIS:
                    peak = old_peak_mb(float(seconds), peak)
                book.entries[str(tlid)] = (float(acres), float(seconds), peak)
        return book

    def _entry(self, row: Mapping[str, Any]) -> tuple[float, float, float | None] | None:
        got = self.entries.get(str(row.get("TLID")))
        if got is None:
            return None
        acres = _acres(row)
        if abs(got[0] - acres) > BOOK_AREA_TOLERANCE * max(got[0], acres):
            return None
        return got

    def holds(self, row: Mapping[str, Any]) -> bool:
        return self._entry(row) is not None

    def seconds(self, row: Mapping[str, Any]) -> float | None:
        got = self._entry(row)
        if got is not None:
            return got[1]
        return self.standing.seconds(row) if self.standing is not None else None

    def standing_holds(self, row: Mapping[str, Any]) -> bool:
        """Whether the lot's seconds come from the standing lot times (the book holds none)."""
        return self.standing is not None and not self.holds(row) and self.standing.seconds(row) is not None

    def peak_gb(self, row: Mapping[str, Any]) -> float | None:
        got = self._entry(row)
        if got is not None and got[2] is not None:
            return got[2] / 1024
        return self.standing.peak_gb(row) if self.standing is not None else None

    def record(self, timings: Iterable[Mapping[str, Any]]) -> None:
        """Book each timed lot, the newest timing of a lot replacing the last.

        A lot screened on a worker whose shared memory had dropped by more
        than :data:`SHARED_DROP_MB` (``shared_drop_mb``) has its seconds
        booked and its peak not: the peak counts the parent's freed pages
        (FOLLOWUPS 244 review). The peak booked before stays."""
        for t in timings:
            if t.get("TLID") is None or t.get("seconds") is None:
                continue
            tlid, acres = str(t["TLID"]), float(t["acres"])
            peak = t.get("peak_mb")
            peak = None if peak is None or not math.isfinite(float(peak)) else float(peak)
            if peak is not None and float(t.get("shared_drop_mb") or 0.0) > SHARED_DROP_MB:
                before = self.entries.get(tlid)
                same = before is not None and abs(before[0] - acres) <= BOOK_AREA_TOLERANCE * max(before[0], acres)
                peak = before[2] if same else None
            self.entries[tlid] = (acres, float(t["seconds"]), peak)
            self.fresh[tlid] = (acres, float(t["seconds"]), peak)

    def save(self) -> None:
        """Write the book, atomically."""
        if self.path is None:
            return
        import pandas as pd

        frame = pd.DataFrame.from_records(
            [(tlid, *entry) for tlid, entry in self.entries.items()],
            columns=["TLID", "acres", "seconds", "peak_mb"],
        )
        frame[PEAK_BASIS_COLUMN] = LOT_BASIS
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(f".{self.path.name}.{uuid.uuid4().hex[:12]}.tmp")
        frame.to_parquet(tmp, index=False)
        os.replace(tmp, self.path)


def cost(row: Mapping[str, Any], book: LotBook | None = None) -> float:
    """What a lot costs to screen, in seconds: what it took the last time,
    or an estimate from its area."""
    booked = book.seconds(row) if book is not None else None
    return booked if booked is not None else SECONDS_FLOOR + SECONDS_PER_ACRE * _acres(row)


def need_gb(row: Mapping[str, Any], book: LotBook | None = None) -> float:
    """The resident memory a worker may reach screening a lot, in GB: the
    peak it reached the last time (the run's book, else the standing lot
    times with a margin), or an estimate from its area."""
    booked = book.peak_gb(row) if book is not None else None
    if booked is not None:
        return booked
    return NEED_BASE_GB + NEED_LOG_GB * math.log1p(_acres(row))


def plan(
    rows: Sequence[Mapping[str, Any]], *, processes: int, chunk_size: int, book: LotBook | None = None,
    by_need: bool = False,
) -> list[list[int]]:
    """The rows' indices dealt into chunks, the costliest first.

    Lots are taken most costly first (:func:`cost`) and a chunk closes at
    ``chunk_size`` lots or at its share of the total cost
    (``CHUNKS_PER_WORKER`` per worker), whichever comes first -- so a lot
    worth a share alone is a chunk alone, and the run ends on chunks of its
    cheapest lots. Equal costs keep the order they were read in.

    ``by_need`` (a run on the machine pool, FOLLOWUPS 320) deals lots only
    with lots that may reach about as much memory (:data:`NEED_TIERS_GB`), so
    no chunk of small lots is booked at one big lot's memory. First come the
    lots worth a chunk alone, then the hungriest tier's chunks down to the
    lightest's, each tier costliest first: the chunks that are hard to place
    start while the machines are empty, and the small lots fill in round them.
    """
    if not rows:
        return []
    costs = [cost(r, book) for r in rows]
    share = sum(costs) / (max(processes, 1) * CHUNKS_PER_WORKER)
    tier = [0] * len(rows)
    if by_need:
        tier = [len(NEED_TIERS_GB) + 1 if costs[i] >= share else bisect_right(NEED_TIERS_GB, need_gb(r, book))
                for i, r in enumerate(rows)]
    order = sorted(range(len(rows)), key=lambda i: (-tier[i], -costs[i], i))
    size = max(chunk_size, 1)
    chunks: list[list[int]] = []
    current: list[int] = []
    spent = 0.0
    for i in order:
        if current and tier[i] != tier[current[-1]]:
            chunks.append(current)
            current, spent = [], 0.0
        current.append(i)
        spent += costs[i]
        if len(current) >= size or spent >= share:
            chunks.append(current)
            current, spent = [], 0.0
    if current:
        chunks.append(current)
    return chunks


# --- which chunk starts next -------------------------------------------------------


@dataclass
class Chunk:
    """Lots a worker screens in one go, and what it may need for them."""

    n: int
    items: list[tuple[int, Mapping[str, Any]]]
    #: The resident memory its worker may reach, in GB.
    need: float
    #: One of its lots was on a worker that died: it starts only with no
    #: other heavy chunk in flight, and none starts beside it.
    solo: bool = False
    #: What each lot may reach, in GB, in the order they run -- the
    #: hungriest first (:func:`make_chunk`); empty when each is ``need``.
    needs: list[float] = field(default_factory=list)
    #: What each lot costs, in seconds, in the order they run (:func:`cost`);
    #: empty when it is not known.
    costs: list[float] = field(default_factory=list)

    @property
    def heavy(self) -> bool:
        return self.solo or self.need >= SMALL_GB

    def seconds_left(self, finished: int = 0, since: float = 0.0) -> float | None:
        """How long the chunk is expected to run yet: the cost of its lots
        after the first ``finished``, less the ``since`` seconds the one
        running has had. One that has outrun its booking is taken to need a
        quarter as long again as it has had. None when costs are not known."""
        if not self.costs:
            return None
        return max(sum(self.costs[finished:]) - since, since / 4)

    def left(self, finished: int) -> InFlight:
        """The chunk on a worker that has finished ``finished`` of its lots:
        held to what its unfinished lots may reach, as :func:`choose`
        weighs it (with the worker's resident set still to fill in)."""
        if finished <= 0 or not self.needs:
            need = self.need
        elif finished < len(self.needs):
            need = self.needs[finished]
        else:
            need = 0.0
        return InFlight(need, 0.0, self.solo or need >= SMALL_GB, self.solo)


def make_chunk(
    n: int, indices: Sequence[int], rows: Sequence[Mapping[str, Any]], book: LotBook | None = None,
    solo: bool = False,
) -> Chunk:
    """A chunk of ``rows[indices]``, its lots set to run the hungriest
    first (:func:`need_gb`; equal needs keep their order), so that what its
    worker may still reach falls as the chunk goes on."""
    needs = [need_gb(rows[i], book) for i in indices]
    order = sorted(range(len(indices)), key=lambda k: -needs[k])
    return Chunk(n, [(indices[k], rows[indices[k]]) for k in order], needs[order[0]], solo, [needs[k] for k in order],
                 [cost(rows[indices[k]], book) for k in order])


@dataclass
class InFlight:
    """A chunk on a worker, as :func:`choose` weighs it."""

    need: float
    #: What its worker holds now, in GB (0 when it cannot be read).
    rss: float
    heavy: bool = False
    solo: bool = False
    #: How long it is expected to run yet, in seconds; None when not known.
    left_s: float | None = None


def reserve_for(running: Sequence[InFlight]) -> float:
    """The memory kept free beside ``running``: :data:`RESERVE_FLOOR_GB`,
    :data:`RESERVE_PER_HEAVY_GB` more for each heavy chunk in flight, at
    most :data:`RESERVE_GB`. The reserve is the shared margin for a chunk in
    flight that outgrows its estimate: one light chunk beside the next needs
    little of it, sixteen giants the whole (FOLLOWUPS 244: a 3 GB reserve
    held a heavy tail back one chunk at a time)."""
    heavy = sum(1 for r in running if r.heavy)
    return min(RESERVE_GB, RESERVE_FLOOR_GB + RESERVE_PER_HEAVY_GB * heavy)


@dataclass(frozen=True)
class Hold:
    """Why the next waiting chunk did not start."""

    #: The chunk held: the first in the waiting order that could not start.
    n: int
    #: "memory"; "solo" (a lot that killed its worker waits for the heavy
    #: chunks in flight to end); "alone" (one runs, and no heavy chunk
    #: starts beside it).
    why: str
    in_flight: int
    #: What the chunk would add, what the chunks in flight may still grow
    #: into, and the reserve, in GB; their sum is what it needs free.
    add: float = 0.0
    growth: float = 0.0
    reserve: float = 0.0
    free: float | None = None

    @property
    def need(self) -> float:
        return self.add + self.growth + self.reserve

    @property
    def key(self) -> tuple[int, str, int]:
        return (self.n, self.why, self.in_flight)

    def words(self) -> str:
        if self.why == "solo":
            return (f"held: a lot that killed its worker waits for the heavy chunks in flight to end, to run "
                    f"alone; {self.in_flight} in flight")
        if self.why == "alone":
            return f"held: next chunk waits while a lot that killed its worker runs alone; {self.in_flight} in flight"
        free = f"{self.free:.1f}" if self.free is not None else "?"
        return (f"held: next chunk needs {self.need:.1f} GB, {free} GB free, {self.in_flight} in flight "
                f"(its lots {self.add:.1f} GB, {self.growth:.1f} GB the chunks in flight may still take, "
                f"{self.reserve:.1f} GB reserve)")


def _growth(running: Iterable[InFlight]) -> float:
    return sum(max(0.0, r.need - r.rss) for r in running)


def _delays(
    held: Chunk, chunk: Chunk, running: Sequence[InFlight], *, free_gb: float | None, idle_gb: float, reserve_gb: float
) -> bool:
    """Whether starting ``chunk`` now would put off ``held``, a chunk ahead
    of it that does not fit yet (FOLLOWUPS 320).

    ``held`` is expected to start when enough of the chunks in flight have
    ended (each at its ``left_s``) for it to fit, at the latest when they all
    have. A chunk expected to end by then, or one ``held`` still fits beside
    then, does not put it off. Where a chunk's time is not known it is taken
    to (the rule a run on one machine keeps)."""
    seconds = chunk.seconds_left()
    if free_gb is None or seconds is None or any(r.left_s is None for r in running):
        return True
    own_reserve = reserve_gb - reserve_for(running)
    by_end = sorted(running, key=lambda r: r.left_s or 0.0)
    mine = replace(chunk.left(0), rss=idle_gb)

    def fits(beside: Sequence[InFlight], back: float) -> bool:
        if held.solo and any(r.heavy for r in beside):
            return False
        room = free_gb + back - _growth(beside) - reserve_for(beside) - own_reserve
        return room >= max(0.0, held.need - idle_gb)

    back = 0.0
    for k, ended in enumerate(by_end, 1):
        # It keeps about an idle worker's holding once its chunk is done.
        back += max(0.0, ended.rss - idle_gb)
        rest = by_end[k:]
        if not rest or fits(rest, back):
            return seconds > (ended.left_s or 0.0) and not fits([*rest, mine], back)
    return True


def _pick(
    waiting: Sequence[Chunk],
    running: Sequence[InFlight],
    *,
    free_gb: float | None,
    idle_gb: float = 0.0,
    reserve_gb: float | None = None,
) -> tuple[int | None, Hold | None]:
    """:func:`choose`, with why it chose none."""
    if not waiting:
        return None, None
    if not running:
        return 0, None
    solo_running = any(r.solo for r in running)
    heavy_running = any(r.heavy for r in running)
    reserve = reserve_for(running) if reserve_gb is None else reserve_gb
    growth = _growth(running)
    room = None if free_gb is None else free_gb - growth - reserve
    first: Chunk | None = None  # the first heavy chunk held
    hold: Hold | None = None

    def held(chunk: Chunk, why: str, add: float) -> None:
        nonlocal hold
        if hold is None:
            hold = Hold(chunk.n, why, len(running), add, growth, reserve, free_gb)

    for k, chunk in enumerate(waiting):
        add = max(0.0, chunk.need - idle_gb)
        fits = room is None or room >= add
        if chunk.heavy:
            if solo_running:
                held(chunk, "alone", add)
                continue
            if first is not None and (not fits or chunk.solo or _delays(
                    first, chunk, running, free_gb=free_gb, idle_gb=idle_gb, reserve_gb=reserve)):
                continue
            if chunk.solo and heavy_running:
                held(chunk, "solo", add)
                first = chunk
                continue
            if not fits:
                held(chunk, "memory", add)
                first = chunk
                continue
            return k, None
        if fits:
            return k, None
        held(chunk, "memory", add)
    return None, hold


def choose(
    waiting: Sequence[Chunk],
    running: Sequence[InFlight],
    *,
    free_gb: float | None,
    idle_gb: float = 0.0,
    reserve_gb: float | None = None,
) -> int | None:
    """Which waiting chunk a worker holding ``idle_gb`` starts next: its
    position in ``waiting``, or None to wait. A worker not yet spawned
    holds nothing (``idle_gb`` 0), so its chunk is weighed whole.

    Chunks are taken in ``waiting`` order. One starts when ``free_gb`` --
    the memory the machine has free now -- less what the chunks in flight
    may still grow into (each what its unfinished lots may reach,
    :meth:`Chunk.left`, less what its worker holds), covers
    what it may add (its need less ``idle_gb``) and the reserve
    (``reserve_gb``, or :func:`reserve_for` the chunks in flight); or when
    nothing is in flight, so a chunk bigger than the machine still runs,
    alone. A heavy chunk that cannot start yet holds back the heavy chunks
    behind it that would put it off (:func:`_delays`: all of them, where how
    long the chunks in flight will run is not known), so the biggest is not
    starved to the end of the run, while light chunks pass it. A solo chunk
    starts only when no other heavy chunk is in flight, and while one runs no
    heavy chunk starts. When ``free_gb`` is unknown, only the number of
    workers limits the run.
    """
    return _pick(waiting, running, free_gb=free_gb, idle_gb=idle_gb, reserve_gb=reserve_gb)[0]


def dispatch(
    waiting: list[Chunk],
    workers: Sequence[Any],
    *,
    free_gb: float | None,
    processes: int,
    now: float,
    retire_after: float | None = None,
) -> tuple[list[tuple[Any, Chunk]], list[Any], Hold | None]:
    """One look at the pool: which chunks start, on which workers, and which
    idle workers are retired.

    ``workers`` are the live workers, each with ``pid`` (None while it sets
    up), ``chunk`` (None when idle), ``done`` (the lots of its chunk it has
    finished), ``rss`` (what it holds of its own, GB) and ``idle_since``.
    Each start is taken by :func:`choose` and popped from ``waiting``: on
    the idle worker holding least, or, with none idle and fewer than
    ``processes`` workers, on a new one (``None`` in the start), weighed as
    holding nothing. When a chunk is held and nothing starts, the idle
    workers that have waited ``retire_after`` seconds are retired: a worker
    that finishes is the next idle one, so they buy nothing while they wait.
    Returns the starts, the workers to retire, and why the next chunk is
    held (None when it is not, or every worker is busy).
    """
    if retire_after is None:
        retire_after = RETIRE_AFTER_SECONDS
    starts: list[tuple[Any, Chunk]] = []
    busy = [replace(w.chunk.left(len(w.done)), rss=w.rss) for w in workers if w.chunk is not None]
    idle = sorted((w for w in workers if w.pid is not None and w.chunk is None), key=lambda w: w.rss)
    new = max(0, processes - len(workers))
    hold: Hold | None = None
    while waiting:
        if idle:
            w, idle_gb = idle[0], idle[0].rss
        elif new > 0:
            w, idle_gb = None, 0.0
        else:
            break
        k, hold = _pick(waiting, busy, free_gb=free_gb, idle_gb=idle_gb)
        if k is None:
            break
        chunk = waiting.pop(k)
        starts.append((w, chunk))
        busy.append(replace(chunk.left(0), rss=idle_gb))
        if w is None:
            new -= 1
        else:
            idle.pop(0)
    retire: list[Any] = []
    if hold is not None:
        retire = [w for w in idle if w.idle_since is not None and now - w.idle_since >= retire_after]
    return starts, retire, hold


class HoldLog:
    """Says why a chunk is held once each time the reason changes."""

    def __init__(self) -> None:
        self.last: tuple[int, str, int] | None = None

    def note(self, hold: Hold | None) -> str | None:
        key = hold.key if hold is not None else None
        if key == self.last:
            return None
        self.last = key
        return f"bridge: {hold.words()}" if hold is not None else None


# --- memory ------------------------------------------------------------------------


#: Where the kernel says what it has (a test's own folder).
_PROC = Path("/proc")


def _meminfo_gb() -> dict[str, float]:
    """``MemTotal`` and ``MemAvailable``, in GB: a container's own, in one."""
    out: dict[str, float] = {}
    try:
        for line in (_PROC / "meminfo").read_text(encoding="utf-8").splitlines():
            name, _, rest = line.partition(":")
            if name in ("MemTotal", "MemAvailable"):
                out[name] = int(rest.split()[0]) / 2**20
    except (OSError, ValueError, IndexError):
        pass
    return out


def _physical_gb() -> float | None:
    """The memory of the machine itself, in GB, asked of the kernel."""
    try:
        return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2**30
    except (OSError, ValueError, AttributeError):
        return None


def host_available_gb(total_gb: float) -> float | None:
    """What the host has free for new work, in GB, where this machine of
    ``total_gb`` is a container on a bigger one; None where it is not, or where
    that cannot be read. A container's ``MemAvailable`` is what its own limit
    leaves it, whether the host has it to give or not.

    ``/proc/vmstat`` counts the whole host in a container too. Its free pages,
    file cache and reclaimable slab are what the kernel's own estimate is made
    of; a file system's cache of its own (ZFS) is not in it, the cautious side."""
    whole = _physical_gb()
    if whole is None or whole <= total_gb * 1.05:
        return None
    try:
        counts = dict(line.split() for line in (_PROC / "vmstat").read_text(encoding="utf-8").splitlines())
        pages = sum(int(counts[k]) for k in ("nr_free_pages", "nr_active_file", "nr_inactive_file", "nr_slab_reclaimable"))
        return pages * os.sysconf("SC_PAGE_SIZE") / 2**30
    except (OSError, ValueError, KeyError, AttributeError):
        return None


def available_gb() -> float | None:
    """Memory free for new work right now, in GB: ``MemAvailable``, and in a
    container no more than its host has free beside :data:`HOST_SPARE_GB`."""
    memory = _meminfo_gb()
    own = memory.get("MemAvailable")
    if own is None:
        return None
    host = host_available_gb(memory["MemTotal"]) if "MemTotal" in memory else None
    return own if host is None else max(0.0, min(own, host - HOST_SPARE_GB))


def _rss_mb(pid: int | str = "self") -> float | None:
    """What a process holds resident now, in MB."""
    try:
        pages = int(Path(f"/proc/{pid}/statm").read_text(encoding="utf-8").split()[1])
        return pages * os.sysconf("SC_PAGE_SIZE") / 2**20
    except (OSError, ValueError, IndexError, AttributeError):
        return None


def _shared_mb(pid: int | str = "self") -> float:
    """What of a process's resident set it shares with others, in MB: for a
    forked worker, chiefly the parent's pages it was born with, which its
    exit does not free (``Rss`` less ``Private_Clean`` and ``Private_Dirty``
    of ``smaps_rollup``, Linux 4.14+). 0 where it cannot be read. Walking a
    big process's pages takes a moment, so a worker reads it once a chunk."""
    try:
        text = Path(f"/proc/{pid}/smaps_rollup").read_text(encoding="utf-8")
    except OSError:
        return 0.0
    rss = private = None
    try:
        for line in text.splitlines():
            if line.startswith("Rss:"):
                rss = int(line.split()[1])
            elif line.startswith(("Private_Clean:", "Private_Dirty:")):
                private = (private or 0) + int(line.split()[1])
    except (ValueError, IndexError):
        return 0.0
    if rss is None or private is None:
        return 0.0
    return max(0.0, (rss - private) / 1024)


def own_gb(rss_mb: float | None, shared_gb: float, shared_first_gb: float) -> float:
    """What a worker holds of its own, in GB, from its resident set
    (``rss_mb``), its shared part now and its shared part when it was ready:
    the resident set less the shared part, less what the shared part has
    fallen by -- pages the parent freed that the worker still maps, and pages
    it has copied on write, neither of which a lot of its can use. Taking the
    fall off counts the worker as holding less, so the chunks it runs and
    the next one it takes are weighed larger, never smaller."""
    drop = max(0.0, shared_first_gb - shared_gb)
    return max(0.0, (rss_mb or 0.0) / 1024 - shared_gb - drop)


def _reset_peak() -> bool:
    """Start this process's peak resident set again from what it holds now
    (Linux 4.0+), so the next reading is one lot's alone."""
    if not sys.platform.startswith("linux"):
        return False
    try:
        Path("/proc/self/clear_refs").write_text("5", encoding="ascii")
        return True
    except OSError:
        return False


def _peak_mb() -> float | None:
    """This process's peak resident set since :func:`_reset_peak`, in MB."""
    try:
        for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1]) / 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def _trim() -> None:
    """Hand the heap glibc kept after a big lot back to the system."""
    if not sys.platform.startswith("linux"):
        return
    try:
        import ctypes

        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass


def _volunteer() -> None:
    """Put this process first in line for the OOM killer, ahead of the
    parent that holds the run."""
    try:
        Path("/proc/self/oom_score_adj").write_text("1000", encoding="ascii")
    except OSError:
        pass


# --- the worker ----------------------------------------------------------------------


#: What this worker held at the start of its first lot, in MB (:func:`screen_one`).
_FRESH_MB: float | None = None


def settle() -> None:
    """Called by a worker that has loaded its inputs: they stay out of the
    collector's walks, which are then short enough to have after a lot."""
    gc.collect()
    gc.freeze()
    _trim()


def _fresh_mb(held: float | None) -> float | None:
    """What this worker held as its first lot began, kept from the first ask on.

    Apart from :func:`screen_one`, which must keep nothing itself: a lot that
    begins beneath a function that keeps something breaks the record of what it
    ran (:mod:`flats.ingest.trace`)."""
    global _FRESH_MB
    if _FRESH_MB is None:
        _FRESH_MB = held
    return _FRESH_MB


def screen_one(
    index: int, row: Mapping[str, Any], shared_mb: float = 0.0, shared_drop_mb: float = 0.0
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Screen one lot in a worker :func:`quadfit._init_worker` set up: its
    records, each carrying the row's index as ``_row``, and its timing.

    ``shared_mb`` is what the worker's resident set shares with others
    (:func:`_shared_mb`, read when its chunk started): the lot's peak and
    what the worker holds after it are taken less it, as what the worker
    holds of its own. ``shared_drop_mb`` is how far that shared part has
    fallen since the worker was ready (:data:`SHARED_DROP_MB`).

    The timing's ``peak_mb`` is the lot's own (:func:`lot_peak_mb`), beside
    ``held_mb``, what the worker held as the lot began, and ``fresh_mb``, what
    it held as its first did; ``rss_mb`` is what it holds once the lot's
    leavings are handed back."""
    from flats.ingest import trace
    from flats.ingest.quadfit import _work_chunk

    # With FLATS_TRACE=1, what the lot ran rides in its timing (flats.ingest.trace,
    # FOLLOWUPS 244 part b). The records are the same with it on or off.
    recorder = trace.recorder()
    reset = _reset_peak()
    held = _rss_mb()
    if held is not None:
        held = max(0.0, held - shared_mb)
    fresh = _fresh_mb(held)
    started = time.time()
    if recorder is not None:
        recorder.begin()
    records = _work_chunk([dict(row)])
    traced = recorder.end() if recorder is not None else None
    ended = time.time()
    peak = _peak_mb() if reset else None
    if peak is not None:
        peak = max(0.0, peak - shared_mb)
    acres = _acres(row)
    grew = peak - held if peak is not None and held is not None else None
    if (grew is not None and grew >= TRIM_MB) or (grew is None and acres >= 1.0):
        if grew is not None and grew >= COLLECT_MB:
            # A lot and its searches name each other, so they stand until they
            # are collected, and the next lots would be booked at their size.
            gc.collect()
        _trim()
    rss = _rss_mb()
    if rss is not None:
        rss = max(0.0, rss - shared_mb)
    if peak is not None and held is not None and fresh is not None:
        peak = lot_peak_mb(peak, held, fresh)
    for record in records:
        record["_row"] = index
    timing = {
        "TLID": row.get("TLID"),
        "acres": acres,
        "seconds": round(ended - started, 3),
        "rss_mb": rss,
        "peak_mb": peak,
        "held_mb": held,
        "fresh_mb": fresh,
        "shared_mb": round(shared_mb, 1),
        "shared_drop_mb": round(shared_drop_mb, 1),
        "pid": os.getpid(),
        "started": started,
        "ended": ended,
    }
    if traced is not None:
        timing.update(traced)
    return records, timing


def _serve(conn: Any, init: Callable[..., None], initargs: tuple[Any, ...]) -> None:
    """A worker: set up, then screen the chunks it is sent, saying which
    lot it starts and handing back each lot as it finishes."""
    _volunteer()
    try:
        init(*initargs)
        settle()
    except BaseException:
        conn.send(("error", None, None, traceback.format_exc()))
        return
    first = _shared_mb()
    conn.send(("ready", os.getpid(), first))
    while True:
        try:
            job = conn.recv()
        except (EOFError, OSError):  # the parent is gone
            return
        if job is None:
            return
        n, items = job
        shared = _shared_mb()
        drop = max(0.0, first - shared)
        for index, row in items:
            conn.send(("start", n, index))
            try:
                records, timing = screen_one(index, row, shared, drop)
            except BaseException:
                conn.send(("error", n, index, traceback.format_exc()))
                return
            conn.send(("lot", n, index, records, timing))
        conn.send(("chunk", n))


@dataclass
class _Worker:
    proc: Any
    conn: Any
    #: Set when the worker is ready for work.
    pid: int | None = None
    chunk: Chunk | None = None
    #: The row index it is screening now.
    lot: int | None = None
    #: The lots of its chunk it has finished: (index, records, timing).
    done: list[tuple[int, list[dict[str, Any]], dict[str, Any]]] = field(default_factory=list)
    #: What it held of its own at the last reading, in GB.
    rss: float = 0.0
    #: What its resident set shares with others, as it last said, in GB.
    shared: float = 0.0
    #: ... and as it said when it was ready.
    shared_first: float = 0.0
    #: When it last became idle (None while busy or setting up).
    idle_since: float | None = None
    #: Its chunk has been sent (a worker spawned for a chunk gets it when ready).
    sent: bool = False


# --- the cache -----------------------------------------------------------------


def _canon(value: Any) -> Any:
    """A row value as JSON the same way every time it holds the same thing."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else repr(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"bytes": bytes(value).hex()}
    if isinstance(value, Mapping):
        return {str(k): _canon(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, (list, tuple)):
        return [_canon(v) for v in value]
    tolist = getattr(value, "tolist", None)  # numpy arrays and scalars
    if callable(tolist):
        return _canon(tolist())
    isoformat = getattr(value, "isoformat", None)  # dates and timestamps
    if callable(isoformat):
        return {"time": isoformat()}
    return {"repr": f"{type(value).__qualname__}:{value!r}"}


def row_marks(row: Mapping[str, Any]) -> dict[str, int]:
    """Each value of a row as a 32-bit mark, so two runs' rows can be compared field by field."""
    import zlib

    return {
        str(k): zlib.crc32(json.dumps(_canon(v), sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii"))
        for k, v in row.items()
    }


#: The mark of a field that holds nothing: a field one run lacks is the same as one that holds None.
NO_VALUE_MARK = 0x25CBFC4F  # zlib.crc32(b"null")


def write_row_marks(rows: Sequence[Mapping[str, Any]], path: Path) -> None:
    """``rows.parquet``: per lot, the mark of every field of its row as the worker receives it
    (:func:`row_marks`). :mod:`flats.ingest.reach` reads two of them to say which lots' inputs moved;
    no answer is read from it."""
    import pandas as pd

    marks = [row_marks(r) for r in rows]
    keys = sorted({k for m in marks for k in m} - {"TLID"})
    frame = pd.DataFrame({"TLID": [str(r.get("TLID")) for r in rows]})
    extra = {k: pd.array([m.get(k, NO_VALUE_MARK) for m in marks], dtype="uint32") for k in keys}
    pd.concat([frame, pd.DataFrame(extra)], axis=1).to_parquet(path, index=False)


def row_digest(row: Mapping[str, Any]) -> str:
    """The row as the worker receives it, as a hash."""
    text = json.dumps(_canon(row), sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def _package_digest(root: Path) -> str:
    """Every file under the ``flats`` package but its tests, by path and content."""
    from concurrent.futures import ThreadPoolExecutor

    files = _package_files(root)
    h = hashlib.sha256()
    # 25,000 files, most of them small: the waiting is on the disk.
    with ThreadPoolExecutor(8) as pool:
        each = pool.map(lambda f: hashlib.sha256(Path(f[1]).read_bytes()).digest(), files, chunksize=64)
        for (rel, _), content in zip(files, each, strict=True):
            h.update(rel.encode("utf-8") + b"\0")
            h.update(content)
    return h.hexdigest()


def _package_files(root: Path) -> list[tuple[str, str]]:
    """Every file under the package but its tests and compiled files, in the
    order paths sort: its path from ``root``, with ``/``, and where it is."""
    out: list[tuple[str, str]] = []
    todo = [("", os.fspath(root))]
    while todo:
        above, folder = todo.pop()
        with os.scandir(folder) as held:
            for entry in held:
                rel = above + entry.name
                if entry.is_dir(follow_symlinks=False):
                    if rel != "tests" and entry.name != "__pycache__":
                        todo.append((rel + "/", entry.path))
                elif entry.is_file() and not entry.name.endswith(".pyc") and rel != "tests":
                    out.append((rel, entry.path))
    return sorted(out, key=lambda f: os.path.normcase(f[0]).replace("\\", "/").split("/"))


def _input_digest(path: Path | None) -> str | None:
    """A file or directory by the name, size and modification time of
    every file in it -- a copy or a touch misses, a changed file always does."""
    if path is None:
        return None
    path = Path(path)
    if path.is_file():
        st = path.stat()
        entries = [f"{path.name}\0{st.st_size}\0{st.st_mtime_ns}"]
    elif path.is_dir():
        entries = []
        for p in sorted(q for q in path.rglob("*") if q.is_file()):
            st = p.stat()
            entries.append(f"{p.relative_to(path).as_posix()}\0{st.st_size}\0{st.st_mtime_ns}")
    else:
        entries = ["(absent)"]
    return hashlib.sha256(("\n".join(entries) + f"\n{path.resolve()}").encode("utf-8")).hexdigest()


#: Packages installed only for the machine pool (FOLLOWUPS 65): Ray and what
#: it brings that 137's venv does not already hold (measured 2026-12-02 against
#: 137's own package list, which no single ``uv sync`` extra reproduces). They
#: move work between machines and compute no answer -- no module under
#: ``flats`` but :mod:`flats.ingest.pool` imports them, which ``test_pool``
#: checks -- so they are left out of the answer cache's key: a machine with the
#: pool installed keys its answers as one without it. Names are compared
#: normalised (``rpds_py`` is ``rpds-py``); the key itself lists names as the
#: packages spell them, unchanged.
POOL_ONLY_PACKAGES = frozenset({
    "filelock", "jsonschema", "jsonschema-specifications", "msgpack", "protobuf", "ray", "referencing", "rpds-py",
})


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _vendored_by_ray(dist: Any) -> bool:
    """A package Ray carries inside itself (``ray/thirdparty_files``: psutil,
    colorama), which Ray puts on the import path of whatever process imports
    it -- so a slot would list them and a driver that has not yet imported Ray
    would not, and every slot would be refused (seen 2026-12-04)."""
    where = Path(str(dist.locate_file("")))
    return where.name == "thirdparty_files" and where.parent.name == "ray"


def _packages() -> list[str]:
    from importlib import metadata

    return sorted(
        f"{(d.metadata['Name'] or '?').lower()}=={d.version}"
        for d in metadata.distributions()
        if _norm(d.metadata["Name"] or "?") not in POOL_ONLY_PACKAGES and not _vendored_by_ray(d)
    )


def run_key(
    *,
    step_deg: float,
    inputs: Mapping[str, Path | None],
    package: Path | None = None,
    law: Sequence[str] = (),
) -> dict[str, Any]:
    """Everything a lot's answer depends on besides its own row.

    ``law`` is the adopted amendments the run applies
    (:func:`flats.rules.loader.amendments_in_force`). The code and the rule
    files do not change on the day an amendment takes effect, so without it
    the first run under the new law would replay the answers of the last run
    under the old one.
    """
    if package is None:
        import flats

        package = Path(flats.__file__).resolve().parent
    return {
        "format": CACHE_FORMAT,
        "code": _package_digest(package),
        "python": sys.version,
        "packages": hashlib.sha256("\n".join(_packages()).encode("utf-8")).hexdigest(),
        "step_deg": float(step_deg),
        "inputs": {name: _input_digest(path) for name, path in sorted(inputs.items())},
        "law": sorted(law),
    }


def _package_stamp(root: Path) -> str:
    """Every file under the ``flats`` package but its tests and compiled
    files, by name, size and modification time: what :func:`_package_digest`
    hashes, read in seconds, not a minute."""
    h = hashlib.sha256()
    for rel, path in _package_files(Path(root)):
        st = os.stat(path)
        h.update(f"{rel}\0{st.st_size}\0{st.st_mtime_ns}\n".encode("utf-8"))
    return h.hexdigest()


class RunGuard:
    """What a run's workers read when they are set up -- the ``flats`` code
    and config, and each input -- as it stood when the run began.

    A worker spawned mid-run (one retired and spawned again, or one in place
    of a dead one) loads its inputs then. Had one changed, it would screen
    with it, and the cache would keep its answers under the key the run
    began with (FOLLOWUPS 244 review). Calling the guard stops the run
    instead, naming what changed; the finished chunks are kept.
    """

    def __init__(self, inputs: Mapping[str, Path | None], package: Path | None = None) -> None:
        if package is None:
            import flats

            package = Path(flats.__file__).resolve().parent
        self.package = Path(package)
        self.inputs = {name: (Path(p) if p is not None else None) for name, p in sorted(inputs.items())}
        self.stamps = self._read()

    def _read(self) -> dict[str, str | None]:
        return {"flats code and config": _package_stamp(self.package),
                **{name: _input_digest(p) for name, p in self.inputs.items()}}

    def __call__(self) -> None:
        now = self._read()
        moved = [name for name, stamp in self.stamps.items() if now.get(name) != stamp]
        if moved:
            raise RuntimeError(
                f"bridge: {', '.join(moved)} changed since the run began; a worker set up now would screen "
                "with it under the run's old cache key. The finished chunks are kept: re-launch the run."
            )


@dataclass
class AnswerCache:
    """A run's computed records, kept by lot key under ``root/<run digest>``.

    Records are stored as the worker made them, one file per chunk, with
    the lot's key in ``_key``; reading takes each key from the first file
    that holds it.
    """

    root: Path
    key: Mapping[str, Any]
    digest: str = field(init=False)
    where: Path = field(init=False)

    def __post_init__(self) -> None:
        text = json.dumps(self.key, sort_keys=True)
        self.digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        self.where = Path(self.root) / self.digest[:24]
        self.where.mkdir(parents=True, exist_ok=True)
        about = self.where / "key.json"
        if not about.exists():
            about.write_text(json.dumps(self.key, indent=2), encoding="utf-8")
        os.utime(self.where)

    def lot_key(self, row: Mapping[str, Any]) -> str:
        return hashlib.sha256(f"{self.digest}:{row_digest(row)}".encode("ascii")).hexdigest()

    def get(self, wanted: Iterable[str]) -> Any:
        """The stored records of every wanted key, as one frame with ``_key``."""
        import pandas as pd

        wanted = set(wanted)
        taken: set[str] = set()
        frames = []
        for path in sorted(self.where.glob("*.parquet")):
            if not wanted - taken:
                break
            frame = pd.read_parquet(path)
            frame = frame[frame["_key"].isin(wanted - taken)]
            if len(frame):
                taken.update(frame["_key"].unique())
                frames.append(frame)
        return pd.concat(frames, ignore_index=True) if frames else None

    def put(self, records: Sequence[Mapping[str, Any]]) -> None:
        """Keep a chunk's records (each with its ``_key``), atomically. A
        lot read twice into one run (the same row at two places) is kept
        once."""
        import pandas as pd

        first: dict[str, Any] = {}
        records = [r for r in records if first.setdefault(r["_key"], r.get("_row")) == r.get("_row")]
        records = [{k: v for k, v in r.items() if k != "_row"} for r in records]
        if not records:
            return
        name = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:12]}"
        tmp = self.where / f".{name}.tmp"
        pd.DataFrame.from_records(records).to_parquet(tmp, index=False)
        os.replace(tmp, self.where / f"{name}.parquet")


def prune(root: Path, keep_days: float = 14.0) -> list[Path]:
    """Delete the cache directories no run has used in ``keep_days``."""
    import shutil

    gone: list[Path] = []
    if not Path(root).is_dir():
        return gone
    cutoff = time.time() - keep_days * 86_400
    for where in Path(root).iterdir():
        if where.is_dir() and where.stat().st_mtime < cutoff:
            shutil.rmtree(where, ignore_errors=True)
            gone.append(where)
    return gone




# --- one run -------------------------------------------------------------------


@dataclass
class Batch:
    """What :func:`screen_rows` did, for the run's ``meta.json``."""

    lots: int = 0
    chunks: int = 0
    cached_lots: int = 0
    computed_lots: int = 0
    cache: str | None = None
    book: str | None = None
    #: Lots to screen whose cost was read from the book, not estimated.
    booked_lots: int = 0
    #: The standing lot times read and fed (FOLLOWUPS 286), and the lots to
    #: screen costed from them because the book held none.
    lot_times: str | None = None
    standing_lots: int = 0
    #: The lot each dead worker was screening (empty on a clean run).
    deaths: list[str] = field(default_factory=list)
    #: Idle workers retired to hand their memory back (FOLLOWUPS 244).
    retired: int = 0
    #: What the machine pool did (:class:`flats.ingest.pool.PoolReport`), when one ran.
    pool: Any = None

    def meta(self) -> dict[str, Any]:
        extra = {"pool": self.pool.meta()} if self.pool is not None else {}
        return {
            **extra,
            "order": "costliest first",
            "chunks": self.chunks,
            "cache": self.cache,
            "cached_lots": self.cached_lots,
            "computed_lots": self.computed_lots,
            "book": self.book,
            "booked_lots": self.booked_lots,
            "lot_times": self.lot_times,
            "standing_lots": self.standing_lots,
            "worker_deaths": list(self.deaths),
            "workers_retired": self.retired,
        }


def screen_rows(
    rows: Sequence[Mapping[str, Any]],
    parts_dir: Path,
    *,
    processes: int,
    chunk_size: int,
    init: Callable[..., None],
    initargs: tuple[Any, ...],
    cache: AnswerCache | None = None,
    step_deg: float | None = None,
    log: Any = print,
    release_rows: bool = False,
    guard: Callable[[], None] | None = None,
    pool: Callable[..., Any] | None = None,
    lot_times: Path | str | None = None,
) -> tuple[Any, Any, Batch]:
    """Screen ``rows``; return their records in row order, the per-lot
    timings, and what was done.

    The lots ``cache`` holds are not screened again. The rest are planned
    (:func:`plan`, costs from the book beside the cache) and started as
    memory allows (:func:`choose`); each chunk is written to ``parts_dir``
    (and the cache) as it finishes, and the book takes every lot's timing,
    saved as the run goes.

    With ``release_rows`` (``rows`` a list the caller is done with), each
    row is set to None once it is no longer needed -- a lot the cache
    answered before any worker starts, a screened lot once its records are
    kept -- so the parent hands back the memory of the rows it has dealt.
    The records are the same either way.

    ``guard`` (a :class:`RunGuard`) is called before any worker is spawned
    after the first ones: a worker set up mid-run reads its inputs then, and
    must read what the run's key was made from.
    (and the cache) as it finishes, and the book takes every lot's timing.

    ``pool``, given, screens the chunks on other machines as well
    (:func:`flats.ingest.pool.run_pool`, FOLLOWUPS 65): it is called as
    ``pool(chunks, rows, keep, chunk_of, numbers, batch, book)`` in place of this
    machine's workers, and what it returns is kept as ``batch.pool``.

    ``lot_times`` (else :data:`LOT_TIMES_ENV`) names the standing lot times
    (:class:`LotTimes`): asked a lot's seconds and peak where the book holds none, and
    given every lot this run timed as it ends, however it ends.
    """
    import pandas as pd

    if release_rows and not isinstance(rows, list):
        raise TypeError("release_rows needs the rows as a list the run may empty")
    standing_path = lot_times_path(lot_times)
    standing = LotTimes.open(standing_path) if standing_path is not None else None
    if cache is not None:
        book: LotBook | None = LotBook.open(Path(cache.root) / "book.parquet", standing=standing)
    else:
        book = LotBook(None, standing=standing) if standing is not None else None
    batch = Batch(
        lots=len(rows),
        cache=str(cache.where) if cache is not None else None,
        book=str(book.path) if book is not None and book.path is not None else None,
        lot_times=str(standing_path) if standing_path is not None else None,
    )
    keys = [cache.lot_key(r) for r in rows] if cache is not None else None
    hits = cache.get(keys) if cache is not None else None
    held: set[str] = set(hits["_key"].unique()) if hits is not None else set()
    todo = [i for i in range(len(rows)) if keys is None or keys[i] not in held]
    batch.cached_lots = len(rows) - len(todo)
    batch.computed_lots = len(todo)
    batch.booked_lots = sum(book.holds(rows[i]) for i in todo) if book is not None else 0
    batch.standing_lots = sum(book.standing_holds(rows[i]) for i in todo) if standing is not None else 0
    if release_rows and batch.cached_lots:
        wanted = set(todo)
        for i in range(len(rows)):
            if i not in wanted:
                rows[i] = None  # type: ignore[index]
        _trim()

    def chunk_of(n: int, indices: Sequence[int], solo: bool = False) -> Chunk:
        return make_chunk(n, indices, rows, book, solo)

    # On the pool the chunks are cut for the slots its machines offer, not
    # this machine's ``processes``: planned for one, a chunk closed only at
    # ``chunk_size`` and rel21b's costliest fifty lots, 23 hours, were one
    # chunk on one worker (FOLLOWUPS 292, 2026-12-18).
    offered = getattr(pool, "slots", None) if pool is not None else None
    if callable(offered) and todo:
        processes = max(processes, int(offered() or 0))
    planned = plan([rows[i] for i in todo], processes=processes, chunk_size=chunk_size, book=book,
                   by_need=pool is not None)
    chunks = [chunk_of(n, [todo[j] for j in c]) for n, c in enumerate(planned)]
    del planned
    batch.chunks = len(chunks)
    if cache is not None:
        log(f"bridge: {batch.cached_lots:,} lots from the cache ({cache.where}), "
            f"{batch.computed_lots:,} to screen; {batch.booked_lots:,} of them costed from the book ({book.path})"
            + (f", {batch.standing_lots:,} from the standing lot times ({standing_path})" if standing else ""))
    log(f"bridge: {batch.computed_lots:,} lots in {len(chunks)} chunks, {processes} processes, "
        f"{step_deg} deg step, costliest first")

    timings: list[dict[str, Any]] = []
    t0 = time.time()
    finished = 0
    parts = 0
    numbers = iter(range(len(chunks), 10**9))  # part numbers for chunks split after a death
    unsaved = 0
    last_save = last_trim = time.time()

    def save_book(force: bool = False) -> None:
        nonlocal unsaved, last_save
        if book is None or not unsaved:
            return
        if force or time.time() - last_save >= BOOK_SAVE_SECONDS:
            book.save()
            unsaved, last_save = 0, time.time()

    from flats.ingest import trace

    # What each lot ran (FLATS_TRACE=1) is written beside the parts as it
    # arrives and taken out of the timings, so the parent does not hold it.
    trace_dir = parts_dir / "trace"
    if trace_dir.is_dir():
        for old in trace_dir.glob("*.parquet"):
            old.unlink()

    def keep(n: int, need: float, done: Sequence[tuple[int, list[dict[str, Any]], dict[str, Any]]]) -> None:
        nonlocal finished, parts, unsaved, last_trim
        traced = [
            {"TLID": t.get("TLID"), trace.COLUMN: t.pop(trace.COLUMN), trace.SHARED_COLUMN: t.pop(trace.SHARED_COLUMN, None)}
            for _, _, t in done if trace.COLUMN in t
        ]
        if traced:
            trace_dir.mkdir(exist_ok=True)
            pd.DataFrame.from_records(traced).to_parquet(trace_dir / f"{n:05d}.parquet", index=False)
        records = [r for _, got, _ in done for r in got]
        if records:
            pd.DataFrame.from_records(records).to_parquet(parts_dir / f"{n:05d}.parquet", index=False)
            if cache is not None:
                cache.put([{**r, "_key": keys[r["_row"]]} for r in records])
        timed = [{**t, "need_gb": round(need, 3)} for _, _, t in done]
        timings.extend(timed)
        finished += len(done)
        parts += 1
        if book is not None and timed and pool is None:
            # As each chunk finishes, so a run killed part way keeps what its
            # lots cost (FOLLOWUPS 244: a relaunch found none of them booked).
            # On the machine pool, pool.run_pool books and saves each chunk
            # itself (FOLLOWUPS 65), so it is not booked twice here.
            book.record(timed)
            unsaved += len(timed)
            save_book(force=sum(float(t.get("seconds") or 0.0) for t in timed) >= BOOK_SAVE_SECONDS)
        if release_rows:
            for i, _, _ in done:
                rows[i] = None  # type: ignore[index]
            if time.time() - last_trim >= PARENT_TRIM_SECONDS:
                _trim()
                last_trim = time.time()
        if parts % 10 == 1 or finished == len(todo) or processes <= 1:
            log(f"  {finished:,}/{len(todo):,}  {time.time() - t0:,.0f}s")

    try:
        if pool is not None:
            if chunks:
                batch.pool = pool(chunks, rows, keep, chunk_of, numbers, batch, book)
        elif processes <= 1:
            init(*initargs)
            settle()
            while chunks:
                chunk = chunks.pop(0)
                keep(chunk.n, chunk.need, [(i, *screen_one(i, row)) for i, row in chunk.items])
                del chunk
        elif chunks:
            # The run takes the list and empties it as chunks start, so a
            # chunk's rows are held no longer than the chunk is.
            _run_workers(
                chunks, rows, min(processes, len(chunks)), init, initargs, keep, chunk_of, numbers, batch,
                where=parts_dir, resumable=cache is not None, log=log, guard=guard,
            )
    finally:
        save_book(force=True)
        if standing is not None and book is not None and book.fresh:
            # A table that cannot be written costs the next run its order,
            # never this run its answers.
            try:
                held = standing.absorb(book.fresh, run=str(Path(parts_dir).resolve().parent))
                log(f"bridge: {len(book.fresh):,} lot times folded into {standing_path} ({held:,} lots)")
            except Exception as exc:  # noqa: BLE001
                log(f"bridge: the standing lot times ({standing_path}) were not written: {exc!r}")

    frames = [pd.read_parquet(p) for p in sorted(parts_dir.glob("*.parquet"))]
    if hits is not None and len(hits):
        where = pd.DataFrame({"_key": keys, "_row": range(len(rows))})
        frames.append(hits.merge(where, on="_key", how="inner", sort=False).drop(columns="_key"))
    frame = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    if len(frame):
        frame = frame.sort_values("_row", kind="stable").drop(columns="_row").reset_index(drop=True)
    return frame, pd.DataFrame.from_records(timings), batch


def _run_workers(
    chunks: list[Chunk],
    rows: Sequence[Mapping[str, Any]],
    processes: int,
    init: Callable[..., None],
    initargs: tuple[Any, ...],
    keep: Callable[[int, float, Sequence[tuple[int, list[dict[str, Any]], dict[str, Any]]]], None],
    chunk_of: Callable[..., Chunk],
    numbers: Iterable[int],
    batch: Batch,
    *,
    where: Path,
    resumable: bool,
    log: Any,
    guard: Callable[[], None] | None = None,
) -> None:
    """Run ``chunks`` (taken, and emptied as they start) on up to
    ``processes`` workers as memory allows (:func:`dispatch`); see the
    module docstring for what happens when one dies, and when one is
    retired."""
    import multiprocessing
    from multiprocessing.connection import wait

    numbers = iter(numbers)
    ctx = multiprocessing.get_context()
    workers: list[_Worker] = []
    retired: list[_Worker] = []
    waiting = chunks
    deaths: dict[int, int] = {}
    holds = HoldLog()
    last_memory_log = time.time()

    def memory_line() -> str:
        # What each worker holds of its own and shares, so a run's log shows
        # whether the parent's freed pages have come to rest in a worker
        # (FOLLOWUPS 244 review): own / shared / shared fallen since ready, GB.
        each = ", ".join(
            f"{w.pid}:{w.rss:.1f}/{w.shared:.1f}/{max(0.0, w.shared_first - w.shared):.1f}"
            for w in workers if w.pid is not None
        )
        free = available_gb()
        return (f"bridge: memory: {free:.1f} GB free; " if free is not None else "bridge: memory: ") + (
            f"workers own/shared/shared fallen GB: {each or 'none'}"
        )

    def spawn() -> _Worker:
        here, there = ctx.Pipe()
        proc = ctx.Process(target=_serve, args=(there, init, initargs), name="bridge-worker")
        proc.start()
        there.close()
        w = _Worker(proc, here)
        workers.append(w)
        return w

    def send(w: _Worker) -> None:
        try:
            w.conn.send((w.chunk.n, w.chunk.items))
            w.sent = True
        except OSError:  # it died; drain() puts its chunk back
            pass

    def assign(w: _Worker, chunk: Chunk) -> None:
        w.chunk, w.lot, w.done, w.idle_since, w.sent = chunk, None, [], None, False
        if w.pid is not None:
            send(w)

    def retire(w: _Worker) -> None:
        workers.remove(w)
        try:
            w.conn.send(None)
        except OSError:
            pass
        retired.append(w)
        batch.retired += 1

    def reap() -> None:
        for w in [w for w in retired if not w.proc.is_alive()]:
            w.proc.join(timeout=1)
            w.conn.close()
            retired.remove(w)

    def lot_name(index: int) -> str:
        row = rows[index]
        return f"{row.get('TLID')} at {_acres(row):,.1f} acres"

    def died(w: _Worker) -> None:
        workers.remove(w)
        w.proc.join(timeout=10)
        w.conn.close()
        if w.pid is None:
            raise RuntimeError(f"bridge: a worker died while it was being set up (exit code {w.proc.exitcode})")
        chunk, culprit = w.chunk, w.lot
        if chunk is not None:
            if w.done:
                keep(next(numbers), chunk.need, w.done)
            ended = {i for i, _, _ in w.done}
            rest = [i for i, _ in chunk.items if i not in ended and i != culprit]
            if rest:
                waiting.insert(0, chunk_of(next(numbers), rest))
            if culprit is not None:
                deaths[culprit] = deaths.get(culprit, 0) + 1
                batch.deaths.append(str(rows[culprit].get("TLID")))
                if deaths[culprit] > 1:
                    raise RuntimeError(
                        f"bridge: lot {lot_name(culprit)} killed its worker again, running alone (killed for memory?). "
                        f"The finished chunks are in {where}"
                        + ("; re-launch the same command to resume from them." if resumable else ".")
                    )
                solo = chunk_of(next(numbers), [culprit], solo=True)
                solo.need = max(solo.need, w.rss)
                solo.needs = [solo.need]
                waiting.insert(0, solo)
                log(f"bridge: a worker died (killed for memory?) screening {lot_name(culprit)}; the {len(ended)} "
                    "lots it had finished are kept and the lot runs again alone")
            else:
                log(f"bridge: a worker died between lots; the {len(ended)} lots it had finished are kept")
        # No replacement here: dispatch() spawns a worker when a chunk has
        # room for one.

    def drain(w: _Worker) -> None:
        try:
            while w.conn.poll():
                kind, *msg = w.conn.recv()
                if kind == "ready":
                    w.pid = msg[0]
                    w.shared = w.shared_first = (msg[1] if len(msg) > 1 else 0.0) / 1024
                    if w.chunk is None:
                        w.idle_since = time.time()
                    elif not w.sent:
                        send(w)
                elif kind == "start":
                    w.lot = msg[1]
                elif kind == "lot":
                    w.done.append((msg[1], msg[2], msg[3]))
                    w.lot = None
                    w.shared = float(msg[3].get("shared_mb") or 0.0) / 1024
                elif kind == "chunk":
                    keep(w.chunk.n, w.chunk.need, w.done)
                    w.chunk, w.lot, w.done, w.sent = None, None, [], False
                    w.idle_since = time.time()
                elif kind == "error":
                    _, index, text = msg
                    what = f"lot {lot_name(index)}" if index is not None else "worker setup"
                    raise RuntimeError(f"bridge: {what} failed in a worker:\n{text}")
        except (EOFError, OSError):  # the worker is gone; its sentinel says so
            pass
        if not w.proc.is_alive():
            died(w)

    clean = False
    try:
        for _ in range(processes):
            spawn()
        while waiting or any(w.chunk is not None for w in workers):
            for w in workers:
                if w.pid is not None:
                    w.rss = own_gb(_rss_mb(w.pid), w.shared, w.shared_first)
            starts, idle_out, hold = dispatch(
                waiting, workers, free_gb=available_gb(), processes=processes, now=time.time()
            )
            if guard is not None and any(w is None for w, _ in starts):
                guard()  # a new worker reads its inputs now: they must be the run's
            for w, chunk in starts:
                assign(w if w is not None else spawn(), chunk)
            if time.time() - last_memory_log >= MEMORY_LOG_SECONDS:
                log(memory_line())
                last_memory_log = time.time()
            said = holds.note(hold)
            if said:
                log(said)
            if idle_out:
                for w in idle_out:
                    retire(w)
                log(f"bridge: {len(idle_out)} idle worker(s) retired to hand their memory back; "
                    f"{len(workers)} left, more spawned when a chunk has room")
            reap()
            if not workers:
                continue
            ready = wait([w.conn for w in workers] + [w.proc.sentinel for w in workers], timeout=POLL_SECONDS)
            for w in [w for w in workers if w.conn in ready or w.proc.sentinel in ready]:
                drain(w)
        clean = True
    finally:
        for w in workers:
            if clean:
                try:
                    w.conn.send(None)
                except OSError:
                    pass
            else:  # a giant in flight may have twenty minutes to go
                w.proc.kill()
        for w in workers + retired:
            w.proc.join(timeout=30)
            if w.proc.is_alive():
                w.proc.kill()
                w.proc.join()
            w.conn.close()


__all__ = [
    "AnswerCache",
    "available_gb",
    "Batch",
    "choose",
    "Chunk",
    "cost",
    "dispatch",
    "Hold",
    "HoldLog",
    "InFlight",
    "LotBook",
    "LotTimes",
    "lot_times_path",
    "need_gb",
    "own_gb",
    "plan",
    "prune",
    "reserve_for",
    "row_digest",
    "run_key",
    "RunGuard",
    "screen_one",
    "screen_rows",
]
