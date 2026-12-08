"""FOLLOWUPS 105 round 6, second pass (2026-12-07): the open binding
cross-references left on rel17 after the code-library cuts.

Troutdale 8.120.C.5.c.i and Fairview 19.30.040(F)(3)(a) print the state model
code's alley sentence -- a lot "abutting an improved alley (defined as an
alley that meets the jurisdiction's standards for width and pavement)" takes
its access from the alley. Neither city's alley standard is held; by
coordinator call (rulings.yaml 2026-12-07-troutdale-alley-access and
-fairview-alley-access, by analogy with Steph's Wilsonville and Clackamas
alley rulings) every alley lot is sent to its alley. The townhouse paths only
exempt all-alley projects, so the unit-lot answer is false.

Two targets were fetched and are now held: Gladstone 17.42.030 and
Washington County CDC 405.
"""

from __future__ import annotations

import pytest

from flats.encode.load import load_trusted
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import load_rules
from flats.rulings import load as load_rulings

pytestmark = pytest.mark.unit


UNNAMED = "the jurisdiction's standards (unnamed)"

RULED = (
    ("or/multnomah/troutdale", UNNAMED, "narrows_only"),
    ("or/multnomah/fairview", UNNAMED, "narrows_only"),
    ("or/multnomah/_unincorporated", "Table A", "misread"),
    ("or/washington/king-city", "16.124.110", "read"),
    ("or/washington/king-city", "16.114.24", "misread"),
    ("or/multnomah/gresham", "7.0000", "procedure"),
    ("or/multnomah/gresham", "7.0501-7.0512", "read"),
    ("or/clackamas/oregon-city", "402.16.7", "misread"),
    ("or/clackamas/tualatin", "75.140", "misread"),
    ("or/washington/beaverton", "70.20.05.3.1", "read"),
    ("or/washington/beaverton", "70.20.05.4.2", "read"),
    ("or/washington/beaverton", "20.22.45.1", "read"),
    ("or/washington/beaverton", "60.37.10.1", "read"),
    ("or/washington/beaverton", "13", "read"),
    ("or/washington/hillsboro", "Public Works Standards", "read"),
)


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


@pytest.fixture(scope="module")
def layers():
    return load_rules(strict=True)


@pytest.mark.parametrize(("layer", "ref", "outcome"), RULED)
def test_each_reference_is_ruled_with_its_shape(layers, layer: str, ref: str, outcome: str) -> None:
    assert layers[layer].crossrefs[ref].outcome == outcome


@pytest.mark.parametrize(
    ("layer", "zone"),
    [
        ("or/multnomah/troutdale", "MDR"),
        ("or/multnomah/troutdale", "LDR-1"),
        ("or/multnomah/fairview", "R-7.5"),
        ("or/multnomah/fairview", "RM"),
    ],
)
def test_an_alley_lot_takes_its_access_from_the_alley(corpus, layer, zone) -> None:
    one_lot = corpus.resolve(layer, zone, conditions=("abuts_alley",))
    assert one_lot.get("parking_alley_access_required") is True
    # The townhouse path prints no alley-only sentence.
    unit_lots = corpus.resolve(layer, zone, conditions=("abuts_alley", "unit_lots"))
    assert unit_lots.get("parking_alley_access_required") is False


def test_the_alley_reading_is_a_recorded_coordinator_call() -> None:
    by_id = {r.id: r for r in load_rulings()}
    for city in ("troutdale", "fairview"):
        entry = by_id[f"2026-12-07-{city}-alley-access"]
        assert entry.scope.city == city
        assert "Coordinator call" in entry.ruling


@pytest.mark.parametrize(
    "path",
    [
        "or/clackamas/gladstone/17.42/17.42.030.txt",
        "or/washington/_unincorporated/405/405-1.txt",
    ],
)
def test_the_fetched_targets_are_held_and_cut(path) -> None:
    assert ProvenanceStore().exists(path)


def test_cdc_405_names_what_it_keeps_as_open_space() -> None:
    text = ProvenanceStore().load("or/washington/_unincorporated/405/405-1.txt").text
    assert "Density Restricted Lands" in text
    assert "shall be preserved as open space" in text
