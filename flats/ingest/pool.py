"""Screen a bridge run's chunks on a pool of machines (FOLLOWUPS 65).

137 stays the owner of every run. It reads the lots, plans the chunks, keeps
the answer cache and writes ``lots.parquet`` exactly as a one-machine run
does (:func:`flats.ingest.batch.screen_rows`); only *where* a chunk is
screened changes. Each machine of the pool (137 itself, the spare laptop, the
micro PC, Steph's PC in compute mode) offers a number of **slots**, one
worker process each, set up once by :func:`flats.ingest.quadfit._init_worker`
and then handed chunk after chunk.

Rules the pool keeps (Steph 2026-11-29, FOLLOWUPS 65):

- **Helpers only ever screen chunks.** A chunk is read-only and restartable:
  the lots in, the records out. Nothing on a helper writes the cache, the
  parts, the database or a release; the driver does all of that.
- **Every slot is stamped before it gets work.** It reports the digest of
  its ``flats`` package (code, rule files, provenance documents), its
  installed packages, its Python, and the digest of each input it was set up
  with, computed by the same functions the answer cache keys on
  (:func:`flats.ingest.batch.run_key`). Any difference from the driver's own
  stamp and the slot is refused, loudly, and its machine is not offered work
  again in the run. Inputs are mirrored to the same absolute paths on every
  machine (``scripts/pool/sync_inputs.py``), so the digests are the same
  function of the same files.
- **Every part is stamped with the machine that screened it**: a line in
  ``parts/pool.jsonl`` per part, and a ``machine`` column in
  ``timings.parquet``.
- **A machine that leaves costs time, never an answer.** Its chunks go back
  in the queue whole. Workers pull chunks only when idle, so a slowed-down
  machine never holds chunks it has not started; at the tail of a run a
  chunk running far past its booked cost is also started on an idle faster
  slot, the first copy back is kept and the second compared (a free
  cross-check: a difference fails the run).
- **A worker that dies on a live machine costs its chunk**, which is split
  in halves and run again. Ray killing a worker because its machine is
  nearly out of memory is such a death, and the worker it picks need not be
  the one that filled the machine. So a single lot that dies runs again on
  the machine with the most room with no other heavy chunk beside it, and if
  it dies there beside anything at all, once more with that machine to
  itself; a lot that kills its worker a second time with a machine to itself
  stops the run naming the lot. Memory is admitted per machine with the same
  rule as on 137 (:func:`flats.ingest.batch.choose`), from the free memory
  each machine last reported, less :data:`MACHINE_RESERVE_GB`.

The scheduling here knows nothing of Ray: it talks to a backend
(:class:`RayBackend` for the real pool, a fake in the tests) through five
calls -- ``grow``, ``submit``, ``events``, ``kill``, ``close``.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import secrets
import socket
import sys
import tempfile
import time
import traceback
import uuid
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Protocol

from flats.ingest import batch as batch_mod, nest as nest_mod
from flats.ingest.batch import Chunk, InFlight, choose

#: How long :meth:`Backend.events` waits for something to report, in seconds.
POLL_SECONDS = 1.0

#: How often the pool looks for machines that joined or grew, in seconds.
GROW_SECONDS = 30.0

#: A chunk at the tail of a run is started a second time on an idle slot when
#: it has run this many times its booked cost ...
TAIL_FACTOR = 3.0
#: ... and at least this long, in seconds.
TAIL_MIN_SECONDS = 120.0

#: How long a run whose every chunk is answered still waits for second copies
#: to cross-check, in seconds: a slow copy held finished trials 20 minutes.
LATE_COPY_SECONDS = 45.0

#: The cost book (:class:`batch.LotBook`) takes each kept chunk's timings at
#: once and is written at most this often, in seconds, and when the run ends
#: however it ends: a run that dies keeps what it learned (FOLLOWUPS 244).
BOOK_SAVE_SECONDS = 60.0

#: How often each slot is asked what it holds, what its machine has free and
#: how far its chunk has got, in seconds (FOLLOWUPS 265): what a running
#: chunk already holds is then not counted again as still to come.
METER_SECONDS = 5.0

#: Memory left free on each machine beside the reserve :func:`batch.reserve_for`
#: keeps for its chunks, in GB. Ray kills a worker when its machine is 95% full
#: (0.7 GB short of the end on a 13.65 GB laptop), so part of that reserve was
#: never there to spend; since running memory is counted once (FOLLOWUPS 265)
#: the laptops filled to that line (rel20, 2026-12-15: 12.97 of 13.65 GB).
MACHINE_RESERVE_GB = 2.0

#: How long after a machine's idle slots were sent home, or one was made
#: again, before the next look, in seconds: its free memory is read again.
RESIZE_SECONDS = 15.0

#: Memory a machine must have free beside what the next chunk needs before a
#: slot sent home is made again, in GB, so that it is not sent home at once.
REGROW_SPARE_GB = 0.5

#: A chunk a worker may grow to this much memory, in GB, is a memory hog
#: (FOLLOWUPS 292): a lot that last peaked at about 3 GB, with the margin
#: :func:`batch.need_gb` adds. Hogs go only to the machines named for them
#: (the main server), which take the small lots too once the hogs are done.
#: rel20: 273 such lots of 443,786 and 6% of the work, and all 7 of its
#: pool kills on the 14 GB laptops in the stretch they were dealt.
HOG_GB = 3.5

#: Kept free beside each hog in flight, and for one about to start, as a share
#: of what it may reach.
#: With chunks dealt by memory (:data:`batch.NEED_TIERS_GB`) the hogs run side
#: by side on one machine, where each used to run beside small lots, and what
#: they outgrow their booked peaks by adds up. Replayed with every peak 1.6
#: times last run's, rel23 and rel25 lost 4 and 3 workers without this and
#: none with it, for 1 to 2% more time.
HOG_SPARE = 0.45

#: A worker that holds this much more than it did when it was fresh, in GB, once
#: its chunk is done and its freed memory handed back, is started again: what it
#: keeps is no use to the next lots and keeps other workers idle (FOLLOWUPS 574).
#: The maps a worker reads as its lots first ask for them come to some 0.7 GB,
#: and a new worker would only read them again.
RESTART_GREW_GB = 1.25

#: ... if it has worked this long, in seconds: a new one takes some 30 s to load.
RESTART_AFTER_SECONDS = 900.0

#: How Ray says that a worker went with its machine. Its words for any worker
#: that died alone name nodes, dying and being dead as well ("The actor is dead
#: ... to prevent node deaths by resource contention"), so until FOLLOWUPS 320
#: a worker the kernel killed counted as a machine that left.
NODE_GONE = re.compile(r"\bnode (?:it was running on )?(?:has died|died|(?:is|was) (?:dead|terminated|preempted))")

#: Stands for "no machine yet" among the hog takers while slots set up.
NO_MACHINE = ""

#: The keys of a stamp that must equal the driver's.
STAMP_KEYS = ("code", "packages", "python", "inputs", "format")


# --- stamps -----------------------------------------------------------------------


def stamp(inputs: Mapping[str, Path | None], *, package: Path | None = None) -> dict[str, Any]:
    """What this process screens with, for comparing machines: the parts of
    :func:`batch.run_key` that a machine could differ on, plus who it is."""
    key = batch_mod.run_key(step_deg=0.0, inputs=inputs, package=package)
    return {
        "format": key["format"],
        "code": key["code"],
        "packages": key["packages"],
        "python": key["python"],
        "inputs": key["inputs"],
        "machine": socket.gethostname(),
        "platform": platform.platform(),
        "cpu_features_disabled": os.environ.get("NPY_DISABLE_CPU_FEATURES", ""),
    }


def stamp_mismatch(ours: Mapping[str, Any], theirs: Mapping[str, Any]) -> list[str]:
    """The stamp keys on which a slot differs from the driver (empty: same)."""
    return [k for k in STAMP_KEYS if ours.get(k) != theirs.get(k)]


def records_digest(done: Sequence[tuple[int, Sequence[Mapping[str, Any]], Mapping[str, Any]]]) -> str:
    """A chunk's answers as a hash, timings left out, for the tail cross-check."""
    rows = sorted((index, [batch_mod._canon(dict(r)) for r in records]) for index, records, _ in done)
    text = json.dumps(rows, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)
    return hashlib.sha256(text.encode("ascii")).hexdigest()


# --- the backend's side ---------------------------------------------------------


@dataclass
class Slot:
    """One worker process on one machine."""

    key: str
    #: The machine it runs on (its hostname, once it has reported).
    machine: str = "?"
    #: The backend's id of that machine (Ray's node id).
    node: str = "?"
    #: Set when it reported its stamp and the driver accepted it.
    ready: bool = False
    chunk: Chunk | None = None
    started: float = 0.0
    #: A tail copy of a chunk another slot is running.
    copy: bool = False
    #: What its worker holds resident, in GB, when it last said (0 until it has),
    #: on the footing a lot's peak is booked on: what is shared counts in both.
    rss: float = 0.0
    #: ... and what of it is the worker's own, its machine's again when it goes.
    own: float = 0.0
    #: What its worker held resident when it was set up, before its first lot, in
    #: GB; None where it did not say. A lot's booked peak is what it reaches on
    #: such a worker (:func:`batch.lot_peak_mb`).
    fresh: float | None = None
    #: What it held beyond that when its chunk was submitted: no part of what the
    #: chunk's lots may use.
    over: float = 0.0
    #: When it became ready.
    since: float = 0.0
    #: The lots of its chunk it had finished when it last said ...
    finished: int = 0
    #: ... and when the one it is screening was first seen running.
    lot_since: float = 0.0
    #: When it last became idle.
    idle_since: float = 0.0
    #: Asked what it holds; the answer has not come back yet.
    metering: bool = False
    #: Another chunk ran on its machine during any part of its chunk.
    shared: bool = False


@dataclass
class Event:
    """Something a slot reported.

    ``kind`` is one of:

    - ``ready``: set up; ``stamp`` and ``free_gb`` filled in, and ``rss`` with
      what the new worker holds.
    - ``done``: finished its chunk; ``done`` holds ``(index, records,
      timing)`` per lot and ``free_gb`` its machine's free memory after.
    - ``died``: its worker died on a machine that is still there (``text``
      says why where it is known: killed for memory).
    - ``lost``: its machine left the pool (switched off, asleep, cable out).
    - ``failed``: setting it up raised; ``text`` says why.
    - ``error``: screening a lot raised; ``text`` says why.
    - ``memory``: the answer to :meth:`Backend.meter`; ``free_gb``, ``rss``
      (what the worker holds resident), ``own`` (what of it is its own),
      ``chunk_n`` and ``finished`` (how many lots of that chunk it has done)
      filled in where it could read them.
    """

    kind: str
    slot: Slot
    stamp: Mapping[str, Any] | None = None
    done: list[tuple[int, list[dict[str, Any]], dict[str, Any]]] = field(default_factory=list)
    free_gb: float | None = None
    text: str = ""
    rss: float | None = None
    own: float | None = None
    chunk_n: int | None = None
    finished: int = 0


class Backend(Protocol):
    def grow(self, refused: set[str], held_back: Mapping[str, int]) -> list[Slot]:
        """Start slots on every machine with room the pool does not use yet
        (none on a ``refused`` node, and on a node of ``held_back`` that many
        fewer: slots sent home for its memory); they report ``ready`` or
        ``failed``."""

    def submit(self, slot: Slot, chunk: Chunk) -> None: ...

    def meter(self, slot: Slot) -> None:
        """Ask a ready slot what it holds now; it answers with a ``memory``
        event, busy or idle. A backend without this method is never asked, and
        a running chunk is then weighed as holding nothing (the cautious side)."""

    def events(self, timeout: float) -> list[Event]: ...

    def kill(self, slot: Slot) -> None: ...

    def close(self) -> None: ...


# --- the driver's side ----------------------------------------------------------


@dataclass
class PoolReport:
    """What the pool did, for the run's ``meta.json``."""

    machines: dict[str, int] = field(default_factory=dict)
    refused: dict[str, list[str]] = field(default_factory=dict)
    lost: int = 0
    died: int = 0
    tail_copies: int = 0
    cross_checked: int = 0
    mismatches: list[int] = field(default_factory=list)
    #: Idle slots sent home for their machine's memory, and slots made again.
    retired: int = 0
    made_again: int = 0
    #: Workers started again because of what they had come to hold.
    restarted: int = 0
    #: Machine -> slots working on a chunk, on average over the run.
    busy: dict[str, float] = field(default_factory=dict)

    def meta(self) -> dict[str, Any]:
        return {
            "lots_by_machine": dict(sorted(self.machines.items())),
            "refused": self.refused,
            "chunks_lost_with_a_machine": self.lost,
            "worker_deaths": self.died,
            "tail_copies": self.tail_copies,
            "tail_copies_cross_checked": self.cross_checked,
            "tail_copy_mismatches": self.mismatches,
            "slots_retired": self.retired,
            "slots_made_again": self.made_again,
            "workers_started_again": self.restarted,
            "busy_slots_by_machine": {m: round(n, 2) for m, n in sorted(self.busy.items())},
        }


def _expected_seconds(chunk: Chunk, book: Any) -> float:
    return sum(batch_mod.cost(row, book) for _, row in chunk.items)


def run_pool(
    chunks: list[Chunk],
    rows: Sequence[Mapping[str, Any]],
    backend: Backend,
    ours: Mapping[str, Any],
    keep: Callable[[int, float, Sequence[tuple[int, list[dict[str, Any]], dict[str, Any]]]], None],
    chunk_of: Callable[..., Chunk],
    numbers: Iterable[int],
    batch: Any,
    *,
    where: Path,
    book: Any = None,
    log: Any = print,
    clock: Callable[[], float] = time.monotonic,
    poll: float = POLL_SECONDS,
    grow_every: float = GROW_SECONDS,
    tail_factor: float = TAIL_FACTOR,
    tail_min: float = TAIL_MIN_SECONDS,
    late_copy: float = LATE_COPY_SECONDS,
    idle_limit: float | None = 3600.0,
    book_every: float = BOOK_SAVE_SECONDS,
    meter_every: float = METER_SECONDS,
    hogs: Collection[str] = (),
    retire_after: float = batch_mod.RETIRE_AFTER_SECONDS,
) -> PoolReport:
    """Screen ``chunks`` on the pool ``backend`` offers, keeping each chunk
    with ``keep`` as :func:`batch.screen_rows` does on one machine.

    ``ours`` is the driver's :func:`stamp`. ``idle_limit`` stops the run with
    an error when chunks wait and no slot has been ready for that long (the
    pool emptied out); the finished chunks are kept either way.

    ``hogs`` names the machines (hostnames) that take the memory hogs, the
    chunks that may grow to :data:`HOG_GB`: while one of them has a slot
    ready no other machine is offered a hog. Empty, any machine may take one.

    An idle slot holds about 1 GB of inputs. One that has waited
    ``retire_after`` seconds beside another idle slot, while a chunk is held
    that its memory would let start, is sent home; it is made again (some
    30 s) once every slot left on its machine works and a chunk would fit
    (FOLLOWUPS 299).
    """
    numbers = iter(numbers)
    report = PoolReport()
    waiting: list[Chunk] = list(chunks)
    slots: dict[str, Slot] = {}
    free: dict[str, float | None] = {}
    #: The most memory each machine of the pool has reported free.
    most_free: dict[str, float] = {}
    refused_nodes: set[str] = set()
    #: node -> slots sent home for its memory, not to be started again yet.
    held_back: dict[str, int] = {}
    #: node -> when its slots were last sent home or made again: its free
    #: memory is read again before the next.
    resized: dict[str, float] = {}
    #: (node, chunk number) -> the chunks in flight there when that chunk was
    #: first held: once they have ended, no chunk behind it is started there.
    let_by: dict[tuple[str, int], frozenset[int]] = {}
    deaths: dict[int, int] = {}
    #: Lots whose worker died twice, the second time beside other chunks: each
    #: runs again with a machine to itself.
    to_itself: set[int] = set()
    #: chunk number -> slots running it (two at the tail).
    running: dict[int, list[Slot]] = {}
    #: chunk number -> digest of the copy that was kept, for the late copy.
    kept: dict[int, str] = {}
    copied: set[int] = set()
    stamp_log = Path(where) / "pool.jsonl"
    book_saved = [clock(), False]  # when last written; whether it holds unsaved timings

    def save_book(force: bool = False) -> None:
        if book is None or not book_saved[1]:
            return
        if force or clock() - book_saved[0] >= book_every:
            book.save()
            book_saved[0], book_saved[1] = clock(), False

    def lot_name(index: int) -> str:
        row = rows[index]
        return f"{row.get('TLID')} at {batch_mod._acres(row):,.1f} acres"

    def note_part(n: int, slot: Slot, done: Sequence[Any]) -> None:
        with open(stamp_log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"part": n, "machine": slot.machine, "node": slot.node, "lots": len(done),
                                 "code": ours.get("code"), "inputs": ours.get("inputs")}) + "\n")

    def requeue(chunk: Chunk, front: bool = True) -> None:
        if front:
            waiting.insert(0, chunk)
        else:
            waiting.append(chunk)

    def release(slot: Slot) -> Chunk | None:
        chunk = slot.chunk
        slot.chunk, slot.copy, slot.finished, slot.idle_since = None, False, 0, clock()
        if chunk is not None:
            holders = running.get(chunk.n, [])
            if slot in holders:
                holders.remove(slot)
            if not holders:
                running.pop(chunk.n, None)
        return chunk

    def others_running(n: int) -> bool:
        return bool(running.get(n))

    def grow() -> None:
        for slot in backend.grow(refused_nodes, {node: n for node, n in held_back.items() if n > 0}):
            slots[slot.key] = slot

    def start_again(slot: Slot) -> None:
        """A worker that has come to hold much more than a fresh one ends, now
        that it is idle and its answers are kept, and another takes its slot."""
        if not waiting or slot.fresh is None or slot.key not in slots:
            return
        if slot.rss - slot.fresh < RESTART_GREW_GB or clock() - slot.since < RESTART_AFTER_SECONDS:
            return
        del slots[slot.key]
        backend.kill(slot)
        report.restarted += 1
        log(f"pool: a worker on {slot.machine} held {slot.rss:.1f} GB with nothing to do, {slot.fresh:.1f} GB when "
            "it was new: it is started again")
        grow()

    def on_event(ev: Event) -> None:
        slot = ev.slot
        if slot.key not in slots:
            return  # killed already (a refused machine, a late copy)
        if ev.free_gb is not None:
            free[slot.node] = ev.free_gb
            most_free[slot.node] = max(most_free.get(slot.node, 0.0), ev.free_gb)
        if ev.kind == "memory":
            slot.metering = False
            if ev.rss is not None:
                slot.rss = ev.rss
            if ev.own is not None:
                slot.own = ev.own
            if slot.chunk is not None and ev.chunk_n == slot.chunk.n and ev.finished > slot.finished:
                slot.finished, slot.lot_since = ev.finished, clock()
            return
        if ev.kind == "ready":
            theirs = ev.stamp or {}
            slot.machine = str(theirs.get("machine", slot.machine))
            differs = stamp_mismatch(ours, theirs)
            if differs:
                report.refused.setdefault(slot.machine, sorted(set(report.refused.get(slot.machine, [])) | set(differs)))
                refused_nodes.add(slot.node)
                most_free.pop(slot.node, None)
                log(f"pool: REFUSED {slot.machine}: its {', '.join(differs)} differ from this run's "
                    "(sync its code and inputs; no chunk was sent to it)")
                del slots[slot.key]
                backend.kill(slot)
                for other in [s for s in slots.values() if s.node == slot.node]:
                    chunk = release(other)
                    del slots[other.key]
                    backend.kill(other)
                    if chunk is not None and not others_running(chunk.n) and chunk.n not in kept:
                        requeue(chunk)
                return
            slot.ready, slot.idle_since, slot.since = True, clock(), clock()
            if ev.rss:
                slot.rss = slot.fresh = ev.rss
            return
        if ev.kind == "failed":
            log(f"pool: a slot on {slot.machine} could not be set up; its machine is left out:\n{ev.text}")
            refused_nodes.add(slot.node)
            most_free.pop(slot.node, None)
            report.refused.setdefault(slot.machine, ["setup failed"])
            del slots[slot.key]
            return
        if ev.kind == "error":
            chunk = slot.chunk
            raise RuntimeError(f"pool: a lot failed on {slot.machine} (chunk {chunk.n if chunk else '?'}):\n{ev.text}")
        if ev.kind == "done":
            copy = slot.copy
            if ev.rss is not None:
                slot.rss = ev.rss
            if ev.own is not None:
                slot.own = ev.own
            chunk = release(slot)
            if chunk is None:
                return
            digest = records_digest(ev.done)
            if chunk.n in kept:  # the second copy of a tail chunk
                report.cross_checked += 1
                if digest != kept[chunk.n]:
                    report.mismatches.append(chunk.n)
                    log(f"pool: MISMATCH: chunk {chunk.n} came back different from {slot.machine}")
                return
            kept[chunk.n] = digest
            for _, _, timing in ev.done:
                timing["machine"] = slot.machine
            keep(chunk.n, chunk.need, ev.done)
            note_part(chunk.n, slot, ev.done)
            if book is not None:
                book.record(timing for _, _, timing in ev.done)
                book_saved[1] = True
                save_book()
            report.machines[slot.machine] = report.machines.get(slot.machine, 0) + len(ev.done)
            if copy:
                log(f"pool: the tail copy of chunk {chunk.n} on {slot.machine} finished first")
            start_again(slot)
            return
        if ev.kind in ("died", "lost"):
            shared = slot.shared
            chunk = release(slot)
            del slots[slot.key]
            if ev.kind == "lost":
                report.lost += 1
                most_free.pop(slot.node, None)
                held_back.pop(slot.node, None)
                log(f"pool: {slot.machine} left the pool"
                    + (f"; its chunk {chunk.n} goes back in the queue" if chunk is not None else ""))
                if chunk is not None and chunk.n not in kept and not others_running(chunk.n):
                    requeue(chunk)
                return
            report.died += 1
            why = f" ({ev.text})" if ev.text else ""
            if chunk is None or chunk.n in kept or others_running(chunk.n):
                log(f"pool: a worker on {slot.machine} died between chunks{why}")
                return
            indices = [i for i, _ in chunk.items]
            if len(indices) == 1:
                lot = indices[0]
                deaths[lot] = deaths.get(lot, 0) + 1
                batch.deaths.append(str(rows[lot].get("TLID")))
                if deaths[lot] > 1 and not shared:
                    raise RuntimeError(
                        f"pool: lot {lot_name(lot)} killed its worker again, running alone (killed for memory?). "
                        f"The finished chunks are in {where}; re-launch the same command to resume from them."
                    )
                if deaths[lot] > 1:
                    to_itself.add(lot)
                log(f"pool: a worker on {slot.machine} died screening {lot_name(lot)}{why}; it runs again "
                    + ("with a machine to itself" if lot in to_itself else "alone"))
                requeue(chunk_of(next(numbers), indices, solo=True))
                return
            half = len(indices) // 2
            log(f"pool: a worker on {slot.machine} died in a chunk of {len(indices)} lots{why}; "
                "it runs again in two halves")
            requeue(chunk_of(next(numbers), indices[half:]))
            requeue(chunk_of(next(numbers), indices[:half]))
            return
        raise ValueError(f"pool: unknown event {ev.kind!r}")

    def lone(chunk: Chunk) -> bool:
        """The chunk is one lot that must have a machine to itself."""
        return len(chunk.items) == 1 and chunk.items[0][0] in to_itself

    def hog(chunk: Chunk) -> bool:
        # A lot that needs a machine to itself goes to the roomiest (offered).
        return chunk.need >= HOG_GB and not lone(chunk)

    def hog_nodes() -> set[str]:
        """The machines taking the hogs now: those named that have a slot
        ready. While none is ready and a slot is still setting up (its machine
        unknown until it reports), no machine may: rel22 (2026-12-19) gave a
        4.8 GB chunk to a laptop in the minutes before 137's slots were ready,
        and the laptop ran one worker for an hour beside it. None ready and
        none setting up (left, or never joined), and every machine may."""
        if not hogs:
            return set()
        ready = {s.node for s in slots.values() if s.ready and s.machine in hogs}
        if ready:
            return ready
        return {NO_MACHINE} if any(not s.ready for s in slots.values()) else set()

    def may_take(node: str, chunk: Chunk, takers: set[str]) -> bool:
        return not takers or node in takers or not hog(chunk)

    def offered(node: str, busy: Sequence[Chunk]) -> list[int]:
        """The waiting chunks a slot on ``node`` may start, as positions in
        ``waiting``. A lot that died goes to the machine with the most room,
        and one that needs a machine to itself empties that machine first.
        A memory hog waits for a machine named in ``hogs``."""
        takers = hog_nodes()
        return [k for k in _offered(node, busy) if may_take(node, waiting[k], takers)]

    def _offered(node: str, busy: Sequence[Chunk]) -> list[int]:
        roomiest = max(most_free, key=lambda m: (most_free[m], m)) if most_free else node
        if node == roomiest:
            first = next((k for k, c in enumerate(waiting) if lone(c)), None)
            if first is not None:
                return [] if busy else [first]
        if any(lone(c) for c in busy):
            return []
        return [k for k, c in enumerate(waiting) if node == roomiest or not (c.solo or lone(c))]

    def spared(chunk: Chunk) -> Chunk:
        """``chunk`` as weighed for its start: a hog with its spare."""
        return replace(chunk, need=chunk.need * (1 + HOG_SPARE)) if chunk.need >= HOG_GB else chunk

    def look(node: str, idle_gb: float, more_gb: float = 0.0, spare_gb: float = 0.0) -> int | None:
        """The waiting chunk a slot on ``node`` holding ``idle_gb`` may start
        now, as a position in ``waiting``: with ``more_gb`` free beside what
        the machine said, and ``spare_gb`` kept beside its reserve.

        Chunks behind a heavy one that does not fit yet are started only
        until the chunks that were in flight there when it was first held
        have ended. Then the machine empties until it fits: its turn comes
        however wrong the booked times are (FOLLOWUPS 320)."""
        # A running chunk is weighed by what its unfinished lots may still
        # reach less what its worker already holds: the machine's free
        # memory has that taken off already (FOLLOWUPS 265). The idle
        # slot's own holding counts toward the chunk it takes.
        here = [x for x in slots.values() if x.node == node and x.chunk is not None]
        now = clock()
        # What a worker held from earlier chunks counts toward no lot's peak.
        busy = [replace(x.chunk.left(x.finished), rss=max(0.0, x.rss - x.over),
                        left_s=x.chunk.seconds_left(x.finished, now - x.lot_since)) for x in here]
        # A slot still setting up has yet to take its own baseline.
        setting_up = sum(1 for x in slots.values() if x.node == node and not x.ready)
        reserve = batch_mod.reserve_for(busy) + MACHINE_RESERVE_GB + setting_up * batch_mod.NEED_BASE_GB + spare_gb
        reserve += HOG_SPARE * sum(b.need for b in busy if b.need >= HOG_GB)
        offer = offered(node, [x.chunk for x in here])
        heavy = next((k for k, i in enumerate(offer) if waiting[i].heavy), None)
        turn = None if heavy is None else (node, waiting[offer[heavy]].n)
        if turn in let_by and let_by[turn].isdisjoint(x.chunk.n for x in here):
            offer = offer[: heavy + 1]
        free_gb = free.get(node)
        k = choose([spared(waiting[i]) for i in offer], busy, free_gb=None if free_gb is None else free_gb + more_gb,
                   idle_gb=idle_gb, reserve_gb=reserve)
        if turn is not None and (k is None or k > heavy):
            let_by.setdefault(turn, frozenset(x.chunk.n for x in here))
        return None if k is None else offer[k]

    def toward(slot: Slot) -> float:
        """What an idle slot holds that counts toward the peak of its next lot:
        no more than a fresh worker does."""
        return slot.rss if slot.fresh is None else min(slot.rss, slot.fresh)

    def dispatch() -> None:
        while waiting:
            idle = [s for s in slots.values() if s.ready and s.chunk is None]
            if not idle:
                return
            started = False
            for s in sorted(idle, key=lambda x: x.rss):
                k = look(s.node, toward(s))
                if k is None:
                    continue
                here = [x for x in slots.values() if x.node == s.node and x.chunk is not None]
                chunk = waiting.pop(k)
                s.chunk, s.started, s.copy, s.finished, s.lot_since = chunk, clock(), False, 0, clock()
                s.shared, s.over = bool(here), s.rss - toward(s)
                for x in here:
                    x.shared = True
                running.setdefault(chunk.n, []).append(s)
                backend.submit(s, chunk)
                started = True
                break
            if not started:
                return

    def resize() -> None:
        """Send home the idle slots whose memory would let a held chunk start,
        and make one again where every slot works and a chunk would fit."""
        if not waiting:
            return
        now = clock()
        for node in {s.node for s in slots.values() if s.ready}:
            mine = [s for s in slots.values() if s.node == node]
            if any(not s.ready for s in mine) or now - resized.get(node, -RESIZE_SECONDS) < RESIZE_SECONDS:
                continue
            idle = sorted((s for s in mine if s.chunk is None), key=lambda s: -s.own)
            if len(idle) > 1:
                going, back = [], 0.0
                for s in idle[:-1]:
                    if now - s.idle_since < retire_after or s.own <= 0.0:
                        break
                    going.append(s)
                    back += s.own
                    if look(node, toward(idle[-1]), more_gb=back) is not None:
                        break
                else:
                    going = []
                if not going or look(node, toward(idle[-1]), more_gb=back) is None:
                    continue
                for s in going:
                    del slots[s.key]
                    backend.kill(s)
                held_back[node] = held_back.get(node, 0) + len(going)
                resized[node] = now
                report.retired += len(going)
                batch.retired += len(going)
                log(f"pool: {len(going)} idle slot(s) on {idle[-1].machine} sent home, {back:.1f} GB handed back for "
                    f"a chunk that waits; {len(mine) - len(going)} left")
            elif not idle and held_back.get(node, 0) > 0 and look(node, 0.0, spare_gb=REGROW_SPARE_GB) is not None:
                held_back[node] -= 1
                resized[node] = now
                report.made_again += 1
                log(f"pool: a slot on {mine[0].machine} is made again; {len(mine) + 1} there")
                grow()

    def tail() -> None:
        if waiting:
            return
        idle = [s for s in slots.values() if s.ready and s.chunk is None]
        if not idle:
            return
        now = clock()
        late = []
        for n, holders in running.items():
            if len(holders) != 1 or n in copied:
                continue
            s = holders[0]
            ran = now - s.started
            if ran >= max(tail_min, tail_factor * _expected_seconds(s.chunk, book)):
                late.append((ran, s))
        for _, s in sorted(late, key=lambda t: -t[0]):
            alone = {x.node for x in slots.values() if x.chunk is not None and lone(x.chunk)}
            takers = hog_nodes()
            others = [x for x in idle if x.node != s.node and x.chunk is None and x.node not in alone
                      and may_take(x.node, s.chunk, takers)]
            if not others:
                continue
            target = others[0]
            idle.remove(target)
            chunk = s.chunk
            copied.add(chunk.n)
            target.chunk, target.started, target.copy, target.finished, target.lot_since = chunk, now, True, 0, now
            here = [x for x in slots.values() if x.node == target.node and x.chunk is not None and x is not target]
            target.shared, target.over = bool(here), target.rss - toward(target)
            for x in here:
                x.shared = True
            running[chunk.n].append(target)
            report.tail_copies += 1
            log(f"pool: chunk {chunk.n} has run {now - s.started:,.0f}s on {s.machine}; "
                f"starting a copy on {target.machine}")
            backend.submit(target, chunk)

    clean = False
    try:
        grow()
        last_grow = clock()
        last_ready = clock()
        last_meter = clock()
        began = last_look = clock()
        busy_for: dict[str, float] = {}
        meter = getattr(backend, "meter", None)
        answered: float | None = None
        while waiting or running:
            if waiting or any(n not in kept for n in running):
                answered = None
            elif answered is None:
                answered = clock()
            elif clock() - answered >= late_copy:
                log(f"pool: every chunk is answered; {len(running)} second copies not waited for")
                break
            if meter is not None and clock() - last_meter >= meter_every:
                for s in list(slots.values()):
                    if s.ready and not s.metering:
                        s.metering = True
                        meter(s)
                last_meter = clock()
            dispatch()
            resize()
            tail()
            for s in slots.values():
                if s.chunk is not None:
                    busy_for[s.machine] = busy_for.get(s.machine, 0.0) + clock() - last_look
            last_look = clock()
            for ev in backend.events(poll):
                on_event(ev)
            if any(s.ready for s in slots.values()):
                last_ready = clock()
            elif idle_limit is not None and clock() - last_ready > idle_limit:
                raise RuntimeError(
                    f"pool: no machine has been ready for {idle_limit:,.0f}s with {len(waiting)} chunks waiting. "
                    f"The finished chunks are in {where}; re-launch the same command to resume from them."
                )
            if clock() - last_grow >= grow_every:
                grow()
                last_grow = clock()
        clean = True
        report.busy = {m: t / max(clock() - began, 1e-9) for m, t in busy_for.items()}
    finally:
        for s in list(slots.values()):
            backend.kill(s)
        backend.close()
        save_book(force=True)
        if not clean:
            log("pool: stopped early; the finished chunks are kept")
    if report.mismatches:
        raise RuntimeError(
            f"pool: {len(report.mismatches)} tail chunks came back different from two machines "
            f"({report.mismatches[:10]}): answers are not identical across the pool; do not use this run"
        )
    return report


# --- Ray ---------------------------------------------------------------------------


def _import(path: str) -> Callable[..., Any]:
    module, _, name = path.partition(":")
    import importlib

    return getattr(importlib.import_module(module), name)


def held_gb(pid: int | str = "self") -> tuple[float, float]:
    """What a process holds resident, in GB, and what of it is its own: the
    resident set less the pages it shares (libraries, Ray's object store). 0
    where it cannot be read, which weighs its chunk as still to come, the
    cautious side.

    A lot's peak on the pool is its worker's whole resident set, so what a
    running chunk may still grow into is read off the whole of what its worker
    holds. Until FOLLOWUPS 320 it was read off the worker's own part, which
    booked the 0.16 GB of shared libraries to every chunk a second time."""
    rss = batch_mod._rss_mb(pid)
    if rss is None:
        return 0.0, 0.0
    return rss / 1024, max(0.0, (rss - batch_mod._shared_mb(pid)) / 1024)


def _keep(name: str, data: bytes) -> Path:
    """``data`` on this machine's disk, one copy however many workers ask: its
    folder is named for what it holds. A folder per worker was never removed
    and filled the scan server's disk (458 copies by 2026-12-23)."""
    here = Path(tempfile.gettempdir()) / f"flats-pool-{hashlib.sha256(data).hexdigest()[:16]}"
    here.mkdir(exist_ok=True)
    path = here / name
    if not path.is_file() or path.read_bytes() != data:
        fd, part = tempfile.mkstemp(dir=here)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(part, path)
    return path


class _Screener:
    """A slot's worker, as a Ray actor (decorated in :class:`RayBackend`)."""

    def __init__(self, init: str, initargs: tuple[Any, ...], shipped: Mapping[int, tuple[str, bytes, str]],
                 inputs: Mapping[str, str | None], screen: str = "flats.ingest.batch:screen_one",
                 nest: Mapping[str, Any] | None = None) -> None:
        self._setup_error: str | None = None
        self._screen_one = _import(screen)
        self._stamp: dict[str, Any] = {}
        try:
            if nest is not None:
                batch_mod._volunteer()
                spec = {"init": init, "initargs": initargs, "own": nest["own"], "screen": screen, "inputs": inputs}
                self._worker, said = nest_mod.join(nest["token"], spec, shipped, nest["key"])
                self._worker_pid = said["pid"]
                self._stamp = stamp({k: Path(v) if v is not None else None for k, v in inputs.items()})
                for key in stamp_mismatch(self._stamp, said["stamp"]):  # loaded from what is no longer there
                    self._stamp[key] = {"now": self._stamp.get(key), "loaded": said["stamp"].get(key)}
                return
            args = list(initargs)
            shipped_ok = {}
            for position, (name, data, digest) in shipped.items():
                shipped_ok[name] = hashlib.sha256(data).hexdigest() == digest
                args[position] = _keep(name, data)
            batch_mod._volunteer()
            _import(init)(*args)
            batch_mod.settle()
            self._stamp = stamp({k: Path(v) if v is not None else None for k, v in inputs.items()})
            if not all(shipped_ok.values()):
                self._stamp["inputs"] = {"shipped": shipped_ok}
        except BaseException:
            self._setup_error = traceback.format_exc()

    _chunk: int | None = None
    _finished: int = 0
    #: With a nest (:mod:`flats.ingest.nest`): the connection to the worker
    #: forked for this slot, which does the screening, and its process id.
    _worker: Any = None
    _worker_pid: int | None = None

    def hello(self) -> tuple[str | None, dict[str, Any], float | None, str, float]:
        import ray

        return (self._setup_error, self._stamp, batch_mod.available_gb(), ray.get_runtime_context().get_node_id(),
                self._held()[0])

    def screen(
        self, n: int, items: list[tuple[int, Mapping[str, Any]]]
    ) -> tuple[list[Any], float | None, tuple[float, float]]:
        self._chunk, self._finished = n, 0
        done = []
        for lot in self._answers(items):
            done.append(lot)
            self._finished += 1
        return done, batch_mod.available_gb(), self._held()

    def _answers(self, items: Sequence[tuple[int, Mapping[str, Any]]]) -> Iterable[tuple[Any, ...]]:
        if self._worker is None:
            for i, row in items:
                yield (i, *self._screen_one(i, row))
            return
        try:
            self._worker.send(items)
            for _ in items:
                kind, lot = self._worker.recv()
                if kind != "lot":
                    raise RuntimeError(lot)
                yield lot
        except (EOFError, OSError):
            os._exit(1)  # its worker died, most likely for memory: so has the slot

    def _held(self) -> tuple[float, float]:
        if self._worker is None:
            return held_gb()
        rss, own = held_gb(self._worker_pid)
        return rss, own + held_gb()[1]

    def meter(self) -> tuple[float | None, tuple[float, float], int | None, int]:
        """What this worker holds, what its machine has free, and how far its
        chunk has got -- answered beside a running ``screen`` (its own
        concurrency group), so the driver need not wait for the chunk."""
        return batch_mod.available_gb(), self._held(), self._chunk, self._finished


class RayBackend:
    """Slots as Ray actors, one CPU each, pinned to their machine.

    ``address`` is passed to ``ray.init`` (``auto`` when this machine is a
    node of the pool). ``shipped`` names positions of ``initargs`` that are
    files made for this run (the fire roads), sent to every slot with the
    work rather than mirrored ahead of it. ``slots_per_node`` caps the slots
    on a machine by hostname; otherwise a machine offers the CPUs it joined
    the pool with (``ray start --num-cpus``: the low setting or the spike).
    With ``own`` the slots of a machine share one loaded copy of the inputs
    (:mod:`flats.ingest.nest`): ``init`` then runs once a machine and must
    leave no file open, and ``own``, given the same arguments, in each slot.
    """

    def __init__(self, address: str, init: str, initargs: tuple[Any, ...], inputs: Mapping[str, Path | None], *,
                 shipped: Sequence[int] = (), slots_per_node: Mapping[str, int] | None = None,
                 max_slots: int | None = None, screen: str = "flats.ingest.batch:screen_one",
                 ray_init: Mapping[str, Any] | None = None, own: str | None = None) -> None:
        import ray

        self._ray = ray
        ray.init(address=address, logging_level="WARNING", log_to_driver=False, **dict(ray_init or {}))
        self._screen = screen
        # One chunk at a time; `meter` answers beside it in a group of its own.
        self._actor = ray.remote(num_cpus=1, max_restarts=0, max_concurrency=1,
                                 concurrency_groups={"meter": 1})(_Screener)
        self._init = init
        # Sent as they are: the worker's init reads paths as Paths (``sources /
        # "manifest.json"``), and Ray pickles a Path whole (2026-12-04: str here
        # left every laptop slot unable to start).
        self._initargs = tuple(initargs)
        self._shipped = {}
        for position in shipped:
            data = Path(initargs[position]).read_bytes()
            self._shipped[position] = (Path(initargs[position]).name, data, hashlib.sha256(data).hexdigest())
        self._inputs = {k: str(v) if v is not None else None for k, v in inputs.items()}
        self._caps = dict(slots_per_node or {})
        self._max = max_slots
        self._nest = {"token": uuid.uuid4().hex[:16], "key": secrets.token_bytes(32), "own": own} if own is not None else None
        self._handles: dict[str, Any] = {}
        #: object ref -> (slot key, "hello" | "screen")
        self._pending: dict[Any, tuple[str, str]] = {}
        self._slots: dict[str, Slot] = {}
        self._count = 0
        self._shipped_ref = ray.put(self._shipped)

    def _alive_nodes(self) -> dict[str, Mapping[str, Any]]:
        return {n["NodeID"]: n for n in self._ray.nodes() if n.get("Alive")}

    def offered(self) -> int:
        """The slots the machines of the pool offer now: each its CPUs, or
        its cap where one is set, at most ``max_slots`` in all."""
        total = 0
        for info in self._alive_nodes().values():
            host = str(info.get("NodeManagerHostname") or "")
            cpus = int(info.get("Resources", {}).get("CPU", 0))
            total += max(0, min(cpus, self._caps.get(host, cpus)))
        return min(total, self._max) if self._max is not None else total

    def grow(self, refused: set[str], held_back: Mapping[str, int] | None = None) -> list[Slot]:
        from ray.util.scheduling_strategies import NodeAffinitySchedulingStrategy

        started: list[Slot] = []
        used: dict[str, int] = {}
        for s in self._slots.values():
            used[s.node] = used.get(s.node, 0) + 1
        for node, info in self._alive_nodes().items():
            if node in refused:
                continue
            host = str(info.get("NodeManagerHostname") or node[:8])
            cpus = int(info.get("Resources", {}).get("CPU", 0))
            room = min(cpus, self._caps.get(host, cpus)) - used.get(node, 0) - (held_back or {}).get(node, 0)
            for _ in range(max(0, room)):
                if self._max is not None and len(self._slots) >= self._max:
                    return started
                self._count += 1
                key = f"{host}#{self._count}"
                handle = self._actor.options(
                    scheduling_strategy=NodeAffinitySchedulingStrategy(node, soft=False),
                    name=None,
                ).remote(self._init, self._initargs, self._shipped_ref, self._inputs, self._screen, self._nest)
                slot = Slot(key, machine=host, node=node)
                self._handles[key] = handle
                self._slots[key] = slot
                self._pending[handle.hello.remote()] = (key, "hello")
                started.append(slot)
        return started

    def submit(self, slot: Slot, chunk: Chunk) -> None:
        handle = self._handles[slot.key]
        self._pending[handle.screen.remote(chunk.n, chunk.items)] = (slot.key, "screen")

    def meter(self, slot: Slot) -> None:
        handle = self._handles.get(slot.key)
        if handle is not None:
            self._pending[handle.meter.options(concurrency_group="meter").remote()] = (slot.key, "meter")

    def _gone(self, slot: Slot, exc: BaseException) -> str:
        text = str(exc).lower()
        # Killed for memory, the text names the node it was on, whose state it
        # does not tell: only asking does.
        if isinstance(exc, self._ray.exceptions.OutOfMemoryError):
            text = ""
        if NODE_GONE.search(text):
            return "lost"
        time.sleep(0.5)
        return "died" if slot.node in self._alive_nodes() else "lost"

    def events(self, timeout: float) -> list[Event]:
        ray = self._ray
        if not self._pending:
            time.sleep(timeout)
            return []
        ready, _ = ray.wait(list(self._pending), num_returns=len(self._pending), timeout=timeout)
        out: list[Event] = []
        for ref in ready:
            # A dead worker's `screen` and `meter` come back together: the first
            # of them forgets the slot and every other call it had out.
            key, what = self._pending.pop(ref, ("", ""))
            slot = self._slots.get(key)
            if slot is None:
                continue
            try:
                value = ray.get(ref)
            except ray.exceptions.RayTaskError as exc:
                if what == "meter":  # a reading that failed costs only the reading
                    out.append(Event("memory", slot))
                    continue
                out.append(Event("error" if what == "screen" else "failed", slot, text=str(exc)))
                continue
            except ray.exceptions.OutOfMemoryError as exc:
                # Ray killed the worker to save its machine: a worker that died on
                # a live machine, whatever it was asked (rel20, 2026-12-15: let
                # through, it stopped the whole run).
                out.append(Event(self._gone(slot, exc), slot, text="killed: its machine was nearly out of memory"))
                self.kill(slot)
                continue
            except (ray.exceptions.RayActorError, ray.exceptions.ObjectLostError) as exc:
                if what == "hello":
                    out.append(Event("failed", slot, text=str(exc)))
                else:
                    out.append(Event(self._gone(slot, exc), slot))
                self._forget(key)
                continue
            if what == "hello":
                error, theirs, free_gb, node, rss = value
                slot.node = node or slot.node
                if error:
                    out.append(Event("failed", slot, text=error))
                    self.kill(slot)
                else:
                    out.append(Event("ready", slot, stamp=theirs, free_gb=free_gb, rss=rss))
            elif what == "meter":
                free_gb, (rss, own), chunk_n, finished = value
                out.append(Event("memory", slot, free_gb=free_gb, rss=rss, own=own, chunk_n=chunk_n,
                                 finished=finished))
            else:
                done, free_gb, (rss, own) = value
                out.append(Event("done", slot, done=done, free_gb=free_gb, rss=rss, own=own))
        return out

    def _forget(self, key: str) -> None:
        self._handles.pop(key, None)
        self._slots.pop(key, None)
        for ref, (k, _) in list(self._pending.items()):
            if k == key:
                del self._pending[ref]

    def kill(self, slot: Slot) -> None:
        handle = self._handles.get(slot.key)
        if handle is not None:
            try:
                self._ray.kill(handle, no_restart=True)
            except Exception:  # noqa: BLE001 - already gone
                pass
        self._forget(slot.key)

    def close(self) -> None:
        for key in list(self._handles):
            slot = self._slots.get(key)
            if slot is not None:
                self.kill(slot)
        try:
            self._ray.shutdown()
        except Exception:  # noqa: BLE001
            pass


def describe() -> str:
    """One line about this machine, for the node set-up log."""
    return f"{socket.gethostname()} {platform.platform()} python {sys.version.split()[0]}"


__all__ = [
    "Backend",
    "Event",
    "PoolReport",
    "RayBackend",
    "Slot",
    "describe",
    "records_digest",
    "run_pool",
    "stamp",
    "stamp_mismatch",
]
