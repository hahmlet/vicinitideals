"""Estacada's airport safety overlay hold, released (Steph 2026-12-08,
rulings.yaml ``2026-12-08-estacada-airport-private-use-released``).

EMC 16.54 exists to support "Estacada's public-use airport(s)"
(16.54/16.54.010.txt#L3). The FAA's NASR record (cycle effective
2026-11-26) lists Valley View, OR88, as privately owned and private use, and
Steph released the overlay-204 hold on that listing. What is guarded: the
held listing says private use; no Estacada zone is qualified by the old
fact, no drawn area or condition answers it, and the ruling names the
evidence.
"""

from __future__ import annotations

import pytest
import yaml

from flats.provenance.store import ProvenanceStore
from flats.rules import conditions, loader

pytestmark = pytest.mark.unit

EST = "or/clackamas/estacada"
OLD = "estacada_airport_overlay"
RULING = "2026-12-08-estacada-airport-private-use-released"


@pytest.fixture(scope="module")
def corpus() -> dict:
    return loader.load_rules()


def test_the_held_listing_says_private_use_and_the_purpose_says_public_use() -> None:
    store = ProvenanceStore()
    lines = store.load(f"{EST}/faa.nasr.apt.or88.txt").text.splitlines()
    assert lines[14] == "OWNERSHIP_TYPE_CODE = PR"
    assert lines[15] == "FACILITY_USE_CODE = PR"
    assert "ARPT_ID = OR88" in lines
    purpose = store.load(f"{EST}/16.54/16.54.010.txt").text.splitlines()[2]
    assert "public-use airport" in purpose


def test_no_zone_area_or_condition_holds_the_old_overlay(corpus) -> None:
    city = corpus[EST]
    assert all(a.condition != OLD for a in city.drawn_areas.values())
    text = (loader.CONFIG_ROOT / f"{EST}.yaml").read_text(encoding="utf-8")
    assert f"fact: {OLD}" not in text
    assert OLD not in conditions.CONDITIONS
    assert not (loader.AREAS_ROOT / EST / "asc-airport-overlay-hold.geojson").exists()


def test_the_ruling_is_registered_with_its_evidence() -> None:
    rulings = yaml.safe_load((loader.CONFIG_ROOT.parent / "rulings.yaml").read_text(encoding="utf-8"))
    (entry,) = [r for r in rulings if r["id"] == RULING]
    assert entry["scope"] == {"county": "clackamas", "city": "estacada"}
    assert "faa.nasr.apt.or88.txt#L15-L16" in entry["effect"]
