"""Design catalog findings (lane catalog-findings, FOLLOWUPS 20, 2026-12-12).

The design-standards catalog (flats/design-catalog-20) listed rules the screen
did not hold. This lane holds them:

- **Flat-roof parapets with no printed height**: Washington County 431-5.3
  B(11)(e) on the townhouse path of TO:R24-40, TO:R40-80 and TO:BUS, and
  Wilsonville's Village zone (4.125(.14) Table V-3). YELLOW with ROOF-PARAPET
  (coordinator calls 2026-12-12-washco-transit-parapet-yellow and
  2026-12-12-villebois-parapet-yellow, by analogy with Beaverton's).
- **West Linn MU porch** (59.070(B)(1)): 25 sq ft, 5 ft deep, RED
  (coordinator call 2026-12-12-west-linn-mu-porch-red).
- **Gresham THR-SW** townhouse end walls carry 7.0431(I)(2)'s glass.
- **Washington County TO:R9-12 to TO:R18-24**: the entrance is 430-84's, not
  431-5.2's (431-2 exempts Middle Housing), so it is no longer `unclear`.
"""

from __future__ import annotations

import pytest

from flats.rules.fields import OPTIONAL_FIELDS, field
from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet
from flats.score import flags as flag_plan
from flats.score.flags import Colour
from flats.score.screen import CLOSER_LOOK_ROOF_CORNICE, parapet_owed
from flats.tests.test_round2_rulings import DESIGN, facts, rules, run

pytestmark = pytest.mark.unit

WASHCO = "or/washington/_unincorporated"
WILSONVILLE = "or/clackamas/wilsonville"
WEST_LINN = "or/clackamas/west-linn"
GRESHAM = "or/multnomah/gresham"


@pytest.fixture(scope="module")
def corpus() -> RuleSet:
    return RuleSet(load_rules())


def test_the_parapet_field_is_an_optional_bool() -> None:
    f = field("flat_roof_parapet_required")
    assert f.kind == "bool"
    assert "flat_roof_parapet_required" in OPTIONAL_FIELDS


@pytest.mark.parametrize("zone", ["TO:R24-40", "TO:R40-80", "TO:BUS"])
def test_washco_transit_townhouse_zones_hold_the_parapet(corpus, zone) -> None:
    got = corpus.resolve(WASHCO, zone, ("unit_lots",))
    assert got.get("flat_roof_parapet_required") is True
    # Allowed with a parapet: not a pitch floor, and no printed height.
    assert got.get("min_roof_pitch_in_12") is None
    assert got.get("flat_roof_cornice_min_in") is None


@pytest.mark.parametrize("zone", ["TO:R9-12", "TO:R12-18", "TO:R18-24"])
def test_washco_middle_housing_districts_owe_no_parapet(corpus, zone) -> None:
    # 431-2: Middle Housing (430-84) is outside 431-5.2 to 431-11.
    got = corpus.resolve(WASHCO, zone, ("unit_lots",))
    assert got.get("flat_roof_parapet_required") is None


@pytest.mark.parametrize("zone", ["TO:R9-12", "TO:R12-18", "TO:R18-24"])
def test_washco_middle_housing_entrance_is_430_84s(corpus, zone) -> None:
    for conditions in ((), ("unit_lots",)):
        got = corpus.resolve(WASHCO, zone, conditions)
        assert got.get("entrance_faces_street") == "required"
        assert got.get("entrance_angle_max_deg") == 45


def test_villebois_holds_the_parapet(corpus) -> None:
    got = corpus.resolve(WILSONVILLE, "V")
    assert got.get("flat_roof_parapet_required") is True
    assert got.get("roof_style_book_unread") is True


def test_west_linn_mu_holds_the_printed_porch(corpus) -> None:
    for conditions in ((), ("unit_lots",)):
        got = corpus.resolve(WEST_LINN, "MU", conditions)
        assert got.get("front_porch_min_sqft") == 25
        assert got.get("front_porch_min_depth_ft") == 5
        assert got.get("front_porch_streets") is None


def test_gresham_thr_sw_townhouses_carry_end_wall_glass(corpus) -> None:
    got = corpus.resolve(GRESHAM, "THR-SW", ("unit_lots",))
    assert got.get("facade_glass_other_pct") == 5


def test_a_flat_roof_owed_a_parapet_is_yellow_with_its_flag() -> None:
    got = run(facts(), rules(flat_roof_parapet_required=True))
    assert got.colour is Colour.yellow and not got.binds
    assert CLOSER_LOOK_ROOF_CORNICE in got.reasons
    (flag,) = [f for f in got.flags if f.code == "ROOF-PARAPET"]
    assert flag.bounds is None
    kind = flag_plan.registry()["ROOF-PARAPET"]
    assert kind.severity >= flag_plan.colour_rules().yellow_at_severity
    assert not [f for f in got.flags if f.code == "ROOF-CORNICE"]


def test_a_printed_parapet_height_takes_the_cornice_flag_alone() -> None:
    got = run(facts(), rules(flat_roof_parapet_required=True, flat_roof_cornice_min_in=12))
    assert got.colour is Colour.yellow
    codes = [f.code for f in got.flags]
    assert "ROOF-CORNICE" in codes and "ROOF-PARAPET" not in codes


def test_a_pitched_pod_owes_no_parapet() -> None:
    zone = rules(flat_roof_parapet_required=True)
    assert parapet_owed(zone, DESIGN) is True
    pitched = DESIGN.model_copy(update={"roof_pitch_in_12": 6})
    assert parapet_owed(zone, pitched) is False


def test_a_porch_rule_is_red() -> None:
    got = run(facts(), rules(front_porch_min_sqft=25, front_porch_min_depth_ft=5))
    assert got.colour is Colour.red
