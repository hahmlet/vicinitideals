"""Cutting a chapter must not change what a footnote says or what it is over.

Four chapters were left whole because their cut moved a footnote's digest or
unhooked a note from a value: Clackamas ZDO 1001, Portland 33.475, 33.521 and
33.595 (note-links 2026-12-08).
"""

from __future__ import annotations

from flats.encode.dispositions import digest, notes
from flats.encode.footnotes import FURNITURE, census
from flats.provenance.sections import rules

_PORTLAND = "or/multnomah/portland"


def test_the_clackamas_page_date_is_furniture_but_a_sentence_is_not() -> None:
    assert FURNITURE.search("Last Amended 9/9/2024")
    assert not FURNITURE.search("The plan was Last Amended 9/9/2024 by the Board")


def test_a_last_note_is_not_read_to_the_page_date_under_it() -> None:
    text = "\n".join(
        [
            "Notes:",
            "",
            "       1   First note.",
            "",
            "       4   Subsection 1002.09 also applies to accessory structures.",
            "",
            "                       1001-3",
            "",
            "Last Amended 9/9/2024",
            "",
        ]
    )
    bodies = {b.mark: b.text for b in census(text, layer="x", doc="x.txt").bodies}
    assert "Last Amended" not in bodies["4"]


def test_the_four_chapters_are_cut() -> None:
    assert not {"zdo.1001"} & rules()["or/clackamas/_unincorporated"].uncut
    assert not {"33.475", "33.521", "33.595"} & rules()[_PORTLAND].uncut
    assert {"33.475", "33.521", "33.595"} <= rules()[_PORTLAND].note_reach


def test_the_planting_size_note_keeps_its_ruling_across_the_hyphen_join() -> None:
    """The cut joins "four- inch" to "four-inch"; the ruling follows the new words."""
    plant = [
        n
        for n in notes(_PORTLAND)
        if n.text.startswith("Plant size. Trees must be a minimum") and "33.475" in n.doc
    ]
    assert len(plant) == 1
    assert "four-inch" in plant[0].text
    assert plant[0].state == "dismissed"
    assert digest(plant[0].text) == "f5707f926ce1"


def test_east_corridor_min_far_is_still_under_the_notes_that_close_its_chapter(
    qualified_rows,
) -> None:
    """33.521.220 cites the minimum FAR; the Table 521-1 notes are in 33.521.300."""
    rows = [
        r
        for r in qualified_rows()
        if r.layer == _PORTLAND and r.zone == "CM2" and r.field == "min_far"
    ]
    assert rows
    got = {digest(n.text) for n in rows[0].governing}
    assert {"2c8743e94b62", "f8650dd564bb"} <= got
