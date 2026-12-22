"""One loaded copy of a run's inputs on each machine of the pool, its workers forked from it (FOLLOWUPS 320).

A pool slot sets itself up by loading the rules, the corridor maps and the
street networks: some 0.65 GB, the same in every slot. Where sharing is on
(:class:`flats.ingest.pool.RayBackend` with ``own``), the first slot on a
machine starts a **nest** instead: a process outside Ray that loads all of it
once and forks a worker for each slot that asks. A worker is born with the
nest's pages and pays only for those it writes to, about 0.2 GB.

What keeps the answers and the bookkeeping as they were:

- **Nothing open is shared.** A file opened before a fork has one read
  position in every worker, so two reading elevations at once would read each
  other's place. What opens files (``own``: the elevation models) is run by
  each worker after its fork, and a nest that finds a file open when it has
  loaded refuses to serve.
- **The nest is stamped too.** It works out the same stamp as a slot (code,
  packages, inputs) from what it loaded; the slot works out its own; unless
  the two agree the slot is refused like a machine with other code.
- **A nest serves one run.** Its folder is named by the run's token.
- **A worker lives as long as its slot.** The slot's Ray actor holds a socket
  to it. When Ray kills the actor for memory, a thread in the worker sees the
  socket close and ends the worker at once, whatever lot it is on; when the
  worker dies the actor ends itself, and the pool counts one death.
- **A lot's peak is on the same footing.** A forked worker's resident set
  counts the pages it was born with, so its peaks compare with the standing
  lot times.

A nest with no worker left for :data:`LINGER_SECONDS` ends and removes its
folder.
"""

from __future__ import annotations

import gc
import importlib
import os
import pickle
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

#: How long a nest waits for a first or next worker when it has none, in seconds.
LINGER_SECONDS = 120.0

#: How long a slot waits for its machine's nest to load, in seconds.
LOAD_SECONDS = 900.0


class NestFailed(RuntimeError):
    """The nest could not be set up, or its worker could not."""


def _import(path: str) -> Callable[..., Any]:
    module, _, name = path.partition(":")
    return getattr(importlib.import_module(module), name)


def folder(token: str) -> Path:
    return Path(tempfile.gettempdir()) / f"flats-nest-{token}"


def open_files(aside: Path) -> list[str]:
    """The regular files this process holds open, but for the interpreter's own
    and those in ``aside``."""
    skip = os.path.realpath(sys.executable)
    out = []
    for fd in os.listdir("/proc/self/fd"):
        try:
            path = os.readlink(f"/proc/self/fd/{fd}")
        except OSError:
            continue
        if int(fd) > 2 and path.startswith("/") and not path.startswith("/dev/") and path != skip \
                and Path(path).parent != aside.resolve():
            out.append(path)
    return out


# --- the slot's side ---------------------------------------------------------------


def join(token: str, spec: Mapping[str, Any], shipped: Mapping[int, tuple[str, bytes, str]]) -> tuple[Any, dict[str, Any]]:
    """A worker of this machine's nest, starting the nest if there is none:
    the connection to it, and what it said when ready (``pid``, ``stamp``)."""
    from multiprocessing.connection import Client

    home = folder(token)
    home.mkdir(mode=0o700, exist_ok=True)
    deadline = time.monotonic() + LOAD_SECONDS
    while True:
        try:
            conn = Client(str(home / "sock"), "AF_UNIX")
            kind, said = conn.recv()
        except (OSError, EOFError):  # no nest yet, or it ended as we came
            if time.monotonic() > deadline:
                raise NestFailed(f"no nest on this machine after {LOAD_SECONDS:,.0f}s") from None
            try:
                _start(home, spec, shipped)
            except FileNotFoundError:  # a nest that ended took its folder away meanwhile
                pass
            time.sleep(0.2)
            continue
        if kind != "ready":
            raise NestFailed(said)
        return conn, said


def _start(home: Path, spec: Mapping[str, Any], shipped: Mapping[int, tuple[str, bytes, str]]) -> None:
    """Start the nest unless one runs: the nest holds ``lock`` while it lives."""
    import fcntl

    home.mkdir(mode=0o700, exist_ok=True)
    failed = home / "failed"
    if failed.exists():
        raise NestFailed(failed.read_text(encoding="utf-8"))
    lock = os.open(home / "lock", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return  # one runs, or is being started
        args = list(spec["initargs"])
        for position, (name, data, _digest) in shipped.items():
            (home / name).write_bytes(data)
            args[position] = home / name
        (home / "spec").write_bytes(pickle.dumps({**spec, "initargs": tuple(args),
                                                  "shipped": {k: (n, d) for k, (n, _, d) in shipped.items()}}))
        # Handed the lock, and away from Ray, which ends a worker's own children with it.
        subprocess.Popen([sys.executable, "-m", "flats.ingest.nest", str(home), str(lock), str(LINGER_SECONDS)],
                         pass_fds=(lock,), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL).wait()
    finally:
        os.close(lock)


# --- the nest ----------------------------------------------------------------------


def _load(home: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load what the workers share; the spec and the nest's stamp."""
    import hashlib

    from flats.ingest import pool

    spec = pickle.loads((home / "spec").read_bytes())
    _import(spec["screen"])
    _import(spec["init"])(*spec["initargs"])
    stamp = pool.stamp({k: Path(v) if v is not None else None for k, v in spec["inputs"].items()})
    for name, digest in spec["shipped"].values():
        if hashlib.sha256((home / name).read_bytes()).hexdigest() != digest:
            stamp["inputs"] = {"shipped": {name: False}}
    if held := open_files(home):
        raise NestFailed(f"files are open before the fork, which its workers would share: {held[:5]}")
    return spec, stamp


def serve(home: Path, lock: int, linger: float = LINGER_SECONDS) -> None:
    """Load, then fork a worker for each slot that connects, until none is
    left. ``lock`` is held as long as this process, and no worker, lives."""
    from multiprocessing.connection import Listener

    try:
        spec, stamp = _load(home)
    except BaseException:
        (home / "failed").write_text(traceback.format_exc(), encoding="utf-8")
        time.sleep(linger)  # for every slot to read
        _clear(home)
        return
    # What is loaded stays out of the collector's walks, whose marks would copy its pages.
    gc.collect()
    gc.freeze()
    (home / "sock").unlink(missing_ok=True)
    listener = Listener(str(home / "sock"), "AF_UNIX", backlog=64)
    sock = listener._listener._socket  # type: ignore[attr-defined]
    workers: set[int] = set()
    last = time.monotonic()
    while workers or time.monotonic() - last < linger:
        for pid in list(workers):
            if os.waitpid(pid, os.WNOHANG)[0]:
                workers.discard(pid)
                last = time.monotonic()
        if not select.select([sock], [], [], 1.0)[0]:
            continue
        try:
            conn = listener.accept()
        except OSError:
            continue
        pid = os.fork()
        if not pid:
            try:
                sock.close()
                os.close(lock)
                _worker(conn, spec, stamp)
            finally:
                os._exit(0)
        conn.close()
        workers.add(pid)
    _clear(home)


def _clear(home: Path) -> None:
    """Take the folder away: by name first, so that a slot that comes now
    makes a new one rather than writing into this one."""
    gone = home.with_name(f"{home.name}.{os.getpid()}")
    home.rename(gone)
    shutil.rmtree(gone, ignore_errors=True)


def _worker(conn: Any, spec: Mapping[str, Any], stamp: Mapping[str, Any]) -> None:
    """A slot's worker, just forked: open what it must have of its own, then
    screen the chunks it is sent, handing back each lot as it finishes."""
    from flats.ingest import batch

    batch._volunteer()
    threading.Thread(target=_end_with, args=(conn.fileno(),), daemon=True).start()
    try:
        if spec["own"] is not None:
            _import(spec["own"])(*spec["initargs"])
        screen = _import(spec["screen"])
    except BaseException:
        conn.send(("failed", traceback.format_exc()))
        return
    conn.send(("ready", {"pid": os.getpid(), "stamp": dict(stamp)}))
    while True:
        try:
            items = conn.recv()
        except (EOFError, OSError):
            return
        for i, row in items:
            try:
                answer = ("lot", (i, *screen(i, row)))
            except BaseException:
                answer = ("error", traceback.format_exc())
            conn.send(answer)
            if answer[0] == "error":
                break


def _end_with(fd: int) -> None:
    """End this process when the other end of ``fd`` closes, mid-lot or not."""
    poll = select.poll()
    poll.register(fd, 0)
    while not any(event & (select.POLLHUP | select.POLLERR | select.POLLNVAL) for _, event in poll.poll()):
        pass
    os._exit(0)


def main(argv: list[str]) -> None:
    if os.fork():  # the slot waits for this process only
        os._exit(0)
    os.setsid()
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    serve(Path(argv[0]), int(argv[1]), float(argv[2]))


if __name__ == "__main__":
    main(sys.argv[1:])
