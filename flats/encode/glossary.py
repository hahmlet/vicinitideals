"""Every word a jurisdiction bothered to define, captured before we need it.

The register in ``definitions.py`` asks one question of each jurisdiction --
does it define *this* term -- and answers it well. That shape does not scale
to the question underneath: which of a city's words are load-bearing? We
cannot know in advance. A city that wrote a definition wrote it because the
word does work somewhere in its code, and choosing which of their definitions
to honour is the same error as choosing a universal meaning, only smaller.

So this reads the whole chapter. Every entry, its term, its words and the line
a reviewer can open, with no judgement about relevance -- the same discipline
the footnote census runs on, for the same reason. Capture is mechanical and
total; deciding which entries matter is a later, recorded step.

Two jobs stay separate on purpose:

*Capture* is what this module does. It is cheap and it is a parse.

*Test* -- a computable check against a real lot, like the corner-lot geometry
in ``rules/definitions.py`` -- is only needed for terms that must be
*evaluated*. Most defined terms never need one. They need to be **known**, so
that when the word turns up in a standard the reader sees this city's meaning
and the encoder cannot substitute the general one.

Capture that claims to be complete has to be checkable, and a definitions
chapter hands us an invariant for free: it is alphabetical. An entry that
sorts before the one above it is either something that is not an entry, or the
tell that a real entry above it was missed and its body absorbed a heading. So
each chapter reports its own ``disorder``, and a chapter with a lot of it is
not a chapter we have read -- it is one we have skimmed.

Run it::

    uv run python -m flats.encode.glossary
    uv run python -m flats.encode.glossary --layer or/multnomah/gresham
    uv run python -m flats.encode.glossary --terms or/multnomah/gresham
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from flats.encode.definitions import CHAPTER, DOCS, _stored
from flats.provenance.sections import splits
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import load_rules
from flats.rules.model import CodeDocument, Layer

#: A section number heading an entry. Most codifiers dot it ("17.04.808");
#: Washington County's Community Development Code hyphenates it ("106-173",
#: "106-10.1"), and a reader that knew only the dotted form found 24 of the
#: county's 225 numbered entries (it now finds 204) -- quadplex and corner lot
#: not among the 24. The hyphenated form wants a three-digit section so a
#: range like "12-18" in prose does not open an entry.
#: Durham numbers chapter, section and entry with a single-digit section
#: ("12.2.29 “Quadplex” means"), which the dotted form's two-digit middle
#: refused, so its glossary read as nine entries out of forty-three. That
#: form wants all three numbers, so a decimal like "3.5" in prose does not
#: open an entry.
_SECTION = (
    r"(?:\d{1,3}\.\d{2,4}(?:\.\d{1,4})?|\d{1,2}\.\d\.\d{1,3}"
    r"|\d{3}-\d{1,3}(?:\.\d{1,3})?)"
)

#: An entry opens its own line: an optional bullet or list marker, the term,
#: a separator, then the body. The term is a noun phrase, so it is bounded --
#: a line of prose that happens to contain a period is not an entry, and the
#: length cap is what says so.
ENTRY = re.compile(
    # A bullet and whatever the extraction padded after it. Portland's chapter
    # sets a bullet at the left margin and the term forty spaces later, so a
    # fixed-width prefix reads its entire glossary as prose.
    r"^(?:[•·▪◦*(\-–—]\s*){0,2}"
    # A list marker, if the code numbers them. A marker in full parentheses
    # may be any short letter run -- Rivergrove letters its whole glossary
    # "(a)" through "(z)", and a class of roman numerals matched three of
    # them and read the other twenty-three as prose.
    # A BARE letter marker -- "A." not "(A)" -- but only when the term after it
    # is quoted. Fairview's Village glossary letters its ten entries A through
    # J, and the roman-numeral class matched exactly one of them: I, for "Tower
    # element". Widening the class to every letter without the quote lookahead
    # would make any capitalised word followed by a full stop a candidate term,
    # which is most of a code. The quote is what says a word is being named.
    r"(?:\((?:[0-9]{1,3}|[A-Za-z]{1,3})\)\s+|[A-Za-z]{1,2}[.)]\s+(?=[\"“])"
    r"|\(?[0-9ivxIVX]{1,5}[.)]\s+)?"
    rf"(?:{_SECTION}\s+)?"  # or a section number
    r"[\"“]?(?P<term>[A-Z][A-Za-z0-9'’/()\-]*(?:(?:,\s|[ ,])(?:[A-Za-z0-9'’/()\-]+)){0,6})[\"”]?"
    r"(?P<sep>\s*[.:]\s+|\s*[–—-]\s+|\s+(?:means|shall mean|refers to|is defined as)\s+)"
    r"(?P<body>\S.*)$"
)

#: The stacked form: the term alone on its line, the body beneath it. Milwaukie
#: and Happy Valley's codifier sets every entry this way, and a rule that only
#: knows the inline form reads their entire chapters as prose.
#:
#: Tigard's codifier closes the quoted term with a dash -- '"Driveway" -' on
#: its own line, the meaning beneath -- and a rule that only knew a full stop
#: or a colon read thirty-two of its entries out of 1,812 lines (2026-10-01).
#: The dash is taken as the separator only after a closing quote, so the
#: unquoted shape reads exactly as it did before -- except an en or em dash
#: with a space before it. Multnomah County sets "Term – meaning" inline, and
#: where the meaning opens with a list it puts the term alone: "Building
#: Height –" over "(a) The vertical distance above a reference datum", and
#: the county's height definition was in no reading (FOLLOWUPS 232). A
#: hyphen still needs the quote: "Dead-" is a broken word.
STACKED = re.compile(
    rf"^(?:{_SECTION}\s+)?" r"[\"“]?(?P<term>[A-Z][A-Za-z0-9'’/()\-]*(?:(?:,\s|[ ,])(?:[A-Za-z0-9'’/()\-]+)){0,6})"
    r"[\"”]?(?:\s*[.:]|(?<=[\"”])\s*[–—-]|\s+[–—])?\s*$"
)

#: The stacked form behind a bullet, which only readable section text makes.
#: Gresham's 3.0100 files its sub-terms under a parent ("Lot." then "• Corner
#: Lot. A lot that has frontage on two or more streets.") and readable text
#: gives each sentence its own line, so the bullet and term are left alone
#: with the meaning beneath: 136 entries -- Corner Lot, Rear Lot Line, Front
#: Yard -- went unread when the chapter was cut (FOLLOWUPS 73, batch 5). The
#: full stop is required: a bulleted list item ("• Townhouses") is not a term.
#: So is a capital on every word but the small ones: a bulleted sentence
#: ("• Changes in the topography of the site.", Portland 33.910) is prose.
#:
#: Portland's 33.910 sets a sub-term under its parent behind an en dash
#: ("Manufactured Dwelling." then "– Manufactured Home.", "– Light Truck.")
#: and a hyphenated word in lower case after the hyphen ("• Off-site
#: Mitigation."); both were read as one line with their meaning in the proof
#: copy and went unread when it was cut (FOLLOWUPS 73, batch 6). A hyphenated
#: word is judged by its first letter, as a title writes it. A dash before "See" is
#: Tigard's separator ('"Story"' over '– See Oregon Residential Specialty
#: Code.'), a pointer, not a term.
STACKED_BULLET = re.compile(
    r"^[•·▪◦–—]\s*(?!See\b)(?P<term>[A-Z][A-Za-z0-9'’/()\-]*(?:(?:,\s|[ ,])(?:[A-Za-z0-9'’/()\-]+)){0,6})\s*\.\s*$"
)

_SMALL_WORDS = frozenset({"a", "an", "and", "as", "at", "by", "for", "in", "of", "on", "or", "the", "to"})


def _titled(term: str) -> bool:
    words = [w.strip("()") for w in re.split(r"[\s,/]+", term) if w.strip("()")]
    return all(w[0].isupper() or w[0].isdigit() or w in _SMALL_WORDS for w in words)


#: A pointer set alone on its line: "See Figure 910-4." Capitalised and closed
#: by a full stop, it has a stacked term's shape, and readable text gives it a
#: line of its own inside a body -- Portland's Corner Lot ends "See Figure
#: 910-4." over "A corner lot may also be a through lot.", and the body
#: stopped at the pointer when 33.910 was cut (FOLLOWUPS 73, batch 6).
_POINTER = re.compile(r"^[\"“]?See\s")


#: Words that make a candidate a clause rather than a name. Readable section
#: text gives every sentence its own line, so a short one closed by a full
#: stop -- "Groves are generally non-linear.", "A facility which provides
#: moorings for houseboats." -- has a stacked term's shape, and one opening
#: "Examples of these reviews include:" or "Unless otherwise indicated, an
#: unspecified setback refers to" has an inline entry's. Portland's 33.910 grew
#: thirteen such "terms" when it was cut, and the second example sat under
#: Houseboat Moorage and cost it its meaning (FOLLOWUPS 73, batch 6). A term
#: is a noun phrase; none of these words belongs in one.
_CLAUSE_WORDS = frozenset(
    {
        "is", "are", "was", "were", "be", "been", "include", "includes",
        "that", "which", "who", "it", "if", "unless", "generally", "may",
        "must", "shall", "each", "otherwise", "these", "those",
    }
)


def _clause(term: str) -> bool:
    return any(w.lower() in _CLAUSE_WORDS for w in re.split(r"[\s,]+", term))


#: A hyphenated word the extraction broke and padded: "Dead-" then column
#: space then "End Street." Read as it stands the hyphen is a separator, and
#: "Dead" was filed as a term meaning "End Street. A street that connects..."
#: (Portland 33.910, FOLLOWUPS 73, batch 6). A separator dash has a space
#: before it; this one touches its word.
_PADDED_HYPHEN = re.compile(r"(?<=[A-Za-z])-\s{2,}(?=[A-Za-z])")


def _stacked(line: str) -> re.Match[str] | None:
    """A term alone on its line, in either stacked form."""
    if _POINTER.match(line):
        return None
    plain = STACKED.match(line)
    if plain is not None:
        return None if _clause(plain.group("term")) else plain
    bulleted = STACKED_BULLET.match(line)
    if bulleted is None or not _titled(bulleted.group("term")) or _clause(bulleted.group("term")):
        return None
    return bulleted

#: What a body has to open with to be a meaning rather than a pointer or a
#: standard. Same rule the corner-lot matcher earned the hard way: a definition
#: opens with a noun phrase, a cross-reference opens with "see", and a standard
#: opens with a preposition or a quantifier.
NOT_A_DEFINITION = re.compile(
    r"^(?:see|on|for|in|where|when|if|no|all|each|every|except|the following)\b", re.I
)

#: The separators that make the guard above unnecessary. "X means ..." is a
#: definition whatever the meaning opens with, and two of Fairview's ten
#: Village terms were thrown away for opening with the word "all" --
#: including "Net acre means all area within a private development zone
#: excluding public rights-of-way", which is the denominator its density
#: floor divides by. The guard is for the AMBIGUOUS separators, a full stop
#: or a dash, where only the shape of the body says whether a meaning or a
#: standard follows. Where the code uses the verb, the code has said so.
SAYS_IT_IS_A_DEFINITION = re.compile(
    r"(?:means|shall mean|refers to|is defined as)", re.I
)

#: Shorter than this and the "body" is a heading, a page number, or the tail of
#: a wrapped line rather than somebody's meaning. Measured after whitespace is
#: collapsed: a layout extraction pads across the column, and "[3.0100- 2]"
#: spread over sixty characters is a page stamp, not a definition.
#:
#: Except where the code names the term in quotation marks, says "means",
#: and ends the meaning with a full stop: then neither a heading nor a page
#: stamp nor a wrap is what follows, and the floor only throws meanings away.
#: Durham's "“Quadplex” means four attached dwelling units on a lot." is 37
#: characters of meaning, and so are its duplex and triplex -- the three words
#: that say which noun the pod is. See `_short_but_whole`.
MIN_BODY = 40

#: Shorter than this and the "term" is a list marker. Gresham's chapter opens
#: with "A  Overlay District Terms and Definitions", and A, B, C and D are not
#: words this city defined. Real short terms -- Lot, Use, Yard -- clear it.
MIN_TERM = 3

#: The codifier's apparatus, which is set exactly like an entry and is not
#: one. Gladstone prints "History  Ord. 1131 2, 1990; Repealed by Ord. 1323"
#: under every repealed section -- sixty of them, each a perfectly formed
#: term-separator-body line about the ordinance rather than about a word.
APPARATUS = re.compile(
    r"^(?:history|editor.?s? note|cross[- ]reference|code reviser|prior history"
    r"|amended|repealed|ord\.?|formerly|renumbered|statutory reference)\b",
    re.I,
)

#: The codifier's page stamp, which sits between entries and looks like a body
#: once the column padding is collapsed out of it.
#: Municode's print of Washington County's code stamps each page "I:18" or
#: "I:19Supp. No. 2" and runs a header in capitals over it -- "106 WASHINGTON
#: COUNTY COMMUNITY DEVELOPMENT CODE", " 106INTRODUCTION AND GENERAL
#: PROVISIONS". A figure caption above one read as a term defined by the page
#: header.
#: Durham heads every page "DURHAM DEVELOPMENT CODE Rev. 11.13.2025", the
#: code's name and its revision date, which is a term ("... Rev"), a full stop
#: and a body to the entry reader; where the page break falls inside a
#: definition, the rest of that meaning was filed under the header's name.
FURNITURE = re.compile(
    r"^\[[^\]]*\]$|^\(\d+\)$|^Page \d+"
    r"|^[IVX]{1,4}:\d{1,3}(?:Supp\. No\. \d+)?$"
    r"|^\d{3} ?[A-Z][A-Z ,&'-]{15,}$"
    r"|^[A-Z][A-Z ]{10,}\bCODE Rev\. \d{1,2}\.\d{1,2}\.\d{4}$",
    re.I,
)

#: Where a publisher's page stops being the code and starts being the site.
#: oregon.public.law prints the same footer under every rule -- a newsletter
#: sign-up, a bar referral service, a mission statement, an office address --
#: and each heading reads as a stacked entry with a paragraph beneath it.
#: Three of them landed inside Division 46's definitions and put the chapter
#: out of alphabetical order, which is the signal reserved for a reading that
#: went wrong. None of these phrases is a heading a municipal code prints.
PUBLISHER_FOOTER = re.compile(
    r"^(?:stay connected|get legal help|committed to public service"
    r"|trust but verify|about this site)\s*$",
    re.I,
)

#: A term that opens with a pointer is the tail of somebody else's entry.
_CROSS_REFERENCE = re.compile(r"^(?:see|also|and|or|of|the)\b", re.I)

#: A bullet at the head of an entry's own line. Portland files sub-terms this
#: way -- "Setback." at the margin, then "• Front Setback.", "• Rear Setback."
#: -- and a sub-list is ordered however its codifier wanted it.
#:
#: The hyphen is a bullet too, and it took Wood Village to notice: its glossary
#: nests "- LIGHT TRUCK.", "- MEDIUM TRUCK.", "- HEAVY TRUCK." under TRUCK, and
#: "- MOTOR HOME.", "- ACCESSORY RECREATIONAL VEHICLE." under RECREATIONAL
#: VEHICLE. Read flat they are five entries filed out of alphabet in the middle
#: of the V's; read as the list items they are printed as, they are ordered by
#: their parent like Portland's setbacks. The space after it is required --
#: without it "-5 ft" and "-- see below" are bullets, and a hyphen touching its
#: word is a compound rather than a marker.
_BULLETED = re.compile(r"^(?:[•·▪◦]|-\s)")

#: A decimal of another entry's number, which is where Washington County
#: files a term under its parent: "106-113 Lot Line", then "106-113.1 Front
#: Lot Line" to ".3 Side Lot Line"; "106-10 Airport", then ".1 Aircraft" to
#: ".10 Federal Aviation Administration". The children are ordered by their
#: parent, the same statement Portland makes with a bullet. Hyphenated form
#: only: a dotted code's third number is the section itself.
_SUBSECTION = re.compile(r"^\d{3}-\d{1,3}\.\d{1,3}\s")

#: A list marker alone on the line above an entry, which is the same nesting
#: said with a letter instead of a bullet. Milwaukie writes "Garage" at the
#: margin, then "A." on its own line, then "Carport" beneath it.
_MARKER_ONLY = re.compile(r"^\(?[0-9a-zA-Z]{1,3}[.)]$")

_SPACE = re.compile(r"\s+")


def _collapse(text: str) -> str:
    return _SPACE.sub(" ", text).strip()

#: Longer than this and the "term" is a sentence.
MAX_TERM = 60


@dataclass(frozen=True, slots=True)
class Entry:
    """One defined term, as the jurisdiction wrote it."""

    layer: str
    doc: str
    line: int
    term: str
    text: str
    #: How it was set: inline on one line, or the term alone above its body.
    shape: str = "inline"
    #: True where this entry is an item in a list under the entry above it.
    #: A chapter's alphabet is a property of its top-level list; Portland's
    #: six setbacks and Milwaukie's carport are ordered by their parent, and
    #: judging them against the chapter's sequence measured our reading rather
    #: than theirs.
    nested: bool = False

    @property
    def quote(self) -> str:
        return f"{self.doc}#L{self.line}"

    @property
    def key(self) -> str:
        """The term as it sorts: case-folded, punctuation dropped."""
        return re.sub(r"[^a-z0-9 ]", "", self.term.lower()).strip()


@dataclass(frozen=True, slots=True)
class Chapter:
    """One jurisdiction's definitions chapter, as read."""

    layer: str
    doc: str
    entries: tuple[Entry, ...]
    #: Entries that sort before the entry above them. A chapter is
    #: alphabetical; disorder is where capture is doubtful.
    disorder: tuple[Entry, ...]
    #: Lines in the stored document, so thinness can be measured.
    lines: int = 0
    #: Entries that define a word by sending it to another: "Street – See
    #: road." Kept apart from ``entries``, which are meanings (FOLLOWUPS 232).
    #: ``text`` is the term pointed at.
    pointers: tuple[Entry, ...] = ()

    @property
    def orderly(self) -> bool:
        return len(self.disorder) <= max(1, len(self.entries) // 20)

    @property
    def density(self) -> float:
        """Entries per hundred lines of chapter."""
        return 100.0 * len(self.entries) / self.lines if self.lines else 0.0

    @property
    def thin(self) -> bool:
        """Too few entries for the size of the chapter to be a full reading.

        Disorder catches entries we invented. Nothing catches entries we
        missed -- a chapter set in a shape the matcher does not know reads as
        a handful of perfectly ordered entries and looks like success. Density
        is the other direction: a definitions chapter is mostly definitions,
        so a thousand lines yielding thirty of them is a shape nobody has
        taught this module yet.
        """
        return self.lines > 200 and self.density < 3.0

    @property
    def read_whole(self) -> bool:
        return self.orderly and not self.thin


def _misfiled(term: str, body: str) -> bool:
    """Whether this "body" is really the next entry, or a pointer to another.

    Portland's chapter wraps a long term across two lines and pads a bullet
    forty spaces from the margin, which produces two ways to file one term's
    meaning under another term's name: a heading whose line beneath is the
    *next* entry rather than its own body, and a term that is only the first
    word of itself. Both leave the same trace -- a body that is a well-formed
    entry in its own right -- and both are worse than missing the entry, so
    the trace is fatal.
    """
    if _CROSS_REFERENCE.match(term):
        return True
    inside = ENTRY.match(body)
    if inside is None or not MIN_TERM <= len(inside.group("term")) <= MAX_TERM:
        return False
    # ...unless the body opens by quoting its own heading back. A codifier that
    # numbers its entries usually prints the term twice -- "17.04.808 Net
    # density." and then "Net density" means ... -- and the second printing is
    # this entry's body, not the next entry. Read as a misfiling it discarded
    # 99 of Oregon City's 118 definitions, including the one every density
    # value in that city is measured on.
    #
    # The heading is often the index form and the body the reading form:
    # "17.04.665 Lot, corner." over "Corner lot" means ... Same words, filed
    # for an alphabetical list rather than for a sentence, so the comparison
    # is on the words and not on their order.
    return _words(inside.group("term")) != _words(term)


def _key(term: str) -> str:
    """A term as it compares: case-folded, punctuation dropped, collapsed."""
    return _collapse(re.sub(r"[^a-z0-9 ]", " ", term.lower()))


def _words(term: str) -> tuple[str, ...]:
    """A term as a sorted bag of words, so an inversion compares equal."""
    return tuple(sorted(_key(term).split()))


#: A numbered heading that qualifies its term in parentheses before the full
#: stop: "106-211 Townhouses (or attached dwelling units on separate lots).
#: Dwelling units that ...". ENTRY caps a term at seven words, so the
#: qualifier pushed both of Washington County's middle-housing use words --
#: 106-211 Townhouses and 106-143 Multi-Dwelling Structure -- out of its
#: glossary, and the word cards for *townhouse* and *multifamily* read the
#: county as silent on them (FOLLOWUPS 222). Only behind a section number, so
#: a parenthesis in prose never opens an entry; the qualifier may wrap onto
#: the next line, as 106-143's does.
QUALIFIED = re.compile(
    rf"^{_SECTION}\s+"
    r"(?P<term>[A-Z][A-Za-z0-9'’/\-]*(?:\s+[A-Za-z0-9'’/\-]+){0,4}\s+\([^()]{3,90}\))"
    r"\s*\.\s+(?P<body>\S.*)$"
)
_NUMBERED = re.compile(rf"^{_SECTION}\s")

#: eCode360's section heading, "§ 17.06.290. Lot, corner.", and the codifier's
#: reference line it prints under every section.
_SIGNED_HEADING = re.compile(rf"^§\s*{_SECTION}\.\s+(?P<rest>\S.*)$")
_STATUTORY = re.compile(r"^statutory reference\b", re.I)
_MEANS = re.compile(r"\bmeans\b")


def _qualified(lines: Sequence[str], i: int) -> tuple[re.Match[str] | None, int]:
    """A QUALIFIED heading at line ``i``, and the last line it used."""
    first = lines[i].strip()
    if "(" not in first or not _NUMBERED.match(first):
        return None, i
    found = QUALIFIED.match(first)
    if found is not None:
        return found, i
    if first.count("(") > first.count(")") and i + 1 < len(lines):
        found = QUALIFIED.match(_collapse(first + " " + lines[i + 1].strip()))
        if found is not None:
            return found, i + 1
    return None, i


#: A glossary lettered A., B., C. with the term unquoted: "A. Airport Hazard. Any
#: structure ..." (Wood Village 410.030). A bare letter needs a quoted term in
#: :data:`ENTRY` (Fairview's reason), so a run of these is quoted in place --
#: only where the markers run A, B, C ... unbroken from A, at least three deep,
#: which is the shape of a list of terms and not of a capitalised sentence --
#: and only inside a declared ``definitions_at`` span, so a lettered sub-list
#: inside a whole-code glossary is read as before. Added by the rel15 pack
#: (2026-11-29) for docs-b1-232's Wood Village 410.030.
#: The body may stand on the next line (the stacked form): library-242a's clean
#: text of 410.030 sets each term alone (rel17 coverage pack, 2026-12-05).
_LETTERED = re.compile(
    r"^(?P<mark>[A-Z])\.\s+(?P<term>[A-Z][A-Za-z0-9'’/()\-]*(?:\s+[A-Za-z0-9'’/()\-]+){0,5})\.(?:\s+(?P<body>\S.*))?$"
)


#: A glossary numbered within each letter with the term in capitals: "A1.   ABUT/
#: ABUTTING LOTS ..." then "A2.   ACCEPT. To receive ..." (Forest Grove FGDC
#: 17.12.210). Quoted in place only inside a declared ``definitions_at`` span and
#: only where at least ten such lines run in order (A1 < A2 < ... < B1), the
#: shape of a list of terms; a term with no body on its line is read in the
#: stacked form. Added by the rel19 pack (2026-12-12) for the forest-grove lane.
_NUMBERED_TERM = re.compile(
    r"^(?P<mark>[A-Z])(?P<n>\d{1,3})\.\s+(?P<term>[A-Z0-9][A-Z0-9 ,/'’()&\-]*[A-Z0-9)])\.(?:\s+(?P<body>\S.*))?$"
)


def _numbered_terms(lines: list[str]) -> list[str] | None:
    """``lines`` with a run of :data:`_NUMBERED_TERM` lines quoted, or None."""
    found = [(i, m) for i, line in enumerate(lines) if (m := _NUMBERED_TERM.match(line.strip()))]
    keys = [(m.group("mark"), int(m.group("n"))) for _, m in found]
    in_order = sum(1 for a, b in zip(keys, keys[1:]) if b > a)
    if len(found) < 10 or in_order < 0.9 * (len(found) - 1):
        return None
    out = list(lines)
    for i, m in found:
        body = m.group("body")
        out[i] = f'"{m.group("term")}". {body}' if body else f'"{m.group("term")}".'
    return out


def _quote_lettered(lines: list[str]) -> list[str]:
    """``lines`` with an unbroken A, B, C ... run of lettered terms quoted."""
    return _lettered(lines)[0]


def _lettered(lines: list[str]) -> tuple[list[str], frozenset[int]]:
    """:func:`_quote_lettered`, and the lines of a two-term span it quoted.

    Those lines are entries on the reader's declaration alone, so the
    opening-word guard (:data:`NOT_A_DEFINITION`) is not asked of them:
    Canby's two parking terms open "Except where otherwise specified" and
    "Where employees are specified" (16.10.020, FOLLOWUPS 232-32b).
    """
    best: list[tuple[int, re.Match[str]]] = []
    run: list[tuple[int, re.Match[str]]] = []
    for i, line in enumerate(lines):
        m = _LETTERED.match(line.strip())
        if m is None:
            continue
        if m.group("mark") == chr(ord("A") + len(run)):
            run.append((i, m))
        elif m.group("mark") == "A":
            run = [(i, m)]
        if len(run) > len(best):
            best = list(run)
    # Two deep is enough where the run is every lettered line the span holds:
    # Canby 16.10.020 declares two terms, "A. Floor Area." and "B. Employees."
    # (FOLLOWUPS 232-32b), and the declared span is a reader's word that the
    # lines are a glossary. A longer span with a stray A., B. sub-list inside
    # an entry still needs three.
    marked = sum(1 for line in lines if _LETTERED.match(line.strip()))
    pair = len(best) == 2 and marked == 2
    if len(best) < 3 and not pair:
        return lines, frozenset()
    out = list(lines)
    for i, m in best:
        body = m.group("body")
        # A term alone on its line is set as the stacked form reads it, unlettered.
        out[i] = f'{m.group("mark")}. "{m.group("term")}". {body}' if body else f'"{m.group("term")}".'
    return out, frozenset(i for i, _ in best) if pair else frozenset()


#: The ORS pages are stored with every non-ASCII character as U+FFFD: the
#: indent of non-breaking spaces, the curly quotes round a term and the section
#: sign. Inside a glossary a leading run is the indent and any other one is
#: taken as a quote, which is what stands round an ORS term ('(1) "County
#: road" means'). Only the ORS documents hold the character, so no other
#: reading moves. Added by the rel17 coverage pack (2026-12-05) when read-223-220
#: stored ORS 368.001 and 801.305, the first ORS definitions held.
_REPLACED_LEAD = re.compile("^\ufffd+")
_ORS_HEADING = re.compile(r'^\d{1,3}[A-Z]?\.\d{3}\s+"[^"]+\."\s+(?=\(\d)')


def _unreplace(line: str) -> str:
    if "\ufffd" not in line:
        return line
    line = _REPLACED_LEAD.sub(lambda m: " " * len(m.group()), line).replace("\ufffd", '"')
    # A one-definition section heads its text with the term: '801.305 "Highway."
    # (1) "Highway" means ...'. The heading is blanked so the numbered entry reads.
    return _ORS_HEADING.sub(lambda m: " " * len(m.group()), line)


def _entries(text: str, *, layer: str, doc: str, offset: int = 0, lettered: bool = False) -> list[Entry]:
    lines = [_PADDED_HYPHEN.sub("-", _unreplace(line)) for line in text.splitlines()]
    declared: frozenset[int] = frozenset()
    if lettered:
        lines, declared = _lettered(lines)
        lines = _numbered_terms(lines) or lines
    out: list[Entry] = []
    spoken_for: set[int] = set()
    for i, raw in enumerate(lines):
        stripped = raw.strip()
        if not stripped or i in spoken_for:
            continue
        nested = (
            bool(_BULLETED.match(stripped))
            or bool(_SUBSECTION.match(stripped))
            or _under_a_marker(lines, i)
        )
        if PUBLISHER_FOOTER.match(stripped):
            # Everything below is the website, not the chapter.
            break
        if FURNITURE.match(stripped):
            # The page's own stamp or running header: never a term, and a
            # body taken from beneath it is the tail of the entry above.
            continue
        inline = ENTRY.match(stripped)
        if (
            inline is not None
            and MIN_TERM <= len(inline.group("term")) <= MAX_TERM
            and not _clause(inline.group("term"))
        ):
            body = _collapse(inline.group("body"))
            whole = _whole(lines, i + 1, body)
            if (
                # Length is asked of the whole body, wraps included. Multnomah
                # County's chapter is set in a 45-character column, so most of
                # its meanings open with a line too short to be one -- and
                # "Accessory Use - A lawful use that is" was thrown away for
                # being 35 characters of a 96-character definition. `_whole`
                # stops at the next entry, so a fragment that really is one
                # still cannot borrow length from the entry beneath it.
                (len(whole) >= MIN_BODY or _short_but_whole(stripped, inline, whole))
                and (
                    SAYS_IT_IS_A_DEFINITION.search(inline.group("sep"))
                    or not NOT_A_DEFINITION.match(body)
                    or i in declared
                )
                and not APPARATUS.match(inline.group("term"))
                and not APPARATUS.match(body)
                and not _misfiled(inline.group("term"), body)
            ):
                out.append(
                    Entry(
                        layer=layer,
                        doc=doc,
                        line=i + 1 + offset,
                        term=inline.group("term").strip(),
                        text=whole,
                        nested=nested,
                    )
                )
                continue
        qualified, last = _qualified(lines, i)
        if qualified is not None:
            body = _collapse(qualified.group("body"))
            whole = _whole(lines, last + 1, body)
            if (
                len(whole) >= MIN_BODY
                and not NOT_A_DEFINITION.match(body)
                and not APPARATUS.match(body)
            ):
                out.append(
                    Entry(
                        layer=layer,
                        doc=doc,
                        line=i + 1 + offset,
                        term=_collapse(qualified.group("term")),
                        text=whole,
                        nested=nested,
                    )
                )
                spoken_for.update(range(i + 1, last + 1))
                continue
        heading = _SIGNED_HEADING.match(stripped)
        if heading is not None:
            # eCode360 prints each defined word as its own section, "§ 17.06.290.
            # Lot, corner." over a "Statutory Reference:" line and then the
            # meaning (Gladstone since 2026-11, FOLLOWUPS 218). The term is the
            # heading's and the body is the line under the reference, or under
            # the heading where a section prints none. Only with the reference
            # line or a quoted term and "means" beneath: a chapter heading such
            # as "§ 19.201. Definitions." over its opening sentence is not an
            # entry, nor is Cornelius's letter heading "§ 18.195.060. F
            # definitions." over its first stacked term.
            head = heading.group("rest")
            at, raw_body = _below(lines, i)
            if at >= 0 and _STATUTORY.match(raw_body):
                at, raw_body = _below(lines, at)
            elif not (raw_body.startswith(("“", '"')) and _MEANS.search(raw_body)):
                continue
            if at < 0:
                continue
            stacked = _stacked(head)
            if stacked is None or not MIN_TERM <= len(stacked.group("term")) <= MAX_TERM:
                continue
            body = _collapse(raw_body)
            whole = _whole(lines, at + 1, body)
            whole_but_short = False
        else:
            head = stripped
            stacked = _stacked(stripped)
            if stacked is None or not MIN_TERM <= len(stacked.group("term")) <= MAX_TERM:
                continue
            at, raw_body = _below(lines, i)
            body = _collapse(raw_body)
            whole = _whole(lines, i + 2, body)
            # The stacked twin of `_short_but_whole`. eCode360 sets a quoted
            # term on its own line over its meaning, and Gladstone 17.27.090(25)
            # is then "“Top of bank”" over "means the same as “bank-full
            # stage.”" -- 37 characters, under the floor, and dropped on the
            # 2026-11 re-fetch where the one-line print had kept it. The quotes
            # on the term, the verb opening the body and the closing stop are
            # what say the meaning was read to its end.
            whole_but_short = (
                stripped.startswith(("“", '"'))
                and _MEANS.match(body) is not None
                and whole.rstrip("”\"").endswith(".")
            )
        # A term the codifier marked is over its meaning by the codifier's own
        # say-so, whatever word the meaning opens with. Tigard's '"Lot width" -'
        # opens "For lots with straight front lot lines, lot width is ..." and
        # the "for" that marks a standard dropped the city's own definition, so
        # the word card led with the pointer "Lot Width - See Lot-Related
        # Definitions" and the measuring point went unread (FOLLOWUPS 232,
        # 18.30/18.30.020.txt#L542-L543).
        # A marked "See ..." is still a pointer (Tigard's "Special flood hazard
        # area" - 'See "Area of special flood hazard" above').
        marked = bool(_MARKED.search(stripped)) and not body.lower().startswith("see ")
        if (len(whole) < MIN_BODY and not whole_but_short) or (
            NOT_A_DEFINITION.match(body) and not marked
        ):
            continue
        if APPARATUS.match(stacked.group("term")) or APPARATUS.match(body):
            continue
        if _misfiled(stacked.group("term"), body):
            continue
        if _carries_on(head, body):
            continue
        if (_stacked(body) and not _MARKED.search(stripped)) or FURNITURE.match(body):
            # A term the codifier marked (Tigard's '"Building height" -') is
            # over its body by the codifier's own say-so: "The exterior
            # vertical measurement of a building." is a sentence with a full
            # stop, a stacked term's shape, and reading it as the next term
            # lost Tigard's building height (FOLLOWUPS 232).
            # The line beneath is another term, or the page stamp between two
            # of them. Either way this entry's body is somewhere we did not
            # look, and inventing one from the next heading would put one
            # term's meaning under another term's name.
            continue
        out.append(
            Entry(
                layer=layer,
                doc=doc,
                line=i + 1 + offset,
                term=stacked.group("term").strip(),
                text=whole,
                shape="stacked",
                nested=nested,
            )
        )
        # This entry's body is spoken for. Read on its own it is often a
        # perfectly good inline entry for the same term, and capturing it
        # again would file one meaning twice under two line numbers.
        if at >= 0:
            spoken_for.add(at)
    return out


#: A pointer's body: "See road." and nothing else.
_SEE_ONLY = re.compile(r"^[Ss]ee\s+(?P<target>[A-Za-z][A-Za-z ,'\-]{1,60}?)\s*\.?$")


def _pointers(text: str, *, layer: str, doc: str, offset: int = 0) -> list[Entry]:
    """Entries that send a word to another: "Street – See road." (FOLLOWUPS 232).

    The guard that keeps "see" out of a meaning is right -- a pointer is not
    a definition -- and it threw the word away with it, so a code that
    defines *street* by sending it to *road* read as silent on street.
    """
    out: list[Entry] = []
    for i, raw in enumerate(text.splitlines()):
        inline = ENTRY.match(raw.strip())
        if inline is None or not MIN_TERM <= len(inline.group("term")) <= MAX_TERM:
            continue
        see = _SEE_ONLY.match(inline.group("body").strip())
        if see is None:
            continue
        out.append(
            Entry(
                layer=layer,
                doc=doc,
                line=i + 1 + offset,
                term=inline.group("term").strip(),
                text=see.group("target").strip(),
                shape="pointer",
            )
        )
    return out


def _says_so(line: str, inline: re.Match[str]) -> bool:
    """Whether the line quotes its term and then defines it with the verb.

    Both, because each alone is common in prose: a standard quotes a term it
    applies ("the “Front Yard” shall be"), and a sentence says what a word
    means without naming it as an entry. Together, on a line that opens with
    the term, they are the codifier's own statement that this is an entry.
    """
    before = line[: inline.start("term")].rstrip()
    after = line[inline.end("term") :]
    return (
        before.endswith(("\"", "“"))
        and after.startswith(("\"", "”"))
        and bool(SAYS_IT_IS_A_DEFINITION.search(inline.group("sep")))
    )


def _short_but_whole(line: str, inline: re.Match[str], whole: str) -> bool:
    """A body under the floor that is nonetheless a finished meaning.

    The quotation marks and the verb (`_says_so`) say it is an entry; the
    closing full stop says the meaning was read to its end. Without the stop
    King City's "“Comprehensive plan” means the current King" was filed with
    its last line, "City Comprehensive Plan.", mistaken for the next term.
    """
    return _says_so(line, inline) and whole.endswith(".")


#: How far a definition is allowed to run before the reader is being shown
#: the rest of the chapter rather than the rest of the meaning.
MAX_BODY_LINES = 14


def _whole(lines: Sequence[str], start: int, first: str) -> str:
    """A definition's body, including the lines it wraps onto.

    A body captured one line deep reads as a sentence that stops mid-clause,
    and a legend of half-definitions is worse than no legend: it looks like
    the meaning was consulted. Continuation runs until the next entry opens,
    the codifier's apparatus starts, or the page does.
    """
    body = [first]
    window = lines[start : start + MAX_BODY_LINES]
    for k, raw in enumerate(window):
        stripped = raw.strip()
        if not stripped and _bridged(body[-1], window[k + 1 : k + 2]):
            continue
        if not stripped or FURNITURE.match(stripped) or APPARATUS.match(stripped):
            break
        opens = ENTRY.match(stripped)
        if opens is not None and MIN_TERM <= len(opens.group("term")) <= MAX_TERM:
            break
        if _stacked(stripped) and not _closes(body[-1], stripped) and not _LEAD_IN.search(stripped):
            break
        body.append(stripped)
    return _collapse(" ".join(body))


def _bridged(above: str, below: Sequence[str]) -> bool:
    """One blank line inside a sentence, which a page break leaves behind.

    Portland's 11/1/26 reprint extracts Corner Lot as "... has frontage on
    more than", a blank line, then "one intersecting street, ...": the page
    break sits mid-clause (33.910.definitions.txt#L714-L718). Ending the body
    at the blank filed half a definition, the 120-degree curve rule lost
    (2026-11-10). A blank is stepped over only when the line above stops on a
    word with no sentence ended and the line below opens in lower case, so a
    blank between two entries, or after a finished sentence, still ends it.
    """
    if not below:
        return False
    nxt = below[0].strip()
    return bool(above) and above[-1].isalpha() and bool(nxt) and nxt[0].islower()


#: Where no sentence ends: a comma, or a conjunction, article or preposition
#: whose object is still to come.
_IN_FLIGHT = re.compile(
    r"(?:,|\b(?:and|or|nor|the|a|an|of|to|by|with|for|from|including))$", re.I
)


def _closes(above: str, line: str) -> bool:
    """Whether a heading-shaped line is really the end of the body above it.

    A short capitalised line reads as the next stacked term, but not when it
    finishes a sentence still in flight: Durham's middle housing is
    "Duplexes, Triplexes, Quadplexes, Cottage Clusters, and" over
    "Townhouses.", and stopping there filed half a meaning, which the
    docstring above says is worse than none. Only the plain case, both ends
    marked: the line above stops on a comma or a word no sentence ends on,
    and this line ends the sentence. A line with no closing mark is too
    common to read as a wrap -- Beaverton's "Effective on 6/1/2012" stamp,
    Sherwood's "Figure 1. Areas Excluded from" over "Floor Area Calculation".
    """
    return bool(_IN_FLIGHT.search(above.rstrip())) and line.endswith(".")


#: A lowercase body may open only with the verb that defines: "Lot" over
#: "means an area of land". Any other lowercase opening is a sentence that
#: carries on from the line above, and the line above is a fragment, not a
#: term -- the readable text keeps one page per line, so Tualatin's
#: "Examples of neighborhood" ends a page above "activity centers include".
_DEFINING_VERB = re.compile(
    r"^(?:means|mean|shall\s+mean|shall\s+include|includes|include|is|are|refers|describes|relates|provides)\b"
)

#: A sentence that introduces a list: "Deductions include:" over "(1) The
#: following sensitive land areas". One sentence per line sets it alone,
#: where it reads as a stacked term, but it is the middle of a meaning.
#: Troutdale's "Structure, for insurance purposes, means:" over its list is
#: a term all the same, so the verb that defines does not count.
_LEAD_IN = re.compile(r"\b(?!means:)[a-z]+:$")

#: The codifier's own mark that a line is a term: a closing quote, then a
#: dash. Tigard's "Public infrastructure" - sits over "structures in the
#: public right-of-way", a lowercase body that does not open with a verb.
_MARKED = re.compile(r"[\"”]\s*[–—-]$")


def _carries_on(term_line: str, body: str) -> bool:
    """Whether a heading-shaped line is really part of a running sentence."""
    if _MARKED.search(term_line):
        return False
    if body[:1].islower() and not _DEFINING_VERB.match(body):
        return True
    return bool(_LEAD_IN.search(term_line))


def _under_a_marker(lines: Sequence[str], i: int) -> bool:
    """Whether the nearest line above this one is a bare list marker.

    Codes that nest without bullets put the marker on its own line: "Garage",
    then "A.", then "Carport". The marker says the term beneath belongs to the
    term above, which is the same statement Portland makes with a bullet.
    """
    for j in range(i - 1, max(i - 4, -1), -1):
        stripped = lines[j].strip()
        if not stripped:
            continue
        return bool(_MARKER_ONLY.match(stripped))
    return False


def _below(lines: Sequence[str], i: int) -> tuple[int, str]:
    """The first non-blank line under an entry, which is its body, and where.

    The index matters: a codifier that opens a body by quoting its own heading
    back writes a line that is a well-formed entry on its own, and a scanner
    that read every line independently filed the same term twice -- 105 times
    over in Gladstone. Knowing which line the body was taken from is what lets
    the scan step over it.
    """
    for j in range(i + 1, min(i + 3, len(lines))):
        stripped = lines[j].strip()
        if stripped:
            return j, stripped
    return -1, ""


def _disorder(entries: Sequence[Entry]) -> list[Entry]:
    """The smallest set of entries whose removal leaves the chapter in order.

    The obvious version -- flag anything sorting below the highest key so far
    -- is worthless here, because a chapter's front matter sits above its
    entries and one stray heading keyed "general" condemns every real entry
    from A to F. What is wanted is the *fewest* offenders, so this takes the
    longest non-decreasing run of keys and calls everything outside it
    disorder. A chapter is alphabetical; whatever cannot fit that is either
    not an entry or the tell that a real one above it was missed.

    Nested entries sit this out. The invariant belongs to the chapter's
    top-level list -- a sub-list under one heading is ordered however its
    codifier wanted, and Portland's runs Historic, Conservation, National
    Register by significance rather than by letter. Judged against the
    chapter's sequence they produced ten findings about our reading and none
    about Portland's code.
    """
    top = [e for e in entries if not e.nested]
    return [e for run in _runs(top) for e in _out_of_order(run)]


#: Entries a run needs before a backwards key can be read as a second
#: glossary rather than as one entry filed in the wrong place.
_ALPHABET = 3


def _runs(entries: Sequence[Entry]) -> list[list[Entry]]:
    """A chapter's alphabetical runs, because some chapters have several.

    Gresham's definitions open with a general glossary and then start over for
    overlay districts, renewable energy, trees and temporary uses -- four more
    alphabets under one chapter number. Measured as one sequence each restart
    reads as a hundred broken entries, which is a measurement of our reading
    and not of theirs. A restart is a key that sorts backwards, *stays*
    forwards after -- the entries following it continue from where it began --
    and leaves an alphabet behind it. That last clause is what keeps one stray
    heading above the entries from reading as a one-entry glossary of its own:
    one entry is not an alphabet, it is the offender this measure names.
    """
    runs: list[list[Entry]] = [[]]
    for i, entry in enumerate(entries):
        current = runs[-1]
        if (
            len(current) >= _ALPHABET
            and entry.key < current[-1].key
            and _sustained(entries, i)
        ):
            runs.append([entry])
            continue
        current.append(entry)
    return [run for run in runs if run]


def _sustained(entries: Sequence[Entry], i: int) -> bool:
    """Whether the entries after ``i`` carry on from it in order."""
    window = entries[i : i + 5]
    if len(window) < 3:
        return False
    forward = sum(1 for a, b in zip(window, window[1:]) if a.key <= b.key)
    return forward >= len(window) - 2


def _out_of_order(entries: Sequence[Entry]) -> list[Entry]:
    keys = [e.key for e in entries]
    # Patience sorting: tails[i] is the smallest key ending a run of length
    # i+1, and `where` remembers each entry's predecessor so the run can be
    # walked back out.
    tails: list[int] = []
    where: list[int] = [-1] * len(keys)
    for i, key in enumerate(keys):
        low, high = 0, len(tails)
        while low < high:
            mid = (low + high) // 2
            if keys[tails[mid]] <= key:
                low = mid + 1
            else:
                high = mid
        where[i] = tails[low - 1] if low else -1
        if low == len(tails):
            tails.append(i)
        else:
            tails[low] = i

    keep: set[int] = set()
    cursor = tails[-1] if tails else -1
    while cursor >= 0:
        keep.add(cursor)
        cursor = where[cursor]
    return [e for i, e in enumerate(entries) if i not in keep]


def declared_all(layer: Layer) -> list[CodeDocument]:
    """Every document that holds some of this jurisdiction's definitions.

    Most codes publish one chapter called Definitions and the name is enough to
    find it; some print a glossary inside a chapter about something else, and
    the only thing that can say where that starts is somebody who read it.

    A jurisdiction can do BOTH, and Fairview is the first that does: 19.13
    defines 214 terms for the whole code and 19.110.040 defines ten more that
    apply only inside Fairview Village. This returned one document until
    2026-09-02, first match wins, and declaring the span on 19.110 therefore
    did not add ten terms -- it REPLACED two hundred and fourteen with one.
    Named chapters come first so `declared` still answers "which chapter is
    this city's glossary" with the chapter rather than with a span inside
    something else.
    """
    named = [doc for doc in layer.code if CHAPTER.search(f"{doc.id} {doc.title}")]
    spans = [doc for doc in layer.code if doc.definitions_at and doc not in named]
    return named + spans


def declared(layer: Layer) -> CodeDocument | None:
    """The one document a report should name as this jurisdiction's glossary."""
    found = declared_all(layer)
    return found[0] if found else None


def _span(raw: str) -> tuple[int, int]:
    first, _, last = raw.partition("-")
    return int(first.lstrip("L")), int(last.lstrip("L"))


def read(layer: Layer) -> Chapter | None:
    """One jurisdiction's definitions, if it declared them and we hold them."""
    found = read_all(layer)
    return found[0] if found else None


def read_all(layer: Layer) -> list[Chapter]:
    """Every definitions chapter this jurisdiction declared and we hold."""
    stored = {p.stem: p for p in _stored(layer.layer)}
    cut = splits(ProvenanceStore(DOCS))
    out: list[Chapter] = []
    for doc in declared_all(layer):
        path = stored.get(doc.id)
        if path is not None:
            out.extend(_read_one(layer, doc, path, span) for span in _spans(doc))
            continue
        # A declared chapter cut into section files is read in its sections,
        # so every entry is quoted where a citation of it points. A span is
        # lines of the proof copy, and is read there.
        proof = cut.get(f"{layer.layer}/{doc.id}.txt")
        if proof is None:
            continue
        if doc.definitions_at:
            out.extend(_read_one(layer, doc, DOCS / proof.proof, span) for span in _spans(doc))
            continue
        # One chapter, read section by section: the entries are quoted where
        # they stand, and the order and density are asked of the chapter.
        # Asked of each section, one stray entry in an eighteen-entry "M"
        # section read as a skimmed chapter (Fairview 19.13.130, 2026-10-24)
        # where the same stray among the chapter's 227 is the noise the
        # tolerance is for.
        parts = [_read_one(layer, doc, DOCS / proof.path(s)) for s in proof.sections]
        entries = tuple(e for part in parts for e in part.entries)
        if entries:
            out.append(
                Chapter(
                    layer=layer.layer,
                    doc=proof.proof,
                    entries=entries,
                    disorder=tuple(_disorder(entries)),
                    lines=sum(part.lines for part in parts),
                    pointers=tuple(p for part in parts for p in part.pointers),
                )
            )
    merged = _per_section(layer, stored, cut)
    absorbed = {d for _, docs in merged for d in docs}
    return [c for c, _ in merged] + [c for c in out if c.doc not in absorbed]


#: A section id and the chapter it is in: "cmc.16.04.380" -> "cmc.16.04".
_SECTION_ID = re.compile(r"^(?P<chapter>(?:[a-z]{2,7}\.)?\d+\.\d+)\.\d+[A-Z]?$")


def _chapter_key(chapter: str) -> str:
    """A chapter id without its publisher prefix, if any."""
    return chapter.split(".", 1)[1] if re.match(r"^[a-z]{2,7}\.", chapter) else chapter


def _per_section(
    layer: Layer, stored: dict[str, Path], cut: dict[str, object]
) -> list[tuple[Chapter, frozenset[str]]]:
    """A definitions chapter the store holds one section per document.

    Canby's codifier serves every section of Chapter 16.04 as its own page,
    so the store holds ``cmc.16.04.380`` (Lot width), ``cmc.16.04.230``
    (Height of building) and about 140 more, each a document of its own.
    Only one of their titles says "interpretation", so the glossary was that
    one section: 1 entry, and every Canby word card read "silent" over a
    chapter of definitions (FOLLOWUPS 232). A declared section whose chapter
    is held this way stands for the chapter, and every sibling is read.
    """
    def _section_path(doc_id: str) -> Path | None:
        plain = stored.get(doc_id)
        if plain is not None:
            return plain
        proof = cut.get(f"{layer.layer}/{doc_id}.txt")
        if proof is None:
            return None
        # A prefixed id ("cmc.16.04.010") is cut as 16.04.010.
        tail = doc_id.split(".", 1)[1] if re.match(r"^[a-z]{2,7}\.", doc_id) else doc_id
        section = next((s for s in proof.sections if s.number == tail), None)
        if section is None:
            section = proof.sections[0] if len(proof.sections) == 1 else None
        return DOCS / proof.path(section) if section is not None else None

    out: list[tuple[Chapter, frozenset[str]]] = []
    seen: set[str] = set()
    for doc in declared_all(layer):
        m = _SECTION_ID.match(doc.id)
        if m is None:
            continue
        key = _chapter_key(m.group("chapter"))
        if key in seen:
            continue
        siblings = [
            (d, _section_path(d.id))
            for d in layer.code
            if (s := _SECTION_ID.match(d.id)) is not None
            and _chapter_key(s.group("chapter")) == key
        ]
        siblings = [(d, path) for d, path in siblings if path is not None]
        if len(siblings) < 2:
            continue
        seen.add(key)
        chapter = _SECTION_ID.match(siblings[0][0].id).group("chapter")  # type: ignore[union-attr]
        parts = [_read_one(layer, d, path) for d, path in siblings]
        entries = tuple(e for part in parts for e in part.entries)
        if not entries:
            continue
        whole = Chapter(
            layer=layer.layer,
            doc=f"{layer.layer}/{chapter}",
            entries=entries,
            disorder=tuple(_disorder(entries)),
            lines=sum(part.lines for part in parts),
            pointers=tuple(p for part in parts for p in part.pointers),
        )
        # Siblings that are one glossary read in alphabetical order, one term
        # per section. Canby's parking chapter 16.10 also holds a declared
        # "Definitions" section (16.10.020), and its siblings read as
        # "General requirements", "Parking lots and access" and table rows,
        # five of 28 out of order: that chapter is not a glossary, and its
        # declared section stands alone as before (FOLLOWUPS 232, 2026-11-29).
        if not whole.orderly:
            continue
        # The declared section was read on its own above; it is now part of
        # its chapter, and one chapter is reported, not two.
        absorbed = {part.doc for part in parts}
        absorbed.update(f"{layer.layer}/{d.id}.txt" for d, _ in siblings)
        out.append((whole, frozenset(absorbed)))
    return out


def _spans(doc: CodeDocument) -> tuple[tuple[int, int] | None, ...]:
    """Each glossary a document declares, or the whole document (None)."""
    return doc.definition_spans or (None,)


def _read_one(
    layer: Layer, doc: CodeDocument, path: Path, span: tuple[int, int] | None = None
) -> Chapter:
    name = path.relative_to(DOCS).as_posix()
    text = path.read_text(encoding="utf-8", errors="replace")
    offset = 0
    if span is None and doc.definitions_at:
        span = doc.definition_spans[0]
    if span is not None:
        # The glossary is a chapter of a larger document, so the scan is
        # bounded and every entry's line number is still the line in the file
        # a reviewer will open. An offset rather than a re-fetch: the same
        # sentence under two document ids would be the same rule with two
        # citations, and the drift check would then have two answers.
        first, last = span
        text = "\n".join(text.splitlines()[first - 1 : last])
        offset = first - 1
    entries = _entries(text, layer=layer.layer, doc=name, offset=offset, lettered=bool(doc.definitions_at))
    # A list the codifier sorted by kind is not asked for an alphabet: King
    # City's 16.24.030 runs residential, then commercial, then community uses
    # (FOLLOWUPS 232). The span is a reader's declaration that it was read.
    by_kind = span is not None and span in doc.spans_by_category
    return Chapter(
        layer=layer.layer,
        doc=name,
        entries=tuple(entries),
        disorder=() if by_kind else tuple(_disorder(entries)),
        lines=len(text.splitlines()),
        pointers=tuple(_pointers(text, layer=layer.layer, doc=name, offset=offset)),
    )


def chapters(layer_id: str | None = None) -> list[Chapter]:
    """Every definitions chapter in the corpus that is on disk."""
    out: list[Chapter] = []
    for identifier, layer in sorted(load_rules().items()):
        if layer_id and identifier != layer_id:
            continue
        out.extend(read_all(layer))
    return out


def render(rows: Sequence[Chapter], *, terms: bool = False) -> str:
    """The glossary as text, for a terminal or a commit message."""
    if terms:
        return "\n".join(
            f"{e.quote:<56} {e.shape:<8} {e.term:<34} {e.text[:70]}"
            for row in rows
            for e in row.entries
        )
    width = max((len(r.layer) for r in rows), default=20)
    lines = [
        f"{r.layer:<{width}}  {len(r.entries):>4} entries  "
        f"{len(r.disorder):>3} out of order  {r.density:>5.1f}/100 lines"
        f"{'' if r.orderly else '  SKIMMED'}{'  THIN' if r.thin else ''}"
        for r in rows
    ]
    lines.append("")
    lines.append(
        f"chapters={len(rows)}  entries={sum(len(r.entries) for r in rows)}  "
        f"read_whole={sum(1 for r in rows if r.read_whole)}  "
        f"skimmed={sum(1 for r in rows if not r.orderly)}  "
        f"thin={sum(1 for r in rows if r.thin)}"
    )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    layer = args[args.index("--layer") + 1] if "--layer" in args else None
    if "--terms" in args:
        layer = layer or args[args.index("--terms") + 1]
        print(render(chapters(layer), terms=True))
        return 0
    print(render(chapters(layer)))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())


__all__ = ["Chapter", "Entry", "chapters", "read", "read_all", "render"]
