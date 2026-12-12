"""Wilsonville's split-plat open space and two-acre planned development
(FOLLOWUPS 260; coordinator call
``2026-12-11-wilsonville-split-plat-open-space-override``, pending Steph).

* The city's 4.113(.01)C 25 percent is held in ``defaults`` on the
  ``unit_lots`` form, with the state middle housing override on top in every
  residential zone: the split-plat pod keeps its colour and carries
  OPEN-SPACE-SET-ASIDE, below the yellow line.
* A parcel over two acres needs a planned development permit (4.140(.05)A):
  held YELLOW with PLANNED-DEVELOPMENT-REQUIRED, never RED.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from flats import rulings as register
from flats.score.flags import Colour
from flats.score.screen import CLOSER_LOOK_PLANNED_DEVELOPMENT, OPEN_SPACE_SET_ASIDE
from flats.tests.test_quadfit_bridge import (
    corpus,  # noqa: F401  (fixture)
)
from flats.tests.test_round2_rulings import facts, rules, run

pytestmark = pytest.mark.unit

WILSONVILLE = "or/clackamas/wilsonville"
ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "flats" / "provenance" / "docs" / "or" / "clackamas" / "wilsonville" / "4"
RESIDENTIAL = ["R", "OTR", "PDR1", "PDR2", "PDR3", "PDR4", "PDR5", "PDR6", "RN", "V"]
TWO_ACRES = 2 * 43_560.0


def codes(result) -> set[str]:
    return {f.code for f in result.flags}


def _line(name: str, n: int) -> str:
    return (DOCS / name).read_text(encoding="utf-8").splitlines()[n - 1]


def test_the_city_rule_is_the_code_s_printed_figure() -> None:
    assert "25 percent of the size of the Gross Development Area" in _line("4.113.txt", 12)
    assert "exceeding two acres" in _line("4.140.txt", 36)
    assert "collectively be considered a single lot" in _line("4.232.txt", 23)


@pytest.mark.parametrize("zone", RESIDENTIAL)
def test_the_override_holds_the_set_aside_off_the_split_plat(corpus, zone) -> None:  # noqa: F811
    split = corpus.resolve(WILSONVILLE, zone, ("unit_lots",), lot={"lot_sqft": 7000.0})
    assert split.get("open_space_min_pct") is None
    assert split.get("open_space_set_aside_overridden") is True
    whole = corpus.resolve(WILSONVILLE, zone, (), lot={"lot_sqft": 7000.0})
    assert whole.get("open_space_min_pct") is None
    assert whole.get("open_space_set_aside_overridden") is None


def test_the_city_rule_stays_encoded_under_the_override(corpus) -> None:  # noqa: F811
    # A zone without the override (TC refuses the pod) shows the city rule:
    # deleting a residential zone's override block brings it back there.
    got = corpus.resolve(WILSONVILLE, "TC", ("unit_lots",), lot={"lot_sqft": 7000.0})
    assert got.get("open_space_min_pct") == 25
    assert corpus.resolve(WILSONVILLE, "TC", (), lot={"lot_sqft": 7000.0}).get("open_space_min_pct") is None


@pytest.mark.parametrize("zone", RESIDENTIAL)
def test_a_parcel_over_two_acres_needs_a_planned_development(corpus, zone) -> None:  # noqa: F811
    for form in ((), ("unit_lots",)):
        over = corpus.resolve(WILSONVILLE, zone, form, lot={"lot_sqft": TWO_ACRES + 1})
        at = corpus.resolve(WILSONVILLE, zone, form, lot={"lot_sqft": TWO_ACRES})
        assert over.get("planned_development_required") is True
        assert at.get("planned_development_required") is None


def test_the_set_aside_flags_and_keeps_the_colour() -> None:
    plain = run(facts(), rules())
    got = run(facts(), rules(open_space_set_aside_overridden=True))
    assert plain.colour is Colour.green
    assert got.colour is Colour.green
    assert "OPEN-SPACE-SET-ASIDE" in codes(got)
    assert OPEN_SPACE_SET_ASIDE not in got.reasons


def test_the_planned_development_holds_yellow_never_red() -> None:
    got = run(facts(), rules(planned_development_required=True))
    assert got.colour is Colour.yellow
    assert CLOSER_LOOK_PLANNED_DEVELOPMENT in got.reasons
    assert "PLANNED-DEVELOPMENT-REQUIRED" in codes(got)


def test_the_call_is_registered_and_said_in_words() -> None:
    from flats.score import flags as flag_plan

    known = flag_plan.registry()
    assert known["OPEN-SPACE-SET-ASIDE"].severity < known["PLANNED-DEVELOPMENT-REQUIRED"].severity
    text = (ROOT / "app" / "api" / "routers" / "ui_flats.py").read_text(encoding="utf-8")
    for reason in (OPEN_SPACE_SET_ASIDE, CLOSER_LOOK_PLANNED_DEVELOPMENT):
        assert f'"{reason}":' in text
    got = [e for e in register.load() if e.id == "2026-12-11-wilsonville-split-plat-open-space-override"]
    assert len(got) == 1
    assert got[0].source.startswith("coordinator call") and got[0].scope.city == "wilsonville"
