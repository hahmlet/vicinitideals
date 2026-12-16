"""Reading a fact off every row of a bridge run, with progress, on several cores.

Before the first lot is screened the bridge (:func:`flats.ingest.quadfit.run`)
reads facts off every row: driveway spacing, street class, street names. Each
row's answer depends on that row and on maps no row changes, so the rows can be
read in any order and in any process, and the answers are the same. On the
2026-12-16 whole-county run those readings took two hours in one process while
the machine sat idle.

:func:`each` is that loop: ``read(row)`` for every row, the answers back in the
rows' order for the caller to write. On Linux, with the memory and the cores
for it, it hands the rows out in runs of neighbours to forked children, which
share the parent's maps rather than loading their own; anywhere else it is the
plain loop. Every answer crosses back pickled and is applied by the parent, so
nothing is written by two hands.

A child lives for one run of rows. A forked child's own copy of the parent's
memory grows as it touches rows (Python counts references on the object), and
its exit gives that back. A child that dies or raises fails the run with its
reason, as the plain loop would.
"""

from __future__ import annotations

import gc
import os
import sys
import time
import traceback
from collections.abc import Callable, Sequence
from typing import Any, TypeVar

T = TypeVar("T")

#: Rows between two lines of the log.
PROGRESS_ROWS = 25_000

#: Rows one child reads. Neighbouring lots share streets and junctions the
#: readers keep, so a run of them is far cheaper than its lots apart.
CHUNK_ROWS = 4_000

#: The most children at once, whatever the machine: past this the parent,
#: which unpickles every answer, is the slower half.
MAX_JOBS = 8

#: Rows the parent reads before the first child is born, spread over the run:
#: a map's index is built when it is first asked, and one built in a child is
#: built again in the next.
WARM_ROWS = 200

#: Free memory each child is allowed for, and what is left free beside them.
JOB_GB = 1.0
RESERVE_GB = 2.0

#: Children to use whatever :func:`jobs_for` would choose (memory still
#: holds it down): ``FLATS_LOAD_JOBS=1`` loads in the one process.
JOBS_ENV = "FLATS_LOAD_JOBS"

#: Fewer rows than this are read in the parent.
FEW_ROWS = 2 * CHUNK_ROWS


def jobs_for(rows: int, asked: int | None = None) -> int:
    """How many children to read ``rows`` with: ``asked``, or
    :data:`JOBS_ENV`'s number, or one for every core but one, at most
    :data:`MAX_JOBS`; and no more than the free memory holds. 1 -- the plain loop -- for a few rows and off Linux, where a child
    would start empty and load every map again."""
    from flats.ingest.batch import available_gb

    if not sys.platform.startswith("linux") or rows < FEW_ROWS:
        return 1
    if asked is None and os.environ.get(JOBS_ENV):
        asked = int(os.environ[JOBS_ENV])
    jobs = min(MAX_JOBS, len(os.sched_getaffinity(0)) - 1) if asked is None else asked
    free = available_gb()
    if free is None:
        return 1
    return max(1, min(jobs, int((free - RESERVE_GB) // JOB_GB)))


def each(
    rows: Sequence[Any],
    read: Callable[[Any], T],
    *,
    label: str,
    log: Callable[[str], None] | None = None,
    jobs: int | None = None,
) -> list[T]:
    """``[read(row) for row in rows]``; see the module docstring. ``read``
    writes nothing outside what it returns. ``jobs`` None lets
    :func:`jobs_for` choose."""
    return each_run(rows, lambda run: [read(row) for row in run], label=label, log=log, jobs=jobs)


def each_run(
    rows: Sequence[Any],
    read: Callable[[Sequence[Any]], list[T]],
    *,
    label: str,
    log: Callable[[str], None] | None = None,
    jobs: int | None = None,
) -> list[T]:
    """:func:`each` for a reading that takes a run of rows at once: ``read``
    answers one for each row it is given, and answers a row the same whatever
    rows stand beside it."""
    progress = _Progress(label, len(rows), log)
    count = jobs_for(len(rows), jobs)
    if count <= 1:
        out: list[T] = []
        for at in range(0, len(rows), CHUNK_ROWS):
            out.extend(_answered(read, rows[at : at + CHUNK_ROWS]))
            progress.at(len(out))
        progress.done()
        return out
    return _forked(rows, read, count, progress)


def _answered(read: Callable[[Sequence[Any]], list[T]], run: Sequence[Any]) -> list[T]:
    got = read(run)
    if len(got) != len(run):
        raise ValueError(f"{len(got)} answers for {len(run)} rows")
    return got


class _Progress:
    def __init__(self, label: str, total: int, log: Callable[[str], None] | None) -> None:
        self.label, self.total, self.log = label, total, log
        self.start = time.monotonic()
        self.next = PROGRESS_ROWS

    def at(self, done: int) -> None:
        if done < self.next or done >= self.total or self.log is None:
            return
        self.next = (done // PROGRESS_ROWS + 1) * PROGRESS_ROWS
        self.log(f"bridge: {self.label}: {done:,} of {self.total:,} lots, {time.monotonic() - self.start:,.0f} s")

    def done(self) -> None:
        if self.log is not None and self.total >= PROGRESS_ROWS:
            self.log(f"bridge: {self.label}: {self.total:,} lots in {time.monotonic() - self.start:,.0f} s")


def _child(there: Any, run: Sequence[Any], read: Callable[[Sequence[Any]], list[Any]]) -> None:
    try:
        there.send((True, _answered(read, run)))
    except BaseException:  # noqa: BLE001 -- handed to the parent, which raises it
        there.send((False, traceback.format_exc()))
    finally:
        there.close()


def _forked(
    rows: Sequence[Any], read: Callable[[Sequence[Any]], list[T]], jobs: int, progress: _Progress
) -> list[T]:
    import multiprocessing
    from multiprocessing.connection import wait

    read(rows[:: max(1, len(rows) // WARM_ROWS)])
    ctx = multiprocessing.get_context("fork")
    starts = list(range(0, len(rows), CHUNK_ROWS))
    answers: dict[int, list[T]] = {}
    running: dict[Any, tuple[int, Any]] = {}
    done = 0
    # What the parent holds is left out of the children's collections, which
    # would otherwise copy every page of it to mark it.
    gc.collect()
    gc.freeze()
    try:
        while starts or running:
            while starts and len(running) < jobs:
                at = starts.pop(0)
                here, there = ctx.Pipe(duplex=False)
                proc = ctx.Process(
                    target=_child, args=(there, rows[at : at + CHUNK_ROWS], read), name="bridge-loader", daemon=True
                )
                proc.start()
                there.close()
                running[here] = (at, proc)
            for here in wait(list(running)):
                at, proc = running.pop(here)
                try:
                    ok, got = here.recv()
                except EOFError:
                    proc.join()
                    raise RuntimeError(
                        f"bridge: a loader reading {progress.label} from row {at:,} died (exit {proc.exitcode})"
                    ) from None
                finally:
                    here.close()
                proc.join()
                if not ok:
                    raise RuntimeError(f"bridge: {progress.label} from row {at:,} failed:\n{got}")
                answers[at] = got
                done += len(got)
                progress.at(done)
    finally:
        for _, proc in running.values():
            proc.terminate()
            proc.join()
        gc.unfreeze()
    progress.done()
    return [got for at in sorted(answers) for got in answers[at]]


__all__ = ["CHUNK_ROWS", "JOBS_ENV", "each", "each_run", "jobs_for"]
