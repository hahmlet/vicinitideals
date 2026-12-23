"""What each lot's screen ran: the statements, the kept answers it leaned on, the files it read.

A re-screen is owed to a lot only when something its answer was computed from
has changed (FOLLOWUPS 244 part b). The answer cache already says so for the
lot's own row and its input files; for the code it can only say "some file
under ``flats`` moved", which is every lot. This module records, while a lot
is screened, which statements of the package ran for it, so that a diff of
two commits can be mapped to the lots that ran the changed statements
(:mod:`flats.ingest.reach`).

It changes no answer. The recorder listens through ``sys.monitoring``
(Python 3.12+) and writes only into the lot's *timing* -- ``timings.parquet``,
which no stage reads an answer from. ``lots.parquet`` is the same bytes with
the recorder on or off (``test_trace.py`` screens the same lots both ways).
It is off unless ``FLATS_TRACE=1`` is set where the bridge runs.

**Units and statements.** A *unit* is a function at module level or a method
(its nested functions and lambdas are part of it); the rest of a file --
constants, class fields, imports -- is the file's ``<module>`` unit. A unit's
statements are numbered in reading order, so a statement is named by
``(file:qualname, ordinal)`` and keeps its name when lines above it move or a
comment is added. :class:`SourceIndex` builds the table from the source tree;
every worker of a run builds the same one.

**Kept answers.** A dynamic record is only sound if everything a lot read was
made in the lot's own window. The screen keeps things between lots: 100-odd
``lru_cache`` functions, hand-kept dictionaries, lazily loaded maps. The lot
that fills one runs the code; every later lot that reads it runs none of it.
So functions that keep something are found in the source (:func:`keeper_kind`:
a cache decorator, a ``global``, a write into a module-level name, a method
that writes to ``self``), and the recorder notes, per keeper, every unit
entered beneath it -- on any lot, for the worker's whole life -- and every
file read beneath it. A lot *consumes* a keeper when it enters it or runs a
statement that names it. A change beneath a keeper reaches every lot that
consumes it. What ran while the worker was set up (``_init_worker``) is kept
the same way, as the ``init`` pool, which every lot consumes. What ran while
the run built the lots' rows (the loaders, before any worker started) is the
``rows`` pool: a change there reaches a lot only through its row, which
``rows.parquet`` compares.

**What it cannot see**: code in C extensions (their versions are in the cache
key), a file read through a C library (pyarrow), a file read while modules
import (before the recorder starts; :mod:`flats.ingest.reach` probes those
itself), and a keeper of a shape :func:`keeper_kind` does not know. The last
is why every scoped scan carries a control sample.
"""

from __future__ import annotations

import ast
import base64
import hashlib
import json
import os
import sys
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping

#: Set to 1 where the bridge runs to record what each lot ran.
ENV = "FLATS_TRACE"
#: The timing columns the record rides in (``timings.parquet``).
COLUMN, SHARED_COLUMN = "trace", "trace_shared"
MODULE = "<module>"
INIT = "init"
#: What ran, and what was read, while the run built the lots' rows (before any worker started).
ROWS = "rows"
ROWS_FILE = "rows_trace.json"
#: This tooling is not the screen: left out of the table, so a change to it reaches no lot.
TOOLING = ("ingest/trace.py", "ingest/reach.py", "ingest/oneway.py", "ingest/panel.py", "ingest/answers_diff.py")

CACHE_DECORATORS = frozenset({"lru_cache", "cache", "cached_property"})
MUTATORS = frozenset({
    "append", "add", "update", "setdefault", "extend", "insert", "pop", "popitem", "clear", "remove",
    "discard", "appendleft", "__setitem__", "sort",
})
BUILDERS = frozenset({"__init__", "__post_init__", "__new__", "__setstate__", "__init_subclass__"})


# --- the source table -----------------------------------------------------------------


@dataclass(slots=True)
class Stmt:
    """One statement of a unit: its own lines, less the statements inside it."""

    first: int
    last: int
    parent: int  # ordinal of the statement it sits in; -1 at the unit's top
    #: The statement's own text as a hash (a compound statement's header only).
    own: str = ""
    #: Every name the statement's own part mentions.
    tokens: frozenset[str] = frozenset()
    #: False for a statement that runs nothing (``pass``, a docstring, ``global``).
    eventful: bool = True
    #: For a ``<module>`` statement: the names it binds (a constant, a field, an import).
    binds: tuple[str, ...] = ()
    #: The statement's kind (``Assign``, ``If``, ``ImportFrom``...).
    kind: str = ""
    #: Which of its parent's blocks it sits in (an ``if``'s body is 0, its ``else`` 1).
    block: int = 0


@dataclass(slots=True)
class Unit:
    key: str  # "<file>:<qualname>"
    rel: str
    name: str
    first: int  # first decorator's line
    def_line: int
    last: int
    keeper: str | None = None
    stmts: list[Stmt] = field(default_factory=list)
    #: The unit's code as a hash: comments, blank lines and docstrings left out.
    digest: str = ""
    #: The def line itself (arguments, defaults, decorators) as a hash.
    head: str = ""
    #: The def line in parts (:func:`signature`), so an added argument can be told from a changed one.
    sig: tuple[Any, ...] = ()
    gid0: int = 0


def _dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Call):
        return _dotted(node.func)
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return ""


def _root(node: ast.AST) -> str | None:
    while isinstance(node, (ast.Attribute, ast.Subscript, ast.Call)):
        node = node.func if isinstance(node, ast.Call) else node.value
    return node.id if isinstance(node, ast.Name) else None


def _locals(fn: ast.AST) -> set[str]:
    """Every name a function binds itself (its arguments included)."""
    names: set[str] = set()
    declared: set[str] = set()
    for node in ast.walk(fn):
        if isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            names.add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node is not fn:
            names.add(node.name)
        elif isinstance(node, ast.alias):
            names.add((node.asname or node.name).split(".")[0])
        elif isinstance(node, ast.ExceptHandler) and node.name:
            names.add(node.name)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            declared.update(node.names)
    return names - declared


def keeper_kind(fn: ast.FunctionDef | ast.AsyncFunctionDef, *, method: bool) -> str | None:
    """Why a function may keep something past the lot that ran it; None when it does not.

    ``cache``: an ``lru_cache`` / ``cache`` / ``cached_property`` decorator.
    ``global``: it declares a ``global``. ``module``: it writes into, or calls
    a mutating method on, a name it did not bind itself. ``self``: a method
    (not a constructor) that writes to ``self``.
    """
    if any(_dotted(d) in CACHE_DECORATORS for d in fn.decorator_list):
        return "cache"
    own = _locals(fn)
    me = fn.args.args[0].arg if method and fn.args.args else None
    kind: str | None = None
    for node in ast.walk(fn):
        if isinstance(node, ast.Global):
            return "global"
        targets: list[ast.AST] = []
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
            targets = [node.target]
        elif isinstance(node, ast.Delete):
            targets = list(node.targets)
        elif isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Attribute) and f.attr in MUTATORS:
                targets = [f]
            elif _dotted(f) in ("__setattr__", "setattr") and node.args:
                targets = [ast.Attribute(value=node.args[0], attr="_", ctx=ast.Store())]
        for t in targets:
            for part in (t.elts if isinstance(t, (ast.Tuple, ast.List)) else [t]):
                if not isinstance(part, (ast.Attribute, ast.Subscript)):
                    continue
                root = _root(part)
                if root is None:
                    continue
                if root == me:
                    if fn.name not in BUILDERS:
                        kind = kind or "self"
                elif root not in own:
                    return "module"
    return kind


def _own_parts(node: ast.AST) -> Iterator[ast.AST]:
    """A statement's own expressions: everything but the statements inside it."""
    for name, value in ast.iter_fields(node):
        if isinstance(value, ast.AST):
            if not isinstance(value, ast.stmt):
                yield value
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, ast.stmt):
                    continue
                if isinstance(item, (ast.ExceptHandler, ast.match_case)):
                    yield from _own_parts(item)
                elif isinstance(item, ast.AST):
                    yield item


def _blocks(node: ast.AST) -> Iterator[list[ast.stmt]]:
    """A compound statement's blocks, in order: body, else, each handler, each case."""
    for _, value in ast.iter_fields(node):
        if isinstance(value, list):
            own = [item for item in value if isinstance(item, ast.stmt)]
            if own:
                yield own
            for item in value:
                if isinstance(item, (ast.ExceptHandler, ast.match_case)):
                    yield from _blocks(item)


def _is_docstring(node: ast.AST) -> bool:
    return isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)


def _eventful(node: ast.stmt) -> bool:
    if isinstance(node, (ast.Pass, ast.Global, ast.Nonlocal)) or _is_docstring(node):
        return False
    return not (isinstance(node, ast.AnnAssign) and node.value is None)


def _tokens(parts: Iterable[ast.AST]) -> frozenset[str]:
    out: set[str] = set()
    for part in parts:
        for node in ast.walk(part):
            if isinstance(node, ast.Name):
                out.add(node.id)
            elif isinstance(node, ast.Attribute):
                out.add(node.attr)
            elif isinstance(node, ast.keyword) and node.arg:
                out.add(node.arg)
            elif isinstance(node, ast.alias):
                out.add(node.asname or node.name.split(".")[-1])
    return frozenset(out)


def signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> tuple[Any, ...]:
    """A def line in parts: what wraps it, then each argument's name and default (annotations left out)."""
    a = node.args
    positional = [*a.posonlyargs, *a.args]
    defaults = [None] * (len(positional) - len(a.defaults)) + [ast.dump(d) for d in a.defaults]
    return (
        type(node).__name__ + "|" + "|".join(ast.dump(d) for d in node.decorator_list),
        len(a.posonlyargs),
        tuple((arg.arg, d) for arg, d in zip(positional, defaults)),
        a.vararg.arg if a.vararg else None,
        tuple(sorted((arg.arg, ast.dump(d) if d is not None else None) for arg, d in zip(a.kwonlyargs, a.kw_defaults))),
        a.kwarg.arg if a.kwarg else None,
    )


def only_adds_arguments(base: tuple[Any, ...], new: tuple[Any, ...]) -> bool:
    """True when ``new`` is ``base`` with further arguments that have defaults: every call the base
    accepted means the same, so the def line alone moves no lot (a caller that passes the new
    argument is itself a changed statement)."""
    if not base or not new or base[0] != new[0] or base[1] != new[1] or base[3] != new[3] or base[5] != new[5]:
        return False
    if new[2][:len(base[2])] != base[2] or any(d is None for _, d in new[2][len(base[2]):]):
        return False
    old_kw, new_kw = dict(base[4]), dict(new[4])
    return all(new_kw.get(k, "<gone>") == d for k, d in old_kw.items()) and all(
        d is not None for k, d in new_kw.items() if k not in old_kw
    )


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _binds(node: ast.stmt) -> tuple[str, ...]:
    if isinstance(node, ast.Assign):
        targets: list[ast.AST] = list(node.targets)
    elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
        targets = [node.target]
    elif isinstance(node, (ast.Import, ast.ImportFrom)):
        return tuple((a.asname or a.name).split(".")[0] for a in node.names)
    elif isinstance(node, ast.ClassDef):
        return (node.name,)
    else:
        return ()
    names: list[str] = []
    for t in targets:
        for n in ast.walk(t):
            if isinstance(n, ast.Name):
                names.append(n.id)
    return tuple(names)


class _FileBuilder:
    def __init__(self, rel: str, source: str, deep: bool) -> None:
        self.rel, self.deep = rel, deep
        self.units: list[Unit] = []
        tree = ast.parse(source)
        self.module = Unit(f"{rel}:{MODULE}", rel, MODULE, 1, 1, max(1, len(source.splitlines())))
        self._block(tree.body, "", self.module, -1)
        self.units.append(self.module)

    def _block(
        self, body: list[ast.stmt], qual: str, unit: Unit, parent: int, in_class: bool = False, block: int = 0
    ) -> None:
        for node in body:
            if unit is self.module and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self._unit(node, qual, in_class)
                continue
            ordinal = self._stmt(node, unit, parent, block)
            if unit is self.module and isinstance(node, ast.ClassDef):
                self._block(node.body, f"{qual}{node.name}.", unit, ordinal, in_class=True)
            else:
                for n, inner in enumerate(_blocks(node)):
                    self._block(inner, qual, unit, ordinal, block=n)

    def _stmt(self, node: ast.stmt, unit: Unit, parent: int, block: int = 0) -> int:
        first = min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", ()))])
        s = Stmt(first, node.end_lineno or node.lineno, parent, block=block)
        if self.deep:
            parts = list(_own_parts(node))
            s.own = _sha(type(node).__name__ + "|" + getattr(node, "name", "") + "|" + "|".join(ast.dump(p) for p in parts))
            s.tokens = _tokens(parts)
            s.eventful = _eventful(node)
            s.kind = type(node).__name__
            if unit is self.module:
                s.binds = _binds(node)
        unit.stmts.append(s)
        return len(unit.stmts) - 1

    def _unit(self, node: ast.FunctionDef | ast.AsyncFunctionDef, qual: str, method: bool) -> None:
        first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
        unit = Unit(f"{self.rel}:{qual}{node.name}", self.rel, node.name, first, node.lineno,
                    node.end_lineno or node.lineno, keeper_kind(node, method=method))
        body = node.body[1:] if node.body and _is_docstring(node.body[0]) else node.body
        self._block(body, qual, unit, -1)
        if self.deep:
            unit.head = _sha(ast.dump(node.args) + "|".join(ast.dump(d) for d in node.decorator_list)
                             + (ast.dump(node.returns) if node.returns else "") + type(node).__name__)
            unit.digest = _sha(unit.head + "".join(ast.dump(s) for s in body))
            unit.sig = signature(node)
        self.units.append(unit)


class SourceIndex:
    """Every unit and statement of a ``flats`` source tree, numbered the same way wherever it is built."""

    def __init__(self, sources: Mapping[str, str], *, deep: bool = True) -> None:
        self.units: list[Unit] = []
        self.by_key: dict[str, Unit] = {}
        self.broken: dict[str, str] = {}
        #: Per file, the statement id of every line (0 where no statement is).
        self.line_gid: dict[str, list[int]] = {}
        gid = 1
        for rel in sorted(sources):
            if not rel.endswith(".py") or rel.startswith("tests/") or rel in TOOLING:
                continue
            try:
                built = _FileBuilder(rel, sources[rel], deep)
            except SyntaxError as e:
                self.broken[rel] = str(e)
                continue
            lines = [0] * (max(u.last for u in built.units) + 2)
            for unit in sorted(built.units, key=lambda u: (u.name != MODULE, u.first)):
                unit.gid0 = gid
                # Reading order: an inner statement is numbered after the one
                # it sits in, so its lines overwrite the outer one's.
                for n, s in enumerate(unit.stmts):
                    for line in range(s.first, min(s.last, len(lines) - 1) + 1):
                        lines[line] = gid + n
                gid += len(unit.stmts)
                self.units.append(unit)
                self.by_key[unit.key] = unit
            self.line_gid[rel] = lines
        self.statements = gid - 1
        self._digest: str | None = None
        self._unit_at: dict[str, list[Unit]] = {}
        for u in self.units:
            if u.name != MODULE:
                self._unit_at.setdefault(u.rel, []).append(u)
        self._starts = [u.gid0 for u in self.units]

    @classmethod
    def of_tree(cls, root: Path, *, deep: bool = True) -> SourceIndex:
        return cls(read_tree(root), deep=deep)

    def digest(self) -> str:
        """The table as a hash: two trees with the same units and statement counts share it."""
        if self._digest is None:
            self._digest = _sha("\n".join(f"{u.key}\0{len(u.stmts)}" for u in self.units))
        return self._digest

    def unit_of_line(self, rel: str, line: int) -> Unit | None:
        for u in self._unit_at.get(rel, ()):
            if u.first <= line <= u.last:
                return u
        return self.by_key.get(f"{rel}:{MODULE}")

    def unit_of_gid(self, gid: int) -> tuple[Unit, int]:
        import bisect

        u = self.units[bisect.bisect_right(self._starts, gid) - 1]
        return u, gid - u.gid0

    def gid(self, unit: Unit, ordinal: int) -> int:
        return unit.gid0 + ordinal

    def keepers(self) -> dict[str, Unit]:
        return {u.key: u for u in self.units if u.keeper}


def read_tree(root: Path) -> dict[str, str]:
    """Every Python file under the ``flats`` package but its tests, by relative path."""
    root = Path(root)
    out: dict[str, str] = {}
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        if rel.startswith("tests/") or "__pycache__" in rel:
            continue
        out[rel] = path.read_text(encoding="utf-8")
    return out


# --- the per-lot record ---------------------------------------------------------------


def pack(gids: Iterable[int], size: int) -> str:
    """Statement ids as a compressed bit set, in text (so it survives parquet and JSON alike)."""
    bits = bytearray(size // 8 + 1)
    for g in gids:
        bits[g >> 3] |= 1 << (g & 7)
    return base64.b85encode(zlib.compress(bytes(bits), 1)).decode("ascii")


def unpack(text: str) -> set[int]:
    bits = zlib.decompress(base64.b85decode(text))
    return {(i << 3) | b for i, byte in enumerate(bits) if byte for b in range(8) if byte >> b & 1}


class Recorder:
    """Listens while lots are screened; :meth:`begin` and :meth:`end` bracket one lot."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()
        self._prefix = os.path.normcase(str(self.root)) + os.sep
        self.index = SourceIndex.of_tree(self.root, deep=False)
        self._lines: dict[Any, set[int]] = {}
        self._entered: dict[Any, int] = {}
        self._file_of: dict[Any, list[int] | None] = {}
        self._keeper_of: dict[Any, str | None] = {}
        self._stack: list[tuple[str, dict[Any, int] | None]] = []
        self._beneath: dict[str, set[Any]] = {}  # keeper -> code objects entered beneath it
        self._told: dict[str, int] = {}
        self._deps: dict[str, set[str]] = {}
        self._files: dict[str, set[str]] = {}
        self._news: dict[str, Any] = {}
        self._consumed: set[str] = set()
        self._lot_files: set[str] = set()
        self.phase = "idle"
        self.broken: str | None = None
        self._tools: tuple[int, int, int] | None = None
        self._running: set[Any] = set()

    # -- wiring

    def start(self) -> None:
        mon = sys.monitoring
        free = [i for i in range(6) if mon.get_tool(i) is None]
        if len(free) < 3:
            raise RuntimeError("flats trace: no free sys.monitoring tool ids")
        a, b, c = free[-3:]
        E = mon.events
        mon.use_tool_id(a, "flats-trace-lines")
        mon.register_callback(a, E.LINE, self._line)
        mon.use_tool_id(b, "flats-trace-entered")
        # A C-level callback (a dict's own __setitem__): every function entered, at ~50 ns a call.
        mon.register_callback(b, E.PY_START, self._entered.__setitem__)
        mon.use_tool_id(c, "flats-trace-keepers")
        for event, fn in ((E.PY_START, self._enter), (E.PY_RESUME, self._enter), (E.PY_THROW, self._enter_always),
                          (E.PY_RETURN, self._leave), (E.PY_YIELD, self._leave), (E.PY_UNWIND, self._leave_always)):
            mon.register_callback(c, event, fn)
        mon.set_events(a, E.LINE)
        mon.set_events(b, E.PY_START)
        mon.set_events(c, E.PY_START | E.PY_RESUME | E.PY_THROW | E.PY_RETURN | E.PY_YIELD | E.PY_UNWIND)
        self._tools = (a, b, c)
        # Functions already running (the worker's own set-up starts the recorder) will be
        # seen to leave without having been seen to enter.
        frame = sys._getframe()
        while frame is not None:
            self._running.add(frame.f_code)
            frame = frame.f_back
        sys.addaudithook(self._audit)

    def stop(self) -> None:
        if self._tools is None:
            return
        for tool in self._tools:
            sys.monitoring.set_events(tool, 0)
            sys.monitoring.free_tool_id(tool)
        self._tools = None
        self.phase = "off"

    # -- callbacks (kept tiny: they run inside the screen)

    def _line(self, code: Any, line: int) -> Any:
        try:
            self._lines[code].add(line)
        except KeyError:
            self._lines[code] = {line}
        return sys.monitoring.DISABLE

    def _keeper(self, code: Any) -> str | None:
        try:
            return self._keeper_of[code]
        except KeyError:
            pass
        key = None
        rel = self._rel(code.co_filename)
        if rel is not None:
            for u in self.index._unit_at.get(rel, ()):
                if u.keeper and code.co_firstlineno in (u.first, u.def_line) and code.co_name == u.name:
                    key = u.key
                    break
        self._keeper_of[code] = key
        return key

    def _enter(self, code: Any, offset: int) -> Any:
        key = self._keeper(code)
        if key is None:
            return sys.monitoring.DISABLE
        return self._push(key)

    def _enter_always(self, code: Any, offset: int, exc: BaseException) -> Any:
        key = self._keeper(code)
        if key is not None:
            self._push(key)
        return None

    def _push(self, key: str) -> None:
        saved = dict(self._entered) if self._stack else None
        for outer, _ in self._stack:
            if outer != key and key not in self._deps.setdefault(outer, set()):
                self._deps[outer].add(key)
                self._news.setdefault("deps", {}).setdefault(outer, []).append(key)
        self._entered.clear()
        self._stack.append((key, saved))
        if self.phase == "lot":
            self._consumed.add(key)
        return None

    def _leave(self, code: Any, offset: int, value: Any) -> Any:
        key = self._keeper(code)
        if key is None:
            return sys.monitoring.DISABLE
        return self._pop(key, code)

    def _leave_always(self, code: Any, offset: int, exc: BaseException) -> Any:
        key = self._keeper(code)
        if key is not None:
            self._pop(key, code)
        return None

    def _pop(self, key: str, code: Any = None) -> None:
        if not self._stack or self._stack[-1][0] != key:
            if code in self._running:
                self._running.discard(code)  # it was entered before the recorder listened
                return None
            self.broken = self.broken or f"keeper stack out of step at {key}"
            return None
        _, saved = self._stack.pop()
        self._beneath.setdefault(key, set()).update(self._entered)
        if saved is not None:
            self._entered.update(saved)
        return None

    def _audit(self, event: str, args: tuple[Any, ...]) -> None:
        # An audit hook cannot be taken away, and is still called as the interpreter
        # shuts down: once stopped, and for every other event, it does nothing.
        if self.phase == "off" or (event != "open" and event != "os.listdir" and event != "os.scandir"):
            return
        try:
            if not args or not isinstance(args[0], (str, bytes, os.PathLike)):
                return
            path = os.path.normcase(os.path.abspath(os.fsdecode(args[0])))
        except Exception:
            return
        if not (path + os.sep).startswith(self._prefix) or path.endswith((".py", ".pyc")) or "__pycache__" in path:
            return
        rel = path[len(self._prefix):].replace(os.sep, "/")
        if event != "open":
            rel += "/"
        elif len(args) > 1 and isinstance(args[1], str) and any(m in args[1] for m in "wax+"):
            return
        elif len(args) > 2 and isinstance(args[2], int) and args[1] is None and args[2] & (os.O_WRONLY | os.O_RDWR):
            return
        if self._stack:
            for owner, _ in self._stack:
                self._file(owner, rel)
        elif self.phase == "lot":
            self._lot_files.add(rel)
        else:
            self._file(ROWS if self.phase == ROWS else INIT, rel)

    def _file(self, owner: str, rel: str) -> None:
        held = self._files.setdefault(owner, set())
        if rel not in held:
            held.add(rel)
            self._news.setdefault("files", {}).setdefault(owner, []).append(rel)

    # -- the windows

    def _rel(self, filename: str) -> str | None:
        path = os.path.normcase(filename)
        if not path.startswith(self._prefix):
            return None
        return path[len(self._prefix):].replace(os.sep, "/")

    def _gids(self, lines: Mapping[Any, set[int]]) -> set[int]:
        out: set[int] = set()
        for code, hit in lines.items():
            try:
                table = self._file_of[code]
            except KeyError:
                rel = self._rel(code.co_filename)
                table = self._file_of[code] = self.index.line_gid.get(rel) if rel is not None else None
            if table is None:
                continue
            for line in hit:
                if line < len(table) and table[line]:
                    out.add(table[line])
        return out

    def _units(self, codes: Iterable[Any]) -> set[str]:
        out: set[str] = set()
        for code in codes:
            rel = self._rel(code.co_filename)
            if rel is not None and rel in self.index.line_gid:
                unit = self.index.unit_of_line(rel, code.co_firstlineno)
                if unit is not None:
                    out.add(unit.key)
        return out

    def rows_begin(self) -> None:
        """The run starts building the lots' rows: what runs until :meth:`rows_end` is the ``rows``
        pool. A change there moves answers only through the rows, which ``rows.parquet`` compares."""
        self._lines = {}
        sys.monitoring.restart_events()
        self.phase = ROWS

    def rows_end(self) -> dict[str, Any]:
        self.phase = "idle"
        lines, self._lines = self._lines, {}
        return {"t": self.index.digest(), "s": pack(self._gids(lines), self.index.statements),
                "f": sorted(self._files.get(ROWS, ()))}

    def init_begins(self) -> None:
        """The worker starts setting itself up: what runs until the first lot is the ``init`` pool."""
        self._lines = {}
        sys.monitoring.restart_events()
        self.phase = INIT

    def begin(self) -> None:
        # The recorder's own code runs under the listeners too: the lines are
        # taken aside before anything walks them.
        lines, self._lines = self._lines, {}
        if self.phase == INIT:
            self._news["init"] = pack(self._gids(lines), self.index.statements)
        if self._stack:
            self.broken = self.broken or "a lot began beneath a keeper"
            self._stack.clear()
        self._lines = {}
        self._consumed = set()
        self._lot_files = set()
        self.phase = "lot"
        sys.monitoring.restart_events()

    def end(self) -> dict[str, str | None]:
        """The lot's record, as the two timing columns."""
        self.phase = "idle"
        lines, self._lines = self._lines, {}
        if self._stack:
            self.broken = self.broken or "a lot ended beneath a keeper"
            self._stack.clear()
        for key, codes in list(self._beneath.items()):
            if len(codes) != self._told.get(key):
                self._told[key] = len(codes)
                self._news.setdefault("beneath", {})[key] = sorted(self._units(codes) | {key})
        record = {"s": pack(self._gids(lines), self.index.statements), "k": sorted(self._consumed),
                  "f": sorted(self._lot_files), "t": self.index.digest()}
        if self.broken:
            record["broken"] = self.broken
        news, self._news = self._news, {}
        return {COLUMN: json.dumps(record, separators=(",", ":")),
                SHARED_COLUMN: json.dumps(news, separators=(",", ":"), sort_keys=True) if news else None}


_RECORDER: Recorder | None = None


def wanted() -> bool:
    return os.environ.get(ENV, "") not in ("", "0")


def recorder() -> Recorder | None:
    """The process's recorder, started on first ask when ``FLATS_TRACE`` is set; else None."""
    global _RECORDER
    if _RECORDER is None and wanted():
        import flats

        made = Recorder(Path(flats.__file__).resolve().parent)
        made.start()
        _RECORDER = made
    return _RECORDER
