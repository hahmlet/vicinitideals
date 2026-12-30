"""One sentence in the corpus lost its number. Only one.

:mod:`flats.encode.orphaned` looks for a unit word standing where a
measurement should be -- "a height of feet", "no more than percent" -- which is
what a dropped numeral leaves behind in prose. The sentence still reads as
English, so nothing else in this pipeline notices: no number is misquoted,
because no number is there to misquote.

Like :mod:`flats.tests.test_ragged` this is a test rather than a report
because the corpus separates cleanly. Happy Valley's accessory-structure
setback is the one hit that lost a numeral; King City's NMU frontage sentence
is the one hit that kept its numeral in the wrong place (see
``KNOWN_MISPLACED``). Every other candidate is a two-column line that wrapped
between the numeral and its unit, or an "of" that introduces a count.

It fails in both directions on purpose. A new orphan means a document was
fetched with a standard silently missing from it. A pinned one going away
means its document was re-fetched and the sentence is owed a re-read.
"""

from __future__ import annotations

from flats.encode.orphaned import ORPHAN, orphans, scan
from flats.provenance.sections import in_proof
from flats.provenance.store import ProvenanceStore

#: The one sentence known to have lost a numeral. Happy Valley 16.22.050(H),
#: detached accessory structures: "...that is 100 square feet or less in area
#: and does not exceed a height of feet." The two subsections beneath it say
#: "eight feet in height", so the word that went missing is `eight`.
#:
#: It costs this project nothing today -- the pod has no accessory structure,
#: which was put to the owner and answered on 2026-09-08 -- and it is pinned
#: here anyway, because a standard that vanished without leaving a hole is the
#: failure this corpus keeps finding and the next one may not be free.
KNOWN_ORPHAN = "or/clackamas/happy-valley/16.22.residential.txt#L1138"

#: A sentence the check flags that did not lose its numeral: King City
#: 16.102.060 A.3.a, the NMU supplemental frontage zone, reads "A maximum
#: depth between the clear zone and building façade of 20 width of feet;".
#: The 20 is on the line; the words around it are out of order. The stored
#: text and the Municode PDF's plain extraction agree (page 359 of
#: publication 3913, Supplement 16). Read on 2026-09-29 with the King City
#: draft. It binds nothing the pod meets -- NMU refuses the pod, and the zone
#: is a mixed-use street frontage -- and it is pinned rather than excused,
#: because a rule that let a number anywhere on the line clear the hole would
#: also clear the next real one.
KNOWN_MISPLACED = "or/washington/king-city/kcc.16.102.nmu.txt#L330"

#: Sandy 17.90.130 (shared-area lighting): "shall be lighted to the following
#: minimum levels of foot-candles ..." is a lead-in; the levels are the lettered
#: lines beneath it (2, 1.5 and 2 foot-candles, L2341-L2349). Nothing was lost.
KNOWN_LEAD_IN = "or/clackamas/sandy/sdc.17.90.txt#L2337"

#: Estacada 16.116 (park land dedication): "The following table of persons per
#: unit shall be used ..." is a lead-in to the table beneath it (3.00 persons a
#: single-family unit, 2.00 a multifamily unit). Nothing was lost.
KNOWN_TABLE_LEAD_IN = "or/clackamas/estacada/emc.16.116.txt#L206"


def _on_proof(cite: str, store: ProvenanceStore) -> str:
    """A hit on a section file as the proof-copy line its unit word is on.

    The pins name the fetched chapter's line, which a cut does not move: a
    section file's sentence holds one or more printed lines, and the pinned
    one must be among them. A hit on a document that was not cut is itself.
    """
    path, _, line = cite.partition("#L")
    if store.part_of(path) is None:
        return cite
    proof, spans = in_proof(store, path, [(int(line), int(line))])
    held = [f"{proof}#L{k}" for lo, hi in spans for k in range(lo, hi + 1)]
    pinned = [c for c in PINNED if c in held]
    return pinned[0] if len(pinned) == 1 else f"{proof}#L{held[0]}"


#: Washington County CDC 410-3 (grading permit application, stored 2026-11-28
#: with the wash-bvt-chapters lane): "(3) Estimates of cut/fill volume in cubic
#: yards; and" asks the applicant for a figure; it states none. Nothing was lost.
KNOWN_ASKS_A_FIGURE = "or/washington/_unincorporated/cdc.410.grading-drainage.txt#L95"

#: Wood Village 2017 TSP (stored 2026-12-13, duet-leads-fetch): a table cell wraps
#: "Must have at least 6 / feet of space"; the numeral ends one row and the unit
#: starts the next (the wrapped-column case below). Nothing was lost.
KNOWN_WRAPPED_CELL = "or/multnomah/wood-village/tsp.2017.txt#L2167"

#: Clackamas ZDO-294 (the 2027-01-01 text, stored 2026-12-30, FOLLOWUPS 612): Table
#: 315-5's side setback cells wrap, "an additional five" on one row and "feet of yard
#: depth shall" on the next. The table's columns side by side; nothing was lost.
KNOWN_WRAPPED_COLUMN = "or/clackamas/_unincorporated/amended/zdo-294.txt#L2879"

PINNED = [
    KNOWN_TABLE_LEAD_IN,
    KNOWN_ORPHAN,
    KNOWN_LEAD_IN,
    KNOWN_MISPLACED,
    KNOWN_ASKS_A_FIGURE,
    KNOWN_WRAPPED_CELL,
    KNOWN_WRAPPED_COLUMN,
]


def test_exactly_one_stored_sentence_lost_its_number() -> None:
    store = ProvenanceStore()
    found = sorted(_on_proof(o.cite, store) for o in scan())
    assert found == sorted(PINNED), (
        "a unit word with no measurement in front of it is a standard that "
        "went missing on the way into the store, and it leaves no hole for any "
        f"other check to find. Orphaned now: {found}"
    )


def test_a_wrapped_line_is_not_an_orphan() -> None:
    """Gresham sets its downtown standards in two columns.

    The numeral ends one row and the unit starts the next, four times in the
    corpus, and every one of those is extracted correctly. Reading the line
    alone would report all four.
    """
    wrapped = ["uses shall be predominantly at an elevation no more than 2", "feet above or below the sidewalk elevation."]
    assert orphans(wrapped) == []
    assert ORPHAN.search(wrapped[1]) is None
    assert orphans(["something entirely unrelated", "feet above or below the sidewalk elevation."]) == []


def test_a_count_is_not_a_measurement() -> None:
    """"The number of stories" is English; "a height of feet" is a hole.

    The noun that decides which one it is may sit at the end of the line
    above, which is how Wilsonville writes it.
    """
    assert orphans(["shall not exceed the maximum number", "of stories permitted in the zone"]) == []
    assert orphans(["The ratio of the total amount", "of acres in the parcel"]) == []


def test_a_comparison_is_not_a_measurement() -> None:
    """Sherwood 16.12.030 note 3 names two measures, not a number in either.

    The row it notes prints "35 feet or 2.5 stories"; the note says which of
    the two governs. Added 2026-09-29 with the Sherwood draft.
    """
    assert orphans(["3. Maximum height is the lesser of feet or stories."]) == []
    assert orphans(["the height is the greater", "of feet or stories"]) == []
    # The comparison word has to govern the "of"; a hole after it is a hole.
    assert orphans(["the lesser setback, not to exceed a height of feet."]) == [1]


def test_the_hole_itself_is_found() -> None:
    assert orphans(["and does not exceed a height of feet."]) == [1]
    assert orphans(["shall be no less than percent of the lot"]) == [1]
