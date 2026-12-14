"""Code we know exists and have never fetched.

Every other check in this system reasons about documents in the store. This one
reasons about the documents they *point at*. A code chapter is not a self-
contained statement of anything: it says "subject to the standards of Section
7.0420", "except as provided in Chapter 52", "see TDC 36.410", and each of
those is a sentence that can change a number without appearing anywhere near
it.

Gresham is why this exists. Its rear setbacks were read from Table 4.0130 in
the residential chapter, and the sentence that makes a 26 ft building stand
five feet further back lives in 7.0420, a *design standards* chapter nothing in
the encoding cited. It was found by reading, a year late, across roughly 21,000
lots. Nothing reported it, because every check in the system started from a
document we held, and that document was not held.

So the question here is the one nobody was asking: **which sections do our own
documents reference that we cannot open?**

Resolution is deliberately generous. A reference resolves if any document held
for that jurisdiction prints a heading for it -- codes are extracted with
section numbers at the start of a line, and a whole-title fetch (Oregon City's
Title 17 is one file, Wilsonville's Chapter 4 is another) answers for every
section inside it. What survives is a reference to text that is genuinely not
in the store.

Three rankings, and the last is the one to work from:

``mentions``
    How many times the corpus points at it. A chapter referenced twenty times
    is load-bearing somewhere.
``binding``
    The reference stands within a few lines of text an encoded value was read
    from. That is the Gresham shape exactly -- a standard and, beside it, a
    pointer to the rule that qualifies it. These are not "chapters we might
    want"; they are chapters that qualify numbers this screen is using now.
``fields``
    *Which* numbers, named. Proximity alone cannot tell a design chapter that
    moves a setback from a use table's "Signs -- see Chapter 19.170", and
    those two are the same row under ``binding``: both stand a line from an
    encoded value. Fairview's queue opened on five references to home
    occupations, wireless towers, signs and day care providers, every one of
    them flagged binding, and the ledger had no way to say why they were not
    worth a fetch.

    A reference standing beside a standard that carries a *distance* -- a
    setback, a height, a lot area, anything the fit has slack against -- ranks
    above one standing beside a use permission, because that is what a missed
    chapter eats into. ``FieldDef.has_slack`` already draws that line for the
    scoring code and it is the same line here.

State law (ORS, OAR) is counted separately. It is a different fetch problem
with a different source, and mixing it in would bury a city's own missing
chapter under a hundred boilerplate statutory references.

A reference can also leave this queue without being fetched, and that outcome
needs recording or the queue lies. Gladstone's 17.62.070 was the loudest
reference in the corpus — ten mentions, every one of them beside a number this
screen uses — and all ten are one sentence spanned by ``rowspan`` over ten
table cells: setbacks for manufactured homes in a mobile home park. Reading it
settles it, and nothing in a ledger built on "is the chapter in the store"
could ever see that. So a jurisdiction file may record a ruling::

    crossrefs:
      "17.62.070": >-
        Setbacks for manufactured homes in a mobile home park — neither the
        building nor the tenure this screen places.

A ruling may also carry the *shape* of the decision -- ``other_building``,
``narrows_only``, ``procedure``, ``preempted``, and two that do not close the
row: ``fetch`` is work ordered and ``later`` is work deferred. Closed rows sort
to the bottom and are printed under their own heading rather than hidden; an
ordered one stays in the queue with its note attached, because a decision to
go and read something is not a disposal of it.

Rulings are checked the other way too: a ruling on a reference the corpus no
longer makes is reported as stale, because the chapter was fetched or the
sentence was amended away and either way the note has moved.

Run it::

    uv run python -m flats.encode.crossrefs
    uv run python -m flats.encode.crossrefs or/clackamas/tualatin
    uv run python -m flats.encode.crossrefs --binding
    uv run python -m flats.encode.crossrefs --slack
"""

from __future__ import annotations

import csv
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Collection, Iterable, Iterator, Sequence

from flats.provenance.sections import addresses, splits
from flats.provenance.store import ProvenanceStore, frozen, parse_quote
from flats.rules.fields import FIELDS
from flats.rules.loader import load_rules
from flats.designs.model import Plat
from flats.rules.model import Layer, Value

#: Where the ledger is written, beside the coverage ledger it complements.
LEDGER = Path(__file__).resolve().parents[2] / "data" / "flats" / "crossrefs.csv"

#: How near an encoded citation a reference must stand to count as binding.
#: Wider than a line because a table's "Additional Standards" column and the
#: row it qualifies are printed several lines apart, and narrower than a page
#: because a reference in the next section is about the next section.
BINDING_WINDOW = 12

#: A section number, with the suffix letter some codes append (Tualatin's
#: Chapter 73A). The letter must end the token — "40.220LOW DENSITY" is table
#: text that lost its space in extraction, not section 40.220L.
_NUM = r"\d[\d.\-]*\d(?:[A-Z](?![A-Za-z]))?|\d(?:[A-Z](?![A-Za-z]))?"
_REF = re.compile(
    #: Three ways a document points somewhere else, and they need different
    #: strictness.
    #:
    #: A spelled-out word may take a bare number: "Chapter 35" is a reference
    #: and there is nothing else it could be.
    rf"(?:(?:Chapters?|Sections?|Subsections?|Titles?|Articles?|Divisions?)"
    rf"\s+(?P<named>{_NUM})"
    #: A city's own abbreviation may not. Every city invents one (TDC, CDC,
    #: FMC, MCC, PCC, GDC) so they are matched generically — and generically
    #: also matches a zone code, which in an extracted table sits directly in
    #: front of a number: "MDR-12, OFR   10 ft." is not a reference to Section
    #: 10. Requiring a dot in the number is what separates the two, because a
    #: section number has one and a table cell does not. ORS and OAR are
    #: excluded here and counted by :func:`state_law`.
    #: The chapter may carry a letter — "TDC 73A.170" — and without it the
    #: whole reference went unread rather than being read loosely: the abbrev
    #: branch failed at the "A", and the other two branches want a keyword or
    #: three dotted groups. Tualatin's accessory-dwelling standards were cited
    #: twice in a held document and appeared in no ledger at all. The letter
    #: must end the chapter token, which is the same rule the named branch
    #: uses and the reason "40.220LOW DENSITY" is still not section 40.220L.
    #: The capitals must not be the tail of a hyphenated word, and the
    #: number must not be a measurement. West Linn's angle-parking table
    #: prints "30 DRIVE-IN  12.5'  12.5'  16.8' ..." and this branch found
    #: five sections in it: "IN" is two capitals and 12.5 carries the dot
    #: the guard above asks for. All five ranked binding beside the parking
    #: geometry they ARE -- the ledger reporting a table cell as a chapter
    #: it cannot open, in the one document whose numbers this screen draws
    #: with. A city abbreviation never follows a hyphen, and a section
    #: number is never followed by a foot mark.
    r"|(?<![A-Za-z\-])(?!ORS\b|OAR\b)[A-Z]{2,4}\b\s+"
    r"(?P<abbrev>\d+(?:[A-Z](?![A-Za-z]))?\.[\d.\-]*\d)(?![\u2032'\u2019])"
    #: And a number with three dotted groups needs no introduction at all — a
    #: decimal never has two dots, and a section number often does.
    r"|(?<![\d.])(?P<dotted>\d+\.\d+\.\d+[\d.]*))"
)
#: State law, counted apart from a city's own chapters.
_STATE = re.compile(r"\b(?:ORS|OAR)\s+(?P<num>[\d][\d.\-]*)")
#: A section heading: the number that opens a line. Extraction puts them there
#: in every document in this store, whether the code prints "17.02.010" or
#: "Section 4.137." or a bare "7.0420" in a contents block.
#: A leading abbreviation is part of the heading in several codes -- Tualatin
#: prints "TDC 40.300. Development Standards." as the section's own title, and
#: reading only line-initial digits would report a city's own chapters as
#: unfetched.
#:
#: So is a section symbol, and missing it is worse than missing an
#: abbreviation. Four jurisdictions print every heading in the form
#: "SECTION-SIGN 19.302.4. Development Standards." — 837 lines across
#: Wilsonville, unincorporated Multnomah, Lake Oswego and Milwaukie — and
#: without it a city reports its own fetched chapters as missing. Milwaukie led
#: the first ledger with 123 binding hits on sections printed in the document
#: the references were read from.
#: A chapter letter may sit in the MIDDLE of a heading, not only at its end.
#: The old pattern read a run of digits and dots and allowed one trailing
#: letter after it, which is Gresham's 7.0400 and Gladstone's 17.48.010 and
#: everything else in this corpus -- and it read Tualatin's
#: "TDC 73C.030. Parking Lot Design Requirements." as a heading for 73C, the
#: whole chapter, because it could not carry the C past the dot. Every one of
#: that chapter's nine sections then reported as an unfetched reference while
#: sitting in the store, which is the store failing to recognise itself for
#: the second time. Rebuilt as dotted components, each of which may end in a
#: chapter letter; it reads every other heading in the corpus identically.
_HEADING = re.compile(
    r"^\s*(?:§\s*)?(?:(?:Section|Chapter)\s+|[A-Z]{2,5}\s+)?"
    r"(?P<num>\d[\d\-]*(?:[A-Z](?![A-Za-z]))?"
    r"(?:\.[\d\-]+(?:[A-Z](?![A-Za-z]))?)*)\b"
)

#: What follows a heading's number on a table row of figures and nothing else.
_FIGURES_ONLY = re.compile(r"^[\s\d.,%$\-]*$")

#: A line that begins with a number is not a heading when the line before
#: it ended in the middle of a reference. Extraction wraps a citation across
#: the column edge -- "...standards of Chapter" / "33.248, Landscaping and
#: Screening" -- and the second line looks exactly like a heading: a section
#: number, a comma, a title. Read as one it says the store holds 33.248, and
#: the chapter drops out of this queue without anybody ruling on it.
#:
#: Portland is why. Its whole code is Title 33, so the ownership test below
#: (first dotted component) admits every 33.x number in every one of its
#: files, and twenty references -- Conditional Uses, Measurements,
#: Landscaping and Screening among them -- answered for themselves off a
#: wrapped line. Ownership separates chapters from each other; it cannot
#: separate a chapter from its own siblings, and this is what does.
#:
#: A code's abbreviation is a reference keyword too. The Columbia Gorge copies
#: of Multnomah's Chapter 38 wrap "...pursuant to MCC" / "38.0530 (B) and upon
#: findings" (38.openspace.txt#L47-L48), and six Gorge sections the store does
#: not hold read as headings it prints -- their rulings went stale in the
#: rel16 pack. Only the abbreviations this corpus prints in front of a section
#: number, matched in capitals: an all-capitals title line ("... COLUMBIA RIVER
#: GORGE NSA") is followed by a real heading, and a zone code ("GGC", "GC")
#: says nothing about the line after it.
_CITY_CODES = (
    "MCC", "TDC", "EMC", "CDC", "FMC", "OCMC", "SDC", "LDC", "GRC", "GCDC", "RLDO",
    "SMC", "BDC", "MMC", "CMC", "GMC", "SZCDC", "LOC", "HMC", "ZDO", "WC",
)
#: State and federal codes: a wrap all the same, but their numbers are
#: :func:`state_law`'s (or nobody's), not a city reference.
_OUTSIDE_CODES = ("ORS", "OAR", "ORSC", "OFC", "OSSC", "CFR")
_CODE_WORD = rf"(?-i:\b(?:{'|'.join(_CITY_CODES + _OUTSIDE_CODES)}))"
_WRAPPED = re.compile(
    r"\b(?:Chapters?|Sections?|Subsections?|Titles?|Articles?|Divisions?"
    rf"|of|in|by|to|under|with|see|per|and|through|{_CODE_WORD})\s*[,;]?$",
    re.I,
)

#: A line that begins with a number is not a heading when the line before it
#: is a bare list marker ("C.", "5.", "(b)"). That number is an item in a
#: list, and a list in a code names other sections; it does not print them.
#:
#: Milwaukie is why (FOLLOWUPS 222). Every base-zone section closes with a
#: list of "other applicable standards" -- "C." / "Section 19.700 Public
#: Facility Improvements" -- and every Milwaukie file owns "19", so the item
#: read as a heading. Chapter 19.700 -- dedication, frontage improvements,
#: the chapter every residential zone says applies -- is not in the store,
#: and the ledger listed no row for it at all. Milwaukie prints its real
#: headings with a section symbol and never under a bare marker.
_ENUMERATOR = re.compile(r"^\s*\(?(?:[A-Za-z]|\d{1,2}|[ivxIVX]{1,5})[.)]\s*$")


#: A reference keyword whose number is not on its own line (FOLLOWUPS 222).
#: Extraction ends a printed line at the column edge, so "See Section" closes
#: one line and "9.0100" opens the next -- Gresham's Table 4.0130 prints its
#: whole "All other uses" row that way, seven cells of "See Section" above
#: seven of "9.0100", and line-by-line matching read none of them. The keyword
#: ends the line, or is followed by a column gap (two spaces or more) and then
#: by no digit: a table row's next cell. "this Section shall" is prose using
#: the word, not a wrap, and is not matched.
#:
#: A city code's abbreviation at the end of a line wraps the same way:
#: "...subject to MCC" / "38.7345. These projects may include"
#: (38.openspace.txt#L89-L90). Its number must carry a dot, the guard
#: :data:`_REF`'s abbreviation branch uses, and a state code's number is
#: :func:`state_law`'s, so only :data:`_CITY_CODES` are read here.
_DANGLING_KEYWORD = re.compile(
    r"\b(?:Chapters?|Sections?|Subsections?|Titles?|Articles?|Divisions?)"
    r"(?=\s*$|\s{2,}(?=\S)(?!\d))"
    rf"|(?<![A-Za-z\-])(?P<code>{'|'.join(_CITY_CODES)})(?=\s*$)"
)
#: A number on the line after: dotted (a decimal never stands alone under a
#: "See Section"), or bare only where it opens the line. A measurement --
#: "12.5 ft", "10'" -- is not a section number.
_WRAPPED_NUMBER = re.compile(
    rf"(?<![\w.$])(?P<num>{_NUM})(?![\w.]*\s*(?:ft\b|feet|foot|%|percent|sq\b|[′'’]))"
)


def _wrapped_refs(lines: Sequence[str]) -> Iterator[tuple[int, str]]:
    """References whose keyword ends one printed line and whose number opens the next.

    Yields ``(line, ref)`` with ``line`` the keyword's (1-based). Prose wraps
    one keyword, and its number must be the first thing on the next line --
    "of Section" / "10.1700, the standards" -- or a stray figure further along
    would be paired with it. A table row wraps several, one per cell, and the
    numbers under them are paired in order; there a number must carry a dot,
    which is the guard :data:`_REF` already uses against table cells. A number
    the line-by-line pass already reads on its own (three dotted groups) is
    not yielded again.
    """
    for i in range(len(lines) - 1):
        keys = list(_DANGLING_KEYWORD.finditer(lines[i]))
        if not keys:
            continue
        nxt = lines[i + 1]
        found = [m for m in _WRAPPED_NUMBER.finditer(nxt)]
        if len(keys) == 1 and keys[0].end() == len(lines[i].rstrip()):
            lead = nxt.lstrip().lstrip("(")
            found = [m for m in found[:1] if lead.startswith(m.group("num"))]
            # "...under this Section" / "10. Fences ..." is a list item
            # opening the next line, not Section 10.
            # Nor is "Fire & Life Safety Division" / "8445 SW Elligsen Road"
            # (TVFR's guide, line 14-15) Division 8445: a street address.
            found = [
                m for m in found
                if "." in m.group("num").rstrip(".")
                or not re.match(r"[.)]|\s+(?:[NS][EW]?|[EW])\s", nxt[m.end():])
            ]
        else:
            found = [m for m in found if "." in m.group("num")]
        for key, m in zip(keys, found):
            ref = m.group("num").rstrip(".")
            if key.group("code") and "." not in ref:
                continue
            if _REF.fullmatch(ref) or (ref.isdigit() and len(ref) < 2):
                continue
            yield i + 1, ref


def _cell_refs(
    cells: Iterable[object], lines: Sequence[str], counted: dict[tuple[int, str], int]
) -> Iterator[tuple[int, str]]:
    """References a table cell prints across more than one line (FOLLOWUPS 222).

    A table cell is read across, line by line, so its words are interleaved
    with the next cell's and a reference split over two of its lines exists
    only in the cell. ``cells`` are :class:`flats.provenance.tables.Cell`, as
    the readable-sections tooling stores them: ``text`` the cell's words and
    ``lines`` the section lines they came from. ``counted`` holds what the line
    passes already found at each ``(line, ref)``; a cell reference is yielded
    only where none of its lines already gave it, and consumes one if so.
    """
    for cell in cells:
        own = sorted(set(getattr(cell, "lines", ()) or ()))
        if len(own) < 2 or own[0] < 1 or own[-1] > len(lines):
            continue
        for m in _REF.finditer(getattr(cell, "text", "")):
            ref = (m.group("named") or m.group("abbrev") or m.group("dotted")).rstrip(".")
            if not ref or ref.isdigit() and len(ref) < 2:
                continue
            # "Maximum FAR / 1.4 to 1" read down a cell is a ratio, not a
            # section: an abbreviation before a one- or two-place decimal.
            if m.group("abbrev") and re.fullmatch(r"\d\.\d{1,2}", ref):
                continue
            hit = next((n for n in own if counted.get((n, ref), 0) > 0), None)
            if hit is not None:
                counted[(hit, ref)] -= 1
                continue
            yield own[0], ref


#: The publisher's page furniture at the top of a stored web page (FOLLOWUPS
#: 232). municipal.codes opens every Wood Village section with "Skip to main
#: content" ... "Home" / "210.310" / "Section 210" / "210.330" / "Toggle site
#: navigation Menu": the previous and next sections, printed as links. Read as
#: text they are bare section numbers at the start of a line, and
#: oregonlaws.org does the same with a breadcrumb ("ORS" / "Vol. 5" / "Title
#: 19" / "Chap. 197A"), which put a "Title 19" row in Johnson City's queue
#: that no sentence of the statute ever wrote. The block opens on the site's
#: first line and closes on its last; a page that does not close it inside
#: :data:`CHROME_REACH` lines is left alone. A municipal.codes page has a
#: foot too: "Your Selections" / "What's Nearby" opens the same links again
#: ("230.310 230.315 230.320", "Section" / "345 350 360" / "§ 350.020 Motor
#: Vehicle Parking ..."), then the currency note and the site menu, to the
#: end of the page. Only a page whose head was chrome has its foot read so.
_CHROME_OPEN = re.compile(r"^\s*(?:Skip to main content|OregonLaws)\s*$")
_CHROME_CLOSE = re.compile(r"^\s*(?:Toggle site navigation Menu\s*$|Chap\.\s+\d)")
_CHROME_FOOT = re.compile(r"^\s*What[’']s Nearby\s*$")
CHROME_REACH = 40


def chrome(lines: Sequence[str]) -> frozenset[int]:
    """The 0-based indices of a page's navigation block, or none."""
    head = next((i for i, line in enumerate(lines[:5]) if _CHROME_OPEN.match(line)), None)
    if head is None:
        return frozenset()
    for j in range(head + 1, min(len(lines), head + CHROME_REACH)):
        if _CHROME_CLOSE.match(lines[j]):
            top = set(range(head, j + 1))
            foot = next(
                (k for k in range(j + 1, len(lines)) if _CHROME_FOOT.match(lines[k])), None
            )
            if foot is not None:
                top |= set(range(foot, len(lines)))
            return frozenset(top)
    return frozenset()


def _unchromed(text: str) -> list[str]:
    """The document's lines with its navigation block blanked, numbering kept."""
    lines = text.splitlines()
    skip = chrome(lines)
    return [("" if i in skip else _GAPPED.sub(r"\g<1>\g<2>", line)) for i, line in enumerate(lines)]


#: A section number the layout extraction tore at a column gap. Clackamas
#: County's Roadway Standards print "per Section 2         95.17.1" for
#: 295.17.1 and "Section 1                     60.5" for 160.5
#: (roadway.295.txt#L220, roadway.225.txt#L8), and the ledger filed the tail
#: as a section 95.17.1 that does not exist (FOLLOWUPS 232). Healed only
#: after the word "Section", where a lone digit and then a wide gap is never
#: a list.
_GAPPED = re.compile(r"(\bSections?\s+\d{1,2})\s{3,}(\d{2}\.\d)")


#: Not a measurement: what may not follow a bare number for it to be a section.
_NOT_A_MEASURE = (
    r"(?![\w.\-/]|\s*(?:ft\b|feet|foot|%|percent|acres?\b|sq\b|square|units?\b"
    r"|stories|[′'’\"]))"
)

#: "See 210.340" (FOLLOWUPS 232). Wood Village's dimensional tables point at
#: their height, rear-yard and coverage sections this way -- "Maximum Height
#: (See 210.340)" -- with no keyword and only two groups, so none of the three
#: branches of :data:`_REF` read it, and three sections the most common GREEN
#: zones lean on were in no ledger. "See" is the keyword; a dot is still
#: required, so "see 10 feet" is not Section 10.
_SEE = re.compile(rf"\b[Ss]ee\s+(?:also\s+)?(?P<num>\d+\.\d[\d.]*\d[A-Z]?){_NOT_A_MEASURE}")

#: A second number in a list, after the keyword or abbreviation was printed
#: once (FOLLOWUPS 232): "MCC 39.3140(B) and 39.4910(A)", "Only Sections 16.80,
#: 16.82, 16.84.060, and 16.114 apply". :data:`_REF` reads the first and, for
#: a two-group number with no introduction of its own, nothing after it. Read
#: from the end of a match, link by link, so only a run of numbers joined to
#: it counts.
_MORE = re.compile(
    r"(?:\([A-Za-z0-9]{1,4}\))*\s*(?:,\s*(?:and\s+|or\s+)?|\s+(?:and|or|&|through|to)\s+)"
    rf"(?:Sections?\s+|(?!ORS\b|OAR\b)[A-Z]{{2,4}}\s+)?(?P<num>\d+\.\d[\d.\-]*\d[A-Z]?)"
    rf"{_NOT_A_MEASURE}"
)
# "ORS Chapter 431 and ORS 433.010": a list that turns to state law is
# :func:`state_law`'s, and the link is not taken.

#: "Part 7 of this Chapter" (FOLLOWUPS 232). Multnomah County's chapter is in
#: Parts, and its conditional-use and private-street routes point at them by
#: Part, which has no section number for any branch of :data:`_REF` to read.
#: Only a Part of THIS code: "Part 77" of the Federal Aviation Regulations and
#: "Part 2" of a comprehensive plan are somebody else's numbering.
_PART = re.compile(
    r"\bParts?\s+(?P<num>\d{1,2}[A-Z]?)\s+of\s+this\s+(?:Chapter|Title|Code|Article|Ordinance)\b",
    re.I,
)
#: A Part a document is: its first line.
_PART_HEAD = re.compile(r"^\s*PART\s+(?P<num>\d{1,2}[A-Z]?)\b")

#: Documents a code names and does not number (FOLLOWUPS 232). A section
#: number is all :data:`_REF` can read, and these are the references the
#: completeness checks found pointing at text the store does not hold:
#: Fairview's driveway openings "comply with the 'Standard Specifications for
#: Public Works Construction'", Cornelius's setbacks "in Table A of the natural
#: resource protection plan", its CWS buffers, Multnomah MR-4's "Urban Medium
#: and High Density Residential Base zones General Provisions apply". Each
#: row is keyed by the name in one spelling, so two ways of writing one
#: document are one row. Named outside documents only: "Development
#: Standards" is the title of half the sections in this corpus, and a pattern
#: for every Title-Case "Standards" found 1,107 names, almost all headings.
NAMED: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"\bStandard Specifications for Public Works Construction\b", re.I),
        "Standard Specifications for Public Works Construction",
    ),
    (
        re.compile(
            r"\b(?:CWS|Clean Water Services)(?:['’]s?)?\s+(?:Design and Construction\s+)?"
            r"[Ss]tandards\b"
        ),
        "Clean Water Services Design and Construction Standards",
    ),
    (
        re.compile(
            r"\bPublic Works (?:Design and Construction |Design |Construction )?Standards\b"
        ),
        "Public Works Standards",
    ),
    (re.compile(r"\bEngineering Design (?:Manual|Standards)\b"), "Engineering Design Manual"),
    (re.compile(r"\bStormwater Management Manual\b"), "Stormwater Management Manual"),
    (
        re.compile(r"\bMedium and High Density Residential Base [Zz]ones General Provisions\b"),
        "Medium and High Density Residential Base Zones General Provisions",
    ),
    # A standard pointed at and never named: Fairview's and Troutdale's
    # improved alley is one "that meets the jurisdiction's standards for width
    # and pavement" (19.30/19.30.040.txt#L147, 8/8.120.txt#L72), and whether
    # it is improved decides where access must come from (FOLLOWUPS 232). No
    # document answers to the phrase, so the row stays open until someone
    # says which standard it is.
    (
        re.compile(r"\bjurisdiction['’]s\s+standards\b", re.I),
        "the jurisdiction's standards (unnamed)",
    ),
)
#: "Table A", a table lettered rather than numbered. Cornelius's
#: natural-resource setbacks are in one. The letter must stand alone: "Table
#: A-1" and "Table 16.114-1" are numbered and :data:`_CAPTIONED` reads them.
#: "Table C 102.1" is the fire code's Table C102.1, printed with a space.
_LETTERED_TABLE = re.compile(r"\bTable\s+(?P<letter>[A-Z])\b(?![\w.\-‐-—]|\s+\d)")
#: The row key :func:`_named_refs` gives one.
_LETTERED_REF = re.compile(r"^Table [A-Z]$")


def _named_refs(line: str) -> Iterator[str]:
    """The named documents and lettered tables this line points at."""
    for pattern, name in NAMED:
        if pattern.search(line):
            yield name
    for m in _LETTERED_TABLE.finditer(line):
        yield f"Table {m.group('letter')}"


def _named_heads(lines: Sequence[str]) -> set[str]:
    """Names and Parts a document prints as its own heading or caption.

    A name answers for itself only where a line OPENS with it -- the title of
    the document that is that thing -- and a Part only as the document's first
    line: Multnomah's 39.4990 ends where "PART 5: OVERLAYS" begins, and the
    heading of the next Part is not the Part.
    """
    found: set[str] = set()
    first = next((line for line in lines if line.strip()), "")
    m = _PART_HEAD.match(first)
    if m:
        found.add(f"Part {m.group('num')}")
    for line in lines:
        text = line.strip()
        for pattern, name in NAMED:
            m = pattern.search(text)
            if m is not None and _titled(text, m):
                found.add(name)
        t = _LETTERED_TABLE.match(text)
        if t is not None:
            found.add(f"Table {t.group('letter')}")
    return found


def _titled(text: str, m: re.Match[str]) -> bool:
    """Whether a line that prints a name is that document's title.

    The name and little else ("URBAN ... GENERAL PROVISIONS", "§ 3.1 Public
    Works Standards"), and not a sentence: Multnomah's 39.4968 wraps "...the
    Urban" / "Medium and High Density Residential Base zones General
    Provisions apply." so its line OPENS with the name, and the provisions it
    points at are held nowhere (FOLLOWUPS 232).
    """
    rest = (text[: m.start()] + " " + text[m.end() :]).strip()
    rest = re.sub(r"^[§\d.\s]+", "", rest)
    return len(rest.split()) <= 3 and not text.rstrip().endswith(".")


def _wrapped_named(lines: Sequence[str]) -> Iterator[tuple[int, str]]:
    """A named document whose name runs over a line end (Multnomah MR-4 L6-L7)."""
    for i in range(len(lines) - 1):
        head, tail = lines[i].rstrip(), lines[i + 1].strip()
        if not head or not tail:
            continue
        joined = f"{head} {tail}"
        for pattern, name in NAMED:
            for m in pattern.finditer(joined):
                if m.start() < len(head) < m.end():
                    yield i + 1, name


def own_numbers(ids: Iterable[str]) -> frozenset[tuple[str, int]]:
    """How this code numbers its sections: (title, width of the next group).

    King City's 16.114 and 16.80, Wood Village's 210.320: ("16", 3), ("16", 2),
    ("210", 3). See :func:`_bare_refs`.
    """
    out: set[tuple[str, int]] = set()
    for i in ids:
        groups = i.split(".")
        if len(groups) >= 2 and groups[0].isdigit() and groups[1].isdigit():
            out.add((groups[0], len(groups[1])))
    return frozenset(out)


#: A two-group number standing alone. See :func:`_bare_refs`.
_BARE = re.compile(
    rf"(?<![\w.$/§\-])(?P<num>(?P<title>\d{{1,3}})\.(?P<sub>\d{{2,4}})){_NOT_A_MEASURE}"
)
_INTRODUCED = re.compile(
    r"(?:Table|Figure|No\.|Ord\.|Supp\.|page|p\.|fraction of|=)\s*$", re.I
)
#: A bare number that is an amount: "6.22 to 14.52 or 18.15 units per acre"
#: (Gresham 4.0113), "11.01 or larger" (Portland 33.930.020).
_AMOUNT = re.compile(
    r"\s*(?:(?:to|or|-|–)\s*\d[\d.,]*\s*)+(?:units|feet|ft\b|acres?|percent|%)"
    r"|\s*or\s+(?:larger|smaller|more|less|greater|fewer)\b",
    re.I,
)
#: A page's running head or foot: "6.605   TROUTDALE DEVELOPMENT CODE",
#: "Oregon City Supp. No. 42 402 . 16.18". The number is the page's.
_PAGE_FURNITURE = re.compile(
    r"\bSupp\s*\.\s*No\b|^\s*[\d.]+\s+[A-Z][A-Z ]+(?:CODE|ORDINANCE)\s*$"
)


def _bare_refs(
    line: str, own: frozenset[tuple[str, int]]
) -> Iterator[tuple[int, str]]:
    """Two-group numbers printed with no keyword, in this code's own numbering.

    King City's Kingston Terrace table lists the chapters that still apply as
    "Floodplain and Drainage Hazard Area 16.140 Applies." -- a chapter number
    and a verdict, no "Chapter" in front -- and three chapters it says apply
    were in no ledger (FOLLOWUPS 232). A bare "16.140" is only a section where
    this code numbers sections that way: the title is one of its own and the
    next group is as wide as its own are, so "16.5 feet" and a page stamp
    "174.79" are not read. A caption's number is :data:`_CAPTIONED`'s.
    """
    if not own or _PAGE_FURNITURE.search(line):
        return
    for m in _BARE.finditer(line):
        if (m.group("title"), len(m.group("sub"))) not in own:
            continue
        if _INTRODUCED.search(line[: m.start()]) or _AMOUNT.match(line, m.end()):
            continue
        yield m.start("num"), m.group("num")


#: An amending ordinance in redline (FOLLOWUPS 232): the struck number and its
#: replacement print side by side, and extraction runs them together.
#: Cornelius's ord.2026-06 renumbers the GMU sections and reads "§
#: 18.75.04550." for 18.75.045 struck and 18.75.050 written, "18.75.060065" for
#: 060 and 065; eight such "sections" stood in the queue, five of them
#: binding, every one a section the same ordinance prints.
_REDLINE_DOC = re.compile(r"^ord\.")


def _run_together(ref: str, ids: set[str], headings: set[str]) -> bool:
    """Whether a number in a redline is a held section run into its neighbour.

    The last group is read as a window as wide as the code's own groups at
    that level -- its start (the struck number) or its end (the new one) --
    and a group too short ("18.75.06" before " 50(D)") as the start of one.
    """
    head, _, last = ref.rpartition(".")
    if not head or not last.isdigit():
        return False
    widths = {
        len(h.rpartition(".")[2])
        for h in headings | ids
        if h.rpartition(".")[0] == head and h.rpartition(".")[2].isdigit()
    }
    for w in widths:
        if len(last) > w:
            for part in (last[:w], last[-w:]):
                if _exact(f"{head}.{part}", ids, headings):
                    return True
        elif len(last) < w and any(
            h.startswith(f"{head}.{last}") and len(h.rpartition(".")[2]) == w
            for h in headings | ids
        ):
            return True
    return False


def mentions_in(
    text: str,
    cells: Iterable[object] = (),
    own: frozenset[tuple[str, int]] = frozenset(),
) -> Iterator[tuple[int, str, str | None]]:
    """Every reference a document makes: ``(line, ref, caption)``.

    The line-by-line pass this ledger always made, then the two it could not
    see (FOLLOWUPS 222): a reference wrapped onto the next printed line, and a
    reference inside a table cell that spans lines. A caption is only read on
    the line pass; a wrapped or cell reference resolves without one.

    And the forms FOLLOWUPS 232 found no branch reading: "See 210.340", the
    second number of a list ("39.3140(B) and 39.4910(A)"), "Part 7 of this
    Chapter", a document named and not numbered, and -- where ``own`` says
    how this code numbers its sections (:func:`own_numbers`) -- a bare
    chapter number in a table ("16.140 Applies."). A named document or a Part
    is its own caption: it resolves only to a document that prints it as a
    heading. The publisher's navigation block (:func:`chrome`) is not read.
    """
    lines = _unchromed(text)
    counted: dict[tuple[int, str], int] = defaultdict(int)
    for n, line in enumerate(lines, start=1):
        taken: set[int] = set()
        for m in _REF.finditer(line):
            ref = (m.group("named") or m.group("abbrev") or m.group("dotted")).rstrip(".")
            group = "named" if m.group("named") else "abbrev" if m.group("abbrev") else "dotted"
            taken.add(m.start(group))
            if not ref or ref.isdigit() and len(ref) < 2:
                continue
            counted[(n, ref)] += 1
            yield n, ref, _mention_caption(line, m)
        extra: list[tuple[int, str]] = []
        for m in _REF.finditer(line):
            pos = m.end()
            while (more := _MORE.match(line, pos)) is not None:
                extra.append((more.start("num"), more.group("num")))
                pos = more.end()
        extra += [(m.start("num"), m.group("num")) for m in _SEE.finditer(line)]
        extra += list(_bare_refs(line, own))
        for start, num in sorted(extra):
            ref = num.rstrip(".")
            if start in taken or ref.isdigit():
                continue
            taken.add(start)
            counted[(n, ref)] += 1
            yield n, ref, None
        for m in _PART.finditer(line):
            ref = f"Part {m.group('num')}"
            yield n, ref, ref
        for ref in _named_refs(line):
            yield n, ref, ref
    for n, ref in _wrapped_named(lines):
        yield n, ref, ref
    for n, ref in _wrapped_refs(lines):
        counted[(n, ref)] += 1
        counted[(n + 1, ref)] += 1
        yield n, ref, None
    for n, ref in _cell_refs(cells, lines, counted):
        yield n, ref, None


def table_cells(store: ProvenanceStore | None = None) -> dict[str, tuple[object, ...]]:
    """The cells of every table the page and text checks passed, by section file.

    Slow (the whole table check runs, about two minutes), so the ledger asks
    for it once in :func:`main` and the tests pass cells in directly. A table
    that was refused is not read: its cells may join words from two columns.
    """
    from flats.provenance.tables import tables

    return {
        path: tuple(c for t in found if t.shown for c in t.cells)
        for path, found in tables(store).items()
    }


@dataclass(frozen=True, slots=True)
class Dangling:
    """One reference this corpus makes and cannot follow."""

    layer: str
    ref: str
    mentions: int
    binding: int
    #: Where it is written, most-referenced document first.
    sources: tuple[str, ...]
    #: One line of context, so the row can be judged without opening anything.
    sample: str
    #: Why this reference was read and does not reach this building, where the
    #: jurisdiction file records a ruling on it. Empty means nobody has looked.
    ruling: str = ""
    #: The encoded standards this reference stands beside, most-often first.
    #: ``like`` where the nearby citation is a zone borrowing another's rules
    #: rather than a field of its own.
    fields: tuple[str, ...] = ()

    @property
    def outcome(self) -> str:
        """The shape of the decision, where one was recorded."""
        return getattr(self.ruling, "outcome", "read") if self.ruling else ""

    @property
    def ruled(self) -> bool:
        """Whether the row is closed, which is not the same as ruled on.

        ``fetch`` is work ordered and ``later`` is work deferred, and the
        vocabulary has said so since it was written -- ``CROSSREF_CLOSED``
        excludes both, and the review queue honours it. This ledger did not,
        so the first ordered fetch anybody recorded sorted to the bottom under
        a heading reading "read, and about somebody else's building". A
        decision is not a disposal.
        """
        return bool(self.ruling) and getattr(self.ruling, "closed", True)

    @property
    def slack_fields(self) -> tuple[str, ...]:
        """Of those standards, the ones a missed chapter could move.

        A boolean is settled or it is not -- reading a chapter cannot make a
        prohibited use slightly more prohibited -- so a reference sitting in a
        use table is a different kind of finding from one sitting beside a
        setback, however adjacent both are.
        """
        return tuple(f for f in self.fields if f in FIELDS and FIELDS[f].has_slack)

    @property
    def rank(self) -> tuple[int, int, int]:
        """How far up the queue this sits.

        A ruled reference ranks at the bottom whatever its counts, which is
        the whole point of recording the ruling: Gladstone's 17.62.070 is ten
        mentions and ten binding hits of one settled sentence, and left at the
        top it is the first thing anybody working this queue sees.
        """
        if self.ruled:
            return (0, 0, 0)
        return (len(self.slack_fields), self.binding, self.mentions)


#: A code's own abbreviation, where the filename opens with one. Clackamas
#: County's zoning ordinance is ``zdo.1012.txt`` and Rivergrove's is
#: ``rldo.composite.txt``; lowercase and short, which is what separates them
#: from ``residential`` or ``definitions`` further along the stem.
#: The abbreviation a filename may lead with before its chapter number --
#: "zdo.1012", "ors.197a.420", "rldo.composite". Seven letters rather than
#: five since 2026-08-27, for "roadway.320": Clackamas County's parking
#: geometry is in the Roadway Standards and not the ZDO, and at five that
#: document claimed no section at all. Widening it moves exactly one
#: document in the store, which is the check worth running before touching
#: this -- a pattern here decides what every reference resolves against.
_ABBREV = re.compile(r"[a-z]{2,7}")


def _doc_ids(paths: Iterable[str]) -> set[str]:
    """The section numbers a filename claims to hold.

    ``40-41.residential`` holds two chapters, ``7.0400.middle-housing-design``
    holds one, and ``4.planning`` holds all of Chapter 4. Read off the leading
    numeric part of the stem, because that is the convention every document in
    the store was named under.

    The abbreviation may come first, and stopping at it is expensive. Four
    Clackamas County documents are named for their ordinance rather than their
    chapter, and reading only line-initial digits gave them no sections at all
    — so the county's own Section 1012, fifteen mentions and the loudest
    reference in that layer, led this queue while sitting in the store. A
    document that claims nothing also proves nothing, which is why
    :func:`dangling` has to treat that case separately rather than trusting it.
    """
    ids: set[str] = set()
    for path in paths:
        stem = Path(path).stem
        parts = stem.split(".")
        if parts and _ABBREV.fullmatch(parts[0]):
            parts = parts[1:]
        lead = []
        for part in parts:
            # A trailing letter belongs to the chapter: Tualatin's design
            # standards are Chapter 73A and its condominium rules are 73C, and
            # a reader that stopped at the first non-digit gave that document
            # no sections at all — it claimed nothing and the chapter it held
            # went on reporting as unfetched.
            if not re.fullmatch(r"\d[\d\-]*[A-Z]?", part):
                break
            lead.append(part)
        if not lead:
            continue
        ids |= _spanned(".".join(lead))
    return ids


def _held_ids(store: ProvenanceStore, layer_id: str, paths: Iterable[str]) -> set[str]:
    """The section numbers this layer's documents claim, its cut chapters included.

    A cut proof copy is not listed among the documents (its words are listed
    once, in their sections), but the chapter it was is still held: every
    line of it is in the store. Most codes number a section under its chapter
    (40.300 under Chapter 40), so the sections answer for the chapter by
    prefix. Gresham does not: 10.1711 is a section of 10.1700, and once
    10.1700 was cut its 39 mentions of "Section 10.1700" reported as a chapter
    nobody had fetched (FOLLOWUPS 73, batch 5).
    """
    proofs = [p for p in store.proofs() if store.layer_of(p) == layer_id]
    return _doc_ids(paths) | _doc_ids(proofs)


def _spanned(head: str) -> set[str]:
    """The sections a hyphenated name covers, in whichever group it is in.

    ``40-41`` is two chapters and ``73A.020-060`` is a span within one, and a
    document that names a span answers for everything inside it. The range
    read only in the first group before, so ``36.400-420`` claimed a section
    number that does not exist and answered for none of the three it held.
    """
    groups = head.split(".")
    for i, group in enumerate(groups):
        lo, sep, hi = group.partition("-")
        if not sep or not (lo.isdigit() and hi.isdigit()) or int(lo) > int(hi):
            continue
        # Width preserved: this code prints 73A.030, and 73A.30 is a section
        # of some other city's code.
        wide = len(lo) if lo.startswith("0") else 0
        return {
            ".".join(groups[:i] + [f"{n:0{wide}d}" if wide else str(n)] + groups[i + 1 :])
            for n in range(int(lo), int(hi) + 1)
        }
    return {head}


def _headings(
    text: str, owns: set[str] | None, own_ids: Iterable[str] = ()
) -> set[str]:
    """Section numbers this document prints at the start of a line and owns.

    The ownership test is what keeps a cross-reference from being read as a
    heading. Extracted table text wraps, and Tualatin's residential chapter
    prints a bare ``TDC 36.410.`` at the start of eight lines — every one of
    them a pointer to a chapter this store does not hold. Taken as headings
    they answer for themselves, and the single reference most worth chasing in
    that city reports as fetched.

    So a heading has to belong here: its first dotted component must match the
    document's own. A chapter file answers for every section inside it, which
    is what makes a whole-title fetch work, and answers for nothing outside it,
    which is what makes this check work at all.

    ``owns=None`` is the one document that cannot be asked: a whole code in a
    single file, named for the ordinance and not for any chapter of it.
    Rivergrove's is 3.x, 5.x and 6.x together and there is no chapter it does
    not hold, so refusing it ownership reported its own sections as unfetched.
    It keeps the wrapped-line guard, which is the part that was actually doing
    the work — ownership only ever short-circuited that guard for a document's
    own children.
    """
    mine = tuple(own_ids)
    found: set[str] = set()
    #: The headings that stood clear of a wrapped line. Only these say how a
    #: level is numbered (see :func:`_printed_in_full`).
    clear: set[str] = set()
    captions: set[str] = set()
    prev = ""
    # The navigation block prints the previous and next sections at the
    # start of a line, and they are links, not headings (:func:`chrome`).
    lines = _unchromed(text)
    for line in lines:
        cut = bool(prev and _WRAPPED.search(prev.rstrip()))
        # A list item is not a heading, but a table under a list item is still
        # that table's caption, so only the heading test hears it.
        wrapped = cut or bool(prev and _ENUMERATOR.match(prev))
        m = _HEADING.match(line)
        # A line of bare figures is a table row, not a heading: TRN-10.40's
        # Table 2 prints "30   200" (a design speed and its stopping sight
        # distance), which read as Portland Title 30 held (FOLLOWUPS 227).
        if m and _FIGURES_ONLY.match(line[m.end():]) and any(ch.isdigit() for ch in line[m.end():]):
            m = None
        if m:
            num = m.group("num").rstrip(".")
            if (owns is None or _owned(num, owns)) and _in_block(num, mine) and (
                # A number under this document's own id is a heading whatever
                # precedes it: 33.110.250 in 33.110.txt is not a wrap, and the
                # sections of a held chapter resolve on nothing else.
                # Not under an id of one bare group, though: that is a name
                # claiming a whole title, and Multnomah's Gorge zone copies
                # (38.commercial, 38.openspace: one Part each of Chapter 38)
                # read every wrapped "subject to MCC" / "38.7345." as a heading
                # of their own (mcc-linebreak, 2026-11-30).
                any(
                    (num == own or num.startswith(f"{own}."))
                    and not re.fullmatch(r"\d+[A-Z]?", own)
                    for own in mine
                )
                or not wrapped
            ):
                found.add(num)
                if not cut:
                    clear.add(num)
        c = _CAPTION.match(line)
        if c and not cut and (owns is None or _owned(c.group("tok"), owns)):
            captions.add(f"{c.group('kind').title()} {c.group('tok')}")
        if line.strip():
            prev = line
    # Which of those headings this document holds as its own, rather than
    # merely owns by chapter -- see :data:`_HELD`. A file whose name claims
    # nothing vouches for nothing, even where ``owns=None`` lets it print
    # headings: Sherwood's 16.106/chapter-16.108.txt is two lines, the word
    # "Sections:" and the chapter title, and is not Chapter 16.108.
    anchored = {
        f"{_HELD}{num}"
        for num in found
        if any(num == o or num.startswith(f"{o}.") or num.startswith(f"{o}-") for o in mine)
    }
    return found | captions | anchored | _printed_in_full(clear, mine) | _named_heads(lines)


def _in_block(num: str, mine: Sequence[str]) -> bool:
    """Whether a printed number can be a heading of a document with these ids.

    First-component ownership lets every Milwaukie file own "19", so the
    pointer list in 19.300 ("Section 19.700 Public Facility Improvements" at
    the start of a line) read as a heading and Chapter 19.700 -- never
    fetched -- reported as held (FOLLOWUPS 222). A document named for a
    numbered chapter holds that chapter's block and nothing beside it: 19.300
    holds 19.3xx, Gresham's 10.1700 holds 10.17xx, a section file 19.303.6
    holds what is under 19.303.6. An id of one group ("33", "17") is a whole
    title and keeps first-component ownership, as do a document that claims
    no id at all and one named for a span (Troutdale's 4.200-4.230). A number
    printed without its padding (Canby's "TABLE 16.46.30" in 16.46.030) is
    the same number.
    """
    if not mine:
        return True
    for own in mine:
        if num == own or num.startswith((f"{own}.", f"{own}-")):
            return True
        groups = own.split(".")
        if len(groups) < 2 or "-" in own:
            return True
        if _unpadded(num)[: len(groups)] == _unpadded(own):
            return True
        last = groups[-1]
        stem = last.rstrip("0")
        if not last.isdigit() or stem == last:
            continue
        head = num.split(".")
        if len(head) < len(groups) or head[: len(groups) - 1] != groups[:-1]:
            continue
        here = re.match(r"\d+", head[len(groups) - 1])
        if here and len(here.group()) == len(last) and here.group().startswith(stem):
            return True
    return False


def _unpadded(num: str) -> tuple[str, ...]:
    """The dotted groups with leading zeros dropped: 16.46.030 -> 16.46.30."""
    return tuple(g.lstrip("0") or "0" for g in num.split("."))


def _owned(num: str, owns: set[str]) -> bool:
    """Whether a printed number belongs to a document owning these chapters.

    The first dotted component, as it always was -- and, failing that, the
    part before a hyphen. Washington County numbers its code with hyphens:
    ``cdc.431.transit-design.txt`` holds Section 431 and prints "431-8 ..." at
    the start of a line, and the first dotted component of that is "431-8",
    which no document owns. Every subsection the file prints read as a section
    nobody had fetched (FOLLOWUPS 105 item 4). Only the printed number is
    split: ``307-7.txt`` owns "307-7", and a stray "307-3" at the start of one
    of its lines is still a sibling's number, not its own.
    """
    head = num.partition(".")[0]
    return head in owns or head.partition("-")[0] in owns


#: A table caption: the word and the number, opening a line. The number is
#: read whole -- "Table 60.30.10.5.A", "Table 12.70.020-1" -- because a caption
#: is matched against the reference exactly, and a table with a letter is a
#: different table from the one without.
#:
#: Tables only. A table is text and extraction keeps its cells under the
#: caption; a figure is a drawing and extraction keeps only its caption.
#: Beaverton's 70.20.10.txt prints "Figure 70.20.10.6.2 Active Frontage Design
#: Map" on line 498, and that map -- which streets are Type A -- is exactly
#: what the corpus does not hold (FOLLOWUPS 105 item 1). A figure is held when
#: somebody stores and reads it, which no caption can say.
_CAPTION = re.compile(r"^\s*(?P<kind>Table)\s+(?P<tok>\d[\w.\-]*\w)", re.I)
#: A reference to a table or figure, which may name several: "Figures
#: 18.910.3, 18.910.4 and 18.910.5". Every number in the list is a caption
#: reference; the second and third are not section numbers just because the
#: word was printed once.
_CAPTIONED = re.compile(
    r"\b(?P<kind>Table|Figure)s?\s+"
    r"(?P<list>\d[\w.\-]*\w(?:\s*(?:,|and|or|&)\s*\d[\w.\-]*\w)*)"
)
_CAPTION_TOKEN = re.compile(r"\d[\w.\-]*\w")

#: Prefix of the marker :func:`_headings` adds for a level a document prints
#: in full ("full:16.12." -- the sections of 16.12 are printed with their whole
#: number). See :func:`_printed_in_full`. A marker never opens with a digit and
#: never equals a reference, so every other reader of the heading set passes
#: over it.
_FULL = "full:"

#: Prefix of the marker for a heading printed in a document named for it or
#: for a number above it ("held:12.61.700"). Ownership by first component is
#: what :func:`_headings` asks, and it is loose: every Portland file owns "33",
#: so a wrapped "33.245, Inclusionary Housing ..." opening a line in 33.140 is
#: a "heading" for a chapter the store does not hold. That much was already
#: true of the exact test; :func:`_covered` would have spread it to every
#: section under 33.245, so it answers only from a number a file vouches for.
_HELD = "held:"

#: One numbering step up: "60.05.15.7" -> ("60.05.15", "."), "431-8" ->
#: ("431", "-"), "12.61.700G" -> ("12.61.700", "").
_STEP = re.compile(r"(?P<up>.+)(?:(?P<sep>[.\-])\d+|(?<=\d)(?P<letter>[A-Z]))")


def _ancestors(ref: str) -> list[tuple[str, str]]:
    """Every number above this one, nearest first, each with the separator below it.

    A trailing letter is a subsection only under a section -- Hillsboro's
    12.61.700G is part G of 12.61.700 -- and never under a chapter: Tualatin's
    73A is a chapter of its own, not part A of Chapter 73. So a letter step is
    taken only from a number of three groups or more.
    """
    out: list[tuple[str, str]] = []
    s = ref
    while (m := _STEP.fullmatch(s)) is not None:
        up = m.group("up")
        if m.group("letter") and len(re.split(r"[.\-]", up)) < 3:
            break
        out.append((up, m.group("sep") or ""))
        s = up
    return out


def _printed_in_full(found: set[str], mine: Iterable[str]) -> set[str]:
    """Markers for the levels a document numbers in full.

    A code either prints a subsection's whole number ("16.12.010", "307-7.1")
    or prints it locally ("7." under 60.05.15), and the store can only answer
    for an unprinted part in the second case. Oregon City's Chapter 16.12
    prints every section in full, so a 16.12.110 printed nowhere is a section
    the store does not have -- not a part of 16.12 it holds without saying so.
    Beaverton's 60.05.15 prints its subsections "1." to "9.", and 60.05.15.7
    is in the file. Washington's 307-7 prints 307-7.1 and 307-7.2 and nothing
    else, and its 307-7.5 is a number the code cites and does not have.

    Per document, and only for a level the document is named for (its own
    number or one under it): 60.05.12.txt prints "60.05.15.5 or 60.05.35.5"
    as a table cell, and that says nothing about how 60.05.15 numbers itself.
    And only from ``found`` headings that stood clear of a wrapped line: the
    60.05.15 file's own "...requirements of / Section 60.05.15.3 by 25
    percent." is a reference that wrapped, not the section printing its
    subsections in full.
    """
    own = tuple(mine)

    def holds(up: str) -> bool:
        return any(
            up == o or up.startswith(f"{o}.") or up.startswith(f"{o}-") for o in own
        )

    out: set[str] = set()
    for num in found:
        for up, sep in _ancestors(num):
            if holds(up):
                out.add(f"{_FULL}{up}{sep}")
    # A document named for its own whole number is that number printed in
    # full one level down: Tigard's 18.40/18.40.010.txt says Chapter 18.40
    # numbers its sections in full, whether or not any one file prints the
    # chapter's own heading.
    for o in own:
        if (step := _ancestors(o)) and re.search(r"[.\-]", step[0][0]):
            out.add(f"{_FULL}{step[0][0]}{step[0][1]}")
    return out


def _range(ref: str) -> list[str] | None:
    """The sections a printed range names, or None where it is not a range.

    Gresham writes "Section 4.1531-4.1534" and Tualatin "73A.020-060"; both are
    ranges of the last group. A hyphen with no dot before it is Washington
    County's own numbering ("430-46" is a subsection, not sections 430 down to
    46) and is never read as a range.
    """
    lo, sep, hi = ref.partition("-")
    if not sep or "." not in lo or "-" in hi:
        return None
    head, _, first = lo.rpartition(".")
    if "." in hi:
        hi_head, _, last = hi.rpartition(".")
        if hi_head != head:
            return None
    else:
        last = hi
    if not (first.isdigit() and last.isdigit()) or not 0 < int(last) - int(first) <= 100:
        return None
    # Width preserved, as in :func:`_spanned`: 73A.030, not 73A.30.
    wide = len(first) if len(first) == len(last) else 0
    return [
        f"{head}.{n:0{wide}d}" if wide else f"{head}.{n}"
        for n in range(int(first), int(last) + 1)
    ]


def _exact(ref: str, ids: set[str], headings: set[str]) -> bool:
    """The original test: the number, or something under it, is held."""
    if ref in headings or ref in ids:
        return True
    # "Chapter 52" against a store holding 52.010, 52.020, ...
    return any(h.startswith(f"{ref}.") for h in headings) or any(
        i == ref or i.startswith(f"{ref}.") for i in ids
    )


def _covered(ref: str, ids: set[str], headings: set[str]) -> bool:
    """Whether a held section answers for an unprinted part of itself.

    The nearest held number above the reference decides, and it answers only
    where its document numbers that level locally (:func:`_printed_in_full`).
    A bare chapter number answers for nothing. Printed, it is as often a page
    number as a heading; claimed by a file name it is as often one zone of the
    chapter as the chapter -- Multnomah's ``39.c-3.txt`` holds the C-3 zone and
    claims "39", and read as all of Chapter 39 it answered for 59 sections of
    that chapter the store does not have.
    """
    for up, sep in _ancestors(ref):
        if not re.search(r"[.\-]", up):
            return False
        if up in ids or f"{_HELD}{up}" in headings:
            return f"{_FULL}{up}{sep}" not in headings
        if up in headings:
            return False
    return False


def _mention_caption(line: str, m: re.Match[str]) -> str | None:
    """:func:`_caption_at` for a match of :data:`_REF`."""
    for group in ("named", "abbrev", "dotted"):
        if m.group(group):
            return _caption_at(line, m.start(group))
    return None


def _caption_at(line: str, start: int) -> str | None:
    """The caption a reference names, where it is introduced as a table or figure.

    "Table 18.320.1" for the number in "are provided in Table 18.320.1.", and
    None where the number at ``start`` is not introduced that way.
    """
    for m in _CAPTIONED.finditer(line):
        if not m.start("list") <= start < m.end("list"):
            continue
        base = m.start("list")
        for t in _CAPTION_TOKEN.finditer(m.group("list")):
            if base + t.start() == start:
                return f"{m.group('kind').title()} {t.group()}"
    return None


def _resolves(
    ref: str, ids: set[str], headings: set[str], caption: str | None = None
) -> bool:
    """Whether some held document answers for this reference.

    Generous where it is safe. A whole-title fetch answers for every section
    inside it, so a reference resolves when a document *claims* the chapter and
    the number is printed in it, or when any document prints the number at all
    -- and a bare chapter reference resolves when we hold anything under it.

    Strict everywhere else, because a reference that resolves wrongly hides a
    chapter nobody read, which is worse than a false "unfetched" (FOLLOWUPS
    105 item 4):

    * a part of a held section resolves only where that section numbers its
      parts locally (:func:`_covered`) -- "7." under 60.05.15, part G of
      12.61.700;
    * a range resolves only if every member of it does;
    * a table (``caption``, from :func:`_caption_at`) resolves to a table
      caption the stored text prints, a figure to nothing new (see
      :data:`_CAPTION`), and neither on being "under" a held section --
      Beaverton's Figure 70.20.10.6.2 sits under the held 70.20.10 and is the
      one map the corpus does not have.
    """
    if _exact(ref, ids, headings):
        return True
    if caption is not None:
        return caption in headings
    members = _range(ref)
    if members is not None:
        return all(
            _exact(m, ids, headings) or _covered(m, ids, headings) for m in members
        )
    return _covered(ref, ids, headings)


#: Stands in for a field name where the nearby citation is a zone that borrows
#: another zone's rules. It is a real citation and it belongs in the window,
#: but it names no standard, so it can never make a reference rank as though a
#: dimension were at stake.
LIKE = "like"


#: Plat facts a design can assert. ``one_lot`` -- all four units on the parcel
#: being screened -- is the default and asserts nothing, so this is every OTHER
#: plat: the ones a variant can be gated on and this screen does not draw.
#: Derived from the enum rather than written out, so a third plat arriving is a
#: decision somebody has to make here instead of a string nobody updated.
OTHER_PLATS = frozenset(p.value for p in Plat) - {Plat.one_lot.value}


def _cited_lines(
    layer: Layer, *, off_plat: bool = True
) -> dict[str, dict[int, set[str]]]:
    """Per document, every line an encoded value was read from, and which one.

    The field name is the whole point. A reference twelve lines from *some*
    citation is a coincidence waiting to be judged; a reference twelve lines
    from ``setback_rear_ft`` is the Gresham sentence.

    A value is read the same way wherever it lives. That sentence is here
    because for a fortnight it was false: this walked a zone value's variants,
    step-back, measured-on and qualified-by quotes and took only the primary
    quote off a value in ``defaults``. Every derived form is a citation with a
    line number in it, and three ledgers are built on this dictionary, so a
    citation it cannot see is a line the corpus proves was read and all three
    report as unread. Portland is the case that found it: Table 266-4 lives in
    33.266.130, the fourplex stall sizes sit in ``defaults`` because
    33.266.120.B tests the STRUCTURE rather than the zone, and the tract
    branch is a variant on them -- so routing.csv called 33.266.120.B.1's
    pointer at 33.266.130 unfollowed while the file was quoting lines 516-525
    of that very section. Twelve values across ten layers were invisible the
    same way, all of them parking geometry, because a variant is how this
    corpus holds "the same standard, measured differently".
    """
    lines: dict[str, dict[int, set[str]]] = defaultdict(lambda: defaultdict(set))
    store = ProvenanceStore()
    proofs = set(splits(store))
    where: dict[str, dict[int, tuple[str, tuple[int, ...]]]] = {}

    def take(quote: str | None, name: str) -> None:
        if not quote:
            return
        try:
            ref = parse_quote(quote)
        except Exception:
            return
        if ref.path in proofs and ref.path not in where:
            where[ref.path] = addresses(store, ref.path)
        held = where.get(ref.path, {})
        for n in ref.numbers:
            lines[ref.path][n].add(name)
            # A citation spanning two sections stays on the proof copy, and
            # the lines it read are lines of those sections all the same.
            landed = held.get(n)
            if landed is not None:
                for k in landed[1]:
                    lines[landed[0]][k].add(name)

    def take_all(value: Value, name: str) -> None:
        take(value.prov.quote, name)
        take(value.step_back_quote, name)
        take(value.measured_on_quote, name)
        take(value.qualified_quote, name)
        take(value.story_ft_quote, name)
        for variant in value.variants:
            # Two questions are asked of this dictionary and only one of them
            # cares about the plat:
            #
            #   uncited/crossrefs ask "did anybody read this line". A branch the
            #   screen does not draw today was still read, is still in the file,
            #   and is one plat decision from being live -- so it counts, and
            #   `off_plat=True` (the default) keeps it.
            #
            #   routing asks "was this section read FOR THE BUILDING WE DRAW",
            #   which is a different sentence. Portland is the case that fixed
            #   the wording: 33.266.120.B.1 points at 33.266.130, and the only
            #   thing this corpus reads from inside 33.266.130 is Table 266-4 on
            #   a `when: [unit_lots]` variant. This screen draws one_lot. The
            #   test_routing docstring states the ruling -- "a citation that
            #   only applies on a plat we refuse is not one" -- and until
            #   2026-09-03 it held by ACCIDENT, because this function could not
            #   see a `defaults` value's variants at all.
            #
            # Only the plat is excluded, not conditions generally. Multnomah
            # County's 39.4245 -> 39.3070 row is closed by a variant gated on
            # `farm_labor_housing, review_use`, and those are facts about a
            # parcel and an application that the screen evaluates -- a redirect
            # closed on one of them was genuinely followed. A plat is the one
            # condition the SITE PLAN fixes before any parcel is looked at.
            if not off_plat and OTHER_PLATS.intersection(
                tuple(getattr(variant, "when", ()) or ())
            ):
                continue
            take(variant.prov.quote, name)

    for name, value in layer.defaults.items():
        take_all(value, name)
    for zone in layer.zones.values():
        if zone.like is not None:
            take(zone.like.prov.quote, LIKE)
        for name, value in zone.values.items():
            take_all(value, name)
    return lines


def _near(line: int, cited: dict[int, set[str]]) -> set[str]:
    """The encoded standards whose citations this line stands within reach of."""
    found: set[str] = set()
    for cite, names in cited.items():
        if abs(line - cite) <= BINDING_WINDOW:
            found |= names
    return found


def opens(layer: Layer, store: ProvenanceStore | None = None) -> Callable[[str], bool]:
    """Whether this jurisdiction's store answers for a reference, as a test.

    :func:`dangling` asks the same question of every reference at once and
    keeps the ones that fail; a caller holding a handful of references wants
    the other side of it, and both sides must agree — a screen saying "we hold
    that chapter" of something the fetch queue is still asking for would be
    two ledgers with two answers.

    Built once and closed over: the ids and headings cost a read of every
    document this layer owns.
    """
    store = store or ProvenanceStore()
    # A layer owns the documents in its own directory, and no others.
    # ``p.startswith(f"{layer.layer}/")`` is true of every document in the
    # corpus when the layer is the state one, because ``or/`` prefixes all
    # 179 of them. Found and fixed in the reading ledger and the fetch
    # queue on 2026-09-04; both left a comment saying the other was its
    # twin, and neither of them looked here. Fixed 2026-09-08.
    # The code's own documents, manuals left out (rel15 pack, 2026-11-29). The
    # callers hold a reference without the line it was made on, and a code
    # line resolves against a manual only where it names it (_MANUALS); read
    # context-free across every document, Gresham's "206" and "610" came back
    # held off the Public Works Standards' headings while the fetch queue,
    # reading the line, still asked for them. A manual-only answer now reads
    # as not held here: the conservative side of the two.
    ids, headings = _answers(store, layer.layer, manual=False)
    return lambda ref: _resolves(ref, ids, headings)


#: Design manuals a code adopts by name and numbers by its own scheme: a
#: Public Works Standards prints "7.01 General Design Requirements" (parks) in
#: Gresham, where the development code's own "Section 7.01 12" is 7.0112 split
#: by extraction. Read as one code, the manual's headings answer for the code's
#: numbers and a reference nobody followed reports as held (lane pws-gw,
#: 2026-11-29). So a manual is its own namespace: a reference made in the code
#: resolves against it only where the line names it, and a reference the
#: manual makes resolves against both.
_MANUALS: dict[str, re.Pattern[str]] = {
    "pws": re.compile(r"Public\s+Works|\bPWS\b", re.IGNORECASE),
    # West Linn's Public Works Design Standards (rel17 coverage pack, 2026-12-05): read as
    # code, the Section 5 PDF's table cell "60" answered CDC Chapter 60 (Conditional Uses).
    "pwds": re.compile(r"Public\s+Works|\bPWDS\b", re.IGNORECASE),
    # Transportation System Plans (rel20 pack, 2026-12-14): stored whole, Troutdale's 2014
    # TSP read as code answered TDC Chapter 11 (Landscaping) off "11 study intersections"
    # and Title 15 off a table, though neither is held. Measured on every layer holding a
    # tsp.* document: only Troutdale's references move (11 and 15 back to unfetched).
    "tsp": re.compile(r"Transportation\s+System\s+Plan|\bTSP\b", re.IGNORECASE),
}


def _manual_of(path: str) -> str | None:
    """The manual a document belongs to (its stem's first part), or None."""
    first = Path(path).stem.split(".")[0].lower()
    return first if first in _MANUALS else None


def _names_manual(text: str, manual: str) -> bool:
    return bool(_MANUALS[manual].search(text))


def _answers(
    store: ProvenanceStore,
    layer_id: str,
    texts: dict[str, str] | None = None,
    *,
    manual: str | None | bool = False,
) -> tuple[set[str], set[str]]:
    """The two sets :func:`_resolves` is asked against, for one layer.

    ``texts`` is the layer's documents already read, where the caller has them.
    ``manual`` False is the code (every document that is no manual), a
    manual's key is that manual's documents only, and None is every document
    together, as the store read before manuals were told apart.
    """
    paths = list(texts) if texts is not None else store.documents_of(layer_id)
    if manual is not None:
        want = manual or None
        paths = [p for p in paths if _manual_of(p) == want]
    ids = _held_ids(store, layer_id, paths) if not manual else _doc_ids(paths)
    headings: set[str] = set()
    for path in paths:
        text = (
            texts[path]
            if texts is not None
            else store.text_path(path).read_text(encoding="utf-8")
        )
        own = _doc_ids([path])
        owns = {i.partition(".")[0] for i in own} if own else None
        headings |= _headings(text, owns, own)
    return ids, headings


def dangling(
    layer: Layer,
    store: ProvenanceStore | None = None,
    cells: dict[str, tuple[object, ...]] | None = None,
) -> list[Dangling]:
    """Every reference this layer's documents make that the store cannot open.

    ``cells`` (from :func:`table_cells`) adds references that only a table
    cell spanning lines prints; without it the table pass is skipped.
    """
    store = store or ProvenanceStore()
    # A layer owns the documents in its own directory, and no others.
    # ``p.startswith(f"{layer.layer}/")`` is true of every document in the
    # corpus when the layer is the state one, because ``or/`` prefixes all
    # 179 of them. Found and fixed in the reading ledger and the fetch
    # queue on 2026-09-04; both left a comment saying the other was its
    # twin, and neither of them looked here. Fixed 2026-09-08.
    paths = store.documents_of(layer.layer)
    if not paths:
        return []

    texts = {p: store.text_path(p).read_text(encoding="utf-8") for p in paths}
    ids, headings = _answers(store, layer.layer, texts)
    manuals = {
        key: _answers(store, layer.layer, texts, manual=key)
        for key in {_manual_of(p) for p in texts} - {None}
    }
    cited = _cited_lines(layer)
    # The state layer's documents are statutes and rules, and a bare number
    # in them is ORS or OAR (``93.277, 94.776, 184.453`` continuing "amending
    # ORS" from the line above): state law is :func:`state_law`'s count.
    own = own_numbers(ids) if "/" in layer.layer else frozenset()

    mentions: dict[str, int] = defaultdict(int)
    binding: dict[str, int] = defaultdict(int)
    beside: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    sources: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    #: The sample is keyed by DOCUMENT as well as by reference, because the
    #: row prints one and labels it with the other. `sources[0]` is the
    #: document that mentions the reference most; a single `sample` was the
    #: first line seen anywhere in the layer, so the two came apart whenever
    #: a reference appeared in more than one file -- and the row then read
    #: "in zdo.316.txt: <a sentence from zdo.202.definitions.txt>". Found
    #: 2026-09-08 when Section 316 arrived and made Section 843 a two-document
    #: reference for the first time. A line attributed to a document that does
    #: not contain it is the failure this whole ledger exists to prevent.
    sample: dict[str, dict[str, str]] = defaultdict(dict)
    # Named from the layer's folder down, not by file name alone: a section
    # file sits in a chapter folder (``57/57.300.txt``), and its bare name
    # is no document the row can be opened at.

    for path, text in texts.items():
        here = cited.get(path, {})
        lines = text.splitlines()
        redline = bool(_REDLINE_DOC.match(Path(path).name))
        own_heads: set[str] | None = None
        mine = _manual_of(path)
        for n, ref, caption in mentions_in(text, (cells or {}).get(path, ()), own):
            if caption == ref and "/" not in layer.layer:
                # The state's model code says "Public Works Standards" of
                # every city's at once; it names no one document.
                continue
            if _LETTERED_REF.match(ref):
                # A lettered table is its document's own: Cornelius 18.95's
                # "Table A of the natural resource protection plan" is not
                # 18.160's solar-access Table A, which resolved it.
                if own_heads is None:
                    own_heads = _named_heads(_unchromed(text))
                if ref in own_heads:
                    continue
            elif _resolves(ref, ids, headings, caption):
                continue
            if redline and _run_together(ref, ids, headings):
                continue
            line = lines[n - 1]
            # A manual's own references resolve in it; the code's only where
            # the line (or the one it wrapped from) names the manual.
            context = f"{lines[n - 2] if n > 1 else ''} {line}"
            if any(
                _resolves(ref, m_ids, m_heads, caption)
                for key, (m_ids, m_heads) in manuals.items()
                if key == mine or _names_manual(context, key)
            ):
                continue
            mentions[ref] += 1
            sources[ref][path.removeprefix(f"{layer.layer}/")] += 1
            near = _near(n, here)
            if near:
                binding[ref] += 1
                for name in near:
                    beside[ref][name] += 1
            sample[ref].setdefault(path.removeprefix(f"{layer.layer}/"), line.strip()[:160])

    def _ordered(ref: str) -> tuple[str, ...]:
        return tuple(
            name
            for name, _ in sorted(
                sources[ref].items(), key=lambda kv: (-kv[1], kv[0])
            )
        )

    out = [
        Dangling(
            layer=layer.layer,
            ref=ref,
            mentions=count,
            binding=binding[ref],
            sources=_ordered(ref),
            sample=sample[ref][_ordered(ref)[0]],
            ruling=layer.crossrefs.get(ref, ""),
            fields=tuple(
                name
                for name, _ in sorted(
                    beside[ref].items(), key=lambda kv: (-kv[1], kv[0])
                )
            ),
        )
        for ref, count in mentions.items()
    ]
    out.sort(key=lambda d: (tuple(-n for n in d.rank), d.ref))
    return out


def stale_rulings(
    layer: Layer,
    store: ProvenanceStore | None = None,
    cells: dict[str, tuple[object, ...]] | None = None,
) -> list[str]:
    """Rulings on references this layer's documents no longer make.

    Two ways that happens and both want reporting. The chapter was fetched, so
    the ruling is a settled question about a document we now hold and the note
    belongs beside the values instead; or the document that made the reference
    was re-fetched and the sentence is gone, in which case the ruling is
    describing a code that has been amended.

    A ruling nobody can see is the same fault as a citation nobody can follow.

    The ledger also finds references that are printed only in a table cell
    (Tualatin's use tables cite 34.100 and 34.190 that way), so a ruling is
    stale only if the cells do not make the reference either. Reading cells
    is slow (see :func:`table_cells`), so they are read only when the text
    alone leaves a ruling unseen and the caller did not pass them in.
    """
    live = {d.ref for d in dangling(layer, store)}
    gone = [ref for ref in layer.crossrefs if ref not in live]
    if gone:
        if cells is None:
            cells = table_cells(store)
        live |= {d.ref for d in dangling(layer, store, cells)}
    return sorted(ref for ref in gone if ref not in live)


def state_law(layer: Layer, store: ProvenanceStore | None = None) -> dict[str, int]:
    """ORS and OAR references, counted apart from a city's own chapters."""
    store = store or ProvenanceStore()
    counts: dict[str, int] = defaultdict(int)
    # A section file is named for its own number; "40.220" is not ORS 40.220.
    cut = store.section_files()
    held = {Path(p).stem for p in store.documents() if p.startswith("or/") and p not in cut}
    for path in store.documents():
        if store.layer_of(path) != layer.layer:
            continue
        text = store.text_path(path).read_text(encoding="utf-8")
        for m in _STATE.finditer(text):
            num = m.group("num").rstrip(".")
            if not any(stem.endswith(num) for stem in held):
                counts[num] += 1
    return dict(counts)


def survey(
    layers: Sequence[Layer] | None = None,
    store: ProvenanceStore | None = None,
    cells: dict[str, tuple[object, ...]] | None = None,
) -> list[Dangling]:
    store = store or ProvenanceStore()
    chosen = layers if layers is not None else list(load_rules().values())
    rows: list[Dangling] = []
    for layer in chosen:
        rows.extend(dangling(layer, store, cells))
    rows.sort(key=lambda d: (tuple(-n for n in d.rank), d.layer, d.ref))
    return rows


def write(rows: Sequence[Dangling], path: Path | None = None) -> Path:
    file = path or LEDGER
    file.parent.mkdir(parents=True, exist_ok=True)
    # lineterminator is not cosmetic. csv writes CRLF by default, so this
    # ledger regenerated on Windows rewrote every row it had and buried the
    # real change -- 264 new rows inside a 19,082-line diff, 2026-09-03. A
    # ledger nobody can read the diff of is a ledger nobody checks.
    with file.open("w", encoding="utf-8", newline="") as fh:
        out = csv.writer(fh, lineterminator="\n")
        out.writerow(
            [
                "layer",
                "ref",
                "mentions",
                "binding",
                "outcome",
                "fields",
                "slack_fields",
                "sources",
                "sample",
                "ruling",
            ]
        )
        for row in rows:
            out.writerow(
                [
                    row.layer,
                    row.ref,
                    row.mentions,
                    row.binding,
                    row.outcome,
                    " ".join(row.fields),
                    " ".join(row.slack_fields),
                    " ".join(row.sources),
                    row.sample,
                    row.ruling,
                ]
            )
    return file


def _beside(row: Dangling) -> str:
    """The standards a reference stands beside, named for a reader.

    Slack-carrying ones first and marked, because the order of this line is
    the finding: "beside front setback, max. height" is a chapter to fetch,
    and "beside fourplex allowed" is a use table pointing at its own footnote.
    """
    if not row.fields:
        return ""
    slack = set(row.slack_fields)
    ordered = [f for f in row.fields if f in slack] + [
        f for f in row.fields if f not in slack
    ]
    named = [FIELDS[f].shown if f in FIELDS else f for f in ordered[:3]]
    more = f" +{len(ordered) - 3}" if len(ordered) > 3 else ""
    mark = "!" if slack else "-"
    return f"  {mark} beside: {', '.join(named)}{more}"


def render(
    rows: Sequence[Dangling],
    *,
    binding_only: bool = False,
    slack_only: bool = False,
    off: Collection[str] = (),
) -> Iterator[str]:
    """The queue, and which of it is work.

    ``off`` names jurisdictions the screen does not cover. Two of the six
    binding references left in this corpus are Lake Oswego's, and Lake Oswego
    is excluded by an owner decision about the Mountain Park PUD -- so a reader
    working this list top to bottom would have gone and fetched LOC 50.06.001.5
    for land nobody intends to buy. The rows stay, marked, for the same reason
    the ruled ones do: a queue that drops what it has decided about cannot be
    told apart from one that has finished, and the reader has to be able to
    disagree with the decision. Passed in rather than read from the corpus
    here, so a caller surveying a different set of layers cannot have the real
    one consulted behind its back.
    """
    ruled = [r for r in rows if r.ruled]
    open_rows = [r for r in rows if not r.ruled]
    shown = open_rows
    if slack_only:
        shown = [r for r in shown if r.slack_fields]
    elif binding_only:
        shown = [r for r in shown if r.binding]
    if not rows:
        yield "no unfetched references — every section this corpus points at is in the store"
        return

    if not shown:
        # An empty VIEW is not an empty corpus, and this line used to say it
        # was. `shown` goes empty two ways that mean nothing like each other:
        # every dangling reference has been ruled, or a filter matched none of
        # the ones that have not. Under `--binding` the second is ordinary --
        # Gladstone reached it the day its last binding row was ruled -- and
        # the old sentence answered both with "every section this corpus points
        # at is in the store", which was false in both. A ruling is a decision
        # about a POINTER; the chapter behind it is still unfetched. Falling
        # through to the closed list rather than returning is the other half of
        # the fix: the reader has to be able to see what was ruled.
        if not open_rows:
            yield (
                f"no OPEN unfetched references — all {len(rows)} are ruled."
                f" Ruled is not fetched: these chapters are still not in the store"
            )
        else:
            asked = (
                "beside a number that carries a distance"
                if slack_only
                else "beside a number this screen uses"
            )
            yield (
                f"no unfetched reference {asked} — {len(open_rows)} remain open"
                f" on the unfiltered view"
            )
        yield ""
    else:
        by_layer: dict[str, list[Dangling]] = defaultdict(list)
        for row in shown:
            by_layer[row.layer].append(row)

        total_binding = sum(1 for r in shown if r.binding)
        total_slack = sum(1 for r in shown if r.slack_fields)
        yield (
            f"{len(shown)} unfetched reference(s) across {len(by_layer)} jurisdiction(s)"
            f" — {total_binding} standing beside a number this screen uses,"
            f" {total_slack} of them beside one that carries a distance"
        )
        idle = sum(1 for r in shown if r.layer in off)
        if idle:
            yield (
                f"  {idle} of them in jurisdictions the screen does not cover"
                f" ({', '.join(sorted({r.layer for r in shown if r.layer in off}))}),"
                f" so reading those chapters changes no verdict"
            )
        yield ""
        for layer in sorted(
            by_layer, key=lambda l: (-max(r.rank for r in by_layer[l])[0], l)
        ):
            group = by_layer[layer]
            switched_off = "   [SWITCHED OFF -- not screened]" if layer in off else ""
            yield (
                f"  {layer}   ({sum(r.mentions for r in group)} mention(s))"
                f"{switched_off}"
            )
            for row in group[:12]:
                mark = f"BINDING x{row.binding}" if row.binding else ""
                yield f"    {row.ref:<14} {row.mentions:>3} mention(s)  {mark}{_beside(row)}"
                if row.outcome:
                    yield f"       {row.outcome.upper()}: {row.ruling[:120]}"
                yield f"       in {row.sources[0]}: {row.sample}"
            if len(group) > 12:
                yield f"    ... and {len(group) - 12} more"
            yield ""

    if ruled:
        # Kept in the output rather than filtered away. A queue that silently
        # dropped rows would be as untrustworthy as one that never dropped
        # any: the reader has to be able to see what was ruled and disagree.
        yield f"  closed — read, and about somebody else's building ({len(ruled)})"
        for row in sorted(ruled, key=lambda r: (r.layer, r.ref)):
            yield f"    {row.layer} {row.ref:<14} x{row.mentions}  [{row.outcome}] {row.ruling[:88]}"
        yield ""


def main(argv: Sequence[str] | None = None) -> int:
    with frozen():
        return _main(argv)


def _main(argv: Sequence[str] | None = None) -> int:
    # Code documents carry ligatures and dashes a Windows console cannot
    # encode, and a ledger that crashes on a sample line is a ledger nobody
    # runs. The CSV keeps the characters; the terminal gets what it can print.
    if hasattr(sys.stdout, "reconfigure"):  # pragma: no cover
        sys.stdout.reconfigure(errors="replace")
    args = list(sys.argv[1:] if argv is None else argv)
    binding_only = "--binding" in args
    slack_only = "--slack" in args
    no_tables = "--no-tables" in args
    args = [a for a in args if not a.startswith("--")]

    layers = load_rules()
    chosen = [layers[a.strip("/")] for a in args] if args else list(layers.values())
    # The written ledger always reads table cells; --no-tables is for a quick look.
    cells = None if no_tables and args else table_cells()
    rows = survey(chosen, cells=cells)
    off = {lid for lid, layer in layers.items() if not layer.eligible}
    for line in render(rows, binding_only=binding_only, slack_only=slack_only, off=off):
        print(line)

    for layer in chosen:
        for ref in stale_rulings(layer, cells=cells if cells is not None else {}):
            print(f"  STALE RULING  {layer.layer} {ref}: nothing points at it any more")

    if not args:
        print(f"\nwritten -> {write(rows)}")
        for layer in chosen:
            state = state_law(layer)
            if state:
                top = sorted(state.items(), key=lambda kv: -kv[1])[:4]
                named = ", ".join(f"{n} x{c}" for n, c in top)
                print(f"  state law unfetched  {layer.layer}: {named}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
