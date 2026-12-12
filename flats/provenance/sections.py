"""Code text one section to a file, readable, cut from the document it was fetched as.

A city publishes its code as chapters, and the store kept it that way: one
file per fetch, cited by line -- ``40-41.residential.txt#L225-L233``. The line
says where the words are and nothing about which section they belong to, so a
second tool had to read headings upward to check that a value citing "TDC
40.220" was quoting 40.220 at all (``flats/encode/attribution.py``), and 1,533
values cited a section that tool could not find above its lines.

Here a document is cut at its own headings into one file per section, filed
in a folder per chapter -- ``40/40.220.txt`` -- and a citation names the
section by naming the file. Line 1 of every file is its heading, so the line
in a citation is a line WITHIN the section.

**A section file is readable text, not the extraction's lines.**
:mod:`flats.provenance.readable` takes off the page furniture, repairs the
letter-spacing, settles the margin hyphens and joins the wrapped lines one
sentence to a line, and then proves the result keeps every word of the
extraction in order. The order is PDF, readable authoritative text, cited
encoding: a reader checks a value against a sentence, not against a column
the PDF happened to wrap.

**The fetched document stays, untouched, as the proof copy.** It is what the
URL served, what drift re-fetches and compares, and what the PDF page map was
built against. The section files are derived from it and nothing else. ONE
index per city (``sections.json``) is the only bookkeeping: each section's
first and last line in the proof copy, its file, its hash and its pages, plus
the proof copy's hash; no sidecar sits beside a section file. :func:`check`
fails the day a section file is not exactly the readable text of exactly that
slice, so a re-fetch cannot leave section files quietly describing the old
proof copy.

Each readable line knows the proof-copy lines it holds (:func:`held`, read
from the file on disk so it stays true whichever cleaning made it). That is
how a citation reaches the printed page (:func:`in_proof`), and how a change
to the cleaning moves every citation, reading ruling and page-check answer
standing on the old text without changing a word of what they quote
(``python -m flats.encode.recut``).

Three limits, each the conservative direction:

*Only a heading the rule names cuts.* A jurisdiction's heading form is written
in ``flats/config/sections.yaml``; a document in which it finds no heading, or
that the rule names under ``uncut``, is not split at all.

*The contents list is not code.* Lines above the first real heading that are
the chapter's own list of headings are left in the proof copy and in no
section, and so are a cover, chapter title or compiler's preface when the rule
names the document under ``front``. Lines above it that are code text -- a
slice that opened mid-section -- must be named to a section in the rule, or
the split refuses.

*A citation that spans two sections stays on the proof copy.* A table row and
the note that qualifies it are cited together or not at all (the store's own
rule); when they sit in different sections, no one section file holds the
citation, so it is left where it is and reported.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Sequence

import yaml

from flats.provenance import pages as page_map
from flats.provenance import readable
from flats.provenance.store import (
    INDEX,
    Part,
    ProvenanceError,
    ProvenanceStore,
    parse_quote,
    remembered,
    sha256,
)

#: Where each jurisdiction's heading form is written down.
RULES = Path(__file__).resolve().parents[1] / "config" / "sections.yaml"


@dataclass(frozen=True, slots=True)
class Rule:
    """How one jurisdiction's documents are cut."""

    layer: str
    #: Matches a heading line; group ``n`` is the section number.
    heading: re.Pattern[str]
    #: Matches heading-shaped lines that are not headings (running headers).
    furniture: re.Pattern[str] | None = None
    #: Document id -> the section its opening lines belong to, for a slice
    #: that starts inside a section rather than at a heading.
    lead: Mapping[str, str] | None = None
    #: A page's header and footer, which the readable text leaves out (only
    #: in the lines just above a page start; see ``readable.py``).
    page_furniture: re.Pattern[str] | None = None
    #: A running header printed on a page's own first line, above the text
    #: (a print whose page map starts the page at its header).
    page_head: re.Pattern[str] | None = None
    #: Documents whose lines above the first heading are a cover, a chapter
    #: title or a compiler's preface -- not code. Like a contents list they
    #: stay in the proof copy and in no section.
    front: frozenset[str] = frozenset()
    #: Documents left whole: their headings do not take the rule (a section
    #: whose heading is never printed over its text), so the fetched document
    #: stays the one a citation names.
    uncut: frozenset[str] = frozenset()
    #: Documents served with whole sections out of number order (a web print
    #: that interleaved two chapters). Allowed only when every heading is also
    #: in the contents list -- printed exactly twice -- so none is a wrapped
    #: reference.
    any_order: frozenset[str] = frozenset()
    #: Headings above the section -- an article, a chapter, a division -- that
    #: get a page of their own (see :func:`split`).
    opens: tuple["Opening", ...] = ()
    #: A line that, printed just above such a heading with only a contents
    #: list between, is the start of its page (Sherwood prints the next
    #: chapter's "Sections:" list above its "Chapter 16.108" line).
    lead_in: re.Pattern[str] | None = None
    #: The first line of a web print's closing menu (Wood Village's "Your
    #: Selections" / "What's Nearby" block, the site footer and the contents
    #: drawer). The last section ends on the line above the first match below
    #: its heading; the menu stays in the proof copy and in no section, like a
    #: cover under ``front``.
    back: re.Pattern[str] | None = None
    #: Keep the leading spaces of a one-sentence line (a table's column
    #: header set over its value columns: "      LR12  LR7.5"), which the
    #: readable text otherwise trims, so the header still stands over its
    #: columns. Letters are untouched; only the margin is kept.
    indent: bool = False
    #: Chapters whose footnotes keep the reach they had whole. A notes block's
    #: region runs from the end of the block before it, so in a chapter printed
    #: as one document a value cited in section 220 is under the notes that
    #: close the chapter at section 300 (Portland's 33.521 and 33.595: the
    #: region of "relaxes landscaping of exterior display areas" takes in the
    #: minimum FAR). Cut into sections the region stops at the section's own
    #: file, and the value loses the note -- the under-scoped direction. A
    #: chapter listed here is read on its proof copy as well, and a section's
    #: value takes every note its proof lines were under there
    #: (:func:`flats.encode.qualified.over`).
    note_reach: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class Opening:
    """One form of heading that opens an article, chapter or division.

    ``line`` names the heading's number as group ``n`` (and, optionally, the
    word as printed as group ``kind``), or -- for a heading that is only a
    title, "COMPLIANCE AND ENFORCEMENT" -- the title as group ``title``.
    ``above`` is for a title that is a heading only when the next line it
    sits over opens a section.
    """

    kind: str
    line: re.Pattern[str]
    above: bool = False


def _openings(body: object, layer: str) -> tuple[Opening, ...]:
    out = []
    for entry in body or ():  # type: ignore[union-attr]
        line = re.compile(entry["line"])
        if not {"n", "title"} & set(line.groupindex):
            raise ValueError(f"{layer}: an 'opens' pattern names no group 'n' or 'title'")
        out.append(Opening(kind=entry["kind"], line=line, above=bool(entry.get("above"))))
    return tuple(out)


def rules(path: Path = RULES) -> dict[str, Rule]:
    return dict(remembered(("rules", path), lambda: _read_rules(path)))


def _read_rules(path: Path) -> dict[str, Rule]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out: dict[str, Rule] = {}
    for layer, body in raw.items():
        heading = re.compile(body["heading"])
        if "n" not in heading.groupindex:
            raise ValueError(f"{layer}: the heading pattern names no group 'n'")
        furniture = body.get("furniture")
        page = body.get("page_furniture")
        head = body.get("page_head")
        out[layer] = Rule(
            layer=layer,
            heading=heading,
            furniture=re.compile(furniture) if furniture else None,
            lead=dict(body.get("lead") or {}),
            page_furniture=re.compile(page) if page else None,
            page_head=re.compile(head) if head else None,
            front=frozenset(body.get("front") or ()),
            uncut=frozenset(body.get("uncut") or ()),
            any_order=frozenset(body.get("any_order") or ()),
            opens=_openings(body.get("opens"), layer),
            lead_in=re.compile(body["lead_in"]) if body.get("lead_in") else None,
            back=re.compile(body["back"]) if body.get("back") else None,
            indent=bool(body.get("indent", False)),
            note_reach=frozenset(body.get("note_reach") or ()),
        )
    return out


@dataclass(frozen=True, slots=True)
class Section:
    number: str
    #: First and last line in the proof copy, 1-based and inclusive.
    first: int
    last: int
    #: Where a heading page is filed (``3/article-3.txt``); a section's own
    #: file follows from its number.
    named: str = ""

    @property
    def chapter(self) -> str:
        """``40.300`` -> ``40``, ``73C.030`` -> ``73C``, ``16.84.010`` ->
        ``16.84``, ``302-1`` -> ``302``: the folder it is filed in -- the number less its last part,
        so a title-chapter-section code files by chapter, not by title."""
        if self.named:
            return self.named.rsplit("/", 1)[0]
        if "." not in self.number and "-" in self.number:
            # A code numbered chapter-dash-section ("302-1"): the chapter is
            # what comes before the dash.
            return self.number.split("-", 1)[0]
        return self.number.rsplit(".", 1)[0]

    @property
    def file(self) -> str:
        return self.named or f"{self.chapter}/{self.number}.txt"

    @property
    def page(self) -> bool:
        """Whether this is a heading page -- an article, chapter or division
        heading and what it prints above its first section -- not a section."""
        return bool(self.named)


def _is_heading(rule: Rule, line: str) -> re.Match[str] | None:
    found = rule.heading.match(line)
    if found and rule.furniture is not None and rule.furniture.match(line):
        return None
    return found


def _number(found: re.Match[str]) -> str:
    """The section number a heading prints, with any spaces a scan put inside
    it taken out: Oregon City's "16.12 .01 5" is 16.12.015."""
    return re.sub(r"\s+", "", found.group("n"))


def split(lines: Sequence[str], rule: Rule, doc_id: str) -> list[Section]:
    """The sections of one document, in order.

    A section starts at the LAST line its heading appears on. A chapter prints
    its headings twice -- once in its contents list, once over the text -- and
    the text is the later of the two. A heading printed three times is a
    question this cannot answer, and it says so.
    """
    seen: dict[str, list[int]] = {}
    for n, line in enumerate(lines, start=1):
        found = _is_heading(rule, line)
        if found:
            seen.setdefault(_number(found), []).append(n)
    if not seen:
        return []
    for number, where in seen.items():
        if len(where) > 2:
            raise ProvenanceError(
                f"{doc_id}: heading {number} is printed {len(where)} times "
                f"(lines {where}); which one opens the section is a reading"
            )
    starts = sorted((where[-1], number) for number, where in seen.items())
    order = [_sortable(number) for _, number in starts]
    listed = doc_id in rule.any_order and all(len(where) == 2 for where in seen.values())
    if order != sorted(order) and not listed:
        # A code prints its sections in number order. One out of order is a
        # line that looks like a heading and is not -- a reference wrapped to
        # the start of a line -- and cutting there would split a section.
        raise ProvenanceError(
            f"{doc_id}: headings out of number order ({[n for _, n in starts]}); "
            f"one of them is not a heading"
        )
    out: list[Section] = []
    for k, (first, number) in enumerate(starts):
        last = starts[k + 1][0] - 1 if k + 1 < len(starts) else len(lines)
        if k + 1 == len(starts) and rule.back is not None:
            # The closing menu of a web print is not the last section's text.
            menu = next(
                (n for n in range(first + 1, last + 1) if rule.back.match(lines[n - 1])), None
            )
            if menu is not None:
                last = menu - 1
        out.append(Section(number, first, last))

    opening = starts[0][0] - 1
    named = (rule.lead or {}).get(doc_id)
    if named:
        if named in seen:
            raise ProvenanceError(f"{doc_id}: lead section {named} is also a heading")
        out.insert(0, Section(named, 1, opening))
    else:
        text = [line for line in lines[:opening] if line.strip()]
        if text and not _is_heading(rule, text[0]) and doc_id not in rule.front:
            raise ProvenanceError(
                f"{doc_id}: lines 1-{opening} are text above the first heading, "
                f"not a contents list; name their section under 'lead'"
            )
        # A contents entry is a heading printed early, so every number in
        # the list must have its later printing over the text.
        for line in text:
            found = _is_heading(rule, line)
            if found and len(seen[_number(found)]) != 2:
                raise ProvenanceError(
                    f"{doc_id}: contents entry {_number(found)} has no heading below it"
                )
    return _paged(lines, rule, doc_id, out, front=0 if named else opening)


# --- heading pages ----------------------------------------------------------

#: Words a title leaves lower case, after its first.
_SMALL_WORDS = frozenset("a an and as at by for from in of on or the to with".split())


def titled(text: str) -> str:
    """A title printed in capitals, as a name: "PLANNING COMMISSION AND
    HEARINGS OFFICER" -> "Planning Commission and Hearings Officer". Text
    already in mixed case is left as printed. For display only -- the page
    keeps the printed words."""
    text = " ".join(text.split())
    if text != text.upper():
        return text
    out = []
    for k, word in enumerate(text.split(" ")):
        low = word.lower()
        if k and low in _SMALL_WORDS:
            out.append(low)
        elif word.startswith("("):
            out.append(word)  # "(RML)", "(R-2)": a zone's letters stay
        else:
            # The first letter up, after any opening quote: "DECISION-MAKING"
            # -> "Decision-making".
            lead = len(low) - len(low.lstrip("\"'“‘"))
            out.append(low[:lead] + low[lead : lead + 1].upper() + low[lead + 1 :])
    return " ".join(out)


def _slug(text: str) -> str:
    return re.sub(r"[^0-9a-z.]+", "-", text.lower()).strip("-.")


def _paged(
    lines: Sequence[str], rule: Rule, doc_id: str, sections: list[Section], *, front: int
) -> list[Section]:
    """``sections`` with every article, chapter or division heading on a page of its own.

    A document that holds more than one article or chapter prints the next
    one's heading -- "ARTICLE 3 / PLANNING COMMISSION AND HEARINGS OFFICER",
    "CHAPTER 41 / ... / Sections: ..." -- below the last section of the one
    before, so it read as that section's closing lines. Each such heading,
    and everything printed between it and the next section (its title, its
    contents list, a reserved chapter's note), becomes its own small page in
    reading order. So does the first such heading above a document's first
    section (``front`` is the line before it; 0 when the opening lines belong
    to a named section), whose lines would otherwise be in no page at all;
    the cover above it stays in none.

    Only a heading the rule names makes a page, and never one that names the
    section's own article or chapter (Sherwood prints "Chapter 16.10" under
    the heading of 16.10.010).
    """
    if not rule.opens:
        return sections
    starts = {s.first for s in sections}
    found: list[tuple[int, Opening, re.Match[str]]] = []
    for n, line in enumerate(lines, start=1):
        if n in starts:
            continue
        for opening in rule.opens:
            got = opening.line.match(line)
            if got is None:
                continue
            if opening.above and _next_text(lines, n) not in starts:
                continue
            found.append((n, opening, got))
            break

    cuts: dict[int, tuple[int, str, str]] = {}  # page start -> (heading line, number, stem)
    for n, opening, got in found:
        groups = got.groupdict()
        if groups.get("n"):
            kind = (groups.get("kind") or opening.kind).strip().title()
            number = f"{kind} {groups['n']}"
            stem = f"{kind.lower()}-{_slug(groups['n'])}"
        else:
            number = titled(groups["title"])
            stem = _slug(groups["title"])
        if n <= front:
            if any(k <= front for k in cuts):
                continue  # one page above the first section: the first heading's
            start = n
        else:
            within = next((s for s in sections if s.first < n <= s.last), None)
            if within is None:
                continue
            own = groups.get("n") or ""
            if own and (own == within.chapter or within.number.startswith(f"{own}.")):
                continue
            if opening.above and any(within.first <= k < n for k in cuts):
                continue  # a chapter's title, under the chapter's own heading
            start = _lead_in(lines, rule, n, within.first)
        cuts[start] = (n, number, stem)
    if not cuts:
        return sections

    bounds = sorted(starts | set(cuts))
    real = {s.first: s for s in sections}
    out: list[Section] = []
    for k, first in enumerate(bounds):
        if first in real:
            section = real[first]
            nxt = next((b for b in bounds[k + 1 :]), None)
            last = min(section.last, nxt - 1) if nxt is not None else section.last
            out.append(Section(section.number, section.first, last, section.named))
            continue
        nxt = bounds[k + 1] if k + 1 < len(bounds) else len(lines) + 1
        _n, number, stem = cuts[first]
        # Filed with the section it opens, or -- a heading the extract ends
        # on -- with the section it was printed under.
        after = next((s for s in sections if s.first > first), None)
        before = [s for s in sections if s.first < first]
        home = (after or before[-1]).chapter
        out.append(Section(number, first, nxt - 1, f"{home}/{stem}.txt"))
    files = [s.file for s in out]
    twice = sorted({f for f in files if files.count(f) > 1})
    if twice:
        raise ProvenanceError(f"{doc_id}: two pages would be filed as {twice}")
    return out


def _next_text(lines: Sequence[str], n: int) -> int:
    """The next line after ``n`` that is not empty, or 0."""
    for k in range(n + 1, len(lines) + 1):
        if lines[k - 1].strip():
            return k
    return 0


def _lead_in(lines: Sequence[str], rule: Rule, n: int, floor: int) -> int:
    """Where the page of the heading on line ``n`` starts: there, or at a
    ``lead_in`` line printed above it with only a contents list between."""
    if rule.lead_in is None:
        return n
    k = n - 1
    while k > floor:
        text = lines[k - 1]
        if rule.lead_in.match(text):
            return k
        if text.strip() and not rule.heading.match(text) and not (
            rule.furniture is not None and rule.furniture.match(text)
        ):
            return n
        k -= 1
    return n


def _sortable(number: str) -> tuple[object, ...]:
    """``73C.030`` -> (73, "C", 30): chapter, chapter letter, section."""
    return tuple(
        int(piece) if piece.isdigit() else piece for piece in re.findall(r"\d+|[A-Z]+", number)
    )


def _lines(text: str) -> list[str]:
    return text.splitlines()


@dataclass(frozen=True, slots=True)
class Split:
    """One proof copy and the sections cut from it."""

    #: Store path of the proof copy.
    proof: str
    sha256: str
    sections: tuple[Section, ...]

    @property
    def directory(self) -> str:
        return self.proof.rsplit("/", 1)[0]

    def path(self, section: Section) -> str:
        return f"{self.directory}/{section.file}"

    def at(self, line: int) -> Section | None:
        """The section a proof-copy line was cut into."""
        for section in self.sections:
            if section.first <= line <= section.last:
                return section
        return None


def _index_file(store: ProvenanceStore, directory: str) -> Path:
    return store.root / directory / INDEX


def splits(store: ProvenanceStore | None = None) -> dict[str, Split]:
    """Every split proof copy in the store, keyed by its path."""
    store = store or ProvenanceStore()
    return dict(remembered(("splits", store.root), lambda: _read_splits(store)))


def _read_splits(store: ProvenanceStore) -> dict[str, Split]:
    out: dict[str, Split] = {}
    for file in sorted(store.root.rglob(INDEX)):
        directory = str(file.parent.relative_to(store.root)).replace("\\", "/")
        raw = json.loads(file.read_text(encoding="utf-8"))
        for name, body in raw["documents"].items():
            proof = f"{directory}/{name}"
            out[proof] = Split(
                proof=proof,
                sha256=body["sha256"],
                sections=tuple(
                    Section(row[0], row[1], row[2], _named(row)) for row in body["sections"]
                ),
            )
    return out


def _named(row: Sequence[object]) -> str:
    """A heading page's file, from its index row; empty for a section, whose
    file follows from its number."""
    section = Section(str(row[0]), int(row[1]), int(row[2]))  # type: ignore[call-overload]
    file = str(row[3]) if len(row) > 3 else section.file
    return "" if file == section.file else file


def derived(paths: Iterable[str], store: ProvenanceStore | None = None) -> frozenset[str]:
    """``paths`` plus every section file cut from a proof copy among them.

    Drift is found on the proof copy, the thing that was fetched. The values it
    must reach cite the sections.
    """
    chosen = set(paths)
    out = set(chosen)
    for proof, cut in splits(store).items():
        if proof in chosen:
            out.update(cut.path(s) for s in cut.sections)
    return frozenset(out)


def chapters(paths: Iterable[str], store: ProvenanceStore | None = None) -> frozenset[str]:
    """``paths`` plus every file of the same chapter as one among them.

    A chapter is a proof copy and the sections cut from it. "Nobody has quoted
    a line of this chapter" was a question about the fetched document; a
    section nobody quotes, in a chapter somebody does, is not unopened.
    """
    out = set(paths)
    for proof, cut in splits(store).items():
        family = {proof, *(cut.path(s) for s in cut.sections)}
        if family & out:
            out |= family
    return frozenset(out)


# --- the readable text ------------------------------------------------------


def _breaks(store: ProvenanceStore, proof: str, length: int) -> list[int]:
    """The proof-copy lines a printed page starts on, and one past the end.

    The end counts because the last page's furniture is the book's last lines.
    """
    pages = page_map.read(store, proof)
    return [*(p.line for p in pages.pages), length + 1] if pages is not None else []


def _vocabulary(store: ProvenanceStore, proofs: Iterable[str]) -> Counter[str]:
    return readable.vocabulary(store.load(p).text for p in sorted(set(proofs)))


@dataclass(frozen=True, slots=True)
class Cut:
    """One section, cut and made readable."""

    section: Section
    path: str
    text: readable.Readable
    #: (PDF page, first line of the section on it).
    pages: tuple[tuple[int, int], ...]


def _cut(
    lines: Sequence[str],
    cut: Split,
    rule: Rule,
    breaks: Sequence[int],
    words: Mapping[str, int],
    pages: page_map.PageIndex | None,
) -> list[Cut]:
    out: list[Cut] = []
    for section in cut.sections:
        raw = lines[section.first - 1 : section.last]
        local = [b - section.first + 1 for b in breaks if section.first < b <= section.last + 1]
        text = readable.clean(
            raw,
            breaks=local,
            furniture=rule.page_furniture,
            heading=rule.heading,
            words=words,
            head=rule.page_head,
            # A print with a page map is a PDF, wrapped at its margin; one
            # without is a web print, a paragraph or a cell to a line.
            margin=pages is not None,
            indent=rule.indent,
        )
        problems = readable.prove(
            raw, text, breaks=local, furniture=rule.page_furniture, head=rule.page_head
        )
        if problems:
            raise ProvenanceError(f"{cut.path(section)}: {'; '.join(problems)}")
        out.append(Cut(section, cut.path(section), text, _pages_of(text, section, pages)))
    return out


def _pages_of(
    text: readable.Readable, section: Section, pages: page_map.PageIndex | None
) -> tuple[tuple[int, int], ...]:
    """The book's page map, cut to one section and renumbered to its lines."""
    if pages is None:
        return ()
    out: list[tuple[int, int]] = []
    for page in pages.pages:
        if page.line > section.last:
            break
        local = max(page.line, section.first) - section.first + 1
        line = next(
            (k for k, src in enumerate(text.sources, start=1) if src and src[0] >= local), None
        )
        if line is None:
            continue
        if out and out[-1][1] == line:
            out[-1] = (page.n, line)
        else:
            out.append((page.n, line))
    return tuple(out)


def cuts(
    store: ProvenanceStore, proof: str, known: Mapping[str, Rule] | None = None
) -> list[Cut]:
    """The sections of a proof copy as its index says they were cut.

    Re-derived from the proof copy itself, so it is what :func:`check`
    compares the section files with. ``known`` is :func:`rules`, for a test.
    """
    return _cuts(store, proof, store.load(proof).sha256, known)


_HELD: dict[tuple[Path, str, str], list[Cut]] = {}


def _cuts(
    store: ProvenanceStore, proof: str, digest: str, known: Mapping[str, Rule] | None = None
) -> list[Cut]:
    layer = proof.rsplit("/", 1)[0]
    family = {p: c for p, c in splits(store).items() if p.rsplit("/", 1)[0] == layer}
    key = (store.root, proof, digest + "".join(sorted(c.sha256 for c in family.values())))
    if key not in _HELD:
        rule = (known if known is not None else rules())[layer]
        lines = _lines(store.load(proof).text)
        _HELD[key] = _cut(
            lines,
            family[proof],
            rule,
            _breaks(store, proof, len(lines)),
            _vocabulary(store, family),
            page_map.read(store, proof),
        )
    return _HELD[key]


def addresses(
    store: ProvenanceStore, proof: str, known: Mapping[str, Rule] | None = None
) -> dict[int, tuple[str, tuple[int, ...]]]:
    """Proof-copy line -> (section file, the readable lines holding it).

    Page furniture and a contents list are in no section and map nowhere.
    """
    if known is None:
        return dict(remembered(("addresses", store.root, proof), lambda: _addresses(store, proof, None)))
    return _addresses(store, proof, known)


def _addresses(
    store: ProvenanceStore, proof: str, known: Mapping[str, Rule] | None
) -> dict[int, tuple[str, tuple[int, ...]]]:
    out: dict[int, tuple[str, tuple[int, ...]]] = {}
    for cut in cuts(store, proof, known):
        for k, src in enumerate(cut.text.sources, start=1):
            for local in src:
                line = cut.section.first + local - 1
                held = out.get(line)
                out[line] = (cut.path, (*held[1], k) if held else (k,))
    return out


def held(
    store: ProvenanceStore, path: str, known: Mapping[str, Rule] | None = None
) -> list[tuple[int, ...]]:
    """Each line of a section file AS STORED, as the proof-copy lines it holds.

    Read from the file on disk, not re-derived: after the cleaning changes,
    this is still where the old text's words were, which is what moving a
    citation of the old text needs. Raises when the file is not the proof
    copy's words.
    """
    part = store.part_of(path)
    if part is None:
        raise ProvenanceError(f"{path}: not a section file")
    key = (store.root, path, part.sha256)
    if key not in _ALIGNED:
        _ALIGNED[key] = _held(store, part, known)
    return list(_ALIGNED[key])


#: (store root, section file, its hash) -> what :func:`held` found.
_ALIGNED: dict[tuple[Path, str, str], tuple[tuple[int, ...], ...]] = {}
#: (mtime, size) of ``sections.yaml`` -> its rules, for :func:`_known`.
_RULES_READ: dict[tuple[int, int], dict[str, Rule]] = {}


def _known() -> dict[str, Rule]:
    """:func:`rules`, read again only when ``sections.yaml`` changes. :func:`held`
    wants it once per section file, ~3,900 of them after batch 4: parsing it
    each time cost a cold reading queue ~100 s and timed CI out (2026-10-29)."""
    st = RULES.stat()
    key = (st.st_mtime_ns, st.st_size)
    if key not in _RULES_READ:
        _RULES_READ.clear()
        _RULES_READ[key] = rules()
    return _RULES_READ[key]


def _held(store: ProvenanceStore, part: Part, known: Mapping[str, Rule] | None) -> tuple[tuple[int, ...], ...]:
    path = part.path
    rule = (known if known is not None else _known())[part.layer]
    lines = _lines(store.load(part.proof).text)
    raw = lines[part.first - 1 : part.last]
    local = [
        b - part.first + 1
        for b in _breaks(store, part.proof, len(lines))
        if part.first < b <= part.last + 1
    ]
    text = store.text_path(path).read_text(encoding="utf-8").splitlines()
    found = readable.align(
        raw, text, breaks=local, furniture=rule.page_furniture, head=rule.page_head
    )
    if found is None:
        raise ProvenanceError(f"{path}: the stored text is not the proof copy's words")
    return tuple(tuple(part.first + k - 1 for k in src) for src in found)


def in_sections(
    store: ProvenanceStore,
    proof: str,
    lines: Iterable[int],
    known: Mapping[str, Rule] | None = None,
) -> dict[str, tuple[int, ...]]:
    """Proof-copy lines as the section-file lines that hold them, per file.

    :func:`in_proof` the other way round. A citation that spans two sections,
    or takes in a page footer, stays on the proof copy (the cut cannot move
    it), but its words are still in section files -- and what a section's
    words are governed by, its footnotes, is read off those files. This is how
    such a citation is followed into them (FOLLOWUPS 123). Read through
    :func:`held`, so it is the files on disk. A line in no section (page
    furniture, a contents list) maps nowhere. Empty for a document that was
    not cut.
    """
    cut = splits(store).get(proof)
    if cut is None:
        return {}
    wanted = set(lines)
    touched = {s for n in wanted if (s := cut.at(n)) is not None}
    out: dict[str, tuple[int, ...]] = {}
    for section in sorted(touched, key=lambda s: s.first):
        path = cut.path(section)
        found = tuple(
            k for k, src in enumerate(held(store, path, known), start=1) if wanted & set(src)
        )
        if found:
            out[path] = found
    return out


def printed(
    store: ProvenanceStore, path: str, known: Mapping[str, Rule] | None = None
) -> list[tuple[str, ...]] | None:
    """Each line of a section file as the extraction lines it was joined from.

    None for a document that is not a section file. For a tool whose rule was
    tuned on the printed line -- its width, its wrap -- and must keep meaning
    the same thing now that a line is a sentence. Read through :func:`held`,
    so it describes the file on disk whichever cleaning made it.
    """
    part = store.part_of(path)
    if part is None:
        return None
    lines = _lines(store.load(part.proof).text)
    return [tuple(lines[k - 1] for k in src) for src in held(store, path, known)]


def in_proof(
    store: ProvenanceStore,
    path: str,
    ranges: Sequence[tuple[int, int]],
    known: Mapping[str, Rule] | None = None,
) -> tuple[str, list[tuple[int, int]]]:
    """A citation of a section file as the proof-copy lines its words are on.

    The page map and the book are the proof copy's, and the printed sheet
    carries the extraction's lines, not the readable ones: boxing a number on
    the page reads the lines the PDF printed.
    """
    part = store.part_of(path)
    if part is None:
        return path, list(ranges)
    sources = held(store, path, known)
    wanted = sorted(
        {
            n
            for first, last in ranges
            for k in range(first, last + 1)
            if 1 <= k <= len(sources)
            for n in sources[k - 1]
        }
    )
    out: list[tuple[int, int]] = []
    for n in wanted:
        if out and n == out[-1][1] + 1:
            out[-1] = (out[-1][0], n)
        else:
            out.append((n, n))
    return part.proof, out


def move_quote(
    quote: str, store: ProvenanceStore, known: Mapping[str, Rule] | None = None
) -> str | None:
    """A quote of a proof copy addressed to its section, or None when it spans two.

    The readable lines that hold every cited line; a quote into a document
    that was not split is returned unchanged.
    """
    ref = parse_quote(quote)
    if ref.path not in store.proofs() or ref.whole_document:
        return quote
    return _moved(quote, addresses(store, ref.path, known))


def _spans(lines: Sequence[int]) -> str:
    runs: list[list[int]] = []
    for n in lines:
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return ",".join(f"L{a}" if a == b else f"L{a}-L{b}" for a, b in runs)


def write(store: ProvenanceStore, rule: Rule, *, only: Iterable[str] | None = None) -> list[Split]:
    """Cut every document in ``rule.layer`` and write the readable section files."""
    directory = store.root / rule.layer
    chosen = set(only) if only is not None else None
    index_path = directory / INDEX
    existing = json.loads(index_path.read_text(encoding="utf-8"))["documents"] if index_path.is_file() else {}
    before = _files_of(existing)
    flat = {directory / p for paths in before.values() for p in paths}
    todo: list[Split] = []
    for text_file in sorted(directory.glob("*.txt")):
        name = text_file.name
        doc_id = text_file.stem
        proof = f"{rule.layer}/{name}"
        if (chosen is not None and doc_id not in chosen) or doc_id in rule.uncut:
            continue
        if name not in existing and text_file in flat:
            continue  # a section file of a flat cut, about to be replaced
        doc = store.load(proof)
        sections = split(_lines(doc.text), rule, doc_id)
        if sections:
            todo.append(Split(proof=proof, sha256=doc.sha256, sections=tuple(sections)))
    family = {f"{rule.layer}/{name}" for name in existing} | {c.proof for c in todo}
    redone = {c.proof.rsplit("/", 1)[-1] for c in todo}
    filed = [str(p).replace("\\", "/") for name, paths in before.items() if name not in redone for p in paths]
    filed += [s.file for c in todo for s in c.sections]
    twice = sorted(f for f, k in Counter(filed).items() if k > 1)
    if twice:
        # Two documents of one city cutting a page or section to one file: the
        # second would overwrite the first.
        raise ProvenanceError(f"{rule.layer}: two documents file {twice}")
    words = _vocabulary(store, family)
    made: list[Split] = []
    for cut in todo:
        name = cut.proof.rsplit("/", 1)[-1]
        lines = _lines(store.load(cut.proof).text)
        pages = page_map.read(store, cut.proof)
        done = _cut(lines, cut, rule, _breaks(store, cut.proof, len(lines)), words, pages)
        for old in before.get(name, ()):
            for stale in (old.name, f"{old.name}.meta.json", f"{old.name}.pages.json"):
                (directory / old.parent / stale).unlink(missing_ok=True)
        rows = []
        for piece in done:
            target = store.text_path(piece.path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(piece.text.text, encoding="utf-8", newline="")
            rows.append(
                [
                    piece.section.number,
                    piece.section.first,
                    piece.section.last,
                    piece.section.file,
                    sha256(piece.text.text),
                    [list(p) for p in piece.pages],
                ]
            )
        existing[name] = {"sha256": cut.sha256, "sections": rows}
        made.append(cut)
    if existing:
        index_path.write_text(_index_text(existing), encoding="utf-8", newline="")
    _HELD.clear()
    return made


def _files_of(documents: Mapping[str, Mapping[str, object]]) -> dict[str, list[Path]]:
    """Proof name -> the section files an index lists for it, in either form.

    A flat cut listed ``[number, first, last]`` and filed ``<number>.txt``
    beside its proof copy with sidecars of its own; it is replaced, not kept
    beside the readable one.
    """
    return {
        name: [
            Path(row[3]) if len(row) > 3 else Path(f"{row[0]}.txt")  # type: ignore[index]
            for row in body["sections"]  # type: ignore[union-attr]
        ]
        for name, body in documents.items()
    }


def repage(store: ProvenanceStore, proof: str, known: Mapping[str, Rule] | None = None) -> int:
    """Re-derive a proof copy's section pages after its page map was rebuilt.

    The readable text depends on where pages start -- furniture is only taken
    from above a page start, and no line is joined across one -- so a rebuilt
    map that moves the text is refused: the citations into the old text would
    have to be re-pointed first.
    """
    cut = splits(store).get(proof)
    if cut is None:
        return 0
    index_path = store.root / cut.directory / INDEX
    raw = json.loads(index_path.read_text(encoding="utf-8"))
    rows = raw["documents"][proof.rsplit("/", 1)[-1]]["sections"]
    _HELD.clear()
    fresh = cuts(store, proof, known)
    for row, piece in zip(rows, fresh):
        if sha256(piece.text.text) != row[4]:
            raise ProvenanceError(
                f"{piece.path}: the new page map changes its readable text; "
                f"re-cut and re-point its citations"
            )
        row[5] = [list(p) for p in piece.pages]
    index_path.write_text(_index_text(raw["documents"]), encoding="utf-8", newline="")
    return len(fresh)


def _index_text(documents: Mapping[str, Mapping[str, object]]) -> str:
    """The index, one section to a line, so a re-cut reads as a diff of sections."""
    out = ["{", f'  "readable": {json.dumps(readable.VERSION)},', '  "documents": {']
    names = sorted(documents)
    for k, name in enumerate(names):
        body = documents[name]
        rows = [json.dumps(list(row)) for row in body["sections"]]  # type: ignore[union-attr]
        out.append(f"    {json.dumps(name)}: {{")
        out.append(f'      "sha256": {json.dumps(body["sha256"])},')
        out.append('      "sections": [')
        out.extend(f"        {row}{',' if j < len(rows) - 1 else ''}" for j, row in enumerate(rows))
        out.append("      ]")
        out.append("    }" + ("," if k < len(names) - 1 else ""))
    out.append("  }")
    out.append("}")
    return "\n".join(out) + "\n"


def check(
    store: ProvenanceStore | None = None, known: Mapping[str, Rule] | None = None
) -> list[str]:
    """Every way a section file has stopped being its proof copy's words."""
    store = store or ProvenanceStore()
    problems: list[str] = []
    parts = store.parts()
    for proof, cut in splits(store).items():
        try:
            doc = store.load(proof)
        except ProvenanceError as exc:
            problems.append(f"{proof}: {exc}")
            continue
        if doc.sha256 != cut.sha256:
            problems.append(
                f"{proof}: the proof copy changed since it was cut; re-run the split"
            )
            continue
        try:
            fresh = _cuts(store, proof, doc.sha256, known)
        except ProvenanceError as exc:
            problems.append(str(exc))
            continue
        for piece in fresh:
            path = piece.path
            part = parts.get(path)
            try:
                # Normalised like every load: a checkout with autocrlf on hands
                # back CRLF, and that is not a different text.
                got = store.text_path(path).read_text(encoding="utf-8").replace("\r\n", "\n")
            except OSError:
                problems.append(f"{path}: missing")
                continue
            if got != piece.text.text:
                problems.append(f"{path}: not the readable text of lines "
                                f"{piece.section.first}-{piece.section.last} of {proof}")
            if part is None or part.sha256 != sha256(got):
                problems.append(f"{path}: the index does not describe this text")
            elif part.pages != piece.pages:
                problems.append(f"{path}: the index's pages are not its book's")
            if store.meta_path(path).exists() or page_map.sidecar(store, path).exists():
                problems.append(f"{path}: a sidecar beside a section file")
    return problems


# --- re-pointing the rule files -------------------------------------------

#: Every span carries its L in this corpus, and prose needs it to: "49.in.txt
#: L64-L67, 65.bce.txt L91" is two citations, not three spans of one.
_SPAN = r"\d+(?:-L\d+)?"


def _cited(name: str) -> re.Pattern[str]:
    """A citation of ``name``: the full store path, or the bare file name in prose."""
    return re.compile(
        rf"(?<![\w./-])(?P<dir>(?:[\w.-]+/)*){re.escape(name)}"
        rf"(?P<sep>#|\s)L(?P<spans>{_SPAN}(?:,\s*L{_SPAN})*)"
    )


@dataclass(frozen=True, slots=True)
class Moved:
    file: Path
    before: str
    after: str


def _moved(quote: str, where: Mapping[int, tuple[str, tuple[int, ...]]]) -> str | None:
    ref = parse_quote(quote)
    landed = [where.get(n) for n in ref.numbers]
    if not landed or None in landed:
        return None
    targets = {path for path, _ in landed}  # type: ignore[misc]
    if len(targets) != 1:
        return None
    lines = sorted({k for _, ks in landed for k in ks})  # type: ignore[misc]
    return f"{targets.pop()}#{_spans(lines)}"


def repoint_text(
    text: str, proof: str, where: Mapping[int, tuple[str, tuple[int, ...]]]
) -> tuple[str, list[tuple[str, str]], list[str]]:
    """Every citation of ``proof`` in ``text`` re-addressed to its section.

    ``where`` is :func:`addresses` for the proof copy. Returns the new text,
    the (before, after) pairs, and the citations left on the proof copy
    because they span two sections.
    """
    name = proof.rsplit("/", 1)[-1]
    directory = proof.rsplit("/", 1)[0] + "/"
    moved: list[tuple[str, str]] = []
    kept: list[str] = []

    def swap(found: re.Match[str]) -> str:
        prefix = found.group("dir")
        if prefix and prefix != directory:
            return found.group(0)
        spans = found.group("spans").replace(" ", "")
        after = _moved(f"{proof}#L{spans}", where)
        if after is None:
            kept.append(found.group(0))
            return found.group(0)
        new = after if prefix else after.rsplit("/", 1)[-1]
        if found.group("sep") != "#":
            new = new.replace("#", found.group("sep"), 1)
        moved.append((found.group(0), new))
        return new

    return _cited(name).sub(swap, text), moved, kept


def repoint(
    store: ProvenanceStore,
    proofs: Iterable[str],
    files: Iterable[Path],
    *,
    write: bool = False,
    known: Mapping[str, Rule] | None = None,
) -> tuple[list[Moved], list[tuple[Path, str]]]:
    moved: list[Moved] = []
    kept: list[tuple[Path, str]] = []
    chosen = {proof: addresses(store, proof, known) for proof in proofs}
    for file in files:
        original = file.read_text(encoding="utf-8")
        text = original
        for proof, where in chosen.items():
            if proof.rsplit("/", 1)[-1] not in text:
                continue
            text, pairs, left = repoint_text(text, proof, where)
            moved.extend(Moved(file, a, b) for a, b in pairs)
            kept.extend((file, q) for q in left)
        if write and text != original:
            file.write_text(text, encoding="utf-8", newline="")
    return moved, kept


def main(argv: Sequence[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # pragma: no cover
        sys.stdout.reconfigure(errors="replace")
    args = list(sys.argv[1:] if argv is None else argv)
    do_write = "--write" in args
    args = [a for a in args if not a.startswith("--")]
    store = ProvenanceStore()
    if not args:
        problems = check(store)
        for p in problems:
            print(f"  {p}")
        print(f"{len(splits(store))} proof copies cut; {len(problems)} problems")
        return 1 if problems else 0
    known = rules()
    for layer in args:
        rule = known[layer.strip("/")]
        cuts = write(store, rule) if do_write else []
        print(f"{rule.layer}: {len(cuts)} documents cut, "
              f"{sum(len(c.sections) for c in cuts)} sections")
    return 0


__all__ = [
    "INDEX",
    "Cut",
    "Rule",
    "Section",
    "Split",
    "addresses",
    "chapters",
    "check",
    "cuts",
    "derived",
    "held",
    "in_proof",
    "in_sections",
    "move_quote",
    "printed",
    "repage",
    "repoint",
    "repoint_text",
    "rules",
    "split",
    "splits",
    "write",
]

if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
