"""Gladstone 17.44's flat-roof ban and the undefined word "multifamily"
(coordinator call 2026-12-18, rulings.yaml
2026-12-18-gladstone-multifamily-five-plus): in C-2, C-3 and MR a quadplex goes
through design review, which brings in 17.44, whose 17.44.022 bars flat roofs
on "New multifamily buildings". Read as five or more (17.06.141), the ban does
not reach the pod, so the lot keeps its colour and carries
GLADSTONE-MULTIFAMILY-FLAT-ROOF below the yellow line (Steph 2026-10-15).
"""

from __future__ import annotations

from dataclasses import replace

import pytest
import yaml

from flats.provenance.store import ProvenanceStore

pytestmark = pytest.mark.unit

GLADSTONE = "or/clackamas/gladstone"
CODE = "GLADSTONE-MULTIFAMILY-FLAT-ROOF"
RULING = "2026-12-18-gladstone-multifamily-five-plus"


def _screen(zone: str, jurisdiction: str = GLADSTONE, lot_sqft: float = 9000.0):
    from flats.score import relief, slack
    from flats.score.configure import Configuration
    from flats.score.screen import screen
    from flats.tests.test_clear_objective import facts, rules
    from flats.tests.test_round2_rulings import DESIGN, fit

    return screen(
        replace(rules(), jurisdiction=jurisdiction, zone=zone),
        replace(facts(), lot_sqft=lot_sqft, driveway_spacing="clear"),
        DESIGN,
        fit(),
        policy=slack.SlackPolicy(tolerance={"fit_ft": 0.5}),
        relief=relief.load_policy(),
        config=Configuration(),
    )


def test_a_design_review_zone_keeps_its_colour_and_carries_the_flag() -> None:
    from flats.score.flags import Colour, colour_rules, load_registry

    entry = load_registry()[CODE]
    assert entry.severity < colour_rules().yellow_at_severity
    plain = _screen("R5")
    assert plain.colour is Colour.green
    assert not [f for f in plain.flags if f.code == CODE]
    for zone in ("C2", "C3", "MR"):
        got = _screen(zone)
        assert got.colour is Colour.green, zone
        assert got.triage == plain.triage, zone
        (flag,) = [f for f in got.flags if f.code == CODE]
        assert flag.by == "GLADSTONE_MULTIFAMILY_ROOF"
    # Every lot, whatever its size: the doubt is the word, not the lot.
    assert [f for f in _screen("C3", lot_sqft=1000.0).flags if f.code == CODE]


def test_no_other_zone_or_city_carries_it() -> None:
    # R-5 and R-7.2 exempt middle housing from design review (17.80.021(1),
    # 17.06.149); another city's C3 is not Gladstone's.
    for zone in ("R5", "R10", "C1", "LI"):
        assert not [f for f in _screen(zone).flags if f.code == CODE], zone
    assert not [f for f in _screen("C3", "or/test/round2").flags if f.code == CODE]


def test_the_flag_cites_the_ban_and_the_reason_has_words() -> None:
    from app.api.routers.ui_flats import _REASON_WORDS
    from flats.score.screen import ZONE_FLAGS

    gladstone = {k: v for k, v in ZONE_FLAGS.items() if k[0] == GLADSTONE}
    assert set(gladstone) == {(GLADSTONE, z) for z in ("C2", "C3", "MR")}
    (quote,) = {v[3] for v in gladstone.values()}
    text = " ".join(ProvenanceStore().quote(quote).split())
    assert "New multifamily buildings" in text
    assert "Flat roofs shall not be permitted" in text
    words = _REASON_WORDS["GLADSTONE_MULTIFAMILY_ROOF"]
    assert "applies if 'multifamily' covers a fourplex (undefined term; read as 5+)" in words


def test_the_definitions_hold_five_and_four_apart() -> None:
    text = " ".join(
        ProvenanceStore().quote(f"{GLADSTONE}/17.06.definitions.txt#L299-L304,L333-L336").split()
    )
    assert "five or more households" in text
    assert "four attached or detached dwelling units on a single lot" in text


def test_the_ruling_is_a_coordinator_call_steph_may_overrule() -> None:
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "config" / "rulings.yaml"
    entries = {e["id"]: e for e in yaml.safe_load(path.read_text(encoding="utf-8"))}
    e = entries[RULING]
    assert e["scope"]["county"] == "clackamas" and e["scope"]["city"] == "gladstone"
    assert e["scope"]["zones"] == ["C2", "C3", "MR"]
    assert e["ruling"].startswith("COORDINATOR CALL") and "Steph may overrule" in e["ruling"]
    assert e["source"].startswith("coordinator call")
    assert "go RED" in e["effect"]
