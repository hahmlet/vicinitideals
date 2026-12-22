"""The shipped corpus, parsed once per test run instead of once per test (FOLLOWUPS 321).

The suites ask the same questions of the same unchanging files thousands of times:
what a jurisdiction's YAML parses to (1.5 s), whether a stored document was altered
(7 s), what footnotes a document prints (a minute for the whole store). Measured
2026-12-21, repeats were three quarters of the FLATS suite's processor time.

What keeps an answer honest:

* **It is looked up by its input, never by time.** A rule file, a YAML text and a
  document are keyed by their full content; a whole tree (the store, the traced areas) by the
  name, size and modification stamps of every file in it, read again on every call. A
  test that edits the corpus is asked about the corpus as it now stands.
* **Shipped files only.** A test's own tree under ``tmp_path`` runs the real code every
  time, and so does everything while a test has replaced a piece of the loader or the store.
* **Nobody shares a changeable object.** Each caller gets its own copy, except of a
  census, which is frozen all the way down.
* **A ledger's own walk is one batch.** :func:`install_batches` runs the whole-corpus
  ledgers inside :func:`flats.provenance.store.frozen`, as their commands do, so one call
  opens each document once. Nothing is kept from that call to the next.
* **It lives in pytest and nowhere else.** Nothing under ``flats/`` imports this, so no
  ledger, command or review screen can read a remembered answer (docs/TESTING.md, rule 2).

xdist workers share answers through one private folder made by the controlling process
and removed with it; a plain run keeps them in memory.
"""

from __future__ import annotations

import functools
import hashlib
import importlib
import os
import pickle
import shutil
import tempfile
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
import yaml

from flats.encode import footnotes
from flats.provenance import store as store_module
from flats.provenance.store import STORE_ROOT, ProvenanceStore, frozen
from flats.rules import loader

#: Names the run's shared folder to the xdist workers, which inherit the environment.
SHARED = "FLATS_TEST_MEMO_DIR"
#: A text shorter than this costs less to read again than to look up.
SMALL = 2048

#: The ledgers that walk the stored documents, and so ask for each many times in one call.
BATCHES = {
    "flats.encode.applied": ("applied",),
    "flats.encode.attribution": ("check",),
    "flats.encode.crossrefs": ("dangling", "stale_rulings", "survey"),
    "flats.encode.definitions": ("coverage",),
    "flats.encode.missed": ("audit",),
    "flats.encode.readiness": ("readiness_for",),
    "flats.encode.reread": ("work_list",),
    "flats.encode.routing": ("survey",),
    "flats.encode.stale": ("audit",),
    "flats.encode.tagging": ("tagged",),
    "flats.encode.triage": ("feed",),
    "flats.encode.uncited": ("survey",),
    "flats.encode.unheld": ("audit",),
    "flats.encode.waved": ("work_list",),
    "flats.encode.words": ("audit", "cards", "feed", "orders", "tally"),
    "flats.encode.worklist": ("cards", "counts", "feed", "ledger", "orders"),
    "flats.provenance.marks": ("misread",),
    "flats.provenance.sections": ("check",),
}
#: Whether the batch now open is one of ours: a test's own ``frozen()`` runs the real code.
_batching = False
#: ``frozen`` is one switch for the process: whoever holds this turns it, and a ledger
#: called meanwhile from another thread neither waits nor touches it.
_switch = threading.Lock()

_held: dict[str, bytes] = {}
_shared_objects: dict[str, object] = {}

_real_load_layer = loader.load_layer
_real_areas = loader.AREAS_ROOT
_real_tampered = ProvenanceStore.tampered
_real_store_load = ProvenanceStore.load
_real_store_read = ProvenanceStore._read
_real_safe_load = yaml.safe_load
_real_census = footnotes.census


def _key(kind: str, *parts: object) -> str:
    h = hashlib.sha256(kind.encode())
    for part in parts:
        raw = part if isinstance(part, bytes) else pickle.dumps(part, protocol=5)
        h.update(len(raw).to_bytes(8, "little"))
        h.update(raw)
    return h.hexdigest()


def _bytes_for(key: str, make: Callable[[], object]) -> bytes:
    got = _held.get(key)
    if got is not None:
        return got
    folder = os.environ.get(SHARED)
    file = Path(folder, key) if folder else None
    if file is not None:
        try:
            got = file.read_bytes()
        except OSError:
            got = None
    if got is None:
        got = pickle.dumps(make(), protocol=5)
        if file is not None:
            part = file.with_name(f"{key}.{os.getpid()}")
            try:
                part.write_bytes(got)
                os.replace(part, file)
            except OSError:
                pass  # another worker wrote it, or the folder is gone: this copy still serves
    _held[key] = got
    return got


def fresh(kind: str, parts: tuple[object, ...], make: Callable[[], Any]) -> Any:
    """``make()``, worked out once per run; every caller gets a copy of its own."""
    return pickle.loads(_bytes_for(_key(kind, *parts), make))


def shared(kind: str, parts: tuple[object, ...], make: Callable[[], Any]) -> Any:
    """The same for a result that is frozen all the way down: one object for the process."""
    key = _key(kind, *parts)
    if key not in _shared_objects:
        _shared_objects[key] = pickle.loads(_bytes_for(key, make))
        _held.pop(key, None)
    return _shared_objects[key]


def tree(*roots: Path) -> tuple[tuple[str, int, int, int], ...]:
    """Every file under ``roots`` with its size and change stamps, read off the disk now."""
    out: list[tuple[str, int, int, int]] = []
    todo = [str(root) for root in roots]
    while todo:
        try:
            entries = list(os.scandir(todo.pop()))
        except OSError:
            continue
        for entry in entries:
            if entry.is_dir():
                todo.append(entry.path)
            else:
                stat = entry.stat()
                out.append((entry.path, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns))
    return tuple(sorted(out))


def _load_layer(path: Path, root: Path, problems: list[str]) -> Any:
    if Path(root) != loader.CONFIG_ROOT or loader.AREAS_ROOT is not _real_areas:
        return _real_load_layer(path, root, problems)

    def make() -> tuple[object, list[str]]:
        found: list[str] = []
        return _real_load_layer(path, root, found), found

    # The areas are in the key because a layer that names a traced file opens it.
    layer, found = fresh("layer", (str(path), str(root), path.read_bytes(), tree(_real_areas)), make)
    problems.extend(found)
    return layer


def _tampered(self: ProvenanceStore) -> list[str]:
    if (
        self.root != STORE_ROOT
        or ProvenanceStore.load is not _real_store_load
        or ProvenanceStore._read is not _real_store_read
        or (store_module._FROZEN is not None and not _batching)
    ):
        return _real_tampered(self)
    return fresh("tampered", (tree(STORE_ROOT),), lambda: _real_tampered(self))


def _safe_load(stream: Any) -> Any:
    if not isinstance(stream, str) or len(stream) < SMALL:
        return _real_safe_load(stream)
    return fresh("yaml", (stream,), lambda: _real_safe_load(stream))


def _census(text: str, *, layer: str = "", doc: str = "", borrowed: Any = (), lent: Any = ()) -> Any:
    def make() -> object:
        return _real_census(text, layer=layer, doc=doc, borrowed=borrowed, lent=lent)

    if len(text) < SMALL:
        return make()
    return shared("census", (text, layer, doc, tuple(borrowed), tuple(lent)), make)


def install() -> None:
    """Remember parsed rule files, YAML texts and the store's integrity check.

    At import, because test modules read the corpus while they are collected.
    """
    loader.load_layer = _load_layer
    ProvenanceStore.tampered = _tampered  # type: ignore[method-assign]
    yaml.safe_load = _safe_load


def _batched(real: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(real)
    def run(*args: Any, **kwargs: Any) -> Any:
        global _batching
        if store_module._FROZEN is not None or not _switch.acquire(blocking=False):
            return real(*args, **kwargs)
        try:
            _batching = True
            with frozen():
                return real(*args, **kwargs)
        finally:
            _batching = False
            _switch.release()

    return run


def install_batches() -> None:
    """Run each whole-corpus ledger as one batch. Before anything imports them by name."""
    for module, names in BATCHES.items():
        ledger = importlib.import_module(module)
        for name in names:
            setattr(ledger, name, _batched(getattr(ledger, name)))


@contextmanager
def census_remembered() -> Iterator[None]:
    """Remember each document's footnote census: the body of a session fixture."""
    patch = pytest.MonkeyPatch()
    patch.setattr(footnotes, "census", _census)
    try:
        yield
    finally:
        patch.undo()


def open_shared(config: pytest.Config) -> None:
    """In the controlling process of an xdist run: make the workers' shared folder."""
    if hasattr(config, "workerinput") or os.environ.get(SHARED):
        return
    if not getattr(config.option, "numprocesses", None):
        return
    folder = tempfile.mkdtemp(prefix="flats-test-memo-")
    os.environ[SHARED] = folder

    def close() -> None:
        os.environ.pop(SHARED, None)
        shutil.rmtree(folder, ignore_errors=True)

    config.add_cleanup(close)
