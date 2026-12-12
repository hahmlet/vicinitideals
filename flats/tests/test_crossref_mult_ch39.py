"""mult-ch39-xref (2026-12-03): the last six Multnomah Chapter 39 references.

MCC 39.1160 (appeals), 39.6850 (dark sky lighting), 39.6900 (emergency
response), 39.7000-39.7035 (conditional uses) and the Land Division Ordinance
range 39.9000-39.9700 were cited by the district chapters and not held. They
are now fetched, cut into section files at intake (FOLLOWUPS 242) and read.
None states a distance or an area the pod can miss on an existing lot, so
nothing is encoded; the reading notes sit on the layer's `code:` entries.

The references one layer below them (appeal procedure, Type III procedure,
ORS 92 and 197, mining criteria, land division variances, the legalization
access standard) are ruled from their citing sentences.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from flats.provenance.sections import splits
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import load_rules

DOCS = Path(__file__).resolve().parents[1] / "provenance" / "docs"
LAYER = "or/multnomah/_unincorporated"

#: Each new document and the sections it must be cut into.
FETCHED = (
    ("39.1160.appeals", ("39.1160",)),
    ("39.lighting-emergency", ("39.6850", "39.6900")),
    ("39.conditional-uses", ("39.7000", "39.7005", "39.7015", "39.7025", "39.7030", "39.7035")),
    ("39.land-divisions", ("39.9000", "39.9015", "39.9020", "39.9055", "39.9440")),
    ("39.land-division-standards", ("39.9500", "39.9510", "39.9525", "39.9650", "39.9700")),
)

TARGETS = ("39.1160", "39.6850", "39.6900", "39.7000", "39.9000", "39.9700")

#: Rulings on targets that Part 9 now holds, retired the same day.
RETIRED = ("39.9200", "39.9300", "39.9400", "39.9610")

RULED = (
    ("39.1140", "procedure"),
    ("39.1145", "procedure"),
    ("39.1150", "procedure"),
    ("39.1225", "procedure"),
    ("39.1105", "procedure"),
    ("39.1185", "procedure"),
    ("39.7315", "other_building"),
    ("39.8200", "other_path"),
    ("29.004", "other_path"),
    ("92", "other_path"),
    ("197", "other_path"),
)


@pytest.fixture(scope="module")
def layer():
    return load_rules(strict=True)[LAYER]


@pytest.mark.parametrize(("doc_id", "sections"), FETCHED)
def test_each_target_is_declared_stored_and_cut(layer, doc_id: str, sections: tuple[str, ...]) -> None:
    path = layer.document_path(doc_id)
    assert path in layer.documents()
    meta = json.loads((DOCS / (path + ".meta.json")).read_text(encoding="utf-8"))
    assert meta["retrieved"] == "2026-12-03"
    assert (DOCS / (path + ".pages.json")).is_file()
    cut = splits(ProvenanceStore())[path]
    numbers = {s.number for s in cut.sections}
    for number in sections:
        assert number in numbers, (doc_id, number)
        assert (DOCS / LAYER / "39" / f"{number}.txt").is_file(), number


def test_the_six_targets_no_longer_dangle(layer) -> None:
    from flats.encode.crossrefs import dangling

    live = {d.ref for d in dangling(layer)}
    for ref in TARGETS + RETIRED:
        assert ref not in live, ref
        assert ref not in layer.crossrefs, ref


@pytest.mark.parametrize(("ref", "outcome"), RULED)
def test_second_layer_rows_are_ruled_with_their_shape(layer, ref: str, outcome: str) -> None:
    assert layer.crossrefs[ref].outcome == outcome


def test_the_readings_rest_on_the_quoted_lines() -> None:
    store = ProvenanceStore()

    def said(ref: str) -> str:
        return " ".join(store.quote(f"{LAYER}/{ref}").split())

    assert "Appeals of any decisions of the county" in said("39/39.1160.txt#L1-L5")
    lighting = said("39/39.6850.txt#L27-L33")
    assert "fully shielded" in lighting and "contained within the boundaries of the Lot of Record" in lighting
    # Its one number is a trigger (an enlargement over 400 square feet), not a distance on the lot.
    assert "400 square feet of ground coverage" in said("39/39.6850.txt#L27")
    assert "Responses to an emergency/disaster event are allowed in all base zones" in said("39/39.6900.txt#L1-L5")
    assert "Type III decisions in MCC 39.1105 through 39.1240" in said("39/39.7005.txt#L2-L4")
    assert "Is consistent with the character of the area" in said("39/39.7015.txt#L7")
    assert "may attach conditions" in said("39/39.7010.txt#L3-L4")
    assert "design review approval under MCC 39.8000 through 39.8050" in said("39/39.7025.txt#L2-L3")
    assert "Single family residences" in said("39/39.7030.txt#L3-L5")
    assert "subdivision and partitioning of all land" in said("39/39.9015.txt#L2")
    assert "Every land division proposal" in said("39/39.9500.txt#L4")
    assert "No development permit shall be issued" in said("39/39.9020.txt#L5")
    assert "tax lot solely for assessment" in said("39/39.9700.txt#L82-L83")
    assert "Private Road means a private accessway" in said("39/39.9055.txt#L30")
    assert "maximum length of 300 feet" in said("39/39.9525.txt#L5-L6")
    # The citing sentences the notes name.
    assert "MCC 39.6850" in said("39.sec.txt#L1257-L1260")
    assert "accessway created under MCC 39.9000 through 39.9700" in said("39/39.4830.txt#L19")
    assert "pre-existing structure" in said("39/39.4830.txt#L19")
