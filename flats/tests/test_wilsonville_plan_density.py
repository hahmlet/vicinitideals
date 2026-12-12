"""Wilsonville WC 4.140(.10)E: new townhouses in an existing residential planned
development are capped at the lesser of four times the maximum net density the
approved plan set for the lot, or 25 units an acre (wilsonville/4/4.140.txt#L160).
No plan's density, nor which lots lie in an approved planned development, is
held, so the townhouse plan is held YELLOW (never RED); a quadplex on one lot is
exempt (4.140(.10)D.4, #L154,L158). Lane clack-gaps-1204, 2026-12-04; Planned
Development zones only since Steph 2026-12-05.
"""

from __future__ import annotations

import pytest

from flats.encode.load import load_trusted
from flats.provenance.store import ProvenanceStore
from flats.score.flags import Colour
from flats.score.screen import CLOSER_LOOK_PLAN_DENSITY
from flats.tests.test_round2_rulings import facts, rules, run

WILSONVILLE = "or/clackamas/wilsonville"


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


@pytest.mark.parametrize("zone", ["PDR1", "PDR2", "PDR3", "PDR4", "PDR5", "PDR6", "RN", "V"])
def test_the_townhouse_plan_alone_is_held(corpus, zone) -> None:
    assert corpus.resolve(WILSONVILLE, zone, ("unit_lots",)).get("townhouse_density_plan_unread") is True
    assert corpus.resolve(WILSONVILLE, zone, ()).get("townhouse_density_plan_unread") is None


@pytest.mark.parametrize("zone", ["R", "OTR"])
def test_only_planned_development_zones_are_held(corpus, zone) -> None:
    # Steph 2026-12-05, "Only PD zones held" (2026-12-05-wilsonville-pd-only-held).
    assert corpus.resolve(WILSONVILLE, zone, ("unit_lots",)).get("townhouse_density_plan_unread") is None


def test_no_other_place_states_it(corpus) -> None:
    for layer in ("or/clackamas/canby", "or/clackamas/tualatin", "or/multnomah/portland"):
        layer_rules = corpus.layers[layer]
        zone = next(iter(layer_rules.zones))
        assert corpus.resolve(layer, zone, ("unit_lots",)).get("townhouse_density_plan_unread") is None


def test_the_quoted_lines() -> None:
    lines = ProvenanceStore().text_path("or/clackamas/wilsonville/4/4.140.txt").read_text(encoding="utf-8").splitlines()
    assert "existing residential planned developments" in lines[159]
    assert "approved plan" in lines[159] and "25 units per acre" in lines[159]
    assert lines[153].startswith("D. The following are exempt")
    assert "Quadplexes" in lines[157]


def test_held_yellow_never_red_with_the_flag() -> None:
    got = run(facts(), rules(townhouse_density_plan_unread=True))
    assert got.colour is Colour.yellow
    assert CLOSER_LOOK_PLAN_DENSITY in got.reasons
    assert "PLAN-DENSITY-UNREAD" in {f.code for f in got.flags}


def test_absent_it_changes_nothing() -> None:
    assert run(facts(), rules()).colour is Colour.green
