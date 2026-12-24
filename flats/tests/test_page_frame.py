"""Portland's running footer, which was not furniture to this reader.

Extraction lays the footer out as three lines, two of them carrying two halves
across the gutter, and the order swaps from one side of the spread to the
other::

    110-        10
    Title 33, Planning and Zoning        Chapter 33.110
    1/1/25        Single-Dwelling Zones

The chapter line did the loud damage. "Chapter 33.130" followed by a capital
is shaped exactly like the next chapter starting, so the block reader took it
for one, and Table 120-3's notes list ended at its page break -- notes [4] and
[5] became a block of their own whose region covered nothing, which is why two
markers asking for [5] were orphans and both bodies were unmarked.

The stamp did the quieter kind, arriving as more of the note above it. Five
notes in five chapters carried a page footer inside their bodies, so the digest
of a note recorded the page it happened to be printed on.
"""

from __future__ import annotations

import pytest

from flats.encode.footnotes import TIGHT_STAMP, _near_frame, _page_frame, census
from flats.encode.dispositions import notes as dispositions
from flats.provenance.store import ProvenanceStore

pytestmark = pytest.mark.unit

PORTLAND = "or/multnomah/portland"


@pytest.fixture(scope="module")
def store() -> ProvenanceStore:
    return ProvenanceStore()


def _chapter(store: ProvenanceStore, name: str):
    doc = f"{PORTLAND}/{name}.txt"
    return census(store.load(doc).text, layer=PORTLAND, doc=doc)


# --- what the frame looks like ----------------------------------------------


def test_the_chapter_line_in_either_order() -> None:
    assert _page_frame("Title 33, Planning and Zoning        Chapter 33.110")
    assert _page_frame("Chapter 33.130        Title 33, Planning and Zoning")


def test_the_date_line_in_either_order_and_however_many_cells() -> None:
    assert _page_frame("1/1/25        Single-Dwelling Zones")
    assert _page_frame("Multi-Dwelling Zones        3/1/25")
    assert _page_frame("Commercial/Mixed Use   Zones   1/1/25")


def test_but_a_note_that_cites_a_chapter_is_not_a_footer() -> None:
    """The pairing across the gutter is what makes the frame safe to step
    over. A note may well cite a chapter, and one may end on a date; neither
    writes both halves with a column between them."""
    assert not _page_frame("stated in Chapter 33.266, Parking, Loading, and Transportation")
    assert not _page_frame("Chapter 33.110")
    assert not _page_frame("Title 33, Planning and Zoning")


def test_the_closed_up_stamp_needs_the_rest_of_the_frame() -> None:
    """"110-8" is shaped exactly like an ordinance number, and Milwaukie
    prints "45-90" and "10-301" alone on a line meaning the ordinance that
    added the row above. So the tight form is only believed beside the rest of
    the footer."""
    assert TIGHT_STAMP.match("110-8")
    assert TIGHT_STAMP.match("45-90")
    framed = [
        "[3] Additional FAR and height may be allowed. See 33.110.265.F.",
        "110-8",
        "Title 33, Planning and Zoning        Chapter 33.110",
    ]
    assert _near_frame(framed, 1)
    alone = ["Minimum lot area    5,000 sf", "45-90", "Maximum height    35 ft."]
    assert not _near_frame(alone, 1)


# --- what the chapters say now ----------------------------------------------


def test_the_institutional_table_keeps_its_notes_across_the_page_break(
    store: ProvenanceStore,
) -> None:
    # 2026-11-10 (FOLLOWUPS 165): the 11/1/26 reprint prints Table 120-8's
    # notes [1]-[4] only; the two Buffering rows still carry a [5] whose note
    # the city dropped, and the 12/11/26 reprint still prints it that way
    # (33.120.txt L1990-L1991). It is the city's misprint, it reaches only
    # institutional uses the pod never is, and it stays listed here so the next
    # reprint shows up. The other one is fixed: 33.120.100.B's paragraphs 6-9
    # named markers [7]-[10] in the 11/1/26 text and name [6]-[9], as Table
    # 120-1 prints them, since 12/11/26 (Ord. 192250).
    got = _chapter(store, "33.120")
    block = next(b for b in got.blocks if b.head == 1997)
    assert [(b.line, b.mark) for b in block.bodies] == [
        (1998, "1"),
        (2000, "2"),
        (2003, "3"),
        (2005, "4"),
    ]
    limits = next(b for b in got.blocks if b.head == 199)
    assert [b.mark for b in limits.bodies] == [str(n) for n in range(1, 10)]
    assert {(m.line, m.mark) for m in got.unbodied} == {(1990, "5"), (1991, "5")}


def test_five_notes_stop_carrying_the_page_they_were_printed_on(
    store: ProvenanceStore,
) -> None:
    def body(name: str, line: int) -> str:
        return next(b for b in _chapter(store, name).bodies if b.line == line).text

    assert body("33.110", 383).endswith("public agency for right-of-way.")
    assert body("33.110", 464).endswith("See 33.110.265.F.")
    assert body("33.120", 2003).endswith("comply with the setback standard.")
    assert body("33.140", 651).endswith("See 33.140.215.B.")
    assert body("33.150", 580).endswith("there is no minimum setback.")


def test_and_one_of_them_now_runs_on_into_a_caption(store: ProvenanceStore) -> None:
    """33.130's one footnote is the last in its list, and nothing on the far
    side of the page break says the list is over, so it picks up the caption
    of the illustration below. Ending a block at a page break instead is the
    obvious cure and it is wrong: it cost sixteen bodies in Gresham's downtown
    chapter and three in Troutdale, where lists carry on after the break
    without renumbering. Recorded, not fixed."""
    text = next(b for b in _chapter(store, "33.130").bodies if b.line == 637).text
    assert "1 unit per 2,500 square feet of site area." in text
    assert "Example Illustration" in text


def test_every_note_the_frame_was_hiding_is_ruled_and_none_blocks(qualified_rows) -> None:
    ruled = {row.quote: row for row in dispositions(PORTLAND)}
    # Proof copy 33.120.txt L1951 and 33.266.txt L540 until Portland was cut
    # into sections (FOLLOWUPS 73, batch 6).
    assert ruled[f"{PORTLAND}/33.120/33.120.275.txt#L62"].state == "dismissed"
    assert ruled[f"{PORTLAND}/33.266/33.266.130.txt#L143"].state == "dismissed"
    assert not [row for row in qualified_rows() if row.blocking]
