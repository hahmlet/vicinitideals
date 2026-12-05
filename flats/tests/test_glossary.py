"""Read the whole chapter, and be able to say whether you did.

Capture is the easy half. The half that matters is knowing when capture
failed, and a definitions chapter offers two independent tells: it is
alphabetical, so entries that will not sort are ones we invented; and it is
mostly definitions, so a thousand lines yielding thirty of them is a shape
nobody has taught the matcher yet. Disorder catches the first. Density catches
the second. Neither catches everything, and together they stop a chapter we
skimmed from reading as a chapter we read.
"""

from __future__ import annotations

import pytest

from flats.encode.glossary import Chapter, Entry, chapters, render
from flats.encode.glossary import _entries as entries_in
from flats.rules.loader import load_rules

pytestmark = pytest.mark.unit


def read(text: str) -> list[Entry]:
    return entries_in(text, layer="zz/test", doc="zz/test/defs.txt")


# --- the shapes an entry is set in -------------------------------------


def test_the_four_typographies_are_all_entries() -> None:
    text = "\n".join(
        [
            "Abut. Contiguous to; adjoining with a common boundary line of some kind.",
            '"Corner lot" means a lot abutting on two intersecting streets other than an alley.',
            "Lot (Corner) – A lot at the junction of and abutting two or more intersecting streets.",
            "Frontage: That portion of a lot abutting a street other than an alley or a path.",
        ]
    )
    got = read(text)
    assert [e.term for e in got] == ["Abut", "Corner lot", "Lot (Corner)", "Frontage"]
    assert all(e.shape == "inline" for e in got)


def test_a_term_alone_above_its_body_is_an_entry() -> None:
    """Milwaukie's codifier sets every entry this way. A matcher that only
    knows the inline form reads the whole chapter as prose."""
    text = "\n".join(
        [
            "Corner lot",
            "A lot abutting on two intersecting streets other than an alley.",
        ]
    )
    got = read(text)
    assert [(e.term, e.shape) for e in got] == [("Corner lot", "stacked")]
    assert got[0].text.startswith("A lot abutting")


def test_an_ecode360_section_heading_names_its_term() -> None:
    """Gladstone since 2026-11 (FOLLOWUPS 218): each word is its own eCode360
    section, the heading names it in the code's filing order ("Lot, corner")
    and a "Statutory Reference:" line sits between it and the meaning. Read
    from the body alone the chapter fell out of alphabetical order."""
    text = "\n".join(
        [
            "§ 17.06.290. Lot line, front.",
            "",
            "Statutory Reference: ORS Ch. 197, Ch. 227",
            "",
            "“Front lot line” means a lot line separating a lot from a street other than an alley.",
        ]
    )
    got = read(text)
    assert [(e.term, e.shape, e.line) for e in got] == [("Lot line, front", "stacked", 1)]
    assert got[0].text.startswith("“Front lot line” means")


def test_an_ecode360_letter_heading_is_not_a_term() -> None:
    """Cornelius heads each letter "§ 18.195.060. F definitions." over its first
    stacked term; that heading is not a word being defined."""
    text = "\n".join(
        [
            "§ 18.195.060. F definitions.",
            "",
            '"Facing" or "surface"',
            "means the surface of the sign upon, against or through which the message is displayed.",
        ]
    )
    assert "F definitions" not in [e.term for e in read(text)]


# --- and the things set exactly like one that are not ------------------


def test_the_codifiers_apparatus_is_not_a_definition() -> None:
    """Gladstone prints "History  Ord. 1131 2, 1990; Repealed by Ord. 1323 1,
    2002." under every repealed section. Sixty perfectly formed entries about
    ordinances rather than about words -- and they wrecked the alphabetical
    check they were also invisible to."""
    text = "\n".join(
        [
            "History  Ord. 1131 2, 1990; Repealed by Ord. 1323 1, 2002. And more text here.",
            "Editor's note. The provisions of this chapter were renumbered in 2004 by staff.",
        ]
    )
    assert read(text) == []


def test_a_cross_reference_is_not_a_meaning() -> None:
    text = "Corner Lot. See Lot, types of, in Section 3.0100 of this development code."
    assert read(text) == []


def test_a_list_marker_is_not_a_term() -> None:
    """Gresham's chapter opens with "A  Overlay District Terms and
    Definitions. Section 3.0120". A, B, C and D are not words it defined."""
    text = "A  Overlay District Terms and Definitions. Section 3.0120 of the code."
    assert read(text) == []


def test_a_page_stamp_is_not_a_body() -> None:
    """A layout extraction pads a page stamp across the column, so
    "[3.0100-  2]" clears any length rule until the whitespace comes out."""
    text = "\n".join(["Approved Tree List", "[3.0100-                              2]"])
    assert read(text) == []


def test_the_next_term_is_not_this_terms_body() -> None:
    """Two headings in a row means this one's body is somewhere we did not
    look. Taking the next heading would file one term's meaning under
    another term's name, which is worse than missing it."""
    text = "\n".join(["Renewable Energy Related Terms", "Battery Charging Station"])
    assert read(text) == []


def test_a_bullet_forty_spaces_from_its_term_is_still_an_entry() -> None:
    """Portland sets a bullet at the left margin and the term most of a column
    later. A fixed-width prefix reads the whole chapter as prose -- 68 entries
    of it, including the corner-lot definition already encoded by hand."""
    text = "     " + "•" + " " * 40 + "Corner Lot. A lot that has frontage on more than one intersecting street."
    got = read(text)
    assert [e.term for e in got] == ["Corner Lot"]
    assert got[0].text.startswith("A lot that has frontage")


def test_a_hyphen_is_a_bullet_and_a_hyphenated_word_is_not() -> None:
    """Wood Village nests with the character every other code nests with a
    dot for, and it cost the corpus a chapter.

    Its glossary prints "TRUCK." at the margin and then "- LIGHT TRUCK.",
    "- MEDIUM TRUCK.", "- HEAVY TRUCK." beneath it -- a sub-list ordered by
    its parent, exactly like Portland's six setbacks. Read flat, the five
    hyphenated entries sit out of alphabet in the middle of the V's and put
    the chapter one over its disorder tolerance, so 185 correctly captured
    definitions reported as a chapter nobody had read.

    The space after the hyphen is what keeps this from swallowing the corpus.
    A hyphen touching its word is a compound term or a negative number, and
    fifteen other jurisdictions' chapters are unchanged by the rule -- same
    entry counts, same disorder counts, measured before and after.
    """
    text = "\n".join(
        [
            "Truck. A motor vehicle designed primarily for the movement of property.",
            "- Light Truck. Trucks with single rear axles and single rear wheels.",
        ]
    )
    got = read(text)
    assert [e.term for e in got] == ["Truck", "Light Truck"]
    assert [e.nested for e in got] == [False, True]

    compound = read("Multi-Dwelling Structure. A structure containing five or more dwelling units.")
    assert [(e.term, e.nested) for e in compound] == [("Multi-Dwelling Structure", False)]


def test_a_body_that_is_the_next_entry_is_not_this_terms_body() -> None:
    """The misfiling this module has to be incapable of. Portland wraps long
    terms across two lines, so the line under a heading is often the next
    entry -- taking it files one term's meaning under another term's name,
    which reads as captured and is worse than missing."""
    text = "\n".join(
        [
            "Primary Structure",
            "Accessory Use. A use or activity which is a subordinate part of a primary use.",
        ]
    )
    assert [e.term for e in read(text)] == ["Accessory Use"]


def test_a_term_that_is_only_the_first_word_of_itself_is_refused() -> None:
    text = "Pedestrian\nOriented Development. Development designed with an emphasis on walking."
    assert [e.term for e in read(text)] == ["Oriented Development"]


def test_a_pointer_is_not_a_term() -> None:
    """"See also Auto-Accommodating Development" is the tail of the entry
    above, set on its own line by the extraction."""
    text = "See also Auto-Accommodating Development. Development which accommodates cars first."
    assert read(text) == []


# --- knowing when the reading failed -----------------------------------


def chapter(terms: list[str], *, lines: int = 1000) -> Chapter:
    made = [
        Entry(layer="zz", doc="zz/d.txt", line=i + 1, term=t, text="x" * 50)
        for i, t in enumerate(terms)
    ]
    from flats.encode.glossary import _disorder

    return Chapter(
        layer="zz", doc="zz/d.txt", entries=tuple(made), disorder=tuple(_disorder(made)), lines=lines
    )


def test_one_stray_heading_does_not_condemn_the_entries_after_it() -> None:
    """Front matter sits above the entries, so the naive rule -- flag anything
    sorting under the highest key so far -- reports every real entry from A to
    F as broken. The measure is the *fewest* entries whose removal leaves the
    chapter in order, and here that is one."""
    got = chapter(["General provisions", "Abut", "Access", "Adjacent", "Alley", "Building"])
    assert [e.term for e in got.disorder] == ["General provisions"]
    assert got.orderly


def test_a_chapter_may_hold_more_than_one_alphabet() -> None:
    """Gresham restarts for overlay districts, renewable energy, trees and
    temporary uses -- four more alphabets under one chapter number. Measured
    as a single sequence each restart reads as a hundred broken entries, which
    measures our reading rather than theirs."""
    got = chapter(
        ["Abut", "Building", "Street", "Zone"]
        + ["Access", "Battery", "Charging", "Solar", "Wind"]
    )
    assert got.disorder == ()
    assert got.orderly


def test_the_publishers_footer_is_not_part_of_the_chapter() -> None:
    """oregon.public.law prints a newsletter sign-up, a bar referral and a
    mission statement under every rule it hosts. Each heading has a paragraph
    beneath it, which is exactly the shape of a stacked entry -- and three of
    them landed inside Division 46's definitions, put the chapter out of
    alphabetical order and made a fully-read glossary report as doubtful."""
    from flats.encode.glossary import _entries

    text = "\n".join(
        [
            "Definitions",
            "",
            "Quadplex",
            "means a structure with four attached dwelling units on one lot.",
            "",
            "Stay Connected",
            "",
            "Join thousands of people who receive monthly site updates.",
            "",
            "Trust but verify",
            "",
            "Our page mirrors the official rule text published elsewhere.",
        ]
    )

    got = _entries(text, layer="zz", doc="zz/d.txt")

    assert [e.term for e in got] == ["Quadplex"]


def test_a_chapter_of_noise_is_not_orderly() -> None:
    got = chapter(["Zebra", "Apple", "Yak", "Bee", "Xylophone", "Cat", "Walrus", "Dog"])
    assert len(got.disorder) > 2
    assert not got.orderly


def test_too_few_entries_for_the_size_of_the_chapter_is_thin() -> None:
    """The other direction, and the one disorder cannot see: a chapter set in
    a shape the matcher does not know yields a handful of perfectly ordered
    entries and looks like success."""
    assert chapter(["Abut", "Building"], lines=1300).thin
    assert not chapter([f"Term {i:03d}" for i in range(200)], lines=1300).thin
    # A short chapter is not thin. Some definitions sections are ten entries.
    assert not chapter(["Abut"], lines=40).thin


# --- over the corpus ---------------------------------------------------


@pytest.fixture(scope="module")
def corpus() -> list[Chapter]:
    return chapters()


def test_every_held_definitions_chapter_is_read(corpus: list[Chapter]) -> None:
    assert len(corpus) >= 11
    assert sum(len(c.entries) for c in corpus) > 2000
    assert all(c.entries for c in corpus)


def test_no_chapter_in_the_corpus_is_only_skimmed(corpus: list[Chapter]) -> None:
    """Every held chapter now reads whole, and the failure names the ones that
    stop doing so.

    Multnomah County was the last holdout and the reason this assertion used
    to run the other way: a narrow two-column PDF that wraps every body across
    three or four short lines, which the matcher measured by its first line
    and discarded as too short to be a definition. 1,300 lines yielded 20
    entries and reported thin -- correctly, because that was not a reading.
    Measuring the length of the *assembled* body instead recovered 185.

    This is an assertion about the corpus, not about the machinery. If a new
    jurisdiction arrives set in a shape nothing here knows, this is what says
    so, and the signal itself is pinned by the constructed chapters above."""
    doubtful = [
        f"{c.layer} ({len(c.entries)} entries, {len(c.disorder)} out of order, "
        f"{c.density:.1f}/100 lines)"
        for c in corpus
        if not c.read_whole
    ]
    assert doubtful == []


def test_a_chapter_that_is_only_skimmed_is_still_reported(corpus: list[Chapter]) -> None:
    """The corpus being clean must not be able to look like the check being
    off. A thin chapter dropped in among fifteen good ones is still named."""
    skimmed = chapter(["Abut", "Building"], lines=1300)

    assert not skimmed.read_whole
    text = render([*corpus, skimmed])
    assert "  THIN" in text
    assert f"chapters={len(corpus) + 1}" in text
    assert f"read_whole={len(corpus)}" in text


def test_an_encoded_definition_lands_on_a_captured_entry(corpus: list[Chapter]) -> None:
    """The cross-check between the two subsystems, and it is two-sided.

    Every corner-lot definition we encoded by hand cites a line; the glossary
    reads the same chapters mechanically. Where both looked at the same
    chapter they have to agree -- or, where they do not, the chapter is
    already on the list of chapters we did not really read. A disagreement
    nobody is told about is the only outcome ruled out.
    """
    agreed, disagreed = 0, []
    for layer_id, layer in load_rules().items():
        defn = layer.definitions.get("corner_lot")
        if defn is None:
            continue
        doc, _, ref = defn.quote.partition("#L")
        # 2026-09-29: Sherwood's quote is a comma list ("L488,L885-L886", the
        # corner-lot definition and then the street definition its drives
        # count comes from); the definition is the first span.
        line = int(ref.split(",")[0].split("-")[0])
        # 2026-11-30 (FOLLOWUPS 232): a document can hold two glossaries (King
        # City's definitions_at now holds 16.24.020 and 16.24.030), so the
        # chapter asked is the one of this document whose lines hold the quote,
        # not the last chapter read for the layer.
        held = [c for c in corpus if c.layer == layer_id and c.doc == doc]
        chapter_read = next(
            (c for c in held if any(abs(e.line - line) <= 2 for e in c.entries)),
            held[0] if held else None,
        )
        if chapter_read is None:
            continue
        if any(abs(e.line - line) <= 2 for e in chapter_read.entries):
            agreed += 1
        else:
            disagreed.append((layer_id, chapter_read.read_whole))
    assert agreed >= 5, "the cross-check ran against too little to mean anything"
    assert all(not read_whole for _, read_whole in disagreed), (
        f"a hand-encoded definition the glossary missed in a chapter it "
        f"reported as fully read: {disagreed}"
    )


def test_the_report_says_which_chapters_are_doubtful(corpus: list[Chapter]) -> None:
    text = render(corpus)
    assert "read_whole=" in text
    assert "/100 lines" in text


# --- a glossary set inside a chapter about something else --------------


def test_a_numbered_heading_still_opens_an_entry() -> None:
    """A codifier that numbers its definitions prints the section number, the
    term and a period, and puts the meaning on the line beneath. The stacked
    matcher wanted the line to open with a capital letter, so every entry in
    every numbered chapter read as prose."""
    got = read(
        "\n".join(
            [
                "17.04.808 Net density.",
                '"Net density" means the number of dwelling units divided by the',
                "net developable area, as measured in acres.",
            ]
        )
    )

    assert [e.term for e in got] == ["Net density"]
    assert got[0].shape == "stacked"


def test_a_body_that_quotes_its_own_heading_is_not_a_misfiling() -> None:
    """The guard against filing one term's meaning under another's fires on a
    body that is itself a well-formed entry. A numbered codifier writes every
    entry that way -- heading, then the term again in quotes -- so the guard
    was throwing away the chapters it was meant to protect."""
    got = read(
        "\n".join(
            [
                "17.04.810 Net developable area.",
                '"Net developable area" means the area of a parcel of land',
                "remaining after deducting floodplain, resource overlay and slope.",
            ]
        )
    )

    assert [e.term for e in got] == ["Net developable area"]


def test_an_index_heading_over_a_reading_body_is_one_entry() -> None:
    """Codes file corner lots under L so the alphabetical list works, then
    write the sentence the other way round. Same words, different order, one
    entry -- and the words are what the comparison is on."""
    got = read(
        "\n".join(
            [
                "17.04.665 Lot, corner.",
                '"Corner lot" means a lot abutting upon two or more streets at',
                "their intersection, and not otherwise.",
            ]
        )
    )

    assert [e.term for e in got] == ["Lot, corner"]


def test_a_body_that_is_a_different_term_is_still_a_misfiling() -> None:
    """The narrowing has to stay narrow. A heading whose next line is the next
    entry is the failure the guard exists for, and it is worse than a missed
    entry: it files one term's meaning under another term's name."""
    got = read(
        "\n".join(
            [
                "17.04.660 Lot.",
                "17.04.665 Lot coverage. The area of a lot covered by the footprint",
                "of all structures two hundred square feet or greater.",
            ]
        )
    )

    assert "Lot" not in [e.term for e in got]


def test_a_glossary_inside_another_chapter_is_read_where_it_was_declared() -> None:
    """Oregon City defines 300-odd terms in Chapter 17.04 of Title 17 and
    publishes no document called Definitions, so matching on a document's name
    found nothing and the city read as a code that defines no words."""
    oregon_city = next(
        c for c in chapters("or/clackamas/oregon-city")
    )
    terms = {e.key for e in oregon_city.entries}

    assert oregon_city.read_whole
    assert len(oregon_city.entries) > 250
    for expected in ("net density", "net developable area", "lot corner"):
        assert expected in terms, expected


def test_the_line_numbers_are_the_documents_own(  # noqa: D401
) -> None:
    """A span is read at an offset, and an entry whose quote pointed into the
    slice rather than into the file would send every reviewer to the wrong
    sentence."""
    oregon_city = chapters("or/clackamas/oregon-city")[0]
    net_density = next(e for e in oregon_city.entries if e.key == "net density")

    assert net_density.quote == "or/clackamas/oregon-city/17.zoning.txt#L2441"


def test_a_declared_span_has_to_be_a_line_range() -> None:
    from pydantic import ValidationError

    from flats.rules.model import CodeDocument

    with pytest.raises(ValidationError, match="expected a line range"):
        CodeDocument(id="17.zoning", url="https://example.invalid/1", definitions_at="17.04")
    with pytest.raises(ValidationError, match="not a range"):
        CodeDocument(id="17.zoning", url="https://example.invalid/1", definitions_at="L900-L800")


def test_three_more_jurisdictions_declared_one(corpus: list[Chapter]) -> None:
    """Oregon City, Wilsonville and Rivergrove all print their glossary inside
    a chapter named for something else. Between them they hold 660 defined
    terms that nothing in this system could see."""
    held = {c.layer for c in corpus}

    for layer in (
        "or/clackamas/oregon-city",
        "or/clackamas/wilsonville",
        "or/clackamas/rivergrove",
    ):
        assert layer in held


def test_a_body_is_captured_once_and_not_also_as_its_own_entry() -> None:
    """A body that quotes its heading back is a well-formed inline entry read
    on its own, so a line-by-line scan filed the same meaning twice under two
    line numbers -- 105 times over in Gladstone. The body belongs to the entry
    above it and the scan steps over it."""
    got = read(
        "\n".join(
            [
                "17.04.670 Lot coverage.",
                '"Lot coverage" means the area of a lot covered by the footprint of',
                "all structures two hundred square feet or greater.",
            ]
        )
    )

    assert [(e.term, e.line) for e in got] == [("Lot coverage", 1)]


# --- Durham's chapter, and what reading it taught ----------------------


def test_a_one_digit_section_still_numbers_an_entry() -> None:
    """Durham numbers chapter, section and entry -- "12.2.29" -- and the
    dotted form wanted a two-digit middle, so thirty-four of its forty-three
    definitions read as prose. The form wants all three numbers: a decimal
    opening a sentence is not a section."""
    got = read(
        "\n".join(
            [
                "12.2.35          “Structure” means a walled and roofed building including a gas or liquid storage",
                "tank that is principally above ground.",
                "",
                "3.5 Buildings shall be set back twenty feet from any street right of way.",
            ]
        )
    )

    assert [e.term for e in got] == ["Structure"]


def test_a_running_header_is_furniture_not_a_term() -> None:
    """Durham heads every page with the code's name and revision date. Read as
    an entry it is a term ("... Rev"), a full stop and a body; where the page
    broke inside a definition, the rest of that meaning went under its name."""
    got = read(
        "\n".join(
            [
                "12.2.34          “Start of Construction” means the date the building permit was issued, for",
                "a substantial improvement the actual start of construction",
                "",
                "                                                     135 | P a g e",
                "DURHAM DEVELOPMENT CODE Rev. 11.13.2025",
                "means the first alteration of any wall, ceiling, floor, or other structural part of a building.",
            ]
        )
    )

    assert "DURHAM DEVELOPMENT CODE Rev" not in [e.term for e in got]


def test_a_short_meaning_the_code_quotes_and_says_is_an_entry() -> None:
    """The floor on a body's length throws out headings and page stamps. A
    quoted term, the verb and a closing full stop are none of those: Durham's
    quadplex, duplex and triplex are each under forty characters, and they are
    the words that say which noun the pod is."""
    got = read(
        "\n".join(
            [
                "12.2.29          “Quadplex” means four attached dwelling units on a lot.",
                "",
                "Lot means a parcel or tract.",
            ]
        )
    )

    assert [(e.term, e.text) for e in got] == [
        ("Quadplex", "four attached dwelling units on a lot.")
    ]


def test_a_short_meaning_cut_off_by_a_heading_shaped_line_is_not_an_entry() -> None:
    """The waiver wants the full stop. King City's comprehensive plan wraps
    "the current King" over "City Comprehensive Plan.", which reads as the next
    stacked term; without the stop, three words of the meaning were filed as
    all of it."""
    got = read(
        "\n".join(
            [
                '"Comprehensive plan" means the current King',
                "City Comprehensive Plan.",
                '"Cutting" means falling or removal of a tree, or any procedure the natural',
                "result of which is to cause the death of a tree.",
            ]
        )
    )

    assert "Comprehensive plan" not in [e.term for e in got]
    assert "Cutting" in [e.term for e in got]


def test_a_sentence_in_flight_carries_over_a_heading_shaped_line() -> None:
    """Durham's middle housing is "Duplexes, Triplexes, Quadplexes, Cottage
    Clusters, and" over "Townhouses.", and "Townhouses." alone on a line is a
    stacked term's shape. A line that stops on "and" has not ended, and the
    line that ends it with a full stop is its end, not the next entry."""
    got = read(
        "\n".join(
            [
                "12.2.22          “Middle Housing” means Duplexes, Triplexes, Quadplexes, Cottage Clusters, and",
                "Townhouses.",
            ]
        )
    )

    assert [(e.term, e.text) for e in got] == [
        ("Middle Housing", "Duplexes, Triplexes, Quadplexes, Cottage Clusters, and Townhouses.")
    ]


def test_a_caption_in_flight_does_not_borrow_the_next_line() -> None:
    """Only the plain case carries over: the heading-shaped line has to end the
    sentence. Sherwood's "Figure 1. Areas Excluded from" over "Floor Area
    Calculation" is a figure caption, and carrying it on made it an entry."""
    got = read(
        "\n".join(
            [
                "Figure 1. Areas Excluded from",
                "Floor Area Calculation",
                "16.10.020",
                "280Supp. No. 21",
            ]
        )
    )

    assert "Figure 1" not in [e.term for e in got]


def test_durhams_chapter_is_read_whole_with_its_nouns(corpus: list[Chapter]) -> None:
    """Before the three changes above, nine entries, two out of order, read as
    skimmed; the quadplex was filed under the page header. After, with the
    12.2 span declared, thirty-four entries and none out of order."""
    durham = next(c for c in corpus if c.layer == "or/washington/durham")
    terms = {e.term: e.quote for e in durham.entries}

    assert durham.read_whole
    assert len(durham.entries) == 34
    assert terms["Quadplex"] == "or/washington/durham/ddc.12.definitions.txt#L116"
    assert terms["Middle Housing"] == "or/washington/durham/ddc.12.definitions.txt#L93"
    assert terms["Townhouse"] == "or/washington/durham/ddc.12.definitions.txt#L176"


def test_a_quoted_term_closed_by_a_dash_is_a_stacked_entry() -> None:
    """Tigard sets '"Rowhouse" -' alone on its line and the meaning beneath.
    The term is the quoted noun, without the dash."""
    got = read(
        "\n".join(
            [
                '"Rowhouse" -',
                "A type of attached housing that shares a common sidewall with one or more dwelling units.",
            ]
        )
    )

    assert [(e.term, e.shape, e.line) for e in got] == [("Rowhouse", "stacked", 1)]
    assert got[0].text.startswith("A type of attached housing")


def test_a_short_stacked_meaning_read_to_its_stop_is_an_entry() -> None:
    """Gladstone 17.27.090(25) on eCode360: the quoted term alone on its line
    and "means the same as “bank-full stage.”" beneath, 37 characters. Under
    the floor, but quoted, opened by the verb and closed by a stop, so it is a
    finished meaning. Without the stop it is a fragment and stays out."""
    got = read("\n".join(["“Top of bank”", "means the same as “bank-full stage.”"]))

    assert [(e.term, e.shape, e.line) for e in got] == [("Top of bank", "stacked", 1)]

    cut = read("\n".join(["“Top of bank”", "means the same as the"]))
    assert cut == []

    bare = read("\n".join(["Top of bank", "means the same as bankfull."]))
    assert bare == []


def test_tigards_chapter_is_read_whole_with_its_nouns(corpus: list[Chapter]) -> None:
    """Before the dash was taught (2026-10-01), thirty-two entries out of 1,812
    lines, seven out of order: skimmed and thin. After, 228 and none out of
    order. "Front lot line" stayed out until 2026-11-30: its body opens "In
    the case of", the preposition guard's shape; a marked term is now read
    whatever its body opens with, except "See" (FOLLOWUPS 232)."""
    tigard = next(c for c in corpus if c.layer == "or/washington/tigard")
    terms = {e.term: e.quote for e in tigard.entries}

    assert tigard.read_whole
    # 229 since 2026-11-29: "Building height" (18.30.020#L112) is read now
    # that a spaced dash after the term opens a body (FOLLOWUPS 232).
    # 235 since 2026-11-30: a marked term whose body opens with "For", "In"
    # or "All" is read (FOLLOWUPS 232, blindspots-3): Lot width (#L542),
    # Front lot line, Business, Column, Marijuana and Square footage.
    assert len(tigard.entries) == 235
    assert terms["Lot width"] == "or/washington/tigard/18.30/18.30.020.txt#L542"
    assert terms["Rowhouse"] == "or/washington/tigard/18.30/18.30.020.txt#L261"
    assert terms["Quad"] == "or/washington/tigard/18.30/18.30.020.txt#L257"
    assert terms["Corner lot"] == "or/washington/tigard/18.30/18.30.020.txt#L485"
    assert terms["Driveway"] == "or/washington/tigard/18.30/18.30.020.txt#L204"


def test_a_sentence_running_on_below_is_not_a_term_and_its_body() -> None:
    """Readable text keeps one page to a line, so a sentence broken at a page
    sits over its own lowercase continuation; and one sentence to a line sets
    a list's lead-in alone (Tualatin 31.060, 2026-10-23)."""
    text = "\n".join(
        [
            "Examples of neighborhood",
            "activity centers include existing or planned parks and schools.",
            "Deductions include:",
            "(1) The following sensitive land areas within the floodplain.",
        ]
    )
    assert read(text) == []


def test_a_lowercase_body_that_opens_with_its_verb_is_still_an_entry() -> None:
    text = "\n".join(
        [
            "Abutting",
            "means sharing a common boundary or property line with another lot.",
            '"Public infrastructure" -',
            "structures in the public right-of-way that are in public ownership.",
            "Structure, for insurance purposes, means:",
            "A. A building with two or more outside rigid walls and a fully secured roof.",
        ]
    )
    assert [e.term for e in read(text)] == [
        "Abutting",
        "Public infrastructure",
        "Structure, for insurance purposes, means",
    ]


def test_a_bulleted_sub_term_alone_on_its_line_is_an_entry() -> None:
    """Gresham 3.0100 files sub-terms under a bullet ("• Corner Lot. A lot
    that has frontage on two or more streets."), and readable text gives each
    sentence its own line. Read only inline, 136 entries -- Corner Lot, Rear
    Lot Line, Front Yard -- went unread when the chapter was cut (FOLLOWUPS
    73, batch 5)."""
    text = "\n".join(
        [
            "Lot. A generic term that describes any unit of land.",
            "•                                            Corner Lot.",
            "A lot that has frontage on two or more streets.",
            "•                                            Double Frontage Lot.",
            "A lot with street frontage along two opposite boundaries.",
        ]
    )
    found = read(text)
    assert [e.term for e in found] == ["Lot", "Corner Lot", "Double Frontage Lot"]
    assert found[1].text == "A lot that has frontage on two or more streets."
    assert found[1].nested


def test_a_bulleted_sentence_alone_on_its_line_is_not_an_entry() -> None:
    """The bullet form wants a full stop and a capital on every word but the
    small ones; a bulleted list item or sentence is prose (Portland 33.910
    prints "• Changes in the topography of the site." in a list)."""
    text = "\n".join(
        [
            "•                                            Changes in the topography of the site.",
            "Grading that moves more than fifty cubic yards of earth on a site.",
            "•                                            Townhouses",
            "A building of attached units, each on its own lot under the code.",
        ]
    )
    assert read(text) == []


def test_a_chapter_cut_into_sections_is_read_as_one_chapter(corpus: list[Chapter]) -> None:
    """A definitions chapter held in section files is one chapter, its order
    and density asked of the whole: asked of each section, one stray entry in
    Fairview's eighteen-entry 19.13.130 read as a skimmed chapter."""
    from flats.encode.definitions import DOCS
    from flats.provenance.sections import splits
    from flats.provenance.store import ProvenanceStore

    cut = splits(ProvenanceStore(DOCS))
    held = [c for c in corpus if c.doc in cut]
    assert held, "no cut definitions chapter in the corpus to hold this to"
    for c in held:
        assert sum(1 for other in corpus if other.doc == c.doc) == 1, c.doc
    # and one is read across its sections, each entry quoted where it stands
    # (Fairview 19.13); a chapter declared at a span is read in its proof copy
    assert any(len({e.doc for e in c.entries}) > 1 for c in held)


def test_a_numbered_heading_with_a_long_qualifier_is_an_entry() -> None:
    """FOLLOWUPS 222: Washington County's 106-211 and 106-143 qualify their
    terms in parentheses past ENTRY's seven words, and 106-143's qualifier
    wraps onto the next line. Both went unread."""
    text = "\n".join(
        [
            "106-143 Multi-Dwelling Structure (or multi-dwelling attached units, not on individual",
            "lots). Five or more attached primary dwelling units that share a common",
            "floor/ceiling with one or more units.",
            "106-211 Townhouses (or attached dwelling units on separate lots). Dwelling units",
            "that are part of a row of two or more attached primary dwelling units.",
        ]
    )
    got = read(text)
    assert [(e.term, e.line) for e in got] == [
        ("Multi-Dwelling Structure (or multi-dwelling attached units, not on individual lots)", 1),
        ("Townhouses (or attached dwelling units on separate lots)", 4),
    ]
    assert got[0].text.startswith("Five or more attached") and got[0].text.endswith("units.")
    # Never without a section number: a parenthesis in prose opens nothing.
    assert read("Townhouses (or attached dwelling units on separate lots). Dwelling units "
                "that are part of a row of two or more attached units.") == []
