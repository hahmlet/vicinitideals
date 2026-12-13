"""Sandy's transit-street entrance and its driveway spacing (lane
clack-gaps-1204, 2026-12-04).

* SDC 17.82.20 A.2 with B: a primary entrance oriented toward a transit street,
  "located within 25 feet of the street" (sandy/17.82/17.82.20.txt#L14,L18).
  Since lane sandy-transit (2026-12-04) the 25 ft is held only on the streets
  the traced transit-street map reaches (flats/tests/test_sandy_transit.py):
  beyond it YELLOW, never RED.
* SDC 17.98.80 A, Table A.1: a driveway on a local street 20 ft centre to centre
  from every intersecting street (sandy/17.98/17.98.80.txt#L13-L14); TSP Table 5
  leaves the local street to the code (tsp.2023.access-spacing.txt#L48-L51).
  Busier frontages are never named: the county map names no class here, so
  they read unread, as the right-of-way width hold already holds them.
"""

from __future__ import annotations

import pytest

from flats.encode.load import load_trusted
from flats.geom import driveway_spacing as ds
from flats.provenance.store import ProvenanceStore
from flats.score.flags import Colour
from flats.score.screen import FRONT_MAX
from flats.score.slack import Verdict
from flats.tests.test_round2_rulings import check, facts, rules, run

SANDY = "or/clackamas/sandy"


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


def _line(path: str, n: int) -> str:
    return ProvenanceStore().text_path(path).read_text(encoding="utf-8").splitlines()[n - 1]


@pytest.mark.parametrize("zone", ["R-1", "R-2", "R-3"])
@pytest.mark.parametrize("conditions", [(), ("unit_lots",), ("corner_lot",)])
def test_every_pod_zone_holds_the_25_ft_entrance_on_its_transit_streets(corpus, zone, conditions) -> None:
    got = corpus.resolve(SANDY, zone, conditions)
    assert got.get("setback_front_max_ft") == 25
    assert got.get("setback_front_max_streets") == "transit_or_district"
    # The minimum front stays the code's 20 ft (10 on a known local street).
    assert got.get("setback_front_ft") == 20


def test_the_quoted_lines_print_the_figures() -> None:
    assert "within 25 feet of the street" in _line("or/clackamas/sandy/17.82/17.82.20.txt", 14)
    assert "transit street" in _line("or/clackamas/sandy/17.82/17.82.10.txt", 4)
    row = _line("or/clackamas/sandy/17.98/17.98.80.txt", 13)
    assert row.rstrip().endswith("20 feet")
    assert "center to center" in _line("or/clackamas/sandy/17.98/17.98.80.txt", 14)
    assert _line("or/clackamas/sandy/tsp.2023.access-spacing.txt", 48).startswith("Covered by")


def test_a_building_within_25_ft_passes() -> None:
    got = run(
        facts(front_max_streets=((True, 22.0, 22.0, 0.0),), front_max_tried=True),
        rules(setback_front_max_ft=25, setback_front_max_streets="conditional"),
    )
    assert check(got, FRONT_MAX).verdict is Verdict.passes
    assert got.colour is Colour.green


def test_a_building_beyond_25_ft_is_held_yellow_never_red() -> None:
    got = run(
        facts(front_max_streets=((True, 60.0, 60.0, 0.0),), front_max_tried=True),
        rules(setback_front_max_ft=25, setback_front_max_streets="conditional"),
    )
    assert got.colour is Colour.yellow
    # Unchecked (a question), never a fail.
    c = check(got, FRONT_MAX)
    assert c is None or c.verdict is not Verdict.fails


def test_nothing_drawn_is_held_never_passed() -> None:
    got = run(
        facts(front_max_tried=True),
        rules(setback_front_max_ft=25, setback_front_max_streets="conditional"),
    )
    assert got.colour is not Colour.green


def test_the_spacing_entry_reads_the_tsp_figure() -> None:
    g = ds.rules_for(SANDY)
    assert g is not None
    # FOLLOWUPS 263 D9: TSP Figure 13 as traced, not the county inventory.
    assert g.map == "street_class_sandy" and g.map_ruling is None
    assert g.unlisted == "local"
    assert set(g.frontage) == {"collector", "minor_arterial"}
    # + 17.98.100 E's 15 ft past the curb return on 2026-12-10 (drive-grade):
    # stricter than the 20 ft centre to centre wherever both apply.
    rule, curb = g.intersections
    assert rule.on == {"local"} and rule.figure_ft == 20 and rule.basis == "centreline"
    assert curb.on == {"local"} and curb.figure_ft == 15 and curb.basis == "curb_return"
    spec = ds.spec_of(g.map)
    words = [g.class_of_rank(rank, spec) for rank in (0, 1, 2, 3, 4)]
    assert words == ["local", None, "collector", "minor_arterial", "major_arterial"]


def test_a_local_frontage_by_an_intersection() -> None:
    g = ds.rules_for(SANDY)
    at = [(0.0, 27.0, "local")]
    # 20 ft centre to centre, a 20 ft apron, a 5 ft inset: 45 ft cleared that
    # rule alone. Since 2026-12-10 (drive-grade) 17.98.100 E's 15 ft past the
    # curb return (the 27 ft half-width, the 35 ft return allowance, 15 ft)
    # governs: 102 ft clears, 45 ft is unread.
    assert ds.chain_answer(102.0, at, "local", g) == ds.CLEAR
    assert ds.chain_answer(101.0, at, "local", g) == ds.UNREAD
    assert ds.chain_answer(45.0, at, "local", g) == ds.UNREAD
    # Short of 20 ft everywhere: blocked (YELLOW with the flag, never RED).
    assert ds.chain_answer(15.0, at, "local", g) == ds.BLOCKED
    # Between: unread.
    assert ds.chain_answer(30.0, at, "local", g) == ds.UNREAD
    # A cross street read as nothing takes the same 20 ft, for a pass only.
    assert ds.chain_answer(102.0, [(0.0, 27.0, None)], "local", g) == ds.CLEAR
    assert ds.chain_answer(15.0, [(0.0, 27.0, None)], "local", g) == ds.UNREAD
