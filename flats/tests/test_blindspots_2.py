"""The reading tools' blind spots the 18-place completeness check found (FOLLOWUPS 232).

The cross-reference ledger missed references printed with no keyword, names
with no number, Parts, a second number after "and"; it counted a publisher's
navigation and a redline's run-together numbers as references. The uncited
ledger missed a bare "50'" and lines beside a citation of another field. The
glossary missed Canby's one-section-per-file chapter, Tigard's marked
"Building height", Multnomah's "Building Height –" and its "Street – See
road"; the word cards led with the wrong entry. Config notes denied encoding
things that were encoded. Each test is built from the stored text it was
found in.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from flats.encode import glossary, words
from flats.encode.config_notes import audit, false_notes
from flats.encode.crossrefs import (
    _bare_refs,
    _named_heads,
    _run_together,
    _unchromed,
    chrome,
    mentions_in,
    own_numbers,
)
from flats.encode.uncited import MEASURE
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import load_rules

pytestmark = pytest.mark.unit


def _text(path: str) -> str:
    return ProvenanceStore().text_path(path).read_text(encoding="utf-8")


def _refs(text: str, own=frozenset()) -> set[tuple[int, str]]:
    return {(n, ref) for n, ref, _ in mentions_in(text, (), own)}


# -- crossrefs: forms no branch read -----------------------------------------


def test_wood_village_see_section_is_read():
    """210.320 L69 "Maximum Height (See 210.340)": a keyword-less two-group number."""
    text = _text("or/multnomah/wood-village/210.320.txt")
    assert "(See 210.340)" in text.splitlines()[68]
    found = _refs(text)
    assert (69, "210.340") in found
    assert (80, "210.350") in found


def test_wood_village_navigation_is_not_read():
    """municipal.codes prints the neighbours as links at the head and the foot."""
    text = _text("or/multnomah/wood-village/230.315.txt")
    lines = text.splitlines()
    assert lines[125].strip() == "230.310 230.315 230.320"
    skip = chrome(lines)
    assert 0 in skip and 125 in skip
    assert _unchromed(text)[125] == ""
    own = frozenset({("230", 3)})
    assert not any(n == 126 for n, _ in _refs(text, own))


def test_king_city_bare_chapter_numbers_in_its_table_are_read():
    """Kingston Terrace's table: "Floodplain and Drainage Hazard Area 16.140 Applies."."""
    text = _text("or/washington/king-city/kcc.16.114.kingston-terrace.txt")
    lines = text.splitlines()
    assert lines[73].strip() == "Floodplain and Drainage Hazard Area 16.140 Applies."
    own = frozenset({("16", 3), ("16", 2)})
    found = _refs(text, own)
    assert (74, "16.140") in found
    assert (67, "16.128") in found
    # "Only Sections 16.80, 16.82, 16.84.060, and 16.114": every one in the list.
    assert {(61, "16.80"), (61, "16.82"), (61, "16.114")} <= found


def test_a_bare_number_is_only_read_in_the_codes_own_numbering():
    own = own_numbers(["16.114", "16.140.010"])
    assert own == frozenset({("16", 3)})
    assert [n for _, n in _bare_refs("Tree Removal 16.128 Applies.", own)] == ["16.128"]
    # Not a measurement, a page number, a table, an amount or a page head.
    assert list(_bare_refs("a 16.500 feet setback", own)) == []
    assert list(_bare_refs("Table 16.114 below", own)) == []
    assert list(_bare_refs("6.22 to 14.52 or 18.15 units per acre", frozenset({("6", 2)}))) == []
    assert list(_bare_refs("c.    11.01 or larger.", frozenset({("11", 2)}))) == []
    assert list(_bare_refs("6.605        TROUTDALE DEVELOPMENT CODE", frozenset({("6", 3)}))) == []
    assert list(_bare_refs("Oregon City Supp. No. 42 402 . 16.18", frozenset({("16", 2)}))) == []


def test_multnomah_second_number_after_and_is_read():
    """39.4990 L3: "MCC 39.3140(B) and 39.4910(A) and (B)"."""
    found = _refs(_text("or/multnomah/_unincorporated/39/39.4990.txt"))
    assert (3, "39.3140") in found
    assert (3, "39.4910") in found


def test_a_list_turning_to_state_law_is_not_followed():
    text = "regulated under ORS Chapter 431 and ORS 433.010, 433.045 and 433.106."
    assert {ref for _, ref in _refs(text)} <= {"431"}


def test_multnomah_part_of_this_chapter_is_read_and_answered_by_its_first_line():
    found = {
        (n, ref, cap)
        for n, ref, cap in mentions_in(_text("or/multnomah/_unincorporated/39.lr-5.txt"))
    }
    assert (199, "Part 7", "Part 7") in found
    heads = _named_heads(_text("or/multnomah/_unincorporated/39.2000.definitions.txt").splitlines())
    assert "Part 2" in heads
    # 39.4990 ends where the next Part begins; that heading is not 39.4990's Part.
    assert "Part 5" not in _named_heads(_text("or/multnomah/_unincorporated/39/39.4990.txt").splitlines())


def test_named_documents_are_read():
    fairview = _text("or/multnomah/fairview/19.162/19.162.020.txt")
    assert ("Standard Specifications for Public Works Construction") in {
        ref for n, ref in _refs(fairview) if n == 201
    }
    cornelius = _refs(_text("or/washington/cornelius/18.95/18.95.010.txt"))
    assert (23, "Table A") in cornelius
    cws = _refs(_text("or/washington/cornelius/17.05/17.05.030.txt"))
    assert (154, "Clean Water Services Design and Construction Standards") in cws


def test_multnomah_general_provisions_wrapped_over_a_line_is_read():
    """MR-4 L5-L7: "...the Urban" / "Medium and High Density Residential Base" / "zones General Provisions apply."."""
    found = _refs(_text("or/multnomah/_unincorporated/39.mr-4.txt"))
    assert (6, "Medium and High Density Residential Base Zones General Provisions") in found


def test_a_sentence_that_opens_with_a_name_is_not_its_title():
    """39.4968 L5 opens with the name in a sentence; the provisions are held nowhere."""
    lines = _text("or/multnomah/_unincorporated/39/39.4968.txt").splitlines()
    assert lines[4].startswith("Medium and High Density Residential Base zones General Provisions")
    assert _named_heads(lines) == set()
    assert "Public Works Standards" in _named_heads(["Public Works Standards"])


def test_a_lettered_table_with_a_number_is_not_a_lettered_table():
    assert _refs("listed in Table C 102.1.") == set()


def test_sherwood_table_of_contents_resolves_to_the_held_chapter():
    """sdc.16.58 L153-L155 list 16.60.010-030; 16.60 is held (sdc.16.60.yards)."""
    found = _refs(_text("or/washington/sherwood/sdc.16.58.vision-clearance.txt"))
    assert (153, "16.60.010") in found
    assert ProvenanceStore().text_path("or/washington/sherwood/sdc.16.60.yards.txt").exists()


def test_johnson_city_breadcrumb_is_not_a_reference():
    """ors.197a.420 L17 "Title 19" is oregonlaws.org's breadcrumb."""
    lines = _text("or/clackamas/johnson-city/ors.197a.420.txt").splitlines()
    assert lines[16].strip() == "Title 19"
    assert 16 in chrome(lines)
    assert not any(ref == "19" for _, ref in _refs("\n".join(lines)))


@pytest.mark.parametrize(
    "ref",
    ["18.75.04550", "18.75.060065", "18.75.06", "18.75.0605", "18.75.050055", "18.75.04565"],
)
def test_cornelius_redline_numbers_run_together_are_held_sections(ref):
    ids = {"18.75.045", "18.75.050", "18.75.055", "18.75.060", "18.75.065"}
    assert _run_together(ref, ids, set())


def test_a_redline_number_that_is_no_section_is_not_excused():
    assert not _run_together("18.75.07080", {"18.75.045", "18.75.050"}, set())


# -- uncited: bare figures ----------------------------------------------------


def test_a_bare_foot_mark_and_percent_are_measures():
    """Canby cmc.16.10.070 L267 "Neighborhood Route 50' (1)(3) 10'"; Fairview row 16 "65%"."""
    line = _text("or/clackamas/canby/cmc.16.10.070.txt").splitlines()[266]
    assert "50'" in line
    assert MEASURE.search(line)
    assert MEASURE.search("16. Maximum Impervious Area Coverage 65% 65% 65% 65% 70%")
    assert not MEASURE.search("the owner's lot")


# -- glossary and word cards ------------------------------------------------


@pytest.fixture(scope="module")
def layers():
    return load_rules()


def _entries(layer) -> dict[str, glossary.Entry]:
    return {e.term: e for ch in glossary.read_all(layer) for e in ch.entries}


def test_canby_definitions_stored_one_section_per_file_are_one_chapter(layers):
    chapters = glossary.read_all(layers["or/clackamas/canby"])
    chapter = next(c for c in chapters if c.doc == "or/clackamas/canby/cmc.16.04")
    assert len(chapter.entries) > 100
    terms = {e.term for e in chapter.entries}
    assert {"Lot width", "Height of building"} <= terms


def test_tigard_marked_building_height_is_read(layers):
    """18.30.020 L112 '"Building height" -' over "The exterior vertical measurement"."""
    entry = _entries(layers["or/washington/tigard"])["Building height"]
    assert entry.line == 112
    assert entry.text.startswith("The exterior vertical measurement of a building")


def test_multnomah_dashed_term_and_pointer_are_read(layers):
    layer = layers["or/multnomah/_unincorporated"]
    assert _entries(layer)["Building Height"].line == 210
    pointers = {p.term: p.text for c in glossary.read_all(layer) for p in c.pointers}
    assert pointers["Street"] == "road"


def _card(layer, term):
    return next(c for c in words.cards(layer) if c.term == term)


@pytest.mark.parametrize(
    ("layer", "term", "lead"),
    [
        ("or/washington/tigard", "building height", "Building height"),
        ("or/clackamas/wilsonville", "building height", "Building or Structure Height"),
        ("or/clackamas/wilsonville", "attached dwelling", "Dwelling Unit, Attached"),
        ("or/clackamas/sandy", "density", "Density, net"),
        ("or/clackamas/sandy", "story", "Story"),
        ("or/multnomah/_unincorporated", "building height", "Building Height"),
        ("or/multnomah/_unincorporated", "street", "Street - see Road"),
        ("or/clackamas/canby", "lot width", "Lot width"),
    ],
)
def test_word_card_leads_with_the_right_entry(layers, layer, term, lead):
    card = _card(layers[layer], term)
    assert card.standing == "defined"
    assert card.says[0].term == lead


def test_wilsonville_frontage_is_silent_not_defined_by_a_street(layers):
    """4.001 has "Street, Frontage" and "Building Frontage Width": neither is frontage."""
    card = _card(layers["or/clackamas/wilsonville"], "frontage")
    assert card.standing == "silent"
    assert not words.headed("Street, Frontage", "frontage")
    assert words.headed("Site Frontage", "frontage")
    assert not words.headed("Diameter at Breast Height (DBH)", "building height")


# -- config notes -----------------------------------------------------------


def test_no_config_note_denies_what_its_file_encodes():
    assert [str(hit) for hit in audit()] == []


def test_a_note_denying_a_set_field_is_caught(tmp_path: Path):
    path = tmp_path / "jurisdictions" / "or" / "x" / "town.yaml"
    path.parent.mkdir(parents=True)
    path.write_text(
        "label: Town\n"
        "defaults:\n"
        "  # NOT ENCODED: front_lot_line_through. The code says lowest class.\n"
        "  front_lot_line_through:\n"
        "    value: both\n"
        "  # NOT ENCODED: `max_height_ft`, which this scope does not set.\n"
        "zones:\n"
        "  R-1:\n"
        "    # The 10 ft relief is not encoded here.\n"
        "    min_lot_width_ft:\n"
        "      value: 50\n"
        "clear_vision:\n"
        "  corner: {status: read}\n"
        "# NOT ENCODED: vision clearance (18.930), a 30 ft triangle.\n"
        "# (Until 2026-11-29 this said clear vision was NOT ENCODED.)\n",
        encoding="utf-8",
    )
    hits = sorted((h.line, h.field, h.scope) for h in false_notes(path))
    assert hits == [(3, "front_lot_line_through", "defaults"), (14, "clear_vision", "file")]


def test_a_note_value_is_read_too(tmp_path: Path):
    """Tualatin's clear-vision row: "The 200 ft Table 75-1 spacing is not checked."."""
    path = tmp_path / "jurisdictions" / "or" / "clackamas" / "tualatin.yaml"
    path.parent.mkdir(parents=True)
    path.write_text(
        "label: Tualatin\n"
        "clear_vision:\n"
        "  corner:\n"
        "    note: Local street 10 ft. The 200 ft Table 75-1 spacing is\n"
        "      not checked.\n",
        encoding="utf-8",
    )
    assert [h.field for h in false_notes(path)] == ["driveway_spacing.yaml"]
