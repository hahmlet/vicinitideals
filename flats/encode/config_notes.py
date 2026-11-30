"""Find config comments that say a field is not encoded when it is.

A jurisdiction file explains itself in comments, and some of those comments
are claims about the file rather than about the code: "NOT ENCODED:
`front_lot_line_through`", "the 18.920 spacing is NOT ENCODED", "the code
names none". They are true the day they are written and somebody else
falsifies them by doing their job -- encode the field and the sentence stays,
telling the next reader there is nothing here to look at. The completeness
check of 2026-11 found eight (FOLLOWUPS 232: Tigard vision clearance and
driveway spacing, Tualatin's front lot line and Table 75-1, Canby's corner
front and street, Gladstone's MR list), each by reading.

This asks the one question a machine can: a comment that denies encoding and
names a field by its key, in a scope (the layer's defaults, or one zone) that
SETS that field. It does not judge the sentence. A note that says the field
is set and something beside it is not ("`front_lot_line_corner` is encoded;
the 15-foot relief is not encoded") is read clause by clause, and a clause
that names the field and also says it is held ("now", "is encoded", "until")
is somebody who already came back to it.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import yaml

from flats.rules.fields import FIELDS

#: A clause that says something is not in the encoding.
DENIES = re.compile(
    r"\bnot\s+(?:encoded|checked)\b|\bnothing\s+(?:encodes|measures|checks|draws)\b"
    r"|\bencodes\s+nothing\b",
    re.I,
)
#: A clause that says it has been put right.
REPAIRED = re.compile(
    r"\b(?:until|was|used to|earlier|formerly|corrected|now (?:is |are )?encoded|is encoded)\b", re.I
)
#: A key-shaped word: ``front_lot_line_through``, `setback_rear_ft`.
_KEY = re.compile(r"`?\b([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\b`?")
#: Characters either side of the denial a field name may stand in.
REACH = 40
#: Where one clause ends and the next begins.
_CLAUSE = re.compile(r"(?<=[.;])\s+|\s+--\s+|\s+—\s+")


@dataclass(frozen=True)
class FalseNote:
    path: str
    line: int
    field: str
    scope: str
    text: str

    def __str__(self) -> str:
        return f"{self.path}#L{self.line}: {self.field} is set in {self.scope}: {self.text}"


def _comment(line: str) -> tuple[int, str] | None:
    """A whole-line comment's indentation and text, or None."""
    stripped = line.lstrip()
    if not stripped.startswith("#"):
        return None
    return len(line) - len(stripped), stripped.lstrip("#").strip()


def _scopes(lines: list[str]) -> list[str | None]:
    """The scope each line sits in: "defaults", "zones/<zone>", or None."""
    out: list[str | None] = []
    top: str | None = None
    zone: str | None = None
    for line in lines:
        if line and not line[0].isspace() and not line.startswith("#"):
            top = line.split(":", 1)[0].strip()
            zone = None
        elif top == "zones" and re.match(r"^  [^\s#-][^:]*:", line):
            zone = line.split(":", 1)[0].strip().strip("'\"")
        if top == "defaults":
            out.append("defaults")
        elif top == "zones" and zone is not None:
            out.append(f"zones/{zone}")
        else:
            out.append(None)
    return out


def _sentences(lines: list[str], start: int) -> tuple[str, int]:
    """The comment run starting at ``start``: its text and its last index."""
    parts: list[str] = []
    indent = None
    j = start
    while j < len(lines):
        c = _comment(lines[j])
        if c is None or (indent is not None and c[0] != indent) or not c[1]:
            break
        indent = c[0] if indent is None else indent
        parts.append(c[1])
        j += 1
    return " ".join(parts), j - 1


def _note_values(lines: list[str]) -> Iterator[tuple[int, int, str]]:
    """A ``note:`` value's text: ``(first index, last index, text)``.

    Tualatin's clear-vision row carried "The 200 ft Table 75-1 spacing is
    not checked." as its ``note:`` value, not a comment, long after the
    spacing was checked in driveway_spacing.yaml (FOLLOWUPS 232).
    """
    for i, line in enumerate(lines):
        m = re.match(r"^(\s*)note:\s*(.*)$", line)
        if m is None:
            continue
        depth = len(m.group(1))
        parts = [m.group(2).strip(" >|-\"'")]
        j = i + 1
        while j < len(lines) and lines[j].strip() and (
            len(lines[j]) - len(lines[j].lstrip()) > depth
        ):
            parts.append(lines[j].strip())
            j += 1
        yield i, j - 1, " ".join(p for p in parts if p)


def _topics(layer_id: str, data: dict) -> list[tuple[re.Pattern[str], str]]:
    """The checks this layer holds outside its zones, as (wording, where).

    A field is not the only thing a note can deny: Tigard said vision
    clearance and its 18.920 driveway spacing were NOT ENCODED, and that
    "nothing measures street class", after `clear_vision` and
    driveway_spacing.yaml (with Tigard's TSP map) held all three.
    """
    out: list[tuple[re.Pattern[str], str]] = []
    if data.get("clear_vision"):
        out.append((re.compile(r"\b(?:vision clearance|clear vision)\b", re.I), "clear_vision"))
    spacing = _driveway_spacing().get(layer_id)
    if spacing:
        out.append((
            re.compile(r"\b(?:driveway|access)\s+spacing\b|\bTable 75-1\b", re.I),
            "driveway_spacing.yaml",
        ))
        if spacing.get("map"):
            out.append((
                re.compile(r"\bstreet class(?:ification)?\b", re.I),
                f"driveway_spacing.yaml map {spacing['map']}",
            ))
    return out


_SPACING: dict[str, dict] | None = None


def _driveway_spacing() -> dict[str, dict]:
    global _SPACING
    if _SPACING is None:
        path = Path(__file__).resolve().parents[1] / "config" / "driveway_spacing.yaml"
        _SPACING = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get(
            "jurisdictions"
        ) or {}
    return _SPACING


def _layer_id(path: Path) -> str:
    parts = path.with_suffix("").parts
    return "/".join(parts[parts.index("jurisdictions") + 1 :]) if "jurisdictions" in parts else ""


def false_notes(path: Path) -> Iterator[FalseNote]:
    """Every note in ``path`` that denies encoding what its scope holds."""
    text = path.read_text(encoding="utf-8")
    data = yaml.safe_load(text) or {}
    lines = text.splitlines()
    scopes = _scopes(lines)
    defaults = data.get("defaults") or {}
    zones = data.get("zones") or {}
    topics = _topics(_layer_id(path), data)

    runs: list[tuple[int, str]] = []
    i = 0
    while i < len(lines):
        if _comment(lines[i]) is None:
            i += 1
            continue
        run, last = _sentences(lines, i)
        if last < i:  # a bare "#"
            i += 1
            continue
        runs.append((i, run))
        i = last + 1
    runs += [(first, run) for first, _, run in _note_values(lines)]

    for first, run in sorted(runs):
        scope = scopes[first]
        if scope == "defaults":
            held = set(defaults)
        elif scope is not None:
            held = set(zones.get(scope.removeprefix("zones/")) or {})
        else:
            held = set()
        for clause in _CLAUSE.split(run):
            denial = DENIES.search(clause)
            if denial is None or REPAIRED.search(clause):
                continue
            if re.match(r"\s+here\b", clause[denial.end() :]):
                # "the 25 ft corner-to-driveway spacing is not checked here":
                # a row saying what IT does not do (Sherwood clear vision).
                continue
            # What the denial is about: named just after it ("NOT ENCODED:
            # `front_lot_line_through`") or just before it ("the spacing is
            # not checked"), not anywhere in a long clause.
            near = clause[max(0, denial.start() - REACH) : denial.end() + REACH]
            found = [n for n in _KEY.findall(near) if n in FIELDS and n in held]
            found += [where for wording, where in topics if wording.search(near)]
            for name in found:
                yield FalseNote(
                    path=path.as_posix(),
                    line=first + 1,
                    field=name,
                    scope=scope or "file",
                    text=clause[:160],
                )


def audit(root: Path | None = None) -> list[FalseNote]:
    root = root or Path(__file__).resolve().parents[1] / "config" / "jurisdictions"
    return [hit for path in sorted(root.rglob("*.yaml")) for hit in false_notes(path)]


def main() -> int:  # pragma: no cover
    hits = audit()
    for hit in hits:
        print(hit)
    print(f"{len(hits)} false notes")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
