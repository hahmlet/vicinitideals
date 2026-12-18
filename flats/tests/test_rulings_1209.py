"""Steph's rulings of 2026-12-09 (lane rulings-1209) that no other test file
pins: Gresham's large lot subdivision flag (GDC 4.0137) and the register
entries. Wilsonville's corner side yard is pinned in test_lot_width_share.py
and test_wilsonville_village_zone.py; Portland's T release in
test_portland_driveway_corner.py.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
import yaml

from flats.provenance.store import ProvenanceStore

pytestmark = pytest.mark.unit

GRESHAM = "or/multnomah/gresham"
CODE = "GRESHAM-LARGE-LOT-SUBDIVISION"


def _screen(zone: str, lot_sqft: float, jurisdiction: str = GRESHAM):
    from flats.score import relief, slack
    from flats.score.configure import Configuration
    from flats.score.screen import screen
    from flats.tests.test_clear_objective import facts, rules
    from flats.tests.test_round2_rulings import DESIGN, fit

    return screen(
        replace(rules(), jurisdiction=jurisdiction, zone=zone),
        # Gresham reads driveway spacing; cleared here so the lot is GREEN.
        replace(facts(), lot_sqft=lot_sqft, driveway_spacing="clear"),
        DESIGN,
        fit(),
        policy=slack.SlackPolicy(tolerance={"fit_ft": 0.5}),
        relief=relief.load_policy(),
        config=Configuration(),
    )


def test_a_large_ldr_lot_keeps_its_colour_and_carries_the_flag() -> None:
    """Steph 2026-12-09: "Green + a flag", as the Bethany planned-development
    call: screened on the ordinary yards, the flag below the yellow line."""
    from flats.score.flags import Colour, colour_rules, load_registry

    entry = load_registry()[CODE]
    assert entry.severity < colour_rules().yellow_at_severity
    for zone in ("LDR-5", "LDR-7"):
        got = _screen(zone, 9000.0)
        plain = _screen("TR", 9000.0)
        assert got.colour is Colour.green and plain.colour is Colour.green
        assert got.triage == plain.triage
        (flag,) = [f for f in got.flags if f.code == CODE]
        assert flag.by == "GRESHAM_LARGE_LOT"
        assert not [f for f in plain.flags if f.code == CODE]


def test_only_a_lot_the_option_could_have_made_carries_it() -> None:
    # 4.0137 B.2: "The minimum lot size in a large lot subdivision shall be
    # 8,000 square feet" -- a smaller lot cannot be one of its lots.
    assert not [f for f in _screen("LDR-5", 7999.0).flags if f.code == CODE]
    assert [f for f in _screen("LDR-5", 8000.0).flags if f.code == CODE]
    # Another city's LDR-5 (no such option there).
    assert not [f for f in _screen("LDR-5", 9000.0, "or/test/round2").flags if f.code == CODE]


def test_the_flag_cites_the_yards_and_the_reason_has_words() -> None:
    from app.api.routers.ui_flats import _REASON_WORDS
    from flats.score.screen import ZONE_FLAGS

    gresham = {k: v for k, v in ZONE_FLAGS.items() if k[0] == GRESHAM}
    (quote,) = {v[3] for v in gresham.values()}
    text = " ".join(ProvenanceStore().quote(quote).split())
    assert "LARGE LOT SUBDIVISION OPTION" in text
    assert "8,000 square feet" in text
    for printed in ("Interior side: 7.5 feet", "Street side wall: 15 feet", "Rear (no alley): 25 feet"):
        assert printed in text, printed
    assert set(gresham) == {(GRESHAM, "LDR-5"), (GRESHAM, "LDR-7")}
    assert "GRESHAM_LARGE_LOT" in _REASON_WORDS


def test_the_4_0137_card_is_closed_on_the_ruling() -> None:
    from flats.rules.loader import load_rules
    from flats.rules.model import READING_CLOSED

    card = load_rules()[GRESHAM].readings["4.0137.txt#4.0137"]
    assert card.outcome in READING_CLOSED
    assert "2026-12-09-gresham-large-lot-subdivision-green-flag" in card.note


def test_the_three_rulings_are_steph_rulings_dated_today() -> None:
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "config" / "rulings.yaml"
    entries = {e["id"]: e for e in yaml.safe_load(path.read_text(encoding="utf-8"))}
    want = {
        "2026-12-09-wilsonville-corner-side-yard": ("clackamas", "wilsonville", "Use the gentler side yard"),
        "2026-12-09-pdx-t-across-let-through": ("multnomah", "portland", "Let them through"),
        "2026-12-09-gresham-large-lot-subdivision-green-flag": ("multnomah", "gresham", "Green + a flag"),
    }
    for rid, (county, city, choice) in want.items():
        e = entries[rid]
        assert str(e["date"]) == "2026-12-09"
        assert e["scope"]["county"] == county and e["scope"]["city"] == city
        assert choice in e["ruling"] and e["source"].startswith("Steph 2026-12-09")
        assert "COORDINATOR CALL" not in e["ruling"]
    assert entries["2026-12-07-t-intersection-across-held"]["superseded_by"] == "2026-12-09-pdx-t-across-let-through"
