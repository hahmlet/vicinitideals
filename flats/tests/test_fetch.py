"""Getting the code text in, and what happens when it changes.

The property under test is that the same page fetched twice produces the same
bytes, and that when it genuinely does not, somebody is told rather than the
hash being quietly repaired underneath a signature.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import pytest

from flats.encode.verify import VerificationLog, sign
from flats.provenance.fetch import (
    HEADER_LINES,
    PRINT_DATE_MARK,
    citing,
    fetch_text,
    html_to_text,
    implausible,
    main,
    municode_json_to_text,
    slice_between,
)
from flats.provenance.store import ProvenanceError, ProvenanceStore
from flats.rules.loader import load_rules

pytestmark = pytest.mark.unit

PORTLAND = "or/multnomah/portland"
DOC = "or/multnomah/portland/33.110.txt"
URL = "https://www.portland.gov/code/33/100s/110"

#: Long enough to read like an actual chapter. That matters now: a document
#: this thin used to be storable, and the whole point of the plausibility guard
#: is that a page of site furniture can no longer stand behind a citation.
PAGE = """<!doctype html>
<html><head><title>Chapter 33.110</title><style>.x{color:red}</style></head>
<body>
<nav>Skip to main content</nav>
<h1>33.110 Single-Dwelling Zones</h1>
<p>33.110.220 Development Standards</p>
<ul><li>Front setback: 10&nbsp;feet.</li><li>Side setback: 5 feet.</li></ul>
<p>33.110.230 Other</p>
<p>33.110.240 Maximum building coverage is 45 percent of the site area.</p>
<p>33.110.245 Maximum height is 30 feet in the R5 zone.</p>
<p>33.110.250 Minimum lot area is 3,000 square feet per dwelling.</p>
<p>33.110.255 Minimum lot width is 25 feet and minimum depth is 60 feet.</p>
<p>33.110.260 Minimum street frontage is 25 feet.</p>
<p>33.110.265 Additional floor area may be allowed for 4 units.</p>
<p>33.110.270 Garage entrances are set back 18 feet from the property line.</p>
<p>33.110.275 Minimum outdoor area is 250 square feet per unit.</p>
<p>33.110.280 Maximum floor area ratio is 0.5 in the R7 zone.</p>
<p>33.110.285 Parking is 1 space per dwelling, or 2 spaces on lots over
5,000 square feet.</p>
<p>33.110.290 Buildings may not exceed 2 stories within 12 feet of a
side lot line abutting an alley.</p>
<p>33.110.295 A minimum of 20 percent of the site is landscaped.</p>
<script>analytics()</script>
<footer>Portland.gov</footer>
</body></html>
"""

CITE = (
    "cite_default:\n"
    '  cite: "PCC 33.110.220"\n'
    f'  url: "{URL}"\n'
    "  retrieved: 2026-08-12\n"
    f'  quote: "{DOC}#L2"\n'
)


def page(_url: str) -> str:
    return PAGE


@pytest.fixture()
def bench(tmp_path: Path) -> dict:
    root = tmp_path / "jurisdictions"
    rules = root / f"{PORTLAND}.yaml"
    rules.parent.mkdir(parents=True, exist_ok=True)
    rules.write_text(
        "label: Portland\n" + CITE + "zones:\n  R5:\n    setback_front_ft: 10\n",
        encoding="utf-8",
    )
    return {"root": root, "docs": tmp_path / "docs", "log": tmp_path / "verifications.jsonl"}


def run(bench: dict, *argv: str, get=page) -> int:
    return main(
        [
            DOC,
            URL,
            "--docs",
            str(bench["docs"]),
            "--rules",
            str(bench["root"]),
            "--log",
            str(bench["log"]),
            *argv,
        ],
        get=get,
    )


# --- extraction -------------------------------------------------------


def test_the_prose_survives_and_the_furniture_does_not() -> None:
    text = html_to_text(PAGE)

    assert "33.110.220 Development Standards" in text
    assert "Front setback: 10 feet." in text
    assert "analytics()" not in text, "script contents are not prose"
    assert "color:red" not in text


def test_entities_come_out_as_characters() -> None:
    assert "10 feet" in html_to_text("<p>10&nbsp;feet</p>")


def test_the_same_page_extracts_to_the_same_bytes() -> None:
    # The property everything downstream rests on. If this is not true, every
    # value on the page flips to stale on a re-fetch for no reason.
    assert html_to_text(PAGE) == html_to_text(PAGE)


def test_blocks_land_on_their_own_lines() -> None:
    lines = html_to_text("<li>a</li><li>b</li>").splitlines()

    assert [line for line in lines if line] == ["a", "b"]


def test_runs_of_whitespace_collapse() -> None:
    assert html_to_text("<p>a     b\n\n\tc</p>").strip() == "a b c"


def test_line_numbers_follow_the_text_not_the_markup() -> None:
    # A quote is `path#L42`, so what counts as line 42 has to be a property of
    # the ordinance, not of how the codifier happened to wrap its HTML. One
    # block is one line, however the source is formatted.
    tight = html_to_text("<p>Front setback: 10 feet.</p><p>Side setback: 5 feet.</p>")
    reflowed = html_to_text("<p>Front setback:\n   10 feet.</p>\n\n<p>Side\nsetback: 5 feet.</p>")

    assert tight == reflowed
    assert [line for line in tight.splitlines() if line] == [
        "Front setback: 10 feet.",
        "Side setback: 5 feet.",
    ]


def test_plain_text_sources_pass_through() -> None:
    assert fetch_text("https://example.gov/x.txt", get=lambda _u: "10 feet\n") == "10 feet\n"


# --- slicing ----------------------------------------------------------


def test_a_slice_keeps_only_the_section_that_was_read() -> None:
    text = slice_between(html_to_text(PAGE), "33.110.220", "33.110.230")

    assert text.startswith("33.110.220")
    assert "Side setback" in text
    assert "33.110.230" not in text


def test_a_missing_marker_is_loud() -> None:
    # Silently storing the whole page instead would put every quote's line
    # numbers somewhere else entirely.
    with pytest.raises(ProvenanceError, match="start marker"):
        slice_between(html_to_text(PAGE), "33.999.000")


def test_a_missing_end_marker_is_loud() -> None:
    with pytest.raises(ProvenanceError, match="end marker"):
        slice_between(html_to_text(PAGE), "33.110.220", "33.999.000")


# --- storing ----------------------------------------------------------


def test_fetching_stores_the_document(bench: dict, capsys) -> None:
    assert run(bench) == 0

    doc = ProvenanceStore(bench["docs"]).load(DOC)
    assert doc.url == URL
    assert "Front setback: 10 feet." in doc.text
    assert "stored" in capsys.readouterr().out


def test_fetching_twice_reports_no_change(bench: dict, capsys) -> None:
    run(bench)
    capsys.readouterr()

    assert run(bench) == 0
    assert "unchanged" in capsys.readouterr().out


def test_a_changed_source_is_refused_by_default(bench: dict, capsys) -> None:
    run(bench)
    capsys.readouterr()
    amended = PAGE.replace("10&nbsp;feet", "20 feet")

    assert run(bench, get=lambda _u: amended) == 1

    err = capsys.readouterr().err
    assert "CHANGED" in err
    assert ProvenanceStore(bench["docs"]).load(DOC).text.count("10 feet") == 1, "nothing overwritten"


def test_refreshing_withdraws_the_reviews_that_relied_on_the_old_words(
    bench: dict, capsys
) -> None:
    # The point of the whole command. A re-fetch repairs the stored hash, so
    # without this a signature would go on standing over a sentence that has
    # since been amended.
    run(bench)
    value = load_rules(bench["root"])[PORTLAND].zones["R5"].values["setback_front_ft"]
    log = VerificationLog()
    log.append(
        sign(PORTLAND, "R5", "setback_front_ft", value, reviewer="sjk", reviewed=date(2026, 8, 14)),
        bench["log"],
    )
    capsys.readouterr()

    assert run(bench, "--refresh", get=lambda _u: PAGE.replace("10&nbsp;feet", "20 feet")) == 0

    out = capsys.readouterr().out
    assert "refreshed" in out
    assert "withdrew" in out
    reloaded = VerificationLog.load(bench["log"])
    assert reloaded.active() == {}, "the review no longer applies"
    assert len(reloaded) == 2, "and the record that it happened survives"


def test_refreshing_an_undisputed_document_withdraws_nothing(bench: dict, capsys) -> None:
    run(bench)
    capsys.readouterr()

    assert run(bench, "--refresh", get=lambda _u: PAGE.replace("10&nbsp;feet", "20 feet")) == 0
    assert "withdrew" not in capsys.readouterr().out


def test_a_marker_that_stops_matching_fails_before_anything_is_written(
    bench: dict, capsys
) -> None:
    assert run(bench, "--start", "33.999.000") == 1

    assert not ProvenanceStore(bench["docs"]).exists(DOC)
    assert "start marker" in capsys.readouterr().err


# --- who is affected --------------------------------------------------


def test_citing_finds_the_values_that_point_at_a_document(bench: dict) -> None:
    layers = load_rules(bench["root"])

    assert citing(layers, DOC) == [(PORTLAND, "R5", "setback_front_ft", ())]
    assert citing(layers, "or/multnomah/portland/33.120.txt") == []


# --- what is not a document -------------------------------------------


def test_an_empty_response_is_not_stored(bench: dict, capsys) -> None:
    # Municode answers 200 with an empty shell and renders in JavaScript. That
    # empty file was stored as "the code" and would have backed citations.
    assert run(bench, get=lambda _u: "") == 1

    assert "empty" in capsys.readouterr().err
    assert not (bench["docs"] / DOC).exists()


def test_a_page_of_site_furniture_is_not_stored(bench: dict, capsys) -> None:
    # Portland's HTML route for chapter 33.805 returns 3.5 KB of nav bar and
    # footer with one number in it. A signature over that looks like diligence.
    chrome = (
        "<html><body>"
        + "".join("<p>Menu item and some navigation text here</p>" for _ in range(60))
        + "<p>Contact us for information</p></body></html>"
    )

    assert run(bench, get=lambda _u: chrome) == 1
    assert "no regulatory text" in capsys.readouterr().err


def test_a_refusal_leaves_an_existing_document_alone(bench: dict, capsys) -> None:
    run(bench)
    capsys.readouterr()
    before = ProvenanceStore(bench["docs"]).load(DOC).sha256

    assert run(bench, get=lambda _u: "") == 1
    assert ProvenanceStore(bench["docs"]).load(DOC).sha256 == before


def test_allow_thin_is_available_for_a_genuinely_short_section(bench: dict) -> None:
    # Real sections are sometimes two paragraphs. The override exists so those
    # can be stored deliberately, by somebody who has read them.
    short = "<html><body><p>19.115.040 Setbacks are 5 feet.</p></body></html>"

    assert run(bench, "--allow-thin", get=lambda _u: short) == 0


def test_the_guard_accepts_an_ordinary_chapter(bench: dict, capsys) -> None:
    assert run(bench) == 0
    assert "stored" in capsys.readouterr().out


def test_implausible_names_its_reason() -> None:
    assert implausible("") == "the response was empty"
    assert "characters" in (implausible("33.110.220 Setbacks are 5 feet.") or "")
    assert implausible(html_to_text(PAGE)) is None


def test_a_pdf_page_with_no_content_stream_is_a_blank_page_not_a_broken_document() -> None:
    # Tualatin's Development Code carries a page with no /Contents key — legal
    # per the PDF spec, and pypdf's layout mode raises KeyError on it. That
    # killed the whole fetch, reporting a 900-page code as unreadable over one
    # blank sheet.
    from io import BytesIO

    from pypdf import PdfWriter

    from flats.provenance.fetch import pdf_to_text

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buf = BytesIO()
    writer.write(buf)

    assert pdf_to_text(buf.getvalue()).strip() == ""


def _two_runs(gap_in_spaces: float) -> bytes:
    """One Helvetica line, "regulatio" then "ns", the gap between them a
    fraction of a space: the kerning slack Portland's and Gresham's PDFs
    leave inside a word."""
    from io import BytesIO

    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
    )
    # "regulatio" at 12 pt is 46.02 units wide; a Helvetica space is 3.336.
    content = DecodedStreamObject()
    content.set_data(
        f"BT /F1 12 Tf 10 100 Td (regulatio) Tj {46.02 + gap_in_spaces * 3.336:.3f} 0 Td "
        f"(ns) Tj ET".encode()
    )
    page[NameObject("/Contents")] = writer._add_object(content)
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_half_a_space_inside_a_word_is_not_a_space() -> None:
    # pypdf 6.16.2 began rounding the gap between two runs to whole spaces
    # (py-pdf/pypdf#3992), so the corpus watch reported Portland's Title 33
    # and sixteen Gresham chapters as amended when only the library had
    # changed: "regulations" came back "regulatio ns", "9.0801" as "9 .0 801".
    # The store holds what 6.15 read; pdf_hold keeps reading it that way.
    from flats.provenance.fetch import pdf_to_text

    assert pdf_to_text(_two_runs(0.6)).strip() == "regulations"
    assert pdf_to_text(_two_runs(1.2)).strip() == "regulatio ns"


def _helvetica_page(stream: str, encoding: str = "") -> bytes:
    """One page, Helvetica as /F1 (in the named encoding if given), the given
    content stream."""
    from io import BytesIO

    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    if encoding:
        font[NameObject("/Encoding")] = NameObject(encoding)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
    )
    content = DecodedStreamObject()
    content.set_data(stream.encode())
    page[NameObject("/Contents")] = writer._add_object(content)
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _unheld(data: bytes, **mode: str) -> str:
    from io import BytesIO

    from pypdf import PdfReader

    return PdfReader(BytesIO(data)).pages[0].extract_text(**mode).strip()


def test_character_spacing_moves_a_run_end_once_not_once_per_character() -> None:
    # pypdf 6.16.1 adds Tc once per character of a run, not once per run; the
    # end of "regulatio" then moves 8 Tc further right, and the gap to "ns"
    # shrinks under a space. The store holds what 6.15 read (pdf_hold).
    from flats.provenance.fetch import pdf_to_text

    gap = 46.02 + 9 + 0.5 * 3.336
    data = _helvetica_page(
        f"BT /F1 12 Tf 1 Tc 10 100 Td (regulatio) Tj {gap:.3f} 0 Td (ns) Tj ET"
    )

    held = pdf_to_text(data).strip()
    assert held == "regulatio  ns"
    assert _unheld(data, extraction_mode="layout") != held


def test_text_leading_is_scaled_by_the_font_size_so_a_superscript_stays_on_its_line() -> None:
    # pypdf 6.16.2 stopped scaling TL by the font size and text matrix
    # (py-pdf/pypdf#3987), so T* after a small TL no longer breaks the line:
    # Gresham's "L/SUR" and its footnote "14" fused into "L/SUR14".
    from flats.provenance.fetch import pdf_to_text

    data = _helvetica_page("BT /F1 12 Tf 10 100 Td 1 TL (L/SUR) Tj T* (14) Tj ET")

    held = pdf_to_text(data, extraction="plain").strip()
    assert held == "L/SUR\n14"
    assert _unheld(data) != held


def test_a_label_between_two_baselines_starts_its_own_line() -> None:
    # pypdf 6.20 (py-pdf/pypdf#4130) measures a fragment's drop from the range
    # of baselines its line has collected, not from the fragment before it, so
    # on Beaverton's and Canby's maps a street label set between two baselines
    # joined the line: "AVE" / "SW 67TH AVE" read "AVE SW 67TH AVE". The store
    # holds the 6.19 lines (pdf_hold).
    from flats.provenance.fetch import pdf_to_text

    data = _helvetica_page(
        "BT /F1 12 Tf 10 100 Td (AVE) Tj 40 6 Td (SW) Tj 30 -13 Td (67TH AVE) Tj ET"
    )

    held = pdf_to_text(data, extraction="plain").strip()
    assert held == "AVE SW\n67TH AVE"
    assert _unheld(data) == "AVE SW 67TH AVE"


def test_a_remapped_bullet_is_measured_as_its_decoded_character() -> None:
    # pypdf 6.20 measures a simple font's run on the raw byte codes; 6.19
    # measured the decoded characters. WinAnsi code 0x95 decodes to a bullet
    # that Helvetica's widths do not list, so 6.19 gave it the default width
    # (two spaces) and a gap a little past the bullet's real width is no
    # space: "•Concentrated". The store holds that (pdf_hold).
    from flats.provenance.fetch import pdf_to_text

    data = _helvetica_page(
        "BT /F1 12 Tf 10 100 Td (\\225) Tj 7 0 Td (Concentrated) Tj ET",
        encoding="/WinAnsiEncoding",
    )

    held = pdf_to_text(data, extraction="plain").strip()
    assert held == "•Concentrated"
    assert _unheld(data) == "• Concentrated"


def test_layout_measures_a_remapped_dash_as_its_decoded_character() -> None:
    # The layout-mode side of the same 6.20 change: Washington County's and
    # King City's "Note— See" lost the space after the em dash (WinAnsi
    # 0x97), because 6.19 measured the dash at the default width and 6.21
    # at its real one. The store holds the 6.19 spacing (pdf_hold).
    from flats.provenance.fetch import pdf_to_text

    # "Note" + em dash is 37.344 wide at 12 pt; "See" starts 1.0 past it.
    data = _helvetica_page(
        "BT /F1 12 Tf 10 100 Td (Note\\227) Tj 38.344 0 Td (See) Tj ET",
        encoding="/WinAnsiEncoding",
    )

    held = pdf_to_text(data).strip()
    assert held == "Note— See"
    assert _unheld(data, extraction_mode="layout") == "Note—See"


def test_the_reader_is_ours_and_pypdf_is_left_as_shipped(monkeypatch: pytest.MonkeyPatch) -> None:
    # The hold used to rewrite pypdf in memory; pypdf 7 left nothing to rewrite,
    # so the reader is our own copy (flats.provenance.pdf_text). pypdf's own
    # extraction is neither patched nor called: breaking it changes nothing.
    from pypdf import PageObject

    from flats.provenance.fetch import pdf_to_text
    from flats.provenance.pages import _pages_of

    def shipped(*_: object, **__: object) -> str:
        raise AssertionError("pypdf's own text extraction was used")

    monkeypatch.setattr(PageObject, "extract_text", shipped)
    monkeypatch.setattr(PageObject, "_extract_text", shipped)
    monkeypatch.setattr(PageObject, "_layout_mode_text", shipped)

    for extraction in ("layout", "plain"):
        assert "regulations" in pdf_to_text(_two_runs(0.4), extraction=extraction)
        assert _pages_of(_two_runs(0.4), extraction=extraction) == [["regulations"]]


def test_the_reader_does_not_import_pypdfs_own_extraction() -> None:
    # A pypdf upgrade must reach the parser and the filters, never the rule for
    # where a space goes. One import from upstream's extraction package would
    # tie the stored text to the installed version again.
    from pathlib import Path

    from flats.provenance import pdf_text

    root = Path(pdf_text.__file__).parent
    sources = list(root.rglob("*.py"))

    assert len(sources) >= 8
    for source in sources:
        text = source.read_text(encoding="utf-8")
        assert "import pypdf._text_extraction" not in text, source.name
        assert "from pypdf._text_extraction" not in text, source.name
        assert ".extract_text(" not in text, source.name


def _composite_page(declared: int) -> bytes:
    """Two runs in a composite font that lists "a" and "b", not a space, and
    declares a default width: what Tualatin's code and the OCR layers carry."""
    from io import BytesIO

    from pypdf import PdfWriter
    from pypdf.generic import (
        ArrayObject,
        DecodedStreamObject,
        DictionaryObject,
        NameObject,
        NumberObject,
    )

    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    widths = ArrayObject([NumberObject(97), ArrayObject([NumberObject(400), NumberObject(400)])])
    descendant = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/CIDFontType2"),
            NameObject("/BaseFont"): NameObject("/HiddenHorzOCR"),
            NameObject("/DW"): NumberObject(declared),
            NameObject("/W"): widths,
        }
    )
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type0"),
            NameObject("/BaseFont"): NameObject("/HiddenHorzOCR"),
            NameObject("/Encoding"): NameObject("/Identity-H"),
            NameObject("/DescendantFonts"): ArrayObject([writer._add_object(descendant)]),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
    )
    content = DecodedStreamObject()
    # "a" is 4 wide at 10 pt, so the second run starts 12 past the first's end.
    content.set_data(b"BT /F1 10 Tf 10 100 Td <0061> Tj 16 0 Td <0062> Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_a_space_the_font_does_not_list_is_half_the_declared_default() -> None:
    # pypdf 7 takes half the average of the listed widths (200 here) and reads
    # the declared default only afterwards; 6.21.4 took half the default (500),
    # which is what sets the columns of Tualatin's code and of the page scans.
    from pypdf import PdfReader
    from io import BytesIO

    from flats.provenance.pdf_text._fonts import font_of

    page = PdfReader(BytesIO(_composite_page(1000))).pages[0]
    font = font_of(page["/Resources"]["/Font"]["/F1"].get_object())

    assert font.space_width == 500
    assert font.character_widths["default"] == 1000


def test_a_type3_fonts_widths_are_read_as_they_stand() -> None:
    # pypdf 7 scales a Type3 font's widths by its /FontMatrix; 6.21.4 did not.
    from pypdf.generic import (
        ArrayObject,
        DictionaryObject,
        FloatObject,
        NameObject,
        NumberObject,
        StreamObject,
    )

    from flats.provenance.pdf_text._fonts import font_of

    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type3"),
            NameObject("/FontMatrix"): ArrayObject(
                [FloatObject(x) for x in ("0.01", "0", "0", "0.01", "0", "0")]
            ),
            NameObject("/FontBBox"): ArrayObject([NumberObject(x) for x in (0, 0, 10, 10)]),
            NameObject("/CharProcs"): DictionaryObject({NameObject("/a"): StreamObject()}),
            NameObject("/Encoding"): DictionaryObject(
                {NameObject("/Differences"): ArrayObject([NumberObject(97), NameObject("/a")])}
            ),
            NameObject("/FirstChar"): NumberObject(97),
            NameObject("/LastChar"): NumberObject(97),
            NameObject("/Widths"): ArrayObject([FloatObject("45.7")]),
        }
    )

    assert font_of(font).character_widths["a"] == 45
    assert "/FontMatrix" in font, "the caller's font is not changed"


def test_a_fused_extraction_is_measured_not_mistaken_for_an_empty_code() -> None:
    # Tualatin's layout-mode text reads "areasintheCitythatareappropriate..."
    # — section numbers survive, so scope works and candidates simply never
    # appear, which reads as "the code states nothing" when the truth is
    # "nothing could read it".
    from flats.provenance.fetch import fused

    fused_text = "thepurposeoftheLowDensityResidentialzoneistoprovide " * 50
    clean = "the purpose of the Low Density Residential zone is to provide " * 50

    assert fused(fused_text)
    assert not fused(clean)


def test_extraction_mode_is_declared_per_document_and_validated() -> None:
    import pytest as _pytest
    from pydantic import ValidationError

    from flats.rules.model import CodeDocument

    doc = CodeDocument(id="40-41", url="https://x.gov/code", extraction="plain")

    assert doc.extraction == "plain"
    assert CodeDocument(id="a", url="https://x.gov/c").extraction == "layout"
    with _pytest.raises(ValidationError):
        CodeDocument(id="a", url="https://x.gov/c", extraction="ocr")


# --- table geometry ---------------------------------------------------

# Wood Village's Table 220-3 shape: the columns are housing types, and a type
# with no standard in a row leaves an empty cell. Flattened to one cell per
# line, the empties vanish and nothing can say which type a value belongs to.
TYPE_COLUMNS = """<p>220.320 Lot Size.</p>
<table><caption>Table 220-3. Standards</caption>
<tr><th>Standard</th><th>Townhouse</th><th>Detached Single Dwelling</th></tr>
<tr><td>Minimum lot area</td><td>1,500 sq ft</td><td>10,000 sq ft</td></tr>
<tr><td>Minimum front setback</td><td>10 ft</td><td></td></tr>
</table>"""

# Clackamas ZDO Table 315-2 shape: one setback cell spanning every R zone.
MERGED_CELL = """<table>
<tr><th>Zone</th><th>Minimum lot area</th><th>Minimum front setback</th></tr>
<tr><td>R-5</td><td>5,000 sq ft</td><td rowspan="3">20 ft</td></tr>
<tr><td>R-7</td><td>7,000 sq ft</td></tr>
<tr><td>R-10</td><td>10,000 sq ft</td></tr>
</table>"""


def _grid(source: str) -> list[str]:
    return [line for line in html_to_text(source).splitlines() if line.strip()]


def test_a_table_renders_as_aligned_columns() -> None:
    lines = _grid(TYPE_COLUMNS)

    assert "Table 220-3. Standards" in lines
    header = next(line for line in lines if line.startswith("Standard"))
    area = next(line for line in lines if line.startswith("Minimum lot area"))
    assert header.index("Townhouse") == area.index("1,500")
    assert header.index("Detached") == area.index("10,000")


def test_an_empty_cell_keeps_its_column_open() -> None:
    # The failure the whole change exists to prevent: without the empty cell,
    # "10 ft" slides under the detached-single column and corroborates a
    # standard it was never written for.
    lines = _grid(TYPE_COLUMNS)
    header = next(line for line in lines if line.startswith("Standard"))
    setback = next(line for line in lines if line.startswith("Minimum front setback"))

    assert setback.index("10 ft") == header.index("Townhouse")
    assert len(setback.split()) == 5, "no value under the second type"


def test_a_spanned_cell_speaks_in_every_row_it_covers() -> None:
    # ZDO 315-2 prints the setbacks once for nine zones. Flat text drops it
    # onto one of them and the other eight lose their setbacks entirely.
    lines = _grid(MERGED_CELL)
    rows = [line for line in lines if line.startswith(("R-5", "R-7", "R-10"))]

    assert len(rows) == 3
    assert all(row.endswith("20 ft") for row in rows)


def test_a_spanned_table_reads_back_as_one_row_per_zone() -> None:
    from flats.encode.extract import extract

    text = html_to_text(MERGED_CELL)
    for zone, area in (("R-5", 5000), ("R-7", 7000), ("R-10", 10000)):
        read = extract(text, path="doc.txt", jurisdiction="or/clackamas/x", zone=zone)
        got = {(c.field, c.value) for c in read.candidates if c.source == "table"}
        assert ("min_lot_sqft", area) in got
        assert ("setback_front_ft", 20) in got


def test_column_alignment_survives_the_whitespace_collapse() -> None:
    # Prose keeps its runs of spaces collapsed — the alignment exemption is
    # for grid lines only, and a document that leaked it would churn its own
    # hash every time a codifier reindented a paragraph.
    assert "a b c" in html_to_text("<p>a     b\n\n\tc</p>")


def test_a_layout_table_is_not_gridded() -> None:
    # Codifiers wrap whole pages in tables. Aligning one produces a line
    # thousands of characters wide and welds navigation into the ordinance.
    wide = "<table><tr>" + "".join(f"<td>{'x' * 90}</td>" for _ in range(6)) + "</tr>"
    wide += "<tr>" + "".join(f"<td>{'y' * 90}</td>" for _ in range(6)) + "</tr></table>"

    assert max(len(line) for line in _grid(wide)) < 400


def test_a_nested_table_does_not_break_the_row_it_sits_in() -> None:
    source = (
        "<table><tr><th>Zone</th><th>Minimum lot area</th></tr>"
        "<tr><td>R-5</td><td><table><tr><td>5,000 sq ft</td></tr></table></td></tr></table>"
    )
    rows = [line for line in _grid(source) if line.startswith("R-5")]

    assert len(rows) == 1
    assert "5,000 sq ft" in rows[0]


def test_the_same_table_extracts_to_the_same_bytes() -> None:
    assert html_to_text(TYPE_COLUMNS) == html_to_text(TYPE_COLUMNS)


def test_a_stored_document_records_which_extractor_read_it(tmp_path: Path) -> None:
    from flats.provenance.fetch import EXTRACTOR, store_document

    store = ProvenanceStore(tmp_path)
    store_document(
        store, "or/x/y.txt", "https://example.gov/y", "10 feet\n", retrieved=date(2026, 1, 1)
    )

    assert store.load("or/x/y.txt").extractor == EXTRACTOR


def test_a_document_from_an_older_extractor_is_reported(tmp_path: Path) -> None:
    # Old sidecars have no extractor field, and the fix is a re-fetch that
    # moves every quote into the document — reported, never done quietly.
    from flats.provenance.fetch import Evidence

    store = ProvenanceStore(tmp_path)
    store.save(
        "or/x/y.txt", url="https://example.gov/y", text="10 feet\n", retrieved=date(2026, 1, 1)
    )

    assert store.load("or/x/y.txt").extractor == ""
    report = Evidence(stale_extraction=frozenset({"or/x/y.txt"}))
    assert any("re-extract" in line for line in report.lines())


def test_an_unchanged_document_is_restamped_when_the_extractor_moved(bench: dict, capsys) -> None:
    # Same bytes, newer algorithm. Without the re-stamp the document sits on
    # the re-extract list forever, and a list that never empties stops being
    # read — which is how the one document that really did need re-extracting
    # gets missed.
    from flats.provenance.fetch import EXTRACTOR

    run(bench)
    store = ProvenanceStore(bench["docs"])
    store.save(
        DOC,
        url=URL,
        text=store.load(DOC).text,
        retrieved=date(2026, 8, 12),
        extractor="flats-html-text/1",
    )
    capsys.readouterr()

    assert run(bench) == 0
    assert store.load(DOC).extractor == EXTRACTOR
    assert "re-stamped" in capsys.readouterr().out


def test_a_cell_of_two_paragraphs_stays_one_cell_in_a_grid() -> None:
    # Where the columns survive, the geometry is what says which zone a cell
    # belongs to, and a cell is one line by definition.
    source = (
        "<table><tr><th>Standard</th><th>R-5</th><th>R-7</th></tr>"
        "<tr><td>Front setback</td><td><p>20 ft</p><p>10 ft within Town Center</p></td>"
        "<td>20 ft</td></tr></table>"
    )
    rows = [line for line in _grid(source) if line.startswith("Front setback")]

    assert len(rows) == 1
    assert "20 ft 10 ft within Town Center" in rows[0]


def test_a_cell_of_two_paragraphs_flows_as_two_lines_when_the_grid_is_given_up() -> None:
    # Gladstone's requirement cell holds the base standard and its Town
    # Center variant as separate paragraphs. The table is too wide to align,
    # and joined into one line it states two numbers at once — which the pair
    # reader refuses, losing the base standard along with the variant.
    exceptions = "e" * 380
    source = (
        "<table><tr><td>Standard</td><td>Requirement</td><td>Exceptions</td></tr>"
        "<tr><td>Front setback</td>"
        "<td><p>20 ft</p><p>10 ft within Gladstone Town Center</p></td>"
        f"<td>{exceptions}</td></tr></table>"
    )
    lines = _grid(source)

    assert "20 ft" in lines
    assert "10 ft within Gladstone Town Center" in lines


def test_the_cell_marker_never_reaches_the_stored_text() -> None:
    # The separator is this module's own bookkeeping. A page that shipped one
    # as content would rewrite the geometry the marker describes.
    source = "<p>a\x01b</p><table><tr><td>c\x01d</td><td>e</td></tr></table>"

    assert "\x01" not in html_to_text(source)


# --- text the extraction threw away ------------------------------------
#
# The worst failure in this module is not an error. It is a document that
# stores clean, parses fine, and is missing the part that named the columns.


def test_a_page_that_lost_text_reaches_the_caller() -> None:
    # The reader does not fail on rotated text; it logs a warning on a logger
    # nobody listened to and returns a page that looks whole. Gresham prints
    # the column headers of its plan-district setback tables sideways, so
    # eleven columns of setbacks reached the store with nothing naming them
    # and no error anywhere in the pipeline.
    from flats.provenance.fetch import pdf_to_text

    data = _helvetica_page(
        "BT /F1 12 Tf 10 100 Td (10 ft. 8 ft.) Tj ET BT /F1 12 Tf 0 1 -1 0 60 20 Tm (LDR-5) Tj ET"
    )
    lost: list[str] = []

    text = pdf_to_text(data, lost=lost)

    assert "LDR-5" not in text, "the page this is about: its column header is dropped"
    assert "LDR-5" in pdf_to_text(data, extraction="plain")
    assert "10 ft." in text, "the text it did read is still stored"
    assert len(lost) == 1
    assert lost[0].startswith("1 page(s) carry rotated text that layout mode drops")
    # The remedy moved into the note. There is more than one way to lose text
    # now and they are fixed differently, so the caller can no longer append
    # one fix to all of them.
    assert "extraction: plain" in lost[0]


def test_the_handler_counts_only_what_it_is_for() -> None:
    import logging

    from flats.provenance.fetch import _Dropped
    from flats.provenance.pdf_hold import READER_LOGGER

    handler = _Dropped()
    handler.emit(
        logging.LogRecord(
            READER_LOGGER, logging.WARNING, "", 0, "Rotated text discovered. Output will be incomplete.", (), None
        )
    )
    handler.emit(
        logging.LogRecord(READER_LOGGER, logging.WARNING, "", 0, "Xref table not zero-indexed.", (), None)
    )

    assert handler.rotated == 1


def test_a_document_that_lost_nothing_says_nothing() -> None:
    from io import BytesIO

    from pypdf import PdfWriter

    from flats.provenance.fetch import pdf_to_text

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buf = BytesIO()
    writer.write(buf)
    lost: list[str] = []

    pdf_to_text(buf.getvalue(), lost=lost)

    assert lost == []


@pytest.fixture(scope="module")
def corpus() -> ProvenanceStore:
    return ProvenanceStore()


# -- the codifier's date stamp ----------------------------------------------


#: eCode360's print header, which is what seven documents in this corpus begin
#: with. Line 7 is the day you pressed print.
#: Written independently of the extractor's own pattern on purpose. A test
#: that imported `_PRINT_DATE` would pass on a rule that matched nothing.
_DATED = re.compile(r"^\w+day, \w+ \d{1,2}, \d{4}$")

ECODE = (
    "<div>Close</div><div>Print</div><div>Resize:</div><div></div>"
    "<div>City of Milwaukie, OR</div><div></div>"
    "<div>{day}</div><div></div>"
    "<div>Title 19. Zoning</div>"
    "<div>19.301.4 Side yard 5 ft</div>"
)


def test_the_same_page_on_two_days_is_the_same_document() -> None:
    """The bug this exists for. Seven eCode360 documents reported CHANGED
    against the store every day after the day they were fetched, because the
    codifier prints the date you fetched it into the page. A corpus watch that
    raises seven false alarms daily is a watch nobody reads, and accepting
    those refreshes would have withdrawn real reviews over a date."""
    monday = html_to_text(ECODE.format(day="Monday, August 3, 2026"))
    friday = html_to_text(ECODE.format(day="Friday, August 14, 2026"))

    assert monday == friday
    assert "August" not in monday


def test_the_line_is_replaced_and_never_removed() -> None:
    """Every citation in this system is a line number. Dropping the date line
    would lift 4,700 lines by one in a single Milwaukie document and re-point
    every quote below it at the sentence above the one it was written for --
    silently, since the text would still be real code."""
    dated = html_to_text(ECODE.format(day="Friday, August 14, 2026")).splitlines()
    undated = html_to_text(ECODE.format(day="[nothing here]")).splitlines()

    assert len(dated) == len(undated)
    assert dated.index(PRINT_DATE_MARK) == undated.index("[nothing here]")
    assert dated[-1] == "19.301.4 Side yard 5 ft"


def test_a_date_printed_inside_a_section_is_left_alone() -> None:
    """An effective date, an amendment date, a date a variance expires -- all
    of those are the code speaking, and none of them are furniture. The rule
    reaches the masthead and stops."""
    body = "<div>x</div>" * HEADER_LINES + "<div>Monday, March 3, 2025</div>"

    assert "Monday, March 3, 2025" in html_to_text(body)


def test_the_header_window_is_the_masthead_and_not_the_page() -> None:
    assert 0 < HEADER_LINES <= 30


def test_only_that_shape_of_line_counts() -> None:
    """A whole line and nothing else. "Adopted Friday, August 14, 2026 by
    Ordinance 2181" is a sentence about the code."""
    kept = html_to_text(
        "<div>Adopted Friday, August 14, 2026 by Ordinance 2181</div>"
        "<div>19.301.4 Side yard 5 ft</div>"
    )

    assert "Ordinance 2181" in kept
    assert PRINT_DATE_MARK not in kept


def test_the_stored_ecode_documents_carry_the_mark(corpus: ProvenanceStore) -> None:
    """The regression on the corpus rather than on the function. If a re-fetch
    ever stores a dated header again, the watch starts crying wolf again."""
    dated = [
        path
        for path in corpus.documents()
        if any(
            line == PRINT_DATE_MARK or _DATED.match(line)
            for line in corpus.load(path).text.splitlines()[:HEADER_LINES]
        )
    ]
    assert dated, "no eCode360 documents found -- has the corpus moved?"
    for path in dated:
        head = corpus.load(path).text.splitlines()[:HEADER_LINES]
        assert PRINT_DATE_MARK in head, path
        assert not [line for line in head if _DATED.match(line)], path


def test_the_body_did_not_move_under_the_header(corpus: ProvenanceStore) -> None:
    """Milwaukie's R-MD side yard is cited at line 194 of a 4,368-line
    document whose seventh line was rewritten. Cheapest possible proof that
    rewriting it in place moved nothing."""
    doc = "or/clackamas/milwaukie/19.300.base-zones.txt"
    assert corpus.quote(f"{doc}#L194").strip() == "5"
    assert "Side yard height plane limit" in corpus.quote(f"{doc}#L229")


# -- a glyph the font does not map ------------------------------------------


def _one_page(monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    """A PDF of one page that extracts to exactly ``text``."""
    import pypdf

    from flats.provenance import fetch

    page = {"/Contents": object()}
    monkeypatch.setattr(pypdf, "PdfReader", lambda _stream: type("R", (), {"pages": [page]})())
    monkeypatch.setattr(fetch, "page_text", lambda _page, *, extraction: text)


def test_an_undecodable_glyph_is_stored_as_a_glyph_that_says_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """pypdf hands back NUL for a character whose font declares no Unicode
    mapping, and NUL is the worst available way to say "unreadable": invisible
    in every viewer, not even a space, and refused outright by Postgres inside
    text. Tualatin's wetland boundary is fixed by metes and bounds, and the
    fraction in "a 1/2 inch iron rod" is exactly the glyph that has no mapping
    -- so the stored text read "a  inch iron rod", which is not a warning but a
    complete-looking sentence with the dimension taken out of it."""
    from flats.provenance.fetch import UNDECODED, pdf_to_text

    _one_page(monkeypatch, "THENCE South 141.04 feet to a \x00 inch iron rod;")
    lost: list[str] = []

    text = pdf_to_text(b"%PDF-not-really", lost=lost)

    assert "\x00" not in text
    assert f"to a {UNDECODED} inch iron rod" in text
    assert len(lost) == 1
    assert "1 character(s) have no Unicode mapping" in lost[0]


def test_a_document_that_decoded_cleanly_says_nothing_about_glyphs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from flats.provenance.fetch import pdf_to_text

    _one_page(monkeypatch, "19.301.4 Side yard 5 ft")
    lost: list[str] = []

    pdf_to_text(b"%PDF-not-really", lost=lost)

    assert lost == []


def test_the_store_refuses_to_hold_a_nul(tmp_path: Path) -> None:
    """Not sanitised at the last gate on purpose. A NUL arriving here means
    some extraction met a glyph it could not decode and passed it through, and
    quietly swapping it would store a document whose recorded extractor is a
    lie about how it was produced."""
    store = ProvenanceStore(tmp_path)

    with pytest.raises(ProvenanceError) as exc:
        store.save(
            "or/clackamas/test/x.txt",
            url="https://example.test/x",
            text="a \x00 inch iron rod",
            retrieved=date(2026, 9, 3),
        )

    assert "NUL byte" in str(exc.value)
    assert not (tmp_path / "or/clackamas/test/x.txt").exists()


def test_no_stored_document_carries_one(corpus: ProvenanceStore) -> None:
    """The regression on the corpus rather than on the function. Two documents
    held 125 of these between them -- 99 in Tualatin's wetlands chapter, 26 in
    a Wilsonville roofing table -- and nothing reported it for as long as they
    sat there, because the character is invisible. What surfaced it was a
    Postgres insert failing thousands of lines away from anything anybody had
    cited."""
    carrying = [path for path in corpus.documents() if "\x00" in corpus.load(path).text]
    assert carrying == []


def test_a_municode_answer_reads_as_heading_then_body() -> None:
    raw = (
        '{"Docs":[{"TitleHtml":"<b>17.38.10 Uses</b>","Content":"<p>Front setback: 10 feet.</p>"},'
        '{"TitleHtml":null,"Title":"17.38.20 Lots","Content":"<p>Minimum 5,000 square feet.</p>"}]}'
    )
    text = municode_json_to_text(raw)

    assert text.index("17.38.10 Uses") < text.index("Front setback: 10 feet.")
    assert text.index("Front setback: 10 feet.") < text.index("17.38.20 Lots")
    assert "<p>" not in text


def test_the_fetcher_routes_a_municode_answer_to_that_reader() -> None:
    from flats.provenance.fetch import _to_text

    raw = '{"Docs":[{"TitleHtml":"17.38 R-2","Content":"<p>Eight units per acre.</p>"}]}'
    assert "Eight units per acre." in _to_text(raw)
