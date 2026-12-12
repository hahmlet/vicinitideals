"""Does the citation name the section the quoted text is actually in.

The failure this catches is invisible to every other check: the quote resolves,
the text states the number, and the citation names a section the reader will
open to find nothing. Wilsonville's RN zone cited section 4.127 against lines
that are section 4.113 — the citywide setbacks, which apply only "unless
otherwise provided for by a legislative master plan". Right number, wrong
authority.
"""

from __future__ import annotations

import pytest

from flats.encode.attribution import Attribution, claimed_section, section_at

DOC = [
    "§ 4.113 WILSONVILLE CODE",
    "CD4:74Supp. No. 5",
    "(.02) Building Setbacks. The following provisions apply unless otherwise",
    "provided for by the Code or a legislative master plan.",
    "A. For lots over 10,000 square feet:",
    "1. Minimum front yard setback: 20 feet.",
]


@pytest.mark.parametrize(
    "cite, section",
    [
        ("Wilsonville Development Code 4.127 (RN Zone), Table 2", "4.127"),
        ("MMC 19.302 High Density Residential, Table 19.302.4", "19.302"),
        ("Portland City Code 33.110.220", "33.110.220"),
        ("Gresham Development Code, Table 4.0120", "4.0120"),
        # A statute numbers itself the same way a code section does.
        ("ORS 92.031", "92.031"),
        ("", ""),
    ],
)
def test_the_section_a_citation_claims_is_read_off_its_words(cite, section):
    assert claimed_section(cite) == section


def test_the_section_text_is_in_is_read_off_the_running_header():
    """A codifier prints the section on every page.

    That makes the page furniture the most reliable marker in the document: it
    is machine-placed, repeated, and survives a heading being flattened into a
    table cell by extraction.
    """
    assert section_at(DOC, 6) == "4.113"


def test_a_document_with_no_marker_above_the_quote_says_nothing():
    assert section_at(["Minimum front yard setback: 20 feet."], 1) == ""


def test_a_citation_to_a_table_inside_the_section_it_names_agrees():
    """"19.302" against text headed "19.302.4" is the same place, said shorter."""
    item = Attribution("x", "R-HD", "setback_front_ft", "d#L1", "19.302", "19.302.4")

    assert item.agrees


def test_a_citation_to_another_section_disagrees():
    item = Attribution("x", "RN", "setback_front_ft", "d#L1", "4.127", "4.113")

    assert not item.agrees


def test_nothing_is_claimed_when_nothing_can_be_read():
    """Silence is not a finding. A state statute cites no section number at all."""
    assert Attribution("x", "z", "f", "d#L1", "", "4.113").agrees
    assert Attribution("x", "z", "f", "d#L1", "4.113", "").agrees


def test_the_corpus_is_measured_not_asserted():
    """A gate here would fail the build on encoding debt nobody has worked yet.

    What this holds is that the check runs over the real corpus and produces
    findings in the shape the review UI consumes — not that the corpus is clean.
    """
    from flats.encode.attribution import check
    from flats.provenance.store import ProvenanceStore
    from flats.rules.loader import load_rules

    layers = load_rules(strict=False)
    store = ProvenanceStore()

    found = check(layers["or/clackamas/wilsonville"], store)

    assert found, "a fully encoded jurisdiction has values to check"
    assert all(item.quote for item in found)
    # Wilsonville used to be the example of a layer that disagreed: OTR and RN
    # cited only their own zone chapter and quoted the citywide setback
    # section. Both cites name 4.113 now, so the layer is the regression guard
    # for that fix rather than the proof the check can see a miss.
    assert all(item.agrees for item in found), (
        "OTR and RN cite 4.113(.02) alongside their own chapter — a setback "
        "quoted from the citywide section is cited to it"
    )

    # The check is not blind. There is nothing left in the corpus that
    # disagrees, so the guard against a check that has stopped seeing anything
    # has to be a planted miss rather than a real one: every layer's values,
    # re-read against a document they are definitely not in.
    planted = [
        Attribution(item.layer, item.zone, item.field, item.quote, "99.999", item.found)
        for layer in layers.values()
        for item in check(layer, store)
        if item.found
    ]
    assert planted, "no value anywhere resolves to a section — the check went blind"
    assert not any(item.agrees for item in planted)


def test_a_row_of_a_table_is_not_a_heading():
    """What follows the number is what tells the two apart.

    The pattern used to accept a bare space after the section number, which
    matches every table row that opens with a figure. Gresham lost 57 values
    to it in one document: a density row reading "14.52 units per acre" became
    section 14.52, and a row of "9.0100" cross-references became the heading
    for everything printed below it. Both are two lines of a table, and both
    sat above real quotes.
    """
    table = [
        "  Table 4.0130: Development Requirements for Residential Land Use Districts",
        "        All other uses            8.71 units per        6.22 units per",
        "                                  14.52 units per       18.15 units per",
        "        See also                  9.0100                9.0100",
        "        Duplex, Triplex,          35 ft.                40 ft.",
    ]
    assert section_at(table, 5) == ""

    # A real heading still reads, whether it is a running header, a numbered
    # heading, or a bare section number on its own line.
    assert section_at(["§ 4.113 WILSONVILLE CODE", "text"], 2) == "4.113"
    assert section_at(["39.4862  DIMENSIONAL REQUIREMENTS", "text"], 2) == "39.4862"
    assert section_at(["17.16.070", "text"], 2) == "17.16.070"


def test_a_fraction_in_a_table_cell_is_not_a_heading():
    """West Linn prints each table cell on its own line, so the FAR cell
    "0.45" sat at the margin with nothing after it and read as section 0.45
    for every row below it: nine values reported as citing the wrong section.
    No codifier numbers a section zero-point-anything.
    """
    west_linn = [
        "11.070 DIMENSIONAL REQUIREMENTS, USES PERMITTED OUTRIGHT",
        "Maximum floor area ratio",
        "0.45",
        "Duplex, triplex, and quadplex",
        "0.60",
    ]
    assert section_at(west_linn, 4) == "11.070"
    assert section_at(west_linn, 5) == "11.070"
    # A chapter numbered with a leading zero is still a heading.
    assert section_at(["09.070 DIMENSIONAL REQUIREMENTS", "text"], 2) == "09.070"


def test_a_period_tells_a_spelled_out_heading_from_a_cross_reference_cell():
    """Milwaukie's use tables print a Standards column whose cells read
    "Section 19.905 Conditional Uses" and start at the margin, so the indent
    guard cannot see them; four use gates read as sections 19.508, 19.700,
    19.905 and 19.507 through them. A heading written out in words ends its
    number with a period and a cross-reference does not. The section-sign
    form is the other way round: Milwaukie and Gresham write their real
    headings "§ 19.307.1. Uses Permitted Outright." and "§ 4.1220. Uses",
    period included, and the marker could not see them at all.
    """
    from flats.encode.attribution import section_at

    milwaukie = [
        "§ 19.307.1. Uses Permitted Outright.",
        "Marijuana retailer",
        "Section 19.905 Conditional Uses",
        "P",
    ]
    assert section_at(milwaukie, 4) == "19.307.1"
    assert section_at(["Section 19.905 Conditional Uses", "P"], 2) == ""
    assert section_at(["§ 4.1220. Uses", "text"], 2) == "4.1220"
    assert section_at(["Section 4.136. PF—Public Facility Zone.", "text"], 2) == "4.136"


def test_page_furniture_that_lags_a_heading_loses_to_it():
    """Municode's running header on the page after "Section 4.136." still
    reads "§ 4.135.5 WILSONVILLE CODE", so the last conditional use of the PF
    zone, printed just under that header, read as 4.135.5. A heading cannot
    lag; furniture can. When the nearest marker is furniture and a spelled-out
    heading above it opens a later section, the heading wins. An earlier
    heading is the one the furniture already names, and the furniture still
    wins -- a page can start in a section that began pages back.
    """
    from flats.encode.attribution import section_at

    page = [
        "Section 4.136. PF—Public Facility Zone.",
        "G. Private or Parochial School, College or University .",
        "§ 4.135.5 WILSONVILLE CODE",
        "CD4:244",
        "H. Military bases or offices, including armories.",
    ]
    assert section_at(page, 5) == "4.136"
    assert section_at(page, 2) == "4.136"
    earlier = [
        "Section 4.135. Title.",
        "text",
        "§ 4.136 WILSONVILLE CODE",
        "CD4:250",
        "more text",
    ]
    assert section_at(earlier, 5) == "4.136"


def test_a_spelled_out_heading_beats_the_page_running_header():
    """Wilsonville writes every heading as "Section 4.124. Title", and the
    pattern could not see that form at all. So the nearest marker above a
    quote was whatever page furniture it sat under, and 4.124's own permitted-
    use list — the line directly below its heading — read as section 4.123.
    Eight values misattributed for the shape of the heading above them.

    A cross-reference is written the same way and is not a heading. What tells
    them apart is what follows: a title, or a subsection in parentheses.
    """
    from flats.encode.attribution import section_at

    page = [
        " § 4.123PLANNING AND LAND DEVELOPMENT",
        "CD4:119",
        "Section 4.124. Standards Applying to all Planned Development Residential Zones.",
        "(.01) Permitted Uses:",
        "C. Duplexes, triplexes, quadplexes, townhouses.",
    ]
    assert section_at(page, 4) == "4.124"
    assert section_at(page, 5) == "4.124"
    assert section_at(page, 2) == "4.123"

    reference = ["Waivers in compliance with Section 4.127(.09)(B)(2)(d);", "text"]
    assert section_at(reference, 2) == ""


def test_a_cross_reference_inside_a_table_cell_is_not_a_heading():
    """Gresham's RTC parking row prints "Section 9.0851" fifty-six columns in.

    Read as a heading, it re-attributed every table note below it — ten CMF
    townhouse standards cited to 4.0430 and reported as sitting in the
    off-street parking chapter. A heading starts at the margin; a cell starts
    wherever its column does, and that is the only thing separating them here.
    """
    lines = [
        "4.0430                              DEVELOPMENT STANDARDS",
        "   L.     Maximum Off-        2 spaces/unit for residential;",
        "                              all other uses see",
        "                                                        Section 9.0851",
        "Table 4.0430 Notes",
        "1. Minimum setbacks for Townhouses:",
    ]

    assert section_at(lines, 6) == "4.0430"


def test_a_quote_is_attributed_to_every_section_it_reads():
    """A multi-span quote sits in several sections and owes all of them.

    Wilsonville's quadplex permission reads the zone's use list and the
    definition of "Middle Housing" in 4.001 together. Checking only the first
    span would let a citation naming one section carry text from two.
    """
    both = Attribution("x", "R", "quadplex_allowed", "d#L1,L900", "4.122 4.001", "4.001 4.122")
    half = Attribution("x", "R", "quadplex_allowed", "d#L1,L900", "4.122", "4.001 4.122")

    assert both.agrees
    assert not half.agrees


def test_a_heading_split_after_its_title_number_still_reads():
    """Portland's 33.418 prints "33. 418.030 Applying the ...": the PDF reader
    put a space after the title number. Without this form every value quoted
    from 33.418.030 read as 33.418.010, the purpose statement above it.
    """
    doc = [
        "33.418.010 Purpose",
        "Under some circumstances, more than two dwelling units are allowed.",
        "33. 418.030 Applying the Constrained Sites Overlay Zone",
        "The Constrained Sites overlay zone is applied to lots in the R20 zone",
    ]
    assert section_at(doc, 4) == "33.418.030"

    # Oregon City's split table-of-contents lines carry no title and stay
    # what they were: not headings.
    toc = ["Sections:", "17. 32.010", "text"]
    assert section_at(toc, 3) == ""


def test_a_table_name_is_not_a_heading():
    """Hillsboro names its tables after their section and the PDF wraps the
    title: "Table 12.22.220-1." lands at the margin as "12.22.220-1." and read
    as a heading for every row below it -- 27 values reported as sitting in a
    section their own table title contradicts. A heading's number is followed
    by its title; a table's is followed by "-1". "Figure 12.61.400-A." is the
    same with a letter.
    """
    from flats.encode.attribution import section_at

    page = ["12.22.250  Development Standards.", "Table 12.22.250-1:", "12.22.220-1.", "Maximum Density 21.25 du/na"]
    assert section_at(page, 4) == "12.22.250"
    figure = ["12.23.360  Development Standards.", "locations shown on Figure", "12.61.400-A. Higher densities", "Lot width"]
    assert section_at(figure, 4) == "12.23.360"
    assert section_at(["4.113 - Title", "text"], 2) == "4.113"


def test_a_number_led_in_by_see_is_a_cross_reference():
    """Beaverton's tables wrap "See 20.10.16" across two lines, so the number
    stands alone at the margin. Read as a heading it put 75 rows of Table
    20.10.15 in 20.10.16, 60.05.15 or 60.35.10. A heading follows the end of
    a sentence or a blank line, never "See"; page furniture interrupts a
    sentence anywhere, so it has its title beside it and is not affected.
    Hillsboro writes a cross-reference the long way, "definition of
    half-story in" / "Section 12.01.500. Maximum height for cottage", and the
    same lead-in tells it apart from a heading.
    """
    from flats.encode.attribution import section_at

    table = [
        "20.10.15 Commercial Site Development Standards",
        "B. Maximum Floor Area Ratio10 3.0 See",
        "20.10.16",
        "See",
        "20.10.16",
        "F.1. Building Height - Maximum 40 None None None Feet",
    ]
    assert section_at(table, 6) == "20.10.15"
    furniture = ["12.80.030 Title.", "standards for public systems; and", " 12.80.040APPLICATIONS", "text"]
    assert section_at(furniture, 4) == "12.80.040"
    spelled = ["12.21.150  Development Standards.", "see also definition of half-story in", "Section 12.01.500. Maximum height for cottage", "Lot coverage"]
    assert section_at(spelled, 4) == "12.21.150"


def test_a_spelled_out_heading_from_another_chapter_does_not_overrule_the_page():
    """The lag rule lets a later spelled-out heading beat the running header,
    because Municode's furniture can name the previous section. A heading of
    another chapter printed in this one is a cross-reference in a use table:
    "Section 12.40.110. Minor assembly facilities subject to" sits in
    Hillsboro's 12.24, and 20 values below it read as sitting in 12.40.110.
    """
    from flats.encode.attribution import section_at

    page = ["Section 12.40.110. Minor assembly facilities subject to", "P", "12.24.760  Development Standards.", "Table 12.24.760-1:"]
    assert section_at(page, 4) == "12.24.760"


def test_a_table_cited_by_number_is_the_section_it_is_printed_in():
    """Tigard numbers tables by chapter: "Table 18.280.1" is printed inside
    18.280.040, and 54 rowhouse values citing it were reported as sitting in
    a section their citation never named. The table's title is found in the
    document and read as the section it sits in; a table the document does
    not print stays the number it was, so it still disagrees.
    """
    from flats.encode.attribution import resolved_sections

    lines = ["18.280.040 Development Standards", "Table 18.280.1 Development Standards for Rowhouses", "Maximum Height 35"]
    assert resolved_sections("Tigard CDC Table 18.280.1, rowhouse maximum height", lines, 3) == ("18.280.040", "18.280.1")
    assert resolved_sections("Tigard CDC Table 18.999.1", lines, 3) == ("18.999.1",)
    assert resolved_sections("Tigard CDC 18.280.1", lines, 3) == ("18.280.1",)
    hillsboro = ["12.22.250  Development Standards.", "Table 12.22.250-1:", "Maximum Density"]
    assert resolved_sections("Hillsboro CDC Table 12.22.250-1, Maximum Density", hillsboro, 3) == ("12.22.250",)


def test_a_cited_section_with_none_read_is_counted_as_not_checked():
    """A value whose page shows no heading agrees by default -- there is
    nothing to disagree with -- so the check looked complete over 1,533 values
    it never compared (2026-10-22). They are counted, not hidden."""
    unread = Attribution(layer="x", zone="Z", field="f", quote="d#L1", claimed="4.113", found="")
    assert unread.agrees and unread.unread
    assert not Attribution(layer="x", zone="Z", field="f", quote="d#L1", claimed="", found="").unread
    assert not Attribution(layer="x", zone="Z", field="f", quote="d#L1", claimed="4.113", found="4.113").unread


class _Doc:
    def __init__(self, text: str) -> None:
        self.text = text


class _Store:
    """Just enough of a store for ``_via_sections``: one document, no cuts."""

    def __init__(self, docs: dict[str, str]) -> None:
        self.docs = docs

    def load(self, path: str) -> _Doc:
        return _Doc(self.docs[path])

    def section_of(self, path: str, cut: frozenset[str] | None = None) -> str | None:
        return None


class _Value:
    def __init__(self, via: str | None) -> None:
        self.prov = type("P", (), {"via": via})()


def test_a_quote_in_an_unsectioned_document_is_checked_through_its_via():
    """Gladstone's right-of-way widths are printed in TSP Table 16, which
    numbers no sections; GMC 17.50.040(1)(a) is the sentence that sends the
    reader there. The section the via sits in is the authority the citation
    names, so the claim is compared there instead of counted unread forever
    (2026-12-03). A via section the citation does not claim proves nothing
    about the quote -- not a disagreement, still unread."""
    from flats.encode.attribution import _via_sections

    code = "§ 17.50.040. Street and road standards.\n\n(1)\n\n(a)\n\nwidths per Table 16."
    store = _Store({"gmc.txt": code})
    value = _Value("gmc.txt#L7")
    assert _via_sections(value, store, {}, frozenset(), "17.50.040") == ["17.50.040"]
    assert _via_sections(value, store, {}, frozenset(), "17.84.50") == []
    assert _via_sections(_Value(None), store, {}, frozenset(), "17.50.040") == []
