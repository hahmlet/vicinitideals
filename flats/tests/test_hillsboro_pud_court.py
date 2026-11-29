"""Hillsboro: a parking court only in a PUD (``parking_court_prohibited``).

South Hillsboro 12.65.520.G and Witch Hazel Village South 12.68.520.E:
"Alternative access for residential development, such as court yards and
parking courts, may be approved as part of a PUD application". Steph
2026-11-28, a quadplex on an ordinary lot there: "Red". Encoded in the nine
South Hillsboro base zones under the drawn plan-district condition; WHVS has
no boundary held and is left out (the city yaml records it).
"""

from __future__ import annotations

import pytest
import yaml

from flats.designs.model import Design
from flats.encode.load import load_trusted
from flats.provenance.store import ProvenanceStore
from flats.rules.fields import OPTIONAL_FIELDS, field
from flats.rules.loader import load_rules
from flats.score.court_ban import PARKING_COURT, PARKING_COURT_FIELD, parking_court_check
from flats.score.flags import Colour
from flats.score.relief import NO_ZONING_RELIEF
from flats.score.screen import CHECK_FIELD
from flats.score.slack import SlackPolicy, Verdict
from flats.tests.test_round2_rulings import check, facts, rules, run

pytestmark = pytest.mark.unit

HILLSBORO = "or/washington/hillsboro"
INSIDE = ("south_hillsboro_plan_district",)
SOUTH_HILLSBORO_ZONES = ("R-10", "R-8.5", "R-7", "R-6", "R-4.5", "MR-1", "MR-2", "MR-3", "MU-VTC")

POD = """
version: 1
label: Four-plex pod
typology: townhome_rear_court
footprint: {width_ft: 56, depth_ft: 36}
units: 4
stories: 2
height_ft: 26
parking: {stalls_per_unit: 1.0, config: rear_court}
delivery: {method: modular, crane_required: true, crane_reach_ft: 60}
"""


def pod(config: str = "rear_court") -> Design:
    body = yaml.safe_load(POD)
    body["parking"]["config"] = config
    return Design(**{**body, "id": "pod"})


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


# --- the rule ------------------------------------------------------------------


def test_the_field_is_an_optional_bool_read_by_a_check_no_relief_reaches() -> None:
    assert PARKING_COURT_FIELD in OPTIONAL_FIELDS
    assert field(PARKING_COURT_FIELD).kind == "bool"
    assert CHECK_FIELD[PARKING_COURT] == PARKING_COURT_FIELD
    assert PARKING_COURT in NO_ZONING_RELIEF


def test_silence_runs_nothing_and_a_court_fails_the_ban() -> None:
    policy = SlackPolicy()
    assert parking_court_check(rules(), pod(), policy) is None
    got = parking_court_check(rules(**{PARKING_COURT_FIELD: True}), pod(), policy)
    assert got is not None and got.verdict is Verdict.fails
    assert (got.observed, got.threshold) == (4.0, 0.0)


@pytest.mark.parametrize("config", ["tuck_under", "street_only"])
def test_a_design_with_no_court_on_the_lot_passes(config: str) -> None:
    got = parking_court_check(rules(**{PARKING_COURT_FIELD: True}), pod(config), SlackPolicy())
    assert got is not None and got.verdict is Verdict.passes


def test_a_green_court_lot_turns_red_under_the_ban() -> None:
    lot = facts()
    assert run(lot, rules()).colour is Colour.green
    got = run(lot, rules(**{PARKING_COURT_FIELD: True}))
    assert check(got, PARKING_COURT).verdict is Verdict.fails
    assert got.colour is Colour.red


# --- Hillsboro -------------------------------------------------------------------


@pytest.mark.parametrize("zone", SOUTH_HILLSBORO_ZONES)
def test_south_hillsboro_bans_the_court_inside_the_plan_district_only(corpus, zone) -> None:
    assert corpus.resolve(HILLSBORO, zone, INSIDE).get(PARKING_COURT_FIELD) is True
    assert corpus.resolve(HILLSBORO, zone).get(PARKING_COURT_FIELD) is None
    held = load_rules()[HILLSBORO].zones[zone].values[PARKING_COURT_FIELD]
    text = " ".join(ProvenanceStore().quote(held.prov.quote).split())
    assert "parking courts, may be approved as part of a PUD application" in text


@pytest.mark.parametrize("zone", SOUTH_HILLSBORO_ZONES)
def test_the_court_fails_inside_and_is_not_asked_outside(corpus, zone) -> None:
    where = f"{HILLSBORO}"
    inside = parking_court_check(corpus.resolve(HILLSBORO, zone, INSIDE), pod(), SlackPolicy(), where)
    assert inside is not None and inside.verdict is Verdict.fails
    outside = parking_court_check(corpus.resolve(HILLSBORO, zone), pod(), SlackPolicy(), where)
    assert outside is None


def test_no_other_zone_or_city_bans_the_court() -> None:
    for jurisdiction, layer in load_rules().items():
        for name, zone in layer.zones.items():
            if PARKING_COURT_FIELD in zone.values:
                assert jurisdiction == HILLSBORO and name in SOUTH_HILLSBORO_ZONES, (
                    jurisdiction,
                    name,
                )
