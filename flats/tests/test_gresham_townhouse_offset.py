"""Gresham's full-height townhouse offset (Steph 2026-11-30, RED).

4.1252(B)(1)(S9), 4.1152(B)(1)(S10) and 7.0512(B)(7)(S10) print the same
standard: a building of four or more townhouses offsets every two homes by
2 ft, full height. The pod's front is one straight wall, so wherever the
standard reaches the townhouse form, the lot is RED
(rulings.yaml 2026-11-30-gresham-townhouse-offset-red).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from flats.score.flags import Colour
from flats.score.relief import NO_ZONING_RELIEF
from flats.score.screen import CHECK_FIELD, TOWNHOUSE_OFFSET
from flats.score.slack import Verdict
from flats.tests.test_quadfit_bridge import corpus  # noqa: F401  (fixture)
from flats.tests.test_round2_rulings import check, facts, rules, run

pytestmark = pytest.mark.unit

GRESHAM = "or/multnomah/gresham"
ROOT = Path(__file__).resolve().parents[2]
CN_DOWNTOWN = ["CNTH", "CNTM", "CNRM", "DCC", "DTM", "DMU", "DEM", "DCL"]
ROCKWOOD = ["RTC", "OFR", "MDR-12", "MDR-24", "CMF", "SC", "CMU", "SC-RJ"]


@pytest.mark.parametrize("zone", CN_DOWNTOWN)
def test_cn_and_downtown_ask_the_offset_of_the_townhouse_form_only(corpus, zone) -> None:  # noqa: F811
    assert corpus.resolve(GRESHAM, zone, ("unit_lots",)).get("townhouse_offset_every_units") == 2
    assert corpus.resolve(GRESHAM, zone).get("townhouse_offset_every_units") is None


@pytest.mark.parametrize("zone", ROCKWOOD)
def test_rockwood_asks_it_of_unit_lots_inside_the_district_only(corpus, zone) -> None:  # noqa: F811
    inside = ("unit_lots", "rockwood_design_district")
    assert corpus.resolve(GRESHAM, zone, inside).get("townhouse_offset_every_units") == 2
    assert corpus.resolve(GRESHAM, zone, ("unit_lots",)).get("townhouse_offset_every_units") is None
    assert (
        corpus.resolve(GRESHAM, zone, ("rockwood_design_district",)).get("townhouse_offset_every_units")
        is None
    )


@pytest.mark.parametrize("zone", ["DRL-1", "DRL-2", "LDR-5", "MDR-PV"])
def test_the_menu_districts_ask_nothing(corpus, zone) -> None:  # noqa: F811
    # DRL-1/DRL-2 townhouses go to 7.0431, whose offset is one item of a menu.
    assert corpus.resolve(GRESHAM, zone, ("unit_lots",)).get("townhouse_offset_every_units") is None


def test_the_straight_front_fails_and_no_relief_reaches_it() -> None:
    assert CHECK_FIELD[TOWNHOUSE_OFFSET] == "townhouse_offset_every_units"
    assert TOWNHOUSE_OFFSET in NO_ZONING_RELIEF
    got = run(facts(), rules(townhouse_offset_every_units=2))
    assert check(got, TOWNHOUSE_OFFSET).verdict is Verdict.fails
    assert got.colour is Colour.red
    assert check(run(facts(), rules()), TOWNHOUSE_OFFSET) is None


def test_the_reason_has_words() -> None:
    text = (ROOT / "app" / "api" / "routers" / "ui_flats.py").read_text(encoding="utf-8")
    assert f'"{TOWNHOUSE_OFFSET}":' in text
