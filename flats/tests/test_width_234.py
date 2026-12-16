"""Tualatin's AVERAGE lot width is read as the code defines it (FOLLOWUPS 234, width-234).

TDC 31.060 defines two widths. "Lot Width" is taken at the centre of the lot,
parallel to the front lot line (``or/clackamas/tualatin/31.definitions.txt#L22-L24``),
and s4 measures it there (``center_parallel``). "Average Lot Width. The sum of
the length of the front lot line and the rear lot line divided by 2."
(``#L25``) is a different number. RML, RMH, RH, RH/HR and CO print only a
"MINIMUM AVERAGE LOT WIDTH" row, and RL's quadplex row adds "Average minimum
lot width is 30 feet." under its cul-de-sac relief (``40/40.300.txt#L56-L60``).
Until 2026-12-03 all of them were read at the centre, so a lot wide in the
middle and short along its street and rear lines passed a row it fails.

The bridge now measures the front and rear lot lines off s4's classified edges
and the screen reads the NARROWER of that and the centre width
(:data:`flats.ingest.quadfit.ZONE_WIDTH_LINES`). A lot whose front line the
edges do not settle (any tier but clean) is unmeasured, which holds it.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("shapely")

from flats.encode.port_quadfit import layer_id_for  # noqa: E402
from flats.ingest.quadfit import (  # noqa: E402
    ZONE_WIDTH_LINES,
    front_rear_lines_ft,
    lot_widths,
)
from flats.rules.loader import load_rules  # noqa: E402
from flats.rules.resolver import RuleSet  # noqa: E402
from flats.score.screen import FACT_UNOBSERVED, Triage  # noqa: E402
from flats.score.slack import Verdict  # noqa: E402

from flats.tests.test_average_width import check  # noqa: E402
from flats.tests.test_width_line import screened  # noqa: E402

pytestmark = pytest.mark.unit

DOCS = Path(__file__).resolve().parents[1] / "provenance" / "docs"
TUALATIN = "or/clackamas/tualatin"

# A 60 x 100 ft rectangle: front, side, rear, side.
RECTANGLE = [
    [0, 0, 60, 0, "F"],
    [60, 0, 60, 100, "S"],
    [60, 100, 0, 100, "R"],
    [0, 100, 0, 0, "S"],
]
# A lot 20 ft along its street and its rear line and 80 ft across the middle.
DIAMOND = [
    [20, 0, 40, 0, "F"],
    [40, 0, 70, 50, "S"],
    [70, 50, 40, 100, "S"],
    [40, 100, 20, 100, "R"],
    [20, 100, -10, 50, "S"],
    [-10, 50, 20, 0, "S"],
]
# No rear lot line at all: the code's rear line is a construction.
TRIANGLE = [[0, 0, 60, 0, "F"], [60, 0, 30, 100, "S"], [30, 100, 0, 0, "S"]]


def row(zone: str, centre: float | None, edges: list, *, tier: str = "A", **facts: object) -> dict:
    return {
        "jurisdiction": "tualatin",
        "zone": zone,
        "tier": tier,
        "lot_width_ft": centre,
        "edges_json": json.dumps(edges),
        "front_bearings_json": json.dumps([0.0]),  # east-west street
        **facts,
    }


# --- the measure -----------------------------------------------------------


def test_the_average_is_half_the_front_and_rear_lines() -> None:
    assert front_rear_lines_ft(row("RMH", 60.0, RECTANGLE)) == 60.0
    assert front_rear_lines_ft(row("RMH", 80.0, DIAMOND)) == 20.0


def test_an_alley_behind_the_lot_is_its_rear_line() -> None:
    edges = [e[:4] + ["A" if e[4] == "R" else e[4]] for e in RECTANGLE]
    assert front_rear_lines_ft(row("RMH", 60.0, edges)) == 60.0


@pytest.mark.parametrize("tier", ["B", "C", "D"])
def test_a_lot_whose_front_the_edges_do_not_settle_is_unmeasured(tier: str) -> None:
    # On a corner every street edge is still class F: the sum would take both.
    assert front_rear_lines_ft(row("RMH", 60.0, RECTANGLE, tier=tier)) is None


def test_no_rear_line_or_no_edges_is_unmeasured() -> None:
    assert front_rear_lines_ft(row("RMH", 40.0, TRIANGLE)) is None
    assert front_rear_lines_ft(row("RMH", 40.0, [])) is None


# --- the bridge ------------------------------------------------------------


@pytest.mark.parametrize("zone", ["RML", "RMH", "RH", "RH/HR", "CO"])
def test_an_average_width_zone_reads_the_narrower_of_centre_and_average(zone: str) -> None:
    # Wide in the middle, short along its lines: the average wins.
    assert lot_widths(row(zone, 80.0, DIAMOND)) == (20.0, None)
    # A plain rectangle reads the same either way.
    assert lot_widths(row(zone, 60.0, RECTANGLE)) == (60.0, None)
    # Either unmeasured holds the lot -- never the centre alone.
    assert lot_widths(row(zone, 60.0, RECTANGLE, tier="B")) == (None, None)
    assert lot_widths(row(zone, None, RECTANGLE)) == (None, None)


def test_rl_reads_the_average_only_on_a_cul_de_sac() -> None:
    # Off a bulb RL's row is the centre width alone (50 ft, 40.300.txt#L56-L57).
    assert lot_widths(row("RL", 80.0, DIAMOND, fronts_cul_de_sac=False)) == (80.0, None)
    # On one the row is 30 ft both ways (#L58-L60): the narrower is the row.
    assert lot_widths(row("RL", 80.0, DIAMOND, fronts_cul_de_sac=True)) == (20.0, None)


def test_other_tualatin_zones_read_s4s_one_width() -> None:
    for zone in ("CC", "MUC"):
        assert lot_widths(row(zone, 80.0, DIAMOND)) == (80.0, None)


# --- the screen ------------------------------------------------------------


def test_a_lot_wide_only_in_the_middle_now_fails_rmh() -> None:
    # RMH: 75 ft minimum average lot width (42/42.300.txt#L36,L43).
    before = screened(TUALATIN, 75.0, 80.0)
    assert check(before, "min_lot_width_ft").verdict is Verdict.passes

    width, _avg = lot_widths(row("RMH", 80.0, DIAMOND))
    after = screened(TUALATIN, 75.0, width)
    assert check(after, "min_lot_width_ft").verdict is Verdict.fails
    assert after.triage is not Triage.green


def test_an_unmeasured_average_holds_the_lot() -> None:
    width, _avg = lot_widths(row("RMH", 80.0, RECTANGLE, tier="B"))
    held = screened(TUALATIN, 75.0, width)
    assert "min_lot_width_ft" in held.unchecked
    assert held.triage is not Triage.green and held.triage is not Triage.red
    assert FACT_UNOBSERVED in held.reasons
    assert any(f.code == "MEASURE-LOT-WIDTH-LINE" for f in held.flags)


# --- the table and the code agree --------------------------------------------


def _line(quote_path: str, n: int) -> str:
    return (DOCS / quote_path).read_text(encoding="utf-8").splitlines()[n - 1]


def test_every_zone_in_the_table_states_an_average_width_on_its_row() -> None:
    """Each zone the table re-reads holds a width in the corpus, and its row
    is the stored code's AVERAGE lot width (or, on RL, carries that line)."""
    layer = RuleSet(load_rules()).layers[layer_id_for("tualatin")]
    assert {z for (j, z) in ZONE_WIDTH_LINES if j == "tualatin"} == {
        "RL", "RML", "RMH", "RH", "RH/HR", "CO"
    }
    # Forest Grove CC is the one row outside Tualatin, and it names no line at
    # all: its table states no measure, so the row only turns the city's
    # building-line width off and the zone is read on its bounds (2026-12-16).
    others = {k: v for k, v in ZONE_WIDTH_LINES.items() if k[0] != "tualatin"}
    assert others == {("forest_grove", "CC"): (None, None, None)}
    for jurisdiction, zone in ZONE_WIDTH_LINES:
        if jurisdiction != "tualatin":
            continue
        held = layer.zones[zone].values.get("min_lot_width_ft")
        assert held is not None, zone
        path, _, spec = held.prov.quote.partition("#")
        quoted = []
        for part in spec.split(","):
            a, _, b = part.strip().lstrip("L").partition("-")
            quoted += [_line(path, n) for n in range(int(a), int(b.lstrip("L") or a) + 1)]
        if zone == "RL":
            assert _line(path, 59).startswith("Average minimum lot width is"), zone
            assert _line(path, 60) == "30 feet."
        else:
            assert any("average lot width" in t.lower() for t in quoted), (zone, held.prov.quote)
    definitions = f"{TUALATIN}/31.definitions.txt"
    assert _line(definitions, 25).startswith(
        "Average Lot Width. The sum of the length of the front lot line and the rear lot line"
    )
    assert _line(definitions, 22).startswith("Lot Width. The horizontal distance between the side lot lines")
