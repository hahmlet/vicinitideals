"""The cards-clack re-read (2026-11-30): standards found on the older lines of
the FOLLOWUPS 240 mixed cards, state OAR and Clackamas.

West Linn CDC 54.020(B)(1): residential uses (non-single-family) landscape a
quarter of the gross site. Same heading and reach as the five-foot strip the
layer already holds -- the quadplex on one lot, not the four unit lots, which
02.030 calls single-family attached.

Oregon City's driveway five feet off the property line is pinned in
test_driveway_lot_line.py beside Beaverton and Gladstone.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet

WL = "or/clackamas/west-linn"
STORE = Path(__file__).resolve().parents[1] / "provenance" / "docs"


@pytest.fixture(scope="module")
def corpus() -> RuleSet:
    return RuleSet(load_rules())


@pytest.mark.parametrize("zone", ["R-10", "R-7", "R-4.5", "R-3", "R-2.1", "MU"])
def test_west_linn_one_lot_pod_lands_a_quarter_of_the_site(corpus: RuleSet, zone: str) -> None:
    assert corpus.resolve(WL, zone, ()).get("min_landscaped_pct") == 25


def test_west_linn_unit_lots_are_single_family_and_not_asked(corpus: RuleSet) -> None:
    assert corpus.resolve(WL, "R-4.5", ("unit_lots",)).get("min_landscaped_pct") is None


def test_west_linn_landscape_quote_is_the_printed_sentence(corpus: RuleSet) -> None:
    value = corpus.layers[WL].defaults["min_landscaped_pct"]
    path, span = value.prov.quote.split("#L")
    # The city cut made the quote a range (#L26-L28), a sentence to a line: read it whole.
    first, _, last = span.partition("-L")
    lines = (STORE / path).read_text(encoding="utf-8").splitlines()
    said = " ".join(lines[int(first) - 1 : int(last or first)])
    assert "Residential uses (non-single-family). A minimum of 25 percent of the gross site area" in said


# --- Estacada EMC 16.76.010 item 9, the curb around the parking (FOLLOWUPS 387) ---


ESTACADA = "or/clackamas/estacada"


def test_estacada_s_curb_stands_four_and_a_half_feet_off_every_line(corpus) -> None:  # noqa: F811
    said = (STORE / "or/clackamas/estacada/16.76/16.76.010.txt").read_text(encoding="utf-8").splitlines()[21]
    assert "Groups of more than four parking spaces" in said
    assert "set back a minimum of four and one-half feet from the property line" in said
    for zone in ("C-1", "C-2", "CMU", "R-2", "R-3", "NCR", "D"):
        r = corpus.resolve(ESTACADA, zone, ("conditional_use",))
        assert r.get("parking_min_per_unit") == 1.5, zone  # six spaces: more than four
        assert r.get("parking_lot_line_buffer_ft") == 4.5, zone
        assert r.get("parking_lot_line_buffer_lane") is False, zone
        # Only without it is YELLOW, never RED: not bound.
        assert r.get("parking_lot_line_buffer_binds") is None, zone
        # The street lines: no zone's court stands nearer one than the curb may.
        assert r.get("parking_street_setback_ft") >= 4.5, zone
    assert corpus.resolve(ESTACADA, "C-1", ("conditional_use",)).get("parking_street_setback_ft") == 4.5
