"""The cross-reference and uncited ledgers' blind spots (FOLLOWUPS 222).

The 2026-11-27 completeness check found four things the ledgers could not see:
a section number wrapped onto the next printed line, a reference inside a
table cell, and a numeric standard printed as prose (with or without a section
number) that nothing cites. Each test is built from the stored text it was
found in.
"""

from __future__ import annotations

from collections import Counter

from flats.encode.crossrefs import _REF, mentions_in
from flats.encode.prose_standards import prose_standards
from flats.provenance.store import ProvenanceStore
from flats.provenance.tables import Cell
from flats.rules.loader import load_rules


def _text(path: str) -> str:
    return ProvenanceStore().text_path(path).read_text(encoding="utf-8")


def test_gresham_table_row_wrapped_onto_the_next_line_is_read():
    """Table 4.0130 "All other uses": seven "See Section" over seven "9.0100"."""
    text = _text("or/multnomah/gresham/4/4.0130.txt")
    lines = text.splitlines()
    assert lines[124].rstrip().endswith("See Section")
    assert lines[125].lstrip().startswith("9.0100")
    # The line-by-line pass alone never saw it.
    assert not any(
        "9.0100" in m.group(0) for n in (124, 125) for m in _REF.finditer(lines[n])
    )
    found = Counter((n, ref) for n, ref, _ in mentions_in(text))
    assert found[(125, "9.0100")] == 7


def test_gresham_prose_wrap_is_read():
    """4.0120: "...provisions of Section" / "10.1700, the standards ..."."""
    found = {(n, ref) for n, ref, _ in mentions_in(_text("or/multnomah/gresham/4/4.0120.txt"))}
    assert (82, "10.1700") in found
    assert (78, "10.0420") in found


def test_a_list_item_after_a_line_ending_in_section_is_not_a_reference():
    text = "The standards of this Section\n10. Fences shall not exceed six feet."
    assert list(mentions_in(text)) == []


def test_a_street_address_after_division_is_not_a_reference():
    """TVFR residential guide lines 14-15, an address under the division name."""
    lines = _text("or/tvfr.2025.residential-guide.txt").splitlines()
    assert lines[13].strip() == "Fire & Life Safety Division"
    assert list(mentions_in("\n".join(lines[13:15]))) == []


def test_sherwood_title_wrapped_onto_the_next_line_is_read():
    """16.94.010 lines 107-108: "unbundled per Title" / "5.36."."""
    text = _text("or/washington/sherwood/16.94/16.94.010.txt")
    assert (107, "5.36") in {(n, r) for n, r, _ in mentions_in(text)}


def test_a_reference_split_across_a_table_cell_is_read():
    """Tualatin 40.200 lines 14-15: "subject to TDC" / "40.220." in one cell."""
    text = _text("or/clackamas/tualatin/40/40.200.txt")
    assert "subject to TDC" in text.splitlines()[13]
    cell = Cell(
        row=(1, 2),
        col=(2, 3),
        text="Permitted housing types subject to TDC 40.220.",
        header=False,
        lines=(14, 15),
    )
    # 2026-11-30 (rel16 pack round 2): flats/mcc-linebreak (5e4ab6ab) pairs a code
    # abbreviation ending a line with the number opening the next, so the line pass
    # now reads 40.220 itself. Was: assert (14, "40.220") not in mentions_in(text).
    assert (14, "40.220") in {(n, r) for n, r, _ in mentions_in(text)}
    assert (14, "40.220") in {(n, r) for n, r, _ in mentions_in(text, [cell])}


def test_a_cell_reference_the_line_pass_already_read_is_not_counted_twice():
    text = "Setbacks see Section 9.0800\nfor all uses"
    cell = Cell(row=(0, 1), col=(0, 1), text="Setbacks see Section 9.0800 for all uses",
                header=False, lines=(1, 2))
    assert [r for _, r, _ in mentions_in(text, [cell])] == ["9.0800"]


def test_a_ratio_read_down_a_cell_is_not_a_section():
    """Tualatin 40.300: "Maximum FAR" over "1.4 to 1" is not TDC-style section 1.4."""
    cell = Cell(row=(0, 1), col=(0, 1), text="Maximum FAR 1.4 to 1", header=False, lines=(1, 2))
    assert list(mentions_in("Maximum FAR\n1.4 to 1", [cell])) == []


def test_west_linn_38030_prose_setback_leaves_the_prose_ledger_once_cited():
    """CDC 38.030.C, 25 ft plus the zone yard from the street centreline. The
    ledger listed it while nothing cited it; rel13 encoded it (8c505258, cited
    38.yards.txt#L27), so it is off the ledger now, and the line it is
    still holds the words (rel14 pack, 2026-11-29)."""
    from flats.provenance.store import ProvenanceStore

    layer = load_rules()["or/clackamas/west-linn"]
    rows = prose_standards(layer)
    assert not [r for r in rows if r.path.endswith("38.yards.txt") and r.line == 27]
    line = ProvenanceStore().text_path("or/clackamas/west-linn/38.yards.txt").read_text(
        encoding="utf-8").splitlines()[26]
    assert "25 feet plus the yard required by the zone" in line
