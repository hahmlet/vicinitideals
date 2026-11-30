"""FOLLOWUPS 105 item 6 (2026-11-28): non-binding references, Clackamas side.

The open rows that stand beside no encoded value, most-mentioned first, in
Clackamas unincorporated and its cities (Lake Oswego, switched off, and
Tualatin, worked on the Washington side, excepted). No target is held, so each
is ruled from the sentence that cites it: use-table lines naming another use
(signs, wireless, food carts, cemeteries), procedures, land division, tree
chapters (no tree limit holds a lot, rulings.yaml
2026-11-01-trees-ignored-entered-per-lot), the 1984 history-note numbering
Canby prints everywhere, and the Oregon Fire Code sections the Canby Fire
District guide names, ruled as the state layer rules them. No lot moves.

Two rows that do put ground on the lot stay open as ``fetch``: West Linn
Chapter 32 (the Water Resource Area, a mapped width) and Oregon City 10.32
(traffic sight obstruction, the corpus-wide vision-area gap).
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from flats.rules.loader import load_rules

DOCS = Path(__file__).resolve().parents[1] / "provenance" / "docs" / "or" / "clackamas"
PODS = Path(__file__).resolve().parents[1] / "config" / "pods"

RULED = (
    ("or/clackamas/canby", "16.55", "other_building"),
    ("or/clackamas/canby", "16.21.030", "other_building"),
    ("or/clackamas/canby", "10.3.24", "misread"),
    ("or/clackamas/canby", "503.1.1", "other_path"),
    ("or/clackamas/canby", "903.3.1.3", "other_path"),
    ("or/clackamas/west-linn", "44", "other_building"),
    ("or/clackamas/west-linn", "99", "procedure"),
    ("or/clackamas/west-linn", "85.200", "other_path"),
    # milwaukie 16.32 retired 2026-11-29 (rel14 pack): rel13 holds Chapter 16.32, so the row no longer dangles.
    ("or/clackamas/milwaukie", "19.1005", "procedure"),
    ("or/clackamas/_unincorporated", "819", "other_building"),
    ("or/clackamas/_unincorporated", "1307.07", "procedure"),
    ("or/clackamas/happy-valley", "16.61.030", "procedure"),
    ("or/clackamas/happy-valley", "92", "other_path"),
    ("or/clackamas/sandy", "15.30", "design"),
    ("or/clackamas/oregon-city", "17.20.030", "misread"),
    ("or/clackamas/gladstone", "17.06.155", "misread"),
    ("or/clackamas/estacada", "16.92", "other_building"),
    ("or/clackamas/wilsonville", "6409", "other_building"),
)


@pytest.fixture(scope="module")
def layers():
    return load_rules(strict=True)


def _lines(path: str) -> list[str]:
    return (DOCS / path).read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize(("layer", "ref", "outcome"), RULED)
def test_each_reference_is_ruled_with_its_shape(layers, layer: str, ref: str, outcome: str) -> None:
    ruling = layers[layer].crossrefs[ref]
    assert ruling.outcome == outcome
    assert ruling.closed


def test_ground_bearing_rows_stay_open(layers) -> None:
    # West Linn 32 left the list 2026-11-29 (rel14 pack): rel13 holds Chapter 32, so it no longer
    # dangles; its reading is still to do (rel14 hand-off).
    for layer, ref in (("or/clackamas/oregon-city", "10.32"),):
        ruling = layers[layer].crossrefs[ref]
        assert ruling.outcome == "fetch"
        assert not ruling.closed


def test_canby_garage_standards_reach_only_houses_and_duplexes() -> None:
    text = _lines("canby/cmc.16.21.020.txt")
    assert "apply to single family dwellings, manufactured homes, and two family dwellings" in text[2]


def test_canby_aerial_fire_road_starts_above_every_pod() -> None:
    text = _lines("canby/cfd.conditions-of-construction.txt")
    assert "exceeding 30-feet" in text[233]
    for pod in PODS.glob("*.yaml"):
        height = yaml.safe_load(pod.read_text(encoding="utf-8")).get("height_ft")
        if height is not None:
            assert height <= 30, pod.name


def test_gladstone_17_06_155_is_held_as_17_06_140() -> None:
    # eCode360 print since 2026-11-29 (FOLLOWUPS 218) closes the history note with ")".
    assert "Formerly 17.06.155)" in _lines("gladstone/17.06/17.06.140.txt")[9]


def test_oregon_city_17_20_030_is_a_reserved_heading() -> None:
    assert _lines("oregon-city/17.zoning.txt")[5755].startswith("17.20.020, 17.20.030 Reserved.")
