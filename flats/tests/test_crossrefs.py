"""The check that would have found Gresham's five feet a year earlier.

Every other check in this system starts from a document in the store: does the
citation resolve, does the line print the number, has anyone ruled on the
footnote over it. None of them can see a rule in a chapter nobody fetched,
because the loop never reaches a document that is not there.

Gresham's rear setbacks were read from Table 4.0130. The sentence that makes a
26 ft building stand five feet further back is in 7.0420, a design-standards
chapter in a different part of the code, and until yesterday nothing in the
encoding cited it. It was found by reading. Across roughly 21,000 lots, a year
late, and the system was silent the whole time — not because the check failed,
because there was no check.

This is the check. Read every document we hold, collect every section it points
at, and report the ones we cannot open. Rank by whether the pointer stands
beside a number the screen is already using, because that is the Gresham shape
exactly: a standard, and next to it a reference to the rule that qualifies it.

Two traps decide whether the answer is worth anything, and both are tested here.
Read too loosely and a table cell becomes a citation — "MDR-12, OFR  10 ft."
reports as a reference to Section 10, and the real findings drown. Read too
tightly and a wrapped line becomes a heading — Tualatin prints a bare
``TDC 36.410.`` at the start of eight lines, and a store that treats those as
headings answers for a chapter it does not hold, hiding the single most
referenced gap in that city.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from flats.encode.crossrefs import (
    BINDING_WINDOW,
    _REF,
    Dangling,
    _doc_ids,
    _headings,
    dangling,
    render,
    stale_rulings,
    state_law,
    survey,
    write,
)
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import RuleLoadError, load_rules
from flats.rules.model import CROSSREF_CLOSED, Layer

pytestmark = pytest.mark.unit

GRESHAM = "or/multnomah/gresham"
TUALATIN = "or/clackamas/tualatin"
WILSONVILLE = "or/clackamas/wilsonville"
OREGON_CITY = "or/clackamas/oregon-city"
MILWAUKIE = "or/clackamas/milwaukie"


@pytest.fixture(scope="module")
def layers() -> dict[str, Layer]:
    return load_rules()


@pytest.fixture(scope="module")
def tualatin(layers: dict[str, Layer]) -> dict[str, Dangling]:
    return {d.ref: d for d in dangling(layers[TUALATIN])}


# -- the thing it exists to catch ------------------------------------------


def test_the_chapter_that_hid_the_five_feet_is_held_now(
    layers: dict[str, Layer]
) -> None:
    """A regression on the finding, not on the tool.

    7.0420 resolves because 7.0400 is in the store. If a re-fetch ever drops
    that document this fails, and it should: the rear setback of six Gresham
    districts is computed from a sentence in it.
    """
    assert "7.0420" not in {d.ref for d in dangling(layers[GRESHAM])}


def test_the_reference_worth_chasing_was_chased(
    tualatin: dict[str, Dangling]
) -> None:
    """This ledger's first answer, and then what happened to it.

    Tualatin held two documents, and its residential chapter pointed eighteen
    times at TDC 36.410 — fifteen of them beside a number this screen uses,
    the loudest unread reference in the corpus. So it was fetched and read.
    It reduces the minimum lot size in a flexible lot subdivision, states its
    own path to be discretionary rather than clear and objective, and
    therefore cannot bind a by-right screen in either direction. Twenty-two
    binding references became two.

    Asserted as an absence because that is what working the queue looks like:
    a reference this loud reappearing means the document left the store.
    """
    assert "36.410" not in tualatin
    assert "73A" not in tualatin
    # Nothing left in this city is loud. The two that still bind are a
    # nonconforming-situations chapter and a retirement-housing section, at
    # two apiece against the fifteen this started with. Chapter 35 binds a
    # third time since 2026-10-01: MBP's refusal quotes the Tonquin overlay's
    # use list, 64.210(4)(a), and (d) of the same subsection sends uses the
    # overlay does not list to Chapter 35 (64.mbp.txt L139-L141). The
    # standing ruling already covers it -- an existing situation, not a new
    # building -- so three is ruled noise, not a reference worth chasing.
    # Four since 2026-10-02: CC's lot width quotes 58.800(1), and (2) beside
    # it lets "Existing nonconforming situations" develop under Chapter 35
    # (58.central-tualatin-overlay.txt L286-L287). The same ruling.
    # Six since 2026-10-08: 34.400, the already-ruled retirement-housing section, binds four
    # more times with the Tualatin zones encoded that day; the standing ruling covers it.
    # Chapter 35 left the queue on 2026-11-06 (FOLLOWUPS 108): 35.040 Nonconforming
    # Lots is stored and taken; the rest of the chapter is existing situations.
    assert max(d.binding for d in tualatin.values()) <= 6
    assert tualatin["32"].ruling


def test_binding_is_what_orders_the_queue() -> None:
    """Mentions count how loud a reference is; binding counts whether it is
    standing next to something we screen against. A chapter mentioned once
    beside a setback outranks one mentioned forty times in a purpose clause."""
    loud = Dangling("l", "1.010", mentions=40, binding=0, sources=("a",), sample="")
    near = Dangling("l", "2.020", mentions=1, binding=1, sources=("a",), sample="")

    assert near.rank > loud.rank


def test_every_jurisdiction_is_asked(layers: dict[str, Layer]) -> None:
    """A survey that quietly skipped a layer would read as a clean bill."""
    rows = survey(list(layers.values()))
    assert {r.layer for r in rows} - set(layers) == set()
    assert any(r.binding for r in rows)


# -- reading too loosely ----------------------------------------------------


def test_a_table_cell_is_not_a_citation(tualatin: dict[str, Dangling]) -> None:
    """Zone codes sit directly in front of numbers in extracted tables, and a
    zone code has the same shape as a code abbreviation. "OFR  10 ft." is not
    a reference to Section 10, so a bare number after an abbreviation is
    refused — a section number carries a dot and a table cell does not."""
    assert "10" not in tualatin
    assert "20" not in tualatin


def test_a_spelled_out_word_may_still_take_a_bare_number(
    tualatin: dict[str, Dangling]
) -> None:
    """"See TDC Chapter 32" is a reference and there is nothing else it could
    be, so the strictness is on the abbreviation and not on the number."""
    assert "32" in tualatin


def test_state_law_is_counted_somewhere_else(
    layers: dict[str, Layer], tualatin: dict[str, Dangling]
) -> None:
    """ORS 92.010 is referenced eight times in Tualatin's definitions. It is a
    real gap and it is not Tualatin's chapter — a statute in the city's list
    would bury the city's own missing chapters under boilerplate."""
    assert "92.010" not in tualatin
    assert state_law(layers[TUALATIN]).get("92.010", 0) >= 5


def test_a_suffix_letter_belongs_to_the_section_not_to_the_sentence(
    tualatin: dict[str, Dangling]
) -> None:
    """Tualatin really does have a Chapter 73A. It does not have a section
    40.220L — that is "TDC 40.220LOW DENSITY RESIDENTIAL ZONE" with a space
    lost in extraction.

    The bare chapter no longer appears, because a slice of it is held and a
    chapter reference resolves against anything under it. Its sections do,
    which is the same letter surviving the same reader.
    """
    assert "73A.170" in tualatin
    assert not [ref for ref in tualatin if ref.endswith("L")]


# -- reading too tightly ----------------------------------------------------


def _numbers(headings: set[str]) -> set[str]:
    """The printed section numbers, without the resolver's own markers.

    :func:`_headings` also returns what a document says about itself --
    "held:33.110.250", "full:33.110.", "Table 18.320.1" (FOLLOWUPS 105 item 4,
    tested in test_crossref_resolver.py) -- and none of those opens with a
    digit.
    """
    return {h for h in headings if h[:1].isdigit()}


def test_a_wrapped_reference_does_not_answer_for_itself() -> None:
    """The trap that makes this whole check worth writing carefully.

    Extracted table text wraps, and eight lines of Tualatin's residential
    chapter begin with a bare ``TDC 36.410.``. Read as headings they would say
    the store holds chapter 36, and for a year the most-referenced gap in the
    city would have reported as fetched. A heading has to belong to the
    document it is in.

    Stated against the reader rather than against the corpus, because the
    corpus moved: 36.410 was fetched, and a test that watched for it in the
    ledger would now pass whether or not the ownership rule survived.
    """
    wrapped = (
        "TDC 36.410. Flexible Lot Subdivisions\n"
        "TDC 40.300. Development Standards\n"
    )

    assert _headings(wrapped, {"40", "41"}) == {"40.300"}


def test_a_reference_that_wrapped_across_a_column_is_not_a_heading() -> None:
    """The ownership rule cannot separate a chapter from its own siblings.

    Portland's whole code is Title 33, so every 33.x number that opens a line
    in any of its files passes the ownership test. Extraction wraps a citation
    at the column edge and drops the number onto the next line, where it is
    indistinguishable from a heading -- number, comma, title. Twenty chapters
    answered for themselves that way, Conditional Uses and Measurements among
    them, and none of them was ever in the store.

    What separates the two is the line before: a heading does not continue a
    sentence that stopped at the word "Chapter".
    """
    wrapped = (
        "         Screening must comply with the L3 or F2 standards of Chapter\n"
        "                    33.248, Landscaping and Screening.\n"
        "\n"
        "33.110.250 Additional Development Standards for Garages\n"
    )

    assert _numbers(_headings(wrapped, {"33"}, {"33.110"})) == {"33.110.250"}


def test_a_reference_wrapped_after_a_code_abbreviation_is_read_and_not_a_heading() -> None:
    """Multnomah's Gorge copies wrap "MCC" at the line end (mcc-linebreak, 2026-11-30).

    The real lines of 38.openspace.txt (L46-L48, L272-L274). The number opens
    the next line, and the reader took it for a heading the document prints:
    38.0530 and 38.7345 read as held, six Gorge rulings went stale in the
    rel16 pack, and the reference itself was never paired with its "MCC".
    A heading under an all-capitals title must still count.
    """
    from flats.encode.crossrefs import _wrapped_refs

    text = (
        "(A) The following uses may be allowed on\n"
        "lands designated GGO, pursuant to MCC\n"
        "38.0530 (B) and upon findings that the NSA\n"
        "\n"
        "purpose of enhancing scenic, cultural, re c-\n"
        "reation or natural resources, subject to MCC\n"
        "38.7345. These projects may include vege-\n"
        "\n"
        "GORGE GENERAL OPEN SPACE GGO\n"
        "38.2615 USES\n"
    )

    assert _numbers(_headings(text, {"38"})) == {"38.2615"}
    # The file is named 38.openspace, which claims all of Chapter 38 (id "38"):
    # a whole-title name does not make every wrapped 38.x one of its headings.
    assert _numbers(_headings(text, {"38"}, {"38"})) == {"38.2615"}
    # A two-group id still answers for its own sections across a wrap.
    assert _numbers(_headings("subject to MCC\n38.2615 USES\n", {"38"}, {"38.2615"})) == {
        "38.2615"
    }
    lines = text.splitlines()
    assert list(_wrapped_refs(lines)) == [(2, "38.0530"), (6, "38.7345")]
    # A state code wraps the line too, but its number is not a city reference.
    assert list(_wrapped_refs(["pursuant to ORS", "197.307 and the"])) == []
    # A zone code at a line end is not an abbreviation of a code.
    assert _numbers(_headings("designated GGC\n38.3205 AREA AFFECTED\n", {"38"})) == {"38.3205"}


def test_a_held_chapter_still_answers_for_its_own_sections() -> None:
    """The guard above must not cost a real heading.

    A section of the chapter this document holds resolves on its heading and
    nothing else -- the filename claims 33.110, not 33.110.250 -- so a wrapped
    line ending in "Section" immediately before one would, unguarded, delete a
    section we hold from the store's answer.
    """
    text = (
        "     the requirements are stated in Section\n"
        "33.110.250 Additional Development Standards for Garages\n"
    )

    assert _numbers(_headings(text, {"33"}, {"33.110"})) == {"33.110.250"}


def test_a_list_item_naming_another_section_is_not_a_heading() -> None:
    """Milwaukie closes every base-zone section with a list of "other
    applicable standards", one item per letter, and each item opens a line
    with a section number every Milwaukie file owns. Read as a heading,
    "C. / Section 19.700 Public Facility Improvements" said the store held
    the chapter on dedication and frontage improvements, and the ledger had
    no row for it at all (FOLLOWUPS 222). The list is
    19.300.base-zones.txt#L1338-L1350 as stored.

    A heading of the document's own still counts after a marker, and a
    table caption under a list item is still a caption.
    """
    text = (
        "B.\n\n"
        "Section 19.600 Off-Street Parking and Loading\n\n"
        "C.\n\n"
        "Section 19.700 Public Facility Improvements\n\n"
        "(b)\n"
        "19.300.4 Own subsection\n"
        "A.\n"
        "Table 19.300.4 Standards\n"
        "§ 19.301. Moderate Density Residential Zones\n"
    )

    found = _headings(text, {"19"}, {"19.300"})
    assert _numbers(found) == {"19.300.4", "19.301"}
    assert "Table 19.300.4" in found


def test_milwaukie_chapter_19_700_is_listed_as_unfetched(
    layers: dict[str, Layer]
) -> None:
    """The corpus side of the test above: a dozen documents point at Chapter
    19.700, so the ledger lists it unless a document named for it is held.

    No prediction about the store: a lane fetching the chapter was open when
    this was written, and once its file lands the row must go, not stay.
    """
    store = ProvenanceStore()
    claimed = _doc_ids(store.documents_of(MILWAUKIE))
    refs = {d.ref for d in dangling(layers[MILWAUKIE], store)}

    # Chapter 19.700 was cut into section files 2026-12-06: its documents are named for
    # their sections, so no document is named "19.700" and the chapter no longer dangles.
    del claimed
    assert "19.700" not in refs


def test_a_whole_title_answers_for_every_section_inside_it(
    layers: dict[str, Layer]
) -> None:
    """Oregon City's Title 17 is one file and Wilsonville's Chapter 4 is
    another. Both are more completely fetched than a city with twenty-six
    chapter files, and a check that counted documents would say the opposite.
    """
    assert "17.29.030" not in {d.ref for d in dangling(layers[OREGON_CITY])}
    assert "4.137" not in {d.ref for d in dangling(layers[WILSONVILLE])}


def test_a_section_symbol_is_part_of_the_heading(
    layers: dict[str, Layer]
) -> None:
    """Four jurisdictions print every heading as "SECTION-SIGN 19.302.4.", and
    reading past the symbol is not optional.

    Milwaukie topped the first ledger with 123 binding hits, and eight of its
    twenty-three references were sections printed as headings in the very
    document doing the referencing. A check whose loudest answer is its own
    blind spot teaches a reader to discount it.
    """
    refs = {d.ref for d in dangling(layers[MILWAUKIE])}

    for own in ("19.301.2", "19.301.5", "19.302.2", "19.302.4", "19.302.5"):
        assert own not in refs, own

    # And the ones that really were absent are gone because the ledger was
    # worked, not because the check got looser. Milwaukie held 19.200 and
    # 19.300; every surviving reference pointed into 19.500, so 19.500 was
    # fetched, and with it the side yard height plane that put six feet on
    # both side yards of the zone. Fifteen binding references became five.
    assert "19.501.3" not in refs
    assert "19.505.1" not in refs
    # What is left is a different title. This line used to read "and this
    # corpus is not going to grow Milwaukie's public-works code", asserting
    # "12.24" -- and on 2026-09-04 it grew exactly that: Chapters 12.16 and
    # 12.24 were fetched, because 12.16 turned out to hold the driveway
    # approach width the layer file had recorded as nonexistent. A prediction
    # about what will never be read has no business inside an assertion; it
    # goes red the day somebody does the work, which is the wrong direction
    # for a test to point.
    #
    # 16.32, the tree code, stood here until it was fetched (FOLLOWUPS 222,
    # 2026-11-28). 19.905, conditional uses, stands in its place and carries
    # no prediction: 19.300's pointer lists name it, and once a sibling
    # chapter's number stopped counting as a heading of 19.300 it listed as
    # what it is, unfetched. If it is ever fetched, replace it with whatever
    # else the ledger still lists rather than loosening the check.
    #
    # 19.905 was fetched on 2026-11-30 (FOLLOWUPS 105 round 8). 19.903,
    # Interpretations, stands in its place: 19.301.2, 19.302.2 and 19.304.2 name
    # it in their pointer lists, and Chapter 19.900 is not held whole.
    assert "19.905" not in refs
    assert "19.903" in refs


def test_only_the_section_symbol_earns_that(layers: dict[str, Layer]) -> None:
    """Gresham stamps "[3.0100-7]" at the foot of 451 pages, which is a page
    number and not a section. Widening the marker set to "whatever punctuation
    starts the line" would have swallowed it, so the symbol is admitted by
    name."""
    text = "§ 19.302.4. Development Standards.\n     [19.400-7]\n  19.302.9 x\n"
    assert _headings(text, {"19"}) == {"19.302.4", "19.302.9"}


def test_a_chapter_may_carry_a_letter() -> None:
    """Tualatin's design standards are Chapter 73A, and a reader that stopped
    at the first non-digit gave that document no sections at all: it claimed
    nothing, and the chapter it held went on reporting as unfetched."""
    assert _doc_ids(["or/clackamas/tualatin/73A.020-060.residential-design.txt"]) == {
        f"73A.{n:03d}" for n in range(20, 61)
    }


def test_a_span_is_read_wherever_it_sits_in_the_name() -> None:
    """``40-41`` is two chapters and ``36.400-420`` is three sections of one,
    and the range was read only in the first group. So a document holding
    36.400, 36.410 and 36.420 claimed a section number that does not exist and
    answered for none of the three."""
    ids = _doc_ids(["or/clackamas/tualatin/36.400-420.lot-dimensions.txt"])

    assert {"36.400", "36.410", "36.420"} <= ids
    assert "36.400-420" not in ids


def test_a_reference_to_a_lettered_chapter_s_section_is_read_at_all() -> None:
    """Not read loosely — not read. The abbreviation branch failed at the
    letter, the keyword branch wants a keyword and the bare branch wants three
    dotted groups, so "Subject to TDC 73A.170" appeared in no ledger. A
    reference nobody can see is worse than one ranked badly."""
    refs = {
        (m.group("named") or m.group("abbrev") or m.group("dotted")).rstrip(".")
        for m in _REF.finditer(
            "Accessory Dwelling Unit P Subject to TDC 73A.170.\n"
            "TDC 40.220LOW DENSITY RESIDENTIAL ZONE (RL)\n"
        )
    }

    assert "73A.170" in refs
    # And the reason the letter has to end the token is still true.
    assert not [r for r in refs if r.endswith("L")]


def test_a_chapter_letter_may_sit_in_the_middle_of_a_heading() -> None:
    """The same letter, one step further in: printed, not in a filename.

    `_doc_ids` learned the letter when 73A was fetched. `_headings` did not,
    and it is the half that reads what a document actually prints. Its pattern
    took a run of digits and dots and allowed a single letter after it, so
    "TDC 73C.030.  Parking Lot Design Requirements." was read as a heading for
    73C -- the whole chapter -- and none of that chapter's nine sections were
    ever found in the text. Every one of them then reported as an unfetched
    reference while sitting in the store, which is the store failing to
    recognise itself for the second time.

    What makes the fix safe is that it is not looser: it reads every other
    heading shape in this corpus to the same number it read before.
    """
    lettered = _headings(
        "TDC 73C.010.  Off-Street Parking and Loading Purpose and Applicability.\n"
        "TDC 73C.030.  Parking Lot Design Requirements.\n"
        "TDC 73C.090.  Parking Lot Driveway and Walkway Requirements.\n",
        owns={"73C"},
        own_ids=("73C",),
    )
    assert {"73C.010", "73C.030", "73C.090"} <= lettered

    unchanged = {
        "33.110.250  Development Standards": "33.110.250",
        "39.6500- Purpose.": "39.6500",
        "1015.02 PARKING": "1015.02",
        "7.0400 Middle Housing Design Standards": "7.0400",
        "§ 17.48.010 Purpose.": "17.48.010",
        "845.02 Street Design": "845.02",
        "Section 12 Definitions": "12",
    }
    for line, num in unchanged.items():
        assert _headings(line + "\n", owns=None, own_ids=()) == {num}, line


def test_a_filename_may_claim_more_than_one_chapter() -> None:
    """``40-41.residential`` is two chapters in one fetch, and reading it as
    one would report every section of 41 as unfetched."""
    assert _doc_ids(["or/clackamas/tualatin/40-41.residential.txt"]) == {"40", "41"}
    assert _doc_ids(["or/multnomah/gresham/7.0400.middle-housing-design.txt"]) == {
        "7.0400"
    }
    assert _doc_ids(["or/clackamas/wilsonville/4.planning.txt"]) == {"4"}


# -- the ledger -------------------------------------------------------------


def test_the_window_is_narrow_enough_to_mean_something() -> None:
    """Binding says "beside", and beside has to stay small enough that it is
    not just "in the same chapter"."""
    assert 0 < BINDING_WINDOW <= 25


def test_the_ledger_round_trips(tmp_path: Path, layers: dict[str, Layer]) -> None:
    rows = dangling(layers[TUALATIN])
    path = write(rows, tmp_path / "crossrefs.csv")

    with path.open(encoding="utf-8") as fh:
        back = list(csv.DictReader(fh))
    assert len(back) == len(rows)
    assert {r["ref"] for r in back} == {r.ref for r in rows}
    assert any(int(r["binding"]) for r in back)


def test_an_empty_answer_says_so_rather_than_printing_nothing() -> None:
    assert "no unfetched references" in "\n".join(render(()))


# -- leaving the queue without being fetched --------------------------------


GLADSTONE = "or/clackamas/gladstone"


def test_a_reference_can_be_settled_by_reading_it(layers: dict[str, Layer]) -> None:
    """The outcome this ledger could not previously record.

    Gladstone's 17.62.070 topped the whole corpus — ten mentions, ten of them
    beside a number this screen uses — and all ten are the same sentence,
    printed once and spanned by rowspan down every setback row: setbacks for
    manufactured homes in a mobile home park. The pod is factory-built and is
    neither a manufactured dwelling nor on a rented space, so reading it
    settles it, and a check built on "is the chapter in the store" can never
    see that.

    Eleven since 2026-09-20, when the MR chapter came into the store for the
    September map's zone ruling and its use list printed the same row R-5
    does, "Manufactured dwelling park, subject to GMC Section 17.62.070". A
    use row is not beside a number, so the binding count stays ten, and the
    ruling names the eleventh.
    """
    ruled = {d.ref: d for d in dangling(layers[GLADSTONE]) if d.ruled}

    assert "17.62.070" in ruled
    assert ruled["17.62.070"].mentions == 11
    assert ruled["17.62.070"].binding == 10
    assert "mobile home park" in ruled["17.62.070"].ruling
    # Re-cited 2026-11-29 (FOLLOWUPS 218, eCode360 print); the old line was a slip.
    assert "17.14/17.14.040.txt#L19-L21" in ruled["17.62.070"].ruling


def test_a_ruled_reference_stops_leading_the_queue(layers: dict[str, Layer]) -> None:
    """Rank, not visibility. A settled question sitting at the top of a queue
    forever teaches whoever works it to skip rows."""
    rows = dangling(layers[GLADSTONE])

    assert rows[0].ref != "17.62.070"
    assert dangling(layers[GLADSTONE])[-1].rank == (0, 0, 0)


def test_and_it_is_still_printed(layers: dict[str, Layer]) -> None:
    """Under its own heading, with the reason, so a reader can disagree with
    the ruling. A queue that silently dropped rows would be as untrustworthy
    as one that never dropped any."""
    printed = "\n".join(render(dangling(layers[GLADSTONE]), binding_only=True))

    assert "17.62.070" in printed
    assert "mobile home park" in printed
    # And it is out of the count that says how much work is left.
    assert "17.62.070" not in printed.split("closed —")[0]


def test_the_ruling_is_carried_into_the_ledger(
    tmp_path: Path, layers: dict[str, Layer]
) -> None:
    rows = dangling(layers[GLADSTONE])
    with write(rows, tmp_path / "crossrefs.csv").open(encoding="utf-8") as fh:
        back = list(csv.DictReader(fh))

    ruled = next(r for r in back if r["ref"] == "17.62.070")
    assert "mobile home park" in ruled["ruling"]

    # And a row with no ruling carries an empty cell rather than something.
    # Chosen by asking the layer which references it has not ruled on, not by
    # naming one: a named unruled reference is an emptiness that goes red the
    # first time somebody does the work of ruling on it.
    unruled = next(
        r for r in back if r["ref"] not in layers[GLADSTONE].crossrefs
    )
    assert not unruled["ruling"]
    assert not unruled["outcome"]


def test_a_ruling_nobody_can_see_any_more_is_reported(layers: dict[str, Layer]) -> None:
    """The other direction. A ruling survives a re-fetch that removes the
    sentence, or a fetch of the chapter it ruled on — and either way it is
    describing a corpus that has moved."""
    assert stale_rulings(layers[GLADSTONE]) == []

    moved = layers[GLADSTONE].model_copy(
        update={"crossrefs": {"17.62.070": "x" * 50, "99.999": "y" * 50}}
    )
    assert stale_rulings(moved) == ["99.999"]


def test_and_no_layer_in_the_corpus_carries_one() -> None:
    """The check the ledger was already making and nothing was reading.

    Gresham kept rulings on 10.1700 and Table 9.0851 from when neither chapter
    had been fetched. Both were fetched and read on 2026-08-20, so neither
    dangled any more and the ledger printed them as stale for a day with
    nobody watching. The reasoning moved into the layer's notes, under READ AND
    NOT ENCODED, which is where 7.0512's already was."""
    stale = {
        name: refs
        for name, layer in load_rules().items()
        if (refs := stale_rulings(layer))
    }
    assert stale == {}


def _somewhere(root: Path, block: str) -> Path:
    d = root / "or" / "clackamas"
    d.mkdir(parents=True)
    (d / "somewhere.yaml").write_text(
        "layer: or/clackamas/somewhere\nkind: city\nlabel: Somewhere\n"
        "zones: {}\n" + block,
        encoding="utf-8",
    )
    (root / "or" / "or.yaml").write_text(
        "layer: or\nkind: state\nlabel: Oregon\nzones: {}\n", encoding="utf-8"
    )
    return root


def test_a_ruling_has_to_say_something(tmp_path: Path) -> None:
    """"n/a" closes a row without telling the next reader anything, which is
    worse than leaving it open — an open row at least still shows the
    sentence."""
    with pytest.raises(RuleLoadError, match="at least"):
        load_rules(_somewhere(tmp_path, 'crossrefs:\n  "17.62.070": n/a\n'), strict=True)


# -- which number it stands beside ------------------------------------------


CLACKAMAS = "or/clackamas/_unincorporated"
RIVERGROVE = "or/clackamas/rivergrove"
FAIRVIEW = "or/multnomah/fairview"


def test_a_reference_says_which_standard_it_is_standing_beside(
    layers: dict[str, Layer],
) -> None:
    """Binding says a reference is beside *something*. That is not enough to
    judge it on.

    Fairview's queue opened on signs, wireless towers, home occupations and
    day care providers, every one of them flagged binding, because a use table
    is printed a few lines under the dimensional table of the same zone. The
    counts could not tell those from a design chapter that moves a setback,
    and the ledger had no way to say why they were not worth a fetch.
    """
    rows = {d.ref: d for d in dangling(layers[GRESHAM])}

    # Was 7.0221 until Gresham was cut into sections (FOLLOWUPS 73, batch 5):
    # the rear-setback citation it stood beside spans two sections, so it
    # stays on the proof copy and 7/7.0410.txt holds no value near it.
    # Was 9.0901 until 2026-11-27, when Section 9.0900 was fetched and read for
    # the precast steps (FOLLOWUPS 214) and stopped dangling. 10.0200 is the
    # same shape: "See Section 10.0200" printed beside the front setback.
    beside = rows["10.0200"]
    assert beside.fields == ("setback_front_max_ft",)
    assert beside.slack_fields == ("setback_front_max_ft",)


def test_a_use_permission_is_not_a_distance(layers: dict[str, Layer]) -> None:
    """The line the ranking is drawn on, and the registry already drew it.
    Reading a chapter cannot make a prohibited use slightly more prohibited,
    so a reference sitting in a use table is a different finding from one
    sitting beside a setback however adjacent both are."""
    both = Dangling(
        "l", "1.010", mentions=1, binding=1, sources=("a",), sample="",
        fields=("quadplex_allowed", "setback_rear_ft"),
    )
    use_only = Dangling(
        "l", "2.020", mentions=40, binding=9, sources=("a",), sample="",
        fields=("quadplex_allowed",),
    )

    assert both.slack_fields == ("setback_rear_ft",)
    assert use_only.slack_fields == ()
    assert both.rank > use_only.rank


def test_a_zone_borrowing_another_s_rules_names_no_standard() -> None:
    """``like`` is a real citation and belongs in the window -- it is the line
    a reviewer would open. It just cannot make a reference rank as though a
    dimension were at stake, because it names none."""
    borrowed = Dangling(
        "l", "1.010", mentions=1, binding=1, sources=("a",), sample="",
        fields=("like",),
    )

    assert borrowed.fields == ("like",)
    assert borrowed.slack_fields == ()
    assert borrowed.rank[0] == 0


def test_the_fields_are_carried_into_the_ledger(
    tmp_path: Path, layers: dict[str, Layer]
) -> None:
    rows = dangling(layers[GRESHAM])
    with write(rows, tmp_path / "crossrefs.csv").open(encoding="utf-8") as fh:
        back = list(csv.DictReader(fh))

    # Was 7.0221 until Gresham was cut into sections (FOLLOWUPS 73, batch 5):
    # the rear-setback citation it stood beside spans two sections, so it
    # stays on the proof copy and 7/7.0410.txt holds no value near it.
    row = next(r for r in back if r["ref"] == "10.0420")
    # min_frontage_line joined 2026-11-10 (corner-min-frontage, FOLLOWUPS 175:
    # which line the frontage minimum is measured on; rel7 assembly).
    # townhouse_offset_every_units joined 2026-11-30 (cards-mult, Gresham townhouse offset;
    # rel16 pack round 2): a quote of the new field sits near a 10.0420 mention.
    assert row["fields"] == (
        "quadplex_allowed min_frontage_ft min_frontage_line min_lot_width_ft"
        " townhouse_offset_every_units"
    )
    assert row["slack_fields"] == "min_frontage_ft min_lot_width_ft townhouse_offset_every_units"
    assert row["outcome"] == "other_building"


# -- documents that claim nothing -------------------------------------------


def test_a_filename_may_open_with_the_code_s_own_abbreviation() -> None:
    """Clackamas County names its documents for the ordinance, not the
    chapter. Reading only the leading digits gave four of them no sections at
    all, so every reference to a section they hold reported as unfetched --
    and the county's own Section 1012, fifteen mentions and the loudest
    reference in that layer, led this queue while sitting in the store."""
    assert _doc_ids(["or/clackamas/_unincorporated/zdo.1012.txt"]) == {"1012"}
    assert _doc_ids(["or/clackamas/_unincorporated/zdo.202.definitions.txt"]) == {"202"}
    # And the abbreviation is not eaten out of a name that never had one.
    assert _doc_ids(["or/clackamas/tualatin/40-41.residential.txt"]) == {"40", "41"}


def test_the_chapter_it_was_hiding_is_answered_for(layers: dict[str, Layer]) -> None:
    refs = {d.ref for d in dangling(layers[CLACKAMAS])}

    assert "1012" not in refs
    assert "1012.03" not in refs
    assert "845.02" not in refs


def test_a_whole_code_in_one_file_owns_what_it_prints() -> None:
    """Rivergrove's land development ordinance is 3.x, 5.x and 6.x in a single
    document named for the ordinance. There is no chapter it does not hold, so
    refusing it ownership reported its own sections as unfetched.

    It keeps the wrapped-line guard, which is the part that was doing the work
    -- ownership only ever short-circuited that guard for a document's own
    children, and a file that claims no children has none to short-circuit
    for."""
    text = "5.010 Land Use.\nAll land is zoned residential, per Chapter\n7.020, Parking.\n"

    assert _headings(text, None) == {"5.010"}


def test_and_rivergrove_stops_reporting_its_own_code_as_missing(
    layers: dict[str, Layer],
) -> None:
    refs = {d.ref for d in dangling(layers[RIVERGROVE])}

    assert "5.010" not in refs
    assert "5.080" not in refs


def test_every_document_either_claims_a_chapter_or_is_a_whole_code() -> None:
    """Two are named for an ordinance with no number in it at all, and both are
    the whole of what their jurisdiction publishes. Two more are engineering
    drawings, which have a sheet number and no chapter -- P100 and P200 are
    where Clackamas County publishes its parking geometry, and a sheet answers
    for no section of anything. Any other silent document would more likely be
    a filename that broke the convention, and the fallback would then be
    answering for a chapter nobody holds.

    ``roadway.320`` is deliberately NOT in this set. It was, until `_ABBREV`
    was widened to seven letters: at five, the leading word was neither an
    abbreviation to skip nor a number to read, and the Roadway Standards
    claimed nothing while holding the section every parking dimension in that
    county comes from.

    The fifth member arrived 2026-08-30 and is a third kind. Tualatin's
    ``appendix-b.figures`` is an appendix, not a chapter: TDC 73C.030(1)
    states no dimension and sends the reader to Figure 73-1, which lives at
    the back of the code with the other figures and answers for no section
    number. It is the same shape as P100 and P200 -- a chapter pointing at a
    drawing -- with the opposite outcome, because this drawing carries its
    numbers as a table and they extract.

    The sixth arrived 2026-09-29 and is a fourth kind: an agreement between
    two governments. ``wc.beaverton-upaa`` is the Washington County-Beaverton
    Urban Planning Area Agreement, which numbers its parts in Roman numerals
    (§V.D keeps county standards for developments the county had partly
    approved) and so answers for no section of the Beaverton code. Beaverton
    cites it by that name (BDC 10.40.3.A), and the layer quotes it for the one
    clause it holds."""
    store = ProvenanceStore()
    # A heading page -- "ARTICLE 3 / PLANNING COMMISSION AND HEARINGS
    # OFFICER", cut from above an article's first section (FOLLOWUPS 73) --
    # holds a heading and no section of its own; it is named for the heading,
    # not a number. Some print a contents list ("16.08.010 Purpose") and so
    # claim the chapter's numbers; either way a page is not a whole code.
    parts = store.parts()
    pages = {
        d for d, part in parts.items() if d.rsplit("/", 1)[-1].removesuffix(".txt") != part.number
    }
    assert pages
    silent = {d for d in store.documents() if d not in pages and not _doc_ids([d])}

    assert silent == {
        "or/clackamas/johnson-city/ors.197a.420.txt",
        # rldo.composite.txt left this set 2026-10-24: Rivergrove's ordinance
        # is now a proof copy cut into one file per section, and each section
        # file claims its own number.
        "or/clackamas/_unincorporated/roadway.p100.txt",
        "or/clackamas/_unincorporated/roadway.p200.txt",
        "or/clackamas/tualatin/appendix-b.figures.txt",
        # An ordinance's adopted exhibit, cited by page, not a codified chapter.
        "or/multnomah/portland/amended/ricap11.txt",
        # Ordinance 192241, stored by rf-farm-land (FOLLOWUPS 173) for the RF
        # farm-land reading; an ordinance, not a codified chapter (rel7, 2026-11-10).
        "or/multnomah/portland/amended/ord192241.txt",
        # The 2005 ordinance that defined the shared court, cited for its date
        # and its commentary (FOLLOWUPS 326, 2026-12-22).
        "or/multnomah/portland/amended/ord179845.txt",
        "or/clackamas/gladstone/amended/ord1545.txt",
        # Ordinance 1539, which adopts the Gladstone Town Center map
        # (districts chunk 5, 2026-10-29); cited for its Section 1 and the
        # Appendix A title, not a codified chapter.
        "or/clackamas/gladstone/amended/ord1539.txt",
        # The 2027 codes on the Clackamas side (FOLLOWUPS 612, 2026-12-30): each an
        # adopting ordinance's exhibit, its struck text left out.
        "or/clackamas/_unincorporated/amended/zdo-294.txt",
        "or/clackamas/estacada/amended/ord2026-012.txt",
        "or/clackamas/happy-valley/amended/ord607.txt",
        "or/clackamas/milwaukie/amended/ord2267.txt",
        "or/clackamas/milwaukie/amended/ord2269.txt",
        # The 2027 codes on the west side and in Portland (FOLLOWUPS 612, 2026-12-30): the
        # adopting ordinances themselves, stored to be read before their dates.
        "or/multnomah/portland/amended/ord192252.txt",
        "or/washington/_unincorporated/amended/ord919.txt",
        "or/washington/_unincorporated/amended/ord920.txt",
        "or/washington/hillsboro/amended/ord6524.txt",
        "or/washington/beaverton/wc.beaverton-upaa.txt",
        # ORS 197A.400 and 197A.140-146 left this set 2026-12-05 (rel17 coverage pack):
        # library-242a cut them into or/197A/ section files, each claiming its number.
        # West Linn's 2016 TSP access tables (Ord. 1646), which CDC
        # 48.025(B)(6)(a) applies to curb cuts: a plan, numbered by table,
        # not a codified chapter (drive-spacing, FOLLOWUPS 178, 2026-11-13).
        "or/clackamas/west-linn/tsp.access-spacing.txt",
        # West Linn's Public Works Technical Notes, the approach widths the
        # Public Works Standards mentions answer to: a public works handout
        # numbered by note, not a codified chapter (FOLLOWUPS 105 round 6, 2026-11-29).
        "or/clackamas/west-linn/pwds.technical-notes.txt",
        # Estacada's 2024 TSP functional classification (Ord. 2023-007), the
        # street classes EMC 16.116.010 spaces driveways by: a plan, numbered
        # by figure, not a codified chapter (estacada-tsp, 2026-11-29).
        "or/clackamas/estacada/tsp.functional-class.txt",
        # The FAA NASR airport record for Estacada's Valley View field (OR88): a
        # federal data listing, numbered by field, not a codified chapter; it is the
        # evidence that the airport is private-use (reread-gaps, rel18 round 4, 2026-12-08).
        "or/clackamas/estacada/faa.nasr.apt.or88.txt",
        # PBOT administrative rule TRN-10.40, the driveway rule PCC 17.28.110.G
        # names: a bureau's rule, numbered by its own letters, not a codified
        # chapter (pdx-drive-corner-227, FOLLOWUPS 227, 2026-11-29).
        "or/multnomah/portland/trn-10.40.txt",
        # The TSP's traffic classification descriptions (Chapter 3), a plan's
        # chapter, not a code's: the Local Service default class it states
        # (pdx-drive-corner-227, FOLLOWUPS 227, 2026-11-29).
        "or/multnomah/portland/tsp-traffic-classifications.txt",
        # Happy Valley's March 2023 TSP functional classification, the street
        # classes 16.44.120.B.4.b.iv's lowest-class access reads: a plan,
        # numbered by figure, not a codified chapter (yg-drive-street,
        # FOLLOWUPS 100(b), 2026-11-29).
        "or/clackamas/happy-valley/tsp.functional-class.txt",
        # The same TSP's roadway cross sections, Exhibits 6-9, and Milwaukie's
        # Public Works Standards Section 5, which MMC 19.708.2 hands every
        # street's cross section to: a plan and a design manual, numbered by
        # exhibit and by their own 5.00xx, not codified chapters (FOLLOWUPS
        # 222, 2026-11-28).
        "or/clackamas/west-linn/tsp.cross-sections.txt",
        "or/clackamas/milwaukie/pws.5-transportation.txt",
        # The county Roadway Standards' typical sections C110, C130 and C140,
        # which Table 2-3 sizes a half-street dedication by: engineering
        # drawings with a sheet number and no chapter, like P100 and P200
        # (clack-dedicate-229, FOLLOWUPS 229, 2026-11-29).
        "or/clackamas/_unincorporated/roadway.c110.txt",
        "or/clackamas/_unincorporated/roadway.c130.txt",
        "or/clackamas/_unincorporated/roadway.c140.txt",
        # The driveway sheets, the permit matrix, the Standards' definitions and
        # the excerpts, stored 2026-12-23 (FOLLOWUPS 350): no section number.
        "or/clackamas/_unincorporated/roadway.definitions.txt",
        "or/clackamas/_unincorporated/roadway.r100.txt",
        "or/clackamas/_unincorporated/roadway.d400.txt",
        "or/clackamas/_unincorporated/roadway.d500.txt",
        "or/clackamas/_unincorporated/roadway.d600.txt",
        "or/clackamas/_unincorporated/roadway.d650.txt",
        "or/clackamas/_unincorporated/roadway.entrance-permit-matrix.txt",
        "or/clackamas/_unincorporated/roadway.z0489-23-sl.private-roads.txt",
        "or/clackamas/_unincorporated/zdo282.pc-2022-01-24.driveways.txt",
        # The rest of that Section 5 (5.0040-5.0093: curb return radius,
        # sidewalk widths, accessways, street trees), stored the same way
        # (mil-wl-read, 2026-11-29).
        "or/clackamas/milwaukie/pws.5-transportation-curb-access.txt",
        # The whole Public Works Standards of Gresham (July 2026) and
        # Wilsonville (2017), and Gresham's Development Code Appendix 5.000,
        # stored by lane pws-gw (2026-11-29): two design manuals numbered by
        # their own chapters and an appendix whose sections read A5.xxx, none
        # a codified chapter of the development code.
        "or/multnomah/gresham/pws.txt",
        "or/clackamas/wilsonville/pws.txt",
        "or/multnomah/gresham/a5.000.public-facilities.txt",
        # Wilsonville's 2013 TSP as amended through Ord. 877 (2023), which
        # WC 4.177(.02)B and C.1 send the right-of-way widths to (lane
        # pws-gw, 2026-11-29): a plan numbered by chapter and figure, not a
        # codified chapter.
        "or/clackamas/wilsonville/tsp.txt",
        # The Multnomah County Design and Construction Manual's typical street
        # cross sections, which the street-widening yard is sized by
        # (mult-docs-232, dd46a967; set in the rel15 pack 2026-11-29): drawn
        # sheets numbered by figure, not a codified chapter.
        "or/multnomah/_unincorporated/dcm.cross-sections.txt",
        # Clean Water Services Design and Construction Standards, Chapters 1 and 3
        # (cws-buffers, c5546db1; set in the rel16 pack 2026-11-30): a district's
        # resolution and order numbered by its own chapters, not a city's code.
        "or/cws.dc-standards.ch1.txt",
        "or/cws.dc-standards.ch3.txt",
        # Its Chapter 5 and Oregon City's sewer standards print the width of a
        # public pipe's easement (FOLLOWUPS 514); standards, not code chapters.
        "or/cws.dc-standards.ch5.txt",
        "or/clackamas/oregon-city/sewer-standards.txt",
        # The evidence for Troutdale's visual-runway ruling (rulings.yaml
        # 2026-11-30-troutdale-ttd-visual-runway; FOLLOWUPS 232): two
        # sections of a federal regulation (14 CFR 77.3, 77.19), the FAA's
        # chart list for TTD, and the Port's 2016 master plan report -- none a
        # codified chapter of the Troutdale code. Metro Code 3.08, which ZDO
        # 1007 points to, is a chapter of another government's code, claiming
        # no section of the county's (credit-ttd-pac, 2026-11-30).
        "or/multnomah/troutdale/faa/14cfr.77.3.txt",
        "or/multnomah/troutdale/faa/14cfr.77.19.txt",
        "or/multnomah/troutdale/faa/dtpp.TTD.2612.txt",
        "or/multnomah/troutdale/port/ttd-pac-report.txt",
        # Metro Code 3.08 left this set 2026-12-05 (rel17 coverage pack): library-242a-fix
        # cut it into 18 section files under or/metro/3.08/.
        # A design book WDC 4.123(.06)A and 4.138(.04)B name by title. It is
        # organised by architectural style and numbers no section of the
        # code (design-districts chunk 3, 2026-10-22).
        "or/clackamas/wilsonville/old-town-residential-design-standards.txt",
        # Washington County's North Bethany Subarea Plan, Chapter 2 of the
        # Bethany Community Plan (design districts chunk 6, 2026-10-30):
        # design elements and ASCs, no section numbers.
        "or/washington/_unincorporated/community-plan.north-bethany-subarea.txt",
        # Chapter 1 of the same plan, stored 2026-10-30 for its ASC 1 and 1A
        # (FOLLOWUPS 130): design elements and ASCs, no section numbers.
        "or/washington/_unincorporated/community-plan.bethany.txt",
        # Raleigh Hills - Garden Home and Bull Mountain, stored 2026-10-30 by
        # design districts chunk 7: subareas, design elements and ASCs, no
        # section numbers.
        "or/washington/_unincorporated/community-plan.raleigh-hills-garden-home.txt",
        "or/washington/_unincorporated/community-plan.bull-mountain.txt",
        # West Linn's historic landmarks web page, stored 2026-11-06 (FOLLOWUPS
        # 87) for its list of 25 addresses: a city page, no section numbers.
        "or/clackamas/west-linn/historic-landmarks.city-page.txt",
        # Aloha - Reedville - Cooper Mountain, Cedar Hills - Cedar Mill and
        # Sunset West, stored 2026-10-31 for the chunk 6 re-read (FOLLOWUPS
        # 135): subareas, design elements and ASCs, no section numbers.
        "or/washington/_unincorporated/community-plan.aloha-reedville-cooper-mountain.txt",
        "or/washington/_unincorporated/community-plan.cedar-hills-cedar-mill.txt",
        "or/washington/_unincorporated/community-plan.sunset-west.txt",
        # Metzger - Progress, West Tigard, East Hillsboro and Sherwood,
        # stored 2026-10-31 by design districts chunk 8 (FOLLOWUPS 109):
        # subareas, design elements and ASCs, no section numbers.
        "or/washington/_unincorporated/community-plan.metzger-progress.txt",
        "or/washington/_unincorporated/community-plan.west-tigard.txt",
        "or/washington/_unincorporated/community-plan.east-hillsboro.txt",
        "or/washington/_unincorporated/community-plan.sherwood.txt",
        # Canby Fire District's Conditions of Construction, stored 2026-11-10
        # for its dead-end length (FOLLOWUPS 168): a fire district's guide,
        # numbered by the fire code it applies, not by any Canby section.
        "or/clackamas/canby/cfd.conditions-of-construction.txt",
        # Beaverton EDM Standard Drawing 211, stored 2026-11-28 (FOLLOWUPS 222)
        # for the residential driveway approach width EDM 210.21.H.1 sends to
        # it: a drawing sheet, as P100 and P200, answering for no section.
        "or/washington/beaverton/edm.sd.211.residential-driveway.txt",
        # Added 2026-12-05 in the rel17 coverage pack, one entry per lane that stored it:
        # Canby's Historical Sites web page (cov-clack-c, FOLLOWUPS 222), kept for its
        # landmark list: a city page, no section numbers, as West Linn's above.
        "or/clackamas/canby/historical-sites.city-page.txt",
        # Canby's TSP functional classification chapter (street-class-maps, FOLLOWUPS
        # 247(c)), kept for its street-class figure: a plan, not a codified chapter.
        "or/clackamas/canby/tsp.functional-class.txt",
        # West Linn's Public Works Design Standards Section 5 (cov-clack-a, FOLLOWUPS 222),
        # kept for the 5.0070(F)(7) curb cut: a design manual numbered by its own scheme
        # (crossrefs._MANUALS "pwds"), answering for no CDC section.
        "or/clackamas/west-linn/pwds.5-street-requirements.txt",
        # Oregon City's historic preservation, historic resources and landmarks
        # outside districts web pages (holds-hist, 2026-12-05), kept for where the
        # city sends owners and its list of landmarks: city pages, no section numbers.
        "or/clackamas/oregon-city/historic-preservation.city-page.txt",
        "or/clackamas/oregon-city/historic-resources.city-page.txt",
        "or/clackamas/oregon-city/landmarks-outside-districts.city-page.txt",
        # Washington County's Goal 5 Historic/Cultural layer description (holds-hist,
        # 2026-12-05), kept for what the layer holds: a GIS description, no sections.
        "or/washington/_unincorporated/goal5-cultural-resources.layer-description.txt",
        # DLCD's "Where Parking Reforms Apply" (parking-cap-270, FOLLOWUPS 270,
        # 2026-12-13), kept for which cities the climate-friendly parking rules
        # reach: an agency's list of places, no section numbers.
        "or/dlcd.cfec.where-parking-reforms-apply.txt",
        # Troutdale's 2014 TSP as amended 2022 and Gresham's Comprehensive Plan
        # Volume 2 appendices A-I (duet leads, stored whole 2026-12-13; set in the
        # rel20 pack 2026-12-14): plans numbered by chapter, figure and appendix,
        # not codified chapters.
        "or/multnomah/troutdale/tsp.2014-amended-2022.txt",
        "or/multnomah/gresham/cp.vol2.appendices-a-i.txt",
        # ODOT's access-management bulletin, a worksheet printing OAR
        # 734-051-4020's Tables 3 to 6 (FOLLOWUPS 343, 2026-12-23).
        "or/odot.am13-02b.spacing-tables.txt",
        # Sherwood's TSP functional classification chapter (FOLLOWUPS 393,
        # 2026-12-23), kept for its street-class figure, as Canby's above: a plan,
        # not a codified chapter.
        "or/washington/sherwood/tsp.functional-class.txt",
    }
    assert _doc_ids(["or/clackamas/_unincorporated/roadway.320.txt"]) == {"320"}


# -- a decision is not a disposal -------------------------------------------


def _ordered(layers: dict[str, Layer]) -> list[tuple[str, Dangling]]:
    """Every fetch the corpus is currently carrying, found by asking.

    Named examples do not survive here. This pair of tests used to open on
    Fairview 19.164, which was ordered on 2026-08-26 and fetched the same
    afternoon; the ruling then came out, because a ruling on a reference the
    store can resolve reports as stale, and both tests went red for having
    named a row rather than a condition. What they are about is the rule --
    ``fetch`` and ``later`` are decisions and a decision is not a disposal --
    so the rule is what they ask for.

    2026-11-13 (FOLLOWUPS 105 item 1): the corpus's last ``fetch``, Beaverton
    70.20.10.6.2, was fetched and traced and is ``read`` now, so ``later``
    -- the other ordered decision -- is asked for too.
    """
    return [
        (layer_id, row)
        for layer_id, layer in layers.items()
        for row in dangling(layer)
        if row.outcome in ("fetch", "later")
    ]


def test_work_ordered_stays_in_the_queue(layers: dict[str, Layer]) -> None:
    """``CROSSREF_CLOSED`` has excluded ``fetch`` and ``later`` since the
    vocabulary was written, and the review queue honours it. This ledger did
    not, so the first ordered fetch anybody recorded sorted to the bottom
    under a heading reading "read, and about somebody else's building"."""
    ordered = _ordered(layers)

    assert ordered, "no fetch is ordered anywhere in the corpus"
    for layer_id, row in ordered:
        assert row.ruling, (layer_id, row.ref)
        assert not row.ruled, (layer_id, row.ref)
        assert row.rank[1] == row.binding, (layer_id, row.ref)


def test_and_the_queue_prints_why_it_is_still_there(layers: dict[str, Layer]) -> None:
    # The top layer's first dozen rows need not carry a ruling (Clackamas,
    # 2026-10-20, once its minimum density made more pointers binding), so
    # the queue is asked of the first layer near the top that has one.
    # 2026-11-13: the corpus's last ``fetch`` closed (Beaverton 70.20.10.6.2),
    # so any ordered row -- ``later`` too -- is asked for its own heading.
    for layer_id, row in _ordered(layers):
        printed = "\n".join(render(dangling(layers[layer_id])))
        head = printed.split("closed —")[0]
        said = f"{row.outcome.upper()}:"
        if said in head and row.ref in head:
            break

    assert said in head
    assert row.ref in head
    # The closed ones are out of the working queue and under their own heading.
    # Asked as "they are below the line" rather than "they are not above it":
    # a section number is a substring of other section numbers and of the
    # sample text quoted beside them, so absence is the wrong question.
    tail = printed.split("closed —", 1)[1]
    closed = [d.ref for d in dangling(layers[layer_id]) if d.ruled]
    assert closed, layer_id
    assert all(ref in tail for ref in closed), (layer_id, closed)


def test_a_row_closed_by_reading_leaves(layers: dict[str, Layer]) -> None:
    rows = {d.ref: d for d in dangling(layers[FAIRVIEW])}

    assert rows["19.245"].outcome == "other_path"
    assert rows["19.245"].ruled
    assert rows["19.245"].rank == (0, 0, 0)


def test_a_standard_can_be_answered_with_money(layers: dict[str, Layer]) -> None:
    """The tenth outcome, and the first that is not about REACH.

    Nine shapes all answered the same question -- does this chapter reach this
    building? -- with `other_building`, `other_path`, `narrows_only`,
    `preempted`, `procedure`, `misread` and the two that order work. Portland's
    Title 11 reaches, and is full of numbers: keep a third of the twelve-inch
    trees, keep every twenty-inch tree, plant a required tree area of 40 percent
    of the site. Every one of them then discharges in cash -- 11.50.040
    C.1.b.(3) says a tree not preserved "may be removed" on payment, and
    11.50.050 D.3.c buys out planting at one medium tree per fee, uncapped.

    `procedure` would have been false (there are real numbers) and
    `narrows_only` worse. So the vocabulary grew, and this pins the reason: a
    rule that takes money instead of ground belongs in the pro forma, not the
    envelope, and it closes the row.
    """
    assert "fee_in_lieu" in CROSSREF_CLOSED, (
        "a standard that is fully payable is answered, not outstanding")

    paid = [
        (layer_id, row.ref)
        for layer_id, layer in layers.items()
        for row in dangling(layer)
        if row.outcome == "fee_in_lieu"
    ]
    assert paid, "nothing in the corpus is ruled fee_in_lieu"
    # 13.32, Milwaukie's Fee in Lieu of Construction, which 19.700 lets pay
    # for the frontage improvements (mil-wl-read, 2026-11-29).
    assert {ref for _, ref in paid} == {"11", "11.50", "102.8", "507.5.1", "13.32"}
    # One layer, and which one is the point. Portland was ruled here first and
    # the ruling went stale the same hour, because reading a chapter means
    # fetching it and a fetched chapter no longer dangles. That reading lives in
    # Portland's layer notes now, under READ AND NOT ENCODED, where every other
    # chapter this corpus has read and declined lives.
    #
    # The pockets layer is where the ruling belongs and stays: it takes
    # Portland's zoning chapters by reference without holding the documents, so
    # Title 11 still dangles there -- and 11.50.050 A reaches it in its own
    # words, applying the density standards to "sites within the city and the
    # County Urban Pocket Areas".
    assert {lid for lid, ref in paid if ref.startswith("11")} == {"or/multnomah/_unincorporated"}
    # The fire code's water supply (FOLLOWUPS 28, 2026-10-01): an on-site
    # hydrant, or a tank where no hydrant system exists, is built and paid
    # for -- a cost, not ground -- and the state layer holds the guide.
    assert {lid for lid, ref in paid if not ref.startswith("11") and ref != "13.32"} == {"or"}
    # Milwaukie's fee in lieu of frontage construction (mil-wl-read, 2026-11-29).
    assert {lid for lid, ref in paid if ref == "13.32"} == {"or/clackamas/milwaukie"}


def test_a_parking_table_cell_is_not_a_section_number() -> None:
    """West Linn's angle-parking table put five chapters in this queue.

    ``30  DRIVE-IN  12.5'  12.5'  16.8'`` — the abbreviation branch matched
    ``IN`` as the city's own code abbreviation and ``12.5`` as the section it
    introduced, because the dot the branch requires is a decimal point here.
    All five ranked BINDING beside the parking geometry they *are*, in the one
    document this layer draws its stall and aisle from, which is the ledger
    reporting a table cell as a chapter it cannot open.

    Two guards, and both have to hold: a city abbreviation never follows a
    hyphen, and a section number is never followed by a foot mark.
    """
    refs = {
        (m.group("named") or m.group("abbrev") or m.group("dotted")).rstrip(".")
        for m in _REF.finditer(
            "30\u00b0 DRIVE-IN 12.5' 12.5' 16.8' 13.8' 18.0' 16.0'\n"
            "90\u00b0 BACK-IN 22.0' 22.0' 18.0' 16.0' 9.0' 8.0'\n"
        )
    }

    assert refs == set()

    # Neither guard may cost a real reference. The hyphen guard is about the
    # capitals, not about a hyphen anywhere on the line, and the foot-mark
    # guard is about what follows the number.
    live = {
        (m.group("named") or m.group("abbrev") or m.group("dotted")).rstrip(".")
        for m in _REF.finditer(
            "MID-BLOCK crossings are subject to TDC 73C.030 and CDC 46.150.\n"
            "per GDC 4.0130 for the 35 ft. maximum.\n"
        )
    }

    assert {"73C.030", "46.150", "4.0130"} <= live


LAKE_OSWEGO = "or/clackamas/lake-oswego"


def test_a_reference_in_a_city_nobody_screens_says_so(layers: dict[str, Layer]) -> None:
    """Six binding references are left in this corpus and two of them are here.

    Lake Oswego is switched off — an owner decision on 2026-07-24 about the
    Mountain Park PUD, where pre-HB-2001 covenants and design review make a
    by-right fourplex practically unbankable. Its rules are kept and its
    chapters are still half-read, so this ledger goes on ranking LOC
    50.06.001.5 near the top of the queue on the strength of standing beside a
    density and a use permission. Both of those are real; neither can move a
    verdict, because no lot here is ever scored.

    Marked rather than dropped, and the reason is the one this module already
    argues for its ruled rows: a queue that hides what it has decided about
    reads exactly like a queue that has finished. The mark is what lets a
    reader see the decision and disagree with it.
    """
    rows = dangling(layers[LAKE_OSWEGO])
    printed = "\n".join(render(rows, slack_only=True, off={LAKE_OSWEGO}))

    assert "50.06.001.5" in printed
    assert "SWITCHED OFF" in printed
    assert "changes no verdict" in printed


def test_the_mark_is_the_callers_to_make(layers: dict[str, Layer]) -> None:
    """Without ``off`` nothing is marked, and that is deliberate.

    The eligibility flag lives in the corpus, and this renderer is handed its
    rows. Reading the real corpus to decide how to describe somebody else's
    layers would make a caller surveying a test fixture get sentences about
    Lake Oswego. The one place that knows both is the command line.
    """
    printed = "\n".join(render(dangling(layers[LAKE_OSWEGO]), slack_only=True))

    assert "50.06.001.5" in printed
    assert "SWITCHED OFF" not in printed


# -- the line and the document it is labelled with -------------------------


def test_the_sample_line_is_in_the_document_the_row_names(
    layers: dict[str, Layer]
) -> None:
    """A row prints one line and labels it with a document, and for a year
    those could be two different files.

    ``sources`` is ordered by mention count, so ``sources[0]`` is wherever the
    reference appears most. ``sample`` was one line per reference, taken from
    the first file the walk happened to reach. A reference confined to one
    document is safe; the moment a second document mentions it the two come
    apart, and the row reads ``in zdo.316.txt:`` above a sentence from
    ``zdo.202.definitions.txt``.

    Found 2026-09-08, when Section 316 arrived and made Section 843 the
    layer's first two-document reference standing beside a standard. It is the
    failure this ledger exists to prevent, committed by the ledger: a citation
    that points at the wrong page reads as evidence.

    Asserted over the whole corpus rather than on the one row, because the
    property is cheap to check everywhere and the bug was invisible anywhere
    nobody happened to look.
    """
    store = ProvenanceStore()
    checked = 0
    for layer in layers.values():
        for row in dangling(layer, store):
            named = f"{row.layer}/{row.sources[0]}"
            text = store.text_path(named).read_text(encoding="utf-8")
            assert row.sample in text, (
                f"{row.layer} {row.ref}: the row is labelled {row.sources[0]} "
                f"and the line it prints is not in that document"
            )
            checked += 1
    assert checked > 500, f"only {checked} rows walked — the corpus went quiet"


def test_a_layer_owns_only_the_documents_in_its_own_directory(
    layers: dict[str, Layer]
) -> None:
    """The third and fourth places this fault was hiding.

    ``or/`` prefixes every document in the corpus, so a layer selecting its
    documents with ``startswith`` swallows the whole store when the layer is
    the state one. It was found in the reading ledger and the fetch queue on
    2026-09-04 and fixed in both; each left a comment calling the other its
    twin, and neither of them looked at this module or the redirect ledger.
    Here it was live: Oregon filed 591 rows about references it does not
    make, against an encoding of four OAR and ORS documents that could not
    possibly cite them -- 44 percent of the whole crossref queue, every row
    blaming the wrong jurisdiction. In the redirect ledger the same bug
    produced nothing, because a redirect only counts beside a number the
    layer uses and the state layer's citations reach none of those lines. It
    was fixed there anyway; a bug that is latent is not a bug that is absent.

    Asserted as ownership rather than as a count, so it holds when the corpus
    grows.
    """
    store = ProvenanceStore()
    for name, layer in layers.items():
        mine = {
            store.layer_of(p)
            for row in dangling(layer, store)
            for p in (f"{name}/{s}" for s in row.sources)
        }
        assert mine <= {name}, f"{name} reports rows from {sorted(mine - {name})}"

    # Counted among the rows nobody has ruled on: the fire code guide
    # (FOLLOWUPS 28) names sixteen OFC sections and each is ruled in the state
    # file. The leak this guards against filed 591 rows, none of them ruled.
    state = [row for row in dangling(layers["or"], store) if not row.ruling]
    assert len(state) < 10, (
        "the state layer holds a handful of documents and cites lines in them; "
        f"{len(state)} unruled rows is the whole corpus filed under Oregon"
    )


def test_the_reference_that_found_it(layers: dict[str, Layer]) -> None:
    """The specific row, kept beside the general property.

    Section 843 is mentioned in ZDO 202's definition of an accessory historic
    dwelling and in Section 316's use table, and 316 mentions it more. So the
    row names 316 and must print 316's line — the use-table row — not the
    definition, which is the one it used to print.
    """
    rows = {d.ref: d for d in dangling(layers["or/clackamas/_unincorporated"])}
    row = rows["843"]

    assert row.sources[0] == "316/316.04.txt"
    assert "subject to Section 843" in row.sample
    assert "1850 and 1945" not in row.sample


def test_a_cut_chapter_is_still_held_when_its_sections_are_not_numbered_under_it() -> None:
    """Gresham's 10.1700 holds 10.1711, 10.1733 ... -- not 10.1700.x.

    Cut into section files, the proof copy leaves the document list and no
    section number has 10.1700 as a prefix, so its 39 mentions reported as a
    chapter nobody had fetched (FOLLOWUPS 73, batch 5).
    """
    from flats.encode.crossrefs import opens

    layer = load_rules()["or/multnomah/gresham"]
    held = opens(layer)
    assert held("10.1700") and held("7.0400") and held("4.1500")
    assert "10.1700" not in {d.ref for d in dangling(layer)}
