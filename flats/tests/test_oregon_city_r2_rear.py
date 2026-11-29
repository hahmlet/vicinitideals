"""Oregon City R-2: the rear setback a quadplex takes (FOLLOWUPS 222 green check).

The 2026-11-27 green check marked 32E06AD07300 CAN'T TELL on the R-2 rear
setback, quoting a "17.12.050.G" cell ("plus 1 additional foot ... except for
Single family detached, duplexes, townhouses and ADUs") that is not in the held
text: 17.12.050 is density (17.zoning.txt#L4638), and "additional foot" appears
once in the whole title, in a commercial district (#L7873).

What the held code says: 17.16.060.A sends a triplex or quadplex to "the
dimensional and density standards of the underlying zoning district"
(#L5392-L5394). Table 17.12.040 prints one rear row with no use split, "10
feet 1, except 5 feet - - Porch" (#L4607-L4608). Note 1 (#L4615-L4618) makes
the yard abutting R-10, R-8 or R-6 ten feet, which equals the base. So a
4-unit building on an R-2 lot takes 10 ft, the figure the YAML holds.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet

OC = "or/clackamas/oregon-city"
TEXT = Path(__file__).resolve().parents[1] / "provenance" / "docs" / OC / "17.zoning.txt"


@pytest.fixture(scope="module")
def corpus() -> RuleSet:
    return RuleSet(load_rules(strict=True))


@pytest.fixture(scope="module")
def lines() -> list[str]:
    return TEXT.read_text(encoding="utf-8").splitlines()


def _at(lines: list[str], start: int, end: int) -> str:
    return " ".join(" ".join(lines[start - 1 : end]).split())


def test_the_stored_text_is_what_the_yaml_cites(lines) -> None:
    assert _at(lines, 4607, 4608) == "Minimum rear yard setback 10 feet 1 , except 5 feet - - Porch"
    assert "underlying zoning" in _at(lines, 5392, 5394)
    assert _at(lines, 5391, 5391).startswith("17.16.060 Triplex and quadplex")
    assert "landscaped yard of ten feet" in _at(lines, 4615, 4618)
    assert _at(lines, 4638, 4638) == "17.12.050 Density standards."


def test_no_other_rear_figure_reaches_an_r2_quadplex(lines) -> None:
    # The quote the green check used is not in the held title.
    whole = " ".join(" ".join(lines).split())
    assert "plus 1 additional foot" not in whole
    # The only "additional foot" in Title 17 is outside Chapter 17.12.
    hits = [i + 1 for i, s in enumerate(lines) if "additional foot" in s]
    assert hits == [7873]


@pytest.mark.parametrize("conditions", [(), ("abuts_lower_density_zone",)])
def test_r2_quadplex_rear_setback_is_ten_feet(corpus, conditions) -> None:
    got = corpus.resolve(OC, "R-2", conditions).values["setback_rear_ft"]
    assert got.value == 10
    assert got.origin == "zone"
