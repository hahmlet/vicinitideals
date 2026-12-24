"""Maps read once and kept on disk, so a run does not read them again (FOLLOWUPS 509).

Every trial and scan began by reading the same whole-county maps -- streets,
curbs, class maps, sewer mains -- about three minutes however short its list.
:func:`keep` holds what such a reader made in a folder, and the next run takes
it from there.

**A kept answer is used only where nothing it rests on has moved.** Its name is
a digest of :

* the CONTENT of every file the reader opens (never its date), a file that is
  not there counting as such;
* the source of the reader's module and of every ``flats`` module that one
  imports, directly or not, inside functions too;
* Python and the packages that parse, shape and store the maps;
* the reader's arguments.

Paths are not in it, so a copy of the folder serves another machine and another
checkout. The whole key is written in the file and compared when it is read,
and the file carries its own digest: one cut short, altered or renamed is not
used. **In any doubt the maps are read afresh**: a source file changed since
this process began (the code running is then not the code on disk), an input
that moved while it was read, a shape that does not come back exactly as it
went in, anything that cannot be stored.

What a reader opens is stated where it calls :func:`keep`; ``test_kept`` holds
each to it by watching the files opened.

Off unless :data:`ENV` names a folder (:func:`using`; the bridge command sets
it), and off under FLATS_TRACE, which has to see the readers run. Several runs
may share the folder: a file is written under a name of its own and then
renamed. Past :data:`LIMIT_GB` the files longest unused go.
"""

from __future__ import annotations

import ast
import dataclasses
import hashlib
import importlib.metadata
import io
import json
import os
import pickle
import sys
import tempfile
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, TypeVar

T = TypeVar("T")

#: The folder the maps are kept in; unset or empty keeps none.
ENV = "FLATS_KEPT_MAPS"

#: The most the folder holds, in GB (this variable, or 3).
LIMIT_ENV = "FLATS_KEPT_MAPS_GB"
LIMIT_GB = 3.0

#: Raised when the shape of a kept file changes.
FORMAT = 1

_SUFFIX = ".kept"
_MAGIC = b"flats kept map\n"
#: A half-written file older than this is a dead run's.
_STALE_S = 86_400.0
_PACKAGE = Path(__file__).resolve().parent
#: The packages a kept map's making or storing rests on.
_PACKAGES = ("numpy", "pandas", "pyarrow", "pydantic", "pydantic-core", "pyyaml", "shapely")


def _started_ns() -> int:
    """When this process began: a source file newer than that may not be the
    code that is running. Off Linux, when this module was read."""
    now = time.time_ns()
    try:
        ticks = int(Path("/proc/self/stat").read_text(encoding="ascii").rsplit(")", 1)[1].split()[19])
        age = time.clock_gettime_ns(time.CLOCK_BOOTTIME) - ticks * 1_000_000_000 // os.sysconf("SC_CLK_TCK")
    except (OSError, AttributeError, ValueError, IndexError):
        return now
    return now - max(age, 0)


_STARTED_NS = _started_ns()


class _Doubt(Exception):
    """Why a map is read afresh, or is not kept."""


def where() -> Path | None:
    """The folder maps are kept in, or None where none are."""
    root = os.environ.get(ENV)
    if not root or os.environ.get("FLATS_TRACE", "") not in ("", "0"):
        return None
    return Path(root)


@contextmanager
def using(root: Path | None) -> Iterator[None]:
    """Keep maps in ``root`` (None: keep none) while the block runs, in this
    process and in those it starts."""
    before = os.environ.get(ENV)
    os.environ[ENV] = str(root) if root is not None else ""
    try:
        yield
    finally:
        if before is None:
            del os.environ[ENV]
        else:
            os.environ[ENV] = before


def keep(
    name: str,
    make: Callable[[], T],
    *,
    module: str,
    files: Mapping[str, Path | None],
    config: Iterable[Path] = (),
    args: Any = None,
    shared: Mapping[str, Callable[[], Any]] | None = None,
    sound: Callable[[T], bool] | None = None,
) -> T:
    """``make()``, or what an earlier ``make()`` gave on the same everything.

    ``module`` is the reader's ``__name__``. ``files`` are the inputs, each
    under the name the reader knows it by, and ``config`` the files of the
    package it reads. ``args`` is whatever else decides the answer: plain
    values and dataclasses of them. ``shared`` are objects
    the answer holds that a reader of their own makes: they are not stored
    with it but asked for again, so two answers holding one still share it.
    An answer ``sound`` turns down is not kept.
    """
    root = where()
    if root is None:
        return make()
    try:
        key, stamps = _key(name, module, files, tuple(config), args)
        path = root / f"{name}-{hashlib.sha256(key).hexdigest()[:40]}{_SUFFIX}"
    except (_Doubt, OSError, SyntaxError, ValueError):
        return make()
    try:
        return _read(path, key, shared or {})
    except Exception:  # noqa: BLE001 -- whatever is wrong with the file, the maps are read afresh
        pass
    got = make()
    try:
        if sound is None or sound(got):
            blob = _pack(got, key, shared or {})
            if any(_stamp(p) != s for p, s in stamps.items()):
                raise _Doubt("an input moved while it was read")
            _write(root, path, blob)
    except Exception:  # noqa: BLE001 -- a map that cannot be kept is still an answer
        pass
    return got


def content_of(*parts: Any) -> str:
    """The content of shapes and plain values as one digest, for ``args``."""
    import numpy as np
    import shapely

    h = hashlib.sha256()
    for part in parts:
        if isinstance(part, np.ndarray):
            for wkb in shapely.to_wkb(part, include_srid=True).tolist():
                h.update(len(wkb or b"").to_bytes(8, "little") + (wkb or b""))
        else:
            h.update(repr(part).encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()


# --- the key -------------------------------------------------------------------


def _stamp(path: Path) -> tuple[int, ...] | None:
    try:
        st = path.stat()
    except FileNotFoundError:
        return None
    return st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_ino


@lru_cache(maxsize=4096)
def _digest(path: str, stamp: tuple[int, ...]) -> str:
    """A file's content; ``stamp`` so that one process hashes a file once."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while block := fh.read(1 << 22):
            h.update(block)
    return h.hexdigest()


def _content(path: Path) -> str:
    stamp = _stamp(path)
    return "(absent)" if stamp is None else _digest(str(path), stamp)


def _settled(path: Path) -> str:
    """The content of a file of the package, which this process may already
    have read: refused where it is newer than the process."""
    stamp = _stamp(path)
    if stamp is not None and max(stamp[1], stamp[2]) >= _STARTED_NS:
        raise _Doubt(f"{path} changed since this process began")
    return _content(path)


@lru_cache(maxsize=None)
def _imports(path: Path) -> frozenset[Path]:
    """The ``flats`` files the module at ``path`` imports, inside functions too."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    package = [_PACKAGE.name, *path.relative_to(_PACKAGE).with_suffix("").parts][:-1]
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                base = ".".join([*package[: len(package) - node.level + 1], *([base] if base else [])])
            names.add(base)
            names.update(f"{base}.{a.name}" for a in node.names)
        elif isinstance(node, (ast.Name, ast.Attribute)):
            word = node.id if isinstance(node, ast.Name) else node.attr
            if word in ("import_module", "__import__"):
                raise _Doubt(f"{path} imports by name")
    out: set[Path] = set()
    for name in names:
        parts = name.split(".")
        if parts[0] != _PACKAGE.name:
            continue
        for n in range(1, len(parts) + 1):
            at = _PACKAGE.joinpath(*parts[1:n])
            for file in (at.with_suffix(".py"), at / "__init__.py"):
                if n > 1 and file.is_file() or n == 1 and file.name == "__init__.py":
                    out.add(file)
    return frozenset(out)


@lru_cache(maxsize=None)
def code_of(module: str) -> tuple[Path, ...]:
    """The source files the module named rests on, its own included."""
    at = _PACKAGE.joinpath(*module.split(".")[1:])
    first = at.with_suffix(".py") if at.with_suffix(".py").is_file() else at / "__init__.py"
    seen: set[Path] = set()
    todo = [first, Path(__file__).resolve()]
    while todo:
        path = todo.pop()
        if path not in seen:
            seen.add(path)
            todo.extend(_imports(path) - seen)
    return tuple(sorted(seen))


@lru_cache(maxsize=1)
def _made_with() -> dict[str, str]:
    import shapely

    def version(name: str) -> str:
        try:
            return importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            return "(absent)"

    return {"python": sys.version, "geos": shapely.geos_version_string, "platform": sys.platform,
            **{name: version(name) for name in _PACKAGES}}


def _said(value: Any) -> str:
    """``value`` in words that are the same in every process (a set has no
    order of its own); refused where it does not say all it holds."""
    if value is None or isinstance(value, (bool, int, float, str, bytes, date)):
        return repr(value)
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        held = ", ".join(f"{f.name}={_said(getattr(value, f.name))}" for f in dataclasses.fields(value))
        return f"{type(value).__name__}({held})"
    if isinstance(value, Mapping):
        return "{" + ", ".join(sorted(f"{_said(k)}: {_said(v)}" for k, v in value.items())) + "}"
    if isinstance(value, (set, frozenset)):
        return "{" + ", ".join(sorted(map(_said, value))) + "}"
    if isinstance(value, (list, tuple)):
        return "(" + ", ".join(map(_said, value)) + ")"
    raise _Doubt(f"a {type(value).__name__} does not say what it holds")


def _key(
    name: str, module: str, files: Mapping[str, Path | None], config: tuple[Path, ...], args: Any
) -> tuple[bytes, dict[Path, tuple[int, ...] | None]]:
    def inside(path: Path) -> str:
        try:
            return Path(path).resolve().relative_to(_PACKAGE).as_posix()
        except ValueError:
            return Path(path).name

    stamps = {Path(p): _stamp(Path(p)) for p in (*files.values(), *config) if p is not None}
    text = json.dumps(
        {
            "format": FORMAT,
            "name": name,
            "module": module,
            "code": {inside(p): _settled(p) for p in code_of(module)},
            "config": sorted((inside(p), _settled(Path(p))) for p in config),
            "files": {k: "(none)" if p is None else _content(Path(p)) for k, p in sorted(files.items())},
            "args": _said(args),
            "made with": _made_with(),
        },
        sort_keys=True,
    )
    return text.encode("utf-8"), stamps


# --- the file ------------------------------------------------------------------


class _Pickler(pickle.Pickler):
    """Shapes leave the pickle for one array, stored and read back at once."""

    def __init__(self, out: io.BytesIO, shared: Mapping[int, str]) -> None:
        super().__init__(out, protocol=5)
        from shapely.geometry.base import BaseGeometry

        self.shape_type = BaseGeometry
        self.shared = shared
        self.shapes: list[Any] = []
        self.at: dict[int, int] = {}

    def persistent_id(self, obj: Any) -> Any:
        if self.shared and id(obj) in self.shared:
            return self.shared[id(obj)]
        if not isinstance(obj, self.shape_type):
            return None
        at = self.at.get(id(obj))
        if at is None:
            at = self.at[id(obj)] = len(self.shapes)
            self.shapes.append(obj)
        return at


class _Unpickler(pickle.Unpickler):
    def __init__(self, data: io.BytesIO, shapes: list[Any], shared: Mapping[str, Callable[[], Any]]) -> None:
        super().__init__(data)
        self.shapes = shapes
        self.shared = shared

    def persistent_load(self, pid: Any) -> Any:
        return self.shapes[pid] if isinstance(pid, int) else self.shared[pid]()


def _shapes_array(shapes: list[Any]) -> Any:
    import numpy as np

    out = np.empty(len(shapes), dtype=object)
    out[:] = shapes
    return out


def _pack(got: Any, key: bytes, shared: Mapping[str, Callable[[], Any]]) -> bytes:
    import shapely

    held = {name: ask() for name, ask in shared.items()}
    out = io.BytesIO()
    pickler = _Pickler(out, {id(obj): name for name, obj in held.items() if obj is not None})
    pickler.dump(got)
    shapes = _shapes_array(pickler.shapes)
    wkb = shapely.to_wkb(shapes, include_srid=True)
    back = shapely.from_wkb(wkb)
    if len(shapes) and not (
        bool(shapely.equals_identical(shapes, back).all())
        and [type(g) for g in shapes] == [type(g) for g in back]
        and bool((shapely.get_srid(shapes) == shapely.get_srid(back)).all())
    ):
        raise _Doubt("a shape does not come back as it went in")
    body = pickle.dumps((key, wkb.tolist(), out.getvalue()), protocol=5)
    return _MAGIC + hashlib.sha256(body).digest() + body


def _read(path: Path, key: bytes, shared: Mapping[str, Callable[[], Any]]) -> Any:
    import gc

    import shapely

    data = memoryview(path.read_bytes())
    head = len(_MAGIC)
    body = data[head + 32 :]
    if data[:head] != _MAGIC or hashlib.sha256(body).digest() != data[head : head + 32]:
        raise _Doubt(f"{path} is not whole")
    # Millions of small objects are made at once, none of them garbage.
    collecting = gc.isenabled()
    gc.disable()
    try:
        held, wkb, rest = pickle.loads(body)  # noqa: S301 -- our own file, whole by its digest
        if held != key:
            raise _Doubt(f"{path} answers another question")
        shapes = shapely.from_wkb(_shapes_array(wkb)).tolist() if wkb else []
        got = _Unpickler(io.BytesIO(rest), shapes, shared).load()
    finally:
        if collecting:
            gc.enable()
    try:
        os.utime(path)
    except OSError:
        pass
    return got


def _write(root: Path, path: Path, blob: bytes) -> None:
    root.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix=".", suffix=".part", dir=root)
    try:
        with os.fdopen(handle, "wb") as fh:
            fh.write(blob)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
    _trim(root, path)


def _trim(root: Path, newest: Path) -> None:
    """The files longest unused go until the folder is within its limit; the
    one just written stays, unless it alone is past it."""
    limit = float(os.environ.get(LIMIT_ENV) or LIMIT_GB) * 1e9
    held: list[tuple[float, int, Path]] = []
    for path in root.iterdir():
        try:
            st = path.stat()
        except OSError:
            continue
        if path.name.endswith(".part") and time.time() - st.st_mtime > _STALE_S:
            path.unlink(missing_ok=True)
        elif path.name.endswith(_SUFFIX):
            held.append((float("inf") if path == newest else st.st_mtime, st.st_size, path))
    total = sum(size for _, size, _ in held)
    for _, size, path in sorted(held):
        if total <= limit:
            break
        path.unlink(missing_ok=True)
        total -= size


__all__ = ["ENV", "FORMAT", "LIMIT_ENV", "LIMIT_GB", "code_of", "content_of", "keep", "using", "where"]
