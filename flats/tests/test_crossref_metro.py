"""FOLLOWUPS 105 (2026-11-30): Clackamas ZDO 1007's pointer to Metro Code
3.08.110(E), fetched and read.

ZDO 1007 bases "Intersection spacing and access control" on Metro Code
3.08.110(E). That subsection reaches only residential or mixed-use development
of five or more acres that constructs a new street; subsection F hands smaller
new-street sites to the county's own standards. A fourplex on an existing lot
builds no street, so the row closes as a branch FLATS never takes.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from flats.encode.crossrefs import dangling
from flats.provenance.sources import Authority, authority_for
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import load_rules

DOCS = Path(__file__).resolve().parents[1] / "provenance" / "docs"
CLACKAMAS = "or/clackamas/_unincorporated"
METRO = "or/metro/metro-code.3.08.txt"
URL = "https://www.oregonmetro.gov/sites/default/files/2025-11/regional-transportation-functional-plan.pdf"


@pytest.fixture(scope="module")
def layers():
    return load_rules(strict=True)


def test_metro_3_08_is_stored_from_an_official_source() -> None:
    meta = json.loads((DOCS / (METRO + ".meta.json")).read_text(encoding="utf-8"))
    assert meta["url"] == URL
    assert len(meta["sha256"]) == 64
    assert authority_for(URL) is Authority.official


def test_3_08_110_e_reaches_only_five_acre_new_street_development() -> None:
    store = ProvenanceStore()
    said = " ".join(store.quote(f"{METRO}#L210-L213").split())
    assert "five or more acres involves construction of a new street" in said
    small = " ".join(store.quote(f"{METRO}#L264-L268").split())
    assert "less than five acres" in small and "new streets" in small


def test_zdo_1007_pointer_to_metro_is_ruled_and_closed(layers) -> None:
    pointer = " ".join(ProvenanceStore().quote(f"{CLACKAMAS}/zdo.1007.txt#L9").split())
    assert "Subsection 3.08.110(E) of the Metro Code" in pointer
    assert layers[CLACKAMAS].crossrefs["3.08.110"].outcome == "other_path"
    row = {d.ref: d for d in dangling(layers[CLACKAMAS])}["3.08.110"]
    assert row.ruled and row.outcome == "other_path"
