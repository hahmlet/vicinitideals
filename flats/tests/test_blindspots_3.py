"""The reading-tool blind spots left after blindspots-2 (FOLLOWUPS 232, rank18 section 4).

Re-probed on rel15 against the stored text, most of the list was already
fixed. What still failed, each test built from the stored line it was found in:

* the uncited ledger could not see a measure written in words -- Canby C-R's
  "ten feet where adjoining a residential zone";
* the word cards read the code's own housing entries as "silent" --
  "Dwelling, quadplex", "Townhouse or townhome", "Dwelling, four-family
  (quadplex)" -- because the head noun was read literally as "dwelling";
* Tigard's marked '"Lot width" -' opens "For lots with ..." and was dropped
  as a standard, so its card led with a pointer;
* King City's 16.24.030 land use types sat outside the one range
  ``definitions_at`` could hold, so its townhouse, duplex, triplex,
  fourplex and multi-dwelling entries went unread;
* "the jurisdiction's standards" for an improved alley names no document and
  was not listed as a reference;
* Clackamas Roadway Standards section numbers torn at a column gap
  ("Section 2         95.17.1") were filed as sections that do not exist.
"""

from __future__ import annotations

import pytest

from flats.encode import glossary, words
from flats.encode.crossrefs import mentions_in
from flats.encode.local_definitions import _skipped
from flats.encode.uncited import MEASURE
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import load_rules
from flats.rules.model import CodeDocument

pytestmark = pytest.mark.unit


def _text(path: str) -> str:
    return ProvenanceStore().text_path(path).read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def layers():
    return load_rules()


def _card(layer, term):
    return next(c for c in words.cards(layer) if c.term == term)


# -- uncited: a number written in words ---------------------------------------


def test_canby_c_r_ten_feet_is_a_measure():
    """cmc.16.24.030 L13 "Interior yard: none, except ten feet where adjoining a residential zone"."""
    lines = _text("or/clackamas/canby/cmc.16.24.030.txt").splitlines()
    assert "except ten feet where adjoining" in lines[12]
    assert MEASURE.search(lines[12])
    assert "ten feet where adjoining" in lines[14]
    assert MEASURE.search(lines[14])


@pytest.mark.parametrize(
    "line",
    [
        "C. Driveways that are at least twenty - four feet wide",
        "set back a minimum of one hundred and fifty feet",
        "Topographic contour lines at two-foot intervals",
        "may be exempt for up to two hundred square feet of the building footprint",
    ],
)
def test_word_numbers_with_a_unit_are_measures(line):
    assert MEASURE.search(line)


@pytest.mark.parametrize("line", ["someone feet", "one story", "often feet away", "the owner's lot"])
def test_words_that_are_not_numbers_are_not_measures(line):
    assert not MEASURE.search(line)


# -- word cards: housing entries named by their class noun --------------------


@pytest.mark.parametrize(
    ("layer", "term", "lead"),
    [
        ("or/washington/cornelius", "quadplex", "Dwelling, quadplex"),
        ("or/washington/cornelius", "townhouse", "Dwelling, townhouse"),
        ("or/clackamas/canby", "townhouse", "Dwelling, Townhouse (Common Wall)"),
        ("or/clackamas/gladstone", "quadplex", "Dwelling, four-household or quadplex"),
        ("or/clackamas/happy-valley", "quadplex", "Dwelling, four-family (quadplex)"),
        ("or/clackamas/happy-valley", "setback", "Setback/setback yard"),
        ("or/clackamas/oregon-city", "townhouse", "Townhouse or townhome"),
        ("or/clackamas/west-linn", "quadplex", "Quadplex residential units"),
        ("or/multnomah/_unincorporated", "duplex", "Dwelling (Duplex or Two-Unit)"),
        ("or/multnomah/troutdale", "duplex", "Dwelling, Duplex"),
        ("or/washington/beaverton", "townhouse", "Townhouse Structure"),
        (
            "or/washington/_unincorporated",
            "attached dwelling",
            "Townhouses (or attached dwelling units on separate lots)",
        ),
    ],
)
def test_a_housing_entry_named_by_its_class_noun_defines_the_word(layers, layer, term, lead):
    card = _card(layers[layer], term)
    assert card.standing == "defined"
    assert lead in [d.term for d in card.says]


@pytest.mark.parametrize(
    ("entry", "term"),
    [
        # A kind of building reached only through "or" is not the city defining a building.
        ("Mobile home accessory building or structure", "building"),
        # A parenthetical that qualifies is not a second name.
        ("Ridge line (building)", "building"),
        ("Diameter at Breast Height (DBH)", "building height"),
        ("Street Plug or Reserve Strip", "street"),
        ("Front Yard Setback", "front yard"),
        ("Street, Frontage", "frontage"),
    ],
)
def test_a_heading_that_only_mentions_the_word_does_not_define_it(entry, term):
    assert not words.headed(entry, term)


def test_one_heading_naming_two_things_names_both():
    assert words.headed("Dwelling, four-household or quadplex", "quadplex")
    assert words.headed("Landscaping or Landscaped", "landscaping")
    assert words.headed("Street, Road or Highway", "street")


# -- glossary: Tigard's marked lot width ---------------------------------------


def test_tigard_marked_lot_width_opening_with_for_is_read(layers):
    """18.30.020 L542-L543: '"Lot width" -' over "For lots with straight front lot lines, ..."."""
    lines = _text("or/washington/tigard/18.30/18.30.020.txt").splitlines()
    assert lines[541].strip() == '"Lot width" -'
    assert lines[542].startswith("For lots with straight front lot lines")
    entries = {
        e.term: e for c in glossary.read_all(layers["or/washington/tigard"]) for e in c.entries
    }
    assert entries["Lot width"].text.startswith("For lots with straight front lot lines")
    card = _card(layers["or/washington/tigard"], "lot width")
    assert card.says[0].term == "Lot width"


# -- King City: two glossaries in one chapter ---------------------------------


def test_king_city_land_use_types_are_read(layers):
    """kcc.16.24.definitions L1209-L1214: "Dwelling, single-family attached" ... "Also
    referred to as a townhome or townhouse."."""
    lines = _text("or/washington/king-city/kcc.16.24.definitions.txt").splitlines()
    assert lines[1208].startswith('"Dwelling, single-family attached" means')
    assert lines[1213].strip() == "referred to as a townhome or townhouse."
    layer = layers["or/washington/king-city"]
    chapters = glossary.read_all(layer)
    assert len(chapters) == 2
    assert all(c.read_whole for c in chapters)
    card = _card(layer, "townhouse")
    assert card.standing == "defined"
    assert card.says[0].cite.endswith("kcc.16.24.definitions.txt#L1209")
    for term in ("duplex", "triplex", "quadplex", "multifamily"):
        assert _card(layer, term).standing == "defined", term


def test_definitions_at_holds_several_ranges():
    doc = CodeDocument(
        id="x.defs", title="X", url="https://example.org",
        definitions_at="L20-L1117, L1119-L1512 by category",
    )
    assert doc.definition_spans == ((20, 1117), (1119, 1512))
    assert doc.spans_by_category == frozenset({(1119, 1512)})
    with pytest.raises(ValueError):
        CodeDocument(
            id="x.defs", title="X", url="https://example.org",
            definitions_at="L20-L1117, L1000-L1512",
        )


def test_local_definitions_skip_every_declared_range():
    assert _skipped((20, 30), 25)
    assert not _skipped((20, 30), 31)
    assert _skipped(((20, 30), (40, 50)), 45)
    assert not _skipped(((20, 30), (40, 50)), 35)
    assert not _skipped(None, 1)


# -- crossrefs: a standard pointed at and never named --------------------------


@pytest.mark.parametrize(
    ("path", "line"),
    [
        ("or/multnomah/fairview/19.30/19.30.040.txt", 147),
        ("or/multnomah/troutdale/8/8.120.txt", 72),
    ],
)
def test_the_jurisdictions_standards_is_an_open_reference(path, line):
    text = _text(path)
    assert "jurisdiction's standards" in text.splitlines()[line - 1]
    found = {(n, ref) for n, ref, _ in mentions_in(text)}
    assert (line, "the jurisdiction's standards (unnamed)") in found


@pytest.mark.parametrize(
    ("path", "line", "torn", "whole"),
    [
        ("or/clackamas/_unincorporated/roadway.295.txt", 220, "95.17.1", "295.17.1"),
        ("or/clackamas/_unincorporated/roadway.295.txt", 223, "95.18.1", "295.18.1"),
        ("or/clackamas/_unincorporated/roadway.225.txt", 23, "50.6.4", "250.6.4"),
    ],
)
def test_a_section_number_torn_at_a_column_gap_is_healed(path, line, torn, whole):
    # Clackamas Roadway Standards: "per Section 2         95.17.1" is 295.17.1.
    text = _text(path)
    stored = text.splitlines()[line - 1]
    assert "Section " + whole[0] in stored and torn in stored
    refs = {ref for n, ref, _ in mentions_in(text) if n == line}
    assert whole in refs and torn not in refs
