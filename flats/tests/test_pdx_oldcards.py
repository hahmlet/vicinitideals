"""Two Portland standards the oldcards-pdx reading found unheld (2026-12-04).

* PCC 33.110.202 Table 110-3: in RF through R5 a primary structure needs a
  lot 36 ft wide, unless its history lets it off (C.1 created after July 26,
  1979; C.3 no common ownership with an abutting lot since; C.4.b a platted
  lot clear of the resource overlays, the flood area and steep slope). The
  history is not held, so a narrower lot is YELLOW on MEASURE-LOT-OF-RECORD,
  never GREEN and never RED. Encoded on R20, R10, R7 and R5 (RF refuses the
  pod at the use gate).
* PCC 33.140.240.B: in EX the pod's main entrances must reach the parking
  area by a hard-surfaced path at least 6 ft wide, kept apart from a drive
  lane -- ``driveway_walkway_ft`` 6.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from flats.ingest.quadfit import townhouse  # noqa: F401  (registers the lot model)
from flats.rules.loader import load_rules
from flats.score.flags import Colour
from flats.score.screen import LotFacts
from flats.tests.test_round2_rulings import rules, run

pytestmark = pytest.mark.unit

PDX = "or/multnomah/portland"
DOCS = Path(__file__).resolve().parents[1] / "provenance" / "docs" / "or" / "multnomah" / "portland"


@pytest.fixture(scope="module")
def portland():
    return load_rules()[PDX]


def _line(rel: str, n: int) -> str:
    return (DOCS / rel).read_text(encoding="utf-8").splitlines()[n - 1]


@pytest.mark.parametrize("zone", ["R20", "R10", "R7", "R5"])
def test_table_110_3_width_is_held_with_its_lot_of_record_route(portland, zone: str) -> None:
    held = portland.zones[zone].values
    assert held["min_lot_width_ft"].value == 36
    assert held["lot_of_record_relief"].value == "lot_width"
    assert held["lot_of_record_condition"].value == "adjoining_ownership"


def test_the_area_rows_stay_table_110_7s(portland) -> None:
    # The relief lifts the width only: the fourplex's own area rows stand.
    assert portland.zones["R5"].values["min_lot_sqft"].value == 3000
    assert portland.zones["R7"].values["min_lot_sqft"].value == 4200


def test_the_stored_text_still_says_36_feet() -> None:
    assert "RF through R5" in _line("33.110/33.110.202.txt", 28)
    assert "36 feet wide" in _line("33.110/33.110.202.txt", 29)
    assert "July 26, 1979" in _line("33.110/33.110.202.txt", 12)


def test_a_lot_under_36_ft_is_yellow_never_green_or_red() -> None:
    narrow = LotFacts(lot_sqft=6000, frontage_ft=35.5, lot_width_ft=35.5)
    got = run(narrow, rules(min_lot_width_ft=36, lot_of_record_relief="lot_width",
                            lot_of_record_condition="adjoining_ownership"))
    assert got.colour is Colour.yellow
    assert not got.binds
    assert any(f.code == "MEASURE-LOT-OF-RECORD" for f in got.flags)


def test_ex_holds_the_six_foot_walk(portland) -> None:
    assert portland.zones["EX"].values["driveway_walkway_ft"].value == 6
    assert "at least 6 feet wide" in _line("33.140/33.140.240.txt", 31)
    assert "EX zones except houses, attached houses, and duplexes" in _line("33.140/33.140.240.txt", 6)
