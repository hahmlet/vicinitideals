"""West Linn's landscaped strip between parking and the street (cards-clack-2,
2026-11-30).

CDC 54.020(B)(3)(h): "A parking, loading, or service area which abuts a street
shall be set back from the right-of-way line by perimeter landscaping in the
form of a landscaped strip at least 10 feet in width"
(or/clackamas/west-linn/54.landscaping.txt#L61); (i) widens it to 15 feet
where parking lot is over half the main street's frontage (#L69). Which street
is the main one, and the court's share of it, are not measured, so the 15 is
held on every street line (conservative). (B)(3) reaches "residential uses
(non-single-family)" (#L45), the reach of the five-foot strip the layer
already holds: the quadplex on one lot, not the four unit lots. Quadfit's
footprints.yaml carries it to the site plan, with no path, so on every West
Linn lot -- the stricter side.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet

pytestmark = pytest.mark.unit

WL = "or/clackamas/west-linn"
ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / "flats" / "provenance" / "docs"


@pytest.fixture(scope="module")
def corpus() -> RuleSet:
    return RuleSet(load_rules())


@pytest.mark.parametrize("zone", ["R-10", "R-7", "R-4.5", "R-3", "R-2.1", "MU"])
def test_the_one_lot_pod_keeps_its_parking_15_ft_off_the_street(corpus: RuleSet, zone: str) -> None:
    assert corpus.resolve(WL, zone, ()).get("parking_street_setback_ft") == 15


def test_unit_lots_are_single_family_and_not_asked(corpus: RuleSet) -> None:
    assert corpus.resolve(WL, "R-4.5", ("unit_lots",)).get("parking_street_setback_ft") is None


def test_the_quote_is_the_printed_strip_and_its_widening(corpus: RuleSet) -> None:
    value = corpus.layers[WL].defaults["parking_street_setback_ft"]
    path, spans = value.prov.quote.split("#")
    lines = (STORE / path).read_text(encoding="utf-8").splitlines()
    said: list[str] = []
    for s in spans.split(","):
        first, _, last = s.replace("L", "").partition("-")
        said += lines[int(first) - 1 : int(last or first)]
    text = chr(10).join(said)
    assert "Parking area landscaping" in text and "residential uses (non-single-family)" in text
    assert "landscaped strip at least 10 feet in width" in text
    assert "shall be increased to 15 feet in width" in text


def test_quadfit_carries_the_same_figure_to_the_site_plan() -> None:
    import yaml

    data = yaml.safe_load((ROOT / "Lot Analysis" / "quadfit" / "config" / "footprints.yaml").read_text(encoding="utf-8"))

    def blocks(node):
        if isinstance(node, dict):
            if isinstance(node.get("west_linn"), dict) and "approach_min_ft" in node["west_linn"]:
                yield node["west_linn"]
            for child in node.values():
                yield from blocks(child)

    (driveway,) = list(blocks(data))
    assert driveway["parking_street_setback_ft"] == 15
