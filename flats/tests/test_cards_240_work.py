"""cards-240-work (FOLLOWUPS 240, 2026-12-07): the cards left "open for work,
not reading" after every line of the 240 set was read, built where a field
holds them.

- Milwaukie DMU (19.508.4.A.2.a): frontage occupancy 90 / 75 / 50 by block
  face; faces not typed, so 90 is owed for GREEN and 50 is the floor.
- Cornelius GMU (Ord. 2026-06, 18.75.065 (A)) and CMU (18.60.060 (A)): a
  building share on named streets nothing traces, held for GREEN, floor 0.
- Tigard MUC inside Bridgeport Village (18.620.070.C.1): 50 percent of
  arterial and collector frontages, only inside the plan district.
- Wilsonville OTR (Old Town book): a 6 ft by 6 ft street porch in every
  style, RED by coordinator call (2026-12-07-wilsonville-old-town-porch-red).

Every one only adds a constraint: none can turn a lot GREEN.
"""

from __future__ import annotations

import pytest
import yaml

from flats.provenance.store import ProvenanceStore
from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet

pytestmark = pytest.mark.unit

LOT = {"lot_sqft": 10_000.0}


@pytest.fixture(scope="module")
def rules() -> RuleSet:
    return RuleSet(load_rules())


def _quoted(quote: str) -> list[str]:
    """The lines a ``path#L1,L3-L5`` quote names, as the store holds them."""
    path, _, spans = quote.partition("#")
    text = ProvenanceStore().load(path).text.splitlines()
    out: list[str] = []
    for span in spans.split(","):
        lo, _, hi = span.lstrip("L").partition("-L")
        for n in range(int(lo), int(hi or lo) + 1):
            # The Old Town book is set with no-break spaces; read it as words.
            out.append(" ".join(text[n - 1].split()))
    return out


def _raw(layer: str, zone: str, field: str) -> dict:
    """The field as the rule file writes it, citation and all."""
    with open(f"flats/config/jurisdictions/{layer}.yaml", encoding="utf-8") as fh:
        return yaml.safe_load(fh)["zones"][zone][field]


def _share(rules: RuleSet, layer: str, zone: str, conds: tuple[str, ...]):
    got = rules.resolve(layer, zone, conds, lot=LOT)
    return tuple(
        getattr(got.values.get(name), "value", None)
        for name in ("building_frontage_min_pct", "building_frontage_min_pct_least")
    )


def test_milwaukie_dmu_holds_the_highest_block_face_share_with_the_lowest_as_floor(
    rules: RuleSet,
) -> None:
    layer = "or/clackamas/milwaukie"
    assert _share(rules, layer, "DMU", ("unit_lots", "inside_mapped_use_area")) == (90, 50)
    text = " ".join(_quoted(_raw(layer, "DMU", "building_frontage_min_pct")["quote"]))
    assert "Main Street" in text and "90%" in text
    least = _raw(layer, "DMU", "building_frontage_min_pct_least")["quote"]
    assert "50%" in " ".join(_quoted(least))


@pytest.mark.parametrize(
    ("zone", "conds", "share", "printed"),
    [
        ("GMU", ("unit_lots", "inside_mapped_use_area"), 50, "occupy 50 percent"),
        ("CMU", ("conditional_use",), 100, "occupy the full width"),
    ],
)
def test_cornelius_named_street_share_is_held_never_failed(
    rules: RuleSet, zone: str, conds: tuple[str, ...], share: int, printed: str
) -> None:
    layer = "or/washington/cornelius"
    # The streets are not traced: the floor is what every other street owes.
    assert _share(rules, layer, zone, conds) == (share, 0)
    quote = _raw(layer, zone, "building_frontage_min_pct")["quote"]
    assert printed in " ".join(_quoted(quote))


def test_tigard_bridgeport_share_only_inside_the_plan_district(rules: RuleSet) -> None:
    layer = "or/washington/tigard"
    assert _share(rules, layer, "MUC", ("tigard_bridgeport_village",)) == (50, 0)
    assert _share(rules, layer, "MUC", ()) == (None, None)
    raw = _raw(layer, "MUC", "building_frontage_min_pct")
    assert "minimum of 50% of arterial and collector" in " ".join(_quoted(raw["quote"]))
    # B's carve-out is small form residential, which excludes quads and rowhouses.
    assert "quad, or rowhouse" in " ".join(_quoted(raw["via"]))


def test_wilsonville_old_town_porch_is_owed_in_every_style(rules: RuleSet) -> None:
    got = rules.resolve("or/clackamas/wilsonville", "OTR", (), lot=LOT)
    assert got.values["front_porch_min_depth_ft"].value == 6
    text = _quoted(_raw("or/clackamas/wilsonville", "OTR", "front_porch_min_depth_ft")["quote"])
    assert sum("at least one porch must" in line for line in text) == 3
    assert "three architectural styles" in text[0]


def test_the_old_town_porch_ruling_is_registered_as_a_coordinator_call() -> None:
    with open("flats/config/rulings.yaml", encoding="utf-8") as fh:
        register = yaml.safe_load(fh)
    rows = register if isinstance(register, list) else register.get("rulings", [])
    row = next(r for r in rows if r.get("id") == "2026-12-07-wilsonville-old-town-porch-red")
    assert "COORDINATOR CALL" in row["ruling"]
    assert row["scope"]["city"] == "wilsonville"
