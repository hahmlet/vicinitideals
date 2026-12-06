"""FOLLOWUPS 105 round 6 (2026-11-29): the rows the blindspots-2 reader newly
finds, and the open rows beside a field the screen uses, followed.

Fetched and read:

* Wood Village 210.340/210.350 and 220.340/220.350 (LR and MR yards):
  210.350.B, "The maximum front or rear yard area which may be in hard
  surface is 40%", encoded on LR 7.5 and LR 12 (220.350.B covers one- and
  two-family dwellings only); 350.050 is the purpose line of the one- and
  two-unit article.
* Troutdale 5.010 Accessory Structures, Multnomah 39.3005 Lot of Record, and
  West Linn's Public Works Technical Notes (a 16 ft to 36 ft approach, as
  CDC 48.060 already states).
* West Linn Chapter 28 (the 105 leftover): the River Protection Area where it
  holds an HCA, traced from the city's layers (test_resource_overlays).

The rest are misreads (tables held in the document that cites them, history
notes, footnote marks run onto a section number) or other buildings and paths.
Fairview's Standard Specifications stays open (no public copy).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from flats.provenance.store import ProvenanceStore
from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet

DOCS = Path(__file__).resolve().parents[1] / "provenance" / "docs"
WOOD_VILLAGE = "or/multnomah/wood-village"

FETCHED = (
    (WOOD_VILLAGE, "210.340"),
    (WOOD_VILLAGE, "210.350"),
    (WOOD_VILLAGE, "220.340"),
    (WOOD_VILLAGE, "220.350"),
    (WOOD_VILLAGE, "350.050"),
    ("or/multnomah/troutdale", "5.010.accessory-structures"),
    ("or/multnomah/_unincorporated", "39.3005.lot-of-record"),
    ("or/clackamas/west-linn", "pwds.technical-notes"),
)

RULED = (
    ("or/multnomah/gresham", "Public Works Standards", "read"),
    ("or/multnomah/gresham", "4.0131", "misread"),
    ("or/multnomah/gresham", "9.0100", "read"),
    ("or/multnomah/gresham", "9.08515", "misread"),
    # Wilsonville "Public Works Standards" / read dropped 2026-11-30 (rel16 pack): the
    # ruling went stale when pws-gw stored the standards (rel15 collision 12).
    # West Linn "Public Works Standards" / read dropped 2026-12-05 (rel17 coverage pack): the
    # ruling went stale when cov-clack-a stored pwds.5-street-requirements; it is a READ AND
    # NOT ENCODED comment now.
    ("or/clackamas/west-linn", "58.090", "other_path"),
    ("or/multnomah/fairview", "Standard Specifications for Public Works Construction", "fetch"),
    ("or/washington/_unincorporated", "Table A", "misread"),
    ("or/washington/_unincorporated", "Table B", "misread"),
    # Washington County 408-8.2 / other_path dropped 2026-12-05 (rel17 third pack): holds-misc
    # fetched and read CDC 408 (c36e6608d), so the ruling went stale and is a READ AND NOT
    # ENCODED comment now.
    ("or/washington/king-city", "16.178", "other_building"),
    ("or/multnomah/_unincorporated", "Part 7", "procedure"),
    ("or/multnomah/_unincorporated", "39.7525", "other_building"),
    ("or/multnomah/_unincorporated", "38.0530", "other_path"),
    ("or/multnomah/_unincorporated", "38.7085", "other_path"),
    ("or/multnomah/_unincorporated", "39.7200", "other_path"),
    ("or/multnomah/_unincorporated", "Part 9", "other_path"),
    ("or/multnomah/_unincorporated", "Stormwater Management Manual", "other_path"),
    ("or/multnomah/_unincorporated", "660", "other_path"),
    ("or/multnomah/_unincorporated", "39.3070", "other_path"),
    ("or/multnomah/portland", "140.225", "misread"),
    ("or/washington/tigard", "18.240", "other_building"),
    ("or/washington/tigard", "18.250", "other_building"),
    ("or/washington/tigard", "18.260", "other_building"),
    ("or/washington/sherwood", "16.26", "misread"),
    ("or/washington/sherwood", "16.28", "misread"),
    ("or/washington/sherwood", "16.30", "misread"),
    ("or/washington/sherwood", "16.62", "narrows_only"),
    ("or/multnomah/troutdale", "5.200", "other_building"),
    ("or/washington/cornelius", "18.177", "other_building"),
    ("or/washington/cornelius", "18.75.0550", "misread"),
    ("or/clackamas/milwaukie", "16.66", "misread"),
    # bvt-street-type 2026-11-29: Figure 70.15.15.1 traced (street-typology.geojson).
    ("or/washington/beaverton", "70.15.15.1", "read"),
    ("or/washington/beaverton", "60.61.30", "design"),
    ("or/clackamas/tualatin", "53.410", "narrows_only"),
    ("or", "302.2.4", "design"),
    # Round 7 (2026-11-30): the open rows beside an encoded field, ruled from
    # the citing line. Nothing binding the pod was found; nothing encoded.
    ("or/washington/tigard", "18.220", "other_building"),
    ("or/washington/tigard", "18.290", "other_building"),
    ("or/clackamas/milwaukie", "19.904", "other_building"),
    ("or/multnomah/_unincorporated", "39.7500", "other_building"),
    ("or/multnomah/_unincorporated", "39.7810", "other_building"),
    ("or/multnomah/_unincorporated", "39.7515", "other_building"),
    ("or/multnomah/_unincorporated", "39.7520", "other_building"),
    ("or/multnomah/_unincorporated", "39.7550", "other_building"),
    ("or/multnomah/_unincorporated", "39.7700", "other_building"),
    ("or/multnomah/_unincorporated", "39.8920", "other_building"),
    ("or/multnomah/_unincorporated", "39.3150", "narrows_only"),
    ("or/multnomah/_unincorporated", "2.2.1", "read"),
    ("or/multnomah/_unincorporated", "2.2.4", "read"),
    ("or/washington/sherwood", "16.60.050", "misread"),
    ("or/multnomah/portland", "33.258", "other_path"),
    ("or/washington/cornelius", "Table A", "narrows_only"),
    ("or/clackamas/happy-valley", "16.6", "procedure"),
    # Round 8 (2026-11-30): printed only in table cells, which stale_rulings()
    # now reads.
    ("or/clackamas/tualatin", "34.100", "other_building"),
    ("or/clackamas/tualatin", "34.190", "other_building"),
    # 39.9400 (procedure) left this list 2026-12-03: mult-ch39-xref fetched and
    # cut Part 9, so the target is held and the ruling is retired in the layer
    # (test_crossref_mult_ch39.py).
)

#: Round 7 left these open because the target was not held. Round 8 fetched
#: 19.905 and 39.9445-39.9470 (see FETCHED_ROUND8). Metro Code 3.08.110(E) was
#: the last; the rel16 pack (round 2, 2026-11-30) emptied this list, because
#: credit-ttd-pac (76f36534b, a parallel branch) fetched Metro Code 3.08
#: (or/metro/metro-code.3.08.txt) and ruled 3.08.110 other_path in the county
#: layer (test_crossref_metro.py holds that ruling to its quoted lines).
STILL_OPEN: tuple[tuple[str, str], ...] = ()

#: Round 8 (2026-11-30): fetched, read, and found to hold no standard for the
#: pod. They are noted in the layer, not given a crossref ruling, because a
#: held target no longer dangles.
FETCHED_ROUND8 = (
    ("or/clackamas/milwaukie", "19.905.conditional-uses", ("19.905", "19.905.3", "19.905.9")),
    ("or/multnomah/_unincorporated", "39.future-street-plans", ("39.9465", "39.9470")),
)


@pytest.fixture(scope="module")
def layers():
    return load_rules(strict=True)


@pytest.mark.parametrize(("layer", "doc_id"), FETCHED)
def test_each_fetched_target_is_declared_and_stored(layers, layer: str, doc_id: str) -> None:
    path = layers[layer].document_path(doc_id)
    assert path in layers[layer].documents()
    meta = json.loads((DOCS / (path + ".meta.json")).read_text(encoding="utf-8"))
    assert meta["retrieved"] == "2026-11-29"
    assert len(meta["sha256"]) == 64


@pytest.mark.parametrize(("layer", "ref", "outcome"), RULED)
def test_each_reference_is_ruled_with_its_shape(layers, layer: str, ref: str, outcome: str) -> None:
    assert layers[layer].crossrefs[ref].outcome == outcome


@pytest.mark.parametrize(("layer", "ref"), STILL_OPEN)
def test_round7_unheld_targets_stay_open(layers, layer: str, ref: str) -> None:
    assert ref not in layers[layer].crossrefs


def test_round7_rulings_rest_on_the_quoted_lines() -> None:
    store = ProvenanceStore()

    def said(ref: str) -> str:
        return " ".join(store.quote(ref).split())

    tigard = said("or/washington/tigard/tdc.18.30.definitions.txt#L1041")
    assert "up to three attached dwelling units" in tigard and "rowhouse developments" in tigard
    sherwood = said("or/washington/sherwood/sdc.16.60.yards.txt#L36-L37")
    assert "repealing former" in sherwood and "16.60.050" in sherwood
    muf = said("or/multnomah/_unincorporated/39/39.4717.txt#L4-L5")
    assert "Except as provided in MCC 39.3150" in muf and "19 acres" in muf


def test_wood_village_light_residential_caps_yard_hard_surface_at_40_percent(layers) -> None:
    store = ProvenanceStore()
    # Re-pointed 2026-12-05 (rel17 coverage pack): library-242a stripped the publisher's
    # furniture from the Wood Village section files, so L62 and L56,L62 are now L10 and L1,L9-L11.
    said = " ".join(store.quote(f"{WOOD_VILLAGE}/210/210.350.txt#L10").split())
    assert "The maximum front or rear yard area which may be in hard surface is 40%" in said
    # the multi-residential rule is for one- and two-family dwellings only
    mr = " ".join(store.quote(f"{WOOD_VILLAGE}/220/220.350.txt#L8").split())
    assert "one and two family dwellings" in mr
    rules = RuleSet(layers)
    for zone in ("LR 7.5", "LR 12"):
        for field in ("parking_front_yard_max_pct", "parking_rear_yard_max_pct"):
            assert rules.resolve(WOOD_VILLAGE, zone, ()).get(field) == 40, (zone, field)
            assert layers[WOOD_VILLAGE].zones[zone].values[field].prov.quote == f"{WOOD_VILLAGE}/210/210.350.txt#L1,L9-L11"


@pytest.mark.parametrize(("layer", "doc_id", "refs"), FETCHED_ROUND8)
def test_round8_targets_are_held_and_no_longer_dangle(
    layers, layer: str, doc_id: str, refs: tuple[str, ...]
) -> None:
    from flats.encode.crossrefs import dangling

    path = layers[layer].document_path(doc_id)
    assert path in layers[layer].documents()
    meta = json.loads((DOCS / (path + ".meta.json")).read_text(encoding="utf-8"))
    assert meta["retrieved"] == "2026-11-30"
    live = {d.ref for d in dangling(layers[layer])}
    for ref in refs:
        assert ref not in live, ref
        assert ref not in layers[layer].crossrefs, ref


def test_round8_reads_rest_on_the_quoted_lines() -> None:
    store = ProvenanceStore()

    def said(ref: str) -> str:
        return " ".join(store.quote(ref).split())

    mmc = "or/clackamas/milwaukie/19.905.conditional-uses.txt"
    assert "Type III review" in said(f"{mmc}#L31")
    assert "reasonably compatible" in said(f"{mmc}#L49")
    assert "shall comply with the standards of the base zone" in said(f"{mmc}#L289")
    assert "may be imposed as a condition of approval" in said(f"{mmc}#L295")
    assert "shall consider" in said(f"{mmc}#L363")
    fsp = said("or/multnomah/_unincorporated/39.future-street-plans.txt#L51-L70")
    assert "Recorded by the applicant" in fsp and "revised future street plan" in fsp
    assert "ft" not in fsp.split() and "feet" not in fsp


def test_tualatin_cell_only_rulings_are_seen_through_the_cells(layers) -> None:
    """34.100 and 34.190 are printed only in use-table cells. Without the cells
    the rulings look stale; with them (read lazily) they do not."""
    from flats.encode.crossrefs import stale_rulings

    tualatin = layers["or/clackamas/tualatin"]
    # 2026-11-30 (rel16 pack round 2): flats/mcc-linebreak (5e4ab6ab) reads a
    # reference wrapped after a code abbreviation ("subject to TDC" / "34.190"),
    # so the plain-text pass now sees both and the cells are no longer needed
    # for them. Was: assert {"34.100", "34.190"} <= set(stale_rulings(tualatin, cells={})).
    assert stale_rulings(tualatin, cells={}) == []
    assert stale_rulings(tualatin) == []
