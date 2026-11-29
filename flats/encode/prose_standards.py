"""Numeric standards in held prose that no encoded value cites (FOLLOWUPS 222).

:mod:`flats.encode.uncited` subtracts every cited line from every measured
line, and then refuses a long sentence with a number in it and no field behind
it, because most such sentences are the poultry. Some are not. West Linn's
CDC 38.030.C -- "The minimum distance from the wall of any structure to the
centerline of an abutting street shall not be less than 25 feet plus the yard
required by the zone" -- is a setback for this building, printed as prose,
naming no field the model has, in a document the encoding cites elsewhere. The
2026-11-27 completeness check found it by reading; no ledger listed it.

This is the cheapest detector for that blind spot: exactly the lines the
uncited ledger refuses as prose, nothing ruled, each tagged with where it sits:

``unnumbered``
    No section heading is in force at the line -- a standard with no section
    number, which the cross-reference ledger cannot point at either.
``uncited-section``
    Under a section no encoded value cites at all: held text nobody read.
``cited-section``
    Under a section something was read from, further than a line away.

``near`` names the encoded standards whose citations stand within the
cross-reference ledger's binding window; a row with ``near`` filled is one
that looks binding. Nothing here is a finding until somebody reads it.

Run it::

    uv run python -m flats.encode.prose_standards
"""

from __future__ import annotations

import csv
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from flats.encode.crossrefs import _cited_lines, _doc_ids, _near
from flats.encode.uncited import _sections, uncited
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import load_rules
from flats.rules.model import Layer

#: Where the ledger is written, beside the uncited one.
LEDGER = Path(__file__).resolve().parents[2] / "data" / "flats" / "prose_standards.csv"


@dataclass(frozen=True, slots=True)
class ProseStandard:
    layer: str
    kind: str
    path: str
    line: int
    section: str
    repeats: int
    near: tuple[str, ...]
    text: str


def prose_standards(
    layer: Layer, store: ProvenanceStore | None = None
) -> list[ProseStandard]:
    """The measured prose lines the uncited ledger refuses, for one layer."""
    store = store or ProvenanceStore()
    rows = uncited(layer, store, prose_only=True)
    if not rows:
        return []
    cited = _cited_lines(layer)
    cut = store.section_files()
    sections_of: dict[str, list[str]] = {}
    out: list[ProseStandard] = []
    for row in rows:
        here = cited.get(row.path, {})
        if row.path not in sections_of:
            lines = store.text_path(row.path).read_text(encoding="utf-8").splitlines()
            own = store.section_of(row.path, cut)
            owns = {i.partition(".")[0] for i in _doc_ids([row.path])}
            sections_of[row.path] = [own] * len(lines) if own else _sections(lines, owns)
        sections = sections_of[row.path]
        read = {sections[c - 1] for c in here if 0 < c <= len(sections)}
        if not row.section:
            kind = "unnumbered"
        elif row.section in read:
            kind = "cited-section"
        else:
            kind = "uncited-section"
        out.append(
            ProseStandard(
                layer=row.layer,
                kind=kind,
                path=row.path,
                line=row.line,
                section=row.section,
                repeats=row.repeats,
                near=tuple(sorted(_near(row.line, here))),
                text=row.text,
            )
        )
    return out


def survey(
    layers: Sequence[Layer] | None = None, store: ProvenanceStore | None = None
) -> list[ProseStandard]:
    store = store or ProvenanceStore()
    chosen = layers if layers is not None else list(load_rules().values())
    rows: list[ProseStandard] = []
    for layer in chosen:
        rows.extend(prose_standards(layer, store))
    rows.sort(key=lambda r: (r.layer, r.path, r.line))
    return rows


def write(rows: Sequence[ProseStandard], path: Path | None = None) -> Path:
    file = path or LEDGER
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("w", encoding="utf-8", newline="") as fh:
        out = csv.writer(fh, lineterminator="\n")
        out.writerow(["layer", "kind", "path", "line", "section", "repeats", "near", "text"])
        for r in rows:
            out.writerow(
                [r.layer, r.kind, r.path, r.line, r.section, r.repeats, " ".join(r.near), r.text]
            )
    return file


def main(argv: Sequence[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # pragma: no cover
        sys.stdout.reconfigure(errors="replace")
    args = list(sys.argv[1:] if argv is None else argv)
    layers = load_rules()
    chosen = [layers[a.strip("/")] for a in args] if args else list(layers.values())
    rows = survey(chosen)
    for r in rows:
        if r.near:
            print(f"{r.layer} {r.path}#L{r.line} [{r.kind}] near {' '.join(r.near)}: {r.text[:100]}")
    print(f"{len(rows)} rows, {sum(1 for r in rows if r.near)} near a citation")
    if not args:
        print(f"written -> {write(rows)}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
