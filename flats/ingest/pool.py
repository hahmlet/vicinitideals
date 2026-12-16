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
- **A machine that stays short of memory sets one piece of work aside**
  (FOLLOWUPS 277, Steph 2026-12-16). Lots outgrow their estimates, so work
  already running can eat into the reserve. A short dip is let be
  (:class:`MemoryWatch`); past that, one worker on the machine is stopped:
  an idle one, or the one whose loss costs least and frees enough. Its
  finished lots are kept, the lot it was on runs again as a chunk of its own
  and is never set aside twice, and the machine's last running chunk is
  never stopped. No new worker starts there until the memory is back.

The scheduling here knows nothing of Ray: it talks to a backend
(:class:`RayBackend` for the real pool, a fake in the tests) through five
calls -- ``grow``, ``submit``, ``events``, ``kill``, ``close`` -- and two it
may leave out, ``meter`` and ``so_far``.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import socket
import sys
import tempfile
import time
import traceback
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Protocol

from flats.ingest import batch as batch_mod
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

#: A machine may stay under :data:`MACHINE_RESERVE_GB` free this long, in
#: seconds, before a piece of its work is set aside: a burst passes.
LOW_SECONDS = 30.0

#: Under this much free, in GB, it does not wait (:func:`floor_gb`) ...
LOW_FLOOR_GB = 1.0

#: ... nor within this much, in GB, of the share of its memory at which Ray
#: kills a worker of its own choosing.
RAY_KILL_SHARE = 0.05
RAY_KILL_MARGIN_GB = 0.3

#: After a worker is stopped its machine is given this long, in seconds, to
#: show the memory back before another is.
SETTLE_SECONDS = 10.0

#: A worker asked for its finished lots that has not answered in this long, in
#: seconds, no longer stands in the way of asking another.
ASIDE_SECONDS = 30.0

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
        "memory_gb": _total_gb(),
    }


def _total_gb() -> float | None:
    """This machine's memory, in GB, or None where it cannot be read."""
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) / 2**20
    except (OSError, ValueError, IndexError):
        pass
    return None


def stamp_mismatch(ours: Mapping[str, Any], theirs: Mapping[str, Any]) -> list[str]:
    """The stamp keys on which a slot differs from the driver (empty: same)."""
    return [k for k in STAMP_KEYS if ours.get(k) != theirs.get(k)]


def records_digest(done: Sequence[tuple[int, Sequence[Mapping[str, Any]], Mapping[str, Any]]]) -> str:
    """A chunk's answers as a hash, timings left out, for the tail cross-check."""
    rows = sorted((index, [batch_mod._canon(dict(r)) for r in records]) for index, records, _ in done)
    text = json.dumps(rows, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)
    return hashlib.sha256(text.encode("ascii")).hexdigest()


# --- a machine short of memory ----------------------------------------------------


def floor_gb(total_gb: float | None) -> float:
    """The free memory under which a machine does not wait out a dip: clear
    of where Ray kills, whatever the machine's size."""
    return max(LOW_FLOOR_GB, RAY_KILL_SHARE * (total_gb or 0.0) + RAY_KILL_MARGIN_GB)


@dataclass
class MemoryWatch:
    """When one machine has been short of memory too long.

    Fed each reading of its free memory by :meth:`see`. It holds no workers
    and knows nothing of the pool, so a recorded scan can be played through
    it (``scripts/pool/replay_memory.py``)."""

    total_gb: float | None = None
    reserve_gb: float = MACHINE_RESERVE_GB
    patience: float = LOW_SECONDS
    settle: float = SETTLE_SECONDS
    free_gb: float | None = None
    #: When the dip it is in began; None while the reserve is whole.
    since: float | None = None
    quiet_until: float = float("-inf")
    lowest_gb: float | None = None

    @property
    def low(self) -> bool:
        return self.free_gb is not None and self.free_gb < self.reserve_gb

    def see(self, free_gb: float, now: float) -> bool:
        """Take a reading; True when a piece of work should be set aside now."""
        self.free_gb = free_gb
        self.lowest_gb = free_gb if self.lowest_gb is None else min(self.lowest_gb, free_gb)
        if not self.low:
            self.since = None
            return False
        if self.since is None:
            self.since = now
        if now < self.quiet_until:
            return False
        return free_gb < floor_gb(self.total_gb) or now - self.since >= self.patience

    def acted(self, now: float) -> None:
        """A worker was stopped: the dip is timed afresh once that shows."""
        self.quiet_until = now + self.settle
        self.since = now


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
    #: What its worker holds of its own, in GB, when it last said (0 until it has).
    rss: float = 0.0
    #: The lots of its chunk it had finished when it last said.
    finished: int = 0
    #: Asked what it holds; the answer has not come back yet.
    metering: bool = False
    #: How long it had been on its current lot when it last said, in seconds.
    lot_seconds: float = 0.0
    #: Another chunk ran on its machine during any part of its chunk.
    shared: bool = False


@dataclass
class Event:
    """Something a slot reported.

    ``kind`` is one of:

    - ``ready``: set up; ``stamp`` and ``free_gb`` filled in.
    - ``done``: finished its chunk; ``done`` holds ``(index, records,
      timing)`` per lot and ``free_gb`` its machine's free memory after.
    - ``died``: its worker died on a machine that is still there (``text``
      says why where it is known: killed for memory).
    - ``lost``: its machine left the pool (switched off, asleep, cable out).
    - ``failed``: setting it up raised; ``text`` says why.
    - ``error``: screening a lot raised; ``text`` says why.
    - ``memory``: the answer to :meth:`Backend.meter`; ``free_gb``, ``rss``
      (what the worker holds of its own), ``chunk_n`` and ``finished`` (how
      many lots of that chunk it has done) filled in where it could read them.
    - ``so_far``: the answer to :meth:`Backend.so_far`; ``chunk_n`` and that
      chunk's finished lots in ``done``.
    """

    kind: str
    slot: Slot
    stamp: Mapping[str, Any] | None = None
    done: list[tuple[int, list[dict[str, Any]], dict[str, Any]]] = field(default_factory=list)
    free_gb: float | None = None
    text: str = ""
    rss: float | None = None
    chunk_n: int | None = None
    finished: int = 0
    lot_seconds: float = 0.0


class Backend(Protocol):
    def grow(self, refused: set[str]) -> list[Slot]:
        """Start slots on every machine with room the pool does not use yet
        (none on a ``refused`` node); they report ``ready`` or ``failed``."""

    def submit(self, slot: Slot, chunk: Chunk) -> None: ...

    def meter(self, slot: Slot) -> None:
        """Ask a ready slot what it holds now; it answers with a ``memory``
        event, busy or idle. A backend without this method is never asked, and
        a running chunk is then weighed as holding nothing (the cautious side)."""

    def so_far(self, slot: Slot) -> None:
        """Ask a busy slot for the lots of its chunk it has finished; it
        answers with a ``so_far`` event while it works on. A backend without
        this method never has work set aside for memory."""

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
    #: Chunks stopped because their machine stayed short of memory, the finished
    #: lots kept from them, and idle workers closed for the same reason.
    set_aside: int = 0
    set_aside_kept: int = 0
    idle_closed: int = 0
    #: machine -> the least memory it reported free, in GB.
    lowest_free: dict[str, float] = field(default_factory=dict)

    def meta(self) -> dict[str, Any]:
        return {
            "lots_by_machine": dict(sorted(self.machines.items())),
            "refused": self.refused,
            "chunks_lost_with_a_machine": self.lost,
            "worker_deaths": self.died,
            "tail_copies": self.tail_copies,
            "tail_copies_cross_checked": self.cross_checked,
            "tail_copy_mismatches": self.mismatches,
            "chunks_set_aside_for_memory": self.set_aside,
            "lots_kept_from_them": self.set_aside_kept,
            "idle_workers_closed_for_memory": self.idle_closed,
            "lowest_free_gb": {m: round(gb, 2) for m, gb in sorted(self.lowest_free.items())},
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
    idle_limit: float | None = 3600.0,
    book_every: float = BOOK_SAVE_SECONDS,
    meter_every: float = METER_SECONDS,
) -> PoolReport:
    """Screen ``chunks`` on the pool ``backend`` offers, keeping each chunk
    with ``keep`` as :func:`batch.screen_rows` does on one machine.

    ``ours`` is the driver's :func:`stamp`. ``idle_limit`` stops the run with
    an error when chunks wait and no slot has been ready for that long (the
    pool emptied out); the finished chunks are kept either way.
    """
    numbers = iter(numbers)
    report = PoolReport()
    waiting: list[Chunk] = list(chunks)
    slots: dict[str, Slot] = {}
    free: dict[str, float | None] = {}
    #: The most memory each machine of the pool has reported free.
    most_free: dict[str, float] = {}
    refused_nodes: set[str] = set()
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
    #: What was set aside for memory, one line each.
    memory_log = Path(where) / "pool_memory.jsonl"
    watches: dict[str, MemoryWatch] = {}
    #: Machines whose latest reading calls for a piece of work to be set aside.
    short: set[str] = set()
    #: Machines that had a worker stopped and have not shown the memory back.
    resting: set[str] = set()
    #: machine -> the slot asked for its finished lots, and when.
    asked: dict[str, tuple[Slot, float]] = {}
    #: Lots set aside once: not a second time.
    spared: set[int] = set()
    so_far = getattr(backend, "so_far", None)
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
        slot.chunk, slot.copy, slot.finished = None, False, 0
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
        # A machine short of memory gets no new worker, unless it has none left
        # to say that the memory is back.
        resting.intersection_update(s.node for s in slots.values())
        for slot in backend.grow(refused_nodes | resting):
            slots[slot.key] = slot

    def keep_done(n: int, need: float, slot: Slot, done: list[Any], digest: str) -> None:
        kept[n] = digest
        for _, _, timing in done:
            timing["machine"] = slot.machine
        keep(n, need, done)
        note_part(n, slot, done)
        if book is not None:
            book.record(timing for _, _, timing in done)
            book_saved[1] = True
            save_book()
        report.machines[slot.machine] = report.machines.get(slot.machine, 0) + len(done)

    def current_lot(slot: Slot) -> int | None:
        """The lot a busy slot is on (its last one when it has said it is done)."""
        items = slot.chunk.items if slot.chunk is not None else []
        return items[min(slot.finished, len(items) - 1)][0] if items else None

    def stop(slot: Slot, **what: Any) -> None:
        """Stop a worker to give its machine its memory back."""
        watch = watches[slot.node]
        with open(memory_log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"at": round(time.time(), 1), "machine": slot.machine,
                                 "free_gb": round(watch.free_gb or 0.0, 2), "held_gb": round(slot.rss, 2),
                                 **what}) + "\n")
        slots.pop(slot.key, None)
        backend.kill(slot)
        resting.add(slot.node)
        watch.acted(clock())

    def relieve(node: str) -> None:
        """Free memory on a machine that has been short of it too long: close
        its idle workers, and where that is not enough ask a busy one for its
        finished lots, to stop it when they come (``so_far``)."""
        if node in asked and clock() - asked[node][1] < ASIDE_SECONDS:
            return
        here = [s for s in slots.values() if s.node == node]
        busy = [s for s in here if s.chunk is not None]
        missing = MACHINE_RESERVE_GB - (watches[node].free_gb or 0.0)
        for s in here if busy else []:
            if s.ready and s.chunk is None:
                report.idle_closed += 1
                missing -= s.rss
                stop(s, idle=True)
        if missing <= 0:
            return
        if len(busy) < 2:
            return  # the last one running has the machine to itself: let it
        may = [s for s in busy if not (s.chunk.solo or lone(s.chunk) or current_lot(s) in spared)]
        if not may:
            return
        # A copy of a chunk running elsewhere loses nothing.
        lost = {s.key: 0.0 if len(running.get(s.chunk.n, [])) > 1 else s.lot_seconds for s in may}
        enough = [s for s in may if s.rss >= missing]
        pick = min(enough, key=lambda s: (lost[s.key], -s.rss)) if enough else max(may, key=lambda s: s.rss)
        asked[node] = (pick, clock())
        so_far(pick)

    def set_aside(slot: Slot, done: list[Any]) -> None:
        """Stop a busy slot, keep the lots it has finished and put the rest
        back in the queue: the lot it was on as a chunk of its own, weighed at
        no less than its worker held."""
        held = slot.rss
        chunk = release(slot)
        have = {i for i, _, _ in done}
        rest = [i for i, _ in chunk.items if i not in have]
        elsewhere = chunk.n in kept or others_running(chunk.n)
        report.set_aside += 1
        stop(slot, chunk=chunk.n, lot=str(rows[rest[0]].get("TLID")), kept=0 if elsewhere else len(done),
             lot_seconds=round(slot.lot_seconds, 1))
        log(f"pool: {slot.machine} stayed short of memory ({watches[slot.node].free_gb:.1f} GB free); chunk "
            f"{chunk.n} set aside at {lot_name(rest[0])}, {len(done)} of its {len(chunk.items)} lots finished")
        if elsewhere:
            return
        if done:
            report.set_aside_kept += len(done)
            keep_done(next(numbers), chunk.need, slot, done, records_digest(done))
        spared.add(rest[0])
        if rest[1:]:
            requeue(chunk_of(next(numbers), rest[1:]))
        again = chunk_of(next(numbers), rest[:1])
        need = max(again.need, held)
        requeue(replace(again, need=need, needs=[need]))

    def on_event(ev: Event) -> None:
        slot = ev.slot
        if slot.key not in slots:
            return  # killed already (a refused machine, a late copy)
        if ev.free_gb is not None:
            free[slot.node] = ev.free_gb
            most_free[slot.node] = max(most_free.get(slot.node, 0.0), ev.free_gb)
            watch = watches.setdefault(slot.node, MemoryWatch())
            if ev.stamp is not None:
                watch.total_gb = ev.stamp.get("memory_gb")
            if watch.see(ev.free_gb, clock()):
                short.add(slot.node)
            else:
                short.discard(slot.node)
            if ev.free_gb >= MACHINE_RESERVE_GB + batch_mod.NEED_BASE_GB:
                resting.discard(slot.node)  # room for a new worker's own baseline
            report.lowest_free[slot.machine] = min(report.lowest_free.get(slot.machine, ev.free_gb), ev.free_gb)
        if ev.kind == "so_far":
            if asked.get(slot.node, (None, 0.0))[0] is slot:
                del asked[slot.node]
            if slot.chunk is None or ev.chunk_n != slot.chunk.n or len(ev.done) >= len(slot.chunk.items):
                return  # finished meanwhile: its own answer is on the way or in
            if watches[slot.node].low and sum(1 for s in slots.values() if s.node == slot.node and s.chunk) > 1:
                set_aside(slot, ev.done)
            return
        if ev.kind == "memory":
            slot.metering = False
            if ev.rss is not None:
                slot.rss = ev.rss
            if slot.chunk is not None and ev.chunk_n == slot.chunk.n:
                slot.finished = max(slot.finished, ev.finished)
                slot.lot_seconds = ev.lot_seconds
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
            slot.ready = True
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
            keep_done(chunk.n, chunk.need, slot, ev.done, digest)
            if copy:
                log(f"pool: the tail copy of chunk {chunk.n} on {slot.machine} finished first")
            return
        if ev.kind in ("died", "lost"):
            shared = slot.shared
            chunk = release(slot)
            del slots[slot.key]
            if ev.kind == "lost":
                report.lost += 1
                most_free.pop(slot.node, None)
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

    def offered(node: str, busy: Sequence[Chunk]) -> list[int]:
        """The waiting chunks a slot on ``node`` may start, as positions in
        ``waiting``. A lot that died goes to the machine with the most room,
        and one that needs a machine to itself empties that machine first."""
        roomiest = max(most_free, key=lambda m: (most_free[m], m)) if most_free else node
        if node == roomiest:
            first = next((k for k, c in enumerate(waiting) if lone(c)), None)
            if first is not None:
                return [] if busy else [first]
        if any(lone(c) for c in busy):
            return []
        return [k for k, c in enumerate(waiting) if node == roomiest or not (c.solo or lone(c))]

    def dispatch() -> None:
        while waiting:
            idle = [s for s in slots.values() if s.ready and s.chunk is None]
            if not idle:
                return
            started = False
            for s in sorted(idle, key=lambda x: x.rss):
                # A running chunk is weighed by what its unfinished lots may still
                # reach less what its worker already holds: the machine's free
                # memory has that taken off already (FOLLOWUPS 265). The idle
                # slot's own holding counts toward the chunk it takes.
                here = [x for x in slots.values() if x.node == s.node and x.chunk is not None]
                busy = [replace(x.chunk.left(x.finished), rss=x.rss) for x in here]
                # A slot still setting up has yet to take its own baseline.
                setting_up = sum(1 for x in slots.values() if x.node == s.node and not x.ready)
                reserve = batch_mod.reserve_for(busy) + MACHINE_RESERVE_GB + setting_up * batch_mod.NEED_BASE_GB
                offer = offered(s.node, [x.chunk for x in here])
                k = choose([waiting[i] for i in offer], busy, free_gb=free.get(s.node), idle_gb=s.rss,
                           reserve_gb=reserve)
                if k is None:
                    continue
                chunk = waiting.pop(offer[k])
                s.chunk, s.started, s.copy, s.finished, s.lot_seconds = chunk, clock(), False, 0, 0.0
                s.shared = bool(here)
                for x in here:
                    x.shared = True
                running.setdefault(chunk.n, []).append(s)
                backend.submit(s, chunk)
                started = True
                break
            if not started:
                return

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
            others = [x for x in idle if x.node != s.node and x.chunk is None and x.node not in alone
                      and not (x.node in watches and watches[x.node].low)]
            if not others:
                continue
            target = others[0]
            idle.remove(target)
            chunk = s.chunk
            copied.add(chunk.n)
            target.chunk, target.started, target.copy, target.lot_seconds = chunk, now, True, 0.0
            here = [x for x in slots.values() if x.node == target.node and x.chunk is not None and x is not target]
            target.shared = bool(here)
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
        meter = getattr(backend, "meter", None)
        while waiting or running:
            if meter is not None and clock() - last_meter >= meter_every:
                for s in list(slots.values()):
                    if s.ready and not s.metering:
                        s.metering = True
                        meter(s)
                last_meter = clock()
            dispatch()
            tail()
            for ev in backend.events(poll):
                on_event(ev)
            if so_far is not None:
                for node in sorted(short):
                    relieve(node)
                short.clear()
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


def held_gb(pid: int | str = "self") -> float:
    """What a process holds of its own, in GB: its resident set less the pages
    it shares (libraries, Ray's object store). 0 where it cannot be read, which
    weighs its chunk as still to come, the cautious side."""
    rss = batch_mod._rss_mb(pid)
    if rss is None:
        return 0.0
    return max(0.0, (rss - batch_mod._shared_mb(pid)) / 1024)


class _Screener:
    """A slot's worker, as a Ray actor (decorated in :class:`RayBackend`)."""

    def __init__(self, init: str, initargs: tuple[Any, ...], shipped: Mapping[int, tuple[str, bytes, str]],
                 inputs: Mapping[str, str | None], screen: str = "flats.ingest.batch:screen_one") -> None:
        self._setup_error: str | None = None
        self._screen_one = _import(screen)
        self._stamp: dict[str, Any] = {}
        try:
            args = list(initargs)
            here = Path(tempfile.mkdtemp(prefix="flats-pool-"))
            shipped_ok = {}
            for position, (name, data, digest) in shipped.items():
                path = here / name
                path.write_bytes(data)
                shipped_ok[name] = hashlib.sha256(data).hexdigest() == digest
                args[position] = path
            batch_mod._volunteer()
            _import(init)(*args)
            self._stamp = stamp({k: Path(v) if v is not None else None for k, v in inputs.items()})
            if not all(shipped_ok.values()):
                self._stamp["inputs"] = {"shipped": shipped_ok}
        except BaseException:
            self._setup_error = traceback.format_exc()

    _chunk: int | None = None
    _finished: int = 0
    _done: Sequence[Any] = ()
    _lot_started: float | None = None

    def hello(self) -> tuple[str | None, dict[str, Any], float | None, str]:
        import ray

        return self._setup_error, self._stamp, batch_mod.available_gb(), ray.get_runtime_context().get_node_id()

    def screen(self, n: int, items: list[tuple[int, Mapping[str, Any]]]) -> tuple[list[Any], float | None, float]:
        done: list[Any] = []
        self._done, self._finished, self._chunk = done, 0, n
        for i, row in items:
            self._lot_started = time.monotonic()
            done.append((i, *self._screen_one(i, row)))
            self._finished += 1
        self._lot_started = None
        return done, batch_mod.available_gb(), held_gb()

    def so_far(self) -> tuple[int | None, list[Any]]:
        """The lots of its chunk this worker has finished, beside a running
        ``screen`` as :meth:`meter` is."""
        return self._chunk, list(self._done)

    def meter(self) -> tuple[float | None, float, int | None, int, float]:
        """What this worker holds, what its machine has free, how far its
        chunk has got and how long it has been on its lot -- answered beside a running ``screen`` (its own
        concurrency group), so the driver need not wait for the chunk."""
        since = self._lot_started
        on_lot = time.monotonic() - since if since is not None else 0.0
        return batch_mod.available_gb(), held_gb(), self._chunk, self._finished, on_lot


class RayBackend:
    """Slots as Ray actors, one CPU each, pinned to their machine.

    ``address`` is passed to ``ray.init`` (``auto`` when this machine is a
    node of the pool). ``shipped`` names positions of ``initargs`` that are
    files made for this run (the fire roads), sent to every slot with the
    work rather than mirrored ahead of it. ``slots_per_node`` caps the slots
    on a machine by hostname; otherwise a machine offers the CPUs it joined
    the pool with (``ray start --num-cpus``: the low setting or the spike).
    """

    def __init__(self, address: str, init: str, initargs: tuple[Any, ...], inputs: Mapping[str, Path | None], *,
                 shipped: Sequence[int] = (), slots_per_node: Mapping[str, int] | None = None,
                 max_slots: int | None = None, screen: str = "flats.ingest.batch:screen_one",
                 ray_init: Mapping[str, Any] | None = None) -> None:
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
        self._handles: dict[str, Any] = {}
        #: object ref -> (slot key, "hello" | "screen")
        self._pending: dict[Any, tuple[str, str]] = {}
        self._slots: dict[str, Slot] = {}
        self._count = 0
        self._shipped_ref = ray.put(self._shipped)

    def _alive_nodes(self) -> dict[str, Mapping[str, Any]]:
        return {n["NodeID"]: n for n in self._ray.nodes() if n.get("Alive")}

    def grow(self, refused: set[str]) -> list[Slot]:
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
            room = min(cpus, self._caps.get(host, cpus)) - used.get(node, 0)
            for _ in range(max(0, room)):
                if self._max is not None and len(self._slots) >= self._max:
                    return started
                self._count += 1
                key = f"{host}#{self._count}"
                handle = self._actor.options(
                    scheduling_strategy=NodeAffinitySchedulingStrategy(node, soft=False),
                    name=None,
                ).remote(self._init, self._initargs, self._shipped_ref, self._inputs, self._screen)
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

    def so_far(self, slot: Slot) -> None:
        handle = self._handles.get(slot.key)
        if handle is not None:
            self._pending[handle.so_far.options(concurrency_group="meter").remote()] = (slot.key, "so_far")

    def _gone(self, slot: Slot, exc: BaseException) -> str:
        text = str(exc).lower()
        # Killed for memory, the text names the node it was on, whose state it
        # does not tell: only asking does.
        if isinstance(exc, self._ray.exceptions.OutOfMemoryError):
            text = ""
        if "node" in text and ("died" in text or "dead" in text or "failed" in text):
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
                if what == "so_far":
                    continue  # the driver asks again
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
                error, theirs, free_gb, node = value
                slot.node = node or slot.node
                if error:
                    out.append(Event("failed", slot, text=error))
                    self.kill(slot)
                else:
                    out.append(Event("ready", slot, stamp=theirs, free_gb=free_gb))
            elif what == "meter":
                free_gb, rss, chunk_n, finished, on_lot = value
                out.append(Event("memory", slot, free_gb=free_gb, rss=rss, chunk_n=chunk_n, finished=finished,
                                 lot_seconds=on_lot))
            elif what == "so_far":
                chunk_n, done = value
                out.append(Event("so_far", slot, chunk_n=chunk_n, done=done))
            else:
                done, free_gb, rss = value
                out.append(Event("done", slot, done=done, free_gb=free_gb, rss=rss))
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
    "MemoryWatch",
    "PoolReport",
    "RayBackend",
    "Slot",
    "describe",
    "floor_gb",
    "records_digest",
    "run_pool",
    "stamp",
    "stamp_mismatch",
]
