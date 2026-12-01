"""Words a code defines OUTSIDE its main definitions chapter.

The glossary tooling (``glossary.py``, ``definitions.py``, ``words.py``) reads
each jurisdiction's declared definitions chapter and nothing else. Codes also
define words where they use them:

``block``    a chapter-local "Definitions" section (Gladstone 17.25.030,
             Clackamas ZDO 406.03, Milwaukie 19.310.6.A) or a run introduced
             by "the following definitions shall apply";
``scoped``   one sentence, "As used in this section, X means ..." or
             "For the purposes of this subsection, X means ...";
``note``     a quoted term defined on its own line elsewhere -- table notes,
             footnotes, list items.

A local definition can quietly replace the main chapter's meaning inside its
section. This module finds them across the held corpus and marks each one
whose term the main chapter ALSO defines, and whether the two texts differ --
the second-definition case FOLLOWUPS 222 asked about. It decides nothing: a
row is a pointer to two quotes a person must read side by side.

Not read: ``amended/`` ordinance copies (they are amendment text, not the code
in force) and split proof copies (their section files are read instead, so a
row cites where a citation would point).

Run: ``uv run python -m flats.encode.local_definitions`` -- writes
``data/flats/local_definitions.csv`` and prints the report.
"""

from __future__ import annotations

import csv
import re
import sys
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from flats.encode.definitions import CHAPTER, DOCS
from flats.encode.glossary import Entry, _entries, chapters, declared_all
from flats.provenance.sections import splits
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import load_rules

OUT = Path(__file__).resolve().parents[2] / "data" / "flats" / "local_definitions.csv"

#: Terms whose meaning moves a pod answer; a local definition of one of these
#: is the row to read first.
PRIORITY = (
    "setback", "yard", "lot line", "street", "alley", "height", "grade",
    "story", "stories", "frontage", "lot width", "lot depth", "driveway",
    "parking area", "open space",
)

_UNIT = (
    r"(?:section|subsection|chapter|article|table|title|division|part|paragraph"
    r"|ordinance|district|zone|overlay|code)"
)
_VERB = (
    r"(?:means|shall mean|is defined as|shall be defined as|refers to|shall refer to"
    r"|shall have the meaning|has the meaning)"
)
_Q = "\"“”"

#: "X" as used in this subsection shall have the meaning ...
SCOPED_AFTER = re.compile(
    rf"[{_Q}](?P<term>[^{_Q}]{{2,60}})[{_Q}],?\s+(?:as used in|for (?:the )?purposes? of) "
    rf"this {_UNIT}\b[^,.;]*?,?\s+{_VERB}\b",
    re.I,
)
#: As used in this section, [the term] "X" means ... / For the purposes of this chapter, X means ...
SCOPED_BEFORE = re.compile(
    rf"(?:as used in|for (?:the )?purposes? of) this {_UNIT}(?:\s+only)?,\s+"
    rf"(?:(?:the )?(?:term|word|phrase)s?\s+)?(?:an?\s+|the\s+)?"
    rf"(?:[{_Q}](?P<q>[^{_Q}]{{2,60}})[{_Q}]|(?P<u>[A-Za-z][A-Za-z\-/ ]{{1,50}}?))"
    rf",?\s+{_VERB}\b",
    re.I,
)
#: A quoted term opening its own line and defined there: table notes, footnotes.
NOTE = re.compile(
    rf"^\s*(?:\[?\(?[0-9A-Za-z*]{{1,3}}[.)\]]?\s+|notes?:?\s+)?[{_Q}](?P<term>[^{_Q}]{{2,60}})[{_Q}],?\s+"
    rf"(?:means|shall mean|is defined as|shall be defined as|refers to)\b",
    re.I,
)
#: A local definitions heading or lead-in that opens a block of entries.
BLOCK_HEAD = re.compile(
    r"^\s*(?:§\s*)?(?:[0-9][0-9A-Za-z.\-]*\s+)?(?:[A-Z0-9]{1,3}\.\s+)?definitions?"
    r"(?:\s+and\s+[a-z ]+)?\s*[.:]?\s*$"
    r"|the following (?:definitions|words|terms)[^.]{0,80}\b(?:apply|shall apply|mean|are defined|have the)",
    re.I,
)
#: A numbered section heading: where a block ends and what a row is scoped to.
SECTION = re.compile(
    r"^\s*(?:§\s*)?(?P<num>\d{1,3}[.\-]\d{1,4}(?:[.\-][0-9A-Za-z]{1,5}){0,3})\.?\s+[A-Z\"“]"
)
_NUMBER_GAP = re.compile(r"(?<=\d[-.])\s+(?=\d)")


def _section(line: str) -> re.Match[str] | None:
    """A section heading, with extraction gaps inside the number closed
    ("660-      046-0020 Definitions", OAR 660-046 as stored)."""
    return SECTION.match(_NUMBER_GAP.sub("", line))


#: A block is never longer than this; a heading that never closes is not a glossary.
BLOCK_MAX = 400
_ARTICLE = re.compile(r"^(?:the|a|an)\s+", re.I)
_PRONOUN = re.compile(
    r"^(?:this|that|it|which|such|each|any|all|notes?|exceptions?|examples?|figure|table|see)\b", re.I
)
#: Inside a local block only: a bare list marker before "Term: body" ("A. Bankfull
#: Stage: ...", Gladstone 17.25.030; "1 Auxiliary: ...", ZDO 406.03). The glossary
#: reader takes a bare marker only before a quote, rightly for a whole chapter;
#: under a Definitions heading the colon is what names the term.
_BARE_MARKER = re.compile(r"^\s*(?:[A-Z]{1,2}\.|\d{1,3}\.?)\s+(?=[A-Z][A-Za-z0-9'’/()\- ,]{1,60}:\s)")


@dataclass(frozen=True, slots=True)
class Local:
    """One definition found outside the main chapter."""

    term: str
    jurisdiction: str
    doc: str
    line: int
    scope: str
    kind: str
    text: str
    #: none | same | differs -- against the main chapter's entry for the term.
    main: str = "none"
    main_ref: str = ""
    main_text: str = ""

    @property
    def ref(self) -> str:
        return f"{self.doc}#L{self.line}"

    @property
    def key(self) -> str:
        return key(self.term)

    @property
    def priority(self) -> bool:
        k = f" {self.key} "
        return any(f" {p} " in k or f" {p}s " in k for p in PRIORITY)


def key(term: str) -> str:
    k = re.sub(r"[^a-z0-9 ]", "", _ARTICLE.sub("", term.strip().lower()))
    return re.sub(r"\s+", " ", k).strip()


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def same_text(a: str, b: str) -> bool:
    """Two meanings say the same thing, wraps and truncation aside."""
    na, nb = _norm(a), _norm(b)
    n = min(len(na), len(nb), 300)
    if n < 20:
        return na == nb
    # Strict: one dropped word ("vehicular, bicycle, and pedestrian" against
    # "vehicular and pedestrian") is a different meaning to read, not noise.
    return SequenceMatcher(None, na[:n], nb[:n]).ratio() >= 0.97


def _term_ok(term: str) -> bool:
    t = term.strip()
    return 2 <= len(t) <= 60 and 1 <= len(t.split()) <= 7 and not _PRONOUN.match(t)


def scan(
    lines: Sequence[str], *, jurisdiction: str, doc: str, skip: Skip = None
) -> list[Local]:
    """Every local definition in one stored document's lines.

    ``skip`` is a 1-based inclusive span (or several) already read as the main chapter.
    """
    scope = Path(doc).stem
    out: list[Local] = []
    taken: set[int] = set()
    block_end = -1
    for i, raw in enumerate(lines):
        n = i + 1
        if _skipped(skip, n):
            continue
        line = raw.strip()
        if not line:
            continue
        sec = _section(line)
        if sec:
            scope = sec.group("num")
        if i >= block_end and BLOCK_HEAD.search(line):
            end = _block_end(lines, i, skip, scope)
            body = "\n".join(_BARE_MARKER.sub("", x) for x in lines[i + 1 : end])
            for e in _entries(body, layer=jurisdiction, doc=doc, offset=i + 1):
                if _term_ok(e.term):
                    out.append(_local(e.term, jurisdiction, doc, e.line, scope, "block", e.text))
                    taken.add(e.line)
            block_end = end
            continue
        if n in taken:
            continue
        term, kind = _one_line(line)
        if term is not None and kind == "note" and i < block_end:
            kind = "block"
        if term and _term_ok(term):
            out.append(_local(term, jurisdiction, doc, n, scope, kind, line))
            taken.add(n)
    return out


def _one_line(line: str) -> tuple[str | None, str]:
    hit = SCOPED_AFTER.search(line)
    if hit:
        return hit.group("term"), "scoped"
    hit = SCOPED_BEFORE.search(line)
    if hit:
        return hit.group("q") or hit.group("u"), "scoped"
    hit = NOTE.match(line)
    if hit:
        return hit.group("term"), "note"
    return None, ""


#: A lettered heading with nothing after its title ("C.   Applicability"): the
#: sibling that closes a lettered "B. Definitions" (OAR 660-046 Exhibit B).
_LETTERED = re.compile(r"^\s*(?P<mark>[A-Z])\.\s+(?P<title>[A-Z][A-Za-z ,()&/\-]{2,60})$")


def _block_end(lines: Sequence[str], start: int, skip: Skip, scope: str = "") -> int:
    """Where a local definitions block stops: the next section, the next
    lettered sibling heading, the main-chapter span, or ``BLOCK_MAX``."""
    head = lines[start].strip()
    first = _section(head)
    here = first.group("num") if first else scope
    lettered = _LETTERED.match(head.rstrip(".:"))
    for j in range(start + 1, min(len(lines), start + BLOCK_MAX)):
        if _skipped(skip, j + 1):
            return j
        line = lines[j].strip()
        m = _section(line)
        if m and here and m.group("num") != here:
            return j
        if lettered:
            sib = _LETTERED.match(line.rstrip("."))
            if sib and sib.group("mark") != lettered.group("mark"):
                return j
    return min(len(lines), start + BLOCK_MAX)


def _local(term: str, jurisdiction: str, doc: str, line: int, scope: str, kind: str, text: str) -> Local:
    return Local(
        term=_ARTICLE.sub("", term.strip().strip(",.:")),
        jurisdiction=jurisdiction,
        doc=doc,
        line=line,
        scope=scope,
        kind=kind,
        text=re.sub(r"\s+", " ", text).strip(),
    )


# --- the corpus ---------------------------------------------------------


def _jurisdiction(rel: str, layers: Iterable[str]) -> str:
    best = ""
    for layer in layers:
        if rel.startswith(layer + "/") and len(layer) > len(best):
            best = layer
    return best or rel.rsplit("/", 1)[0]


MainIndex = dict[tuple[str, str], list[Entry]]


def _main(layers: Mapping) -> tuple[MainIndex, set[str], dict[str, tuple[int, int]]]:
    """Main-chapter entries by (layer, key); docs read whole; docs read in a span."""
    entries: MainIndex = {}
    whole: set[str] = set()
    spans: dict[str, tuple[tuple[int, int], ...]] = {}
    cut = splits(ProvenanceStore(DOCS))
    for layer in layers.values():
        for doc in declared_all(layer):
            name = f"{layer.layer}/{doc.id}.txt"
            if doc.definitions_at:
                held = doc.definition_spans
                spans[name] = held
                proof = cut.get(name)
                if proof is not None:
                    spans[proof.proof] = held
                    # The span's own section files are the main chapter too.
                    whole.update(
                        proof.path(s)
                        for s in proof.sections
                        if any(s.first <= b and s.last >= a for a, b in held)
                    )
                continue
            whole.add(name)
            proof = cut.get(name)
            if proof is not None:
                whole.add(proof.proof)
                whole.update(proof.path(s) for s in proof.sections)
    for chapter in chapters():
        for e in chapter.entries:
            entries.setdefault((e.layer, key(e.term)), []).append(e)
            if e.doc not in spans:
                whole.add(e.doc)
    return entries, whole, spans


Skip = tuple[int, int] | Sequence[tuple[int, int]] | None


def _skipped(skip: Skip, n: int) -> bool:
    """Whether 1-based line ``n`` is inside a span already read as the main chapter."""
    if not skip:
        return False
    if isinstance(skip[0], int):
        return skip[0] <= n <= skip[1]  # type: ignore[operator]
    return any(a <= n <= b for a, b in skip)  # type: ignore[misc]


#: Filled by `corpus`: named definitions chapters no layer declares.
undeclared: list[str] = []


def corpus() -> list[Local]:
    """Every local definition in the held corpus, marked against the main chapter."""
    undeclared.clear()
    layers = load_rules()
    main, whole, spans = _main(layers)
    proofs = set(splits(ProvenanceStore(DOCS)))
    rows: list[Local] = []
    seen: set[tuple[str, str, str]] = set()
    for path in sorted(DOCS.rglob("*.txt")):
        rel = path.relative_to(DOCS).as_posix()
        if "/amended/" in rel or rel in proofs or rel in whole:
            continue
        if CHAPTER.search(path.stem):
            # A definitions chapter by name that no layer declares (King City's
            # kcc.16.24.definitions): a main chapter unread, not a local one.
            undeclared.append(rel)
            continue
        juris = _jurisdiction(rel, layers)
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        for row in scan(lines, jurisdiction=juris, doc=rel, skip=spans.get(rel)):
            dedupe = (juris, row.key, _norm(_body(row))[:120])
            if dedupe in seen:
                continue
            seen.add(dedupe)
            rows.append(against(row, main))
    return rows


def against(row: Local, main: MainIndex) -> Local:
    """Mark a local row with the main chapter's entry for the same term."""
    k = row.key
    found = (
        main.get((row.jurisdiction, k))
        or main.get((row.jurisdiction, k.removesuffix("s")))
        or main.get((row.jurisdiction, k + "s"))
    )
    if not found:
        return row
    status = "same" if any(same_text(_body(row), _body_of(e.text)) for e in found) else "differs"
    e = found[0]
    return replace(row, main=status, main_ref=e.quote, main_text=re.sub(r"\s+", " ", e.text))


_MEANS = re.compile(r"\b(?:means|shall mean|is defined as|refers to)\b[:,]?\s*(.*)", re.I)


def _body_of(text: str) -> str:
    m = _MEANS.search(text)
    return m.group(1) if m and m.start() < 120 else text


def _body(row: Local) -> str:
    """The meaning without the scope preamble or the term."""
    return _body_of(row.text)


# --- output -------------------------------------------------------------


def write(rows: Sequence[Local], path: Path = OUT) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(
            ["term", "jurisdiction", "ref", "scope_section", "kind", "priority", "main", "main_ref", "text", "main_text"]
        )
        for r in rows:
            w.writerow(
                [r.term, r.jurisdiction, r.ref, r.scope, r.kind, "y" if r.priority else "",
                 r.main, r.main_ref, r.text[:400], r.main_text[:400]]
            )


def _words(text: str, n: int = 14) -> str:
    w = text.split()
    return " ".join(w[:n]) + (" ..." if len(w) > n else "")


_RANK = {"differs": 0, "none": 1, "same": 2}


def report(rows: Sequence[Local], top: int = 25) -> str:
    out = ["per jurisdiction: total / priority / main-differs / main-same"]
    by: dict[str, list[Local]] = {}
    for r in rows:
        by.setdefault(r.jurisdiction, []).append(r)
    for j in sorted(by):
        rs = by[j]
        out.append(
            f"  {j}: {len(rs)} / {sum(r.priority for r in rs)} / "
            f"{sum(r.main == 'differs' for r in rs)} / {sum(r.main == 'same' for r in rs)}"
        )
    if undeclared:
        out.append("  named definitions chapters no layer declares (skipped): " + ", ".join(undeclared))
    kinds = ", ".join(f"{k}={sum(r.kind == k for r in rows)}" for k in ("block", "scoped", "note"))
    out.append(f"  TOTAL: {len(rows)} ({kinds})")
    ranked = sorted(
        (r for r in rows if r.priority),
        key=lambda r: (_RANK[r.main], r.kind != "scoped", r.jurisdiction, r.key),
    )
    out.append(f"\ntop {top} priority terms (differs first):")
    for r in ranked[:top]:
        out.append(f"- {r.term} [{r.jurisdiction}, {r.kind}, scope {r.scope}] {r.ref}")
        out.append(f'    local: "{_words(_body(r))}"')
        if r.main != "none":
            out.append(f'    main ({r.main}) {r.main_ref}: "{_words(_body_of(r.main_text))}"')
    return "\n".join(out)


def main(argv: Sequence[str] | None = None) -> int:
    rows = corpus()
    write(rows)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    print(report(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
