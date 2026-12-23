"""Scope by reach: which lots a change between two commits can touch, and the control sample that checks it.

A scoped re-screen (:mod:`flats.ingest.splice`) needs the list of lots a
package can move. Until now a worker wrote that list by hand for each package
(``rel21-scope.py``), and nothing proved it complete, so big packages fell
back to a two-day full scan (FOLLOWUPS 244 part b, 283). This works the list
out from the two commits and the last run::

    python -m flats.ingest.reach scope --base <commit the last run screened with> --new <commit to screen> \\
        --assign /root/assign_last --store /root/reach_store --out /root/scope_new [--bridge-base /root/bridge_last]
    FLATS_TRACE=1 python -m flats.ingest.quadfit ... --tlid-file /root/scope_new/scan.txt --out /root/bridge_part
    python -m flats.ingest.reach check --scope /root/scope_new --base /root/bridge_last --partial /root/bridge_part
    python -m flats.ingest.reach collect --bridge /root/bridge_part --store /root/reach_store --commit <new>

``scope`` writes ``scope.txt`` (the lots the change reaches), ``control.txt``
(the control sample), ``scan.txt`` (both: what the bridge screens),
``scope.csv`` (why each lot is in), ``scope.json`` (the pool dashboard's
summary: ``{"lots", "kind": "full"|"scoped", "reasons": {reason: count}}``)
and ``reach.json`` (every change found and what it was mapped to).

**What a change is, and how each kind is mapped to lots.**

* *Rule and config files read while a worker sets itself up* (the per-place
  YAML, the design catalog, the slack and relief policies). Both commits are
  loaded and what they build is compared (:data:`PROBE`): a changed zone
  reaches the lots of that place and zone (and of any zone that incorporates
  it); a changed place-wide value reaches the place; anything else built at
  set-up that differs reaches every lot.
* *Code.* Each changed function is cut down to its changed statements
  (:func:`unit_changes`); a lot is reached when its last screen ran one of
  them, which the trace store says (:mod:`flats.ingest.trace`). A change
  beneath a function that keeps its answer reaches every lot that consumes
  that function. A changed constant or class field reaches every lot that ran
  a statement naming it. Code that ran only while the worker set itself up is
  judged by what it built, as above.
* *Config read lazily* (a file a kept function reads on first use): the lots
  that consume that function. A file the screen never read reaches no lot.
* *Inputs* (a refreshed layer, a quadfit re-measure, quadfit's ``rules.yaml``),
  and *the code that builds the rows* (the loaders, which run once for the
  whole run and so in no lot's record): a lot is reached when its bridge row
  changed. ``--rows-base`` and
  ``--rows-new`` take the two runs' ``rows.parquet``; a worker-side input (the
  elevation tiles, the street maps) that changed is named with ``--input``
  and reaches every lot unless ``--input-lots`` lists the lots it touches.

Whatever cannot be mapped reaches every lot, and the scope says why
(``kind: full``). With no trace store the code cannot be mapped, so a code
change is a full scan unless ``--declared`` names a hand-written reach
(:func:`declared_reach`) or ``--declared-lots`` hands in a list a script made,
which the control sample is then the only check on. Give each script's list
its own ``--declared-lots`` (the file's stem names the reason in
``scope.csv``) rather than merging them by hand. A listed TLID is matched to
the assign's lots in any spelling (spaces and dashes aside), and one that
names no lot fails the scope: rel21b's merged list wrote Multnomah's TLIDs
without their spaces, the scope silently held 15,779 of its 39,716 lots, and
the control sample caught 15 of the dropped lots moving (FOLLOWUPS 296).

**The safety net.** Three parts. *Every GREEN lot is in every scoped scan*
(about 6,600 lots, 1.5% of the county): a GREEN that should have fallen can
then never be left standing by a scope that missed it, which is the costly
error. *Every YELLOW lot the base bridge screened is in a scoped scan whose code
changed* (about 11 worker-hours), unless ``--no-yellow-guard``: an edit to a search moves YELLOW
lots nobody declares (rel28's control sample: 5 of its YELLOWs changed their
answer, none of its 2,662 REDs did). Rules and config alone do not start it.
And every scoped scan screens a random control sample of the other
lots outside the scope, drawn by place and colour with half of it from YELLOW
lots, and only from lots the base bridge screened (``--bridge-base``, by
default the assign's ``bridge_dir``: the assign also answers lots the bridge
never screens, which a control cannot compare; ``check`` sets any such lot
aside). ``check`` compares their rows with the base run's: any difference is a
scope miss, the command fails, and the package is owed a full scan (with a
hand-declared reach only a changed answer fails it; the rest is reported).
:func:`full_due` says when a full scan is owed anyway. Nothing here screens a
lot or changes an answer.

**Edits that can only tighten** (FOLLOWUPS 330, :mod:`flats.ingest.oneway`).
A lot already RED is left out of a place-wide or zone-wide reason when every
field the edit touches is declared one-way there, the edit goes that way, and
the lot is RED on a check the edit cannot reach wherever the plan stands (its
size, its use, its fit; not its hose or its steps).
Every other reason still brings it in, a YELLOW is never left out, and a RED
left out is not woken if it sleeps. ``reach.json`` says how many were left out
(``one_way``) and, for each edit, why or why not (``notes``). Part of the
control sample is drawn from the lots left out (``control_oneway.txt``):
``check`` fails when one of them answers better.

**Sleeping and on-hold lots** (FOLLOWUPS 293, :mod:`flats.ingest.sleep`).
Every scan list leaves out the RED lots the fit misses by more than 10 ft
and the big built lots on hold, unless the change reaches a sleeping lot's
place or zone (or its own row, or a hand-declared reach), or the scan is the
quarterly sweep (``--sweep``). ``asleep.txt`` beside ``scope.txt`` lists
them; ``scope.json`` counts them under ``asleep``. A full scan that still
honours sleep is ``reach full`` and the bridge's ``--asleep``::

    python -m flats.ingest.reach full --assign /root/assign_last --out /root/full_new
    python -m flats.ingest.quadfit ... --asleep /root/full_new/asleep.txt --out /root/bridge_awake
    python -m flats.ingest.splice splice --base /root/bridge_last --partial /root/bridge_awake ...
"""

from __future__ import annotations

import difflib
import io
import json
import math
import os
import random
import re
import subprocess
import sys
import tarfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from flats.ingest import oneway, trace
from flats.ingest.trace import INIT, MODULE, SourceIndex, Unit

#: Per-place fields that hold reading ledgers, not rules: no screen code reads
#: them (``test_reach.py`` keeps that true), so a change to one reaches no lot.
LEDGER_FIELDS = frozenset({"readings", "words", "crossrefs"})
#: The reason given to every lot when a change cannot be mapped.
EVERYTHING = "everything"
#: Control sample: lots, the share of them drawn from YELLOW lots, and the least per place and colour.
CONTROL_LOTS = 3000
CONTROL_YELLOW_SHARE = 0.5
CONTROL_FLOOR = 5
#: The columns that are a lot's answer; the rest of a row is its working.
VERDICT_COLUMNS = ("colour", "triage", "if_signed")
#: Every GREEN lot is screened in every scoped scan, whatever the reach says.
GREEN_GUARD = "green_guard"
#: The control lots drawn from those a one-way edit left out: ``check`` judges them on their answer alone.
ONE_WAY_FILE = "control_oneway.txt"
#: The answers a lot left out as one-way may not better. Not ``triage``: it reads the rules as signed
#: today, so signing or adding a value moves it with the colour unchanged.
ONE_WAY_COLUMNS = ("colour", "if_signed")
#: Every YELLOW lot the base bridge screened is screened too when the screen's code changed, not only its rules (:func:`code_changed`).
YELLOW_GUARD = "yellow_guard"
#: With a hand-declared reach nothing but the sample checks it: twice the sample.
CONTROL_DECLARED_FACTOR = 2
#: A full scan is owed after this many scoped scans, or this many days, since the last one.
FULL_AFTER_SCANS = 14
FULL_AFTER_DAYS = 14

PACKAGE = "flats"


# --- git --------------------------------------------------------------------------------


def _git(repo: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True).stdout


def sources_at(repo: Path, commit: str) -> dict[str, str]:
    """Every Python file of the ``flats`` package at ``commit``, tests left out."""
    out: dict[str, str] = {}
    with tarfile.open(fileobj=io.BytesIO(_git(repo, "archive", "--format=tar", commit, PACKAGE))) as tar:
        for member in tar:
            rel = member.name[len(PACKAGE) + 1:]
            if member.isfile() and rel.endswith(".py") and not rel.startswith("tests/"):
                out[rel] = tar.extractfile(member).read().decode("utf-8")  # type: ignore[union-attr]
    return out


def export(repo: Path, commit: str, dest: Path) -> Path:
    """The ``flats`` package at ``commit`` written under ``dest``; returns the package directory."""
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(_git(repo, "archive", "--format=tar", commit, PACKAGE))) as tar:
        tar.extractall(dest, filter="data")
    return dest / PACKAGE


def changed_paths(repo: Path, base: str, new: str) -> list[tuple[str, str]]:
    """``(status, path)`` for every file that differs between the commits (a rename is a delete and an add)."""
    text = _git(repo, "diff", "--name-status", "--no-renames", base, new).decode("utf-8", "replace")
    return [(line.split("\t")[0], line.split("\t")[-1]) for line in text.splitlines() if "\t" in line]


# --- the code diff ----------------------------------------------------------------------

WHOLE = -1


def _last_descendant(unit: Unit) -> list[int]:
    last = list(range(len(unit.stmts)))
    for i in range(len(unit.stmts) - 1, -1, -1):
        p = unit.stmts[i].parent
        if p >= 0:
            last[p] = max(last[p], last[i])
    return last


def _block_before(unit: Unit, ordinal: int) -> list[int]:
    """The earlier statements of the block ``ordinal`` sits in, nearest first."""
    me = unit.stmts[ordinal]
    return [i for i in range(ordinal - 1, me.parent, -1)
            if unit.stmts[i].parent == me.parent and unit.stmts[i].block == me.block]


def unit_changes(base: Unit, new: Unit) -> set[int]:
    """The statements of ``base`` (by ordinal) a lot must have run for the edit to reach it.

    ``{WHOLE}`` when the edit cannot be pinned to statements: the ``def`` line
    changed in more than added arguments with defaults, a statement moved to
    another block, or a new statement has nothing before it to hang on. A changed or deleted statement reaches the
    lots that ran it. A new statement reaches the lots that ran the statement
    just before it in its block -- they are the only ones that can arrive
    there -- or, first in its block, the lots that ran the statement the block
    belongs to or anything in it.
    """
    if base.head != new.head and not trace.only_adds_arguments(base.sig, new.sig):
        return {WHOLE}
    a, b = base.stmts, new.stmts
    match = difflib.SequenceMatcher(None, [s.own for s in a], [s.own for s in b], autojunk=False)
    to_new: dict[int, int] = {}
    to_base: dict[int, int] = {}
    out: set[int] = set()
    added: list[int] = []
    stands_for: dict[int, int] = {}  # a new statement -> the base statement it took the place of
    swapped: dict[int, int] = {}
    for tag, i1, i2, j1, j2 in match.get_opcodes():
        if tag == "equal":
            for i, j in zip(range(i1, i2), range(j1, j2)):
                to_new[i], to_base[j] = j, i
        else:
            out.update(range(i1, i2))
            added.extend(range(j1, j2))
            if tag == "replace":
                stands_for.update(dict.fromkeys(range(j1, j2), i1))
                if i2 - i1 == j2 - j1:  # statement for statement: a changed header keeps its blocks
                    swapped.update(zip(range(i1, i2), range(j1, j2)))
    for i, j in to_new.items():
        p, q = a[i].parent, b[j].parent
        if not ((p < 0 and q < 0) or to_new.get(p, -2) == q or swapped.get(p, -2) == q) or a[i].block != b[j].block:
            return {WHOLE}  # the same statement, under another condition
    if any(not a[i].eventful for i in out):
        return {WHOLE}
    last = _last_descendant(base)
    for j in added:
        i = stands_for.get(j)
        if i is not None and a[i].eventful:
            p, q = a[i].parent, b[j].parent
            if ((p < 0 and q < 0) or (q in to_base and to_base[q] == p)) and a[i].block == b[j].block:
                continue  # it stands where a replaced statement stood: the lots that ran that one
        anchor = next((to_base[s] for s in _block_before(new, j) if s in to_base and b[s].eventful), None)
        if anchor is not None:
            out.update(range(anchor, last[anchor] + 1))
            continue
        q = b[j].parent
        if q < 0 or q not in to_base:
            if q < 0:
                return {WHOLE}
            continue  # inside another new statement, which has its own anchor
        out.update(range(to_base[q], last[to_base[q]] + 1))
    return out


def _module_of(rel: str) -> str:
    """``geom/sewer.py`` -> ``flats.geom.sewer``."""
    parts = [PACKAGE, *rel[:-3].split("/")]
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _imports(unit: Unit, sources: str) -> dict[str, str]:
    """A file's imports: local name -> ``<module>:<name>`` (or ``<module>:`` for a module itself)."""
    import ast

    home = _module_of(unit.rel).split(".")
    if not unit.rel.endswith("__init__.py"):
        home = home[:-1]
    out: dict[str, str] = {}
    for node in ast.walk(ast.parse(sources)):
        if isinstance(node, ast.ImportFrom):
            module = ".".join([*(home[:len(home) - node.level + 1] if node.level else []), *filter(None, [node.module])])
            for al in node.names:
                out[al.asname or al.name] = f"{module}:{al.name}"
        elif isinstance(node, ast.Import):
            for al in node.names:
                out[al.asname or al.name.split(".")[-1]] = f"{al.name}:"
    return out


class Naming:
    """Which statements (inside functions) can mean a module-level name of one file.

    A statement means ``name`` of ``file`` when it is in that file and
    mentions it, when its file imports the name (under any alias, through any
    re-export) and it mentions the alias, or when its file imports the module
    and it mentions both. A class field or a method is reached through any
    object, so every statement mentioning it counts. ``getattr`` by string is
    not seen."""

    def __init__(self, index: SourceIndex, sources: Mapping[str, str]) -> None:
        self.by_token: dict[str, set[int]] = defaultdict(set)
        self.in_file: dict[tuple[str, str], set[int]] = defaultdict(set)
        self.imports: dict[str, dict[str, str]] = {}
        self.file_of = {_module_of(rel): rel for rel in index.line_gid}
        for unit in index.units:
            if unit.name == MODULE:
                self.imports[unit.rel] = _imports(unit, sources[unit.rel])
                continue
            for i, s in enumerate(unit.stmts):
                for token in s.tokens:
                    self.by_token[token].add(unit.gid0 + i)
                    self.in_file[(unit.rel, token)].add(unit.gid0 + i)

    def statements(self, rel: str, name: str, attribute: bool = False) -> set[int]:
        if attribute:
            return set(self.by_token.get(name, ()))
        means = {(rel, name)}
        module = _module_of(rel)
        modules: set[tuple[str, str]] = set()
        grew = True
        while grew:
            grew = False
            for file, held in self.imports.items():
                for local, source in held.items():
                    source_module, _, source_name = source.partition(":")
                    if source_name == "*":
                        local = name
                        source_name = name
                    if source_name and (self.file_of.get(source_module), source_name) in means:
                        hit, into = (file, local), means
                    elif (source_module == module and not source_name) or f"{source_module}.{source_name}" == module:
                        hit, into = (file, local), modules
                    else:
                        continue
                    if hit not in into:
                        into.add(hit)
                        grew = True
        out: set[int] = set()
        for file, local in means:
            out |= self.in_file.get((file, local), set())
        for file, local in modules:
            out |= self.in_file.get((file, local), set()) & self.in_file.get((file, name), set())
        return out


@dataclass
class CodeDiff:
    """What differs in the package's code between two commits, in the base commit's statement ids."""

    #: label -> base statement ids a lot must have run.
    statements: dict[str, set[int]] = field(default_factory=dict)
    #: ``(file, name, is a class field)`` -> why: constants, class fields and re-pointed imports
    #: whose meaning changed.
    names: dict[tuple[str, str, bool], str] = field(default_factory=dict)
    #: Why the code change reaches every lot, when it does.
    everything: list[str] = field(default_factory=list)
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)


def code_diff(base: SourceIndex, new: SourceIndex, base_src: Mapping[str, str], new_src: Mapping[str, str]) -> CodeDiff:
    out = CodeDiff()
    for rel in sorted(set(base.broken) | set(new.broken)):
        out.everything.append(f"{rel} does not parse at one of the commits")
    for key, bu in base.by_key.items():
        nu = new.by_key.get(key)
        if nu is None:
            if bu.name != MODULE:
                out.removed.append(key)
            continue
        if bu.name == MODULE:
            _module_diff(bu, nu, out)
            before, after = _imports(bu, base_src[bu.rel]), _imports(nu, new_src[nu.rel])
            for name, source in before.items():
                if name in after and after[name] != source:
                    out.names[(bu.rel, name, False)] = f"import of {name} now from {after[name]}"
            continue
        if bu.digest == nu.digest:
            continue
        hit = unit_changes(bu, nu)
        gids = range(bu.gid0, bu.gid0 + len(bu.stmts)) if WHOLE in hit else (bu.gid0 + i for i in hit)
        out.statements[key] = set(gids)
    out.added = [k for k, u in new.by_key.items() if k not in base.by_key and u.name != MODULE]
    # A name whose meaning changed changes every module-level name built from it
    # (by the bare name: whichever file it is in).
    names = {name for _, name, _ in out.names}
    grew = True
    while grew:
        grew = False
        for index in (base, new):
            for unit in index.units:
                if unit.name != MODULE:
                    continue
                for s in unit.stmts:
                    if s.kind in ("Import", "ImportFrom") or not s.binds or not s.tokens & names:
                        continue
                    in_class = s.parent >= 0 and unit.stmts[s.parent].kind == "ClassDef"
                    for name in s.binds:
                        if (unit.rel, name, in_class) not in out.names:
                            out.names[(unit.rel, name, in_class)] = "built from a changed name"
                            names.add(name)
                            grew = True
    return out


def _module_diff(base: Unit, new: Unit, out: CodeDiff) -> None:
    """A file's constants, class fields and other top-level code, base against new."""
    a, b = base.stmts, new.stmts
    match = difflib.SequenceMatcher(None, [s.own for s in a], [s.own for s in b], autojunk=False)
    held = {name for s in a for name in s.binds}
    for tag, i1, i2, j1, j2 in match.get_opcodes():
        if tag == "equal":
            continue
        for s, is_new in [*((s, False) for s in a[i1:i2]), *((s, True) for s in b[j1:j2])]:
            if not s.eventful or "__all__" in s.binds or "TYPE_CHECKING" in s.tokens:
                continue
            if s.kind in ("Import", "ImportFrom"):
                continue  # judged alias by alias (a new import names nothing old code uses)
            if not s.binds:
                out.everything.append(f"{base.rel}: top-level code changed that binds no name")
                continue
            unit = new if is_new else base
            in_class = s.parent >= 0 and unit.stmts[s.parent].kind == "ClassDef"
            for name in s.binds:
                # A name the base file never bound is new: no statement of the base can mean it.
                if not is_new or name in held:
                    out.names.setdefault((base.rel, name, in_class), "changed in the source")


# --- what the two commits build at set-up -----------------------------------------------

#: Run in a subprocess against one commit's tree: loads what a worker loads
#: from the package alone, and prints what it built, the package files it read,
#: and (given the recorder) the statements that ran.
PROBE = r'''
import dataclasses, enum, hashlib, importlib.util, json, os, re, sys
from datetime import date, datetime
from pathlib import Path, PurePath

package = Path(sys.argv[1]).resolve()
on = sys.argv[2] if sys.argv[2] != "-" else None
tracer = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] != "-" else None
root = os.path.normcase(str(package)) + os.sep
phase = ["import"]
files = {"import": set(), "load": set()}

def hook(event, args):
    if event not in ("open", "os.listdir", "os.scandir") or not args or not isinstance(args[0], (str, bytes, os.PathLike)):
        return
    try:
        path = os.path.normcase(os.path.abspath(os.fsdecode(args[0])))
    except (TypeError, ValueError):
        return
    if (path + os.sep).startswith(root) and not path.endswith((".py", ".pyc")) and "__pycache__" not in path:
        files[phase[0]].add(path[len(root):].replace(os.sep, "/") + ("" if event == "open" else "/"))

sys.addaudithook(hook)
sys.path.insert(0, str(package.parent))
rec = None
if tracer:
    spec = importlib.util.spec_from_file_location("flats_reach_probe_trace", tracer)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
from flats.ingest import quadfit

here = [(str(package), "<flats>"), (str(package).replace(os.sep, "/"), "<flats>"),
        (str(package.parent), "<repo>"), (str(package.parent).replace(os.sep, "/"), "<repo>")]
def placed(text):
    # A path into the package or its checkout reads the same wherever it was unpacked.
    for prefix, name in here:
        text = text.replace(prefix, name)
    return text

def dump(x, seen=()):
    if isinstance(x, str):
        return placed(x)
    if x is None or isinstance(x, (bool, int)):
        return x
    if isinstance(x, float):
        return x if x == x and abs(x) != float("inf") else repr(x)
    if isinstance(x, enum.Enum):
        return dump(x.value)
    if isinstance(x, (date, datetime)):
        return x.isoformat()
    if isinstance(x, PurePath):
        return placed(x.as_posix())
    if isinstance(x, (bytes, bytearray)):
        return hashlib.sha256(bytes(x)).hexdigest()
    if isinstance(x, re.Pattern):
        return ["<pattern>", x.pattern, x.flags]
    if hasattr(x, "wkb") and not isinstance(x, type):
        try:
            return ["<geometry>", hashlib.sha256(x.wkb).hexdigest()]
        except Exception:
            pass
    if hasattr(x, "tobytes") and hasattr(x, "shape"):
        if str(getattr(x, "dtype", "")) == "object":  # an array of objects holds addresses, not values
            return ["<array>", list(x.shape), [dump(v, seen) for v in x.ravel().tolist()]]
        return ["<array>", list(x.shape), hashlib.sha256(x.tobytes()).hexdigest()]
    if id(x) in seen:
        return "<cycle>"
    seen = (*seen, id(x))
    if isinstance(x, dict):
        return {str(dump(k, seen)): dump(v, seen) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [dump(v, seen) for v in x]
    if isinstance(x, (set, frozenset)):
        return sorted((dump(v, seen) for v in x), key=lambda v: json.dumps(v, sort_keys=True, default=str))
    fields = getattr(type(x), "model_fields", None)
    if fields is not None:
        return {"<type>": type(x).__name__, **{k: dump(getattr(x, k, None), seen) for k in fields}}
    if dataclasses.is_dataclass(x):
        return {"<type>": type(x).__name__, **{f.name: dump(getattr(x, f.name, None), seen) for f in dataclasses.fields(x)}}
    if hasattr(x, "__dict__"):
        return {"<type>": type(x).__name__, **{k: dump(v, seen) for k, v in vars(x).items() if not k.startswith("__")}}
    if callable(x):
        return "<callable %s>" % getattr(x, "__qualname__", type(x).__name__)
    return placed(re.sub(r" at 0x[0-9a-fA-F]+", "", repr(x)))

def h(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, default=str).encode()).hexdigest()[:16]

phase[0] = "load"
if tracer:
    rec = mod.Recorder(package)
    rec.start()
    rec.init_begins()
if on:
    quadfit._init_worker(1.0, law_on=on)
else:
    quadfit._init_worker(1.0)
out = {"on": on, "layers": {}, "built": {}, "files": {}}
if rec is not None:
    rec.begin()
    news = json.loads(rec.end()["trace_shared"] or "{}")
    out["statements"] = news.get("init")
    out["table"] = rec.index.digest()
    rec.stop()
for key, value in sorted(quadfit._WORKER.items()):
    if key != "rules":
        out["built"][key] = h(dump(value))
layers = quadfit._WORKER["rules"].layers
for lid, layer in sorted(layers.items()):
    d = dump(layer)
    zones = d.pop("zones", None) if isinstance(d, dict) else None
    entry = {"layer": {k: h(v) for k, v in d.items()} if isinstance(d, dict) else {"": h(d)}, "zones": {}, "like": {}}
    if isinstance(zones, dict):
        for z, body in zones.items():
            entry["zones"][z] = {k: h(v) for k, v in body.items()} if isinstance(body, dict) else {"": h(body)}
            like = body.get("like") if isinstance(body, dict) else None
            if isinstance(like, dict):
                entry["like"][z] = {k: like.get(k) for k in ("zone", "layer") if isinstance(like.get(k), str)}
    elif zones is not None:
        entry["layer"]["zones"] = h(zones)
    text = json.dumps(d, default=str)
    entry["names"] = sorted(o for o in layers if o != lid and ('"%s"' % o) in text)
    out["layers"][lid] = entry
''' + oneway.PROBE + r'''
# Every module-level constant and class constant the package holds once loaded, and every
# kept answer that takes no argument: what config read at import or on first use turns into.
import functools, inspect, types
out["consts"], out["kept"] = {}, {}
skip = (types.ModuleType, types.FunctionType, types.BuiltinFunctionType, type, functools.partial)
def rel_of(module):
    path = os.path.normcase(os.path.abspath(getattr(module, "__file__", "") or ""))
    return path[len(root):].replace(os.sep, "/") if path.startswith(root) else None
def const(key, value):
    try:
        out["consts"][key] = h(dump(value))
    except Exception as e:
        out["consts"][key] = "<undumped %s>" % type(e).__name__
def kept(key, fn):
    try:
        if all(p.default is not p.empty or p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD)
               for p in inspect.signature(fn).parameters.values()):
            out["kept"][key] = h(dump(fn()))
    except Exception as e:
        out["kept"][key] = "<failed %s>" % type(e).__name__
for name, module in sorted(sys.modules.items()):
    rel = rel_of(module) if name.startswith("flats") and module is not None else None
    if rel is None or rel.startswith("tests/"):
        continue
    for attr, value in sorted(vars(module).items()):
        if attr.startswith("__"):
            continue
        if isinstance(value, functools._lru_cache_wrapper):
            if getattr(value, "__module__", None) == name:
                kept("%s:%s" % (rel, attr), value)
        elif isinstance(value, type):
            if value.__module__ != name:
                continue
            for a, v in sorted(vars(value).items()):
                if a.startswith("__") or callable(v) or isinstance(v, (property, classmethod, staticmethod, functools.cached_property)):
                    continue
                if type(v).__name__ in ("member_descriptor", "getset_descriptor", "FieldInfo", "ModelPrivateAttr"):
                    continue
                const("%s:%s.%s" % (rel, value.__name__, a), v)
        elif not isinstance(value, skip) and not callable(value) and type(value).__module__ != "typing":
            const("%s:%s" % (rel, attr), value)
out["files"] = {k: sorted(v) for k, v in files.items()}
json.dump(out, sys.stdout, sort_keys=True)
'''


def probe(package: Path, *, on: str | None = None, record: bool = False, python: str | None = None) -> dict[str, Any]:
    """What a worker builds from the package at ``package`` (:data:`PROBE`), run in its own process."""
    tracer = str(Path(trace.__file__).resolve()) if record else "-"
    asked = json.dumps({"groups": oneway.declared_fields(), "ledger": sorted(LEDGER_FIELDS)})
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    env.pop(trace.ENV, None)
    got = subprocess.run([python or sys.executable, "-c", PROBE, str(package), on or "-", tracer, asked],
                         capture_output=True, env=env, cwd=str(package.parent))
    if got.returncode:
        raise RuntimeError(f"the set-up probe failed on {package}:\n{got.stderr.decode('utf-8', 'replace')[-2000:]}")
    return json.loads(got.stdout.decode("utf-8"))


def code_changed(diff: CodeDiff) -> bool:
    """Whether any code of the package differs, beyond comments, docstrings and functions nothing yet calls."""
    return bool(diff.statements or diff.names or diff.removed or diff.everything)


@dataclass
class BuiltDiff:
    """Where what two commits build at set-up differs."""

    #: Places whose every lot is reached, with why.
    places: dict[str, str] = field(default_factory=dict)
    #: ``(place, zone)`` reached, with the fields that differ.
    zones: dict[tuple[str, str], str] = field(default_factory=dict)
    everything: list[str] = field(default_factory=list)
    #: Of ``places`` and ``zones`` (their keys), the changes that can only tighten, with why
    #: (:mod:`flats.ingest.oneway`), and why each of the others counts as both ways.
    one_way: dict[Any, str] = field(default_factory=dict)
    both_ways: dict[Any, str] = field(default_factory=dict)


def built_diff(base: Mapping[str, Any], new: Mapping[str, Any],
               groups: Sequence[oneway.Group] = oneway.GROUPS) -> BuiltDiff:
    """What differs, and which of it is one-way by ``groups``' declarations."""
    out = BuiltDiff()
    for key in sorted(set(base["built"]) | set(new["built"])):
        if base["built"].get(key) != new["built"].get(key):
            out.everything.append(f"what the worker builds as '{key}' at set-up differs")
    a, b = base["layers"], new["layers"]
    for lid in sorted(set(a) | set(b)):
        if lid not in a or lid not in b:
            out.places[lid] = "a new place" if lid not in a else "a place no longer loaded"
            continue
        keys = sorted(k for k in set(a[lid]["layer"]) | set(b[lid]["layer"])
                      if a[lid]["layer"].get(k) != b[lid]["layer"].get(k) and k not in LEDGER_FIELDS)
        if keys:
            out.places[lid] = "place-wide: " + ", ".join(keys)
        for z in sorted(set(a[lid]["zones"]) | set(b[lid]["zones"])):
            za, zb = a[lid]["zones"].get(z), b[lid]["zones"].get(z)
            if za != zb:
                out.zones[(lid, z)] = ("new zone" if za is None else "zone removed" if zb is None else
                                       ", ".join(sorted(k for k in set(za) | set(zb) if za.get(k) != zb.get(k))))
    # A zone that incorporates a changed zone changes with it; so does a place that names a changed place.
    grew = True
    while grew:
        grew = False
        for side in (a, b):
            for lid, entry in side.items():
                for z, like in entry.get("like", {}).items():
                    target = (like.get("layer") or lid, like.get("zone"))
                    if (lid, z) not in out.zones and (target in out.zones or target[0] in out.places):
                        out.zones[(lid, z)] = f"incorporates {target[0]} {target[1]}"
                        grew = True
                for named in entry.get("names", ()):
                    if named in out.places and lid not in out.places:
                        out.places[lid] = f"names {named}"
                        grew = True
    judge = oneway.Judge(a, b, tuple(groups))
    out.one_way, out.both_ways = judge.settle(out.places, out.zones)
    return out


# --- the rows ---------------------------------------------------------------------------


def rows_changed(base: Any, new: Any) -> tuple[set[str], set[str]]:
    """The lots whose bridge row differs between two ``rows.parquet`` (new lots included), and the
    lots the new one no longer holds. Rows are compared field by field
    (:func:`flats.ingest.batch.write_row_marks`); a field one side lacks is a field that holds
    nothing, so a column new code adds moves only the lots it has a value for."""
    import numpy as np

    from flats.ingest.batch import NO_VALUE_MARK

    a = base.assign(TLID=base["TLID"].astype(str).str.rstrip()).drop_duplicates("TLID").set_index("TLID")
    b = new.assign(TLID=new["TLID"].astype(str).str.rstrip()).drop_duplicates("TLID").set_index("TLID")
    both = b.index.intersection(a.index)
    moved = np.zeros(len(both), dtype=bool)
    for column in sorted(set(a.columns) | set(b.columns)):
        x = a.loc[both, column].to_numpy() if column in a else NO_VALUE_MARK
        y = b.loc[both, column].to_numpy() if column in b else NO_VALUE_MARK
        moved |= x != y
    return set(both[moved]) | set(b.index.difference(a.index)), set(a.index.difference(b.index))


# --- the trace store --------------------------------------------------------------------


def _bits(text: str, size: int) -> Any:
    import base64
    import zlib

    import numpy as np

    raw = np.frombuffer(zlib.decompress(base64.b85decode(text)), dtype=np.uint8)
    if len(raw) < size:
        raw = np.concatenate([raw, np.zeros(size - len(raw), dtype=np.uint8)])
    return raw[:size]


def _mask(gids: Iterable[int], size: int) -> Any:
    import numpy as np

    out = np.zeros(size, dtype=np.uint8)
    for g in gids:
        out[g >> 3] |= 1 << (g & 7)
    return out


class Store:
    """What every lot's last screen ran, kept across runs in the statement ids of one commit.

    ``lots.parquet`` holds a row per lot (``TLID``, ``s`` the statements,
    ``k`` the keepers entered, ``f`` the files read, ``stale``);
    ``shared.json`` what the workers kept between lots (the ``init`` pool, the
    units and files beneath each keeper), which only ever grows; ``meta.json``
    the commit the ids belong to and every run collected.
    """

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.meta: dict[str, Any] = {"commit": None, "table": None, "runs": []}
        self.shared: dict[str, Any] = {"init": [], "rows": [], "beneath": {}, "deps": {}, "files": {}}
        self.lots: Any = None
        #: Every lot's row marks as last screened (``rows.parquet`` of each run collected).
        self.rows: Any = None
        if (self.root / "meta.json").is_file():
            import pandas as pd

            self.meta = json.loads((self.root / "meta.json").read_text(encoding="utf-8"))
            self.shared = json.loads((self.root / "shared.json").read_text(encoding="utf-8"))
            self.lots = pd.read_parquet(self.root / "lots.parquet")
            if (self.root / "rows.parquet").is_file():
                self.rows = pd.read_parquet(self.root / "rows.parquet")

    @property
    def empty(self) -> bool:
        return self.lots is None or not len(self.lots)

    def save(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.lots.to_parquet(self.root / "lots.parquet", index=False)
        if self.rows is not None:
            self.rows.to_parquet(self.root / "rows.parquet", index=False)
        (self.root / "shared.json").write_text(json.dumps(self.shared, sort_keys=True), encoding="utf-8")
        (self.root / "meta.json").write_text(json.dumps(self.meta, indent=2), encoding="utf-8")

    def carry(self, old: SourceIndex, new: SourceIndex) -> int:
        """Re-number every kept record from ``old``'s statements to ``new``'s; returns the lots made stale.

        A statement keeps its record when its unit is unchanged, or when the
        edit left it matched (:func:`unit_changes`' own alignment). A lot that
        ran a statement with no counterpart has a record that no longer
        describes it: it is marked ``stale`` and is in every scope until it is
        screened again."""
        import numpy as np

        size_old, size_new = old.statements // 8 + 1, new.statements // 8 + 1
        to = np.zeros(old.statements + 1, dtype=np.int64)
        for key, ou in old.by_key.items():
            nu = new.by_key.get(key)
            if nu is None:
                continue
            if ou.digest == nu.digest and len(ou.stmts) == len(nu.stmts):
                to[ou.gid0:ou.gid0 + len(ou.stmts)] = np.arange(nu.gid0, nu.gid0 + len(nu.stmts))
                continue
            match = difflib.SequenceMatcher(None, [s.own for s in ou.stmts], [s.own for s in nu.stmts], autojunk=False)
            for i, j, n in match.get_matching_blocks():
                to[ou.gid0 + i:ou.gid0 + i + n] = np.arange(nu.gid0 + j, nu.gid0 + j + n)

        def moved(text: str) -> tuple[str, bool]:
            ran = np.flatnonzero(np.unpackbits(_bits(text, size_old), bitorder="little"))
            ran = ran[ran <= old.statements]
            now = to[ran]
            return trace.pack((int(g) for g in now[now > 0]), new.statements), bool((now == 0).any())

        stale = 0
        if not self.empty:
            got = [moved(t) for t in self.lots["s"]]
            was = self.lots["stale"].to_numpy(dtype=bool)
            self.lots["s"] = [g[0] for g in got]
            self.lots["stale"] = was | np.array([g[1] for g in got], dtype=bool)
            stale = int((self.lots["stale"].to_numpy(dtype=bool) & ~was).sum())
        for pool in ("init", "rows"):
            if self.shared.get(pool):
                self.shared[pool] = [moved(self.shared[pool][0])[0]]
        return stale

    def collect_pool(self, name: str, packed: str, size: int) -> None:
        """Add a run's ``init`` or ``rows`` pool to the one held (it only ever grows)."""
        import numpy as np

        merged = _bits(packed, size // 8 + 1).copy()
        if self.shared.get(name):
            merged |= _bits(self.shared[name][0], size // 8 + 1)
        ran = np.flatnonzero(np.unpackbits(merged, bitorder="little"))
        self.shared[name] = [trace.pack((int(g) for g in ran), size)]

    def collect_rows(self, rows: Any) -> None:
        """Take a run's ``rows.parquet``: its lots' marks replace the ones held."""
        import pandas as pd

        from flats.ingest.batch import NO_VALUE_MARK

        if self.rows is not None:
            kept = self.rows[~self.rows["TLID"].isin(set(rows["TLID"]))]
            rows = pd.concat([kept, rows], ignore_index=True)
            marks = [c for c in rows.columns if c != "TLID"]
            rows[marks] = rows[marks].fillna(NO_VALUE_MARK).astype("uint32")
        self.rows = rows

    def collect(self, timings: Any, index: SourceIndex, commit: str, source: str) -> dict[str, int]:
        """Take a run's records (``timings.parquet``'s trace columns) into the store, newest winning."""
        import pandas as pd

        if trace.COLUMN not in timings.columns:
            raise SystemExit(f"{source} holds no trace: the run was not started with {trace.ENV}=1")
        timings = timings[timings[trace.COLUMN].notna()]
        rows = []
        wrong = 0
        for tlid, text in zip(timings["TLID"], timings[trace.COLUMN]):
            rec = json.loads(text)
            if rec.get("t") != index.digest():
                wrong += 1
                continue
            rows.append({"TLID": tlid, "s": rec["s"], "k": json.dumps(rec.get("k", [])),
                         "f": json.dumps(rec.get("f", [])), "stale": bool(rec.get("broken"))})
        if wrong:
            raise SystemExit(f"{wrong:,} records of {source} were made by other code than {commit}: wrong --commit")
        for text in timings[trace.SHARED_COLUMN].dropna():
            news = json.loads(text)
            if news.get("init"):
                self.collect_pool("init", news["init"], index.statements)
            for part in ("beneath", "deps", "files"):
                for owner, items in news.get(part, {}).items():
                    held = set(self.shared[part].get(owner, ()))
                    self.shared[part][owner] = sorted(held | set(items))
        new = pd.DataFrame.from_records(rows, columns=["TLID", "s", "k", "f", "stale"]).drop_duplicates("TLID", keep="last")
        kept = self.lots[~self.lots["TLID"].isin(set(new["TLID"]))] if not self.empty else None
        self.lots = pd.concat([kept, new], ignore_index=True) if kept is not None else new
        self.meta.update(commit=commit, table=index.digest())
        self.meta["runs"].append({"source": source, "commit": commit, "lots": len(new),
                                  "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
        return {"lots": len(new), "held": len(self.lots)}


# --- reach ------------------------------------------------------------------------------


@dataclass
class Reach:
    """Why each lot is in the scope, and why the scope is everything when it is."""

    lots: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    everything: list[str] = field(default_factory=list)
    #: What was found and how it was mapped, for ``reach.json``.
    notes: dict[str, Any] = field(default_factory=dict)
    #: Per one-way reason, the RED lots it did not reach (:mod:`flats.ingest.oneway`).
    left: dict[str, set[str]] = field(default_factory=dict)

    @property
    def left_out(self) -> set[str]:
        """The lots a one-way edit left out that nothing else reached."""
        return {t for ts in self.left.values() for t in ts if t not in self.lots}

    def add(self, tlids: Iterable[str], reason: str) -> int:
        n = 0
        for t in tlids:
            if reason not in self.lots[t]:
                self.lots[t].append(reason)
                n += 1
        return n


def _norm_zone(zone: Any) -> str:
    return re.sub(r"[\s\-_.]+", "", str(zone or "")).upper()


def built_reach(diff: BuiltDiff, lots: Any, reach: Reach) -> None:
    """The lots of every changed place and zone (:func:`built_diff`), less the REDs of a one-way change."""
    reach.everything += diff.everything
    place = lots["place"].astype(str)
    reds = oneway.reds(lots)

    def reached(key: Any, reason: str, hit: Any, notes: str, name: str, why: str) -> None:
        note: dict[str, Any] = {"why": why, "lots": len(hit)}
        tlids = set(hit["TLID"])
        if key in diff.one_way:
            out = reach.left[reason] = tlids & reds
            tlids -= out
            kept = int((hit["colour"] == "red").sum()) - len(out)
            note |= {"one_way": diff.one_way[key], "red_left_out": len(out), "red_a_spot_may_open": kept}
        elif key in diff.both_ways:
            note["both_ways"] = diff.both_ways[key]
        reach.add(sorted(tlids), reason)
        reach.notes.setdefault(notes, {})[name] = note

    for lid, why in diff.places.items():
        hit = lots[(place == lid) | place.str.startswith(lid + "/")]
        reached(lid, f"place:{lid}", hit, "places", lid, why)
    zone = lots["zone"].map(_norm_zone)
    for (lid, z), why in diff.zones.items():
        here = (place == lid) | place.str.startswith(lid + "/")
        hit = lots[here & (zone == _norm_zone(z))]
        if not len(hit) and "new zone" not in why and "removed" not in why and here.any():
            # No lot carries the zone under that spelling: take the place, not a guess.
            hit = lots[here]
            why += " (no lot under that zone name: the whole place)"
        reached((lid, z), f"zone:{lid}:{z}", hit, "zones", f"{lid}:{z}", why)


class Runs:
    """The trace store read for one scope: which lots ran which statements and consumed which keepers."""

    def __init__(self, store: Store, index: SourceIndex, sources: Mapping[str, str]) -> None:
        self.store, self.index = store, index
        self.namer = Naming(index, sources)
        self.size = index.statements // 8 + 1
        self.beneath = {k: set(v) for k, v in store.shared["beneath"].items()}
        self.files = {k: set(v) for k, v in store.shared["files"].items()}
        self.init = _bits(store.shared["init"][0], self.size) if store.shared["init"] else _mask((), self.size)
        #: Statements that ran while a run built its rows; None when no collected run says.
        self.rows = _bits(store.shared["rows"][0], self.size) if store.shared.get("rows") else None
        keepers = self.keepers = index.keepers()
        self.keeper_names: dict[str, set[str]] = defaultdict(set)
        for key, unit in keepers.items():
            self.keeper_names[unit.name].add(key)
        tokens_of: dict[str, set[str]] = {}
        for unit in index.units:
            if unit.name != MODULE:
                tokens_of[unit.key] = set().union(*(s.tokens for s in unit.stmts)) if unit.stmts else set()
        # keeper -> the keepers it leans on: entered beneath it, or named by a unit that ran beneath it.
        self.leans: dict[str, set[str]] = defaultdict(set)
        names = set(self.keeper_names)
        for k in keepers:
            self.leans[k] |= set(store.shared["deps"].get(k, ()))
            for unit in self.beneath.get(k, set()) | {k}:
                for name in tokens_of.get(unit, set()) & names:
                    self.leans[k] |= self.keeper_names[name] - {k}

    def keepers_over(self, units: Iterable[str], same: Iterable[str] = ()) -> set[str]:
        """Every keeper whose kept answer may rest on one of ``units``. ``same`` are keepers the
        set-up probe found holding the same answer under both commits: nothing rests on a change
        beneath them."""
        units = set(units)
        hit = ({k for k, under in self.beneath.items() if under & units} | (units & set(self.keepers))) - set(same)
        grew = True
        while grew:
            grew = False
            for k, on in self.leans.items():
                if k not in hit and on & hit:
                    hit.add(k)
                    grew = True
        return hit

    def reading(self, keepers: Iterable[str]) -> set[int]:
        """Every statement that can read one of ``keepers`` without entering it: a cached function
        answers from its cache with no code run, so the statement that names it is the only sign."""
        out: set[int] = set()
        for key in keepers:
            unit = self.index.by_key.get(key)
            if unit is None or unit.keeper != "cache":
                continue  # any other keeper is entered, and the recorder sees that
            qual = key.split(":", 1)[1]
            out |= self.namer.statements(unit.rel, unit.name, attribute="." in qual)
        return out

    def lots_running(self, masks: Mapping[str, Any], keepers: Mapping[str, set[str]]) -> dict[str, list[str]]:
        """Per lot, the labels whose statements it ran or whose keepers it entered; a stale lot is in."""
        import numpy as np

        union = np.zeros(self.size, dtype=np.uint8)
        labels_of: dict[int, list[str]] = defaultdict(list)
        for label, m in masks.items():
            union |= m
            for g in np.flatnonzero(np.unpackbits(m, bitorder="little")):
                labels_of[int(g)].append(label)
        by_keeper: dict[str, list[str]] = defaultdict(list)
        for label, ks in keepers.items():
            for k in ks:
                by_keeper[k].append(label)
        out: dict[str, list[str]] = {}
        frame = self.store.lots
        for tlid, text, k, stale in zip(frame["TLID"], frame["s"], frame["k"], frame["stale"]):
            why: dict[str, None] = {"stale_trace": None} if stale else {}
            ran = _bits(text, self.size) & union
            if ran.any():
                for g in np.flatnonzero(np.unpackbits(ran, bitorder="little")):
                    why.update(dict.fromkeys(labels_of[int(g)]))
            if by_keeper and k != "[]":
                for entered in json.loads(k):
                    why.update(dict.fromkeys(by_keeper.get(entered, ())))
            if why:
                out[tlid] = list(why)
        return out


def code_reach(diff: CodeDiff, runs: Runs | None, built: Mapping[str, Any] | None, reach: Reach,
               same: Iterable[str] = (), kept_changed: Iterable[str] = (), rows_compared: bool = False) -> None:
    """Map the code diff to lots through the trace store. ``same`` and ``kept_changed`` are the
    no-argument keepers the probe found holding the same, or another, answer under the new commit."""
    reach.everything += diff.everything
    reach.notes["code"] = {"changed_units": len(diff.statements),
                           "names": {f"{rel}:{name}": why for (rel, name, _), why in diff.names.items()},
                           "added": len(diff.added), "removed": len(diff.removed)}
    kept_changed = sorted(kept_changed)
    if runs is not None and kept_changed:
        reach.notes["code"]["kept_answers_changed"] = kept_changed
    if not diff.statements and not diff.names and not kept_changed:
        return
    if runs is None:
        reach.everything.append(
            f"{len(diff.statements)} functions and {len(diff.names)} names changed and there is no trace store to map them"
        )
        return
    index = runs.index
    groups: dict[str, set[int]] = {f"code:{key}": gids for key, gids in diff.statements.items() if gids}
    for (rel, name, attribute) in diff.names:
        named = runs.namer.statements(rel, name, attribute)
        if named:
            groups.setdefault(f"name:{name}", set()).update(named)
    # Code that ran while the worker set itself up reaches every lot, unless
    # the set-up probe ran it too -- then what it built was compared instead.
    probed = _bits(built["statements"], runs.size) if built and built.get("statements") else None
    masks: dict[str, Any] = {}
    keepers: dict[str, set[str]] = {}
    report: dict[str, Any] = {}
    if not rows_compared and runs.rows is None:
        reach.everything.append("the store does not say which code builds the lots' rows, and no --rows-new "
                                "says which rows moved")
    for label, gids in groups.items():
        mask = _mask(gids, runs.size)
        if not rows_compared and runs.rows is not None and (runs.rows & mask).any():
            reach.everything.append(f"{label} runs while the lots' rows are built, and no --rows-new says which rows moved")
        at_setup = runs.init & mask
        if at_setup.any() and (probed is None or (at_setup & ~probed).any()):
            reach.everything.append(f"{label} ran while the worker set itself up, where the probe could not follow it")
        units = {index.unit_of_gid(g)[0].key for g in gids}
        over = runs.keepers_over(units, same)
        consumers: set[int] = set()
        if over:
            keepers[label] = over
            consumers = runs.reading(over)
        masks[label] = mask | _mask(consumers, runs.size) if consumers else mask
        report[label] = {"statements": len(gids), "keepers": sorted(over)}
    for key in kept_changed:
        # A kept answer that differs with no code beneath it changed: the config it reads did.
        over = runs.keepers_over([key])
        keepers[f"kept:{key}"] = over
        masks[f"kept:{key}"] = _mask(runs.reading(over), runs.size)
    for tlid, why in runs.lots_running(masks, keepers).items():
        for reason in why:
            reach.add([tlid], reason)
    reach.notes["code"]["mapped"] = report


def _owners(path: str, files: Mapping[str, set[str]]) -> set[str]:
    """Who read ``path`` (a package-relative file), or listed a directory it sits in."""
    parts = path.split("/")
    wanted = {path} | {"/".join(parts[:i]) + "/" for i in range(len(parts))}
    return {owner for owner, read in files.items() if read & wanted}


def file_reach(paths: Sequence[tuple[str, str]], runs: Runs | None, base_built: Mapping[str, Any] | None,
               reach: Reach, same: Iterable[str] = (), rows_compared: bool = False) -> None:
    """Map changed non-code files of the package: by who read them.

    A file read while the modules import, or while a worker sets itself up,
    is judged by what the two commits then hold (the constants, the kept
    answers, the rules: :data:`PROBE`). A file a keeper reads on first use
    reaches the lots that consume the keeper, unless the probe found its
    answer the same. A file read inside a lot reaches the lots that read it."""
    same = set(same)
    notes = reach.notes.setdefault("files", {"built_at_setup": [], "kept": {}, "unread": [], "per_lot": []})
    probe_files = {k: set(v) for k, v in (base_built or {}).get("files", {}).items()}
    for status, rel in paths:
        at_setup = bool(_owners(rel, {"load": probe_files.get("load", set()) | probe_files.get("import", set())}))
        if at_setup:
            notes["built_at_setup"].append(rel)  # judged by what the two commits build
        if runs is None:
            if not at_setup:
                reach.everything.append(f"{rel} changed and there is no trace store to say who reads it")
            continue
        owners = _owners(rel, runs.files)
        if trace.ROWS in owners and not rows_compared:
            reach.everything.append(f"{rel} is read while the lots' rows are built, and no --rows-new says which rows moved")
        owners.discard(trace.ROWS)
        if INIT in owners and not at_setup:
            reach.everything.append(f"{rel} is read while the worker sets itself up, where the probe could not follow it")
        kept = runs.keepers_over(owners - {INIT} - same) if owners - {INIT} - same else set()
        if kept:
            notes["kept"][rel] = sorted(kept)
            mask = _mask(runs.reading(kept), runs.size)
            for tlid, why in runs.lots_running({f"file:{rel}": mask}, {f"file:{rel}": kept}).items():
                for reason in why:
                    reach.add([tlid], reason)
        readers = [t for t, f in zip(runs.store.lots["TLID"], runs.store.lots["f"]) if f != "[]" and rel in json.loads(f)]
        if readers:
            notes["per_lot"].append(rel)
            reach.add(readers, f"file:{rel}")
        if not owners and not at_setup and not readers:
            notes["unread"].append(rel)


# --- a hand-declared reach (the stop-gap until a traced run exists) ----------------------


def _json(text: Any, empty: Any) -> Any:
    return json.loads(text) if isinstance(text, str) and text.strip() else empty


def _split(text: Any) -> set[str]:
    if isinstance(text, str):
        return {t for t in re.split(r"[,\s]+", text.strip("[]").replace('"', "")) if t}
    return set(text) if isinstance(text, (list, tuple, set)) else set()


def tlid_key(tlid: Any) -> str:
    """One spelling of a TLID: no spaces, no dashes, upper case. Multnomah's ``1N2E20AC  -13300``
    and the ``1N2E20AC13300`` a script writes are the same lot (FOLLOWUPS 296)."""
    return re.sub(r"[\s\-]+", "", str(tlid)).upper()


def match_tlids(listed: Iterable[Any], lots: Any, what: str) -> list[str]:
    """The lots' own TLIDs for a hand-made list, matched in any spelling (:func:`tlid_key`).

    A TLID that names no lot of the table fails the scope. rel21b's declaration
    wrote Multnomah's TLIDs without their spaces; nothing matched them, the
    scope dropped 23,937 of its 39,716 lots without a word and 15 control lots
    moved (FOLLOWUPS 296). A list is either the lots' own or it is refused."""
    own: dict[str, list[str]] = defaultdict(list)
    for t in lots["TLID"]:
        own[tlid_key(t)].append(str(t))
    got: list[str] = []
    unknown: list[str] = []
    for t in listed:
        if not str(t).strip():
            continue
        hit = own.get(tlid_key(t))
        if hit:
            got += hit
        else:
            unknown.append(str(t))
    if unknown:
        raise SystemExit(
            f"{what}: {len(unknown):,} of its TLIDs name no lot of the assign folder (e.g. "
            f"{', '.join(repr(t) for t in unknown[:5])}). A lot the scope cannot name would be left out "
            f"of the scan unseen: fix the list (or pass the assign folder it was read from).")
    return got


def declared_reach(rules: Sequence[Mapping[str, Any]], lots: Any, reach: Reach) -> None:
    """Lots named by hand-written rules over a finished assign folder's columns.

    Each rule is ``{name, where}``; every key of ``where`` must hold:
    ``place`` / ``zone`` (regular expressions), ``colour`` (a list),
    ``reasons_any`` / ``binds_any`` / ``flags_any`` (the lot carries one),
    ``binds_only`` (every bind is one of these, and there is one),
    ``observed_true`` (every fact) / ``observed_any_true`` (one of them) /
    ``observed_not_false`` (facts), ``tlids`` (in any spelling; one that names
    no lot fails, :func:`match_tlids`). What ``rel21-scope.py`` wrote as code,
    as data; nothing checks it but the control sample.
    """
    rows = lots.to_dict("records")
    for rule in rules:
        w = rule.get("where", {})
        place = re.compile(w["place"], re.I) if "place" in w else None
        zone = re.compile(w["zone"], re.I) if "zone" in w else None
        tlids = set(match_tlids(w.get("tlids", ()), lots, f"declared rule {rule.get('name')!r}"))
        hit = []
        for r in rows:
            if place and not place.search(str(r.get("place") or "")):
                continue
            if zone and not zone.search(str(r.get("zone") or "")):
                continue
            if "colour" in w and str(r.get("colour") or "").lower() not in w["colour"]:
                continue
            if tlids and str(r["TLID"]) not in tlids:
                continue
            binds = {b.get("check") for b in _json(r.get("binds"), []) if isinstance(b, dict)}
            if "binds_any" in w and not binds & set(w["binds_any"]):
                continue
            if "binds_only" in w and not (binds and binds <= set(w["binds_only"])):
                continue
            codes = _split(r.get("reasons")) | _split(r.get("if_signed_reasons"))
            if "reasons_any" in w and not codes & set(w["reasons_any"]):
                continue
            if "flags_any" in w and not any(f in str(r.get("flags") or "") for f in w["flags_any"]):
                continue
            seen = _json(r.get("observed"), {})
            if any(seen.get(k) is not True for k in w.get("observed_true", ())):
                continue
            if "observed_any_true" in w and not any(seen.get(k) is True for k in w["observed_any_true"]):
                continue
            if "observed_not_false" in w and all(seen.get(k) is False for k in w["observed_not_false"]):
                continue
            hit.append(r["TLID"])
        reach.add(hit, f"declared:{rule['name']}")
        reach.notes.setdefault("declared", {})[rule["name"]] = len(hit)


# --- the lots, the sample, the outputs ---------------------------------------------------

LOT_COLUMNS = ("TLID", "layer_id", "jurisdiction", "zone", "colour", "triage", "if_signed", "reasons",
               "if_signed_reasons", "binds", "flags", "observed", "fits")
_RANK = {"green": 0, "yellow": 1, "unknown": 2, "red": 3}


def read_lots(path: Path) -> Any:
    """One row per lot from an assign folder (or bridge folder, or a CSV with the same columns):
    ``TLID``, ``place`` (the rules layer), ``zone``, ``colour`` (the best design's) and ``screened``
    (the bridge screened it; assign answers the others without a measurement, and they are never in a scan)."""
    import pandas as pd

    path = Path(path)
    if path.is_dir():
        import pyarrow.parquet as pq

        have = set(pq.read_schema(path / "lots.parquet").names)
        frame = pd.read_parquet(path / "lots.parquet", columns=[c for c in LOT_COLUMNS if c in have])
    else:
        frame = pd.read_csv(path, dtype=str)
    frame = frame[frame["TLID"].notna()].copy()
    frame["TLID"] = frame["TLID"].astype(str).str.rstrip()
    colour = frame["colour"] if "colour" in frame else frame.get("if_signed")
    frame["colour"] = colour.astype(str).str.lower() if colour is not None else "unknown"
    place = frame["layer_id"] if "layer_id" in frame else None
    if place is None or place.isna().all():
        place = frame["jurisdiction"]
    elif "jurisdiction" in frame:
        place = place.where(place.notna(), frame["jurisdiction"])
    frame["place"] = place.astype(str)
    if "screened" in frame:
        frame["screened"] = frame["screened"].astype(str).str.lower().isin(("true", "1"))
    else:
        frame["screened"] = frame["fits"].notna() if "fits" in frame else True
    frame["_rank"] = frame["colour"].map(_RANK).fillna(2)
    frame = frame.sort_values(["TLID", "_rank"], kind="stable").drop_duplicates("TLID", keep="first")
    return frame.drop(columns="_rank").reset_index(drop=True)


def bridged(path: Path | None) -> set[str] | None:
    """The lots a bridge folder's ``lots.parquet`` holds (the lots it screened), or None with no folder.

    The assign answers lots the bridge never screens (outside the UGB,
    institutional land, a county roll RED, a jurisdiction switched off); a
    control lot must be one the bridge screens, or the check cannot compare it."""
    if path is None:
        return None
    import pandas as pd

    file = Path(path) / "lots.parquet" if Path(path).is_dir() else Path(path)
    if not file.is_file():
        raise SystemExit(f"no bridge lots.parquet at {file}")
    return set(pd.read_parquet(file, columns=["TLID"])["TLID"].astype(str).str.rstrip())


def bridge_base_of(assign: Path) -> Path | None:
    """The bridge folder an assign folder was built from (its ``meta.json`` ``bridge_dir``), if it says."""
    meta = Path(assign) / "meta.json"
    if not meta.is_file():
        return None
    doc = json.loads(meta.read_text(encoding="utf-8"))
    value = doc.get("bridge_dir") or (doc.get("assign") or {}).get("bridge_dir")
    return Path(value) if value else None


def control_sample(lots: Any, scope: set[str], *, size: int = CONTROL_LOTS, seed: int = 0) -> list[str]:
    """A random sample of the lots outside ``scope``, by place and colour.

    Half of it (:data:`CONTROL_YELLOW_SHARE`) is drawn from YELLOW lots, the
    lots one finding from GREEN (every GREEN lot is in the scope already:
    :data:`GREEN_GUARD`). The rest is spread
    over every place and colour in proportion, never fewer than
    :data:`CONTROL_FLOOR` from a group that has them. Only lots the bridge
    screens are drawn (assign answers the others without it).
    """
    rng = random.Random(seed)
    rest = lots[~lots["TLID"].isin(scope) & lots["screened"]]
    size = min(size, len(rest))
    if not size:
        return []
    groups: dict[tuple[str, str], list[str]] = {
        key: sorted(g["TLID"]) for key, g in rest.groupby(["place", "colour"], sort=True)
    }
    yellows = sorted(t for (_, colour), ts in groups.items() if colour == "yellow" for t in ts)
    picked = set(rng.sample(yellows, min(len(yellows), int(size * CONTROL_YELLOW_SHARE))))
    left = size - len(picked)
    total = sum(len(ts) for ts in groups.values()) - len(picked)
    for key in sorted(groups):
        pool = [t for t in groups[key] if t not in picked]
        want = min(len(pool), max(CONTROL_FLOOR, math.ceil(left * len(pool) / max(total, 1))))
        picked.update(rng.sample(pool, want))
    return sorted(picked)


def control_size(outside: int, *, declared: bool = False) -> int:
    """How many control lots: enough that a miss rate of 1 lot in 1,000 is seen 19 times in 20
    (``1 - 0.999**3000 = 0.95``), twice that when the reach was declared by hand."""
    return min(outside, CONTROL_LOTS * (CONTROL_DECLARED_FACTOR if declared else 1))


def full_due(log: Sequence[Mapping[str, Any]], *, now: datetime | None = None) -> list[str]:
    """Why a full re-screen is owed, from the scoped scans since the last full one; empty when it is not.

    ``log`` is the store's ``meta.json`` ``scopes``: one entry per ``scope``
    run, with ``kind`` and, once ``check`` has run, ``control_moves``. An
    entry with ``sweep`` screened every lot, asleep or on hold; the sweep is
    owed :data:`flats.ingest.sleep.SWEEP_DAYS` days after the last one.
    """
    from flats.ingest.sleep import SWEEP_DAYS

    why: list[str] = []
    since: list[Mapping[str, Any]] = []
    for entry in log:
        since = [] if entry.get("kind") == "full" and entry.get("screened") else [*since, entry]
    if any(e.get("control_moves") for e in since):
        why.append("a control sample moved: a scope missed lots")
    if any(e.get("declared") for e in since):
        why.append("a scope was declared by hand, with only its control sample to check it")
    if len(since) >= FULL_AFTER_SCANS:
        why.append(f"{len(since)} scoped scans since the last full one (limit {FULL_AFTER_SCANS})")
    first = next((e.get("at") for e in since if e.get("at")), None)
    if first:
        age = ((now or datetime.now(timezone.utc)) - datetime.fromisoformat(first)).days
        if age >= FULL_AFTER_DAYS:
            why.append(f"the first scoped scan since the last full one is {age} days old (limit {FULL_AFTER_DAYS})")
    swept = [e for e in log if e.get("sweep") and e.get("at")]
    first_ever = next((e.get("at") for e in log if e.get("at")), None)
    last_sweep = swept[-1]["at"] if swept else first_ever
    if last_sweep:
        age = ((now or datetime.now(timezone.utc)) - datetime.fromisoformat(last_sweep)).days
        if age >= SWEEP_DAYS:
            why.append(f"no sweep of every lot (sleeping and on-hold lots included) for {age} days (limit {SWEEP_DAYS})")
    return why


def _reason_kind(reason: str) -> str:
    """A reason's family, for the dashboard: ``code:quadfit.py:fire_checked`` -> ``code``."""
    return reason.split(":", 1)[0]


def write_scope(out: Path, lots: Any, reach: Reach, control: Sequence[str], *, base: str, new: str,
                declared: bool, asleep: tuple[Mapping[str, str], Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """Write the scope files; ``asleep`` is :meth:`flats.ingest.sleep.Asleep.skipped`'s
    answer, the lots every list leaves out (``asleep.txt``) and their counts."""
    import csv

    from flats.ingest import sleep

    out.mkdir(parents=True, exist_ok=True)
    skipped, slept = asleep if asleep is not None else ({}, None)
    every = set(lots.loc[lots["screened"], "TLID"])
    named = set(lots["TLID"])
    stray = sorted(t for t in reach.lots if t not in named)
    if stray:
        # A reached lot the table does not hold is in no scan: say so rather than drop it unseen.
        reach.notes["not_in_lots"] = {"lots": len(stray), "e.g.": stray[:10]}
    known = every - set(skipped)
    full = bool(reach.everything)
    scope = sorted(known) if full else sorted(t for t in reach.lots if t in known)
    control = [] if full else [t for t in control if t not in skipped]
    left = set() if full else reach.left_out & known
    from_left = [t for t in control if t in left]
    (out / ONE_WAY_FILE).write_text("".join(f"{t}\n" for t in from_left), encoding="utf-8")
    sleep.write(out, {t: w for t, w in skipped.items()})
    (out / "scope.txt").write_text("".join(f"{t}\n" for t in scope), encoding="utf-8")
    (out / "control.txt").write_text("".join(f"{t}\n" for t in control), encoding="utf-8")
    (out / "scan.txt").write_text("".join(f"{t}\n" for t in sorted(set(scope) | set(control))), encoding="utf-8")
    about = lots.set_index("TLID")[["place", "zone", "colour"]].to_dict("index")
    with (out / "scope.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["TLID", "place", "zone", "colour", "in", "reasons"])
        for t in scope:
            a = about[t]
            w.writerow([t, a["place"], a["zone"], a["colour"], "scope",
                        " ".join(reach.lots.get(t, ())) or EVERYTHING])
        for t in control:
            a = about[t]
            w.writerow([t, a["place"], a["zone"], a["colour"], "control", "control:one_way" if t in left else "control"])
    if full:
        reasons: Counter[str] = Counter({EVERYTHING: len(scope)})
    else:
        reasons = Counter(_reason_kind(r) for t in scope for r in reach.lots[t])
    if control:
        reasons["control"] = len(control)
    summary = {
        "lots": len(set(scope) | set(control)),
        "kind": "full" if full else "scoped",
        "reasons": dict(reasons.most_common()),
        "scope": len(scope),
        "control_sample": len(control),
        "one_way_left_out": len(left),
        "yellow_guard_alone": 0 if full else sum(1 for t in scope if reach.lots[t] == [YELLOW_GUARD]),
        "of": len(every),
        "base": base,
        "new": new,
        "declared": declared,
        "why_full": reach.everything,
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        **({"asleep": dict(slept), "sweep": bool(slept.get("sweep"))} if slept is not None else {}),
    }
    (out / "scope.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    detail = Counter(r for t in scope for r in reach.lots.get(t, ()))
    (out / "reach.json").write_text(
        json.dumps({**summary, "by_reason": dict(detail.most_common()),
                    "one_way": {"left_out": len(left), "control_from_left_out": len(from_left),
                                "by_change": {r: len(ts & left) for r, ts in sorted(reach.left.items())}},
                    "notes": reach.notes}, indent=2, default=sorted),
        encoding="utf-8",
    )
    return summary


# --- the commands -----------------------------------------------------------------------

#: Paths outside the package whose change moves the lots' rows, not the screen: the quadfit stage.
QUADFIT_PATHS = ("Lot Analysis/",)
PACKAGES_PATHS = ("uv.lock", "pyproject.toml")


def scope(
    repo: Path, base: str, new: str, lots: Any, *, store: Store | None = None, on: str | None = None,
    declared: Sequence[Mapping[str, Any]] = (), declared_lots: Mapping[str, Iterable[str]] | None = None,
    rows: tuple[Any, Any] | None = None,
    inputs: Sequence[str] = (), input_lots: Iterable[str] | None = None, work: Path | None = None,
    packages_same: bool = False, python: str | None = None, log: Any = print, prober: Any = None,
    yellow_guard: bool = True, bridge: set[str] | None = None,
) -> Reach:
    """Every lot the change from ``base`` to ``new`` can reach (see the module docstring).

    ``bridge`` is the lots the base bridge screened (:func:`bridged`): the yellow guard takes no other,
    because a YELLOW the assign answers alone (a city with no rules here) never meets the changed code."""
    import tempfile

    reach = Reach()
    paths = changed_paths(repo, base, new)
    inside = [(s, p[len(PACKAGE) + 1:]) for s, p in paths if p.startswith(PACKAGE + "/")]
    code = [p for _, p in inside if p.endswith(".py") and not p.startswith("tests/") and p not in trace.TOOLING]
    data = [(s, p) for s, p in inside if not p.endswith((".py", ".pyc")) and not p.startswith("tests/")]
    # quadfit's own tests screen nothing: a change to one alone reaches no lot.
    quadfit = [p for _, p in paths if p.startswith(QUADFIT_PATHS) and not p.endswith(".md") and "/tests/" not in p]
    reach.notes["changed"] = {"code_files": len(code), "data_files": len(data), "quadfit_files": quadfit}
    log(f"reach: {base[:10]}..{new[:10]}: {len(code)} code files, {len(data)} other package files, "
        f"{len(quadfit)} quadfit files changed")
    if any(p in PACKAGES_PATHS for _, p in paths) and not packages_same:
        reach.everything.append("the package lock changed (pass --packages-same when the installed packages did not)")
    if quadfit and rows is None:
        reach.everything.append("quadfit's own files changed and no --rows-base/--rows-new says which rows moved")
    for name in inputs:
        if input_lots is None:
            reach.everything.append(f"the input '{name}' changed and no --input-lots says which lots it touches")
    if input_lots is not None:
        reach.add(match_tlids(input_lots, lots, "--input-lots"), "input")
    if rows is not None:
        moved, gone = rows_changed(*rows)
        reach.add(sorted(moved), "row")
        reach.notes["rows"] = {"changed_or_new": len(moved), "gone": len(gone)}

    base_src, new_src = sources_at(repo, base), sources_at(repo, new)
    base_index, new_index = SourceIndex(base_src), SourceIndex(new_src)
    diff = code_diff(base_index, new_index, base_src, new_src)
    code_moved = code_changed(diff)  # before the set-up probe adds the names config alone moved
    runs = None
    if store is not None and not store.empty:
        if store.meta.get("table") != base_index.digest():
            held = store.meta.get("commit")
            log(f"reach: the store holds records of {str(held)[:10]}; carrying them to {base[:10]}")
            stale = store.carry(SourceIndex(sources_at(repo, held)), base_index)
            reach.notes["carried"] = {"from": held, "stale_lots": stale}
        runs = Runs(store, base_index, base_src)
        reach.notes["store"] = {"lots": len(store.lots), "untraced": int((~lots["TLID"].isin(set(store.lots["TLID"]))).sum())}

    built_base = built_new = None
    same: set[str] = set()
    kept_changed: set[str] = set()
    if code or data:
        with tempfile.TemporaryDirectory(dir=work) as tmp:
            log("reach: loading what each commit builds at set-up (two probes, about a minute each)")
            prober = prober or probe
            built_base = prober(export(repo, base, Path(tmp) / "base"), on=on, record=True, python=python)
            built_new = prober(export(repo, new, Path(tmp) / "new"), on=on, python=python)
        if built_base.get("table") != base_index.digest():
            reach.everything.append("the probe numbered the base commit's statements differently from this tool")
        lapsed = oneway.lapsed(new_src)
        if lapsed:
            reach.notes["one_way_lapsed"] = lapsed
            for name, why in lapsed.items():
                log(f"reach: the one-way declaration '{name}' no longer matches the code and is not used: {why}")
        for side, got in (("base", built_base), ("new", built_new)):
            if got.get("one_way_failed"):
                reach.notes.setdefault("one_way_unread", {})[side] = got["one_way_failed"]
                log(f"reach: the {side} commit's rules gave no direction ({got['one_way_failed']}): every edit counts as both ways")
        built_reach(built_diff(built_base, built_new, [g for g in oneway.GROUPS if g.name not in lapsed]), lots, reach)
        # What config read at import or on first use turned into: a constant that holds
        # something else is a changed name; a kept answer that differs moves its consumers.
        before, after = built_base.get("consts", {}), built_new.get("consts", {})
        for key in sorted(set(before) & set(after)):
            if before[key] != after[key]:
                rel, _, qual = key.partition(":")
                diff.names.setdefault((rel, qual.split(".")[-1], "." in qual), "holds something else once loaded")
        before, after = built_base.get("kept", {}), built_new.get("kept", {})
        for key in sorted(set(before) & set(after)):
            if before[key].startswith("<") or after[key].startswith("<"):
                continue  # the probe could not call it (it wants inputs): neither excused nor blamed
            (same if before[key] == after[key] else kept_changed).add(key)
    code_reach(diff, runs, built_base, reach, same, kept_changed, rows_compared=rows is not None)
    if data:
        file_reach(data, runs, built_base, reach, same, rows_compared=rows is not None)
    if declared or declared_lots:
        # A hand-declared reach stands in for the code and files the store could not map.
        reach.everything = [w for w in reach.everything if "no trace store" not in w]
        declared_reach(declared, lots, reach)
        for name, tlids in (declared_lots or {}).items():
            listed = list(tlids)
            n = reach.add(match_tlids(listed, lots, f"--declared-lots {name}"), f"declared:{name}")
            reach.notes.setdefault("declared", {})[name] = n
            reach.notes.setdefault("declared_listed", {})[name] = len(listed)
    if runs is not None:
        untraced = lots[~lots["TLID"].isin(set(store.lots["TLID"]))]["TLID"]
        if (code or data) and len(untraced):
            reach.add(untraced, "untraced")
    reach.add(lots.loc[(lots["colour"] == "green") & lots["screened"], "TLID"], GREEN_GUARD)
    reach.notes[YELLOW_GUARD] = ("off (--no-yellow-guard)" if not yellow_guard else
                                 "on: the screen's code changed" if code_moved else "not needed: no code changed")
    if yellow_guard and code_moved:
        met = lots["screened"] if bridge is None else lots["screened"] & lots["TLID"].isin(bridge)
        reach.add(lots.loc[lots["colour"].isin(("yellow", "unknown")) & met, "TLID"], YELLOW_GUARD)
    return reach


def check(scope_dir: Path, base: Path, partial: Path) -> dict[str, Any]:
    """Compare every control lot's rows in ``partial`` with ``base``'s; a difference is a scope miss.

    ``moved`` holds every control lot with any column changed, ``answer_moves``
    those whose answer changed (:data:`VERDICT_COLUMNS`). A lot a one-way edit
    left out (:data:`ONE_WAY_FILE`) may gain the new rule in its working; only
    a better answer is a miss there, and those are ``one_way_moves``."""
    import pandas as pd

    control = {t.strip() for t in (scope_dir / "control.txt").read_text(encoding="utf-8").splitlines() if t.strip()}
    file = scope_dir / ONE_WAY_FILE
    one_way = {t.strip() for t in file.read_text(encoding="utf-8").splitlines() if t.strip()} if file.is_file() else set()
    a = pd.read_parquet(base / "lots.parquet")
    b = pd.read_parquet(partial / "lots.parquet")
    for frame in (a, b):
        frame["_t"] = frame["TLID"].astype(str).str.rstrip()
    # A control lot the base bridge never screened (assign answered it without
    # a measurement) has nothing to compare: it is set aside, not a failure.
    outside = control - set(a["_t"])
    control = control - outside
    a, b = a[a["_t"].isin(control)], b[b["_t"].isin(control)]
    shared = [c for c in a.columns if c in b.columns and c != "_t"]
    left = {(r["_t"], r.get("design")): r for r in a.to_dict("records")}
    right = {(r["_t"], r.get("design")): r for r in b.to_dict("records")}

    def same(x: Any, y: Any) -> bool:
        if x is None or y is None or (isinstance(x, float) and x != x) or (isinstance(y, float) and y != y):
            return (x is None or x != x) and (y is None or y != y)
        return x == y if not hasattr(x, "tolist") else x.tolist() == getattr(y, "tolist", lambda: y)()

    moves = []
    ran = {k[0] for k in right}
    for key in sorted((k for k in set(left) | set(right) if k[0] in ran), key=str):
        if key not in left or key not in right:
            moves.append({"TLID": key[0], "design": key[1], "columns": "rows " + ("gained" if key not in left else "lost")})
            continue
        cols = [c for c in shared if not same(left[key][c], right[key][c])]
        if cols:
            moves.append({"TLID": key[0], "design": key[1], "columns": " ".join(cols),
                          "before": str(left[key].get("colour")), "after": str(right[key].get("colour")),
                          "answer": oneway.loosened(left[key], right[key], ONE_WAY_COLUMNS) if key[0] in one_way
                          else bool(set(cols) & set(VERDICT_COLUMNS)),
                          **({"one_way": True} if key[0] in one_way else {})})
    unscreened = sorted(control - ran)
    return {"control": len(control), "not_in_base": sorted(outside), "moved": moves, "not_screened": unscreened,
            "answer_moves": [m for m in moves if m.get("answer", True)],
            "one_way": len(control & one_way),
            "one_way_moves": [m for m in moves if m["TLID"] in one_way and m.get("answer", True)]}


def main(argv: Sequence[str] | None = None) -> int:
    import argparse

    import pandas as pd

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sc = sub.add_parser("scope", help="the lots a change can reach, and the control sample")
    sc.add_argument("--base", required=True, help="the commit the last run screened with")
    sc.add_argument("--new", required=True, help="the commit to screen")
    sc.add_argument("--assign", type=Path, required=True, help="the last finished assign folder (or a lots CSV)")
    sc.add_argument("--store", type=Path, help="the trace store (reach collect)")
    sc.add_argument("--out", type=Path, required=True)
    sc.add_argument("--repo", type=Path, default=Path.cwd())
    sc.add_argument("--law-on", help="the date whose law the run applies (default: today's)")
    sc.add_argument("--declared", type=Path, action="append", default=[], help="a YAML list of hand-written reach rules")
    sc.add_argument("--declared-lots", type=Path, action="append", default=[],
                    help="a hand-made scope list, one TLID a line (what a script like rel21-scope.py wrote)")
    sc.add_argument("--rows-base", type=Path, help="the last run's rows.parquet (default: the store's)")
    sc.add_argument("--rows-new", type=Path, help="rows.parquet of a --rows-only pass with the new code and inputs")
    sc.add_argument("--input", action="append", default=[], help="a worker-side input that changed (dem, roads, ...)")
    sc.add_argument("--input-lots", type=Path, help="one TLID a line: the lots the changed inputs touch")
    sc.add_argument("--packages-same", action="store_true")
    sc.add_argument("--no-yellow-guard", action="store_true",
                    help="leave out the YELLOW lots nothing else reaches, even when the screen's code changed")
    sc.add_argument("--sample", type=int, help="control sample size (default by rule)")
    sc.add_argument("--bridge-base", type=Path,
                    help="the base run's bridge folder: the control is drawn only from lots it screened "
                         "(default: the assign meta.json's bridge_dir)")
    sc.add_argument("--seed", type=int, default=0)
    fu = sub.add_parser("full", help="a full scan that still leaves out the sleeping and on-hold lots (asleep.txt)")
    fu.add_argument("--assign", type=Path, required=True, help="the last finished assign folder")
    fu.add_argument("--out", type=Path, required=True)
    fu.add_argument("--store", type=Path, help="the trace store, whose log records the full scan (and the sweep)")
    for p in (sc, fu):
        p.add_argument("--sweep", action="store_true",
                       help="the quarterly sweep: screen every lot, sleeping and on hold included (FOLLOWUPS 293)")
        p.add_argument("--occupancy", type=Path, help="the occupancy build (default: the one the assign's meta.json names)")
        p.add_argument("--church", type=Path, help="the church reading (default: the assign's)")
        p.add_argument("--normalized", type=Path, help="the lot table (default: the assign's)")
    ck = sub.add_parser("check", help="after the scan: did any control lot move?")
    ck.add_argument("--scope", type=Path, required=True)
    ck.add_argument("--base", type=Path, required=True, help="the base run's bridge folder")
    ck.add_argument("--partial", type=Path, required=True, help="the scoped run's bridge folder")
    ck.add_argument("--answers-only", action="store_true",
                    help="fail only when a control lot's answer changed (the default for a hand-declared reach)")
    co = sub.add_parser("collect", help="take a traced run's records into the store")
    co.add_argument("--bridge", type=Path, required=True)
    co.add_argument("--store", type=Path, required=True)
    co.add_argument("--commit", required=True, help="the commit the run screened with")
    co.add_argument("--repo", type=Path, default=Path.cwd())
    args = ap.parse_args(argv)

    if args.cmd == "collect":
        store = Store(args.store)
        index = SourceIndex(sources_at(args.repo, args.commit))
        if not store.empty and store.meta.get("table") != index.digest():
            stale = store.carry(SourceIndex(sources_at(args.repo, store.meta["commit"])), index)
            print(f"reach: carried the store from {store.meta['commit'][:10]} to {args.commit[:10]}; {stale:,} lots stale")
        parts = sorted((args.bridge / "parts" / "trace").glob("*.parquet"))
        if not parts:
            raise SystemExit(f"{args.bridge / 'parts' / 'trace'} holds no records: the run was not started with "
                             f"{trace.ENV}=1")
        got = store.collect(pd.concat([pd.read_parquet(p) for p in parts], ignore_index=True), index, args.commit,
                            str(args.bridge))
        if (args.bridge / "rows.parquet").is_file():
            store.collect_rows(pd.read_parquet(args.bridge / "rows.parquet"))
        if (args.bridge / trace.ROWS_FILE).is_file():
            pool = json.loads((args.bridge / trace.ROWS_FILE).read_text(encoding="utf-8"))
            if pool["t"] == index.digest():
                store.collect_pool(trace.ROWS, pool["s"], index.statements)
                store.shared["files"][trace.ROWS] = sorted(set(store.shared["files"].get(trace.ROWS, ())) | set(pool["f"]))
        store.save()
        print(f"reach: {got['lots']:,} records taken from {args.bridge}; the store holds {got['held']:,} lots")
        return 0

    if args.cmd == "check":
        got = check(args.scope, args.base, args.partial)
        summary_path = args.scope / "scope.json"
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        answers_only = args.answers_only or bool(summary.get("declared"))
        failing = got["answer_moves"] if answers_only else [
            m for m in got["moved"] if m.get("answer", True) or not m.get("one_way")]
        summary["control_moves"] = len(failing)
        summary["control_rows_changed"] = len(got["moved"])
        summary["control_answer_moves"] = len(got["answer_moves"])
        summary["control_one_way_moves"] = len(got["one_way_moves"])
        summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        (args.scope / "control_moves.json").write_text(json.dumps(got, indent=2, default=str), encoding="utf-8")
        if got["not_in_base"]:
            print(f"reach: {len(got['not_in_base']):,} control lots are not in the base bridge (never screened); set aside")
        if got["not_screened"]:
            print(f"reach: {len(got['not_screened']):,} control lots were not screened: the scan did not use scan.txt")
            return 2
        if got["one_way_moves"]:
            print(f"ONE-WAY MISS: {len(got['one_way_moves']):,} of {got['one_way']:,} control lots left out as RED "
                  f"answered better (e.g. {', '.join(m['TLID'] for m in got['one_way_moves'][:5])}): a direction in "
                  f"flats/ingest/oneway.py is wrong.")
        if failing:
            print(f"SCOPE MISS: {len(got['moved']):,} of {got['control']:,} control lots changed "
                  f"({len(got['answer_moves']):,} changed their answer). The scope missed lots it should hold: "
                  f"do not splice. Read {args.scope / 'control_moves.json'}, then run the full scan.")
            return 2
        print(f"reach: none of the {got['control']:,} control lots changed"
              + (f" its answer ({len(got['moved']):,} changed in their working only)" if got["moved"] else ""))
        return 0

    from flats.ingest import sleep

    asleep = sleep.read(args.assign, occupancy=args.occupancy, church=args.church, normalized=args.normalized)
    if args.cmd == "full":
        lots = read_lots(args.assign)
        reach = Reach(everything=["a full scan (reach full)"])
        skipped, slept = asleep.skipped(sweep=args.sweep)
        summary = write_scope(args.out, lots, reach, [], base="", new="", declared=False, asleep=(skipped, slept))
        print(f"reach: full{' sweep' if args.sweep else ''}: {summary['lots']:,} lots to screen of {summary['of']:,}; "
              f"{slept['slept']:,} sleeping and {slept['on_hold_skipped']:,} on hold left out -> "
              f"{args.out / sleep.ASLEEP_FILE} (the bridge's --asleep)")
        if args.store is not None and (args.store / "meta.json").is_file():
            store = Store(args.store)
            store.meta.setdefault("scopes", []).append(
                {k: summary[k] for k in ("kind", "lots", "base", "new", "declared", "at")} | {"sweep": bool(args.sweep)})
            (store.root / "meta.json").write_text(json.dumps(store.meta, indent=2), encoding="utf-8")
        return 0

    lots = read_lots(args.assign)
    store = Store(args.store) if args.store else None
    declared: list[Mapping[str, Any]] = []
    for path in args.declared:
        import yaml

        declared += yaml.safe_load(path.read_text(encoding="utf-8")) or []
    rows = None
    if args.rows_new:
        before = pd.read_parquet(args.rows_base) if args.rows_base else (store.rows if store is not None else None)
        if before is None:
            raise SystemExit("--rows-new needs --rows-base, or a store that has collected a run's rows.parquet")
        rows = (before, pd.read_parquet(args.rows_new))
    listed = None
    if args.input_lots:
        listed = [t.strip() for t in args.input_lots.read_text(encoding="utf-8").splitlines() if t.strip()]
    by_hand = {p.stem: [t.strip() for t in p.read_text(encoding="utf-8").splitlines() if t.strip()]
               for p in args.declared_lots}
    base_bridge = args.bridge_base or (bridge_base_of(args.assign) if args.assign.is_dir() else None)
    if base_bridge is not None and not base_bridge.exists():
        raise SystemExit(f"the base bridge {base_bridge} is not there: pass --bridge-base")
    screened = bridged(base_bridge)
    reach = scope(args.repo, args.base, args.new, lots, store=store, on=args.law_on, declared=declared,
                  declared_lots=by_hand, rows=rows, inputs=args.input, input_lots=listed,
                  packages_same=args.packages_same, yellow_guard=not args.no_yellow_guard, bridge=screened)
    declared = declared or list(by_hand)
    skipped, slept = asleep.skipped(reach.lots, sweep=args.sweep)
    # The control sample is drawn from lots a scan would screen: a lot the base
    # bridge never screened, or one left out asleep, is not one.
    drawable = lots[~lots["TLID"].isin(set(skipped)) & lots["screened"]]
    if screened is not None:
        drawable = drawable[drawable["TLID"].isin(screened)]
    else:
        print("reach: no base bridge known (--bridge-base): the control is drawn from the assign's screened lots")
    known = set(drawable["TLID"])
    in_scope = set(reach.lots) & known
    size = args.sample if args.sample is not None else control_size(len(known - in_scope), declared=bool(declared))
    control = [] if reach.everything else control_sample(drawable, in_scope, size=size, seed=args.seed)
    if control:
        left = {r: ts - set(reach.lots) for r, ts in reach.left.items()}
        control += oneway.control(left, control, known, size=min(size, oneway.CONTROL_LOTS), seed=args.seed)
    summary = write_scope(args.out, lots, reach, control, base=args.base, new=args.new, declared=bool(declared),
                          asleep=(skipped, slept))
    print(f"reach: {summary['kind']}: {summary['lots']:,} lots to screen of {summary['of']:,} "
          f"({summary['scope']:,} reached, {summary['control_sample']:,} control) -> {args.out / 'scan.txt'}")
    for reason, n in summary["reasons"].items():
        print(f"  {reason:<12}{n:>9,}")
    for why in summary["why_full"]:
        print(f"  FULL: {why}")
    print(f"  yellow guard {reach.notes[YELLOW_GUARD]}; {summary['yellow_guard_alone']:,} lots are in for it alone")
    if reach.left:
        print(f"  one-way: {summary['one_way_left_out']:,} RED lots left out of {len(reach.left):,} edits that can only "
              f"tighten (reach.json one_way)")
    if reach.notes.get("not_in_lots"):
        print(f"  WARNING: {reach.notes['not_in_lots']['lots']:,} reached lots are not in the assign folder "
              f"(e.g. {reach.notes['not_in_lots']['e.g.'][:3]}): they are in no scan (reach.json notes.not_in_lots)")
    print(f"  asleep: {slept['slept']:,} sleeping reds left out ({slept['woke']:,} woken by the change), "
          f"{slept['on_hold_skipped']:,} on hold left out" + (" -- the sweep: none left out" if args.sweep else ""))
    if store is not None:
        store.meta.setdefault("scopes", []).append(
            {k: summary[k] for k in ("kind", "lots", "base", "new", "declared", "at")} | {"sweep": bool(args.sweep)})
        if (store.root / "meta.json").is_file():
            (store.root / "meta.json").write_text(json.dumps(store.meta, indent=2), encoding="utf-8")
        for why in full_due(store.meta["scopes"]):
            print(f"FULL RE-SCREEN DUE: {why}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
