"""Wilsonville's lot width, taken on the line the city measures it on.

The R, OTR and PDR tables print "Minimum lot width at building line"
(WDC 4.122, 4.123, 4.124), so from 2026-11-29 (FOLLOWUPS 232, rel14-b)
quadfit measures the city's one width at the front setback line
(``lot_width_measure: building_line``). RN (Table 8A) and V (Table V-1) print
plain "lot width", which 4.001 defines as a mean; that is held as
``min_average_lot_width_ft``, and nothing measures it.

The coordinator's call (2026-11-29): "hold YELLOW any Wilsonville lot whose
average width passes but whose width at the front setback line does not (or
cannot be measured). Never a false GREEN. Test both." From FOLLOWUPS 234
(rel14-e) the hold is every city's (screen ``LOT_WIDTH_LINE``, flag
MEASURE-LOT-WIDTH-LINE), and s4 takes the mean as a second width
(``extra_width_measures: [mean_width]``) so RN and V are measured, not held.
"""

from __future__ import annotations

import dataclasses

import pytest

pytest.importorskip("shapely")

from flats.rules.loader import load_rules  # noqa: E402
from flats.rules.resolver import RuleSet  # noqa: E402
from flats.score.screen import (  # noqa: E402
    FACT_UNOBSERVED,
    LotFacts,
    Triage,
)
from flats.score.slack import Verdict  # noqa: E402

from flats.tests.test_average_width import FIELD, check, rules, run  # noqa: E402

pytestmark = pytest.mark.unit

WV = "or/clackamas/wilsonville"


def wilsonville(**overrides):
    """The generous test zone, placed in Wilsonville."""
    return dataclasses.replace(rules(**overrides), jurisdiction=WV)


def parcel(*, at_line: float | None, mean: float | None) -> LotFacts:
    return LotFacts(
        lot_sqft=12000,
        frontage_ft=60.0,
        lot_width_ft=at_line,
        avg_lot_width_ft=mean,
        driveway_spacing="clear",
    )


def test_a_wilsonville_lot_measured_wide_at_the_building_line_is_green() -> None:
    """The control: the same zone, the width measured, nothing held."""
    result = run(wilsonville(min_lot_width_ft=40), parcel(at_line=60.0, mean=None))

    assert check(result, "min_lot_width_ft").verdict is Verdict.passes
    assert result.triage is Triage.green


def test_a_wilsonville_lot_nobody_measured_at_the_building_line_is_held() -> None:
    held = run(wilsonville(min_lot_width_ft=40), parcel(at_line=None, mean=None))

    assert held.triage is not Triage.green and held.triage is not Triage.red
    assert FACT_UNOBSERVED in held.reasons
    assert any(f.code == "MEASURE-LOT-WIDTH-LINE" for f in held.flags)
    # The same lot anywhere else is held too (FOLLOWUPS 234): until
    # 2026-11-29 it was only unchecked there, and could read GREEN.
    elsewhere = run(rules(min_lot_width_ft=40), parcel(at_line=None, mean=None))
    assert "min_lot_width_ft" in elsewhere.unchecked
    assert elsewhere.triage is not Triage.green and elsewhere.triage is not Triage.red
    assert any(f.code == "MEASURE-LOT-WIDTH-LINE" for f in elsewhere.flags)


def test_a_wide_mean_does_not_rescue_a_narrow_building_line() -> None:
    """A lot that widens behind the street: the mean clears the figure and the
    building line does not. Held, never GREEN."""
    result = run(wilsonville(min_lot_width_ft=40, **{FIELD: 40}), parcel(at_line=34.0, mean=55.0))

    assert check(result, FIELD).verdict is Verdict.passes
    assert check(result, "min_lot_width_ft").verdict is not Verdict.passes
    assert result.triage is not Triage.green


def test_a_wilsonville_mean_nobody_measured_holds_the_lot() -> None:
    """RN and V print the mean. Where s4 did not take it, a lot that clears
    the building line is still held on the row it could not read."""
    result = run(wilsonville(min_lot_width_ft=40, **{FIELD: 40}), parcel(at_line=60.0, mean=None))

    assert FIELD in result.unchecked
    assert FACT_UNOBSERVED in result.reasons
    assert result.triage is not Triage.green and result.triage is not Triage.red


@pytest.fixture(scope="module")
def corpus() -> RuleSet:
    return RuleSet(load_rules())


@pytest.mark.parametrize(("zone", "mean", "townhouse"), [("RN", 40, 20), ("V", 35, None)])
def test_rn_and_v_hold_the_mean_their_tables_print(corpus: RuleSet, zone: str, mean: int, townhouse) -> None:
    from flats.provenance.store import ProvenanceStore, parse_quote

    got = corpus.resolve(WV, zone, [], lot={"lot_sqft": 12000})
    assert got.values[FIELD].value == mean
    value = load_rules()[WV].zones[zone].values[FIELD]
    assert value.prov.via == "or/clackamas/wilsonville/4/4.001.txt#L297"
    ref = parse_quote(value.prov.via)
    definition = " ".join(ProvenanceStore().load(ref.path).lines(ref).split())
    assert "mean horizontal distance" in definition
    if townhouse is not None:
        assert corpus.resolve(WV, zone, ["unit_lots"], lot={"lot_sqft": 12000}).values[FIELD].value == townhouse
